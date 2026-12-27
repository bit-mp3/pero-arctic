/* Two views of one document. The host is the only owner of printing and saves. */
(()=>{
const fields=['documentId','pagePreset','printRotation','pageWidth','pageHeight','showRedMargins','marginLeft','marginTop','marginRight','marginBottom','gridType','gridSettings','text','fontId','fontSize','lineSpacing','humanize','realism','problemLayout','images','formulas','graphs','sketches','tables','code_blocks'];
function copy(value) {
  if (!value || typeof value !== 'object') return value;
  if (Array.isArray(value)) return value.map(copy);
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, copy(item)]));
}

function same(a, b) {
  if (a === b) return true;
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object') return false;
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every(key => Object.hasOwn(b, key) && same(a[key], b[key]));
}

function snapshot(ed) {
  const state = ed.exportProjectState();
  return Object.fromEntries(fields.map(key => [key, state[key]]));
}

function diff(previous, next) {
  return Object.fromEntries(fields.filter(key => !same(previous[key], next[key])).map(key => [key, next[key]]));
}

function watch(ed, notify) {
  const trigger = ed.triggerRecompile.bind(ed);
  let pending = false;
  ed.triggerRecompile = function(...args) {
    const result = trigger(...args);
    if (!pending) {
      pending = true;
      queueMicrotask(() => { pending = false; notify(); });
    }
    return result;
  };
}
function fitWidth(ed,viewport){if(!viewport.clientWidth||ed._splitAutoFit===false)return;ed.zoomFactor=Math.max(.15,Math.min(2,(viewport.clientWidth-48-(ed.showRuler?ed.rulerSize:0))/(ed.pageWidth*ed.scale)));ed._userHasManuallyZoomed=true;ed.resizeCanvas();const b=document.getElementById('btn-zoom-fit');if(b)b.textContent='⊡ '+Math.round(ed.zoomFactor*100)+'%';}
function paneZoom(ed,viewport,target,id,label){
 const group=document.createElement('div');group.className='pane-zoom';group.setAttribute('role','group');group.setAttribute('aria-label',label);
 const minus=document.createElement('button'),plus=document.createElement('button'),input=document.createElement('input'),fit=document.createElement('button');
 minus.type=plus.type=fit.type='button';minus.textContent='−';plus.textContent='+';fit.textContent='Вписать';minus.setAttribute('aria-label','Уменьшить '+label);plus.setAttribute('aria-label','Увеличить '+label);fit.title='Подогнать лист по ширине';input.type='number';input.min=15;input.max=500;input.step=1;input.id=id;input.setAttribute('aria-label',label+' в процентах');const unit=document.createElement('span');unit.textContent='%';const value=document.createElement('label');value.className='pane-zoom-value';value.append(input,unit);group.append(minus,value,plus,fit);target.append(group);
 const sync=()=>{if(document.activeElement!==input)input.value=Math.round(ed.zoomFactor*100);};const resize=ed.resizeCanvas.bind(ed);ed.resizeCanvas=function(...a){const result=resize(...a);sync();return result;};
 const set=value=>{if(!Number.isFinite(value))return;const old=ed.zoomFactor;ed._splitAutoFit=false;ed._userHasManuallyZoomed=true;ed.zoomFactor=Math.max(.15,Math.min(5,value));ed.resizeCanvas();viewport.scrollTop=viewport.scrollTop/old*ed.zoomFactor;const b=document.getElementById('btn-zoom-fit');if(b)b.textContent=Math.round(ed.zoomFactor*100)+'%';sync();};
 minus.onclick=()=>set(ed.zoomFactor-.15);plus.onclick=()=>set(ed.zoomFactor+.15);input.onchange=()=>{if(input.value!==''&&Number.isFinite(Number(input.value)))set(Number(input.value)/100);input.value=Math.round(ed.zoomFactor*100);};input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();input.blur();}};fit.onclick=()=>{ed._splitAutoFit=true;fitWidth(ed,viewport);sync();};
 document.addEventListener('click',e=>{if(e.target.closest('#btn-zoom-in,#btn-zoom-out,#btn-zoom-fit,#view-btn-zoom-in,#view-btn-zoom-out,#view-btn-zoom-fit'))ed._splitAutoFit=false;},true);
 viewport.addEventListener('wheel',e=>{if(e.ctrlKey)ed._splitAutoFit=false;},{capture:true,passive:true});sync();
}
function apply(ed,delta,caret){const keys=Object.keys(delta),selection=ed.directInput?.selectionStart;
 if(keys.every(k=>['text','realism','humanize'].includes(k))){
  if(delta.realism)ed.realism=copy(delta.realism);if(delta.humanize)ed.humanize=copy(delta.humanize);
  if(Object.hasOwn(delta,'text')){ed.text=delta.text;ed._paragraphStyleText=delta.text;for(const input of [ed.textInput,ed.directInput])if(input)input.value=delta.text;}
  if(delta.realism)window.InkIdentity?.restore(ed,delta.realism.ink_ids);
  if(ed.regularTextMode&&Object.hasOwn(delta,'text')){ed._typingDraftText=delta.text;ed.render();}
  ed.updateTextStats();ed.triggerRecompile();
 }else ed.importProjectState({...ed.exportProjectState(),...copy(delta)},false);
 if(Number.isFinite(caret))ed.caretIndex=Math.min(caret,ed.text.length);
 if(ed.directInput&&document.activeElement===ed.directInput){const at=ed.caretIndex??selection??0;ed.directInput.setSelectionRange(at,at);ed.updateCaretPosition();}
}
window.setupEmbeddedWriter=async function(ed,endpoint,fetchReal){
 await window.app.sessionReady;while(!window.compactReviewReady)await new Promise(r=>setTimeout(r,20));
 ed.regularTextMode=true;ed.normalTextFamily='Times New Roman';window.installRegularDocumentView(ed,endpoint,fetchReal);document.getElementById('tab-editor').classList.add('word-mode');
 const bar=document.createElement('div');bar.className='split-typeface';bar.innerHTML='<label>Шрифт редактора <select id="split-typeface"><option>Times New Roman</option><option>Arial</option><option>Calibri</option></select></label><span>Текст, формулы и изображения</span>';document.getElementById('editor-ribbon').before(bar);bar.querySelector('span')?.remove();paneZoom(ed,document.getElementById('canvas-viewport'),bar,'writer-zoom-percent','Масштаб текста');bar.querySelector('select').onchange=e=>{ed.normalTextFamily=e.target.value;ed._regularCache=null;ed.render();};
 const old=ed.render.bind(ed);ed.render=function(...a){old(...a);const ctx=this.ctx,s=this.scale*this.zoomFactor,o=this.showRuler?this.rulerSize:0;ctx.save();ctx.strokeStyle='#b2bdcb';ctx.lineWidth=1;ctx.setLineDash([3,4]);ctx.strokeRect(o+this.marginLeft*s,o+this.marginTop*s,(this.pageWidth-this.marginLeft-this.marginRight)*s,(this.pageHeight-this.marginTop-this.marginBottom)*s);ctx.restore();};
 let baseline=copy(snapshot(ed)),page=ed.activePageIdx,applying=false,lastPreview=null;
 const publish=()=>{if(applying||!window.parent.splitWriter.enabled)return;const delta=diff(baseline,snapshot(ed)),p=ed.activePageIdx;if(Object.keys(delta).length||p!==page){baseline={...baseline,...copy(delta)};page=p;window.parent.splitWriter.receive(window,delta,p,ed.caretIndex);}};
 const receive=(state,p,caret)=>{applying=true;try{const delta=diff(snapshot(ed),state);if(Object.keys(delta).length)apply(ed,delta,caret);if(ed.activePageIdx!==p){ed.activePageIdx=p;ed.triggerRecompile();}baseline={...baseline,...copy(diff(baseline,snapshot(ed)))};page=p;}finally{applying=false;}};
 const paint = preview => {
   if (preview === lastPreview || preview.page !== ed.activePageIdx || preview.text !== ed.text) return;
   lastPreview = preview;
   ed.totalPages = preview.data.total_pages;
   ed.paintPagePreview(preview.data, {text: {content: preview.text}});
   ed.updateTextStats();
 };
 watch(ed,publish);
 const selection=()=>{const input=document.activeElement;if(input===ed.directInput||input===ed.textInput)window.parent.splitWriter.selection(window,input.selectionStart,input.selectionEnd,input.selectionDirection);};
 document.addEventListener('selectionchange',selection);for(const e of ['keyup','click','select'])document.addEventListener(e,selection);
 document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&['z','y'].includes(e.key.toLowerCase())){e.preventDefault();e.stopImmediatePropagation();publish();const action=e.key.toLowerCase()==='y'||e.shiftKey?'redo':'undo';window.parent.editor.history[action]();}if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();publish();window.parent.app.flushAutosave();}},true);
 window.textEditor={exportDraft:()=>ed.exportProjectState()};
 await window.parent.splitWriter.attach(window,{receive,publish,paint,fit:()=>fitWidth(ed,document.getElementById('canvas-viewport')),editor:ed});
 fitWidth(ed,document.getElementById('canvas-viewport'));ed.triggerRecompile();await ed.flushCompilation();window.addEventListener('beforeunload',()=>navigator.sendBeacon(endpoint+'/close',new Blob(['{}'],{type:'application/json'})));window.textWriterReady=true;window.embeddedWriterReady=true;
};
async function init(){if(window.PERO_TEXT_DRAFT)return;while(!window.compactReviewReady)await new Promise(r=>setTimeout(r,20));await window.app.sessionReady;
 const ed=window.editor,viewport=document.getElementById('canvas-viewport'),footer=document.getElementById('sheet-carousel-bar'),modeSelect=document.getElementById('document-view-mode');
 const work=document.createElement('div');work.id='document-workbench';viewport.before(work);work.innerHTML='<section id="writer-pane" class="document-pane" aria-label="Редактор текста"><header class="pane-heading"><div><strong>Редактор текста</strong><span>Обычный шрифт</span></div></header><div id="writer-loading" role="status">Открываю редактор…</div></section><div id="document-splitter" role="separator" tabindex="0" aria-orientation="vertical" aria-label="Ширина редактора и результата" aria-valuemin="30" aria-valuemax="70" aria-valuenow="50"></div><section id="plotter-pane" class="document-pane" aria-label="Результат для плоттера"><header class="pane-heading"><div><strong>Результат для плоттера</strong><span id="split-sync-status" role="status">Тот же документ вашим почерком</span></div><button id="split-settings" type="button">Настройки</button></header><div id="print-view-caption"></div></section>';
 const left=document.getElementById('writer-pane'),right=document.getElementById('plotter-pane'),loading=document.getElementById('writer-loading'),sync=document.getElementById('split-sync-status'),caption=document.getElementById('print-view-caption');right.append(viewport,footer);const zoomLabel=document.createElement('span');zoomLabel.className='pane-toolbar-label';zoomLabel.textContent='Масштаб результата';caption.append(zoomLabel);paneZoom(ed,viewport,caption,'result-zoom-percent','Масштаб результата');
 let child=null,frame=null,baseline=null,page=ed.activePageIdx,applying=false,opening=null,lastUndo=0,scrolling=false,loadTimer=null;
 let previewFrame = null, selectionFrame = null, lastSelection = [];
 function syncCaption(){caption.title=(document.querySelector('#toolbar-font-select option:checked')?.textContent||'Ваш почерк')+' · '+ed.fontSize+' мм';}
 function sendHost(){if(applying||!api.enabled||!child)return;const state=snapshot(ed),delta=diff(baseline,state),p=ed.activePageIdx;if(Object.keys(delta).length||p!==page){lastUndo=0;baseline={...baseline,...copy(delta)};page=p;child.receive(state,p,ed.caretIndex);syncCaption();}}
 function showPreview() {
   if (!api.enabled || !child) return;
   const preview = ed._sharedPagePreview;
   if (!preview || preview.revision !== ed._pagePreviewRevision || preview.page !== ed.activePageIdx || preview.text !== ed.text) return;
   sendHost();
   child.paint(preview);
 }
 watch(ed,sendHost);
 function loadError(message){loading.hidden=false;loading.textContent=message+' ';const retry=document.createElement('button');retry.type='button';retry.textContent='Повторить';retry.onclick=()=>{frame?.remove();frame=null;child=null;loading.textContent='Открываю редактор…';api.open(api.mode);};loading.append(retry);}
 const api=window.splitWriter={
  async attach(w,bridge){clearTimeout(loadTimer);if(!frame||w!==frame.contentWindow)throw Error('Неизвестное окно редактора');child=bridge;baseline=copy(snapshot(ed));page=ed.activePageIdx;bridge.receive(baseline,page,ed.caretIndex);loading.hidden=true;frame.hidden=false;w.setStudioColors?.(document.getElementById('appearance-accent').value,document.getElementById('appearance-ink').value,document.getElementById('appearance-interface').value);sync.textContent='Тот же документ вашим почерком';syncCaption();
   const cv=w.document.getElementById('canvas-viewport');
   collapseOnReturn(cv,bridge.editor);
   function link(source,target,se,te){source.addEventListener('scroll',()=>{if(scrolling||api.mode!=='split')return;scrolling=true;target.scrollTop=source.scrollTop/(se.scale*se.zoomFactor)*(te.scale*te.zoomFactor);requestAnimationFrame(()=>scrolling=false);},{passive:true});}link(cv,viewport,bridge.editor,ed);link(viewport,cv,ed,bridge.editor);
  },
  receive(w,delta,p,caret){if(!frame||w!==frame.contentWindow||applying||!api.enabled)return;applying=true;try{
   if(Object.keys(delta).length){
     const {paragraph_styles, ink_ids, ...realism} = delta.realism || ed.realism;
     const {paragraph_styles: previousStyles, ink_ids: previousIDs, ...previousRealism} = ed.realism;
     const typing = Object.hasOwn(delta,'text') && Object.keys(delta).every(key=>key==='text'||key==='realism') && same(realism, previousRealism);
     if(!typing||Date.now()-lastUndo>700){
       if(typing) ed.history.pushText();
       else ed.history.push('Оформление в текстовом редакторе');
       lastUndo=Date.now();
     }
     apply(ed,delta,caret);
     baseline={...baseline,...copy(delta)};
   }
   if(ed.activePageIdx!==p)ed.setPage(p);
   page=ed.activePageIdx;syncCaption();
  }finally{applying=false;}},
  selection(w,start,end,direction){
   if(!api.enabled||w!==frame?.contentWindow)return;
   if(same(lastSelection,[start,end,direction])&&ed.directInput?.selectionStart===start&&ed.directInput?.selectionEnd===end)return;
   lastSelection=[start,end,direction];
   const redraw=ed.selectionStart!==null||start!==end;
   ed.caretIndex=direction==='backward'?start:end;
   ed.selectionStart=start===end?null:start;
   ed.selectionEnd=start===end?null:end;
   ed.directInput?.setSelectionRange(start,end,direction);
   ed.directInput?.dispatchEvent(new Event('select'));
   if(redraw&&selectionFrame===null)selectionFrame=requestAnimationFrame(()=>{selectionFrame=null;ed.render();});
  },
  async compileEmbedded(w) {
   // The iframe can start restoring before its bridge attaches.
   if (!child || !api.enabled || w !== frame?.contentWindow) return true;
   child.publish();
   const success = await ed.flushCompilation();
   if (success) showPreview();
   return success;
  },
  queuePreview() {
   if (!child || !api.enabled || previewFrame !== null) return;
   previewFrame = requestAnimationFrame(() => {previewFrame = null; showPreview();});
  },
  get mode(){
   if(!document.body.classList.contains('split-workspace'))return 'ink';
   return document.body.classList.contains('writer-expanded')?'writer':'split';
  },
  get enabled(){return api.mode!=='ink';},
  get child(){return child;},
  flush(){child?.publish();sendHost();},
  async open(mode='split'){
   if(!api.enabled)ed._splitAutoFit=true;
   const textOnly=mode==='writer';
   ed.splitWriterEnabled=true;
   document.body.classList.add('split-workspace');
   document.body.classList.toggle('writer-expanded',textOnly);
   if(textOnly)document.body.classList.remove('split-inspector');
   modeSelect.value=api.mode;
   (textOnly?left:right).append(footer);
   localStorage.setItem('pero-split-writer',textOnly?'writer':'on');
   document.getElementById('workspace-mode').textContent=textOnly?'Редактор текста':'Документ';
   if(!frame&&!opening){opening=(async()=>{try{const res=await fetch('/api/text-editor/open',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({project:ed.exportProjectState(),embedded:true})}).then(r=>r.json());if(!res.success)throw Error(res.error);frame=document.createElement('iframe');frame.id='split-writer-frame';frame.title='Текстовый редактор документа';frame.src=res.url;frame.hidden=true;left.insertBefore(frame,footer.parentElement===left?footer:null);frame.addEventListener('error',()=>loadError('Редактор не загрузился.'));loadTimer=setTimeout(()=>{if(!child)loadError('Не удалось дождаться редактора.');},15000);}catch(e){loadError('Не удалось открыть редактор: '+e.message);}finally{opening=null;}})();}
   if(opening)await opening;
   if(!api.enabled)return;
   if(child){sendHost();showPreview();}
   requestAnimationFrame(()=>{fitWidth(ed,viewport);child?.fit();});
  },
  close(){
   api.flush();
   ed.splitWriterEnabled=false;
   document.body.classList.remove('split-workspace','writer-expanded','split-inspector');
   modeSelect.value='ink';
   right.append(footer);
   localStorage.setItem('pero-split-writer','off');
   document.getElementById('workspace-mode').textContent='Рабочий лист';
   ed.fitToScreen();
  },
 };
 modeSelect.addEventListener('change',()=>{
   api.flush();
   if(modeSelect.value==='ink')api.close();
   else api.open(modeSelect.value);
 });
 modeSelect.disabled=false;
 document.getElementById('split-settings').onclick=()=>{document.body.classList.toggle('split-inspector');requestAnimationFrame(()=>{child?.fit();fitWidth(ed,viewport);});};
 const settings=document.getElementById('split-settings');
 const pin=document.createElement('label');
 pin.id='split-pin-label';
 const pinned=document.createElement('input');
 pinned.id='split-pin';pinned.type='checkbox';
 try{pinned.checked=localStorage.getItem('pero-split-pinned')==='1';}catch{}
 pinned.onchange=()=>{try{localStorage.setItem('pero-split-pinned',pinned.checked?'1':'0');}catch{}};
 pin.append(pinned,document.createTextNode('Закрепить панель'));
 pin.title='Оставлять настройки открытыми при работе с листом';
 document.querySelector('#tab-editor .sidebar-categories')?.before(pin);
 const compact=matchMedia('(min-width:801px) and (max-width:1199px)');
 function collapseOnReturn(container,editor){
   // Let the canvas finish hit testing and selection at its original scale.
   const collapse=()=>{
     if(api.mode!=='split'||!compact.matches||pinned.checked||!document.body.classList.contains('split-inspector'))return;
     document.body.classList.remove('split-inspector');
   };
   container.addEventListener('click',event=>{
     if(event.target===editor.canvas||event.target===editor.directInput)collapse();
   });
   editor.directInput?.addEventListener('input',collapse);
 }
 collapseOnReturn(viewport,ed);
 const syncInspector=()=>settings.setAttribute('aria-expanded',String(document.body.classList.contains('split-inspector')));
 syncInspector();
 new MutationObserver(syncInspector).observe(document.body,{attributes:true,attributeFilter:['class']});
 const splitter=document.getElementById('document-splitter');function setRatio(value){const ratio=Math.max(30,Math.min(70,value));ed.splitWriterShare=ratio;work.style.setProperty('--writer-share',ratio+'%');splitter.setAttribute('aria-valuenow',Math.round(ratio));}
 splitter.onpointerdown=e=>{splitter.setPointerCapture(e.pointerId);work.classList.add('resizing');};splitter.onpointermove=e=>{if(!splitter.hasPointerCapture(e.pointerId))return;const r=work.getBoundingClientRect();setRatio((e.clientX-r.x)/r.width*100);};splitter.onpointerup=()=>{work.classList.remove('resizing');fitWidth(ed,viewport);child?.fit();};splitter.onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();setRatio(Number(splitter.getAttribute('aria-valuenow'))+(e.key==='ArrowLeft'?-3:3));fitWidth(ed,viewport);child?.fit();}};
 setRatio(ed.splitWriterShare||50);
 const save=window.app.flushAutosave.bind(window.app);window.app.flushAutosave=async function(...a){api.flush();return save(...a);};window.addEventListener('beforeunload',()=>api.flush());
 let lastWidth=0;
 const observer=new ResizeObserver(()=>{
  const width=left.clientWidth+viewport.clientWidth;
  if(api.enabled&&Math.abs(width-lastWidth)>1){
   lastWidth=width;
   requestAnimationFrame(()=>{fitWidth(ed,viewport);child?.fit();});
  }
 });
 observer.observe(work);
 window.addEventListener('pero-appearance-changed',e=>frame?.contentWindow?.setStudioColors?.(e.detail.accent,e.detail.ink,e.detail.interface));
 syncCaption();window.splitWriterReady=true;
 const storedMode=localStorage.getItem('pero-split-writer');
 if(ed.splitWriterEnabled!==false&&storedMode!=='off')await api.open(storedMode==='writer'?'writer':'split');
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();
})();
