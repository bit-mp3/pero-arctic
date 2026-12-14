/* Restore only the cancelled UI state, never a motion/connection command. */
(()=>{async function init(){await window.app.sessionReady;
try{const r=await fetch('/api/print-session'),session=await r.json(),v=window.visualizer;if(!r.ok||!v||session.phase!=='cancelled'||v._startingPrint||v.isStreaming||v._activePrintToken)return;
v.cancelledByUser=true;v.pendingStrokes=null;v.pendingGcode=null;v.pendingStats=null;v.setStartStrokeIndex(0);v.lastStreamingStrokeIndex=0;v.interruptedStrokeIndex=null;
document.getElementById('print-interrupted-banner')?.classList.add('hidden');document.getElementById('flip-page-modal')?.classList.add('hidden');
v.updateRestartLabel();
}catch(e){console.warn('Не удалось прочитать состояние отмены',e);}finally{window.printSafetyReady=true;}
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
