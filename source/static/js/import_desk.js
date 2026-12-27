/* One file router for the document view, text pane and its embedded editor.
 * Read only the files and plain text explicitly provided by a paste/drop event. */
(()=>{
'use strict';
const {T,id,el,btn,input,modal,register}=window.arcticTools;
const host=()=>window.PERO_EMBEDDED_WRITER?window.parent:window;
const vector=/\.(svg|dxf|gcode|nc|tap|ngc)$/i;
const cells=/\.(tsv|xlsx|csv|ods)$/i;
const bitmap=/\.(png|jpe?g|bmp|tiff?|webp|gif)$/i;
const accept='.docx,.pdf,.txt,.md,.markdown,.xlsx,.ods,.csv,.tsv,.png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp,.gif,.dxf,.svg,.gcode,.nc,.tap,.ngc';
const sheet=name=>accept.split(',').includes('.'+name.split('.').pop().toLowerCase());
// A drop may reach the canvas before the split editor and its dialogs finish starting.
async function ready(run){
  const until=performance.now()+8000;
  while(!window.documentTools||!window.writingTools||!window.editor?.fontId){
    if(performance.now()>until){
      alert(T('Редактор ещё загружается. Повторите вставку.','The editor is starting. Try pasting again.'));
      return;
    }
    await new Promise(resolve=>setTimeout(resolve,35));
  }
  await window.app?.sessionReady;
  return run();
}
function localFile(file){
  // The text pane is another realm. Blob checks in image readers expect this window.
  return file instanceof File?file:new File([file],file.name,{type:file.type,lastModified:file.lastModified});
}
function focusEditor(){
  if(!document.querySelector('#main-nav [data-tab="editor"].active'))document.querySelector('#main-nav [data-tab="editor"]')?.click();
  if(window.splitWriter?.enabled)window.splitWriter.flush();
  return window.editor;
}
function panel(title,subtitle){
  const m=modal('incoming-source',title);
  if(!m)return;
  if(subtitle)el(m.body,'p',subtitle,'inc-source');
  const box=el(m.body,'div','','inc-choices');
  btn(m.footer,T('Отмена','Cancel'),()=>m.d.close(),'inc-dismiss');
  function option(key,title,hint,action){
    const button=btn(box,title,async()=>{
      m.d.close();
      try{await action();}catch(e){alert(e.message);}
    },'inc-'+key);
    el(button,'small',hint);
    return button;
  }
  return {m,box,option};
}
function clipboard(text,file,selection){
  const ed=focusEditor();
  const before=ed.text;
  const p=panel(T('Вставить данные','Paste data'));
  if(!p)return;
  const preview=el(p.m.body,'div','','inc-sample');
  p.box.before(preview);
  const table=el(preview,'table');
  table.ariaLabel=T('Начало таблицы','First table rows');
  text.trimEnd().split(/\r\n|\r|\n/,4).forEach(line=>{
    const row=el(table,'tr');
    line.split('\t',5).forEach(value=>el(row,'td',value.slice(0,55)));
  });
  const primary=p.option('cells',T('Редактируемая таблица','Editable table'),
    T('Разделить по ячейкам и выбрать размер на листе','Split into cells and choose size on the page'),
    ()=>window.TableStudio.open(ed,null,new File([text],'Cells.tsv',{type:'text/tab-separated-values'})));
  p.option('text',T('Обычный текст','Plain text'),T('Сохранить табуляцию и переносы строк','Preserve tabs and line breaks'),()=>{
    if(ed.text!==before)throw Error(T('Текст изменился. Вставьте ещё раз.','The document changed. Paste again.'));
    const {a,b}=selection;
    const value=text.replace(/\r\n?/g,'\n');
    const changed=window.writingModel.revise(ed.text,ed.realism.paragraph_styles||[],[{a,b,value}]);
    window.writingTools.commit(changed,a+value.length,a+value.length);
  });
  if(file&&bitmap.test(file.name))p.option('picture',T('Изображение','Picture'),T('Вставить снимок выделенных ячеек','Insert a picture of the copied cells'),
    ()=>window.PhotoStudio.open(localFile(file)));
  primary.focus();
}
// Word styles and objects are staged without changing the open document.
// Image anchors and table positions use the selected handwriting, grid and margins.
async function formattedWord(file,{includeImages=true,silent=false,keepWordStyles=true}={}) {
  const ed=focusEditor();
  const prior={text:ed.text,id:ed.documentId,page:ed.activePageIdx,
               images:ed.images,tables:ed.tables};
  const title=keepWordStyles?T('Оформление Word','Word formatting'):T('Импорт Word','Import Word document');
  const m=silent?null:modal('word-import-review',title);
  if(!silent&&!m)return false;
  const abort=new AbortController();
  if(m){
    m.d.addEventListener('close',()=>abort.abort(),{once:true});
    btn(m.footer,T('Отмена','Cancel'),()=>m.d.close(),'wfi-cancel');
    el(m.body,'p',file.name,'inc-source');
    m.message(T('Читаю абзацы…','Reading paragraphs…'));
  }
  const done=()=>!!m&&!m.d.open;
  const unchanged=()=>ed.text===prior.text&&ed.documentId===prior.id&&ed.activePageIdx===prior.page&&
    ed.images===prior.images&&ed.tables===prior.tables;
  try {
    const form=new FormData();
    form.append('file',file);
    const response=await fetch('/api/upload-document?word_styles=1',{method:'POST',body:form,signal:abort.signal});
    const data=await response.json();
    if(done())return false;
    if(!response.ok||!data.success||!Array.isArray(data.paragraph_styles))
      throw Error(data.error||T('Проверьте файл DOCX.','Check the DOCX file.'));
    const photos=includeImages?data.images:[];
    if(!data.text&&!photos.length&&!data.tables.length)
      throw Error(T('Выберите картинки или другой документ.','Include pictures or choose another document.'));
    const text=data.text||ed.text;
    // Both choices share a transaction and the structural anchors. Only the
    // optional typography is removed when importing without Word formatting.
    const styles=!data.text?(ed.realism.paragraph_styles||[]):keepWordStyles?data.paragraph_styles:
      data.paragraph_styles.map(s=>s.page_break_before?{page_break_before:true}:{});
    const base=ed.buildCompilePayload();
    const first=data.text?0:ed.activePageIdx;
    const stage=Object.assign(Object.create(ed),{
      history:null,images:[...ed.images],tables:[...ed.tables],text,
      activePageIdx:first,updateImageControlsUI(){},render(){},
      realism:{...base.realism,paragraph_styles:styles,ink_ids:window.InkIdentity?.preview(ed,text)},
      buildCompilePayload(){
        return {...base,text:{...base.text,content:this.text},realism:this.realism,active_page_idx:first,
                tables:this.tables,
                images:this.images.map(im=>({x:im.x,y:im.y,page:this.imagePage(im),width:im.width,
                         height:im.height,wrap:im.wrap,wrap_margin:im.wrap_margin}))};
      }
    });
    let count=0,failed=0,last={page:first,y:ed.marginTop};
    const notices=new Set(),pending=[];
    const blocks=[
      ...data.tables.map(t=>({t,order:t.word_anchor?.order??Infinity})),
      ...photos.map(p=>({p,order:p.word?.order??Infinity}))
    ].sort((a,b)=>a.order-b.order);
    async function pictures(){
      if(!pending.length)return;
      const records=pending.splice(0).map(photo=>({...photo,
        base64:photo.base64||photos[photo.source_index]?.base64,
        word:photo.word?{...photo.word,page:Math.max(photo.word.page||0,last.page-first)}:undefined
      }));
      const result=await window.PictureSpaces.importWord(stage,records,first);
      failed+=result.failed;
      if(result.notice)notices.add(result.notice);
      if(result.loaded){
        const back=stage.images.at(-1);
        last={page:back.page,y:back.y+back.height+4};
      }
    }
    for(const entry of blocks){
      if(done())return false;
      if(entry.p){pending.push(entry.p);continue;}
      await pictures();
      if(done())return false;
      m?.message(T('Размещаю таблицу ','Placing table ')+(++count)+' / '+data.tables.length);
      const ref=entry.t.word_anchor;
      const flow={page:Math.max(first+(ref?.page||0),last.page),y:ed.marginTop,keepAnchor:!!data.text};
      if(last.page===flow.page)flow.y=last.y;
      if(ref?.offset&&text){
        const payload=stage.buildCompilePayload();
        const layout=await window.documentTools.api('/api/compile-document',{
          ...payload,view_only:true,picture_anchors:true,editor_response:true});
        const anchor=layout.lines?.findLast(line=>line[0]<ref.offset);
        if(anchor&&anchor[2]>=flow.page){
          if(anchor[2]>flow.page){flow.page=anchor[2];flow.y=ed.marginTop;}
          // Leave enough room below the baseline for descenders and the table wrap margin.
          flow.y=Math.max(flow.y,anchor[3]+Math.max(4,anchor[4]*.65));
        }
      }
      await window.TableStudio.importWord(stage,[entry.t],flow.page,flow);
      last=flow;
    }
    await pictures();
    if(done())return false;
    if(!data.text&&!data.tables.length&&stage.images.length===ed.images.length)
      throw Error(T('Нет доступных картинок Word.','No readable Word pictures.'));
    if(failed)notices.add(T('Пропущено нечитаемых картинок: ','Unreadable pictures skipped: ')+failed);
    const apply=()=>{
      if(!unchanged()){
        const notice=T('Документ изменён. Откройте файл заново.','The document changed. Open the file again.');
        if(m){m.message(notice,true);return false;}
        throw Error(notice);
      }
      ed.history?.push(title);
      ed.images=stage.images;
      ed.tables=stage.tables;
      ed._tablePageIndex=null;
      if(data.text) {
        ed.text=ed._paragraphStyleText=text;
        ed.realism.paragraph_styles=styles;
        window.InkIdentity?.restore(ed,stage.realism.ink_ids);
        ed.caretIndex=0;
        ed.selectionStart=ed.selectionEnd=null;
        ed.activePageIdx=0;
        for(const target of [ed.textInput,ed.directInput])if(target){
          target.value=text;
          target.setSelectionRange(0,0);
        }
        ed.hideCaret();
        ed.updateTextStats();
      }
      ed.triggerRecompile();
      window.splitWriter?.flush();
      m?.d.close();
      return true;
    };
    if(!m)return apply();
    m.message();
    const lines=data.text?data.text.split('\n'):[];
    const totals=[
      [T('Абзацы','Paragraphs'),lines.length],
      [T('Таблицы','Tables'),stage.tables.length-ed.tables.length],
      [T('Рисунки','Pictures'),stage.images.length-ed.images.length],
      [T('Формулы','Equations'),data.formula_count],
      [T('Разрывы страниц','Page breaks'),data.paragraph_styles.filter(s=>s.page_break_before).length]
    ];
    const counts=el(m.body,'dl','','wfi-counts');
    for(const [name,total] of totals)if(total){
      const metric=el(counts,'div');
      el(metric,'dt',name);el(metric,'dd',String(total));
    }
    if(lines.length||blocks.length){
      const view=el(m.body,'section','','wfi-view');
      view.setAttribute('aria-label',T('Фрагмент документа','Document excerpt'));
      view.tabIndex=0;
      const sampleBlocks=blocks.slice(0,3);
      function showObjects(offset){
        while(sampleBlocks.length) {
          const next=sampleBlocks[0];
          if((next.t?.word_anchor?.offset??next.p?.word?.offset??Infinity)>offset)break;
          sampleBlocks.shift();
          if(next.t)window.WordDraft?.tableExcerpt?.(view,next.t);
          else {
            const src=next.p.base64||photos[next.p.source_index]?.base64;
            if(src?.length<=2500000&&/^data:image\/(?:png|jpe?g|gif|webp|bmp);base64,/i.test(src)){
              const img=el(view,'img');
              img.alt=T('Рисунок Word','Word picture');
              img.src=src;
            }
          }
        }
      }
      function append(parent,value){
        if(!data.formula_count)return parent.append(value);
        // Only the excerpt hides equation markers. Keep source offsets in the editor.
        let last=0;
        for(const match of value.matchAll(/(\${1,2})([^$\n]+?)\1/g)){
          parent.append(value.slice(last,match.index));
          el(parent,'span',match[2],'wfi-math');
          last=match.index+match[0].length;
        }
        parent.append(value.slice(last));
      }
      let offset=0,shown=0;
      for(let i=0;i<lines.length&&shown<5;i++) {
        const source=lines[i];
        showObjects(offset);
        offset+=source.length+1;
        if(!source.trim())continue;
        shown++;
        const style=styles[i]||{},p=el(view,'p');
        p.style.textAlign=['right','center','justify'].includes(style.align)?style.align:'left';
        p.style.textIndent=Math.min(48,(style.first_line_indent||0)*2)+'px';
        if(style.page_break_before)p.classList.add('wfi-break');
        if(style.quote_line)p.classList.add('wfi-quote');
        const s=source.slice(0,160);
        let cursor=0;
        for(const run of style.inline_runs||[]){
          if(run.start>=s.length)break;
          append(p,s.slice(cursor,run.start));
          const span=el(p,'span');
          append(span,s.slice(run.start,run.end));
          if(run.bold)span.style.fontWeight='700';
          if(run.italic)span.style.fontStyle='italic';
          if(run.scale)span.style.fontSize=run.scale+'em';
          span.style.textDecorationLine=[run.wavy||run.underline?'underline':'',run.strike?'line-through':''].join(' ').trim();
          if(run.wavy)span.style.textDecorationStyle='wavy';
          cursor=run.end;
        }
        append(p,s.slice(cursor)+(source.length>s.length?'…':''));
      }
      showObjects(offset>=text.length||!lines.length?Infinity:offset);
      if(!view.childElementCount)view.remove();
    }
    el(m.body,'p',T('На листе используется текущий почерк. Переносы строк зависят от его размера и полей.',
       'The page uses your current handwriting. Its size and margins determine the line breaks.'),'wfi-note');
    if(prior.text&&data.text)el(m.body,'p',T('Текст будет заменён. Отменить импорт можно через Ctrl+Z.',
      'Text will be replaced. Use Ctrl+Z to undo this import.'),'wfi-note');
    for(const note of notices)el(m.body,'p',note,'wfi-note');
    const accept=btn(m.footer,T('На лист','Apply to page'),apply,'wfi-apply');
    accept.classList.add('ast-primary');
    accept.focus({preventScroll:true});
    return true;
  }catch(error){
    if(done())return false;
    if(!m)throw error;
    m.message(error.message||T('Проверьте документ.','Check the document.'),true);
    return false;
  }
}

function receive(original,place){
  const ed=focusEditor(),file=localFile(original);
  const name=file.name;
  if(!sheet(name)){
    const info=panel(T('Формат не поддерживается','Unsupported format'),name);
    if(info)info.m.message(T('Поддерживаются ','Supported formats ')+accept.replaceAll(',.',', '),true);
    return;
  }
  if(cells.test(name))return window.TableStudio.open(ed,null,file);
  if(vector.test(name))return window.sheetStudio.vectors(false,file);
  const photo=bitmap.test(name),pdf=/\.pdf$/i.test(name),word=/\.docx$/i.test(name),md=/\.(md|markdown)$/i.test(name);
  if(photo&&place&&/\.(png|webp|jpe?g|bmp|gif)$/i.test(name)){
    return ed.addImageFromFile(file,place.x,place.y);
  }
  const p=panel(T('Как открыть файл','Open file as'),name);
  if(!p)return;
  const {m,box,option}=p;
  let pictures;
  if(pdf||word){
    const options=el(m.body,'div','','inc-option');
    box.before(options);
    pictures=input(options,T('Добавить картинки из документа','Include embedded pictures'),true,{type:'checkbox',id:'inc-pics'});
  }
  if(!photo){
    const replace=ed.text?T('Заменить текущий текст. Изменение можно отменить.','Replace the current text. You can undo this.'):
      T('Заполнить лист выбранным почерком','Write with the selected handwriting');
    if(md)option('markdown',T('Текст с разметкой Markdown','Markdown document'),replace,async()=>{
      if(await ed.uploadDocument(file,{silent:true})){
        await ed.flushCompilation();
        window.writingTools.select(0,ed.text.length);
        window.writingTools.transform('markdown');
      }
    });
    if(word)option('formatted',T('С оформлением Word','Keep Word formatting'),
      T('Сохранить отступы, выделение, выравнивание и разрывы страниц. Таблицы по ходу текста.',
        'Keep indents, emphasis, alignment and page breaks. Place tables in reading order.'),
      ()=>ed.uploadDocument(file,{keepWordStyles:true,includeImages:pictures?.checked!==false}));
    if(word)option('document',T('Без оформления Word','Without Word formatting'),
      T('Оставить таблицы, формулы и разрывы страниц. Использовать оформление листа.',
        'Keep tables, equations and page breaks. Use the current page style.'),
      ()=>formattedWord(file,{keepWordStyles:false,includeImages:pictures?.checked!==false}));
    else option('document',T('Текст документа','Document text'),
      replace,()=>ed.uploadDocument(file,{includeImages:pictures?.checked!==false}));
  }
  if(photo)option('photo',T('Рисунок или фото','Illustration or photo'),
    T('Подобрать штрихи, обрезать и вписать в лист','Choose strokes, crop and fit to the page'),()=>window.PhotoStudio.open(file));
  if(pdf)option('vector',T('Чертёж в масштабе','Scale drawing'),
    T('Перенести векторные линии в миллиметрах','Use vector strokes in millimetres'),()=>window.sheetStudio.vectors(false,file));
  if(photo||pdf){
    option('read',T('Распознать текст','Read text'),
      T('Проверить и вставить в позицию курсора','Review and insert at the caret'),()=>window.sheetStudio.ocr(file));
    option('table',T('Таблица или бланк','Table or form'),
      T('Найти границы и отредактировать ячейки','Detect grid lines and edit cells'),()=>window.TableStudio.open(ed,null,file));
  }
  box.querySelector('button')?.focus();
}
function choose(files,place){
  if(files.length===1)return receive(files[0],place);
  const p=panel(T('Выберите один файл','Choose a file'),T('Каждый файл открывается отдельно.','Each file opens separately.'));
  if(!p)return;
  files.forEach((f,i)=>p.option('file-'+i,f.name,Math.ceil(f.size/1024)+' KB',()=>receive(f,place)));
}
function active(ev){
  const top=host();
  if(!top.editor||!top.arcticImport||!top.document.querySelector('#main-nav [data-tab="editor"].active'))return false;
  return !ev.defaultPrevented&&!ev.target.closest?.('dialog,#image-drop-zone,[contenteditable="true"]')&&
    !document.querySelector('dialog[open]')&&!top.document.querySelector('dialog[open]');
}
function carried(d){return d?.types?.includes('Files');}
document.addEventListener('dragover',e=>{
  if(!carried(e.dataTransfer)||!active(e))return;
  e.preventDefault();e.dataTransfer.dropEffect='copy';
},true);
document.addEventListener('drop',ev=>{
  if(!ev.dataTransfer?.files?.length||!active(ev))return;
  ev.preventDefault();ev.stopImmediatePropagation();
  const ed=window.editor;
  let point;
  if(ev.target===ed.canvas){
    const b=ed.canvas.getBoundingClientRect(),r=ed.showRuler?ed.rulerSize:0,scale=ed.scale*ed.zoomFactor;
    const x=(ev.clientX-b.left-r)/scale,y=(ev.clientY-b.top-r)/scale;
    if(x>=0&&y>=0&&x<=ed.pageWidth&&y<=ed.pageHeight)point={x,y};
  }
  host().arcticImport.choose([...ev.dataTransfer.files],point);
},true);
document.addEventListener('paste',ev=>{
  if(!ev.clipboardData||!active(ev))return;
  const local=window.editor,target=ev.target;
  const inText=target===local.textInput||target===local.directInput;
  if(!inText&&target!==document.body&&target!==local.canvas&&!target.closest?.('#canvas-viewport'))return;
  const data=ev.clipboardData,text=data.getData('text/plain')||'',file=data.files?.[0];
  const rows=text.replace(/[\r\n]+$/,'').split(/\r\n?|\n/,2);
  const columns=text.includes('\t')&&(rows.length>1&&rows.every(r=>/\S[^\t]*\t/.test(r))||
    /<table\b/i.test(data.getData('text/html')||''));
  if(!columns&&(!file||!sheet(file.name)))return;
  ev.preventDefault();ev.stopImmediatePropagation();
  const top=host();
  if(columns){
    const selection=inText?{a:target.selectionStart,b:target.selectionEnd}:top.writingTools?.range()||{a:0,b:0};
    top.arcticImport.clipboard(text,file,selection);
  }else top.arcticImport.choose([...data.files]);
},true);
if(window.PERO_EMBEDDED_WRITER)return;
window.arcticImport={accept,receive:(...args)=>ready(()=>receive(...args)),formattedWord,
  clipboard:(...args)=>ready(()=>clipboard(...args)),choose:(...args)=>ready(()=>choose(...args))};
register('import',0,'Открыть файл','Open a file','Документ, разметка, таблица, скан или чертёж','Document, Markdown, spreadsheet, scan or drawing',()=>{
  const picker=document.createElement('input');picker.type='file';picker.accept=accept;
  picker.onchange=()=>{if(picker.files.length)choose([...picker.files]);};
  picker.click();
});
})();
