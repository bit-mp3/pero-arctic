/* Arrange the existing constructor controls; keep IDs, handlers and drawing geometry. */
(()=>{'use strict';function init(){
 const b=window.fontBuilder||window.fontStudio,header=document.querySelector('.font-creator-header');if(!b||!header||header.classList.contains('creator-action-panel'))return;
 const offline=!!window.fontStudio,$=id=>document.getElementById(id),box=header.querySelector('.font-save-box'),name=$('custom-font-name');
 const save=$(offline?'html-save':'btn-save-custom-font'),saveAs=$(offline?'html-save-as':'creator-save-as');
 const fresh=$(offline?'html-new':'creator-new'),open=$(offline?'btn-import-font-json':'creator-open'),download=$(offline?'btn-export-font-json':'creator-download'),share=$('builder-share'),fill=$('builder-font-fill-open');
 const gallery=$('btn-open-font-manager')||$('btn-sidebar-font-manager-trigger');if(!box||!name||!save||!saveAs||!gallery)return;
 const title=header.querySelector('h3'),titleRow=title.parentElement===header?title:title.parentElement;titleRow.classList.add('creator-title-row');
 const known=new Set([gallery,save,saveAs,fresh,open,download,share,fill]),legacy=document.createElement('div');legacy.className='creator-legacy-actions';legacy.hidden=true;
 const alternate=offline?$('btn-export-font-plotfont'):null;
 for(const node of header.querySelectorAll('button,input[type=file]'))if(!known.has(node)&&node!==alternate)legacy.append(node);
 gallery.textContent='Галерея почерков';gallery.classList.add('btn','btn-sm','btn-secondary','creator-library-button');gallery.removeAttribute('style');name.setAttribute('aria-label','Название почерка');
 const hint=box.querySelector('small');if(hint){hint.classList.add('creator-save-hint');hint.removeAttribute('style');}
 const saveRow=document.createElement('div');saveRow.className='creator-save-row';saveRow.append(save,saveAs);box.removeAttribute('style');box.replaceChildren(name,saveRow);if(hint)box.append(hint);
 const files=document.createElement('section');files.className='creator-files';files.setAttribute('aria-label','Файлы и передача почерка');const heading=document.createElement('h4');heading.textContent='Файлы и передача';files.append(heading);
 const grid=document.createElement('div');grid.className='creator-files-grid';files.append(grid);
 for(const [node,label] of [[fresh,'Новый почерк'],[open,'Открыть JSON'],[download,'Скачать JSON'],[share,'Поделиться с другом']])if(node){node.textContent=label;node.removeAttribute('style');node.classList.remove('btn-primary');node.classList.add('btn-secondary');grid.append(node);}
 if(alternate){const more=document.createElement('details');more.className='creator-file-formats';const summary=document.createElement('summary');summary.textContent='Другой формат';alternate.textContent='Скачать .plotfont';alternate.removeAttribute('style');more.append(summary,alternate);files.append(more);}
 header.replaceChildren(titleRow,gallery,box,files);if(fill)header.append(fill);header.append(legacy);header.classList.add('creator-action-panel');
 const emphasis=()=>{save.classList.toggle('btn-primary',!save.disabled);save.classList.toggle('btn-secondary',save.disabled);saveAs.classList.toggle('btn-primary',save.disabled&&!saveAs.disabled);saveAs.classList.toggle('btn-secondary',!save.disabled||saveAs.disabled);};
 new MutationObserver(emphasis).observe(save,{attributes:true,attributeFilter:['disabled']});new MutationObserver(emphasis).observe(saveAs,{attributes:true,attributeFilter:['disabled']});emphasis();
 window.creatorSidebarReady=true;
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
