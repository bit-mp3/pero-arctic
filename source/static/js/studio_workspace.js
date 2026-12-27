/* A real workspace shell. Existing controls are moved once, never cloned. */
(()=>{function init(){
 const app=document.getElementById('app-container'),header=document.getElementById('top-bar'),workspace=document.getElementById('workspace'),nav=document.getElementById('main-nav');if(!app||!workspace||!nav)return;
 document.body.classList.add('workspace-redesign');
 const shell=document.createElement('div');shell.id='studio-shell';workspace.before(shell);shell.append(nav,workspace);
 const labels={editor:'Документ','font-creator':'Почерк',controller:'Плоттер',visualizer:'Печать'};
 const descriptions={editor:'Редактирование и подготовка листа','font-creator':'Алфавиты, варианты букв и соединения',controller:'Ручное управление плоттером',visualizer:'Предпросмотр и выполнение задания'};
 for(const b of nav.querySelectorAll('[data-tab]')){const old=b.textContent.trim();b.title=old;b.setAttribute('aria-label',old);for(const t of [...b.childNodes])if(t.nodeType===Node.TEXT_NODE)t.remove();const label=document.createElement('span');label.textContent=labels[b.dataset.tab];b.append(label);}
 const heading=document.createElement('div');heading.className='workspace-heading';heading.innerHTML='<strong id="workspace-mode">Рабочий лист</strong><span id="workspace-description">Редактирование и подготовка листа</span>';header.querySelector('.logo-group').after(heading);
 const update=()=>{const id=nav.querySelector('.active')?.dataset.tab||'editor';document.getElementById('workspace-mode').textContent=id==='editor'?'Рабочий лист':id==='font-creator'?'Конструктор почерка':labels[id];document.getElementById('workspace-description').textContent=descriptions[id];for(const b of nav.querySelectorAll('[data-tab]'))b.setAttribute('aria-current',b.dataset.tab===id?'page':'false');};nav.addEventListener('click',()=>queueMicrotask(update));update();
 const sidebar=document.querySelector('#tab-editor>.sidebar'),tabs=sidebar?.querySelector('.sidebar-categories');
 if(sidebar&&tabs){const title=document.createElement('div');title.className='inspector-heading';title.innerHTML='<strong>Свойства документа</strong><span>Текст, лист и почерк</span>';tabs.before(title);sidebar.querySelector('.sidebar-category-hint')?.remove();
  const textPanel=document.getElementById('sidebar-panel-text'),text=document.getElementById('document-text-input'),tools=textPanel?.querySelector('.doc-text-tools-bar');
  if(text&&tools){
    const source=document.createElement('details');
    source.id='source-text-panel';
    const summary=document.createElement('summary');
    summary.textContent='Исходный текст и формулы';
    text.before(source);
    source.append(summary,text,tools);
    text.setAttribute('aria-label','Исходный текст');

  }
 }
 const ribbonTop=document.querySelector('.ribbon-top');if(ribbonTop){const file=document.createElement('details');file.id='project-file-menu';file.innerHTML='<summary>Файл <span aria-hidden="true">⌄</span></summary><div class="project-file-actions" role="group" aria-label="Файлы проекта"></div>';ribbonTop.prepend(file);const content=file.querySelector('div');for(const id of ['btn-save-project','btn-load-project']){const b=document.getElementById(id);if(b){b.removeAttribute('style');content.append(b);}}content.addEventListener('click',e=>{if(e.target.closest('button'))file.open=false;});document.addEventListener('pointerdown',e=>{if(!file.contains(e.target))file.open=false;});document.addEventListener('keydown',e=>{if(e.key==='Escape'&&file.open){file.open=false;file.querySelector('summary').focus();}});}
 const footer=document.getElementById('sheet-carousel-bar');if(footer){const zoom=document.createElement('div');zoom.id='workspace-zoom';zoom.setAttribute('role','group');zoom.setAttribute('aria-label','Масштаб листа');for(const id of ['btn-zoom-out','btn-zoom-fit','btn-zoom-in']){const b=document.getElementById(id);if(b)zoom.append(b);}footer.querySelector('.carousel-actions-group')?.before(zoom);}
 for(const group of document.querySelectorAll('.ribbon-group')){const box=group.querySelector('.ribbon-group-controls');if(box&&!box.children.length)group.hidden=true;}
 const lines={left:[18,14,18,11],center:[18,12,18,12],right:[18,12,18,14],justify:[18,18,18,18]};for(const [align,widths] of Object.entries(lines)){const b=document.getElementById('paragraph-align-'+align);if(!b)continue;const label=b.textContent.trim();b.title=label;b.setAttribute('aria-label',label);let paths='';widths.forEach((w,i)=>{const start=align==='left'?3:align==='right'?21-w:(24-w)/2;paths+='<path d="M'+start+' '+(5+i*4)+'h'+w+'"/>';});b.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7">'+paths+'</svg>';}
 for(const [id,label,title] of [['paragraph-tab','⇥','Вставить табуляцию'],['paragraph-marks','¶','Показать пробелы и знаки абзаца'],['toolbar-font-gallery','Галерея','Открыть библиотеку почерков']]){const b=document.getElementById(id);if(b){b.textContent=label;b.title=title;b.setAttribute('aria-label',title);}}
 window.workspaceRedesignReady=true;
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
