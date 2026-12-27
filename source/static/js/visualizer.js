/**
 * Visualizer & Print Execution Module for Pero Arctic
 * Renders 2D G-code trajectories, animates the live pen head position,
 * supports arbitrary starting stroke / line selection (paper jam recovery),
 * and controls high-speed streaming with real-time progress.
 */

class Visualizer {
  constructor(canvasId) {
    this.canvas = document.getElementById(canvasId);
    this.ctx = this.canvas.getContext('2d');
    
    this.pageWidth = 210.0;
    this.pageHeight = 297.0;
    this.scale = 2.0; // px per mm
    
    this.strokes = [];
    this.gcode = [];
    this.stats = null;
    this._requestEpoch=0;this._stoppingPrint=false;this._activePrintToken=null;
    
    // Selective Start & Paper Jam Recovery state
    this.startStrokeIndex = 0;
    this.selectedEndStroke = null;
    this.pickingPrintEnd = false;
    this.interruptedStrokeIndex = null;
    this.lastStreamingStrokeIndex = 0;
    
    // Live execution state
    this.isStreaming = false;
    this.isPaused = false;
    this.currentHeadPos = null;
    
    this._initEvents();
    this.resizeCanvas();
  }

  resizeCanvas() {
    const totalW = Math.round(this.pageWidth * this.scale);
    const totalH = Math.round(this.pageHeight * this.scale);
    if (this.canvas.width !== totalW) this.canvas.width = totalW;
    if (this.canvas.height !== totalH) this.canvas.height = totalH;
    this.canvas.style.aspectRatio = `${totalW} / ${totalH}`;
    this.canvas.style.width = '';
    this.canvas.style.height = '';
    this.render();
  }

  setSimulationData(strokes, gcode, stats, pageKey = null) {
    if (this.isStreaming || this._dispatchingPrint) {
      // Isolate active streaming print job!
      // Do NOT overwrite this.gcode or this.strokes while streaming is running
      this.pendingStrokes = strokes;
      this.pendingGcode = gcode;
      this.pendingStats = stats;
      this.pendingPageKey = pageKey;
      return;
    }
    if (this.simulationPageKey !== pageKey) {
      this.startStrokeIndex = 0;
      this.selectedEndStroke = null;
      this.subset = null;
      this.rangeStale = false;
      this.pickingPrintEnd = false;
    } else if (this.hasRange && strokes !== this.strokes && !this.sameGeometry(strokes)) {
      // Editing cannot turn a small reprint into an unannounced whole-sheet job.
      this.rangeStale = true;
      if(this.subset)this.subset = {...this.subset, stale:true};
    }
    this.simulationPageKey = pageKey;
    this.strokes = strokes || [];
    this.gcode = gcode || [];
    this.stats = stats || {};
    this.pageWidth = this.stats.print_width || this.pageWidth;
    this.pageHeight = this.stats.print_height || this.pageHeight;
    const rotationLabel = document.getElementById('print-rotation-label');
    if (rotationLabel) rotationLabel.textContent = `Поворот ${this.stats.rotation || 0}° · ${this.pageWidth} × ${this.pageHeight} мм`;
    
    // Clamp startStrokeIndex to new stroke bounds
    if (this.startStrokeIndex >= this.strokes.length) {
      this.startStrokeIndex = 0;
    }
    if (this.selectedEndStroke !== null && this.selectedEndStroke >= this.strokes.length) this.selectedEndStroke = null;
    
    // Update UI Stats
    document.getElementById('stat-draw-dist').textContent = `${this.stats.draw_length_mm || 0} мм`;
    document.getElementById('stat-travel-dist').textContent = `${this.stats.travel_length_mm || 0} мм`;
    document.getElementById('stat-total-cmds').textContent = `${this.stats.total_lines || 0}`;
    document.getElementById('stat-est-time').textContent = this.stats.estimated_str || "0 мин 00 сек";
    const breakdown = document.getElementById('precision-times');
    if(breakdown) {
      const parts = this.stats.time_parts;
      breakdown.hidden = !parts;
      const rows = breakdown.querySelectorAll('strong');
      if(parts) rows.forEach((v,i)=>v.textContent = Math.floor(parts[i]/60)+':'+String(Math.floor(parts[i]%60)).padStart(2,'0'));
    }
    
    this.updateRestartLabel();
    this.resizeCanvas();
  }

  showPendingSimulation() {
    if (this.isStreaming || this._dispatchingPrint || !this.pendingGcode) return;
    const pending = [this.pendingStrokes, this.pendingGcode, this.pendingStats, this.pendingPageKey];
    this.pendingStrokes = this.pendingGcode = this.pendingStats = this.pendingPageKey = null;
    this.setSimulationData(...pending);
  }

  get endStrokeIndex() {
    return this.selectedEndStroke ?? Math.max(0, this.strokes.length - 1);
  }

  get printRangeLocked() {
    return this.isStreaming || this._startingPrint || this._dispatchingPrint || this._stoppingPrint;
  }

