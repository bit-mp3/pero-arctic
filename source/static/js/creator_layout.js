(()=>{function init(){
const b=window.fontBuilder;if(!b)return;const canvas=b.canvas,board=canvas.parentElement,container=board.parentElement;
const anchor=document.getElementById('join-enabled').closest('div');anchor.className='creator-anchors';anchor.removeAttribute('style');container.insertBefore(anchor,board);
const hint=document.getElementById('join-hint');hint.textContent='';hint.style.display='none';
const auto=document.getElementById('join-auto');auto.textContent='⚡ Авто';auto.title='Поставить точки для выбранной буквы';
anchor.insertBefore(auto,document.getElementById('join-clear'));
const clear=document.getElementById('join-clear');clear.textContent='×';clear.title='Удалить обе точки';
const left=document.createElement('div'),right=document.createElement('div');left.className='creator-side creator-left';right.className='creator-side creator-right';board.append(left,right);
for(const id of ['btn-glyph-undo','glyph-eraser'])left.append(document.getElementById(id));right.append(document.getElementById('btn-glyph-clear'));
document.getElementById('btn-glyph-undo').textContent='↶ Назад';
for(const side of ['in','out']){const clearOne=document.getElementById('join-clear-'+side);clearOne.textContent='×';clearOne.title=side==='in'?'Удалить только вход':'Удалить только выход';clearOne.setAttribute('aria-label',clearOne.title);anchor.querySelector('[data-mode="join_'+side+'"]').insertAdjacentElement('afterend',clearOne);}
const draw=anchor.querySelector('[data-mode="draw"]');draw.textContent='✎ Рисовать';left.prepend(draw);

const legend=board.querySelector('.drawing-guidelines-legend');legend.insertAdjacentHTML('beforeend','<span style="color:#16a34a">● Точка Входа</span><span style="color:#dc2626">● Точка Выхода</span>');
const style=document.createElement('style');style.textContent=`
#tab-font-creator .font-creator-layout{display:flex;overflow:hidden;height:calc(100vh - 80px);}
#tab-font-creator .glyph-picker-sidebar{width:320px;min-width:320px;max-width:320px;padding:10px;box-sizing:border-box;background:white;}
#tab-font-creator .glyph-drawing-container{display:flex;flex-direction:column;align-items:center;justify-content:flex-start;gap:8px;padding:12px;min-width:0;overflow-y:auto;background:#f1f5f9;}
#tab-font-creator .drawing-board-wrapper{position:relative;display:flex;flex-direction:column;align-items:center;box-sizing:border-box;width:714px;max-width:100%;padding:10px 14px;background:white;border:1px solid #cbd5e1;border-radius:8px;box-shadow:0 1px 3px #00000010;}
#glyph-canvas{width:460px!important;height:460px!important;max-width:100%;aspect-ratio:1;display:block;background:white;border:1px solid #cbd5e1;border-radius:4px;}
#tab-font-creator .glyph-drawing-header,#tab-font-creator .glyph-variant-selector-bar,#tab-font-creator .bounds-panel,#tab-font-creator .font-test-box{width:420px;max-width:100%;box-sizing:border-box;flex:none;}
#tab-font-creator .creator-anchors{display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:4px;width:460px;max-width:100%;padding:6px 8px;box-sizing:border-box;background:#f8fafc;border:1px solid #cbd5e1;border-radius:6px;font-size:11px;}
.creator-anchors>label{max-width:94px;line-height:15px;}.creator-anchors .btn{background:white;color:#334155;border:1px solid #cbd5e1;border-radius:4px;font-size:11px;min-height:32px;padding:3px 8px;}
.creator-anchors .btn.active{background:#dbeafe;border-color:#0f6cbd;}
.creator-extra{width:100%;font-size:10px;color:#64748b;}.creator-extra summary{cursor:pointer;text-align:right;}.creator-extra .btn{margin:4px;}
.creator-side{position:absolute;top:50%;transform:translateY(-50%);display:flex;flex-direction:column;gap:8px;width:90px;}.creator-left{left:14px;}.creator-right{right:14px;}
.creator-side .btn{min-height:44px;width:100%;justify-content:center;font-size:11px;border:1px solid #cbd5e1;background:white;border-radius:4px;color:#334155;}
.creator-side .btn[aria-pressed=true]{background:#0f6cbd!important;color:white!important;border-color:#084578!important;box-shadow:0 0 0 2px #0f6cbd30;}
#tab-font-creator .font-test-box>div:first-child{display:flex;flex-direction:column;align-items:stretch;gap:6px;}#tab-font-creator .font-test-box input{width:100%;box-sizing:border-box;}
#tab-font-creator .drawing-guidelines-legend{display:flex;flex-wrap:wrap;justify-content:center;gap:10px;font-size:10px;margin-top:6px;}
@media(max-width:1100px){#tab-font-creator .drawing-board-wrapper{padding:10px 72px;} .creator-side{width:56px;}.creator-left{left:7px;}.creator-right{right:7px;}#glyph-canvas{width:100%!important;height:auto!important;}}
`;document.head.append(style);b.renderGlyphBoard();
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();

