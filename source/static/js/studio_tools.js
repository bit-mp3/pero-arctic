/* Shared, keyboard-accessible tool window. Children use the current document APIs. */
(()=>{
'use strict';
const T=(ru,en)=>document.documentElement.lang==='en'?en:ru;
const id=x=>document.getElementById(x);
function el(root,name,txt='',cls=''){
  const node=document.createElement(name); if(cls)node.className=cls;
  if(txt!=='')node.textContent=txt;
  root.append(node);return node;
}
function btn(root,label,run,key=''){
  return window.documentTools.button(root,key,label,run);
}
function input(root,label,value,options={}){
  const box=el(root,'label',label,'ast-field'), node=el(box,'input');
  if(options.type==='checkbox'){
    node.type='checkbox';node.checked=!!value;box.classList.add('ast-check');
  }else if(options.min!==undefined) node.type='number';
  Object.assign(node,options);
  if(options.type!=='checkbox' && options.type!=='file')node.value=value??'';
  return node;
}
function select(root,label,items,value){
  const box=el(root,'label',label,'ast-field'), node=el(box,'select');
  for(const [key,name] of items)node.add(new Option(name,key));
  if(value!==undefined)node.value=value;return node;
}
function download(blob,name){
  const a=document.createElement('a'),url=URL.createObjectURL(blob);
  a.href=url;a.download=name;document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),60000);
}
function modal(key,title,opener=document.activeElement){
  if(id(key))return null;
  const {d,body,footer,error}=window.documentTools.dialog(title);
  d.id=key;d.classList.add('ast-tool');d.setAttribute('translate','no');
  d.setAttribute('aria-label',title);
  d.querySelector('header button').ariaLabel=T('Закрыть','Close');
  error.role='alert';footer.prepend(error);
  const notice=el(footer,'output','','ast-notice');notice.setAttribute('aria-live','polite');
  const message=(txt='',bad=false)=>{error.hidden=!bad;error.textContent=bad?txt:'';notice.textContent=bad?'':txt;};
  d.addEventListener('close',()=>{if(opener?.isConnected)opener.focus({preventScroll:true});});
  function tabs(items,initial=0){
    const nav=el(body,'nav','','ast-tabs'), sections=items.map((_,i)=>el(body,'section','','ast-section'));
    const controls=items.map((label,i)=>{
      const b=btn(nav,label,()=>show(i));sections[i].id=key+'-tab'+i;
      b.setAttribute('aria-controls',sections[i].id);
      b.addEventListener('keydown',evt=>{
        if(!['ArrowLeft','ArrowRight'].includes(evt.key))return;
        evt.preventDefault();const n=(i+(evt.key==='ArrowRight'?1:-1)+items.length)%items.length;
        show(n);controls[n].focus();
      });return b;
    });
    function show(i){
      controls.forEach((b,j)=>{b.setAttribute('aria-pressed',i===j);sections[j].hidden=j!==i;});
      body.scrollTop=0;message();
    }
    show(initial);return sections;
  }
  return {d,body,footer,notice,error,message,tabs};
}
function number(node){
  if(!node.checkValidity()||node.value===''||!Number.isFinite(node.valueAsNumber)){
    node.reportValidity();throw Error(T('Проверьте значение.','Check this value.'));
  }
  return node.valueAsNumber;
}
const entries=new Map();
const symbols={
  notes:'M6 3h14v18H6zM4 7h4M4 12h4M4 17h4M11 8h6M11 12h6M11 16h3',
  exchange:'M3 5h16l-3-3m5 17H5l3 3M5 15l3-7 3 7m-5-2h4M14 9h6m-3 0v6',
  import:'M12 3v12m-5-5 5 5 5-5M4 13v7h16v-7',
  catalog:'M3 4h15v16H3zM6 4v16M9 15l3-7 3 7m-5-2h4M21 7v11',
  word:'M5 8V3h9l5 5v13H5v-2m9-16v5h5M3 11l2 6 2-6 2 6 2-6m3 1h2m-2 4h2',
  cells:'M3 3h18v18H3zM12 3v18M3 12h18M5 10l2-5 2 5m-3-2h2m7 7h3v3h-3z',
  paths:'M2 16h5v5H2zm15-13h5v5h-5zM4 16C4 5 19 18 19 8M3 4h7m-2-2v5',
  gcode:'M9 3H4v18h16V8l-5-5H9zm5 0v6h6M9 12l-3 3 3 3m6-6 3 3-3 3m-2-7-2 8',
  copybook:'M3 5h18M3 9h18M3 15h18M3 19h18M9 4 5 20m14-16-4 16',
  run:'M5 5h14v16H5zM8 3h8v4H8zM8 12l1 1 2-2m2 1h3m-8 5h8',
  spell:'M2 16 7 4l5 12M4 12h6m2 4 3 3 7-8',
  transfer:'M3 5h18v5H3zM5 10v10h14V10M9 14h6',
  'esp-storage':'M6 3h10l4 4v14H4V3zM8 3v6m4-6v6m4-6v6M8 15h8',
  'preflight':'M7 3H3v4m14-4h4v4M3 17v4h4m10 0h4v-4M7 12l3 3 7-7',
  'axes':'M3 12h18m-4-4 4 4-4 4M12 21V3M8 7l4-4 4 4',
  'virtual':'M2 3h20v14H2zM9 21h6m-3 0v-4m-6-4 4-5 3 4 5-6',
  measure:'M3 16 16 3l5 5L8 21zM12 7l3 3m-6 0 2 2m-5 1 3 3',
  motion:'M2 17c5 0 5-11 9-11 5 0-2 12 3 12 3 0 4-5 8-5M4 21h16',
  origin:'M12 2v5m0 10v5M2 12h5m10 0h5M4 12a8 8 0 1 0 16 0 8 8 0 0 0-16 0M11 12h2',
  calibration:'M3 3h18v18H3zM9 3v18M15 3v18M3 9h18M3 15h18',
  playback:'M5 12a7 7 0 1 0 2-5L4 10M4 4v6h6M11 9l5 3-5 3z',
  capture:'M2 7h5l2-3h6l2 3h5v13H2zM8 13a4 4 0 1 0 8 0 4 4 0 0 0-8 0',
  lettering:'M3 19 9 4l6 15M5 14h8M15 5h6M18 5v14M15 19h6',
  nodes:'M2 2h5v5H2zm15 15h5v5h-5zM7 5c10 0 3 14 10 14M12 5h7m0-2v4',
  ink:'M3 20 9 4l6 16M5 14h8M16 10c6-3 5 2 4 9m0-6c-7-1-6 10 0 5',
  vector:'M3 20 4 7l13-4 4 4-4 13H3zm0 0 8-8M10 10a2 2 0 1 0 4 0 2 2 0 0 0-4 0',
  qr:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h3v3h4m-7 0v4h3m4-1v1',
  read:'M3 8V3h5m8 0h5v5M3 16v5h5m8 0h5v-5M7 9h10M7 12h10M7 15h6',
  photo:'M3 4h18v16H3zM3 17l5-5 5 5 3-3 5 4M14 9a2 2 0 1 0 4 0 2 2 0 0 0-4 0',
  cut:'M4 4h5v5H4zM4 15h5v5H4zM8 8l13 12M8 16 21 4',
  search:'M3 10a7 7 0 1 0 14 0 7 7 0 0 0-14 0m12 5 6 6',
  'format-painter':'M3 3h15v6H3zm15 3h3v7h-9v3m-2 0h4v6h-4z',
  cleanup:'M4 20l5-13 5 13m-8-4h6M18 3v8m-4-4h8m-4 9v4m-2-2h4',
  markdown:'M2 5h20v14H2zm4 10V9l3 4 3-4v6m5-6v6m-2-2 2 2 2-2',
  table:'M3 4h18v16H3zM3 9h18M3 14h18M10 9v11',
  board:'M5 5h14v14H5zM9 9h6v6H9zM8 2v3m8-3v3M8 19v3m8-3v3M2 8h3m-3 8h3M19 8h3m-3 8h3',
  controller:'M3 6h7m4 0h7M3 12h3m4 0h11M3 18h11m4 0h3M10 4h4v4h-4zM6 10h4v4H6zm8 6h4v4h-4z',
  network:'M2 3h14v11H2zM9 14v4M5 18h8m5-7h4v10h-8v-4',
  'sheet-link':'M3 4h7l3 3h8v13H3zM7 12h10m-3-3 3 3-3 3M7 16h4',
  pdf:'M5 3h10l4 4v14H5zM14 3v6h5M8 13h8m-8 4h5',
  tour:'M3 4h18v16H3zm7 4 6 4-6 4z'
};
function icon(target,key){
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),p=document.createElementNS(ns,'path');
  svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
  p.setAttribute('d',symbols[key]||'M4 4h7v7H4zm10 0h6v6h-6zM4 14h7v6H4zm10 3h6m-3-3v6');
  svg.append(p);target.append(svg);
}
function register(key,group,ru,en,details,detailsEn,run){
  entries.set(key,{key,group,names:[ru,en],terms:[details,detailsEn],caption:()=>T(ru,en),hint:()=>T(details,detailsEn),run});
}
// The studio registry remains the public list for exports. References to existing
// controls are resolved when the finder opens, after the async ribbon mounts.
const synonyms={
  notes:'библиотека записей заметки последние документы notebooks saved notes',
  word:'сохранить в ворд экспорт docx editable word export',
  exchange:'импорт экспорт почерка gfont strokefont',
  catalog:'библиотека шрифтов рукописный шрифт font library',
  cells:'буквы по клеткам по символу в клетке прописи cell lettering',
  virtual:'симулятор тестовый порт виртуальный плоттер arctic sim',
  board:'плата прошивка настройки grbl usb горячие клавиши shortcuts settings',
  controller:'профиль плоттера устройства контроллер marlin ebb',
  network:'вайфай wifi wi-fi tcp сеть подключение network esp',
  'esp-storage':'флешка карта памяти sd card esp 3d',
  measure:'измерить толщину расстояние линейка высота букв ruler ink length',
  lettering:'чертежный шрифт технический текст гост draft annotation',
  spell:'орфография опечатки словарь грамматика spellcheck',
  pdf:'сохранить в pdf формат пдф output print to pdf',
  vector:'импорт чертежа масштаб вектор dxf svg cad',
  qr:'кьюар куар qr код qrcode qr code',read:'распознавание текста со скана картинки фотографии ocr scan',
  cut:'вырезать разрезать картинки метки реза cut out',
  nodes:'точки буквы узлы штрихи редактирование узлов edit glyph nodes',
  ink:'размер смешивание и живые строки микс почерков эффекты размеры букв mix fonts',
  import:'импорт документа ворд пдф doc docx pdf txt файл import word',
  'sheet-link':'отправить лист общая папка share folder',
  playback:'симуляция и рамка допечатать участок начало конец штриха повторная печать reprint range',
  photo:'рисунок фотография обработка изображений фильтры photo filters',
  tour:'экскурсия помощь обучение инструкция справка знакомство с арктик getting started help tutorial',
  search:'найти заменить поиск по тексту ctrl f h find replace',
  'format-painter':'скопировать оформление форматирование copy style',
  cleanup:'исправить пунктуацию лишние пробелы очистка текста cleanup spacing',
  markdown:'форматировать разметку md маркдаун',
  copybook:'двойная линейка прописи наклонные линии copybook double ruling'
};
// [target, group, RU, EN, aliases, ribbon or workspace tab, mode, icon]
// Only dialog openers are invoked. Editing, printing and hardware controls are
// destinations: search can reveal them but must never trigger their actions.
const targets=[
  ['document-history',5,'История версий','Version history','история документа снимки восстановить версию автосохранение previous versions history','file','dialog','notes'],
  ['document-snapshot',5,'Сохранить снимок','Save snapshot','снимок документа версия вручную document snapshot','file','focus','notes'],
  ['user-backup-open',5,'Резервная копия','Backup','бэкап архив данных резервное копирование восстановление backup archive','file','dialog','transfer'],
  ['prepared-jobs-open',5,'Готовые задания и журнал','Saved jobs and log','история печати журнал печати подготовленные задания print history prepared jobs saved jobs and print log','file','dialog','run'],
  ['btn-load-project',5,'Открыть проект','Open project','загрузить проект kxplot load','file','focus','import'],
  ['btn-save-project',5,'Сохранить проект','Save project','сохранить файл kxplot save','file','focus','notes'],
  ['document-preflight',2,'Проверить все листы','Check all pages','подробный отчёт detailed report проверить листы проверка листов границы отчёт по документу check sheets pages full report','check','dialog','preflight'],
  ['document-print-changes',2,'Сравнить с печатью','Compare with print','что изменилось сравнение с печатью changes since printing what changed','check','dialog','playback'],
  ['document-timing',2,'Расчёт времени','Time estimate','точность времени сколько печатать длительность прогноз timing time estimate accuracy','check','catalog','run'],
  ['font-test-sheet',1,'Тест почерка','Handwriting test sheet','тестовый лист образцы букв алфавит font test test handwriting','check','catalog','ink'],
  ['font-fit-open',1,'Размер и варианты','Size and variants','подбор размера высота букв повторы почерка font fit variants','check','catalog','measure'],
  ['font-diagnostics',1,'Штрихи и дубли букв','Strokes and duplicates','диагностика почерка диагностика шрифта отсутствующие буквы font diagnostics handwriting check handwriting diagnostics','check','dialog','catalog'],
  ['handwriting-page-check',1,'Высота и связки','Height and joins','проверка почерка проверить почерк разборчивость check handwriting on page','check','dialog','ink'],
  ['paper-sample-open',2,'Проба по странице','Page sample','тестовые слова пробный лист проба пера sample words page test','check','dialog','calibration'],
  ['refresh-letter-variants',1,'Обновить варианты','Refresh variants','перемешать буквы обновить варианты на листе shuffle letters shuffle letter variants shuffle variants on page','check','focus','ink'],
  ['highlight-page-overflow',2,'Выход за лист','Page overflow','красным за границы подсветка overflow highlight','check','focus','preflight'],
  ['toolbar-ink-trial',1,'Проба почерка','Try handwriting','сравнить почерки пробная фраза наклон разброс пробелов handwriting preview sample phrase','home','dialog','ink'],
  ['toolbar-font-gallery',1,'Галерея шрифтов','Font gallery','галерея почерков дополнить буквы высота букв handwriting gallery','home','dialog','catalog'],
  ['toolbar-font-size',1,'Размер почерка','Handwriting size','шрифт кегль размер букв font size','home','focus','measure'],
  ['paragraph-first-indent',0,'Отступ первой строки','First line indent','красная строка отступ абзаца убрать красную строку paragraph indent','home','focus','format-painter'],
  ['show-red-margins',0,'Показать красную линию','Show red line','красная линия скрыть красные поля red margins guide','view','focus','measure'],
  ['paper-margin-left',0,'Левое поле','Left margin','отступ слева поле слева','layout','focus','measure'],
  ['paper-margin-right',0,'Правое поле','Right margin','отступ справа поле справа','layout','focus','measure'],
  ['toolbar-page-top-margin',0,'Поле сверху','Top margin','верхнее поле отступ сверху','layout','focus','measure'],
  ['toolbar-page-bottom-margin',0,'Поле снизу','Bottom margin','нижнее поле без нижнего поля отступ снизу','layout','focus','measure'],
  ['guide-open-count',0,'Разлиновка','Grid and lines','ширина клетки величина клетки размер клетки сетка шаг линейки сторона клетки количество линий писать по линиям каждая строка через одну grid size ruling pitch every other line','layout','dialog','copybook'],
  ['open-page-settings',0,'Размер листа','Page size','размер бумаги формат листа а4 a4 paper settings','layout','dialog','measure'],
  ['paper-profiles-open',0,'Профили бумаги','Paper profiles','пресеты листа бумага paper presets','layout','dialog','copybook'],
  ['work-templates-open',0,'Шаблоны работы','Work templates','шаблоны документа шаблоны работ templates','layout','dialog','notes'],
  ['toolbar-line-spacing',0,'Межстрочный интервал','Line spacing','шаг письма интервал строк line height','layout','focus','copybook'],
  ['remove-blank-lines',0,'Убрать пустые строки','Remove blank lines','убрать enter пробелы между строками энтер пустые абзацы remove empty lines','layout','focus','cleanup'],
  ['compact-lines-button',0,'Уплотнить строки','Tighten lines','уплотнение строк автоподбор compact spacing','layout','focus','cleanup'],
  ['btn-toolbar-add-formula',0,'Формула','Formula','вставить формулу дробь корень latex equation','insert','dialog','table'],
  ['btn-toolbar-add-graph',0,'График','Graph','диаграмма функция оси plot chart','insert','dialog','vector'],
  ['btn-toolbar-add-code',0,'Код','Code','вставить код программа листинг code block','insert','dialog','table'],
  ['problem-template-open',0,'Шаблон задачи','Problem template','дано найти решение задача given solution','insert','dialog','table'],
  ['btn-toolbar-add-image',4,'Вставить изображение','Insert image','добавить картинку фото рисунок picture','insert','focus','photo'],
  ['btn-toolbar-draw-sketch',4,'Нарисовать','Freehand sketch','эскиз карандаш рисовать рукой draw','insert','dialog','paths'],
  ['paper-skew-open',2,'Компенсация перекоса','Paper skew','скос наклон листа перекос бумаги выравнивание sheet alignment','visualizer','dialog','calibration'],
  ['btn-alignment-test',2,'Проба листа','Sheet alignment test','пять точек 5 точек ровность листа 5 dots five points','visualizer','focus','calibration'],
  ['slider-start-stroke',2,'Начало печати','Start stroke','начать со штриха выбор участка print range start','visualizer','focus','playback'],
  ['slider-end-stroke',2,'Конец печати','End stroke','последний штрих выбрать конец на листе print range end','visualizer','focus','playback'],
  ['btn-start-print',2,'Начать печать','Start printing','в печать напечатать печатать запуск print','visualizer','focus','run'],
  ['btn-pen-up',3,'Поднять перо','Raise pen','перо вверх ручка поднять pen up','controller','focus','motion'],
  ['btn-pen-down',3,'Опустить перо','Lower pen','перо вниз ручка касание pen down','controller','focus','motion'],
  ['btn-set-zero-all',3,'Выставить ноль','Set zero','обнулить оси начало координат set 0 zero axes','controller','focus','origin'],
  ['btn-unlock-print',2,'Снять аварию','Clear alarm','сброс разблокировка unlock reset alarm','visualizer','focus','board'],
  ['btn-stop-print',2,'Аварийный стоп','Emergency stop','остановка остановить печать stop printing','visualizer','focus','board'],
  ['btn-ink-ride',2,'Игры по штрихам','Stroke games','мини игры миниигры игры во время печати minigames play','visualizer','focus','playback']
];

