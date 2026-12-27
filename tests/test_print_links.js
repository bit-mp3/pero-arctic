/* No physical ports or browser. Exercise the real asynchronous launch path. */
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const responses=[],events=[],sent=[];
let unlocked;
const document={getElementById:()=>null,documentElement:{lang:'en'}};
const window={editor:{documentId:'p1',activePageIdx:0,flushCompilation:()=>new Promise(resolve=>{unlocked=resolve;})},
  app:{isConnected:true,onJobCompleted:()=>events.push('complete')},
  arcticRun:{clear:()=>events.push('clear')},missingGlyphs:{show:()=>false}};
const fetch=async path=>{assert.equal(path,'/api/print-session');return {ok:true,json:async()=>responses.shift()};};
const V=vm.runInNewContext(fs.readFileSync(require.resolve('../source/static/js/visualizer.js'),'utf8')+'\nVisualizer',{window,document,fetch,alert:x=>events.push(x)});
const v=Object.assign(Object.create(V.prototype),{simulationPageKey:'p1:0',_requestEpoch:0,link:'SIM',updateRestartLabel:()=>{},
  _sendPrint:async input=>sent.push(input),updateProgress:p=>events.push(p),finishRelativeJob:kind=>events.push(kind)});
const token={boot:'A',epoch:7};
async function run(){
  responses.push({link:'SIM',token});
  const first=v.startPrint();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(typeof unlocked,'function');
  window.app.nextPrintPage={page:1,link:'SIM'};
  v.changeLink('COM');
  unlocked(true);
  await first;
  assert.equal(window.app.nextPrintPage,null);
  assert.deepEqual(sent,[]);
  assert.equal(v._startingPrint,false);
  assert.ok(events.includes('clear'));
  responses.push({link:'OTHER',token});
  await v.startPrint();
  assert.equal(sent.length,0);
  assert.ok(events.some(x=>x.includes('Connection changed')));
  window.editor.flushCompilation=async()=>true;
  responses.push({link:'COM',token});
  await v.startPrint();
  assert.equal(sent.length,1);
  assert.deepEqual(sent[0],token);
  const completed={token,completed:true};
  const status={streaming:false,progress:{},session:{phase:'complete',last:completed}};
  v._activePrintToken=token;v.printJob={};
  v.reconcile({...status,session:{phase:'complete',last:{...completed,token:{boot:'A',epoch:6}}}});
  assert.equal(v._activePrintToken,token);
  v.reconcile(status);v.reconcile(status);
  assert.equal(events.filter(x=>x==='complete').length,1);
  assert.equal(v._activePrintToken,null);
  v._activePrintToken=token;v.reconcile({...status,session:{last:{...completed,kind:'paper-sample'}}});
  assert.equal(events.filter(x=>x==='paper-sample').length,1);
  v._activePrintToken=token;
  v.reconcile({...status,session:{last:{token,completed:false}}});
  assert.equal(events.at(-1).failed,true);
  assert.equal(sent.length,1);
  console.log('PASS disconnect during compile, SIM swap, normal launch and missed completion, sample and cancellation');
}
run().catch(e=>{console.error(e);process.exitCode=1;});
