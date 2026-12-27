(()=>{
const clone=v=>JSON.parse(JSON.stringify(v));
function init(){const ed=window.editor;if(!ed)return;
const bar=document.createElement('div');bar.id='paragraph-toolbar';bar.setAttribute('role','toolbar');bar.setAttribute('aria-label','Редактор абзацев');bar.style='display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:8px 12px;border-bottom:1px solid var(--border-color,#cbd5e1);background:var(--bg-panel,#fff);flex-shrink:0';
const title=document.createElement('strong');title.textContent='Абзац';title.style='font-size:12px;margin-right:4px';bar.append(title);
const buttons={};let selection={start:ed.caretIndex||0,end:ed.caretIndex||0},markers=false;
function button(id,label,handler){const b=document.createElement('button');b.type='button';b.id=id;b.className='btn btn-sm btn-tool';b.textContent=label;b.addEventListener('mousedown',e=>e.preventDefault());b.onclick=handler;bar.append(b);return b;}
for(const [key,label] of [['left','Влево'],['center','По центру'],['right','Вправо'],['justify','Выровнять по ширине']]){
  buttons[key]=button('paragraph-align-'+key,label,()=>apply({align:key}));
}
buttons.justify.setAttribute('aria-keyshortcuts','Control+J Meta+J');
const indentLabel=document.createElement('label');indentLabel.style='display:flex;align-items:center;gap:4px;font-size:12px';indentLabel.append(document.createTextNode('Отступ первой строки '));const indent=document.createElement('input');indent.id='paragraph-first-indent';indent.type='number';indent.min='0';indent.max='60';indent.step='.5';indent.style='width:58px;padding:4px';indent.setAttribute('aria-label','Отступ первой строки в миллиметрах');indentLabel.append(indent,document.createTextNode(' мм'));bar.append(indentLabel);
const applyIndent=button('paragraph-indent-apply','✓',()=>{
  if (!indent.checkValidity() || !Number.isFinite(indent.valueAsNumber)) {indent.reportValidity();return;}
  apply({first_line_indent:indent.valueAsNumber});
});
indent.required=true;
applyIndent.title='Применить отступ первой строки';
applyIndent.setAttribute('aria-label',applyIndent.title);
indent.title='Отступ от левого поля. Введите 0, чтобы убрать отступ.';
indent.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();applyIndent.click();}});
const driftLabel=document.createElement('label');driftLabel.style='display:flex;align-items:center;gap:4px;font-size:12px';driftLabel.append(document.createTextNode('Плавное начало: '));const drift=document.createElement('input');drift.id='paragraph-start-drift';drift.type='number';drift.min='0';drift.max='6';drift.step='.1';drift.style='width:52px;padding:4px';drift.title='Плавный разброс начала строк и красной строки. 0 — выключить плавный разброс, 1–2 мм — лёгкое колебание.';drift.setAttribute('aria-label','Плавный разброс начала строк в миллиметрах');driftLabel.append(drift,document.createTextNode(' мм'));bar.append(driftLabel);
drift.onchange=()=>{const value=Number(drift.value);if(!drift.checkValidity()||!Number.isFinite(value))return;ed.history.push('Плавное начало строк');ed.realism.line_start_drift_mm=value;ed.triggerRecompile();};drift.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();drift.blur();}};
button('paragraph-tab','Tab →',()=>insertTab());const marks=button('paragraph-marks','¶ Пробелы',()=>{markers=!markers;marks.classList.toggle('active',markers);marks.setAttribute('aria-pressed',String(markers));ed.render();});
const hint=document.createElement('small');hint.id='paragraph-hint';hint.style='font-size:11px;color:var(--text-muted,#64748b);margin-left:4px';bar.append(hint);
document.getElementById('canvas-viewport').before(bar);
ed._paragraphStyleText=ed.text||'';
function reconcile(){const before=ed._paragraphStyleText||'',after=ed.text||'';if(before===after)return;const styles=ed.realism.paragraph_styles||[];let start=0,end=0;while(start<Math.min(before.length,after.length)&&before[start]===after[start])start++;while(end<before.length-start&&end<after.length-start&&before[before.length-1-end]===after[after.length-1-end])end++;
const from=before.slice(0,start).split('\n').length-1,oldTo=before.slice(0,before.length-end).split('\n').length-1,newTo=after.slice(0,after.length-end).split('\n').length-1;
if(window.writingModel && styles.some(s=>s?.inline_runs?.length||s?.page_break_before||s?.horizontal_rule)){
  ed.realism.paragraph_styles=window.writingModel.reconcile(before,after,styles);
  ed._paragraphStyleText=after;
  return;
}
const existing=before.split('\n').map((_,i)=>clone(styles[i]||{})),inherit=existing[from]||{};
existing.splice(from,oldTo-from+1,...Array.from({length:newTo-from+1},()=>clone(inherit)));ed.realism.paragraph_styles=existing;ed._paragraphStyleText=after;}
function remember(){const input=document.activeElement;if(input===ed.textInput||input===ed.directInput)selection={start:input.selectionStart,end:input.selectionEnd};else if(ed.selectionStart!==null&&ed.selectionEnd!==null)selection={start:Math.min(ed.selectionStart,ed.selectionEnd),end:Math.max(ed.selectionStart,ed.selectionEnd)};else if(!bar.contains(input))selection={start:ed.caretIndex||0,end:ed.caretIndex||0};sync();}
function indices(){const text=ed.text||'',start=Math.min(selection.start,text.length),end=Math.min(Math.max(start,selection.end-1),text.length);return [text.slice(0,start).split('\n').length-1,text.slice(0,end).split('\n').length-1];}
function sync(){if(document.activeElement!==drift)drift.value=ed.realism.line_start_drift_mm??1.5;const [from,to]=indices(),styles=ed.realism.paragraph_styles||[],style=styles[from]||{},align=style.align||'left';for(const [key,b]of Object.entries(buttons)){const active=key===align;b.classList.toggle('active',active);b.setAttribute('aria-pressed',String(active));}if(document.activeElement!==indent)indent.value=style.first_line_indent??ed.realism.paragraph_indent??15;hint.textContent=from===to?'Абзац '+(from+1):'Абзацы '+(from+1)+'–'+(to+1);}
function focusDocument(){const input=ed.directInput||ed.textInput;input.focus();input.setSelectionRange(selection.start,selection.end);ed.showCaret();ed.updateCaretPosition();}
ed.paragraphTools={
 range:()=>({...selection}),
 select(start,end){selection={start,end};sync();},
 reconcile
};
function apply(change){reconcile();const [from,to]=indices();ed.history.push('Оформление абзаца');if(change.first_line_indent!==undefined)ed.realism.paragraph_indent=change.first_line_indent;const styles=ed.realism.paragraph_styles||[];for(let i=from;i<=to;i++)styles[i]={...(styles[i]||{}),...change};ed.realism.paragraph_styles=styles;ed.triggerRecompile();sync();focusDocument();}
function insertTab(){const input=ed.directInput||ed.textInput;input.value=ed.text||'';input.setSelectionRange(selection.start,selection.end);input.setRangeText('\t',selection.start,selection.end,'end');selection={start:input.selectionStart,end:input.selectionEnd};input.dispatchEvent(new Event('input',{bubbles:true}));focusDocument();}
const hotkeys={l:'left',e:'center',r:'right',j:'justify'};
for(const input of [ed.textInput,ed.directInput]){
  input?.addEventListener('keydown',e=>{
    if(e.key==='Tab'&&!e.ctrlKey&&!e.altKey&&!e.metaKey){e.preventDefault();remember();insertTab();}
    const key=e.key.toLowerCase(),align=hotkeys[key]||hotkeys[e.code?.replace(/^Key/,'').toLowerCase()];
    if((e.ctrlKey||e.metaKey)&&!e.altKey&&!e.shiftKey&&align){
      e.preventDefault();remember();apply({align});
    }
  });
  for(const ev of ['input','keyup','click','select'])input?.addEventListener(ev,remember);
}
document.addEventListener('selectionchange',()=>{if([ed.textInput,ed.directInput].includes(document.activeElement))remember();});
const compile=ed.triggerRecompile.bind(ed);ed.triggerRecompile=function(...args){reconcile();sync();return compile(...args);};
const move=ed.setCaretFromClick.bind(ed);ed.setCaretFromClick=function(...args){const r=move(...args);selection={start:ed.caretIndex,end:ed.caretIndex};sync();return r;};
// Accurate caret stops use the same measured glyph widths as the print paths.
const caret=ed.updateCaretPosition.bind(ed);ed.updateCaretPosition=function(){caret();const idx=ed.caretIndex??0,lines=ed.getDisplayLines?ed.getDisplayLines():(ed.documentLines||[]);let match=null;for(const line of lines){const pos=line.caret_positions?.findLast?line.caret_positions.findLast(p=>p.index===idx):line.caret_positions?.filter(p=>p.index===idx).pop();if(pos)match={line,pos};}if(!match)return;const scale=ed.scale*ed.zoomFactor,ruler=ed.showRuler?ed.rulerSize:0,left=Math.round(ruler+match.pos.x*scale),top=Math.round(ruler+(match.line.y-(match.line.font_size||ed.fontSize))*scale);for(const el of [ed.sheetCursor,ed.directInput])if(el){el.style.left=left+'px';el.style.top=top+'px';}};
const hit=ed.getCharIndexFromCoords.bind(ed);ed.getCharIndexFromCoords=function(x,y){let best=null,score=Infinity;for(const line of ed.getDisplayLines?ed.getDisplayLines():(ed.documentLines||[])){if(!line.caret_positions?.length)continue;const dy=Math.abs(y-(line.y-(line.font_size||ed.fontSize)/2)),dx=Math.max(0,line.x_start-x,x-line.x_end),d=dy*dy+dx*dx;if(d<score){best=line;score=d;}}if(!best)return hit(x,y);let pos=best.caret_positions[0];for(const p of best.caret_positions)if(Math.abs(x-p.x)<Math.abs(x-pos.x))pos=p;return pos.index;};
const render=ed.render.bind(ed);ed.render=function(...args){const result=render(...args);if(!markers)return result;const ctx=ed.ctx,scale=ed.scale*ed.zoomFactor,ruler=ed.showRuler?ed.rulerSize:0;ctx.save();ctx.fillStyle='#7c91af';ctx.font=Math.max(9,ed.fontSize*scale*.55)+'px sans-serif';for(const line of ed.getDisplayLines?ed.getDisplayLines():(ed.documentLines||[])){const positions=line.caret_positions||[];for(let i=0;i<positions.length-1;i++){const p=positions[i],next=positions[i+1],ch=ed.text[p.index];if(next.index!==p.index+1||![' ','\t','\u00a0'].includes(ch))continue;ctx.fillText(ch==='\t'?'→':'·',ruler+(p.x+next.x)*.5*scale,ruler+(line.y-ed.fontSize*.25)*scale);}}ctx.restore();return result;};sync();}
if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();
})();
