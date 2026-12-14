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
  const v=t.dialog('Проверка почерка на листе');v.d.classList.add('paper-tools-dialog');v.d.setAttribute('aria-label','Проверка почерка на листе');v.d.querySelector('header button')?.setAttribute('aria-label','Закрыть');
  t.paragraph(v.body,'Рекомендации по геометрии, не оценка качества письма. Проверяем обычные буквы и цифры текущего листа; формулы, знаки и отдельные блоки задачи не сравниваем. Высоты сравниваются только у одной и той же буквы (от трёх повторов).');
  function field(title,value,min,max,step){const label=document.createElement('label');label.textContent=title+' ';const input=document.createElement('input');input.type='number';input.value=value;input.min=min;input.max=max;input.step=step;label.append(input);v.body.append(label);return input;}
  const minimum=field('Мелкие буквы, ниже (мм)',1.5,.1,20,.1),ratio=field('Отличие высоты, раз',1.8,1.1,10,.1),list=document.createElement('div');list.setAttribute('aria-live','polite');v.body.append(list);let result=null,checkedKey='';
  const show=t.button(v.footer,'handwriting-show-marks','Показать на листе',()=>{if(!result||key()!==checkedKey)throw Error('Лист изменился. Повторите проверку.');marks=result.issues;signature=checkedKey;v.d.close();paint();});show.disabled=true;
  async function run(){if(!minimum.reportValidity()||!ratio.reportValidity())return;if(!await ed.flushCompilation())throw Error('Не удалось рассчитать лист.');checkedKey=key();result=await t.api('/api/document/handwriting-check',{payload:ed.buildCompilePayload(),minimum:Number(minimum.value),ratio:Number(ratio.value)});list.replaceChildren();t.paragraph(list,`Проверено букв и цифр: ${result.checked}. Подсказок: ${result.total}.`);if(!result.total)t.paragraph(list,'По выбранным порогам замечаний нет. Это не гарантирует качество физической печати.');for(const issue of result.issues)t.paragraph(list,issue.message);if(result.total>result.issues.length)t.paragraph(list,'Показаны первые 300 замечаний.');show.disabled=!result.issues.length;}
  t.button(v.footer,'handwriting-run-check','Проверить',run);t.button(v.footer,'','Убрать отметки',clear);t.button(v.footer,'','Закрыть',()=>v.d.close());
 }
 const parent=document.getElementById('font-diagnostics')?.parentElement||document.querySelector('#ribbon-panel-check .ribbon-group-controls');
 t.button(parent,'handwriting-page-check','Проверка почерка',open);
 window.handwritingCheck={open,clear};
 }init();})();
