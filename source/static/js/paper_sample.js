/* Distributed paper trial. Preview never edits the document or sends motion. */
(()=>{async function init(){
 while(!window.documentToolsReady||!window.compactReviewReady)await new Promise(r=>setTimeout(r,25));
 const tools=window.documentTools,ed=window.editor,v=window.visualizer;
 const parent=document.getElementById('font-diagnostics')?.parentElement||document.getElementById('ribbon-panel-check');
 tools.button(parent,'paper-sample-open','Проба по странице',async()=>{
  const view=tools.dialog('Проба по странице');view.d.classList.add('paper-tools-dialog');view.d.setAttribute('aria-label','Проба по странице');view.d.querySelector('header button').setAttribute('aria-label','Закрыть');
  const label=document.createElement('label');label.className='paper-field';label.textContent='Пробные слова';const input=document.createElement('input');input.id='paper-sample-phrase';input.name='phrase';input.maxLength=60;input.autocomplete='off';input.value=window.peroT?.('Проба строки')??'Проба строки';label.append(input);view.body.append(label);
  tools.paragraph(view.body,'Одна фраза в трёх местах: сверху слева, в середине и снизу справа. Используются текущие почерк, размер, поля и шаг строк. Документ останется прежним.');
  const preview=document.createElement('div');preview.className='paper-sample-preview';preview.id='paper-sample-preview';view.body.append(preview);
  const note=document.createElement('p');note.className='paper-sample-note';note.setAttribute('role','status');view.body.append(note);
  let sample=null,revision=0,alive=true;
  const build=tools.button(view.footer,'paper-sample-build','Обновить пробу',generate);
  const print=tools.button(view.footer,'paper-sample-print','Напечатать пробу',start);print.classList.add('btn-primary');print.disabled=true;
  tools.button(view.footer,'','Закрыть',()=>view.d.close());
  view.d.addEventListener('close',()=>{alive=false;revision++;});
  input.oninput=()=>{revision++;sample=null;print.disabled=true;preview.replaceChildren();note.textContent='Обновите пробу после изменения фразы.';};
  async function generate(){const rev=++revision;sample=null;print.disabled=true;view.error.hidden=true;note.textContent='Подготовка пробы…';
   try{const result=await tools.api('/api/paper-sample',{phrase:input.value,payload:ed.buildCompilePayload()});if(!alive||rev!==revision)return;
    sample=result;preview.replaceChildren();const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',`0 0 ${result.width} ${result.height}`);svg.setAttribute('role','img');svg.setAttribute('aria-label','Расположение трёх проб на листе; крестик — начало первой строки');
    const paper=document.createElementNS(ns,'rect');paper.setAttribute('width',result.width);paper.setAttribute('height',result.height);paper.setAttribute('fill','white');paper.setAttribute('stroke','#aeb5bd');svg.append(paper);
    for(const stroke of result.strokes){if(!stroke.length)continue;const path=document.createElementNS(ns,'path');path.setAttribute('d',stroke.map((p,i)=>`${i?'L':'M'}${p[0]} ${p[1]}`).join(' '));path.setAttribute('fill','none');path.setAttribute('stroke','#163d68');path.setAttribute('stroke-width','.35');svg.append(path);}
    result.anchors.forEach(([x,y],i)=>{const path=document.createElementNS(ns,'path');path.setAttribute('d',`M${Math.max(0,x-2)} ${y}H${x+2}M${x} ${y-2}V${y+2}`);path.setAttribute('stroke',i?'#8997a4':'#228345');path.setAttribute('stroke-width','1.3');path.setAttribute('vector-effect','non-scaling-stroke');svg.append(path);});preview.append(svg);
    const dx=result.anchors[2][0]-result.origin[0],dy=result.anchors[2][1]-result.origin[1];note.textContent=`Лист ${result.width} × ${result.height} мм. Поставьте поднятую ручку на зелёный крестик — начало первой пробной строки. До нижней пробы: ΔX ${dx.toFixed(1)} мм, ΔY ${dy.toFixed(1)} мм. Нужен свободный ход по всему показанному листу. После пробы ручка поднимется и останется у последнего слова, возврата не будет.`;print.disabled=false;
   }catch(e){if(alive){view.error.textContent=e.message;view.error.hidden=false;note.textContent='Измените фразу или параметры листа и обновите пробу.';}}
  }
  async function start(){if(!sample)return;if(v.isStreaming||v._startingPrint||v._stoppingPrint)throw Error('Сначала завершите текущее задание.');if(!window.app.isConnected)throw Error('Сначала подключите плоттер.');
   if(!confirm('Печатаем только три пробные фразы на отдельном листе. Ручка поднята и стоит на зелёном крестике предпросмотра, весь показанный ход свободен?'))return;
   const current=sample,epoch=v._requestEpoch;v._startingPrint=true;
   try{const session=await fetch('/api/print-session').then(r=>r.json());if(epoch!==v._requestEpoch||v._stoppingPrint)return;
    const result=await tools.api('/api/start-print',{print_session:session.token,paper_sample_id:current.sample_id});if(epoch!==v._requestEpoch||v._stoppingPrint)return;
    v.setSimulationData(current.print_strokes,current.gcode,current.stats);v._activePrintToken=result.print_session;v.cancelledByUser=false;v._alignmentActive=true;v.isStreaming=true;v.setStartStrokeIndex(0);v.updateProgress({streaming:true,paused:false,total:current.gcode.length,completed:0,percent:0});document.querySelector('[data-tab="visualizer"]')?.click();view.d.close();
   }finally{if(epoch===v._requestEpoch)v._startingPrint=false;}
  }
  await generate();
 });window.paperSampleReady=true;
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
