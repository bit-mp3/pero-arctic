/* Per-session motion overrides stay separate from imported and shared documents. */
(()=>{
'use strict';
const {T,id,el,btn,input,select,number,modal,register}=window.arcticTools;
let chosen=null,calibration=null,measured=null;
let beforeSimulation=null;
const storageKey='arctic.pen.motion.v1';
function read(){
  try{return JSON.parse(localStorage.getItem(storageKey)||'{}')||{};}catch{return {};}
}
function current(){
  const m=window.editor.buildCompilePayload().machine;
  return {up:m.pen_up_z,down:m.pen_down_z};
}
function active(){
  if(!chosen||!calibration)return null;
  if(Number.isFinite(chosen.contact)&&calibration.link!==window.visualizer?.link)return null;
  const up=Number(id('header-val-z-up')?.textContent),down=Number(id('header-val-z-down')?.textContent);
  return up===calibration.up&&down===calibration.down?chosen:null;
}
function recordContact(z){
  measured=Number.isFinite(z)?{...current(),z,link:window.visualizer?.link}:null;
  if(Number.isFinite(chosen?.contact)){
    chosen=calibration=null;
    window.editor.triggerRecompile();
  }
  sync();
}
function gridZero(ed){
  const origin=ed?.gridSettings?.gridOrigin;
  // Hiding the grid must not move the physical origin. Recheck pitch and
  // sheet dimensions even while the reference grid is hidden.
  if(!origin)return null;
  const {column,row,pitch,width,height}=origin;
  if(!Number.isInteger(column)||!Number.isInteger(row)||column<0||row<0||
    !Number.isFinite(pitch)||pitch<1||pitch>50||ed.gridSettings.cellMm!==pitch||
    width!==ed.pageWidth||height!==ed.pageHeight||column*pitch>width+.000001||row*pitch>height+.000001)return null;
  return {pitch,column,row};
}
function sync(){
  const button=id('motion-open');
  const tip=id('print-finish-note');
  if(tip)tip.textContent=active()?.stay?T('После завершения перо поднимется и останется в конце последнего штриха.','On completion the pen will lift and stay at the last stroke.'):T('После завершения перо поднимется и вернётся в рабочий ноль.','On completion the pen will lift and return to work zero.');
  if(button)button.textContent=T('Перо и начало координат','Pen and origin')+((active()||gridZero(window.editor))?' · '+T('настроено','active'):'');
}
function open(initial=0){
  const ed=window.editor,v=window.visualizer,t=window.documentTools;
  if(!t||!ed||!v)return;
  const m=modal('motion-studio',T('Перо и начало координат','Pen and origin'));
  if(!m)return;
  const [pen,zero,clock,log]=m.tabs([T('Движение','Motion'),T('Ноль и первая строка','Origin and start row'),T('Время подъёма','Lift time'),T('Расход ручки','Pen usage')],initial);
  const {up,down}=current(), prefs=active()||read(),values={};
  const guarded=()=>{if(v.printRangeLocked||v.isPaused||v.isStreaming||v._startingPrint)throw Error(T('Завершите печать перед настройкой.','Finish printing before making changes.'));};
  const fields=el(pen,'div','','ast-panes'),left=el(fields,'div'),right=el(fields,'div');
  el(left,'h3',T('Нажим, мм по Z','Pressure in mm of Z'));
  const axes=el(left,'div','','ast-grid');
  function setting(parent,key,label,max,step=.01){
    const value=Number(prefs[key]);
    values[key]=input(parent,label,Number.isFinite(value)?value:0,{min:0,max,step,required:true,id:'mp-'+key});
  }
  setting(axes,'direction',T('Ослабить штрих вверх','Lighten upstrokes'),1);
  setting(axes,'jitter',T('Разброс по буквам','Letter variation'),1);
  setting(axes,'lighter',T('Разница групп','Tier spread'),1);
  setting(axes,'retrace',T('Повтор по линии','Retrace limit'),5,.05);
  const link=v.link;
  const known=measured?.link===link&&measured?.up===up&&measured?.down===down?measured.z:null;
  const contactZ=active()?.contact??known;
  const contactOn=input(left,T('Учитывать проверенное касание','Limit relief using measured contact'),Number.isFinite(contactZ),{type:'checkbox',id:'mp-contact-on'});
  const contact=input(left,T('Касание Z, мм','Contact Z, mm'),contactZ,{min:Math.min(up,down),max:Math.max(up,down),step:.01,id:'mp-contact',required:true});
  const message=el(left,'div','','ast-note');
  const maxRelief=()=>{
    const gap=Math.sign(down-up)*(down-contact.valueAsNumber);
    return !contactOn.checked?Infinity:Math.max(0,Math.floor(70*gap+1e-8)/100);
  };
  const plot=el(left,'canvas','','ast-plot');plot.width=630;plot.height=160;plot.style.marginTop='16px';
  plot.setAttribute('aria-label',T('Пример изменения нажима','Pressure preview'));
  const p=plot.getContext('2d'),caption=el(left,'output','','ast-summary');
  function chart(){
    const a=+values.direction.value,b=+values.jitter.value,c=+values.lighter.value,limit=maxRelief();
    contact.disabled=!contactOn.checked;
    const valid=contact.checkValidity()&&Math.abs(contact.valueAsNumber-up)>=.09999;
    message.textContent=contactOn.checked?(valid?T('Ослабление до ','Relief up to ')+limit.toFixed(2)+T(' мм. На бумаге остаётся минимум 30% заданного прижима по Z.',' mm. At least 30% of the set Z overtravel is retained.'):
      T('Введите высоту первого чёткого штриха.','Enter the height of the first clear stroke.')):
      T('При пропусках букв укажите Z первого чёткого штриха из пробы.','If letters skip, enter Z from the first clear trial stroke.');
    p.clearRect(0,0,630,160);p.lineCap='round';p.lineJoin='round';
    p.strokeStyle='#c2d5e0';p.beginPath();p.moveTo(20,120);p.lineTo(610,120);p.stroke();
    for(let i=0;i<5;i++){
      const delta=b*((i*41)%100)/100+c*(4-i)/4;
      for(let j=1;j<=80;j++){
        const point=n=>[27+i*118+1.25*n,120-87*Math.pow(Math.sin(n/80*Math.PI),2)];
        const factor=1-Math.min(.94,valid?limit:Infinity,delta+a*Math.max(0,Math.sin(j/40*Math.PI)));
        p.strokeStyle='rgba(16, 73, 143,'+(.35+factor*.62)+')';p.lineWidth=2+5*factor;
        p.beginPath();p.moveTo(...point(j-1));p.lineTo(...point(j));p.stroke();
      }
    }
    const lift=Math.min(a+b+c+Number(values.glide?.value||0),valid?limit:Infinity);
    caption.textContent='Z '+down+' → '+Number((down-Math.sign(down-up)*lift).toFixed(2))+' '+T('мм','mm');
  }
  chart();pen.addEventListener('input',chart);
  el(right,'h3',T('Подъём и опускание','Lifting and lowering'));
  const lifts=el(right,'div','','ast-grid');
  setting(lifts,'low',T('В строке, мм','Short lift, mm'),5);
  setting(lifts,'approach',T('Плавный ход, мм','Soft descent, mm'),2);
  setting(lifts,'dwell',T('До письма, мс','Before writing, ms'),1000,1);
  setting(lifts,'lift_wait',T('До переезда, мс','Before travel, ms'),1000,1);
  setting(lifts,'glide',T('Касание на ходу, мм','Moving contact, mm'),.5);
  const stay=input(right,T('После листа оставить перо в конце','Stay at the last stroke after a page'),!!prefs.stay,{type:'checkbox',id:'mp-stay'});
  el(right,'p',T('Касание на ходу облегчает начало и конец длинных штрихов. При пропусках букв оставьте 0. Для проверки используйте виртуальный лист.','Moving contact lightens the ends of long strokes. Leave at 0 if your pen skips. Try it on virtual paper first.'),'ast-note');
  el(right,'p',T('Ноль оставляет обычный режим. Короткий подъём действует на переездах до 5 мм в одной строке без карты высот. Плавный ход замедляет конец опускания.','Zero keeps the normal setting. Short lifts apply to travel up to 5 mm within a line on a flat sheet. Soft descent slows the end of the downward move.'),'ast-note');
  el(pen,'h3',T('Группы символов от лёгкого к обычному','Character tiers from light to normal'));
  const tiers=el(pen,'div','','ast-levels');
  const groups=[1,2,3,4,5].map((n,i)=>input(tiers,T('Группа ','Tier ')+n,prefs.tiers?.[i]||'',{maxLength:400,placeholder:['.,','123','abc','АБВ',''][i]}));
  el(pen,'p',T('Поля с примерами можно оставить пустыми. Поправки идут только в сторону подъёма. Активны до смены Z или перезапуска. Проверяйте на черновике.','Leave the example fields empty to skip tiers. Settings only lighten the pen and expire on Z changes or restart. Test on scrap paper.'),'ast-note');
  async function refresh(){
    ed.triggerRecompile();await ed.flushCompilation();sync();
  }
  const actions=el(m.footer,'div','','ast-row');
  actions.id='mp-actions';
  btn(actions,T('Применить к печати','Apply to printing'),async()=>{
    guarded();const cfg=Object.fromEntries(Object.entries(values).map(([k,node])=>[k,number(node)]));
    cfg.tiers=groups.map(g=>g.value);const now=current();
    if(now.up!==up||now.down!==down)throw Error(T('Положение пера изменилось. Откройте настройки заново.','Z has changed. Reopen this window.'));
    cfg.stay=stay.checked;
    if(contactOn.checked){
      cfg.contact=number(contact);
      if(v.link!==link||Math.abs(cfg.contact-up)<.09999)throw Error(T('Проверьте подключение и высоту касания.','Check the connection and contact height.'));
      now.link=link;
    }
    const delta=cfg.lighter+cfg.direction+cfg.jitter+cfg.glide;
    const clearance=contactOn.checked?Math.abs(down-cfg.contact):delta;
    if(delta>Math.min(1,Math.abs(up-down)-.1)+.00001 || cfg.low&&(cfg.low<clearance+.09999||cfg.low>Math.abs(up-down))||cfg.approach>Math.abs(up-down))throw Error(T('Суммарная поправка до 1 мм. Проверьте ход пера и запас подъёма 0,1 мм.','Maximum total adjustment is 1 mm. Check the travel and allow 0.1 mm clearance.'));
    const all=Array.from(cfg.tiers.join(''));
    if(new Set(all).size!==all.length)throw Error(T('Каждый символ можно указать только один раз.','Each character may only occur once.'));
    chosen=cfg.stay||contactOn.checked||Object.values(values).some(x=>Number(x.value)>0)?cfg:null;calibration=now;
    measured=contactOn.checked?{up,down,z:cfg.contact,link}:null;
    if(!beforeSimulation)try{const settings={...cfg};delete settings.contact;localStorage.setItem(storageKey,JSON.stringify(settings));}catch{}
    await refresh();
    m.message(T('Применено. Подъёмов сэкономлено ','Applied. Lifts saved ')+(v.stats?.saved_lifts||0));
  },'mp-save').classList.add('ast-primary');
  btn(actions,T('Обычный режим','Default motion'),async()=>{
    guarded();chosen=calibration=measured=null;stay.checked=contactOn.checked=false;contact.value='';Object.values(values).forEach(n=>n.value=0);groups.forEach(n=>n.value='');
    if(!beforeSimulation)try{localStorage.removeItem(storageKey);}catch{}
    chart();await refresh();m.message(T('Обычные движения пера.','Default motion restored.'));
  },'mp-reset');

  function placement(){
    const anchor=window.arcticOrigin;
    if(!anchor)return;
    const squared=ed.gridType==='squared',ruled=ed.gridType==='lined',pitch=ed.gridSettings.cellMm;
    const frame=el(zero,'div','','ast-panes'),controls=el(frame,'div'),view=el(frame,'div');
    const mode=select(controls,T('Что под ручкой при старте','Pen position at start'),anchor.options(),anchor.current());
    mode.id='mp-reference';
    const help=el(controls,'p','','ast-note');
    const cells=el(controls,'div','','ast-grid');
    const col=input(cells,T('Вправо, клеток','Cells right'),gridZero(ed)?.column??1,{min:0,max:Math.floor(ed.pageWidth/pitch),step:1,id:'mp-col'});
    const row=input(cells,T('Вниз, клеток','Cells down'),gridZero(ed)?.row??1,{min:0,max:Math.floor(ed.pageHeight/pitch),step:1,id:'mp-row'});
    const resume=el(controls,'div');
    el(resume,'h3',T('Допись в тетрадь','Continue on used paper'));
    const numberField=input(resume,T('Начать с линии №, 0 по полям','Start on rule no., 0 for automatic'),ed.gridSettings.firstRule||0,
      {min:0,max:2000,step:1,id:'mp-rule',required:true});
    const note=el(resume,'div','','ast-rule-hint');
    const apply=btn(m.footer,T('Применить к листу','Apply to page'),commit,'mp-origin');
    apply.classList.add('ast-primary');
    el(controls,'p',T('Координаты станка сохраняются отдельно кнопкой «Запомнить точку XY» в разделе «Печать» > «Перо и бумага». Проверьте запас хода до печати.',
      'Set the machine origin separately with Set XY zero here in Print > Pen and paper. Check available travel before plotting.'));
    const title=el(view,'h3');
    const canvas=el(view,'canvas','','ast-plot ast-origin');
    canvas.setAttribute('role','img');
    const desc=el(view,'output','','ast-summary');
    const c=canvas.getContext('2d');canvas.width=700;canvas.height=700;
    const s=634/Math.max(ed.pageWidth,ed.pageHeight),dx=(700-ed.pageWidth*s)/2,dy=(700-ed.pageHeight*s)/2;
    const mm=x=>new Intl.NumberFormat(T('ru-RU','en-US'),{maximumFractionDigits:2}).format(x);
    function paint(){
      const grid=mode.value==='grid',gs=ed.gridSettings;
      cells.hidden=!grid;
      resume.hidden=!(squared||ruled);
      const n=numberField.valueAsNumber,top=anchor.rule(n);
      const validRule=resume.hidden||numberField.checkValidity()&&(n===0||top!==null);
      const keepCrossing=!squared&&!!gridZero(ed);
      cells.hidden=!grid||keepCrossing;
      const validGrid=!grid||keepCrossing||squared&&[col,row].every(a=>a.value!==''&&a.checkValidity());
      apply.disabled=!validRule||!validGrid;
      const ru=T(' мм',' mm');
      help.textContent=grid?keepCrossing?T('Сохранена точка на бумаге. Для смены пересечения включите клетку.','The point on the sheet is preserved. Show the grid to pick a different crossing.'):
        squared?T('Считайте от верхнего левого угла или нажмите на схему.','Count from the top left or click the diagram.'):
        T('Сначала включите клетку в разметке.','Choose grid paper in Layout first.'):anchor.explain(mode.value);
      note.textContent=!validRule?T('Выберите линию внутри полей.','Choose a rule inside the page margins.'):
        n>0?T('Первый лист с высоты ','First page starts ')+mm(top)+ru+T(' от верха. Дальше обычная разметка. Письмо по линиям включится.',' from top. Later pages keep normal margins. Snapping will turn on.'):
        T('Для начатого листа укажите номер линии сверху. На следующих листах сохранятся поля.','Count rules from the top of the first sheet. Later pages keep their margins.');
      const vstat=v.stats||{};
      const X=Number(vstat.print_origin_x)||0,Y=Number(vstat.print_origin_y)||0;
      const [x,y]=grid&&validGrid?[+col.value*pitch,+row.value*pitch]:
        ({0:[X,Y],90:[Y,ed.pageHeight-X],180:[ed.pageWidth-X,ed.pageHeight-Y],270:[ed.pageWidth-Y,X]})[vstat.rotation||0];
      title.textContent=grid&&validGrid?T('Выбранное пересечение','Selected crossing'):T('Ноль на текущем листе','Current sheet origin');
      c.clearRect(0,0,700,700);c.save();c.translate(dx,dy);c.scale(s,s);
      c.fillStyle='#fff';c.fillRect(0,0,ed.pageWidth,ed.pageHeight);
      c.strokeStyle='#bacfe1';c.lineWidth=.85/s;c.beginPath();
      if(squared)for(let k=pitch;k<ed.pageWidth;k+=pitch){c.moveTo(k,0);c.lineTo(k,ed.pageHeight);}
      if(squared||ruled){
        const interval=squared?pitch:gs.lineMode==='count'?Math.max(1,ed.pageHeight-ed.marginTop-ed.marginBottom)/(gs.lineCount-1):gs.ruleMm;
        for(let k=squared?pitch:ed.marginTop;k<=ed.pageHeight;k+=interval){c.moveTo(0,k);c.lineTo(ed.pageWidth,k);}
      }
      c.stroke();c.strokeStyle='#577087';c.strokeRect(0,0,ed.pageWidth,ed.pageHeight);
      if(ed._inkPath){c.strokeStyle='#385586';c.lineWidth=.36;c.stroke(ed._inkPath);}
      if(top&&ed.activePageIdx===0){
        c.strokeStyle='#c97035';c.lineWidth=2/s;c.setLineDash([6/s,3/s]);c.beginPath();
        c.moveTo(0,top);c.lineTo(ed.pageWidth,top);c.stroke();c.setLineDash([]);
      }
      c.strokeStyle='#00744b';c.lineWidth=3/s;c.beginPath();c.arc(x,y,14/s,0,Math.PI*2);c.stroke();
      c.beginPath();c.moveTo(x-25/s,y);c.lineTo(x+25/s,y);c.moveTo(x,y-25/s);c.lineTo(x,y+25/s);c.stroke();c.restore();
      desc.textContent='X '+mm(x)+' · Y '+mm(y)+ru+T(' от угла',' from corner');
      canvas.setAttribute('aria-label',title.textContent+'. '+desc.textContent);
      canvas.style.cursor=squared?'crosshair':'default';
    }
    canvas.onclick=e=>{
      if(!squared)return;
      const r=canvas.getBoundingClientRect(),size=Math.min(r.width,r.height);
      mode.value='grid';
      col.value=Math.max(0,Math.min(+col.max,Math.round(((e.clientX-r.left-(r.width-size)/2)/size*700-dx)/(s*pitch))));
      row.value=Math.max(0,Math.min(+row.max,Math.round(((e.clientY-r.top-(r.height-size)/2)/size*700-dy)/(s*pitch))));
      paint();
    };
    async function commit(){
      guarded();
      const n=resume.hidden?0:number(numberField),gs=ed.gridSettings;
      if(n&&!anchor.rule(n))throw Error(T('Выберите линию внутри полей.','Choose a rule inside the margins.'));
      if(mode.value==='grid'){
        if(!squared&&!gridZero(ed)||ed.gridSettings.cellMm!==pitch)throw Error(T('Включите клетку в разметке.','Choose grid paper in Layout.'));
        const next={column:number(col),row:number(row),pitch,width:ed.pageWidth,height:ed.pageHeight};
        ed.history?.push(T('Начальная строка','Start row'));
        Object.assign(gs,{gridOrigin:next,zeroAtFirstStroke:false,zeroOnBaseline:false,
          zeroAtFirstLineX:false,keepPageOrigin:false});
      }else await anchor.change(mode.value);
      if(!resume.hidden)gs.firstRule=n;
      if(n&&!gs.writeOnLines){
        gs.manualSpacing=ed.lineSpacing;gs.manualCompact=!!ed.realism.compact_lines;
        ed.realism.compact_lines=false;gs.writeOnLines=true;
      }
      ed.render();ed.triggerRecompile();sync();
      if(!await ed.flushCompilation())throw Error(T('Проверьте параметры листа.','Check page settings.'));
      window.app.flushAutosave?.();paint();
      m.message(T('Точка на листе обновлена. Ручка не двигалась.','Page origin updated. No movement was sent.'));
    }
    col.oninput=row.oninput=mode.onchange=numberField.oninput=paint;
    paint();
  }
  placement();

  el(clock,'h3',T('Один цикл опускания и подъёма','One lowering and lifting cycle'));
  el(clock,'p',T('На черновике ручка опустится на месте и поднимется. Оси X и Y останутся на месте. Замер включает задержку связи и ответ Idle, датчика касания нет.','On scrap paper, the pen lowers and rises in place without moving X or Y. Includes communication and Idle latency. No contact sensor is used.'));
  const timeBox=el(clock,'div','','ast-grid');
  const feed=input(timeBox,T('Скорость Z, мм/мин','Z feed, mm/min'),500,{min:50,max:600,step:1});
  el(timeBox,'output','Z '+up+' → '+down+' → '+up+' '+T('мм','mm'),'ast-summary');
  const result=el(clock,'output','','ast-summary');
  btn(clock,T('Измерить на черновике','Measure on scrap'),async()=>{
    guarded();const speed=number(feed);
    if(!confirm(T('Проверьте крепление и свободный ход Z. Опустить ручку до ','Check the holder and Z clearance. Lower the pen to ')+down+T(' мм и поднять до ',' mm and raise to ')+up+T(' мм?',' mm?')))return;
    const {timing}=await t.api('/api/lift-time',{up,down,feed:speed,confirmed:true});
    result.textContent='↓ '+timing.down+' '+T('мс','ms')+'    ↑ '+timing.up+' '+T('мс','ms');
  },'mp-measure').classList.add('ast-primary');
  btn(clock,T('Аварийный стоп','Emergency stop'),()=>{m.d.close();return v.stopPrint();},'mp-stop').classList.add('btn-danger');
  el(log,'h3',T('Счётчик по ручкам','Per-pen counter'));
  el(log,'p',T('Оценка длины по принятым командам. В прерванном задании часть команд могла остаться в буфере. Симуляции не учитываются.','Estimated from accepted moves. Stopped jobs can have buffered moves. Simulations are excluded.'));
  const choices=el(log,'div','','ast-grid');
  const names=select(choices,T('Выбранная ручка','Selected pen'),[]),name=input(choices,T('Другая ручка','Another pen'),'',{maxLength:48});
  const totals=el(log,'div','','ast-note');
  async function update(data){
    const r=await t.api('/api/pen-counts',data);
    const all=Array.from(new Set([r.selected,...Object.keys(r.pens)]));names.replaceChildren(...all.map(k=>new Option(k,k)));names.value=r.selected;
    const p=r.pens[r.selected]||{};totals.replaceChildren();
    el(totals,'h3',((p.mm||0)/1000).toFixed(2)+' '+T('м чернил','m of ink')+' · '+(p.lifts||0)+' '+T('подъёмов','lifts'));
    el(totals,'span',T('Завершено ','Completed ')+(p.jobs||0)+T(' · Прервано ',' · Partial ')+(p.partial||0)+' · '+Math.round((p.seconds||0)/60)+T(' мин',' min'));
  }
  names.onchange=()=>update({action:'select',name:names.value}).catch(e=>m.message(e.message,true));
  btn(log,T('Выбрать новую','Select new pen'),async()=>{await update({action:'select',name:name.value});name.value='';});
  btn(log,T('Сбросить счётчик','Reset counter'),()=>{if(confirm(T('Обнулить только эту ручку?','Reset this pen only?')))return update({action:'reset'});});
  const pages=()=>{actions.hidden=pen.hidden;const b=id('mp-origin');if(b)b.hidden=zero.hidden;};
  const watch=new MutationObserver(pages);
  for(const node of [pen,zero])watch.observe(node,{attributes:true,attributeFilter:['hidden']});
  m.d.addEventListener('close',()=>watch.disconnect(),{once:true});
  pages();
  update().catch(e=>m.message(e.message,true));btn(m.footer,T('Закрыть','Close'),()=>m.d.close());
}
function simulation(enabled){
  if(enabled&&!beforeSimulation){
    beforeSimulation={chosen,calibration,measured};
    measured=null;
  }else if(!enabled&&beforeSimulation){
    ({chosen,calibration,measured}=beforeSimulation);
    beforeSimulation=null;
    sync();
  }
}
window.motionStudio={profile:active,gridZero,open,simulation,recordContact,clearGrid(){delete window.editor.gridSettings.gridOrigin;sync();}};
register('motion',2,'Движение пера','Pen motion','Нажим по буквам, короткий подъём, время и расход','Pressure tiers, short lifts, timing and pen usage',()=>open());
register('origin',2,'Ноль и первая строка','Origin and start row','Первая буква, угол листа, клетка или допись с нужной строки','First stroke, corner, grid crossing or start on a rule',()=>open(1));
const anchor=id('precision-open');
if(anchor){
  const b=document.createElement('button');b.type='button';b.className=anchor.className;b.id='motion-open';b.setAttribute('translate','no');anchor.after(b);
  b.onclick=()=>open();sync();window.addEventListener('pero-language-change',sync);
}
})();

