/* No movement on open. The server builds a raised-only path from the verified job. */
(()=>{
'use strict';
const {T,id,el,btn,input,modal,register,launchTab}=window.arcticTools;
const mm=x=>new Intl.NumberFormat(T('ru-RU','en-US'),{maximumFractionDigits:2}).format(x);
const unit=()=>T(' мм',' mm');
const measures=p=>p.map(mm).join(' × ')+unit();
function render(canvas,info,v,camera){
  const [w,h]=info.size,[x,y,r,b]=info.extent;
  const minX=Math.min(0,x),minY=Math.min(0,y),maxX=Math.max(r,w),maxY=Math.max(b,h);
  const W=800,H=785,pad=54,fit=Math.min((W-2*pad)/(maxX-minX),(H-2*pad)/(maxY-minY));
  const {scale,px,py}=camera?.viewport([minX,minY,maxX,maxY],fit,[x,y,r,b])||
    {scale:fit,px:(minX+maxX)/2,py:(minY+maxY)/2};
  canvas.width=W;canvas.height=H;
  const ctx=canvas.getContext('2d');
  ctx.translate(W/2-px*scale,H/2-py*scale);
  ctx.scale(scale,scale);
  const box=(px,py,width,height,edge,fill)=>{
    ctx.fillStyle=fill;ctx.fillRect(px,py,width,height);
    ctx.strokeStyle=edge;ctx.lineWidth=2/scale;ctx.strokeRect(px,py,width,height);
  };
  box(0,0,w,h,'#b3c5cd','#fff');
  window.arcticPaper?.paint(ctx,v.stats?.paper_view,scale);
  const angle=(v.stats?.paper_skew_degrees||0)*Math.PI/180;
  const matrix=v.stats?.precision_matrix||[Math.cos(angle),Math.sin(angle),-Math.sin(angle),Math.cos(angle)], [a,c1,c2,d]=matrix,det=a*d-c1*c2;
  const selected=v.subset?.indices || null, ox=v.stats?.print_origin_x||0,oy=v.stats?.print_origin_y||0;
  ctx.lineWidth=Math.max(.31,1.35/scale);ctx.strokeStyle='#28498b';ctx.lineCap='round';
  let paths=0;
  ctx.beginPath();
  const draw=i=>{
    const stroke=v.strokes[i];if(!stroke?.length)return;
    for(let n=0;n<stroke.length;n++){
      const [u,q]=stroke[n];ctx[n?'lineTo':'moveTo'](ox+(u*d-q*c2)/det,oy+(q*a-u*c1)/det);
    }
    if(++paths%400===0){ctx.stroke();ctx.beginPath();}
  };
  if(selected)selected.forEach(draw);
  else for(let i=v.startStrokeIndex;i<=v.endStrokeIndex;i++)draw(i);
  ctx.stroke();
  const tone=info.ok?'#14715b':'#af252d';
  ctx.setLineDash([12/scale,6/scale]);
  box(x,y,r-x,b-y,tone,info.ok?'#30926c0e':'#c3343415');
  ctx.setLineDash([]);
  const [m,n]=info.origin,sz=18/scale;
  ctx.lineWidth=4/scale;ctx.strokeStyle='#087262';ctx.beginPath();ctx.moveTo(m-sz,n);ctx.lineTo(m+sz,n);ctx.moveTo(m,n-sz);ctx.lineTo(m,n+sz);ctx.stroke();
  ctx.fillStyle='#ca6008';ctx.beginPath();ctx.arc(...info.first,8/scale,0,2*Math.PI);ctx.fill();
  ctx.lineWidth=1.5/scale;ctx.strokeStyle='white';ctx.stroke();
}
async function review(data,v,reviewOrigin=false){
  const result=await window.documentTools.api('/api/print-preflight',data);
  const report=result.report,ready=result.ready;
  if(!report)throw Error(T('Не удалось проверить траекторию.','Could not check the path.'));
  const m=modal('pp-review',reviewOrigin?T('Проверьте точку старта','Check the starting point'):T('Проверка перед печатью','Preflight'));
  if(!m)return;
  const layout=el(m.body,'div','','pp-grid'),left=el(layout,'div','','pp-drawing');
  const canvas=el(left,'canvas');
  canvas.setAttribute('role','img');
  canvas.setAttribute('aria-label',T('Положение рамки, нуля и первой точки на листе','Paper bounds, origin and first stroke'));
  const camera=window.arcticPaper?.camera(canvas,()=>render(canvas,report,v,camera),'proof');
  render(canvas,report,v,camera);
  const legend=el(left,'div','','pp-legend');
  for(const [key,name] of [['zero',T('Ноль','Origin')],['first',T('Первый штрих','First stroke')],['box',T('Граница','Bounds')]])
    el(legend,'span',name,'pp-'+key);
  const side=el(layout,'section','','pp-summary');
  if(result.virtual)el(side,'strong',T('Виртуальный плоттер','Virtual plotter'),'pp-ok');
  el(side,'div',T('Лист ','Page ')+(data.page+1)+(data.partial?T(' · выделение',' · selection'):'')+'  /  '+measures(report.size),'pp-eyebrow');
  el(side,'h3',report.ok?T('Всё внутри листа','Fits on paper'):T('Выходит за край','Outside the paper'),report.ok?'pp-ok':'pp-danger');
  const [x,y,r,b]=report.extent;
  const dl=el(side,'dl');
  const row=(name,value,bad=false)=>{el(dl,'dt',name);el(dl,'dd',value,bad?'pp-danger':'');};
  row(T('Размер записи','Drawing size'),measures([r-x,b-y]));
  row(T('Ноль от левого верхнего угла','Origin from top left'),measures(report.origin));
  row(T('Первый штрих от угла','First ink from top left'),measures(report.first));
  const names=[T('Слева','Left'),T('Сверху','Top'),T('Справа','Right'),T('Снизу','Bottom')];
  report.clearance.forEach((v,i)=>row(names[i],mm(v)+unit(),v<-.002));
  const [x0,y0,x1,y1]=report.work;
  el(side,'p',T('Ход от нуля','Travel from origin')+'  X '+mm(x0)+' … '+mm(x1)+'   Y '+mm(y0)+' … '+mm(y1)+unit(),'pp-travel');
  if(!report.ok)el(side,'p',T('Печать остановлена до старта. Уменьшите рисунок или сдвиньте содержимое внутрь листа.','Printing is blocked. Resize or move the content inside the paper.'),'pp-danger');
  else if(!ready)el(side,'p',result.connected?T('Для движения дождитесь готовности плоттера.','Wait for the plotter to be ready.'):T('Проверка без плоттера. Для пробы подключите устройство и откройте проверку заново.','Offline check. Connect a plotter and run this check again to try a raised pass.'),'pp-note');
  if(!result.limited)el(side,'p',T('Пределы станка не заданы. Размер листа проверен отдельно от доступного хода.','No machine limits configured. This checks the paper size only.'),'pp-warn');
  let chosen=null;
  if(ready&&reviewOrigin){
    const group=el(m.body,'div','','pp-ack');
    const anchor=window.arcticOrigin,mode=anchor.current();
    el(group,'strong',anchor.options().find(([key])=>key===mode)?.[1]?.replace('…',''));
    el(group,'p',T('Разметка листа и рабочий ноль плоттера задаются отдельно. ','The sheet origin and the controller zero are set separately. ')+anchor.explain(mode));
    const box=input(group,T('Проверил рабочий ноль, крепление ручки и свободный ход.','I checked the work zero, pen holder and available travel.'),false,{type:'checkbox'});
    el(group,'p',T('Если ручка уже установлена в новой точке, запомните XY. Затем нажмите «Начать печать» ещё раз.',
      'If the pen is positioned at the new origin, set XY here. Start printing again when ready.'),'pp-note');
    const zero=btn(m.footer,T('Запомнить XY без печати','Set XY without printing'),()=>{
      if(!box.checked)return;
      chosen={originConfirmed:true,setXY:true};m.d.close();
    },'pp-remember-xy');
    const print=btn(m.footer,T('Ноль совпадает. Печатать','Origin matches. Print'),()=>{
      if(!box.checked)return;
      chosen={originConfirmed:true};m.d.close();
    },'pp-confirm-origin');
    print.classList.add('ast-primary');
    print.disabled=zero.disabled=true;
    box.onchange=()=>{print.disabled=zero.disabled=!box.checked;};
  }else if(ready){
    const confirm=el(m.body,'div','','pp-ack');
    el(confirm,'p',T('Ручка останется поднятой. Рамка обведёт границы, полный проход повторит все движения XY. В конце каретка вернётся в рабочий ноль.','The pen stays up. Outline traces the bounds. Full pass follows every XY move. The carriage finishes at work zero.'));
    const box=input(confirm,T('Проверил крепление, ноль и свободный ход. Ручка поднята до Z ','I checked the holder, origin and clearance. Pen is raised to Z ')+mm(result.up)+unit(),false,{type:'checkbox'});
    const commands=[['frame',T('Обвести рамку','Trace bounds')],['travel',T('Пройти без чернил','Run pen up')]].map(([test_pass,name])=>{
      const b=btn(m.footer,name,()=>{
        if(!box.checked||!report.ticket)return;
        chosen={test_pass,ticket:report.ticket,confirmed:true};m.d.close();
      },'pp-'+test_pass);
      b.disabled=true;return b;
    });
    box.onchange=()=>commands.forEach(b=>b.disabled=!box.checked);
  }
  const close=btn(m.footer,T('Закрыть','Close'),()=>m.d.close(),'pp-close');close.focus();
  return new Promise(resolve=>m.d.addEventListener('close',()=>resolve(chosen),{once:true}));
}
window.arcticPreflight={review,render};
function init(){
  const target=id('print-check-slot');
  if(!target||id('pp-open')||window.PERO_EMBEDDED_WRITER||window.PERO_TEXT_DRAFT)return;
  const b=document.createElement('button');b.type='button';b.id='pp-open';b.className='btn btn-secondary';b.setAttribute('translate','no');b.setAttribute('aria-haspopup','dialog');
  const lang=()=>b.textContent=T('Проверить лист без чернил','Check sheet with pen up');
  lang();window.addEventListener('pero-language-change',lang);
  target.append(b);b.onclick=()=>window.visualizer?.startPrint(false,true);
  const sync=()=>b.disabled=!!window.visualizer?.printRangeLocked;
  new MutationObserver(sync).observe(id('btn-start-print'),{attributes:true,attributeFilter:['disabled']});sync();
}
register('preflight',2,'Проверка перед печатью','Preflight','Границы, первая точка и проход без чернил','Bounds, first point and raised pass',()=>launchTab('visualizer','pp-open'));
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
