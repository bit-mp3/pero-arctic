(()=>{if(!window.PERO_TEXT_DRAFT)return;async function init(){
while(!window.fontToolbarReady||!window.editorRibbonReady)await new Promise(r=>setTimeout(r,30));
const ed=window.editor,token=window.PERO_TEXT_DRAFT,endpoint='/api/text-editor/'+token,fetchReal=window.textDraftFetch;
const request=async(path,body={})=>{const r=await fetchReal(endpoint+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const value=await r.json();if(!r.ok||!value.success)throw Error(value.error||'Не удалось сохранить');return value;};
const seed=await window.textDraftSeed;ed.humanize=JSON.parse(JSON.stringify(seed.draft.humanize||{}));ed.realism=JSON.parse(JSON.stringify(seed.draft.realism||{}));
if(window.PERO_EMBEDDED_WRITER){await window.setupEmbeddedWriter(ed,endpoint,fetchReal);return;}
const header=document.createElement('header');header.id='document-text-header';header.innerHTML='<strong>Перо <span>Текстовый редактор</span></strong><label>Шрифт окна <select id="draft-typeface"><option>Times New Roman</option><option>Arial</option><option>Calibri</option></select></label><button id="draft-view-toggle" class="btn btn-sm">Показать почерк</button><button id="draft-fullscreen" class="btn btn-sm">Во весь экран</button><button id="draft-save" class="btn btn-sm">Сохранить черновик</button><button id="draft-apply" class="btn btn-sm">На лист</button>';
document.getElementById('app-container').prepend(header);document.title='Перо — редактор текста';
const note=document.createElement('div');note.id='document-text-note';note.textContent='Это второй вид того же макета: поля, переносы, форматирование и координаты картинок совпадают с листом «Перо». Правки пока в черновике.';document.getElementById('editor-ribbon').after(note);
const status=document.createElement('span');status.id='draft-save-status';status.textContent='Черновик';header.append(status);
const error=document.createElement('div');error.id='draft-error';error.hidden=true;error.setAttribute('role','alert');note.after(error);
const force=document.createElement('button');force.id='draft-force';force.textContent='Заменить документ на листе моим черновиком';force.hidden=true;error.after(force);
const fail=e=>{error.hidden=false;error.textContent=e.message||String(e);};
document.getElementById('tab-editor').classList.add('word-mode');
ed.regularTextMode=true;ed.normalTextFamily='Times New Roman';
window.installRegularDocumentView(ed,endpoint,fetchReal);
const render=ed.render.bind(ed);ed.render=function(...args){render(...args);if(!ed.regularTextMode)return;const ctx=ed.ctx,s=ed.scale*ed.zoomFactor,o=ed.showRuler?ed.rulerSize:0;ctx.save();ctx.strokeStyle='#96abc9';ctx.lineWidth=1;ctx.setLineDash([4,4]);ctx.strokeRect(o+ed.marginLeft*s,o+ed.marginTop*s,(ed.pageWidth-ed.marginLeft-ed.marginRight)*s,(ed.pageHeight-ed.marginTop-ed.marginBottom)*s);ctx.restore();};
document.getElementById('draft-typeface').onchange=e=>{ed.normalTextFamily=e.target.value;ed.render();};
document.getElementById('draft-view-toggle').onclick=e=>{ed.regularTextMode=!ed.regularTextMode;e.target.textContent=ed.regularTextMode?'Показать почерк':'Обычный текст';ed.render();};
window.textEditor={exportDraft:()=>ed.exportProjectState(),get boxes(){return ed.regularTextBoxes||[];}};
const save=async()=>{await window.app.flushAutosave();await request('/draft',ed.exportProjectState());status.textContent='Черновик сохранён';};
document.getElementById('draft-save').onclick=()=>save().catch(fail);
document.getElementById('draft-fullscreen').onclick=async()=>{try{const result=await request('/maximize');if(!result.native){if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}}catch(e){fail(e);}};
async function apply(overwrite=false){const button=document.getElementById('draft-apply');button.disabled=true;try{await ed.flushCompilation();await save();await request('/apply',{draft:ed.exportProjectState(),force:overwrite});const until=Date.now()+45000;
 while(Date.now()<until){await new Promise(r=>setTimeout(r,250));const result=await fetchReal(endpoint+'?status=1').then(r=>r.json());if(result.status==='applied'){status.textContent='Документ перенесён на лист';await request('/close');window.close();return;}
 if(result.status==='conflict'){force.hidden=false;throw Error(result.error);}if(result.status==='error')throw Error(result.error);}
 throw Error('Основное окно не отвечает. Черновик сохранён.');
 }catch(e){fail(e);}finally{button.disabled=false;}}
document.getElementById('draft-apply').onclick=()=>apply();force.onclick=()=>apply(true);
document.addEventListener('project-save-status',e=>{status.textContent=e.detail==='saved'?'Черновик сохранён':'Не удалось сохранить черновик';});
window.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();save().catch(fail);}});
window.addEventListener('beforeunload',()=>navigator.sendBeacon(endpoint+'/close',new Blob(['{}'],{type:'application/json'})));
const viewport=document.getElementById('canvas-viewport');ed.zoomFactor=Math.max(1,Math.min(1.4,(viewport.clientWidth-50)/(ed.pageWidth*ed.scale+(ed.showRuler?ed.rulerSize:0))));ed._userHasManuallyZoomed=true;
const zoomButton=document.getElementById('btn-zoom-fit');if(zoomButton)zoomButton.textContent='⊡ '+Math.round(ed.zoomFactor*100)+'%';
ed.resizeCanvas();ed.triggerRecompile();await ed.flushCompilation();await request('/ready');window.textWriterReady=true;
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
