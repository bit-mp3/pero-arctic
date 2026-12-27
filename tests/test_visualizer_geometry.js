/* Deterministic check of the actual display transform, grid phase and hit target. */
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const V=vm.runInNewContext(fs.readFileSync(require.resolve('../source/static/js/visualizer.js'),'utf8')+'\nVisualizer');
const page=Object.create(V.prototype);
page.scale=2;
page.canvas={width:420,height:594,getBoundingClientRect:()=>({left:9,top:15,width:630,height:594})};
page.strokes=[[[0,0],[100,0]],[[20,5],[21,5]],[[42,10]],[],[[60,11],[60,11],[62,11]]];
const hit=(px,py)=>page._hitStroke({clientX:9+px*3,clientY:15+py*2});
assert.equal(hit(20,0),0);
assert.equal(hit(45,0),0);
assert.equal(hit(20,5),1);
assert.equal(hit(42,10),2);
assert.equal(hit(61,11),4);
assert.equal(hit(20,40),-1);
page.stats={precision_matrix:[.96,.1,-.12,1.05],print_origin_x:10,print_origin_y:20};
const det=.96*1.05+.12*.1;
assert.equal(hit(10+(1.05*20+.12*5)/det,20+(.96*5-.1*20)/det),1);
page.stats={print_origin_x:10,print_origin_y:20,paper_skew_degrees:90};
assert.equal(hit(15,0),1);
page.subset={mask:[1]};
assert.equal(hit(15,0),-1);
page.subset=null;
page.strokes=[[[90,80]]];
assert.equal(hit(15,0),-1);
assert.equal(hit(90,-70),0);
page.strokes=[];
for(const [rotation,x,y] of [[0,0,0],[90,2,0],[180,2,4],[270,0,4]]){
  page.stats={rotation,print_width:211,print_height:297,print_origin_x:12,print_origin_y:18,calibrated_pitch:5,zero_on_baseline:true};
  let lines=[],last;
  const ctx=new Proxy({moveTo(a,b){last=[a,b];},lineTo(a,b){lines.push([this.strokeStyle,...last,a,b]);}},
    {get:(target,key)=>target[key]||(()=>{})});
  page._paintStaticSheet(ctx,422,594,2,0,0);
  assert.deepEqual(lines.find(k=>k[1]===k[3]),['#d9e7f2',x,0,x,594]);
  assert.deepEqual(lines.find(k=>k[2]===k[4]),['#d9e7f2',0,y,422,y]);
  assert.deepEqual(lines.find(k=>k[0]==='#3b9251'),['#3b9251',0,36,422,36]);
}
console.log('PASS segment hit testing, degenerate strokes, skew, calibrated axes, four paper orientations');
