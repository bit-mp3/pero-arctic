/* Physical notebook guide spacing, independent from text line spacing. */
(()=>{async function init(){
 await window.app.sessionReady;
 const ed=window.editor||window.app.editor,panel=document.getElementById('ribbon-panel-layout');if(!ed||!panel)return;
 const style=document.createElement('style');style.textContent=`
 #grid-guide-dialog [hidden]{display:none!important}
 #grid-guide-dialog .grid-guide-body{padding:18px;display:grid;gap:16px}#grid-guide-dialog label{display:flex;justify-content:space-between;align-items:center;gap:16px;font-size:13px}
 #grid-guide-dialog :is(input,select){padding:7px;border:1px solid var(--border-color);border-radius:4px;background:var(--bg-input,#fff);color:var(--text-main);width:130px;font:inherit}
 #grid-guide-dialog .grid-guide-note{font-size:12px;line-height:1.6;color:var(--text-secondary);margin:0}#grid-guide-result{font-size:13px;line-height:1.6;padding:10px;background:var(--bg-panel);border:1px solid var(--border-color)}
 #grid-guide-dialog .modal-content{width:440px;max-width:calc(100vw - 24px);max-height:calc(100vh - 32px);overflow:auto}
 #grid-guide-dialog :is(input,select,button){min-height:40px}#grid-guide-dialog select{width:190px}
 @media(max-width:480px){#grid-guide-dialog label{flex-direction:column;align-items:stretch;gap:6px}#grid-guide-dialog :is(input,select){width:100%;box-sizing:border-box}}

 #grid-guide-dialog .modal-content{box-sizing:border-box;background:var(--bg-panel,#fff);color:var(--text-main);border:1px solid var(--border-color);border-radius:10px;box-shadow:0 16px 48px #0003;overscroll-behavior:contain}
 #grid-guide-dialog .modal-header{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:20px 24px 12px}
 #grid-guide-dialog #guide-close{color:inherit;background:transparent;border:0;border-radius:50%;width:44px;min-width:44px;height:44px;font-size:18px}#grid-guide-dialog #guide-close:hover{background:var(--bg-hover,#0001)}
 #grid-guide-dialog h3{font-size:20px;font-weight:600;margin:0;line-height:1.3}
 #grid-guide-dialog .grid-guide-body{padding:8px 24px 20px;gap:20px}
 #grid-guide-dialog .modal-footer{display:flex;justify-content:flex-end;gap:10px;padding:0 24px 20px}
 #grid-guide-dialog .modal-footer button{padding:8px 18px;min-height:44px}
 #grid-guide-dialog :is(input,select){min-height:44px;box-sizing:border-box;font-size:14px}
 #grid-guide-dialog :focus-visible{outline:2px solid var(--accent-blue);outline-offset:3px}
 #grid-guide-result{border-radius:8px;font-variant-numeric:tabular-nums}
 html[data-interface="material"] #grid-guide-dialog .modal-content{background:var(--md-sys-color-surface-container-high);color:var(--md-sys-color-on-surface);border:0;border-radius:28px}
 html[data-interface="material"] #grid-guide-dialog :is(input,select){background:var(--md-sys-color-surface-container-lowest);color:var(--md-sys-color-on-surface);border-color:var(--md-sys-color-outline);border-radius:12px}
 html[data-interface="material"] #grid-guide-result{background:var(--md-sys-color-secondary-container);color:var(--md-sys-color-on-secondary-container);border:0;border-radius:16px;padding:14px}
 html[data-interface="material"] #grid-guide-dialog .grid-guide-note{color:var(--md-sys-color-on-surface-variant)}
 `;document.head.append(style);
 const section=document.createElement('section');section.className='command-section grid-guide-section';section.setAttribute('aria-label','Клетка и линейка');
 section.innerHTML='<div class="command-heading">Направляющие</div><div class="grid-guide-controls"><button id="guide-open-count" class="btn btn-sm btn-tool" type="button">Клетка и линейка…</button></div>';
 panel.querySelector('[data-section=spacing]')?.before(section);
 const modal=document.createElement('div');modal.id='grid-guide-dialog';modal.className='modal-backdrop hidden';modal.setAttribute('role','dialog');modal.setAttribute('aria-modal','true');modal.setAttribute('aria-labelledby','grid-guide-title');
 modal.innerHTML='<div class="modal-content"><div class="modal-header"><h3 id="grid-guide-title">Клетка и линейка</h3><button id="guide-close" type="button" class="btn-icon" aria-label="Закрыть">✕</button></div><div class="grid-guide-body"><label>Фон листа<select id="guide-type"><option value="squared">Клетка</option><option value="lined">Линейка</option><option value="none">Чистый</option></select></label><label>Сторона клетки, мм<input id="guide-dialog-cell" name="cellMm" required autocomplete="off" inputmode="decimal" type="number" min="1" max="50" step="0.5"></label><label id="guide-stride-row">Писать<select id="guide-row-stride" name="rowStride"><option value="1">В каждой строке</option><option value="2">Через строку</option></select></label><label>Расчёт линий<select id="guide-line-mode"><option value="step">По шагу, мм</option><option value="count">По количеству</option></select></label><label id="guide-step-row">Шаг линий, мм<input id="guide-dialog-step" type="number" min="1" max="50" step="0.5"></label><label id="guide-count-row">Количество линий<input id="guide-line-count" type="number" min="2" max="400" step="1"></label><div id="grid-guide-result" role="status"></div><p class="grid-guide-note">Линии размещаются между верхним и нижним полями. Это направляющие фона; интервал рукописного текста настраивается отдельно.</p></div><div class="modal-footer"><button id="guide-cancel" type="button" class="btn btn-secondary">Отмена</button><button id="guide-apply" type="button" class="btn btn-primary">Применить</button></div></div>';
 document.body.append(modal);const $=id=>document.getElementById(id),clamp=(v,a,b)=>Math.min(b,Math.max(a,Number(v))),usable=()=>Math.max(1,ed.pageHeight-ed.marginTop-ed.marginBottom);

 const copybook=window.ArcticCopybook?.attach(modal,ed);
 function preview(){
  const square=$('guide-type').value==='squared',lined=['lined','copybook'].includes($('guide-type').value),countMode=$('guide-line-mode').value==='count';
  $('guide-dialog-cell').closest('label').hidden=!square;$('guide-stride-row').hidden=!square;
  $('guide-line-mode').closest('label').hidden=!lined;$('guide-step-row').hidden=!lined||countMode;$('guide-count-row').hidden=!lined||!countMode;
  $('grid-guide-title').textContent=square?'Письмо в клетку':'Клетка и линейка';
  if(square){const cell=Number($('guide-dialog-cell').value),stride=Number($('guide-row-stride').value);$('grid-guide-result').textContent=Number.isFinite(cell)&&cell>=1&&cell<=50?`Клетка ${cell} × ${cell} мм. Шаг строк: ${cell*stride} мм. ${stride===2?'Одна строка остаётся пустой.':'Пишем в каждой строке.'}`:'Укажите сторону клетки от 1 до 50 мм.';}
  else {const n=clamp($('guide-line-count').value||30,2,400),step=countMode?usable()/(n-1):clamp($('guide-dialog-step').value||8,1,50),lines=countMode?n:Math.floor((usable()+.000001)/step)+1;$('grid-guide-result').textContent=lined?`Рабочая высота: ${usable().toFixed(1)} мм. Линий: ${Math.round(lines)}. Шаг: ${step.toFixed(2)} мм.`:'Лист без фоновой разметки.';}
  const note=modal.querySelector('.grid-guide-body > .grid-guide-note');
  note.setAttribute('translate','no');
  const en=document.documentElement.lang==='en';
  note.textContent=square ? (en?
    'Cell size and writing pitch apply to the page and print. A standard cell is 5 mm. Tall formulas may span multiple rows.':
    'Размер клетки и шаг письма применятся к листу и печати. Обычная клетка 5 мм. Высокие формулы могут занимать несколько строк.') : (en?
    'Use Follow lines on the Layout tab to write on every line or every other line. Turn it off to set your own spacing.':
    'В «Разметке» включите «По линиям» и выберите каждую строку или через одну. Для своего интервала снимите отметку.');
  copybook?.preview();
 }
 let returnFocus=null;function close(){modal.classList.add('hidden');returnFocus?.focus();}
 function open(type=ed.gridType){returnFocus=document.activeElement;const gs=ed.gridSettings;$('guide-type').value=copybook && type==='lined'&&gs.copybook?'copybook':type;copybook?.open(gs);$('guide-dialog-cell').value=gs.cellMm;$('guide-row-stride').value=gs.rowStride===2?'2':'1';$('guide-dialog-step').value=gs.ruleMm;$('guide-line-mode').value=gs.lineMode;$('guide-line-count').value=gs.lineCount;preview();modal.classList.remove('hidden');(type==='squared'?$('guide-dialog-cell'):$('guide-type')).focus();}
 $('guide-open-count').onclick=()=>open();
 if(copybook&&!window.PERO_EMBEDDED_WRITER&&!window.PERO_TEXT_DRAFT){
  window.arcticTools?.register('copybook',0,'Прописи в две линии','Double ruling',
   'Разметка листа, высота строчных букв и косые направляющие','Copybook lines, lowercase height and slant guides',
   ()=>{
    document.querySelector('#main-nav [data-tab="editor"]')?.click();
    requestAnimationFrame(()=>open('copybook'));
   });
 }
 document.addEventListener('click',e=>{if(e.target.closest('[data-grid="squared"]')){e.preventDefault();e.stopImmediatePropagation();open('squared');}},true);
 document.addEventListener('change',e=>{if(e.target.id==='page-grid-type'&&e.target.value==='squared'){e.stopImmediatePropagation();e.target.value=ed.gridType;open('squared');}},true);
 for(const id of ['guide-close','guide-cancel'])$(id).onclick=close;
 modal.addEventListener('click',e=>{if(e.target===modal)close();});
 modal.addEventListener('keydown',e=>{if(e.key==='Escape'){e.stopPropagation();close();}if(e.key==='Tab'){const controls=[...modal.querySelectorAll('button,input,select')].filter(x=>x.getClientRects().length&&!x.disabled),first=controls[0],last=controls.at(-1);if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}}});
 modal.addEventListener('input',preview);modal.addEventListener('change',preview);
 $('guide-apply').onclick=()=>{
  const dual=$('guide-type').value==='copybook',type=dual?'lined':$('guide-type').value,square=type==='squared',mode=$('guide-line-mode').value,ids=square?['guide-dialog-cell']:type==='lined'?[mode==='count'?'guide-line-count':'guide-dialog-step']:[];
  if(dual)ids.push('guide-copybook-height');
  if(ids.some(id=>!$(id).reportValidity())||$('guide-apply').disabled)return;
  ed.history?.push('Клетка и линейка');
  const gs=ed.gridSettings;
  if(square){if(!gs.writeOnLines){gs.manualSpacing=ed.lineSpacing;gs.manualCompact=!!ed.realism.compact_lines;}Object.assign(gs,{cellMm:clamp($('guide-dialog-cell').value,1,50),rowStride:Number($('guide-row-stride').value)===2?2:1,writeOnLines:true});ed.realism.compact_lines=false;}
  else if(type==='lined')Object.assign(gs,{ruleMm:clamp($('guide-dialog-step').value||8,1,50),lineMode:mode,lineCount:Math.round(clamp($('guide-line-count').value||30,2,400))});
  if(dual){
   if(!gs.writeOnLines){gs.manualSpacing=ed.lineSpacing;gs.manualCompact=!!ed.realism.compact_lines;}
   copybook.apply(gs);
   gs.writeOnLines=true;
   ed.realism.compact_lines=false;
  }else if(type==='lined')gs.copybook=false;
  ed.setGridType(type);ed.render();ed.triggerRecompile();window.app.flushAutosave?.();close();
 };
 window.gridSettingsReady=true;
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
