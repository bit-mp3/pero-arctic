(()=>{function init(){
const b=window.fontBuilder;if(!b)return;
const host=document.querySelector('.font-creator-header');
const bar=document.createElement('div');bar.style='display:flex;flex-wrap:wrap;gap:5px;margin-top:8px';
bar.innerHTML='<button type="button" class="btn btn-sm btn-secondary" id="creator-new">Новый почерк</button><button type="button" class="btn btn-sm btn-secondary" id="creator-open">Открыть JSON</button><button type="button" class="btn btn-sm btn-primary" id="creator-download">Скачать JSON</button><input type="file" id="creator-file" accept=".json,.plotfont,application/json" hidden>';
host.append(bar);
const save=document.getElementById('btn-save-custom-font');save.textContent='Сохранить в приложении';
document.querySelector('.font-save-box').style.flexWrap='wrap';
const freshId=()=> 'user_font_'+Date.now().toString(36)+'_'+Math.random().toString(36).slice(2,8);
const replaceOK=()=>!b.isDirty||confirm('Заменить текущий почерк? Если он нужен, сначала скачайте JSON или сохраните в приложении.');
function install(font){
 ++b.loadSequence;b.fontData=font;b.baseFontData=null;b.pendingGlyphEdit=null;b.undoStack=[];b.currentStroke=[];b.isDrawing=false;b.isDirty=true;
 document.getElementById('custom-font-name').value=font.name;
 const available = b.alphabet && [...(b.alphabet.lower+b.alphabet.upper)].find(ch=>window.peroAlphabets.hasInk(font,ch));
 b.selectChar(available||b.firstAlphabetChar?.()||Object.keys(font.glyphs).find(k=>Array.from(k).length===1)||'а',1);b.renderGlyphGrid();b.renderGlyphBoard();b.renderTestPreview();
 b.setStatus('Почерк открыт для редактирования. «Сохранить в приложении» добавит его для печати.');
}
document.getElementById('creator-new').onclick=()=>{if(replaceOK())install({id:freshId(),name:window.peroT?.('Мой Почерк')??'Мой Почерк',is_user:true,cap_height:20,descender:-8,default_width:12,cursive_enabled:false,glyphs:{}});};
const input=document.getElementById('creator-file');document.getElementById('creator-open').onclick=()=>input.click();
input.onchange=async()=>{const file=input.files[0];input.value='';if(!file)return;try{
 if(file.size>30*1024*1024)throw Error('Файл больше 30 МБ');
 const parsed=JSON.parse(await file.text()),font=parsed.font||parsed;
 if(!font||typeof font!=='object'||!font.glyphs||typeof font.glyphs!=='object'||Array.isArray(font.glyphs))throw Error('В файле нет таблицы букв glyphs');
 for(const g of Object.values(font.glyphs)){
  if(!g||!Array.isArray(g.strokes)||g.strokes.some(s=>!Array.isArray(s)||s.some(p=>!Array.isArray(p)||p.length!==2||!p.every(Number.isFinite))))throw Error('Неверные координаты штрихов');
  for(const key of ['in_point','out_point'])if(g[key]!=null&&(!Array.isArray(g[key])||g[key].length!==2||!g[key].every(Number.isFinite)))throw Error('Неверные координаты точки');
  for(const key of ['join_in','join_out'])if(g[key]!=null){for(const p of [g[key].point,g[key].handle].filter(p=>p!==undefined))if(!Array.isArray(p)||p.length!==2||!p.every(Number.isFinite))throw Error('Неверная точка связки');}
 }
 if(!replaceOK())return;
 let id=freshId();
 if(typeof font.id==='string' && /^[\w-]+$/.test(font.id)){
   const r=await fetch('/api/fonts/'+encodeURIComponent(font.id));
   if(r.ok){const existing=await r.json();if(existing.is_user && confirm('Этот почерк уже есть в приложении. Открыть для обновления существующего? Отмена — открыть отдельную копию.'))id=font.id;}
   else if(r.status===404)id=font.id;
 }
 install({...font,id,name:String(font.name||file.name.replace(/\.(json|plotfont)$/i,'')),is_user:true});
 }catch(e){alert('Не удалось открыть почерк: '+e.message);}};
document.getElementById('creator-download').onclick=()=>{
 b.syncInheritedVariants();const font=JSON.parse(JSON.stringify(b.fontData));font.name=document.getElementById('custom-font-name').value.trim()||font.name;
 const url=URL.createObjectURL(new Blob([JSON.stringify(font,null,2)],{type:'application/json;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=(font.name||'Почерк').replace(/[<>:"/\\|?*\x00-\x1f]/g,'_')+'.json';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
