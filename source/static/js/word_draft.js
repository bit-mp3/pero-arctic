/* Word copies are opt-in. A successful project save is the only update signal. */
(() => {
  'use strict';
  const {T,el,input,modal,register,download}=window.arcticTools;
  let active=null, timer=0, busy=false, again=false, view=null, lastMessage=()=>'', failed=false;
  const title=()=>T('Копия для Word','Word copy');
  const nativeTitle=()=>T('Преобразовать поддерживаемые формулы в уравнения Word',
    'Convert supported formulas to Word equations');
  const messages={
    reflow:()=>T('Word пересчитает переносы. Таблицы с привязкой к абзацам останутся в тексте. Остальные объекты идут после текста страницы.',
      'Word reflows text. Anchored tables stay between paragraphs. Other objects follow the text on each page.'),
    raster:()=>T('Графики и штрихи вставлены как изображения. Выражения графиков сохранены текстом.',
      'Plots and strokes are pictures. Graph expressions are also included as text.'),
    graph:()=>T('Часть графиков представлена только выражениями.', 'Some graphs could only be included as expressions.'),
    guide:()=>T('Вспомогательные направляющие не включаются.', 'Non-printing guides are omitted.'),
    fit:()=>T('Широкие таблицы и рисунки вписаны в поля Word.', 'Wide tables and pictures were fitted to the Word margins.'),
    cutout:()=>T('Вместо номеров вклеек вставлены сами изображения.', 'Cutout numbers were replaced with the pictures.'),
    original:()=>T('Для рисунков с распознанными подписями использован исходный текст на изображении.',
      'Pictures with recognized labels keep the original text in the picture.'),
    task:()=>T('Блок задачи преобразован в редактируемые абзацы.', 'The problem template was converted to editable paragraphs.'),
    paper:()=>T('Размер бумаги заменён на поддерживаемый Word.', 'The paper size was changed to a supported Word size.'),
    math:()=>T('Сложные формулы остались исходным текстом.', 'Unsupported equations were retained as source text.')
  };
  function project() {
    const s=window.editor.exportProjectState(), out={};
    for (const k of ['documentId','timestamp','pageWidth','pageHeight','marginLeft','marginRight','marginTop','marginBottom',
      'text','fontSize','lineSpacing','problemLayout','tables','formulas','sketches','graphs','code_blocks']) out[k]=s[k];
    out.realism={paragraph_indent:s.realism?.paragraph_indent,paragraph_styles:s.realism?.paragraph_styles};
    out.images=s.images.map(({base64,page,x,y,width,height,photo_caption,cutout,ocrLayer})=>
      ({base64,page,x,y,width,height,photo_caption,cutout,ocr:!!ocrLayer}));
    return out;
  }
  async function request(action,data) {
    const response=await fetch('/api/word-draft/'+action,{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify(data),cache:'no-store',redirect:'error'});
    if (response.ok && action==='export') {
      const stats=JSON.parse(response.headers.get('X-Arctic-Word')||'{}');
      return {file:await response.blob(),stats};
    }
    const result=await response.json().catch(()=>({}));
    if (!response.ok || !result.success) {
      const error=Error(T(result.error,result.error_en)||T('Не удалось создать копию.','Could not create the copy.'));
      error.code=result.code;
      error.localize=()=>T(result.error,result.error_en)||T('Не удалось создать копию.','Could not create the copy.');
      throw error;
    }
    return result;
  }
  function showStatus(text,bad=false) {
    lastMessage=text;failed=bad;
    view?.refresh();
  }
  function queue(delay=650) {
    if (!active) return;
    clearTimeout(timer);
    timer=setTimeout(()=>update(active),delay);
  }
  async function update(copy) {
    if (!copy || copy!==active) return;
    if (busy) {again=true;return;}
    busy=true;
    try {
      if (window.editor?.documentId!==copy.documentId) {
        await request('stop',{token:copy.token});
        if (copy===active) {
          active=null;
          showStatus(()=>T('Другой проект. Обновление прежней копии остановлено.',
            'Project changed. Updates to the previous copy stopped.'));
        }
        return;
      }
      const result=await request('update',{token:copy.token});
      if (copy!==active || result.unchanged) return;
      copy.stats=result.stats;
      const date=new Date();
      showStatus(()=>T('Копия обновлена в ','Copy updated at ')+date.toLocaleTimeString());
    } catch (error) {
      if (copy!==active) return;
      if (error.code==='busy') queue(6000);
      else if (['document','expired','changed'].includes(error.code)) active=null;
      showStatus(error.localize||(()=>error.message),true);
    } finally {
      busy=false;
      if (again) {again=false;queue();}
    }
  }
  document.addEventListener('project-save-status',event=>{
    if (active && event.detail==='saved') queue();
  });

  function excerpt(root,data) {
    el(root,'h3',T('Фрагмент документа','Document excerpt'));
    const paper=el(root,'div','','wd-paper');
    const text=data.text||data.problemLayout?.intro||'';
    const rows=text ? text.split('\n',9) : [];
    rows.slice(0,7).forEach((line,i)=>{
      const style=data.realism?.paragraph_styles?.[i];
      const p=el(paper,'div'), visible=line.slice(0,180)||'\u00a0';
      let prev=0;
      for (const run of Array.isArray(style?.inline_runs)?style.inline_runs.slice(0,180):[]) {
        if (!Number.isInteger(run?.start)||!Number.isInteger(run?.end)) continue;
        const from=Math.max(run.start,prev),to=Math.min(visible.length,run.end);
        if (to<=from) continue;
        p.append(visible.slice(prev,from));
        const span=el(p,'span',visible.slice(from,to));
        if (run.bold) span.style.fontWeight='bold';
        if (run.italic) span.style.fontStyle='italic';
        if (run.wavy) {
          span.style.textDecoration='underline wavy';
          span.style.textUnderlineOffset='.16em';
          if(run.strike){
            const label=span.textContent;span.textContent='';
            el(span,'span',label).style.textDecoration='line-through';
          }
        } else if (run.underline || run.strike) span.style.textDecoration=[run.underline?'underline':'',run.strike?'line-through':''].join(' ');
        if (Number.isFinite(run.scale)) span.style.fontSize=Math.max(.5,Math.min(2.5,run.scale))+'em';
        prev=to;
      }
      p.append(visible.slice(prev));
      if (['center','right','left','justify'].includes(style?.align)) p.style.textAlign=style.align;
      if ((style?.first_line_indent??data.realism?.paragraph_indent)>0) p.style.textIndent='1em';
      if (style?.quote_line) {p.style.borderInlineStart='2px solid currentColor';p.style.paddingInlineStart='.8em';}
    });
    tableExcerpt(paper,data.tables?.[0]);
    if (data.formulas?.[0]?.latex) el(paper,'div',String(data.formulas[0].latex).slice(0,160),'wd-equation');
    if (data.code_blocks?.[0]?.code_text) el(paper,'pre',String(data.code_blocks[0].code_text).slice(0,160));
    const image=data.images?.[0]?.base64;
    if (typeof image==='string' && image.length<2500000 && /^data:image\/(?:png|jpe?g|gif|webp);base64,/i.test(image)) {
      const sample=el(paper,'img');
      sample.alt=T('Первый рисунок','First picture');
      sample.src=image;
    }
    if (!paper.childElementCount) el(paper,'p',data.sketches?.length||data.graphs?.length ?
      T('Графика будет вставлена как рисунок.','Graphics will be inserted as pictures.') :
      T('Здесь появится текст документа.','Document text appears here.'));
    const counts=el(root,'div','','wd-counts');
    for (const [label,total] of [[T('Символы','Characters'),text.length],[T('Таблицы','Tables'),data.tables?.length],
      [T('Рисунки','Pictures'),(data.images?.length||0)+(data.sketches?.length||0)+(data.graphs?.length||0)]]) {
      const item=el(counts,'span',label);
      el(item,'strong',(total||0).toLocaleString());
    }
  }
  function tableExcerpt(paper,first) {
    if (!first) return;
    const grid=el(paper,'table');
    grid.setAttribute('aria-label',T('Фрагмент таблицы','Table excerpt'));
    for (let r=0;r<Math.min(4,first.rows);r++) {
      const row=el(grid,'tr');
      for (let c=0;c<Math.min(6,first.cols);c++) {
        const merge=first.merges?.find(a=>a.r<=r && r<a.r+a.rows && a.c<=c && c<a.c+a.cols);
        if (merge && (merge.r!==r || merge.c!==c)) continue;
        const cell=el(row,'td',String(first.cells_data?.[r]?.[c]??'').slice(0,30)||' ');
        if (merge) {cell.rowSpan=Math.min(4-r,merge.rows);cell.colSpan=Math.min(6-c,merge.cols);}
      }
    }
  }
  function open() {
    const m=modal('word-draft',title());
    if (!m) return;
    const {d,body,footer,message}=m;
    const initial=project();
    let pending=false;
    const panes=el(body,'div','','ast-panes');
    excerpt(el(panes,'section','','wd-source'),initial);
    const panel=el(panes,'section');
    el(panel,'h3',T('Редактируемый DOCX','Editable DOCX'));
    el(panel,'p',T('Текст и ячейки можно править в Word. Почерк заменится печатным шрифтом. Для точного вида листа используйте PDF.',
      'Edit text and cells in Word. A typeface replaces handwriting. Use PDF to preserve exact page appearance.'));
    const native=input(panel,nativeTitle(),active?.native??true,{id:'wd-native',type:'checkbox'});
    const hint=el(panel,'p','','wd-muted');
    const auto=el(panel,'div','','wd-auto');
    el(auto,'h3',T('Автокопия на компьютере','Local automatic copy'));
    el(auto,'p',T('После сохранения проекта Arctic обновит draft.docx в новой папке профиля. Режим сбросится после закрытия приложения.',
      'After saving this project, Arctic updates draft.docx in a new profile folder. Closing the app turns this off.'));
    const consent=input(auto,T('Обновлять только этот проект в текущем сеансе','Update only this project for this session'),false,
      {id:'wd-consent',type:'checkbox'});
    const path=input(auto,T('Файл на компьютере','Local file'),'',{id:'wd-path',readOnly:true});
    path.onclick=()=>path.select();
    const actions=el(auto,'div','','ast-row');
    const toggle=el(actions,'button','','btn btn-sm btn-tool');
    toggle.type='button';toggle.id='wd-toggle';
    const retry=el(actions,'button',T('Обновить','Update now'),'btn btn-sm btn-tool');
    retry.type='button';retry.id='wd-retry';
    const state=el(auto,'output','','wd-muted');
    state.setAttribute('aria-live','polite');
    const report=el(body,'div','','wd-report');
    report.setAttribute('aria-live','polite');
    const openFile=el(footer,'button',T('Открыть DOCX','Open DOCX'),'btn btn-sm btn-tool');
    openFile.type='button';openFile.id='wd-open';
    openFile.onclick=()=>{
      if(pending)return;
      const picker=document.createElement('input');
      picker.type='file';picker.accept='.docx';
      picker.onchange=()=>{
        const file=picker.files?.[0];
        if(!file||!d.open||pending)return;
        d.close();window.arcticImport.receive(file);
      };
      picker.click();
    };
    const save=el(footer,'button',T('Скачать DOCX','Download DOCX'),'btn btn-sm btn-tool ast-primary');
    save.type='button';save.id='wd-download';
    function describe(stats) {
      report.replaceChildren();
      const flags=stats?.flags || [];
      if (stats) {
        const entries=[[T('Таблицы','Tables'),stats.tables],[T('Рисунки','Pictures'),stats.pictures],
          [T('Уравнения Word','Word equations'),stats.equations],[T('Формулы текстом','Source formulas'),stats.source]];
        el(report,'strong',entries.filter(([,n])=>n).map(([k,n])=>k+' '+n).join(' · '));
      }
      for (const flag of flags) if(messages[flag]) el(report,'div',messages[flag]());
      report.hidden=!report.textContent;
    }
    function refresh() {
      if (!d.open) return;
      const enabled=!!active;
      consent.parentElement.hidden=enabled;
      path.parentElement.hidden=!enabled;
      path.value=active?.path||'';
      toggle.textContent=enabled?T('Остановить','Stop updating'):T('Создать автокопию','Start automatic copy');
      toggle.disabled=pending||(!enabled&&!consent.checked);
      retry.hidden=!enabled||!failed;
      retry.disabled=pending;
      native.disabled=pending||enabled;
      hint.textContent=native.checked?T('Сложные выражения останутся текстом.','Unsupported expressions remain editable source text.'):
        T('Все формулы останутся исходным текстом.','All equations keep their source notation.');
      save.disabled=pending;
      openFile.disabled=pending;
      state.textContent=lastMessage();
      state.classList.toggle('wd-error',failed);
      if (active?.stats) describe(active.stats);
    }
    async function run(task) {
      if (pending) return;
      pending=true;refresh();
      message(T('Готовлю копию...','Preparing copy...'));
      try {await task();}
      catch(error) {if (d.open) message(error.message,true);}
      finally {pending=false;refresh();}
    }
    view={refresh};
    d.addEventListener('close',()=>{if(view?.refresh===refresh)view=null;},{once:true});
    native.onchange=consent.onchange=refresh;
    save.onclick=()=>run(async()=>{
      const result=await request('export',{project:project(),native:native.checked});
      download(result.file,'Arctic.docx');
      message(T('Файл подготовлен. ','File prepared. ')+Math.ceil(result.file.size/1024)+T(' КБ',' KB'));
      describe(result.stats);
    });
    toggle.onclick=()=>run(async()=>{
      if (active) {
        const old=active;active=null;again=false;clearTimeout(timer);
        await request('stop',{token:old.token});
        showStatus(()=>T('Обновление остановлено. Файл сохранён.','Updates stopped. The file was retained.'));
      } else {
        if (!consent.checked) return;
        const data=project();
        const result=await request('start',{project:data,native:native.checked,confirmed:true});
        active={...result,documentId:data.documentId,native:native.checked};
        showStatus(()=>T('Копия создана. Обновления включены.','Copy created. Updates enabled.'));
      }
      consent.checked=false;
      message('');
    });
    retry.onclick=()=>update(active);
    describe({flags:[...(initial.tables.length||initial.images.length||initial.graphs.length||initial.sketches.length?['reflow']:[]),
      ...(initial.sketches.length||initial.graphs.length?['raster']:[])]});
    refresh();
    save.focus();
  }
  window.WordDraft={open,tableExcerpt};
  register('word',5,'Копия для Word','Word copy','Открыть, скачать DOCX или создать автокопию','Open, download or automatically save DOCX',open);
})();

