// Standalone editor model checks. No browser, device or project file required.
const assert = require('node:assert/strict');
const model = require('../source/static/js/ink_identity.js');
const writing = require('../source/static/js/writing_tools.js');

function ids(book) {
  const result=[];
  for(let n=0;n<book.runs.length;n+=2)
    for(let i=0;i<book.runs[n+1];i++)result.push(book.runs[n]+i);
  return result;
}
function asJSON(obj){return JSON.parse(JSON.stringify(obj));}

const ed={text:'аааа',realism:{}};
const book=model.capture(ed);
assert.deepEqual(ids(book),[0,1,2,3]);
assert.equal(model.capture(ed),book);
assert.deepEqual(model.read(ed.text,asJSON(book)),book);
assert.equal(model.read('аааб',book),undefined);
assert.equal(model.read(ed.text,{...book,runs:[2,2,3,2],next:5}),undefined);
assert.equal(model.read(ed.text,{...book,runs:[0,1,-1,3]}),undefined);
assert.equal(model.read(ed.text,{...book,runs:[0,2,2,2**45]}),undefined);
ed.text='ааааа';
const inserted=model.capture(ed,undefined,{text:'аааа',start:1,end:1,inputType:'insertText'});
assert.deepEqual(ids(inserted),[0,4,1,2,3]);
ed.text='аааа';
assert.deepEqual(ids(model.capture(ed,null,{text:'ааааа',start:2,end:2,inputType:'deleteContentBackward'})),[0,1,2,3]);
ed.text='ааа';
assert.deepEqual(ids(model.capture(ed,null,{text:'аааа',start:1,end:1,inputType:'deleteContentForward'})),[0,2,3]);
assert.deepEqual(ids(book),[0,1,2,3]); // history entry is still intact
assert.deepEqual(ids(inserted),[0,4,1,2,3]);

const original='a🙂a日一 xx aаa 𠮷 abc';
ed.text=original;
model.restore(ed,undefined);
assert.equal(model.capture(ed),undefined); // unchanged pre-ID document
ed.realism.variant_cycle=1;
const refreshed=model.capture(ed);
assert.equal(refreshed.units,original.length);
const edits=writing.find(original,'a').map(({a,b})=>({a,b,value:'abc'}));
const after=writing.revise(original,[],edits);
const projected=model.preview(ed,after.text,after.edits);
assert.equal(model.capture(ed),refreshed);
ed.text=after.text;
const replaced=model.capture(ed,after.edits);
assert.deepEqual(replaced,projected);
for(let i=0;i<original.length;i++)if(original[i]!=='a')
  assert.equal(ids(replaced)[after.move(i)],i);
assert.equal(new Set(ids(replaced)).size,after.text.length);
assert.equal(model.capture({text:after.text,realism:{ink_ids:asJSON(replaced)}}).crc,replaced.crc);
const glyph='🙂xx',other='🙃xx';
assert.deepEqual(ids(model.revise(glyph,model.fresh(glyph),other)),[4,5,2,3]);

let source='abcdefghijklm '.repeat(6000),previous=model.fresh(source);
assert.equal(previous.runs.length,2);
const tick=performance.now();
for(let n=0;n<100;n++){
  const offset=(n*317)%source.length,text=source.slice(0,offset)+'字'+source.slice(offset);
  previous=model.revise(source,previous,text);
  source=text;
}
const dt=performance.now()-tick;
assert.ok(previous.runs.length<=402);
assert.ok(JSON.stringify(previous).length<3000);
assert.deepEqual(model.read(source,previous),previous);
console.log('PASS UTF-16 identity, repeated type/delete, batch replacements, history, legacy and validation');
console.log('84k text, 100 edits in '+dt.toFixed(1)+' ms, '+JSON.stringify(previous).length+' bytes of metadata');
