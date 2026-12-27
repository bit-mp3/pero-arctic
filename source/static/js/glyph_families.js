/* Resolve the same numbered forms in the desktop and portable workshops. */
(() => {
  'use strict';
  const limit=512;
  const key=(ch,slot)=>slot>1 ? ch+'_v'+slot : ch;
  const drawn=g=>Array.isArray(g?.strokes) && g.strokes.some(s=>s?.length);
  function entries(glyphs,ch) {
    const base=glyphs?.[ch], inline=Array.isArray(base?.variants)?base.variants:[];
    const forms=[base,glyphs?.[key(ch,2)],glyphs?.[key(ch,3)]];
    let index=1;
    for(const g of inline) {
      if(!g||typeof g!=='object')continue;
      while(index<3 && forms[index]) index++;
      if(index===limit)break;
      forms[index++]=g;
    }
    return forms;
  }
  function lookup(glyphs,ch,n) {
    if(n===1)return glyphs?.[ch];
    if(n<=3 && !glyphs?.[ch]?.variants?.length)return glyphs?.[key(ch,n)];
    return entries(glyphs,ch)[n-1];
  }
  // Old JSON may store forms 2 and 3 inside the primary letter. Materialise
  // those two before editing so inherited copies cannot displace an original.
  function normalize(glyphs,ch) {
    const base=glyphs[ch];
    if(!base?.variants?.length)return;
    const k2=key(ch,2), k3=key(ch,3);
    if(glyphs[k2]&&glyphs[k3])return;
    for(const k of [k2,k3])if(!glyphs[k] && base.variants.length)glyphs[k]=base.variants.shift();
    if(!base.variants.length)delete base.variants;
  }
  function single(glyph) {
    const {variants, ...result}=glyph || {};
    return JSON.parse(JSON.stringify(result));
  }
  function inherit(glyph) {
    const copy=single(glyph);
    for(const k of ['word_positions','position','context','leadIn','lift'])delete copy[k];
    copy._inheritsFirst=true;
    return copy;
  }
  function replace(b,glyph) {
    const ch=b.currentChar, n=b.currentVariant, glyphs=b.fontData.glyphs;
    if(n>3) {
      const list=glyphs[ch]?.variants;
      if(!Array.isArray(list)||n>limit||n>list.length+3)throw new RangeError('Variant '+n);
      list[n-4]=single(glyph);
    } else {
      const old=glyphs[ch], next=single(glyph);
      if(n===1 && Array.isArray(old?.variants))next.variants=old.variants;
      glyphs[key(ch,n)]=next;
    }
  }
  function get(b) {
    const ch=b.currentChar, glyphs=b.fontData.glyphs;
    normalize(glyphs,ch);
    if(!(b.currentVariant>=1&&b.currentVariant<=Math.min(limit,3+(glyphs[ch]?.variants?.length||0))))b.currentVariant=1;
    const n=b.currentVariant;
    if(n>3)return glyphs[ch].variants[n-4];
    const k=key(ch,n);
    return glyphs[k] ||= n===1 ? {width:12,strokes:[]} : inherit(glyphs[ch]||{width:12,strokes:[]});
  }
  function add(b,empty=false) {
    b.syncInheritedVariants?.();
    const glyph=get(b), glyphs=b.fontData.glyphs, ch=b.currentChar;
    const base=glyphs[ch] ||= {width:12,strokes:[]};
    if((base.variants||[]).length>=limit-3)return;
    for(const n of [2,3])glyphs[key(ch,n)] ||= inherit(base);
    const copy=empty?{width:glyph.width||12,strokes:[]}:inherit(glyph);
    copy._inheritsFirst=false;
    const n=(base.variants ||= []).push(copy)+3;
    b.isDirty=true;
    b.customizedGlyphs?.add(ch);
    b.selectVariant(n);
    b.renderGlyphGrid();
    b.checkpointAutosave?.();
    return n;
  }
  function candidates(glyphs,ch,role,before,after) {
    const forms=entries(glyphs,ch), fixed=glyphs[ch]?.word_positions?.[role];
    if(Number.isInteger(fixed)&&drawn(forms[fixed-1]))return [forms[fixed-1]];
    const choices=[],available=[];
    let best=-1;
    const pos={single:'isolated',start:'initial',middle:'medial',end:'final'}[role];
    for(const g of forms) {
      if(!drawn(g))continue;
      available.push(g);
      let score=0;
      if(g.position && g.position!=='any') {
        if(g.position!==pos)continue;
        score++;
      }
      const c=g.context;
      if(c?.before) {if(c.before!==before)continue;score++;}
      if(c?.after) {if(c.after!==after)continue;score++;}
      if(score>best) {choices.length=0;best=score;}
      if(score===best)choices.push(g);
    }
    return choices.length?choices:available;
  }
  window.ArcticGlyphs=Object.freeze({key,limit,drawn,entries,lookup,normalize,single,inherit,replace,get,add,candidates});
})();
