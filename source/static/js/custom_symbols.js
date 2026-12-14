(()=>{'use strict';
function parse(value){value=value.trim();const code=/^(?:U\+|0x)([0-9a-f]{1,6})$/i.exec(value);if(code){const n=parseInt(code[1],16);if(n>0x10ffff||(n>=0xd800&&n<=0xdfff))return null;value=String.fromCodePoint(n);}return Array.from(value).length===1&&!/[\s\p{Cc}\p{Cs}\p{Cf}]/u.test(value)?value:null;}
function parseMany(value){const tokens=value.match(/(?:U\+|0x)[0-9a-f]{1,6}|[^\s]/giu)||[];const chars=[...new Set(tokens.map(parse).filter(Boolean))];return chars.slice(0,512);}
window.customSymbolTools={parse,parseMany};
function init(){const b=window.fontBuilder||window.fontStudio;if(!b)return;const tabs=document.querySelector('.glyph-cat-btn')?.parentElement;if(!tabs)return;
const category=document.createElement('button');category.type='button';category.className='glyph-cat-btn';category.dataset.cat='custom';category.textContent='Свои символы';tabs.append(category);
const add=document.createElement('button');add.id='add-unicode-symbol';add.type='button';add.className='btn btn-sm btn-secondary';add.textContent='+ Раздел символов';add.title='Добавить сразу несколько символов Unicode';tabs.after(add);
const sections=document.createElement('div');sections.className='custom-section-tabs';sections.hidden=true;add.after(sections);const known=new Set([...Object.values(b.categories).flatMap(s=>Array.from(s)), ...[...window.peroAlphabets.languages.values()].flatMap(lang=>[...lang.lower,...lang.upper])]);let section='all';
const custom=()=>[...new Set([...(b.fontData.custom_symbols||[]),...Object.keys(b.fontData.glyphs||{}).filter(k=>Array.from(k).length===1&&!known.has(k))])];
function groups(){sections.replaceChildren();for(const [id,label] of [['all','Все свои'],...(b.fontData.custom_symbol_groups||[]).map((g,i)=>[String(i),g.name])]){const btn=document.createElement('button');btn.type='button';btn.textContent=label;btn.setAttribute('aria-selected',String(section===id));btn.onclick=()=>{section=id;show();};sections.append(btn);}sections.hidden=b.currentCategory!=='custom';}
const original=b.renderGlyphGrid.bind(b);b.renderGlyphGrid=function(...args){b.categories.custom=(section==='all'?custom():b.fontData.custom_symbol_groups?.[Number(section)]?.symbols||custom()).join('');groups();return original(...args);};
function show(ch){b.syncInheritedVariants?.();document.querySelectorAll('.glyph-cat-btn').forEach(el=>el.classList.toggle('active',el===category));b.currentCategory='custom';b.renderGlyphGrid();if(ch)b.selectChar(ch,1);}category.onclick=()=>{section='all';show(custom()[0]);};
function addSection(chars, name, selected) {
  b.syncInheritedVariants?.();
  b.fontData.custom_symbols = [...new Set([...(b.fontData.custom_symbols || []), ...chars])];
  const groups = b.fontData.custom_symbol_groups || (b.fontData.custom_symbol_groups = []);
  let group = groups.find(item => item.name === name);
  if (!group) {
    group = {name, symbols: []};
    groups.push(group);
  }
  group.symbols = [...new Set([...group.symbols, ...chars])];
  for (const ch of chars) {
    if (!b.fontData.glyphs[ch]) b.fontData.glyphs[ch] = {width: 12, strokes: [], connections_enabled: false};
  }
  section = String(groups.indexOf(group));
  b.isDirty = true;
  show(selected);
}
b.openMissingSymbols = (characters, selected) => {
  const chars = characters.filter(ch => parse(ch) === ch);
  if (!chars.includes(selected)) return false;
  addSection(chars, 'Недостающие символы', selected);
  b.setStatus?.('Нарисуйте недостающие символы и сохраните почерк.');
  return true;
};
const dialog=document.createElement('dialog');dialog.className='builder-dialog';dialog.setAttribute('aria-labelledby','custom-symbol-title');dialog.innerHTML='<h2 id="custom-symbol-title">Свой раздел символов</h2><p>Вставьте все нужные знаки или коды U+XXXX. Повторы и пробелы пропускаются; можно добавить до 512 символов за раз.</p><label>Название раздела<input id="custom-symbol-name" maxlength="60" value="Мои символы"></label><label>Символы<textarea id="custom-symbol-input" placeholder="° ± ∑ ∆ ∅ ⌀ Ω U+2208"></textarea></label><p id="custom-symbol-preview" role="status"></p><div class="dialog-actions"><button type="button" class="btn" id="custom-symbol-cancel">Отмена</button><button type="button" class="btn btn-primary" id="custom-symbol-apply" disabled>Добавить символы</button></div>';document.body.append(dialog);
const sectionName=dialog.querySelector('#custom-symbol-name');
let nameEdited=false;
sectionName.addEventListener('input',()=>{nameEdited=true;});
const updateDefaultName=()=>{if(!nameEdited)sectionName.value=window.peroT?.('Мои символы')??'Мои символы';};
window.addEventListener('pero-language-change', updateDefaultName);
updateDefaultName();
const input=dialog.querySelector('textarea'),apply=dialog.querySelector('#custom-symbol-apply'),preview=dialog.querySelector('[role=status]');input.oninput=()=>{const chars=parseMany(input.value);preview.textContent=chars.length?'Будет добавлено: '+chars.length+' · '+chars.join(' '):'Вставьте видимые символы.';apply.disabled=!chars.length;};dialog.querySelector('#custom-symbol-cancel').onclick=()=>dialog.close();add.onclick=()=>{input.value='';input.oninput();dialog.showModal();input.focus();};
apply.onclick=()=>{const chars=parseMany(input.value),name=sectionName.value.trim()||window.peroT?.('Мои символы')||'Мои символы';if(!chars.length)return;addSection(chars,name,chars[0]);dialog.close();b.setStatus?.('Добавлен раздел «'+name+'»: '+chars.length+' символов. Нарисуйте и сохраните почерк.');};
b.renderGlyphGrid();
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
