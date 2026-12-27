/* Shared gallery sizing: a letter family first, individual variants on demand. */
(()=>{'use strict';
const clone=v=>JSON.parse(JSON.stringify(v));
function height(g){let lo=Infinity,hi=-Infinity;for(const s of g?.strokes||[])for(const p of s){lo=Math.min(lo,p[1]);hi=Math.max(hi,p[1]);}return hi>=lo?hi-lo:0;}
function resized(g,h){
 const old=height(g);if(old<.001||!Number.isFinite(h)||h<.1||h>60)throw Error('Высота должна быть от 0,1 до 60 мм');
 const out=clone(g),ratio=h/old,left=Number(g._editorLeft)||0,scale=p=>[left+(p[0]-left)*ratio,p[1]*ratio];
 out.strokes=out.strokes.map(s=>s.map(scale));out.width=(g.width||12)*ratio;
 for(const key of ['in_point','out_point'])if(Array.isArray(out[key]))out[key]=scale(out[key]);
 for(const key of ['join_in','join_out'])if(out[key]){if(Array.isArray(out[key]))out[key]=scale(out[key]);else{if(out[key].point)out[key].point=scale(out[key].point);if(out[key].handle)out[key].handle=scale(out[key].handle);}}
 out.native_lowercase=true;out._inheritsFirst=false;return out;
}
window.glyphHeightTools={height,resized};
function init(){
 const studio=window.fontStudio,manager=window.fontManager,owner=studio||manager;if(!owner)return;
 const offline=!!studio,method=offline?'createSpecimenCard':'createCard',render=offline?'renderSpecimenAlphabet':'renderAlphabet';
 const builder=()=>window.fontStudio||window.fontBuilder;
 const selected=()=>offline?studio.selectedManagerFontId:manager.selectedFontId;
 const get=id=>offline?Promise.resolve(studio.embeddedFonts[id]):manager.getFont(id);
 let busy=false,undo=null;
 if(offline){try{const old=JSON.parse(localStorage.getItem('pero-height-fonts')||'{}'),current=JSON.parse(localStorage.getItem('pero-custom-fonts-v2')||'{}');Object.assign(studio.embeddedFonts,old,current);}catch(_){}}
 const toolbar=document.createElement('div');toolbar.className='gallery-size-status';toolbar.hidden=true;
 const message=document.createElement('span');message.setAttribute('role','status');message.setAttribute('aria-live','polite');
 const undoButton=document.createElement('button');undoButton.type='button';undoButton.className='btn btn-sm';undoButton.textContent='Отменить размер';undoButton.hidden=true;toolbar.append(message,undoButton);
 document.querySelector('.specimen-controls-bar')?.after(toolbar);
 function status(text,error=false){toolbar.hidden=false;message.textContent=text;message.classList.toggle('is-error',error);undoButton.hidden=!undo;}
 function lock(value){busy=value;document.querySelectorAll('.glyph-height-control button,.glyph-family-height button,.glyph-height-control input,.glyph-family-height input').forEach(e=>e.disabled=value||e.dataset.empty==='true');undoButton.disabled=value;}
 async function persist(font,changed){
  const b=builder();
  if(offline){
   const library=clone(b.offlineLibrary||JSON.parse(localStorage.getItem('pero-custom-fonts-v2')||'{}'));library[font.id]=clone(font);
   localStorage.setItem('pero-custom-fonts-v2',JSON.stringify(library));
   if(b.offlineLibrary)b.offlineLibrary[font.id]=clone(font);else b.offlineLibrary=library;b.embeddedFonts[font.id]=clone(font);b.updateFontManagerLists();
  }else{
   const response=await fetch('/api/fonts/save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(font)}),data=await response.json();
   if(!response.ok||!data.success)throw Error(data.error||'Не удалось сохранить. Повторите попытку.');
   font.id=data.font_id;manager.fonts[font.id]=clone(font);await manager.refreshFontList();await b?.loadAvailableBaseFonts?.(false);await window.app?.refreshFontList?.();
  }
  // A gallery edit must never discard a different unsaved drawing in the constructor.
  if(b?.fontData?.id===font.id&&!b.isDirty){for(const key of changed)b.fontData.glyphs[key]=clone(font.glyphs[key]);if(b.baseFontData?.id===font.id)b.baseFontData=clone(font);b.renderGlyphBoard();b.renderGlyphGrid();b.renderTestPreview();}
  if(offline){if(selected()===font.id)studio.selectManagerFont(font.id);}else if(selected()===font.id||!manager.fontList.some(f=>f.id===selected()))await manager.selectFont(font.id);
  if(!offline&&window.editor?.fontId===font.id)editor.triggerRecompile();
  return font;
 }
 async function apply(ch,variant,input){
  if(busy)return;if(!input.checkValidity()){input.reportValidity();return;}
  const value=Number(input.value);if(!Number.isFinite(value)||value<.1||value>60){input.reportValidity();return;}
  lock(true);status('Сохранение размера…');
  try{
   const id=selected(),source=await get(id);if(!source)throw Error('Выберите почерк');
   const keys=(variant?[ch+(variant>1?'_v'+variant:'')]:[ch,ch+'_v2',ch+'_v3']).filter(k=>height(source.glyphs[k])>=.001);
   if(!variant&&source.glyphs[ch]?.variants?.some(g=>height(g)>=.001)&&!keys.includes(ch))keys.push(ch);
   if(!keys.length)throw Error('У буквы нет штрихов для изменения высоты');
   const font=clone(source),before={};
   for(const key of keys){
    before[key]=clone(source.glyphs[key]);
    if(height(source.glyphs[key])>=.001)font.glyphs[key]=resized(source.glyphs[key],value);
   }
   if(!variant&&Array.isArray(font.glyphs[ch]?.variants)){
    font.glyphs[ch].variants=font.glyphs[ch].variants.map(g=>height(g)>=.001?resized(g,value):g);
   }
   const builtin=!font.is_user;if(builtin){font.id='user_height_'+Date.now().toString(36);font.name+=' '+(window.peroT?.('(размеры)')??'(размеры)');font.is_user=true;}
   const saved=await persist(font,keys);if(builtin){if(offline)studio.selectManagerFont(saved.id);else await manager.selectFont(saved.id);}
   undo={id:saved.id,before,after:Object.fromEntries(keys.map(k=>[k,clone(saved.glyphs[k])]))};
   status('«'+ch+'»: '+value.toLocaleString(window.PeroI18n?.locale||'ru-RU')+' мм · '+(variant?'вариант '+variant:'все варианты ('+keys.length+')')+'. Сохранено'+(builtin?' в отдельной копии':'')+'.');
  }catch(e){status('Размер не сохранён: '+e.message,true);}finally{lock(false);}
 }
 undoButton.onclick=async()=>{
  if(busy||!undo)return;lock(true);const action=undo;
  try{
   const source=await get(action.id);if(!source)throw Error('Почерк больше не найден');
   const keys=Object.keys(action.before);if(keys.some(k=>JSON.stringify(source.glyphs[k])!==JSON.stringify(action.after[k])))throw Error('Буква уже изменена после настройки размера');
   const font=clone(source);for(const key of keys)font.glyphs[key]=clone(action.before[key]);await persist(font,keys);undo=null;status('Предыдущий размер восстановлен.');
  }catch(e){status('Не удалось отменить: '+e.message,true);}finally{lock(false);}
 };
 function control(ch,variant,g,count){
  const row=document.createElement('div');row.className=variant?'glyph-height-control':'glyph-family-height';row.dataset.char=ch;
  const label=document.createElement('label');label.textContent=variant?'Высота варианта':'Высота буквы';
  const input=document.createElement('input');input.type='number';input.min='.1';input.max='60';input.step='.1';input.value=height(g).toFixed(1);input.setAttribute('aria-label','Высота '+ch+(variant?', вариант '+variant:', все варианты'));
  const empty=height(g)<.001;input.disabled=empty;input.dataset.empty=String(empty);label.append(input,document.createTextNode(' мм'));
  const button=document.createElement('button');button.type='button';button.className='btn btn-sm btn-secondary';button.textContent=variant?'Применить':'Все '+count+' варианта';if(count===1&&!variant)button.textContent='Применить';button.disabled=empty;button.dataset.empty=String(empty);button.onclick=()=>apply(ch,variant,input);
  row.append(label,button);row.addEventListener('click',e=>e.stopPropagation());row.addEventListener('keydown',e=>{e.stopPropagation();if(e.key==='Enter'){e.preventDefault();button.click();}});return row;
 }
 const original=owner[method];owner[method]=function(ch,v,g,...args){
  const card=original.call(this,ch,v,g,...args);card.dataset.glyphChar=ch;
  const dimensions=card.querySelector('.card-width-label');if(dimensions){dimensions.textContent='Ш '+Number(g?.width||12).toFixed(1)+' · В '+height(g).toFixed(1)+' мм';dimensions.title='Ширина символа и высота штрихов, включая точки и хвосты. Размер на бумаге зависит от размера текста.';}
  const details=document.createElement('details');details.className='glyph-variant-size';const summary=document.createElement('summary');summary.textContent='Размер варианта';details.append(summary,control(ch,v,g,1));details.addEventListener('click',e=>e.stopPropagation());details.addEventListener('keydown',e=>e.stopPropagation());card.append(details);return card;
 };
 const originalRender=owner[render];owner[render]=function(...args){
  const result=originalRender.apply(this,args),font=offline?studio.embeddedFonts[selected()]:manager.fonts[selected()];
  for(const cluster of document.querySelectorAll('#specimen-alphabet-container .specimen-variant-cluster')){
   const ch=cluster.querySelector('[data-glyph-char]')?.dataset.glyphChar;if(!ch||!font)continue;
   const forms=ArcticGlyphs.entries(font.glyphs,ch).filter(g=>height(g)>=.001);
   const family=control(ch,0,forms[0],forms.length);
   if(forms.length>3)family.querySelector('button').textContent=(document.documentElement.lang==='en'?'All variants':'Все варианты')+' ('+forms.length+')';
   cluster.dataset.glyphFamily=ch;cluster.querySelector('.variant-cluster-header').append(family);
  }
  for(const card of document.querySelectorAll('#specimen-alphabet-container .specimen-card'))if(!card.closest('.specimen-variant-cluster')){card.classList.add('glyph-single');card.querySelector('.glyph-variant-size').open=true;}
  if(busy)lock(true);return result;
 };
 window.galleryHeightReady=true;
}
if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();
})();
