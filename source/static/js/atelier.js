/* Visible pen controls and predictable header menu dismissal. */
(()=>{function init(){
const nav=document.getElementById('main-nav'),pen=document.querySelector('.quick-pen-header');
if(nav&&pen&&!window.PERO_TEXT_DRAFT){const dock=document.createElement('section');dock.id='pen-dock';dock.setAttribute('role','group');dock.setAttribute('aria-label','Управление пером');const title=document.createElement('strong');title.textContent='Перо';dock.append(title,pen);nav.append(dock);pen.querySelectorAll('.quick-val-group').forEach((g,i)=>{g.firstElementChild.textContent=i?'Касание':'Подъём';});}
const menus=['appearance-menu'].map(id=>document.getElementById(id)).filter(Boolean);
document.addEventListener('pointerdown',e=>{for(const menu of menus)if(menu.open&&!menu.contains(e.target))menu.open=false;});
document.addEventListener('keydown',e=>{if(e.key!=='Escape')return;for(const menu of menus)if(menu.open){menu.open=false;menu.querySelector('summary')?.focus();}});
window.atelierReady=true;
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
