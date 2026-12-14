(()=>{function init(){
const b=window.fontBuilder;if(!b)return;
const save=document.getElementById('btn-save-custom-font'),box=save.parentElement;
save.textContent='Сохранить изменения';
const copy=document.createElement('button');copy.id='creator-save-as';copy.type='button';copy.className='btn btn-sm btn-secondary';copy.textContent='Сохранить как новый';box.append(copy);
const hint=document.createElement('small');hint.style='display:block;width:100%;font-size:11px;line-height:1.4;color:#64748b';box.append(hint);
let fonts=[],busy=false;
function current(){return fonts.find(f=>f.id===b.fontData.id&&f.is_user)||(b.baseFontData?.is_user && b.baseFontData.id===b.fontData.id?b.baseFontData:null);}
function sync(){const f=current();save.disabled=busy||!f;copy.disabled=busy;hint.textContent=f?'Сохраняется автоматически при смене буквы. «Сохранить как новый» создаст копию.':'Рисуйте буквы — почерк сохранится автоматически при переходе к другой.';}
async function refresh(){try{const r=await fetch('/api/fonts');if(r.ok)fonts=await r.json();}finally{sync();}}
const render=b.renderGlyphBoard.bind(b);b.renderGlyphBoard=function(...args){const result=render(...args);sync();return result;};
b.refreshSaveChoices=refresh;
async function persist(asNew){if(busy)return;await b.flushAutosave?.();await refresh();if(!asNew&&!current()){sync();return;}
let name=document.getElementById('custom-font-name').value.trim()||b.fontData.name||'Мой Почерк';
if(asNew){name=prompt('Название нового почерка:',current()?name+' (Копия)':name);if(name===null)return;name=name.trim();if(!name){alert('Введите название почерка.');return;}}
b.syncInheritedVariants();const font=JSON.parse(JSON.stringify(b.fontData));font.name=name;font.is_user=true;
if(asNew)font.id='user_font_'+Date.now().toString(36)+'_'+Math.random().toString(36).slice(2,8);
busy=true;sync();
try{const r=await fetch('/api/fonts/save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(font)});const result=await r.json();if(!r.ok||!result.success)throw Error(result.error||'Ошибка сохранения');
b.fontData.id=result.font_id;b.fontData.name=name;b.fontData.is_user=true;b.isDirty=false;document.getElementById('custom-font-name').value=name;
b.updateAutosaveDraft?.();
if(window.fontManager){fontManager.fonts[result.font_id]=JSON.parse(JSON.stringify(font));await fontManager.refreshFontList();}
await b.loadAvailableBaseFonts(false);await refresh();
if(window.app?.refreshFontList)await app.refreshFontList();const select=document.getElementById('font-select');if(select)select.value=result.font_id;if(window.editor){editor.fontId=result.font_id;editor.triggerRecompile();}
b.setStatus(asNew?'Создан новый почерк «'+name+'». Исходный почерк не изменён.':'Изменения сохранены в «'+name+'».');
}catch(e){alert('Не удалось сохранить почерк: '+e.message);}finally{busy=false;sync();}}
b.saveCustomFont=()=>persist(false);copy.onclick=()=>persist(true);refresh();
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();

