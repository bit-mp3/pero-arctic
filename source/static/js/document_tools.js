(()=>{async function init(){
while(!window.editorRibbonReady||!window.fontToolbarReady)await new Promise(r=>setTimeout(r,30));
const ed=window.editor,clone=v=>JSON.parse(JSON.stringify(v));
async function api(path,body){const response=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const data=await response.json();if(!response.ok||!data.success)throw Error(data.error||'Не удалось выполнить действие');return data;}
function button(parent,id,label,action){const b=document.createElement('button');b.type='button';if(id)b.id=id;b.className='btn btn-sm btn-tool';b.textContent=label;b.onclick=async()=>{b.disabled=true;try{await action();}catch(e){const error=parent.closest('dialog')?.querySelector('.tools-error');if(error){error.hidden=false;error.textContent=e.message;}else alert(e.message);}finally{b.disabled=false;}};parent.append(b);return b;}
function dialog(title){const d=document.createElement('dialog');d.className='pero-tools-dialog';const h=document.createElement('header'),strong=document.createElement('strong');strong.textContent=title;h.append(strong);button(h,'','×',()=>d.close());d.append(h);const body=document.createElement('div');body.className='tools-body';const error=document.createElement('p');error.className='tools-error';error.hidden=true;body.append(error);d.append(body);const footer=document.createElement('footer');d.append(footer);d.addEventListener('close',()=>d.remove());document.body.append(d);d.showModal();return {d,body,footer,error};}
function paragraph(parent,text){const p=document.createElement('p');p.textContent=text;parent.append(p);return p;}
ed.documentId=ed.documentId||crypto.randomUUID();
const exportState=ed.exportProjectState.bind(ed);ed.exportProjectState=function(){return {...exportState(),documentId:this.documentId};};
const importState=ed.importProjectState.bind(ed);ed.importProjectState=function(state,...args){this.documentId=state?.documentId||this.documentId||crypto.randomUUID();return importState(state,...args);};
const top=document.querySelector('#editor-ribbon .ribbon-tabs'),ribbon=document.getElementById('editor-ribbon'),panel=document.createElement('div');
panel.id='ribbon-panel-check';panel.className='ribbon-panel';panel.hidden=true;panel.setAttribute('role','tabpanel');ribbon.append(panel);
const tab=document.createElement('button');tab.id='ribbon-tab-check';tab.textContent='Проверка';tab.type='button';tab.setAttribute('role','tab');tab.setAttribute('aria-selected','false');tab.setAttribute('aria-controls',panel.id);top.append(tab);tab.tabIndex=-1;
for(const t of top.querySelectorAll('[role=tab]'))t.onkeydown=e=>{if(!['ArrowLeft','ArrowRight'].includes(e.key))return;e.preventDefault();const tabs=[...top.querySelectorAll('[role=tab]')],index=(tabs.indexOf(t)+(e.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length;tabs[index].click();tabs[index].focus();};
tab.onclick=()=>{for(const p of ribbon.querySelectorAll('.ribbon-panel'))p.hidden=p!==panel;for(const t of top.querySelectorAll('[role=tab]')){t.setAttribute('aria-selected',String(t===tab));t.tabIndex=t===tab?0:-1;}};
for(const t of top.querySelectorAll('button:not(#ribbon-tab-check)'))t.addEventListener('click',()=>{panel.hidden=true;tab.setAttribute('aria-selected','false');tab.tabIndex=-1;});
function group(title){const section=document.createElement('section');section.className='ribbon-group';const content=document.createElement('div');content.className='ribbon-group-controls';const caption=document.createElement('small');caption.className='ribbon-caption';caption.textContent=title;section.append(content,caption);panel.append(section);return content;}
const review=group('Перед печатью'),history=group('Документ'),fontTools=group('Почерк и время');
const feedback=document.createElement('span');feedback.id='document-tools-status';feedback.setAttribute('role','status');feedback.className='tools-status';panel.append(feedback);
function thumb(){try{const c=document.createElement('canvas');c.width=140;c.height=Math.round(140*ed.canvas.height/ed.canvas.width);c.getContext('2d').drawImage(ed.canvas,0,0,c.width,c.height);return c.toDataURL('image/jpeg',.55);}catch{return '';}}
async function snapshot(label='Автоснимок'){return api('/api/document/history',{project:ed.exportProjectState(),label,thumbnail:thumb()});}
let snapshotBusy=false,lastSnapshot='';
async function autosnapshot(){if(window.PERO_TEXT_DRAFT||snapshotBusy)return;const state=ed.exportProjectState();delete state.timestamp;delete state.uiSettings;const key=JSON.stringify(state);if(key===lastSnapshot)return;snapshotBusy=true;try{await snapshot();lastSnapshot=key;}catch(e){feedback.textContent='Не удалось сохранить снимок: '+e.message;}finally{snapshotBusy=false;}}
if(!window.PERO_TEXT_DRAFT){setTimeout(autosnapshot,3000);setInterval(autosnapshot,90000);}
button(fontTools,'refresh-letter-variants','Обновить варианты',async()=>{ed.history.push('Обновить варианты букв');ed.realism.variant_cycle=(Number(ed.realism.variant_cycle)||0)+1;ed.triggerRecompile();await ed.flushCompilation();feedback.textContent='Варианты обновлены. Ctrl+Z — вернуть предыдущие.';}).title='Выбрать следующий сохранённый вариант каждой буквы. Буквы с единственным вариантом сохранят свой вид.';

async function preflight(allPages=false){if(!await ed.flushCompilation())throw Error('Сначала исправь ошибку расчёта листа.');return api('/api/document/preflight',{payload:ed.buildCompilePayload(),all_pages:allPages});}
function jump(issue){if(issue.page!==ed.activePageIdx){ed.activePageIdx=issue.page;ed.triggerRecompile();}ed.flushCompilation().then(()=>{if(issue.index!==undefined){ed.caretIndex=issue.index;ed.showCaret();ed.updateCaretPosition();ed.sheetCursor?.scrollIntoView({block:'center',inline:'nearest'});}else{const vp=document.getElementById('canvas-viewport');if(issue.y!==undefined)vp.scrollTop=Math.max(0,issue.y*ed.scale*ed.zoomFactor-vp.clientHeight/2);}});}
async function showPreflight(forPrint=false){
 const result=await preflight(!forPrint);if(forPrint&&!result.issues.some(i=>i.kind!=='info'))return true;
 return new Promise(resolve=>{const view=dialog('Проверка перед печатью');paragraph(view.body,`Проверено листов: ${result.pages}. Замечаний: ${result.issues.length}.`);
  if(!result.issues.length)paragraph(view.body,'Пересечений строк, пропавших символов и выхода за лист не обнаружено.');
  for(const issue of result.issues){const row=document.createElement('div');row.className='tools-issue '+issue.kind;button(row,'',`Лист ${issue.page+1}: ${issue.message}`,()=>{jump(issue);view.d.close();});view.body.append(row);}
  paragraph(view.body,'Проверка оценивает геометрию макета; положение бумаги на плоттере задаётся отдельно.');
  let accepted=false;if(forPrint)button(view.footer,'preflight-continue','Продолжить печать',()=>{accepted=true;view.d.close();});button(view.footer,'','Закрыть',()=>view.d.close());view.d.addEventListener('close',()=>resolve(accepted),{once:true});
 });
}
button(review,'document-preflight','Проверить листы',()=>showPreflight());

button(history,'document-snapshot','Сохранить снимок',async()=>{await snapshot('Сохранено вручную');feedback.textContent='Снимок документа сохранён.';});
button(history,'document-history','История версий',async()=>{
 const view=dialog('История версий'),data=await api('/api/document/history?documentId='+encodeURIComponent(ed.documentId));
 paragraph(view.body,'Автоснимки — раз в 90 секунд при изменениях, перед печатью и при закрытии. Хранятся последние 60 снимков всех документов.');
 if(!data.items.length)paragraph(view.body,'Пока нет снимков. Нажми «Сохранить снимок».');
 for(const item of data.items){const row=document.createElement('section');row.className='revision-row';if(item.thumbnail){const img=new Image();img.src=item.thumbnail;img.alt='Превью снимка';row.append(img);}const content=document.createElement('div');paragraph(content,new Date(item.time*1000).toLocaleString()+' · '+item.label);paragraph(content,item.title);row.append(content);
  button(row,'','Восстановить',async()=>{const saved=await api('/api/document/history/'+item.id);await snapshot('Перед восстановлением');ed.history.push('Восстановить версию');ed.importProjectState({...saved.project,uiSettings:ed.exportProjectState().uiSettings},false);ed.triggerRecompile();await ed.flushCompilation();view.d.close();feedback.textContent='Версия восстановлена. Ctrl+Z — отменить.';});view.body.append(row);}
 button(view.footer,'','Закрыть',()=>view.d.close());
});

ed.printChangeRanges=[];let showChanges=false;
button(review,'document-print-changes','Что изменилось',async()=>{
 const data=await api('/api/document/changes',{project:ed.exportProjectState(),page:ed.activePageIdx});
 const view=dialog('Изменения после последней печати');
 if(!data.baseline){paragraph(view.body,'Для этого листа ещё нет завершённой печати. Сравнение появится после первого полностью напечатанного задания.');}
 else{paragraph(view.body,'Сравнение с печатью от '+new Date(data.time*1000).toLocaleString());
  for(const change of data.changes){const row=document.createElement('div');row.className='tools-change';paragraph(row,change.label);if(change.before)paragraph(row,'Было: '+change.before);if(change.after)paragraph(row,'Стало: '+change.after);view.body.append(row);}
  if(!data.changes.length)paragraph(view.body,'Документ совпадает с напечатанной версией.');
  button(view.footer,'toggle-print-changes',showChanges?'Убрать подсветку':'Подсветить на листе',()=>{showChanges=!showChanges;ed.printChangeRanges=data.ranges||[];ed.render();view.d.close();});}
 button(view.footer,'','Закрыть',()=>view.d.close());
});
const render=ed.render.bind(ed);ed.render=function(...args){const result=render(...args);if(!showChanges)return result;const ctx=ed.ctx,s=ed.scale*ed.zoomFactor,o=ed.showRuler?ed.rulerSize:0;ctx.save();ctx.fillStyle='rgba(245,158,11,.18)';ctx.strokeStyle='#d97706';ctx.lineWidth=1;for(const line of ed.getDisplayLines?ed.getDisplayLines():ed.documentLines||[])for(const range of ed.printChangeRanges){const start=Math.max(range.start,line.char_start),end=Math.min(range.end,line.char_end);if(start>=end)continue;const caret=index=>line.caret_positions?.filter(p=>p.index===index).pop()?.x;const x=caret(start)??line.x_start,right=caret(end)??line.x_end,h=line.font_size||ed.fontSize;ctx.fillRect(o+x*s,o+(line.y-h)*s,Math.max(2,(right-x)*s),h*s);ctx.strokeRect(o+x*s,o+(line.y-h)*s,Math.max(2,(right-x)*s),h*s);}ctx.restore();return result;};

if(!window.PERO_TEXT_DRAFT && window.app){
 const app=window.app,completed=app.onJobCompleted.bind(app),status=app.handleStatusUpdate.bind(app);let connectedPort=null;
 app.onJobCompleted=function(...args){const result=completed(...args);if(!app.visualizer?.cancelledByUser){showChanges=false;ed.printChangeRanges=[];setTimeout(()=>ed.triggerRecompile(),100);}return result;};
 app.handleStatusUpdate=function(value){const result=status(value);if(value?.connected && value.port!==connectedPort){connectedPort=value.port;ed.triggerRecompile();}else if(!value?.connected)connectedPort=null;return result;};
}

button(fontTools,'document-timing','Точность времени',async()=>{const data=await api('/api/document/timing');const view=dialog('Расчёт времени');paragraph(view.body,`Завершённых печатей для обучения: ${data.samples}. Профилей плоттера: ${data.profiles}.`);paragraph(view.body,'Расчёт автоматически корректируется по фактическому времени полностью завершённых заданий. Паузы, аварийные остановки, симуляция и печать с середины не используются для обучения. До первой печати работает исходная оценка.');button(view.footer,'','Закрыть',()=>view.d.close());});

function glyphMetrics(glyph){
 const strokes=Array.isArray(glyph?.strokes)?glyph.strokes:[];let points=0,length=0;
 for(const stroke of strokes){const clean=[];for(const point of Array.isArray(stroke)?stroke:[]){if(Array.isArray(point)&&point.length>=2&&Number.isFinite(Number(point[0]))&&Number.isFinite(Number(point[1]))){clean.push([Number(point[0]),Number(point[1])]);points++;}}
  for(let i=1;i<clean.length;i++)length+=Math.hypot(clean[i][0]-clean[i-1][0],clean[i][1]-clean[i-1][1]);}
 return {strokes:strokes.filter(s=>Array.isArray(s)&&s.length).length,points,length};
}
function diagnosticsForFont(font,source,covered=new Set()){
 const glyphs=font?.glyphs||{},catalog=new Map();
 for(const [ch,base] of Object.entries(glyphs)){
  if(Array.from(ch).length!==1||!base?.strokes?.length)continue;
  const variants=[base,...(Array.isArray(base.variants)?base.variants:[])];
  for(const n of [2,3])if(glyphs[`${ch}_v${n}`]?.strokes?.length)variants.push(glyphs[`${ch}_v${n}`]);
  const signatures=new Set(),dupes=[];
  const stats=variants.map((g,index)=>{const m=glyphMetrics(g);const signature=JSON.stringify({width:g.width,strokes:g.strokes});if(signatures.has(signature))dupes.push(index+1);signatures.add(signature);return m;});
  catalog.set(ch,{variants:stats.length,stats,duplicateVariants:dupes,points:Math.max(...stats.map(s=>s.points)),strokes:Math.max(...stats.map(s=>s.strokes)),length:Math.max(...stats.map(s=>s.length))});
 }
 const counts=new Map();let offset=0;for(const ch of Array.from(String(source||''))){const start=offset;offset+=ch.length;if(covered.has(start)||/\s/u.test(ch))continue;counts.set(ch,(counts.get(ch)||0)+1);}
 const used=[...counts].map(([ch,count])=>({ch,count,info:catalog.get(ch)})).sort((a,b)=>((b.info?.points||0)+8*(b.info?.strokes||0))*b.count-((a.info?.points||0)+8*(a.info?.strokes||0))*a.count);
 const complex=[...catalog].map(([ch,info])=>({ch,info})).sort((a,b)=>(b.info.points+8*b.info.strokes)-(a.info.points+8*a.info.strokes));
 const duplicates=[...catalog].filter(([,v])=>v.duplicateVariants.length).map(([ch,v])=>({ch,variants:v.duplicateVariants}));
 return {used,complex,duplicates,glyphCount:catalog.size};
}
function diagnosticsTable(parent,rows,withFrequency=false){
 const table=document.createElement('table');table.className='font-diagnostics-table';const head=document.createElement('thead'),hr=document.createElement('tr');
 for(const label of ['Символ',...(withFrequency?['В тексте']:[]),'Вариантов','Штрихов','Точек']){const th=document.createElement('th');th.textContent=label;hr.append(th);}head.append(hr);table.append(head);const body=document.createElement('tbody');
 for(const row of rows){const tr=document.createElement('tr');for(const value of [row.ch,...(withFrequency?[row.count]:[]),row.info?.variants??'нет',row.info?.strokes??'—',row.info?.points??'—']){const td=document.createElement('td');td.textContent=String(value);tr.append(td);}body.append(tr);}table.append(body);parent.append(table);
}
button(fontTools,'font-diagnostics','Диагностика почерка',async()=>{
 if(!await ed.flushCompilation())throw Error('Сначала исправь ошибку расчёта листа.');
 const payload=ed.buildCompilePayload(),fontData=await fetch('/api/fonts/'+encodeURIComponent(ed.fontId)).then(async r=>{if(!r.ok)throw Error('Не удалось загрузить выбранный почерк.');return r.json();}),font=fontData.font||fontData;
 const covered=new Set();for(const line of ed.documentLines||[])for(const region of line.formula_regions||[])for(let i=region.source_start;i<region.source_end;i++)covered.add(i);
 const data=diagnosticsForFont(font,payload.text?.content||'',covered),view=dialog('Диагностика почерка');
 paragraph(view.body,`Почерк «${font.name||ed.fontId}»: ${data.glyphCount} нарисованных символов.`);
 const current=data.used.filter(v=>v.info).slice(0,12);paragraph(view.body,'Символы текущего текста с наибольшим объёмом траектории. Это подсказка, какие буквы проверить на тестовом листе.');
 if(current.length)diagnosticsTable(view.body,current,true);else paragraph(view.body,'В текущем тексте нет нарисованных символов.');
 const complicated=data.complex.slice(0,10);paragraph(view.body,'Самые насыщенные символы шрифта по числу точек и штрихов. Большое значение может замедлять письмо, но точное время зависит от настроек и механики плоттера.');diagnosticsTable(view.body,complicated);
 paragraph(view.body,data.duplicates.length?`Найдены полностью одинаковые по данным варианты: ${data.duplicates.map(v=>`${v.ch} (№ ${v.variants.join(', ')})`).join('; ')}. Для визуального сравнения открой тестовый лист.`:'Полностью одинаковых по данным вариантов не найдено. Визуальное сходство можно проверить на тестовом листе.');
 button(view.footer,'font-diagnostics-test','Открыть тестовый лист',()=>{view.d.close();document.getElementById('font-test-sheet')?.click();});button(view.footer,'','Закрыть',()=>view.d.close());
});

button(fontTools,'font-test-sheet','Тестовый лист',async()=>{
 const view=dialog('Тестовый лист почерка'),data=await fetch('/api/fonts/'+encodeURIComponent(ed.fontId)).then(r=>r.json()),font=data.font||data;
 const available=Object.keys(font.glyphs||{}).filter(ch=>Array.from(ch).length===1&&font.glyphs[ch]?.strokes?.length);
 const categories=[['Русские',ch=>/[А-Яа-яЁё]/.test(ch)],['Латиница',ch=>/[A-Za-z]/.test(ch)],['Греческие',ch=>/[\u0370-\u03ff]/.test(ch)],['Цифры',ch=>/\d/.test(ch)],['Знаки',ch=>!/[А-Яа-яЁёA-Za-z\u0370-\u03ff\d]/.test(ch)]];
 const picks=document.createElement('div');picks.className='tools-options';view.body.append(picks);const checks=[];
 for(const [name,predicate] of categories){const label=document.createElement('label'),input=document.createElement('input');input.type='checkbox';input.checked=true;label.append(input,document.createTextNode(name));picks.append(label);checks.push([input,predicate]);input.onchange=sample;}
 const text=document.createElement('textarea');text.id='font-test-text';text.rows=7;view.body.append(text);
 function sample(){text.value=checks.filter(([input])=>input.checked).map(([,predicate])=>available.filter(predicate).sort().map(ch=>ch.repeat(3)).join('  ')).filter(Boolean).join('\n\n');}sample();
 paragraph(view.body,'Каждый символ повторяется три раза, чтобы сравнить варианты. Можно изменить текст теста.');
 const preview=document.createElement('canvas');preview.className='tools-sheet-preview';view.body.append(preview);let state=null,previewPage=0;
 function build(){return {...clone(ed.exportProjectState()),text:text.value,documentId:crypto.randomUUID(),problemLayout:null,images:[],formulas:[],graphs:[],sketches:[],tables:[],code_blocks:[],pagePreset:'A4',pageWidth:210,pageHeight:297,marginLeft:15,marginRight:15,marginTop:10,marginBottom:10,fontSize:6,lineSpacing:10,realism:{...ed.realism,paragraph_indent:0,paragraph_styles:[],compact_lines:false,natural_typos:false,line_start_drift_mm:0},uiSettings:ed.exportProjectState().uiSettings};}
 async function draw(){state=build();const payload=clone(ed.buildCompilePayload());Object.assign(payload,{text:{...payload.text,content:state.text,size:6,line_spacing:10},problem_layout:null,images:[],formulas:[],graphs:[],sketches:[],tables:[],code_blocks:[],realism:state.realism,active_page_idx:previewPage,view_only:true,page:{...payload.page,width:210,height:297,preset:'A4',margin_left:15,margin_right:15,margin_top:10,margin_bottom:10,rotation:0,is_double_page:false}});
  const result=await api('/api/compile-document',payload);preview.width=630;preview.height=891;const ctx=preview.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,630,891);ctx.scale(3,3);ctx.strokeStyle='#1e3a8a';ctx.lineWidth=.3;for(const stroke of result.editor_strokes){if(!stroke.length)continue;ctx.beginPath();ctx.moveTo(...stroke[0]);for(const p of stroke.slice(1))ctx.lineTo(...p);ctx.stroke();}info.textContent=`Лист ${previewPage+1} из ${result.total_pages}`;next.disabled=previewPage+1>=result.total_pages;previous.disabled=previewPage===0;}
 const info=paragraph(view.body,''),previous=button(view.footer,'font-test-prev','←',async()=>{previewPage=Math.max(0,previewPage-1);await draw();}),next=button(view.footer,'font-test-next','→',async()=>{previewPage++;await draw();});
 button(view.footer,'font-test-preview','Обновить предпросмотр',async()=>{previewPage=0;await draw();});
 button(view.footer,'font-test-use','Открыть тест как документ',async()=>{await snapshot('Перед тестовым листом');state=build();ed.history.push('Тестовый лист почерка');ed.importProjectState(state,false);ed.activePageIdx=0;ed.triggerRecompile();await ed.flushCompilation();view.d.close();});
 button(view.footer,'','Закрыть',()=>view.d.close());await draw();
});
window.documentTools={api,dialog,button,paragraph,snapshot,thumb,preflight,showPreflight,diagnoseFont:diagnosticsForFont};window.documentToolsReady=true;
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
