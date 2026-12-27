(()=>{function init(){const e=window.editor;if(!e)return;
const host=document.getElementById('page-grid-type').parentElement;
const box=document.createElement('div');box.style='display:grid;gap:8px;margin-top:10px';
box.innerHTML='<label><input type="checkbox" id="show-red-margins"> Показать красную линию</label><div class="form-grid-2"><label>Поле слева, мм<input type="number" id="paper-margin-left" min="0" step="0.5"></label><label>Поле справа, мм<input type="number" id="paper-margin-right" min="0" step="0.5"></label></div>';
host.insertAdjacentElement('afterend',box);
const left=box.querySelector('#paper-margin-left'),right=box.querySelector('#paper-margin-right'),show=box.querySelector('#show-red-margins');
function sync(){left.value=e.marginLeft;right.value=e.marginRight;show.checked=e.showRedMargins!==false;}
show.setAttribute('aria-describedby','red-margin-description');
show.onchange=()=>{e.showRedMargins=show.checked;e.render();window.app?.flushAutosave?.();};
for(const [input,key,other] of [[left,'marginLeft','marginRight'],[right,'marginRight','marginLeft']])input.onchange=()=>{const value=Number(input.value);if(!Number.isFinite(value)){sync();return;}e[key]=Math.max(0,Math.min(value,e.pageWidth-e[other]-10));sync();e.triggerRecompile();e.render();};
const load=e.loadProjectState;
if(load)e.loadProjectState=function(...a){const result=load.apply(this,a);sync();return result;};
const render=e.render.bind(e);e.render=function(...a){if(document.activeElement!==left&&document.activeElement!==right)sync();return render(...a);};sync();
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
