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
  const faceFont = (size, face) => (face?.italic?'italic ':'')+(face?.bold?'bold ':'')+font(size);
  const sameFace = (a,b) => a===b || !!a && !!b && a.scale===b.scale && a.bold===b.bold &&
    a.italic===b.italic && a.strike===b.strike && a.underline===b.underline && a.wavy===b.wavy;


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
    const source = ed._deletePreview?.shownText ?? ed._displayText ?? ed.text;
    const layers=[{source,offset:ed._textStrokeOffset||0,lines:ed.documentLines||[],main:true},...(ed.problemPreview?.text_layers||[])];
    const skip=new Set(),boxes=[],math=[],rows=[];
    let typefaceScale=1;
    for(const layer of layers)for(const line of layer.lines||[]){
      for(let i=line.stroke_start;i<line.stroke_end;i++)skip.add(layer.offset+i);
      for(const i of line.fixed_rules||[])skip.delete(layer.offset+i);
      const regions=line.formula_regions||[],size=textSize(line),groups=[];
      const positions = new Map((line.caret_positions||[]).map(position=>[position.index,position]));
      const caret = index => positions.get(index)?.x;
      const runs=regions.some(r=>r.display)?[]:(line.glyph_ranges||[]);
      for(const run of runs){
        const group=groups[groups.length-1],between=group?layer.source.slice(group.end,run.source_start):'';
        const x=caret(run.source_start)??line.x_start,previous=group?(caret(group.end)??x):x;
        // Keep word boundaries on justified lines. The typeface has its own
        // metrics, but the row and its available width come from handwriting.
        const separate=line.justified&&/[ \t]/.test(between);
        if(group && !separate && sameFace(group.face,run.face) && (run.source_start===group.end || /^[\s~]*$/.test(between)&&x-previous<size*2.5))group.end=run.source_end;
        else groups.push({start:run.source_start,end:run.source_end,face:run.face});
      }
      ctx.font=font(size);
      const items=groups.map(group=>{
        const hyphen=line.wrap_hyphen&&group.end===line.char_end;
        const raw=layer.source.slice(group.start,group.end),ch=raw.replace(/~/g,'')+(hyphen?'-':'');
        const fontSize=size*(group.face?.scale||1);
        ctx.font=faceFont(fontSize,group.face);
        return {...group,raw,ch,fontSize,x:caret(group.start)??line.x_start,
          right:hyphen?line.x_end:(caret(group.end)??line.x_end),natural:widthOf(ch)};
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
        const between=previous?layer.source.slice(previous.end,item.start):'';
        if(!segment || (line.justified?between.includes('\t'):item.x-previous.right>size*2.5)){
          if(line.justified&&segment)segment.slots=0; // Keep existing tab stops.
          segment={items:[],x:item.x,right:item.right,natural:0,slots:0};
          segments.push(segment);previous=null;
        }
        const gap=previous?between.replace(/[^\s]/g,'').replace(/\t/g,'    '):'';
        item.slots=line.justified?(gap.match(/ /g)||[]).length:0;
        segment.slots+=item.slots;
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
      const adjustedMath=line.justified&&line.formula_regions?.length?new Map():null;
      for(const segment of segments){
        const extra=(segment.right-segment.x)-segment.natural*typefaceScale;
        const space=segment.slots?Math.max(0,extra)/segment.slots:0;
        let x=segment.x+(line.alignment==='center'?extra/2:line.alignment==='right'?extra:0),previous=null;
        for(const item of segment.items){
          ctx.font=font(textSize(line)*typefaceScale);
          let added=0;
          if(previous)for(let i=0;i<=item.gap.length;i++){
            positions.set(previous.end+i,{index:previous.end+i,x:x+widthOf(item.gap.slice(0,i))+added});
            if(item.gap[i]===' ')added+=space;
          }
          x+=item.gapWidth*typefaceScale+space*item.slots;
          const width=item.natural*typefaceScale;
          if(item.math){
            adjustedMath?.set(item.start,{x,width});
            math.push({...item,x,width,maxWidth:width,maxHeight:Math.max(item.height,(line.effective_line_spacing||line.line_spacing||ed.lineSpacing)*.9),
              baseline:line.y,fontSize:item.fontSize*typefaceScale,fixedSize:true});
            positions.set(item.start,{index:item.start,x});positions.set(item.end,{index:item.end,x:x+width});
          }else{
            const fontSize=item.fontSize*typefaceScale;
            // Text in a justified row is drawn one word at a time. A styled
            // run still has a single continuous rule across the wider spaces.
            if(line.justified&&item.slots&&previous?.box&&sameFace(previous.face,item.face)&&
               (item.face?.underline||item.face?.wavy||item.face?.strike)){
              previous.box.ruleWidth=x-previous.box.x;
            }
            item.box={ch:item.ch,source_start:item.start,source_end:item.end,row:layer.main?normalLines.length:-1,x,y:line.y-fontSize*.7,width,
              height:fontSize,fontSize,baseline:line.y,scale:1,face:item.face};
            boxes.push(item.box);
            ctx.font=faceFont(fontSize,item.face);
            for(let i=0;i<=item.raw.length;i++)positions.set(item.start+i,{index:item.start+i,
              x:x+widthOf(item.raw.slice(0,i).replace(/~/g,''))});
          }
          x+=width;previous=item;
        }
      }
      if(layer.main)normalLines.push({...line,caret_positions:[...positions.values()].sort((a,b)=>a.index-b.index),
        ...(adjustedMath?{formula_regions:line.formula_regions.map(r=>({...r,...adjustedMath.get(r.source_start)}))}:{}),
        font_size:(line.text_font_size||ed.fontSize)*typefaceScale});
    }
    for(const item of math)if(!item.fixedSize)item.fontSize*=typefaceScale;
    for(const box of boxes)if(box.source_start===undefined){box.fontSize*=typefaceScale;box.height=box.fontSize;ctx.font=font(box.fontSize);box.width=widthOf(box.ch);}
    for(let i=ed._imageStrokeRange?.[0]||0;i<(ed._imageStrokeRange?.[1]||0);i++)skip.add(i);
    const path=new Path2D();
    ed.renderedStrokes.forEach((stroke,i)=>{if(skip.has(i)||!stroke?.length)return;
      path.moveTo(...stroke[0]);for(const p of stroke.slice(1))path.lineTo(...p);});
    return ed._regularCache={source:ed.renderedStrokes,text:source,lines:ed.documentLines,problem:ed.problemPreview,
      family:ed.normalTextFamily,boxes,math,path,displayLines:normalLines,typefaceScale};
  }

  // Keep the editable typeface responsive during a slow handwriting pass.
  // The result is a view only. It never replaces authoritative document
  // lines, counts, strokes or the job used by the physical plotter.
  let draft=null;
  function typedRow(base,after){
    const before=base.text,delta=after.length-before.length;
    let a=0,b=before.length;
    while(a<b&&a<after.length&&before[a]===after[a])a++;
    while(b>a&&b+delta>a&&before[b-1]===after[b+delta-1])b--;
    const row=base.displayLines.findIndex(line=>line.char_start<=a&&line.char_end>=b);
    if(row<0)return base;
    const line=base.displayLines[row],end=line.char_end+delta;
    if(line.formula_regions?.length||line.fixed_rules?.length||end<line.char_start)return base;
    const original=before.slice(line.char_start,line.char_end),ch=after.slice(line.char_start,end);
    if(ch.length>512||/[$~\t\r\n]/.test(ch+original)||(!ed._deletePreview&&line.text!==original))return base;
    const old=base.boxes.filter(box=>box.row===row);
    if(old.length>1||(!old.length&&original.trim()))return base;
    const box=old[0],face=box?.face;
    const size=box?.fontSize??textSize(line)*base.typefaceScale;
    measureContext.font=faceFont(size,face);
    const width=widthOf(ch);
    let x=line.x_start;
    if(line.alignment==='center')x=(line.x_start+line.x_end-width)/2;
    if(line.alignment==='right')x=line.x_end-width;
    const right=ed.pagePreset==='NOTEBOOK_DOUBLE'&&!line.col?ed.pageWidth/2:ed.pageWidth-ed.marginRight;
    if(x<0||x+width>right||!Number.isFinite(width))return base;
    // Keep an intact row for complex wraps. A speculative line should
    // never paint over an illustration or an editable object.
    if([ed.images,ed.graphs,ed.formulas,ed.tables,ed.codeBlocks,ed.sketches].some(items=>
        items?.some(item=>(item.page||0)===ed.activePageIdx&&item.y<line.y+size*.3&&
          item.y+(item.height||0)>line.y-size)))return base;
    const boxes=base.boxes.filter(item=>item.row!==row);
    if(ch)boxes.push({ch,row,face,source_start:line.char_start,source_end:end,
      x,y:line.y-size*.7,width,height:size,fontSize:size,baseline:line.y,scale:1});
    const positions=[];
    for(let i=0;i<=ch.length;i++)positions.push({index:line.char_start+i,x:x+widthOf(ch.slice(0,i))});
    const displayLines=base.displayLines.map((other,i)=>{
      if(i<row)return other;
      if(i===row)return {...line,text:ch,char_end:end,x_start:x,x_end:x+width,caret_positions:positions};
      if(!delta)return other;
      return {...other,char_start:other.char_start+delta,char_end:other.char_end+delta,
        caret_positions:other.caret_positions.map(p=>({index:p.index+delta,x:p.x}))};
    });
    return {...base,displayLines,boxes};
  }
  function currentView(){
    const base=buildCache();
    let view=base;
    if(window.PERO_EMBEDDED_WRITER&&ed._typingDraftText===ed.text&&base.text!==ed.text){
      if(draft?.base!==base||draft.text!==ed.text)draft={base,text:ed.text,view:typedRow(base,ed.text)};
      view=draft.view;
    }else draft=null;
    ed.regularTextBoxes=view.boxes;
    return view;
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

  function drawWave(ctx,box){
    if(!box.width)return;
    const w=box.ruleWidth??box.width,h=box.fontSize;
    if(box.wave?.width!==w||box.wave.height!==h){
      const path=new Path2D(),amp=Math.min(w*.105,.44,Math.max(.1,h*.035));
      const count=Math.max(1,Math.min(340,Math.round(w/Math.max(2.2,Math.min(7,h*.55)))));
      path.moveTo(0,0);
      for(let i=0;i<2*count;i++)path.quadraticCurveTo(w*(i+.5)/(2*count),amp*(i%2?-2:2),w*(i+1)/(2*count),0);
      box.wave={path,width:w,height:h};
    }
    ctx.save();ctx.translate(box.x,box.baseline+h*.15);
    ctx.lineWidth=Math.max(.15,h*.036);ctx.strokeStyle=ctx.fillStyle;
    ctx.stroke(box.wave.path);ctx.restore();
  }
  ed.getDisplayLines=function(){return this.regularTextMode?currentView().displayLines:this.documentLines||[];};
  ed.drawRegularText=function(ctx){
    const cache=currentView();ctx.stroke(cache.path);ed.getBoundaryWarnings?.();
    ctx.fillStyle='#182534';ctx.textBaseline='alphabetic';ctx.textAlign='left';
    for(const box of cache.boxes){
      ctx.font=faceFont(box.fontSize,box.face);
      if(ed.highlightPageOverflow!==false&&(box.x<0||box.y<0||box.x+box.width>ed.pageWidth||box.y+box.height>ed.pageHeight)){
        let x=box.x;for(const ch of box.ch){const w=ctx.measureText(ch).width;ctx.fillStyle=x<0||x+w>ed.pageWidth||box.y<0||box.y+box.height>ed.pageHeight?'#c62838':'#182534';ctx.fillText(ch,x,box.baseline);x+=w;}
      }else{ctx.fillStyle='#182534';ctx.fillText(box.ch,box.x,box.baseline);}
      if(box.face?.wavy)drawWave(ctx,box);
      else if(box.face?.underline)ctx.fillRect(box.x,box.baseline+box.fontSize*.1,box.ruleWidth??box.width,Math.max(.15,box.fontSize*.045));
      if(box.face?.strike)ctx.fillRect(box.x,box.baseline-box.fontSize*.27,box.ruleWidth??box.width,Math.max(.15,box.fontSize*.045));
    }
    for(const region of cache.math)drawMath(ctx,region);
  };
  ed.drawRegularFormulaObject=function(ctx,obj){drawMath(ctx,{...obj,fontSize:Infinity});};
  ed.regularFormulaStatus=()=>({pending:[...formulas.values()].filter(f=>f.pending).length,
    ready:[...formulas.values()].filter(f=>f.success).length,
    errors:[...formulas].filter(([,v])=>!v.pending&&!v.success).map(([key])=>key)});
};
