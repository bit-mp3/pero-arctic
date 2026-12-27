(()=>{
function init(){const sidebar=document.querySelector('#tab-editor .sidebar');if(!sidebar)return;
const sections=[...sidebar.querySelectorAll(':scope > .sidebar-section')],groups=[['text','Текст','text-input'],['hand','Почерк','font-select'],['image','Рисунки','file-image-input']];
const nav=document.createElement('div');nav.className='sidebar-categories';nav.setAttribute('role','tablist');nav.setAttribute('aria-label','Разделы настроек документа');sidebar.prepend(nav);
const panels=[],buttons=[];
for(const [id,label,control] of groups){const section=sections.find(s=>s.querySelector('#'+control))|| (id==='text'?sections[0]:id==='image'?sections[sections.length-1]:null);if(!section)continue;
const button=document.createElement('button');button.type='button';button.id='sidebar-category-'+id;button.textContent=label;button.setAttribute('role','tab');nav.append(button);buttons.push(button);
const panel=document.createElement('div');panel.className='sidebar-category-panel';panel.id='sidebar-panel-'+id;panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby',button.id);button.setAttribute('aria-controls',panel.id);section.before(panel);panel.append(section);panels.push(panel);
button.onclick=()=>select(id);button.onkeydown=e=>{if(!['ArrowLeft','ArrowRight'].includes(e.key))return;e.preventDefault();const index=(buttons.indexOf(button)+(e.key==='ArrowRight'?1:-1)+buttons.length)%buttons.length;buttons[index].click();buttons[index].focus();};}
function select(id){for(const panel of panels)panel.hidden=panel.id!=='sidebar-panel-'+id;for(const b of buttons){const active=b.id==='sidebar-category-'+id;b.setAttribute('aria-selected',String(active));b.tabIndex=active?0:-1;}try{localStorage.setItem('pero-sidebar-category',id);}catch{}sidebar.scrollTop=0;}
let saved='text';try{saved=localStorage.getItem('pero-sidebar-category')||'text';}catch{}select(buttons.some(b=>b.id==='sidebar-category-'+saved)?saved:'text');
const oldImageControls=window.editor.updateImageControlsUI.bind(window.editor);window.editor.updateImageControlsUI=(image,...args)=>{if(image)select('image');return oldImageControls(image,...args);};
const hint=document.createElement('p');hint.className='sidebar-category-hint';hint.textContent='Выберите раздел сверху. Настройки применяются к листу и сохраняются автоматически.';nav.after(hint);
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
