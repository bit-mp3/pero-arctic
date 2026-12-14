// Ordinary typography over the shared document layout. Never change print paths.
window.installRegularDocumentView = function(ed, endpoint, fetchReal) {
  const formulas = new Map();
  let formulaFrame = null;
  function formulaChanged() {
    if (formulaFrame !== null) return;
    formulaFrame = requestAnimationFrame(() => {
      formulaFrame = null;
      ed._regularCache = null;
      ed.render();
    });
  }
  function getFormula(latex) {
    if (!formulas.has(latex)) {
      const item = {pending:true};
      formulas.set(latex,item);
      fetchReal(endpoint+'/formula',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({latex})})
        .then(r=>r.json()).then(data=>{
          Object.assign(item,data,{pending:false});
          if(data.success){
            item.path=new Path2D();
            for(const stroke of data.strokes||[]){
              if(!stroke.length)continue;
              item.path.moveTo(...stroke[0]);
              for(const p of stroke.slice(1))item.path.lineTo(...p);
              item.path.closePath();
            }
          }
          formulaChanged();
        }).catch(()=>{item.pending=false;item.success=false;formulaChanged();});
    }
    return formulas.get(latex);
  }
  const font = size => `${size}px "${ed.normalTextFamily}"`;
  const textSize = line => (line.text_font_size||ed.fontSize)*1.4;


  const measureContext=document.createElement('canvas').getContext('2d');
  const textWidths = new Map();
  function widthOf(text) {
    if (!text) return 0;
    const key = measureContext.font + '\u0000' + text;
    const cached = textWidths.get(key);
    if (cached !== undefined) return cached;
    const width = measureContext.measureText(text).width;
    if (textWidths.size >= 8192) textWidths.clear();
    textWidths.set(key, width);
    return width;
  }
  function buildCache() {
    const ctx=measureContext;
    let cache=ed._regularCache;
    if(cache && cache.source===ed.renderedStrokes && cache.lines===ed.documentLines && cache.problem===ed.problemPreview && cache.family===ed.normalTextFamily)return cache;
    const source = ed._deletePreview ? ed.text : (ed._displayText ?? ed.text);
    const layers=[{source,offset:ed._textStrokeOffset||0,lines:ed.documentLines||[],main:true},...(ed.problemPreview?.text_layers||[])];
    const skip=new Set(),boxes=[],math=[],rows=[];
    let typefaceScale=1;
    for(const layer of layers)for(const line of layer.lines||[]){
      for(let i=line.stroke_start;i<line.stroke_end;i++)skip.add(layer.offset+i);
      const regions=line.formula_regions||[],size=textSize(line),groups=[];
      const positions = new Map((line.caret_positions||[]).map(position=>[position.index,position]));
      const caret = index => positions.get(index)?.x;
      const runs=regions.some(r=>r.display)?[]:(line.glyph_ranges||[]);
      for(const run of runs){
        const group=groups[groups.length-1],between=group?layer.source.slice(group.end,run.source_start):'';
        const x=caret(run.source_start)??line.x_start,previous=group?(caret(group.end)??x):x;
        if(group && (run.source_start===group.end || /^[\s~]*$/.test(between)&&x-previous<size*2.5))group.end=run.source_end;
        else groups.push({start:run.source_start,end:run.source_end});
      }
      ctx.font=font(size);
      const items=groups.map(group=>{
        const raw=layer.source.slice(group.start,group.end),ch=raw.replace(/~/g,'');
        return {...group,raw,ch,fontSize:size,x:caret(group.start)??line.x_start,
          right:caret(group.end)??line.x_end,natural:widthOf(ch)};
      }).filter(item=>item.ch);
      const display=regions.some(r=>r.display);
      for(const r of regions){
        const data=getFormula(r.render_latex||r.latex),fontSize=(r.glyph_size_mm||line.text_font_size||ed.fontSize)*1.4;
        const item={...r,math:true,start:r.source_start,end:r.source_end,fontSize,right:r.x+r.width,
          natural:data.success?data.width_mm/(data.em_mm||7)*fontSize:r.width};
        if(display){
          item.maxWidth=(layer.max_x??(ed.pageWidth-ed.marginRight))-r.x;
          item.maxHeight=Math.max(r.height,r.height+(line.effective_line_spacing||line.line_spacing||ed.lineSpacing)-size*.7-.8);
          item.baseline=null;math.push(item);
          if(r.prefix)boxes.push({ch:r.prefix,x:r.prefix_x,y:line.y-size*.7,width:widthOf(r.prefix),
            height:size,fontSize:size,baseline:r.baseline??line.y,scale:1});
        }else items.push(item);
      }
      items.sort((a,b)=>a.start-b.start);
      const segments=[];
      for(const item of items){
        let segment=segments[segments.length-1],previous=segment?.items[segment.items.length-1];
        if(!segment || item.x-previous.right>size*2.5){segment={items:[],x:item.x,right:item.right,natural:0};segments.push(segment);previous=null;}
        const gap=previous?layer.source.slice(previous.end,item.start).replace(/[^\s]/g,'').replace(/\t/g,'    '):'';
        ctx.font=font(size);item.gap=gap;item.gapWidth=widthOf(gap);
        segment.items.push(item);segment.natural+=item.gapWidth+item.natural;segment.right=Math.max(segment.right,item.right);
      }
      for(const segment of segments)typefaceScale=Math.min(typefaceScale,(segment.right-segment.x)/Math.max(.01,segment.natural));
      rows.push({layer,line,segments,positions});
    }
    typefaceScale=Math.max(.01,typefaceScale);
    const normalLines=[];
    for(const row of rows){
      const {layer,line,segments,positions}=row;
      for(const segment of segments){
        const extra=(segment.right-segment.x)-segment.natural*typefaceScale;
        let x=segment.x+(line.alignment==='center'?extra/2:line.alignment==='right'?extra:0),previous=null;
        for(const item of segment.items){
          ctx.font=font(textSize(line)*typefaceScale);
          if(previous)for(let i=0;i<=item.gap.length;i++)positions.set(previous.end+i,{index:previous.end+i,
            x:x+widthOf(item.gap.slice(0,i))});
          x+=item.gapWidth*typefaceScale;
          const width=item.natural*typefaceScale;
          if(item.math){
            math.push({...item,x,width,maxWidth:width,maxHeight:Math.max(item.height,(line.effective_line_spacing||line.line_spacing||ed.lineSpacing)*.9),
              baseline:line.y,fontSize:item.fontSize*typefaceScale,fixedSize:true});
            positions.set(item.start,{index:item.start,x});positions.set(item.end,{index:item.end,x:x+width});
          }else{
            const fontSize=item.fontSize*typefaceScale;
            boxes.push({ch:item.ch,source_start:item.start,source_end:item.end,x,y:line.y-fontSize*.7,width,
              height:fontSize,fontSize,baseline:line.y,scale:1});
            ctx.font=font(fontSize);
            for(let i=0;i<=item.raw.length;i++)positions.set(item.start+i,{index:item.start+i,
              x:x+widthOf(item.raw.slice(0,i).replace(/~/g,''))});
          }
          x+=width;previous=item;
        }
      }
      if(layer.main)normalLines.push({...line,caret_positions:[...positions.values()].sort((a,b)=>a.index-b.index),
        font_size:(line.text_font_size||ed.fontSize)*typefaceScale});
    }
    for(const item of math)if(!item.fixedSize)item.fontSize*=typefaceScale;
    for(const box of boxes)if(box.source_start===undefined){box.fontSize*=typefaceScale;box.height=box.fontSize;ctx.font=font(box.fontSize);box.width=widthOf(box.ch);}
    for(let i=ed._imageStrokeRange?.[0]||0;i<(ed._imageStrokeRange?.[1]||0);i++)skip.add(i);
    const path=new Path2D();
    ed.renderedStrokes.forEach((stroke,i)=>{if(skip.has(i)||!stroke?.length)return;
      path.moveTo(...stroke[0]);for(const p of stroke.slice(1))path.lineTo(...p);});
    ed.regularTextBoxes=boxes;
    return ed._regularCache={source:ed.renderedStrokes,lines:ed.documentLines,problem:ed.problemPreview,
      family:ed.normalTextFamily,boxes,math,path,displayLines:normalLines,typefaceScale};
  }

  function drawMath(ctx,region) {
    const latex=region.render_latex||region.latex,item=getFormula(latex);
    ctx.fillStyle=ed.highlightPageOverflow!==false&&(region.x<0||region.y<0||region.x+region.width>ed.pageWidth||region.y+region.height>ed.pageHeight)?'#c62838':'#182534';
    if(item.success && item.path){
      const scale=Math.min(region.fontSize/(item.em_mm||7),(region.maxWidth??region.width)/Math.max(.01,item.width_mm),
        (region.maxHeight??region.height)/Math.max(.01,item.height_mm));
      const y=region.baseline!=null?region.baseline-item.baseline_offset_mm*scale:region.y;
      ctx.save();ctx.translate(region.x,y);ctx.scale(scale,scale);ctx.fill(item.path);ctx.restore();
    }else{
      const text=item.unicode_math||latex.replace(/\$/g,'');
      ctx.font=font(region.fontSize);ctx.textBaseline='alphabetic';ctx.textAlign='left';
      ctx.fillText(text,region.x,region.baseline??(region.y+Math.min(region.height,region.fontSize*.75)),region.maxWidth??region.width);
    }
  }

  ed.getDisplayLines=function(){return this.regularTextMode?buildCache(this.ctx).displayLines:this.documentLines||[];};
  ed.drawRegularText=function(ctx){
    const cache=buildCache(ctx);ctx.stroke(cache.path);ed.getBoundaryWarnings?.();
    ctx.fillStyle='#182534';ctx.textBaseline='alphabetic';ctx.textAlign='left';
    for(const box of cache.boxes){
      ctx.font=font(box.fontSize);
      if(ed.highlightPageOverflow!==false&&(box.x<0||box.y<0||box.x+box.width>ed.pageWidth||box.y+box.height>ed.pageHeight)){
        let x=box.x;for(const ch of box.ch){const w=ctx.measureText(ch).width;ctx.fillStyle=x<0||x+w>ed.pageWidth||box.y<0||box.y+box.height>ed.pageHeight?'#c62838':'#182534';ctx.fillText(ch,x,box.baseline);x+=w;}
      }else{ctx.fillStyle='#182534';ctx.fillText(box.ch,box.x,box.baseline);}
    }
    for(const region of cache.math)drawMath(ctx,region);
  };
  ed.drawRegularFormulaObject=function(ctx,obj){drawMath(ctx,{...obj,fontSize:Infinity});};
  ed.regularFormulaStatus=()=>({pending:[...formulas.values()].filter(f=>f.pending).length,
    ready:[...formulas.values()].filter(f=>f.success).length,
    errors:[...formulas].filter(([,v])=>!v.pending&&!v.success).map(([key])=>key)});
};
