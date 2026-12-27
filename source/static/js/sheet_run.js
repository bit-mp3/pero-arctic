/* Manual multi-sheet runs, local print preferences and reusable handwriting/page styles. */
(()=>{
'use strict';
if(window.PERO_EMBEDDED_WRITER||window.PERO_TEXT_DRAFT)return;
const {T,id,el,btn,input,select,download,modal,register}=window.arcticTools;
let plan=null,settings={sound:true,flash:false,subjects:[]},stamp=0;
const title=document.title,url='/api/studio-settings';
const api=(...args)=>window.documentTools.api(url,...args);
const sheetError=()=>Error(T('Серия изменилась. Выберите порядок листов заново.','The print run changed. Review the sheet order again.'));
const busy=()=>window.visualizer?.printRangeLocked||window.visualizer?.isPaused;
function guard(){
  if(busy())throw Error(T('Завершите текущее задание.','Wait for the current job to finish.'));
}
function parse(raw,total){
  if(!Number.isSafeInteger(total)||total<1||total>100000||!raw.trim()||raw.length>20000)throw sheetError();
  const out=[],seen=new Set();
  for(const item of raw.split(/[,;]+/)){
    const m=/^\s*(\d+)(?:\s*-\s*(\d+))?\s*$/.exec(item);
    if(!m)throw Error(T('Укажите номера и диапазоны через запятую.','Use comma-separated page numbers and ranges.'));
    const a=Number(m[1]),b=Number(m[2]||a),step=b>=a?1:-1;
    if(Math.min(a,b)<1||Math.max(a,b)>total)throw Error(T('Номера листов от 1 до ','Use page numbers from 1 to ')+total+'.');
    for(let i=a;i!==b+step;i+=step){
      if(seen.has(i))throw Error(T('Лист уже выбран. Номер ','Duplicate page ')+i+'.');
      seen.add(i);out.push(i-1);
    }
  }
  return out;
}
async function fingerprint(ed){
  // Selection and the page currently being read do not affect the rest of the run.
  const {timestamp,activePageIdx,uiSettings,caretIndex,...project}=ed.exportProjectState();
  const data=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(project)));
  return Array.from(new Uint8Array(data),n=>n.toString(16).padStart(2,'0')).join('');
}
function update(){
  const b=id('run-open');
  if(b)b.textContent=plan?T('Серия · лист ','Run · page ')+(plan.pages[plan.index]+1)+T(' · осталось ',' · remaining ')+(plan.pages.length-plan.index):
    T('Порядок листов и скорость','Page order and speed');
}
function clear(){
  plan=null;stamp++;update();
}
async function verify(page,expected=null){
  const q=plan;
  if(!q&&!expected)return;
  if(!q||expected&&q.stamp!==expected||page!==q.pages[q.index]||
     q.document!==window.editor.documentId||q.count!==window.editor.totalPages||
     q.fingerprint!==await fingerprint(window.editor)||q!==plan)throw sheetError();
}
function bind(job){
  if(job&&plan&&!job.partial&&job.page===plan.pages[plan.index]&&job.documentId===plan.document)job.runStamp=plan.stamp;
}
function next(job){
  if(!job.runStamp)return null;
  if(!plan||plan.stamp!==job.runStamp||job.page!==plan.pages[plan.index]||plan.document!==window.editor.documentId||
     plan.count!==window.editor.totalPages){clear();return {done:true,changed:true};}
  if(++plan.index>=plan.pages.length){clear();return {done:true};}
  update();return {page:plan.pages[plan.index],documentId:plan.document,runStamp:plan.stamp};
}
function signal(text){
  if(!settings.flash||document.hasFocus())return;
  document.title='● '+text;
  window.addEventListener('focus',()=>{document.title=title;},{once:true});
  if(window.pywebview?.api?.flash_sheet)window.pywebview.api.flash_sheet().catch(()=>{});
}
function capture(name,ed){
  const paper=Object.fromEntries(['pagePreset','pageWidth','pageHeight','marginLeft','marginRight','marginTop','marginBottom',
    'gridType','showRedMargins','lineSpacing'].map(k=>[k,ed[k]]));
  const keys=['paragraph_indent','line_waviness','line_curve_up_mm','line_curve_down_mm','left_jitter','line_start_drift_mm',
    'spacing_variation','hyphenation','natural_typos','compact_lines','error_rate'];
  paper.gridSettings={...ed.gridSettings};
  return {name,paper,fontId:ed.fontId,fontName:id('font-select')?.selectedOptions[0]?.textContent||ed.fontId,
    fontSize:ed.fontSize,humanize:{...ed.humanize},realism:Object.fromEntries(keys.map(k=>[k,ed.realism[k]]))};
}
async function open(){
  guard();
  const ed=window.editor,v=window.visualizer;
  if(!ed||!v)return;
  const m=modal('sheet-run',T('Печать по листам','Print by page'));
  if(!m)return;
  const close=btn(m.footer,T('Закрыть','Close'),()=>m.d.close(),'run-close');
  try{
    await window.app.sessionReady;
    if(!await ed.flushCompilation())throw sheetError();
    settings=await api();
  }catch(e){m.message(e.message,true);return;}
  if(!m.d.open)return;
  const [book,styles]=m.tabs([T('Порядок и скорость','Order and speed'),T('Наборы для предметов','Subject presets')]);
  const total=ed.totalPages,page=ed.activePageIdx;
  const columns=el(book,'div','','run-grid'),left=el(columns,'div'),right=el(columns,'div');
  el(left,'h3',T('Какие листы печатать','Choose sheets'));
  const all=total>1?'1-'+total:'1';
  const pageList=input(left,T('Номера листов','Pages'),plan?plan.pages.slice(plan.index).map(x=>x+1).join(', '):
    (page+1===total?String(total):String(page+1)+'-'+total),{id:'run-pages',placeholder:'1, 3-5, 2',maxLength:20000,autocomplete:'off'});
  const opts=el(left,'div','','ast-row run-shortcuts');
  for(const [text,fn] of [[T('Все','All'),()=>all],[T('Текущий','Current'),()=>String(page+1)],
    [T('Нечётные','Odd'),()=>sequence(1)],[T('Чётные','Even'),()=>sequence(2)],[T('Обратить','Reverse'),()=>parse(pageList.value,total).reverse().map(x=>x+1).join(', ')]]){
    const c=btn(opts,text,()=>{pageList.value=fn();render();});if(total===1&&opts.children.length>2)c.disabled=true;
  }
  function sequence(k){
    const values=[];for(let i=k;i<=total;i+=2)values.push(i);
    return values.join(', ');
  }
  const route=el(left,'output','','run-steps');route.setAttribute('aria-live','polite');
  el(left,'p',T('После каждого листа программа ждёт замены бумаги и нажатия «Продолжить». Выбор серии сбросит выделенные штрихи.',
    'Each sheet waits for a paper change and your confirmation. Choosing a run clears the selected strokes.'),'ast-note');
  const alertTone=input(left,T('Звуковой сигнал','Play a sound'),settings.sound,{type:'checkbox',id:'run-sound'});
  const flash=input(left,T('Мигать на панели задач, когда окно в фоне','Flash the taskbar when in the background'),settings.flash,{type:'checkbox',id:'run-flash'});
  el(right,'h3',T('Скорость пера','Pen speed'));
  const speed=select(right,T('Режим','Preset'),[['same',T('Текущие значения','Current values')],['3500,5500',T('Аккуратно','Careful')],
    ['5500,7500',T('Обычный','Standard')],['8000,10000',T('Черновик','Draft')],['9000,11000',T('Турбо','Turbo')],['manual',T('Свои значения','Custom')]],'same');speed.id='run-speed';
  const rates=el(right,'div','','ast-grid');
  const fields=['feed','travel'].map((k,i)=>{
    const original=id('cfg-'+k);
    const n=input(rates,i?T('Переезды, мм/мин','Travel, mm/min'):T('Письмо, мм/мин','Write, mm/min'),
       original.value,{type:'number',id:'run-'+k,min:original.min,max:original.max,step:original.step,required:true});
    n.oninput=()=>{speed.value='manual';warning();};
    return n;
  });
  const note=el(right,'p','','ast-note');
  const ack=input(right,T('Проверил допустимую скорость плоттера','I checked the machine speed limits'),false,{type:'checkbox',id:'run-ack'});
  function warning(){
    ack.checked=false;
    const faster=fields.some((n,i)=>Number(n.value)>Number(id(i?'cfg-travel':'cfg-feed').value));
    ack.closest('label').hidden=!faster;
    note.textContent=faster?T('Скорость выше текущей. Проверьте её короткой пробой на черновике.','Speed increased. Try it on scrap paper first.'):
      T('Высота и нажим остаются прежними. Скорость можно проверить в пробах пера.','Pen levels and pressure stay unchanged. Use the pen tests to check the speed.');
  }
  speed.onchange=()=>{
    if(speed.value==='manual')return;
    const pair=speed.value==='same'?[id('cfg-feed').value,id('cfg-travel').value]:speed.value.split(',');
    fields.forEach((f,i)=>f.value=pair[i]);warning();
  };
  warning();
  el(right,'p',T('Настройки и выбор листов сами по себе не запускают печать.','Applying settings or choosing sheets does not start the plotter.'),'run-note');
  const options=el(book,'div','','ast-row run-options');
  const save=async()=>{
    guard();
    if(fields.some(n=>!n.reportValidity()))return false;
    if(!ack.closest('label').hidden&&!ack.checked)throw Error(T('Проверьте предельную скорость.','Check the speed limit first.'));
    settings=await api({action:'save',settings:{...settings,sound:alertTone.checked,flash:flash.checked}});
    guard();
    fields.forEach((field,i)=>{
      const n=id(i?'cfg-travel':'cfg-feed');
      if(field.value!==n.value){n.value=field.value;n.dispatchEvent(new Event('input',{bubbles:true}));}
    });
    await ed.flushCompilation();await window.app.flushAutosave?.();return true;
  };
  const make=btn(options,T('Подготовить серию','Prepare run'),async()=>{
    const pages=parse(pageList.value,total);
    if(!await save())return;
    if(total!==ed.totalPages||!m.d.open)throw sheetError();
    guard();
    if(v.hasRange&&!confirm(T('Сбросить диапазон и подготовить целые листы?','Clear the stroke range and prepare whole sheets?')))return;
    await window.app.switchPrintPage(pages[0]);
    if(!await ed.flushCompilation()||ed.activePageIdx!==pages[0])throw sheetError();
    const key=await fingerprint(ed);
    guard();
    if(!m.d.open||ed.totalPages!==total)throw sheetError();
    plan={document:ed.documentId,count:total,pages,index:0,stamp:++stamp,fingerprint:key};
    update();m.d.close();id('main-nav').querySelector('[data-tab="visualizer"]')?.click();
  },'run-prepare');make.classList.add('ast-primary');
  btn(options,T('Сохранить настройки','Save settings'),async()=>{if(await save())m.message(T('Скорость и оповещения сохранены.','Speed and alerts saved.'));},'run-save');
  if(plan)btn(options,T('Сбросить серию','Clear run'),()=>{clear();m.d.close();},'run-clear');
  function render(){
    route.replaceChildren();
    try{
      const indexes=parse(pageList.value,total);
      el(route,'strong',T('Листов ','Sheets ')+indexes.length);
      for(const i of indexes.slice(0,20))el(route,'span',String(i+1));
      if(indexes.length>20)el(route,'small','+'+(indexes.length-20));
      make.disabled=false;pageList.setAttribute('aria-invalid','false');
    }catch(e){el(route,'span',e.message,'run-invalid');make.disabled=true;pageList.setAttribute('aria-invalid','true');}
  }
  pageList.oninput=render;render();
  subjects(ed,m,styles);
}

