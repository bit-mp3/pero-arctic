/* Local digital paper. Reads the compiled trajectory, never opens a device. */
(()=>{
'use strict';
const clamp=(x,a,b)=>Math.max(a,Math.min(x,b));
function timing(lines,strokes) {
  if(!lines?.length)return null;
  let up=null,z,x=0,y=0,f=1200,t=0,current=null;
  const rows=[];
  for(const raw of lines){
    const command=raw.split(';',1)[0].trim();
    if(!/^G[14]\s/.test(command))continue;
    const w={};for(const m of command.matchAll(/([GXYZFP])(-?(?:\d+(?:\.\d*)?|\.\d+))/g))w[m[1]]=Number(m[2]);
    if(w.G===4){t+=w.P||0;continue;}
    if(w.F)f=w.F;
    const nx=w.X??x,ny=w.Y??y,nz=w.Z??z;
    if(up===null){if(nz===undefined)return null;up=z=nz;}
    const duration=Math.max(.00005,60*Math.hypot(nx-x,ny-y,nz-z)/Math.max(1,f));
    if(w.X===undefined&&w.Y===undefined){
      if(current){
        if(Math.abs(nz-up)>Math.abs(z-up)){
          current.arrive=t+duration;current.down=nz;
        }else if(!current.lift){
          current.lift=t;current.end=t+duration;current.raised=nz;
        }
      }
    }else if(!current||current.lift){
      current={at:t,travelEnd:t+duration,from:[x,y],before:z,up,down:z,points:[],index:rows.length};
      rows.push(current);
    }else{
      if(current.points.length===0)current.begin=t;
      current.points.push({at:t,end:t+duration,z:nz,prev:z});
    }
    t+=duration;x=nx;y=ny;z=nz;
  }
  if(rows.length<strokes.length)return null;
  rows.length=strokes.length;
  for(let i=0;i<rows.length;i++){
    const r=rows[i];
    if(!r.lift||!r.arrive||r.points.length!==strokes[i].length-1)return null;
    r.begin??=r.arrive;r.finish=r.points.at(-1)?.end??r.lift;
  }
  return rows;
}
function state(r,now,stroke){
  const progress=(a,b)=>clamp((now-a)/Math.max(.0001,b-a),0,1);
  const interp=(a,b,f)=>a+(b-a)*f;
  const line=(a,b,f)=>[interp(a[0],b[0],f),interp(a[1],b[1],f)];
  if(now<r.travelEnd)return {pt:line(r.from,stroke[0],progress(r.at,r.travelEnd)),z:r.before,phase:0,n:0};
  if(now<r.begin)return {pt:stroke[0],z:interp(r.before,r.down,progress(r.travelEnd,r.arrive)),phase:1,n:0};
  if(now>=r.finish)return {pt:stroke.at(-1),z:interp(r.points.at(-1)?.z??r.down,r.raised,progress(r.lift,r.end)),phase:3,n:stroke.length-1};
  let l=0,h=r.points.length-1;
  while(l<h){const mid=(l+h)>>1;if(r.points[mid].end<now)l=mid+1;else h=mid;}
  const seg=r.points[l],f=progress(seg.at,seg.end);
  return {pt:line(stroke[l],stroke[l+1],f),z:interp(seg.prev,seg.z,f),phase:2,n:l+f};
}
function paint(ctx,stroke,row,n,settings,scale){
  const lineWidth=Math.max(.24,1.05/scale);
  if(stroke.length===1&&n>=0){
    if(Math.abs(row.down-row.up)<settings.min)return;
    ctx.fillStyle='#135692';ctx.beginPath();ctx.arc(...stroke[0],lineWidth*.55,0,Math.PI*2);ctx.fill();return;
  }
  for(let j=1;j<=Math.min(stroke.length-1,Math.ceil(n));j++){
    const seg=row.points[j-1],len=Math.hypot(stroke[j][0]-stroke[j-1][0],stroke[j][1]-stroke[j-1][1])||.001;
    const first=stroke[j-1],next=stroke[j],slope=(next[1]-first[1])/len;
    let a=0,b=clamp(n-j+1,0,1);
    const prev=Math.abs(seg.prev-row.up),now=Math.abs(seg.z-row.up),min=settings.min;
    if(prev<min&&now<min)continue;
    if(prev<min)a=(min-prev)/(now-prev);
    if(now<min)b=Math.min(b,(prev-min)/(prev-now));
    if(a>=b)continue;
    const point=f=>[first[0]+f*(next[0]-first[0]),first[1]+f*(next[1]-first[1])];
    const weight=settings.ink?clamp(.87+.22*slope+Math.min(.2,now-min)*.8,.4,1.25):1;
    ctx.strokeStyle=settings.ink?'rgba(15,62,151,'+(.38+weight*.33)+')':'#0958a3';
    ctx.lineWidth=lineWidth*weight;
    const tapered=settings.ink&&(j===1||j===stroke.length-1)&&len>.4;
    const steps=tapered?5:1;
    for(let k=0;k<steps;k++){
      const left=a+(b-a)*k/steps,right=a+(b-a)*(k+1)/steps;
      if(tapered)ctx.lineWidth=lineWidth*weight*Math.min(j===1?.44+left*1.35:1,j===stroke.length-1?.44+(1-right)*1.35:1,1);
      ctx.beginPath();ctx.moveTo(...point(left));ctx.lineTo(...point(right));ctx.stroke();
    }
  }
}
function chooseCharacter(records, bounds, x, y, mode, count){
  let selected,distance=Infinity;
  for(const item of records){
    for(let k=item[2];k<item[3];k++){
      if(!bounds[k])continue;
      const [l,t,r,b]=bounds[k],d=Math.hypot(Math.max(l-x,0,x-r),Math.max(t-y,0,y-b));
      if(d<distance){distance=d;selected=item;}
    }
  }
  if(!selected||distance>6)return null;
  const matches=records.filter(r=>mode==='line'?r[4]===selected[4]:r[0]===selected[0]);
  const intervals=[];
  for(const [, ,a,b] of matches) {
    if(intervals.at(-1)?.[1]===a-1)intervals.at(-1)[1]=b-1;else intervals.push([a,b-1]);
  }
  if(mode==='from')intervals.splice(0,intervals.length,[intervals[0][0],count-1]);
  return {ch:selected[1],row:selected[4],intervals};
}
window.virtualPaper={timing,state,paint,chooseCharacter};
})();

