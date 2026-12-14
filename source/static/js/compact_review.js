/* Compact ribbon surfaces. Preserve every existing command and its handler. */
(()=>{async function init(){
while(!window.commandRibbonReady||!window.documentToolsReady)await new Promise(r=>setTimeout(r,30));
const ed=window.editor,byId=id=>document.getElementById(id);
const paths={view:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M8 4v16"/>',page:'<path d="M6 3h9l4 4v14H6zM15 3v5h4"/>',ruler:'<path d="M3 8h18v8H3zM7 8v4m5-4v4m5-4v4"/>',focus:'<path d="M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5"/>',history:'<path d="M3 11a9 9 0 1 1 3 8M3 4v7h7m2-4v6l4 2"/>',variants:'<path d="M3 7h14l-3-3m3 3l-3 3M21 17H7l3 3m-3-3l3-3"/>',test:'<path d="M5 3h14v18H5zM8 8h8M8 12h8M8 16h4"/>',report:'<path d="M5 3h14v18H5zM8 8h8M8 12h8M8 16h4"/>',save:'<path d="M4 3h14l3 3v15H3V3zM7 3v6h10V3M7 21v-8h10v8"/>',compare:'<path d="M10 3H3v18h7M14 3h7v18h-7M12 2v20M6 8h2m8 0h2M6 13h2m8 0h2"/>',time:'<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>'};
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
const letters=section(check,'Почерк');command('refresh-letter-variants',letters,'Обновить варианты','variants');command('font-diagnostics',letters,'Диагностика почерка','report');command('font-test-sheet',letters,'Тест почерка','test');
const versions=section(check,'Документ');command('document-history',versions,'История','history');command('document-snapshot',versions,'Снимок','save');
const more=section(check,'Дополнительно');const details=document.createElement('details');details.className='command-more';details.innerHTML='<summary>Ещё инструменты</summary><div class="command-more-menu"></div>';more.append(details);const menu=details.querySelector('div');command('document-preflight',menu,'Подробный отчёт','report');command('document-print-changes',menu,'Сравнить с печатью','compare');command('document-timing',menu,'Расчёт времени','time');menu.addEventListener('click',e=>{if(e.target.closest('button'))details.open=false;});document.addEventListener('pointerdown',e=>{if(!details.contains(e.target))details.open=false;});document.addEventListener('keydown',e=>{if(e.key==='Escape'&&details.open){details.open=false;details.querySelector('summary').focus();}});const feedback=byId('document-tools-status');if(feedback){feedback.classList.add('compact-feedback');check.append(feedback);}old.filter(n=>n!==feedback).forEach(n=>n.remove());
// Cache only preview warnings. No font, document geometry, or print path is changed.
const outside=p=>p[0]<-.01||p[1]<-.01||p[0]>ed.pageWidth+.01||p[1]>ed.pageHeight+.01;
ed.getBoundaryWarnings=function(){toggle.checked=this.highlightPageOverflow!==false;const old=this._boundaryWarnings,strokes=this.renderedStrokes||[],lines=this.documentLines,problem=this.problemPreview;
 if(old&&old.strokes===strokes&&old.lines===lines&&old.problem===problem&&old.width===this.pageWidth&&old.height===this.pageHeight)return old;
 const bad=new Set();strokes.forEach((stroke,i)=>{if(stroke?.some(outside))bad.add(i);});let glyphs=0;
 for(const layer of [{offset:this._textStrokeOffset||0,lines:lines||[]},...(problem?.text_layers||[])])for(const line of layer.lines||[])for(const run of [...(line.glyph_ranges||[]),...(line.formula_regions||[])]){
  const a=(layer.offset||0)+run.stroke_start,b=(layer.offset||0)+run.stroke_end;let hit=false;for(let i=a;i<b;i++)if(bad.has(i)){hit=true;break;}if(hit){glyphs++;for(let i=a;i<b;i++)bad.add(i);}
 }
 const path=new Path2D();for(const i of bad){const stroke=strokes[i];if(!stroke?.length)continue;path.moveTo(...stroke[0]);for(const p of stroke.slice(1))path.lineTo(...p);}
 const result={strokes,lines,problem,width:this.pageWidth,height:this.pageHeight,path,indices:bad,glyphs};this._boundaryWarnings=result;
 const message=bad.size?`За листом: ${glyphs?glyphs+' симв. / формул':bad.size+' штрихов'}`:'На этом листе выходов нет';if(count.textContent!==message)count.textContent=message;return result;
};
ed.objectOutsidePage=(obj,preview)=>preview?.strokes?.some(st=>st.some(p=>outside([obj.x+p[0]*obj.width/preview.width,obj.y+p[1]*obj.height/preview.height])));
ed.drawBoundaryWarnings=function(ctx){if(!this.getBoundaryWarnings)return;const warning=this.getBoundaryWarnings();if(this.highlightPageOverflow===false)return;ctx.save();ctx.strokeStyle='#c62838';ctx.stroke(warning.path);ctx.restore();};
toggle.checked=ed.highlightPageOverflow!==false;toggle.onchange=()=>{ed.highlightPageOverflow=toggle.checked;ed.render();};ed.render();
window.compactReviewReady=true;
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
