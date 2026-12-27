/* File exchange is local. Preview and commit are separate requests. */
(()=>{
'use strict';
const {T,el,input,select,modal,register,download}=window.arcticTools;
const n=x=>Number(x).toLocaleString(document.documentElement.lang==='en'?'en':'ru');
const info=()=>T('Изменения не затронут документ и исходный почерк.',
                 'The document and original handwriting stay unchanged.');
const localName=(base,sep)=>/^Arctic\b/i.test(base)?base:'Arctic'+sep+(base||'style');
const invalid=()=>T('Выберите файл .gfont, .strokefont или .json.',
                    'Choose a .gfont, .strokefont or .json file.');
function button(root,id,text,run){
  const b=el(root,'button',text,'btn btn-sm btn-tool');
  b.id='afx-'+id;b.type='button';b.onclick=run;
  return b;
}
async function request(body,signal){
  const res=await fetch('/api/font-exchange',{method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({...body,lang:document.documentElement.lang}),signal});
  if(res.ok&&body.action==='download')return res.blob();
  const data=await res.json();
  if(!res.ok||!data.success)throw Error(data.error||invalid());
  return data;
}
function asData(file){
  return new Promise((ok,fail)=>{
    const reader=new FileReader();
    reader.onload=()=>ok(reader.result.split(',')[1]);
    reader.onerror=()=>fail(Error(T('Не удалось прочитать файл.','Could not read the file.')));
    reader.readAsDataURL(file);
  });
}

function draw(root,item,cap,showSlots){
  const tile=el(root,'div','','afx-glyph');
  const label=el(tile,'span',item.ch);label.dir='auto';
  if(showSlots)el(tile,'small',T('вар. ','var. ')+item.slot);
  const c=el(tile,'canvas');c.width=200;c.height=158;c.setAttribute('aria-hidden','true');
  let x0=0,x1=cap*.25,y0=-cap*.36,y1=cap*1.14;
  for(const line of item.lines)for(const [x,y] of line){
    x0=Math.min(x,x0);x1=Math.max(x,x1);y0=Math.min(y,y0);y1=Math.max(y,y1);
  }
  const scale=Math.min(172/(x1-x0),138/(y1-y0));
  const baseline=79+scale*(y1+y0)/2;
  const ctx=c.getContext('2d');
  ctx.lineWidth=2;
  for(const [color,y] of [['#d0deec',baseline-cap*scale],['#6fae8a',baseline]]){
    ctx.strokeStyle=color;ctx.beginPath();ctx.moveTo(5,y);ctx.lineTo(195,y);ctx.stroke();
  }
  ctx.translate(100-scale*(x1+x0)/2,baseline);ctx.scale(scale,-scale);
  ctx.strokeStyle='#174484';ctx.lineCap=ctx.lineJoin='round';ctx.lineWidth=3.5/scale;
  ctx.beginPath();
  for(const path of item.lines){
    ctx.moveTo(...path[0]);
    for(let i=1;i<path.length;i++)ctx.lineTo(...path[i]);
    if(path.length===1)ctx.lineTo(path[0][0]+.1/scale,path[0][1]);
  }
  ctx.stroke();
}

function warnings(root,stats,importing){
  root.replaceChildren();
  const say=text=>el(root,'li',text);
  if(stats.missing){
    const missing=Array.from(stats.missing);
    say(T('Нет в файле или недоступны для формата · ','Missing or unavailable in this format · ')+
        missing.slice(0,40).join(' ')+(missing.length>40?'…':''));
  }
  if(stats.bmp)say(T('GFont пропустит знаки за пределами U+FFFF · ',
    'GFont omits characters beyond U+FFFF · ')+n(stats.bmp));
  if(stats.limited)say(T('Из-за лимита в 512 вариантов на знак или 500 000 точек пропущено форм · ',
    'Forms skipped at the 512 forms per character or 500,000 point limit · ')+n(stats.limited));
  if(stats.extra&&!importing)say(T('Другие варианты останутся в Arctic · ',
    'Other variants stay in Arctic · ')+n(stats.extra));
  if(stats.fallback)say(T('Где выбранного варианта нет, берём первый доступный · ',
    'First available form used where the selected variant is missing · ')+n(stats.fallback));
  if(stats.skipped)say(T('Пустые и служебные символы пропущены · ',
    'Empty and control characters skipped · ')+n(stats.skipped));
  if(stats.pen)say(T('Давление пера и время штрихов не переносятся.',
    'Pen pressure and stroke timing are omitted.'));
  if(stats.estimate)say(T('В файле нет заглавных букв. Проверьте нижнюю линию и при необходимости сдвиньте буквы.',
    'No uppercase reference was found. Check the baseline and adjust the vertical offset if needed.'));
  root.hidden=!root.children.length;
}

function open(){
  const m=modal('afx-dialog',T('Обмен GFont','GFont exchange'));
  if(!m)return;
  const {d,body,footer,message}=m;
  let importing=false,pending=null,requestId=0,timer,controller,busy=false;
  const nav=el(body,'nav','','afx-nav');
  nav.setAttribute('aria-label',T('Направление обмена','Exchange direction'));
  const toFile=button(nav,'export',T('Сохранить в файл','Export to file'),()=>mode(false));
  const fromFile=button(nav,'import',T('Добавить из файла','Import from file'),()=>mode(true));
  const layout=el(body,'div','','afx-layout');
  const controls=el(layout,'section','','afx-settings');
  const outBox=el(controls,'div','','afx-fields');
  const source=select(outBox,T('Почерк','Handwriting'),[['',T('Загрузка…','Loading…')]],'');
  source.id='afx-source';source.disabled=true;
  const format=select(outBox,T('Формат файла','File format'),[
    ['gfont','GFont · GrafiX / OpenHand'],['strokefont','StrokeFont · VecScribe']
  ],'gfont');
  format.id='afx-format';
  const variant=select(outBox,T('Вариант буквы','Letter variant'),
      [['1',T('Первый','First')],['2',T('Второй','Second')],['3',T('Третий','Third')]],'1');
  variant.id='afx-variant';
  const formatNote=el(outBox,'p','','afx-hint');
  const inBox=el(controls,'div','','afx-fields');
  const fileBox=el(inBox,'label',T('Файл с почерком','Handwriting file'),'ast-field');
  const picker=el(fileBox,'span','','afx-picker');
  el(picker,'span',T('Выбрать файл','Choose file'),'afx-pick');
  const filename=el(picker,'span',T('Не выбран','No file selected'),'afx-filename');
  const file=el(picker,'input');
  file.type='file';file.accept='.gfont,.strokefont,.json';file.id='afx-file';
  file.setAttribute('aria-label',T('Выбрать файл с почерком','Choose handwriting file'));
  el(inBox,'p',T('GFont или StrokeFont JSON. До 16 МБ.','GFont or StrokeFont JSON. Up to 16 MB.'),'afx-hint');
  const name=input(inBox,T('Название в галерее','Gallery name'),'',
    {id:'afx-name',maxLength:80,required:true,placeholder:T('Мой почерк','My handwriting')});
  const shift=input(inBox,T('Сдвиг букв вверх','Vertical offset'),'0',
    {id:'afx-shift',min:-15,max:15,step:.5});
  el(inBox,'p',T('Один шаг равен 2,5% высоты заглавной буквы. Минус опускает буквы ниже.',
    'Each step is 2.5% of a capital letter. Negative values move letters down.'),'afx-hint');
  const charsBox=el(controls,'label',T('Какие знаки перенести','Characters to include'),'ast-field');
  const chars=el(charsBox,'textarea');chars.rows=3;chars.maxLength=50000;
  chars.id='afx-characters';chars.placeholder=T('Пусто = все символы','Leave blank for all characters');chars.spellcheck=false;
  el(controls,'p',T('Вставьте текст, чтобы взять только его знаки. Повторы и пробелы пропускаются.',
                    'Paste text to use only its characters. Duplicates and spaces are skipped.'),'afx-hint');
  const retry=button(controls,'retry',T('Обновить образец','Refresh preview'),()=>schedule());
  el(controls,'p',info(),'afx-hint');
  const review=el(layout,'section','','afx-review');
  const status=el(review,'h3');status.setAttribute('role','status');status.id='afx-summary';
  const details=el(review,'p','','afx-hint');
  const notes=el(review,'ul','','afx-warnings');notes.hidden=true;
  const tiles=el(review,'div','','afx-grid');
  const close=button(footer,'close',T('Закрыть','Close'),()=>d.close());
  const save=button(footer,'save','',commit);save.classList.add('ast-primary');
  const x=d.querySelector('header button');
  for(const field of d.querySelectorAll('input,textarea,select')){
    field.name=field.id;field.autocomplete='off';
  }
  const styleFile=()=>file.files?.[0];
  const kind=()=>importing?(/\.gfont$/i.test(styleFile()?.name||'')?'gfont':'strokefont'):format.value;
  function enable(){
    save.disabled=!pending||busy||importing&&!name.value.trim();
  }
  function mode(value){
    if(busy)return;
    importing=value;
    toFile.setAttribute('aria-pressed',String(!value));
    fromFile.setAttribute('aria-pressed',String(value));
    inBox.hidden=!value;outBox.hidden=value;
    schedule();body.scrollTop=0;
  }
  function schedule(delay=0){
    if(busy)return;
    clearTimeout(timer);controller?.abort();requestId++;
    message();pending=null;enable();retry.hidden=true;
    save.textContent=importing?T('Добавить почерк','Add style'):T('Скачать .','Download .')+format.value;
    variant.parentElement.hidden=format.value==='gfont';
    formatNote.textContent=format.value==='gfont'?T(
      'До 512 форм буквы с подсказками о положении в слове. Простые редакторы видят первую форму.',
      'Up to 512 forms per character with word position hints. Basic readers see the first form.'):
      T('Один вариант на символ. Если его нет, берём первый доступный.',
        'One form per character. If unavailable, the first available form is used.');
    notes.hidden=true;details.textContent='';tiles.replaceChildren();
    review.setAttribute('aria-busy','false');
    if(importing&&!styleFile()){
      status.textContent=T('Выберите файл с почерком','Choose a handwriting file');
      details.textContent=T('Перед добавлением вы увидите буквы, линию письма и число вариантов.',
        'Preview letter shapes, baselines and variant counts before importing.');
      return;
    }
    status.textContent=T('Готовим образец…','Preparing a sample…');
    if(!importing&&source.disabled)return;
    review.setAttribute('aria-busy','true');
    timer=setTimeout(()=>prepare(requestId),delay);
  }
  async function prepare(id){
    controller=new AbortController();
    const signal=controller.signal;
    try{
      const data={action:'preview',kind:kind(),direction:importing?'import':'export',
        characters:chars.value,variant:Number(variant.value)};
      if(importing){
        const f=styleFile();
        if(!f||!/\.(gfont|strokefont|json)$/i.test(f.name))throw Error(invalid());
        if(!f.size||f.size>16*1024*1024)throw Error(T('Выберите непустой файл до 16 МБ.',
                                                        'Choose a non-empty file up to 16 MB.'));
        if(!shift.checkValidity()||!Number.isFinite(shift.valueAsNumber))throw Error(T(
          'Укажите сдвиг от -15 до 15 с шагом 0,5.','Enter an offset between -15 and 15 in steps of 0.5.'));
        data.shift=shift.valueAsNumber;data.file=await asData(f);
      }else if(source.value==='@draft')data.draft=window.fontBuilder?.fontData;
      else data.id=source.value;
      if(signal.aborted)return;
      const response=await request(data,signal);
      if(id!==requestId||signal.aborted||!d.open)return;
      const s=response.stats;
      const limit=Math.max(3,Number(variant.value),s.maximum||1);
      while(variant.options.length<limit){
        const index=String(variant.options.length+1);
        variant.add(new Option(T('Вариант ','Form ')+index,index));
      }
      while(variant.options.length>limit)variant.remove(variant.options.length-1);
      status.textContent=T('Символов ','Characters ')+n(s.count)+' · '+T('Вариантов ','Forms ')+n(s.variants);
      details.textContent=T('Точек ','Points ')+n(s.points)+' · '+n(Math.ceil(response.size/1024))+
        T(' КБ',' KB')+(response.license?' · '+response.license:'')+
        T('. Зелёная линия показывает основание букв.','. The green line marks the baseline.');
      if(s.maximum>3)details.textContent+=T(' До ',' Up to ')+n(s.maximum)+
        T(' вариантов на знак.',' forms per character.');
      if(response.sample.length<s.variants)details.textContent+=T(' В образце ',' Showing ')+
        n(response.sample.length)+T(' из ',' of ')+n(s.variants)+'.';
      warnings(notes,s,importing);
      response.sample.forEach(item=>draw(tiles,item,response.cap,s.count!==s.variants));
      pending=response.ticket;enable();
    }catch(error){
      if(signal.aborted||id!==requestId)return;
      status.textContent=T('Образец недоступен','Preview unavailable');
      message(error.message,true);retry.hidden=false;
    }finally{
      if(id===requestId)review.setAttribute('aria-busy','false');
    }
  }
  async function commit(){
    if(!pending||busy)return;
    if(importing&&!name.reportValidity())return;
    busy=true;body.inert=true;close.disabled=x.disabled=save.disabled=true;
    message(T('Сохраняем…','Saving…'));
    try{
      const data=await request({action:importing?'add':'download',ticket:pending,confirm:true,name:name.value.trim()});
      if(importing){
        const updates=await Promise.allSettled([
          window.app?.refreshFontList?.(),window.fontManager?.refreshFontList?.(),
          window.fontBuilder?.loadAvailableBaseFonts?.(false)
        ]);
        message(data.name+(updates.some(u=>u.status==='rejected')?
          T(' добавлен. Переоткройте галерею.',' added. Reopen the gallery.'):
          T(' добавлен в галерею.',' added to the gallery.')));
      }else{
        const base=source.selectedOptions[0].textContent.replace(/[^\p{L}\p{N}()_ -]/gu,'').trim().slice(0,65);
        download(data,localName(base,'-')+'.'+format.value);
        message(T('Файл подготовлен.','File prepared.'));
      }
    }catch(e){message(e.message,true);}
    finally{
      pending=null;busy=false;body.inert=false;close.disabled=x.disabled=false;retry.hidden=false;enable();
      close.focus({preventScroll:true});
    }
  }
  async function load(){
    try{
      const res=await fetch('/api/fonts');
      if(!res.ok)throw Error(T('Не удалось открыть галерею.','Could not open the gallery.'));
      const list=await res.json();
      if(!d.open)return;
      source.replaceChildren();
      for(const row of list)source.add(new Option(row.name,row.id));
      if(window.fontBuilder?.fontData)source.add(new Option(T('Черновик конструктора','Current builder draft'),'@draft'));
      const id=window.editor?.fontId;
      if(list.some(f=>f.id===id))source.value=id;
      else if(list.some(f=>f.id==='font_01'))source.value='font_01';
      source.disabled=false;
      if(!importing)schedule();
    }catch(e){
      if(!importing){
        status.textContent=T('Галерея недоступна','Gallery unavailable');
        message(e.message,true);retry.hidden=false;
      }
    }
  }
  retry.onclick=()=>source.disabled&&!importing?load():schedule();
  name.oninput=enable;
  file.onchange=()=>{
    const f=styleFile();
    filename.textContent=f?.name||T('Не выбран','No file selected');
    filename.title=f?.name||'';
    const base=f?.name.replace(/\.[^.]+$/,'').replace(/[<>"\\/:*?|]/gu,'').slice(0,64).trim();
    name.value=f?localName(base,' '):'';
    shift.value='0';schedule();
  };
  source.onchange=format.onchange=variant.onchange=()=>schedule();
  chars.oninput=shift.oninput=()=>schedule(280);
  d.addEventListener('keydown',e=>e.stopPropagation());
  d.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
  d.addEventListener('close',()=>{clearTimeout(timer);controller?.abort();},{once:true});
  mode(false);load();
}
window.ArcticFontExchange={open};
register('exchange',1,'Обмен GFont','GFont exchange',
  'Импорт и экспорт GFont и StrokeFont. Галерея, черновик, варианты букв',
  'Import and export GFont and StrokeFont. Gallery, builder draft and alternate forms',open);
})();
