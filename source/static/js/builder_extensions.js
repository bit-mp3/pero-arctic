/* Bounded simplification in font units: no pen-path ordering or anchor transformations. */
(()=>{'use strict';const tolerance=.035;
function distance(p,a,b){const dx=b[0]-a[0],dy=b[1]-a[1],n=dx*dx+dy*dy,t=n?Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/n)):0;return Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy);}
function simplify(st,anchors=[]){if(st.length<4)return st;const fixed=new Set([0,st.length-1]);for(const axis of [0,1]){let lo=0,hi=0;for(let i=1;i<st.length;i++){if(st[i][axis]<st[lo][axis])lo=i;if(st[i][axis]>st[hi][axis])hi=i;}fixed.add(lo);fixed.add(hi);}for(const p of anchors){let nearest=0;for(let i=1;i<st.length;i++)if(Math.hypot(st[i][0]-p[0],st[i][1]-p[1])<Math.hypot(st[nearest][0]-p[0],st[nearest][1]-p[1]))nearest=i;fixed.add(nearest);}const keep=[...fixed].sort((a,b)=>a-b),stack=[];for(let i=1;i<keep.length;i++)stack.push([keep[i-1],keep[i]]);while(stack.length){const [a,z]=stack.pop();let max=tolerance,index=-1;for(let i=a+1;i<z;i++){const d=distance(st[i],st[a],st[z]);if(d>max){max=d;index=i;}}if(index>=0){fixed.add(index);stack.push([a,index],[index,z]);}}return [...fixed].sort((a,b)=>a-b).map(i=>st[i]);}
const anchors=g=>['in_point','out_point','join_in','join_out'].map(k=>Array.isArray(g[k])?g[k]:g[k]?.point).filter(Array.isArray);
function glyph(g){if(!g?.strokes)return g;const a=anchors(g);g.strokes=g.strokes.map(s=>simplify(s,a));if(Array.isArray(g.variants))g.variants.forEach(glyph);return g;}
function font(f){const result=JSON.parse(JSON.stringify(f));Object.values(result.glyphs||{}).forEach(glyph);return result;}
window.glyphOptimizer={tolerance,distance,simplify,glyph,font};
function init(){const b=window.fontBuilder||window.fontStudio;if(!b)return;
// Simplify only the newly committed stroke; one pointer gesture remains one undo action.
for(const event of ['pointerup','pointercancel'])b.canvas.addEventListener(event,()=>{if(b.isDrawing&&b.currentStroke?.length>3)b.currentStroke=simplify(b.currentStroke,anchors(b.getCurrentGlyph()));},true);
if(b.eraseAt){const erase=b.eraseAt.bind(b);b.eraseAt=function(...args){const r=erase(...args);glyph(b.getCurrentGlyph());return r;};}
const draw=document.querySelector('[data-mode="draw"]')||document.getElementById('html-draw');
function sync(){const eraser=document.getElementById('glyph-eraser')||document.getElementById('btn-glyph-eraser'),move=document.getElementById('glyph-move')||document.getElementById('html-move');const anchorActive=!!document.querySelector('[data-mode="join_in"].active,[data-mode="join_out"].active,#btn-anchor-in.active-in,#btn-anchor-out.active-out');if(draw){const active=eraser?.getAttribute('aria-pressed')!=='true'&&move?.getAttribute('aria-pressed')!=='true'&&!anchorActive;draw.setAttribute('aria-pressed',String(active));draw.classList.toggle('active',active);}}
document.addEventListener('click',e=>{if(window.fontBuilder&&e.target.closest('#join-clear,#join-clear-in,#join-clear-out,#join-auto'))draw?.click();queueMicrotask(sync);});document.getElementById('btn-glyph-eraser')?.addEventListener('click',sync);sync();
// Export/save a simplified COPY, leaving the unsaved editing/undo model untouched.
const nativeFetch=window.fetch;window.fetch=function(input,options){if(typeof input==='string'&&input==='/api/fonts/save'&&options?.body){try{options={...options,body:JSON.stringify(font(JSON.parse(options.body)))};}catch(_){} }return nativeFetch.call(this,input,options);};
for(const id of ['creator-download','btn-export-font-plotfont','btn-export-font-json','html-save','html-save-as']){const button=document.getElementById(id);if(button)button.addEventListener('click',()=>{b.syncInheritedVariants?.();const data=b.fontData,original=data.glyphs;data.glyphs=font(data).glyphs;queueMicrotask(()=>{if(b.fontData===data)data.glyphs=original;});},true);}
window.builderExtensionsReady=true;
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
