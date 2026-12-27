(()=>{async function init(){
 while(!window.documentToolsReady||!window.compactReviewReady)await new Promise(r=>setTimeout(r,40));
 const ed=window.editor,t=window.documentTools;let marks=[],signature='',overlay=null;
 const key=()=>JSON.stringify(ed.buildCompilePayload());
 function clear(){marks=[];overlay?.remove();overlay=null;}
 function paint(){
  if(!marks.length)return;
  if(key()!==signature){clear();return;}
  if(!overlay){overlay=document.createElement('div');overlay.id='handwriting-check-overlay';overlay.setAttribute('aria-hidden','true');overlay.style.cssText='position:fixed;inset:0;pointer-events:none;z-index:20;overflow:hidden';document.body.append(overlay);}
  overlay.replaceChildren();const rect=ed.canvas.getBoundingClientRect(),vp=document.getElementById('canvas-viewport').getBoundingClientRect();
  overlay.style.clipPath=`inset(${Math.max(0,vp.top)}px ${Math.max(0,innerWidth-vp.right)}px ${Math.max(0,innerHeight-vp.bottom)}px ${Math.max(0,vp.left)}px)`;
  const rx=rect.width/ed.canvas.width,ry=rect.height/ed.canvas.height,ruler=ed.showRuler?ed.rulerSize:0,sx=ed.scale*ed.zoomFactor*rx,sy=ed.scale*ed.zoomFactor*ry;
  for(const issue of marks){const box=document.createElement('div');box.style.cssText=`position:absolute;box-sizing:border-box;border:2px dashed #b54708;background:#ffb00018;left:${rect.left+ruler*rx+issue.x*sx-3}px;top:${rect.top+ruler*ry+issue.y*sy-3}px;width:${Math.max(6,issue.width*sx+6)}px;height:${Math.max(6,issue.height*sy+6)}px`;overlay.append(box);}
 }
 const render=ed.render.bind(ed);ed.render=function(...args){const result=render(...args);paint();return result;};
 window.addEventListener('resize',paint);document.addEventListener('scroll',paint,true);
 async function open(){
  const en=window.PeroI18n?.code==='en',tr=(ru,english)=>en?english:ru;
  const title=tr('Проверка почерка на листе','Check handwriting on page');
  const v=t.dialog(title);
  v.d.id='handwriting-review';v.d.classList.add('paper-tools-dialog');
  v.d.setAttribute('aria-label',title);
  v.d.querySelector('header button')?.setAttribute('aria-label',tr('Закрыть','Close'));
  t.paragraph(v.body,tr('Проверяем буквы и цифры текущего листа. Формулы и отдельные блоки задачи не сравниваются.',
   'Checks letters and digits on this page. Formulas and separate problem blocks are excluded.'));
  const controls=document.createElement('div');
  controls.className='ink-report-controls';v.body.append(controls);
  function field(id,title,value,min,max,step){
   const label=document.createElement('label');label.textContent=title;
   const input=document.createElement('input');
   input.type='number';input.name=input.id=id;input.required=true;
   input.value=value;input.min=min;input.max=max;input.step=step;
   label.append(input);controls.append(label);return input;
  }
  const minimum=field('ink-minimum',tr('Мин. высота, мм','Min. height, mm'),1.5,.1,20,.1);
  const ratio=field('ink-height-ratio',tr('Разница высот, раз','Height ratio'),1.8,1.1,10,.1);
  const angle=field('ink-sharp-angle',tr('Излом от, °','Sharp turn from, °'),55,10,90,1);
  const list=document.createElement('div');list.id='ink-findings';v.body.append(list);
  let result=null,checkedKey='';
  const show=t.button(v.footer,'handwriting-show-marks',tr('Показать на листе','Show on page'),()=>{
   if(!result||key()!==checkedKey)throw Error(tr('Лист изменился. Повторите проверку.','Page changed. Run the check again.'));
   marks=result.issues;signature=checkedKey;v.d.close();paint();
  });
  show.disabled=true;
  controls.addEventListener('input',()=>{result=null;show.disabled=true;list.replaceChildren();});
  async function run(){
   if(!minimum.reportValidity()||!ratio.reportValidity()||!angle.reportValidity())return;
   if(!await ed.flushCompilation())throw Error(tr('Не удалось рассчитать лист.','Could not render the page.'));
   checkedKey=key();show.disabled=true;
   const query={payload:ed.buildCompilePayload(),minimum:Number(minimum.value),ratio:Number(ratio.value),sharp_angle:Number(angle.value)};
   const data=await t.api('/api/document/handwriting-check',query);
   if(query.minimum!==Number(minimum.value)||query.ratio!==Number(ratio.value)||query.sharp_angle!==Number(angle.value))return;
   result=data;list.replaceChildren();v.error.hidden=true;
   const summary=t.paragraph(list,tr('Проверено букв и цифр '+result.checked+'. Замечаний '+result.total+'.',
     'Checked '+result.checked+' letters and digits. Found '+result.total+' issues.'));
   summary.setAttribute('role','status');
   const m=result.metrics;
   if(m){
    const dl=document.createElement('dl');dl.className='ink-metrics';list.append(dl);
    function metric(title,value){
     const pair=document.createElement('div'),dt=document.createElement('dt'),dd=document.createElement('dd');
     dt.textContent=title;dd.textContent=String(value);pair.append(dt,dd);dl.append(pair);
    }
    const empty=tr('Нет пар','No pairs');
    metric(tr('Повтор формы','Shape repeats'),m.repeat_pct==null?empty:m.repeat_pct.toLocaleString(en?'en-US':'ru-RU')+'%');
    metric(tr('Изломы связок','Sharp joins'),m.connections?m.sharp+' / '+m.connections:tr('Нет связок','No joins'));
    metric(tr('Разрывы связок','Gaps at joins'),m.connections?m.detached+' / '+m.connections:tr('Нет связок','No joins'));
    if(m.shape_comparisons){
     t.paragraph(list,tr('Сравнены соседние появления одной буквы или цифры. Сходных пар '+m.shape_repeats+' из '+m.shape_comparisons+'. Размер, поворот и положение не учитываются.',
       'Compared successive occurrences of each letter or digit. '+m.shape_repeats+' of '+m.shape_comparisons+' pairs have similar shapes, ignoring size, rotation and placement.'));
     if(m.most_repeated.length){
      const common=t.paragraph(list,tr('Чаще всего повторяются ','Most frequent repeats ')+m.most_repeated.map(([c,n])=>c+' ('+n+')').join(', ')+'.');
      common.translate=false;
     }
    }
    if(m.connections && m.peak_angle!=null)t.paragraph(list,tr('Самый резкий поворот у связки ','Sharpest measured join ')+m.peak_angle.toLocaleString(en?'en-US':'ru-RU')+'°.');
   }
   if(!result.total)t.paragraph(list,tr('По заданным порогам замечаний нет. Физическое качество печати проверяется на бумаге.',
     'No issues at these thresholds. Physical print quality still needs a paper test.'));
   for(const issue of result.issues){
    const row=document.createElement('div');row.className='ink-finding';list.append(row);
    const line=t.paragraph(row,en&&issue.message_en?issue.message_en:issue.message);line.translate=false;
    const jump=t.button(row,'',tr('На листе','Locate'),async()=>{
     if(key()!==checkedKey)throw Error(tr('Лист изменился. Повторите проверку.','Page changed. Run the check again.'));
     marks=[issue];signature=checkedKey;v.d.close();
     await ed.revealReviewPoint(issue.x+issue.width/2,issue.y+issue.height/2);
     paint();
    });
    jump.setAttribute('aria-label',jump.textContent+' · '+line.textContent);
   }
   if(result.total>result.issues.length)t.paragraph(list,tr('Показаны первые 300 замечаний.','Showing the first 300 issues.'));
   show.disabled=!result.issues.length;
  }
  t.button(v.footer,'handwriting-run-check',tr('Проверить','Check'),run);
  t.button(v.footer,'',tr('Убрать отметки','Clear marks'),clear);
  t.button(v.footer,'',tr('Закрыть','Close'),()=>v.d.close());
 }
 const parent=document.getElementById('font-diagnostics')?.parentElement||document.querySelector('#ribbon-panel-check .ribbon-group-controls');
 t.button(parent,'handwriting-page-check','Проверка почерка',open);
 window.handwritingCheck={open,clear};
 }init();})();
