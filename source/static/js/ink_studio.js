/* Workshop position rules and disposable specimens from the page renderer. */
(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const tr = (ru, en) => (window.PeroI18n?.code || document.documentElement.lang) === 'en' ? en : ru;
  const copy = v => JSON.parse(JSON.stringify(v));
  const roles = [
    ['start', 'Начало слова', 'Word start'], ['middle', 'Середина', 'Middle'],
    ['end', 'Конец слова', 'Word end'], ['single', 'Отдельно', 'On its own']
  ];
  const el = (type, parent, cls = '', text) => {
    const node = document.createElement(type);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    parent?.append(node);
    return node;
  };
  function button(parent, id, label, action, cls='') {
    const b = el('button', parent, 'ink-action ' + cls, label);
    b.type = 'button';
    if (id) b.id = id;
    b.addEventListener('click', action);
    return b;
  }
  function dialog(id, title) {
    const d = el('dialog', document.body, 'ink-dialog');
    d.id = id;
    d.translate = false;
    d.setAttribute('aria-labelledby',id+'-title');
    const top = el('header',d);
    el('h2',top,'',title).id = id+'-title';
    const close = button(top,'','×',()=>d.close(),'ink-close');
    close.setAttribute('aria-label',tr('Закрыть','Close'));
    const body = el('div', d, 'ink-body');
    const footer = el('footer', d);
    d.addEventListener('close',()=>d.remove(),{once:true});
    return {d,body,footer};
  }

  const drawn = glyph => glyph?.strokes?.some(path=>path?.length);
  function position(chars, i) {
    const word = ch => ch && /^[\p{L}\p{N}]$/u.test(ch);
    if (!word(chars[i])) return 'single';
    let a=i-1, b=i+1;
    while (a>=0 && /^\p{M}$/u.test(chars[a])) a--;
    while (b<chars.length && /^\p{M}$/u.test(chars[b])) b++;
    return word(chars[a]) ? (word(chars[b])?'middle':'end') : (word(chars[b])?'start':'single');
  }
  function previewGlyph(builder, ch, chars, i, fallback) {
    const glyphs=builder.fontData.glyphs, base=glyphs[ch];
    if(!base?.word_positions && !base?.variants?.length && ![base,glyphs[ch+'_v2'],glyphs[ch+'_v3']].some(g=>g?.position||g?.context))return fallback;
    const choices=ArcticGlyphs.candidates(glyphs,ch,position(chars,i),chars[i-1],chars[i+1]);
    return choices.length ? choices[i%choices.length] : fallback;
  }
  function trace(ctx, paths, toX, toY) {
    ctx.strokeStyle = '#184187';
    ctx.lineWidth = 1.65;
    ctx.lineJoin = ctx.lineCap = 'round';
    ctx.beginPath();
    for (const path of paths) {
      if (!path.length) continue;
      ctx.moveTo(toX(path[0][0]),toY(path[0][1]));
      for (const point of path) ctx.lineTo(toX(point[0]),toY(point[1]));
    }
    ctx.stroke();
  }
  function thumbnail(parent, glyph, cap, slot) {
    const item = el('button',parent,'ink-thumb');
    item.type='button';
    item.dataset.form=slot;
    const canvas = el('canvas',item);
    canvas.setAttribute('aria-hidden','true');
    canvas.width=224; canvas.height=144;
    const ctx=canvas.getContext('2d');
    ctx.scale(2,2);
    ctx.fillStyle='#d5dfed';
    ctx.fillRect(0,51,112,1);
    if (drawn(glyph)) {
      const points = glyph.strokes.flat();
      let left=Infinity, right=-Infinity, top=cap, bottom=-cap*.36;
      for (const [x,y] of points) {
        left=Math.min(left,x); right=Math.max(right,x);
        top=Math.max(top,y); bottom=Math.min(bottom,y);
      }
      const scale=Math.min(46/top,18/-bottom,88/Math.max(1,right-left));
      trace(ctx,glyph.strokes,x=>56+(x-(left+right)/2)*scale,y=>51-y*scale);
    } else {
      ctx.fillStyle='#52627a'; ctx.font='12px system-ui'; ctx.textAlign='center';
      ctx.fillText(tr('Пусто','Empty'),56,38);
    }
    const note = glyph?._inheritsFirst ? tr(' (копия)',' (copy)') : '';
    el('span', item, '', tr('Вариант ','Variant ')+slot+note);
    return item;
  }
  function openPositions() {
    const b = window.fontBuilder || window.fontStudio;
    if (!b?.fontData?.glyphs || byId('ink-positions')) return;
    b.syncInheritedVariants?.();
    const ch=b.currentChar, glyphs=b.fontData.glyphs, base=glyphs[ch];
    const {d,body,footer}=dialog('ink-positions', tr('Варианты буквы «'+ch+'»','Variants for “'+ch+'”'));
    const forms=ArcticGlyphs.entries(glyphs,ch), total=forms.length;
    const active=new Set(forms.flatMap((form,i)=>drawn(form)?[i+1]:[]));
    let selected=b.currentVariant;
    const top=el('div',body,'ink-form-bar');
    const prev=button(top,'ink-forms-prev','‹',()=>show(selected-3));
    prev.setAttribute('aria-label',tr('Предыдущие три варианта','Previous three variants'));
    const jump=el('select',top); jump.id='ink-forms-jump';
    jump.setAttribute('aria-label',tr('Выбрать вариант для редактирования','Select variant to edit'));
    for(let i=1;i<=total;i++)jump.add(new Option(tr('Вариант '+i+' из '+total,'Variant '+i+' of '+total),i));
    jump.onchange=()=>show(+jump.value);
    const next=button(top,'ink-forms-next','›',()=>show(selected+3));
    next.setAttribute('aria-label',tr('Следующие три варианта','Next three variants'));
    const add=button(top,'ink-forms-add',tr('+ Вариант','+ Variant'),()=>{
      if(ch!==b.currentChar||glyphs!==b.fontData.glyphs)return d.close();
      commit();
      d.close();
      const empty=forms.findIndex((g,i)=>i>0&&(!drawn(g)||g?._inheritsFirst));
      if(empty>0)b.selectVariant(empty+1);
      else ArcticGlyphs.add(b,true);
    });
    add.disabled=total>=ArcticGlyphs.limit&&forms.every((g,i)=>i===0||(drawn(g)&&!g._inheritsFirst));
    const cards=el('div',body,'ink-thumbs');
    const contextual=el('details',body,'ink-conditions');
    const legend=el('summary',contextual);
    const controls=el('div',contextual,'ink-context-grid');
    const cond={};
    for(const [key,ru,en] of [['position','В слове','In a word'],['before','После знака','After'],['after','Перед знаком','Before']]){
      const label=el('label',controls,'',tr(ru,en));
      const f=cond[key]=el(key==='position'?'select':'input',label); f.id='ink-context-'+key;
      if(key==='position'){
        for(const [code,a,b] of [['any','Любое место','Anywhere'],['initial','В начале','Start'],['medial','В середине','Middle'],['final','В конце','End'],['isolated','Отдельно','On its own']])f.add(new Option(tr(a,b),code));
      }else{
        f.placeholder=tr('Любой','Any');
        f.autocomplete='off';
      }
      f.addEventListener('input',e=>{if(!e.isComposing)changes.set(selected,readConditions());});
      f.addEventListener('compositionend',()=>changes.set(selected,readConditions()));
    }
    const changes=new Map();
    function readConditions(){
      for(const field of [cond.before,cond.after])field.value=Array.from(field.value)[0]||'';
      return {position:cond.position.value,context:{before:cond.before.value,after:cond.after.value}};
    }
    el('p',contextual,'ink-note',tr('Автоматический выбор учитывает соседние буквы. Назначения ниже важнее этих условий.','Automatic selection uses the neighbouring letters. Assignments below take priority.'));
    el('h3',body,'ink-assign',tr('Позиция в слове','Word position'));
    const fields = el('div',body,'ink-roles');
    const inputs = {};
    for (const [key,ru,en] of roles) {
      const label=el('label',fields,'',tr(ru,en));
      const select=inputs[key]=el('select',label);
      select.name=select.id='ink-role-'+key;
      select.add(new Option(tr('Автоматически','Automatic'),'0'));
      for (let i=1;i<=total;i++) {
        const o=new Option(tr('Вариант ','Variant ')+i,String(i));
        o.disabled=!active.has(i);
        select.add(o);
      }
      select.value=String(base?.word_positions?.[key]||0);
    }
    el('p',body,'ink-note',active.size ?
       tr('Автоматический режим чередует доступные варианты. Выбранные позиции сохранятся с этой буквой в почерке.',
          'Automatic mode alternates the available variants. Position choices are saved with this letter in your handwriting.') :
       tr('Сначала нарисуйте хотя бы один вариант этой буквы.','Draw at least one variant of this letter first.'));
    button(footer,'ink-positions-reset',tr('Всё авто','All automatic'),()=>{
      for (const input of Object.values(inputs)) input.value='0';
    },'ink-reset');
    button(footer,'',tr('Отмена','Cancel'),()=>d.close());
    function commit(){
      const value = Object.fromEntries(roles.map(([key])=>[key,Number(inputs[key].value)||0]));
      const g = glyphs[ch] ||= {width:12,strokes:[]};
      const different=roles.some(([k])=>Number(g.word_positions?.[k]||0)!==value[k]);
      if(!different&&!changes.size)return;
      if (b.currentVariant===1 || changes.has(b.currentVariant)) b.saveUndo?.();
      for(const [slot,c] of changes){
        const form=forms[slot-1]; if(!form)continue;
        if(c.position==='any')delete form.position;
        else form.position=c.position;
        if(c.context.before||c.context.after)form.context=c.context;
        else delete form.context;
        form._inheritsFirst=false;
      }
      if (Object.values(value).some(Boolean)) g.word_positions=value;
      else delete g.word_positions;
      b.isDirty=true;
      b.renderTestPreview();
    }
    const apply=button(footer,'ink-positions-apply',tr('Применить','Apply'),async()=>{
      if(ch!==b.currentChar || glyphs!==b.fontData.glyphs)return d.close();
      commit();
      if(selected!==b.currentVariant)b.selectVariant(selected);
      d.close();
      await b.checkpointAutosave?.();
    },'ink-primary');
    function show(n){
      selected=Math.max(1,Math.min(n,total));
      jump.value=String(selected);
      const first=1+3*Math.floor((selected-1)/3);
      prev.disabled=first<=1;next.disabled=first+2>=total;
      cards.replaceChildren();
      for(let j=first;j<=Math.min(first+2,total);j++){
        const item=thumbnail(cards,forms[j-1],b.fontData.cap_height||20,j);
        item.setAttribute('aria-pressed',String(selected===j));
        item.onclick=()=>{show(j);cards.querySelector('[aria-pressed=true]').focus();};
      }
      const c=changes.get(selected)||forms[selected-1];
      legend.textContent=tr('Автовыбор варианта '+selected,'Automatic selection for variant '+selected);
      cond.position.value=c?.position||'any';
      cond.before.value=c?.context?.before||'';
      cond.after.value=c?.context?.after||'';
      for(const f of Object.values(cond))f.disabled=!active.has(selected);
      apply.textContent=selected===b.currentVariant?tr('Применить','Apply'):tr('Открыть вариант '+selected,'Open variant '+selected);
    }
    show(selected);
    d.showModal();
    jump.focus();
  }

  function drawSpecimen(canvas, result, original=false, magnify=false) {
    const bounds=result.before_strokes||result.strokes;
    const paths=original?bounds:result.strokes;
    let left=0, right=0, low=Infinity, high=-Infinity;
    for (const path of bounds) for (const [x,y] of path) {
      left=Math.min(left,x); right=Math.max(right,x); low=Math.min(low,y); high=Math.max(high,y);
    }
    if (!Number.isFinite(low)) {low=0;high=5;}
    // Keep pixels per millimetre constant. Shrinking to fit would hide size changes.
    const available=canvas.parentElement.clientWidth;
    const scale=Math.min(5,Math.max(2.6,available/130))*(magnify?3:1);
    const width=Math.max(available,Math.ceil((right-left)*scale)+26);
    const height=Math.min(12000,Math.max(80,Math.ceil((high-low)*scale)+32));
    const density=Math.min(2,window.devicePixelRatio || 1);
    canvas.width=Math.ceil(width*density); canvas.height=Math.ceil(height*density);
    canvas.style.width=width+'px'; canvas.style.height=height+'px';
    const ctx=canvas.getContext('2d');
    ctx.scale(density,density);
    const yOf=y=>(y-low)*scale+Math.max(16,(height-(high-low)*scale)*.5);
    ctx.fillStyle='#c9d8e9';
    for (const y of result.baselines) ctx.fillRect(0,Math.round(yOf(y)),width,1);
    trace(ctx,paths,x=>(x-left)*scale+12,yOf);
  }

  function wordBreakControls(body,ed,current){
    const section=el('details',body,'ink-cjk');section.id='ink-cjk';
    const title=el('summary',section);
    const help=el('p',section,'ink-note',tr(
      'Сохраняйте названия и термины целиком, если они помещаются в строку. Введите по одному на строку. Упрощённое и традиционное написание можно указать отдельно.',
      'Keep names and terms together when they fit on a line. Enter one per line. Include both simplified and traditional spellings if needed.'));
    help.id='ink-cjk-help';
    const label=el('label',section,'',tr('Слова этого документа','Terms for this document'));
    const field=el('textarea',label);
    field.id=field.name='ink-cjk-terms';field.autocomplete='off';field.spellcheck=false;
    field.rows=4;field.placeholder='北京大学\n北京大學\n简体中文\n繁體中文';
    field.setAttribute('aria-describedby',help.id);
    field.value=Array.isArray(current.cjk_terms)?current.cjk_terms.filter(v=>typeof v==='string').join('\n'):'';
    const actions=el('div',section,'ink-source');
    let segmenter;
    try {
      if(Intl.Segmenter?.supportedLocalesOf(['zh']).length)
        segmenter=new Intl.Segmenter('zh',{granularity:'word'});
    }catch{ /* Manual entry also works without a system language service. */ }
    const terms=()=>[...new Set(field.value.split(/[\s,，、]+/u).filter(Boolean))];
    const update=words=>{
      field.value=words.join('\n');
      field.dispatchEvent(new Event('input',{bubbles:true}));
    };
    const suggest=segmenter&&button(actions,'ink-cjk-suggest',tr('Подобрать из текста','Suggest from text'),()=>{
      const unique=new Set(terms()),before=unique.size;
      const source=String(ed.text||'').replace(/\x60{3}[\s\S]*?\x60{3}|\$\$[\s\S]*?\$\$|\$[^$\n]+\$/g,' ');
      // Segment only Han text in the local browser. Save the suggested
      // spellings in the document so other computers reproduce its breaks.
      collect:for(const run of source.matchAll(/\p{Script=Han}{2,}/gu)){
        for(const {segment,isWordLike} of segmenter.segment(run[0])){
          if(unique.size>=512)break collect;
          if(isWordLike&&Array.from(segment).length>=2&&Array.from(segment).length<=64)unique.add(segment);
        }
      }
      if(unique.size>before)update([...unique]);
      status.textContent=unique.size>before?
        tr('Добавлено из текста ','Added from text ')+(unique.size-before)+
        tr('. Проверьте список перед применением.','. Review the list before applying.'):
        tr('Новых китайских слов в тексте не найдено.','No new Chinese words found in the document.');
    });
    const empty=button(actions,'ink-cjk-clear',tr('Очистить список','Clear terms'),()=>{update([]);field.focus();});
    const status=el('p',section,'ink-note');status.setAttribute('role','status');
    function validate(){
      const values=terms();
      const invalid=values.some(word=>!/^([\p{L}\p{N}\p{M}]){2,64}$/u.test(word)||
        !/[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/u.test(word));
      const issue=values.length>512?tr('Оставьте до 512 слов.','Keep up to 512 terms.'):
        invalid?tr('В каждом слове нужно от 2 до 64 знаков, включая иероглифы, хангыль или японскую азбуку. Уберите пунктуацию.',
                   'Use 2 to 64 characters per term, including Han, Hangul or kana. Remove punctuation.'):'';
      title.textContent=tr('Перенос китайских слов и других текстов CJK','Chinese and other CJK line breaks')+
        (values.length?' · '+values.length:'');
      field.setAttribute('aria-invalid',String(!!issue));
      empty.disabled=!field.value;
      if(suggest)suggest.disabled=!!issue||values.length>=512;
      status.classList.toggle('ink-warning',!!issue);
      status.textContent=issue||tr('Только на этом устройстве. Список сохранится в документе.',
                                   'Processed locally. The list is saved in this document.');
      return issue;
    }
    return {validate,read(){const values=terms();return values.length?{cjk_terms:values}:{};},
            reset(){field.value='';}};
  }

  function sampleEffects(ed) {
    return Object.fromEntries(['spacing_variation','line_waviness','line_curve_up_mm','line_curve_down_mm']
      .map(key=>[key,ed.realism[key]??0]));
  }

  // This form owns only draft values. The open page and print session are never used as a preview buffer.
  function openTrial() {
    const ed=window.editor;
    if(!ed||byId('ink-trial'))return;
    const {d,body,footer}=dialog('ink-trial',tr('Проба почерка','Try handwriting'));
    const controls=el('div',body,'trial-controls');
    const phraseLabel=el('label',controls,'trial-phrase',tr('Пробная фраза','Sample phrase'));
    const phrase=el('input',phraseLabel);
    phrase.id='trial-phrase';phrase.maxLength=100;phrase.autocomplete='off';phrase.spellcheck=false;
    phrase.value=tr('Солнце над рекой, 12 мая','Sunlight on the river, May 12');
    const fields=el('div',controls,'trial-fields');
    const font=el('select',el('label',fields,'',tr('Почерк','Handwriting')));
    font.id='trial-font';
    for (const option of byId('font-select').options) if(option.value) font.add(option.cloneNode(true));
    const base={font:ed.fontId,size:ed.fontSize,angle:ed.humanize.slant_degrees??0,
                space:Math.round((ed.realism.spacing_variation??0)*3000)/100};
    const field=(id,title,min,max,step)=>{
      const input=el('input',el('label',fields,'',title));
      Object.assign(input,{id:'trial-'+id,type:'number',min,step,required:true});
      if(max!==null)input.max=max;
      return input;
    };
    const size=field('size',tr('Размер, мм','Size, mm'),4,22,0.5);
    const angle=field('angle',tr('Наклон, °','Slant, °'),-45,45,'any');
    const space=field('space',tr('Разброс пробелов, %','Space variation, %'),0,null,'any');
    const sheets=el('div',body,'trial-sheets');
    function paper(id,title) {
      const row=el('section',sheets,'trial-row');
      const heading=el('div',row,'trial-caption');
      el('strong',heading,'',title);
      const info=el('span',heading);
      const box=el('div',row,'ink-preview');
      box.tabIndex=0;
      const canvas=el('canvas',box);
      canvas.id=id;
      canvas.setAttribute('role','img');canvas.setAttribute('aria-label',title);
      return {box,canvas,info};
    }
    const before=paper('trial-before',tr('Сейчас на листе','On the page'));
    const after=paper('trial-after',tr('Проба','Preview'));
    const status=el('p',sheets,'ink-note');
    status.setAttribute('role','status');
    const reset=button(footer,'trial-reset',tr('Вернуть как на листе','Reset to current'),restore,'ink-reset');
    button(footer,'trial-cancel',tr('Отмена','Cancel'),()=>d.close());
    const apply=button(footer,'trial-apply',tr('Применить к документу','Apply to document'),()=>{
      if(apply.disabled||!result)return;
      const next=read();
      ed.history?.push(tr('Изменение почерка','Change handwriting'));
      ed.fontId=next.font;ed.fontSize=next.size;
      ed.humanize.slant_degrees=next.angle;
      if(next.space!==base.space)ed.realism.spacing_variation=next.space/30;
      ed.syncHandwritingControls?.();
      ed.triggerRecompile();
      d.close();
    },'ink-primary');
    const description=tr('Пробная фраза не попадёт в документ.','The sample phrase stays out of your document.');
    const read=()=>({font:font.value,size:size.valueAsNumber,angle:angle.valueAsNumber,space:space.valueAsNumber});
    const describe=v=>[Array.from(font.options).find(o=>o.value===v.font)?.text||v.font,
        v.size+tr(' мм',' mm'),v.angle+'°',v.space+'%'].join(' · ');
    const same=v=>Object.keys(base).every(k=>base[k]===v[k]);
    const pitch=ed.gridSettings?.writeOnLines&&ed.gridType!=='none'?ed.rulingStepMm():0;
    function guidance(preview){
      if(preview.missing.length)return tr('Нет символов ','Missing characters ')+preview.missing.join(' ');
      if(pitch&&preview.baselines.length===1){
        let low=Infinity,high=-Infinity;
        for(const stroke of preview.strokes)for(const [,y] of stroke){
          low=Math.min(low,y);high=Math.max(high,y);
        }
        if(high-low>pitch){
          const mm=value=>Number(value.toFixed(2)).toLocaleString(document.documentElement.lang);
          return tr(`Штрихи по высоте занимают ${mm(high-low)} мм при шаге ${mm(pitch)} мм. Строки могут пересечься. Уменьшите размер или увеличьте шаг в разделе «Разметка».`,
                    `Ink spans ${mm(high-low)} mm with a row pitch of ${mm(pitch)} mm. Lines may overlap. Reduce the size or increase row pitch in Layout.`);
        }
      }
      return description;
    }
    let revision=0, timer, request, result, baseline, lastPhrase;
    async function specimen(v,text,signal) {
      const response=await fetch('/api/document/ink-sample',{
        method:'POST',headers:{'Content-Type':'application/json'},signal,
        body:JSON.stringify({font_id:v.font,size:v.size,text,
          humanize:{...ed.humanize,slant_degrees:v.angle},
          effects:{...sampleEffects(ed),spacing_variation:v.space===base.space?ed.realism.spacing_variation:v.space/30},
          ink_studio:ed.realism.ink_studio,layout_seed:ed.realism.layout_seed,
          variant_cycle:ed.realism.variant_cycle,guide_step:pitch})
      });
      const data=await response.json();
      if(!response.ok||!data.success)throw Error('sample');
      return data;
    }
    function redraw(){
      if(!d.open)return;
      if(baseline)drawSpecimen(before.canvas,baseline);
      if(result)drawSpecimen(after.canvas,result);
    }
    function restore(){
      font.value=base.font;size.value=base.size;angle.value=base.angle;space.value=base.space;
      schedule();
    }
    function schedule(){
      const token=++revision, next=read(), text=phrase.value.trim();
      clearTimeout(timer);request?.abort();
      result=null;apply.disabled=true;reset.disabled=same(next);
      before.info.textContent=describe(base);after.info.textContent='';
      if(lastPhrase!==text){baseline=null;before.canvas.width=1;}
      after.canvas.width=1;
      sheets.setAttribute('aria-busy','false');
      if(!text){status.textContent=tr('Введите пробную фразу.','Enter a sample phrase.');return;}
      if(!next.font||[size,angle,space].some(n=>!n.checkValidity())){
        status.textContent=tr('Проверьте размер, наклон и разброс пробелов.','Check size, slant and space variation.');return;
      }
      if(next.font!==base.font&&ed.realism.ink_studio?.mix?.some(f=>f.font_id===next.font)){
        status.textContent=tr('Этот почерк уже участвует в смешивании. Выберите другой.','Already used in the handwriting mix. Choose another style.');return;
      }
      after.info.textContent=describe(next);
      sheets.setAttribute('aria-busy','true');
      status.textContent=tr('Рисую образец…','Drawing sample…');
      timer=setTimeout(async()=>{
        request=new AbortController();
        const signal=request.signal;
        try{
          const current=baseline||await specimen(base,text,signal);
          const preview=same(next)?current:await specimen(next,text,signal);
          if(token!==revision||!d.open)return;
          baseline=current;lastPhrase=text;result=preview;
          redraw();
          status.textContent=guidance(preview);
          apply.disabled=same(next)||!preview.strokes.length;
        }catch(e){
          if(token===revision&&e.name!=='AbortError')status.textContent=tr('Не удалось показать образец. Измените фразу и повторите.','Preview unavailable. Edit the phrase to retry.');
        }finally{
          if(token===revision)sheets.setAttribute('aria-busy','false');
        }
      },120);
    }
    controls.addEventListener('input',schedule);
    const observer=new ResizeObserver(redraw);
    observer.observe(sheets);
    d.addEventListener('close',()=>{revision++;clearTimeout(timer);request?.abort();observer.disconnect();},{once:true});
    d.showModal();restore();phrase.select();
  }

  function openStudio() {
    const ed=window.editor;
    if (!ed || byId('ink-studio')) return;
    const {d,body,footer}=dialog('ink-studio',tr('Почерк на листе','Handwriting on the page'));
    const current=copy(ed.realism.ink_studio||{});
    const fonts=[...byId('font-select').options].filter(o=>o.value).map(o=>({id:o.value,name:o.textContent}));
    const fontName=id=>fonts.find(f=>f.id===id)?.name || id;
    const primary=ed.fontId;
    const specimen=el('div',body,'ink-specimen');
    const label=el('label',specimen,'ink-example',tr('Образец','Sample'));
    const sample=el('input',label);
    sample.type='text'; sample.name='ink-sample'; sample.id='ink-sample'; sample.maxLength=100;
    sample.autocomplete='off'; sample.spellcheck=false;
    sample.value=tr('Ищи щенка в роще. Ink 12345','Ink in a notebook. Hand 12345');
    const preview=el('div',specimen,'ink-preview');
    preview.tabIndex=0;
    const canvas=el('canvas',preview);
    canvas.setAttribute('aria-label',tr('Образец выбранных почерков','Handwriting sample'));
    canvas.setAttribute('role','img');
    const note=el('p',specimen,'ink-note');
    note.setAttribute('role','status');
    const finish=el('details',body,'ink-finish');
    finish.id='ink-finish';
    const finishTitle=el('summary',finish);
    el('span',finishTitle,'',tr('Короткие хвосты и разрывы','Short tails and gaps'));
    finishTitle.append(' ');
    const state=el('span',finishTitle,'ink-finish-state');
    const section=el('div',finish,'ink-finish-grid');
    const finishHelp=el('p',finish,'ink-note',tr(
      'Кириллица и латиница. Убираются свободные хвосты у некоторых строчных букв. Соединяются близкие штрихи одной буквы. Точки, диакритика, цифры и формулы сохраняются. Ноль отключает соответствующую правку.',
      'Latin and Cyrillic only. Removes short, free tails on selected lowercase letters and joins nearby strokes within a letter. Keeps dots, accents, numbers and formulas. Set either effect to zero to turn it off.'));
    finishHelp.id='ink-finish-help';
    const finishWarning=el('p',finish,'ink-warning');
    finishWarning.setAttribute('role','alert');finishWarning.hidden=true;
    const compare=el('div',specimen,'ink-compare');
    compare.hidden=true;
    const comparison=el('div',compare,'ink-compare-options');
    comparison.setAttribute('role','group');
    comparison.setAttribute('aria-label',tr('Сравнить штрихи','Compare strokes'));
    let before=false,zoom=false;
    const oldInk=button(comparison,'ink-before',tr('До','Before'),()=>{before=true;redraw();});
    const newInk=button(comparison,'ink-after',tr('После','After'),()=>{before=false;redraw();});
    const zoomInk=button(compare,'ink-zoom','×3',()=>{zoom=!zoom;redraw();});
    zoomInk.setAttribute('aria-label',tr('Увеличить образец втрое','Enlarge sample three times'));
    const changeCount=el('span',compare,'ink-changes');
    changeCount.setAttribute('role','status');
    function redraw(){
      oldInk.setAttribute('aria-pressed',String(before));
      newInk.setAttribute('aria-pressed',String(!before));
      zoomInk.setAttribute('aria-pressed',String(zoom));
      if(lastSpecimen&&d.open) drawSpecimen(canvas,lastSpecimen,before,zoom);
    }
    const grid=el('div',body,'ink-grid');
    const sizes=el('fieldset',grid);
    el('legend',sizes,'',tr('Размер букв, %','Character size, %'));
    const sizeRows=el('div',sizes,'ink-sizes');
    const shape=el('fieldset',grid);
    el('legend',shape,'',tr('Разброс формы, %','Shape variation, %'));
    const inputs={};
    function numeric(parent,id,value,min=0,max=100) {
      const n=el('input',parent);
      n.type='number'; n.inputMode='numeric'; n.autocomplete='off'; n.min=min; n.max=max; n.step='1';
      n.id=id; n.name=id; n.value=String(value);
      return n;
    }
    const finishFields={};
    for(const [key,ru,en,initial,max] of [
      ['tail_chance','Убирать хвосты, %','Remove tails, %',0,100],
      ['tail_limit_mm','Длина хвоста до, мм','Max tail, mm',.7,1.5],
      ['stroke_gap_mm','Соединять до, мм','Join gaps up to, mm',0,1]
    ]){
      const row=el('div',section,'ink-level');
      const label=el('label',row,'',tr(ru,en));
      const range=el('input',row);
      range.type='range';range.min='0';range.max=String(max);
      range.id='ink-'+key.replaceAll('_','-')+'-range';label.htmlFor=range.id;
      range.step=max===100?'1':'0.01';range.value=String(current[key]??initial);
      const value=numeric(row,range.id.slice(0,-6),range.value,0,max);
      value.step=range.step;
      if(max!==100)value.inputMode='decimal';
      value.setAttribute('aria-label',label.textContent);
      for(const field of [range,value])field.setAttribute('aria-describedby',finishHelp.id);
      range.oninput=()=>value.value=range.value;
      value.oninput=()=>range.value=value.value;
      finishFields[key]={value,range,initial};
    }
    function finishSettings(){
      const values=Object.fromEntries(Object.entries(finishFields).map(([k,f])=>[k,f.value.valueAsNumber]));
      return values.tail_chance || values.stroke_gap_mm || values.tail_limit_mm!==.7 ? values : {};
    }
    function finishing(){
      const settings=finishSettings();
      return !!(settings.tail_chance&&settings.tail_limit_mm||settings.stroke_gap_mm);
    }
    finish.open=finishing();
    for (const [id,ru,en] of [['cyrillic','Кириллица','Cyrillic'],['latin','Латиница','Latin'],
                             ['digits','Цифры','Digits'],['other','Остальные','Other']]) {
      const row=el('label',sizeRows,'',tr(ru,en));
      inputs[id]=numeric(row,'ink-'+id,current.sizes?.[id]??100,25,300);
    }
    const levels={};
    for (const [id,ru,en] of [['loops','Петли','Loops'],['tails','Хвосты','Tails'],['flow','Живые строки','Line flow']]) {
      const row=el('div',shape,'ink-level');
      const title=el('label',row,'',tr(ru,en));
      const slider=levels[id]=el('input',row);
      slider.type='range'; slider.id='ink-'+id+'-range'; slider.name=slider.id;
      slider.min=0;slider.max=100;slider.step=1;slider.value=String(current[id]||0);
      title.htmlFor=slider.id;
      const n=inputs[id]=numeric(row,'ink-'+id,slider.value);
      n.setAttribute('aria-label',tr(ru,en)+' (%)');
      slider.oninput=()=>n.value=slider.value;
      n.oninput=()=>slider.value=n.value;
    }
    const gs=ed.gridSettings||{};
    const guided=!!gs.writeOnLines&&ed.gridType!=='none';
    const guideStep=guided?ed.rulingStepMm():0;
    const flowNote=el('p',sizes,'ink-note',guided ?
      tr('«Живые строки» меняют наклон, высоту букв и начало строк. При привязке к разметке слова остаются на линии.',
         'Line flow varies slant, letter height and line starts. Words stay on the baseline when snapping is on.'):
      tr('«Живые строки» плавно меняют наклон, высоту букв, начало строк и положение слов по вертикали.',
         'Line flow gently varies slant, letter height, line starts and the vertical placement of words.'));
    flowNote.id='ink-flow-note';
    for (const control of [levels.flow,inputs.flow]) control.setAttribute('aria-describedby',flowNote.id);
    const mix=el('fieldset',body,'ink-mix');
    el('legend',mix,'',tr('Смешивание почерков','Mix handwriting'));
    const source=el('div',mix,'ink-source');
    const main=el('span',source);
    const add=button(source,'ink-mix-add',tr('Добавить почерк','Add handwriting'),()=>appendRow());
    const rows=el('div',mix,'ink-mix-rows');
    const warning=el('p',mix,'ink-warning');
    warning.setAttribute('role','alert');
    warning.hidden=true;
    el('p',mix,'ink-note',tr('Проценты задают долю букв в тексте. Если буквы нет в выбранном почерке, используется доступный вариант.',
                           'Percentages set the share of letters in text. Missing letters fall back to another available handwriting.'));
    const breaks=wordBreakControls(body,ed,current);
    const sources=[];
    let next=0,waiting,controller,revision=0,lastSpecimen;
    const available=()=>fonts.filter(f=>f.id!==primary&&!sources.some(s=>s.font.value===f.id));
    function appendRow(item) {
      const name=item?.font_id||available()[0]?.id;
      if (!name) return;
      const row=el('div',rows,'ink-mix-row');
      const font=el('select',row);
      font.id='ink-mix-font-'+(++next);font.name=font.id;
      font.setAttribute('aria-label',tr('Дополнительный почерк ','Additional handwriting ')+next);
      for (const f of fonts.filter(f=>f.id!==primary)) font.add(new Option(f.name,f.id));
      if (![...font.options].some(o=>o.value===name))
        font.add(new Option(name+tr(' (недоступен)',' (unavailable)'),name));
      font.value=name;
      const percent=el('label',row);
      const left=Math.max(0,100-sources.reduce((sum,s)=>sum+(Number(s.amount.value)||0),0));
      const amount=numeric(percent,'ink-mix-percent-'+next,item?.percent??Math.min(25,left));
      amount.setAttribute('aria-label',tr('Доля почерка ','Handwriting share ')+next+' (%)');
      percent.append('%');
      const entry={row,font,amount};sources.push(entry);
      const remove=button(row,'','×',()=>{
        sources.splice(sources.indexOf(entry),1);
        row.remove(); schedule(); add.focus();
      },'ink-remove');
      remove.setAttribute('aria-label',tr('Убрать почерк ','Remove handwriting ')+next);
      if (!item) {schedule();font.focus();}
    }
    for (const item of Array.isArray(current.mix)?current.mix.slice(0,12):[]) appendRow(item);
    const read=()=>({
      sizes:Object.fromEntries(['cyrillic','latin','digits','other'].map(k=>[k,inputs[k].valueAsNumber])),
      loops:inputs.loops.valueAsNumber, tails:inputs.tails.valueAsNumber, flow:inputs.flow.valueAsNumber,
      ...finishSettings(),
      ...breaks.read(),
      mix:sources.map(({font,amount})=>({font_id:font.value,percent:amount.valueAsNumber}))
                  .filter(member=>member.percent>0)
    });
    const reset=button(footer,'ink-reset',tr('Сбросить','Reset'),()=>{
      for (const [k,v] of Object.entries(inputs)) v.value=levels[k]?'0':'100';
      for (const slider of Object.values(levels)) slider.value='0';
      for (const {range,value,initial} of Object.values(finishFields)) range.value=value.value=String(initial);
      sources.length=0;rows.replaceChildren();breaks.reset();schedule();
    },'ink-reset');
    reset.title=tr('Вернуть размер 100% и один почерк','Restore 100% size and one handwriting');
    button(footer,'',tr('Отмена','Cancel'),()=>d.close());
    const apply=button(footer,'ink-apply',tr('Применить к тексту','Apply to text'),()=>{
      if (!valid()) return;
      ed.history?.push(tr('Изменение почерка','Change handwriting'));
      ed.realism.ink_studio=read();
      ed.triggerRecompile();d.close();
    },'ink-primary');
    function valid() {
      const total=sources.reduce((sum,s)=>sum+(Number(s.amount.value)||0),0);
      let problem='',detailProblem='';
      const active=finishing();
      state.textContent=active?tr('Включено','On'):tr('Выкл.','Off');
      state.classList.toggle('is-active',active);
      compare.hidden=!active;
      if (!active) before=zoom=false;
      main.textContent=tr('Основной почерк ','Primary handwriting ')+fontName(primary)+' · '+Math.max(0,100-total)+'%';
      add.disabled=!available().length||sources.length>=12;
      for (const entry of sources) {
        for (const opt of entry.font.options) opt.disabled=sources.some(s=>s!==entry&&s.font.value===opt.value);
        if (entry.font.value===primary||!fonts.some(f=>f.id===entry.font.value))
          problem=tr('Выберите другой почерк вместо недоступного.','Replace the unavailable handwriting.');
      }
      if (total>100) problem=tr('Общая доля почерков не может превышать 100%.','Handwriting shares cannot exceed 100% in total.');
      for (const n of body.querySelectorAll('input[type=number]')) {
        const ok=n.value!==''&&n.validity.valid;
        n.setAttribute('aria-invalid',String(!ok));
        if (!ok) {
          const issue=n.step==='1' ? tr('Введите целое число от '+n.min+' до '+n.max+'.',
                            'Enter a whole number between '+n.min+' and '+n.max+'.') :
            tr('Введите от 0 до '+n.max.replace('.',',')+' мм с точностью до 0,01 мм.',
               'Enter 0 to '+n.max+' mm with up to two decimal places.');
          if(finish.contains(n))detailProblem=issue;
          else problem=issue;
        }
      }
      finishWarning.hidden=!detailProblem;finishWarning.textContent=detailProblem;
      warning.hidden=!problem;warning.textContent=problem;
      const termIssue=breaks.validate();
      apply.disabled=!!problem||!!termIssue||!!detailProblem;
      return !apply.disabled;
    }
    async function render(token) {
      controller=new AbortController();
      try {
        const response=await fetch('/api/document/ink-sample',{
          method:'POST',headers:{'Content-Type':'application/json'},signal:controller.signal,
          body:JSON.stringify({font_id:ed.fontId, size:ed.fontSize, text:sample.value,
            humanize:ed.humanize, effects:sampleEffects(ed), layout_seed:ed.realism.layout_seed,variant_cycle:ed.realism.variant_cycle,
            ink_studio:read(),compare:finishing(),guide_step:guideStep,repeat:inputs.flow.valueAsNumber>0?3:1})
        });
        const data=await response.json();
        if (token!==revision || !d.open) return;
        if (!response.ok||!data.success) throw new Error();
        lastSpecimen=data;
        const {tails=0,joins=0}=data.finish||{};
        changeCount.textContent=tails||joins ?
          tr('Убрано хвостов '+tails+' · Соединений '+joins,'Tails removed '+tails+' · Joins '+joins):
          tr('В образце нет подходящих штрихов.','No eligible strokes in this sample.');
        oldInk.disabled=newInk.disabled=!data.before_strokes;
        if(oldInk.disabled)before=false;
        redraw();
        const counts=Object.entries(data.counts).sort((a,b)=>b[1]-a[1])
          .map(([id,count])=>fontName(id)+' ('+count+')');
        note.textContent=data.missing.length ? tr('Нет символов ','Missing characters ')+data.missing.join(' ') :
          tr('Почерки в образце и число знаков · ','Handwriting and sample character counts · ')+counts.join(', ');
      } catch (error) {
        if (token===revision && error.name!=='AbortError') {
          lastSpecimen=null;canvas.width=1;
          note.textContent=tr('Не удалось показать образец. Измените параметр и повторите.',
                              'Could not render the sample. Change a setting to retry.');
        }
      } finally {
        if (token===revision) preview.setAttribute('aria-busy','false');
      }
    }
    function schedule() {
      const token=++revision;
      clearTimeout(waiting);controller?.abort();
      preview.setAttribute('aria-busy','false');
      changeCount.textContent='';
      oldInk.disabled=newInk.disabled=true;
      before=false;
      if (!valid()) return;
      if (!sample.value.trim()) {
        lastSpecimen=null;canvas.width=1;
        note.textContent=tr('Введите текст образца.','Enter sample text.');
        return;
      }
      preview.setAttribute('aria-busy','true');
      waiting=setTimeout(()=>render(token),110);
    }
    body.addEventListener('input',schedule);
    const observer=new ResizeObserver(()=>{if (lastSpecimen && d.open) redraw();});
    observer.observe(preview);
    d.addEventListener('close',()=>{clearTimeout(waiting);controller?.abort();observer.disconnect();},{once:true});
    d.showModal();schedule();
  }

  function init() {
    const layout=document.querySelector('#tab-font-creator .font-creator-layout');
    if(layout&&!byId('ink-library-toggle')){
      const picker=layout.querySelector('.glyph-picker-sidebar');
      picker.id=picker.id||'ink-picker';
      const toggle=button(layout,'ink-library-toggle','',()=>expand(!layout.hasAttribute('data-library')));
      toggle.translate=false;
      layout.prepend(toggle);
      toggle.setAttribute('aria-controls',picker.id);
      function expand(open){
        layout.toggleAttribute('data-library',open);
        toggle.setAttribute('aria-expanded',String(open));
        toggle.textContent=open?tr('К рисованию буквы','Back to drawing'):tr('Буквы, почерки и сохранение','Letters, handwriting and saving');
      }
      expand(false);
      picker.addEventListener('click',e=>{
        if(e.target.closest('.glyph-tile')&&toggle.offsetWidth) {
          expand(false);
          toggle.focus({preventScroll:true});
          layout.querySelector('.glyph-drawing-container').scrollTop=0;
        }
      });
      layout.addEventListener('keydown',e=>{
        if(e.key==='Escape'&&toggle.offsetWidth&&layout.hasAttribute('data-library')&&!document.querySelector('dialog[open]')){
          expand(false);toggle.focus();
        }
      });
      window.addEventListener('pero-language-change',()=>expand(layout.hasAttribute('data-library')));
    }
    const hint=document.querySelector('.glyph-variant-selector-bar .variant-hint');
    const bar=document.querySelector('.glyph-variant-selector-bar');
    if (bar && !byId('ink-positions-open')) {
      const action=button(bar,'ink-positions-open','',openPositions);
      action.translate=false;action.setAttribute('aria-haspopup','dialog');
      if (hint) hint.replaceWith(action);
    }
    const hand=byId('font-select')?.closest('.sidebar-section');
    if (hand && !byId('ink-studio-open')) {
      const open=button(hand,'ink-studio-open','',openStudio);
      open.translate=false;open.setAttribute('aria-haspopup','dialog');
      hand.querySelector('.accordion-item')?.before(open);
    }
    const b=window.fontBuilder||window.fontStudio;
    if(b && !b.inkFormLabel){
      const render=b.renderGlyphBoard;
      b.renderGlyphBoard=function(...args){
        const result=render.apply(this,args);
        updateLabel(this);
        return result;
      };
      b.inkFormLabel=true;
    }
    updateLabel(b);
    const studio=byId('ink-studio-open');
    if (studio) studio.textContent=tr('Размер, смешивание и живые строки','Size, mixing and line flow');
  }
  function updateLabel(b){
    const btn=byId('ink-positions-open');
    if(!btn)return;
    const g=b?.fontData?.glyphs?.[b.currentChar];
    const n=g?.variants?.length?ArcticGlyphs.entries(b.fontData.glyphs,b.currentChar).length:3;
    const selected=b?.currentVariant||1;
    const title=n>3?tr('Вариант '+selected+' из '+n,'Variant '+selected+' of '+n):tr('Все варианты и позиции','All variants and positions');
    if(btn.textContent!==title)btn.textContent=title;
    btn.classList.toggle('ink-more-active',selected>3);
  }
  window.inkStudio={open:openStudio,openTrial,openPositions,previewGlyph};
  if (document.readyState==='loading') document.addEventListener('DOMContentLoaded',init);
  else init();
  window.addEventListener('pero-language-change',init);
  window.addEventListener('pero:builder-ready',init);
})();
