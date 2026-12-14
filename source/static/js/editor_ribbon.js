(()=>{
function init(){
const area=document.querySelector('#tab-editor .editor-area'),source=area?.querySelector('.editor-toolbar'),font=document.getElementById('text-font-toolbar'),paragraph=document.getElementById('paragraph-toolbar');if(!source||!font||!paragraph)return;
const ribbon=document.createElement('div');ribbon.id='editor-ribbon';source.before(ribbon);
const top=document.createElement('div');top.className='ribbon-top';ribbon.append(top);
const history=document.createElement('div');history.className='ribbon-history';top.append(history);
for(const id of ['btn-undo','btn-redo'])history.append(document.getElementById(id));
const nav=document.createElement('div');nav.className='ribbon-tabs';nav.setAttribute('role','tablist');nav.setAttribute('aria-label','Инструменты документа');top.append(nav);
const panels={},tabs={};
for(const [id,label] of [['home','Главная'],['insert','Вставка'],['layout','Разметка'],['view','Вид']]){
 const tab=document.createElement('button');tab.id='ribbon-tab-'+id;tab.type='button';tab.textContent=label;tab.setAttribute('role','tab');nav.append(tab);tabs[id]=tab;
 const panel=document.createElement('div');panel.id='ribbon-panel-'+id;panel.className='ribbon-panel';panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby',tab.id);tab.setAttribute('aria-controls',panel.id);ribbon.append(panel);panels[id]=panel;
 tab.onmousedown=e=>e.preventDefault();tab.onclick=()=>choose(id);tab.onkeydown=e=>{if(!['ArrowLeft','ArrowRight'].includes(e.key))return;e.preventDefault();const keys=Object.keys(tabs),index=(keys.indexOf(id)+(e.key==='ArrowRight'?1:-1)+keys.length)%keys.length;choose(keys[index]);tabs[keys[index]].focus();};}
const print=document.getElementById('btn-generate-gcode');print.textContent='В печать';print.classList.add('ribbon-print');top.append(print);
function group(panel,title){const box=document.createElement('section');box.className='ribbon-group';box.setAttribute('aria-label',title);const content=document.createElement('div');content.className='ribbon-group-controls';box.append(content);const caption=document.createElement('small');caption.className='ribbon-caption';caption.textContent=title;box.append(caption);panels[panel].append(box);return content;}
function move(id,target,wrapper=false){const node=document.getElementById(id);if(!node)return;target.append(wrapper?(node.closest('label')||node):node);}
const page=group('layout','Лист'),margins=group('layout','Поля'),compact=group('layout','Интервалы и плотность'),starts=group('layout','Начало строк');
source.querySelector('[data-preset]')?.parentElement && page.append(source.querySelector('[data-preset]').parentElement);
source.querySelector('[data-grid]')?.parentElement && page.append(source.querySelector('[data-grid]').parentElement);
move('toolbar-page-top-margin',margins,true);move('toolbar-page-bottom-margin',margins,true);move('toolbar-remove-bottom-margin',margins);
move('toolbar-line-spacing',compact,true);move('compact-lines-gap',compact,true);move('compact-lines-button',compact);move('remove-blank-lines',compact);move('compact-lines-status',compact);move('paragraph-start-drift',starts,true);
const insert=group('insert','Добавить на лист');for(const id of ['btn-toolbar-add-formula','btn-toolbar-add-image','btn-toolbar-add-graph','btn-toolbar-add-table','btn-toolbar-draw-sketch','btn-toolbar-add-code'])move(id,insert);
const task=group('insert','Задача');move('problem-template-open',task);const quick=document.getElementById('problem-edit-intro')?.parentElement;if(quick)task.append(quick);
const files=group('insert','Документ');move('btn-upload-doc',files);move('btn-clear-all',files);
const view=group('view','Масштаб');for(const id of ['btn-zoom-out','btn-zoom-fit','btn-zoom-in'])move(id,view);
const show=group('view','Отображение');move('btn-toggle-ruler',show);move('btn-toggle-word-mode',show);
const pages=group('view','Страницы');const pagination=source.querySelector('.page-pagination-controls');if(pagination)pages.append(pagination);move('canvas-info',pages);
const handwriting=group('home','Почерк');handwriting.append(font);const formatting=group('home','Абзац');formatting.append(paragraph);
for(const status of ['font-preference-status','paragraph-hint','project-save-status']){const el=document.getElementById(status);if(el){el.classList.add('ribbon-secondary-status');el.title=el.textContent;}}
source.hidden=true;source.classList.add('ribbon-retired-toolbar');
function choose(id){for(const key in panels){const active=key===id;panels[key].hidden=!active;tabs[key].setAttribute('aria-selected',String(active));tabs[key].tabIndex=active?0:-1;}window.dispatchEvent(new Event('resize'));}
choose('home');
// Manual pen controls are docked visibly in the side rail by atelier.js.
window.editorRibbonReady=true;
}
if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
