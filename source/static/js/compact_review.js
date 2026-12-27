/* Compact ribbon surfaces. Preserve every existing command and its handler. */
(()=>{async function init(){
while(!window.commandRibbonReady||!window.documentToolsReady)await new Promise(r=>setTimeout(r,30));
const ed=window.editor,byId=id=>document.getElementById(id);
const paths={view:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M8 4v16"/>',page:'<path d="M6 3h9l4 4v14H6zM15 3v5h4"/>',ruler:'<path d="M3 8h18v8H3zM7 8v4m5-4v4m5-4v4"/>',focus:'<path d="M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5"/>',history:'<path d="M3 11a9 9 0 1 1 3 8M3 4v7h7m2-4v6l4 2"/>',variants:'<path d="M3 7h14l-3-3m3 3l-3 3M21 17H7l3 3m-3-3l3-3"/>',test:'<path d="M5 3h14v18H5zM8 8h8M8 12h8M8 16h4"/>',report:'<path d="M5 3h14v18H5zM8 8h8M8 12h8M8 16h4"/>',save:'<path d="M4 3h14l3 3v15H3V3zM7 3v6h10V3M7 21v-8h10v8"/>',compare:'<path d="M10 3H3v18h7M14 3h7v18h-7M12 2v20M6 8h2m8 0h2M6 13h2m8 0h2"/>',time:'<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>'};
Object.assign(paths,{
  folder:'<path d="M3 19V5h6l2 3h10v11z"/>',
  archive:'<path d="M3 4h18v5H3zM5 9v11h14V9M10 13h4"/>',
  check:'<path d="M3 17l3-1 12-12 3 3L9 19l-6 1zM14 8l3 3M14 18l2 2 5-6"/>',
  sample:'<path d="M5 3h14v18H5zM8 8h4m-1 4h5m-8 4h3"/>',
  snapshot:'<path d="M3 7h5l2-3h4l2 3h5v13H3z"/><circle cx="12" cy="13" r="4"/>'
});
const icon=key=>'<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">'+paths[key]+'</svg>';
function command(id,target,label,key){const b=byId(id);if(!b)return;b.classList.add('command-action');b.setAttribute('aria-label',label);b.title=b.title||label;b.innerHTML=icon(key)+'<span class="command-copy"><strong></strong></span>';b.querySelector('strong').textContent=label;target.append(b);return b;}
function section(panel,label){const s=document.createElement('section');s.className='command-section';s.setAttribute('aria-label',label);const h=document.createElement('h3');h.className='command-heading';h.textContent=label;const content=document.createElement('div');content.className='command-controls';s.append(h,content);panel.append(s);return content;}
// Nodes stay attached while being moved: original listeners and IDs stay valid.
const view=byId('ribbon-panel-view'),viewOld=[...view.children];view.classList.add('command-view');
const display=section(view,'Отображение');command('btn-toggle-ruler',display,'Линейка','ruler');command('btn-toggle-word-mode',display,'Скрыть боковую панель','focus');
const redField=byId('show-red-margins')?.closest('label');
if(redField){
  redField.className='command-warning-toggle';
  redField.title='Показать или скрыть вертикальную красную линию на листе';
  const explanation=document.createElement('span');
  explanation.id='red-margin-description';
  explanation.hidden=true;
  explanation.textContent='Переключает видимость линии. Ширина полей и положение текста остаются прежними.';
  display.prepend(redField);
  display.parentElement.append(explanation);
}
const pages=section(view,'Страницы');const pagination=view.querySelector('.page-pagination-controls');if(pagination){
  pagination.setAttribute('role','group');
  pagination.setAttribute('aria-label','Перелистывание страниц');
  pages.append(pagination);
  for(const id of ['btn-prev-page','btn-next-page']){
    const arrow=byId(id);
    if(arrow)arrow.setAttribute('aria-label',arrow.title);
  }
  byId('page-counter-label')?.setAttribute('aria-live','polite');
}const info=byId('canvas-info');if(info)pages.append(info);viewOld.forEach(n=>n.remove());
const syncView=()=>{for(const id of ['btn-toggle-ruler','btn-toggle-word-mode']){const b=byId(id);b.setAttribute('aria-pressed',String(b.classList.contains('active')));}const b=byId('btn-toggle-word-mode');b.querySelector('strong').textContent=document.querySelector('#tab-editor').classList.contains('word-mode')?'Показать боковую панель':'Скрыть боковую панель';};
for(const id of ['btn-toggle-ruler','btn-toggle-word-mode']){const b=byId(id);b.addEventListener('click',()=>queueMicrotask(syncView));new MutationObserver(()=>b.setAttribute('aria-pressed',String(b.classList.contains('active')))).observe(b,{attributes:true,attributeFilter:['class']});}syncView();
const check=byId('ribbon-panel-check'),old=[...check.children];check.classList.add('command-check');check.setAttribute('aria-labelledby','ribbon-tab-check');
const bounds=section(check,'Границы листа');const label=document.createElement('label');label.className='command-warning-toggle';const toggle=document.createElement('input');toggle.id='highlight-page-overflow';toggle.type='checkbox';label.append(toggle,document.createTextNode('Выход за лист — красным'));bounds.append(label);const count=document.createElement('span');count.id='page-overflow-status';count.className='command-status';count.setAttribute('role','status');count.setAttribute('aria-live','polite');bounds.append(count);
// Keep the original command handlers and IDs for keyboard search and other dialogs.
const letters=section(check,'Почерк');
command('refresh-letter-variants',letters,'Обновить варианты','variants');
command('font-diagnostics',letters,'Штрихи и дубли букв','report').title='Сравнить варианты и число точек в буквах почерка';
const reports=section(check,'Документ');
command('document-preflight',reports,'Проверить все листы','report');
command('document-print-changes',reports,'Сравнить с печатью','compare');
const files=document.querySelector('#project-file-menu .project-file-actions');
const versions=document.createElement('div');
versions.className='file-versions';
if(files)files.insertBefore(versions,byId('btn-clear-all'));
else reports.append(versions);
command('document-history',versions,'История версий','history');
command('document-snapshot',versions,'Сохранить снимок','snapshot');
// Optional modules append their original buttons after compactReviewReady.
function decorate(host,icons){
  if(!host)return;
  const pending=new Map(Object.entries(icons));
  const observer=new MutationObserver(update);
  function update(){
    for(const [key,name] of pending){
      const b=byId(key);
      if(!b||!host.contains(b))continue;
      if(!b.querySelector('svg')){
        const label=key==='handwriting-page-check'?'Высота и связки':b.textContent;
        if(key==='handwriting-page-check')b.title='Найти мелкие буквы и разрывы связок на листе';
        if(key==='paper-sample-open'&&byId('sidebar-panel-hand')){
          byId('sidebar-panel-hand').append(b);
          b.title='Одна фраза в трёх местах листа';
          pending.delete(key);
          continue;
        }
        b.classList.add('command-action');
        b.innerHTML=icon(name)+'<span class="command-copy"><strong></strong></span>';
        b.querySelector('strong').textContent=label;
      }
      pending.delete(key);
    }
    if(!pending.size)observer.disconnect();
  }
  observer.observe(host,{childList:true,subtree:true});
  update();
}
decorate(files,{'btn-save-project':'save','btn-load-project':'folder','user-backup-open':'archive','prepared-jobs-open':'test'});
decorate(letters,{'handwriting-page-check':'check','paper-sample-open':'sample'});
// The diagnostic dialog and the command finder share these actions.
const secondary=document.createElement('div');
secondary.id='review-secondary';
secondary.hidden=true;
check.append(secondary);
command('font-test-sheet',secondary,'Тест почерка','test');
command('document-timing',secondary,'Расчёт времени','time');
const feedback=byId('document-tools-status');if(feedback){feedback.classList.add('compact-feedback');check.append(feedback);}old.filter(n=>n!==feedback).forEach(n=>n.remove());
// Cache only preview warnings. No font, document geometry, or print path is changed.
const outside=p=>p[0]<-.01||p[1]<-.01||p[0]>ed.pageWidth+.01||p[1]>ed.pageHeight+.01;
// Keep the indicator out of the canvas and the plotted paths.
ed.revealReviewPoint=async function(x,y){
 if(!Number.isFinite(x)||!Number.isFinite(y))return;
 if(window.splitWriter?.mode==='writer')await window.splitWriter.open('split');
 await new Promise(resolve=>requestAnimationFrame(resolve));
 const wrap=this.canvas.parentElement,viewport=byId('canvas-viewport');
 const scale=this.zoomFactor*this.scale,origin=this.showRuler?this.rulerSize:0;
 const left=origin+scale*Math.max(0,Math.min(x,this.pageWidth));
 const top=origin+scale*Math.max(0,Math.min(y,this.pageHeight));
 byId('review-marker')?.remove();
 const marker=document.createElement('span');
 marker.id='review-marker';marker.setAttribute('aria-hidden','true');
 marker.style.left=left+'px';marker.style.top=top+'px';
 wrap.append(marker);
 const pageRect=this.canvas.getBoundingClientRect(),vp=viewport.getBoundingClientRect();
 viewport.scrollLeft+=pageRect.left-vp.left+left-viewport.clientWidth/2;
 viewport.scrollTop+=pageRect.top-vp.top+top-viewport.clientHeight/2;
 setTimeout(()=>marker.remove(),3000);
};
const locate=document.createElement('button');
locate.type='button';locate.id='review-locate';locate.className='btn btn-sm btn-tool';
locate.hidden=true;bounds.append(locate);
let cursor=0;
locate.onclick=()=>{
 const {hits}=ed.getBoundaryWarnings();
 if(!hits.length)return;
 const [x,y]=hits[cursor];
 ed.revealReviewPoint(x,y);
 count.textContent=`За листом · ${cursor+1} / ${hits.length}`;
 cursor=(cursor+1)%hits.length;
};
ed.getBoundaryWarnings=function(){toggle.checked=this.highlightPageOverflow!==false;const old=this._boundaryWarnings,strokes=this.renderedStrokes||[],lines=this.documentLines,problem=this.problemPreview;
 if(old&&old.strokes===strokes&&old.lines===lines&&old.problem===problem&&old.width===this.pageWidth&&old.height===this.pageHeight)return old;
 const bad=new Set(),points=new Map();
 strokes.forEach((stroke,i)=>{const point=stroke?.find(outside);if(point){bad.add(i);points.set(i,point);}});
 let glyphs=0;
 if(points.size)for(const layer of [{offset:this._textStrokeOffset||0,lines:lines||[]},...(problem?.text_layers||[])])for(const line of layer.lines||[])for(const run of [...(line.glyph_ranges||[]),...(line.formula_regions||[])]){
  const a=(layer.offset||0)+run.stroke_start,b=(layer.offset||0)+run.stroke_end;
  let first;
  for(let i=a;i<b;i++)if(points.has(i)){if(first===undefined)first=i;else points.delete(i);}
  if(first!==undefined){glyphs++;for(let i=a;i<b;i++)bad.add(i);}
 }
 const path=new Path2D();for(const i of bad){const stroke=strokes[i];if(!stroke?.length)continue;path.moveTo(...stroke[0]);for(const p of stroke.slice(1))path.lineTo(...p);}
 const hits=[...points.values()];
 const result={strokes,lines,problem,width:this.pageWidth,height:this.pageHeight,path,indices:bad,glyphs,hits};this._boundaryWarnings=result;
 cursor=0;locate.hidden=!hits.length;
 if(hits.length)locate.textContent=hits.length>1?'Показать по очереди':'Показать место';
 const message=hits.length?`За листом · ${hits.length}`:'На этом листе выходов нет';
 if(count.textContent!==(window.peroT?.(message)??message))count.textContent=message;
 return result;
};
ed.objectOutsidePage=(obj,preview)=>preview?.strokes?.some(st=>st.some(p=>outside([obj.x+p[0]*obj.width/preview.width,obj.y+p[1]*obj.height/preview.height])));
ed.drawBoundaryWarnings=function(ctx){if(!this.getBoundaryWarnings)return;const warning=this.getBoundaryWarnings();if(this.highlightPageOverflow===false)return;ctx.save();ctx.strokeStyle='#c62838';ctx.stroke(warning.path);ctx.restore();};
toggle.checked=ed.highlightPageOverflow!==false;toggle.onchange=()=>{ed.highlightPageOverflow=toggle.checked;ed.render();};ed.render();
window.compactReviewReady=true;
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
