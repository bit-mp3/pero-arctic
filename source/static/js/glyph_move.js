(()=>{function init(){const b=window.fontBuilder;if(!b)return;const canvas=b.canvas,host=canvas.parentElement;
const button=document.createElement('button');button.id='glyph-move';button.type='button';button.className='btn';button.textContent='↔ Двигать';button.title='Перетащить букву вместе с точками связок';button.setAttribute('aria-pressed','false');host.querySelector('.creator-left').append(button);
let enabled=false,drag=null;
const snap=document.createElement('button');snap.id='glyph-snap-baseline';snap.type='button';snap.className='btn';snap.textContent='↓ На базовую линию';snap.title='Совместить нижнюю точку штрихов с зелёной линией, включая хвосты';host.querySelector('.creator-right').append(snap);
snap.onclick=()=>{
 if(drag||b.isDrawing)return;
 const g=b.getCurrentGlyph();let minY=Infinity;
 for(const stroke of g.strokes||[])for(const p of stroke)minY=Math.min(minY,p[1]);
 if(!Number.isFinite(minY)||Math.abs(minY)<1e-9)return;
 b.saveUndo();b.beginGlyphEdit();
 const shift=p=>[p[0],p[1]-minY];
 g.strokes=g.strokes.map(st=>st.map(shift));
 for(const k of ['in_point','out_point'])if(Array.isArray(g[k]))g[k]=shift(g[k]);
 for(const k of ['join_in','join_out'])if(g[k]){if(Array.isArray(g[k]))g[k]=shift(g[k]);else{g[k].point=shift(g[k].point);if(g[k].handle)g[k].handle=shift(g[k].handle);}}
 b.isDirty=true;b.renderGlyphBoard();b.renderGlyphGrid();b.renderTestPreview();
 b.setStatus('Нижняя точка буквы совмещена с базовой линией. «Назад» отменяет действие.');
};
function mode(value){enabled=value;button.setAttribute('aria-pressed',String(value));canvas.style.cursor=value?'grab':'';}
button.onclick=()=>{const next=!enabled;document.querySelector('[data-mode="draw"]').click();mode(next);};
document.addEventListener('click',e=>{if(e.target.closest('[data-mode],#glyph-eraser,#join-auto,#join-clear,#btn-glyph-clear'))mode(false);});
const point=e=>{const r=canvas.getBoundingClientRect();return [(e.clientX-r.left)*canvas.width/r.width/b.gridScale,-(e.clientY-r.top)*canvas.height/r.height/b.gridScale];};
host.addEventListener('pointerdown',e=>{if(!enabled||e.target!==canvas)return;e.preventDefault();e.stopImmediatePropagation();const glyph=b.getCurrentGlyph();if(!glyph.strokes?.length)return;drag={id:e.pointerId,key:b.getCurrentGlyphKey(),point:point(e),glyph:JSON.parse(JSON.stringify(glyph)),saved:false};canvas.setPointerCapture(e.pointerId);canvas.style.cursor='grabbing';},true);
host.addEventListener('pointermove',e=>{if(!drag||e.pointerId!==drag.id)return;e.preventDefault();e.stopImmediatePropagation();if(b.getCurrentGlyphKey()!==drag.key){drag=null;return;}const p=point(e),dx=p[0]-drag.point[0],dy=p[1]-drag.point[1];if(!drag.saved && Math.hypot(dx,dy)<.05)return;if(!drag.saved){b.saveUndo();drag.saved=true;}const g=JSON.parse(JSON.stringify(drag.glyph)),move=p=>[p[0]+dx,p[1]+dy];g.strokes=g.strokes.map(s=>s.map(move));for(const k of ['in_point','out_point'])if(Array.isArray(g[k]))g[k]=move(g[k]);for(const k of ['join_in','join_out'])if(g[k]){if(Array.isArray(g[k]))g[k]=move(g[k]);else{g[k].point=move(g[k].point);if(g[k].handle)g[k].handle=move(g[k].handle);}}b.fontData.glyphs[drag.key]=g;b.beginGlyphEdit();b.isDirty=true;b.renderGlyphBoard();b.renderTestPreview();},true);
for(const event of ['pointerup','pointercancel'])host.addEventListener(event,e=>{if(!drag||e.pointerId!==drag.id)return;e.preventDefault();e.stopImmediatePropagation();drag=null;if(canvas.hasPointerCapture(e.pointerId))canvas.releasePointerCapture(e.pointerId);canvas.style.cursor=enabled?'grab':'';b.renderGlyphGrid();},true);
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