const normalize=value=>value.normalize('NFKC').toLowerCase().replaceAll('ё','е')
  .replace(/[^\p{L}\p{N}]+/gu,' ').trim();
const compact=value=>normalize(value).replaceAll(' ','');
const homeLabels={
  file:['Файл','File'],check:['Проверка','Review'],home:['Главная','Home'],
  view:['Вид','View'],layout:['Разметка','Layout'],insert:['Вставка','Insert'],
  visualizer:['Печать','Print'],controller:['Плоттер','Plotter']
};
function visit(target,place,mode){
  const control=id(target);
  if(!control)return;
  if(mode==='dialog'||mode==='catalog'){
    if(!control.disabled){control.click();return;}
  }
  const mainTab=['visualizer','controller'].includes(place)?place:'editor';
  const tab=document.querySelector('#main-nav [data-tab="'+mainTab+'"]');
  if(!tab?.classList.contains('active'))tab?.click();
  if(place==='file')id('project-file-menu').open=true;
  else if(mainTab==='editor')id('ribbon-tab-'+place)?.click();
  requestAnimationFrame(()=>{
    for(let p=control.parentElement;p;p=p.parentElement){
      if(p.tagName==='DETAILS')p.open=true;
    }
    const node=control.getClientRects().length?control:control.closest('label');
    if(!node?.getClientRects().length){
      if(target==='btn-ink-ride')alert(T('Игры доступны во время печати.','Games are available while printing.'));
      else alert(T('Эта команда недоступна в текущем режиме.','This command is unavailable in the current mode.'));
      return;
    }
    node.scrollIntoView({block:'nearest',inline:'nearest'});
    // Keep repeated Enter away from hardware buttons.
    const isolate=mainTab!=='editor'&&control.tagName==='BUTTON';
    const focusTarget=(isolate||control.disabled)&&node===control?control.parentElement:node;
    if(focusTarget!==control&&!focusTarget.hasAttribute('tabindex')){
      focusTarget.tabIndex=-1;
      focusTarget.addEventListener('blur',()=>focusTarget.removeAttribute('tabindex'),{once:true});
    }
    focusTarget.focus({preventScroll:true});
    node.classList.add('ast-located');
    setTimeout(()=>node.classList.remove('ast-located'),2300);
  });
}
const descriptions={
  'font-test-sheet':['Выбрать символы для тестового листа','Choose characters for a sample page'],
  'font-fit-open':['Подобрать размер к строкам и проверить повторы','Fit letters to lines and check repeated shapes'],
  'document-timing':['Сравнить прогноз длительности с фактическим временем','Compare estimated and actual print times'],
  'font-diagnostics':['Проверка · Точки, штрихи и одинаковые варианты букв','Review · Points, strokes and identical letter variants'],
  'handwriting-page-check':['Проверка · Найти проблемные места на листе','Review · Locate handwriting issues on the page'],
  'toolbar-ink-trial':['Главная · Сравнить почерки на одной фразе','Home · Compare handwriting on one phrase'],
  'paper-sample-open':['Почерк · Пробные слова в трёх местах листа','Handwriting · Test words in three places on the sheet'],
  'document-history':['Файл · Открыть предыдущую версию документа','File · Open a previous version of the document'],
  'prepared-jobs-open':['Файл · Найти сохранённое задание или запись о печати','File · Find a saved job or a print log entry'],
};
function directory(){
  const rows=new Map([...entries].map(([key,row])=>[key,{...row}]));
  for(const [target,group,ru,en,keywords,place,mode,icon] of targets){
    if(!id(target))continue;
    const hint=()=>descriptions[target]?T(...descriptions[target]):
      T(...homeLabels[place])+' · '+(mode==='dialog'?T('Открыть','Open'):T('Показать на панели','Show on panel'));
    rows.set(target,{key:target,group,icon,caption:()=>T(ru,en),hint,
      names:[ru,en],terms:[keywords,id(target).getAttribute('aria-label')||'',...homeLabels[place],...(descriptions[target]||[])],
      shortcut:mode!=='catalog',run:()=>visit(target,place,mode)});
  }
  return rows;
}
function relevance(row,query,labels){
  if(!query)return 1;
  const names=row.names.map(normalize);
  if(names.includes(query))return 100;
  const joined=query.replaceAll(' ','');
  if(names.some(v=>compact(v)===joined))return 95;
  if(names.some(v=>v.startsWith(query)))return 85;
  if(names.some(v=>v.includes(query)))return 75;
  const title=names.join(' ');
  const keys=normalize([synonyms[row.key]||'',...row.terms].join(' '));
  const terms=title+' '+keys+' '+normalize(labels);
  const words=query.split(' ');
  if(words.every(w=>title.includes(w)))return 65;
  if(keys.includes(query))return 55;
  if(words.every(w=>terms.includes(w)))return 40;
  return joined.length>=3&&terms.replaceAll(' ','').includes(joined)?20:0;
}

