/* Export independent GRBL Z jobs from the same layout snapshot used for printing. */
(()=>{
'use strict';
if(window.PERO_EMBEDDED_WRITER||window.PERO_TEXT_DRAFT)return;
const {T,el,btn,input,select,download,modal,register}=window.arcticTools;

async function open(){
  const ed=window.editor,v=window.visualizer;
  if(!ed||!v)return;
  const m=modal('grbl-export',T('Сохранить G-code','Save G-code'));
  if(!m)return;
  const changed=()=>Error(T('Дождитесь расчёта листов и откройте экспорт заново.','Wait for the pages to render, then reopen export.'));
  try{
    m.message(T('Обновление страниц…','Refreshing pages…'));
    await window.app.sessionReady;
    if(!await ed.flushCompilation())throw changed();
  }catch(e){m.message(e.message,true);return;}
  if(!m.d.open)return;
  const total=ed.totalPages,current=ed.activePageIdx;
  const revision=ed._pagePreviewRevision;
  const unchanged=()=>ed._pagePreviewRevision===revision&&ed.activePageIdx===current&&ed.totalPages===total;
  const row=el(m.body,'div','','ast-grid');
  const scope=select(row,T('Что сохранить','Export'),[
    ['one',T('Лист ','Page ')+(current+1)],['all',T('Все листы','All pages')],
    ['list',T('Указать номера','Choose pages')],['part',T('Выделенные штрихи','Selected strokes')]
  ],v.hasRange?'part':'one');
  scope.id='gc-scope';
  const mode=select(row,T('Движение пера','Pen motion'),[
    ['plot',T('Обычная печать','Plot')],
    ['frame',T('Только рамка, перо поднято','Outline, pen up')],
    ['travel',T('Весь путь, перо поднято','Full path, pen up')]
  ]);
  mode.id='gc-mode';
  const pages=input(m.body,T('Страницы по порядку, например 3, 1, 4-6','Pages in order, e.g. 3, 1, 4-6'),current+1,{id:'gc-pages',maxLength:20000});
  const summary=el(m.body,'p','','ast-note');summary.id='gc-summary';
  el(m.body,'h3',T('Контроллер GRBL с осью Z','GRBL with a Z axis'));
  const detail=el(m.body,'p');
  el(m.body,'p',T('Каждый лист начинается со своего рабочего нуля. Проверьте ноль и Z на станке. Привязка к сетке по точкам конкретного листа в файл не переносится.',
    'Each page uses a separate work zero. Verify the origin and Z at the machine. Measured sheet calibration is not portable.'));
  el(m.body,'p',T('Сохранение не запускает плоттер. Для других типов привода откройте «Профили контроллеров».',
    'Saving does not start the plotter. For other actuators use Controller profiles.'));
  const save=btn(m.footer,'',send,'gc-save');save.classList.add('ast-primary');
  btn(m.footer,T('Закрыть','Close'),()=>m.d.close(),'gc-close');
  const items=()=>scope.value==='all'?Array.from({length:total},(_,i)=>i):scope.value==='list'?window.arcticRun.parse(pages.value,total):[current];
  function update(){
    m.message();summary.textContent='';
    pages.parentElement.hidden=scope.value!=='list';
    save.disabled=true;
    save.textContent=T('Сохранить G-code','Save G-code');
    try{
      const indexes=items();
      if(indexes.length>100)throw Error(T('Выберите до 100 страниц за раз.','Select up to 100 pages at once.'));
      const machine=ed.buildCompilePayload().machine;
      detail.textContent=T('Подъём ','Lift ')+machine.pen_up_z+T(' мм',' mm')+(mode.value==='plot'?
        T(' · касание ',' · contact ')+machine.pen_down_z+T(' мм',' mm'):T(' · без касания',' · no contact'));
      if(scope.value==='part'&&!v.hasRange)throw Error(T('Сначала выделите область или диапазон штрихов в печати.','Select an area or stroke range in Print first.'));
      const selected=scope.value==='part'?v.exportRange(true):null;
      summary.textContent=selected?T('Штрихов в выделении ','Selected strokes ')+selected.strokes.length:
        indexes.length===1?T('Один файл .gcode для листа ','One .gcode file for page ')+(indexes[0]+1):
        T('Файлов в ZIP ','Files in ZIP ')+indexes.length+T('. Порядок печати ','. Print order ')+indexes.map(i=>i+1).join(', ');
      if(indexes.length>1)save.textContent=T('Сохранить ZIP','Save ZIP');
      save.disabled=false;
    }catch(e){m.message(e.message,true);}
  }
  async function send(){
    const controls=[save,scope,mode,pages];
    controls.forEach(b=>b.disabled=true);
    try{
      m.message(T('Подготовка файлов…','Preparing files…'));
      if(!await ed.flushCompilation()||!unchanged())throw changed();
      if(!m.d.open)return;
      const indexes=items(), part=scope.value==='part'?v.exportRange(true):null;
      if(v.printRangeLocked)
        throw Error(T('Дождитесь окончания печати и откройте экспорт заново.','Finish printing and reopen export.'));
      const payload={document:ed.buildCompilePayload(),pages:indexes,mode:mode.value};
      if(part)payload.selection={strokes:part.strokes,intervals:part.intervals};
      const response=await fetch('/api/export/grbl',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
      if(!m.d.open)return;
      if(!response.ok){
        const err=await response.json().catch(()=>({}));
        throw Error(T(err.error||'Не удалось сохранить файл.','Check page bounds, missing symbols, calibration and your selection.'));
      }
      const filename=/filename="([\w.-]+)"/.exec(response.headers.get('Content-Disposition'))?.[1];
      if(!filename)throw Error(T('Нет файла для скачивания.','Missing file.'));
      const blob=await response.blob();
      if(!m.d.open)return;
      if(!unchanged())throw changed();
      if(part&&!part.valid())throw Error(T('Выделение изменилось. Выберите штрихи заново.','Selection changed. Select strokes again.'));
      download(blob,filename);
      m.message(T('Сформирован ','Prepared ')+filename);
    }finally{controls.forEach(b=>b.disabled=false);}
  }
  scope.onchange=mode.onchange=pages.oninput=update;
  update();
}
register('gcode',5,'Сохранить G-code','Save G-code','GRBL с осью Z, листы в ZIP, выделение, холостой прогон','GRBL Z, pages in ZIP, selection, dry run',open);
})();