  _syncPrintRangeControls() {
    const slider = document.getElementById('slider-start-stroke');
    const endSlider = document.getElementById('slider-end-stroke');
    const startLabel = document.getElementById('label-start-stroke');
    const endLabel = document.getElementById('label-end-stroke');
    const pick = document.getElementById('btn-pick-print-end');
    const reset = document.getElementById('btn-reset-start-stroke');
    const total = this.strokes.length;
    const disabled = total === 0 || this.printRangeLocked || !!this.subset || !!this.rangeStale;
    if (disabled) this.pickingPrintEnd = false;
    const startText = total ? `${this.startStrokeIndex + 1} из ${total}` : '—';
    const endText = total ? `${this.endStrokeIndex + 1} из ${total}` : '—';
    if (slider) {
      slider.max = this.endStrokeIndex;
      slider.value = this.startStrokeIndex;
      slider.disabled = disabled;
      slider.setAttribute('aria-valuetext', startText);
    }
    if (endSlider) {
      endSlider.min = this.startStrokeIndex;
      endSlider.max = Math.max(0, total - 1);
      endSlider.value = this.endStrokeIndex;
      endSlider.disabled = disabled;
      endSlider.setAttribute('aria-valuetext', endText);
    }
    if (startLabel) startLabel.textContent = startText;
    if (endLabel) endLabel.textContent = endText;
    if (pick) {
      pick.disabled = disabled;
      pick.setAttribute('aria-pressed', String(this.pickingPrintEnd));
      pick.textContent = this.pickingPrintEnd ? 'Кликните по последнему штриху' : 'Выбрать конец на листе';
    }
    if (reset) reset.disabled = this.printRangeLocked || !this.hasRange;
    const message=document.getElementById('print-subset-info');
    if(message){
      message.hidden=!this.subset&&!this.rangeStale;
      if(this.subset||this.rangeStale){
        const en=document.documentElement.lang==='en';
        message.textContent=this.rangeStale||this.subset?.stale?(en?'Sheet changed. Reset the range and select the strokes again.':'Лист изменился. Сбросьте диапазон и выберите штрихи заново.'):
          (en?'Inside the box · ':'В рамке · ')+this.subset.indices.length+(en?' strokes in ':' штр. из ')+total+(en?'. Grey strokes are skipped.':'. Серые штрихи будут пропущены.');
      }
    }
  }

  get hasRange() {
    return !!this.rangeStale || !!this.subset || this.startStrokeIndex > 0 || this.endStrokeIndex < this.strokes.length - 1;
  }

  // Alternate controllers and storage share the primary preview's exact
  // indices and coordinate system. Never silently upgrade a stale range to all.
  exportRange(selected) {
    const source=this.strokes;
    const scope=this.subset;
    const start=this.startStrokeIndex,end=this.endStrokeIndex;
    if(selected&&(!this.hasRange||this.rangeStale||scope?.stale||start<0||end<start||end>=source.length))
      throw Error(document.documentElement.lang==='en'?'Select the strokes again.':'Выберите штрихи заново.');
    const intervals=selected?(scope?.intervals||[[start,end]]):null;
    const strokes=selected?(scope?scope.indices.map(i=>source[i]):source.slice(start,end+1)):source;
    const valid=()=>source===this.strokes&&(!selected||(!scope?.stale&&this.subset===scope&&
      this.startStrokeIndex===start&&this.endStrokeIndex===end));
    return {intervals,strokes,valid};
  }

  sameGeometry(next) {
    if(!next?.length || next.length!==this.strokes.length)return false;
    const [x,y]=next[0][0],dx=x-this.strokes[0][0][0],dy=y-this.strokes[0][0][1];
    return next.every((st,i)=>st.length===this.strokes[i].length&&st.every(([a,b],j)=>
      Math.abs(a-dx-this.strokes[i][j][0])<.0005&&Math.abs(b-dy-this.strokes[i][j][1])<.0005));
  }

  setPrintGroups(intervals) {
    if(this.printRangeLocked||!intervals.length)return false;
    const indices=[],mask=new Uint8Array(this.strokes.length);
    let previous=-1;
    for(const [a,b] of intervals){
      if(!Number.isInteger(a)||!Number.isInteger(b)||a<=previous||b<a||b>=mask.length)return false;
      for(let i=a;i<=b;i++){indices.push(i);mask[i]=1;}
      previous=b;
    }
    this.rangeStale=false;
    this.startStrokeIndex=indices[0];
    this.selectedEndStroke=previous===this.strokes.length-1?null:previous;
    this.subset=intervals.length>1?{indices,mask,intervals:intervals.map(a=>[...a])}:null;
    this.pickingPrintEnd=false;
    this.updateRestartLabel();
    this.render();
    return true;
  }

  setStartStrokeIndex(idx) {
    if(this.subset)return;
    if (!this.strokes || this.strokes.length === 0) {
      this.startStrokeIndex = 0;
    } else {
      this.startStrokeIndex = Math.max(0, Math.min(this.endStrokeIndex, Math.round(idx)));
    }
    this.updateRestartLabel();
    this.render();
  }

  setEndStrokeIndex(idx) {
    if(this.subset)return;
    const last = Math.max(0, this.strokes.length - 1);
    const end = Math.max(this.startStrokeIndex, Math.min(last, Math.round(idx)));
    this.selectedEndStroke = end < last ? end : null;
    this.pickingPrintEnd = false;
    this.updateRestartLabel();
    this.render();
  }

  resetPrintRange() {
    this.rangeStale=false;
    this.subset=null;
    this.selectedEndStroke = null;
    this.pickingPrintEnd = false;
    this.setStartStrokeIndex(0);
  }