function open(){
  const m=modal('ast-hub',T('Инструменты Arctic','Arctic tools'));
  if(!m)return;
  const registry=directory();
  const recentKey='arctic.recent-tools.v1';
  let recent=[];
  try{
    const saved=JSON.parse(localStorage.getItem(recentKey)||'[]');
    if(Array.isArray(saved))recent=[...new Set(saved.filter(key=>registry.has(key)))].slice(0,8);
  }catch{}
  const head=el(m.body,'div','','ast-filter');
  const scope=select(head,T('Раздел','Section'),[
    ['*',T('Все инструменты','All tools')],['2',T('Точность и печать','Precision and printing')],
    ['1',T('Почерк','Handwriting')],['0',T('Текст и таблицы','Text and tables')],
    ['4',T('Рисунки и фото','Graphics and images')],['3',T('Оборудование','Devices')],['5',T('Файлы и помощь','Files and help')]
  ]);
  scope.id='ast-scope';
  const groups=[...scope.options].slice(1);
  if(recent.length)scope.add(new Option(T('Недавние','Recent'),'recent'));
  const bar=el(head,'nav','','ast-scope-bar');
  bar.setAttribute('aria-label',T('Разделы инструментов','Tool categories'));
  const short={'*':T('Все','All'),2:T('Печать','Print'),1:T('Почерк','Handwriting'),
    0:T('Текст','Text'),4:T('Рисунки','Graphics'),3:T('Плоттер','Devices'),5:T('Файлы','Files'),recent:T('Недавние','Recent')};
  const buttons=[...scope.options].map(option=>{
    const b=el(bar,'button',short[option.value]);b.type='button';b.value=option.value;b.title=option.text;
    b.onclick=()=>{scope.value=b.value;render();};
    b.onkeydown=e=>{
      if(!['ArrowLeft','ArrowRight'].includes(e.key))return;
      e.preventDefault();
      const n=(buttons.indexOf(b)+(e.key==='ArrowRight'?1:-1)+buttons.length)%buttons.length;
      buttons[n].click();buttons[n].focus();
    };
    return b;
  });
  const search=input(head,T('Поиск инструментов','Find a tool'),'',{type:'search',id:'ast-find',placeholder:T('Поиск по '+registry.size+' командам на русском и английском','Search '+registry.size+' commands in English or Russian')});
  const list=el(m.body,'div','','ast-links');
  list.id='ast-results';
  search.setAttribute('aria-controls',list.id);
  search.autocomplete='off';search.spellcheck=false;
  const aliases={
    calibration:'криво бледное смещение съезжают пропуски тетрадь давление переплет контакт depth alignment ruled grid pen slips',
    axes:'плохо пишет механика буквы пропуски каретка калибровка осей не двигается weak ink loose holder misses',
    origin:'сетка нуль ноль первая строка зелёная линия откуда начинает сдвиг отсчёт левый верхний угол first ink point zero',
    preflight:'границы поля куда поставить перо до печати вылет холостой ход рамка точки clearance dry run',
    motion:'штрих скорость пробелы опускание нажим дрожание стирание тряска давление зет dot z up',
    transfer:'друг архив перенести сохранить экспорт backup zip import',
    table:'таблица вставить таблицу ворд эксель распознать таблицу odf spreadsheet merge',
    capture:'фото рукописный шрифт буквы бланк скан шрифта capture font',
    gcode:'гкод файл g-код gcode nc export сохранить без печати',
    run:'страницы порядок листы уведомление быстрее профили очередь pages speed notification',
    paths:'вектор контуры линии точки провести убрать дубли кривые vector edit nodes'
  };
  const groupFor=row=>['vector','qr','photo','read','cut'].includes(row.key)?4:
    ['pdf','sheet-link','tour'].includes(row.key)?5:row.group;
  for(const [key,row] of registry){
    row.terms=[...row.terms,aliases[key]||''];
  }
  function showRow(group,row){
    const b=el(group,'button','','ast-choice');b.type='button';b.id='ast-'+row.key;
    icon(b,row.icon||row.key);
    el(b,'strong',row.caption());el(b,'span',row.hint());
    b.onclick=()=>{
      try{localStorage.setItem(recentKey,JSON.stringify([row.key,...recent.filter(k=>k!==row.key)].slice(0,8)));}catch{}
      m.d.close();requestAnimationFrame(()=>Promise.resolve().then(()=>row.run()).catch(e=>alert(e.message)));
    };
  }
  function render(){
    list.replaceChildren();let count=0;
    for(const b of buttons){
      b.setAttribute('aria-pressed',String(scope.value===b.value));
      b.tabIndex=scope.value===b.value?0:-1;
    }
    const query=normalize(search.value);
    list.classList.toggle('is-searching',!!query);
    buttons[0].textContent=query?T('Все','All'):T('Каталог','Catalog');
    scope.options[0].text=query?T('Все разделы','All sections'):T('Каталог','Catalog');
    buttons[0].title=scope.options[0].text;
    const recentOnly=scope.value==='recent';
    const rows=recentOnly?recent.map(k=>registry.get(k)):
      [...registry.values()].sort((a,b)=>Number(b.key==='calibration')-Number(a.key==='calibration'));
    const candidates=rows.filter(row=>recentOnly||scope.value==='*'||groupFor(row)===+scope.value)
      .filter(row=>query||scope.value!=='*'||!row.shortcut);
    const rank=q=>candidates.map(row=>({row,score:relevance(row,q,groups.find(g=>+g.value===groupFor(row))?.text||'')}))
      .filter(hit=>hit.score).sort((a,b)=>b.score-a.score);
    let matches=rank(query);
    if(!matches.length&&query.length>=3){
      const lat='qwertyuiopasdfghjklzxcvbnm',cyr='йцукенгшщзфывапролдячсмить';
      const alt=[...query].map(ch=>cyr[lat.indexOf(ch)]||lat[cyr.indexOf(ch)]||ch).join('');
      if(alt!==query)matches=rank(alt);
    }
    const sections=query?[{text:T('Результаты поиска','Search results')}]:
      recentOnly?[scope.selectedOptions[0]]:groups;
    for(const {text:label,value} of sections){
      const items=matches.filter(({row})=>query||recentOnly||groupFor(row)===+value);
      if(!items.length)continue;
      const group=el(list,'section');el(group,'h3',label);
      for(const {row} of items){showRow(group,row);count++;}
    }
    if(!count){
      const empty=el(list,'div','','ast-empty');
      const filtered=scope.value!=='*';
      el(empty,'p',filtered?T('В этом разделе совпадений нет.','No matches in this section.'):
        T('Совпадений нет. Попробуйте другое название.','No matches. Try another name.'));
      btn(empty,filtered?T('Искать во всех разделах','Search all sections'):T('Очистить поиск','Clear search'),
        ()=>{scope.value='*';if(!filtered)search.value='';render();search.focus();});
    }
    list.scrollTop=0;
    m.message((query?T('Найдено ','Matches '):T('Инструментов ','Tools '))+count);
  }
  search.oninput=()=>{scope.value='*';render();};
  scope.onchange=render;render();
  search.onkeydown=e=>{
    if(e.isComposing)return;
    const first=list.querySelector('.ast-choice');
    if(e.key==='Enter'){e.preventDefault();if(!e.repeat&&normalize(search.value))first?.click();}
    if(e.key==='ArrowDown'){e.preventDefault();(first||list.querySelector('button'))?.focus();}
    if(e.key==='Escape'&&search.value){e.preventDefault();e.stopPropagation();search.value='';render();}
  };
  list.onkeydown=e=>{
    if(!['ArrowUp','ArrowDown'].includes(e.key))return;
    e.preventDefault();
    const items=[...list.querySelectorAll('button')];
    const index=items.indexOf(e.target)+(e.key==='ArrowUp'?-1:1);
    if(index<0)search.focus();else items[index]?.focus();
  };
  el(m.footer,'span',T('↑ ↓ Выбор   Enter Открыть   Esc Назад','↑ ↓ Select   Enter Open   Esc Back'),'ast-keys');
  btn(m.footer,T('Закрыть','Close'),()=>m.d.close());search.focus();
}
function launchTab(tab,button){
  document.querySelector('#main-nav [data-tab="'+tab+'"]')?.click();
  requestAnimationFrame(()=>{const b=id(button);if(!b||b.disabled)return alert(T('Откройте документ и дождитесь расчёта листа.','Open a document and wait for the page to render.'));b.click();});
}
window.arcticTools={T,id,el,btn,input,select,number,modal,download,open,register,launchTab,
  list:()=>Array.from(entries.values(),e=>({id:e.key,group:e.group,title:e.caption(),summary:e.hint()}))};
