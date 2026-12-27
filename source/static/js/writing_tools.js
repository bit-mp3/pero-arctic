/* Document edits use UTF-16 boundaries shared by the browser and the plotter. */
(() => {
  'use strict';
  const clone = value=>JSON.parse(JSON.stringify(value));
  const keys=['bold','italic','underline','wavy','strike','scale'];
  const normalize = input=>{
    const f={};
    for (const k of keys) {
      if (k==='scale') {
        if (input?.scale>=.5 && input.scale<=2.5 && input.scale!==1) f.scale=input.scale;
      } else if (input?.[k]===true) f[k]=true;
    }
    if(f.wavy)delete f.underline;
    return f;
  };
  const sameFace = (a,b)=>keys.every(k=>a?.[k]===b?.[k]);
  const faceAt=(style,pos)=>normalize(style?.inline_runs?.find?.(r=>r.start<=pos&&pos<r.end));
  function lineMap(text) {
    const lines=text.split('\n'),starts=[];
    let next=0;
    for (const line of lines) {starts.push(next);next+=line.length+1;}
    function row(pos) {
      let lo=0,hi=starts.length;
      while(lo+1<hi) {const mid=(lo+hi)>>1;if(starts[mid]<=pos)lo=mid;else hi=mid;}
      return lo;
    }
    return {lines,starts,row};
  }
  function changeFace(style,a,b,attrs) {
    if (b<=a) return;
    const runs=Array.isArray(style.inline_runs)?style.inline_runs:[];
    const cuts=[...new Set([a,b,...runs.flatMap(r=>[r.start,r.end])])].sort((x,y)=>x-y);
    const out=[];let current=0;
    for(let i=1;i<cuts.length;i++){
      const left=cuts[i-1],right=cuts[i];
      while (current<runs.length && runs[current].end<=left)current++;
      const prior=runs[current]?.start<=left ? runs[current] : {};
      // Ctrl+U explicitly switches a wave back to a straight underline.
      const f=normalize(left>=a&&left<b ?
        {...prior,...attrs,...(attrs.underline===true&&!attrs.wavy?{wavy:false}:{})} : prior);
      if(!Object.keys(f).length||left>=right)continue;
      const prev=out.at(-1);
      if(prev && left===prev.end && sameFace(prev,f))prev.end=right;
      else out.push({start:left,end:right,...f});
    }
    if(out.length)style.inline_runs=out;
    else delete style.inline_runs;
  }
  function styleRange(doc,a,b,attrs,paragraph={}) {
    const map=doc.map||lineMap(doc.text);
    for(let i=map.row(a),to=map.row(Math.max(a,b-1));i<=to;i++){
      const style=doc.styles[i]||={};
      Object.assign(style,paragraph);
      changeFace(style,Math.max(0,a-map.starts[i]),Math.min(map.lines[i].length,b-map.starts[i]),attrs);
    }
    return doc;
  }
  function revise(text,styles,edits) {
    const old=lineMap(text);
    const changes=edits.slice().sort((x,y)=>x.a-y.a||x.b-y.b);
    const parts=[];
    let pos=0,shift=0;
    for(const edit of changes) {
      if (edit.a<pos||edit.a>edit.b||edit.b>text.length) throw Error('Overlapping edit');
      parts.push(text.slice(pos,edit.a),edit.value);
      pos=edit.b;edit.left=edit.a+shift;
      shift+=edit.value.length-(edit.b-edit.a);edit.right=edit.b+shift;
    }
    parts.push(text.slice(pos));
    const after=parts.join(''),map=lineMap(after);
    function move(index,bias='right') {
      let lo=-1,hi=changes.length;
      while(lo+1<hi) {const mid=(lo+hi)>>1;if(changes[mid].a<=index)lo=mid;else hi=mid;}
      if(lo<0)return index;
      const c=changes[lo];
      if(index===c.a && (bias==='left'||c.b!==c.a))return c.left;
      if(index<=c.b)return c.right;
      return c.right+index-c.b;
    }
    const updated=new Array(map.lines.length),spans=[];
    for (let i=0;i<old.lines.length;i++) {
      const row=styles[i]||{}, {inline_runs,...meta}=row;
      const offset=old.starts[i],newOffset=move(offset,'left'),target=map.row(newOffset);
      // Removing an entire paragraph must not transfer its formatting to
      // the paragraph below it (notably for the standalone \newpage token).
      if(i+1<old.lines.length && move(old.starts[i+1],'left')===newOffset)continue;
      if (!updated[target]) updated[target]=clone(meta);
      for(const run of Array.isArray(inline_runs)?inline_runs:[]) {
        if(!Number.isInteger(run?.start)||!Number.isInteger(run?.end)||
           run.start<0||run.end>old.lines[i].length||run.start>=run.end)continue;
        const a=move(offset+run.start,'left'),b=move(offset+run.end);
        if (b>a) spans.push([a,b,normalize(run)]);
      }
    }
    for (let i=0;i<updated.length;i++) if (!updated[i]) {
      updated[i]={...updated[i-1]};
      delete updated[i].page_break_before;delete updated[i].horizontal_rule;
      delete updated[i].formula_sizes;
    }
    // Runs already arrive in text order. Reapplying changeFace for every
    // run rescanned the entire paragraph on each typed character. Append
    // once, giving the left run precedence on an insertion at a boundary.
    for (const [a,b,face] of spans) {
      if(!Object.keys(face).length) continue;
      const last=map.row(b-1);
      for(let i=map.row(a);i<=last;i++) {
        const row=updated[i],prev=row.inline_runs?.at(-1);
        const start=Math.max(0,prev?.end||0,a-map.starts[i]);
        const end=Math.min(map.lines[i].length,b-map.starts[i]);
        if(start>=end)continue;
        if(prev && prev.end===start && sameFace(prev,face))prev.end=end;
        else (row.inline_runs||=[]).push({start,end,...face});
      }
    }
    return {text:after,styles:updated,map,move,edits:changes};
  }
  function reconcile(before,after,styles) {
    let a=0,tail=0;
    while(a<before.length&&a<after.length&&before[a]===after[a])a++;
    while(tail<before.length-a&&tail<after.length-a&&before[before.length-1-tail]===after[after.length-1-tail])tail++;
    return revise(before,styles,[{a,b:before.length-tail,value:after.slice(a,after.length-tail)}]).styles;
  }
  function protectedRanges(text,collect) {
    // Formula content and code are never rewritten by cleanup or markup import.
    const re=/^[ \t]*(\x60{3}|~{3})[^\n]*\n[\s\S]*?(?:^[ \t]*\1[ \t]*$|(?![\s\S]))|\$\$[\s\S]*?\$\$|\$[^$\n]+\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]|\[formula:[^\n]+\]|\x60[^\x60\n]+\x60/gmu;
    const ranges=Array.from(text.matchAll(re),m=>{
      if(collect){
        const fenced=m[0].match(/^[ \t]*(?:\x60{3}|~{3})[ \t]*(qr|graph)[ \t]*\n([\s\S]*?)\n[ \t]*(?:\x60{3}|~{3})[ \t]*$/i);
        if(fenced)collect.push({a:m.index,b:m.index+m[0].length,kind:fenced[1].toLowerCase(),content:fenced[2]});
      }
      return [m.index,m.index+m[0].length];
    });
    function firstAt(a){
      let lo=0,hi=ranges.length;
      while (lo<hi) {const mid=(lo+hi)>>1;if(ranges[mid][1]<=a)lo=mid+1;else hi=mid;}
      return lo;
    }
    const intersects=(a,b)=>{
      const lo=firstAt(a);
      return lo<ranges.length && ranges[lo][0]<b;
    };
    // Hide protected fragments before matching emphasis. Otherwise the *
    // inside $x*y$ can consume the opening marker of the following *word*.
    // A line break stops "." while retaining the original UTF-16 offsets.
    intersects.mask=(a,b)=>{
      let out='';
      for(let i=firstAt(a);i<ranges.length&&ranges[i][0]<b;i++){
        const [start,end]=ranges[i],last=Math.min(end,b);
        if(start>a)out+=text.slice(a,start);
        out+='\n'.repeat(last-Math.max(a,start));
        a=last;
      }
      return out+text.slice(a,b);
    };
    return intersects;
  }
  function pipeCells(line){
    const raw=line.trim();
    if(raw.length<2||raw[0]!=='|'||!raw.endsWith('|'))return null;
    const cells=[];
    let value='';
    for(let i=1;i<raw.length;i++){
      const ch=raw[i];
      if(ch==='\\'&&(raw[i+1]==='|'||raw[i+1]==='\\'))value+=raw[++i];
      else if(ch==='|'){cells.push(value.trim());value='';}
      else value+=ch;
    }
    return value||!cells.length?null:cells;
  }
  function attachment(line){
    // A reference is only a display name to compare to a chosen File.name.
    // Neither a path, nor an image URL, nor a data URI is a valid reference.
    const found=line.trim().match(/^!\[([^\]\n]{0,400})\]\(([^/\\:*?"<>|\x00-\x1f]{1,255})\)(?:[ \t]*\{[ \t]*width[ \t]*=[ \t]*(\d+(?:[.,]\d+)?)[ \t]*(?:mm|мм)?[ \t]*\})?$/i);
    if(!found)return null;
    const filename=found[2].trim();
    if(!/^.+\.(?:gif|bmp|png|jpe?g|webp)$/iu.test(filename))return null;
    const width=found[3]?Number(found[3].replace(',','.')):60;
    return {kind:'image',filename,caption:found[1].trim(),width};
  }
  function fences(text){
    const result=[];
    const protectedAt=protectedRanges(text,result);
    if(!text.includes('|')&&!text.includes('!['))return result;
    const {lines,starts}=lineMap(text);
    for(let i=0;i<lines.length;i++){
      const a=starts[i],line=lines[i];
      if(protectedAt(a,a+1))continue;
      const image=attachment(line);
      if(image){
        result.push({...image,a,b:a+line.length,content:line.trim()});continue;
      }
      const first=pipeCells(line);
      if(!first)continue;
      const cells=[first];
      while(i+1<lines.length&&!protectedAt(starts[i+1],starts[i+1]+1)){
        const row=pipeCells(lines[i+1]);
        if(!row)break;
        cells.push(row);i++;
      }
      if(cells.some(row=>row.length!==first.length))continue;
      const colAlign=[];
      if(cells.length>1&&cells[1].every(s=>/^:?-{2,}:?$/.test(s))){
        for(const v of cells[1])colAlign.push(v.endsWith(':')?(v.startsWith(':')?'center':'right'):'left');
        cells.splice(1,1);
      }
      const b=starts[i]+lines[i].length;
      result.push({kind:'table',cells,colAlign,a,b,content:text.slice(a,b)});
    }
    return result.sort((l,r)=>l.a-r.a);
  }
  function tableSpec(block,width,height,fontSize){
    const rows=block.cells.length,cols=block.cells[0].length;
    const weights=Array(cols).fill(2),alignments={};
    for(const [r,row] of block.cells.entries())for(const [c,text] of row.entries()){
      weights[c]=Math.max(weights[c],Math.sqrt(Math.min(100,text.length)+3));
      if(block.colAlign[c])alignments[r+':'+c]=block.colAlign[c];
    }
    const total=weights.reduce((a,b)=>a+b,0);
    return {rows,cols,cells_data:block.cells,col_widths_mm:weights.map(k=>k/total*width),
            alignments,row_height_mm:height,header_rows:rows>1?1:0,
            font_size_mm:Math.min(height*.56,Math.max(1,fontSize)),wrap:true,wrap_margin:3};
  }
  function graphSpec(text){
    // Parse parameters only. Expressions are rendered by the local graph
    // engine with its own restricted arithmetic grammar.
    const spec={},numeric=/^[+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)(?:e[+-]?\d+)?$/i;
    if(text.length>1024)return null;
    for(let line of text.split('\n')){
      line=line.trim().replace(/−/g,'-');
      if(!line)continue;
      const bounds=line.match(/^([xy])\s*:\s*(.+)$/i);
      if(bounds){
        const key=bounds[1].toLowerCase(),parts=bounds[2].split('..').map(v=>v.trim());
        if(spec[key+'_min']!=null||parts.length!==2||parts.some(v=>!numeric.test(v)))return null;
        const [lo,hi]=parts.map(v=>Number(v.replace(',','.')));
        if(![lo,hi].every(n=>Number.isFinite(n)&&Math.abs(n)<=1e6)||hi-lo<1e-6)return null;
        spec[key+'_min']=lo;spec[key+'_max']=hi;
      }else{
        const expr=line.replace(/^(?:y|f\s*\(\s*x\s*\))\s*=\s*/i,'');
        if(spec.expr||expr.length>512||!/^[a-zA-Z0-9 +*/%^().,\t-]+$/.test(expr))return null;
        spec.expr=expr;
      }
    }
    return spec.expr?{x_min:-6,x_max:6,y_min:null,y_max:null,...spec}:null;
  }
  function folded(text,options) {
    // Fold only fullwidth and halfwidth forms. NFKC on a whole equation would
    // also merge superscripts and ordinary digits.
    // Most editor text requires neither normalization nor an offset table.
    // Keep contextual Greek sigma on the per-character comparison path.
    if((options.width || !/[\u3000\uff01-\uffef]/u.test(text)) &&
       (options.caseSensitive || !text.includes('Σ'))) {
      const value=options.caseSensitive?text:text.toLowerCase();
      if(value.length===text.length)return {value};
    }
    let value='',index=0;
    const starts=[],ends=[];
    for(const match of text.matchAll(/[\uff66-\uff9d][\uff9e\uff9f]|./gsu)){
      let s=match[0];index+=s.length;
      if (!options.width && /[\u3000\uff01-\uffef]/u.test(s))s=s.normalize('NFKC');
      if(!options.caseSensitive)s=s.toLowerCase();
      value+=s;
      for(let j=0;j<s.length;j++){starts.push(match.index);ends.push(index);}
    }
    return {value,starts,ends};
  }
  function find(text,query,options={}) {
    if (!query)return [];
    const key=folded(query,options).value;
    if (!key)return [];
    const normalized=folded(text,options),hits=[];
    const protectedAt=options.formulas?()=>false:protectedRanges(text);
    const isWord = s=>s && /[\p{L}\p{N}\p{M}_]/u.test(s);
    for(let p=0;p<normalized.value.length;) {
      const at=normalized.value.indexOf(key,p);
      if (at<0)break;
      p=at+key.length;
      const a=normalized.starts?.[at]??at,b=normalized.ends?.[p-1]??p;
      if(normalized.starts?.[at-1]===a || normalized.ends?.[p]===b || protectedAt(a,b))continue;
      if(/[\udc00-\udfff]/.test(text[a]) || /[\ud800-\udbff]/.test(text[b-1]))continue;
      if(options.whole && (isWord(Array.from(text.slice(Math.max(0,a-2),a)).at(-1))||
                           isWord(Array.from(text.slice(b,b+2))[0])))continue;
      hits.push({a,b});
    }
    return hits;
  }
  function cleanup(text,styles,options={},start=0,end=text.length) {
    const blocked=protectedRanges(text);
    const items=[];
    const source=text.slice(start,end);
    for(const m of source.matchAll(/->|=>|[ \t\u00a0]+|[,;:!?](?=\p{L})|[，。、！？：；（）]/gu)){
      const a=start+m.index,b=a+m[0].length;
      if(blocked(a,b))continue;
      const s=m[0],left=text[a-1],right=text[b];
      let value=s;
      if(s==='->'||s==='=>') {
        if(options.arrows)value=s==='->'?'→':'⇒';
      }else if (/^[ \t\u00a0]+$/u.test(s)) {
        const atStart=a===0||left==='\n'||(a===start&&!text.slice(text.lastIndexOf('\n',a-1)+1,a).trim());
        if(options.spaces&&!atStart) {
          if (!right||right==='\n'||/[.,;:!?)}\]]/.test(right)||/[({\[]/.test(left)) value='';
          else if(!s.includes('\t'))value=' ';
        }
        if(options.cjk&&/[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]/u.test(left||'')&&
           /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]/u.test(right||''))value='';
      }else if (/^[,;:!?]$/.test(s)){
        if(options.punctuation)value=s+' ';
      }else if(options.cjk)value=({'，':',','。':'.','、':',','！':'!','？':'?','：':':','；':';','（':'(','）':')'})[s]||s;
      if(value!==s)items.push({a,b,value});
    }
    return {...revise(text,styles,items),count:items.length};
  }
  function markdown(text,styles,start=0,end=text.length,figures=[],pin=false,options={}) {
    const blocked=protectedRanges(text),edits=[],decorations=[],rows=[];
    const map=lineMap(text);
    for(const f of figures)if(f.a>=start&&f.b<=end)edits.push({a:f.a,b:f.b,value:pin?'\u2063':''});
    let nextPage=false;
    for (let i=map.row(start),to=map.row(Math.max(start,end-1));i<=to;i++){
      const line=map.lines[i],a=map.starts[i],b=a+line.length;
      const meta={},atLineStart=a>=start;
      let skip=0;
      if(nextPage && line.trim()){meta.page_break_before=true;nextPage=false;}
      // A pipe row, image reference or protected code block must stay literal
      // unless the user has previewed and selected that whole object.
      if(/^\s*(?:\||!\[)/.test(line)){
        if(meta.page_break_before)rows.push({at:a,meta});
        continue;
      }
      if(atLineStart && b<=end && !blocked(a,a+1)){
        // Keep the older "ruler followed by an explicit break" combination.
        const pageMarker=/^===\s*$/.test(line) && !/^\\newpage\s*$/.test(map.lines[i+1]||'');
        if ((/^\\newpage\s*$/.test(line) || pageMarker) && i<map.lines.length-1 && b<end) {
          edits.push({a,b:b+1,value:''});nextPage=true;continue;
        }
        if (/^(?:={3,}|-{4,})\s*$/.test(line)) {
          edits.push({a,b,value:''});meta.horizontal_rule=true;
        }else{
          const prefix=line.match(/^(#{1,3}|>|->|<-|[-*+][ \t]+\[[ xX]\]|[-*+]|\d+\.)([ \t]+)/);
          if(prefix){
            const op=prefix[1];skip=prefix[0].length;
            let value='';
            if(op.startsWith('#')) {
              meta.first_line_indent=0;
              meta.align=op.length===1?'center':'left';
              decorations.push({a:a+skip,b,attrs:{scale:[1,1.42,1.23,1.12][op.length],bold:true,underline:op.length===2}});
            }else if(op==='>') {
              meta.quote=true;meta.first_line_indent=options.quoteLine?0:7;
              if(options.quoteLine)meta.quote_line=true;
              decorations.push({a:a+skip,b,attrs:{italic:true}});
            }else if (op==='->'||op==='<-'){
              const close=line.match(/[ \t]+(<-|->)[ \t]*$/);
              meta.align=op==='->'?(close?.[1]==='<-'?'center':'right'):'left';
              meta.first_line_indent=0;
              if(close && close.index>=skip&&!blocked(a+close.index,b))edits.push({a:a+close.index,b,value:''});
            }else{
              value=(op.endsWith(']')?(/\[x\]/i.test(op)?'☑':'☐'):['*','+'].includes(op)?'-':op)+' ';
              meta.first_line_indent=5;meta.align='left';
            }
            if(value!==prefix[0])edits.push({a,b:a+skip,value});
          }else if(/[ \t]+(?:<-|->)[ \t]*$/.test(line)&&!blocked(b-2,b)){
            const suffix=line.match(/[ \t]+(<-|->)[ \t]*$/);
            edits.push({a:a+suffix.index,b,value:''});meta.align=suffix[1]==='<-'?'left':'right';meta.first_line_indent=0;
          }
        }
      }
      if(Object.keys(meta).length)rows.push({at:a,meta});
      const chunk=blocked.mask(a+skip,b);
      for(const m of chunk.matchAll(/(\*\*|__|~~|\*)(?=\S)(.+?)(?<!\s)\1/gu)){
        const x=a+skip+m.index,y=x+m[0].length,n=m[1].length;
        if(x<start||y>end||blocked(x,y)||text[x-1]==='\\')continue;
        const key=({'**':options.handwritten?'underline':'bold','__':'underline','~~':'strike',
                    '*':options.handwritten?'wavy':'italic'})[m[1]];
        edits.push({a:x,b:x+n,value:''},{a:y-n,b:y,value:''});
        decorations.push({a:x+n,b:y-n,attrs:{[key]:true}});
      }
    }
    const result=revise(text,styles,edits);
    for(const {at,meta} of rows)Object.assign(result.styles[result.map.row(result.move(at,'left'))],meta);
    for(const item of decorations)styleRange(result,result.move(item.a,'left'),result.move(item.b),item.attrs);
    return {...result,count:edits.length+rows.length};
  }
  const model={lineMap,styleRange,faceAt,revise,reconcile,find,cleanup,markdown,normalize,keys,fences,graphSpec,tableSpec,protectedRanges};
  if(typeof module!=='undefined'&&module.exports){module.exports=model;return;}
  window.writingModel=model;


  function setup() {
    const ed=window.editor,t=window.arcticTools;
    if (!ed || !t || window.writingTools) return;
    const {T,el,id}=t;
    const host=()=>window.PERO_EMBEDDED_WRITER?window.parent.writingTools:window.writingTools;
    const sourceInput=node=>node===ed.directInput||node===ed.textInput;
    const activeEditor=()=>window.PERO_EMBEDDED_WRITER||document.querySelector('#main-nav [data-tab="editor"]')?.classList.contains('active');
    function showMini(){
      if(activeEditor() && !ed.isSelectingText && sourceInput(document.activeElement))
        host()?.selectionChanged(window,ed,false);
    }
    function finishSelection() {
      if(activeEditor() && sourceInput(document.activeElement))
        host()?.selectionChanged(window,ed,true);
    }
    for (const input of [ed.directInput,ed.textInput]) {
      input?.addEventListener('select',showMini);
      input?.addEventListener('input',showMini);
      input?.addEventListener('keyup',event=>{
        if(event.shiftKey && event.key.startsWith('Arrow'))finishSelection();
        else if (event.key!=='Escape')showMini();
      });
    }
    window.addEventListener('mouseup',()=>queueMicrotask(finishSelection));
    document.addEventListener('selectionchange',showMini);
    window.addEventListener('keydown',event=>{
      if(!activeEditor()||event.isComposing||document.querySelector('dialog[open]'))return;
      const app=host();if(!app)return;
      const ctrl=event.ctrlKey||event.metaKey;
      const consume=()=>{event.preventDefault();event.stopImmediatePropagation();};
      if(event.key==='Escape'){
        if(app.dismiss())consume();
      }else if(ctrl&&!event.altKey&&!event.shiftKey&&['KeyF','KeyH'].includes(event.code)){
        consume();app.search(event.code==='KeyH');
      }else if(event.key==='F3'){
        consume();app.next(event.shiftKey?-1:1);
      }else if(ctrl&&!event.altKey&&!event.shiftKey&&sourceInput(event.target)&&['KeyB','KeyI','KeyU'].includes(event.code)){
        if(event.target.selectionStart!==event.target.selectionEnd){
          consume();app.selectionChanged(window,ed,false);
          app.toggle(({KeyB:'bold',KeyI:'italic',KeyU:'underline'})[event.code]);
        }
      }
    },true);
    if(window.PERO_EMBEDDED_WRITER)return;
    const child=()=>window.splitWriter?.enabled?window.splitWriter.child?.editor:null;
    const flush=()=>window.splitWriter?.flush();
    const jumpEditor=()=>{
      if(!activeEditor())document.querySelector('#main-nav [data-tab="editor"]')?.click();
    };
    function action(root,label,run,key='',title=label) {
      const b=el(root,'button',label);
      b.type='button';b.title=title;b.setAttribute('aria-label',title);
      if(key)b.id=key;
      b.onclick=run;
      return b;
    }
    function moveTo(e,a,b,scroll=false){
      if(!e)return;
      e.selectionStart=a===b?null:a;e.selectionEnd=a===b?null:b;
      e.caretIndex=b;
      for(const field of [e.textInput,e.directInput]){
        if(!field)continue;
        if(field.value!==e.text)field.value=e.text;
        if(field.selectionStart!==a||field.selectionEnd!==b)field.setSelectionRange(a,b);
      }
      e.paragraphTools?.select(a,b);
      e.updateCaretPosition();e.sheetCursor?.classList.toggle('hidden',a!==b);e.render();
      if(scroll){
        const p=locationOf(e,a);
        const vp=e.canvas.ownerDocument.getElementById('canvas-viewport');
        if(!p||!vp)return;
        const bounds=vp.getBoundingClientRect();
        vp.scrollBy({top:p.y-bounds.top-bounds.height*.42,
                     left:p.x<bounds.left||p.x>bounds.right-20?p.x-bounds.left-bounds.width*.25:0});
      }
    }
    function locationOf(e,offset){
      const lines=e.getDisplayLines?.()||e.documentLines||[];
      const line=lines.find(l=>l.char_start<=offset&&offset<l.char_end)
        ??lines.find(l=>l.char_start<=offset&&offset<=l.char_end);
      if(!line)return null;
      const stop=line.caret_positions?.find(p=>p.index===offset);
      const rect=e.canvas.getBoundingClientRect(),r=e.showRuler?e.rulerSize:0;
      const scale=e.scale*e.zoomFactor;
      return {x:rect.left+(r+(stop?.x??line.x_start)*scale)*rect.width/e.canvas.width,
              y:rect.top+(r+line.y*scale)*rect.height/e.canvas.height,
              height:(line.font_size||e.fontSize)*scale*rect.height/e.canvas.height};
    }
    function select(a,b,scroll=false){
      const start=Math.max(0,Math.min(a,ed.text.length)),end=Math.max(start,Math.min(b,ed.text.length));
      moveTo(ed,start,end,scroll);moveTo(child(),start,end,scroll);
    }
    function range(){
      flush();
      const last=ed.paragraphTools?.range();
      const at=ed.caretIndex??last?.start??0;
      const a=ed.selectionStart??at,b=ed.selectionEnd??at;
      return {a:Math.min(a,b),b:Math.max(a,b)};
    }
    function doc() {
      return {text:ed.text,map:lineMap(ed.text),styles:clone(ed.realism.paragraph_styles||[])};
    }
    function commit(after,a,b,objects=[]){
      const sameText=after.text===ed.text;
      if(!objects.length&&sameText&&JSON.stringify(ed.realism.paragraph_styles||[])===JSON.stringify(after.styles))return;
      if(objects.length){
        // One undo record includes both the text and all new movable objects.
        ed.history.push(T('Markdown с графикой','Markdown with graphics'));
        for(const item of objects){
          if(item.cells_data){ed.tables.push(item);ed._tablePageIndex=null;}
          else if(item.base64)ed.images.push(item);
          else if(item.vector)ed.sketches.push(item);
          else ed.graphs.push(item);
        }
      }else ed.history.pushText();
      ed.text=ed._paragraphStyleText=after.text;
      if(!sameText)window.InkIdentity?.capture(ed,after.edits);
      ed.realism.paragraph_styles=after.styles;
      if(!sameText)for(const input of [ed.textInput,ed.directInput])if(input)input.value=after.text;
      ed.caretIndex=b;ed.updateTextStats();ed.triggerRecompile();flush();select(a,b);
    }
    function formatAt(e,pos) {
      const line=e.text.slice(0,pos);
      const row=line.split('\n').length-1,style=e.realism.paragraph_styles?.[row]||{};
      const at=pos-line.lastIndexOf('\n')-1;
      return {face:faceAt(style,e.text[pos]&&e.text[pos]!=='\n'?at:Math.max(0,at-1)),
              paragraph:{align:style.align||'left',first_line_indent:style.first_line_indent??e.realism.paragraph_indent??0,
                         quote:style.quote===true,quote_line:style.quote_line===true}};
    }
    function applyFormat(change,paragraph={},chosen=range()) {
      if(!chosen)return;
      const {a,b}=chosen,after=doc();
      styleRange(after,a,b,change,paragraph);
      commit(after,a,b);
      refreshMini();
    }
    const emptyFace={bold:false,italic:false,underline:false,wavy:false,strike:false,scale:1};
    function toggle(key) {
      const chosen=range();
      if(chosen.a===chosen.b)return;
      const fmt=formatAt(ed,chosen.a);
      if(key==='quote_line'){
        const state=!fmt.paragraph.quote_line;
        applyFormat({}, {quote_line:state,quote:state},chosen);
      }else applyFormat({[key]:!fmt.face[key]}, {}, chosen);
    }
    let bar=null,brush=null,miniSource=null,lastPaint='',panel=null;
    function hideMini(){if(bar)bar.hidden=true;miniSource=null;}
    function clearPainter() {brush=null;lastPaint='';id('writing-painter')?.remove();refreshMini();}
    function startPainter(sticky=false) {
      if (brush && !sticky) {clearPainter();return;}
      const {a,b}=range(), sample=formatAt(ed,a);
      if (!brush)brush={...sample,sticky};
      else brush.sticky=sticky;
      lastPaint=a+':'+b;
      id('writing-painter')?.remove();
      const row=el(document.body,'aside','','writing-painter');
      row.id='writing-painter';row.translate=false;row.setAttribute('aria-label',T('Формат по образцу','Format painter'));
      const label=el(row,'span',T('Выделите текст для оформления','Select text to apply formatting'));
      label.setAttribute('role','status');
      const repeat=el(row,'label'),check=el(repeat,'input');check.type='checkbox';check.id='writing-repeat';
      check.checked=sticky;check.onchange=()=>{if(brush)brush.sticky=check.checked;};
      repeat.append(T('Несколько раз','Keep active'));
      action(row,'×',clearPainter,'writing-painter-close',T('Отключить формат по образцу','Stop format painter'));
      refreshMini();
    }
    function createMini() {
      bar=el(document.body,'div','','writing-mini');bar.id='writing-mini';bar.translate=false;
      bar.setAttribute('role','group');bar.setAttribute('aria-label',T('Оформление выделения','Selection formatting'));
      bar.addEventListener('mousedown',e=>e.preventDefault());
      const tools=[['bold','Ж','B','Полужирный','Bold','B'], ['italic','К','I','Курсив','Italic','I'],
                   ['underline','Ч','U','Подчеркнуть','Underline','U'],
                   ['wavy','Ч','U','Волнистое подчёркивание','Wavy underline',''],
                   ['strike','S','S','Зачеркнуть','Strike through',''],
                   ['quote_line','❝','❝','Вертикальная черта цитаты','Vertical quote line','']];
      for(const [key,ru,en,tip,tipEn,hotkey] of tools){
        const b=action(bar,T(ru,en),()=>toggle(key),'writing-'+key.replace('_','-'),T(tip,tipEn)+(hotkey?' (Ctrl+'+hotkey+')':''));
        b.dataset.face=key;
      }
      for(const [change,sign,ru,en] of [[-.1,'A−','Уменьшить','Decrease size'],[.1,'A+','Увеличить','Increase size']]){
        action(bar,sign,()=>{
          const {a}=range();
          const scale=Math.max(.5,Math.min(2.5,Math.round(((formatAt(ed,a).face.scale||1)+change)*10)/10));
          applyFormat({scale});
        },change>0?'writing-larger':'writing-smaller',T(ru,en));
      }
      const painter=action(bar,T('Образец','Paint'),e=>startPainter(e.detail===2),'writing-copy-format',
                           T('Формат по образцу. Двойной щелчок закрепляет режим.','Format painter. Double-click to keep it active.'));
      painter.ondblclick=()=>{if(!brush)startPainter(true);};
      action(bar,'×',hideMini,'writing-mini-close',T('Закрыть панель','Close toolbar'));
    }
    function refreshMini() {
      if (!bar||bar.hidden||!miniSource)return;
      const {w,e,a}=miniSource;
      const {face:f,paragraph}=formatAt(e.text===ed.text?ed:e,a);
      for(const b of bar.querySelectorAll('[data-face]')){
        const key=b.dataset.face;
        b.setAttribute('aria-pressed',String(!!(key==='quote_line'?paragraph.quote_line:f[key])));
      }
      id('writing-copy-format').setAttribute('aria-pressed',String(!!brush));
      id('writing-larger').disabled=(f.scale||1)>=2.5;
      id('writing-smaller').disabled=(f.scale||1)<=.5;
      const p=locationOf(e,a);
      const frame=w===window?{left:0,top:0}:w.frameElement?.getBoundingClientRect();
      const rect=bar.getBoundingClientRect();
      const x=(p?.x??innerWidth/2)+(frame?.left||0),y=(p?.y??innerHeight/2)+(frame?.top||0);
      bar.style.left=Math.max(6,Math.min(innerWidth-rect.width-6,x-16))+'px';
      const top=y-(p?.height||20)-rect.height-9;
      bar.style.top=Math.max(6,Math.min(innerHeight-rect.height-6,top<32?y+12:top))+'px';
    }
    function selectionChanged(w,e,finished) {
      if (document.querySelector('dialog[open]') || panel?.node.contains(document.activeElement))return;
      if(w!==window && child()!==e)return;
      const input=w.document.activeElement;
      const a=input?.selectionStart,b=input?.selectionEnd;
      if(!Number.isInteger(a)||!Number.isInteger(b)||a===b){hideMini();return;}
      if(w!==window)window.splitWriter.selection(w,a,b,input.selectionDirection);
      if(brush && finished && lastPaint!==a+':'+b){
        lastPaint=a+':'+b;
        applyFormat({...emptyFace,...brush.face},brush.paragraph,{a,b});
        if(!brush.sticky)clearPainter();
      }
      if(!bar)createMini();
      miniSource={w,e,a,b};bar.hidden=false;refreshMini();
    }
    window.addEventListener('resize',refreshMini);
    document.addEventListener('scroll',()=>{if(bar&&!bar.hidden)hideMini();},true);
    document.addEventListener('pointerdown',e=>{
      if(!bar?.contains(e.target)&&!id('writing-painter')?.contains(e.target))hideMini();
    },true);
    document.addEventListener('focusin',e=>{
      if(!sourceInput(e.target)&&!bar?.contains(e.target)&&e.target!==id('split-writer-frame'))hideMini();
    });


    function closeSearch(){
      if(!panel)return;
      panel.dispose();panel.node.remove();panel=null;
    }
    function search(replace=false) {
      jumpEditor();hideMini();clearPainter();
      if(panel){panel.activate(replace);return;}
      const initial=range();
      const node=el(document.body,'aside','','writing-search');
      node.id='writing-search';node.translate=false;
      node.setAttribute('role','search');node.setAttribute('aria-label',T('Поиск и замена','Find and replace'));
      const header=el(node,'header');
      el(header,'h2',T('Поиск и замена','Find and replace'));
      const dock=action(header,'⇆',()=>node.classList.toggle('writing-left'),'writing-side',T('Перенести панель на другую сторону','Move panel to the other side'));
      dock.setAttribute('aria-hidden','false');
      action(header,'×',closeSearch,'writing-close',T('Закрыть поиск','Close search'));
      const form=el(node,'div','','writing-fields');
      const findInput=t.input(form,T('Найти','Find'),'',{type:'search',name:'find',id:'writing-find',autocomplete:'off',spellcheck:false});
      const criteria=el(form,'div','','writing-options');
      const check=(parent,caption,which,on=false)=>t.input(parent,caption,on,{type:'checkbox',id:'writing-'+which,name:which});
      const matchCase=check(criteria,T('Учитывать регистр','Match case'),'case');
      const exact=check(criteria,T('Слово целиком','Whole words'),'whole');
      const width=check(criteria,T('Различать ширину','Match width'),'width');
      width.title=T('Различать A и Ａ, а также полные и узкие формы каны','Distinguish A from Ａ and fullwidth from halfwidth kana');
      const formulas=check(criteria,T('Включая формулы','Include formulas'),'formulas');
      const missing=check(form,T('Только недостающие символы','Missing glyphs only'),'missing');
      const replacement=el(form,'details');
      replacement.id='writing-replacement';
      el(replacement,'summary',T('Заменить','Replace'));
      const replaceInput=t.input(replacement,T('Заменить на','Replace with'),'',{name:'replace',id:'writing-replace',autocomplete:'off',spellcheck:false});
      const replaceActions=el(replacement,'div','','writing-actions');
      const one=action(replaceActions,T('Заменить','Replace'),()=>substitute(false),'writing-replace-one');
      const all=action(replaceActions,T('Заменить все','Replace all'),()=>substitute(true),'writing-replace-all');
      const nav=el(node,'div','','writing-nav');
      const summary=el(nav,'output');summary.setAttribute('aria-live','polite');
      const prev=action(nav,'↑',()=>next(-1),'writing-prev',T('Назад (Shift+F3)','Previous (Shift+F3)'));
      const forward=action(nav,'↓',()=>next(1),'writing-next',T('Вперёд (F3)','Next (F3)'));
      const results=el(node,'div','','writing-results');
      const notice=el(node,'p','','writing-notice');
      notice.setAttribute('role','status');
      let hits=[],index=-1,book=null,revision=0,source='',pageToken=0,timer,dead=false;
      function label(){
        summary.textContent=hits.length?(index+1)+' '+T('из','of')+' '+hits.length:T('Нет совпадений','No matches');
        one.disabled=all.disabled=prev.disabled=forward.disabled=!hits.length;
      }
      function pageFor(pos) {
        let page=0;
        for(const [a,b,p] of book?.pages||[]){
          if(pos<a)break;
          page=p;
          if(pos<b)break;
        }
        return page;
      }
      function showResults(){
        results.replaceChildren();
        const from=Math.min(Math.max(0,hits.length-50),Math.max(0,index-24));
        const count=Math.min(hits.length,from+50);
        for(let i=from;i<count;i++){
          const {a,b}=hits[i];
          const item=action(results,'',()=>jump(i));
          item.removeAttribute('title');item.removeAttribute('aria-label');
          item.setAttribute('aria-current',String(i===index));
          const page=pageFor(a);
          el(item,'small',T('Стр. ','Page ')+(page+1));
          const text=el(item,'span');
          const lineStart=source.lastIndexOf('\n',a-1)+1;
          const before=source.slice(Math.max(lineStart,a-19),a);
          const after=source.slice(b,b+34).split('\n')[0];
          text.append(before);
          el(text,'mark',source.slice(a,b).slice(0,90));
          text.append(after);
        }
        if(hits.length>50) {
          const info=el(results,'small',T('Показаны совпадения ','Showing matches ')+(from+1)+' - '+count);
          info.className='writing-list-hint';
        }
        label();
      }
      async function jump(i) {
        if (dead||!hits.length||source!==ed.text)return;
        const token=++pageToken;
        index=(i+hits.length)%hits.length;
        const {a,b}=hits[index];
        const page=pageFor(a);
        if (ed.activePageIdx!==page) {
          ed.setPage(page);
          await ed.flushCompilation();
          flush();
        }
        if(dead || token!==pageToken || source!==ed.text)return;
        select(a,b,true);
        const live=results.querySelectorAll('button');
        const base=Math.min(Math.max(0,hits.length-50),Math.max(0,index-24));
        if (live.length!==hits.length||!live.length)showResults();
        else live.forEach((v,j)=>v.setAttribute('aria-current',String(j+base===index)));
        label();
        results.querySelector('[aria-current=true]')?.scrollIntoView({block:'nearest'});
      }
      function next(direction) {
        if(!hits.length)return;
        jump(index+direction);
      }
      function scan(selectFirst=false,after=0) {
        if (!book || source!==ed.text) return;
        const query=findInput.value;
        const options={caseSensitive:matchCase.checked,whole:exact.checked,width:width.checked,formulas:formulas.checked};
        if(missing.checked){
          const q=folded(query,options).value;
          hits=book.missing.filter(([a,b])=>!q||folded(source.slice(a,b),options).value===q).map(([a,b])=>({a,b}));
        }else hits=find(source,query,options);
        index=hits.findIndex(hit=>hit.a>=after);
        if(index<0&&hits.length)index=0;
        showResults();
        if (!query&&!missing.checked)summary.textContent=T('Введите запрос','Enter search text');
        if(selectFirst&&index>=0)jump(index);
      }
      async function load(selectFirst=false,after=0) {
        const ticket=++revision;
        pageToken++;
        source=ed.text;book=null;hits=[];index=-1;
        showResults();
        summary.textContent=T('Проверяем страницы…','Indexing pages…');
        try {
          const payload=ed.buildCompilePayload();
          const response=await window.documentTools.api('/api/compile-document',{...payload,writing_index:true,view_only:true,editor_response:true});
          if(dead||ticket!==revision||source!==ed.text)return;
          if(!Array.isArray(response.pages)||!Array.isArray(response.missing))throw Error();
          book=response;
          scan(selectFirst,after);
        } catch {
          if(dead||ticket!==revision)return;
          summary.textContent=T('Проверьте документ','Check document');
          notice.textContent=T('Не удалось получить номера страниц. Исправьте ошибки на листе и повторите поиск.',
            'Could not load page numbers. Resolve document errors and try again.');
        }
      }
      function substitute(every) {
        if(!hits.length||index<0||source!==ed.text)return;
        const items=every?hits:[hits[index]];
        const value=replaceInput.value;
        const edits=items.filter(h=>source.slice(h.a,h.b)!==value).map(({a,b})=>({a,b,value}));
        if(!edits.length){notice.textContent=T('Текст не изменился.','Text was unchanged.');return;}
        const after=revise(source,ed.realism.paragraph_styles||[],edits);
        const pos=edits[0].right;
        commit(after,pos,pos);
        notice.textContent=T('Заменено ','Replaced ')+edits.length+T('. Отменить можно через Ctrl+Z.','. Use Ctrl+Z to undo.');
        clearTimeout(timer);
        load(!every,every?0:pos);
      }
      function activate(openReplace){
        if(openReplace)replacement.open=true;
        findInput.focus();findInput.select();
      }
      panel={node,activate,next,dispose(){dead=true;clearTimeout(timer);},
        changed(){
          clearTimeout(timer);++pageToken;
          timer=setTimeout(()=>{if(!dead)load(false);},170);
        }};
      for(const field of [matchCase,exact,width,formulas,missing,findInput])field.oninput=()=>{
        notice.textContent='';
        for(const other of [exact,formulas])other.disabled=missing.checked;
        scan(true);
      };
      for(const field of [findInput,replaceInput])field.onkeydown=e=>{
        if(e.key==='Enter'&&!e.isComposing){e.preventDefault();if(field===replaceInput)substitute(false);else next(e.shiftKey?-1:1);}
      };
      if(initial.b>initial.a&&initial.b-initial.a<300)findInput.value=ed.text.slice(initial.a,initial.b);
      activate(replace);load(true,initial.a);
    }

    function drawBlock(canvas,paths,w,h,pen,x=0,y=0){
      const ctx=canvas.getContext('2d');
      canvas.width=760;canvas.height=300;
      const s=Math.min(730/(w+5),277/(h+5));
      ctx.setTransform(s,0,0,s,(760-w*s)/2,(300-h*s)/2);
      ctx.translate(-x,-y);
      ctx.strokeStyle='#143d74';ctx.lineWidth=Math.max(1.7/s,pen);ctx.lineJoin='round';ctx.lineCap='round';
      ctx.beginPath();
      for(const path of paths){
        if(!path.length)continue;
        ctx.moveTo(...path[0]);
        for(let i=1;i<path.length;i++)ctx.lineTo(...path[i]);
      }
      ctx.stroke();
    }

    function figurePicker(m,snapshot,scope,original,refresh,readOptions){
      const blocks=fences(snapshot.text);
      if(!blocks.length)return null;
      const area=el(m.body,'section','','writing-figures');
      el(area,'h3',T('Объекты из Markdown','Markdown objects'));
      el(area,'p',T('Предпросмотр отмечает объект для вставки. Снимите отметку, чтобы сохранить исходный текст. После вставки объект можно двигать.',
                    'Previewing an object selects it for insertion. Uncheck it to keep the original text. You can move it on the page.'));
      const cards=el(area,'div','','writing-cards');
      const double=ed.pagePreset==='NOTEBOOK_DOUBLE',middle=ed.pageWidth/2;
      const usable=(double?middle-8-Math.max(ed.marginLeft,ed.marginRight):ed.pageWidth-ed.marginLeft-ed.marginRight)-6;
      const available=ed.pageHeight-ed.marginTop-ed.marginBottom-7;
      const active=block=>!scope.checked||(original.a<=block.a&&block.b<=original.b);
      const api=window.documentTools.api;
      const heightOf=o=>o.height+(o.photo_caption?.height_mm||0);
      let prepared,preparedSelection;
      function anchors(){
        const options=readOptions(),key=JSON.stringify([scope.checked,options]);
        if(prepared&&preparedSelection===key)return prepared;
        preparedSelection=key;
        const a=scope.checked?original.a:0,b=scope.checked?original.b:snapshot.text.length;
        const pins=markdown(snapshot.text,snapshot.styles,a,b,blocks,true,options);
        const payload=ed.buildCompilePayload();
        payload.text.content=pins.text;
        payload.realism={...payload.realism,paragraph_styles:pins.styles};
        if(window.InkIdentity)payload.realism.ink_ids=window.InkIdentity.preview(ed,pins.text,pins.edits);
        prepared=api('/api/compile-document',{...payload,writing_index:true,view_only:true,editor_response:true})
          .then(index=>{
            const rows=new Map((index.anchors||[]).map(([at,...data])=>[at,data]));
            return block=>rows.get(pins.move(block.a,'left'));
          }).catch(error=>{prepared=null;throw error;});
        return prepared;
      }
      function place(ready){
        const occupied=[...ed.images,...ed.graphs,...ed.formulas,...ed.sketches,...ed.tables,...ed.codeBlocks];
        for(const block of ready){
          const item=block.item,parts=block.parts;
          let [page,col,baseline]=block.anchor;
          const multi=parts?.length>1;
          let y=multi?ed.marginTop:Math.max(baseline-ed.fontSize*.45,ed.marginTop+3);
          for(let attempt=0;attempt<=occupied.length*2+3;attempt++){
            if(!multi&&y+heightOf(item)+4>ed.pageHeight-ed.marginBottom){
              if(double&&!col)col=1;
              else {col=0;page++;}
              y=ed.marginTop+3;
            }
            const left=double&&col?middle+8:ed.marginLeft;
            const right=double&&!col?middle-8:ed.pageWidth-ed.marginRight;
            const x=(left+right-item.width)/2;
            if(multi){
              const clash=occupied.find(o=>ed.imagePage(o)>=page&&ed.imagePage(o)<page+parts.length&&
                        o.x<x+item.width+5&&o.x+o.width>x-5);
              if(clash){page=ed.imagePage(clash)+1;continue;}
              for(const [index,part] of parts.entries())occupied.push({...part,page:page+index,x});
              Object.assign(item,{x,y,page});break;
            }
            const overlap=occupied.find(o=>ed.imagePage(o)===page&&o.x<x+item.width+5&&o.x+o.width>x-5&&
                                      o.y<y+heightOf(item)+5&&o.y+heightOf(o)>y-5);
            if(overlap){y=overlap.y+heightOf(overlap)+5;continue;}
            Object.assign(item,{x,y,page});break;
          }
          if(!multi)occupied.push(item);
          block.status.textContent=(multi?T('Листы ','Pages ')+(page+1)+' - '+(page+parts.length)+T(' · показана первая часть',' · first section shown'):
              T('Лист ','Page ')+(page+1))+' · '+item.width+' × '+Number(heightOf(item).toFixed(1))+T(' мм',' mm')+(block.note||'');
        }
      }
      for(const [i,block] of blocks.entries()){
        const qr=block.kind==='qr',table=block.kind==='table',image=block.kind==='image',graph=block.kind==='graph';
        const label=block.label=qr?T('QR-код','QR code'):image?T('Рисунок','Image'):table?T('Таблица','Table'):T('График','Graph');
        const row=block.node=el(cards,'section','','writing-figure');
        row.setAttribute('aria-label',label+' '+(i+1));
        el(row,'strong',label+' · '+T('строка ','line ')+(snapshot.map.row(block.a)+1));
        el(row,'code',block.content.slice(0,164)+(block.content.length>164?'…':''));
        let fileInput,chooseFile;
        if(image){
          fileInput=el(row,'input');fileInput.type='file';fileInput.id='writing-file-'+i;
          fileInput.accept='.png,.jpg,.jpeg,.gif,.webp,.bmp';fileInput.hidden=true;
          chooseFile=t.btn(row,T('Выбрать ','Choose ')+block.filename,()=>fileInput.click(),'writing-file-open-'+i);
        }
        const fields=el(row,'div','','ast-grid');
        const maxW=Math.floor(qr?Math.min(usable,available,500):Math.min(usable,500));
        const defaultWidth=image?block.width:table?Math.max(58,block.cells[0].length*34):qr?40:76;
        const width=t.input(fields,qr?T('Сторона, мм','Side, mm'):T('Ширина, мм','Width, mm'),
          image?defaultWidth:Math.min(defaultWidth,maxW),{id:'writing-width-'+i,min:qr?8:image?1:24,max:maxW,step:.1});
        const second=qr?t.input(fields,T('Перо, мм','Pen, mm'),.35,{id:'writing-pen-'+i,min:.08,max:1.5,step:.01}):
          table?t.input(fields,T('Строка, мм','Row, mm'),10,{id:'writing-row-'+i,min:2,max:Math.floor(available),step:.5}):
          image?t.select(fields,T('Стиль','Style'),[['auto',T('Авто','Auto')],['drawing',T('Тонкий рисунок','Line art')],
            ['lines',T('Линии','Lines')],['tone',T('Штриховка','Hatching')],['portrait',T('Портрет','Portrait')]],'auto'):
          t.input(fields,T('Высота, мм','Height, mm'),Math.min(46,Math.floor(available)),{id:'writing-height-'+i,min:16,max:Math.floor(available),step:1});
        width.required=second.required=true;
        const canvas=el(row,image?'img':'canvas');canvas.hidden=true;
        canvas.setAttribute('aria-label',label+' '+(i+1));canvas.setAttribute('role','img');
        const status=block.status=el(row,'output');status.setAttribute('aria-live','polite');
        const actions=el(row,'div','','writing-figure-actions');
        const include=block.include=t.input(actions,T('Вставить','Insert'),false,{type:'checkbox',id:'writing-include-'+i,disabled:true});
        let revision=0;
        function invalidate(redraw=true){
          ++revision;delete block.item;block.pending=false;
          include.checked=false;include.disabled=true;
          canvas.hidden=true;status.textContent='';block.note='';status.classList.remove('invalid');if(redraw)refresh();
        }
        width.oninput=second.oninput=invalidate;
        block.invalidate=invalidate;
        const prepare=t.btn(actions,T('Предпросмотр','Preview'),async()=>{
          invalidate();
          const ticket=revision;
          if(!width.reportValidity()||!second.reportValidity()||!width.value||!second.value)return;
          const w=width.valueAsNumber,h=qr?w:second.valueAsNumber,pen=qr?second.valueAsNumber:.3;
          const spec=graph?graphSpec(block.content):null;
          if(graph&&!spec){
            status.classList.add('invalid');
            status.textContent=T('Укажите одну функцию, например y = sin(x), и диапазон x: -6..6.',
                                'Enter one function such as y = sin(x) and a range such as x: -6..6.');return;
          }
          const params=qr?{text:block.content,size:w,pen}:
            {...spec,show_axes:true,show_grid:false,show_ticks:true,show_arrows:true,show_labels:true};
          status.textContent=T('Готовим образец…','Preparing preview…');
          block.pending=true;refresh();
          try{
            let item,data;
            if(table){
              item=window.TableStudio.tableModel(ed,tableSpec(block,w,h,ed.fontSize),0);
              data=await window.TableStudio.preview(ed,item,0);
              if(revision!==ticket||!m.d.open)return;
              block.parts=data.positions;
              const pos=data.positions[0];
              drawBlock(canvas,data.strokes,pos.width,pos.height,.3,pos.x,pos.y);
            }else if(image){
              const file=fileInput.files[0];
              if(!matches(file))throw Error(T('Выберите файл с указанным именем.','Choose the matching file.'));
              const {base64,image:element}=await window.PhotoStudio.sourceFile(file);
              if(revision!==ticket||!m.d.open)return;
              const height=w*element.naturalHeight/element.naturalWidth;
              const photo_caption=block.caption?{text:block.caption,align:'center',height_mm:9.3,size_mm:4}:null;
              if(height+(photo_caption?.height_mm||0)>available)throw Error(
                T('Уменьшите ширину. Рисунок с подписью не помещается на листе.','Reduce the width to fit the image and caption.'));
              data=await api('/api/photo-studio/preview?lang='+T('ru','en'),
                {width:w,height,base64,preset:second.value,quality:'balanced',font_id:ed.fontId,photo_caption});
              if(revision!==ticket||!m.d.open)return;
              if(!data.image_strokes||!/^data:image\/png;base64,/i.test(data.preview||''))throw Error(
                T('Нет линий для печати. Выберите другой стиль.','No paths to plot. Try another style.'));
              item={...data.settings,base64,element,width:w,height,photo_caption,id:'img_'+crypto.randomUUID(),
                    wrap:true,wrap_margin:3,opacity:15,cutout:false};
              canvas.alt=block.caption||block.filename;canvas.src=data.preview;
              await canvas.decode();
            }else{
              data=await api(qr?'/api/vector/qr':'/api/render-graph',qr?params:{...params,width_mm:w,height_mm:h,font_id:ed.fontId});
              if(revision!==ticket||!m.d.open)return;
              item={id:(qr?'sketch_':'graph_')+crypto.randomUUID(),width:w,height:h,wrap:true,wrap_margin:3};
              if(qr)Object.assign(item,{strokes:data.strokes,orig_width:w,orig_height:h,min_x:0,min_y:0,
                color:'#1b4987',line_width:1.25,vector:{type:'qr',text:block.content,pen,pitch:data.pitch}});
              else Object.assign(item,params);
              drawBlock(canvas,data.strokes,w,h,pen);
            }
            if(revision!==ticket||!m.d.open)return;
            let request,locate;
            do{
              request=anchors();locate=await request;
              if(revision!==ticket||!m.d.open)return;
            }while(request!==anchors());
            const anchor=locate(block);
            if(!anchor)throw Error(T('Не найдено место на листе.','No placement found on the page.'));
            if(revision!==ticket||!m.d.open)return;
            if(data.missing_glyphs?.length)block.note=T(' · нет знаков ',' · missing ')+data.missing_glyphs.slice(0,20).join(' ');
            canvas.hidden=false;
            block.anchor=anchor;block.item=item;
            include.checked=true;include.disabled=false;
          }catch(error){
            if(revision!==ticket||!m.d.open)return;
            status.classList.add('invalid');
            status.textContent=table||image?error.message:
              T(error.message,qr?'Check the QR text, width and pen size.':'Check the function and axis ranges.');
          }finally{
            if(revision===ticket&&m.d.open){block.pending=false;refresh();}
          }
        },'writing-block-'+i);
        function matches(file){
          return !!file&&file.name.normalize('NFC').toLowerCase()===block.filename.normalize('NFC').toLowerCase();
        }
        if(image){
          prepare.disabled=true;
          fileInput.onchange=()=>{
            invalidate();
            const ok=matches(fileInput.files[0]);prepare.disabled=!ok;
            chooseFile.textContent=(ok?T('Выбрано ','Selected '):T('Выбрать ','Choose '))+block.filename;
            if(!ok){
              status.classList.add('invalid');
              status.textContent=T('Нужно имя файла ','Expected filename ')+block.filename;
            }
          };
        }
      }
      let placing=0;
      scope.addEventListener('change',()=>{placing=0;for(const block of blocks)block.invalidate(false);});
      // Changing the quote gutter may move later objects to another column or
      // page. Recompute just their anchors, preserving the approved previews.
      m.body.querySelector('.writing-md-options').addEventListener('change',async()=>{
        const current=blocks.filter(block=>active(block)&&block.item);
        if(!current.length)return;
        const pending=placing=Symbol();
        try{
          const anchor=await anchors();
          if(placing!==pending||!m.d.open)return;
          for(const block of current){
            const point=anchor(block);
            if(!point)throw Error(T('Не найдено место на листе.','No placement found on the page.'));
            block.anchor=point;
          }
        }catch(error){
          if(placing===pending)for(const block of current){
            block.invalidate(false);
            block.status.textContent=error.message;
            block.status.classList.add('invalid');
          }
        }finally{
          if(placing===pending&&m.d.open){placing=0;refresh();}
        }
      });
      const read=()=>{
        area.hidden=!blocks.some(active);
        for(const block of blocks){
          block.node.hidden=!active(block);
          if(block.item&&!block.include.checked)block.status.textContent=T('Останется код','Keep as text');
        }
        const ready=blocks.filter(b=>active(b)&&b.item&&b.include.checked);
        if(ready.length)place(ready);
        return ready;
      };
      read.pending=()=>!!placing||blocks.some(block=>active(block)&&block.pending);
      return read;
    }

    function formattedPreview(view,result,start,end,ready){
      // Build DOM from plain text. No markdown or QR payload becomes HTML.
      view.replaceChildren();
      const {map,styles}=result;
      const first=map.row(start),last=map.row(Math.max(start,end-1));
      const figures=new Map(ready.map(block=>[map.row(result.move(block.a,'left')),block]));
      let rendered=0;
      for(let i=first;i<=last;i++){
        if(i-first>=250||rendered>=32000){
          el(view,'small',T('Показано начало документа.','Showing the start of the document.'));break;
        }
        const line=map.lines[i],meta=styles[i]||{},item=figures.get(i);
        const a=Math.max(0,start-map.starts[i]),b=Math.min(line.length,end-map.starts[i]);
        if(meta.page_break_before)el(view,'div',T('Новый лист','Page break'),'writing-break');
        if(meta.horizontal_rule&&!line.trim()){el(view,'hr');continue;}
        if(item){
          el(view,'div',item.label+' · '+item.item.width+' × '+Number(item.item.height.toFixed(1))+T(' мм',' mm'),'writing-item');
          continue;
        }
        const p=el(view,'div','','writing-para');
        p.style.textAlign=['right','center','justify'].includes(meta.align)?meta.align:'left';
        if(meta.quote||meta.quote_line)p.classList.add(meta.quote_line?'writing-quote-line':'writing-quote');
        let at=a;
        for(const f of Array.isArray(meta.inline_runs)?meta.inline_runs:[]){
          if(f.end<=a||f.start>=b)continue;
          if(f.start>at)p.append(line.slice(at,f.start));
          const word=el(p,'span',line.slice(Math.max(at,f.start),Math.min(b,f.end)));
          if(f.bold)word.style.fontWeight='700';
          if(f.italic)word.style.fontStyle='italic';
          if(f.scale)word.style.fontSize=Math.max(.5,Math.min(2.5,f.scale))+'em';
          if(f.wavy){
            word.style.textDecoration='underline wavy';
            word.style.textUnderlineOffset='.16em';
            if(f.strike){
              const label=word.textContent;word.textContent='';
              el(word,'span',label).style.textDecoration='line-through';
            }
          }else word.style.textDecoration=[f.underline?'underline':'',f.strike?'line-through':''].join(' ').trim();
          at=f.end;
        }
        if(at<b)p.append(line.slice(at,b));
        rendered+=b-a;
      }
    }

    function transform(kind) {
      jumpEditor();hideMini();closeSearch();
      const md=kind==='markdown';
      const original=range();
      const m=t.modal('writing-convert',md?T('Применить Markdown','Apply Markdown'):T('Пунктуация и пробелы','Punctuation and spacing'));
      if(!m)return;
      const snapshot=doc();
      const selected=original.a!==original.b;
      const scope=t.input(m.body,T('Только выделенный текст','Only the selection'),selected,{type:'checkbox',disabled:!selected});
      scope.parentElement.hidden=!selected;
      const opt={};
      if(md){
        const options=el(m.body,'div','','writing-options writing-md-options');
        opt.handwritten=t.input(options,T('Рукописные акценты','Handwritten emphasis'),false,
          {type:'checkbox',id:'writing-md-handwritten'});
        opt.quoteLine=t.input(options,T('Сплошная черта цитаты','Continuous quote line'),false,
          {type:'checkbox',id:'writing-md-quote-line'});
        const tip=el(m.body,'p',T('Режим добавляет прямую линию под **словом** и волну под *словом*.',
                                   'Handwritten emphasis underlines **text** with a straight line and *text* with a wave.'),'writing-md-tip');
        tip.id='writing-md-tip';
        opt.handwritten.setAttribute('aria-describedby',tip.id);
        const help=el(m.body,'details','','writing-guide');
        el(help,'summary',T('Справка по Markdown и вставке объектов','Markdown and object syntax'));
        el(help,'p',T('# Центрированный заголовок, ## подчёркнутый подзаголовок, списки, цитаты >, задачи - [ ] и - [x].',
                      '# Centered title, ## underlined heading, lists, > quotes and tasks - [ ] and - [x].'));
        el(help,'p',T('**Жирный** печатается вторым проходом пера. Также доступны *курсив*, __подчёркивание__ и ~~зачёркивание~~.',
                      '**Bold** adds a second pen pass. Other styles include *italic*, __underline__ and ~~strikethrough~~.'));
        el(help,'p',T('Между абзацами строка === или \\newpage начинает новый лист. Для разделителя напишите ----. Выравнивание задают -> центр <-, -> справа -> или <- слева.',
                      'Between paragraphs use === or \\newpage to start a new page. Type ---- for a divider, -> center <-, -> right -> or <- left for alignment.'));
        el(help,'p',T('Вставьте блок из примера в свой текст. Формулы и прочий код сохраняются. Ссылки не открываются.',
                      'Paste a sample block into your text. Formulas and other code are preserved. Links are never opened.'));
        el(help,'p',T('Для рисунка укажите только имя и выберите одноимённый файл вручную. Ширина задаётся в миллиметрах.',
                      'Use only a filename for images. Choose the matching local file yourself. Width is in millimeters.'));
        el(help,'pre','| X | Y |\n|:---|---:|\n| 2 | 4 |\n\n![A](chart.png){width=60}\n\n\x60\x60\x60qr\nArctic\n\x60\x60\x60\n\n\x60\x60\x60graph\ny = sin(x)\nx: -6..6\n\x60\x60\x60');
      }else{
        const options=el(m.body,'div','','writing-options');
        for(const [name,ru,en,value] of [
          ['spaces','Лишние пробелы','Extra spaces',true],
          ['punctuation','Пробел после запятой и знаков','Spaces after punctuation',true],
          ['cjk','Сжать пробелы и знаки CJK','Compact CJK spacing and punctuation',false],
          ['arrows','Заменить -> и => на стрелки','Convert -> and => to arrows',false]
        ])opt[name]=t.input(options,T(ru,en),value,{type:'checkbox',name});
        el(m.body,'p',T('Формулы и код остаются как есть. Изменения появятся на листе только после подтверждения.',
                         'Formulas and code stay intact. Changes appear on the page only after you confirm.'));
      }
      const readOptions=()=>Object.fromEntries(Object.entries(opt).map(([k,v])=>[k,v.checked]));
      const figures=md?figurePicker(m,snapshot,scope,original,refresh,readOptions):null;
      const preview=el(m.body,'div','','writing-diff');
      const old=el(preview,'label',T('Сейчас','Before'));
      const now=el(preview,md?'div':'label',T('После обработки','After'));
      const prior=el(old,'textarea'),next=el(now,md?'div':'textarea');
      for(const node of md?[prior]:[prior,next]){node.readOnly=true;node.spellcheck=false;node.wrap='soft';node.rows=8;}
      if(md){
        next.id='writing-rendered';next.tabIndex=0;
        next.setAttribute('role','region');next.setAttribute('aria-label',T('После обработки','After'));
      }
      let result,ready=[];
      t.btn(m.footer,T('Отмена','Cancel'),()=>m.d.close(),'writing-keep');
      const apply=t.btn(m.footer,T('Применить','Apply'),()=>{
        if(ed.text!==snapshot.text||JSON.stringify(ed.realism.paragraph_styles||[])!==JSON.stringify(snapshot.styles))
          throw Error(T('Текст или оформление изменились. Повторите операцию.','Text or formatting changed. Try again.'));
        const at=result.move(original.a,'left');
        commit(result,at,result.move(original.b),ready.map(b=>b.item));m.d.close();
      },'writing-accept');
      apply.classList.add('ast-primary');
      function refresh(){
        const a=scope.checked?original.a:0,b=scope.checked?original.b:snapshot.text.length;
        const enabled=readOptions();
        ready=figures?figures():[];
        result=md?markdown(snapshot.text,snapshot.styles,a,b,ready,false,enabled):cleanup(snapshot.text,snapshot.styles,enabled,a,b);
        prior.value=snapshot.text.slice(a,b);
        if(md)formattedPreview(next,result,result.move(a,'left'),result.move(b),ready);
        else next.value=result.text.slice(result.move(a,'left'),result.move(b));
        const pending=figures?.pending();
        apply.disabled=!!pending||!result.count;
        m.message(pending?T('Готовим образец…','Preparing preview…'):ready.length?T('Объектов к вставке ','Objects to insert ')+ready.length:
          result.count?T('Можно отменить через Ctrl+Z.','Undo with Ctrl+Z.'):T('Нет изменений.','No changes.'));
      }
      m.body.addEventListener('change',refresh);refresh();
    }

    const trigger=ed.triggerRecompile.bind(ed);
    ed.triggerRecompile=function(...args){
      const value=trigger(...args);panel?.changed();return value;
    };
    function dismiss(){
      if(brush){clearPainter();return true;}
      if(bar&&!bar.hidden){hideMini();return true;}
      if(panel){closeSearch();return true;}
      return false;
    }
    function painter(){
      jumpEditor();
      const selection=range();
      if(selection.a===selection.b){
        const m=t.modal('writing-brush-tip',T('Формат по образцу','Format painter'));
        if(!m)return;
        el(m.body,'p',T('Выделите фразу на листе. Нажмите «Образец» на панели над ней, затем выделите текст, которому нужно передать оформление.',
                        'Select a phrase on the page. Choose Paint above the selection, then select the target text.'));
        el(m.body,'p',T('Двойной щелчок по «Образцу» закрепит режим. Для выхода нажмите Esc.',
                         'Double-click Paint to apply the format repeatedly. Press Esc to stop.'));
        t.btn(m.footer,T('Закрыть','Close'),()=>m.d.close());
      }else startPainter();
    }
    t.register('search',0,'Поиск и замена','Find and replace','Ctrl+F, Ctrl+H, переход по листам, недостающие символы',
               'Ctrl+F, Ctrl+H, page navigation and missing glyphs',()=>search());
    t.register('format-painter',0,'Формат по образцу','Format painter','Перенести оформление выделенного текста на другие фразы',
               'Copy formatting from selected text to other phrases',painter);
    t.register('cleanup',0,'Пунктуация и пробелы','Punctuation and spacing','Исправить пробелы, стрелки и знаки CJK с предпросмотром',
               'Preview spacing, arrow and CJK punctuation edits',()=>transform('cleanup'));
    t.register('markdown',0,'Применить Markdown','Apply Markdown','Заголовки, списки, подчёркивание, выравнивание и разрывы страниц',
               'Headings, lists, underline, alignment and page breaks',()=>transform('markdown'));
    window.writingTools={search,next:step=>panel?panel.next(step):search(),dismiss,toggle,selectionChanged,transform,commit,select,range};
    document.getElementById('main-nav')?.addEventListener('click',e=>{
      if(e.target.closest('[data-tab]')?.dataset.tab && !e.target.closest('[data-tab="editor"]')){
        closeSearch();hideMini();clearPainter();
      }
    });
    window.addEventListener('pero-language-change',()=>{
      clearPainter();closeSearch();bar?.remove();bar=null;miniSource=null;
    });
  }
  if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',setup);else setup();
})();

