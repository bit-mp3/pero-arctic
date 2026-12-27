/* Deliberate, reviewable word edits. No automatic document uploads or substitutions. */
(() => {
  'use strict';
  const token=/\p{L}[\p{L}\p{M}]*(?:[’'-]\p{L}[\p{L}\p{M}]*)*/gu;
  const word=/^\p{L}[\p{L}\p{M}]*(?:[’'-]\p{L}[\p{L}\p{M}]*)*$/u;
  const valid=s=>s.length<=72&&word.test(s);
  function words(text,from,to,model) {
    const blocked=model.protectedRanges(text);
    const exclusions=[];
    const links=/(?:https?|ftps?|file):\/\/\S+|www\.\S+|(?<!\S)[^\s@]+@[^\s@]+|!?\[[^\]\n]{0,800}\]\([^)\n]*\)(?:\{[^}\n]*\})?|\\[a-zA-Z]+(?:\{[^}\n]*\})*|[A-Za-z]:[\\/]\S+/giu;
    for(const item of text.matchAll(links)) exclusions.push([item.index,item.index+item[0].length]);
    let cursor=0;
    const out=[];
    const map=model.lineMap(text);
    for(const item of text.matchAll(token)) {
      const a=item.index,value=item[0],b=a+value.length;
      if(a>=to)break;
      if(a<from||b>to||value.length>72||blocked(a,b))continue;
      while(cursor<exclusions.length&&exclusions[cursor][1]<=a)cursor++;
      if(cursor<exclusions.length&&exclusions[cursor][0]<b)continue;
      if(/[\d_@\\/]/.test(text[a-1]||'')||/[\d_@\\/]/.test(text[b]||''))continue;
      out.push({a,b,value,row:map.row(a)});
    }
    return out;
  }

  function build(text,styles,items,model) {
    const changes=[];
    for(const [item,value] of items) {
      if(!valid(value)||item.value!==text.slice(item.a,item.b))throw Error('Stale edit');
      if(value===item.value)continue;
      // Use the narrowest changed part to leave unchanged glyph IDs and styles intact.
      const old=Array.from(item.value),next=Array.from(value);
      let head=0,tail=0;
      while(head<old.length&&head<next.length&&old[head]===next[head])head++;
      while(head+tail<old.length&&head+tail<next.length&&old.at(-tail-1)===next.at(-tail-1))tail++;
      // Keep insertions at word boundaries on the same side of an inline style.
      if(head===old.length)head--;
      else if(tail===old.length)tail--;
      const left=old.slice(0,head).join('').length,right=old.slice(old.length-tail).join('').length;
      changes.push({a:item.a+left,b:item.b-right,value:next.slice(head,next.length-tail).join('')});
    }
    return model.revise(text,styles,changes);
  }

  function languageFor(tag) {
    try {
      const script=new Intl.Locale(tag).maximize().script;
      const name={Cyrl:'Cyrillic',Latn:'Latin',Grek:'Greek',Hebr:'Hebrew',Arab:'Arabic'}[script];
      if(name)return new RegExp('\\p{Script='+name+'}','u');
    }catch{}
    return null;
  }

  function batches(tokens,language) {
    const sets=new Map();
    const filter=language==='mixed'?null:languageFor(language);
    for(const item of tokens) {
      const tag=language==='mixed'?(/\p{Script=Cyrillic}/u.test(item.value)?'ru-RU':
        /\p{Script=Latin}/u.test(item.value)?'en-US':null):language;
      if(!tag||(filter&&!filter.test(item.value)))continue;
      if(!sets.has(tag))sets.set(tag,new Map());
      const set=sets.get(tag);
      if(!set.has(item.value))set.set(item.value,[]);
      set.get(item.value).push(item);
    }
    return sets;
  }

  if(typeof module!=='undefined'&&module.exports){module.exports={words,build,batches};return;}
  if(window.PERO_EMBEDDED_WRITER||window.PERO_TEXT_DRAFT)return;
  const {T,el,select,input,modal,register}=window.arcticTools;

  function open() {
    const editor=window.editor,tools=window.writingTools,model=window.writingModel;
    if(!editor||!tools||!model?.protectedRanges)throw Error(T('Откройте редактор документа.','Open the document editor.'));
    if(!document.querySelector('#main-nav [data-tab="editor"].active'))document.querySelector('#main-nav [data-tab="editor"]')?.click();
    const selection=tools.range(),source=editor.text,documentId=editor.documentId;
    const m=modal('proofreading',T('Проверка правописания','Spelling'));
    if(!m)return;
    const abort=new AbortController();
    m.d.addEventListener('close',()=>abort.abort(),{once:true});
    const chosen=selection.b>selection.a;
    let items=[],issues=[],at=0,page=0,busy=true,invalid=false,started=false;
    const changes=new Map();
    const action=(parent,key,label,fn,cls='')=>{
      const b=el(parent,'button',label,'btn btn-sm btn-tool '+cls);
      b.id='pr-'+key;b.type='button';
      b.onclick=fn;
      return b;
    };
    const settings=el(m.body,'div','','pr-settings');
    settings.classList.toggle('pr-whole',!chosen);
    const scope=select(settings,T('Область проверки','Scope'),chosen?[
      ['selection',T('Выделенный фрагмент','Selection')],['all',T('Весь документ','Whole document')]]:
      [['all',T('Весь документ','Whole document')]],chosen?'selection':'all');
    scope.id='pr-scope';scope.name='scope';
    const language=select(settings,T('Словарь','Dictionary'),[['',T('Загрузка…','Loading…')]]);
    language.id='pr-language';language.name='language';
    const check=action(settings,'check',T('Проверить','Check'),start,'ast-primary');
    const info=el(m.body,'p','','pr-summary');
    info.setAttribute('role','status');
    const stage=el(m.body,'div','','pr-review');
    const index=el(stage,'div','','pr-index');
    const jump=el(index,'select','','pr-jump');
    jump.id='pr-jump';jump.name='occurrence';jump.setAttribute('aria-label',T('Проверяемое слово','Word to review'));
    jump.onchange=()=>show(Number(jump.value));
    const choices=el(index,'div','','pr-list');
    choices.id='pr-list';choices.setAttribute('role','group');choices.setAttribute('aria-label',T('Слова для проверки','Words to review'));
    const pager=el(index,'div','','pr-navigation');
    const before=action(pager,'previous',T('Назад','Back'),()=>show(at-1,true));
    const counter=el(pager,'output');
    const forward=action(pager,'next',T('Дальше','Next'),()=>show(at+1,true));
    const detail=el(stage,'div','','pr-detail');
    const context=el(detail,'p','','pr-context');
    context.id='pr-context';context.setAttribute('aria-live','polite');
    const optionsTitle=el(detail,'h3',T('Варианты замены','Suggestions'));
    const suggestions=el(detail,'div','','pr-suggestions');
    const manual=el(detail,'div','','pr-custom');
    const replace=input(manual,T('Свой вариант','Your correction'),'',{id:'pr-value',name:'correction',
      autocomplete:'off',spellcheck:false,maxLength:72});
    const send=action(manual,'choose',T('Выбрать','Choose'),()=>pick(replace.value.trim()));
    const restore=action(detail,'remove',T('Оставить исходное слово','Keep original word'),()=>pick(null));
    const hint=el(detail,'p',T('Выберите вариант только для этого места. Проверьте остальные слова и примените правки вместе.',
      'Choose a suggestion for this occurrence. Review the other words, then apply your changes together.'),'pr-hint');
    const fallback=el(m.body,'div','','pr-browser');
    const enable=input(fallback,T('Подсветка браузера','Browser spell check'),false,
      {type:'checkbox',name:'spelling',id:'pr-browser-enable',autocomplete:'off'});
    el(fallback,'p',T('Подсветка зависит от настроек браузера и доступных словарей. Если включена облачная проверка, отключите её перед использованием.',
      'Highlighting depends on browser settings and dictionaries. Disable cloud spell checking in the browser before enabling it here.'),'ast-note');
    const browserLabel=el(fallback,'label',T('Копия слов без знаков препинания','Copy of words without punctuation'),'ast-field');
    const copy=el(browserLabel,'textarea');
    copy.id='pr-browser-text';copy.name='words';copy.spellcheck=false;copy.autocomplete='off';copy.rows=4;
    copy.maxLength=2200;
    const warning=el(fallback,'p','','pr-warning');warning.id='pr-warning';
    warning.setAttribute('role','alert');copy.setAttribute('aria-describedby',warning.id);
    el(fallback,'p',T('Исправляйте слова в этом поле вручную или через контекстное меню. Сохраняйте количество слов и их порядок.',
      'Correct a word here by typing or using its context menu. Keep the same word count and order.'),'pr-hint');
    const nav=el(fallback,'div','','pr-navigation');
    const prev=action(nav,'browser-prev',T('Назад','Back'),()=>browserPage(page-1));
    const place=el(nav,'output');
    const next=action(nav,'browser-next',T('Дальше','Next'),()=>browserPage(page+1));
    const close=action(m.footer,'cancel',T('Закрыть','Close'),()=>m.d.close());
    const apply=action(m.footer,'apply',T('Применить','Apply'),finish,'ast-primary');
    const perPage=20;
    stage.hidden=true;fallback.hidden=true;
    function sync(){
      const count=changes.size;
      apply.disabled=busy||invalid||!count;
      scope.disabled=language.disabled=busy||invalid||count>0;
      check.disabled=busy||invalid||count>0||!items.length||language.value==='browser';
      check.hidden=language.value==='browser';
      close.textContent=count?T('Отменить','Cancel'):T('Закрыть','Close');
      apply.textContent=count?T('Применить ','Apply ')+count:T('Применить','Apply');
      m.message(count?T('Исправлений '+count+'. Отмена через Ctrl+Z.',count+' selected. Undo with Ctrl+Z.'):'');
      if(fallback.hidden)return;
      prev.disabled=invalid||page===0;
      next.disabled=invalid||(page+1)*perPage>=items.length;
    }
    function finish(){
      if(busy||invalid||!changes.size)return;
      window.splitWriter?.flush();
      if(editor.text!==source||editor.documentId!==documentId){
        m.message(T('Текст изменился. Откройте проверку заново.','Text changed. Reopen spelling.'),true);return;
      }
      try{
        const result=build(source,editor.realism.paragraph_styles||[],changes,model);
        const a=result.move(selection.a),b=result.move(selection.b);
        tools.commit(result,a,b);
        m.d.close();
      }catch{m.message(T('Не удалось применить правки. Проверьте текст.','Cannot apply corrections. Review the text.'),true);}
    }
    async function request(body){
      const res=await fetch('/api/proofreading',{...(body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{}),
        signal:abort.signal,cache:'no-store'});
      if(!res.ok)throw Error();
      const data=await res.json();
      if(!data.success||data.reason)throw Error();
      return data;
    }
    function update(){
      stage.hidden=true;fallback.hidden=true;
      started=false;issues=[];invalid=false;
      const [a,b]=scope.value==='all'?[0,source.length]:[selection.a,selection.b];
      items=words(source,a,b,model);
      if(!items.length)info.textContent=T('Нет целых слов для проверки. Формулы, код и адреса пропускаются.',
        'No complete words here. Formulas, code and addresses are skipped.');
      else if(language.value==='browser'){
        fallback.hidden=false;
        enable.checked=copy.spellcheck=false;
        info.textContent=T('Проверяйте фрагменты по очереди. Формулы, код и ссылки пропущены.',
          'Review each fragment. Formulas, code and links were skipped.');
        browserPage(0);
      }else info.textContent=T('Проверка по словам в Windows. Формулы, код и ссылки пропускаются. Словарь остаётся без изменений.',
          'Windows checks individual words. Formulas, code and links are skipped. The dictionary is unchanged.');
      sync();
    }
    function validate(){
      send.disabled=!valid(replace.value.trim())||!started;
    }
    function pick(value){
      if(!started||busy||at<0||!issues[at])return;
      if(value!==null&&!valid(value))return;
      const focus=suggestions.contains(document.activeElement)?document.activeElement.id:'';
      const item=issues[at].item;
      if(value===null||value===item.value)changes.delete(item);
      else changes.set(item,value);
      show(at);
      sync();
      if(focus) document.getElementById(focus)?.focus({preventScroll:true});
      else if(value===null) replace.focus({preventScroll:true});
    }
    replace.oninput=validate;
    replace.onkeydown=e=>{
      if(e.key==='Enter'&&!e.isComposing){e.preventDefault();if(!send.disabled)pick(replace.value.trim());}
    };
    function show(i,focus=false){
      if(!issues.length)return;
      at=Math.max(0,Math.min(i,issues.length-1));
      const {item,options}=issues[at];
      const first=Math.max(0,Math.min(issues.length-34,at-16)),last=Math.min(issues.length,first+34);
      choices.replaceChildren();jump.replaceChildren();
      for(let j=first;j<last;j++){
        const token=issues[j].item,fixed=changes.get(token);
        jump.add(new Option((j+1)+'. '+token.value+(fixed?' ('+fixed+')':''),String(j)));
        const b=action(choices,'issue-'+j,'',()=>show(j,true),'pr-item');
        b.setAttribute('aria-current',String(j===at));
        const name=el(b,'span',token.value);
        if(fixed){
          name.classList.add('pr-old');
          el(b,'strong',fixed);
        }else el(b,'small',T('Абз. ','Par. ')+(token.row+1));
      }
      const current=choices.querySelector('button[aria-current=true]');
      jump.value=String(at);
      if(focus)(current.getClientRects().length?current:jump).focus({preventScroll:true});
      const y=current.offsetTop;
      if(y<choices.scrollTop||y+current.offsetHeight>choices.scrollTop+choices.clientHeight)
        choices.scrollTop=Math.max(0,y-choices.clientHeight*.35);
      counter.textContent=(at+1)+' / '+issues.length;
      before.disabled=at===0;forward.disabled=at===issues.length-1;
      const pad=s=>Array.from(s);
      const left=pad(source.slice(Math.max(0,item.a-100),item.a).split('\n').at(-1));
      const right=pad(source.slice(item.b,item.b+100).split('\n')[0]);
      context.replaceChildren((left.length>40?'…':'')+left.slice(-40).join(''));
      el(context,'mark',item.value);
      context.append(right.slice(0,54).join('')+(right.length>54?'…':''));
      optionsTitle.textContent=options.length?T('Варианты замены','Suggestions'):T('Введите свой вариант','Type a correction');
      suggestions.replaceChildren();
      for(const proposal of options){
        const b=action(suggestions,'option-'+suggestions.childElementCount,proposal,()=>pick(proposal));
        b.setAttribute('aria-pressed',String(changes.get(item)===proposal));
      }
      replace.value=changes.get(item)||'';
      restore.hidden=!changes.has(item);
      hint.hidden=!!changes.size;
      validate();
    }
    async function start(){
      if(busy||changes.size||!items.length||language.value==='browser')return;
      const sets=batches(items,language.value);
      const total=Array.from(sets.values()).reduce((acc,set)=>acc+set.size,0);
      if(!total){
        info.textContent=T('Нет слов для выбранного словаря. Выберите другой язык.','No words match this dictionary. Choose another language.');
        return;
      }
      busy=true;stage.hidden=true;issues=[];started=false;sync();
      let count=0;
      try{
        for(const [tag,set] of sets){
          const unique=Array.from(set.keys());
          for(let offset=0;offset<unique.length;){
            if(abort.signal.aborted)return;
            info.textContent=T('Проверяю слова ','Checking words ')+count+' / '+total;
            const slice=unique.slice(offset,offset+1200);
            const data=await request({language:tag,words:slice});
            if(!Number.isInteger(data.checked)||data.checked<1||data.checked>slice.length)throw Error();
            for(const report of data.issues){
              const value=slice[report.index],options=report.suggestions.filter(valid);
              for(const item of set.get(value)||[])issues.push({item,options});
            }
            offset+=data.checked;count+=data.checked;
          }
        }
        if(abort.signal.aborted)return;
        started=true;
        issues.sort((a,b)=>a.item.a-b.item.a);
        stage.hidden=!issues.length;
        info.textContent=issues.length?
          T('Возможных опечаток '+issues.length+'. Разных слов проверено '+total+'.',
            issues.length+' to review. '+total+' unique words checked.'):
          T('Словарь не нашёл опечаток. Разных слов проверено '+total+'.',
            'No spelling issues found. '+total+' unique words checked.');
        if(issues.length)show(0);
      }catch{
        if(abort.signal.aborted)return;
        language.value='browser';update();
        info.textContent=T('Словарь Windows недоступен. Проверьте фрагмент вручную или в браузере.',
          'Windows dictionary unavailable. Review the fragment manually or in your browser.');
      }finally{busy=false;sync();}
    }
    function browserPage(n){
      page=n;
      const from=n*perPage,part=items.slice(from,from+perPage);
      nav.hidden=items.length<=perPage;
      copy.value=part.map(item=>changes.get(item)||item.value).join(' ');
      copy.lang=/\p{Script=Cyrillic}/u.test(copy.value)?'ru':'en';
      copy.spellcheck=enable.checked;
      place.textContent=(from+1)+'…'+(from+part.length)+' / '+items.length;
      warning.hidden=true;invalid=false;copy.setAttribute('aria-invalid','false');sync();
    }
    enable.onchange=()=>{copy.spellcheck=enable.checked;copy.focus();};
    copy.oninput=()=>{
      const part=items.slice(page*perPage,(page+1)*perPage);
      const result=copy.value.trim().split(/\s+/);
      invalid=part.length!==result.length||!result.every(valid);
      warning.hidden=!invalid;copy.setAttribute('aria-invalid',String(invalid));
      warning.textContent=invalid?T('Оставьте по одному слову на каждое исходное. Знаки препинания добавятся сами.',
        'Keep one replacement per word. Punctuation will be preserved.'):'';
      if(!invalid)part.forEach((item,i)=>{
        if(item.value===result[i])changes.delete(item);else changes.set(item,result[i]);
      });
      sync();
    };
    scope.onchange=language.onchange=update;
    async function load(){
      info.textContent=T('Ищу установленные словари Windows…','Looking for Windows dictionaries…');
      sync();
      let tags=[];
      try{tags=(await request()).languages;}catch{}
      if(abort.signal.aborted)return;
      language.replaceChildren();
      const both=tags.includes('ru-RU')&&tags.includes('en-US');
      if(both)language.add(new Option(T('Русский и английский','Russian and English'),'mixed'));
      const names=typeof Intl.DisplayNames==='function'?new Intl.DisplayNames([T('ru','en')],{type:'language'}):null;
      const priority=['ru-RU','en-US','en-GB'];
      for(const tag of tags.sort((a,b)=>(priority.includes(a)?priority.indexOf(a):10)-(priority.includes(b)?priority.indexOf(b):10))){
        let name=tag;
        try{name=names?.of(tag)||tag;}catch{}
        language.add(new Option(name,tag));
      }
      language.add(new Option(T('Вручную или в браузере','Manual or browser check'),'browser'));
      busy=false;update();
      if(!tags.length&&items.length)info.textContent=T('Словари Windows не найдены. Проверьте слова вручную или в браузере.',
        'No Windows dictionaries found. Review words manually or in your browser.');
      if(language.value!=='browser'&&!check.disabled)check.focus();
    }
    load();
  }
  register('spell',0,'Проверка правописания','Spelling','Словари Windows, орфография, исправление опечаток',
    'Windows dictionaries, spell check and typo corrections',open);
  window.arcticSpelling={open};
})();

