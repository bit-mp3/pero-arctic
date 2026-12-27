/* Piece table for stable, document-local pen strokes.
 * Pairs are [first ID, length] in the editor's UTF-16 units. A paste of
 * 100,000 characters is one pair. No removed text is saved in this map. */
(() => {
  'use strict';
  const states=new WeakMap();
  const crcTable=Uint32Array.from({length:256},(_,value)=>{
    for(let n=0;n<8;n++)value=(value>>>1)^((value&1)?0xedb88320:0);
    return value;
  });
  function checksum(text){
    let crc=-1;
    for(let i=0;i<text.length;i++){
      const code=text.charCodeAt(i);
      crc=crcTable[(crc^code)&255]^(crc>>>8);
      crc=crcTable[(crc^(code>>>8))&255]^(crc>>>8);
    }
    return (~crc)>>>0;
  }
  function pack(text,next,runs){
    return Object.freeze({v:1,next,units:text.length,crc:checksum(text),runs:Object.freeze(runs)});
  }
  function fresh(text){
    return pack(text,text.length,text.length?[0,text.length]:[]);
  }
  function read(text,book){
    if(!book||book.v!==1||book.units!==text.length||!Array.isArray(book.runs)||
       book.runs.length%2||book.runs.length>2*text.length||
       !Number.isInteger(book.next)||book.next<text.length||book.next>0xffffffff)return;
    let count=0;
    const runs=book.runs,parts=[];
    for(let i=0;i<runs.length;i+=2){
      const start=runs[i],length=runs[i+1];
      if(!Number.isInteger(start)||start<0||!Number.isInteger(length)||length<1||
         start+length>book.next||(count+=length)>text.length)return;
      parts.push(i);
    }
    if(count!==text.length||checksum(text)!==book.crc)return;
    parts.sort((a,b)=>runs[a]-runs[b]);
    for(let i=1;i<parts.length;i++){
      const a=parts[i-1];
      if(runs[a]+runs[a+1]>runs[parts[i]])return;
    }
    return Object.freeze({v:1,next:book.next,units:count,crc:book.crc,runs:Object.freeze(runs.slice())});
  }
  function changed(before,after,hint){
    const delta=after.length-before.length;
    if(hint?.text===before&&Number.isInteger(hint.start)&&Number.isInteger(hint.end)){
      // Repeated letters are ambiguous to a prefix/suffix diff. With a
      // native input event the selection tells us which one was removed.
      let a=hint.start,b=hint.end;
      if(a===b&&delta<0){
        if(hint.inputType?.endsWith('Backward'))a+=delta;
        else b-=delta;
      }
      if(a>=0&&b>=a&&b<=before.length&&b+delta>=a&&
         before.slice(0,a)===after.slice(0,a)&&before.slice(b)===after.slice(b+delta))
        return [{a,b,value:after.slice(a,b+delta)}];
    }
    let a=0,b=before.length;
    while(a<b&&a<after.length&&before[a]===after[a])a++;
    while(b>a&&b+delta>a&&before[b-1]===after[b+delta-1])b--;
    // Two emoji can share a surrogate. Retain the identity of whole
    // Unicode scalars, even when the editor replaces one emoji with another.
    if(a&&a<before.length&&/[\udc00-\udfff]/.test(before[a]))a--;
    if(b<before.length&&/[\udc00-\udfff]/.test(before[b]))b++;
    return [{a,b,value:after.slice(a,b+delta)}];
  }
  function revise(before,book,after,edits,hint){
    if(before===after)return book;
    if(!before||!after)return fresh(after);
    const old=book||fresh(before);
    const runs=[],source=old.runs;
    let next=old.next,at=0,cursor=0,skip=0;
    function append(start,length){
      if(!length)return;
      if(runs.length&&runs[runs.length-2]+runs[runs.length-1]===start)runs[runs.length-1]+=length;
      else runs.push(start,length);
    }
    function copyTo(stop,write){
      while(at<stop){
        const n=Math.min(stop-at,source[cursor+1]-skip);
        if(write)append(source[cursor]+skip,n);
        at+=n;skip+=n;
        if(skip===source[cursor+1]){cursor+=2;skip=0;}
      }
    }
    let length=before.length;
    for(const {a,b,value} of edits?.length?edits:changed(before,after,hint)){
      if(!Number.isInteger(a)||!Number.isInteger(b)||a<at||b<a||b>before.length||
         typeof value!=='string')return revise(before,book,after);
      copyTo(a,true);
      copyTo(b,false);
      append(next,value.length);
      next+=value.length;
      length+=value.length-(b-a);
    }
    if(length!==after.length)return revise(before,book,after);
    if(next>0xffffffff)return fresh(after);
    copyTo(before.length,true);
    return pack(after,next,runs);
  }
  function keep(ed,text,book){
    if(book)ed.realism.ink_ids=book;
    else delete ed.realism.ink_ids;
    states.set(ed,{text,book,cycle:ed.realism.variant_cycle||0});
    return book;
  }
  function restore(ed,saved){
    const text=ed.text||'';
    // Existing documents without IDs keep their original layout until
    // the first text edit or a deliberate variant refresh.
    return keep(ed,text,read(text,saved)||(!text?fresh(''):undefined));
  }
  function capture(ed,edits,hint){
    const state=states.get(ed),text=ed.text||'';
    if(!state)return keep(ed,text,read(text,ed.realism.ink_ids)||fresh(text));
    if(state.text!==text)return keep(ed,text,revise(state.text,state.book,text,edits,hint));
    if(!state.book&&state.cycle!==(ed.realism.variant_cycle||0))return keep(ed,text,fresh(text));
    if(ed.realism.ink_ids!==state.book)return keep(ed,text,state.book);
    return state.book;
  }
  function preview(ed,text,edits){
    return revise(ed.text,capture(ed),text,edits);
  }
  const api={capture,restore,preview};
  if(typeof module!=='undefined'&&module.exports)module.exports={...api,read,fresh,revise};
  else window.InkIdentity=api;
})();