  render() {
    // Machine status still updates, but the hidden simulation needs no painting.
    const pane = document.getElementById('tab-visualizer');
    if (pane && !pane.classList.contains('active')) return;
    if (this.canvas.closest('.simulation-sheet')?.hidden) return;
    const ctx = this.ctx;
    const totalW = this.canvas.width;
    const totalH = this.canvas.height;
    const s = this.scale;
    const startIndex = Math.min(this.startStrokeIndex, this.strokes.length);
    const endExclusive = Math.min(this.strokes.length, this.endStrokeIndex + 1);

    const sheetKey = [this.strokes, this.subset, startIndex, endExclusive, totalW, totalH, s, this.stats?.print_origin_x,
      this.stats?.print_origin_y, this.stats?.paper_skew_degrees, this.stats?.zero_on_baseline, this.stats?.rotation,
      this.stats?.calibrated_pitch, this.stats?.grid_zero?.pitch, this.stats?.paper_view, this.stats?.precision_matrix,document.documentElement.lang];
    if (!this._sheetKey || sheetKey.some((value, index) => value !== this._sheetKey[index])) {
      this._staticSheet ??= document.createElement('canvas');
      if (this._staticSheet.width !== totalW) this._staticSheet.width = totalW;
      if (this._staticSheet.height !== totalH) this._staticSheet.height = totalH;
      this._paintStaticSheet(this._staticSheet.getContext('2d'), totalW, totalH, s, startIndex, endExclusive);
      this._sheetKey = sheetKey;
    }
    ctx.drawImage(this._staticSheet, 0, 0);
    if (this.currentHeadPos) {
      const [x, y] = this.currentHeadPos;
      ctx.save();
      this._applyPrintTransform(ctx, s);
      ctx.fillStyle = '#22c55e';
      ctx.beginPath();
      ctx.arc(x * s, y * s, 5, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.restore();
    }
  }

  _applyPrintTransform(ctx, s) {
    // Machine paths stay physical; translate only their on-screen placement.
    ctx.translate((this.stats?.print_origin_x || 0) * s, (this.stats?.print_origin_y || 0) * s);
    if(this.stats?.precision_matrix){
      const [a,b,c,d]=this.stats.precision_matrix, det=a*d-b*c;
      ctx.transform(d/det,-b/det,-c/det,a/det,0,0);
    }else ctx.rotate(-(this.stats?.paper_skew_degrees || 0) * Math.PI / 180);
  }

  _paintStaticSheet(ctx, totalW, totalH, s, startIndex, endExclusive) {
    // Clear paper
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, totalW, totalH);
    if(this.stats?.paper_view&&window.arcticPaper){
      ctx.save();ctx.scale(s,s);window.arcticPaper.paint(ctx,this.stats.paper_view,s);ctx.restore();
    }else if(this.stats?.calibrated_pitch || this.stats?.grid_zero){
      const unit = (this.stats.calibrated_pitch||this.stats.grid_zero.pitch)*s;
      if(unit>=2){
        ctx.save();ctx.strokeStyle='#d9e7f2';ctx.lineWidth=.75;ctx.beginPath();
        // Grid lines belong to the paper. Offsetting the ink origin must not move them.
        const rotation=Number(this.stats.rotation)||0;
        const left=[90,180].includes(rotation)?((this.stats.print_width||this.pageWidth)*s)%unit:0;
        const top=[180,270].includes(rotation)?((this.stats.print_height||this.pageHeight)*s)%unit:0;
        for(let x=left;x<totalW;x+=unit){ctx.moveTo(x,0);ctx.lineTo(x,totalH);}
        for(let y=top;y<totalH;y+=unit){ctx.moveTo(0,y);ctx.lineTo(totalW,y);}
        ctx.stroke();ctx.restore();
      }
    }

    if(this.stats?.zero_on_baseline){
      const y=(this.stats.print_origin_y||0)*s;
      ctx.save();ctx.strokeStyle='#3b9251';ctx.setLineDash([5,4]);ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(totalW,y);ctx.stroke();ctx.restore();
    }
    ctx.save();
    this._applyPrintTransform(ctx, s);
    // Origin marker (0, 0)
    ctx.strokeStyle = this.stats?.grid_zero ? '#067754' : '#94a3b8';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.arc(0, 0, 10, 0, Math.PI * 2);
    ctx.stroke();
    
    // Draw omitted strokes on both sides of the selected range.
    const mask=this.subset?.mask;
    if (mask || startIndex > 0 || endExclusive < this.strokes.length) {
      ctx.save();
      ctx.strokeStyle = 'rgba(148, 163, 184, 0.45)';
      ctx.lineWidth = 0.9;
      ctx.setLineDash([2, 3]);
      for (let i = 0; i < this.strokes.length; i++) {
        if (i >= startIndex && i < endExclusive && (!mask || mask[i])) continue;
        const stroke = this.strokes[i];
        if (!stroke || stroke.length < 2) continue;
        ctx.beginPath();
        ctx.moveTo(stroke[0][0] * s, stroke[0][1] * s);
        for (let j = 1; j < stroke.length; j++) {
          ctx.lineTo(stroke[j][0] * s, stroke[j][1] * s);
        }
        ctx.stroke();
      }
      ctx.restore();
    }

    // 2. Draw Rapid Travel moves for active strokes (dashed red)
    if (startIndex < endExclusive) {
      ctx.save();
      ctx.strokeStyle = 'rgba(244, 63, 94, 0.4)';
      ctx.lineWidth = 0.8;
      ctx.setLineDash([3, 4]);
      ctx.beginPath();
      
      const firstActiveStroke = this.strokes[startIndex];
      if (firstActiveStroke && firstActiveStroke.length > 0) {
        // Direct travel from origin (0, 0) to starting stroke
        ctx.moveTo(0, 0);
        ctx.lineTo(firstActiveStroke[0][0] * s, firstActiveStroke[0][1] * s);
        
        let lastPt = firstActiveStroke[firstActiveStroke.length - 1];
        for (let i = startIndex + 1; i < endExclusive; i++) {
          if(mask&&!mask[i])continue;
          const stroke = this.strokes[i];
          if (!stroke || stroke.length < 2) continue;
          ctx.moveTo(lastPt[0] * s, lastPt[1] * s);
          ctx.lineTo(stroke[0][0] * s, stroke[0][1] * s);
          lastPt = stroke[stroke.length - 1];
        }
      }
      ctx.stroke();
      ctx.restore();
    }
    
    // 3. Draw Drawing strokes (crisp blue) from startIndex onward
    ctx.save();
    ctx.strokeStyle = '#0284c7';
    ctx.lineWidth = 1.2;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    for (let i = startIndex; i < endExclusive; i++) {
      if(mask&&!mask[i])continue;
      const stroke = this.strokes[i];
      if (!stroke || stroke.length < 2) continue;
      ctx.beginPath();
      ctx.moveTo(stroke[0][0] * s, stroke[0][1] * s);
      for (let j = 1; j < stroke.length; j++) {
        ctx.lineTo(stroke[j][0] * s, stroke[j][1] * s);
      }
      ctx.stroke();
    }
    ctx.restore();

    // 4. Draw Start Position Beacon Pin if offset > 0
    if (startIndex > 0 && startIndex < this.strokes.length) {
      this._drawRangePin(ctx, this.strokes[startIndex]?.[0], s, `Старт ${startIndex + 1}`, -6);
    }
    if (endExclusive > 0 && endExclusive < this.strokes.length) {
      this._drawRangePin(ctx, this.strokes[endExclusive - 1]?.at(-1), s, `Конец ${endExclusive}`, 15);
    }
    ctx.restore();
  }
    
