/* Arctic path workshop. Immutable geometry drafts use the sketch's original
   units. All user-facing distances and simplification errors are on-paper mm. */
(()=>{
'use strict';
const POINT_LIMIT=650000, LINE_LIMIT=90000;
const clamp=(v,lo,hi)=>Math.min(hi,Math.max(lo,v));
const same=(a,b)=>a[0]===b[0]&&a[1]===b[1];
const closed=line=>line.length>=4&&same(line[0],line.at(-1));
const countNodes=line=>line.length-Number(closed(line));
const accepts=sk=>!!sk&&!sk.ocr_label&&(!sk.vector||sk.vector.type==='drawing')&&
  Array.isArray(sk.strokes)&&sk.strokes.some(s=>Array.isArray(s)&&s.length>=2);

function rotation(tokens){
  // Lexicographically smallest cyclic rotation, in linear time.
  const n=tokens.length;
  let a=0,b=1,k=0;
  while(a<n&&b<n&&k<n){
    const c=tokens[(a+k)%n],d=tokens[(b+k)%n];
    if(c===d){k++;continue;}
    if(c>d){a+=k+1;if(a===b)a++;}
    else{b+=k+1;if(a===b)b++;}
    k=0;
  }
  const i=Math.min(a,b);
  return tokens.slice(i).concat(tokens.slice(0,i)).join('|');
}
function contourKey(line){
  const ring=closed(line),tokens=line.map(p=>p[0]+','+p[1]);
  if(ring)tokens.pop();
  const a=ring?rotation(tokens):tokens.join('|');
  tokens.reverse();
  const b=ring?rotation(tokens):tokens.join('|');
  return (ring?'c':'o')+(a<b?a:b);
}

function projection(x,y,a,b,sx,sy){
  const dx=(b[0]-a[0])*sx,dy=(b[1]-a[1])*sy;
  const u=(x-a[0])*sx,v=(y-a[1])*sy;
  const t=dx||dy?clamp((dx*u+dy*v)/(dx*dx+dy*dy),0,1):0;
  return {d:(u-dx*t)**2+(v-dy*t)**2,t};
}
function simplify(line,sx,sy,tolerance,budget){
  if(line.length<3)return line;
  const keep=new Uint8Array(line.length);
  const stack=[0,line.length-1];
  keep[0]=keep[line.length-1]=1;
  while(stack.length){
    const end=stack.pop(),start=stack.pop();
    // A pathological sawtooth must never freeze the editor. Nothing is
    // committed until the whole operation has completed successfully.
    budget.left-=end-start-1;
    if(budget.left<0)throw Error('complex');
    let best=tolerance*tolerance,at=-1;
    for(let i=start+1;i<end;i++){
      const p=line[i],d=projection(p[0],p[1],line[start],line[end],sx,sy).d;
      if(d>best){at=i;best=d;}
    }
    if(at!==-1){keep[at]=1;stack.push(start,at,at,end);}
  }
  const result=line.filter((_,i)=>keep[i]);
  if(result.length===line.length||(closed(line)&&result.length<4))return line;
  if(result.length===2&&same(result[0],result[1]))return line;
  return result;
}

class Draft{
  constructor(sk){
    if(!accepts(sk))throw Error('empty');
    if(sk.strokes.length>LINE_LIMIT)throw Error('complex');
    this.w=Number(sk.width);this.h=Number(sk.height);
    this.x=Number(sk.x??0);this.y=Number(sk.y??0);
    this.mx=Number(sk.min_x??0);this.my=Number(sk.min_y??0);
    this.sx=this.w/Number(sk.orig_width||this.w);
    this.sy=this.h/Number(sk.orig_height||this.h);
    if(![this.x,this.y,this.w,this.h,this.mx,this.my,this.sx,this.sy].every(Number.isFinite)||
       Math.min(this.w,this.h,this.sx,this.sy)<=0||Math.max(this.w,this.h)>10000)throw Error('invalid');
    let points=0;
    for(const line of sk.strokes){
      if(!Array.isArray(line)||!line.length)throw Error('invalid');
      if((points+=line.length)>POINT_LIMIT)throw Error('complex');
      for(const p of line){
        if(!Array.isArray(p)||!Number.isFinite(p[0])||!Number.isFinite(p[1])||
            !(Math.abs(this.u(p))<=20000&&Math.abs(this.v(p))<=20000))throw Error('invalid');
      }
    }
    this.sketch=sk;this.original=this.paths=sk.strokes;
    this.index=this.paths.findIndex(s=>s.length>=2);this.node=0;
    this.cache=new WeakMap();this.past=[];this.future=[];
    this.before=this.stats();
  }
  u(p){return (p[0]-this.mx)*this.sx;}
  v(p){return (p[1]-this.my)*this.sy;}
  raw(x,y){return [x/this.sx+this.mx,y/this.sy+this.my];}
  get line(){return this.paths[this.index];}
  get point(){return this.line[this.node];}
  get dirty(){return this.paths!==this.original;}
  distance(a,b){return Math.hypot((a[0]-b[0])*this.sx,(a[1]-b[1])*this.sy);}
  measure(line){
    let info=this.cache.get(line);
    if(info)return info;
    let left=Infinity,top=Infinity,right=-Infinity,bottom=-Infinity,length=0;
    for(let i=0;i<line.length;i++){
      const x=this.u(line[i]),y=this.v(line[i]);
      left=Math.min(left,x);right=Math.max(right,x);top=Math.min(top,y);bottom=Math.max(bottom,y);
      if(i)length+=this.distance(line[i-1],line[i]);
    }
    info={left,top,right,bottom,length};
    this.cache.set(line,info);return info;
  }
  stats(){
    let points=0,ink=0,air=0,end=null;
    for(const line of this.paths){
      points+=line.length;
      if(line.length<2)continue;
      if(end)air+=this.distance(end,line[0]);
      ink+=this.measure(line).length;end=line.at(-1);
    }
    return {points,ink,air,lines:this.paths.length};
  }
  pick(index,node=0){
    this.index=clamp(index,0,this.paths.length-1);
    this.node=clamp(node,-1,countNodes(this.line)-1);
  }
  entry(){return {paths:this.paths,index:this.index,node:this.node};}
  change(paths,index=this.index,node=this.node){
    const old=this.entry();
    if(paths.length>LINE_LIMIT)throw Error('complex');
    let cost=paths.length,total=0;
    for(let i=0;i<paths.length;i++){
      total+=paths[i].length;
      if(paths[i]!==old.paths[i])cost+=paths[i].length;
    }
    if(total>POINT_LIMIT)throw Error('complex');
    if(!paths.some(s=>s.length>=2))throw Error('last');
    this.past.push({...old,cost});
    let weight=this.past.reduce((s,e)=>s+e.cost,0);
    while(this.past.length>60||(weight>1800000&&this.past.length>1))weight-=this.past.shift().cost;
    this.future=[];this.paths=paths;this.pick(index,node);
  }
  undo(redo=false){
    const a=redo?this.future:this.past,b=redo?this.past:this.future;
    const entry=a.pop();
    if(!entry)return false;
    b.push({...this.entry(),cost:entry.cost});
    this.paths=entry.paths;this.pick(entry.index,entry.node);return true;
  }
  replace(line,node=this.node){
    if(line===this.line)return false;
    const paths=this.paths.slice();paths[this.index]=line;
    this.change(paths,this.index,node);
    return true;
  }
  moved(x,y){
    if(!this.point||![x,y].every(Number.isFinite)||x<0||y<0||x>this.w||y>this.h)throw Error('bounds');
    if(Math.hypot(x-this.u(this.point),y-this.v(this.point))<1e-8)return this.line;
    const line=this.line.slice();
    line[this.node]=this.raw(x,y);
    if(this.node===0&&closed(this.line))line[line.length-1]=line[0];
    return line;
  }
  insert(segment,t=.5){
    const line=this.line.slice();
    if(!line[segment]||!line[segment+1])return false;
    const a=line[segment],b=line[segment+1];
    if(t<=0||t>=1||same(a,b))return false;
    line.splice(segment+1,0,[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t]);
    return this.replace(line,segment+1);
  }
  get canRemoveNode(){return this.node>=0&&this.line.length>(closed(this.line)?4:2);}
  removeNode(){
    if(!this.canRemoveNode)return false;
    const line=this.line.slice();line.splice(this.node,1);
    if(closed(this.line))line[line.length-1]=line[0];
    return this.replace(line);
  }
  removePath(){
    if(this.paths.length===1)throw Error('last');
    this.change(this.paths.filter((_,i)=>i!==this.index),this.index,-1);
  }
  reverse(){
    if(this.line.length<2)return false;
    let node=this.node<0?-1:this.line.length-1-this.node;
    if(closed(this.line)&&this.node===0)node=0;
    return this.replace(this.line.slice().reverse(),node);
  }
  reorder(to){
    if(!Number.isInteger(to)||to<0||to>=this.paths.length)throw Error('order');
    if(to===this.index)return false;
    const paths=this.paths.slice();
    paths.splice(this.index,1);paths.splice(to,0,this.line);
    this.change(paths,to);return true;
  }
  split(){
    if(this.node<=0||this.node>=this.line.length-1)return false;
    const paths=this.paths.slice();
    paths.splice(this.index,1,this.line.slice(0,this.node+1),this.line.slice(this.node));
    this.change(paths,this.index+1,0);return true;
  }
  merge(){
    const a=this.line,b=this.paths[this.index+1];
    if(!b||!same(a.at(-1),b[0]))throw Error('join');
    const paths=this.paths.slice();
    paths.splice(this.index,2,a.concat(b.slice(1)));
    this.change(paths,this.index,a.length-1);
  }
  duplicates(){
    if(this.lastCheck?.paths===this.paths)return this.lastCheck.groups;
    const ids=new Map(),groups=new Map();
    for(let i=0;i<this.paths.length;i++){
      const key=contourKey(this.paths[i]);
      if(!ids.has(key))ids.set(key,i);
      else groups.set(i,ids.get(key));
    }
    this.lastCheck={paths:this.paths,groups};
    return groups;
  }
  deduplicate(){
    const copies=this.duplicates();
    if(!copies.size)return 0;
    const selected=copies.get(this.index)??this.index;
    const paths=[],n=this.paths.length;
    let index=0;
    for(let i=0;i<n;i++){
      if(i===selected)index=paths.length;
      if(!copies.has(i))paths.push(this.paths[i]);
    }
    this.change(paths,index,-1);
    this.lastCheck=null;
    return copies.size;
  }
  simplify(mm,all){
    if(!Number.isFinite(mm)||mm<.001||mm>5)throw Error('tolerance');
    let removed=0;
    const budget={left:18000000};
    const paths=this.paths.map((line,i)=>{
      if(!all&&i!==this.index)return line;
      const out=simplify(line,this.sx,this.sy,mm,budget);
      removed+=line.length-out.length;
      return out;
    });
    if(removed)this.change(paths,this.index,-1);
    return removed;
  }
  hit(x,y,tolerance,nodes=true){
    const q=this.raw(x,y),range=tolerance*tolerance;
    let best=null,closest=range;
    // The active line is preferred for ties at crossings.
    for(let j=0;j<this.paths.length;j++){
      const i=j===0?this.index:j<=this.index?j-1:j;
      const line=this.paths[i],b=this.measure(line);
      if(x<b.left-tolerance||x>b.right+tolerance||y<b.top-tolerance||y>b.bottom+tolerance)continue;
      for(let k=0;k<line.length;k++){
        if(nodes){
          const d=(x-this.u(line[k]))**2+(y-this.v(line[k]))**2;
          if(d<=range&&(!best||best.node<0||d<closest)){
            best={index:i,node:closed(line)&&k===line.length-1?0:k};closest=d;
            if(d===0)return best;
          }
        }
        if(k===0||(best&&best.node>=0))continue;
        const {d,t}=projection(q[0],q[1],line[k-1],line[k],this.sx,this.sy);
        if(d<closest){best={index:i,node:-1,segment:k-1,t};closest=d;}
      }
    }
    return best;
  }
  commit(ed,page){
    const sk=this.sketch;
    if(!this.dirty)return false;
    if(ed.activePageIdx!==page||!ed.sketches.includes(sk)||sk.strokes!==this.original||
       sk.width!==this.w||sk.height!==this.h||sk.x!==this.x||sk.y!==this.y||
       Number(sk.min_x??0)!==this.mx||Number(sk.min_y??0)!==this.my||
       this.w/Number(sk.orig_width||this.w)!==this.sx||this.h/Number(sk.orig_height||this.h)!==this.sy||
       (ed.imagePage?.(sk)??sk.page??0)!==page)throw Error('changed');
    if(!ed.history?.push)throw Error('changed');
    ed.history.push(window.arcticTools.T('Правка штрихов','Edit paths'));
    sk.strokes=this.paths;
    ed.selectedSketchId=sk.id;
    ed.triggerRecompile();ed.render();window.app?.flushAutosave?.();
    return true;
  }
}

if(typeof document==='undefined'){
  if(typeof module!=='undefined')module.exports={Draft,accepts,countNodes,closed,contourKey};
  return;
}

const {T,el,modal,input,select,register,launchTab}=window.arcticTools;
const icons={
  pointer:'M4 3l15 9-7 1-3 7z',
  add:'M3 16l6-6 7 6 5-5M15 3v7m-3.5-3.5h7',
  pan:'M7 12V6a1.5 1.5 0 0 1 3 0v5-8a1.5 1.5 0 0 1 3 0v8-6a1.5 1.5 0 0 1 3 0v7-4a1.5 1.5 0 0 1 3 0v8a6 6 0 0 1-6 6h-1c-3 0-5-3-7-6l-2-3c-1-2 1-3 2-2l2 2',
  undo:'M9 5L3 11l6 6M3 11h12a5 5 0 0 1 0 10h-3',
  redo:'M15 5l6 6-6 6m6-6H9a5 5 0 0 0 0 10h3',
  minus:'M5 12h14',plus:'M5 12h14M12 5v14',
  fit:'M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5M8 9h8v6H8z',
  focus:'M17 17l5 5M3 10a7 7 0 1 1 14 0 7 7 0 0 1-14 0M7 10h6m-3-3v6',
  left:'M15 5l-7 7 7 7',right:'M9 5l7 7-7 7',
  down:'M12 4v16M6 14l6 6 6-6',up:'M12 20V4m-6 6 6-6 6 6',
  flip:'M3 8h17l-4-4M21 16H4l4 4',remove:'M3 6h18M9 6V3h6v3m-9 0 1 15h10l1-15m-8 4v7m4-7v7',
  split:'M3 4l5 5m8 6 5 5M6 18l12-12M3 14h4v4H3zM17 6h4v4h-4z',
  join:'M3 16l7-6m4 0 7 6M10 8h4v4h-4z',
  duplicate:'M9 9h11v11H9zM5 15H3V3h12v2M12 14h5',
  smooth:'M3 16c5-14 12 6 18-8M3 12V8h4m10 8h4v-4'
};
const notice=key=>({
  invalid:T('Некорректные точки или размеры рисунка.','The drawing has invalid points or dimensions.'),
  complex:T('Слишком сложный рисунок. Выберите один штрих или загрузите меньше слоёв.','Drawing too complex. Select a single path or import fewer layers.'),
  bounds:T('Точка должна оставаться внутри рамки рисунка.','Keep the point within the drawing frame.'),
  last:T('Оставьте хотя бы один штрих. Весь рисунок можно удалить на листе.','Keep at least one path. To remove the whole drawing, use the page editor.'),
  order:T('Укажите существующий номер.','Enter an existing number.'),
  tolerance:T('Введите допуск от 0,001 до 5 мм.','Enter a tolerance from 0.001 to 5 mm.'),
  changed:T('Рисунок или лист изменился. Откройте мастерскую заново.','The drawing or page has changed. Reopen the workshop.'),
  join:T('Конец штриха и начало следующего должны совпадать.','The end of the path must meet the start of the next.'),
  empty:T('Выберите рисунок на текущей странице.','Select a drawing on this page.')
})[key]||key;

function open(ed=window.editor,chosen=ed?.getSelectedSketch?.()){
  const m=modal('path-studio',T('Мастерская траекторий','Path workshop'));
  if(!m)return;
  const {d,body,footer,message}=m,page=ed?.activePageIdx;
  const sketches=(ed?.sketches||[]).filter(sk=>accepts(sk)&&(ed.imagePage?.(sk)??sk.page??0)===page);
  const number=(n,digits=2)=>n.toLocaleString(document.documentElement.lang,{maximumFractionDigits:digits});
  const mm=T(' мм',' mm');
  function attempt(fn){
    try{return fn();}catch(e){message(notice(e.message),true);}
  }
  function button(parent,key,label,fn,icon='',small=false){
    const b=el(parent,'button','','ps-btn'+(small?' ps-icon':''));
    b.id='ps-'+key;b.type='button';
    if(icon){
      const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');
      svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
      path.setAttribute('d',icons[icon]);svg.append(path);b.append(svg);
    }
    if(!small)b.append(document.createTextNode(label));
    b.setAttribute('aria-label',label);b.title=label;
    b.onclick=()=>attempt(fn);
    return b;
  }
  const action=(parent,key,label,fn)=>button(parent,key,label,fn,'',false);
  if(!sketches.length){
    d.classList.add('ps-empty');
    el(body,'p',T('На этом листе нет эскизов для правки. Добавьте чертёж или нарисуйте линии от руки.','No editable paths on this page. Import a drawing or draw a freehand sketch.'));
    const row=el(body,'div','','ps-row');
    action(row,'load',T('Открыть чертёж','Import drawing'),()=>{d.close();window.sheetStudio.vectors();});
    action(row,'draw',T('Нарисовать','Freehand sketch'),()=>{d.close();launchTab('editor','btn-toolbar-draw-sketch');});
    action(footer,'close',T('Закрыть','Close'),()=>d.close());return;
  }
  let g,tool='pointer',drag=null,space=false,frame=0,baseDirty=true,copies=null;
  const camera={w:1,h:1,k:1,cx:0,cy:0,z:1,ratio:1};
  const sheet=el(body,'div','','ps-sheet');
  const main=el(sheet,'div','','ps-main');
  const bar=el(main,'div','','ps-toolbar');
  const tools=el(bar,'div','','ps-group');
  const modes={
    pointer:button(tools,'pointer',T('Узлы','Nodes'),()=>mode('pointer'),'pointer'),
    add:button(tools,'add',T('Добавить узел','Add node'),()=>mode('add'),'add'),
    pan:button(tools,'pan',T('Панорама','Pan view'),()=>mode('pan'),'pan',true)
  };
  const time=el(bar,'div','','ps-group');
  const undo=button(time,'undo',T('Отменить','Undo'),()=>history(false),'undo',true);
  const redo=button(time,'redo',T('Повторить','Redo'),()=>history(true),'redo',true);
  undo.setAttribute('aria-keyshortcuts','Control+Z');redo.setAttribute('aria-keyshortcuts','Control+Y');
  const magnify=el(bar,'div','','ps-group ps-magnify');
  const minus=button(magnify,'minus',T('Уменьшить','Zoom out'),()=>zoom(.8),'minus',true);
  const zoomLabel=el(magnify,'span','','ps-zoom');
  const plus=button(magnify,'plus',T('Увеличить','Zoom in'),()=>zoom(1.25),'plus',true);
  button(magnify,'fit',T('Весь рисунок','Fit drawing'),()=>fit(false),'fit',true);
  button(magnify,'focus',T('Приблизить штрих','Fit selected path'),()=>fit(true),'focus',true);
  const area=el(main,'div','','ps-area'),canvas=el(area,'canvas');
  canvas.id='ps-board';canvas.tabIndex=0;
  canvas.setAttribute('aria-label',T('Штрихи рисунка. Для точных правок используйте поля координат.','Drawing paths. Use the coordinate fields for precise changes.'));
  const ctx=canvas.getContext('2d'),base=document.createElement('canvas'),under=base.getContext('2d');
  const help=el(main,'div','','ps-help');
  const hint=el(help,'span');hint.id='ps-hint';canvas.setAttribute('aria-describedby',hint.id);
  const travel=input(help,T('Переезды','Pen travel'),false,{type:'checkbox',id:'ps-travel'});
  travel.onchange=()=>paint(true);
  const metrics=el(main,'div','','ps-measures');
  metrics.setAttribute('aria-live','polite');
  const measures={};
  for(const [key,label] of [['lines',T('Штрихи','Paths')],['points',T('Точки','Points')],
                           ['ink',T('Письмо, мм','Ink, mm')],['air',T('Переезды, мм','Travel, mm')]]){
    const cell=el(metrics,'div');
    el(cell,'span',label);
    measures[key]=el(cell,'strong');
    measures[key].id='ps-stat-'+key;
  }
  const side=el(sheet,'aside','','ps-inspector');
  const list=select(side,T('Рисунок на листе','Drawing on page'),sketches.map((sk,i)=>[
    String(i),(i+1)+'. '+(sk.vector?.ext?String(sk.vector.ext).toUpperCase():
      sk.vector?T('Чертёж','Drawing'):T('Эскиз','Sketch'))+' · '+number(+sk.width)+' × '+number(+sk.height)+mm
  ]));
  list.id='ps-drawing';
  const tabs=el(side,'div','','ps-tabs');
  tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label',T('Инструменты штрихов','Path tools'));
  const panels=[el(side,'section','','ps-edit'),el(side,'section','','ps-clean')];
  const picks=[T('Правка','Edit'),T('Очистка','Cleanup')].map((label,i)=>{
    const b=action(tabs,'tab-'+i,label,()=>showTab(i));
    panels[i].id='ps-panel-'+i;panels[i].setAttribute('role','tabpanel');
    panels[i].setAttribute('aria-labelledby',b.id);
    b.setAttribute('aria-controls',panels[i].id);b.setAttribute('role','tab');
    b.onkeydown=e=>{
      if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
      e.preventDefault();
      const to=e.key==='Home'?0:e.key==='End'?1:1-i;
      showTab(to);picks[to].focus();
    };
    return b;
  });
  function showTab(i){
    if(i===0&&copies){copies=null;review.checked=false;paint(true);}
    picks.forEach((b,j)=>{
      b.tabIndex=i===j?0:-1;b.setAttribute('aria-selected',String(i===j));panels[j].hidden=j!==i;
    });
  }
  const [edit,clean]=panels;
  function stepper(parent,key,label,fn){
    const row=el(parent,'div','','ps-stepper');
    const caption=el(row,'label',label);caption.htmlFor='ps-'+key;
    const prev=button(row,key+'-prev',T('Назад','Previous')+' ('+label+')',()=>fn(-1),'left',true);
    const field=el(row,'input');field.type='number';field.min=1;field.step=1;field.id='ps-'+key;
    const total=el(row,'span','','ps-total');
    const next=button(row,key+'-next',T('Вперёд','Next')+' ('+label+')',()=>fn(1),'right',true);
    field.onchange=()=>attempt(()=>{
      if(!field.checkValidity()||!Number.isInteger(field.valueAsNumber))throw Error('order');
      fn(0,field.valueAsNumber-1);
    });
    field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();field.blur();}};
    return (at,n)=>{
      field.max=n;field.value=at<0?'':at+1;field.placeholder='№';
      total.textContent=T('из ','of ')+number(n);prev.disabled=at<=0;next.disabled=at>=n-1;
    };
  }
  const stepLine=stepper(edit,'line',T('Штрих','Path'),(step,n)=>pick(n??g.index+step,0,true));
  const order=el(edit,'div','','ps-row ps-move');
  const earlier=button(order,'earlier',T('Раньше','Earlier'),()=>change(()=>g.reorder(g.index-1)),'up');
  const later=button(order,'later',T('Позже','Later'),()=>change(()=>g.reorder(g.index+1)),'down');
  const reverse=button(order,'reverse',T('Развернуть штрих','Reverse path'),()=>change(()=>g.reverse()),'flip',true);
  const move=el(edit,'div','','ps-order');
  const rank=input(move,T('На позицию','Move to'),1,{id:'ps-position',min:1,step:1,required:true});
  const reorder=action(move,'move',T('Перенести','Move'),()=>change(()=>g.reorder(rank.valueAsNumber-1)));
  rank.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();reorder.click();}};
  const delLine=button(edit,'delete',T('Удалить штрих','Delete path'),()=>change(()=>g.removePath()),'remove');
  delLine.classList.add('ps-remove');
  const pointBox=el(edit,'div','','ps-pointbox');
  const stepNode=stepper(pointBox,'node',T('Узел','Node'),(step,n)=>pick(g.index,n??g.node+step,true));
  const coords=el(pointBox,'div','','ast-grid');
  const fields=['X','Y'].map((a,i)=>{
    const field=input(coords,a+T(' на листе, мм',' on page, mm'),0,{id:'ps-'+a.toLowerCase(),type:'number',step:'any',required:true});
    field.onchange=()=>attempt(()=>{
      const val=field.valueAsNumber;
      const x=i===0?val-g.x:g.u(g.point),y=i===1?val-g.y:g.v(g.point);
      const normalize=(v,end)=>v>=-.00001&&v<=end+.00001?clamp(v,0,end):v;
      try{change(()=>g.replace(g.moved(normalize(x,g.w),normalize(y,g.h))));follow();}
      finally{position();}
    });
    field.onkeydown=e=>{
      if(e.key==='Enter'){e.preventDefault();field.blur();}
      if(e.key==='ArrowUp'||e.key==='ArrowDown'){
        e.preventDefault();const step=(e.shiftKey?1:.1)*(e.key==='ArrowUp'?1:-1);
        nudge(i===0?step:0,i===1?step:0);
      }
    };
    return field;
  });
  const pointOps=el(pointBox,'div','','ps-row');
  const insert=button(pointOps,'midpoint',T('Вставить узел посередине следующего отрезка','Insert midpoint on next segment'),
     ()=>change(()=>g.insert(g.node===-1?0:Math.min(g.node,g.line.length-2))),'add',true);
  const split=button(pointOps,'split',T('Разделить штрих в узле','Split path at node'),()=>change(()=>g.split()),'split',true);
  const merge=button(pointOps,'join',T('Соединить с началом следующего штриха в общей точке','Join to next path at a shared endpoint'),()=>change(()=>g.merge()),'join',true);
  const delNode=button(pointOps,'delete-node',T('Удалить узел','Delete node'),()=>change(()=>g.removeNode()),'remove');
  const nudgeHelp=el(pointBox,'p',T('Стрелки сдвигают узел на 0,1 мм, с Shift на 1 мм.','Arrow keys move a node by 0.1 mm, or 1 mm with Shift.'),'ps-tip');
  canvas.setAttribute('aria-describedby',hint.id+' '+(nudgeHelp.id='ps-key-tips'));
  el(clean,'h3',T('Упростить линии','Simplify lines'));
  const scope=select(clean,T('Область','Scope'),[['one',T('Выбранный штрих','Selected path')],['all',T('Весь рисунок','Entire drawing')]],'one');
  scope.id='ps-scope';
  const tolerance=input(clean,T('Допуск на листе, мм','Tolerance on paper, mm'),.05,{id:'ps-tolerance',min:.001,max:5,step:'any',required:true});
  el(clean,'p',T('Промежуточные точки удаляются в пределах допуска. Начало и конец штриха сохраняются.',
    'Removes intermediate points within tolerance. The endpoints stay in place.'),'ps-tip');
  button(clean,'simplify',T('Упростить','Simplify'),()=>{
    const removed=change(()=>g.simplify(tolerance.valueAsNumber,scope.value==='all'));
    message(removed?T('Убрано точек ','Removed points ')+number(removed):T('Линии уже в пределах допуска.','No points to remove at this tolerance.'));
  },'smooth');
  el(clean,'h3',T('Повторные контуры','Repeated contours'));
  el(clean,'p',T('Останется по одной копии каждой совпадающей линии во всём рисунке. Повторный проход пера тоже исчезнет.',
      'Keeps one copy of each identical path in the drawing, including paths drawn in reverse. This removes repeated ink passes.'),'ps-tip');
  const review=input(clean,T('Показать повторы','Highlight duplicates'),false,{type:'checkbox',id:'ps-preview-repeats'});
  review.onchange=()=>attempt(()=>{
    const groups=review.checked?g.duplicates():null;
    copies=groups?new Set([...groups.keys(),...groups.values()]):null;
    message(copies?(groups.size?T('Повторы отмечены оранжевым. Всего ','Duplicates highlighted in orange. Total ')+number(groups.size)
                              :T('Повторов нет.','No duplicates found.')):'');
    paint(true);
  });
  button(clean,'dedup',T('Убрать повторы','Remove duplicates'),()=>{
    const removed=change(()=>g.deduplicate());
    message(removed?T('Убрано штрихов ','Removed paths ')+number(removed):T('Повторов нет.','No duplicates found.'));
  },'duplicate');
  const cancel=action(footer,'cancel',T('Закрыть','Close'),()=>leave(()=>d.close()));
  const save=action(footer,'save',T('На лист','Apply to page'),()=>{if(g.commit(ed,page))d.close();});
  save.classList.add('ps-apply');
  for(const field of d.querySelectorAll('input,select')){
    field.name=field.id;field.autocomplete='off';
    if(field.type==='number')field.inputMode=field.step==='1'?'numeric':'decimal';
  }

  function leave(next){
    if(!g?.dirty){next();return;}
    const ask=modal('path-discard',T('Закрыть без сохранения?','Discard changes?'));
    if(!ask)return;
    el(ask.body,'p',T('Изменения штрихов останутся только на этом экране до переноса на лист.',
                       'Changes to these paths have not been applied to the page.'));
    const stay=action(ask.footer,'stay',T('Продолжить правку','Keep editing'),()=>ask.d.close());
    action(ask.footer,'discard',T('Сбросить правки','Discard changes'),()=>{ask.d.close();next();});
    ask.d.onkeydown=e=>e.stopPropagation();stay.focus();
  }
  d.querySelector('header button').onclick=()=>leave(()=>d.close());
  d.oncancel=e=>{e.preventDefault();leave(()=>d.close());};
  list.onchange=()=>{
    const index=Number(list.value);
    list.value=String(sketches.indexOf(g?.sketch));
    leave(()=>load(index));
  };
  function load(index){
    try{
      g=new Draft(sketches[index]);
    }catch(e){
      if(!g){main.hidden=true;tabs.hidden=true;edit.hidden=true;clean.hidden=true;save.disabled=true;}
      message(notice(e.message),true);return;
    }
    message();main.hidden=tabs.hidden=false;list.value=String(index);
    showTab(0);mode('pointer');fit(false);update();
    if(g.sketch.vector?.guide)message(T('Это подложка. Она не будет печататься.','This is a non-printing template.'));
    else if(g.before.points>120000)message(T('Большой чертёж. Упростите отдельные штрихи при необходимости.',
                                             'Large drawing. Simplify individual paths if needed.'));
    canvas.focus({preventScroll:true});
  }
  function position(point=g.point){
    fields.forEach((f,i)=>{
      f.disabled=!point;
      f.min=i?g.y:g.x;f.max=i?g.y+g.h:g.x+g.w;
      f.value=point?String(+(i?g.y+g.v(point):g.x+g.u(point)).toFixed(3)):'';
    });
  }
  function updateSelection(){
    stepLine(g.index,g.paths.length);stepNode(g.node,countNodes(g.line));
    rank.max=g.paths.length;rank.value=g.index+1;rank.disabled=reorder.disabled=g.paths.length===1;
    earlier.disabled=!g.index;later.disabled=g.index===g.paths.length-1;
    reverse.disabled=insert.disabled=g.line.length<2;
    split.disabled=g.node<=0||g.node>=g.line.length-1;
    merge.disabled=later.disabled||!same(g.line.at(-1),g.paths[g.index+1][0]);
    delLine.disabled=g.paths.length===1;delNode.disabled=!g.canRemoveNode;
    position();
  }
  function update(){
    copies=null;review.checked=false;
    updateSelection();
    undo.disabled=!g.past.length;redo.disabled=!g.future.length;
    save.disabled=!g.dirty;
    cancel.textContent=g.dirty?T('Отмена','Cancel'):T('Закрыть','Close');
    cancel.title=cancel.textContent;cancel.setAttribute('aria-label',cancel.textContent);
    const current=g.stats();
    for(const [key,field] of Object.entries(measures)){
      const a=number(g.before[key]),b=number(current[key]);
      field.textContent=a===b?b:a+' → '+b;
    }
    paint(true);
  }
  function change(fn){message();const v=fn();update();return v;}
  function history(redo){
    if(drag)return;
    if(g.undo(redo)){message();update();follow();}
  }
  function pick(i,n,scroll=false){
    message();
    const old=g.index;
    g.pick(i,n);updateSelection();paint(g.index!==old);
    if(scroll)follow();
  }
  function nudge(dx,dy){
    if(!g.point||drag)return;
    attempt(()=>{
      const x=clamp(g.u(g.point)+dx,0,g.w),y=clamp(g.v(g.point)+dy,0,g.h);
      change(()=>g.replace(g.moved(x,y)));follow();
    });
  }
  function mode(name){
    tool=name;
    for(const [k,b] of Object.entries(modes))b.setAttribute('aria-pressed',String(k===tool));
    area.dataset.tool=name;
    hint.textContent={
      pointer:T('Выберите штрих или потяните за узел. Колесо меняет масштаб.','Select a path or drag a node. Use the wheel to zoom.'),
      add:T('Нажмите на отрезок, чтобы добавить узел.','Click on a segment to insert a node.'),
      pan:T('Перетащите рисунок. Двойной щелчок вернёт его в рамку.','Drag to pan. Double-click to fit the drawing.')
    }[name];
  }
  function ratio(z){
    return Math.max(.001,Math.min((camera.w-52)/g.w,(camera.h-52)/g.h))*z;
  }
  function recalc(){
    camera.z=clamp(camera.z,.5,256);
    camera.k=ratio(camera.z);
    const bound=(v,extent,screen)=>clamp(v,Math.min(extent/2,screen*.12/camera.k),
                                                Math.max(extent/2,extent-screen*.12/camera.k));
    camera.cx=bound(camera.cx,g.w,camera.w);camera.cy=bound(camera.cy,g.h,camera.h);
    zoomLabel.textContent=number(camera.z*100,0)+'%';
    plus.disabled=camera.z>=256;minus.disabled=camera.z<=.5;
    paint(true);
  }
  function fit(single){
    if(!g)return;
    const c=camera;
    c.cx=g.w/2;c.cy=g.h/2;c.z=1;
    if(single){
      const b=g.measure(g.line);
      c.cx=(b.left+b.right)/2;c.cy=(b.top+b.bottom)/2;
      c.z=Math.min(c.w*.8/Math.max(.05,b.right-b.left),c.h*.8/Math.max(.05,b.bottom-b.top))/ratio(1);
    }
    recalc();
  }
  function zoom(factor,x=camera.w/2,y=camera.h/2){
    if(drag||!g)return;
    const c=camera;
    c.z=clamp(c.z*factor,.5,256);
    const diff=1/c.k-1/ratio(c.z);
    c.cx+=(x-c.w/2)*diff;c.cy+=(y-c.h/2)*diff;
    recalc();
  }
  const screenX=x=>(x-camera.cx)*camera.k+camera.w/2;
  const screenY=y=>(y-camera.cy)*camera.k+camera.h/2;
  const px=p=>screenX(g.u(p)),py=p=>screenY(g.v(p));
  function follow(){
    const node=g.point||g.line[0];
    if(px(node)<14||px(node)>camera.w-14||py(node)<14||py(node)>camera.h-14){
      camera.cx=g.u(node);camera.cy=g.v(node);recalc();
    }
  }
  function resize(){
    if(!g||canvas.clientWidth<10||canvas.clientHeight<10)return;
    const c=camera;
    c.w=canvas.clientWidth;c.h=canvas.clientHeight;
    c.ratio=Math.min(2,window.devicePixelRatio||1,3000/Math.max(c.w,c.h));
    base.width=canvas.width=Math.ceil(c.w*c.ratio);
    base.height=canvas.height=Math.ceil(c.h*c.ratio);
    recalc();
  }
  function paint(redraw=false){
    if(!g)return;
    baseDirty=baseDirty||redraw;
    if(!frame)frame=requestAnimationFrame(()=>{
      frame=0;if(!d.open)return;
      if(baseDirty){drawBase();baseDirty=false;}
      drawSelection();
    });
  }
  function trace(c,line){
    c.moveTo(px(line[0]),py(line[0]));
    for(let i=1;i<line.length;i++)c.lineTo(px(line[i]),py(line[i]));
  }
  function drawBase(){
    const {w,h,k,ratio:r}=camera,c=under;
    c.setTransform(r,0,0,r,0,0);
    c.fillStyle='#e7edf3';c.fillRect(0,0,w,h);
    const x=screenX(0),y=screenY(0),rw=g.w*k,rh=g.h*k;
    c.fillStyle='#fff';c.fillRect(x,y,rw,rh);
    c.lineWidth=1;c.strokeStyle='#bacbd9';c.strokeRect(x,y,rw,rh);
    const size=Math.pow(10,Math.floor(Math.log10(42/k)));
    const step=[1,2,5,10].find(f=>f*size*k>=26)*size;
    c.save();c.beginPath();c.rect(x,y,rw,rh);c.clip();c.strokeStyle='#e5ebf1';
    c.beginPath();
    for(let a=x+Math.ceil((0-x)/(step*k))*step*k;a<w;a+=step*k){c.moveTo(a,0);c.lineTo(a,h);}
    for(let b=y+Math.ceil((0-y)/(step*k))*step*k;b<h;b+=step*k){c.moveTo(0,b);c.lineTo(w,b);}
    c.stroke();c.restore();
    if(travel.checked){
      c.save();c.strokeStyle='#b05b37';c.lineWidth=1.1;c.setLineDash([4,4]);
      c.beginPath();let last=null;
      for(const path of g.paths){
        if(path.length<2)continue;
        if(last){c.moveTo(px(last),py(last));c.lineTo(px(path[0]),py(path[0]));}
        last=path.at(-1);
      }
      c.stroke();c.restore();
    }
    c.lineJoin=c.lineCap='round';c.lineWidth=1.45;c.strokeStyle='#304d68';
    c.beginPath();
    for(let i=0;i<g.paths.length;i++){
      if(i===g.index)continue;
      const path=g.paths[i],b=g.measure(path);
      if(screenX(b.left)>w||screenX(b.right)<0||screenY(b.top)>h||screenY(b.bottom)<0)continue;
      trace(c,path);
      if(i%1500===1499){c.stroke();c.beginPath();}
    }
    c.stroke();
    if(copies?.size){
      c.save();c.strokeStyle='#c14c0c';c.lineWidth=4;c.globalAlpha=.85;c.beginPath();
      for(const i of copies.keys())trace(c,g.paths[i]);
      c.stroke();c.restore();
    }
    c.font='12px system-ui';c.fillStyle='#3e556b';
    if(y>=20){
      c.fillText(number(g.w)+' × '+number(g.h)+mm,Math.max(8,x),y-8);
      const bar=step*k,tx=w-12-bar;
      if(tx>160){
        c.beginPath();c.moveTo(tx,7);c.lineTo(tx,12);c.lineTo(w-12,12);c.lineTo(w-12,7);
        c.stroke();c.textAlign='right';c.fillText(number(step,4)+mm,tx-6,15);c.textAlign='left';
      }
    }
  }
  function drawSelection(){
    const {w,h,ratio:r}=camera,c=ctx,line=drag?.preview||g.line;
    c.setTransform(1,0,0,1,0,0);c.drawImage(base,0,0);
    c.setTransform(r,0,0,r,0,0);
    const repeated=copies?.has(g.index);
    c.lineJoin=c.lineCap='round';c.strokeStyle=repeated?'#b64408':'#006fa8';c.lineWidth=2.7;
    c.beginPath();trace(c,line);c.stroke();
    let far=0,target=null,lastX=-100,lastY=-100;
    c.fillStyle='#fff';c.strokeStyle='#00669e';c.lineWidth=1.7;c.beginPath();
    for(let i=0;i<line.length;i++){
      const p=line[i],x=px(p),y=py(p);
      if(i){
        const dx=x-px(line[i-1]),dy=y-py(line[i-1]),dist=dx*dx+dy*dy;
        const mx=x-dx/2,my=y-dy/2;
        if(dist>far&&mx>8&&mx<w-8&&my>8&&my<h-8){far=dist;target=[mx,my,Math.atan2(dy,dx)];}
      }
      if(x< -8||y< -8||x>w+8||y>h+8||
          (Math.abs(lastX-x)<10&&Math.abs(lastY-y)<10&&i<line.length-1))continue;
      lastX=x;lastY=y;
      c.moveTo(x+3.6,y);c.arc(x,y,3.6,0,2*Math.PI);
    }
    c.fill();c.stroke();
    if(target&&far>0&&far<440&&g.measure(g.line).length*camera.k>24){
      // Densely sampled curves still need an orientation cue. Pick the
      // nonzero tangent nearest the middle of the visible line.
      for(let j=0;j<line.length-1;j++){
        const i=Math.floor(line.length/2)+(j%2?-(j+1)/2:j/2);
        if(i<1||i>=line.length)continue;
        const x=px(line[i]),y=py(line[i]),dx=x-px(line[i-1]),dy=y-py(line[i-1]);
        if((dx||dy)&&x>8&&x<w-8&&y>8&&y<h-8){target=[x,y,Math.atan2(dy,dx)];break;}
      }
    }
    if(target&&far>0&&(far>440||g.measure(g.line).length*camera.k>24)){
      c.save();c.translate(target[0],target[1]);c.rotate(target[2]);
      c.beginPath();c.moveTo(-4,-5);c.lineTo(3,0);c.lineTo(-4,5);
      c.strokeStyle='#fff';c.lineWidth=5;c.stroke();c.strokeStyle=repeated?'#a23c00':'#005f96';c.lineWidth=2.3;c.stroke();c.restore();
    }
    const p0=line[0];
    c.strokeStyle='#04634e';c.fillStyle='#ddf7e9';c.lineWidth=2;
    c.fillRect(px(p0)-4.5,py(p0)-4.5,9,9);c.strokeRect(px(p0)-4.5,py(p0)-4.5,9,9);
    const node=line[g.node];
    if(node){
      c.beginPath();c.arc(px(node),py(node),5.6,0,2*Math.PI);
      c.fillStyle='#fbc15b';c.strokeStyle='#653a0e';c.fill();c.stroke();
    }
  }

  function pointer(e){
    const r=canvas.getBoundingClientRect();
    return [e.clientX-r.left,e.clientY-r.top];
  }
  canvas.onwheel=e=>{
    e.preventDefault();zoom(e.deltaY<0?1.16:1/1.16,...pointer(e));
  };
  canvas.oncontextmenu=e=>e.preventDefault();
  canvas.onpointerdown=e=>{
    if(drag||!g||e.button>1)return;
    e.preventDefault();canvas.focus({preventScroll:true});message();
    const [x,y]=pointer(e),c=camera;
    if(tool==='pan'||space||e.button===1){
      drag={x,y,id:e.pointerId,cx:c.cx,cy:c.cy};area.classList.add('ps-panning');
    }else{
      const a=(x-c.w/2)/c.k+c.cx,b=(y-c.h/2)/c.k+c.cy;
      const hit=g.hit(a,b,(e.pointerType==='touch'?16:9)/c.k,tool!=='add');
      if(!hit){
        if(tool==='add')message(T('Укажите отрезок линии.','Choose a line segment.'));
        return;
      }
      pick(hit.index,hit.node);
      if(tool==='add'){
        attempt(()=>{
          if(change(()=>g.insert(hit.segment,hit.t)))mode('pointer');
          else message(T('Выберите место между узлами.','Choose a position between nodes.'));
        });
        return;
      }
      if(!g.point)return;
      drag={x,y,id:e.pointerId,px:g.u(g.point),py:g.v(g.point),preview:g.line.slice(),moved:false};
    }
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove=e=>{
    if(!drag||drag.id!==e.pointerId)return;
    const [x,y]=pointer(e),c=camera;
    const dx=(x-drag.x)/c.k,dy=(y-drag.y)/c.k;
    if(!drag.preview){
      c.cx=drag.cx-dx;c.cy=drag.cy-dy;recalc();return;
    }
    if(!drag.moved&&Math.hypot(x-drag.x,y-drag.y)<2)return;
    drag.moved=true;
    const p=g.raw(clamp(drag.px+dx,0,g.w),clamp(drag.py+dy,0,g.h));
    drag.preview[g.node]=p;
    if(g.node===0&&closed(g.line))drag.preview[drag.preview.length-1]=p;
    position(p);paint();
  };
  function finishDrag(apply){
    if(!drag)return;
    const old=drag;
    drag=null;
    area.classList.remove('ps-panning');
    if(canvas.hasPointerCapture(old.id))canvas.releasePointerCapture(old.id);
    if(apply&&old.moved&&g.distance(old.preview[g.node],g.point)>1e-8){
      attempt(()=>change(()=>g.replace(old.preview)));
    }else{position();paint();}
  }
  canvas.onpointerup=e=>{if(drag?.id===e.pointerId)finishDrag(true);};
  canvas.onlostpointercapture=canvas.onpointercancel=e=>{if(drag?.id===e.pointerId)finishDrag(false);};
  canvas.ondblclick=()=>{if(tool==='pan')fit(false);};
  canvas.onblur=()=>{space=false;area.classList.remove('ps-hand');};
  d.addEventListener('keydown',e=>{
    // Keep editor-level Delete, Backspace and undo away from the live document.
    e.stopPropagation();
    if(e.defaultPrevented||!g||e.isComposing)return;
    if(drag){
      e.preventDefault();
      if(e.key==='Escape')finishDrag(false);
      return;
    }
    const field=['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName);
    if(e.ctrlKey||e.metaKey){
      if(!field&&['KeyZ','KeyY'].includes(e.code)){
        e.preventDefault();history(e.code==='KeyY'||e.shiftKey);
      }
      return;
    }
    if(field||e.target!==canvas)return;
    if(e.code==='Space'){e.preventDefault();space=true;area.classList.add('ps-hand');return;}
    const keys=['ArrowLeft','ArrowUp','ArrowRight','ArrowDown'];
    if(keys.includes(e.key)){
      e.preventDefault();
      const direction=keys.indexOf(e.key),step=e.shiftKey?1:.1;
      const dx=[-1,0,1,0][direction],dy=[0,-1,0,1][direction];
      if(tool==='pan'||space){
        camera.cx+=dx*32/camera.k;camera.cy+=dy*32/camera.k;recalc();
      }else if(g.point)nudge(dx*step,dy*step);
      else pick(g.index+(dx||dy),-1,true);
      return;
    }
    if(e.key==='Delete'||e.key==='Backspace'){
      e.preventDefault();
      if(e.repeat)return;
      if(e.shiftKey||!g.point)delLine.click();
      else if(g.canRemoveNode)delNode.click();
      else message(T('Для этой линии нужны все узлы. Можно удалить сам штрих.','This path needs all its nodes. You can delete the whole path.'));
    }else if(e.key==='Insert'){e.preventDefault();insert.click();}
    else if(e.key==='+'||e.key==='='){e.preventDefault();zoom(1.25);}
    else if(e.key==='-'){e.preventDefault();zoom(.8);}
    else if(e.key==='0'){e.preventDefault();fit(false);}
  });
  d.addEventListener('keyup',e=>{
    e.stopPropagation();
    if(e.code==='Space'){space=false;area.classList.remove('ps-hand');}
  });
  const observer=new ResizeObserver(resize);observer.observe(canvas);
  d.addEventListener('close',()=>{observer.disconnect();cancelAnimationFrame(frame);},{once:true});
  load(Math.max(0,sketches.indexOf(chosen)));resize();
}

window.ArcticPaths={open,accepts};
register('paths',4,'Мастерская траекторий','Path workshop',
  'Узлы, порядок штрихов и повторы в чертежах и рисунках',
  'Edit nodes, reorder paths and remove duplicates from sketches and drawings',()=>open());
})();