function exportChoice(){
  const m=modal('file-export-dialog',T('Экспорт документа','Export document'),id('project-file-menu').querySelector('summary'));
  if(!m)return;
  const choose=(host,key,format,ru,en)=>{
    const row=entries.get(key);
    const b=el(host,'button','','file-format');
    b.type='button';b.id='file-format-'+key;
    el(b,'strong',format);
    el(b,'span',T(ru,en));
    b.disabled=!row;
    b.onclick=()=>{
      m.d.close();
      requestAnimationFrame(()=>Promise.resolve().then(()=>row.run()).catch(e=>alert(e.message)));
    };
    return b;
  };
  const formats=el(m.body,'div','','file-formats');
  const first=choose(formats,'pdf','PDF','Сохранить почерк и расположение на листе','Keep handwriting and page layout');
  choose(formats,'word','Word · DOCX','Редактировать текст в Word. Переносы могут измениться.','Edit text in Word. Line breaks may change.');
  const more=el(formats,'details');
  el(more,'summary',T('Для плоттера','Plotter formats'));
  choose(more,'gcode','G-code','Сохранить команды в файл без запуска печати','Save commands to a file without printing');
  first.focus();
}

function fileActions(){
  const file=id('project-file-menu'),versions=file?.querySelector('.file-versions');
  if(!versions||id('file-notes'))return;
  const add=(target,key,iconName,ru,en,run)=>{
    const node=document.createElement('button');
    node.id=key;node.type='button';node.className='command-action';
    node.setAttribute('translate','no');node.setAttribute('aria-haspopup','dialog');
    icon(node,iconName);
    const label=el(node,'strong');
    const update=()=>label.textContent=T(ru,en);
    update();window.addEventListener('pero-language-change',update);
    node.onclick=()=>{
      file.open=false;
      file.querySelector('summary').focus();
      Promise.resolve().then(run).catch(e=>alert(e.message));
    };
    target.before(node);
  };
  add(versions,'file-export','pdf','Экспорт…','Export…',exportChoice);
  add(versions,'file-notes','notes','Мои записи','My notes',()=>entries.get('notes').run());
  register('file-export',5,'Экспорт документа','Export document','PDF, Word или G-code','PDF, Word or G-code',exportChoice);
}

