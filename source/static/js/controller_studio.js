/* GRBL session controls. No writes or enumeration on page load. */
(()=>{
'use strict';
const {T,id,el,btn,input,number,modal,download,register}=window.arcticTools;
const api=(body)=>window.documentTools.api('/api/controller-studio',body);
const definitions={
  0:['Длительность импульса, мкс','Pulse time, µs'],
  1:['Задержка отпускания моторов, мс','Idle lock delay, ms'],
  2:['Инверсия шагов','Step inversion'],3:['Направления осей','Direction inversion'],
  4:['Инверсия включения моторов','Invert step enable'],5:['Логика концевиков','Invert limit pins'],
  6:['Инверсия щупа','Invert probe'],10:['Поля отчёта о положении','Status output'],
  11:['Прохождение углов, мм','Junction deviation, mm'],12:['Допуск дуг, мм','Arc tolerance, mm'],
  13:['Отчёт позиции в дюймах','Report inches'],20:['Программные границы','Soft limits'],
  21:['Аппаратные концевики','Hard limits'],22:['Поиск начала координат','Homing cycle'],
  23:['Направления поиска нуля','Homing direction'],24:['Медленный поиск, мм/мин','Homing feed, mm/min'],
  25:['Быстрый поиск, мм/мин','Homing seek, mm/min'],26:['Фильтр концевиков, мс','Homing debounce, ms'],
  27:['Отвод от концевика, мм','Homing pull-off, mm'],30:['Максимум S','Maximum S'],
  31:['Минимум S','Minimum S'],32:['Режим лазера','Laser mode']
};
function describe(n){
  const axis='XYZ'[n%10];
  if(axis&&n>=100&&n<=132){
    const labels=[['Шагов на мм','Steps per mm'],['Скорость, мм/мин','Maximum rate, mm/min'],['Ускорение, мм/с²','Acceleration, mm/s²'],['Максимальный ход, мм','Maximum travel, mm']];
    return axis+' · '+T(...labels[Math.floor((n-100)/10)]);
  }
  return T(...(definitions[n]||['Параметр прошивки','Firmware setting']));
}
async function open(){
  const m=modal('controller-studio',T('Параметры GRBL','GRBL control'));
  if(!m)return;
  const [main,config,keys]=m.tabs([T('Подключение и ход','Connection and travel'),T('Параметры платы','Board settings'),T('Клавиши','Shortcuts')]);
  const panes=el(main,'div','','ast-panes'),left=el(panes,'section'),right=el(panes,'section');
  el(left,'h3',T('Восстановление USB','USB recovery'));
  const usb=el(left,'p','','ast-note');
  el(left,'p',T('При обрыве искать ту же плату 90 секунд по её серийному номеру. Один раз до ручного отключения или стопа. После проверки положения сами выберите начало допечатки.','On disconnect, look for the same serial number for 90 seconds. One attempt until Stop or manual disconnect. Check the position and choose where to reprint.'));
  const toggle=btn(left,T('Разрешить на сеанс','Arm for this session'),async()=>{
    const r=await api({action:'usb',enabled:!armed});state(r);
  },'cs-reconnect');
  let armed=false;
  function state(r){
    const phases={
      off:T('Отключено','Off'),armed:T('Ожидание обрыва USB','Monitoring USB'),waiting:T('Ищу плату…','Looking for board…'),
      checking:T('Проверяю состояние…','Checking state…'),restored:T('Связь восстановлена. Проверьте ноль.','Connected. Check the zero.'),
      manual:T('Подключите вручную.','Connect manually.')
    };
    armed=['armed','waiting','checking'].includes(r.usb);
    toggle.textContent=armed?T('Отключить поиск','Disable recovery'):T('Разрешить на сеанс','Arm for this session');
    usb.textContent=(r.connected?r.port+' · ':'')+phases[r.usb]+(r.message?' '+r.message:'');
  }
  el(right,'h3',T('Доступный ход от нуля','Travel from work zero'));
  const status=el(right,'p','','ast-note');
  el(right,'p',T('Введите измеренные пределы в мм с учётом направления осей. Проверяется основная печать до отправки, включая возврат. Для ручного перемещения нужны штатные ограничения платы.','Enter measured travel in mm with the signs of both axes. Checks the main print job including its return. Manual jogging needs controller limits.'));
  const grid=el(right,'div','','ast-grid');
  const controls=['X min','Y min','X max','Y max'].map((name,i)=>input(grid,name,'',{min:-2000,max:2000,step:.01,id:'cs-limit'+i,placeholder:'mm',required:true}));
  const row=el(right,'div','','ast-row');
  let measuredRevision, fromHere=false;
  function limits(r){
    if('revision' in r){measuredRevision=r.revision;fromHere=r.phase==='cancelled';}
    const values=r.limits;
    status.textContent=r.travel_stale ?
      T('Ноль изменился. Измерьте ход заново от точки старта. До этого печать с проверкой хода приостановлена.','The work origin changed. Measure travel again from the starting point before printing.') :
      values?'X '+values[0]+' … '+values[2]+'   Y '+values[1]+' … '+values[3]+' mm':T('Границы хода не заданы','No travel limits set');
    if(fromHere)status.textContent+=' '+T('Отсчёт от новой точки начала. После замера не сдвигайте ручку.','Measured from the next start. Keep the pen in place after measuring.');
    controls.forEach((v,i)=>v.value=r.travel_stale?'':values?.[i]??'');
  }
  btn(row,T('Применить на сеанс','Apply for this session'),async()=>limits(await api({action:'limits',limits:controls.map(number),revision:measuredRevision,at_next_zero:fromHere})),'cs-limit').classList.add('ast-primary');
  btn(row,T('Сбросить','Reset'),async()=>{
    if(confirm(T('Убрать дополнительную проверку хода?','Remove the additional travel check?')))limits(await api({action:'limits',limits:null,revision:measuredRevision}));
  });
  const commands=el(config,'div','','ast-row');
  const read=btn(commands,T('Прочитать с платы','Read from board'),async()=>render(await api({action:'read'})),'cs-read');
  read.classList.add('ast-primary');
  const save=btn(commands,T('Скачать копию','Download backup'),()=>{
    if(!snapshot)return;
    const cfg=Object.entries(snapshot.values).map(([k,v])=>'$'+k+'='+v).join('\n')+'\n';
    download(new Blob([cfg],{type:'text/plain'}),'Arctic-GRBL.txt');
  });
  save.disabled=true;
  const search=input(config,T('Поиск параметра','Find parameter'),'',{type:'search',placeholder:T('Например, $11 или угол','Try $11 or junction')});
  el(config,'p',T('Прочитайте настройки по USB или COM. Изменения доступны для $11 и $12 только после подтверждения. $11 влияет на прохождение углов. $12 применяется к дугам. Для штрихов из отрезков его изменение не ускорит печать.','Read over USB or COM. Only $11 and $12 can be edited with confirmation. $11 controls junction deviation, $12 affects arcs. Changing arc tolerance does not speed up line segments.'),'ast-note');
  const table=el(config,'table','','cs-config');
  const head=el(table,'thead'),tr=el(head,'tr');
  for(const col of ['ID',T('Параметр','Setting'),T('Значение','Value')])el(tr,'th',col).scope='col';
  const tbody=el(table,'tbody');
  let snapshot;
  function render(r){
    if(r)snapshot=r;
    save.disabled=!snapshot;
    const props=snapshot?.values||definitions;
    tbody.replaceChildren();
    for(const k of Object.keys(props)){
      const title=describe(+k);
      if(!('$'+k+' '+title).toLowerCase().includes(search.value.trim().toLowerCase()))continue;
      const tr=el(tbody,'tr');
      el(tr,'th','$'+k).scope='row';el(tr,'td',title);
      const value=el(tr,'td',snapshot?snapshot.values[k]:'…');
      if(!snapshot||!['11','12'].includes(k))continue;
      value.textContent='';
      const box=el(value,'div','','cs-edit');
      const n=input(box,'',snapshot.values[k],{min:.001,max:.05,step:.001,ariaLabel:title});
      btn(box,T('Записать','Write'),async()=>{
        const v=number(n);
        const info=snapshot.port+' · $'+k+' · '+snapshot.values[k]+' → '+v+' mm';
        if(!confirm(info+'\n'+T('Записать параметр в плату? Перед записью сохранится копия настроек.','Write to the controller? Current settings will be backed up first.')))return;
        const result=await api({action:'set',port:snapshot.port,previous:snapshot.values,key:k,value:v,confirmed:true});
        render(result);m.message(T('Подтверждено. Копия ','Verified. Backup ')+result.backup);
      });
    }
    if(!tbody.children.length)el(el(tbody,'tr'),'td',T('Ничего не найдено.','No results.')).colSpan=3;
  }
  search.oninput=()=>render();render();
  el(keys,'p',T('Клавиши управления печатью работают на вкладке печати, когда вы не вводите текст и закрыты диалоги.','Print shortcuts apply in Print when no dialog is open and text entry is inactive.'),'ast-note');
  for(const [code,ru,en] of [['Ctrl + P','Открыть печать и симуляцию','Open print and simulation'],['Пробел','Пауза или продолжение','Pause or resume'],['Esc','Отменить активную печать','Stop the current print'],['Ctrl + Shift + K','Инструменты','Tools'],['Ctrl + F','Поиск','Find'],['Ctrl + H','Замена','Replace']]){
    const row=el(keys,'p','','ast-row');el(row,'kbd',code==='Пробел'?T('Пробел','Space'):code);el(row,'span',T(ru,en));
  }
  el(keys,'p',T('Если плата сообщает текущую подачу в поле Ov, под ходом печати появится регулятор с шагом 10%. Меняется также скорость ходов Z. После завершения листа запрашивается 100%.','Boards reporting Ov expose 10% feed adjustments below print progress. This affects Z moves too. Arctic requests 100% at the end of the page.'));
  btn(m.footer,T('Закрыть','Close'),()=>m.d.close());
  try{const r=await api();state(r);limits(r);}
  catch(e){m.message(e.message,true);}
  let refresh=0;
  const poll=async()=>{if(!m.d.open)return;try{const r=await api();state(r);if(measuredRevision!==r.revision||fromHere!==(r.phase==='cancelled'))limits(r);}catch{}if(m.d.open)refresh=setTimeout(poll,2300);};
  if(m.d.open)refresh=setTimeout(poll,2300);
  m.d.addEventListener('close',()=>clearTimeout(refresh));
}
register('board',3,'Параметры GRBL','GRBL control','Ход, связь USB, настройки $ и горячие клавиши','Travel, USB recovery, $ settings and shortcuts',open);


let feed,amount,tip,liftPause,finish,pauseInfo,commands=[],running=false,waiting=false,last;
function stop(){
  if(window.visualizer?.isStreaming||running)window.visualizer?.stopPrint();
}
function sync(active){
  if(active===running)return;
  running=active;
  document.documentElement.classList.toggle('cs-printing',active);
  const dock=id('cs-docked-stop');
  if(dock)dock.hidden=!active;
  if(!active&&feed)feed.hidden=true;
  if(liftPause)liftPause.hidden=!active;
  if(finish&&!active)finish.hidden=true;
  if(pauseInfo&&!active)pauseInfo.hidden=true;
  if(!active)document.querySelectorAll('.cs-quick-stop').forEach(x=>x.remove());
  if(active)guardModal();
}
function guardModal(){
  if(!running)return;
  for(const d of document.querySelectorAll('dialog[open],div[role="dialog"][aria-modal="true"],.modal-backdrop:not(.hidden),.modal-overlay:not(.hidden)')){
    if(!d.getClientRects().length)continue;
    if(d.querySelector('.cs-quick-stop'))continue;
    const h=d.querySelector(':scope > header,.font-manager-header');
    const b=el(h||d,'button',T('Стоп','Stop'),'cs-quick-stop');
    if(!h){b.classList.add('cs-loose-stop');d.prepend(b);}
    b.type='button';b.onclick=stop;
    b.setAttribute('aria-label',T('Остановить печать','Stop printing'));
  }
}
function status(s){
  if(!feed)return;
  last=s;
  sync(!!(s?.streaming||s?.paused));
  if(running){
    liftPause.hidden=!!s.paused;
    finish.hidden=!s.pause_raised||!s.paused||!window.visualizer?._activePrintToken;
    liftPause.disabled=!!s.pause_pending||!window.visualizer?._activePrintToken;
    pauseInfo.hidden=!(s.paused||s.pause_pending);
    pauseInfo.textContent=s.pause_pending?T('Ждём полного подъёма. Для немедленной паузы нажмите «Пауза».','Waiting for a full lift. Press Pause to hold now.'):
      s.pause_raised?T('Перо поднято. Продолжение со следующей команды.','Pen lifted. Resume at the next command.'):
      T('Пауза в текущей точке. Перо может касаться бумаги.','Holding position. The pen may still touch the paper.');
  }
  const pct=s?.feed_override;
  feed.hidden=!running||s.bridge||!Number.isFinite(pct);
  if(feed.hidden)return;
  amount.textContent=pct+'%';
  commands.forEach(([b,step])=>b.disabled=waiting||!window.visualizer?._activePrintToken||
      (step!==0&&(s.feed_pending!=null||step+pct>150||step+pct<50))||
      (step===0&&pct===100&&s.feed_pending==null));
  tip.textContent=s.feed_pending!=null?T('Ожидаю ','Awaiting ')+s.feed_pending+'%':T('Все движения G1, включая Z','All G1 moves, including Z');
}
function ready(){
  const target=id('btn-start-print')?.closest('.print-actions');
  if(!target||id('cs-feed')||window.PERO_EMBEDDED_WRITER||window.PERO_TEXT_DRAFT)return;
  feed=document.createElement('section');feed.id='cs-feed';feed.hidden=true;feed.setAttribute('translate','no');
  id('print-live-tools').append(feed);
  liftPause=document.createElement('button');liftPause.type='button';liftPause.className='btn btn-secondary';liftPause.hidden=true;
  liftPause.id='cs-lift-pause';liftPause.setAttribute('translate','no');
  finish=document.createElement('button');finish.type='button';finish.className='btn btn-secondary';finish.hidden=true;
  finish.id='cs-finish-lift';finish.setAttribute('translate','no');
  const labelPause=()=>{
    liftPause.textContent=T('Пауза с подъёмом','Pause at next lift');
    finish.textContent=T('Завершить здесь','End job here');
    finish.title=T('Отменить оставшиеся команды и оставить ручку в этой точке','Discard unsent commands and stay here');
    liftPause.title=T('Дописать до ближайшего полного подъёма и дождаться команды продолжения','Continue to the next full lift and wait for Resume');
  };
  labelPause();window.addEventListener('pero-language-change',labelPause);
  liftPause.onclick=()=>window.visualizer?.pausePrint(true);
  target.before(liftPause);
  target.before(finish);
  finish.onclick=async()=>{
    const v=window.visualizer,token=v?._activePrintToken;
    if(!token||!v.isPaused||!last?.pause_raised||finish.disabled)return;
    finish.disabled=true;
    try{
      await window.documentTools.api('/api/finish-at-lift',{print_session:token});
      if(v._activePrintToken!==token)return;
      window.arcticRun?.clear();
      v._activePrintToken=v.printJob=null;v._alignmentTest=v._alignmentActive=v._newOrigin=false;
      v.restartDetail=T('Перо поднято и оставлено на месте. Перед новым заданием проверьте ноль.','Pen lifted and left in place. Check zero before starting a new job.');
      v.updateProgress({streaming:false,paused:false,total:0,completed:0,percent:0,remaining:0});
      v.updateRestartLabel();
      window.app?.updatePrintPageUI?.();
    }catch(error){alert(error.message);}
    finally{finish.disabled=false;}
  };
  pauseInfo=document.createElement('p');pauseInfo.id='cs-pause-info';pauseInfo.setAttribute('translate','no');pauseInfo.setAttribute('role','status');
  pauseInfo.hidden=true;target.before(pauseInfo);
  const row=el(feed,'div','','cs-feed-row');
  el(row,'span',T('Скорость','Feed'));
  amount=el(row,'output');amount.setAttribute('aria-live','polite');
  for(const [step,label] of [[-10,'−10'],[10,'+10'],[0,'100%']]){
    const b=el(row,'button',label,'cs-trim');
    b.type='button';b.ariaLabel=T('Скорость ','Feed ')+label+(step?'%':'');b.id='cs-step'+step;
    b.onclick=async()=>{
      waiting=true;status(last);
      try{
        const r=await api({action:'feed',print_session:window.visualizer._activePrintToken,step});
        if(last.feed_override!==r.pending)last.feed_pending=r.pending;
        waiting=false;status(last);
      }catch(e){waiting=false;status(last);tip.textContent=e.message;}
    };
    commands.push([b,step]);
  }
  tip=el(feed,'small');
  const dock=el(id('main-nav'),'button',T('Стоп','Stop'),'cs-print-stop');dock.hidden=true;
  dock.id='cs-docked-stop';dock.type='button';dock.onclick=stop;
  const guard=new MutationObserver(entries=>{
    if(!running)return;
    if(entries.some(r=>r.type==='attributes'?r.target.matches('dialog,[role="dialog"],.modal-backdrop,.modal-overlay'):
      [...r.addedNodes].some(n=>n.matches?.('dialog,[role="dialog"],.modal-backdrop,.modal-overlay'))))guardModal();
  });
  guard.observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['open','hidden','class','style']});
  document.addEventListener('keydown',e=>{
    if(e.defaultPrevented||e.isComposing||e.repeat||e.altKey||e.shiftKey||document.querySelector('dialog[open],.modal-overlay:not(.hidden):not([hidden])'))return;
    if((e.ctrlKey||e.metaKey)&&e.code==='KeyP'){
      e.preventDefault();document.querySelector('#main-nav [data-tab="visualizer"]')?.click();return;
    }
    const v=window.visualizer;
    if(!v?.isStreaming||e.ctrlKey||e.metaKey||!id('tab-visualizer')?.getClientRects().length)return;
    if(e.target.closest?.('input,textarea,select,[contenteditable=true]'))return;
    if(e.code==='Escape'){
      e.preventDefault();stop();
    }else if(e.code==='Space'&&!e.target.closest?.('button,a,summary,[role=button]')){
      e.preventDefault();if(v.isPaused)v.resumePrint();else v.pausePrint();
    }
  });
  window.addEventListener('pero-language-change',()=>{dock.textContent=T('Стоп','Stop');row.firstElementChild.textContent=T('Скорость','Feed');if(last)status(last);});
}
window.arcticController={open,status,sync};
document.addEventListener('keydown',e=>{
  if(e.code!=='Period'||!(e.ctrlKey||e.metaKey)||e.repeat||e.altKey||e.shiftKey)return;
  const v=(window.PERO_EMBEDDED_WRITER?window.parent:window).visualizer;
  if(v?.isStreaming||v?._startingPrint){
    e.preventDefault();e.stopImmediatePropagation();v.stopPrint();
  }
},true);
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready);else ready();
})();
