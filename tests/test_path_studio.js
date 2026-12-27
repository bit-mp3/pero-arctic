/* node --test tests/test_path_studio.js. Pure geometry and document handoff. */
const test=require('node:test');
const assert=require('node:assert/strict');
const {Draft,accepts,countNodes,closed,contourKey}=require('../source/static/js/path_studio.js');
const shape=(strokes,extras={})=>({id:'s',x:10,y:15,width:80,height:20,orig_width:160,orig_height:10,min_x:10,min_y:3,page:2,strokes,...extras});
const square=[[10,3],[30,3],[30,8],[10,8],[10,3]];
const line=[[40,4],[50,5],[60,5],[70,6]];
const mm=(d,p)=>[d.u(p),d.v(p)];

test('physical millimetres, picking, and closed seam editing',()=>{
  const sk=shape([square,line]);
  const d=new Draft(sk);
  assert.deepEqual(mm(d,square[2]),[10,10]);
  assert.deepEqual(d.hit(0,0,.2),{index:0,node:0});
  assert.equal(d.hit(5,0,.2).segment,0);
  assert.equal(d.hit(90,40,.1),null);
  assert.equal(d.hit(10,4,.2,false).t,.4);
  d.replace(d.moved(3.2,2));
  assert.deepEqual(d.line[0],[16.4,4]);
  assert.deepEqual(d.line.at(-1),d.line[0]);
  assert.deepEqual(sk.strokes[0][0],[10,3]);
  assert.equal(countNodes(d.line),4);
  assert.ok(d.removeNode());assert.ok(closed(d.line));
  assert.equal(d.canRemoveNode,false);
  assert.throws(()=>d.moved(81,1),/bounds/);
  d.undo();d.undo();assert.strictEqual(d.paths,sk.strokes);
  d.undo(true);assert.deepEqual(d.line[0],[16.4,4]);
  d.insert(0,.5);assert.equal(d.future.length,0);
});

test('open paths can reverse, change order, be split and joined without a new line',()=>{
  const d=new Draft(shape([square,line]));
  d.pick(1,1);d.reverse();
  assert.equal(d.node,2);assert.deepEqual(d.point,line[1]);
  d.reorder(0);assert.equal(d.index,0);
  const old=d.line;
  d.split();assert.equal(d.paths.length,3);assert.equal(d.index,1);
  d.pick(0);d.merge();assert.deepEqual(d.line,old);
  assert.throws(()=>d.merge(),/join/);
  d.removePath();assert.deepEqual(d.paths,[square]);
  assert.throws(()=>d.removePath(),/last/);
  d.undo();assert.deepEqual(d.line,old);
  assert.equal(d.stats().ink,d.before.ink);
  assert.equal(d.stats().air,d.before.air);
  d.reverse();
  assert.notEqual(d.stats().air,d.before.air);
});

test('exact duplicates include reversed open lines and rotated ring start, never nearby contours',()=>{
  const rotated=[[30,8],[30,3],[10,3],[10,8],[30,8]];
  const near=structuredClone(line);near[2][1]+=.000001;
  const d=new Draft(shape([line,square,near,rotated,[...line].reverse(),square]));
  d.pick(3,2);
  assert.deepEqual([...d.duplicates()],[[3,1],[4,0],[5,1]]);
  assert.equal(d.dirty,false);
  assert.equal(d.deduplicate(),3);
  assert.deepEqual(d.paths,[line,square,near]);
  assert.equal(d.index,1);
  assert.equal(d.deduplicate(),0);
  d.undo();assert.equal(d.paths.length,6);
  assert.equal(d.index,3);assert.equal(d.node,2);
  assert.notEqual(contourKey(square.slice(0,-1)),contourKey(square));
  for(let n=3;n<25;n++){
    const ring=Array.from({length:n},(_,i)=>[i%3,i%4]);
    const key=contourKey([...ring,ring[0]]);
    for(let i=1;i<n;i++){
      const alt=ring.slice(i).concat(ring.slice(0,i));alt.push(alt[0]);
      assert.equal(contourKey(alt),key);assert.equal(contourKey(alt.reverse()),key);
    }
  }
});

test('RDP uses scaled paper units for both axes and keeps endpoints and small rings',()=>{
  const horizontal=[[10,3],[35,3.04],[60,3]]; // 0.08 mm on paper
  const vertical=[[80,3],[80.08,4],[80,6]]; // 0.04 mm on paper
  const d=new Draft(shape([horizontal,vertical,square]));
  assert.equal(d.simplify(.05,false),0);
  assert.equal(d.simplify(.05,true),1);
  assert.deepEqual(d.paths[0],horizontal);assert.deepEqual(d.paths[1],[[80,3],[80,6]]);
  assert.equal(d.simplify(.081,true),1);
  assert.equal(d.simplify(5,true),0);
  assert.deepEqual(d.paths[2],square);
  assert.throws(()=>d.simplify(NaN,true),/tolerance/);
  const tiny=[[10,3],[10.1,3],[10.2,3.5],[10.3,3.2],[10,3]];
  assert.equal(new Draft(shape([tiny])).simplify(3,true),0);
});

test('sawtooth processing is bounded and does not commit partial changes',()=>{
  const many=Array.from({length:30000},(_,i)=>[10+i/250,4+i%2]);
  const src=shape([[[10,3],[11,4],[12,5]],many]);
  const d=new Draft(src);
  assert.throws(()=>d.simplify(.001,true),/complex/);
  assert.equal(d.past.length,0);assert.strictEqual(d.paths,src.strokes);
  d.pick(0);assert.equal(d.simplify(.01,false),1);
});

test('special drawings and invalid input are refused without editing the source',()=>{
  for(const vector of [{type:'qr'},{type:'technical'},{type:'cells'}])
    assert.equal(accepts(shape([square],{vector})),false);
  assert.ok(accepts(shape([square],{vector:{type:'drawing'}})));
  assert.equal(accepts(shape([line],{ocr_label:true})),false);
  assert.throws(()=>new Draft(shape([[[NaN,0],[1,1]]])),/invalid/);
  assert.throws(()=>new Draft(shape([square],{width:0})),/invalid/);
  assert.throws(()=>new Draft(shape(Array(90001).fill(square))),/complex/);
});

test('one existing history item, no input mutation, no shape metadata loss',()=>{
  const sk=shape([square,line],{vector:{type:'drawing',guide:true},color:'blue',wrap:false});
  const original=structuredClone(sk),d=new Draft(sk),log=[];
  global.window={arcticTools:{T:(_,en)=>en},app:{flushAutosave:()=>log.push('save')}};
  try{
    const ed={activePageIdx:2,sketches:[sk],history:{push:label=>{assert.deepEqual(sk,original);log.push(label);}},
      triggerRecompile:()=>log.push('compile'),render:()=>log.push('render')};
    assert.equal(d.commit(ed,2),false);
    d.pick(1);d.reverse();d.reorder(0);d.insert(1);
    assert.throws(()=>d.commit(ed,1),/changed/);
    assert.deepEqual(sk,original);assert.equal(d.commit(ed,2),true);
    assert.deepEqual(log,['Edit paths','compile','render','save']);
    assert.equal(ed.selectedSketchId,sk.id);
    assert.deepEqual({...sk,strokes:original.strokes},original);
    assert.deepEqual(d.original,original.strokes);
    assert.throws(()=>d.commit(ed,2),/changed/);
  }finally{delete global.window;}
});