function start(){
  if(window.PERO_EMBEDDED_WRITER&&window.parent!==window){
    document.addEventListener('keydown',e=>{
      if(e.defaultPrevented||e.isComposing||e.repeat||e.altKey||!e.ctrlKey||!e.shiftKey||e.code!=='KeyK')return;
      try{
        const doc=window.parent.document;
        if(!doc.querySelector('dialog[open]')&&doc.getElementById('ast-open')){
          e.preventDefault();doc.getElementById('ast-open').click();
        }
      }catch{}
    });
    return;
  }
  if(window.PERO_EMBEDDED_WRITER||window.PERO_TEXT_DRAFT||!id('main-nav')||id('ast-open'))return;
  if(document.querySelector('#project-file-menu .file-versions'))fileActions();
  else{
    const watcher=new MutationObserver(()=>{
      if(!document.querySelector('#project-file-menu .file-versions'))return;
      watcher.disconnect();fileActions();
    });
    watcher.observe(document.body,{childList:true,subtree:true});
  }
  const entry=el(id('main-nav'),'button','','ast-launch');
  entry.setAttribute('aria-keyshortcuts','Control+Shift+K');
  entry.id='ast-open';entry.type='button';entry.setAttribute('translate','no');entry.setAttribute('aria-haspopup','dialog');
  entry.innerHTML='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.4"/><rect x="14" y="3" width="7" height="7" rx="1.4"/><rect x="3" y="14" width="7" height="7" rx="1.4"/><path d="M17.5 13.5v8m-4-4h8"/></svg><span></span>';
  function language(){
    const label=T('Инструменты','Tools');entry.lastElementChild.textContent=label;
    entry.ariaLabel=label;entry.title=label+' (Ctrl+Shift+K)';
  }
  language();window.addEventListener('pero-language-change',language);
  entry.onclick=()=>{if(window.documentTools)open();};
  document.addEventListener('keydown',e=>{if(!e.defaultPrevented&&!e.isComposing&&!e.repeat&&!e.altKey&&e.ctrlKey&&e.shiftKey&&e.code==='KeyK'&&!document.querySelector('dialog[open]')){e.preventDefault();entry.click();}});
  register('calibration',2,'Калибровка тетради и пера','Paper and pen calibration','Высоты, сетка, проба нажима, люфт','Height map, grid, contact and backlash',()=>launchTab('visualizer','precision-open'));
  register('playback',2,'Симуляция и допечатка','Simulation and reprint','Участок листа, строка или буква','Page area, line or letter',()=>launchTab('visualizer','precision-sim-open'));
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();