  _drawRangePin(ctx, point, scale, label, labelOffset) {
    if (!point) return;
    const x = point[0] * scale;
    const y = point[1] * scale;
    ctx.save();
    ctx.fillStyle = 'rgba(245, 158, 11, 0.25)';
    ctx.beginPath();
    ctx.arc(x, y, 12, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#f59e0b';
    ctx.beginPath();
    ctx.arc(x, y, 5.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = '#ffffff';
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fillStyle = '#b45309';
    ctx.font = 'bold 11px system-ui, sans-serif';
    ctx.fillText(window.peroT?.(label) ?? label, x + 10, y + labelOffset);
    ctx.restore();
  }

  updateHeadPosition(x, y) {
    const next = Number.isFinite(x) && Number.isFinite(y) ? [x, y] : null;
    if (this.currentHeadPos?.[0] === next?.[0] && this.currentHeadPos?.[1] === next?.[1]) return;
    this.currentHeadPos = next;
    if (this._headFrame) return;
    this._headFrame = requestAnimationFrame(() => {
      this._headFrame = 0;
      this.render();
    });
  }

  showInterruptedBanner(strokeIdx, pct) {
    const banner = document.getElementById('print-interrupted-banner');
    const numSpan = document.getElementById('interrupted-stroke-num');
    const pctSpan = document.getElementById('interrupted-stroke-pct');
    if (!banner) return;
    
    this.interruptedStrokeIndex = strokeIdx;
    if (numSpan) numSpan.textContent = (strokeIdx + 1);
    if (pctSpan) pctSpan.textContent = `${pct.toFixed(1)}%`;
    banner.classList.remove('hidden');
  }

  updateProgress(prog) {
    // In-flight progress for a canceled job must not lock both unlock buttons.
    if ((prog.streaming || prog.paused) && (this._stoppingPrint ||
        this.cancelledByUser && !this._dispatchingPrint && !this.isStreaming)) return;
    const wasStreaming = this.isStreaming;
    if (prog.failed && !this._stoppingPrint) {
      // The WebSocket may report a failed first command before start-print's
      // HTTP response. Invalidate that response as well as an active job.
      this._requestEpoch++;
      this._startingPrint = this._dispatchingPrint = false;
      this._activePrintToken = this._sendingToken = this.printJob = null;
      this._alignmentTest = this._alignmentActive = this._newOrigin = false;
      this.cancelledByUser = true;
      this.restartDetail = 'Печать прервана. ' + (prog.error || 'Плоттер не подтвердил команду.');
      window.controller?.logConsole?.(this.restartDetail, 'error');
    }
    this.isStreaming = prog.streaming;
    window.arcticController?.sync(!!this.isStreaming);
    this.isPaused = prog.paused;
    
    const pct = prog.percent || 0.0;
    const fill = document.getElementById('print-progress-fill');
    const label = document.getElementById('print-progress-pct');
    const timeLabel = document.getElementById('print-progress-time');
    
    if (fill) fill.style.width = `${pct}%`;
    if (label) label.textContent = `${pct}% (${prog.completed}/${prog.total})`;
    
    if (timeLabel && prog.remaining !== undefined) {
      const mins = Math.floor(prog.remaining / 60);
      const secs = Math.floor(prog.remaining % 60);
      timeLabel.textContent = `Осталось: ${mins}м ${secs}с`;
    }

    if (this.isStreaming && this.strokes && this.strokes.length > 0) {
      const start = this.printJob?.startStroke ?? this.startStrokeIndex;
      const end = this.printJob?.endStroke ?? this.endStrokeIndex;
      const selected=this.subset?.indices;
      const count = selected ? selected.length : end-start+1;
      const rank = Number.isSafeInteger(prog.pen_strokes) ? prog.pen_strokes :
        Math.floor(pct / 100 * count);
      this.lastStreamingStrokeIndex = selected ? selected[Math.min(selected.length-1,rank)] :
        Math.min(end, start + rank);
    }

    // Check if printing ended prematurely (interrupted / paper jam)
    if (!this.cancelledByUser && !this._alignmentActive && wasStreaming && !this.isStreaming) {
      if (pct > 0.5 && pct < 98.0) {
        this.showInterruptedBanner(this.lastStreamingStrokeIndex, pct);
      }
    }
    
    // Button states
    const btnStart = document.getElementById('btn-start-print');
    const btnPause = document.getElementById('btn-pause-print');
    const btnResume = document.getElementById('btn-resume-print');
    const alignment = document.getElementById('btn-alignment-test');
    if(alignment)alignment.disabled=this.isStreaming||this._startingPrint||this._stoppingPrint;
    this.updateRestartLabel();
    
    if (this.isStreaming) {
      if (btnStart) btnStart.disabled = true;
      if (this.isPaused) {
        if (btnPause) btnPause.style.display = 'none';
        if (btnResume) btnResume.style.display = 'inline-flex';
      } else {
        if (btnPause) { btnPause.style.display = 'inline-flex'; btnPause.disabled = false; }
        if (btnResume) btnResume.style.display = 'none';
      }
    } else {
      if (btnStart) btnStart.disabled = this._startingPrint || this._stoppingPrint;
      if (btnPause) { btnPause.style.display = 'inline-flex'; btnPause.disabled = true; }
      if (btnResume) btnResume.style.display = 'none';
    }
    if ((wasStreaming || prog.failed) && !this.isStreaming) this.showPendingSimulation();
    if (wasStreaming !== this.isStreaming || prog.failed) window.app?.updatePrintPageUI?.();
  }

  async generateGCodeFromStrokes(strokes, startIndex, endIndex, indices=this.subset?.indices) {
    const {machine} = window.editor.buildCompilePayload();
    const selected=indices?indices.map(i=>strokes[i]):strokes.slice(startIndex,endIndex+1);
    const counts=indices?new Uint32Array(strokes.length+1):null;
    if(counts){
      for(const i of indices)counts[i+1]=1;
      for(let i=1;i<counts.length;i++)counts[i]+=counts[i-1];
    }
    const characters=(this.stats?.character_ranges||[]).filter(r=>r[2]<=endIndex && r[3]>startIndex)
      .map(([i,ch,a,b,row])=>[i,ch,counts?counts[a]:Math.max(a,startIndex)-startIndex,counts?counts[b]:Math.min(endIndex+1,b)-startIndex,row])
      .filter(r=>r[3]>r[2]);
    const result = await window.documentTools.api('/api/compile-print-range', {
      strokes:selected,
      revision:this.stats?.calibration_revision, shifted:this._newOrigin===true,
      characters,
      size:[this.pageWidth,this.pageHeight], origin:[this.stats?.print_origin_x||0,this.stats?.print_origin_y||0],
      machine,
    });
    return result.gcode;
  }

  updateRestartLabel() {
    window.controller?.updateUnlockControls?.();
    this._syncPrintRangeControls();
    const cancelled = !!this.cancelledByUser;
    const prepare = this._startingPrint && !this.isStreaming;
    const label = document.getElementById('print-start-label');
    if (label) {
      const action = this.subset || this.selectedEndStroke !== null ? 'Печатать участок'
        : this.startStrokeIndex > 0 ? 'Начать со штриха №' + (this.startStrokeIndex + 1) : 'Начать печать';
      label.textContent = prepare ? 'Подготовка печати…' : cancelled ? 'Новая печать отсюда' : action;
    }
    const start = document.getElementById('btn-start-print');
    if (start) {
      start.disabled = this.isStreaming || this._startingPrint || this._stoppingPrint;
      start.setAttribute('aria-busy', String(prepare));
    }
    const stop = document.getElementById('btn-stop-print');
    if (stop) {
      stop.disabled = this._stoppingPrint || (!this.isStreaming && !this._startingPrint && !window.app?.isConnected);
      stop.setAttribute('aria-busy', String(this._stoppingPrint));
    }
    const note=document.getElementById('print-restart-note');
    if(note){
      note.hidden=!cancelled&&!this.isPaused;
      note.textContent=cancelled?(this.restartDetail||'Поставьте поднятую ручку на зелёную метку начала текста и нажмите «Новая печать отсюда». Текущее положение станет новым X0/Y0.'):'Пауза. «Продолжить» возобновит задание с места остановки.';
    }
  }

  async captureSession() {
    const target=this.link;
    const res=await fetch('/api/print-session',{cache:'no-store'});
    const session=await res.json();
    if(!res.ok||!session.token)throw Error('Не удалось подготовить новое задание');
    if(target!==this.link || (session.link!==undefined && (target??null)!==session.link))
      throw Error(document.documentElement.lang==='en'?'Connection changed. Review the plotter and start again.':'Подключение изменилось. Проверьте плоттер и запустите задание заново.');
    return session;
  }

  changeLink(next) {
    if(next===undefined||this.link===next)return;
    const old=this.link;
    this.link=next;
    if(old===undefined)return;
    this._requestEpoch++;
    this._startingPrint=this._dispatchingPrint=this._newOrigin=this._alignmentTest=this._alignmentActive=false;
    this._activePrintToken=this._sendingToken=this.printJob=null;
    if(window.app)window.app.nextPrintPage=null;
    document.getElementById('flip-page-modal')?.classList.add('hidden');
    window.arcticRun?.clear();
    if(this.isStreaming||this.isPaused){
      this.cancelledByUser=true;
      this.restartDetail=document.documentElement.lang==='en'?'Connection changed. Check the last stroke.':'Подключение изменилось. Проверьте последний штрих.';
      this.updateProgress({streaming:false,paused:false,total:0,completed:0,percent:0,remaining:0});
    }
    this.updateRestartLabel();
  }

  acceptsReceipt(receipt) {
    const current=this._sendingToken||this._activePrintToken;
    return !receipt || !!(current&&receipt.token?.boot===current.boot&&receipt.token?.epoch===current.epoch);
  }

  reconcile(status) {
    const current=this._activePrintToken, session=status.session;
    if(!session||!current||this._startingPrint||this._stoppingPrint||this._dispatchingPrint)return;
    if(session.phase==='running'&&status.streaming&&
       session.token?.boot===current.boot&&session.token.epoch===current.epoch){
      this.updateProgress({...status.progress,streaming:true,paused:status.paused,pause_pending:status.pause_pending,pause_raised:status.pause_raised});
      return;
    }
    const receipt=session.last;
    if(!receipt||!this.acceptsReceipt(receipt)||status.streaming)return;
    if(receipt.completed){
      if(receipt.kind)this.finishRelativeJob(receipt.kind);
      else if(this.printJob&&!this.printJob.finished)window.app?.onJobCompleted?.();
      this.updateProgress({...status.progress,percent:100,streaming:false,paused:false,remaining:0});
    }else{
      this.updateProgress({...status.progress,failed:true,error:status.connection_error||'Задание остановлено. Проверьте последний штрих.',streaming:false,paused:false,remaining:0});
    }
    this._activePrintToken=null;
  }

  async startPrint(alignment = false, inspect = false) {
    if (this._startingPrint || this.isStreaming || this._stoppingPrint) return;
    const epoch=this._requestEpoch;
    const editor = window.editor;
    const link=this.link;
    const page = editor?.activePageIdx ?? 0;
    const documentId = editor && (editor.documentId ||= crypto.randomUUID());
    const verifyPage = () => {
      if(this.link!==link)throw Error('Подключение плоттера изменилось. Проверьте задание.');
      if(!alignment&&(this.rangeStale||this.subset?.stale))throw Error(document.documentElement.lang==='en'?'Reset and select the changed area again.':'Лист изменился. Сбросьте и выберите участок заново.');
      if (!alignment && editor && (editor.activePageIdx !== page || editor.documentId !== documentId)) {
        throw Error('Во время подготовки выбран другой лист. Выберите нужный лист и нажмите «Начать печать» ещё раз.');
      }
    };
    const prepareDocument = async () => {
      const issue=window.arcticOrigin?.issue?.();
      if(issue)throw Error(issue);
      if (editor && !await editor.flushCompilation()) {
        throw Error('Не удалось подготовить последнюю версию текста. Повторите компиляцию перед печатью.');
      }
      if (epoch !== this._requestEpoch || this._stoppingPrint) return false;
      verifyPage();
      if(window.missingGlyphs.show(this.stats?.missing_glyphs))return false;
      return true;
    };
    this._startingPrint = true;
    this.updateRestartLabel();
    try {
      const session=await this.captureSession();
      if(epoch!==this._requestEpoch||this._stoppingPrint)return;
      if (!alignment) {
        if (editor && this.simulationPageKey !== `${documentId}:${page}`) editor.triggerRecompile();
        if (!await prepareDocument()) return;
      }
      if(epoch!==this._requestEpoch||this._stoppingPrint)return;
      verifyPage();
      if(alignment){
        if(!window.app?.isConnected)throw Error('Сначала подключите плоттер.');
        if(!confirm('Поднимите ручку и поставьте её в точку, которую хотите считать X0/Y0, на линии клетки. Вправо должно быть не меньше 100 мм свободного хода. Плоттер поставит 5 точек через 25 мм (0, 25, 50, 75 и 100 мм), затем остановится с поднятой ручкой у последней точки. Автоматического возврата не будет. Начать пробу?'))return;
        this._alignmentTest=true;
      }else{
        if(session.phase==='cancelled'){
          if(!inspect&&!window.app?.isConnected)throw Error('Сначала подключите плоттер.');
          if(!window.startPointReady)throw Error('Подождите загрузки настроек листа.');
          this._newOrigin=true;
          // A clean preview may still use the previous origin.
          editor?.triggerRecompile();
        }
        if (!await prepareDocument()) return;
      }
      if(epoch!==this._requestEpoch||this._stoppingPrint)return;
      verifyPage();
      if(!alignment&&window.formulaPalette?.guard(this.stats)===false)return;
      await this._sendPrint(session.token,epoch,page,verifyPage,inspect);
    } catch(e){if(epoch===this._requestEpoch)alert(e.message);}
    finally {if(epoch===this._requestEpoch){this._startingPrint=false;this._newOrigin=false;this._alignmentTest=false;this.updateRestartLabel();}}
  }

  async _sendPrint(sessionToken,epoch,page,verifyPage,inspect = false) {
    if(epoch!==this._requestEpoch||this._stoppingPrint)return;
    let gcodeToSend = this.gcode;
    const alignment = this._alignmentTest === true;
    const startStroke = this.startStrokeIndex;
    const endStroke = this.endStrokeIndex;
    const partial = !alignment && (!!this.subset || startStroke > 0 || endStroke < this.strokes.length - 1);
    let shifted = null;
    let anchor = null;
    if (alignment) {
      gcodeToSend = [];
    } else if (partial && this._newOrigin) {
      anchor = this.strokes[startStroke]?.[0];
      if (!anchor) {
        alert('Выберите начальный штрих на листе.');
        return;
      }
      shifted = this.strokes.map(stroke =>
        stroke.map(([x,y]) => [x-anchor[0],y-anchor[1]]));
      gcodeToSend = await this.generateGCodeFromStrokes(shifted, startStroke, endStroke);
    } else if (partial) {
      gcodeToSend = await this.generateGCodeFromStrokes(this.strokes, startStroke, endStroke);
    }
    if(epoch!==this._requestEpoch||this._stoppingPrint)return;
    verifyPage();
    if (!alignment && window.missingGlyphs.show(this.stats?.missing_glyphs)) return;
    if (!alignment && (!gcodeToSend || gcodeToSend.length === 0)) {
      alert("Сначала скомпилируйте документ в редакторе!");
      return;
    }
    
    const sheet = alignment ? undefined : {
      size:[this.pageWidth,this.pageHeight],
      origin:[this.stats?.print_origin_x||0,this.stats?.print_origin_y||0],
      anchor:anchor || [0,0]
    };
    let trial = null;
    const reviewOrigin=!alignment&&!inspect&&!this._newOrigin&&window.app?.isConnected&&
      window.arcticOrigin?.needsReview?.(this.link);
    if(inspect||reviewOrigin){
      if(!window.arcticPreflight)throw Error('Загрузите инструменты проверки листа.');
      const source=this.strokes, stamp=JSON.stringify(window.editor?.buildCompilePayload()?.machine);
      const signature=window.arcticOrigin?.signature?.();
      trial=await window.arcticPreflight.review({sheet,gcode:gcodeToSend,print_session:sessionToken,
        new_origin:this._newOrigin===true,partial,page},this,reviewOrigin);
      if(!trial||epoch!==this._requestEpoch||this._stoppingPrint)return;
      verifyPage();
      if(this.strokes!==source||signature!==window.arcticOrigin?.signature?.()||stamp!==JSON.stringify(window.editor?.buildCompilePayload()?.machine))
        throw Error('Лист или параметры изменились. Проверьте задание заново.');
      if(reviewOrigin){
        if(!trial.originConfirmed)return;
        if(trial.setXY){
          await window.arcticOrigin.setXY();
          return;
        }
        trial=null;
      }
    }

    // Hide recovery banner once print starts
    document.getElementById('print-interrupted-banner')?.classList.add('hidden');
    
    try {
      const project = alignment || trial ? null : window.editor?.exportProjectState();
      if(project&&!partial&&window.arcticRun?.active()){
        await window.arcticRun.verify(page);
        if(epoch!==this._requestEpoch||this._stoppingPrint)return;
        verifyPage();
      }
      const job = alignment || trial ? null : {page, total: window.editor?.totalPages || 1,
        documentId: project?.documentId, finished: false, partial, startStroke, endStroke, intervals:this.subset?.intervals};
      this.printJob = job;
      if(job)job.link=this.link;
      this._sendingToken={boot:sessionToken.boot,epoch:sessionToken.epoch+1};
      window.arcticRun?.bind(job);
      this._dispatchingPrint = true;
      document.getElementById('flip-page-modal')?.classList.add('hidden');
      window.app?.updatePrintPageUI?.();
      const res = await fetch('/api/start-print', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({print_session:sessionToken,gcode:gcodeToSend,project,sheet,...trial,
          simulation_paper:window.app?.isVirtual?this.stats?.paper_view:undefined,
          snapshot_thumbnail:project ? window.documentTools?.thumb?.() : null,
          page,partial,new_origin:this._newOrigin===true,alignment_test:alignment,
          alignment_revision:alignment?this.stats?.calibration_revision:undefined})
      });
      const raw = await res.text();
      let data;
      try { data = JSON.parse(raw); }
      catch (_) { throw new Error(res.status === 413 ? 'Задание слишком большое. Разделите его на несколько страниц.' : `Сервер не смог принять задание (HTTP ${res.status}).`); }
      if(epoch!==this._requestEpoch||this._stoppingPrint)return;
      if(res.ok&&data.success){
        if(job&&!shifted)window.arcticOrigin?.acknowledge?.(this.link);
        this._activePrintToken=data.print_session;this.cancelledByUser=false;this.isStreaming=!job?.finished;this.updateRestartLabel();
        this.restartDetail='';
        this._alignmentActive=alignment||!!trial;
        if(shifted&&!trial){
          this.strokes=shifted;
          this.stats={...this.stats,print_origin_x:(this.stats.print_origin_x||0)+anchor[0],print_origin_y:(this.stats.print_origin_y||0)+anchor[1]};
          this.render();
        }
        if(!trial&&this._newOrigin&&!partial&&window.editor?.gridSettings&&!window.arcticOrigin?.explicit()){
          Object.assign(window.editor.gridSettings,{zeroOnBaseline:true,zeroAtFirstLineX:true});
          window.editor.render();window.app?.flushAutosave?.();
        }
      }
      if (!res.ok || !data.success) {
        this.printJob = null;
        alert(data.error || "Не удалось запустить печать. Проверьте подключение к плоттеру.");
      }
    } catch (e) {
      if (epoch === this._requestEpoch) this.printJob = null;
      alert("Ошибка запуска печати: " + e);
    } finally {
      if (epoch === this._requestEpoch) {
        this._dispatchingPrint = false;
        this._sendingToken=null;
        this.showPendingSimulation();
        window.app?.updatePrintPageUI?.();
      }
    }
  }

  // Use the same inverse of the machine transform as the canvas, then measure
  // the distance in CSS pixels. A long segment can contain no interior nodes.
  _hitStroke(event) {
    if(this.printRangeLocked||this.subset||!this.strokes?.length)return -1;
    const r=this.canvas.getBoundingClientRect();
    if(!r.width||!r.height||!this.scale)return -1;
    const sx=this.scale*r.width/this.canvas.width,sy=this.scale*r.height/this.canvas.height;
    const stats=this.stats||{},angle=(stats.paper_skew_degrees||0)*Math.PI/180;
    const [a,b,c,d]=stats.precision_matrix||[Math.cos(angle),Math.sin(angle),-Math.sin(angle),Math.cos(angle)];
    const det=a*d-b*c;
    if(!(Math.abs(det)>1e-10))return -1;
    const u=(event.clientX-r.left)/sx-(stats.print_origin_x||0);
    const v=(event.clientY-r.top)/sy-(stats.print_origin_y||0);
    const x=a*u+c*v, y=b*u+d*v;
    const tolerance=event.pointerType==='touch'?15:8;
    const tx=tolerance*Math.hypot(a/sx,c/sy),ty=tolerance*Math.hypot(b/sx,d/sy);
    if(this._strokeBounds?.source!==this.strokes){
      const box=new Float64Array(4*this.strokes.length);
      for(let i=0,k=0;i<this.strokes.length;i++,k+=4){
        const points=this.strokes[i];
        let l=Infinity,top=Infinity,right=-Infinity,bottom=-Infinity;
        for(let j=0;j<(points?.length||0);j++){
          const p=points[j];
          l=Math.min(l,p[0]);top=Math.min(top,p[1]);right=Math.max(right,p[0]);bottom=Math.max(bottom,p[1]);
        }
        box[k]=l;box[k+1]=top;box[k+2]=right;box[k+3]=bottom;
      }
      this._strokeBounds={source:this.strokes,box};
    }
    const {box}=this._strokeBounds;
    let best=-1,dist=tolerance*tolerance;
    for(let i=0,k=0;i<this.strokes.length;i++,k+=4){
      if(x+tx<box[k]||y+ty<box[k+1]||x-tx>box[k+2]||y-ty>box[k+3])continue;
      const stroke=this.strokes[i];
      let ax,ay;
      for(let j=0;j<stroke.length;j++){
        const px=stroke[j][0]-x,py=stroke[j][1]-y;
        const bx=(d*px-c*py)*sx/det,by=(a*py-b*px)*sy/det;
        if(!j){ax=bx;ay=by;}
        const dx=bx-ax,dy=by-ay,len=dx*dx+dy*dy;
        const f=len?Math.max(0,Math.min(1,-(ax*dx+ay*dy)/len)):0;
        const dsq=(ax+f*dx)**2+(ay+f*dy)**2;
        if(dsq<dist){dist=dsq;best=i;if(!dsq)return i;}
        ax=bx;ay=by;
      }
    }
    return best;
  }

  async pausePrint(afterLift=false) {
    const epoch=this._requestEpoch;
    try {
      const r=await fetch('/api/pause-print', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({print_session:this._activePrintToken,after_lift:afterLift===true})});
      const data=await r.json();if(!r.ok||!data.success)throw Error(data.error||'Не удалось поставить на паузу');
      if(epoch===this._requestEpoch&&this.isStreaming&&data.status?.streaming){
        this.updateProgress({...data.status.progress,streaming:true,paused:!!data.status.paused});
        window.arcticController?.status(data.status);
      }
    } catch (e) {
      alert(e.message);
    }
  }

