/* Bind text baselines to the physical guide grid; one ordinary row per guide. */
(()=>{async function init(){await window.app.sessionReady;while(!window.gridSettingsReady)await new Promise(r=>setTimeout(r,20));
const ed=window.editor||window.app.editor,panel=document.getElementById('ribbon-panel-layout');if(!ed||!panel)return;
const section=document.createElement('section');section.id='write-on-lines-section';section.className='command-section';section.innerHTML='<div class="command-heading">Письмо по разметке</div><label><input id="write-on-lines" type="checkbox">Писать по линиям</label><div id="write-on-lines-hint" role="status"></div>';
const spacing=panel.querySelector('[data-section="spacing"]'),gridSection=panel.querySelector('.grid-guide-section');
if(gridSection)panel.insertBefore(gridSection,spacing);
panel.insertBefore(section,spacing);
const toggle=document.getElementById('write-on-lines'),hint=document.getElementById('write-on-lines-hint');
const originLabel=document.createElement('label');originLabel.style='display:flex;align-items:center;gap:7px;min-height:23px;font-size:11px;white-space:nowrap;cursor:pointer';originLabel.innerHTML='<input type="checkbox" id="zero-on-baseline">Ноль Y — зелёная база букв';originLabel.title='Поставьте ручку на первую строку тетради и обнулите Y. Основная часть букв рисуется выше неё, хвосты — ниже. Нужен свободный ход ручки выше этой точки. Поворот 0° или 180°.';toggle.parentElement.after(originLabel);toggle.parentElement.style.minHeight='23px';
const originToggle=document.getElementById('zero-on-baseline');
const allZero=document.getElementById('btn-set-zero-all');if(allZero){const yZero=document.createElement('button');yZero.id='btn-set-zero-y';yZero.type='button';yZero.className='btn btn-secondary';yZero.textContent='Обнулить только Y';yZero.title='Запомнить текущую высоту первой строки как Y0. Координаты X и Z не меняются; ручка не перемещается.';allZero.after(yZero);yZero.onclick=async()=>{yZero.disabled=true;try{const status=await fetch('/api/status').then(r=>r.json());if(!status.connected)throw Error('Сначала подключите плоттер');const r=await fetch('/api/zero',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({axes:'Y',link:window.visualizer?.link??null})}),v=await r.json();if(!r.ok||!v.success)throw Error(v.error||'Не удалось установить Y0');yZero.textContent='Y0 установлен';setTimeout(()=>yZero.textContent='Обнулить только Y',1800);}catch(e){alert(e.message);}finally{yZero.disabled=false;}};}
const enabled=()=>!!ed.gridSettings?.writeOnLines&&ed.gridType!=='none';
ed.paperPitchMm=()=>{
 const g=ed.gridSettings;
 return ed.gridType==='squared'?g.cellMm:g.lineMode==='count'?
   Math.max(1,ed.pageHeight-ed.marginTop-ed.marginBottom)/(g.lineCount-1):g.ruleMm;
};
function step(){
 const g=ed.gridSettings;
 const stride=ed.gridType==='squared'?g.rowStride:g.copybook?1:g.lineStride;
 return ed.paperPitchMm()*(stride===2?2:1);
}
ed.rulingStepMm=step;
ed.setPaperBinding=on=>{
 const g=ed.gridSettings;
 if(!!g.writeOnLines===on)return;
 if(on){
  g.manualSpacing=ed.lineSpacing;
  g.manualCompact=!!ed.realism.compact_lines;
  ed.realism.compact_lines=false;
 }else{
  ed.lineSpacing=g.manualSpacing||10;
  ed.realism.compact_lines=!!g.manualCompact;
 }
 g.writeOnLines=on;
};
const build=ed.buildCompilePayload.bind(ed);
ed.buildCompilePayload=function(...args){
 const payload=build(...args);
 payload.page.zero_on_baseline=!!ed.gridSettings?.zeroOnBaseline;
 if(enabled()){
  const pitch=ed.paperPitchMm(),stride=step();
  payload.page.squared=ed.gridType==='squared';
  payload.text.line_spacing=stride;
  payload.realism={...payload.realism,compact_lines:false,_guide_pitch:pitch,_guide_step:stride,
    _guide_origin:payload.page.squared?pitch:ed.marginTop};
 }
 return payload;
};
let lastGeometry=null;
function sync(){
 const on=enabled(),g=ed.gridSettings;
 // A 7 mm pitch with alternate rows and a 14 mm pitch have the same
 // writing step but can put the first rule on different physical lines.
 const geometry=(on?[ed.gridType,ed.paperPitchMm(),step(),ed.marginTop,g.firstRule||0].join(':'):'off')+':'+!!g?.zeroOnBaseline;
 if(lastGeometry!==null&&lastGeometry!==geometry)queueMicrotask(()=>ed.triggerRecompile());
 lastGeometry=geometry;
 toggle.checked=!!g?.writeOnLines;
 originToggle.checked=!!g?.zeroOnBaseline;
 hint.textContent=on?`Шаг строк ${step().toFixed(2)} мм`:g?.writeOnLines?'Выберите клетку или линейку':'Независимый интервал текста';
 if(originToggle.checked)hint.textContent=on?"Шаг "+step().toFixed(2)+" мм · Y0: строка":'Y0: первая строка';
ed.syncHandwritingControls?.();
if(on)ed.lineSpacing=step();
for(const id of ['toolbar-line-spacing','line-spacing','compact-lines-gap','compact-lines-button']){const e=document.getElementById(id);if(e){e.disabled=on;if(on){e.dataset.rulingHint='1';e.title=document.documentElement.lang==='en'?'Turn off “Follow lines” to edit the line spacing.':'Снимите отметку «По линиям», чтобы задать свой интервал.';}else if(e.dataset.rulingHint){delete e.dataset.rulingHint;e.removeAttribute('title');}}}
const input=document.getElementById('toolbar-line-spacing');if(on&&input)input.value=step().toFixed(2);
}
toggle.onchange=async()=>{
 ed.history?.push('Письмо по линиям');
 ed.setPaperBinding(toggle.checked);
 if(toggle.checked&&ed.gridType==='none')ed.setGridType('lined');
 sync();ed.render();ed.triggerRecompile();await window.app.flushAutosave?.();
};
const setGrid=ed.setGridType.bind(ed);
ed.setGridType=function(type){
 if(type==='none'&&enabled())ed.setPaperBinding(false);
 return setGrid(type);
};
originToggle.onchange=async()=>{ed.history?.push('Ноль Y по базе букв');ed.gridSettings.zeroOnBaseline=originToggle.checked;if(originToggle.checked&&!ed.gridSettings.writeOnLines){ed.gridSettings.manualSpacing=ed.lineSpacing;ed.gridSettings.manualCompact=!!ed.realism.compact_lines;ed.realism.compact_lines=false;ed.gridSettings.writeOnLines=true;if(ed.gridType==='none')ed.setGridType('lined');}sync();ed.triggerRecompile();await window.app.flushAutosave?.();};
const render=ed.render.bind(ed);
ed.render=function(...args){
 sync();
 const result=render(...args);
 ed.syncPaperRibbon?.();
 if(ed.gridSettings?.zeroOnBaseline&&!ed.regularTextMode&&!window.motionStudio?.gridZero(ed)&&!ed.gridSettings?.zeroAtFirstStroke){
  const top=ed.problemLayout?.enabled?Number(ed.problemLayout.top_margin??Math.min(ed.marginTop,5)):ed.marginTop;
  let y=top+ed.fontSize;
  if(enabled()){
   const pitch=ed.paperPitchMm(),first=ed.gridType==='squared'?pitch:(ed.marginTop||pitch);
   y=first+Math.ceil((Math.max(top,first)-first)/pitch-1e-8)*pitch;
   if(!ed.activePageIdx)y=window.arcticOrigin?.rule(ed.gridSettings.firstRule)??y;
  }
  if(ed.gridSettings?.zeroAtFirstLineX&&ed.referenceAnchor)y=ed.referenceAnchor.y;
  const c=ed.ctx,s=ed.scale*ed.zoomFactor,r=ed.showRuler?ed.rulerSize:0;
  c.save();c.strokeStyle='#32914b';c.lineWidth=1;c.setLineDash([5,4]);c.beginPath();
  c.moveTo(r,r+y*s);c.lineTo(r+ed.pageWidth*s,r+y*s);c.stroke();c.setLineDash([]);
  c.fillStyle='#276e39';c.font='11px sans-serif';if(r)c.fillText('Y0',2,r+y*s-4);c.restore();
 }
 return result;
};
sync();if(enabled())ed.triggerRecompile();window.writeOnLinesReady=true;
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();

