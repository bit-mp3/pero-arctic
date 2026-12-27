/* Coordinates are millimetres after rotation. All three views use the
   document captured when the page was compiled, even if the editor moved on. */
(()=>{
'use strict';
function capture(ed,stats={}){
  const g=ed?.gridSettings||{},kind=ed?.gridType||'none';
  const w=Number(stats.print_width)||Number(ed?.pageWidth)||210,h=Number(stats.print_height)||Number(ed?.pageHeight)||297;
  const top=Number(ed?.marginTop)||0,bottom=Number(ed?.marginBottom)||0;
  const usable=Math.max(1,(Number(ed?.pageHeight)||h)-top-bottom);
  return Object.freeze({width:w,height:h,kind,top,bottom,rotation:Number(stats.rotation)||0,
    step:kind==='squared'?Number(g.cellMm)||5:g.lineMode==='count'?usable/Math.max(1,(Number(g.lineCount)||30)-1):Number(g.ruleMm)||8,
    copybook:g.copybook===true,copybookHeight:Number(g.copybookHeight)||4,copybookSlant:g.copybookSlant===true});
}
function paint(ctx,view,scale){
  if(!view||!['squared','lined'].includes(view.kind))return;
  const {rotation:r,width:w,height:h,step}=view;
  if(![w,h,step,scale].every(v=>Number.isFinite(v)&&v>0)||w>2000||h>2000)return;
  const sideways=r===90||r===270,width=sideways?h:w,height=sideways?w:h;
  ctx.save();
  if(r===90)ctx.transform(0,1,-1,0,w,0);
  else if(r===180)ctx.transform(-1,0,0,-1,w,h);
  else if(r===270)ctx.transform(0,-1,1,0,0,h);
  ctx.strokeStyle=view.copybook?'#a9c8e0':'#d7e5f2';ctx.lineWidth=.9/scale;
  const grid=view.kind==='squared',top=grid?0:view.top,limit=grid?height:height-view.bottom;
  ctx.beginPath();
  if(grid)for(let i=1;i<=2000&&i*step<width;i++){ctx.moveTo(i*step,0);ctx.lineTo(i*step,height);}
  for(let i=grid?1:0;i<=2000&&top+i*step<=limit+.00001;i++){
    const y=top+i*step;ctx.moveTo(0,y);ctx.lineTo(width,y);
  }
  ctx.stroke();
  if(!grid&&view.copybook)window.ArcticCopybook?.paint(ctx,width,top,limit,step,view);
  ctx.restore();
}
function camera(canvas,redraw,prefix){
  const {T,el,btn}=window.arcticTools;
  const group=el(canvas.parentElement,'div','','ap-camera');
  group.setAttribute('role','group');group.setAttribute('aria-label',T('Масштаб бумаги','Paper zoom'));
  const reset=btn(group,T('Лист','Page'),()=>change(1),'ac-'+prefix+'-all');
  const detail=btn(group,T('По записи','Fit ink'),()=>{
    if(!view||!ink||!ink.every(Number.isFinite))return;
    const [x,y,a,b]=ink;
    change(Math.min((canvas.width-90)/(a-x+5),(canvas.height-90)/(b-y+5))/base,[(x+a)/2,(y+b)/2]);
  },'ac-'+prefix+'-ink');
  const minus=btn(group,'−',()=>change(zoom/1.5),'ac-'+prefix+'-minus');
  const status=el(group,'output');
  const plus=btn(group,'+',()=>change(zoom*1.5),'ac-'+prefix+'-plus');
  minus.setAttribute('aria-label',T('Уменьшить','Zoom out'));
  plus.setAttribute('aria-label',T('Увеличить','Zoom in'));
  let base=1,zoom=1,center=null,view=null,ink=null,drag=null,raf;
  function queue(){
    cancelAnimationFrame(raf);
    raf=requestAnimationFrame(()=>{if(canvas.isConnected)redraw();});
  }
  function change(level,nextCenter){
    zoom=Math.max(1,Math.min(20,level));
    center=zoom===1?null:nextCenter||center||view?.mid;
    queue();
  }
  function viewport(bounds,fit,content){
    const [x,y,r,b]=bounds;
    base=fit;ink=content;
    const mid=[(x+r)/2,(y+b)/2];
    const scale=fit*zoom;
    const [cx,cy]=center||mid;
    const px=Math.max(x,Math.min(cx,r)),py=Math.max(y,Math.min(cy,b));
    view={mid,scale,px,py};
    plus.disabled=zoom>=20;minus.disabled=zoom<=1;
    detail.disabled=!content||!content.every(Number.isFinite);
    reset.setAttribute('aria-pressed',String(zoom===1));
    const value=Math.round(zoom*100)+'%';
    if(status.textContent!==value)status.textContent=value;
    canvas.classList.toggle('ap-pan',zoom>1);
    return {scale,px,py};
  }
  canvas.tabIndex=0;
  canvas.title=T('Перетащите увеличенный лист или используйте стрелки. Ctrl + колесо меняет масштаб.','Drag or use arrows to pan. Ctrl + wheel changes zoom.');
  canvas.onkeydown=e=>{
    const shift={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowDown:[0,1],ArrowUp:[0,-1]}[e.key];
    if(shift&&zoom>1)change(zoom,[view.px+shift[0]*110/view.scale,view.py+shift[1]*110/view.scale]);
    else if(e.key==='+'||e.key==='=')change(zoom*1.5);
    else if(e.key==='-')change(zoom/1.5);
    else if(e.key==='0')change(1);
    else return;
    e.preventDefault();e.stopPropagation();
  };
  const pixels=()=>{
    const rect=canvas.getBoundingClientRect();
    return Math.max(canvas.width/rect.width,canvas.height/rect.height);
  };
  canvas.addEventListener('wheel',e=>{
    if(!e.ctrlKey||!view)return;
    e.preventDefault();e.stopPropagation();
    const rect=canvas.getBoundingClientRect(),z=Math.min(20,Math.max(1,zoom*(e.deltaY<0?1.24:1/1.24)));
    const k=(1-zoom/z)*pixels()/view.scale;
    change(z,[view.px+(e.clientX-rect.x-rect.width*.5)*k,view.py+(e.clientY-rect.y-rect.height*.5)*k]);
  },{passive:false});
  canvas.onpointerdown=e=>{
    if(!e.isPrimary||e.button!==0||zoom===1)return;
    drag={x:e.clientX,y:e.clientY,k:pixels()/view.scale,...view};
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove=e=>{
    if(!drag||!e.isPrimary)return;
    change(zoom,[drag.px-(e.clientX-drag.x)*drag.k,drag.py-(e.clientY-drag.y)*drag.k]);
  };
  canvas.onlostpointercapture=canvas.onpointercancel=()=>{drag=null;};
  return {viewport,reset:()=>change(1)};
}
window.arcticPaper={capture,paint,camera};
})();
