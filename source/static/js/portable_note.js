/* An explicit, local copy. Previews never enter the editor or the gallery. */
(()=>{
'use strict';
if(!window.arcticTools || window.PERO_EMBEDDED_WRITER || window.PERO_TEXT_DRAFT)return;
const {T,el,input,modal,select,download}=window.arcticTools;
const format=n=>Number(n).toLocaleString(document.documentElement.lang==='en'?'en':'ru');
const errors={
  invalid:['Не удалось проверить содержимое документа. Проверьте объекты и размеры листа.','Check the document content, objects and paper dimensions.'],
  format:['Выберите файл .arcticnote, сохранённый в Arctic.','Choose an .arcticnote file saved by Arctic.'],
  name:['Проверьте название документа и почерков.','Check the document and handwriting names.'],
  image:['Поддерживаются встроенные статичные PNG, JPEG, BMP, GIF и WebP. Проверьте изображения.','Check the embedded images. Static PNG, JPEG, BMP, GIF and WebP are supported.'],
  font:['Один из почерков повреждён или содержит неподдерживаемые формы. Проверьте его в конструкторе.','A handwriting contains damaged or unsupported letter forms. Check it in the builder.'],
  missing:['В галерее нет нужного почерка. Проверьте основной почерк, смесь и надписи по клеткам.','A handwriting is missing. Check the main handwriting, mix and lettering in cells.'],
  dependencies:['Список почерков не соответствует документу. Создайте копию заново.','The included handwriting does not match the document. Export a fresh copy.'],
  builtin:['Встроенный почерк отличается или отсутствует. Проверьте версии Arctic на обоих компьютерах.','A built-in handwriting differs or is missing. Check both versions of Arctic.'],
  license:['Проверьте сведения об авторстве и лицензии. Уберите приватные ссылки и пути к файлам.','Check attribution and licenses. Remove private links and local paths.'],
  drawing:['Этот тип редактируемой надписи пока не поддерживается.','This type of editable lettering is unsupported.'],
  layout:['Не удалось построить страницу. Проверьте размеры полей, разметку и объекты.','Could not render the page. Check margins, ruling and objects.'],
  large:['Проверьте лимиты. Файл до 60 МБ, один почерк до 16 МБ, изображение до 32 Мп.','Check the limits. Up to 60 MiB per file, 16 MiB per handwriting and 32 MP per image.'],
  expired:['Время просмотра истекло. Откройте копию заново.','Preview expired. Open your copy again.'],
  consent:['Подтвердите добавление копии.','Confirm that you want to add the copy.'],
  changed:['Список записей или почерков изменился. Обновите просмотр.','Notes or handwriting changed. Refresh the preview.'],
  storage:['Не удалось сохранить копию. Проверьте свободное место и доступ к библиотеке.','Could not save the copy. Check free space and library access.'],
  printing:['Дождитесь окончания печати, затем добавьте копию.','Wait for printing to finish before adding a copy.'],
  offline:['Нет ответа от Arctic. Проверьте библиотеку перед повторной попыткой.','No response from Arctic. Check My notes before trying again.']
};
const error=key=>new Error(T(...(errors[key]||errors.invalid)));
function button(root,id,text,run){
  const b=el(root,'button',text,'btn btn-sm btn-tool');
  b.type='button';b.id='pn-'+id;b.onclick=run;
  return b;
}
async function request(action,data){
  let response;
  try{
    response=await fetch('/api/portable-note?action='+action,{method:'POST',
      headers:{'Content-Type':'application/json'},cache:'no-store',
      body:data instanceof Blob?data:JSON.stringify(data)});
  }catch{throw error('offline');}
  if(response.ok&&action==='download')return response.blob();
  if(response.status===413)throw error('large');
  let result;
  try{result=await response.json();}catch{throw error('offline');}
  if(!response.ok||!result?.success)throw error(result?.code);
  return result;
}
const forget=ticket=>ticket&&request('cancel',{ticket}).catch(()=>{});
function heading(font){
  const tags=font.roles.map(k=>k==='primary'?T('Основной','Main'):k==='mix'?
    T('Смесь ','Mix ')+format(font.percent)+'%':T('В клетках','In cells'));
  return tags.join(' · ');
}
function fontItem(list,font,reading){
  const li=el(list,'li','','pn-font');
  const box=el(li,'div','','pn-font-name');
  el(box,'strong',font.name);
  el(box,'span',font.embedded?T('В файле','Included'):T('Встроенный','Built-in'),'pn-source');
  if(reading&&font.target&&font.target!==font.name){
    el(li,'p',T('Будет добавлен как «','Will be added as “')+font.target+T('»','”'),'pn-rename');
  }
  el(li,'small',heading(font)+' · '+T('Символов ','Characters ')+format(font.chars)+
     ' · '+T('Форм ','Forms ')+format(font.variants));
  if(!font.licenses.length)return;
  const details=el(li,'details');
  el(details,'summary',T('Авторство и лицензии','Credits and licenses'));
  for(const entry of font.licenses){
    const meta=el(details,'div','','pn-credits');
    const source=entry.source;
    const origin=source&&typeof source==='object'?
      Object.values(source).filter(Boolean).join('\n'):source;
    meta.tabIndex=0;
    meta.textContent=[entry.author,entry.copyright,entry.license,origin,entry.license_text].filter(Boolean).join('\n\n');
  }
}
function open({source,title,selected,load,added}){
  const ed=window.editor;
  if(!ed||!window.documentTools)return;
  const m=modal('ast-portable-note',T('Документ с почерками','Note with handwriting'));
  if(!m)return;
  const {d,body,footer,message}=m;
  const prevFocus=d.querySelector('header button');
  let active=null,reading=false,saving=false,progress=false,serial=0,file=null,expanded=false;
  const picker=el(body,'div','','pn-picker');
  const choices=[['sheet',T('Открытый документ','Current document')]];
  if(selected)choices.push(['library',T('Из записи «','From “')+selected.title+T('», версия ','”, version ')+selected.version]);
  const which=select(picker,T('Что перенести','What to transfer'),choices,'sheet');
  which.id='pn-source';
  const fileInput=el(picker,'input');
  fileInput.type='file';fileInput.id='pn-file';fileInput.accept='.arcticnote';
  fileInput.hidden=true;
  const choose=button(picker,'choose',T('Открыть файл .arcticnote','Open .arcticnote file'),()=>fileInput.click());
  const layout=el(body,'div','','pn-layout');layout.hidden=true;
  const preview=el(layout,'section','','pn-preview');
  const paper=el(preview,'div','','pn-paper');
  paper.id='pn-paper';
  const image=el(paper,'img');image.id='pn-page';
  const nav=el(preview,'div','','pn-nav');
  const prev=button(nav,'prev',T('Назад','Back'),()=>showPage(active.page-1));
  const index=el(nav,'output');
  index.id='pn-index';index.setAttribute('aria-live','polite');
  const next=button(nav,'next',T('Далее','Next'),()=>showPage(active.page+1));
  const zoom=button(nav,'zoom',T('Увеличить','Enlarge'),()=>expand(!expanded));
  zoom.setAttribute('aria-expanded','false');
  zoom.setAttribute('aria-controls','pn-paper');
  const info=el(layout,'section','','pn-info');
  const heading=el(info,'h3');heading.id='pn-title';
  const summary=el(info,'p','','pn-summary');
  const counts=el(info,'p','','pn-counts');
  const excerpt=el(info,'details','','pn-text');
  el(excerpt,'summary',T('Начало текста','Text preview'));
  const snippet=el(excerpt,'p');
  const missing=el(info,'p','','pn-missing');
  const list=el(info,'ul','','pn-list');
  const notice=el(body,'p','','pn-note');
  const confirmation=el(footer,'section','','pn-confirmation');
  confirmation.hidden=true;
  const consent=input(confirmation,T('Разрешаю добавить копию и почерки','Add a new copy and its handwriting'),false,
    {type:'checkbox',id:'pn-consent'});
  const launch=input(confirmation,T('Сразу открыть копию','Open the copy now'),true,
    {type:'checkbox',id:'pn-open'});
  const retry=button(footer,'retry',T('Обновить','Refresh'),()=>prepare(file));
  retry.hidden=true;
  const cancel=button(footer,'cancel',T('Отмена','Cancel'),()=>d.close());
  const apply=button(footer,'apply',T('Скачать копию','Download copy'),()=>commit());
  apply.classList.add('ast-primary');
  function expand(on){
    expanded=on;
    d.classList.toggle('pn-expanded',expanded);
    zoom.textContent=on?T('Свернуть','Collapse'):T('Увеличить','Enlarge');
    zoom.setAttribute('aria-expanded',String(on));
    paper.tabIndex=on?0:-1;
    paper.scrollLeft=paper.scrollTop=body.scrollTop=0;
    if(on)paper.focus({preventScroll:true});
    else if(d.open)zoom.focus({preventScroll:true});
  }
  function actionName(){
    return !reading?T('Скачать копию','Download copy'):launch.checked?
      T('Добавить и открыть','Add and open'):T('Добавить копию','Add copy');
  }
  function enable(){
    apply.disabled=!active||progress||saving||(reading&&!consent.checked);
    apply.textContent=actionName();
    prev.disabled=!active||progress||saving||active.page<=0;
    next.disabled=!active||progress||saving||active.page>=active.pages-1;
    prevFocus.disabled=cancel.disabled=saving;
    body.inert=confirmation.inert=saving;
    body.setAttribute('aria-busy',String(progress||saving));
  }
  function displayPage(data){
    active.page=data.page;
    image.src=data.image;
    paper.scrollTop=paper.scrollLeft=0;
    const position=T('Лист ','Page ')+format(data.page+1)+T(' из ',' of ')+format(data.pages);
    index.textContent=position; image.alt=active.name+' · '+position;
    missing.hidden=!data.missing;
    missing.textContent=data.missing?T('Нет символов на листе. Проверьте почерк для ','Missing on this page. Check handwriting for ')+data.missing:'';
  }
  function display(data){
    active=data;
    const n=data.fonts.filter(f=>f.embedded).length;
    heading.textContent=reading?data.target:data.name;
    summary.textContent=format(data.width)+' × '+format(data.height)+T(' мм',' mm')+
      ' · '+T('Знаков ','Characters ')+format(data.chars)+' · '+format(Math.max(1,Math.ceil((reading?file.size:data.size)/1024)))+T(' КБ',' KiB');
    const labels={images:T('Изображения','Images'),sketches:T('Эскизы','Sketches'),tables:T('Таблицы','Tables'),
      formulas:T('Формулы','Formulas'),graphs:T('Графики','Graphs'),code_blocks:T('Код','Code blocks')};
    counts.textContent=Object.entries(data.objects).filter(([,v])=>v).map(([k,v])=>labels[k]+' '+format(v)).join(' · ');
    counts.hidden=!counts.textContent;
    snippet.textContent=data.excerpt;
    excerpt.hidden=!data.excerpt;excerpt.open=false;
    list.replaceChildren();
    for(const font of data.fonts)fontItem(list,font,reading);
    notice.textContent=reading?
      T('В «Мои записи» добавится новая копия. Новых почерков в галерее будет ','A new copy will be saved in My notes. The gallery will gain ')+
      format(n)+T('. Существующие файлы сохранятся. Ctrl+Z вернёт предыдущий документ.',
        n===1?' entry. Your files stay intact. Ctrl+Z restores the previous document.':
          ' entries. Your files stay intact. Ctrl+Z restores the previous document.'):
      T('Копия содержит весь документ и полные наборы букв перечисленных личных почерков. Встроенные почерки сверяются при открытии. История, исходники обрезанных фото и настройки плоттера исключены.',
        'The copy includes this document and all letters of the listed personal handwriting. Built-ins are verified on import. History, uncropped originals and plotter settings are excluded.');
    if(reading&&data.target!==data.name)notice.textContent=T('Файл «','File “')+data.name+T('» получит имя «','” will be added as “')+
      data.target+T('». ','”. ')+notice.textContent;
    if(data.objects.images)notice.textContent+=T(' Подписи OCR переносятся штрихами, без текстов до замены.',
      ' OCR labels transfer as strokes, without the original text.');
    consent.checked=false;
    confirmation.hidden=!reading;
    layout.hidden=false;
    displayPage(data);
    message(reading?'':T('Личный почерк полностью доступен получателю.','Recipients can use all included handwriting.'));
    if(!reading&&!n)message(T('В документе только встроенные почерки.','The document only uses built-ins.'));
  }
  async function showPage(page){
    if(!active||progress||saving||page<0||page>=active.pages)return;
    const rev=serial;
    progress=true;enable();
    message(T('Строим страницу…','Rendering page…'));
    try{
      const data=await request('page',{ticket:active.ticket,page});
      if(rev!==serial||!d.open)return;
      displayPage(data);message();
    }catch(e){
      if(rev!==serial||!d.open)return;
      message(e.message,true);
      retry.hidden=false;
    }finally{if(rev===serial){progress=false;enable();}}
  }
  async function prepare(blob=null){
    if(saving||!d.open)return;
    const rev=++serial;
    if(expanded)expand(false);
    file=blob;reading=!!blob;
    forget(active?.ticket);active=null;
    progress=true;enable();
    retry.hidden=confirmation.hidden=layout.hidden=true;
    cancel.textContent=T('Отмена','Cancel');
    notice.textContent='';
    message(T('Проверяем содержимое и строим лист…','Checking contents and rendering a page…'));
    try{
      let pending;
      if(reading){
        if(!/\.arcticnote$/i.test(blob.name))throw error('format');
        if(blob.size>60*1024*1024)throw error('large');
        pending=request('inspect',blob);
      }else{
        let project,name;
        if(which.value==='library'){
          const saved=await load();
          project=saved.project;
          name=saved.note.title;
        }else{
          window.splitWriter?.flush();
          if(source!==ed.documentId)throw error('changed');
          project=ed.exportProjectState();name=title;
        }
        if(rev!==serial||!d.open)return;
        // Never send window state, device controls or an image's crop history.
        delete project.uiSettings;
        for(const img of project.images||[]){
          delete img.original_base64;delete img.original_geometry;delete img.original_ocr_layer;
          if(img.ocrLayer?.base64)img.base64=img.ocrLayer.base64;
        }
        pending=request('export',{title:name,project});
      }
      const result=await pending;
      if(rev!==serial||!d.open){forget(result.ticket);return;}
      display(result);
    }catch(e){
      if(rev!==serial||!d.open)return;
      message(e.message,true);
      retry.hidden=false;
    }finally{if(rev===serial){progress=false;enable();}}
  }
  async function commit(){
    if(!active||progress||saving||(reading&&!consent.checked))return;
    if(source!==ed.documentId){message(error('changed').message,true);return;}
    saving=true;enable();
    message(reading?T('Добавляем копию…','Adding a copy…'):T('Готовим файл…','Preparing file…'));
    try{
      const data=await request(reading?'commit':'download',{ticket:active.ticket,confirm:true});
      if(!reading){
        const safe=active.name.replace(/[\\/:*?"<>|]+/g,' ').replace(/[. ]+$/g,'').slice(0,82)||'Note';
        download(data,'Arctic '+safe+'.arcticnote');
        message(T('Файл подготовлен.','File prepared.'));
        cancel.textContent=T('Закрыть','Close');
        return;
      }
      active=null;
      await Promise.allSettled([
        window.app?.refreshFontList?.(),window.fontManager?.refreshFontList?.(),
        window.fontBuilder?.loadAvailableBaseFonts?.(false)
      ]);
      d.close();
      await added(data.note,launch.checked);
    }catch(e){
      message(e.message,true);
      if(reading){consent.checked=false;retry.hidden=false;}
    }finally{saving=false;enable();}
  }
  which.onchange=()=>prepare();
  fileInput.onchange=()=>{
    const blob=fileInput.files[0];fileInput.value='';
    if(!blob)return;
    which.selectedIndex=-1;
    const prior=which.querySelector('[value="file"]');
    if(prior)prior.remove();
    const row=new Option(blob.name,'file',false,true);
    row.disabled=true;
    which.add(row);
    which.value='file';
    prepare(blob);
  };
  consent.onchange=launch.onchange=enable;
  d.addEventListener('cancel',e=>{
    if(saving||expanded)e.preventDefault();
    if(expanded&&!saving)expand(false);
  });
  d.addEventListener('close',()=>{++serial;forget(active?.ticket);active=file=null;},{once:true});
  choose.focus({preventScroll:true});
  prepare();
}
window.ArcticPortableNote={open};
})();
