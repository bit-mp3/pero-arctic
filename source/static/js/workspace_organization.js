/* One location for page setup; insertion leads directly to object properties. */
(()=>{function init(){
const $=id=>document.getElementById(id),page=$('page-preset')?.closest('.sidebar-section'),layout=$('ribbon-panel-layout'),image=$('sidebar-panel-image');if(!page||!layout||!image)return;
const dialog=document.createElement('dialog');dialog.id='page-settings-dialog';dialog.className='builder-dialog';dialog.setAttribute('aria-labelledby','page-settings-title');
const title=document.createElement('h2');title.id='page-settings-title';title.textContent='Размер и ориентация листа';const close=document.createElement('button');close.type='button';close.className='btn btn-primary';close.textContent='Готово';
for(const [id,label] of [['page-preset','Тип листа'],['page-w','Ширина листа, мм'],['page-h','Высота листа, мм'],['print-rotation','Поворот при печати'],['page-grid-type','Фон листа']])$(id)?.setAttribute('aria-label',label);const redundantGrid=$('page-grid-type')?.closest('.form-row');
if(redundantGrid)redundantGrid.hidden=true;
dialog.append(title,page,close);document.body.append(dialog);page.hidden=false;page.removeAttribute('role');page.removeAttribute('aria-labelledby');

const open=document.createElement('button');open.type='button';open.id='open-page-settings';open.className='btn btn-secondary';open.textContent='Размер и поворот…';open.setAttribute('aria-haspopup','dialog');open.onclick=()=>{page.hidden=false;dialog.showModal();$('page-preset').focus();};
(layout.querySelector('[data-section="format"] .command-controls')||layout).append(open);close.onclick=()=>dialog.close();dialog.addEventListener('close',()=>open.focus());
const properties=document.createElement('button');properties.id='open-image-properties';properties.type='button';properties.className='btn btn-secondary';properties.textContent='Настройки изображения';properties.title='Способ отрисовки, обрезка, обтекание и размер выбранного изображения';
const empty=document.createElement('p');empty.id='image-properties-empty';empty.textContent='Выберите изображение на листе или добавьте новое через «Вставка → Изображение».';empty.setAttribute('role','status');image.prepend(empty);
properties.onclick=()=>{
if(window.splitWriter?.mode==='writer')window.splitWriter.open('split');
if($('tab-editor').classList.contains('word-mode')&&!document.body.classList.contains('split-workspace'))$('btn-toggle-word-mode').click();
const nav=$('sidebar-category-image');nav.click();if(document.body.classList.contains('split-workspace'))document.body.classList.add('split-inspector');if(matchMedia('(max-width:800px)').matches){$('tab-editor').classList.add('mobile-settings-open');const toggle=$('mobile-settings-toggle');toggle?.setAttribute('aria-expanded','true');if(toggle)toggle.textContent='Закрыть настройки';}image.scrollIntoView({block:'nearest'});$('img-render-mode').focus();};
empty.tabIndex=-1;const art=document.querySelector('#ribbon-panel-insert [data-section="art"] .command-controls');art?.append(properties);
const imageTab=$('sidebar-category-image');if(imageTab)imageTab.textContent='Изображение';
const section=image.querySelector('.section-title');if(section)section.textContent='Свойства изображения';
function sync(){const selected=!$('image-controls-panel').classList.contains('hidden');empty.hidden=selected;properties.hidden=!selected;properties.disabled=!selected;properties.title=selected?'Способ отрисовки, обрезка и обтекание выбранного изображения':'Сначала выберите изображение на листе';}
new MutationObserver(sync).observe($('image-controls-panel'),{attributes:true,attributeFilter:['class']});sync();
// Sidebar navigation retains its original handlers; never let them hide the page dialog content.

const heading=document.querySelector('.inspector-heading span');if(heading)heading.textContent='Текст, почерк и выбранные объекты';
const style=document.createElement('style');style.textContent='#page-settings-dialog{width:min(480px,calc(100vw - 32px));max-height:85dvh;overflow:auto;overscroll-behavior:contain}#page-settings-dialog #sidebar-panel-page{display:block!important}#page-settings-dialog .sidebar-section{padding:0;border:0}#page-settings-dialog .section-title,#page-settings-dialog [hidden]{display:none!important}#page-settings-dialog>button{margin-top:16px}#open-page-settings{min-height:26px;padding:3px 8px;font-size:11px}#open-image-properties{min-height:28px;font-size:11px;white-space:normal}#ribbon-panel-insert [data-section=art] .command-controls{display:grid;grid-template-columns:auto auto;gap:4px}#open-image-properties{grid-column:1/-1}#image-properties-empty{font-size:12px;line-height:1.5;color:var(--text-muted,#536170)}@media(max-width:800px){body.split-workspace.split-inspector #tab-editor:not(.mobile-settings-open)>.sidebar{display:none!important}body.split-workspace #tab-editor.mobile-settings-open>.sidebar{display:flex!important}}';document.head.append(style);
window.workspaceOrganizationReady=true;
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
