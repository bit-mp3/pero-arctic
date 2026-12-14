(()=>{
function removeBlankRows(text, styles, caret, range) {
 const remaining = [], paragraphStyles = [];
 const rows = text.split('\n');
 let offset = 0, removed = 0, beforeCaret = 0;
 for (let index = 0; index < rows.length; index++) {
  const row = rows[index];
  const end = offset + row.length;
  const hasBreak = index < rows.length - 1;
  const next = end + Number(hasBreak);
  const empty = !row.trim() && !/[\f\u2028\u2029]/.test(row);
  if (empty && next > offset && offset >= range.start && end <= range.end) {
   removed++;
   beforeCaret += Math.max(0, Math.min(caret, next) - offset);
  } else {
   remaining.push(row + (hasBreak ? '\n' : ''));
   paragraphStyles.push(styles[index] || {});
  }
  offset = next;
 }
 return {text: remaining.join(''), paragraphStyles: styles.length ? paragraphStyles : [], caret: caret - beforeCaret, removed};
}

function pageTextRange(editor, text) {
 const lines = editor.documentLines.filter(line => line.page === editor.activePageIdx);
 if (!lines.length) return null;
 const {char_start: first} = lines[0];
 const {char_end: last} = lines[lines.length - 1];
 if (!Number.isInteger(first) || !Number.isInteger(last) || first > last || last > text.length) return null;
 if (!editor.realism.compact_lines) return {start: first, end: last};

 // Auto spacing can hide blank paragraphs. Assign those after the final
 // visible line to this page until the next nonblank paragraph.
 const hidden = text.slice(last).match(/^[ \t\r\u00a0]*(?:\n[ \t\r\u00a0]*)*/)[0];
 return {start: editor.activePageIdx === 0 ? 0 : first, end: last + hidden.length};
}

function addBlankLineControl(editor, toolbar) {
 const open = document.createElement('button');
 open.id = 'remove-blank-lines';
 open.type = 'button';
 open.className = 'btn btn-sm btn-tool command-compact';
 open.textContent = 'Убрать пустые строки';
 open.setAttribute('aria-haspopup', 'dialog');
 toolbar.append(open);
 open.onclick = () => {
  const {dialog, button, paragraph} = window.documentTools;
  const view = dialog('Убрать пустые строки');
  view.d.setAttribute('aria-label', 'Убрать пустые строки');
  paragraph(view.body, 'Переносы между строками с текстом сохраняются.');
  const status = paragraph(view.body, '');
  status.setAttribute('role', 'status');
  const choices = document.createElement('div');
  choices.className = 'tools-options';
  view.body.append(choices);
  let busy = false;
  const apply = async (onlyPage) => {
   if (busy) return;
   busy = true;
   try {
    if (onlyPage && !await editor.flushCompilation()) throw Error('Не удалось определить строки на этой странице.');
    if (!view.d.open) return;
    const text = editor.text || '';
    const range = onlyPage ? pageTextRange(editor, text) : {start: 0, end: text.length};
    const result = range && removeBlankRows(text, editor.realism.paragraph_styles || [], editor.caretIndex ?? 0, range);
    if (!result?.removed) {
     status.textContent = 'Пустых строк здесь нет.';
     return;
    }
    editor.history.pushText();
    editor.history.applyText(result);
    status.textContent = 'Удалено пустых строк: ' + result.removed + '. Можно отменить через Ctrl+Z.';
    choices.remove();
    close.focus();
   } finally {
    busy = false;
   }
  };
  button(choices, 'remove-blank-page', 'На этой странице', () => apply(true));
  button(choices, 'remove-blank-document', 'Во всём документе', () => apply(false));
  const close = button(view.footer, 'remove-blank-close', 'Закрыть', () => view.d.close());
 };
}

function init(){const ed=window.editor,bar=document.getElementById('paragraph-toolbar'),slider=document.getElementById('line-spacing');if(!ed||!bar)return;
const label=document.createElement('label');label.style='display:flex;align-items:center;gap:4px;font-size:12px';label.textContent='Интервал:';const input=document.createElement('input');input.id='toolbar-line-spacing';input.type='number';input.min='.5';input.max='80';input.step='.1';input.setAttribute('aria-label','Межстрочный интервал в миллиметрах');input.style='width:56px;padding:4px';label.append(input,document.createTextNode(' мм'));bar.append(label);
const topLabel=document.createElement('label');topLabel.style='display:flex;align-items:center;gap:4px;font-size:12px';topLabel.append(document.createTextNode('Поле сверху: '));const topInput=document.createElement('input');topInput.id='toolbar-page-top-margin';topInput.type='number';topInput.min='0';topInput.step='1';topInput.required=true;topInput.style='width:52px;padding:4px';topInput.setAttribute('aria-label','Верхнее поле листа в миллиметрах');topInput.title='Расстояние от верхнего края листа до начала текста';topLabel.append(topInput,document.createTextNode(' мм'));bar.append(topLabel);
topInput.onchange=async()=>{if(!topInput.checkValidity()){topInput.reportValidity();return;}const value=Number(topInput.value);if(!Number.isFinite(value))return;ed.history.push('Верхнее поле листа');ed.marginTop=value;ed.triggerRecompile();await ed.flushCompilation();ed.updateCaretPosition();await save();};topInput.onkeydown=event=>{if(event.key==='Enter'){event.preventDefault();topInput.blur();}};
const bottomLabel=document.createElement('label');bottomLabel.style='display:flex;align-items:center;gap:4px;font-size:12px';bottomLabel.append(document.createTextNode('Поле снизу: '));const bottomInput=document.createElement('input');bottomInput.id='toolbar-page-bottom-margin';bottomInput.type='number';bottomInput.min='0';bottomInput.step='1';bottomInput.required=true;bottomInput.style='width:52px;padding:4px';bottomInput.setAttribute('aria-label','Нижнее поле листа в миллиметрах');bottomLabel.append(bottomInput,document.createTextNode(' мм'));bar.append(bottomLabel);
bottomInput.onchange=async()=>{if(!bottomInput.checkValidity()){bottomInput.reportValidity();return;}const value=Number(bottomInput.value);if(!Number.isFinite(value))return;ed.history.push('Нижнее поле листа');ed.marginBottom=value;ed.triggerRecompile();await ed.flushCompilation();ed.updateCaretPosition();await save();};bottomInput.onkeydown=event=>{if(event.key==='Enter'){event.preventDefault();bottomInput.blur();}};
const noBottom=document.createElement('button');noBottom.id='toolbar-remove-bottom-margin';noBottom.type='button';noBottom.className='btn btn-sm btn-tool';noBottom.textContent='Убрать нижнее поле';noBottom.onclick=async()=>{bottomInput.value=0;await bottomInput.onchange();};bar.append(noBottom);
const gapLabel=document.createElement('label');gapLabel.style='display:flex;align-items:center;gap:4px;font-size:12px';gapLabel.textContent='Зазор:';const gap=document.createElement('input');gap.id='compact-lines-gap';gap.type='number';gap.min='.2';gap.max='3';gap.step='.1';gap.style='width:48px;padding:4px';gap.setAttribute('aria-label','Минимальный зазор между строками');gapLabel.append(gap,document.createTextNode(' мм'));bar.append(gapLabel);
const button=document.createElement('button');button.id='compact-lines-button';button.type='button';button.className='btn btn-sm btn-tool';button.textContent='Уплотнить строки';button.title='Подобрать интервал по реальным штрихам с учётом хвостов, формул и зазора. При дальнейшем вводе пересчитывается автоматически.';bar.append(button);
addBlankLineControl(ed, bar);
const hint=document.createElement('small');hint.id='compact-lines-status';hint.style='font-size:11px;color:var(--text-muted,#64748b)';bar.append(hint);let busy=false;
slider.min='.5';slider.max='80';slider.step='.1';
function sync(){bottomInput.max=String(Math.max(0,ed.pageHeight-(ed.problemLayout?.enabled?Number(ed.problemLayout.top_margin??5):ed.marginTop)-ed.fontSize));if(document.activeElement!==bottomInput)bottomInput.value=ed.marginBottom;topLabel.style.display=ed.problemLayout?.enabled?'none':'flex';topInput.max=String(Math.max(0,ed.pageHeight-ed.marginBottom-ed.fontSize));if(document.activeElement!==topInput)topInput.value=ed.marginTop;if(document.activeElement!==input)input.value=Number(ed.lineSpacing.toFixed(1));if(document.activeElement!==gap)gap.value=ed.realism.compact_gap_mm??.8;const active=!!ed.realism.compact_lines;button.classList.toggle('active',active);button.setAttribute('aria-pressed',String(active));slider.value=ed.lineSpacing;const old=document.getElementById('line-spacing-val');if(old)old.textContent=ed.lineSpacing.toFixed(1)+' мм';if(!busy)hint.textContent=active?'Автоподбор включён':'';}
async function save(){try{await fetch('/api/project/autosave',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(ed.exportProjectState())});}catch(e){}}
input.onchange=()=>{const v=Number(input.value);if(!Number.isFinite(v)||v<.5||v>80){sync();return;}ed.history.push('Межстрочный интервал');ed.realism.compact_lines=false;ed.lineSpacing=v;ed.triggerRecompile();save();};
slider.addEventListener('input',()=>{ed.realism.compact_lines=false;sync();});
gap.onchange=()=>{const v=Number(gap.value);if(!Number.isFinite(v)||v<.2||v>3){sync();return;}ed.history.push('Зазор между строками');ed.realism.compact_gap_mm=v;ed.triggerRecompile();save();};
button.onclick=async()=>{if(busy)return;ed.history.push('Уплотнение строк');if(ed.realism.compact_lines){ed.realism.compact_lines=false;sync();save();return;}busy=true;button.disabled=true;hint.textContent='Подбираю интервал…';const previous=ed.lineSpacing;ed.realism.compact_lines=true;ed.realism.compact_gap_mm=Number(gap.value)||.8;ed.realism.compact_formula_spacing=previous;ed.realism.compact_seed=1777;
try{if(!await ed.compileDocument())throw Error('Не удалось подобрать интервал');await save();}catch(e){ed.realism.compact_lines=false;ed.lineSpacing=previous;alert(e.message);}finally{busy=false;button.disabled=false;sync();}};
const render=ed.render.bind(ed);ed.render=function(...args){const r=render(...args);sync();return r;};sync();}
if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
