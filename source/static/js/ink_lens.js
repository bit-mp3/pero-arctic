/* Measurements use layout coordinates in mm, not the physical size of a display pixel. */
(()=>{
'use strict';
const {T,id,el,btn,input,select,number,modal,register}=window.arcticTools;
const store='arctic.paper-view.v1',cache=new WeakMap();
let prefs={enabled:false,width:.32,dimensions:false};
try{
  const x=JSON.parse(localStorage.getItem(store));
  if(x&&Number.isFinite(x.width)&&x.width>=.05&&x.width<=3)
    prefs={enabled:x.enabled===true,width:x.width,dimensions:x.dimensions===true};
}catch{}
const mm=v=>(+v.toFixed(2)).toLocaleString(T('ru-RU','en-US'))+T(' мм',' mm');
const sizeText=b=>mm(b.w)+' × '+mm(b.h);
function path(strokes,start=0,end=strokes.length){
  const p=new Path2D();
  for(let i=start;i<end;i++){
    const st=strokes[i];if(!st?.length)continue;
    p.moveTo(...st[0]);if(st.length===1)p.lineTo(...st[0]);
    for(let j=1;j<st.length;j++)p.lineTo(...st[j]);
  }
  return p;
}
function build(strokes,start,count){
  const groups=[];
  for(let k=start;k<start+count;k++){
    const st=strokes[k];if(!st?.length)continue;
    const lens=[];
    let total=0;
    for(let j=1;j<st.length;j++){
      const len=Math.hypot(st[j][0]-st[j-1][0],st[j][1]-st[j-1][1]);lens.push(len);total+=len;
    }
    if(total<.5){groups.push([1,path(strokes,k,k+1)]);continue;}
    const edge=Math.min(.7,total*.32),breaks=[edge*.5,edge,total-edge,total-edge*.5];
    let last=0,offset=0,p;
    for(let j=0;j<lens.length;j++){
      const length=lens[j];if(!length)continue;
      const [x,y]=st[j],dx=st[j+1][0]-x,dy=st[j+1][1]-y;
      const stops=[0,...breaks.filter(t=>offset<t&&t<offset+length).map(t=>t-offset),length];
      for(let i=1;i<stops.length;i++){
        const a=stops[i-1],b=stops[i],pos=offset+(a+b)*.5,v=Math.min(pos,total-pos);
        const level=v<edge*.5?.58:v<edge?.77:dy/length>.25?1.12:dy/length<-.25?.88:1;
        if(level!==last){last=level;p=new Path2D();p.moveTo(x+dx*a/length,y+dy*a/length);groups.push([level,p]);}
        p.lineTo(x+dx*b/length,y+dy*b/length);
      }
      offset+=length;
    }
  }
  return {start,count,groups,before:path(strokes,0,start),after:path(strokes,start+count)};
}
function paint(ctx,strokes,start,count,width){
  if(!count||!strokes?.length||start<0||start+count>strokes.length)return false;
  let batch=cache.get(strokes);
  if(!batch||batch.start!==start||batch.count!==count){
    batch=build(strokes,start,count);cache.set(strokes,batch);
  }
  ctx.save();ctx.lineCap=ctx.lineJoin='round';
  ctx.stroke(batch.before);ctx.stroke(batch.after);
  ctx.globalAlpha*=.79;
  for(const [w,p] of batch.groups){ctx.lineWidth=width*w;ctx.stroke(p);}
  ctx.restore();return true;
}
function paintEditor(ed,ctx,s){
  if(!prefs.enabled||ed._deletePreview)return false;
  const start=ed._textStrokeOffset||0,end=ed._imageStrokeRange?.[0]??0;
  return paint(ctx,ed.renderedStrokes,start,end-start,Math.max(.92/s,prefs.width));
}
function bounds(strokes,a,b){
  let x=Infinity,y=Infinity,u=-Infinity,v=-Infinity;
  for(let i=Math.max(0,a);i<Math.min(b,strokes.length);i++){
    for(const [px,py] of strokes[i]){
      x=Math.min(px,x);y=Math.min(y,py);u=Math.max(px,u);v=Math.max(py,v);
    }
  }
  if(!Number.isFinite(x+y+u+v))return null;
  return {x,y,w:u-x,h:v-y};
}
function measurements(ed){
  const runs=[],rows=[];
  const strokes=ed.renderedStrokes,shift=ed._textStrokeOffset||0;
  for(const [index,line] of ed.documentLines.entries()){
    const boxes=[];
    for(const item of line.glyph_ranges||[]){
      const b=bounds(strokes,shift+item.stroke_start,shift+item.stroke_end);if(!b)continue;
      const label=ed.text.slice(item.source_start,item.source_end);
      const run={...b,index,label,id:item.source_start};
      boxes.push(run);runs.push(run);
    }
    if(!boxes.length)continue;
    const x=Math.min(...boxes.map(r=>r.x)),y=Math.min(...boxes.map(r=>r.y));
    rows.push({index,x,y,w:Math.max(...boxes.map(r=>r.x+r.w))-x,h:Math.max(...boxes.map(r=>r.y+r.h))-y,base:line.y});
  }
  return {rows,runs};
}
function selected(ed){
  const raw=ed.tableSection?.(ed.getSelectedTable?.())||ed.getSelectedSketch?.()||ed.getSelectedImage?.()||
        ed.getSelectedFormula?.()||ed.getSelectedGraph?.()||ed.getSelectedCodeBlock?.();
  if(!raw||![raw.x,raw.y,raw.width,raw.height].every(Number.isFinite))return null;
  return {x:raw.x,y:raw.y,w:raw.width,h:raw.height};
}
function drawDimensions(ed,ctx,x,y,s){
  if(!prefs.dimensions)return;
  const b=selected(ed);if(!b)return;
  const left=x+b.x*s,top=y+b.y*s,w=b.w*s,h=b.h*s;
  ctx.save();ctx.beginPath();ctx.rect(x,y,ed.pageWidth*s,ed.pageHeight*s);ctx.clip();
  ctx.strokeStyle='#017876';ctx.lineWidth=1.5;
  ctx.strokeRect(left,top,w,h);
  const label=sizeText(b);
  ctx.font='600 12px "Golos Text",sans-serif';
  const width=Math.ceil(ctx.measureText(label).width)+16;
  const tx=Math.max(x,Math.min(x+ed.pageWidth*s-width,left+w/2-width/2));
  const ty=top-29>=y?top-29:Math.min(y+ed.pageHeight*s-24,top+h+6);
  ctx.fillStyle='#015a59';ctx.fillRect(tx,ty,width,23);
  ctx.fillStyle='#fff';ctx.textBaseline='middle';ctx.textAlign='center';ctx.fillText(label,tx+width/2,ty+11.5);
  ctx.restore();
}
function nearest(rows,x,y){
  let best=null,dist=Infinity;
  for(const b of rows){
    const d=Math.hypot(Math.max(b.x-x,0,x-b.x-b.w),Math.max(b.y-y,0,y-b.y-b.h));
    if(d<dist){dist=d;best=b;}
  }
  return best;
}
async function open(){
  const m=modal('ink-lens',T('Размеры и чернила','Measure and ink'));
  if(!m)return;
  const ed=window.editor;
  m.message(T('Подготовка листа…','Preparing page…'));
  try{
    if(!await ed.flushCompilation())throw Error(T('Проверьте текст текущей страницы.','Check the current page.'));
    if(!m.d.open)return;
    const {runs,rows}=measurements(ed),object=selected(ed);
    const layout=el(m.body,'div','','lens-layout');
    const left=el(layout,'section'),right=el(layout,'section');
    const tools=el(left,'div','','lens-commands');
    const mode=select(tools,T('Измерить','Measure'),[['letter',T('Букву','Letter')],['row',T('Строку','Row')],['ruler',T('По двум точкам','Two points')],...(object?[['object',T('Объект','Object')]]:[])],object?'object':runs.length?'letter':'ruler');
    mode.id='lens-mode';
    const zoom=select(tools,T('Масштаб','Zoom'),[[1,T('Весь лист','Fit page')],[2,'2×'],[4,'4×'],[8,'8×'],[16,'16×']]);
    zoom.id='lens-zoom';
    const pane=el(left,'div','','lens-pane');
    const canvas=el(pane,'canvas');
    canvas.id='lens-view';canvas.ariaLabel=T('Выберите букву или две точки на странице','Choose a letter or two points on this page');
    const hint=el(left,'p','','lens-hint');
    const card=el(right,'div','','lens-measure');
    const title=el(card,'h3'),size=el(card,'strong'),info=el(card,'p');
    const move=el(card,'div','','lens-move');
    const back=btn(move,'‹',()=>step(-1),'lens-prev'),forward=btn(move,'›',()=>step(1),'lens-next');
    back.ariaLabel=T('Предыдущая','Previous');forward.ariaLabel=T('Следующая','Next');
    const controls=el(right,'div','','lens-settings');
    const ink=input(controls,T('Живые чернила на листе','Natural ink on page'),prefs.enabled,{type:'checkbox',id:'lens-ink'});
    const pen=input(controls,T('Толщина линии, мм','Stroke width, mm'),prefs.width,{min:.05,max:3,step:.01,id:'lens-width'});
    const dimensions=input(controls,T('Показывать размеры выбранных объектов','Show selected object dimensions'),prefs.dimensions,{type:'checkbox',id:'lens-dimensions'});
    el(right,'p',T('Высота считается между крайними точками штриха. Толщина линии меняет вид на экране и в PDF. Ход пера и глубина касания остаются прежними.','Height is the distance between stroke extremes. Ink weight changes the screen and PDF. Travel and contact depth are unchanged.'),'ast-note');
    const orig=ed.renderedStrokes,all=path(orig),first=ed._textStrokeOffset||0,last=ed._imageStrokeRange?.[0]||0;
    const ctx=canvas.getContext('2d');
    const pageW=ed.pageWidth,pageH=ed.pageHeight;
    let current=object||runs.find(x=>x.id===ed.caretIndex)||runs[0],points=[],s=1;
    const rowsFor=()=>mode.value==='row'?rows:runs;
    function selectMode(){
      const old=current;points=[];
      if(mode.value==='object')current=object;
      else if(mode.value==='ruler')current=null;
      else current=rowsFor().find(r=>r.index===old?.index)||rowsFor()[0];
      draw(true);
    }
    function step(delta){
      const array=rowsFor();
      current=array[Math.max(0,Math.min(array.length-1,array.indexOf(current)+delta))];draw(true);
    }
    function draw(center=false){
      if(!m.d.open)return;
      const arr=rowsFor(),n=arr.indexOf(current);
      move.hidden=n<0;back.disabled=n<=0;forward.disabled=n<0||n===arr.length-1;
      const line=mode.value==='row';
      hint.textContent=mode.value==='ruler'?T('Укажите две точки. Третья начинает новый замер.','Pick two points. A third starts a new measurement.'):
        T('Щёлкните по тексту или выберите стрелками.','Click the text or use the arrow buttons.');
      if(current){
        title.textContent=mode.value==='object'?T('Выбранный объект','Selection'):
          (line?T('Строка ','Row ')+(current.index+1):'«'+current.label+'»')+'   ·   '+(n+1)+' / '+arr.length;
        size.textContent=sizeText(current);
        const after=rows.find(r=>r.index>current.index);
        info.textContent=line&&after?T('Шаг до следующей строки ','Next baseline ')+mm(after.base-current.base)+
          T('. Зазор ','. Gap ')+mm(after.y-current.y-current.h):T('Ширина × высота','Width × height');
      }else{
        title.textContent=T('Расстояние','Distance');
        size.textContent=points.length===2?mm(Math.hypot(points[1][0]-points[0][0],points[1][1]-points[0][1])):T('Выберите точки','Select points');
        info.textContent=points.length===2?'ΔX '+mm(points[1][0]-points[0][0])+'   ΔY '+mm(points[1][1]-points[0][1]):points.length?'X '+mm(points[0][0])+'   Y '+mm(points[0][1]):'';
      }
      const fit=Math.min((pane.clientWidth-24)/pageW,(pane.clientHeight-24)/pageH);
      s=Math.max(.35,fit)*Number(zoom.value);
      // Canvas only covers the visible area. The scroll surface can be much larger.
      pane.style.setProperty('--lw',Math.ceil(s*pageW)+'px');pane.style.setProperty('--lh',Math.ceil(s*pageH)+'px');
      if(center&&current){pane.scrollLeft=(current.x+current.w/2)*s-pane.clientWidth/2;pane.scrollTop=(current.y+current.h/2)*s-pane.clientHeight/2;}
      paintPage();
    }

    function origin(){
      return [Math.max(10,(pane.clientWidth-pageW*s)/2)-pane.scrollLeft,Math.max(10,(pane.clientHeight-pageH*s)/2)-pane.scrollTop];
    }
    function paintPage(){
      const d=Math.min(2,window.devicePixelRatio||1),width=pane.clientWidth,height=pane.clientHeight;
      canvas.width=width*d;canvas.height=height*d;
      canvas.style.width=width+'px';canvas.style.height=height+'px';
      const [x,y]=origin();
      ctx.scale(d,d);ctx.translate(x,y);ctx.scale(s,s);
      ctx.fillStyle='#fefefe';ctx.fillRect(0,0,pageW,pageH);
      ctx.save();ctx.beginPath();ctx.rect(0,0,pageW,pageH);ctx.clip();
      ctx.lineWidth=.85/s;
      const grid=ed.gridType==='squared',ruled=ed.gridType==='lined';
      if(grid||ruled){
        const gs=ed.gridSettings||{},usable=Math.max(1,pageH-ed.marginTop-ed.marginBottom);
        const gap=Math.max(.01,grid?(gs.cellMm||5):gs.lineMode==='count'?usable/(Math.max(2,gs.lineCount||30)-1):gs.ruleMm||8);
        ctx.strokeStyle=ruled&&gs.copybook?'#92bddf':'#d5e6f4';ctx.beginPath();
        if(grid)for(let k=gap;k<pageW;k+=gap){ctx.moveTo(k,0);ctx.lineTo(k,pageH);}
        for(let k=grid?0:ed.marginTop;k<=pageH-(grid?0:ed.marginBottom)+.0001;k+=gap){ctx.moveTo(0,k);ctx.lineTo(pageW,k);}
        ctx.stroke();
        if(ruled&&gs.copybook)window.ArcticCopybook?.paint(ctx,pageW,ed.marginTop,pageH-ed.marginBottom,gap,gs);
      }
      ctx.lineJoin=ctx.lineCap='round';ctx.strokeStyle=ed.previewInk||'#143a83';
      ctx.lineWidth=Math.max(.8/s,Number(pen.value)||.32);
      if(!ink.checked||!paint(ctx,orig,first,last-first,ctx.lineWidth))ctx.stroke(all);
      for(const obj of [...ed.graphs,...ed.formulas]){
        if(ed.imagePage(obj)!==ed.activePageIdx)continue;
        const p=ed._objectPreviews?.[obj.id];
        if(p?.path){ctx.save();ctx.translate(obj.x,obj.y);ctx.scale(obj.width/p.width,obj.height/p.height);ctx.stroke(p.path);ctx.restore();}
      }
      ctx.restore();
      ctx.strokeStyle='#007373';ctx.fillStyle='#00887d21';ctx.lineWidth=1.6/s;
      if(current){
        const {x,y,w,h}=current;
        ctx.fillRect(x,y,w,h);ctx.strokeRect(x,y,w,h);
        if(Number.isFinite(current.base)){
          ctx.setLineDash([6/s,3/s]);ctx.beginPath();ctx.moveTo(0,current.base);ctx.lineTo(pageW,current.base);ctx.stroke();ctx.setLineDash([]);
        }
      }
      if(points.length){
        ctx.fillStyle='#007373';
        if(points.length===2){ctx.beginPath();ctx.moveTo(...points[0]);ctx.lineTo(...points[1]);ctx.stroke();}
        for(const target of points){ctx.beginPath();ctx.arc(...target,3.8/s,0,Math.PI*2);ctx.fill();}
      }
    }
    canvas.onclick=e=>{
      const r=canvas.getBoundingClientRect(),[x,y]=origin(),a=(e.clientX-r.left-x)/s,b=(e.clientY-r.top-y)/s;
      if(a<0||b<0||a>pageW||b>pageH)return;
      if(mode.value==='ruler'){if(points.length===2)points=[];points.push([a,b]);}
      else if(mode.value!=='object')current=nearest(rowsFor(),a,b);
      draw();
    };
    let frame;
    pane.onscroll=()=>{cancelAnimationFrame(frame);frame=requestAnimationFrame(paintPage);};
    mode.onchange=selectMode;zoom.onchange=()=>draw(true);
    controls.oninput=()=>draw();
    btn(m.footer,T('Закрыть','Close'),()=>m.d.close());
    btn(m.footer,T('Применить к виду','Apply view'),()=>{
      prefs={enabled:ink.checked,width:number(pen),dimensions:dimensions.checked};
      try{localStorage.setItem(store,JSON.stringify(prefs));}catch{}
      ed.render();m.d.close();
    },'lens-apply').classList.add('ast-primary');
    const observer=new ResizeObserver(()=>draw());
    observer.observe(pane);
    m.d.addEventListener('close',()=>{observer.disconnect();cancelAnimationFrame(frame);});
    m.message(T('Страница ','Page ')+(ed.activePageIdx+1)+' · '+mm(pageW)+' × '+mm(pageH));
    draw(true);
  }catch(e){m.message(e.message,true);}
}
register('measure',2,'Размеры и чернила','Measure and ink','Высота буквы, шаг строк, линейка и толщина','Letter height, line pitch, ruler and ink width',open);
window.arcticInk={open,paint,settings:()=>({...prefs}),measurements,paintEditor,drawDimensions};
})();
