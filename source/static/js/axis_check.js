/* Manual direction wizard. A positive or negative step is always a separate user action. */
(()=>{
'use strict';
const {T,id,el,btn,input,select,modal,register,launchTab}=window.arcticTools;
const mm=n=>new Intl.NumberFormat(T('ru-RU','en-US'),{maximumFractionDigits:2}).format(n);
const labels=['X','Y','Z'];
async function open(){
  const m=modal('axis-check',T('Проверка механики','Mechanism check'));
  if(!m)return;
  const api=window.documentTools.api;
  const url='/api/axis-check';
  const [axes,limits,pen]=m.tabs([T('1. Оси','1. Axes'),T('2. Границы хода','2. Travel'),T('3. Ручка','3. Pen')]);
  const top=el(m.body,'div','','ax-status');axes.before(top);
  const state=el(top,'b'),coord=labels.map(l=>el(top,'span',l)),target=el(top,'span');
  let sample=null,last=null,armed=false,moving=false,seq=0;
  let points=[null,null],angles=['','',''];
  const controls=el(axes,'div','','ax-grid'),pad=el(controls,'div','','ax-pad');
  const desc=el(controls,'section','','ax-observe');
  el(pad,'h3',T('Один шаг за нажатие','One step per press'));
  const opts=el(pad,'div','','ast-grid');
  const xy=select(opts,T('Шаг XY, мм','XY step, mm'),[.1,1,5,10].map(v=>[v,mm(v)]),1);
  const z=select(opts,T('Шаг Z, мм','Z step, mm'),[[.1,mm(.1)],[.2,mm(.2)]],.1);
  xy.id='ax-step-xy';z.id='ax-step-z';
  const keys=el(pad,'div','','ax-keys');
  const actions=[];
  const keyMap={ArrowUp:['Y',-1],ArrowLeft:['X',-1],ArrowRight:['X',1],ArrowDown:['Y',1],PageUp:['Z',-1],PageDown:['Z',1]};
  for(const [key,[axis,sign]] of Object.entries(keyMap)){
    const b=el(keys,'button',axis+(sign<0?'−':'+'),'ax-button');
    b.type='button';b.id='ax-'+axis.toLowerCase()+(sign===1?'-plus':'-minus');b.title=key;
    b.setAttribute('aria-label',axis+' '+(sign<0?T('минус','minus'):T('плюс','plus'))+' ('+key+')');
    b.onclick=()=>move(axis,sign);
    actions.push([b,axis,sign]);
  }
  el(keys,'span','XY','ax-middle');
  const arm=input(pad,T('Перо закреплено, есть место для шага','Pen secured and room for one step'),false,{type:'checkbox',id:'ax-arm'});
  const help=el(pad,'p',T('Стрелки для XY, PgUp и PgDn для Z. Удержание не повторяет ход. Клавиши действуют только на этой вкладке.','Arrow keys control XY. PgUp and PgDn control Z. No repeat when held. Keys work in this tab only.'),'ast-note');
  el(desc,'h3',T('Куда идёт положительный шаг?','Which way is a positive step?'));
  el(desc,'p',T('Наблюдайте за кончиком относительно бумаги. После проверки верните его обратным шагом.','Watch the tip relative to the paper. Reverse each test step to return.'),'ast-note');
  const names=[
    [T('Вправо','Right'),T('Влево','Left')],
    [T('Вниз по листу','Down the sheet'),T('Вверх по листу','Up the sheet')],
    [T('К бумаге','Toward paper'),T('От бумаги','Away from paper')]
  ];
  const answers=labels.map((l,i)=>{
    const row=el(desc,'fieldset','','ax-choice');el(row,'legend',l);
    const group=names[i].map((s,j)=>{
      const b=el(row,'button',s);
      b.type='button';b.id='ax-observe-'+l+j;b.setAttribute('aria-pressed','false');
      b.onclick=()=>{group.forEach(x=>x.setAttribute('aria-pressed',String(x===b)));angles[i]=j===0?'+':'-';advise();};return b;
    });
    return group;
  });
  const result=el(desc,'p','','ax-answer');result.setAttribute('role','status');
  function advise(){
    const notes=[];
    if(angles[0]==='-'||angles[1]==='-')notes.push(T('Направление XY отличается. Отметьте верхний левый и нижний правый углы через «Границы листа». Так программа учтёт знаки обеих осей.','XY is reversed. Mark the top left and bottom right in Paper bounds to map both directions.'));
    if(angles[2]&&sample&&((angles[2]==='+')!==(sample.down>sample.up)))notes.push(T('Остановитесь. Знак Z расходится с настройками подъёма. Проверьте уровни пера до печати.','Stop. The Z sign conflicts with the configured lift. Check both pen levels before printing.'));
    if(!notes.length&&angles.every(Boolean))notes.push(T('Направления совпадают с настройками. Проверьте крайние точки.','Directions match the current settings. Check the travel limits.'));
    if(!notes.length)notes.push(T('Отметьте результат каждого шага. Прошивка не меняется.','Record each result. Firmware is left unchanged.'));
    result.textContent=notes.join(' ');
  }
  const nav=el(desc,'div','','ast-row');
  btn(nav,T('Границы листа','Paper bounds'),()=>{const d=id('paper-bounds');m.d.close();if(d){d.open=true;d.querySelector('summary')?.focus();}});
  el(limits,'h3',T('Две противоположные точки','Two opposite points'));
  el(limits,'p',T('Сначала задайте рабочий ноль. На вкладке «Оси» переместите поднятое перо к безопасной точке внутри доступного хода. Запомните её, затем отметьте противоположную. Не доезжайте до упоров.','First set work zero. Use Axes to move the raised pen to a safe point within its travel. Record that point, then the opposite one. Keep clear of the stops.'));
  const pts=el(limits,'div','','ast-grid');
  const out=[];
  const coords=[0,1].map(i=>{
    const col=el(pts,'div','','ax-corner');
    out[i]=el(col,'strong',T('Не отмечено','Not recorded'));
    const b=el(col,'button',T('Запомнить точку ','Record point ')+(i+1),'btn btn-secondary');
    b.type='button';b.id='ax-corner-'+i;
    b.onclick=async()=>{
      try{
        await read();
        if(!sample?.ready||Math.abs(sample.position[2]-sample.up)>.03)throw Error(T('Поднимите перо и дождитесь Idle.','Raise the pen and wait for Idle.'));
        points[i]=sample.position.slice(0,2);
        showLimits();
      }catch(e){m.message(e.message,true);}
    };
    return b;
  });
  const span=el(limits,'p','','ax-answer');
  const apply=el(limits,'button',T('Проверять этот ход при печати','Apply to this session'),'btn btn-primary');
  apply.type='button';apply.id='ax-apply';
  function showLimits(){
    out.forEach((v,i)=>v.textContent=points[i]?points[i].map(mm).join(' / ')+' mm':T('Не отмечено','Not recorded'));
    apply.disabled=true;
    if(!points.every(Boolean)){span.textContent=T('Пока нет двух точек.','Both points are needed.');return;}
    const [[a,b],[c,d]]=points;
    const rect=[Math.min(a,c),Math.min(b,d),Math.max(a,c),Math.max(b,d)];
    span.textContent='X '+mm(rect[0])+' … '+mm(rect[2])+'   Y '+mm(rect[1])+' … '+mm(rect[3])+' mm';
    if(rect[0]>0||rect[1]>0||rect[2]<0||rect[3]<0||Math.min(Math.abs(a-c),Math.abs(b-d))<1){
      span.textContent+=T('. Между точками должен находиться ноль, расстояние по каждой оси от 1 мм.','. Include zero and allow at least 1 mm on both axes.');return;
    }
    apply.disabled=!sample?.ready;
    const revision=sample?.revision;
    apply.onclick=async()=>{
      try{
        await read();
        if(sample?.revision!==revision||!sample?.ready||!points.every(Boolean))throw Error(T('Проверьте точки заново.','Record both points again.'));
        await api('/api/controller-studio',{action:'limits',limits:rect,revision});
        m.message(T('Ход установлен до отключения.','Travel set for this connection.'));
      }catch(e){m.message(e.message,true);}
    };
  }
  el(limits,'p',T('Ограничение проверяет задание до печати. Для ручных движений нужны работающие концевики и контроль оператора.','This checks jobs before printing. Manual moves still require working end stops and operator supervision.'),'ast-note');
  el(pen,'h3',T('Где пропадает след?','Where does the trace break?'));
  const symptom=select(pen,T('Результат пробного штриха','Test stroke'),[
    ['hold',T('Пишет после ручного нажатия','Writes only after pressing by hand')],
    ['start',T('Пропадает начало буквы','First part of a letter is missing')],
    ['height',T('Бледно в одном месте листа','Faint in one part of the sheet')],
    ['smear',T('Мажет между буквами','Smears between letters')],
    ['lift',T('Перо само уходит вверх','Pen moves up on its own')]
  ]);
  symptom.id='ax-symptom';
  const advice=el(pen,'div','','ax-diagnosis');advice.setAttribute('role','status');
  function diagnose(){
    advice.replaceChildren();
    const [title,first,second]={
      hold:[T('Проверьте зажим и посадку','Check the clamp and seating'),
        T('До проверки крепления остановите работу и отключите питание. Отметьте положение корпуса ручки у зажима. Если ручка сползает или заедает, устраните люфт до изменения нажима.','Stop and disconnect power before inspecting the holder. Mark the barrel at the clamp. Fix slipping or binding before changing the pen setting.'),
        T('С закреплённой ручкой сделайте лестницу касания на черновике. Выберите первую ровную линию. Не давите на каретку во время движения.','With the pen secured, use the contact ladder on scrap paper. Pick the first continuous line. Keep hands away during motion.')],
      start:[T('Сравните разные скорости','Compare speeds'),T('Отключите касание на ходу и короткий подъём. Сравните петли в пробе скорости.','Turn off moving contact and short lifts. Compare loops in a speed trial.'),T('Если пропуски остаются только в начале штриха, увеличивайте задержку перед письмом небольшими шагами.','If only the starts are missing, increase the pre-writing delay in small steps.')],
      height:[T('Проверьте плоскость листа','Check the paper plane'),T('Разложите тетрадь на ровной опоре, закрепите края за пределами хода.','Support the notebook evenly and secure its edges outside the travel area.'),T('В калибровке заполните шесть точек высоты в пределах выбранного хода.','In calibration, record six surface heights within the chosen limits.')],
      smear:[T('Проверьте зазор','Check clearance'),T('Верните полный подъём. Проверьте волнистый участок в пробе пера.','Restore the full lift. Check the wave in a pen trial.'),T('Сравните пробу после замера времени подъёма.','Repeat after measuring lift time.')],
      lift:[T('Отделите люфт от отпускания моторов','Distinguish slipping from idle release'),T('Если Z по отчёту неизменен, а ручка физически смещается, проверьте держатель, затем удержание оси по инструкции вашей платы.','If reported Z stays still while the pen moves, check the holder and then axis holding in your controller manual.'),T('В параметрах GRBL можно прочитать $1. Программа не меняет удержание моторов автоматически.','Read $1 in GRBL settings. The wizard never changes motor holding automatically.')]
    }[symptom.value];
    el(advice,'h3',title);el(advice,'p',first);el(advice,'p',second);
  }
  symptom.onchange=diagnose;diagnose();
  const links=el(pen,'div','','ast-row');
  btn(links,T('Калибровка и пробы','Calibration and trials'),()=>{m.d.close();launchTab('visualizer','precision-open');});
  btn(links,T('Движение пера','Pen motion'),()=>{m.d.close();window.motionStudio.open();});
  btn(links,T('Параметры GRBL','GRBL control'),()=>{m.d.close();window.arcticController.open();});
  const stop=el(m.footer,'button',T('Стоп','Stop'),'btn btn-danger');stop.type='button';stop.id='ax-stop';stop.hidden=true;
  stop.onclick=()=>{arm.checked=false;armed=false;sync();window.visualizer?.stopPrint();};
  btn(m.footer,T('Закрыть','Close'),()=>m.d.close(),'ax-close');
  function sync(){
    const go=sample?.ready&&!moving&&armed;
    for(const [b,axis,sign] of actions){
      const zz=(sample?.position?.[2]??0)+sign*Number(z.value);
      b.disabled=!go||(axis==='Z'?zz<Math.min(sample.up,sample.down)-.001||zz>Math.max(sample.up,sample.down)+.001:Math.abs(sample.position[2]-sample.up)>.03);
    }
    arm.disabled=!sample?.ready||moving;
    coords.forEach(b=>b.disabled=!sample?.ready||moving||Math.abs(sample.position[2]-sample.up)>.03);
    stop.hidden=!sample?.connected;
  }
  function disarm(){arm.checked=false;armed=false;points=[null,null];angles=['','',''];answers.flat().forEach(b=>b.setAttribute('aria-pressed','false'));advise();}
  async function read(){
    const number=++seq,s=await api(url);
    if(!m.d.open||number!==seq)return;
    if(last!==null&&last!==s.revision)disarm();
    sample=s;last=s.revision;
    state.textContent=s.virtual?T('Симулятор','Simulator'):s.connected?s.port:T('Нет подключения','Offline');
    coord.forEach((v,i)=>v.textContent=labels[i]+' '+(s.position?mm(s.position[i]):'·'));
    target.textContent=s.connected?s.state:'';
    help.hidden=!s.connected;
    if(!s.ready&&!moving){armed=false;arm.checked=false;}
    if(!s.connected)result.textContent=T('Подключите виртуальный плоттер для тренировки или локальный порт GRBL для проверки.','Use the simulator for practice or a local GRBL port to check the machine.');
    else if(s.network)result.textContent=T('Для проверки нужен локальный порт.','Use a local port for this test.');
    else advise();
    sync();showLimits();
  }
  async function move(axis,sign){
    const button=actions.find(([_,a,s])=>a===axis&&s===sign)?.[0];
    if(!sample?.ready||!armed||moving||!button||button.disabled)return;
    const data=sample;
    const delta=sign*Number(axis==='Z'?z.value:xy.value);
    moving=true;sync();m.message();
    try{
      await api(url,{...data,axis,step:delta,confirmed:true});
      const deadline=performance.now()+3500;
      do{
        await new Promise(resolve=>setTimeout(resolve,130));if(!m.d.open)return;
        await read();
        if(sample.ready&&Math.abs(sample.position[labels.indexOf(axis)]-data.position[labels.indexOf(axis)]-delta)<.02)break;
      }while(performance.now()<deadline&&sample.connected&&sample.revision===data.revision);
      if(!sample?.ready||Math.abs(sample.position[labels.indexOf(axis)]-data.position[labels.indexOf(axis)]-delta)>=.02)
        throw Error(T('Шаг не подтверждён. Проверьте положение перед следующим движением.','Step was not confirmed. Check the position before moving again.'));
      m.message(axis+' '+(sign>0?'+':'')+mm(delta)+' mm');
    }catch(e){arm.checked=false;armed=false;m.message(e.message,true);}
    finally{moving=false;sync();}
  }
  arm.onchange=()=>{armed=arm.checked;sync();};
  z.onchange=sync;
  m.d.addEventListener('keydown',e=>{
    if(e.repeat||e.isComposing||e.altKey||e.ctrlKey||e.shiftKey||axes.hidden||!armed||e.target.matches('input:not([type=checkbox]),textarea,select'))return;
    if(keyMap[e.code]){e.preventDefault();e.stopPropagation();move(...keyMap[e.code]);}
  });
  sync();showLimits();
  await read().catch(e=>m.message(e.message,true));
  const timer=setInterval(()=>{if(!moving&&m.d.open)read().catch(e=>{disarm();sync();m.message(e.message,true);});},650);
  m.d.addEventListener('close',()=>clearInterval(timer),{once:true});
}
register('axes',3,'Проверка механики','Mechanism check','Направления осей, ход и пропуски ручки','Axis directions, travel and missing ink',open);
window.arcticAxes={open};
})();
