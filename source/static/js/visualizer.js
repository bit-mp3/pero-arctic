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
      this.pickingPrintEnd = false;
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
    const disabled = total === 0 || this.printRangeLocked;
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
    if (reset) reset.disabled = disabled || (this.startStrokeIndex === 0 && this.selectedEndStroke === null);
  }

  setStartStrokeIndex(idx) {
    if (!this.strokes || this.strokes.length === 0) {
      this.startStrokeIndex = 0;
    } else {
      this.startStrokeIndex = Math.max(0, Math.min(this.endStrokeIndex, Math.round(idx)));
    }
    this.updateRestartLabel();
    this.render();
  }

  setEndStrokeIndex(idx) {
    const last = Math.max(0, this.strokes.length - 1);
    const end = Math.max(this.startStrokeIndex, Math.min(last, Math.round(idx)));
    this.selectedEndStroke = end < last ? end : null;
    this.pickingPrintEnd = false;
    this.updateRestartLabel();
    this.render();
  }

  resetPrintRange() {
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

    const sheetKey = [this.strokes, startIndex, endExclusive, totalW, totalH, s, this.stats?.print_origin_x,
      this.stats?.print_origin_y, this.stats?.paper_skew_degrees, this.stats?.zero_on_baseline, document.documentElement.lang];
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
    ctx.rotate(-(this.stats?.paper_skew_degrees || 0) * Math.PI / 180);
  }

  _paintStaticSheet(ctx, totalW, totalH, s, startIndex, endExclusive) {
    // Clear paper
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, totalW, totalH);

    ctx.save();
    this._applyPrintTransform(ctx, s);
    if(this.stats?.zero_on_baseline){ctx.save();ctx.strokeStyle='#3b9251';ctx.setLineDash([5,4]);ctx.beginPath();ctx.moveTo(0,0);ctx.lineTo(totalW,0);ctx.stroke();ctx.restore();}
    // Origin marker (0, 0)
    ctx.strokeStyle = '#94a3b8';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.arc(0, 0, 10, 0, Math.PI * 2);
    ctx.stroke();
    
    // Draw omitted strokes on both sides of the selected range.
    if (startIndex > 0 || endExclusive < this.strokes.length) {
      ctx.save();
      ctx.strokeStyle = 'rgba(148, 163, 184, 0.45)';
      ctx.lineWidth = 0.9;
      ctx.setLineDash([2, 3]);
      for (let i = 0; i < this.strokes.length; i++) {
        if (i >= startIndex && i < endExclusive) continue;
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
      this._activePrintToken = this.printJob = null;
      this._alignmentTest = this._alignmentActive = this._newOrigin = false;
      this.cancelledByUser = true;
      this.restartDetail = 'Печать прервана. ' + (prog.error || 'Плоттер не подтвердил команду.');
      window.controller?.logConsole?.(this.restartDetail, 'error');
    }
    this.isStreaming = prog.streaming;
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
      this.lastStreamingStrokeIndex = Math.min(end, start + Math.floor((pct / 100) * (end - start + 1)));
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

  async generateGCodeFromStrokes(strokes, startIndex, endIndex) {
    const {machine} = window.editor.buildCompilePayload();
    const result = await window.documentTools.api('/api/compile-print-range', {
      strokes: strokes.slice(startIndex, endIndex + 1),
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
      const action = this.selectedEndStroke !== null ? 'Печатать участок'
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

  async startPrint(alignment = false) {
    if (this._startingPrint || this.isStreaming || this._stoppingPrint) return;
    const epoch=this._requestEpoch;
    const editor = window.editor;
    const page = editor?.activePageIdx ?? 0;
    const documentId = editor && (editor.documentId ||= crypto.randomUUID());
    const verifyPage = () => {
      if (!alignment && editor && (editor.activePageIdx !== page || editor.documentId !== documentId)) {
        throw Error('Во время подготовки выбран другой лист. Выберите нужный лист и нажмите «Начать печать» ещё раз.');
      }
    };
    const prepareDocument = async () => {
      if (editor && !await editor.flushCompilation()) {
        throw Error('Не удалось подготовить последнюю версию текста. Повторите компиляцию перед печатью.');
      }
      if (epoch !== this._requestEpoch || this._stoppingPrint) return false;
      verifyPage();
      return !window.missingGlyphs.show(this.stats?.missing_glyphs);
    };
    this._startingPrint = true;
    this.updateRestartLabel();
    try {
      if (!alignment) {
        if (editor && this.simulationPageKey !== `${documentId}:${page}`) editor.triggerRecompile();
        if (!await prepareDocument()) return;
      }
      const response=await fetch('/api/print-session'),session=await response.json();
      if(!response.ok)throw Error('Не удалось подготовить новое задание');
      if(epoch!==this._requestEpoch||this._stoppingPrint)return;
      verifyPage();
      if(alignment){
        if(!window.app?.isConnected)throw Error('Сначала подключите плоттер.');
        if(!confirm('Поднимите ручку и поставьте её в точку, которую хотите считать X0/Y0, на линии клетки. Вправо должно быть не меньше 100 мм свободного хода. Плоттер поставит 5 точек через 25 мм (0, 25, 50, 75 и 100 мм), затем остановится с поднятой ручкой у последней точки. Автоматического возврата не будет. Начать пробу?'))return;
        this._alignmentTest=true;
      }else{
        if(session.phase==='cancelled'){
          if(!window.app?.isConnected)throw Error('Сначала подключите плоттер.');
          if(!window.startPointReady)throw Error('Подождите загрузки настроек листа.');
          this._newOrigin=true;
          // A clean preview may still use the previous origin.
          editor?.triggerRecompile();
        }
        if (!await prepareDocument()) return;
      }
      if(epoch!==this._requestEpoch||this._stoppingPrint)return;
      verifyPage();
      await this._sendPrint(session.token,epoch,page,verifyPage);
    } catch(e){if(epoch===this._requestEpoch)alert(e.message);}
    finally {if(epoch===this._requestEpoch){this._startingPrint=false;this._newOrigin=false;this._alignmentTest=false;this.updateRestartLabel();}}
  }

  async _sendPrint(sessionToken,epoch,page,verifyPage) {
    if(epoch!==this._requestEpoch||this._stoppingPrint)return;
    let gcodeToSend = this.gcode;
    const alignment = this._alignmentTest === true;
    const startStroke = this.startStrokeIndex;
    const endStroke = this.endStrokeIndex;
    const partial = !alignment && (startStroke > 0 || endStroke < this.strokes.length - 1);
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
    
    // Hide recovery banner once print starts
    document.getElementById('print-interrupted-banner')?.classList.add('hidden');
    
    try {
      const project = alignment ? null : window.editor?.exportProjectState();
      const job = alignment ? null : {page, total: window.editor?.totalPages || 1,
        documentId: project?.documentId, finished: false, partial, startStroke, endStroke};
      this.printJob = job;
      this._dispatchingPrint = true;
      document.getElementById('flip-page-modal')?.classList.add('hidden');
      window.app?.updatePrintPageUI?.();
      const res = await fetch('/api/start-print', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({print_session:sessionToken,gcode:gcodeToSend,project,
          snapshot_thumbnail:project ? window.documentTools?.thumb?.() : null,
          page,partial,new_origin:this._newOrigin===true,alignment_test:alignment})
      });
      const raw = await res.text();
      let data;
      try { data = JSON.parse(raw); }
      catch (_) { throw new Error(res.status === 413 ? 'Задание слишком большое. Разделите его на несколько страниц.' : `Сервер не смог принять задание (HTTP ${res.status}).`); }
      if(epoch!==this._requestEpoch||this._stoppingPrint)return;
      if(res.ok&&data.success){
        this._activePrintToken=data.print_session;this.cancelledByUser=false;this.isStreaming=!job?.finished;this.updateRestartLabel();
        this.restartDetail='';
        this._alignmentActive=alignment;
        if(shifted){
          this.strokes=shifted;
          this.stats={...this.stats,print_origin_x:(this.stats.print_origin_x||0)+anchor[0],print_origin_y:(this.stats.print_origin_y||0)+anchor[1]};
          this.render();
        }
        if(this._newOrigin&&!partial&&window.editor?.gridSettings){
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
        this.showPendingSimulation();
        window.app?.updatePrintPageUI?.();
      }
    }
  }

  async pausePrint() {
    const epoch=this._requestEpoch;
    try {
      const r=await fetch('/api/pause-print', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({print_session:this._activePrintToken})});
      const data=await r.json();if(!r.ok||!data.success)throw Error(data.error||'Не удалось поставить на паузу');
      if(epoch===this._requestEpoch&&this.isStreaming&&data.status?.streaming)this.updateProgress({...data.status.progress,streaming:true,paused:true});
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
    this._newOrigin=false;
    this._alignmentTest=false;
    this._alignmentActive=false;
    this._requestEpoch++;this._stoppingPrint=true;this._startingPrint=false;this._activePrintToken=null;
    this._dispatchingPrint=false;this.printJob=null;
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
      this.restartDetail = result.released
        ? 'Моторы отпущены. Поставьте поднятую ручку в точку начала и нажмите «Новая печать отсюда».'
        : result.release_error || 'Задание отменено. Плоттер отключён.';
    }
    catch(e){this.restartDetail=e.message;alert(e.message);}
    finally{this._stoppingPrint=false;this.updateRestartLabel();}
  }

  finishRelativeJob(kind) {
    this._requestEpoch++;
    this._startingPrint=false;
    this._newOrigin=false;
    this._alignmentTest=false;
    this._alignmentActive=false;
    this._activePrintToken=null;
    this._dispatchingPrint=false;this.printJob=null;
    this.cancelledByUser=true;
    this.restartDetail=kind==='paper-sample'
      ?'Проба готова. Сравните слова в трёх частях листа. Перед печатью документа заново поставьте ручку в начало первой строки.'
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

    // Interactive Click on Canvas to select starting stroke
    this.canvas.addEventListener('click', (e) => {
      if (this.printRangeLocked || this.strokes.length === 0) return;
      const rect = this.canvas.getBoundingClientRect();
      const scaleX = this.canvas.width / rect.width;
      const scaleY = this.canvas.height / rect.height;
      const clickCanvasX = (e.clientX - rect.left) * scaleX;
      const clickCanvasY = (e.clientY - rect.top) * scaleY;
      const localX = clickCanvasX / this.scale - (this.stats?.print_origin_x||0);
      const localY = clickCanvasY / this.scale - (this.stats?.print_origin_y||0);
      const skewAngle = (this.stats?.paper_skew_degrees||0)*Math.PI/180;
      const clickMmX = localX*Math.cos(skewAngle)-localY*Math.sin(skewAngle);
      const clickMmY = localX*Math.sin(skewAngle)+localY*Math.cos(skewAngle);
      
      let bestIdx = -1;
      let bestDistSq = Infinity;
      
      for (let i = 0; i < this.strokes.length; i++) {
        const st = this.strokes[i];
        if (!st || st.length === 0) continue;
        const ptsToCheck = [st[0], st[Math.floor(st.length / 2)], st[st.length - 1]];
        for (const pt of ptsToCheck) {
          const dSq = (pt[0] - clickMmX) ** 2 + (pt[1] - clickMmY) ** 2;
          if (dSq < bestDistSq) {
            bestDistSq = dSq;
            bestIdx = i;
          }
        }
      }
      
      // 30mm tolerance radius (30^2 = 900)
      if (bestIdx !== -1 && bestDistSq <= 900) {
        if (this.pickingPrintEnd) this.setEndStrokeIndex(bestIdx);
        else this.setStartStrokeIndex(bestIdx);
      }
    });

    this.canvas.addEventListener('mousemove', (e) => {
      if (this.printRangeLocked || this.strokes.length === 0) return;
      const rect = this.canvas.getBoundingClientRect();
      const scaleX = this.canvas.width / rect.width;
      const scaleY = this.canvas.height / rect.height;
      const hoverMmX = ((e.clientX - rect.left) * scaleX) / this.scale;
      const hoverMmY = ((e.clientY - rect.top) * scaleY) / this.scale;
      
      let isNear = false;
      for (let i = 0; i < this.strokes.length; i += 3) {
        const st = this.strokes[i];
        if (!st || st.length === 0) continue;
        const p0 = st[0];
        if (Math.abs(p0[0] - hoverMmX) < 15 && Math.abs(p0[1] - hoverMmY) < 15) {
          isNear = true;
          break;
        }
      }
      this.canvas.style.cursor = isNear ? 'pointer' : 'default';
    });
  }
}
