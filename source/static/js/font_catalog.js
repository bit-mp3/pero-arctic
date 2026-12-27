/* No external services or system font installation. All specimens use the
   centerlines produced by the same converter as the saved JSON. */
(()=>{
'use strict';
const {T,el,input,select,modal,register,download}=window.arcticTools;
const marks='0123456789.,:;!?…-+*/=()[]{}<>\\|_~^#@&%$№«»"\'€₽';
const maths='°±×÷≠≈≤≥∞Σ∑∫√∂∇∆ΔπθφµΩαβγλρσηω';
function unique(text){
  const found=new Set();
  for(const ch of text.normalize('NFC')){
    if(!/[\s\p{Cc}\p{Cf}\p{Cs}\p{Cn}]/u.test(ch))found.add(ch);
    if(found.size>1024)break;
  }
  return [...found];
}
const example=()=>matchMedia('(max-width:520px)').matches?
  T('Перо 123','Notes 123'):T('Первые записи 123','Morning notes 123');
const language=()=>document.documentElement.lang==='en'?'en':'ru';
const n=v=>v.toLocaleString(language());
function button(root,id,label,fn){
  const b=el(root,'button',label,'btn btn-sm btn-tool');
  b.type='button';b.id='afc-'+id;b.onclick=fn;
  return b;
}
async function request(action,data,signal){
  const res=await fetch('/api/font-catalog',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({action,...data,lang:language()}),signal});
  const result=await res.json();
  if(!res.ok||!result.success)throw Error(result.error||T('Проверьте файлы каталога.','Check the catalog files.'));
  return result;
}

function ink(canvas,glyphs,value,displayWidth){
  // Use only supplied pen strokes. A missing character gets a hollow square
  // rather than a silently substituted glyph from a system font.
  const text=Array.from(value),w=canvas.width;
  const c=canvas.getContext('2d');
  const compact=displayWidth<240;
  const h=compact?152:112;
  const pixel=Math.min(5,Math.max(2,w/displayWidth));
  const limit=compact?14:24;
  const lines=[];
  let lo=0,hi=0,up=20,down=0;
  while(text.length){
    let len=Math.min(limit,text.length);
    if(len<text.length){
      for(let i=len;i>len*.6;i--)if(/\s/u.test(text[i])){len=i;break;}
    }
    let x=0;
    const runs=[];
    for(const ch of text.splice(0,len)){
      if(/\s/u.test(ch)){if(runs.length)x+=9;continue;}
      const g=glyphs[ch];
      runs.push({g,x});
      if(!g){x+=16;hi=Math.max(hi,x);continue;}
      for(const line of g.strokes)for(const p of line){
        lo=Math.min(lo,x+p[0]);hi=Math.max(hi,x+p[0]);up=Math.max(up,p[1]);down=Math.min(down,p[1]);
      }
      x+=g.width+.55;
    }
    if(runs.length)lines.push(runs);
  }
  canvas.height=h*Math.max(1,lines.length);
  const scale=Math.min((w-32)/Math.max(1,hi-lo),(h-24)/(up-down),h/30);
  const base=(h+(up+down)*scale)/2;
  lines.forEach((runs,index)=>{
    c.setTransform(1,0,0,1,0,index*h);
    c.strokeStyle='#d3e2ef';c.lineWidth=1.5;c.beginPath();c.moveTo(6,base);c.lineTo(w-6,base);c.stroke();
    c.translate(16-lo*scale,base);c.scale(scale,-scale);
    c.lineCap=c.lineJoin='round';
    for(const run of runs){
      c.save();c.translate(run.x,0);
      if(run.g){
        c.strokeStyle='#183f78';c.lineWidth=Math.max(.85,pixel/scale);
        c.beginPath();
        for(const path of run.g.strokes){
          if(!path.length)continue;
          c.moveTo(...path[0]);
          for(let i=1;i<path.length;i++)c.lineTo(...path[i]);
          if(path.length===1)c.lineTo(path[0][0]+.12,path[0][1]);
        }
        c.stroke();
      }else{
        c.strokeStyle='#a04724';c.lineWidth=Math.max(.75,pixel/scale);
        c.setLineDash([2,1.4]);c.strokeRect(2,0,10,14);
      }
      c.restore();
    }
  });
}

function license(item){
  if(!item?.license_text)return;
  const m=modal('afc-license-dialog','SIL Open Font License 1.1');
  if(!m)return;
  const src=el(m.body,'div','','afc-source');
  el(src,'strong',T('Исходный шрифт ','Source typeface ')+item.title);
  el(src,'span','google/fonts · '+item.file);
  el(src,'span',T('Версия ','Revision ')+item.revision);
  el(src,'span','SHA-256 · '+item.sha256);
  const full=el(m.body,'pre',item.license_text);
  full.lang='en';full.tabIndex=0;
  button(m.footer,'ofl-download',T('Скачать лицензию','Download license'),()=>{
    download(new Blob([item.license_text],{type:'text/plain;charset=utf-8'}),item.name.replaceAll(' ','-')+'-OFL.txt');
  });
  button(m.footer,'ofl-close',T('Закрыть','Close'),()=>m.d.close());
  m.d.addEventListener('keydown',e=>e.stopPropagation());
}
function alphabetList(){
  const rows=[['both',T('Русский и английский','Russian and English')]];
  const langs=window.peroAlphabets?.languages;
  if(!langs)return rows;
  const names=new Intl.DisplayNames([language()],{type:'language'});
  for(const [code,row] of langs){
    let label=language()==='ru'?row.label:names.of(code)||row.label;
    label=label.slice(0,1).toLocaleUpperCase(language())+label.slice(1);
    rows.push([code,label]);
  }
  return rows;
}
function documentChars(){
  const ed=window.editor;
  if(!ed)return [];
  const text=String(ed.text||'');
  const a=ed.selectionStart,b=ed.selectionEnd;
  if(Number.isInteger(a)&&Number.isInteger(b)&&a!==b)return unique(text.slice(Math.min(a,b),Math.max(a,b)));
  const parts=[text];
  for(const block of ed.codeBlocks||[])if(typeof block?.code_text==='string')parts.push(block.code_text);
  for(const table of ed.tables||[]){
    const rows=table?.cells_data??table?.cells;
    if(!Array.isArray(rows))continue;
    for(const row of rows)if(Array.isArray(row))for(const cell of row){
      if(typeof cell==='string'||typeof cell==='number')parts.push(cell);
      else if(typeof cell?.text==='string')parts.push(cell.text);
    }
  }
  return unique(parts.join(' '));
}

function open(){
  const m=modal('afc-dialog',T('Каталог почерков','Handwriting catalog'));
  if(!m)return;
  const {d,body,footer,message}=m;
  const labels=window.peroAlphabets?.languages;
  const specimens=new WeakMap();
  const observer=new ResizeObserver(entries=>{
    for(const {target,contentRect:{width}} of entries){
      const item=specimens.get(target);
      if(item&&width>0&&item.width!==width){
        item.width=width;
        requestAnimationFrame(()=>{
          if(target.isConnected&&specimens.get(target)===item&&width===item.width)
            ink(target,item.glyphs,item.text,width);
        });
      }
    }
  });
  function specimen(canvas,glyphs,text){
    observer.unobserve(canvas);
    specimens.set(canvas,{glyphs,text});
    observer.observe(canvas);
  }
  let active='',rows=[],current=null,saved=null,locked=false,custom=false;
  let sampleTimer,convertTimer,sampleRequest,convertRequest;
  const selection=el(body,'section','','afc-list');
  const sample=input(selection,T('Пример для всех почерков','Sample for all styles'),example(),
    {type:'text',id:'afc-sample',maxLength:72,placeholder:example()+'…',spellcheck:false});
  const head=el(selection,'div','','afc-hint');
  const listState=el(head,'span',T('Готовим образцы…','Preparing samples…'));
  listState.setAttribute('role','status');
  button(head,'restore',T('Сбросить пример','Reset sample'),()=>{sample.value=example();loadSamples();});
  const cards=el(selection,'div','','afc-cards');
  cards.setAttribute('role','radiogroup');cards.setAttribute('aria-label',T('Почерки каталога','Catalog styles'));
  const config=el(body,'section','','afc-config');
  const source=el(config,'div','','afc-title');
  const name=el(source,'h3',T('Выберите почерк','Select a style'));
  const attribution=el(source,'span');
  const rights=button(config,'license',T('Автор и лицензия OFL','Credits and OFL license'),()=>license(selected()));
  rights.disabled=true;
  const tabs=el(config,'div','','afc-tabs');
  tabs.setAttribute('role','group');tabs.setAttribute('aria-label',T('Состав почерка','Characters to include'));
  const alphaMode=button(tabs,'alphabet-mode',T('Алфавит','Alphabet'),()=>switchMode(false));
  const textMode=button(tabs,'text-mode',T('Из текста','From text'),()=>switchMode(true));
  const byAlpha=el(config,'div','','afc-fields');
  const alphabet=select(byAlpha,T('Язык','Language'),alphabetList(),'both');
  alphabet.id='afc-language';
  const userLanguage=window.fontBuilder?.alphabet?.id;
  if(userLanguage&&labels?.has(userLanguage)&&!['ru','en'].includes(userLanguage))alphabet.value=userLanguage;
  const withMarks=input(byAlpha,T('Цифры и пунктуация','Digits and punctuation'),true,{type:'checkbox',id:'afc-marks'});
  const withMath=input(byAlpha,T('Математические знаки','Math symbols'),false,{type:'checkbox',id:'afc-math'});
  const byText=el(config,'div','','afc-fields');
  const charsBox=el(byText,'label',T('Нужные буквы и знаки','Letters and symbols to include'),'ast-field');
  const customText=el(charsBox,'textarea');customText.id='afc-text';customText.rows=4;
  customText.maxLength=50000;customText.spellcheck=false;customText.placeholder=example()+'…';
  const buttons=el(byText,'div','','afc-buttons');
  button(buttons,'from-sample',T('Из примера','Use sample'),()=>{customText.value=sampleValue();schedule();});
  button(buttons,'from-doc',T('Из документа','Use document'),()=>{
    const letters=documentChars();
    if(!letters.length){message(T('Введите текст на листе или в поле выше.','Enter text on the page or in the field above.'),true);return;}
    if(letters.length>1024){message(T('Выделите фрагмент на листе. В нём должно быть до 1024 разных знаков.',
        'Select part of the document with at most 1024 distinct characters.'),true);return;}
    customText.value=letters.join('');schedule();
  });
  el(byText,'p',T('Берём выделение на листе или весь документ. Повторы и пробелы пропускаем.',
    'Uses the page selection or the whole document. Duplicates and spaces are skipped.'),'afc-note');
  const result=el(config,'div','','afc-result');
  const count=el(result,'strong',T('Подготовка…','Preparing…'));count.id='afc-count';count.setAttribute('role','status');
  const preview=el(result,'canvas');preview.width=620;preview.height=120;
  const missing=el(result,'details');missing.id='afc-missing';missing.hidden=true;
  const missingTitle=el(missing,'summary'),missingText=el(missing,'div');
  el(config,'p',T('Добавится отдельный почерк. Текст на листе и выбранный шрифт сохранятся.',
                   'Adds a separate local style. Your current text and font stay unchanged.'),'afc-note');
  const retry=button(config,'retry',T('Обновить','Refresh'),()=>{loadSamples();schedule();});retry.hidden=true;
  const json=button(footer,'json',T('Скачать JSON','Save JSON'),()=>{
    if(saved)download(new Blob([JSON.stringify(saved,null,2)],{type:'application/json'}),
                      saved.name.replaceAll(' ','-')+'.json');
  });
  const done=button(footer,'close',T('Закрыть','Close'),()=>d.close());
  const add=button(footer,'add',T('Добавить почерк','Add style'),install);
  json.hidden=true;add.disabled=true;add.classList.add('ast-primary');
  for(const f of d.querySelectorAll('input,textarea,select')){f.name=f.id;f.autocomplete='off';}
  const close=d.querySelector('header button');
  d.addEventListener('keydown',e=>e.stopPropagation());
  d.addEventListener('cancel',e=>{if(locked)e.preventDefault();});
  d.addEventListener('close',()=>{
    observer.disconnect();
    clearTimeout(sampleTimer);clearTimeout(convertTimer);
    sampleRequest?.abort();convertRequest?.abort();
  },{once:true});
  const sampleValue=()=>sample.value.trim().normalize('NFC')||example();
  const selected=()=>rows.find(item=>item.id===active);
  const glyphsFor=(code)=>{
    const a=labels?.get(code);
    return a?a.upper+a.lower+(a.punctuation||''):'';
  };
  function chars(){
    if(custom)return unique(customText.value);
    const letters=alphabet.value==='both'?glyphsFor('ru')+glyphsFor('en'):glyphsFor(alphabet.value);
    return unique(letters+(withMarks.checked?marks:'')+(withMath.checked?maths:''));
  }
  function switchMode(useText){
    custom=useText;
    byText.hidden=!custom;byAlpha.hidden=custom;
    alphaMode.setAttribute('aria-pressed',String(!custom));
    textMode.setAttribute('aria-pressed',String(custom));
    if(custom&&!customText.value)customText.value=sampleValue();
    schedule();
  }
  function showSource(){
    const row=selected();rights.disabled=!row?.license_text;
    name.textContent=row?.name||T('Выберите почерк','Select a style');
    attribution.textContent=row?T('Источник · ','Source · ')+row.title:'';
  }
  function drawCards(text){
    const wasFocused=document.activeElement?.name==='afc-style';
    if(!selected()||selected()?.error)active=rows.find(f=>!f.error)?.id||'';
    const oldScroll=cards.scrollTop;
    cards.querySelectorAll('canvas').forEach(canvas=>observer.unobserve(canvas));
    cards.replaceChildren();
    for(const row of rows){
      const label=el(cards,'label','','afc-card');
      const radio=el(label,'input');radio.type='radio';radio.name='afc-style';
      radio.value=row.id;radio.checked=active===row.id;radio.disabled=!!row.error;
      radio.id='afc-style-'+row.id;
      radio.setAttribute('aria-label',row.name+', '+row.title);
      radio.onchange=()=>{if(radio.checked){active=row.id;showSource();schedule();}};
      const caption=el(label,'span','','afc-caption');
      el(caption,'strong',row.name);
      el(caption,'span',row.title);
      if(row.error){
        el(label,'span',T('Проверьте файлы почерка','Check the font files'),'afc-failed');continue;
      }
      const c=el(label,'canvas');c.width=640;c.height=112;
      c.setAttribute('aria-hidden','true');
      specimen(c,row.glyphs,text);
      const lost=unique(text).filter(ch=>!row.glyphs[ch]);
      if(lost.length){
        const note=T('Нет знаков ','Missing ')+lost.join(' ');
        el(label,'span',T('Пропуски ','Missing ')+n(lost.length),'afc-lost').title=note;
        radio.setAttribute('aria-label',row.name+', '+row.title+'. '+note);
      }
    }
    cards.scrollTop=oldScroll;
    if(wasFocused)cards.querySelector(':checked')?.focus({preventScroll:true});
    showSource();
    listState.textContent=rows.some(f=>f.error)?T('Некоторые файлы недоступны.','Some font files are unavailable.'):
      T('Линии пера в масштабе примера','Preview of actual pen paths');
  }
  async function loadSamples(){
    if(!d.open)return;
    clearTimeout(sampleTimer);sampleRequest?.abort();
    const text=sampleValue(),req=sampleRequest=new AbortController();
    cards.setAttribute('aria-busy','true');listState.textContent=T('Готовим образцы…','Preparing samples…');
    try{
      const data=await request('samples',{sample:text},req.signal);
      if(!d.open||req.signal.aborted)return;
      const before=active;
      rows=data.fonts;drawCards(text);
      if(active!==before)schedule();
      if(!active)throw Error(T('Проверьте установку каталога.','Check the catalog installation.'));
    }catch(e){
      if(req.signal.aborted)return;
      listState.textContent=T('Не удалось получить образцы.','Could not load samples.');
      message(e.message,true);retry.hidden=false;
    }finally{
      if(req===sampleRequest)cards.setAttribute('aria-busy','false');
    }
  }
  function schedule(delay=0){
    if(locked)return;
    clearTimeout(convertTimer);convertRequest?.abort();
    current=null;saved=null;add.disabled=true;json.hidden=true;
    missing.hidden=true;preview.hidden=true;retry.hidden=true;
    message();
    const letters=chars();
    if(!letters.length){
      count.textContent=T('Введите буквы или выберите алфавит.','Enter text or choose an alphabet.');return;
    }
    if(letters.length>1024){
      count.textContent=T('Выберите до 1024 разных знаков.','Choose up to 1024 distinct characters.');return;
    }
    count.textContent=T('Подготовка штрихов…','Preparing paths…');
    if(!active)return;
    convertTimer=setTimeout(()=>prepare(letters),delay);
  }
  async function prepare(letters){
    const req=convertRequest=new AbortController();
    result.setAttribute('aria-busy','true');
    try{
      const data=await request('preview',{id:active,characters:letters.join('')},req.signal);
      if(!d.open||req.signal.aborted)return;
      current=data;add.disabled=!data.ticket;
      count.textContent=T('Доступно ','Available ')+n(data.count)+T(' из ',' of ')+n(data.requested);
      const covered=letters.filter(c=>data.glyphs[c]);
      const text=covered.slice(0,16).join('');
      preview.hidden=!text;
      if(text){
        specimen(preview,data.glyphs,text);
        preview.setAttribute('aria-label',T('Первые знаки ','First characters ')+text);
      }
      missing.hidden=!data.missing;
      if(data.missing){
        missing.open=!data.count;
        missingTitle.textContent=T('Пропущенные знаки ','Missing characters ')+n(Array.from(data.missing).length);
        missingText.textContent=Array.from(data.missing).join(' ');
      }
    }catch(e){
      if(req.signal.aborted)return;
      count.textContent=T('Проверьте выбранные знаки.','Check the selected characters.');
      message(e.message,true);retry.hidden=false;
    }finally{
      if(req===convertRequest)result.setAttribute('aria-busy','false');
    }
  }
  async function install(){
    if(!current?.ticket||locked)return;
    locked=true;close.disabled=done.disabled=add.disabled=true;body.inert=true;
    message(T('Добавляем почерк…','Adding style…'));
    try{
      const data=await request('add',{ticket:current.ticket,confirm:true});
      saved=data.font;current=null;
      json.hidden=false;
      if(window.fontManager?.fonts)window.fontManager.fonts[saved.id]=saved;
      const refresh=await Promise.allSettled([
        window.app?.refreshFontList?.(),window.fontManager?.refreshFontList?.(),
        window.fontBuilder?.loadAvailableBaseFonts?.(false)
      ]);
      if(refresh.some(x=>x.status==='rejected')){
        message(saved.name+T(' добавлен. Переоткройте галерею.',' added. Reopen the gallery.'));
      }else message(saved.name+T(' добавлен в галерею.',' added to the gallery.'));
    }catch(e){
      retry.hidden=false;message(e.message,true);
    }finally{
      locked=false;close.disabled=done.disabled=false;body.inert=false;
      if(saved)json.focus({preventScroll:true});
    }
  }
  sample.oninput=()=>{
    sampleRequest?.abort();sampleRequest=null;clearTimeout(sampleTimer);
    cards.setAttribute('aria-busy','true');listState.textContent=T('Готовим образцы…','Preparing samples…');
    sampleTimer=setTimeout(loadSamples,320);
  };
  alphabet.onchange=withMarks.onchange=withMath.onchange=()=>schedule();
  customText.oninput=()=>schedule(280);
  switchMode(false);loadSamples();
}
window.ArcticFontCatalog={open};
register('catalog',1,'Каталог почерков','Handwriting catalog',
  '10 открытых шрифтов, алфавиты и знаки из вашего текста',
  '10 open fonts, alphabets and characters from your document',open);
})();
