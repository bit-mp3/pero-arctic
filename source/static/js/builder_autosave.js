/* Save a complete immutable font snapshot when leaving a character. */
(()=>{'use strict';async function init(){
 const b=window.fontBuilder||window.fontStudio;if(!b)return;
 if(b.ready)await b.ready;
 const offline=!!window.fontStudio,key='pero-builder-draft-v1',clone=v=>JSON.parse(JSON.stringify(v));
 const name=()=>document.getElementById('custom-font-name')?.value.trim()||b.fontData.name||'Мой Почерк';
 const status=document.createElement('small');status.id='builder-autosave-status';status.setAttribute('role','status');status.setAttribute('aria-live','polite');status.style='display:block;font-size:11px;line-height:1.4';
 document.querySelector('.font-save-box').append(status);
 function message(text,error=false){status.textContent=text;status.style.color=error?'#b42318':'var(--text-muted,#536170)';}
 const fingerprints=new WeakMap(),failed=new WeakSet(),pending=new Map(),builtins=new Set();let worker=null;
 if(offline){for(const [id,f] of Object.entries(b.embeddedFonts))if(f.is_user===false)builtins.add(id);}
 else{try{const r=await fetch('/api/fonts');if(r.ok)for(const f of await r.json())if(!f.is_user)builtins.add(f.id);}catch(_){}}
 function fingerprint(font){const f={...font,name:font===b.fontData?name():font.name,glyphs:{}};for(const [ch,g] of Object.entries(font.glyphs||{}))if(g.strokes?.length||g.join_in||g.join_out||g.in_point||g.out_point||g._editorLeft||g.width!==12||g.connections_enabled||g.connections_disabled)f.glyphs[ch]=g;return JSON.stringify(f);}
 function remember(){if(!failed.has(b.fontData)&&!fingerprints.has(b.fontData))fingerprints.set(b.fontData,fingerprint(b.fontData));}
 function draft(font,synced=false){localStorage.setItem(key,JSON.stringify({version:1,font,synced,currentChar:b.currentChar,currentCategory:b.currentCategory}));}
 async function persist(job){
  const {font,object,token}=job;
  if(offline){
   const library=b.offlineLibrary||(b.offlineLibrary=JSON.parse(localStorage.getItem('pero-custom-fonts-v2')||'{}'));
   // Write storage before replacing the live library entry, so quota failure is visible.
   const next={...library,[font.id]:font};localStorage.setItem('pero-custom-fonts-v2',JSON.stringify(next));
   library[font.id]=clone(font);b.embeddedFonts[font.id]=clone(font);b.updateFontManagerLists();
  }else{
   const r=await fetch('/api/fonts/save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(font)});
   const data=await r.json();if(!r.ok||!data.success)throw Error(data.error||'HTTP '+r.status);
   if(window.fontManager)fontManager.fonts[data.font_id]=clone(font);
   await b.refreshSaveChoices?.();
   await window.app?.refreshFontList?.();
  }
  failed.delete(object);
  try{const saved=JSON.parse(localStorage.getItem(key)||'null');if(JSON.stringify(saved?.font)===JSON.stringify(font)){saved.synced=true;localStorage.setItem(key,JSON.stringify(saved));}}catch(_){}
  if(b.fontData===object&&fingerprint(object)===token){b.isDirty=false;message('Сохранено автоматически');}
 }
 async function drain(){
  while(pending.size){const [id,job]=pending.entries().next().value;pending.delete(id);
   try{await persist(job);}catch(e){fingerprints.delete(job.object);failed.add(job.object);message('Не удалось сохранить. Скачайте JSON: '+e.message,true);}
  }
 }
 function checkpoint(){
  b.syncInheritedVariants?.();const object=b.fontData;let token=fingerprint(object);
  if(fingerprints.get(object)===token)return;
  if(builtins.has(object.id)||object.is_user!==true){object.id='user_font_'+Date.now().toString(36)+'_'+Math.random().toString(36).slice(2,8);object.is_user=true;token=fingerprint(object);}
  const raw=clone(object);raw.name=name();object.name=raw.name;
  const font=window.glyphOptimizer?glyphOptimizer.font(raw):raw;
  try{draft(font);}catch(e){message('Резервная копия не сохранена: '+e.message,true);}
  fingerprints.set(object,token);pending.set(font.id,{font,object,token});message('Сохранение…');
  startWorker();
 }
 function startWorker(){if(!worker)worker=drain().finally(()=>{worker=null;if(pending.size)startWorker();});}
 b.flushAutosave=async()=>{while(worker)await worker;};
 b.checkpointAutosave=async()=>{checkpoint();await b.flushAutosave();return !failed.has(b.fontData);};
 // Store the last edited letter locally even when the user closes the browser
 // without selecting another glyph. Offline saves run synchronously.
 window.addEventListener('pagehide',checkpoint);
 b.updateAutosaveDraft=()=>{try{draft(clone(b.fontData),true);fingerprints.set(b.fontData,fingerprint(b.fontData));}catch(e){message('Не удалось сохранить резервную копию: '+e.message,true);}};
 const render=b.renderGlyphBoard.bind(b);b.renderGlyphBoard=function(...args){remember();return render(...args);};
 const select=b.selectChar.bind(b);b.selectChar=function(ch,...args){if(ch!==b.currentChar)checkpoint();const result=select(ch,...args);remember();return result;};
 // A pristine shared file starts empty on a new computer. Existing work in this
 // browser may be recovered; an explicitly included font always takes precedence.
 function nameNewStyle(){
  const field=document.getElementById('custom-font-name');
  if(field?.value==='Мой Почерк'&&!b.isDirty)field.value=b.fontData.name=window.peroT?.(field.value)??field.value;
 }
 if(!window.PERO_SHARED_FONT){try{
  const saved=JSON.parse(localStorage.getItem(key)||'null'),f=saved?.font;
  if(saved?.version===1&&f?.is_user===true&&f.glyphs&&typeof f.glyphs==='object'&&!Array.isArray(f.glyphs)&&!builtins.has(f.id)){
   b.fontData=clone(f);b.pendingGlyphEdit=null;b.undoStack=[];b.isDirty=false;document.getElementById('custom-font-name').value=f.name||'Мой Почерк';
   if(offline){b.baseFontId='empty';b.baseFontData={glyphs:{}};document.getElementById('builder-base-font-select').value='empty';b.customizedGlyphs=new Set(Object.keys(f.glyphs).filter(ch=>f.glyphs[ch].strokes?.length));}
   if(b.categories[saved.currentCategory])b.currentCategory=saved.currentCategory;
   remember();select(saved.currentChar||'а',1);b.renderGlyphGrid();b.renderGlyphBoard();b.renderTestPreview();
   document.querySelectorAll('.glyph-cat-btn').forEach(t=>t.classList.toggle('active',t.dataset.cat===b.currentCategory));
   message('Восстановлен автоматически сохранённый почерк');
   if(saved.synced===false){failed.add(b.fontData);fingerprints.delete(b.fontData);checkpoint();}
  }else {nameNewStyle();message('Автосохранение при смене буквы');}
 }catch(_){message('Автосохранение при смене буквы');}}
 else message('Автосохранение при смене буквы');
 remember();
 const fresh=document.getElementById(offline?'html-new':'creator-new');
 let beforeNew=null;fresh?.addEventListener('click',()=>{beforeNew=b.fontData;},true);
 fresh?.addEventListener('click',()=>{if(b.fontData===beforeNew)return;nameNewStyle();try{draft(clone(b.fontData),true);message('Новый почерк. Автосохранение включено');}catch(e){message('Не удалось сохранить новый почерк: '+e.message,true);}});
 window.builderAutosaveReady=true;
 window.dispatchEvent(new Event('pero:builder-ready'));
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
