/* AI drafts are isolated until the user explicitly applies a reviewed result. */
(()=>{async function init(){
 while(!window.documentToolsReady)await new Promise(resolve=>setTimeout(resolve,30));
 const ed=window.editor,tools=window.documentTools;
 const parent=document.querySelector('#editor-ribbon .ribbon-top')||document.getElementById('open-text-editor')?.parentElement;
 if(!ed||!parent)return;
 const fields=['fontSize','lineSpacing','marginTop','marginBottom','marginLeft','marginRight'];
 const clone=value=>JSON.parse(JSON.stringify(value));
 function fingerprint(){const state=ed.exportProjectState();delete state.timestamp;delete state.uiSettings;return JSON.stringify(state);}
 const launch=tools.button(parent,'ai-assistant-open','ИИ-помощник',open);
 launch.title='Подготовить конспект из текста или Word и проверить перед применением';
 const textEditor=document.getElementById('open-text-editor');if(textEditor?.parentElement===parent)textEditor.after(launch);
 const style=document.createElement('style');style.textContent=`
 #ai-assistant-dialog{width:min(840px,calc(100vw - 24px))}
 #ai-assistant-dialog .ai-columns{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:20px}
 #ai-assistant-dialog .ai-columns>*{min-width:0}
 #ai-assistant-dialog label{display:flex;flex-direction:column;gap:6px;margin:10px 0 16px;font-size:13px}
 #ai-assistant-dialog :is(input,select,textarea){width:100%;box-sizing:border-box;font:inherit;color:inherit;background:var(--bg-input,var(--bg-panel,#fff));border:1px solid var(--border-color,#bcc7d0);border-radius:6px;padding:10px}
 #ai-assistant-dialog textarea{resize:vertical;line-height:1.5;min-height:80px}
 #ai-assistant-dialog textarea[readonly]{background:var(--bg-secondary,#eef1f5)}
 #ai-assistant-dialog details{border-top:1px solid var(--border-color,#bcc7d0);margin-top:16px;padding-top:12px}
 #ai-assistant-dialog summary{cursor:pointer;min-height:36px;line-height:36px}
 #ai-assistant-dialog .ai-actions{display:flex;flex-wrap:wrap;gap:8px}
 #ai-assistant-dialog .ai-actions button{min-height:44px}
 #ai-assistant-dialog .ai-hint{color:var(--text-muted,#63778c);font-size:13px;overflow-wrap:anywhere}
 #ai-assistant-dialog .ai-result h3{font-size:16px;margin:20px 0 12px}
 #ai-assistant-dialog .paper-sample-preview{margin:12px 0}
 #ai-assistant-dialog .tools-error{overflow-wrap:anywhere}
 html[data-interface="material"] #ai-assistant-dialog :is(input,select,textarea){background:var(--md-sys-color-surface-container-lowest);border-color:var(--md-sys-color-outline);border-radius:12px}
 @media(max-width:640px){#ai-assistant-dialog .ai-columns{grid-template-columns:minmax(0,1fr);gap:0}#ai-assistant-dialog textarea{font-size:16px}}
 `;document.head.append(style);
 async function open(){
  const view=tools.dialog('ИИ-помощник');view.d.id='ai-assistant-dialog';view.d.classList.add('paper-tools-dialog');view.d.setAttribute('aria-label','ИИ-помощник');
  view.d.querySelector('header button')?.setAttribute('aria-label','Закрыть ИИ-помощника');view.error.setAttribute('role','alert');view.error.tabIndex=-1;
  let alive=true,revision=0,result=null,resultBase='',staged=[],busy=false,configured=false;
  const controller=new AbortController(),insertionPage=ed.activePageIdx;
  function paragraph(parent,text,hint=false){const p=tools.paragraph(parent,text);if(hint)p.className='ai-hint';return p;}
  function field(parent,id,title,tag='input'){const label=document.createElement('label');label.htmlFor=id;label.textContent=title;const input=document.createElement(tag);input.id=id;input.name=id;input.autocomplete='off';label.append(input);parent.append(label);return input;}
  const intro=paragraph(view.body,'Вставьте текст или загрузите Word. Помощник предложит оформление, а вы проверите результат перед переносом на лист.');
  intro.id='ai-intro';view.d.setAttribute('aria-describedby',intro.id);
  const source=field(view.body,'ai-source','Исходный текст','textarea');source.rows=7;source.value=ed.text||'';source.maxLength=30000;
  const upload=field(view.body,'ai-word-file','Загрузить Word (.docx)');upload.type='file';upload.accept='.docx';
  const importNote=paragraph(view.body,'Изображения документа сохранятся. Картинки из Word будут добавлены только при применении результата.',true);importNote.id='ai-import-status';upload.setAttribute('aria-describedby',importNote.id);
  const columns=document.createElement('div');columns.className='ai-columns';view.body.append(columns);
  const instruction=field(columns,'ai-instruction','Как оформить','textarea');instruction.rows=3;instruction.maxLength=2000;instruction.value=window.PeroI18n?.code==='en'?'Format as clear notes with headings and paragraphs.':'Оформи как аккуратный конспект: заголовки, абзацы, понятная структура.';
  const mode=field(columns,'ai-mode','Работа с содержанием','select');for(const [value,label] of [['preserve','Сохранить весь текст'],['summarize','Сократить в конспект']]){const option=document.createElement('option');option.value=value;option.textContent=label;mode.append(option);}
  const modeNote=paragraph(view.body,'Сохранить весь текст: содержание остаётся целиком, меняются только переносы и оформление.',true);modeNote.id='ai-mode-note';mode.setAttribute('aria-describedby',modeNote.id);
  if(ed.gridSettings?.writeOnLines)paragraph(view.body,'Включено письмо по линиям: шаг строк задаётся разлиновкой. Помощник сохранит эту привязку.',true);
  const settings=document.createElement('details'),summary=document.createElement('summary');summary.textContent='Подключение OpenAI';settings.append(summary);view.body.append(settings);
  const key=field(settings,'ai-api-key','API-ключ OpenAI');key.type='password';key.autocomplete='off';key.spellcheck=false;key.placeholder='Введите новый ключ';
  const model=field(settings,'ai-model','Модель');model.value='gpt-4.1-mini';model.maxLength=100;model.spellcheck=false;model.autocomplete='off';
  const keyStatus=paragraph(settings,'Проверяем настройки…',true);keyStatus.setAttribute('role','status');
  paragraph(settings,'Ключ хранится на этом компьютере в защищённом виде и не включается в проект.',true);
  const actions=document.createElement('div');actions.className='ai-actions';settings.append(actions);
  const save=tools.button(actions,'ai-settings-save','Сохранить подключение',async()=>{
   if(!model.value.trim())throw Error('Укажите модель OpenAI.');
   try{const data=await request('/api/ai/settings',{model:model.value.trim(),...(key.value.trim()?{key:key.value.trim()}:{})});if(!alive)return;configure(data);invalidate();keyStatus.textContent=configured?'Подключение сохранено.':'Введите API-ключ.';}finally{key.value='';}
  });
  const forget=tools.button(actions,'ai-settings-forget','Удалить сохранённый ключ',async()=>{const data=await request('/api/ai/settings',{forget:true});if(!alive)return;key.value='';configure(data);invalidate();settings.open=true;});
  paragraph(view.body,'По кнопке «Подготовить» текст, инструкция и размеры листа отправятся в OpenAI. Изображения и настройки плоттера обрабатываются локально. Используется платный API OpenAI.',true);
  const status=paragraph(view.body,'');status.id='ai-status';status.setAttribute('role','status');status.setAttribute('aria-live','polite');
  const output=document.createElement('section');output.className='ai-result';output.hidden=true;view.body.append(output);
  const heading=document.createElement('h3');heading.textContent='Проверьте результат';output.append(heading);
  const prepared=field(output,'ai-result-text','Подготовленный текст','textarea');prepared.readOnly=true;prepared.rows=7;
  const preview=document.createElement('div');preview.id='ai-preview';preview.className='paper-sample-preview';output.append(preview);
  const formatNote=paragraph(output,'',true),notes=document.createElement('ul');notes.id='ai-notes';output.append(notes);
  const generate=tools.button(view.footer,'ai-generate','Подготовить',generateDraft);generate.classList.add('btn-primary');generate.disabled=true;
  const apply=tools.button(view.footer,'ai-apply','Применить к документу',applyDraft);apply.disabled=true;
  // The shared button helper unconditionally enables a button after its action.
  // Applying needs to keep an invalidated or consumed draft disabled instead.
  apply.onclick=async()=>{apply.disabled=true;try{await applyDraft();}catch(e){if(alive){view.error.hidden=false;view.error.textContent=e.message;view.error.focus();}}finally{if(alive)apply.disabled=busy||!result;}};
  tools.button(view.footer,'ai-close','Закрыть',()=>view.d.close());
  view.d.addEventListener('close',()=>{alive=false;revision++;controller.abort();key.value='';});
  function invalidate(){revision++;result=null;apply.disabled=true;output.hidden=true;view.error.hidden=true;status.textContent='';}
  source.addEventListener('input',invalidate);instruction.addEventListener('input',invalidate);mode.addEventListener('change',()=>{invalidate();modeNote.textContent=mode.value==='summarize'?'Сокращение изменит содержание; числа и формулы сохраняются. Проверьте факты и полноту результата.':'Содержание останется целиком; изменятся только переносы и оформление.';});
  async function request(path,body){const response=await fetch(path,{...(body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),signal:controller.signal});const data=await response.json();if(!response.ok||!data.success)throw Error(data.error||'Не удалось выполнить запрос. Попробуйте ещё раз.');return data;}
  function configure(data){configured=!!data.configured;model.value=data.model||'gpt-4.1-mini';keyStatus.textContent=configured?'Ключ сохранён на этом компьютере.':'Ключ не настроен. Укажите API-ключ OpenAI.';generate.disabled=!configured||busy;forget.disabled=!configured;}
  function setBusy(value){busy=value;generate.disabled=value||!configured;upload.disabled=value;save.disabled=value;forget.disabled=value||!configured;source.disabled=value;instruction.disabled=value;mode.disabled=value;apply.disabled=value||!result;view.d.setAttribute('aria-busy',String(value));}
  upload.addEventListener('change',async()=>{
   const file=upload.files?.[0];if(!file)return;invalidate();setBusy(true);status.textContent='Читаем Word локально…';
   try{
    const form=new FormData();form.append('file',file);const response=await fetch('/api/upload-document',{method:'POST',body:form,signal:controller.signal}),data=await response.json();if(!response.ok||!data.success)throw Error(data.error||'Не удалось прочитать Word.');
    const imported=[];let failed=0;for(const item of data.images||[]){const mime=({png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',gif:'image/gif',webp:'image/webp',bmp:'image/bmp'})[item.ext]||'image/png';const base64=item.base64||(item.data?`data:${mime};base64,${item.data}`:'');
     if(!/^data:image\/(png|jpeg|gif|webp|bmp);base64,/i.test(base64)){failed++;continue;}
     const element=new Image();element.src=base64;try{await element.decode();imported.push({element,base64});}catch{failed++;}
    }
    if(!alive)return;source.value=data.text||'';staged=imported;importNote.textContent=`${file.name}: подготовлено картинок — ${staged.length}. Они будут добавлены на лист ${insertionPage+1} при применении.${failed?` Не удалось прочитать: ${failed}.`:''}`;status.textContent='Word прочитан. Проверьте текст и нажмите «Подготовить».';
   }catch(e){if(alive){view.error.hidden=false;view.error.textContent=e.message;status.textContent='Файл не загружен. Выберите другой файл или вставьте текст.';}}
   finally{if(alive)setBusy(false);upload.value='';}
  });
  function imageDrafts(){return staged.map((item,index)=>{const width=Math.min(50,Math.max(1,ed.pageWidth-ed.marginLeft-ed.marginRight)),height=width*item.element.naturalHeight/Math.max(1,item.element.naturalWidth);return {...item,id:'img_'+crypto.randomUUID(),page:insertionPage,x:Math.max(0,Math.min(ed.pageWidth-width,ed.pageWidth>200?ed.pageWidth-70:ed.pageWidth/2-width/2)),y:Math.max(0,Math.min(ed.pageHeight-height,ed.marginTop+10+index*45)),width,height,wrap:true,wrap_margin:4,mode:'contour',hatch_spacing:1.2,hatch_angle:45,contrast:1.4,brightness:1,invert:false,threshold:100,min_detail:1.2,smoothing:.35,opacity:25};});}
  async function generateDraft(){
   if(!source.value.trim()){source.focus();throw Error('Вставьте исходный текст или загрузите Word.');}
   if(source.value.length>30000){source.focus();throw Error('Текст длиннее 30 000 знаков. Разделите его на части.');}
   invalidate();const rev=revision,base=fingerprint(),images=imageDrafts(),payload=clone(ed.buildCompilePayload());payload.images=[...(payload.images||[]),...images.map(({element,...item})=>item)];setBusy(true);status.textContent='Помощник готовит текст и предпросмотр…';
   try{const data=await request('/api/ai/prepare',{language:window.PeroI18n?.code,text:source.value,instruction:instruction.value,mode:mode.value,payload});if(!alive||rev!==revision)return;
    if(typeof data.text!=='string'||!data.text.trim())throw Error('Помощник вернул пустой текст. Повторите подготовку.');
    result={...data,images};resultBase=base;prepared.value=data.text;renderPreview(data.preview||{});notes.replaceChildren();for(const note of data.notes||[]){const li=document.createElement('li');li.textContent=String(note);notes.append(li);}
    const names={fontSize:'Размер букв',lineSpacing:'Шаг строк',marginTop:'Поле сверху',marginBottom:'Поле снизу',marginLeft:'Поле слева',marginRight:'Поле справа'};formatNote.textContent=fields.filter(name=>validFormat(name,data.format?.[name])).map(name=>`${names[name]}: ${data.format[name]} мм`).join(' · ');
    output.hidden=false;status.textContent='Результат готов. Проверьте текст и первый лист; затем примените к документу.';apply.disabled=false;
   }catch(e){if(alive){result=null;apply.disabled=true;status.textContent='Подготовка не завершена. Измените параметры или повторите запрос.';throw e;}}
   finally{if(alive)setBusy(false);}
  }
  function validFormat(name,value){return typeof value==='number'&&Number.isFinite(value)&&value>=(name.startsWith('margin')?0:.5)&&value<=(name.startsWith('margin')?500:80);}
  function renderPreview(data){
   preview.replaceChildren();const width=Number(data.width)||ed.pageWidth,height=Number(data.height)||ed.pageHeight;
   const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',`0 0 ${width} ${height}`);svg.setAttribute('role','img');svg.setAttribute('aria-label','Предпросмотр первого листа подготовленного конспекта');
   const paper=document.createElementNS(ns,'rect');paper.setAttribute('width',width);paper.setAttribute('height',height);paper.setAttribute('fill','white');svg.append(paper);
   const path=document.createElementNS(ns,'path');path.setAttribute('d',(data.strokes||data.editor_strokes||data.print_strokes||[]).map(stroke=>stroke.filter(p=>Array.isArray(p)&&Number.isFinite(p[0])&&Number.isFinite(p[1])).map((p,i)=>`${i?'L':'M'}${p[0]} ${p[1]}`).join(' ')).join(' '));path.setAttribute('fill','none');path.setAttribute('stroke','#163d68');path.setAttribute('stroke-width','.35');svg.append(path);preview.append(svg);
  }
  async function applyDraft(){
   if(!result)return;if(fingerprint()!==resultBase){invalidate();throw Error('Документ изменился после подготовки. Закройте помощника и откройте снова, чтобы сохранить текущие правки.');}
   const before=ed.exportProjectState(),originalImages=ed.images.slice(),draft=result;setBusy(true);
   try{
    ed.text=draft.text;if(ed.textInput)ed.textInput.value=ed.text;if(ed.directInput)ed.directInput.value=ed.text;
    for(const name of fields)if(validFormat(name,draft.format?.[name]))ed[name]=draft.format[name];
    // Content offsets no longer match the old paragraph formatting.
    if(ed.realism)ed.realism={...ed.realism,paragraph_styles:[]};ed._paragraphStyleText=ed.text;ed.images=[...ed.images,...draft.images];ed.caretIndex=0;
    syncControls();ed.updateTextStats();ed.resizeCanvas();ed.triggerRecompile();
    if(!await ed.flushCompilation())throw Error('Не удалось рассчитать результат. Прежний документ восстановлен.');
    ed.history.push('Применить ИИ-конспект',before);
    try{await window.app?.flushAutosave();}catch{result=null;status.textContent='Результат применён. Автосохранение не удалось; сохраните проект вручную. Ctrl+Z — отменить.';apply.disabled=true;return;}
    view.d.close();
   }catch(e){ed.text=before.text;for(const name of fields)ed[name]=before[name];if(before.realism)ed.realism=before.realism;ed._paragraphStyleText=ed.text;ed.images=originalImages;if(ed.textInput)ed.textInput.value=ed.text;if(ed.directInput)ed.directInput.value=ed.text;syncControls();ed.updateTextStats();ed.resizeCanvas();ed.triggerRecompile();throw e;}
   finally{if(alive)setBusy(false);}
  }
  function syncControls(){for(const [id,name] of [['font-size','fontSize'],['line-spacing','lineSpacing'],['paper-margin-left','marginLeft'],['paper-margin-right','marginRight']]){const input=document.getElementById(id);if(input)input.value=ed[name];}for(const [id,name] of [['font-size-val','fontSize'],['line-spacing-val','lineSpacing']]){const label=document.getElementById(id);if(label)label.textContent=ed[name]+' мм';}}
  try{const data=await request('/api/ai/settings');if(alive){configure(data);settings.open=!configured;if(matchMedia('(min-width:641px)').matches)source.focus();}}catch(e){if(alive){view.error.hidden=false;view.error.textContent=e.message;keyStatus.textContent='Не удалось получить настройки. Закройте и откройте помощника повторно.';}}
 }
 window.aiAssistantReady=true;
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
