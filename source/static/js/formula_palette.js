/* Structured math controls. The underlying document remains editable LaTeX. */
(()=>{
'use strict';
const T=(ru,en)=>document.documentElement.lang==='en'?en:ru;
const env=/^\\begin\{(pmatrix|bmatrix|vmatrix|Vmatrix|matrix|Bmatrix|cases|aligned|gathered)\}([\s\S]*)\\end\{\1\}$/;
function unpack(s){
  const m=String(s).trim().match(env);
  if(!m||/\\(begin|end)\s*\{|\\[&]/.test(m[2]))return;
  const cells=m[2].split('\\\\').map(row=>row.split('&').map(v=>v.trim()));
  const count=Math.max(...cells.map(row=>row.length));
  if(!count||count>10||cells.length>14)return;
  return {kind:m[1],cells,count};
}
function pack(kind,rows){
  return '\\begin{'+kind+'}'+rows.map(row=>row.join(' & ')).join(' \\\\ ')+'\\end{'+kind+'}';
}
function el(p,name,txt,cls){
  const a=document.createElement(name);if(cls)a.className=cls;
  if(txt)a.textContent=txt;
  p.append(a);return a;
}
function btn(p,text,key,fn){
  const a=el(p,'button',text,'btn btn-sm btn-secondary');a.type='button';
  a.dataset.structure=key;a.onclick=fn;return a;
}
function choices(s,list,current){
  for(const [key,title] of list)s.add(new Option(title,key));
  s.value=current;
}
function symbols(){
  return [['pmatrix','( )'],['bmatrix','[ ]'],['vmatrix','| |'],['Vmatrix','‖ ‖'],['Bmatrix','{ }'],['matrix',T('Без скобок','Unfenced')]];
}
function warning(items){
  const labels=(items||[]).map(s=>s==='syntax'?T('скобки или разделители','brackets or separators'):s==='limit'?T('сложность формулы','complexity limit'):s);
  return labels.length?T('Проверьте формулу. Не удалось разобрать ','Check the formula. Could not parse ')+labels.join(', ')+'.':'';
}
function structured(s){
  const v=window.answerFrames.read(s).body.trim();
  return /\\(?:begin|vec|over(?:left|right)|wide(?:tilde|hat)|binom|overbrace|underbrace|hat|(?:d{1,3}ot)|tilde|check|breve|acute|grave)\b|\\over(?:right|left|leftright)arrow/.test(v);
}
function display(node,latex){
  if(!structured(latex))return false;
  const v=window.answerFrames.read(latex),grid=unpack(v.body);
  node.replaceChildren();
  if(grid){
    const row=el(node,'div','','af-linear');
    const marks=symbols().find(a=>a[0]===grid.kind)?.[1]?.split(' ')||[];
    const system=['aligned','cases','gathered'].includes(grid.kind);
    const side=system?[grid.kind==='cases'?'{':'','']:grid.kind==='matrix'?['','']:marks;
    const left=el(row,'span',side[0]),table=el(row,'span','','af-preview-grid');
    const right=el(row,'span',side[1]);
    left.style.fontSize=right.style.fontSize=Math.min(5,grid.cells.length*1.1)+'em';
    table.style.gridTemplateColumns='repeat('+grid.count+',max-content)';
    for(const cells of grid.cells){
      for(let j=0;j<grid.count;j++)el(table,'span',cells[j]||' ');
    }
    if(v.key)row.dataset.wrap=v.key;
  }else{
    const code=el(node,'code',v.body,'af-literal');
    code.dir='ltr';
  }
  return true;
}
function edit(kind,get,set,focus){
  if(document.getElementById('af-structure-dialog'))return;
  const original=get(),body=window.answerFrames.read(original);
  const old=unpack(body.body),vector=kind==='vector',system=kind==='system';
  const intitle=system?T('Система уравнений','System of equations'):vector?T('Вектор и знак над буквой','Vector and accents'):T('Матрица','Matrix');
  const dialog=el(document.body,'dialog','','af-structure');
  dialog.translate=false;dialog.id='af-structure-dialog';dialog.setAttribute('aria-labelledby','af-block-title');
  const top=el(dialog,'header');
  el(top,'h2',intitle).id='af-block-title';
  const close=btn(top,'×','close',()=>dialog.close());
  close.setAttribute('aria-label',T('Закрыть','Close'));
  const box=el(dialog,'section'),fields=el(box,'div','','af-dimensions');
  function select(key,label,opts,initial){
    const field=el(fields,'label',label);
    const input=el(field,'select');input.id='af-'+key;choices(input,opts,String(initial));return input;
  }
  const opts=vector?[
    ['vec',T('Вектор','Vector')+'  →'],['overrightarrow','AB  →'],['overleftarrow','AB  ←'],['overleftrightarrow','AB  ↔'],
    ['hat','x̂'],['tilde','x̃'],['dot','ẋ'],['ddot','ẍ'],['check','x̌'],['breve','x̆']
  ]:system?[['cases',T('Фигурная скобка','Left brace')],['aligned',T('По знаку равенства','Aligned')],['gathered',T('Одна колонка','One column')]]:symbols();
  const accent=vector?body.body.match(/^\\(vec|overrightarrow|overleftarrow|overleftrightarrow|hat|tilde|dot|ddot|check|breve)\{([^{}]*)\}$/):null;
  const existing=old&&opts.some(([tag])=>tag===old.kind);
  const style=select('kind',T('Вид','Style'),opts,accent?.[1]||(existing?old.kind:opts[0][0]));
  const nums=n=>Array.from({length:n},(_,i)=>[i+1,String(i+1)]);
  const rows=vector?null:select('rows',T('Строки','Rows'),nums(14),existing?old.cells.length:2);
  const cols=vector?null:select('cols',T('Столбцы','Columns'),nums(10),existing?old.count:2);
  const form=document.getElementById('formula-latex-input');
  const textBox=focus.closest('dialog')?.querySelector('textarea')||form;
  const hasSelection=textBox&&textBox.value===original&&textBox.getClientRects().length&&textBox.selectionEnd>textBox.selectionStart;
  const initial=hasSelection?original.slice(textBox.selectionStart,textBox.selectionEnd):body.body;
  const entries=vector?[[accent?.[2]||(initial.length<=20&&initial.trim()?initial:'a')]]:
    existing?old.cells.map(row=>row.slice()):system?[['x + y','= 5'],['x - y','= 1']]:[['1','2'],['3','4']];
  el(box,'p',vector?T('Впишите букву или выражение. Длинная стрелка охватит всю запись.','Type a symbol or expression. The long arrow spans the entire entry.'):
    T('Заполните ячейки или вставьте сюда диапазон из таблицы. Tab переводит к следующей ячейке.','Enter cells or paste a spreadsheet range here. Use Tab to move between cells.'),'af-sub');
  const pane=el(box,'div','','af-cells-pane'),grid=el(pane,'div','','af-input-grid');
  const preview=el(box,'div','','af-result');
  preview.setAttribute('role','img');preview.setAttribute('aria-label',T('Как напишет перо','Pen preview'));
  const hint=el(box,'output','','af-alert');hint.setAttribute('aria-live','polite');
  const footer=el(dialog,'footer');
  const mode=el(footer,'select');mode.setAttribute('aria-label',T('Положение вставки','Insert position'));mode.id='af-position';
  choices(mode,[['replace',hasSelection?T('Вместо выделенного','Replace selection'):T('Вместо выражения','Replace expression')],
    ['append',T('В конце','At the end')],['prepend',T('В начале','At the beginning')]],'replace');
  const accept=btn(footer,T('Вставить','Insert'),'apply',commit);accept.classList.add('btn-primary');accept.id='af-accept';
  let task,generation=0,ready='';
  function value(){
    if(vector)return '\\'+style.value+'{'+entries[0][0].trim()+'}';
    return pack(style.value,Array.from({length:+rows.value},(_,i)=>Array.from({length:+cols.value},(_,j)=>entries[i]?.[j]?.trim()||'')));
  }
  function commit(){
    if(!ready||ready!==value())return;
    const next=mode.value==='replace'&&hasSelection?
      original.slice(0,textBox.selectionStart)+ready+original.slice(textBox.selectionEnd):
      window.answerFrames.apply(body.key,mode.value==='replace'?ready:mode.value==='prepend'?ready+' '+body.body:body.body+' '+ready);
    dialog.close();
    set(next,body.key);
  }
  function refresh(){
    clearTimeout(task);accept.disabled=true;ready='';
    const current=value(),rev=++generation;
    hint.textContent='';
    if(![...grid.querySelectorAll('input')].some(s=>s.value.trim())){
      preview.replaceChildren();hint.textContent=T('Введите значение.','Enter a value.');return;
    }
    if(!vector&&[...grid.querySelectorAll('input')].some(s=>/(?:&|\\\\|\\(?:begin|end)\s*\{)/.test(s.value))){
      preview.replaceChildren();hint.textContent=T('Разделите значения по ячейкам. Разделители добавятся автоматически.','Put values in separate cells. Separators are automatic.');return;
    }
    preview.setAttribute('aria-busy','true');
    task=setTimeout(async()=>{
      try{
        const res=await fetch('/api/render-formula',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({latex:current,font_id:window.editor?.fontId,glyph_size_mm:window.editor?.fontSize||5,with_svg:true})});
        const data=await res.json();
        if(rev!==generation||!dialog.open)return;
        if(!res.ok||!data.success||!data.svg)throw Error(data.error||T('Проверьте значения.','Check your entries.'));
        const img=new Image();
        img.alt=T('Рукописная формула','Handwritten formula');
        img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(data.svg);
        preview.replaceChildren(img);
        hint.textContent=warning(data.warnings);
        if(!hint.textContent){ready=current;accept.disabled=false;}
      }catch(e){if(rev===generation){preview.replaceChildren();hint.textContent=e.message;}}
      finally{if(rev===generation)preview.removeAttribute('aria-busy');}
    },100);
  }

  function draw(){
    const n=rows?+rows.value:1;
    if(system){
      cols.parentNode.hidden=true;
      cols.value=style.value==='gathered'?'1':'2';
    }
    const m=cols?+cols.value:1;
    grid.style.setProperty('--ac',m);grid.replaceChildren();
    for(let i=0;i<n;i++){
      const values=entries[i]||(entries[i]=[]);
      for(let j=0;j<m;j++){
        const f=el(grid,'input');
        f.value=values[j]||'';f.placeholder=vector?'a':system&&!j?'x':'0';
        f.maxLength=384;f.autocomplete='off';f.spellcheck=false;f.dir='ltr';
        f.setAttribute('aria-label',vector?T('Выражение','Expression'):T('Строка '+(i+1)+', столбец '+(j+1),'Row '+(i+1)+', column '+(j+1)));
        f.oninput=()=>{values[j]=f.value;refresh();};
        f.onfocus=()=>f.select();
        f.onkeydown=e=>{
          const next=e.key==='ArrowDown'?i+1:e.key==='ArrowUp'?i-1:null;
          if(next!==null&&next>=0&&next<n){e.preventDefault();grid.children[next*m+j]?.focus();}
          if(e.key==='Enter'&&e.ctrlKey&&!accept.disabled){e.preventDefault();commit();}
        };
        if(vector)continue;
        f.onpaste=e=>{
          const s=e.clipboardData?.getData('text/plain')?.replace(/\r\n?/g,'\n').replace(/\n+$/,'');
          if(!s||!/\t|\n/.test(s))return;
          e.preventDefault();e.stopPropagation();
          const clip=s.split('\n').map(r=>r.split('\t'));
          const width=Math.max(...clip.map(r=>r.length));
          if(i+clip.length>14||j+width>(system?m:10)||clip.some(a=>a.some(x=>x.length>384))){
            hint.textContent=T('Диапазон не помещается. Вставьте меньшую часть.','This range does not fit. Paste a smaller section.');return;
          }
          for(const [a,row] of clip.entries()){
            const dest=entries[i+a]||(entries[i+a]=[]);
            row.forEach((v,b)=>dest[j+b]=v);
          }
          rows.value=String(Math.max(n,i+clip.length));cols.value=String(Math.max(m,j+width));draw();
          grid.children[i*(+cols.value)+j]?.focus();
        };
      }
    }
    refresh();
  }
  for(const s of [style,rows,cols])if(s)s.onchange=draw;
  dialog.addEventListener('close',()=>{generation++;clearTimeout(task);dialog.remove();focus.focus({preventScroll:true});},{once:true});
  draw();dialog.showModal();grid.firstElementChild?.focus();
}
function mount(parent,get,set){
  const opts=[['matrix','Матрица','Matrix'],['system','Система','System'],['vector','Вектор','Vector']];
  const group=el(parent,'span','','af-blocks');
  for(const [key,ru,en] of opts){
    const b=btn(group,T(ru,en),key,()=>edit(key,get,set,b));
    b.setAttribute('aria-haspopup','dialog');
  }
  return ()=>opts.forEach(([,ru,en],i)=>{
    const text=T(ru,en);
    if(group.children[i].textContent!==text)group.children[i].textContent=text;
  });
}
function guard(stats){
  if(!stats?.formula_warnings?.length)return true;
  const raw=stats.formula_warnings.slice(0,4).map(f=>warning(f.items)+'\n'+f.expression.slice(0,100));
  return confirm(raw.join('\n\n')+'\n\n'+T('На бумаге формула может выглядеть иначе. Продолжить печать?','The plotted formula may look different. Continue printing?'));
}
window.formulaPalette=Object.freeze({mount,display,structured,unpack,pack,warning,guard});
})();
