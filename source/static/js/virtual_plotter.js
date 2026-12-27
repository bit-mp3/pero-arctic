/* The virtual port shares the print UI but cannot open a machine connection. */
(()=>{
'use strict';
const {T,id,el,btn,input,select,number,modal,register}=window.arcticTools;
let machine=null;
let baseline=null;
const controls=['cfg-feed','cfg-travel','cfg-pen-up-z','cfg-pen-down-z','select-print-order'];
function rememberControls(s){
  if(s?.virtual&&!baseline){
    baseline={penUp:s.pen_up_z,penDown:s.pen_down_z,
      controls:Object.fromEntries(controls.filter(k=>id(k)).map(k=>[k,id(k).value]))};
    window.motionStudio?.simulation(true);
  }else if(s?.virtual===false&&baseline){
    for(const [key,value] of Object.entries(baseline.controls))if(id(key))id(key).value=value;
    baseline=null;
    window.motionStudio?.simulation(false);
  }
}
function separateSettings(ui){
  if(!baseline)return;
  Object.assign(ui.controls,baseline.controls);
  ui.penUp=baseline.penUp;
  ui.penDown=baseline.penDown;
}
const path='/api/virtual-plotter';
const mm=x=>new Intl.NumberFormat(T('ru-RU','en-US'),{maximumFractionDigits:2}).format(x);
function syncSession(data){
  const v=window.visualizer;
  if(!v)return;
  v.cancelledByUser=data.phase==='cancelled';
  v._activePrintToken=null;v._alignmentActive=false;v.restartDetail='';
  v.updateRestartLabel?.();
}
function restore(data){
  syncSession(data);
  const st=data.status||{};
  for(const [name,value] of [['up',st.pen_up_z],['down',st.pen_down_z]]){
    const header=id('header-val-z-'+name),cfg=id('cfg-pen-'+name+'-z');
    if(header&&Number.isFinite(value))header.textContent=value.toFixed(2);
    if(cfg&&Number.isFinite(value)&&(!cfg.value||Number(cfg.value)!==value))cfg.value=value;
  }
  window.editor?.triggerRecompile();
}
function status(s){
  rememberControls(s);
  machine=s;
  const show=id('vp-open');
  if(show)show.hidden=!s?.virtual;
  const root=document.body;
  root.classList.toggle('vp-active',!!s?.virtual);
  const label=id('vp-label');
  if(label){
    label.hidden=!s?.virtual;
    label.textContent=T('Симулятор','Simulator')+' · '+(s?.state||'');
  }
  const port=id('port-select');
  if(port&&s?.virtual&&![...port.options].some(o=>o.value==='Arctic SIM'))port.add(new Option(T('Виртуальный плоттер','Virtual plotter'),'Arctic SIM'));
}
function open(){
  const m=modal('vp-studio',T('Виртуальный плоттер','Virtual plotter'));
  if(!m)return;
  const api=window.documentTools.api;
  const view=el(m.body,'div','','vp-grid');
  const sheet=el(view,'div','','vp-surface'),canvas=el(sheet,'canvas');
  canvas.setAttribute('role','img');
  canvas.setAttribute('aria-label',T('След виртуального пера на бумаге','Virtual ink on paper'));
  canvas.width=980;canvas.height=940;
  const side=el(view,'section','','vp-side');
  const ctx=canvas.getContext('2d');
  const stats=window.visualizer?.stats||{};
  let paper=stats.paper_view||window.arcticPaper.capture(window.editor,stats);
  let zero=[Number(stats.print_origin_x)||0,Number(stats.print_origin_y)||0];
  const traces=[];
  let after=0,timer=null,revision,paths,extents;
  function reset(){
    traces.length=0;after=0;
    paths=Array.from({length:9},()=>new Path2D());
    extents=[Infinity,Infinity,-Infinity,-Infinity];
  }
  function add(row){
    const [x,y,a,b,intensity=1]=row;
    const stroke=paths[Math.round(intensity*8)];
    stroke.moveTo(x,y);stroke.lineTo(x===a&&y===b?a+.001:a,b);
    extents[0]=Math.min(extents[0],x,a);extents[1]=Math.min(extents[1],y,b);
    extents[2]=Math.max(extents[2],x,a);extents[3]=Math.max(extents[3],y,b);
  }
  let marker=zero;
  const camera=window.arcticPaper.camera(canvas,()=>paint(marker),'sim');
  function paint(head=zero){
    marker=head;
    const {width,height}=paper;
    const left=Math.min(0,zero[0],head[0],extents[0]),right=Math.max(width,zero[0],head[0],extents[2]);
    const top=Math.min(0,zero[1],head[1],extents[1]),bottom=Math.max(height,zero[1],head[1],extents[3]);
    const fit=Math.min(895/(right-left),858/(bottom-top));
    const {scale,px:midX,py:midY}=camera.viewport([left,top,right,bottom],fit,extents);
    ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,980,940);
    ctx.translate(490-scale*midX,470-scale*midY);
    ctx.scale(scale,scale);
    ctx.fillStyle='#fff';ctx.fillRect(0,0,width,height);
    ctx.strokeStyle='#bdccd2';ctx.lineWidth=2/scale;ctx.strokeRect(0,0,width,height);
    window.arcticPaper.paint(ctx,paper,scale);
    const s=19/scale,[px,py]=zero;
    ctx.strokeStyle='#116753';ctx.lineWidth=4/scale;ctx.beginPath();ctx.moveTo(px-s,py);ctx.lineTo(px+s,py);
    ctx.moveTo(px,py-s);ctx.lineTo(px,py+s);ctx.stroke();
    ctx.strokeStyle='#194290';ctx.lineCap='round';
    paths.forEach((p,index)=>{
      ctx.lineWidth=Math.max(.31,1.35/scale)*(.8+.035*index);
      ctx.globalAlpha=.35+index*.08125;ctx.stroke(p);
    });
    ctx.globalAlpha=1;
    ctx.beginPath();ctx.arc(head[0],head[1],11/scale,0,2*Math.PI);
    ctx.fillStyle='#d27a21';ctx.fill();ctx.strokeStyle='#fff';ctx.lineWidth=2/scale;ctx.stroke();
  }
  reset();paint();
  function offline(){
    el(side,'h3',T('Проба без устройства','Test without hardware'));
    el(side,'p',T('Все команды остаются внутри Arctic. Подключение откроет виртуальный порт, а лист начнёт заполняться после команды печати.','Commands stay inside Arctic. Connect the virtual port, then start a print to see the pen trace here.'));
    if(machine?.connected){
      m.message(T('Сначала отключите текущий порт.','Disconnect your current port first.'),true);return;
    }
    const a=Number(machine.pen_up_z??0),b=Number(machine.pen_down_z??5);
    const speed=select(side,T('Скорость симуляции','Simulation speed'),[1,3,6,12,25].map(x=>[x,x+'×']),6);
    speed.id='vp-speed';
    const contact=input(side,T('Бумага на высоте Z, мм','Paper contact Z, mm'),Number((a+(b-a)*.87).toFixed(2)),{min:Math.min(a,b),max:Math.max(a,b),step:.01});
    contact.id='vp-contact';
    el(side,'p',T('След появится только при касании бумаги. Для тренировки можно пользоваться теми же кнопками перемещения, паузы и стопа.','Ink appears only when the pen touches paper. Practise with the normal jog, pause and stop controls.'),'ast-note');
    const start=btn(m.footer,T('Запустить симулятор','Start simulator'),async()=>{
      const res=await api(path,{action:'connect',speed:Number(speed.value),contact:number(contact)});
      window.app.handleStatusUpdate(res.status);syncSession(res);
      m.d.close();document.querySelector('#main-nav [data-tab="visualizer"]')?.click();
    },'vp-connect');
    start.classList.add('btn-primary');
  }
  function live(){
    el(side,'h3',T('След пера','Pen trace'));
    const state=el(side,'strong','','vp-state');
    const dl=el(side,'dl');
    function row(name){el(dl,'dt',name);return el(dl,'dd');}
    const pos=row(T('Положение XY','XY position')),z=row(T('Высота Z','Height Z')),
      threshold=row(T('Касание','Contact')),count=row(T('Касаний','Touches')),factor=row(T('Скорость','Speed'));
    const stock=el(side,'output','','vp-guide');stock.id='vp-guide';
    el(side,'p',T('Крест отмечает ноль, точка движется вместе с пером. Чем глубже опущено перо, тем темнее след. При смене страницы или бумаги открывается чистый лист.','The cross marks zero and the dot follows the pen. Greater pen depth makes darker ink. Changing the page or ruling starts a fresh sheet.'),'ast-note');
    const wipe=btn(side,T('Чистый виртуальный лист','Clear virtual sheet'),async()=>{
      await api(path,{action:'clear'});reset();paint();
    },'vp-clear');
    const end=btn(m.footer,T('Отключить симулятор','Disconnect simulator'),async()=>{
      const data=await api('/api/disconnect',{virtual_only:true});
      window.app.handleStatusUpdate(data.status);restore(data);m.d.close();
    },'vp-disconnect');
    const update=async()=>{
      if(!m.d.open)return;
      try{
        const data=(await api(path+'?sheet=1&after='+after+(revision==null?'':'&revision='+revision))).trace;
        if(!data){m.d.close();return;}
        if(!m.d.open)return;
        if(data.first>after+1||data.latest<after||revision!==data.revision){
          if(revision!=null&&revision!==data.revision)camera.reset();
          reset();
        }
        revision=data.revision;
        paper=data.paper||stats.paper_view||window.arcticPaper.capture(window.editor,stats);
        zero=data.paper?data.origin:[Number(stats.print_origin_x)||0,Number(stats.print_origin_y)||0];
        const title=paper.kind==='squared'?T('Клетка','Grid'):paper.kind==='lined'?
          paper.copybook?T('Прописи','Copybook'):T('Линейка','Ruled'):T('Чистый','Plain');
        stock.textContent=(data.paper?T('Стр. ','Page ')+(paper.page+1)+' · ':'')+title+
          (paper.kind==='none'?'':' '+mm(paper.step)+T(' мм',' mm'))+(paper.rotation?' · '+paper.rotation+'°':'');
        const positioned=(x,y)=>data.paper?[x,y]:[x+zero[0],y+zero[1]];
        if(!data.paper)data.points=data.points.map(([x,y,a,b,d])=>[...positioned(x,y),...positioned(a,b),d]);
        traces.push(...data.points);
        if(traces.length>150000){
          const tail=traces.slice(-150000);reset();
          for(const row of tail){traces.push(row);add(row);}
        }else data.points.forEach(add);
        const marker=positioned(...data.marker);
        if(data.points.length||after===0||pos.dataset.xy!==JSON.stringify(marker))paint(marker);
        pos.dataset.xy=JSON.stringify(marker);
        after=data.last;
        state.textContent=data.state;
        pos.textContent=data.position.slice(0,2).map(mm).join(' / ');
        z.textContent=mm(data.position[2]);threshold.textContent=mm(data.contact);
        count.textContent=data.touches;factor.textContent=data.speed+'×';
        const busy=window.visualizer?.printRangeLocked||!['Idle','Sleep'].includes(data.state);
        wipe.disabled=!!busy;end.disabled=!!window.visualizer?.printRangeLocked;
        if(data.clipped)m.message(T('Показаны последние 150 000 отрезков.','Showing the last 150,000 segments.'));
        if(m.d.open)timer=setTimeout(update,after<data.latest?45:busy?220:600);
      }catch(e){if(m.d.open)m.message(e.message,true);}
    };
    update();
  }
  m.d.addEventListener('close',()=>clearTimeout(timer));
  btn(m.footer,T('Закрыть','Close'),()=>m.d.close(),'vp-close');
  // Reading status is independent of connecting a port.
  fetch('/api/status').then(r=>r.json()).then(s=>{
    if(!m.d.open)return;
    status(s);if(s?.virtual)live();else offline();
  }).catch(e=>m.message(e.message,true));
}
window.arcticVirtual={open,status,restore,separateSettings};
function init(){
  const host=id('print-sim-tools');
  if(!host||id('vp-open')||window.PERO_EMBEDDED_WRITER||window.PERO_TEXT_DRAFT)return;
  const label=el(host,'strong','','vp-chip');label.id='vp-label';label.hidden=true;label.setAttribute('translate','no');
  const link=el(host,'button','','btn btn-secondary');link.id='vp-open';link.type='button';
  link.hidden=true;link.setAttribute('translate','no');link.setAttribute('aria-haspopup','dialog');link.onclick=open;
  host.prepend(label,link);
  const lang=()=>{link.textContent=T('След виртуального пера','Virtual pen trace');const p=id('port-select');if(p)for(const o of p.options)if(o.value==='Arctic SIM')o.textContent=T('Виртуальный плоттер','Virtual plotter');};
  lang();window.addEventListener('pero-language-change',lang);
}
register('virtual',3,'Виртуальный плоттер','Virtual plotter','Печать на экране без подключения к станку','Run the controller on screen with no device',open);
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
