/* Named local projects. A preview never imports a document. Only the explicit
   Save action creates a revision, and nothing here can start a print job. */
(() => {
  'use strict';
  if(!window.arcticTools || window.PERO_EMBEDDED_WRITER || window.PERO_TEXT_DRAFT)return;
  const {T,el,btn,input,modal,register,download}=window.arcticTools;
  const currentByDoc=new Map();
  const locale=()=>document.documentElement.lang==='en'?'en-GB':'ru-RU';
  const when=stamp=>new Date(stamp*1000).toLocaleString(locale(),{dateStyle:'medium',timeStyle:'short'});
  const ref=({id,version,key})=>({id,version,key});
  const titleOf=ed=>ed.text.split('\n',10).find(s=>s.trim())?.trim().slice(0,65)||
    T('Запись от ','Note for ')+new Date().toLocaleDateString(locale());
  const words={
    title:['Введите название до 100 знаков.','Enter a title of up to 100 characters.'],
    project:['В проекте некорректные данные. Проверьте объекты и размеры листа.','Check project objects and page dimensions.'],
    conflict:['Появилась другая версия. Обновите список и откройте её или сохраните свою отдельно.',
              'A different version exists. Refresh and open it or save yours separately.'],
    identity:['Открыт другой документ. Сохраните его отдельно.','Another document is open. Save it as a new note.'],
    missing:['Не удаётся найти запись. Обновите список.','Note not found. Refresh the list.'],
    size:['Запись больше 48 МБ. Уменьшите изображения или разделите документ.','The note exceeds 48 MB. Reduce image size or split the document.'],
    thumbnail:['Не удалось создать миниатюру. Попробуйте ещё раз.','Could not create a thumbnail. Try again.'],
    unsafe:['Не удалось проверить папку или файл записи.','Cannot verify the notes folder or file.'],
    damaged:['Файл повреждён. Выберите более раннюю версию.','Damaged file. Choose an earlier version.'],
    storage:['Не удалось записать файл. Проверьте свободное место и доступ к папке.','Cannot write the file. Check disk space and folder access.'],
    snapshot:['Текущий документ остался на месте. Не удалось сохранить его снимок.','The current document is still open. Its recovery snapshot could not be saved.'],
    invalid:['Не удалось прочитать данные записи.','Cannot read the note data.'],
    other:['Библиотека недоступна. Проверьте подключение к приложению.','The library is unavailable. Check the connection to Arctic.']
  };
  const trouble=code=>new Error(T(...(words[code]||words.other)));
  async function api(action,params={}) {
    let response,result;
    try {
      response=await fetch('/api/document/notes',{method:'POST',headers:{'Content-Type':'application/json'},
        cache:'no-store',body:JSON.stringify({action,...params})});
      if(response.status!==413)result=await response.json();
    }catch{throw trouble('other');}
    if(!response.ok||!result?.success)throw trouble(response.status===413?'size':result?.code);
    return result;
  }
  function thumbnail(ed) {
    try {
      const source=ed.canvas,edge=ed.showRuler?ed.rulerSize:0;
      const w=source.width-edge,h=source.height-edge;
      if(!(w>0&&h>0))return '';
      const frame=document.createElement('canvas'),scale=Math.min(1,800/Math.max(w,h));
      frame.width=Math.max(1,Math.round(w*scale));frame.height=Math.max(1,Math.round(h*scale));
      const ctx=frame.getContext('2d');
      ctx.fillStyle='#fff';ctx.fillRect(0,0,frame.width,frame.height);
      ctx.drawImage(source,edge,edge,w,h,0,0,frame.width,frame.height);
      const jpeg=frame.toDataURL('image/jpeg',.84);
      return jpeg.length<360000?jpeg:window.documentTools.thumb();
    }catch{return '';}
  }
  function remember(note,viewed=note.version) {
    const binding={...note,viewed};
    currentByDoc.set(note.documentId,binding);
    // No note text, title or thumbnail in browser storage.
    try{localStorage.setItem('arctic.note.current',JSON.stringify({...ref(note),doc:note.documentId,viewed}));}catch{}
    return binding;
  }
  async function binding(ed) {
    if(currentByDoc.has(ed.documentId))return currentByDoc.get(ed.documentId);
    let last;
    try{last=JSON.parse(localStorage.getItem('arctic.note.current'));}catch{}
    try{
      if(!last||last.doc!==ed.documentId){
        // The desktop server may use a different loopback port on restart.
        // Reconnect only one unambiguous project, never a lookalike title.
        const found=await api('list',{documentId:ed.documentId});
        const item=found.entries[0];
        return found.count===1&&item.version===item.head?remember(item):null;
      }
      const {note}=await api('preview',ref(last));
      return note.documentId===ed.documentId?remember(note,last.viewed):null;
    }catch{return null;}
  }
  function documentsMatch(a,b){
    const {uiSettings:_ui,timestamp:_time,...left}=a;
    const {uiSettings:_otherUi,timestamp:_otherTime,...right}=b;
    return JSON.stringify(left)===JSON.stringify(right);
  }
  async function open(){
    const ed=window.editor;
    if(!ed||!window.documentTools)return;
    window.splitWriter?.flush();
    const m=modal('ast-notes-library',T('Мои записи','My notes'));
    if(!m)return;
    const source=ed.documentId;
    let linked=null,selected=null,latest=null,busy=false,searchTimer,querySeq=0,detailSeq=0,previewSeq=0;
    let loaded=0,loadedVersions=0;
    const current=el(m.body,'section','','nl-current');
    const title=input(current,T('Название открытого документа','Current document title'),titleOf(ed),
      {id:'nl-title',type:'text',required:true,maxLength:100,autoComplete:'off'});
    const save=btn(current,T('Сохранить запись','Save note'),()=>persist(!!linked),'nl-save');
    save.classList.add('ast-primary');
    const separate=btn(current,T('Сохранить отдельно','Save separately'),()=>persist(false),'nl-new');
    separate.hidden=true;save.disabled=true;
    const active=el(current,'p','','nl-active');
    active.id='nl-active';
    if(window.ArcticPortableNote){
      const tools=el(current,'div','','pn-entry');
      tools.append(active);
      btn(tools,T('Документ с почерками','Note with handwriting'),()=>{
        const row=selected;
        window.ArcticPortableNote.open({
          title:title.value.trim()||titleOf(ed),source,selected:row,
          load:()=>api('load',ref(row)),
          added:(note,openNow)=>run(async()=>{
            search.value='';clearTimeout(searchTimer);
            await catalogue(false,note.id);
            if(openNow)await switchTo(note,note,true);
            else m.message(T('Добавлена копия. Текущий документ сохранён на листе.','Copy added. The document on the page is unchanged.'));
          })
        });
      },'nl-portable');
    }
    const layout=el(m.body,'div','','nl-layout');
    const left=el(layout,'section','','nl-left');
    const search=input(left,T('Поиск по названию или тексту','Find by title or text'),'',
      {type:'search',id:'nl-find',maxLength:256,placeholder:T('Например, физика','For example, physics')});
    const roster=el(left,'div','','nl-roster');
    const count=el(roster,'output','','nl-count');
    count.setAttribute('aria-live','polite');
    const refresh=btn(roster,T('Обновить','Refresh'),()=>catalogue(),'nl-refresh');
    const list=el(left,'div','','nl-list');list.id='nl-list';
    const more=btn(left,T('Показать ещё','Load more'),()=>catalogue(true),'nl-more');
    more.hidden=true;
    const right=el(layout,'section','','nl-right');
    const empty=el(right,'div','','nl-empty');
    const emptyTitle=el(empty,'h3',T('Соберите здесь свои документы','Keep your projects here'));
    const emptyText=el(empty,'p',T('Задайте название и сохраните первую запись. Здесь появятся её лист и версии.',
                                 'Name and save your first note. Its page preview and versions will appear here.'));
    const detail=el(right,'article','','nl-detail');detail.hidden=true;
    const heading=el(detail,'h3');heading.id='nl-selected-title';
    const bar=el(detail,'div','','nl-versions');
    const versionLabel=el(bar,'label',T('Версия','Version'),'ast-field');
    const versions=el(versionLabel,'select');versions.id='nl-versions';
    const older=btn(bar,T('Ещё версии','Older versions'),()=>versionList(latest,true),'nl-older');older.hidden=true;
    const view=el(detail,'div','','nl-view');
    const figure=el(view,'figure');
    const img=el(figure,'img');img.id='nl-page';img.hidden=true;
    const caption=el(figure,'figcaption');
    const excerpt=el(view,'div','','nl-sample');
    const stats=el(excerpt,'p','','nl-stats');
    const sample=el(excerpt,'p','','nl-excerpt');sample.id='nl-excerpt';
    const actions=el(detail,'div','','nl-actions');
    const restore=btn(actions,T('Открыть','Open'),()=>prompt('load'),'nl-open');
    restore.classList.add('ast-primary');
    btn(actions,T('Копия','Make a copy'),()=>prompt('copy'),'nl-copy');
    const rename=btn(actions,T('Переименовать','Rename'),()=>prompt('rename'),'nl-rename');
    btn(actions,T('Скачать .kxplot','Download .kxplot'),()=>run(async()=>{
      const {project}=await api('load',ref(selected));
      const slug=selected.title.replace(/[\\/:*?"<>|]+/g,' ').replace(/[. ]+$/g,'').slice(0,80)||'Note';
      download(new Blob([JSON.stringify(project)],{type:'application/json'}),'Arctic '+slug+' v'+selected.version+'.kxplot');
    }),'nl-export');
    const confirm=el(detail,'section','','nl-confirm');confirm.hidden=true;
    const unavailable=el(m.footer,'span','','nl-warning');unavailable.hidden=true;
    const close=m.d.querySelector('header button');
    m.d.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
    m.d.addEventListener('close',()=>{clearTimeout(searchTimer);querySeq++;detailSeq++;previewSeq++;},{once:true});
    function sync(){
      separate.hidden=!linked;
      save.textContent=linked?T('Сохранить версию','Save version'):T('Сохранить запись','Save note');
      active.textContent=linked?T('Открыта версия ','Open version ')+linked.viewed+T(' из ',' of ')+linked.version+' · '+linked.title:
        T('На этом компьютере. Новые версии сохраняются по кнопке.','Stored on this computer. Use Save to add a version.');
      save.disabled=false;
    }
    async function run(fn){
      if(busy||!m.d.open)return;
      busy=true;close.disabled=true;m.body.inert=true;m.message(T('Подождите…','Working…'));
      try{
        if(ed.documentId!==source)throw trouble('identity');
        await fn();
      }catch(error){m.message(error.message,true);}
      finally{busy=false;close.disabled=false;m.body.inert=false;}
    }
    async function persist(update) {
      const name=title.value.trim();
      if(!name){title.focus();m.message(trouble('title').message,true);return;}
      await run(async()=>{
        window.splitWriter?.flush();
        await ed.flushCompilation();
        const {uiSettings,...project}=ed.exportProjectState();
        if(project.documentId!==source)throw trouble('identity');
        const fork=!!linked&&!update;
        const result=await api('save',{...(update?ref(linked):{}),project,fork,title:name,page:ed.activePageIdx,thumbnail:thumbnail(ed)});
        if(!fork)linked=remember(result.note);
        sync();title.value=linked.title;
        search.value='';clearTimeout(searchTimer);
        await catalogue(false,result.note.id);
        if(fork)m.message(T('Сохранено отдельно. Нажмите «Открыть», чтобы изменить новую запись.',
                            'Saved separately. Choose Open to edit the new note.'));
        else m.message(result.changed?T('Сохранена версия ','Saved version ')+linked.version+'.':T('Изменений нет.','No changes to save.'));
      });
    }
    async function switchTo(note,head,portable=false) {
      const saved=await api('load',ref(note));
      window.splitWriter?.flush();
      await ed.flushCompilation();
      const before=JSON.parse(JSON.stringify(ed.exportProjectState()));
      const {uiSettings,...project}=before;
      if(before.documentId!==source)throw trouble('identity');
      try{
        await window.documentTools.api('/api/document/history',{project,
          label:T('Перед открытием записи','Before opening note'),thumbnail:window.documentTools.thumb()});
      }catch{throw trouble('snapshot');}
      window.splitWriter?.flush();
      if(!documentsMatch(before,ed.exportProjectState()))throw trouble('identity');
      const oldPage=ed.activePageIdx;
      try{
        const tab=document.querySelector('#main-nav [data-tab="editor"]');
        if(!tab?.classList.contains('active'))tab?.click();
        ed.activePageIdx=saved.note.page;
        ed.importProjectState({...saved.project,uiSettings},false);
        ed.selectionStart=ed.selectionEnd=null;
        ed.caretIndex=0;
        ed.directInput?.setSelectionRange(0,0);
        ed.triggerRecompile();
        const compiled=await ed.flushCompilation();
        if(portable&&compiled===false)throw trouble('project');
      }catch{
        ed.activePageIdx=oldPage;
        ed.importProjectState(before,false);
        await ed.flushCompilation();
        throw trouble('project');
      }
      ed.history?.push(T('Открытие записи','Open note'),before);
      if(head.version===head.head)remember(head,note.version);
      else currentByDoc.delete(saved.project.documentId);
      await window.app.flushAutosave?.();m.d.close();
    }
    function prompt(kind) {
      const item=selected,head=latest;
      if(!item||!head)return;
      confirm.replaceChildren();confirm.hidden=false;actions.hidden=true;
      let field;
      if(kind==='load'){
        el(confirm,'p',T('Открыть «','Open “')+item.title+T('», версия ','”, version ')+item.version+'?');
        if(item.fontId&&![...document.querySelectorAll('#font-select option')].some(o=>o.value===item.fontId)){
          el(confirm,'p',T('Этого почерка нет в галерее. Для точного совпадения добавьте его перед открытием.',
                           'This handwriting is not in the gallery. Add it before opening for an exact match.'));
        }
        el(confirm,'p',T('Сначала сохраним снимок текущего документа в истории. Вернуться можно через Ctrl+Z.',
          'A recovery snapshot of your current project will be saved first. Use Ctrl+Z to return.'));
      }else{
        const name=kind==='copy'?item.title.slice(0,87)+T(' (копия)',' (copy)'):item.title;
        field=input(confirm,kind==='copy'?T('Название копии','Copy title'):T('Новое название','New title'),name,
          {type:'text',id:'nl-edit-title',maxLength:100,required:true});
      }
      const controls=el(confirm,'div','','nl-actions');
      btn(controls,T('Отмена','Cancel'),()=>{
        confirm.hidden=true;actions.hidden=false;
        m.d.querySelector('#nl-'+(kind==='load'?'open':kind))?.focus();
      },'nl-cancel');
      const ok=btn(controls,kind==='load'?T('Сохранить снимок и открыть','Save snapshot and open'):
        kind==='copy'?T('Создать копию','Create copy'):T('Переименовать','Rename'),async()=>{
        if(field&&!field.value.trim()){field.focus();m.message(trouble('title').message,true);return;}
        await run(async()=>{
          if(kind==='load'){await switchTo(item,head);return;}
          const result=await api(kind,{...ref(item),title:field.value.trim()});
          if(kind==='rename'&&linked?.id===item.id&&linked.key===item.key){
            linked=remember(result.note);title.value=linked.title;sync();
          }
          search.value='';clearTimeout(searchTimer);await catalogue(false,result.note.id);
          m.message(kind==='copy'?T('Копия сохранена. Открытый документ не изменён.','Copy saved. The current document is unchanged.'):
            T('Название сохранено.','Title saved.'));
        });
      },'nl-confirm');
      ok.classList.add('ast-primary');
      if(field)field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();ok.click();}};
      (field||ok).focus();field?.select();confirm.scrollIntoView({block:'nearest'});
    }
    let rows=[],allVersions=[];
    async function show(item) {
      const seq=++previewSeq;
      selected=null;confirm.hidden=actions.hidden=true;
      view.setAttribute('aria-busy','true');img.hidden=true;
      sample.textContent=caption.textContent=stats.textContent='';
      try{
        const data=await api('preview',ref(item));
        if(seq!==previewSeq||!m.d.open)return;
        selected=data.note;
        heading.textContent=selected.title;
        img.alt=T('Страница ','Page ')+(selected.page+1)+' · '+selected.title;
        if(data.thumbnail){
          img.src=data.thumbnail;img.hidden=false;
          caption.textContent=T('Лист ','Page ')+(selected.page+1);
        }else caption.textContent=T('Без миниатюры','No thumbnail');
        const dim=selected.width&&selected.height?selected.width+' × '+selected.height+T(' мм',' mm'):'';
        stats.textContent=[dim,selected.chars+T(' зн.',' characters'),
          T('Объектов ','Objects ')+selected.objects].filter(Boolean).join(' · ');
        sample.textContent=data.sample||T('В документе нет текста.','No body text.');
        rename.hidden=selected.version!==latest.head;
        actions.hidden=false;
      }catch(error){if(seq===previewSeq)m.message(error.message,true);}
      finally{if(seq===previewSeq)view.removeAttribute('aria-busy');}
    }
    async function versionList(item,append=false) {
      const seq=++detailSeq;
      if(!append){
        ++previewSeq;latest=item;selected=null;allVersions=[];loadedVersions=0;
        empty.hidden=true;detail.hidden=false;confirm.hidden=actions.hidden=true;
        heading.textContent=item.title;img.hidden=true;caption.textContent=sample.textContent=stats.textContent='';
        versions.replaceChildren();
        for(const row of list.children)row.setAttribute('aria-pressed',String(row.dataset.id===item.id));
      }
      versions.disabled=true;older.hidden=true;
      try{
        const data=await api('versions',{id:item.id,offset:loadedVersions});
        if(seq!==detailSeq||!m.d.open)return;
        if(!data.entries.length)throw trouble('missing');
        if(!append&&data.entries[0].key!==item.key)throw trouble('conflict');
        for(const record of data.entries){
          allVersions.push(record);
          versions.add(new Option('№ '+record.version+' · '+when(record.time),String(record.version)));
        }
        loadedVersions+=data.entries.length;
        older.hidden=loadedVersions>=data.count;
        versions.disabled=false;
        if(!append)await show(data.entries[0]);
        else versions.focus();
        if(data.unavailable&&seq===detailSeq){
          unavailable.hidden=false;
          unavailable.textContent=T('Недоступных версий ','Unavailable versions ')+data.unavailable;
        }
      }catch(error){if(seq===detailSeq)m.message(error.message,true);}
    }
    function appendRow(item) {
      const row=el(list,'button','','nl-entry');row.type='button';row.dataset.id=item.id;
      row.setAttribute('aria-pressed','false');
      const head=el(row,'span','','nl-entry-heading');
      el(head,'strong',item.title);
      if(item.id===linked?.id)el(head,'small',T('Открыта','Open'),'nl-tag');
      el(row,'span',item.excerpt||T('Без текста','No body text'),'nl-line');
      el(row,'small',when(item.time)+' · '+T('Версия ','Version ')+item.version);
      row.onclick=()=>{m.message();versionList(item);};
    }
    async function catalogue(append=false,prefer=null){
      const seq=++querySeq;
      if(!append){
        loaded=0;rows=[];++detailSeq;++previewSeq;selected=latest=null;
        confirm.hidden=detail.hidden=more.hidden=unavailable.hidden=empty.hidden=true;
        list.replaceChildren();list.scrollTop=0;count.textContent=T('Ищем…','Searching…');
      }
      list.setAttribute('aria-busy','true');
      try{
        const data=await api('list',{query:search.value,offset:loaded});
        if(seq!==querySeq||!m.d.open)return;
        rows.push(...data.entries);loaded+=data.entries.length;
        count.textContent=T('Записей ','Notes ')+data.count;
        for(const item of data.entries)appendRow(item);
        more.hidden=loaded>=data.count;
        if(data.unavailable){
          unavailable.hidden=false;
          unavailable.textContent=T('Недоступных версий ','Unavailable versions ')+data.unavailable;
        }
        if(!data.count){
          empty.hidden=false;
          emptyTitle.textContent=search.value?T('Ничего не найдено','No results'):T('Здесь будут ваши записи','Your notes will appear here');
          emptyText.textContent=search.value?T('Измените запрос или очистите поиск.','Try another search or clear the field.'):
            T('Введите название и сохраните первую запись. Здесь появятся её лист и версии.',
              'Name and save your first note. Its page preview and versions will appear here.');
        }else if(!append){
          const item=rows.find(n=>n.id===(prefer||linked?.id))||rows[0];
          await versionList(item);
        }
      }catch(error){
        if(seq===querySeq){count.textContent='';m.message(error.message,true);}
      }finally{if(seq===querySeq)list.removeAttribute('aria-busy');}
    }
    versions.onchange=()=>{
      const item=allVersions.find(v=>v.version===Number(versions.value));
      if(item)show(item);
    };
    search.oninput=()=>{
      clearTimeout(searchTimer);++querySeq;++detailSeq;++previewSeq;
      confirm.hidden=actions.hidden=true;
      searchTimer=setTimeout(()=>catalogue(),160);
    };
    search.onkeydown=e=>{
      if(e.key==='ArrowDown'){e.preventDefault();list.querySelector('button')?.focus();}
      if(e.key==='Enter'){e.preventDefault();clearTimeout(searchTimer);catalogue();}
    };
    title.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();save.click();}};
    list.onkeydown=e=>{
      if(!['ArrowDown','ArrowUp','Home','End'].includes(e.key))return;
      e.preventDefault();
      const next=e.key==='Home'?list.firstElementChild:e.key==='End'?list.lastElementChild:
        e.key==='ArrowDown'?e.target.nextElementSibling:e.target.previousElementSibling;
      next?.focus();next?.click();
    };
    m.message(T('Загружаем записи…','Loading notes…'));
    linked=await binding(ed);
    if(!m.d.open)return;
    if(linked)title.value=linked.title;
    sync();
    m.message();
    refresh.title=T('Перечитать библиотеку с диска','Read the library from disk again');
    await catalogue();
    if(m.d.open&&document.activeElement===close)(rows.length?search:title).focus({preventScroll:true});
  }
  register('notes',5,'Мои записи','My notes',
    'Проекты на этом компьютере, версии, копии и поиск по тексту',
    'Local projects, version history, copies and full-text search',open);
  window.ArcticNotes={open};
})();
