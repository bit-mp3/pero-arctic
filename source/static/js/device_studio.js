/* Alternate controller jobs use a reviewed server-built plan, never free-form G-code. */
(()=>{
'use strict';
const {T,id,el,btn,input,select,number,modal,download,register}=window.arcticTools;
const api=(body)=>window.documentTools.api('/api/device-profile',body);
const labels=()=>({idle:T('Ожидание','Idle'),connecting:T('Проверка контроллера','Checking controller'),printing:T('Печать','Printing'),pausing:T('Завершение движения','Completing queued moves'),paused:T('Пауза','Paused'),finishing:T('Ожидание остановки','Waiting for motion to finish'),failed:T('Ошибка','Failed'),stopping:T('Остановка','Stopping'),cancelled:T('Отменено','Cancelled'),done:T('Готово','Done')});
function open(){
  const m=modal('device-studio',T('Профили контроллеров','Controller profiles'));
  if(!m)return;
  const ed=window.editor,v=window.visualizer,info=el(m.body,'p',T('Для обычной печати GRBL по Z используйте «Печать». Здесь можно подготовить файл или отдельное задание для другого привода.','Use Print for regular GRBL Z jobs. Here you can export a file or run a separate job on another drive.'),'ast-note');
  const panel=el(m.body,'fieldset','','ast-device'),panes=el(panel,'div','','ast-panes');
  const left=el(panes,'section'),right=el(panes,'section');
  const modes=[['grbl_z','GRBL / Z'],['grbl_servo',T('GRBL / сервопривод M3 S','GRBL / servo M3 S')],['grbl_valve',T('GRBL / электромагнит M8','GRBL / solenoid M8')],['marlin_z','Marlin / Z'],['marlin_servo',T('Marlin / серво M280','Marlin / servo M280')],['ebb','EiBotBoard / EBB']];
  modes.push(['marlin_e',T('Marlin / E · только файл','Marlin / E · file only')]);
  const mode=select(left,T('Контроллер и подъём','Board and lift'),modes);mode.id='ds-mode';
  const fields={};
  function num(parent,k,ru,en,value,min,max,step=1){fields[k]=input(parent,T(ru,en),value,{min,max,step,required:true,id:'ds-'+k});return fields[k];}
  const rate=el(left,'div','','ast-grid');
  num(rate,'feed','Письмо, мм/мин','Draw, mm/min',900,50,15000);num(rate,'travel','Переезд, мм/мин','Travel, mm/min',1500,50,15000);
  const height=el(left,'div','','ast-grid');
  const machine=ed.buildCompilePayload().machine;
  num(height,'up','Z вверх, мм','Z up, mm',machine.pen_up_z,-100,100,.01);num(height,'down','Z вниз, мм','Z down, mm',machine.pen_down_z,-100,100,.01);
  const liftE=el(left,'div');
  num(liftE,'e_drop','Ход E вниз со знаком, мм','Signed E travel down, mm','',-5,5,.01);
  const eReady=input(liftE,T('Ось E управляет только пером. Оно поднято.','E controls only the pen. It is raised.'),false,{type:'checkbox',id:'ds-e-ready'});
  const vertical=num(left,'vertical','Подъём, мм/мин','Lift, mm/min',500,10,6000);
  const servo=el(left,'div','','ast-grid');
  num(servo,'high','Серво вверх','Servo up','',0,1000);num(servo,'low','Серво вниз','Servo down','',0,1000);
  const ebb=el(left,'div','','ast-grid');
  num(ebb,'sx','Шагов на мм по X','Steps/mm on X','',1,2000,.001);num(ebb,'sy','Шагов на мм по Y','Steps/mm on Y','',1,2000,.001);
  const core=input(left,'CoreXY',false,{type:'checkbox'});
  num(left,'wait','Пауза после смены положения, мс','Wait after pen movement, ms',0,0,3000);
  const note=el(left,'p','','ast-note');
  el(right,'h3',T('Доступный ход от нуля, мм','Travel from origin, mm'));
  const envelope=el(right,'div','','ast-grid');
  num(envelope,'xmin','Минимум X','Minimum X',0,-2000,0,.001);
  num(envelope,'xmax','Максимум X','Maximum X',v.pageWidth||ed.pageWidth,0,2000,.001);
  num(envelope,'ymin','Минимум Y','Minimum Y',0,-2000,0,.001);
  num(envelope,'ymax','Максимум Y','Maximum Y',v.pageHeight||ed.pageHeight,0,2000,.001);
  const signs=el(right,'div','','ast-grid');
  const flipX=input(signs,T('Отразить X','Flip X'),false,{type:'checkbox'});
  const flipY=input(signs,T('Отразить Y','Flip Y'),false,{type:'checkbox'});
  const swap=input(signs,T('Поменять X и Y','Swap X and Y'),false,{type:'checkbox',id:'ds-swap'});
  const first=input(signs,T('Ноль на первом штрихе','Zero at first stroke'),false,{type:'checkbox',id:'ds-first'});
  const dry=input(right,T('Холостой прогон с поднятой ручкой','Dry run with pen raised'),true,{type:'checkbox',id:'ds-dry'});
  const home=input(right,T('Вернуться к нулю после завершения','Return to zero after completion'),false,{type:'checkbox'});
  const range=input(right,T('Только выбранные штрихи','Selected strokes only'),v.hasRange,{type:'checkbox',id:'ds-selected'});
  range.disabled=!v.hasRange;
  const outer=el(right,'p',T('Координаты от нуля листа. Диапазон задаётся в «Печати». Карта высот основного режима здесь не применяется.','Coordinates are relative to the sheet origin. Choose strokes in Print. Main-mode height correction does not apply.'),'ast-note');
  const preview=el(right,'pre','','ast-code');preview.hidden=true;
  const target=el(panel,'details');el(target,'summary',T('Передача на устройство','Send to a device'));
  const choices=el(target,'div','','ast-grid');
  const transport=select(choices,T('Подключение','Connection'),[['usb','USB / Bluetooth COM'],['tcp','TCP / SSH']]);
  const port=select(choices,T('Порт','Port'),[...id('port-select').options].filter(o=>/^COM\d+$/i.test(o.value)).map(o=>[o.value,o.textContent]));
  const baud=select(choices,T('Скорость порта','Baud'),[9600,19200,38400,57600,115200,230400,250000].map(n=>[n,n]),115200);
  const host=input(choices,T('Адрес в локальной сети','LAN address'),'127.0.0.1',{maxLength:15,autocomplete:'off'});
  const tcp=input(choices,T('TCP-порт','TCP port'),7000,{min:23,max:65535,step:1});
  const transportNote=el(target,'p','','ast-note');
  function connection(){
    const net=transport.value==='tcp';
    port.parentNode.hidden=baud.parentNode.hidden=net;host.parentNode.hidden=tcp.parentNode.hidden=!net;
    transportNote.textContent=net?T('Сырой TCP не шифруется. Используйте доверенную сеть или 127.0.0.1 через свой SSH-туннель.','Raw TCP is unencrypted. Use a trusted network or your SSH tunnel on 127.0.0.1.'):T('Отключите основное подключение. Плата должна быть настроена заранее.','Disconnect the main controller first. Configure your board before use.');
  }
  transport.onchange=connection;connection();
  const okay=input(target,T('На выходе только ручка. Модель, подъём, безопасный ход и ноль проверены.','Pen only. Board, lift, travel limits and origin checked.'),false,{type:'checkbox',id:'ds-confirm'});
  const summary=el(m.body,'section','','ast-direct-status');summary.hidden=true;summary.setAttribute('role','status');
  const line=el(summary,'strong'),progress=el(summary,'progress');progress.max=1;
  let plan=null,sheet=null,current=null,jobToken='',watch=null,pending=false,revision=0;
  function clear(){
    plan=null;sheet=null;revision++;preview.hidden=true;file.disabled=start.disabled=true;okay.checked=false;m.message();
  }
  function change(){
    const modeId=mode.value,z=modeId.endsWith('_z'),servoMode=modeId.endsWith('_servo');
    const eLift=modeId==='marlin_e';
    eReady.checked=false;liftE.hidden=!eLift;target.hidden=eLift;
    height.hidden=!z;vertical.parentNode.hidden=!z&&!eLift;servo.hidden=!servoMode;ebb.hidden=core.parentNode.hidden=modeId!=='ebb';
    fields.low.max=fields.high.max=modeId==='marlin_servo'?180:1000;
    fields.wait.value=z?0:180;
    note.textContent=modeId==='ebb'?T('EBB с QG, обычные ответы. Укажите шаги на мм для настроенного деления шага.','EBB with QG, legacy replies. Enter steps/mm for your configured microstepping.'):
      eLift?T('Только файл для специализированного привода пера. Начало с поднятым пером. Шаг E от 0,1 до 5 мм со знаком. Для экструдера не подходит.','File only for a dedicated pen drive. Start with the pen raised. Signed E travel of 0.1 to 5 mm. Never use on an extruder.'):
      modeId.startsWith('marlin')?T('Marlin в мм. XY от текущей ручки. Z абсолютная или серво P0 в градусах.','Marlin in mm. XY relative to this position. Absolute Z or servo P0 in degrees.'):
      z?T('Координаты от установленного рабочего нуля GRBL. Для прямой передачи здесь доступен только холостой прогон.','Uses your existing GRBL work zero. Only dry runs can be sent here.'):
      T('Только для плоттера с подъёмом пера. Запрещено на оборудовании с лазером, фрезой или шпинделем.','Pen lift hardware only. Never use on a laser, router or spindle machine.');
    clear();
  }
  panel.addEventListener('input',e=>{if(e.target===okay)return;if(!target.contains(e.target))clear();else okay.checked=false;});
  mode.onchange=change;
  function settings(){
    const opts={mode:mode.value,flip_x:flipX.checked,flip_y:flipY.checked,swap_xy:swap.checked,corexy:core.checked};
    for(const [key,f] of Object.entries(fields))if(!f.closest('[hidden]'))opts[key]=number(f);
    return opts;
  }
  const presets=el(panel,'details');
  panel.prepend(presets);
  const libraryTitle=el(presets,'summary',T('Мои устройства','My devices'));
  libraryTitle.id='ds-presets';
  const shelf=el(presets,'div','','ast-grid');
  const stored=select(shelf,T('Профиль','Preset'),[]);
  stored.id='ds-preset';
  const name=input(shelf,T('Имя нового профиля','New preset name'),'',{id:'ds-name',maxLength:64});
  const ops=el(presets,'div','','ast-row');
  const library=(...args)=>window.documentTools.api('/api/device-presets',...args);
  let items={};
  function list(result,title){
    items=result.items;
    stored.replaceChildren(...Object.keys(items).map(k=>new Option(k,k)));
    if(title)stored.value=title;
    load.disabled=remove.disabled=stored.disabled=!stored.options.length;
  }
  const load=btn(ops,T('Загрузить','Load'),()=>{
    const p=items[stored.value];
    if(!p||!modes.some(([k])=>p.mode===k))throw Error(T('Выберите профиль.','Select a preset.'));
    mode.value=p.mode;change();
    for(const [k,f] of Object.entries(fields))if(Object.hasOwn(p,k))f.value=p[k];
    flipX.checked=!!p.flip_x;flipY.checked=!!p.flip_y;swap.checked=!!p.swap_xy;core.checked=!!p.corexy;
    first.checked=home.checked=okay.checked=false;
    dry.checked=true;target.open=false;
    m.message(T('Холостой прогон. Проверьте параметры и точку нуля.','Dry run. Check the settings and work zero.'));
  },'ds-load');
  btn(ops,T('Сохранить новый','Save new'),async()=>{
    const key=name.value.trim();
    if(!key){name.focus();throw Error(T('Введите имя.','Enter a name.'));}
    if(Object.keys(items).some(k=>k.toLowerCase()===key.toLowerCase()))throw Error(T('Имя уже занято.','That name is already in use.'));
    list(await library({action:'save',options:settings(),name:key}),key);
    name.value='';m.message(T('Профиль сохранён.','Preset saved.'));
  },'ds-save');
  const remove=btn(ops,T('Удалить','Delete'),async()=>{
    if(confirm(T('Удалить профиль «','Delete preset “')+stored.value+T('»?','”?')))
      list(await library({action:'remove',confirmed:true,name:stored.value}));
  },'ds-remove');
  el(presets,'p',T('Сохраняются тип привода, оси, пределы и скорости. При загрузке всегда включён холостой прогон. Порт, сеть и разрешение на передачу выбираются заново.',
    'Saves the actuator, axes, limits and speeds. Loading always enables dry run. Choose a port or network and confirm sending separately.'),'ast-note');
  stored.disabled=load.disabled=remove.disabled=true;
  presets.addEventListener('toggle',async()=>{
    if(presets.open)try{list(await library());}catch(e){m.message(e.message,true);}
  });
  const build=btn(m.footer,T('Проверить команды','Review commands'),async()=>{
    clear();const seq=revision;
    if(v.printRangeLocked||v.isPaused)throw Error(T('Завершите печать.','Finish printing first.'));
    const pageKey=ed.documentId+':'+ed.activePageIdx;
    if(v.simulationPageKey!==pageKey)ed.triggerRecompile();
    if(!await ed.flushCompilation()||pageKey!==v.simulationPageKey||pageKey!==ed.documentId+':'+ed.activePageIdx)
      throw Error(T('Не удалось подготовить выбранную страницу.','The selected page could not be prepared.'));
    if(v.stats?.missing_glyphs||!v.strokes.length||v.stats?.calibration_revision||!v.gcode?.length)throw Error(T('Проверьте страницу, символы и активную калибровку основного режима.','Check page contents, characters and primary calibration.'));
    if(mode.value==='marlin_e'&&!eReady.checked)throw Error(T('Проверьте привод E и подтвердите подъём пера.','Verify the E drive and confirm the raised position.'));
    const opts={...settings(),dry:dry.checked,return_home:home.checked,first_point:first.checked,e_pen_raised:eReady.checked};
    const paths=v.exportRange(range.checked);
    const r=await api({action:'preview',options:opts,strokes:paths.strokes});
    if(seq!==revision||!paths.valid()||!m.d.open)return;
    plan=r;sheet=paths;file.disabled=false;start.disabled=mode.value==='marlin_e'||mode.value==='grbl_z'&&!dry.checked;
    const [a,b,c,d]=r.bounds;
    preview.hidden=false;preview.textContent='X '+a+' → '+c+'    Y '+b+' → '+d+' mm\n'+r.start.join('\n')+(r.count>10?'\n…\n'+r.end.join('\n'):'');
    m.message(paths.strokes.length+T(' штр. · ',' strokes · ')+r.count+T(' команд. ',' commands. ')+(r.dry?T('Ручка поднята.','Pen raised.'):T('Письмо.','Writing.')));
  },'ds-build');
  const file=btn(m.footer,T('Скачать файл','Download file'),async()=>{
    if(!plan||!sheet?.valid()){clear();throw Error(T('Обновите команды.','Review the commands again.'));}
    const r=await fetch('/api/device-profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'file',preview:plan.preview})});
    if(!r.ok)throw Error((await r.json()).error);
    download(await r.blob(),'Arctic-'+mode.value+(plan.dry?'-dry':'')+(plan.protocol==='ebb'?'.ebb':'.gcode'));
  },'ds-file');
  const start=btn(m.footer,T('Передать','Send'),async()=>{
    if(!plan||!sheet?.valid()){clear();throw Error(T('Пересчитайте лист.','Review the sheet again.'));}
    if(!target.open||!okay.checked){target.open=true;okay.focus();throw Error(T('Проверьте подключение и подтвердите параметры.','Check the connection and confirm the settings.'));}
    if(transport.value==='usb'&&!port.value)throw Error(T('Выберите COM-порт.','Choose a COM port.'));
    if(!confirm((plan.dry?T('Холостой прогон','Dry run'):T('Начать печать','Start printing'))+' · '+mode.selectedOptions[0].textContent+' · '+plan.count+T(' команд? Держите аппаратный стоп под рукой.',' commands? Keep the hardware stop accessible.')))return;
    const destination=transport.value==='tcp'?{type:'tcp',host:host.value,port:number(tcp)}:{type:'usb',device:port.value,baud:Number(baud.value)};
    pending=true;jobToken=plan.preview;current={active:true,phase:'connecting'};lock(true);pause.disabled=true;
    try{
      const data=await api({action:'start',preview:jobToken,confirmed:mode.value,pen_only:okay.checked,draw:!plan.dry,target:destination});
      if(current?.active)observe(data);
    }catch(e){
      // Revoke the reviewed plan even if the request has not reached the server yet.
      try{observe(await api({action:'stop',session:jobToken}));}
      catch{try{observe(await api());}catch{m.message(T('Нет связи. Проверьте плоттер.','No connection. Check the plotter.'),true);}}
      throw e;
    }finally{pending=false;if(current?.active)monitor();else lock(false);}
  },'ds-start');
  start.classList.add('ast-primary');
  const pause=btn(m.footer,T('Пауза','Pause'),async()=>observe(await api({action:current?.phase==='paused'?'resume':'pause',session:jobToken})),'ds-pause');
  const stop=btn(m.footer,T('Стоп','Stop'),async()=>{
    if(!jobToken)return;
    const result=await api({action:'stop',session:jobToken});
    observe(result);if(result.active)monitor();
  },'ds-stop');
  stop.classList.add('btn-danger');
  function lock(busy){
    m.d.querySelector('header button').disabled=busy;
    panel.hidden=info.hidden=panel.disabled=build.hidden=file.hidden=start.hidden=busy;
    pause.hidden=stop.hidden=!busy;
    if(busy){summary.hidden=false;line.textContent=T('Проверяем устройство…','Checking device…');}
  }
  function observe(data){
    const was=current?.active;current=data;jobToken=data.active?data.session:'';
    if(data.active||was){
      lock(data.active);
      line.textContent=(labels()[data.phase]||data.phase)+' · '+data.completed+' / '+data.count;
      progress.value=data.completed/Math.max(1,data.count);
      pause.textContent=data.phase==='paused'?T('Продолжить','Resume'):T('Пауза','Pause');
      pause.disabled=!['printing','paused'].includes(data.phase);
      if(!data.active){clearTimeout(watch);clear();if(data.problem)m.message(data.problem,true);}
    }
  }
  function monitor(){
    clearTimeout(watch);
    const session=jobToken;
    watch=setTimeout(async()=>{
      try{const data=await api();if(jobToken===session&&m.d.open)observe(data);}
      catch(e){m.message(e.message,true);}
      if(m.d.open&&current?.active&&jobToken===session)monitor();
    },400);
  }
  m.d.addEventListener('cancel',e=>{if(current?.active||pending)e.preventDefault();});
  m.d.addEventListener('close',()=>clearInterval(watch));
  lock(false);change();
  api().then(data=>{if(!pending&&!current&&data.active&&m.d.open){observe(data);monitor();}}).catch(e=>m.message(e.message,true));
}
register('controller',3,'Профили контроллеров','Controller profiles','GRBL, Marlin, EBB, серво, холостой прогон','GRBL, Marlin, EBB, servo and dry run',open);
window.deviceStudio={open};
})();