function subjects(ed,m,box){
  el(box,'p',T('Сохраните бумагу, почерк, размер, отступы и вариативность для каждого предмета. Текст, рисунки, высота пера, скорости и ноль в набор не входят.',
    'Keep paper, handwriting, size, spacing and variation together. No document text, images, pen levels, speed or origin are stored.'),'ast-note');
  const grid=el(box,'div','','run-grid'),left=el(grid,'div'),right=el(grid,'div');
  el(left,'h3',T('Текущий лист','Current sheet'));
  const name=input(left,T('Название набора','Preset name'),'',{type:'text',id:'run-name',maxLength:64,placeholder:T('Например, физика','For example, Physics')});
  const summary=el(left,'p','','run-summary');
  function label(p){
    return p.fontName+'  ·  '+p.fontSize+T(' мм',' mm')+'\n'+p.paper.pageWidth+' × '+p.paper.pageHeight+
      T(' мм  ·  ',' mm  ·  ')+({lined:T('Линейка','Ruled'),squared:T('Клетка','Grid'),none:T('Без линий','Plain')})[p.paper.gridType];
  }
  summary.textContent=label(capture('',ed));
  const persist=async subjects=>{
    guard();settings=await api({action:'save',settings:{...settings,subjects}});refresh();
  };
  btn(left,T('Сохранить текущие','Save current'),async()=>{
    const title=name.value.trim();if(!title){name.focus();throw Error(T('Назовите набор.','Name this preset.'));}
    const saved=capture(title,ed);
    const list=settings.subjects.filter(s=>s.name.toLowerCase()!==title.toLowerCase());
    if(list.length!==settings.subjects.length&&!confirm(T('Заменить набор «','Replace preset “')+title+T('»?','”?')))return;
    await persist([saved,...list]);m.message(T('Набор сохранён.','Preset saved.'));
  },'run-store');
  el(right,'h3',T('Мои предметы','My subjects'));
  const library=select(right,T('Выбрать набор','Choose a preset'),[]);library.id='run-subject';
  const info=el(right,'p','','run-summary'),actions=el(right,'div','','ast-row');
  const apply=btn(actions,T('Применить к документу','Apply to document'),async()=>{
    guard();
    const p=settings.subjects[library.selectedIndex];
    if(!p)return;
    const fonts=Array.from(id('font-select').options);
    if(!fonts.some(f=>f.value===p.fontId))throw Error(T('Почерк отсутствует. Сначала добавьте его в галерею.','Handwriting missing. Add it to the gallery first.'));
    if(!confirm(T('Изменится расположение текста и число страниц может измениться. Применить?','Layout and page count may change. Apply?')))return;
    const before=ed.exportProjectState();
    const next={...before,...p.paper,fontId:p.fontId,fontSize:p.fontSize,
      humanize:{...before.humanize,...p.humanize},realism:{...before.realism,...p.realism},
      gridSettings:{...before.gridSettings,...p.paper.gridSettings}};
    clear();ed.importProjectState(next,true);
    if(!await ed.flushCompilation()){
      ed.importProjectState(before,false);
      throw Error(T('Не удалось пересчитать лист. Возвращены прежние параметры.','Layout failed. Previous settings restored.'));
    }
    await window.app.flushAutosave?.();m.d.close();
  },'run-apply');apply.classList.add('ast-primary');
  const remove=btn(actions,T('Удалить','Delete'),async()=>{
    const p=settings.subjects[library.selectedIndex];
    if(!p||!confirm(T('Удалить набор «','Delete preset “')+p.name+T('»?','”?')))return;
    await persist(settings.subjects.filter(s=>s!==p));m.message(T('Набор удалён.','Preset removed.'));
  },'run-remove');
  const files=el(box,'div','','ast-row run-options');
  const backup=btn(files,T('Скачать все наборы','Download presets'),()=>{
    download(new Blob([JSON.stringify({version:1,subjects:settings.subjects},null,2)],{type:'application/json'}),'Arctic-Presets.json');
  },'run-download');
  const choose=el(files,'input');
  choose.type='file';choose.accept='.json';choose.hidden=true;choose.id='run-json';choose.setAttribute('aria-label',T('Файл наборов','Preset file'));
  btn(files,T('Импорт из JSON','Import JSON'),()=>choose.click(),'run-import');
  choose.onchange=async()=>{
    const file=choose.files?.[0];choose.value='';if(!file)return;
    try{
      if(file.size>256*1024)throw Error(T('Максимальный размер файла 256 КБ.','Maximum file size 256 KB.'));
      const data=JSON.parse(await file.text());
      if(data?.version!==1||!Array.isArray(data.subjects)||!data.subjects.length)throw sheetError();
      const test=await api({action:'preview',settings:{subjects:data.subjects}});
      const extra=test.subjects.filter(p=>!settings.subjects.some(x=>x.name.toLowerCase()===p.name.toLowerCase()));
      if(!extra.length)throw Error(T('Все названия уже есть.','These names are already in your library.'));
      if(!m.d.open||!confirm(T('Добавить наборы без замены? Новых ','Add without replacing existing presets? New items ')+extra.length+'.'))return;
      await persist([...extra,...settings.subjects]);m.message(T('Добавлено ','Added ')+extra.length+'.');
    }catch(e){m.message(e.message,true);}
  };
  function details(){
    const p=settings.subjects[library.selectedIndex];
    info.textContent=p?label(p):T('Сохраните первый набор слева.','Save your first preset.');
  }
  function refresh(){
    library.replaceChildren();settings.subjects.forEach((s,i)=>library.add(new Option(s.name,String(i))));
    library.disabled=apply.disabled=remove.disabled=backup.disabled=!settings.subjects.length;details();
  }
  library.onchange=details;refresh();
}
async function init(){
  const target=id('cfg-feed')?.closest('details');
  if(!target||id('run-open'))return;
  const launch=el(target.parentNode,'button','','btn btn-secondary');launch.id='run-open';launch.type='button';
  launch.setAttribute('aria-haspopup','dialog');launch.setAttribute('translate','no');target.after(launch);
  launch.onclick=()=>open().catch(e=>alert(e.message));update();
  window.addEventListener('pero-language-change',update);
  for(let n=0;!window.documentTools&&n<400;n++)await new Promise(r=>setTimeout(r,40));
  if(window.documentTools)api().then(data=>{settings=data;target.hidden=true;}).catch(()=>{});
}
register('run',2,'Порядок листов и скорость','Page order and speed','Серии, оповещения и наборы по предметам','Runs, alerts and subject presets',open);
window.arcticRun={parse,open,clear,verify,bind,next,signal,sound:()=>settings.sound,
  current:()=>plan?.pages[plan.index],active:()=>!!plan};
if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();
})();