  async resumePrint() {
    const epoch=this._requestEpoch;
    try {
      const r=await fetch('/api/resume-print', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({print_session:this._activePrintToken})});
      const data=await r.json();if(!r.ok||!data.success)throw Error(data.error||'Не удалось продолжить печать');
      if(epoch===this._requestEpoch&&this.isStreaming&&data.status?.streaming)this.updateProgress({...data.status.progress,streaming:true,paused:false});
    } catch (e) {
      alert(e.message);
    }
  }

  async stopPrint() {
    if (this._stoppingPrint) return;
    window.arcticRun?.clear();
    this._newOrigin=false;
    this._alignmentTest=false;
    this._alignmentActive=false;
    this._requestEpoch++;this._stoppingPrint=true;this._startingPrint=false;this._activePrintToken=null;
    this._dispatchingPrint=false;this._sendingToken=null;this.printJob=null;
    this.pendingStrokes=this.pendingGcode=this.pendingStats=this.pendingPageKey=null;
    this.cancelledByUser=true;
    this.restartDetail='Останавливаю задание и освобождаю моторы…';
    this.isStreaming=false;this.isPaused=false;this.lastStreamingStrokeIndex=0;this.interruptedStrokeIndex=null;
    this.resetPrintRange();
    document.getElementById('print-interrupted-banner')?.classList.add('hidden');
    document.getElementById('flip-page-modal')?.classList.add('hidden');
    this.updateProgress({streaming:false,paused:false,total:0,completed:0,percent:0,remaining:0});
    try {
      const response=await fetch('/api/stop-print',{method:'POST'});
      const result=await response.json();
      if(!response.ok||!result.success)throw Error(result.error||'Не удалось передать стоп плоттеру');
      if (result.released && window.controller) window.controller._sleeping = true;
      const en=document.documentElement.lang==='en';
      const pen=result.sim_pen_contact===true
        ? (en?'SIM: pen still touching paper.':'SIM: перо осталось на бумаге.')
        : result.sim_pen_contact===false
        ? (en?'SIM: pen clear of paper.':'SIM: перо над бумагой.')
        : (en?'Check that the pen is raised.':'Проверьте, поднята ли ручка.');
      this.restartDetail = result.released
        ? pen+' '+(en?'Motors released. Position the raised pen before starting again.':'Моторы отпущены. Перед новой печатью установите поднятую ручку в точку начала.')
        : result.release_error || (en?'Job cancelled. Plotter disconnected.':'Задание отменено. Плоттер отключён.');
    }
    catch(e){this.restartDetail=e.message;alert(e.message);}
    finally{this._stoppingPrint=false;this.updateRestartLabel();}
  }

  finishRelativeJob(kind) {
    this._sendingToken=null;
    this._requestEpoch++;
    this._startingPrint=false;
    this._newOrigin=false;
    this._alignmentTest=false;
    this._alignmentActive=false;
    this._activePrintToken=null;
    this._dispatchingPrint=false;this.printJob=null;
    this.cancelledByUser=true;
    this.restartDetail=kind==='paper-sample'
      ?'Проба готова. Проверьте результат на бумаге. Перед печатью документа заново поставьте ручку в начало первой строки.'
      :kind==='alignment'
      ?'Проба готова. Сравните пять точек с линией клетки. Перед печатью выставьте начало листа.'
      :kind==='prepared-job'
      ?'Готовое задание напечатано. Перед повтором выставьте точку начала.'
      :'Участок допечатан. Перед новым заданием выставьте точку начала.';
    this.updateProgress({streaming:false,paused:false,total:0,completed:0,percent:0});
    window.editor?.triggerRecompile();
  }

  _initEvents() {
    document.getElementById('btn-start-print')?.addEventListener('click', () => this.startPrint());
    document.getElementById('btn-alignment-test')?.addEventListener('click', () => this.startPrint(true));
    document.getElementById('btn-pause-print')?.addEventListener('click', () => this.pausePrint());
    document.getElementById('btn-resume-print')?.addEventListener('click', () => this.resumePrint());
    document.getElementById('btn-stop-print')?.addEventListener('click', () => this.stopPrint());
    
    // Slider & Reset events
    const slider = document.getElementById('slider-start-stroke');
    slider?.addEventListener('input', (e) => {
      this.setStartStrokeIndex(parseInt(e.target.value, 10));
    });
    document.getElementById('slider-end-stroke')?.addEventListener('input', (e) => {
      this.setEndStrokeIndex(parseInt(e.target.value, 10));
    });
    document.getElementById('btn-pick-print-end')?.addEventListener('click', () => {
      if (this.printRangeLocked || !this.strokes.length) return;
      this.pickingPrintEnd = !this.pickingPrintEnd;
      this._syncPrintRangeControls();
    });

    document.getElementById('btn-reset-start-stroke')?.addEventListener('click', () => {
      this.resetPrintRange();
      document.getElementById('print-interrupted-banner')?.classList.add('hidden');
    });

    // Interrupted recovery button
    document.getElementById('btn-resume-from-interrupted')?.addEventListener('click', () => {
      if (this.interruptedStrokeIndex !== null) {
        this.setStartStrokeIndex(this.interruptedStrokeIndex);
        document.getElementById('print-interrupted-banner')?.classList.add('hidden');
      }
    });

    this.canvas.addEventListener('click',e=>{
      const idx=this._hitStroke(e);
      if(idx<0)return;
      if(this.pickingPrintEnd)this.setEndStrokeIndex(idx);
      else this.setStartStrokeIndex(idx);
    });
    let scheduled=0,hover;
    this.canvas.addEventListener('mousemove',e=>{
      hover=e;
      if(!scheduled)scheduled=requestAnimationFrame(()=>{
        scheduled=0;
        this.canvas.style.cursor=this._hitStroke(hover)<0?'default':'pointer';
      });
    });
  }
}
