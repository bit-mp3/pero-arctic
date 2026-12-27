/**
 * Canvas Editor Module for Pero Arctic
 * Features:
 * - Clean virtual sheet of paper (Notebook double spread, single notebook, A4, A5).
 * - Blue 5mm grid, 8mm lines, or clean blank page.
 * - Millimeter ruler along top and left edges.
 * - Interactive image manipulation: click to select, move, scale with resize handle.
 * - Drag & drop images and documents directly onto sheet.
 * - Dedicated text input sync with live handwriting rendering.
 * - Humanized strokes, school realism (красная строка, переносы, помарки).
 */

// Keep the normal JSON path for small documents, errors and older servers.
// Large sheets store path lengths in the header and exact x/y pairs after it.
async function readArcticSheet(response) {
  if (response.headers?.get?.('Content-Type') !== 'application/vnd.arctic.sheet-v1') return response.json();
  const buffer = await response.arrayBuffer();
  const view = new DataView(buffer);
  const bytes = view.getUint32(0, true);
  const header = new TextDecoder().decode(new Uint8Array(buffer, 4, bytes));
  const data = JSON.parse(header);
  let offset = 4 + bytes;
  const unpack = lengths => lengths.map(n => {
    if (!Number.isSafeInteger(n) || n < 0 || n > (view.byteLength - offset) / 16) {
      throw new Error('Invalid sheet path length');
    }
    const path = new Array(n);
    for (let i = 0; i < n; ++i, offset += 16) {
      path[i] = [view.getFloat64(offset, true), view.getFloat64(offset + 8, true)];
    }
    return path;
  });
  data.editor_strokes = unpack(data.editor_strokes);
  data.print_strokes = unpack(data.print_strokes);
  if (data.neighbor_preview) data.neighbor_preview.editor_strokes = unpack(data.neighbor_preview.editor_strokes);
  if (offset !== view.byteLength) throw new Error('Invalid sheet response');
  return data;
}

/**
 * History Manager for Pero Arctic
 * Manages Undo / Redo snapshots of the document state
 */
class HistoryManager {
  constructor(editor, maxDepth = 200) {
    this.editor = editor;
    this.maxDepth = maxDepth;
    this.undoStack = [];
    this.redoStack = [];
    this._isApplying = false;
  }

  textEntry(text = this.editor.text, caret = this.editor.caretIndex, inkIds = window.InkIdentity?.capture(this.editor)) {
    return {name:'Ввод текста',kind:'text',text,caret,inkIds,
      paragraphStyles:JSON.parse(JSON.stringify(this.editor.realism.paragraph_styles||[]))};
  }

  pushText(...args) {
    if (this._isApplying) return;
    this.undoStack.push(this.textEntry(...args));
    if (this.undoStack.length > this.maxDepth) this.undoStack.shift();
    this.redoStack = [];
    this.updateUI();
  }

  applyText(entry) {
    const ed = this.editor;
    ed.text = entry.text;
    if(ed.regularTextMode)ed._typingDraftText=entry.text;
    window.InkIdentity?.restore(ed,entry.inkIds);
    if(entry.paragraphStyles) ed.realism.paragraph_styles=JSON.parse(JSON.stringify(entry.paragraphStyles));
    ed._paragraphStyleText=ed.text;
    ed.caretIndex = Math.max(0, Math.min(entry.caret ?? entry.text.length, entry.text.length));
    for (const input of [ed.textInput, ed.directInput]) {
      if (!input) continue;
      input.value = entry.text;
      input.setSelectionRange(ed.caretIndex, ed.caretIndex);
    }
    ed.selectionStart = ed.selectionEnd = null;
    ed.updateTextStats();
    ed.triggerRecompile();
    ed.updateCaretPosition();
  }

  push(actionName = "действие", priorState = null) {
    if (this._isApplying) return;
    try {
      const snapshot = priorState || this.editor.exportProjectState();
      this.undoStack.push({ name: actionName, state: JSON.stringify(snapshot) });
      if (this.undoStack.length > this.maxDepth) this.undoStack.shift();
      this.redoStack = [];
      this.updateUI();
    } catch (e) {
      console.warn("History push error:", e);
    }
  }

  undo() {
    if (this.undoStack.length === 0 || this._isApplying) return;
    this._isApplying = true;
    try {
      const prev = this.undoStack.pop();
      if (prev.kind === 'text') {
        this.redoStack.push(this.textEntry());
        this.applyText(prev);
      } else {
        this.redoStack.push({ name: prev.name, state: JSON.stringify(this.editor.exportProjectState()) });
        this.editor.importProjectState(JSON.parse(prev.state), false);
      }
    } catch (e) {
      console.error("Undo error:", e);
    } finally {
      this._isApplying = false;
      this.updateUI();
    }
  }

  redo() {
    if (this.redoStack.length === 0 || this._isApplying) return;
    this._isApplying = true;
    try {
      const next = this.redoStack.pop();
      if (next.kind === 'text') {
        this.undoStack.push(this.textEntry());
        this.applyText(next);
      } else {
        this.undoStack.push({ name: next.name, state: JSON.stringify(this.editor.exportProjectState()) });
        this.editor.importProjectState(JSON.parse(next.state), false);
      }
    } catch (e) {
      console.error("Redo error:", e);
    } finally {
      this._isApplying = false;
      this.updateUI();
    }
  }

  updateUI() {
    const btnUndo = document.getElementById('btn-undo');
    const btnRedo = document.getElementById('btn-redo');
    if (btnUndo) btnUndo.disabled = (this.undoStack.length === 0);
    if (btnRedo) btnRedo.disabled = (this.redoStack.length === 0);
  }
}

class CanvasEditor {
  constructor(canvasId) {
    this.canvas = document.getElementById(canvasId);
    this.ctx = this.canvas.getContext('2d');
    this.textInput = document.getElementById('document-text-input');
    
    // Page settings
    this.pagePreset = 'NOTEBOOK_SINGLE';
    this.printRotation = 0;
    this.pageWidth = 170.0;
    this.pageHeight = 205.0;
    this.showRedMargins = false;
    this.marginLeft = 2.0;
    this.marginRight = 2.0;
    this.marginTop = 2.0;
    this.marginBottom = 2.0;
    this.gridSettings = {cellMm:5, rowStride:1, lineStride:1, ruleMm:8, lineMode:'step', lineCount:30,writeOnLines:false,manualSpacing:10,manualCompact:false,zeroOnBaseline:false,zeroAtFirstLineX:false,
      copybook:false,copybookHeight:4,copybookSlant:false};
    this.gridType = 'squared'; // 'squared', 'lined', 'none'
    this.showRuler = true;
    this.rulerSize = 24; // pixels
    
    // Multi-page
    this.activePageIdx = 0;
    this.totalPages = 1;
    
    // Zoom & scale
    this.scale = 2.4; // px per mm
    this.zoomFactor = 1.0;
    
    // Text & Font settings
    this.text = "";
    this.fontId = "font_01"; // Default to the bundled cursive font
    this.fontSize = 8.0; // mm
    this.lineSpacing = 10.0; // mm
    this.humanize = {
      jitter_x: 0.8,
      jitter_y: 1.0,
      jitter_rot: 0.6,
      slant_degrees: 0,
      jitter_size: 0.5,
      waviness: 0.8
    };

    // Realism (School & University Notebook)
    this.realism = {
      paragraph_indent: 0.0,
      hyphenation: true,
      error_rate: 0.005,
      strikethrough_style: 'wavy',
      line_waviness: 0.4,
      line_curve_up_mm: 0,
      line_curve_down_mm: 0,
      left_jitter: 0.3,
      line_start_drift_mm: 1.5,
      spacing_variation: 0.3,
      natural_typos: true
    };
    
    // Images
    this.images = [];
    this.selectedImageId = null;
    this.renderedStrokes = [];
    this._pagePreviewRevision = 0;
    this._pagePreviewKey = null;
    this._pagePreviews = new Map();
    this._pageDirection = 1;
    
    // Formula blocks
    this.formulas = [];
    this.selectedFormulaId = null;
    this.isFormulaDragging = false;
    this.isFormulaResizing = false;
    this.formulaStartX = 0;
    this.formulaStartY = 0;
    this.formulaStartH = 0;

    // Graph blocks
    this.graphs = [];
    this.selectedGraphId = null;
    this.isGraphDragging = false;
    this.isGraphResizing = false;
    this.graphStartX = 0;
    this.graphStartY = 0;
    this.graphStartW = 0;
    this.graphStartH = 0;

    // Hand-drawn Sketch blocks (drawings, formulas, notes)
    this.sketches = [];
    this.selectedSketchId = null;
    this.isSketchDragging = false;
    this.isSketchResizing = false;
    this.sketchStartX = 0;
    this.sketchStartY = 0;
    this.sketchStartW = 0;
    this.sketchStartH = 0;

    // Table blocks
    this.tables = [];
    this.selectedTableId = null;
    this.isTableDragging = false;
    this.tableStartX = 0;
    this.tableStartY = 0;

    // Code blocks
    this.codeBlocks = [];
    this.selectedCodeBlockId = null;
    this.isCodeDragging = false;
    this.codeStartX = 0;
    this.codeStartY = 0;
    
    // History Manager for Undo / Redo
    this.history = new HistoryManager(this);

    // Drag & Resize state
    this.isDragging = false;
    this.isResizing = false;
    this.dragStartX = 0;
    this.dragStartY = 0;
    this.imgStartX = 0;
    this.imgStartY = 0;
    this.imgStartW = 0;

    // Sheet visual cursor & direct typing (Word-like inline editing)
    this.sheetCursor = document.getElementById('sheet-cursor');
    this.directInput = document.getElementById('sheet-direct-input');
    this.inlineEditor = document.getElementById('sheet-inline-editor');
    this.inlineInput = document.getElementById('sheet-inline-input');
    this.btnInlineApply = document.getElementById('btn-inline-apply');
    this.btnInlineCancel = document.getElementById('btn-inline-cancel');
    this.currentInlineLine = null;

    this.documentLines = [];
    this.caretIndex = null;
    this.selectionStart = null;
    this.selectionEnd = null;
    this.isSelectingText = false;
    this.selectionAnchor = null;
    this._pulseTimeout = null;
    this.isWordMode = false;
    this._userHasManuallyZoomed = false;
    this._compileDirty = true;
    this._compileQueued = false;
    this._compilePromise = null;
    
    this._initEvents();
    this.resizeCanvas();
    // The split editor may already have fitted this pane to its column.
    setTimeout(() => { if (!this._userHasManuallyZoomed) this.fitToScreen(); }, 80);
    window.addEventListener('resize', () => {
      if (!this._userHasManuallyZoomed) {
        this.fitToScreen();
      }
    });
  }

  fitToScreen() {
    if ((window.PERO_EMBEDDED_WRITER || document.body.classList.contains('split-workspace')) && this._splitAutoFit === false && this._userHasManuallyZoomed) return;
    const vp = document.getElementById('canvas-viewport');
    if (!vp) return;
    const availW = vp.clientWidth - 40;
    const availH = vp.clientHeight - 40;
    if (availW <= 100 || availH <= 100) return;
    
    const ruler = this.showRuler ? this.rulerSize : 0;
    const baseW = this.pageWidth * this.scale + ruler;
    const baseH = this.pageHeight * this.scale + ruler;
    
    const fitFactor = Math.min(availW / baseW, availH / baseH);
    this.zoomFactor = Math.max(0.35, Math.min(1.4, Math.floor(fitFactor * 100) / 100));
    this.resizeCanvas();
    
    const btnFit = document.getElementById('btn-zoom-fit');
    if (btnFit) {
      btnFit.textContent = `⊡ ${Math.round(this.zoomFactor * 100)}%`;
      btnFit.title = "Лист полностью вписан в экран (нажмите для повторной авто-подгонки)";
    }
  }

  resizeCanvas() {
    const pxMm = this.scale * this.zoomFactor;
    const ruler = this.showRuler ? this.rulerSize : 0;
    const totalW = Math.round(this.pageWidth * pxMm + ruler);
    const totalH = Math.round(this.pageHeight * pxMm + ruler);
    this.canvas.width = totalW;
    this.canvas.height = totalH;
    this.canvas.style.width = `${totalW}px`;
    this.canvas.style.height = `${totalH}px`;
    this.render();
    if (this.caretIndex !== null && !this.sheetCursor?.classList.contains('hidden')) {
      this.updateCaretPosition();
    }
  }

  showCaret() {
    if (this.sheetCursor) {
      this.sheetCursor.classList.remove('hidden');
    }
  }

  hideCaret() {
    this.caretIndex = null;
    this.selectionStart = null;
    this.selectionEnd = null;
    if (this.sheetCursor) {
      this.sheetCursor.classList.add('hidden');
    }
  }

  pulseCaretTyping() {
    if (!this.sheetCursor) return;
    this.sheetCursor.classList.add('typing');
    if (this._pulseTimeout) clearTimeout(this._pulseTimeout);
    this._pulseTimeout = setTimeout(() => {
      this.sheetCursor?.classList.remove('typing');
    }, 450);
  }

  updateCaretPosition() {
    if (!this.sheetCursor) return;
    const pxMm = this.scale * this.zoomFactor;
    const ruler = this.showRuler ? this.rulerSize : 0;
    const lines = this.getDisplayLines ? this.getDisplayLines() : (this.documentLines || []);

    let posX_mm = this.marginLeft;
    let posY_mm = this.marginTop + this.fontSize;
    let fontH_mm = this.fontSize;

    if (lines.length > 0) {
      const idx = (this.caretIndex !== null && this.caretIndex !== undefined) ? this.caretIndex : (this.text ? this.text.length : 0);

      if (idx <= lines[0].char_start) {
        const line = lines[0];
        posX_mm = line.x_start;
        posY_mm = line.y;
        fontH_mm = line.font_size || this.fontSize;
      } else if (idx >= lines[lines.length - 1].char_end) {
        const line = lines[lines.length - 1];
        posX_mm = line.x_end;
        posY_mm = line.y;
        fontH_mm = line.font_size || this.fontSize;
      } else {
        let matchedLine = null;
        for (let i = 0; i < lines.length; i++) {
          const l = lines[i];
          if (idx >= l.char_start && idx <= l.char_end) {
            matchedLine = l;
            break;
          }
        }

        if (matchedLine) {
          const charSpan = Math.max(1, matchedLine.char_end - matchedLine.char_start);
          const widthSpan = Math.max(0, matchedLine.x_end - matchedLine.x_start);
          const rel = Math.max(0, Math.min(1, (idx - matchedLine.char_start) / charSpan));
          posX_mm = matchedLine.x_start + rel * widthSpan;
          posY_mm = matchedLine.y;
          fontH_mm = matchedLine.font_size || this.fontSize;
        } else {
          let prev = lines[0];
          for (let i = 0; i < lines.length; i++) {
            if (lines[i].char_end <= idx) prev = lines[i];
          }
          posX_mm = prev.x_end;
          posY_mm = prev.y;
          fontH_mm = prev.font_size || this.fontSize;
        }
      }
    }

    const leftPx = Math.round(ruler + posX_mm * pxMm);
    const topPx = Math.round(ruler + (posY_mm - fontH_mm) * pxMm);
    const heightPx = Math.max(12, Math.round(fontH_mm * pxMm));

    this.sheetCursor.style.left = `${leftPx}px`;
    this.sheetCursor.style.top = `${topPx}px`;
    this.sheetCursor.style.height = `${heightPx}px`;
    this.sheetCursor.classList.remove('hidden');

    if (this.directInput) {
      this.directInput.style.left = `${leftPx}px`;
      this.directInput.style.top = `${topPx}px`;
      this.directInput.style.height = `${heightPx}px`;
    }
  }

  getCharIndexFromCoords(clickX, clickY) {
    const lines = this.getDisplayLines ? this.getDisplayLines() : (this.documentLines || []);
    if (lines.length === 0 || !this.text) return 0;

    let bestLine = lines[0];
    let bestDistY = Infinity;
    for (let i = 0; i < lines.length; i++) {
      const l = lines[i];
      const lineCenterY = l.y - ((l.font_size || this.fontSize) / 2);
      const dy = Math.abs(clickY - lineCenterY);
      if (dy < bestDistY) {
        bestDistY = dy;
        bestLine = l;
      }
    }

    const lastLine = lines[lines.length - 1];
    if (clickY > lastLine.y + (lastLine.line_spacing || 10) * 0.85) {
      return this.text.length;
    }
    if (clickX <= bestLine.x_start) {
      return bestLine.char_start;
    }
    if (clickX >= bestLine.x_end) {
      return bestLine.char_end;
    }
    const wSpan = Math.max(0.1, bestLine.x_end - bestLine.x_start);
    const cSpan = Math.max(1, bestLine.char_end - bestLine.char_start);
    const fraction = Math.max(0, Math.min(1, (clickX - bestLine.x_start) / wSpan));
    return Math.min(bestLine.char_end, bestLine.char_start + Math.round(fraction * cSpan));
  }

  setCaretFromClick(clickX, clickY, e) {
    const oldAnchor=this.selectionStart!==null ? (this.caretIndex===this.selectionStart?this.selectionEnd:this.selectionStart) : this.caretIndex;
    this.caretIndex=this.getCharIndexFromCoords(clickX,clickY);
    const anchor=e?.shiftKey && oldAnchor!==null?oldAnchor:this.caretIndex;
    this.selectionStart=anchor===this.caretIndex?null:Math.min(anchor,this.caretIndex);
    this.selectionEnd=anchor===this.caretIndex?null:Math.max(anchor,this.caretIndex);
    this.selectionAnchor=anchor;
    this.showCaret();this.updateCaretPosition();
    for(const input of [this.directInput,this.textInput])if(input){
      input.value=this.text||'';
      input.setSelectionRange(Math.min(anchor,this.caretIndex),Math.max(anchor,this.caretIndex),this.caretIndex<anchor?'backward':'forward');
    }
    this.directInput?.focus({preventScroll:true});
    if(anchor!==this.caretIndex)this.sheetCursor?.classList.add('hidden');
    this.closeInlineEditor();this.render();
  }

  openInlineEditor(line) {
    if (!line || !this.inlineEditor || !this.inlineInput) return;
    this.currentInlineLine = line;
    const pxMm = this.scale * this.zoomFactor;
    const ruler = this.showRuler ? this.rulerSize : 0;
    const leftPx = Math.round(ruler + line.x_start * pxMm);
    const topPx = Math.max(4, Math.round(ruler + (line.y - (line.font_size || this.fontSize) * 1.6) * pxMm));

    this.inlineEditor.style.left = `${leftPx}px`;
    this.inlineEditor.style.top = `${topPx}px`;
    this.inlineEditor.classList.remove('hidden');

    const lineText = (this.text || "").substring(line.char_start, line.char_end);
    this.inlineInput.value = lineText;
    this.inlineInput.style.width = `${Math.max(220, Math.min(600, (line.x_end - line.x_start) * pxMm + 40))}px`;
    this.inlineInput.focus();
    this.inlineInput.select();
  }

  closeInlineEditor() {
    if (this.inlineEditor) {
      this.inlineEditor.classList.add('hidden');
    }
    this.currentInlineLine = null;
  }

  applyInlineEditor() {
    if (!this.currentInlineLine || !this.inlineInput) return;
    this.history.pushText();
    const line = this.currentInlineLine;
    const newText = this.inlineInput.value;
    const before = (this.text || "").substring(0, line.char_start);
    const after = (this.text || "").substring(line.char_end);
    this.text = before + newText + after;
    this.caretIndex = line.char_start + newText.length;

    if (this.textInput) this.textInput.value = this.text;
    if (this.directInput) {
      this.directInput.value = this.text;
      this.directInput.setSelectionRange(this.caretIndex, this.caretIndex);
    }
    this.updateTextStats();
    this.closeInlineEditor();
    this.updateCaretPosition();
    this.triggerRecompile();
  }

  moveCaretVertical(direction, extend=false) {
    const anchor=this.selectionStart!==null?(this.caretIndex===this.selectionStart?this.selectionEnd:this.selectionStart):this.caretIndex;
    const lines = this.getDisplayLines ? this.getDisplayLines() : (this.documentLines || []);
    if (lines.length === 0 || this.caretIndex === null) return;

    let curLineIdx = 0;
    let minD = Infinity;
    for (let i = 0; i < lines.length; i++) {
      const l = lines[i];
      if (this.caretIndex >= l.char_start && this.caretIndex <= l.char_end) {
        curLineIdx = i;
        break;
      }
      const d = Math.abs(this.caretIndex - l.char_start);
      if (d < minD) {
        minD = d;
        curLineIdx = i;
      }
    }

    const targetIdx = curLineIdx + direction;
    if (targetIdx < 0) {
      this.caretIndex = 0;
    } else if (targetIdx >= lines.length) {
      this.caretIndex = this.text.length;
    } else {
      const curL = lines[curLineIdx];
      const tL = lines[targetIdx];
      const curSpan = Math.max(1, curL.char_end - curL.char_start);
      const frac = Math.max(0, Math.min(1, (this.caretIndex - curL.char_start) / curSpan));
      const tSpan = Math.max(1, tL.char_end - tL.char_start);
      this.caretIndex = Math.min(tL.char_end, Math.max(tL.char_start, tL.char_start + Math.round(frac * tSpan)));
    }

    const start=extend?Math.min(anchor,this.caretIndex):this.caretIndex;
    const end=extend?Math.max(anchor,this.caretIndex):this.caretIndex;
    this.selectionStart=start===end?null:start;this.selectionEnd=start===end?null:end;
    for(const input of [this.directInput,this.textInput])input?.setSelectionRange(start,end,this.caretIndex<anchor?'backward':'forward');
    this.updateCaretPosition();if(start!==end)this.sheetCursor?.classList.add('hidden');this.render();
  }

  setPageSize(widthMm, heightMm, preset) {
    this.pageWidth = widthMm;
    this.pageHeight = heightMm;
    this.pagePreset = preset || 'CUSTOM';
    this.fitToScreen();
    this.triggerRecompile();
  }

  setGridType(type) {
    this.gridType = type || 'squared';
    const select = document.getElementById('page-grid-type');
    if (select) select.value = this.gridType;
    document.querySelectorAll('.btn-grid-toggle').forEach(btn => {
      btn.classList.toggle('active', btn.getAttribute('data-grid') === this.gridType);
    });
    this.render();
  }

  toggleRuler(show) {
    this.showRuler = (show !== undefined ? show : !this.showRuler);
    const btn = document.getElementById('btn-toggle-ruler');
    if (btn) {
      btn.classList.toggle('active', this.showRuler);
      btn.textContent = this.showRuler ? '📏 Линейка: ВКЛ' : '📏 Линейка: ВЫКЛ';
    }
    this.fitToScreen();
  }

  setPage(idx) {
    const previousPage = this.activePageIdx;
    this.activePageIdx = Math.max(0, Math.min(this.totalPages - 1, idx));
    if (previousPage !== this.activePageIdx) this.selectedTableId = null;
    this._tableGesture = this._tableGhost = null;
    this.isTableDragging = false;
    window.TableStudio?.sheet?.update(this);
    this._pageDirection = this.activePageIdx < previousPage ? -1 : 1;
    this.selectedImageId = null;
    this.isDragging = false;
    this.isResizing = false;
    const payload = this.buildCompilePayload();
    const key = this.pagePreviewKey(payload);
    if (key !== null && key === this._pagePreviewKey) {
      const preview = this._pagePreviews.get(this.activePageIdx);
      if (preview) this.paintPagePreview(preview, payload);
    }
    const counter = document.getElementById('page-counter-label');
    if (counter) counter.textContent = `Стр. ${this.activePageIdx + 1} из ${this.totalPages}`;
    this.renderSheetCarousel();
    this.updateTextStats();
    // Reuse only the immediate request. Queued edits get a fresh snapshot,
    // and even a preview hit needs fresh print commands.
    this.compileDocument({payload, key});
    if (window.app && typeof window.app.updatePrintPageUI === 'function') {
      window.app.updatePrintPageUI();
    }
  }

  addFormula(latex, heightMm = 14.0, xMm, yMm, wrap = true, strokeWidth = 0.35) {
    if (this.history) this.history.push("Добавление формулы");
    const fObj = {
      page: this.activePageIdx,
      id: "formula_" + Date.now(),
      latex: latex,
      x: (xMm !== undefined) ? xMm : Math.max(this.marginLeft, this.pageWidth / 2.0 - 30.0),
      y: (yMm !== undefined) ? yMm : (this.marginTop + 15.0),
      height: heightMm,
      width: heightMm * 3.5,
      stroke_width: strokeWidth || 0.35,
      wrap: wrap,
      wrap_margin: 1.0
    };
    this.formulas.push(fObj);
    this.selectedFormulaId = fObj.id;
    this.selectedGraphId = null;
    this.selectedImageId = null;
    this.render();
    this.triggerRecompile();
    return fObj;
  }

  deleteSelectedFormula() {
    if (!this.selectedFormulaId) return;
    if (this.history) this.history.push("Удаление формулы");
    this.formulas = this.formulas.filter(f => f.id !== this.selectedFormulaId);
    this.selectedFormulaId = null;
    this.render();
    this.triggerRecompile();
  }

  getSelectedFormula() {
    return this.formulas.find(f => this.imagePage(f)===this.activePageIdx && f.id === this.selectedFormulaId);
  }

  addGraph(expr, widthMm = 65.0, heightMm = 45.0, xMm, yMm, xMin = -6.28, xMax = 6.28, yMin = null, yMax = null, showAxes = true, showGrid = false, showTicks = true, showArrows = true, showLabels = true, wrap = true) {
    if (this.history) this.history.push("Добавление графика");
    const gObj = {
      page: this.activePageIdx,
      id: "graph_" + Date.now(),
      expr: expr || "sin(x)",
      x: (xMm !== undefined) ? xMm : Math.max(this.marginLeft, this.pageWidth / 2.0 - widthMm / 2.0),
      y: (yMm !== undefined) ? yMm : (this.marginTop + 15.0),
      width: widthMm,
      height: heightMm,
      x_min: xMin,
      x_max: xMax,
      y_min: yMin,
      y_max: yMax,
      show_axes: showAxes,
      show_grid: showGrid,
      show_ticks: showTicks,
      show_arrows: showArrows,
      show_labels: showLabels,
      wrap: wrap,
      wrap_margin: 1.0
    };
    this.graphs.push(gObj);
    this.selectedGraphId = gObj.id;
    this.selectedFormulaId = null;
    this.selectedImageId = null;
    this.render();
    this.triggerRecompile();
    return gObj;
  }

  deleteSelectedGraph() {
    if (!this.selectedGraphId) return;
    if (this.history) this.history.push("Удаление графика");
    this.graphs = this.graphs.filter(g => g.id !== this.selectedGraphId);
    this.selectedGraphId = null;
    this.render();
    this.triggerRecompile();
  }

  getSelectedGraph() {
    return this.graphs.find(g => this.imagePage(g)===this.activePageIdx && g.id === this.selectedGraphId);
  }

  addSketch(strokes, widthMm = 45.0, heightMm = 20.0, xMm, yMm, origWidth = 45.0, origHeight = 20.0, minX = 0, minY = 0, color = '#1e3a8a', lineWidth = 2, wrap = true) {
    if (this.history) this.history.push("Добавление рисунка от руки");
    const sObj = {
      page: this.activePageIdx,
      id: "sketch_" + Date.now(),
      strokes: strokes || [],
      x: (xMm !== undefined) ? xMm : Math.max(this.marginLeft, this.pageWidth / 2.0 - widthMm / 2.0),
      y: (yMm !== undefined) ? yMm : (this.marginTop + 15.0),
      width: widthMm,
      height: heightMm,
      orig_width: origWidth,
      orig_height: origHeight,
      min_x: minX,
      min_y: minY,
      color: color || '#1e3a8a',
      line_width: lineWidth || 2,
      wrap: wrap,
      wrap_margin: 1.0
    };
    this.sketches.push(sObj);
    this.selectedSketchId = sObj.id;
    this.selectedGraphId = null;
    this.selectedFormulaId = null;
    this.selectedImageId = null;
    this.render();
    this.triggerRecompile();
    return sObj;
  }

  deleteSelectedSketch() {
    if (!this.selectedSketchId) return;
    if (this.history) this.history.push("Удаление рисунка от руки");
    this.sketches = this.sketches.filter(s => s.id !== this.selectedSketchId);
    this.selectedSketchId = null;
    this.render();
    this.triggerRecompile();
  }

  getSelectedSketch() {
    return this.sketches.find(s => s.id === this.selectedSketchId);
  }

  addTable(cols = 3, rows = 4, colWidths = [20, 25, 25], rowH = 10, cells = [], xMm, yMm, wrap = true, headerRow = true) {
    if (this.history) this.history.push("Добавление таблицы");
    const totalW = (Array.isArray(colWidths) && colWidths.length > 0) ? colWidths.reduce((a, b) => a + b, 0) : cols * 20;
    const totalH = rows * rowH;
    const tObj = {
      id: "table_" + Date.now(),
      page: this.activePageIdx,
      cols: cols,
      rows: rows,
      col_widths_mm: colWidths,
      row_height_mm: rowH,
      cells_data: cells,
      x: (xMm !== undefined) ? xMm : Math.max(this.marginLeft, this.pageWidth / 2.0 - totalW / 2.0),
      y: (yMm !== undefined) ? yMm : (this.marginTop + 15.0),
      width: totalW,
      height: totalH,
      header_row: headerRow,
      wrap: wrap,
      wrap_margin: 1.0
    };
    this.tables.push(tObj);
    this.selectedTableId = tObj.id;
    this.selectedImageId = null;
    this.selectedFormulaId = null;
    this.selectedGraphId = null;
    this.selectedSketchId = null;
    this.selectedCodeBlockId = null;
    this.render();
    this.triggerRecompile();
    return tObj;
  }

  deleteSelectedTable() {
    if (!this.selectedTableId || !this.tableSection(this.getSelectedTable())) return;
    const title = document.documentElement.lang === 'en' ? 'Delete table' : 'Удаление таблицы';
    if (window.TableStudio?.sheet) window.TableStudio.sheet.remember(this,title);
    else this.history?.push(title);
    this._tableGesture = this._tableGhost = null;
    this.isTableDragging = false;
    this.tables = this.tables.filter(t => t.id !== this.selectedTableId);
    this.selectedTableId = null;
    this.render();
    this.triggerRecompile();
  }

  getSelectedTable() {
    return this.tables.find(t => t.id === this.selectedTableId);
  }

  tableSection(table) {
    if (!table) return null;
    const here = (table.page ?? 0) === this.activePageIdx;
    if (this._tablePageIndex !== this.activePageIdx) return here ? table : null;
    const segment = this._tablePositions?.get(table.id);
    if (!segment) return null;
    if (window.TableStudio?.sheet) return window.TableStudio.sheet.showPart(this,table,segment);
    return {...segment, x: table.x, y: here ? table.y : segment.y};
  }

  addCodeBlock(codeText, lang = "python", xMm, yMm, fontSizeMm = 5.5, lineSpacingMm = 7.5, showBorder = true, showLineNumbers = true, wrap = true, plotterDelayMs = 0) {
    if (this.history) this.history.push("Добавление блока кода");
    const lines = (codeText || "").split("\n");
    const maxLineLen = Math.max(...lines.map(l => l.length), 10);
    const charW = fontSizeMm * 0.6;
    const gutterW = showLineNumbers ? 12.0 : 0;
    const estW = Math.min(this.pageWidth - 30, Math.max(50, gutterW + maxLineLen * charW + 10));
    const estH = Math.max(20, lines.length * lineSpacingMm + 12);

    const cObj = {
      page: this.activePageIdx,
      id: "code_" + Date.now(),
      code_text: codeText,
      lang: lang,
      font_size_mm: fontSizeMm,
      line_spacing_mm: lineSpacingMm,
      show_border: showBorder,
      show_line_numbers: showLineNumbers,
      plotter_delay_ms: plotterDelayMs || 0,
      x: (xMm !== undefined) ? xMm : Math.max(this.marginLeft, this.pageWidth / 2.0 - estW / 2.0),
      y: (yMm !== undefined) ? yMm : (this.marginTop + 15.0),
      width: estW,
      height: estH,
      wrap: wrap,
      wrap_margin: 1.0
    };
    this.codeBlocks.push(cObj);
    this.selectedCodeBlockId = cObj.id;
    this.selectedTableId = null;
    this.selectedImageId = null;
    this.selectedFormulaId = null;
    this.selectedGraphId = null;
    this.selectedSketchId = null;
    this.render();
    this.triggerRecompile();
    return cObj;
  }

  deleteSelectedCodeBlock() {
    if (!this.selectedCodeBlockId) return;
    if (this.history) this.history.push("Удаление блока кода");
    this.codeBlocks = this.codeBlocks.filter(cb => cb.id !== this.selectedCodeBlockId);
    this.selectedCodeBlockId = null;
    this.render();
    this.triggerRecompile();
  }

  getSelectedCodeBlock() {
    return this.codeBlocks.find(cb => this.imagePage(cb)===this.activePageIdx && cb.id === this.selectedCodeBlockId);
  }

  renderSheetCarousel() {
    const container = document.getElementById('sheet-carousel-items');
    if (!container) return;
    const total = Math.max(1, this.totalPages || 1);
    // Keep the focused button and scroll position when flipping through a book.
    while (container.childElementCount > total) container.lastElementChild.remove();
    for (let i = container.childElementCount; i < total; i++) {
      const chip = document.createElement('button');
      chip.className = 'sheet-chip';
      chip.setAttribute('type', 'button');
      chip.title = `Перейти к листу ${i + 1}`;
      chip.innerHTML = `
        <span class="sheet-chip-num">${i + 1}</span>
        <span class="sheet-chip-title">Лист ${i + 1}</span>
      `;
      chip.addEventListener('click', (e) => {
        e.preventDefault();
        this.setPage(i);
      });
      container.appendChild(chip);
    }
    const current = container.children[this.activePageIdx];
    const previous = container.querySelector('.sheet-chip.active');
    if (previous !== current) {
      previous?.classList.remove('active');
      previous?.removeAttribute('aria-current');
      current?.classList.add('active');
      current?.setAttribute('aria-current', 'page');
    }

    const prevBtn = document.getElementById('btn-prev-page');
    const nextBtn = document.getElementById('btn-next-page');
    if (prevBtn) prevBtn.disabled = (this.activePageIdx <= 0);
    if (nextBtn) nextBtn.disabled = (this.activePageIdx >= total - 1);
  }

  imagePage(img) {
    return Number.isInteger(img.page) && img.page >= 0 && img.page < 10000 ? img.page : 0;
  }

  addImage(imgElement, base64Data, xMm, yMm, page = this.activePageIdx) {
    const w = 50.0;
    const aspect = imgElement.naturalHeight / Math.max(1, imgElement.naturalWidth);
    const h = w * aspect;
    
    let x = (xMm !== undefined) ? xMm : (this.pageWidth / 2.0 - w / 2.0);
    let y = (yMm !== undefined) ? yMm : (this.marginTop + 15.0);
    x = Math.max(0, Math.min(this.pageWidth - w, x));
    y = Math.max(0, Math.min(this.pageHeight - h, y));
    
    const imgObj = {
      id: "img_" + crypto.randomUUID(),
      page,
      element: imgElement,
      base64: base64Data,
      x: x,
      y: y,
      width: w,
      height: h,
      wrap: true,
      wrap_margin: 4.0,
      mode: 'contour', // Default to clean contour
      hatch_spacing: 1.2,
      hatch_angle: 45.0,
      contrast: 1.4,
      brightness: 1.0,
      invert: false,
      threshold: 100,
      min_detail: 1.2,
      smoothing: 0.35,
      opacity: 25
    };
    
    if (window.PictureSpaces?.defaultEnabled()) imgObj.cutout=true;
    this.images.push(imgObj);
    this.selectedImageId = imgObj.id;
    this.updateImageControlsUI(imgObj);
    this.render();
    this.triggerRecompile();
  }

  addImageFromFile(file, xMm, yMm) {
    if (!file) return;
    const page = this.activePageIdx;
    const reader = new FileReader();
    reader.onload = (e) => {
      const b64 = e.target.result;
      const img = new Image();
      img.onload = () => {
        this.addImage(img, b64, xMm, yMm, page);
      };
      img.src = b64;
    };
    reader.readAsDataURL(file);
  }

  deleteSelectedImage() {
    if (!this.selectedImageId) return;
    if (this.history) this.history.push("Удаление картинки");
    this.images = this.images.filter(img => img.id !== this.selectedImageId);
    this.selectedImageId = null;
    const panel = document.getElementById('image-controls-panel');
    if (panel) panel.classList.add('hidden');
    this.render();
    this.triggerRecompile();
  }

  deleteAllImages(promptConfirm = true) {
    if (this.images.length === 0) return;
    if (promptConfirm && !confirm("Удалить все добавленные картинки с листа?")) {
      return;
    }
    if (this.history) this.history.push("Удаление всех картинок");
    this.images = [];
    this.selectedImageId = null;
    const panel = document.getElementById('image-controls-panel');
    if (panel) panel.classList.add('hidden');
    this.render();
    this.triggerRecompile();
  }

  clearAll(promptConfirm = true) {
    if (promptConfirm && !confirm("Очистить все листы конспекта, текст, картинки, таблицы и формулы?")) {
      return;
    }
    if (this.history) this.history.push("Полная очистка проекта");
    this.text = "";
    if (this.textInput) this.textInput.value = "";
    if (this.directInput) this.directInput.value = "";
    this.images = [];
    this.formulas = [];
    this.graphs = [];
    this.sketches = [];
    this.tables = [];
    this.codeBlocks = [];
    this.selectedImageId = null;
    this.selectedFormulaId = null;
    this.selectedGraphId = null;
    this.selectedSketchId = null;
    this.selectedTableId = null;
    this.selectedCodeBlockId = null;
    this.activePageIdx = 0;
    this.totalPages = 1;
    this.hideCaret();
    const panel = document.getElementById('image-controls-panel');
    if (panel) panel.classList.add('hidden');
    this.updateTextStats();
    this.renderSheetCarousel();
    this.render();
    this.triggerRecompile();
  }

  getSelectedImage() {
    return this.images.find(img => img.id === this.selectedImageId && this.imagePage(img) === this.activePageIdx);
  }

  updateImageControlsUI(img) {
    const panel = document.getElementById('image-controls-panel');
    if (!panel) return;
    if (!img) {
      panel.classList.add('hidden');
      return;
    }
    panel.classList.remove('hidden');
    
    const renderMode = document.getElementById('img-render-mode');
    const wrapToggle = document.getElementById('img-wrap-toggle');
    const wrapMargin = document.getElementById('img-wrap-margin');
    const hatchSpacing = document.getElementById('img-hatch-spacing');
    const contrast = document.getElementById('img-contrast');
    const contrastVal = document.getElementById('img-contrast-val');
    const brightness = document.getElementById('img-brightness');
    const brightnessVal = document.getElementById('img-brightness-val');
    const angle = document.getElementById('img-hatch-angle');
    const angleVal = document.getElementById('img-angle-val');
    const threshold = document.getElementById('img-threshold');
    const thresholdVal = document.getElementById('img-threshold-val');
    const minDetail = document.getElementById('img-min-detail');
    const minDetailVal = document.getElementById('img-min-detail-val');
    const smoothing = document.getElementById('img-smoothing');
    const smoothingVal = document.getElementById('img-smoothing-val');
    const invertToggle = document.getElementById('img-invert-toggle');
    const opacity = document.getElementById('img-opacity');
    const opacityVal = document.getElementById('img-opacity-val');
    
    const mode = img.mode || 'contour';
    if (renderMode) renderMode.value = mode;
    if (wrapToggle) wrapToggle.checked = (img.wrap !== false);
    if (wrapMargin) wrapMargin.value = img.wrap_margin !== undefined ? img.wrap_margin : 4;
    if (hatchSpacing) hatchSpacing.value = img.hatch_spacing !== undefined ? img.hatch_spacing : 1.2;
    if (contrast) { contrast.value = img.contrast || 1.4; if (contrastVal) contrastVal.textContent = img.contrast || 1.4; }
    if (brightness) { brightness.value = img.brightness || 1.0; if (brightnessVal) brightnessVal.textContent = img.brightness || 1.0; }
    if (angle) { angle.value = img.hatch_angle ?? 45; if (angleVal) angleVal.textContent = `${img.hatch_angle ?? 45}°`; }
    if (threshold) { threshold.value = img.threshold !== undefined ? img.threshold : 100; if (thresholdVal) thresholdVal.textContent = img.threshold !== undefined ? img.threshold : 100; }
    if (minDetail) { minDetail.value = img.min_detail !== undefined ? img.min_detail : 1.2; if (minDetailVal) minDetailVal.textContent = `${img.min_detail !== undefined ? img.min_detail : 1.2}мм`; }
    if (smoothing) { smoothing.value = img.smoothing !== undefined ? img.smoothing : 0.35; if (smoothingVal) smoothingVal.textContent = img.smoothing !== undefined ? img.smoothing : 0.35; }
    if (invertToggle) invertToggle.checked = !!img.invert;
    if (opacity) { const op = img.opacity !== undefined ? img.opacity : 25; opacity.value = op; if (opacityVal) opacityVal.textContent = `${op}%`; }

    // Toggle mode-specific control groups
    const grpContour = document.getElementById('group-contour-controls');
    const grpHatch = document.getElementById('group-hatch-controls');
    const isContour = ['contour', 'sketch', 'adaptive_contour'].includes(mode);
    const lineArt = mode === 'line_art';
    if (grpContour) grpContour.classList.toggle('hidden', !isContour);
    if (grpHatch) grpHatch.classList.toggle('hidden', isContour || lineArt);
    document.getElementById('group-image-tones')?.classList.toggle('hidden', lineArt);
    document.getElementById('img-invert-row')?.classList.toggle('hidden', !isContour && !lineArt);
    document.getElementById('img-line-art-help')?.classList.toggle('hidden', !lineArt);
    this.updateImageSizeLabel(img);
  }

  updateImageSizeLabel(img = this.getSelectedImage()) {
    const size = document.getElementById('img-size-on-sheet');
    if (size && img) {
      const width = Number(img.width).toFixed(1).replace('.', ',');
      const height = Number(img.height).toFixed(1).replace('.', ',');
      const label = `На листе ${width} × ${height} мм`;
      if (size.textContent !== label) size.textContent = label;
    }
  }

  syncTextSelection(input) {
    if (!input || document.activeElement !== input || this.isSelectingText) return;
    const start=input.selectionStart, end=input.selectionEnd, direction=input.selectionDirection;
    this.selectionStart=start===end?null:start;
    this.selectionEnd=start===end?null:end;
    this.caretIndex=direction==='backward'?start:end;
    const other=input===this.directInput?this.textInput:this.directInput;
    if(other && other.value===input.value)other.setSelectionRange(start,end,direction);
    this.updateCaretPosition();
    if(start!==end)this.sheetCursor?.classList.add('hidden');
    this.render();
  }

  previewDeletion(before, after, edit) {
    if (after.length>=before.length || !this.documentLines?.length) return;
    let start=0;while(start<after.length && before[start]===after[start])start++;
    const count=before.length-after.length;
    if(edit?.text===before && edit.inputType?.startsWith('delete')) {
      const hint=edit.start!==edit.end?edit.start:edit.inputType.toLowerCase().includes('backward')?edit.start-count:edit.start;
      if(hint>=0 && before.slice(0,hint)+before.slice(hint+count)===after)start=hint;
    }
    if(before.slice(start+count)!==after.slice(start))return;
    if(!this._deletePreview) {
      if(this._displayText!==before)return;
      this._deletePreview={text:before,lines:this.documentLines,strokes:this.renderedStrokes,
        offset:this._textStrokeOffset||0,live:Array.from({length:before.length},(_,i)=>i)};
    }
    const preview=this._deletePreview;
    if(preview.live.map(i=>preview.text[i]).join('')!==before)return;
    preview.live.splice(start,count);
    preview.shownText=after;
    const live=new Set(preview.live), map=[0];
    for(let i=0;i<preview.text.length;i++)map.push(map[i]+(live.has(i)?1:0));
    const strokes=preview.strokes.slice();
    for(const line of preview.lines)for(const run of line.glyph_ranges||[]) {
      const removed=!Array.from({length:run.source_end-run.source_start},(_,i)=>run.source_start+i).some(i=>live.has(i));
      const from=removed?run.stroke_start:(!live.has(run.source_start-1)?run.stroke_start:run.ink_start);
      const to=removed?run.stroke_end:run.ink_start;
      for(let i=from;i<to;i++)strokes[preview.offset+i]=[];
    }
    this.renderedStrokes=strokes;
    this.documentLines=preview.lines.map(line=>{
      const positions=new Map();
      for(const pos of line.caret_positions||[]) {
        const index=map[Math.min(preview.text.length,pos.index)];
        if(!positions.has(index))positions.set(index,{...pos,index});
      }
      return {...line,char_start:map[line.char_start],char_end:map[line.char_end],glyph_ranges:(line.glyph_ranges||[]).map(run=>({...run,source_start:map[run.source_start],source_end:map[run.source_end]})),caret_positions:[...positions.values()]};
    });
    this.render();
  }

  invalidatePagePreviews() {
    this._pagePreviewRevision++;
    this._pagePreviews.clear();
    this._previewImageSources = null;
    this._pagePreviewKey = null;
  }

  pagePreviewKey(payload) {
    // Compare immutable image strings by value without copying megabytes
    // of unrelated pixels into every key. Equal-sized edits still invalidate.
    const images = payload.images || [];
    const sources = this._previewImageSources || [];
    if (images.length !== sources.length || images.some((img, i) => img.base64 !== sources[i])) {
      this._previewImageSources = images.map(img => img.base64);
      this._imageRevision = (this._imageRevision || 0) + 1;
    }
    const key = JSON.stringify({...payload, active_page_idx: 0, imageRevision: this._imageRevision,
      images: images.map(img => ({...img, base64: undefined}))});
    return key.length <= 2_500_000 ? key : null;
  }

  rememberPagePreview(data, key) {
    if (key === null) return;
    const strokes = data.editor_strokes || [];
    const points = strokes.reduce((size, stroke) => size + stroke.length, 0);
    if (points > 150_000 || (data.lines || []).length > 160) return;
    if (this._pagePreviewKey !== key) {
      this._pagePreviewKey = key;
      this._pagePreviews.clear();
    }
    const index = data.current_page - 1;
    this._pagePreviews.delete(index);
    this._pagePreviews.set(index, {
      points,
      problem_preview: data.problem_preview,
      stats: {reference_anchor: data.stats?.reference_anchor},
      editor_strokes: strokes,
      text_stroke_offset: data.text_stroke_offset,
      image_stroke_range: data.image_stroke_range,
      object_previews: data.object_previews,
      table_positions: data.table_positions,
      table_stroke_offset: data.table_stroke_offset,
      lines: data.lines,
      inkPath: this._inkSource === strokes ? this._inkPath : null,
    });
    let total = 0;
    for (const page of this._pagePreviews.values()) total += page.points;
    while (this._pagePreviews.size > 10 || total > 500_000) {
      const oldest = this._pagePreviews.keys().next().value;
      total -= this._pagePreviews.get(oldest).points;
      this._pagePreviews.delete(oldest);
    }
  }

  paintPagePreview(data, payload) {
    this.problemPreview = data.problem_preview || null;
    this._tablePageIndex = Array.isArray(data.table_positions) ? this.activePageIdx : null;
    this._tablePositions = new Map((data.table_positions || []).map(position => [position.id, position]));
    this._tableStrokeOffset = data.table_stroke_offset;
    this._tableGhost = null;
    if (this.selectedTableId && !this.tableSection(this.getSelectedTable())) this.selectedTableId = null;
    this.referenceAnchor = data.stats?.reference_anchor || null;
    this.renderedStrokes = data.editor_strokes || data.strokes || [];
    if (data.inkPath) {
      this._inkSource = this.renderedStrokes;
      this._inkPath = data.inkPath;
    }
    this._displayText = payload.text.content;
    this._typingDraftText = null;
    this._textStrokeOffset = data.text_stroke_offset || 0;
    this._imageStrokeRange = data.image_stroke_range || [0, 0];
    this._deletePreview = null;
    this._objectPreviews = {};
    for (const [id, preview] of Object.entries(data.object_previews || {})) {
      const path = new Path2D();
      for (const stroke of preview.strokes) {
        if (!stroke.length) continue;
        path.moveTo(...stroke[0]);
        for (const point of stroke.slice(1)) path.lineTo(...point);
      }
      this._objectPreviews[id] = {...preview, path};
    }
    this.documentLines = data.lines || [];
    this.render();
    if (this.caretIndex !== null && !this.sheetCursor?.classList.contains('hidden')) {
      this.updateCaretPosition();
    }
    if (!window.PERO_TEXT_DRAFT) {
      this._sharedPagePreview = {
        revision: this._pagePreviewRevision,
        page: this.activePageIdx,
        text: payload.text.content,
        data: {
          current_page: this.activePageIdx + 1,
          total_pages: this.totalPages,
          editor_strokes: this.renderedStrokes,
          problem_preview: this.problemPreview,
          stats: {reference_anchor: this.referenceAnchor},
          text_stroke_offset: this._textStrokeOffset,
          image_stroke_range: this._imageStrokeRange,
          object_previews: data.object_previews,
          table_positions: data.table_positions,
          table_stroke_offset: data.table_stroke_offset,
          lines: this.documentLines,
        },
      };
      window.splitWriter?.queuePreview();
    }
  }

  triggerRecompile() {
    this.invalidatePagePreviews();
    this._compileDirty = true;
    // Throttle from the FIRST keystroke: continued typing must not postpone paint.
    if (this._compilePromise) {
      this._compileQueued = true;
      return;
    }
    if (this._compileTimeout) return;
    this._compileTimeout = setTimeout(() => {
      this._compileTimeout = null;
      this.compileDocument();
    }, 35);
  }

  compileDocument(snapshot = null) {
    clearTimeout(this._compileTimeout);
    this._compileTimeout = null;
    this._compileQueued = true;
    this._compileDirty = true;
    if (this._compilePromise) return this._compilePromise;
    // One request at a time. Intermediate edits are coalesced into the latest
    // snapshot, while finished snapshots can still paint during continuous input.
    this._compilePromise = (async () => {
      let success = false;
      while (this._compileQueued) {
        this._compileQueued = false;
        success = await this._compileOnce(snapshot);
        snapshot = null;
      }
      this._compileDirty = !success;
      return success;
    })().finally(() => { this._compilePromise = null; });
    return this._compilePromise;
  }

  flushCompilation() {
    if (this._compilePromise) return this._compilePromise;
    if (this._compileDirty || this._compileTimeout) return this.compileDocument();
    return Promise.resolve(true);
  }

  buildCompilePayload() {
    window.InkIdentity?.capture(this);
    const isDouble = (this.pagePreset === 'NOTEBOOK_DOUBLE');
    
    return {
      page: {
        preset: this.pagePreset,
        rotation: this.printRotation,
        grid_zero: window.motionStudio?.gridZero(this) || null,
        width: this.pageWidth,
        height: this.pageHeight,
        margin_left: this.marginLeft,
        margin_top: this.marginTop,
        margin_right: this.marginRight,
        margin_bottom: this.marginBottom,
        is_double_page: isDouble
      },
      text: {
        content: this.text,
        font_id: this.fontId,
        size: this.fontSize,
        line_spacing: this.lineSpacing,
        humanize: this.humanize
      },
      active_page_idx: this.activePageIdx,
      images: this.images.map(img => ({
        page: this.imagePage(img),
        cutout: img.cutout === true,
        photo_caption: img.photo_caption,
        x: img.x,
        y: img.y,
        width: img.width,
        height: img.height,
        wrap: img.wrap,
        wrap_margin: img.wrap_margin,
        base64: img.cutout ? undefined : (img.ocrLayer?.base64 || img.base64),
        label_strokes: img.cutout ? undefined : img.ocrLayer?.strokes,
        mode: img.mode,
        hatch_spacing: img.hatch_spacing,
        hatch_angle: img.hatch_angle,
        contrast: img.contrast,
        brightness: img.brightness,
        invert: img.invert,
        threshold: img.threshold,
        min_detail: img.min_detail,
        smoothing: img.smoothing
      })),
      formulas: this.formulas.map(f => ({
        page: this.imagePage(f),
        id: f.id,
        latex: f.latex,
        x: f.x,
        y: f.y,
        height: f.height,
        width: f.width,
        stroke_width: f.stroke_width || 0.35,
        wrap: (f.wrap !== false),
        wrap_margin: f.wrap_margin ?? 1.0
      })),
      graphs: this.graphs.map(g => ({
        page: this.imagePage(g),
        id: g.id,
        expr: g.expr,
        x: g.x,
        y: g.y,
        width: g.width,
        height: g.height,
        x_min: g.x_min,
        x_max: g.x_max,
        y_min: g.y_min,
        y_max: g.y_max,
        show_axes: g.show_axes,
        show_grid: g.show_grid,
        show_ticks: g.show_ticks,
        show_arrows: g.show_arrows,
        show_labels: g.show_labels,
        wrap: (g.wrap !== false),
        wrap_margin: g.wrap_margin ?? 1.0
      })),
      sketches: this.sketches.map(sk => ({
        page: this.imagePage(sk),
        vector: sk.vector,
        id: sk.id,
        strokes: sk.strokes,
        x: sk.x,
        y: sk.y,
        width: sk.width,
        height: sk.height,
        ocr_label:sk.ocr_label,source_text:sk.source_text,
        orig_width: sk.orig_width,
        orig_height: sk.orig_height,
        min_x: sk.min_x,
        min_y: sk.min_y,
        color: sk.color,
        line_width: sk.line_width,
        wrap: (sk.wrap !== false),
        wrap_margin: sk.wrap_margin || 3.0
      })),
      tables: this.tables.map(t => ({
        ...t,
        page: t.page ?? 0,
        header_row: (t.header_row !== false),
        wrap: (t.wrap !== false),
        wrap_margin: t.wrap_margin ?? 3.0
      })),
      code_blocks: this.codeBlocks.map(cb => ({
        page: this.imagePage(cb),
        id: cb.id,
        x: cb.x,
        y: cb.y,
        code_text: cb.code_text,
        lang: cb.lang || 'python',
        show_border: (cb.show_border !== false),
        show_line_numbers: (cb.show_line_numbers !== false),
        font_size_mm: cb.font_size_mm || 5.5,
        line_spacing_mm: cb.line_spacing_mm || 7.5,
        plotter_delay_ms: cb.plotter_delay_ms || 0,
        wrap: (cb.wrap !== false),
        wrap_margin: cb.wrap_margin || 3.0
      })),
      machine: {
        feed_rate: parseFloat(document.getElementById('cfg-feed')?.value || 8000),
        travel_speed: parseFloat(document.getElementById('cfg-travel')?.value || 10000),
        pen_up_z: parseFloat(document.getElementById('header-val-z-up')?.textContent || 0),
        pen_down_z: parseFloat(document.getElementById('header-val-z-down')?.textContent || 5),
        motion: window.motionStudio?.profile() || null,
        order_mode: document.getElementById('select-print-order')?.value || 'natural',
        optimize_path: (document.getElementById('select-print-order')?.value === 'tsp')
      },
      realism: { ...this.realism },
      problem_layout: this.problemLayout || null
    };

  }

  async _compileOnce(snapshot) {
    if (window.PERO_EMBEDDED_WRITER) {
      return window.parent.splitWriter.compileEmbedded(window);
    }
    const payload = snapshot?.payload || this.buildCompilePayload();
    if(payload.page.placement_invalid) {
      let note=document.getElementById('document-origin-error');
      if(!note){
        note=document.createElement('div');note.id='document-origin-error';note.setAttribute('role','alert');
        const label=document.createElement('span'),action=document.createElement('button');
        action.type='button';action.className='btn btn-sm btn-secondary';
        action.onclick=()=>window.motionStudio.open(1);
        note.append(label,action);
        document.getElementById('canvas-viewport').before(note);
      }
      note.firstElementChild.textContent=window.arcticOrigin.issue();
      note.lastElementChild.textContent=document.documentElement.lang==='en'?'Review origin':'Уточнить начало';
      return false;
    }
    document.getElementById('document-origin-error')?.remove();
    const revision = this._pagePreviewRevision;
    const key = snapshot?.payload ? snapshot.key : this.pagePreviewKey(payload);
    let neighbor = payload.active_page_idx + this._pageDirection;
    if (neighbor < 0) neighbor = 1;
    const preview_neighbor = key !== null &&
      (key !== this._pagePreviewKey || !this._pagePreviews.has(neighbor))
      ? neighbor : undefined;
    try {
      // All frames matter for text flow, but only the selected sheet needs
      // image pixels. If a document shrank, the server may clamp the page
      // down to the last remaining image, so include its pixels in that case.
      const lastImage = payload.images.reduce((max, img) => Math.max(max, img.page), -1);
      const sameBook = key !== null && key === this._pagePreviewKey && payload.active_page_idx < this.totalPages;
      const imagePage = sameBook ? payload.active_page_idx : Math.min(payload.active_page_idx, lastImage);
      const images = payload.images.map(img => img.page === imagePage ? img :
        {...img, base64: undefined, label_strokes: undefined});
      const res = await fetch('/api/compile-document', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({...payload, images, editor_response: true, editor_wire: 'sheet-v1', preview_neighbor})
      });
      const data = await readArcticSheet(res);
      if (!res.ok || !data.success) throw new Error(data.error || `HTTP ${res.status}`);
      // A response from another page/font must never replace the current view.
      if (revision !== this._pagePreviewRevision || payload.text.content !== this.text || payload.active_page_idx !== this.activePageIdx || payload.text.font_id !== this.fontId ||
          payload.page.preset !== this.pagePreset || payload.text.size !== this.fontSize) {
        this._compileQueued = true;
        return false;
      }
      if (data.success) {
        const errorBanner=document.getElementById("document-compile-error");if(errorBanner)errorBanner.hidden=true;
        if(this.realism.compact_lines && Number.isFinite(data.effective_line_spacing))this.lineSpacing=data.effective_line_spacing;
        this.totalPages = data.total_pages || 1;
        this.activePageIdx = Math.max(0, Math.min(this.totalPages - 1, (data.current_page || 1) - 1));
        const counter = document.getElementById('page-counter-label');
        if (counter) counter.textContent = `Стр. ${this.activePageIdx + 1} из ${this.totalPages}`;
        this.renderSheetCarousel();
        this.updateTextStats();
        for (const [id, preview] of Object.entries(data.object_previews || {})) {
          const formula = this.formulas.find(f => f.id === id);
          const requestFormula = payload.formulas.find(f => f.id === id);
          if (formula && requestFormula && formula.height === requestFormula.height && !this.isFormulaResizing) {
            formula.width = preview.width;
          }
        }
        this.paintPagePreview(data, payload);
        if (revision === this._pagePreviewRevision) {
          const previewKey = data.spacing_converged && payload.text.line_spacing !== this.lineSpacing
            ? this.pagePreviewKey({...payload, text: {...payload.text, line_spacing: this.lineSpacing}}) : key;
          this.rememberPagePreview(data, previewKey);
          if (data.neighbor_preview) this.rememberPagePreview(data.neighbor_preview, previewKey);
        }

        if (window.visualizer) {
          if(data.stats&&window.arcticPaper)data.stats.paper_view=window.arcticPaper.capture(this,data.stats);
          window.visualizer.setSimulationData(data.print_strokes || data.strokes, data.gcode_full, data.stats,
            `${this.documentId ?? ''}:${this.activePageIdx}`);
        }
        if (window.app && typeof window.app.updatePrintPageUI === 'function') {
          window.app.updatePrintPageUI();
        }
        return true;
      }
    } catch (e) {
      console.error("Compile document error:", e);
      let banner=document.getElementById('document-compile-error');
      if(!banner){banner=document.createElement('div');banner.id='document-compile-error';banner.setAttribute('role','alert');banner.style='padding:7px 12px;color:#9f1239;background:#fff1f2;font-size:12px;flex-shrink:0';document.getElementById('canvas-viewport').before(banner);}
      banner.hidden=false;banner.textContent='Не удалось обновить лист: '+e.message;
      return false;
    }
  }

  exportProjectState() {
    window.InkIdentity?.capture(this);
    return {
      documentId:this.documentId||(this.documentId=crypto.randomUUID()),
      version: "5.3",
      timestamp: Date.now(),
      pagePreset: this.pagePreset,
      printRotation: this.printRotation,
      pageWidth: this.pageWidth,
      pageHeight: this.pageHeight,
      showRedMargins: this.showRedMargins,
      marginLeft: this.marginLeft,
      marginTop: this.marginTop,
      marginRight: this.marginRight,
      marginBottom: this.marginBottom,
      gridType: this.gridType,
      gridSettings: {...this.gridSettings},
      showRuler: this.showRuler,
      text: this.text,
      fontId: this.fontId,
      fontSize: this.fontSize,
      lineSpacing: this.lineSpacing,
      humanize: { ...this.humanize },
      realism: { ...this.realism },
      problemLayout: this.problemLayout ? JSON.parse(JSON.stringify(this.problemLayout)) : null,
      images: this.images.map(img => ({
        page: this.imagePage(img),
        cutout: img.cutout === true,
        photo_caption: img.photo_caption,
        word: img.word||undefined,
        cutout_previous_wrap: img.cutout_previous_wrap,
        id: img.id,
        base64: img.base64,
        original_base64:img.original_base64,original_geometry:img.original_geometry,
        original_ocr_layer: img.original_ocr_layer,
        ocrLayer: img.ocrLayer,
        x: img.x,
        y: img.y,
        width: img.width,
        height: img.height,
        wrap: img.wrap,
        wrap_margin: img.wrap_margin,
        mode: img.mode,
        hatch_spacing: img.hatch_spacing,
        hatch_angle: img.hatch_angle,
        contrast: img.contrast,
        brightness: img.brightness,
        invert: img.invert,
        threshold: img.threshold,
        min_detail: img.min_detail,
        smoothing: img.smoothing,
        opacity: img.opacity
      })),
      formulas: this.formulas.map(f => ({
        page: this.imagePage(f),
        id: f.id,
        latex: f.latex,
        x: f.x,
        y: f.y,
        height: f.height,
        width: f.width,
        stroke_width: f.stroke_width || 0.35,
        wrap: f.wrap,
        wrap_margin: f.wrap_margin
      })),
      graphs: this.graphs.map(g => ({
        page: this.imagePage(g),
        id: g.id,
        expr: g.expr,
        x: g.x,
        y: g.y,
        width: g.width,
        height: g.height,
        x_min: g.x_min,
        x_max: g.x_max,
        y_min: g.y_min,
        y_max: g.y_max,
        show_axes: g.show_axes,
        show_grid: g.show_grid,
        show_ticks: g.show_ticks,
        show_arrows: g.show_arrows,
        show_labels: g.show_labels,
        wrap: g.wrap,
        wrap_margin: g.wrap_margin
      })),
      sketches: this.sketches.map(sk => ({
        page: this.imagePage(sk),
        vector: sk.vector,
        id: sk.id,
        strokes: sk.strokes,
        x: sk.x,
        y: sk.y,
        width: sk.width,
        height: sk.height,
        ocr_label:sk.ocr_label,source_text:sk.source_text,
        orig_width: sk.orig_width,
        orig_height: sk.orig_height,
        min_x: sk.min_x,
        min_y: sk.min_y,
        color: sk.color,
        line_width: sk.line_width,
        wrap: sk.wrap,
        wrap_margin: sk.wrap_margin
      })),
      tables: this.tables.map(t => ({...t, page: t.page ?? 0})),
      ...(this.history?._isApplying ? window.TableStudio?.sheet?.focus(this) : {}),
      code_blocks: this.codeBlocks.map(cb => ({
        page: this.imagePage(cb),
        id: cb.id,
        x: cb.x,
        y: cb.y,
        code_text: cb.code_text,
        lang: cb.lang,
        show_border: cb.show_border,
        show_line_numbers: cb.show_line_numbers,
        font_size_mm: cb.font_size_mm,
        line_spacing_mm: cb.line_spacing_mm,
        wrap: cb.wrap,
        wrap_margin: cb.wrap_margin
      }))
    };
  }

  importProjectState(state, pushHistory = true) {
    if (state?.glyphs || state?.font?.glyphs) {
      throw new Error('Это файл почерка. Откройте его в конструкторе кнопкой «Открыть JSON».');
    }
    if (!state || typeof state !== 'object' || typeof state.text !== 'string' ||
        ['images', 'formulas', 'graphs', 'sketches', 'tables', 'code_blocks'].some(key =>
          state[key] != null && (!Array.isArray(state[key]) ||
            state[key].some(item => !item || typeof item !== 'object' || Array.isArray(item))))) {
      throw new Error('В файле нет корректного проекта «Перо». Текущий лист сохранён.');
    }
    const validSize = (n, limit) => n == null || (Number.isFinite(n) && n > 0 && n <= limit);
    if (!validSize(state.pageWidth, 2000) || !validSize(state.pageHeight, 2000) ||
        !validSize(state.fontSize, 500) || !validSize(state.lineSpacing, 2000)) {
      throw new Error('В проекте некорректный размер листа или текста. Текущий лист сохранён.');
    }
    for (const img of state.images || []) {
      const sources = [img.base64, img.original_base64, img.ocrLayer?.base64, img.original_ocr_layer?.base64];
      if (sources.some(src => src != null && src !== '' &&
          (typeof src !== 'string' || !/^data:image\/[a-z0-9.+-]+;base64,/i.test(src)))) {
        throw new Error('В проекте есть ссылка вместо встроенного изображения. Текущий лист сохранён.');
      }
      if (!validSize(img.width, 1000) || !validSize(img.height, 1000) ||
          [img.x, img.y].some(n => n != null && !Number.isFinite(n))) {
        throw new Error('В проекте некорректный размер или положение изображения. Текущий лист сохранён.');
      }
    }
    this.documentId=state.documentId||this.documentId||crypto.randomUUID();
    if (pushHistory && this.history) {
      this.history.push("Восстановление состояния");
    }

    this.problemLayout=state.problemLayout?JSON.parse(JSON.stringify(state.problemLayout)):null;
    this.printRotation = [0,90,180,270].includes(state.printRotation) ? state.printRotation : 0;
    const rotationSelect = document.getElementById('print-rotation');
    if (rotationSelect) rotationSelect.value = this.printRotation;
    if (state.pagePreset) this.pagePreset = state.pagePreset;
    if (state.pageWidth) this.pageWidth = state.pageWidth;
    if (state.pageHeight) this.pageHeight = state.pageHeight;
    this.showRedMargins = state.showRedMargins !== false;
    if (state.marginLeft !== undefined) this.marginLeft = state.marginLeft;
    if (state.marginTop !== undefined) this.marginTop = state.marginTop;
    if (state.marginRight !== undefined) this.marginRight = state.marginRight;
    if (state.marginBottom !== undefined) this.marginBottom = state.marginBottom;
    if (state.gridType) this.gridType = state.gridType;
    const gs=state.gridSettings||{};
    const bound=(v,f,min,max)=>Number.isFinite(Number(v))?Math.max(min,Math.min(max,Number(v))):f;
    this.gridSettings={rowStride:gs.rowStride===2?2:1,lineStride:gs.lineStride===2?2:1,cellMm:bound(gs.cellMm,5,1,50),ruleMm:bound(gs.ruleMm,8,1,50),lineMode:gs.lineMode==='count'?'count':'step',lineCount:Math.round(bound(gs.lineCount,30,2,400)),writeOnLines:gs.writeOnLines===true,manualSpacing:bound(gs.manualSpacing,10,.5,80),manualCompact:gs.manualCompact===true,zeroOnBaseline:gs.zeroOnBaseline===true,zeroAtFirstLineX:gs.zeroAtFirstLineX===true};
    Object.assign(this.gridSettings, {copybook:gs.copybook===true,copybookHeight:bound(gs.copybookHeight,4,.1,49.9),copybookSlant:gs.copybookSlant===true});
    this.gridSettings.zeroAtFirstStroke=gs.zeroAtFirstStroke===true;
    this.gridSettings.keepPageOrigin=gs.keepPageOrigin===true;
    this.gridSettings.firstRule=Number.isInteger(gs.firstRule)?Math.max(0,Math.min(gs.firstRule,2000)):0;
    if(gs.gridOrigin!=null){
      const {column,row,pitch,width,height}=gs.gridOrigin;
      Object.assign(this.gridSettings,{gridOrigin:{column,row,pitch,width,height},
        zeroAtFirstStroke:false,zeroOnBaseline:false,zeroAtFirstLineX:false,keepPageOrigin:false});
    }
    if (state.showRuler !== undefined) this.showRuler = state.showRuler;

    if (state.text !== undefined) {
      this.text = state.text;
      this._paragraphStyleText = this.text;
      const ta = this.textInput || document.getElementById('document-text-input');
      if (ta) ta.value = state.text;
      if (this.directInput) this.directInput.value = state.text;
      this.caretIndex = Math.min(this.caretIndex ?? state.text.length, state.text.length);
    }

    if (state.fontId) {
      this.fontId = state.fontId;
      const selFont = document.getElementById('font-select');
      if (selFont) selFont.value = state.fontId;
    }
    if (state.fontSize) {
      this.fontSize = state.fontSize;
      const sSize = document.getElementById('font-size');
      if (sSize) sSize.value = state.fontSize;
      const lSize = document.getElementById('font-size-val');
      if (lSize) lSize.textContent = `${state.fontSize} мм`;
    }
    if (state.lineSpacing) {
      this.lineSpacing = state.lineSpacing;
      const sSpacing = document.getElementById('line-spacing');
      if (sSpacing) sSpacing.value = state.lineSpacing;
      const lSpacing = document.getElementById('line-spacing-val');
      if (lSpacing) lSpacing.textContent = `${state.lineSpacing} мм`;
    }

    if (state.humanize) this.humanize = { ...this.humanize, ...state.humanize };
    if (state.realism) this.realism = { ...this.realism, ...state.realism };
    this.realism.line_curve_up_mm = state.realism?.line_curve_up_mm ?? 0;
    this.realism.line_curve_down_mm = state.realism?.line_curve_down_mm ?? 0;
    this.realism.paragraph_styles=JSON.parse(JSON.stringify(state.realism?.paragraph_styles||[]));
    this.realism.ink_studio=JSON.parse(JSON.stringify(state.realism?.ink_studio||{}));
    if(!Object.hasOwn(state.realism||{},'variant_cycle'))delete this.realism.variant_cycle;
    if(!Object.hasOwn(state.realism||{},'layout_seed'))delete this.realism.layout_seed;
    if(state.text!==undefined)window.InkIdentity?.restore(this,state.realism?.ink_ids);

    // Update UI controls for page preset & grid
    const selPreset = document.getElementById('page-preset');
    if (selPreset) selPreset.value = this.pagePreset;
    const pW = document.getElementById('page-w');
    if (pW) pW.value = this.pageWidth;
    const pH = document.getElementById('page-h');
    if (pH) pH.value = this.pageHeight;
    document.querySelectorAll('.btn-preset-toggle').forEach(btn => {
      btn.classList.toggle('active', btn.getAttribute('data-preset') === this.pagePreset);
    });
    document.querySelectorAll('.btn-grid-toggle').forEach(btn => {
      btn.classList.toggle('active', btn.getAttribute('data-grid') === this.gridType);
    });

    // Reconstruct formulas
    this.formulas = Array.isArray(state.formulas) ? state.formulas.map(f => ({ ...f, stroke_width: f.stroke_width || 0.35 })) : [];
    this.selectedFormulaId = null;

    // Reconstruct graphs
    this.graphs = Array.isArray(state.graphs) ? state.graphs.map(g => ({ ...g })) : [];
    this.selectedGraphId = null;

    // Reconstruct sketches
    this.sketches = Array.isArray(state.sketches) ? state.sketches.map(s => ({ ...s })) : [];
    this.selectedSketchId = null;

    // Reconstruct tables
    this.tables = Array.isArray(state.tables) ? state.tables.map(t => ({ ...t })) : [];
    this._tablePageIndex = null;
    this.selectedTableId = null;
    window.TableStudio?.sheet?.restore(this,state._tableFocus);

    // Reconstruct code blocks
    this.codeBlocks = Array.isArray(state.code_blocks) ? state.code_blocks.map(cb => ({ ...cb })) : [];
    this.selectedCodeBlockId = null;

    // Reconstruct images
    this.images = [];
    this.selectedImageId = null;
    if (Array.isArray(state.images)) {
      for (const imgData of state.images) {
        if (!imgData.base64) continue;
        const imgEl = new Image();
        const item = { ...imgData, page: this.imagePage(imgData), element: imgEl };
        imgEl.src = imgData.ocrLayer?.base64 || imgData.base64;
        this.images.push(item);
      }
    }

    this.resizeCanvas();
    this.updateTextStats();
    this.triggerRecompile();
  }

  async uploadDocument(file, options = {}) {
    if (!file) return;
    if (options.keepWordStyles === true && /\.docx$/i.test(file.name)) {
      return window.arcticImport.formattedWord(file,options);
    }
    if (/\.(xlsx|ods|csv|tsv)$/i.test(file.name) && window.TableStudio) {
      return window.TableStudio.open(this, null, file);
    }
    const imagePage = this.activePageIdx;
    const formData = new FormData();
    formData.append('file', file);
    try {
      const res = await fetch('/api/upload-document', {
        method: 'POST',
        body: formData
      });
      const data = await res.json();
      if (data.success) {
        if (options.includeImages===false) data.images=[];
        if (data.text || data.images?.length || data.tables?.length) {
          this.history?.push(document.documentElement.lang==='en'?'Import document':'Импорт документа');
        }
        this.realism.paragraph_styles=[];this._paragraphStyleText=data.text||this.text;
        if (data.text) {
          this.text = data.text;
          const input = this.textInput || document.getElementById('document-text-input');
          if (input) {
            input.value = data.text;
          }
          if (this.directInput) {
            this.directInput.value = data.text;
          }
          this.caretIndex = 0;
          this.hideCaret();
          this.updateTextStats();
        }

        // Automatically load extracted images from PDF or DOCX onto the page
        let loadedImagesCount = 0;
        let failedImagesCount = 0;
        let imageNotice='';
        if (window.PictureSpaces && data.images?.some(img=>img.word)) {
          const counts=await window.PictureSpaces.importWord(this,data.images,data.text ? 0 : imagePage);
          imageNotice=counts.notice||'';
          loadedImagesCount=counts.loaded;
          failedImagesCount=counts.failed;
        } else if (Array.isArray(data.images) && data.images.length > 0) {
          let startY = this.marginTop + 10;
          let targetPage = imagePage;
          for (let i = 0; i < data.images.length; i++) {
            const imInfo = data.images[i];
            const mime = ({png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',webp:'image/webp',gif:'image/gif',bmp:'image/bmp'})[imInfo.ext] || 'image/png';
            const b64 = imInfo.base64 || (imInfo.data ? `data:${mime};base64,${imInfo.data}` : '');
            if (!b64) { failedImagesCount++; continue; }
            const img = new Image();
            await new Promise((resolve) => {
              img.onload = () => {
                const posX = this.pageWidth > 200 ? (this.pageWidth - 70) : (this.pageWidth / 2 - 25);
                const imageHeight = 50 * img.naturalHeight / img.naturalWidth;
                if (loadedImagesCount > 0 && startY + imageHeight > this.pageHeight - this.marginBottom) {
                  targetPage++;
                  startY = this.marginTop + 10;
                }
                this.addImage(img, b64, posX, startY, targetPage);
                startY += imageHeight + 5;
                loadedImagesCount++;
                resolve();
              };
              img.onerror = () => { failedImagesCount++; resolve(); };
              img.src = b64;
            });
          }
        }

        let tableSummary = '';
        if (data.tables?.length && window.TableStudio) {
          tableSummary = await window.TableStudio.importWord(this, data.tables, imagePage);
        }
        this.triggerRecompile();
        let msg = `Документ "${data.filename}" успешно импортирован!\nЗагружено символов: ${data.char_count}, слов: ${data.word_count}`;
        if (tableSummary) msg += '\n' + tableSummary;
        if (imageNotice) msg += '\n' + imageNotice;
        if (data.formula_count > 0) msg += `\nИмпортировано формул Word: ${data.formula_count}`;
        if (loadedImagesCount > 0) {
          msg += `\nНайдено и добавлено картинок из файла: ${loadedImagesCount}`;
          if (data.filename.toLowerCase().endsWith('.docx')) {
            msg += '\nДля текста внутри схемы выбери рисунок → «Подписи своим почерком».';
          }
        }
        if (failedImagesCount > 0) msg += `\nНе удалось прочитать картинок: ${failedImagesCount}. Их формат может не поддерживаться; сохраните их как PNG или JPEG.`;
        if (!options.silent) alert(msg);
        return true;
      } else {
        alert("Ошибка импорта документа: " + (data.error || "Неизвестная ошибка"));
      }
    } catch (e) {
      alert("Ошибка загрузки файла: " + e);
    }
  }

  strikethroughSelection() {
    const ta = this.textInput || document.getElementById('document-text-input');
    if (!ta) return;
    const start = ta.selectionStart;
    const end = ta.selectionEnd;
    const val = ta.value;

    if (start !== end) {
      const selected = val.substring(start, end);
      const replacement = selected.startsWith('~') && selected.endsWith('~') ? selected.slice(1, -1) : `~${selected}~`;
      ta.value = val.substring(0, start) + replacement + val.substring(end);
      ta.selectionStart = start;
      ta.selectionEnd = start + replacement.length;
    } else {
      const sample = " ~ошибочное~ ";
      ta.value = val.substring(0, start) + sample + val.substring(end);
      ta.selectionStart = ta.selectionEnd = start + sample.length;
    }
    this.text = ta.value;
    this.updateTextStats();
    this.triggerRecompile();
  }

  updateTextStats() {
    const chars = this.text ? this.text.length : 0;
    if (this._countedText !== this.text) {
      this._countedText = this.text;
      this._wordCount = this.text ? (this.text.match(/\S+/g) || []).length : 0;
    }
    const words = this._wordCount || 0;
    const elChars = document.getElementById('text-stats-chars');
    const elWords = document.getElementById('text-stats-words');
    const elPages = document.getElementById('text-stats-pages');
    if (elChars) elChars.textContent = `${chars} симв.`;
    if (elWords) elWords.textContent = `${words} слов`;
    if (elPages) elPages.textContent = `Стр. ${this.activePageIdx + 1} из ${this.totalPages}`;
  }

  render() {
    const ctx = this.ctx;
    const totalW = this.canvas.width;
    const totalH = this.canvas.height;
    const pxPerMm = this.scale * this.zoomFactor;
    const isDouble = (this.pagePreset === 'NOTEBOOK_DOUBLE');
    const ruler = this.showRuler ? this.rulerSize : 0;
    const ox = ruler;
    const oy = ruler;
    const pw = this.pageWidth * pxPerMm;
    const ph = this.pageHeight * pxPerMm;
    
    ctx.clearRect(0, 0, totalW, totalH);

    // 1. Paper Background
    ctx.fillStyle = '#fdfdfc'; // Natural warm notebook sheet
    ctx.fillRect(ox, oy, pw, ph);
    
    // 2. Notebook Grid (Squared 5mm or Lined 8mm)
    if (!this.regularTextMode && this.gridType === 'squared') {
      ctx.strokeStyle = 'rgba(59, 130, 246, 0.20)'; // Classic blue notebook cells
      ctx.lineWidth = 0.5;
      const step = (this.gridSettings?.cellMm || 5) * pxPerMm;
      ctx.beginPath();
      for (let x = ox; x <= ox + pw; x += step) {
        ctx.moveTo(x, oy); ctx.lineTo(x, oy + ph);
      }
      for (let y = oy; y <= oy + ph; y += step) {
        ctx.moveTo(ox, y); ctx.lineTo(ox + pw, y);
      }
      ctx.stroke();
    } else if (!this.regularTextMode && this.gridType === 'lined') {
      ctx.strokeStyle = 'rgba(59, 130, 246, 0.24)';
      ctx.lineWidth = 0.7;
      const gs=this.gridSettings||{}, usable=Math.max(1,this.pageHeight-this.marginTop-this.marginBottom);
      if (gs.copybook) {
        ctx.strokeStyle='#92bddf';
        ctx.lineWidth=Math.max(.8,.14*pxPerMm);
      }
      const step = (gs.lineMode==='count'?usable/(Math.max(2,gs.lineCount||30)-1):(gs.ruleMm||8)) * pxPerMm;
      ctx.beginPath();
      for (let y = oy + this.marginTop * pxPerMm; y <= oy + ph - this.marginBottom * pxPerMm + 0.00001; y += step) {
        ctx.moveTo(ox, y); ctx.lineTo(ox + pw, y);
      }
      ctx.stroke();
      if (gs.copybook) {
        ctx.save();
        ctx.translate(ox,oy);
        ctx.scale(pxPerMm,pxPerMm);
        ctx.lineWidth=Math.max(.56/pxPerMm,.1);
        window.ArcticCopybook?.paint(ctx,this.pageWidth,this.marginTop,this.pageHeight-this.marginBottom,step/pxPerMm,gs);
        ctx.restore();
      }
    }
    
    // 3. Double Notebook Spread Elements: Center Fold & Staples & Red Margins
    if (isDouble) {
      const centerX = ox + (this.pageWidth / 2.0) * pxPerMm;
      
      // Fold Shadow Gradient in middle
      const grad = ctx.createLinearGradient(centerX - 15, oy, centerX + 15, oy);
      grad.addColorStop(0, 'rgba(0,0,0,0)');
      grad.addColorStop(0.5, 'rgba(0,0,0,0.12)');
      grad.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = grad;
      ctx.fillRect(centerX - 15, oy, 30, ph);
      
      // Fold center crease line
      ctx.strokeStyle = '#cbd5e1';
      ctx.lineWidth = 1;
      ctx.setLineDash([6, 6]);
      ctx.beginPath();
      ctx.moveTo(centerX, oy); ctx.lineTo(centerX, oy + ph);
      ctx.stroke();
      ctx.setLineDash([]);
      
      // Metallic staples on fold
      ctx.fillStyle = '#64748b';
      const stapleH = 18 * (pxPerMm / 2.4);
      const stapleW = 4 * (pxPerMm / 2.4);
      [ph * 0.25, ph * 0.75].forEach(sy => {
        ctx.fillRect(centerX - stapleW/2, oy + sy - stapleH/2, stapleW, stapleH);
      });
      
      if(this.showRedMargins !== false) {
      // Red Margins (Красные поля тетради!)
      ctx.strokeStyle = '#ef4444';
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      // Left page margin (20mm from left)
      const leftMarginX = ox + this.marginLeft * pxPerMm;
      ctx.moveTo(leftMarginX, oy); ctx.lineTo(leftMarginX, oy + ph);
      // Right page margin (20mm from right)
      const rightMarginX = ox + pw - (this.marginRight * pxPerMm);
      ctx.moveTo(rightMarginX, oy); ctx.lineTo(rightMarginX, oy + ph);
      ctx.stroke();
      }
    } else if(this.showRedMargins !== false) {
      // Single page red margin (left)
      ctx.strokeStyle = '#ef4444';
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(ox + this.marginLeft * pxPerMm, oy);
      ctx.lineTo(ox + this.marginLeft * pxPerMm, oy + ph);
      ctx.stroke();
    }

    // 4. Draw Images
    for (const img of this.images) {
      if (this.imagePage(img) !== this.activePageIdx) continue;
      const ix = ox + img.x * pxPerMm;
      const iy = oy + img.y * pxPerMm;
      const iw = img.width * pxPerMm;
      const ih = img.height * pxPerMm;
      
      if (img.element) {
        ctx.save();
        const opacity = (img.opacity !== undefined ? img.opacity : 25) / 100.0;
        ctx.globalAlpha = this.regularTextMode ? 1 : img.cutout ? .08 : opacity;
        ctx.drawImage(img.element, ix, iy, iw, ih);
        ctx.restore();
      }
      
      if (img.id === this.selectedImageId) {
        ctx.save();
        if (img.wrap) {
          const wm = img.wrap_margin * pxPerMm;
          ctx.strokeStyle = 'rgba(6, 182, 212, 0.7)';
          ctx.setLineDash([3, 3]);
          ctx.lineWidth = 1.5;
          ctx.strokeRect(ix - wm, iy - wm, iw + wm * 2, ih + wm * 2);
        }
        ctx.strokeStyle = '#2563eb';
        ctx.lineWidth = 2;
        ctx.setLineDash([4, 2]);
        ctx.strokeRect(ix, iy, iw, ih);
        
        // Delete button icon hint in top-right corner (Red badge with ✕)
        ctx.fillStyle = '#ef4444';
        ctx.fillRect(ix + iw - 15, iy - 7, 16, 16);
        ctx.fillStyle = '#ffffff';
        ctx.font = 'bold 11px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('✕', ix + iw - 7, iy + 5);

        // Resize handle in bottom-right corner (Blue square with white border)
        const hs = 10;
        ctx.fillStyle = '#2563eb';
        ctx.fillRect(ix + iw - hs/2, iy + ih - hs/2, hs, hs);
        ctx.strokeStyle = '#ffffff';
        ctx.lineWidth = 1.5;
        ctx.setLineDash([]);
        ctx.strokeRect(ix + iw - hs/2, iy + ih - hs/2, hs, hs);
        ctx.restore();
      }
    }

    // 4.5. Draw Formula Blocks
    for (const f of this.formulas) {
      if (this.imagePage(f) !== this.activePageIdx) continue;
      const fx = ox + f.x * pxPerMm;
      const fy = oy + f.y * pxPerMm;
      const fw = (f.width || 40) * pxPerMm;
      const fh = (f.height || 14) * pxPerMm;
      
      if (f.id === this.selectedFormulaId) {
        ctx.save();
        if (f.wrap) {
          const wm = (f.wrap_margin ?? 1) * pxPerMm;
          ctx.strokeStyle = 'rgba(16, 185, 129, 0.6)';
          ctx.setLineDash([3, 3]);
          ctx.lineWidth = 1.5;
          ctx.strokeRect(fx - wm, fy - wm, fw + wm * 2, fh + wm * 2);
        }
        ctx.strokeStyle = '#10b981';
        ctx.lineWidth = 1.8;
        ctx.setLineDash([4, 2]);
        ctx.strokeRect(fx, fy, fw, fh);
        
        // Delete button icon hint in corner
        ctx.fillStyle = '#ef4444';
        ctx.fillRect(fx + fw - 12, fy - 6, 14, 14);
        ctx.fillStyle = '#ffffff';
        ctx.font = 'bold 10px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('✕', fx + fw - 5, fy + 5);

        // Resize handle
        const hs = 8;
        ctx.fillStyle = '#10b981';
        ctx.fillRect(fx + fw - hs/2, fy + fh - hs/2, hs, hs);
        ctx.restore();
      }
    }

    // 4.6. Draw Graph Blocks
    for (const g of this.graphs) {
      if (this.imagePage(g) !== this.activePageIdx) continue;
      const gx = ox + g.x * pxPerMm;
      const gy = oy + g.y * pxPerMm;
      const gw = (g.width || 65) * pxPerMm;
      const gh = (g.height || 45) * pxPerMm;

      if (g.id === this.selectedGraphId) {
        ctx.save();
        if (g.wrap) {
          const wm = (g.wrap_margin ?? 1) * pxPerMm;
          ctx.strokeStyle = 'rgba(14, 165, 233, 0.6)';
          ctx.setLineDash([3, 3]);
          ctx.lineWidth = 1.5;
          ctx.strokeRect(gx - wm, gy - wm, gw + wm * 2, gh + wm * 2);
        }
        ctx.strokeStyle = '#0ea5e9';
        ctx.lineWidth = 1.8;
        ctx.setLineDash([4, 2]);
        ctx.strokeRect(gx, gy, gw, gh);

        // Delete button icon hint in corner
        ctx.fillStyle = '#ef4444';
        ctx.fillRect(gx + gw - 12, gy - 6, 14, 14);
        ctx.fillStyle = '#ffffff';
        ctx.font = 'bold 10px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('✕', gx + gw - 5, gy + 5);

        // Resize handle
        const hs = 8;
        ctx.fillStyle = '#0ea5e9';
        ctx.fillRect(gx + gw - hs/2, gy + gh - hs/2, hs, hs);
        ctx.restore();
      }
    }

    // 4.7. Draw Hand-drawn Sketches / Formulas
    for (const sk of this.sketches) {
      if (this.imagePage(sk) !== this.activePageIdx) continue;
      const sx = ox + sk.x * pxPerMm;
      const sy = oy + sk.y * pxPerMm;
      const sw = (sk.width || 45) * pxPerMm;
      const sh = (sk.height || 20) * pxPerMm;
      const origW = (sk.orig_width || sk.width || 45);
      const origH = (sk.orig_height || sk.height || 20);
      // sw and sh are already in pixels. The sketch coordinates are in their
      // original units, including millimetres for imported vector drawings.
      const scaleX = origW > 0 ? sw / origW : pxPerMm;
      const scaleY = origH > 0 ? sh / origH : pxPerMm;
      const minX = sk.min_x || 0;
      const minY = sk.min_y || 0;

      if (!sk.ocr_label && sk.strokes && sk.strokes.length > 0) {
        ctx.save();
        ctx.strokeStyle = sk.vector?.guide ? '#90a9bc' : (sk.color || '#1e3a8a');
        ctx.lineWidth = sk.vector?.type==='qr' ? Math.max(.25,(Number(sk.vector.pen)||.3)*pxPerMm) : Math.max(1, (sk.line_width || 2) * (this.zoomFactor || 1));
        ctx.lineCap = 'round';
        ctx.lineJoin = 'round';
        for (const stroke of sk.strokes) {
          if (!stroke || stroke.length < 2) continue;
          ctx.beginPath();
          const p0 = stroke[0];
          ctx.moveTo(sx + (p0[0] - minX) * scaleX, sy + (p0[1] - minY) * scaleY);
          for (let i = 1; i < stroke.length; i++) {
            const pt = stroke[i];
            ctx.lineTo(sx + (pt[0] - minX) * scaleX, sy + (pt[1] - minY) * scaleY);
          }
          ctx.stroke();
        }
        ctx.restore();
      }

      if (sk.id === this.selectedSketchId) {
        ctx.save();
        if (sk.wrap) {
          const wm = (sk.wrap_margin || 3) * pxPerMm;
          ctx.strokeStyle = 'rgba(16, 185, 129, 0.6)';
          ctx.setLineDash([3, 3]);
          ctx.lineWidth = 1.5;
          ctx.strokeRect(sx - wm, sy - wm, sw + wm * 2, sh + wm * 2);
        }
        ctx.strokeStyle = '#10b981';
        ctx.lineWidth = 1.8;
        ctx.setLineDash([4, 2]);
        ctx.strokeRect(sx, sy, sw, sh);

        // Delete button icon hint in corner
        ctx.fillStyle = '#ef4444';
        ctx.fillRect(sx + sw - 12, sy - 6, 14, 14);
        ctx.fillStyle = '#ffffff';
        ctx.font = 'bold 10px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('✕', sx + sw - 5, sy + 5);

        // Resize handle
        const hs = 8;
        ctx.fillStyle = '#10b981';
        ctx.fillRect(sx + sw - hs/2, sy + sh - hs/2, hs, hs);
        ctx.restore();
      }
    }

    // 4.8. Draw Table Blocks Selection
    window.TableStudio?.sheet?.update(this);
    for (const t of this.tables) {
      const section = this.tableSection(t);
      if (!section) continue;
      const tx = ox + section.x * pxPerMm;
      const ty = oy + section.y * pxPerMm;
      const tw = (section.width || 60) * pxPerMm;
      const th = (section.height || 30) * pxPerMm;
      if (t.draw_grid === false) {
        const draft = this._tableGesture?.id === t.id && this._tableGesture.preview;
        window.TableStudio?.drawGuide(ctx, draft || t, section, tx, ty, pxPerMm);
      }

      if (t.id === this.selectedTableId) {
        ctx.save();
        if (t.wrap) {
          const wm = (t.wrap_margin ?? 3) * pxPerMm;
          ctx.strokeStyle = 'rgba(59, 130, 246, 0.5)';
          ctx.setLineDash([3, 3]);
          ctx.lineWidth = 1.5;
          ctx.strokeRect(tx - wm, ty - wm, tw + wm * 2, th + wm * 2);
        }
        ctx.strokeStyle = '#2563eb';
        ctx.lineWidth = 1.8;
        ctx.setLineDash([4, 2]);
        ctx.strokeRect(tx, ty, tw, th);

        // The on-sheet toolbar owns deletion. Keep the whole right edge draggable.
        if (!window.TableStudio?.sheet) {
        ctx.fillStyle = '#ef4444';
        ctx.fillRect(tx + tw - 12, ty - 6, 14, 14);
        ctx.fillStyle = '#ffffff';
        ctx.font = 'bold 10px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('✕', tx + tw - 5, ty + 5);
        }
        ctx.restore();
      }
    }

    // 4.9. Draw Code Blocks Selection
    for (const cb of this.codeBlocks) {
      if (this.imagePage(cb) !== this.activePageIdx) continue;
      const cx = ox + cb.x * pxPerMm;
      const cy = oy + cb.y * pxPerMm;
      const cw = (cb.width || 70) * pxPerMm;
      const ch = (cb.height || 40) * pxPerMm;

      if (cb.id === this.selectedCodeBlockId) {
        ctx.save();
        if (cb.wrap) {
          const wm = (cb.wrap_margin || 3) * pxPerMm;
          ctx.strokeStyle = 'rgba(139, 92, 246, 0.5)';
          ctx.setLineDash([3, 3]);
          ctx.lineWidth = 1.5;
          ctx.strokeRect(cx - wm, cy - wm, cw + wm * 2, ch + wm * 2);
        }
        ctx.strokeStyle = '#7c3aed';
        ctx.lineWidth = 1.8;
        ctx.setLineDash([4, 2]);
        ctx.strokeRect(cx, cy, cw, ch);

        // Delete button hint in corner
        ctx.fillStyle = '#ef4444';
        ctx.fillRect(cx + cw - 12, cy - 6, 14, 14);
        ctx.fillStyle = '#ffffff';
        ctx.font = 'bold 10px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('✕', cx + cw - 5, cy + 5);
        ctx.restore();
      }
    }

    // 4.10. Draw Text Selection Highlight (Word-like soft blue selection on sheet)
    if (this.selectionStart !== null && this.selectionEnd !== null && this.selectionStart !== this.selectionEnd) {
      ctx.save();
      const sMin = Math.min(this.selectionStart, this.selectionEnd);
      const sMax = Math.max(this.selectionStart, this.selectionEnd);
      ctx.fillStyle = 'rgba(59, 130, 246, 0.28)';
      const lines = this.getDisplayLines ? this.getDisplayLines() : (this.documentLines || []);

      for (const line of lines) {
        if (line.char_end > sMin && line.char_start < sMax) {
          const c1 = Math.max(line.char_start, sMin);
          const c2 = Math.min(line.char_end, sMax);
          const wSpan = Math.max(0.1, line.x_end - line.x_start);
          const cSpan = Math.max(1, line.char_end - line.char_start);
          const x1 = line.caret_positions?.filter(p=>p.index===c1).pop()?.x ?? (line.x_start + ((c1 - line.char_start) / cSpan) * wSpan);
          const x2 = line.caret_positions?.filter(p=>p.index===c2).pop()?.x ?? (line.x_start + ((c2 - line.char_start) / cSpan) * wSpan);
          const rx = ox + x1 * pxPerMm;
          const rw = Math.max(4, (x2 - x1) * pxPerMm);
          const fontH = (line.font_size || this.fontSize) * pxPerMm;
          const ry = oy + line.y * pxPerMm - fontH;
          ctx.fillRect(rx, ry, rw, fontH * 1.15);
        }
      }
      ctx.restore();
    }

    // 5. Draw Pen Strokes (Dark Blue Ink)
    ctx.save();
    ctx.strokeStyle = this.previewInk || '#1e3a8a';
    ctx.lineWidth = Math.max(1.0, 0.45 * pxPerMm);
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    
    // Keep the vector path between paints instead of replaying every point on
    // cursor moves, selections and zoom changes.
    if (!this.regularTextMode && this._inkSource !== this.renderedStrokes) {
      this._inkSource = this.renderedStrokes;
      this._inkPath = new Path2D();
      for (const stroke of this.renderedStrokes) {
        if (!stroke || stroke.length < 2) continue;
        this._inkPath.moveTo(stroke[0][0], stroke[0][1]);
        for (let i = 1; i < stroke.length; i++) this._inkPath.lineTo(stroke[i][0], stroke[i][1]);
      }
    }
    ctx.translate(ox, oy);
    ctx.scale(pxPerMm, pxPerMm);
    ctx.lineWidth /= pxPerMm;
    if(this.regularTextMode && this.drawRegularText)this.drawRegularText(ctx);
    else if (!window.TableStudio?.sheet?.paintDrag(this,ctx) && !window.arcticInk?.paintEditor(this,ctx,pxPerMm) && this._inkPath) ctx.stroke(this._inkPath);
    if(!this.regularTextMode)this.drawBoundaryWarnings?.(ctx);
    ctx.restore();

    // Movable objects are painted from local vectors on every drag frame.
    // Their geometry stays visible while asynchronous text reflow catches up.
    for (const obj of [...this.formulas, ...this.graphs]) {
      if (this.imagePage(obj) !== this.activePageIdx) continue;
      if(this.regularTextMode && this.drawRegularFormulaObject && this.formulas.includes(obj)){
        ctx.save();ctx.translate(ox,oy);ctx.scale(pxPerMm,pxPerMm);this.drawRegularFormulaObject(ctx,obj);ctx.restore();continue;
      }
      const preview = this._objectPreviews?.[obj.id];
      if (!preview) continue;
      ctx.save(); ctx.translate(ox + obj.x * pxPerMm, oy + obj.y * pxPerMm);
      ctx.scale(pxPerMm * (obj.width / preview.width), pxPerMm * (obj.height / preview.height));
      ctx.strokeStyle = this.highlightPageOverflow!==false&&this.objectOutsidePage?.(obj,preview)?'#c62838':this.previewInk || '#1e3a8a'; ctx.lineWidth = .35; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
      ctx.stroke(preview.path); ctx.restore();
    }
    const selectedObject = this.getSelectedFormula() || this.getSelectedGraph();
    const objectSettings = document.getElementById('selected-object-settings');
    if (objectSettings) {
      objectSettings.hidden = !selectedObject;
      if (selectedObject && !objectSettings.contains(document.activeElement)) {
        document.getElementById('object-wrap').checked = selectedObject.wrap !== false;
        document.getElementById('object-gap').value = selectedObject.wrap_margin ?? 1;
      }
    }
    if (this.selectedTableId && window.TableStudio?.sheet) {
      const t = this.getSelectedTable(), part = this.tableSection(t);
      if (part) window.TableStudio.sheet.handles(this,ctx,t,part,ox+part.x*pxPerMm,oy+part.y*pxPerMm,pxPerMm);
    }
    // 6. Draw Professional Millimeter Ruler (if enabled)
    if (this.showRuler) {
      ctx.save();
      // Top Ruler Background
      ctx.fillStyle = '#f8fafc';
      ctx.fillRect(ox, 0, pw, ruler);
      ctx.strokeStyle = '#94a3b8';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(ox, ruler - 0.5);
      ctx.lineTo(ox + pw, ruler - 0.5);
      ctx.stroke();

      // Top Ruler Ticks & Numbers
      ctx.fillStyle = '#475569';
      ctx.font = '500 8.5px "JetBrains Mono", Consolas, monospace';
      ctx.textAlign = 'center';

      for (let m = 0; m <= this.pageWidth; m++) {
        const rx = Math.round(ox + m * pxPerMm);
        ctx.beginPath();
        if (m % 10 === 0) {
          ctx.strokeStyle = '#475569';
          ctx.moveTo(rx, ruler);
          ctx.lineTo(rx, ruler - 10);
          ctx.stroke();
          if (m > 0 && rx < ox + pw - 10) {
            ctx.fillText(String(m), rx, ruler - 12);
          }
        } else if (m % 5 === 0) {
          ctx.strokeStyle = '#64748b';
          ctx.moveTo(rx, ruler);
          ctx.lineTo(rx, ruler - 6);
          ctx.stroke();
        } else if (pxPerMm >= 1.8) {
          ctx.strokeStyle = '#cbd5e1';
          ctx.moveTo(rx, ruler);
          ctx.lineTo(rx, ruler - 3.5);
          ctx.stroke();
        }
      }

      // Left Ruler Background
      ctx.fillStyle = '#f8fafc';
      ctx.fillRect(0, oy, ruler, ph);
      ctx.strokeStyle = '#94a3b8';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(ruler - 0.5, oy);
      ctx.lineTo(ruler - 0.5, oy + ph);
      ctx.stroke();

      // Left Ruler Ticks & Numbers
      ctx.textAlign = 'right';
      for (let m = 0; m <= this.pageHeight; m++) {
        const ry = Math.round(oy + m * pxPerMm);
        ctx.beginPath();
        if (m % 10 === 0) {
          ctx.strokeStyle = '#475569';
          ctx.moveTo(ruler, ry);
          ctx.lineTo(ruler - 10, ry);
          ctx.stroke();
          if (m > 0 && ry < oy + ph - 4) {
            ctx.save();
            ctx.translate(ruler - 12, ry + 3);
            ctx.fillText(String(m), 0, 0);
            ctx.restore();
          }
        } else if (m % 5 === 0) {
          ctx.strokeStyle = '#64748b';
          ctx.moveTo(ruler, ry);
          ctx.lineTo(ruler - 6, ry);
          ctx.stroke();
        } else if (pxPerMm >= 1.8) {
          ctx.strokeStyle = '#cbd5e1';
          ctx.moveTo(ruler, ry);
          ctx.lineTo(ruler - 3.5, ry);
          ctx.stroke();
        }
      }

      // Corner Origin Box (0, 0)
      ctx.fillStyle = '#e2e8f0';
      ctx.fillRect(0, 0, ruler, ruler);
      ctx.strokeStyle = '#94a3b8';
      ctx.strokeRect(0.5, 0.5, ruler - 1, ruler - 1);
      ctx.fillStyle = '#1e293b';
      ctx.font = 'bold 8.5px "JetBrains Mono", monospace';
      ctx.textAlign = 'center';
      ctx.fillText(window.peroT?.('мм') ?? 'мм', ruler / 2, ruler / 2 + 3);

      ctx.restore();
    }
    if(!this.regularTextMode)window.arcticInk?.drawDimensions(this,ctx,ox,oy,pxPerMm);
  }

  _initEvents() {
    this.textInput = document.getElementById('document-text-input');
    const recordText = (event) => {
      if (!event.isComposing && !this._compositionStart) this.history.pushText();
    };
    for (const input of [this.textInput, this.directInput]) {
      input?.addEventListener('compositionstart', () => {
        this._compositionStart = {text:this.text,caret:this.caretIndex,inkIds:window.InkIdentity?.capture(this)};
      });
      input?.addEventListener('compositionend', () => {
        const before = this._compositionStart;
        if (before && before.text !== this.text) this.history.pushText(before.text,before.caret,before.inkIds);
        this._compositionStart = null;
      });
      input?.addEventListener('beforeinput', e => {
        this._beforeEdit={text:this.text,start:input.selectionStart,end:input.selectionEnd,inputType:e.inputType};
        if (e.inputType === 'historyUndo' || e.inputType === 'historyRedo') {
          e.preventDefault();
          this.history[e.inputType === 'historyUndo' ? 'undo' : 'redo']();
        }
      });
    }

    this.textInput?.addEventListener('input', (e) => {
      recordText(e);
      const before=this.text;
      this.text = e.target.value;
      if(this.regularTextMode)this._typingDraftText=this.text;
      window.InkIdentity?.capture(this,null,this._beforeEdit);
      this.previewDeletion(before,this.text,this._beforeEdit);
      this.caretIndex = this.textInput.selectionStart;
      if (this.directInput) this.directInput.value = this.text;
      this.updateTextStats();
      this.updateCaretPosition();
      this.syncTextSelection(this.textInput);
      this.triggerRecompile();

    });

    for(const input of [this.textInput,this.directInput]) {
      for(const event of ['select','click','keyup'])input?.addEventListener(event,()=>this.syncTextSelection(input));
    }

    // Direct On-Sheet Typing Event Listeners
    if (this.directInput) {
      this.directInput.addEventListener('input', (e) => {
        recordText(e);
        const before=this.text;
        this.text = this.directInput.value;
        if(this.regularTextMode)this._typingDraftText=this.text;
        window.InkIdentity?.capture(this,null,this._beforeEdit);
        this.previewDeletion(before,this.text,this._beforeEdit);
        this.caretIndex = this.directInput.selectionStart;
        if (this.selectionStart !== null || this.selectionEnd !== null) {
          this.selectionStart = null;
          this.selectionEnd = null;
          this.render();
        }
        if (this.textInput) this.textInput.value = this.text;
        this.updateTextStats();
        this.pulseCaretTyping();
        this.updateCaretPosition();
        this.syncTextSelection(this.directInput);
        this.triggerRecompile();

      });

      this.directInput.addEventListener('keydown', (e) => {
        if (e.key === 'ArrowUp') {
          e.preventDefault();
          this.moveCaretVertical(-1,e.shiftKey);
        } else if (e.key === 'ArrowDown') {
          e.preventDefault();
          this.moveCaretVertical(1,e.shiftKey);
        } else if (e.key === 'Escape') {
          this.hideCaret();
          this.directInput.blur();
        }
      });


    }

    // Undo / Redo buttons & keyboard shortcuts
    document.getElementById('btn-undo')?.addEventListener('click', () => {
      if (this.history) this.history.undo();
    });
    document.getElementById('btn-redo')?.addEventListener('click', () => {
      if (this.history) this.history.redo();
    });

    window.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        const isDocumentInput = e.target === this.textInput || e.target === this.directInput;
        if (!isDocumentInput && (e.target?.tagName === 'INPUT' || e.target?.tagName === 'TEXTAREA')) return;
        e.preventDefault();
        if (e.shiftKey) {
          this.history.redo();
        } else {
          this.history.undo();
        }
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') {
        const isDocumentInput = e.target === this.textInput || e.target === this.directInput;
        if (!isDocumentInput && (e.target?.tagName === 'INPUT' || e.target?.tagName === 'TEXTAREA')) return;
        e.preventDefault();
        this.history.redo();
      } else if (e.key === 'Delete' || e.key === 'Backspace') {
        const tag = (e.target?.tagName || '').toLowerCase();
        if (tag === 'input' || tag === 'textarea' || e.target?.isContentEditable) {
          return;
        }
        if (this.selectedImageId) {
          e.preventDefault();
          this.deleteSelectedImage();
        } else if (this.selectedFormulaId) {
          e.preventDefault();
          this.deleteSelectedFormula();
        } else if (this.selectedGraphId) {
          e.preventDefault();
          this.deleteSelectedGraph();
        } else if (this.selectedSketchId) {
          e.preventDefault();
          this.deleteSelectedSketch();
        } else if (this.selectedTableId && !document.querySelector('dialog[open]')) {
          e.preventDefault();
          this.deleteSelectedTable();
        } else if (this.selectedCodeBlockId) {
          e.preventDefault();
          this.deleteSelectedCodeBlock();
        }
      }
    });

    // Pagination buttons
    document.getElementById('btn-prev-page')?.addEventListener('click', () => {
      if (this.activePageIdx > 0) this.setPage(this.activePageIdx - 1);
    });
    document.getElementById('btn-next-page')?.addEventListener('click', () => {
      if (this.activePageIdx < this.totalPages - 1) this.setPage(this.activePageIdx + 1);
    });

    // Canvas dragging & resizing & selecting images, formulas, graphs
    const canvas = this.canvas;
    
    canvas.addEventListener('mousedown', (e) => {
      this._dragHistoryState = this.exportProjectState();
      const rect = canvas.getBoundingClientRect();
      const ruler = this.showRuler ? this.rulerSize : 0;
      const pxPerMm = this.scale * this.zoomFactor;
      const clickX = (e.clientX - rect.left - ruler) / pxPerMm;
      const clickY = (e.clientY - rect.top - ruler) / pxPerMm;
      
      let hitImage = null;
      let hitHandle = false;

      // Hit-test selected image delete button (top-right corner)
      if (this.selectedImageId) {
        const selImg = this.getSelectedImage();
        if (selImg) {
          const ix = selImg.x;
          const iy = selImg.y;
          const iw = selImg.width;
          if (clickX >= ix + iw - 17 && clickX <= ix + iw + 6 && clickY >= iy - 9 && clickY <= iy + 14) {
            this.deleteSelectedImage();
            return;
          }
        }
      }
      
      // Hit-test selected formula delete button
      if (this.selectedFormulaId) {
        const selF = this.getSelectedFormula();
        if (selF) {
          const fx = selF.x;
          const fy = selF.y;
          const fw = selF.width || 40;
          if (clickX >= fx + fw - 15 && clickX <= fx + fw + 5 && clickY >= fy - 8 && clickY <= fy + 12) {
            this.deleteSelectedFormula();
            return;
          }
        }
      }

      // Hit-test selected graph delete button
      if (this.selectedGraphId) {
        const selG = this.getSelectedGraph();
        if (selG) {
          const gx = selG.x;
          const gy = selG.y;
          const gw = selG.width || 65;
          if (clickX >= gx + gw - 15 && clickX <= gx + gw + 5 && clickY >= gy - 8 && clickY <= gy + 12) {
            this.deleteSelectedGraph();
            return;
          }
        }
      }

      // Hit-test formulas
      let hitFormula = null;
      let hitFormulaHandle = false;
      for (let i = this.formulas.length - 1; i >= 0; i--) {
        const f = this.formulas[i];
        if (this.imagePage(f) !== this.activePageIdx) continue;
        const hs = 10;
        const fw = f.width || 40;
        const fh = f.height || 14;
        if (Math.abs(clickX - (f.x + fw)) < hs && Math.abs(clickY - (f.y + fh)) < hs) {
          hitFormula = f;
          hitFormulaHandle = true;
          break;
        }
        if (clickX >= f.x && clickX <= f.x + fw && clickY >= f.y && clickY <= f.y + fh) {
          hitFormula = f;
          break;
        }
      }

      if (hitFormula) {
        this.selectedFormulaId = hitFormula.id;
        this.selectedGraphId = null;
        this.selectedImageId = null;
        this.selectedSketchId = null;
        this.hideCaret();
        if (this.updateImageControlsUI) this.updateImageControlsUI(null);
        if (hitFormulaHandle) {
          this.isFormulaResizing = true;
          this.dragStartX = clickX;
          this.dragStartY = clickY;
          this.formulaStartH = hitFormula.height;
        } else {
          this.isFormulaDragging = true;
          this.dragStartX = clickX;
          this.dragStartY = clickY;
          this.formulaStartX = hitFormula.x;
          this.formulaStartY = hitFormula.y;
        }
        this.render();
        return;
      }

      // Hit-test graphs
      let hitGraph = null;
      let hitGraphHandle = false;
      for (let i = this.graphs.length - 1; i >= 0; i--) {
        const g = this.graphs[i];
        if (this.imagePage(g) !== this.activePageIdx) continue;
        const hs = 10;
        const gw = g.width || 65;
        const gh = g.height || 45;
        if (Math.abs(clickX - (g.x + gw)) < hs && Math.abs(clickY - (g.y + gh)) < hs) {
          hitGraph = g;
          hitGraphHandle = true;
          break;
        }
        if (clickX >= g.x && clickX <= g.x + gw && clickY >= g.y && clickY <= g.y + gh) {
          hitGraph = g;
          break;
        }
      }

      if (hitGraph) {
        this.selectedGraphId = hitGraph.id;
        this.selectedFormulaId = null;
        this.selectedImageId = null;
        this.selectedSketchId = null;
        this.hideCaret();
        if (this.updateImageControlsUI) this.updateImageControlsUI(null);
        if (hitGraphHandle) {
          this.isGraphResizing = true;
          this.dragStartX = clickX;
          this.dragStartY = clickY;
          this.graphStartW = hitGraph.width;
          this.graphStartH = hitGraph.height;
        } else {
          this.isGraphDragging = true;
          this.dragStartX = clickX;
          this.dragStartY = clickY;
          this.graphStartX = hitGraph.x;
          this.graphStartY = hitGraph.y;
        }
        this.render();
        return;
      }

      // Hit-test sketches
      let hitSketch = null;
      let hitSketchHandle = false;
      if (this.selectedSketchId) {
        const selS = this.getSelectedSketch();
        if (selS) {
          const sx = selS.x;
          const sy = selS.y;
          const sw = selS.width || 45;
          if (clickX >= sx + sw - 15 && clickX <= sx + sw + 5 && clickY >= sy - 8 && clickY <= sy + 12) {
            this.deleteSelectedSketch();
            return;
          }
        }
      }
      for (let i = this.sketches.length - 1; i >= 0; i--) {
        const sk = this.sketches[i];
        if (this.imagePage(sk) !== this.activePageIdx) continue;
        const hs = 10;
        const sw = sk.width || 45;
        const sh = sk.height || 20;
        if (Math.abs(clickX - (sk.x + sw)) < hs && Math.abs(clickY - (sk.y + sh)) < hs) {
          hitSketch = sk;
          hitSketchHandle = true;
          break;
        }
        if (clickX >= sk.x && clickX <= sk.x + sw && clickY >= sk.y && clickY <= sk.y + sh) {
          hitSketch = sk;
          break;
        }
      }

      if (hitSketch) {
        this.selectedSketchId = hitSketch.id;
        this.selectedGraphId = null;
        this.selectedFormulaId = null;
        this.selectedImageId = null;
        this.hideCaret();
        if (this.updateImageControlsUI) this.updateImageControlsUI(null);
        if (hitSketchHandle) {
          if(hitSketch.vector?.type==='cell-letters'&&window.ArcticCells){
            e.preventDefault();
            window.ArcticCells.open(this,hitSketch);
            return;
          }
          if(hitSketch.vector?.type==='qr'&&window.sheetStudio){
            this.render();
            window.sheetStudio.vectors(true);
            return;
          }
          this.isSketchResizing = true;
          this.dragStartX = clickX;
          this.dragStartY = clickY;
          this.sketchStartW = hitSketch.width;
          this.sketchStartH = hitSketch.height;
        } else {
          this.isSketchDragging = true;
          this.dragStartX = clickX;
          this.dragStartY = clickY;
          this.sketchStartX = hitSketch.x;
          this.sketchStartY = hitSketch.y;
        }
        this.render();
        return;
      }

      // Hit-test tables
      let hitTable = null;
      let tableHit = null;
      const sheet = window.TableStudio?.sheet;
      if (this.selectedTableId && !sheet) {
        const selT = this.tableSection(this.getSelectedTable());
        if (selT) {
          const tx = selT.x;
          const ty = selT.y;
          const tw = selT.width || 60;
          if (clickX >= tx + tw - 12 / pxPerMm && clickX <= tx + tw + 2 / pxPerMm &&
              clickY >= ty - 6 / pxPerMm && clickY <= ty + 8 / pxPerMm && e.detail < 2) {
            this.deleteSelectedTable();
            return;
          }
        }
      }
      for (let i = this.tables.length - 1; i >= 0; i--) {
        const t = this.tableSection(this.tables[i]);
        if (!t) continue;
        if (sheet && e.button === 0) {
          tableHit = sheet.hit(this,this.tables[i],t,clickX,clickY);
          if (tableHit) {hitTable=t;break;}
          continue;
        }
        const tw = t.width || 60;
        const th = t.height || 30;
        if (clickX >= t.x && clickX <= t.x + tw && clickY >= t.y && clickY <= t.y + th) {
          hitTable = t;
          break;
        }
      }
      if (hitTable) {
        if (e.button !== 0) return;
        e.preventDefault();
        this.selectedTableId = hitTable.id;
        this.selectedCodeBlockId = null;
        this.selectedGraphId = null;
        this.selectedFormulaId = null;
        this.selectedImageId = null;
        this.selectedSketchId = null;
        this.hideCaret();
        if (this.updateImageControlsUI) this.updateImageControlsUI(null);
        if (sheet && tableHit) {
          sheet.begin(this,this.getSelectedTable(),hitTable,tableHit,clickX,clickY);
          return;
        }
        this.isTableDragging = (this.getSelectedTable().page ?? 0) === this.activePageIdx;
        this.dragStartX = clickX;
        this.dragStartY = clickY;
        this.tableStartX = hitTable.x;
        this.tableStartY = hitTable.y;
        this.render();
        return;
      }

      // Hit-test code blocks
      let hitCode = null;
      if (this.selectedCodeBlockId) {
        const selCB = this.getSelectedCodeBlock();
        if (selCB) {
          const cx = selCB.x;
          const cy = selCB.y;
          const cw = selCB.width || 70;
          if (clickX >= cx + cw - 15 && clickX <= cx + cw + 5 && clickY >= cy - 8 && clickY <= cy + 12) {
            this.deleteSelectedCodeBlock();
            return;
          }
        }
      }
      for (let i = this.codeBlocks.length - 1; i >= 0; i--) {
        const cb = this.codeBlocks[i];
        if (this.imagePage(cb) !== this.activePageIdx) continue;
        const cw = cb.width || 70;
        const ch = cb.height || 40;
        if (clickX >= cb.x && clickX <= cb.x + cw && clickY >= cb.y && clickY <= cb.y + ch) {
          hitCode = cb;
          break;
        }
      }
      if (hitCode) {
        this.selectedCodeBlockId = hitCode.id;
        this.selectedTableId = null;
        this.selectedGraphId = null;
        this.selectedFormulaId = null;
        this.selectedImageId = null;
        this.selectedSketchId = null;
        this.hideCaret();
        if (this.updateImageControlsUI) this.updateImageControlsUI(null);
        this.isCodeDragging = true;
        this.dragStartX = clickX;
        this.dragStartY = clickY;
        this.codeStartX = hitCode.x;
        this.codeStartY = hitCode.y;
        this.render();
        return;
      }
      
      for (let i = this.images.length - 1; i >= 0; i--) {
        const img = this.images[i];
        if (this.imagePage(img) !== this.activePageIdx) continue;
        const hs = 10;
        if (Math.abs(clickX - (img.x + img.width)) < hs && Math.abs(clickY - (img.y + img.height)) < hs) {
          hitImage = img;
          hitHandle = true;
          break;
        }
        if (clickX >= img.x && clickX <= img.x + img.width && clickY >= img.y && clickY <= img.y + img.height) {
          hitImage = img;
          break;
        }
      }
      
      if (hitImage) {
        this.selectedImageId = hitImage.id;
        this.selectedFormulaId = null;
        this.selectedGraphId = null;
        this.selectedSketchId = null;
        this.selectedTableId = null;
        this.selectedCodeBlockId = null;
        this.hideCaret();
        this.updateImageControlsUI(hitImage);
        
        if (hitHandle) {
          this.isResizing = true;
          this.dragStartX = clickX;
          this.imgStartW = hitImage.width;
        } else {
          this.isDragging = true;
          this.dragStartX = clickX;
          this.dragStartY = clickY;
          this.imgStartX = hitImage.x;
          this.imgStartY = hitImage.y;
        }
        this.render();
      } else {
        if (this.selectedImageId || this.selectedFormulaId || this.selectedGraphId || this.selectedSketchId || this.selectedTableId || this.selectedCodeBlockId) {
          this.selectedImageId = null;
          this.selectedFormulaId = null;
          this.selectedGraphId = null;
          this.selectedSketchId = null;
          this.selectedTableId = null;
          this.selectedCodeBlockId = null;
          this.updateImageControlsUI(null);
          this.render();
        }
        
        // Direct click on virtual sheet of paper -> Word-like blinking cursor & direct typing
        if (clickX >= 0 && clickX <= this.pageWidth && clickY >= 0 && clickY <= this.pageHeight) {
          e.preventDefault();
          this.setCaretFromClick(clickX, clickY, e);
          this.isSelectingText = true;
          // setCaretFromClick preserves the anchor for Shift+click.
        } else {
          this.hideCaret();
          this.closeInlineEditor();
        }
      }
    });

    // Double-click to select word or edit line directly on sheet
    canvas.addEventListener('dblclick', (e) => {
      const rect = canvas.getBoundingClientRect();
      const ruler = this.showRuler ? this.rulerSize : 0;
      const pxPerMm = this.scale * this.zoomFactor;
      const clickX = (e.clientX - rect.left - ruler) / pxPerMm;
      const clickY = (e.clientY - rect.top - ruler) / pxPerMm;

      if (clickX < 0 || clickX > this.pageWidth || clickY < 0 || clickY > this.pageHeight) return;

      const table = this.getSelectedTable();
      const segment = this.tableSection(table);
      const drawing=this.getSelectedSketch();
      if(drawing?.vector?.type==='cell-letters'&&window.ArcticCells&&clickX>=drawing.x&&clickY>=drawing.y&&
           clickX<=drawing.x+drawing.width&&clickY<=drawing.y+drawing.height){
        e.preventDefault();
        window.ArcticCells.open(this,drawing);
        return;
      }
      if(drawing&&!drawing.vector&&window.ArcticPaths?.accepts(drawing)&&clickX>=drawing.x&&clickY>=drawing.y&&
           clickX<=drawing.x+drawing.width&&clickY<=drawing.y+drawing.height){
        e.preventDefault();
        window.ArcticPaths.open(this,drawing);
        return;
      }
      if(drawing?.vector && window.sheetStudio && clickX>=drawing.x && clickY>=drawing.y &&
          clickX<=drawing.x+drawing.width && clickY<=drawing.y+drawing.height){
        e.preventDefault();
        window.sheetStudio.vectors(drawing.vector.type==='qr');
        return;
      }
      if (segment && window.TableStudio && clickX >= segment.x && clickX <= segment.x + segment.width &&
          clickY >= segment.y && clickY <= segment.y + segment.height) {
        e.preventDefault();
        const cell = window.TableStudio.sheet?.locate(table,segment,clickX,clickY);
        window.TableStudio.open(this, table, null, cell);
        return;
      }

      this.setCaretFromClick(clickX, clickY, e);
      if (this.caretIndex !== null && this.text) {
        let start = this.caretIndex;
        let end = this.caretIndex;
        const isWordChar = (c) => c && !/\s|[.,!?;:()\[\]{}"'\/\\]/.test(c);
        
        while (start > 0 && isWordChar(this.text[start - 1])) start--;
        while (end < this.text.length && isWordChar(this.text[end])) end++;
        
        if (end > start) {
          this.selectionStart = start;
          this.selectionEnd = end;
          if (this.directInput) {
            this.directInput.focus();
            this.directInput.setSelectionRange(start, end);
          }
          if (this.textInput) {
            this.textInput.selectionStart = start;
            this.textInput.selectionEnd = end;
          }
          this.caretIndex = end;
          this.updateCaretPosition();
          this.render();
        }


      }
    });

    window.addEventListener('mousemove', (e) => {
      const rect = canvas.getBoundingClientRect();
      const ruler = this.showRuler ? this.rulerSize : 0;
      const pxPerMm = this.scale * this.zoomFactor;
      const curX = (e.clientX - rect.left - ruler) / pxPerMm;
      const curY = (e.clientY - rect.top - ruler) / pxPerMm;

      if (this.isSelectingText) {
        const curIdx = this.getCharIndexFromCoords(curX, curY);
        if (this.selectionAnchor !== null) {
          this.selectionStart = Math.min(this.selectionAnchor, curIdx);
          this.selectionEnd = Math.max(this.selectionAnchor, curIdx);
          this.caretIndex = curIdx;
          if (this.directInput) {
            this.directInput.setSelectionRange(this.selectionStart, this.selectionEnd,curIdx<this.selectionAnchor?'backward':'forward');
          }
          if (this.textInput) {
            this.textInput.selectionStart = this.selectionStart;
            this.textInput.selectionEnd = this.selectionEnd;
          }
          this.updateCaretPosition();
          this.render();
        }
        return;
      }

      if (this.isFormulaDragging) {
        const f = this.getSelectedFormula();
        if (f) {
          f.x = Math.max(0, Math.min(this.pageWidth - (f.width || 40), this.formulaStartX + (curX - this.dragStartX)));
          f.y = Math.max(0, Math.min(this.pageHeight - (f.height || 14), this.formulaStartY + (curY - this.dragStartY)));
          this.render();
        }
        return;
      } else if (this.isFormulaResizing) {
        const f = this.getSelectedFormula();
        if (f) {
          const ratio = (f.width || 40) / Math.max(1, f.height || 14);
          const newH = Math.max(6, this.formulaStartH + (curY - this.dragStartY));
          f.height = newH;
          f.width = newH * ratio;
          this.render();
        }
        return;
      }

      if (this.isGraphDragging) {
        const g = this.getSelectedGraph();
        if (g) {
          g.x = Math.max(0, Math.min(this.pageWidth - (g.width || 65), this.graphStartX + (curX - this.dragStartX)));
          g.y = Math.max(0, Math.min(this.pageHeight - (g.height || 45), this.graphStartY + (curY - this.dragStartY)));
          this.render();
        }
        return;
      } else if (this.isGraphResizing) {
        const g = this.getSelectedGraph();
        if (g) {
          g.width = Math.max(25, this.graphStartW + (curX - this.dragStartX));
          g.height = Math.max(20, this.graphStartH + (curY - this.dragStartY));
          this.render();
        }
        return;
      }

      if (this.isSketchDragging) {
        const sk = this.getSelectedSketch();
        if (sk) {
          sk.x = Math.max(0, Math.min(this.pageWidth - (sk.width || 45), this.sketchStartX + (curX - this.dragStartX)));
          sk.y = Math.max(0, Math.min(this.pageHeight - (sk.height || 20), this.sketchStartY + (curY - this.dragStartY)));
          if(sk.vector?.type==='cell-letters')window.ArcticCells?.snap(this,sk);
          this.render();
        }
        return;
      } else if (this.isSketchResizing) {
        const sk = this.getSelectedSketch();
        if (sk) {
          const ratio = (sk.width || 45) / Math.max(1, sk.height || 20);
          const newW = Math.max(15, this.sketchStartW + (curX - this.dragStartX));
          sk.width = newW;
          sk.height = newW / ratio;
          this.render();
        }
        return;
      }

      if (this.isTableDragging) {
        if (this._tableGesture && window.TableStudio?.sheet) {
          window.TableStudio.sheet.move(this,curX,curY);
          return;
        }
        const t = this.getSelectedTable();
        if (t) {
          const box = this.tableSection(t);
          t.x = Math.max(0, Math.min(this.pageWidth - (box?.width || 60), this.tableStartX + (curX - this.dragStartX)));
          const required = t.height > this.pageHeight ? (t.row_height_mm || 10) : box?.height || 30;
          t.y = Math.max(0, Math.min(this.pageHeight - required, this.tableStartY + (curY - this.dragStartY)));
          this.render();
        }
        return;
      }

      if (this.isCodeDragging) {
        const cb = this.getSelectedCodeBlock();
        if (cb) {
          cb.x = Math.max(0, Math.min(this.pageWidth - (cb.width || 70), this.codeStartX + (curX - this.dragStartX)));
          cb.y = Math.max(0, Math.min(this.pageHeight - (cb.height || 40), this.codeStartY + (curY - this.dragStartY)));
          this.render();
        }
        return;
      }

      if (!this.isDragging && !this.isResizing) {
        let cursor = 'default';
        const img = this.getSelectedImage();
        if (img) {
          const hs = 12;
          if (curX >= img.x + img.width - 17 && curX <= img.x + img.width + 6 && curY >= img.y - 9 && curY <= img.y + 14) {
            cursor = 'pointer';
          } else if (Math.abs(curX - (img.x + img.width)) < hs && Math.abs(curY - (img.y + img.height)) < hs) {
            cursor = 'se-resize';
          } else if (curX >= img.x && curX <= img.x + img.width && curY >= img.y && curY <= img.y + img.height) {
            cursor = 'move';
          }
        }
        const selG = this.getSelectedGraph();
        if (selG) {
          const hs = 10;
          if (Math.abs(curX - (selG.x + selG.width)) < hs && Math.abs(curY - (selG.y + selG.height)) < hs) {
            cursor = 'se-resize';
          } else if (curX >= selG.x && curX <= selG.x + selG.width && curY >= selG.y && curY <= selG.y + selG.height) {
            cursor = 'move';
          }
        }
        const selF = this.getSelectedFormula();
        if (selF) {
          const hs = 10;
          const fw = selF.width || 40;
          const fh = selF.height || 14;
          if (Math.abs(curX - (selF.x + fw)) < hs && Math.abs(curY - (selF.y + fh)) < hs) {
            cursor = 'se-resize';
          } else if (curX >= selF.x && curX <= selF.x + fw && curY >= selF.y && curY <= selF.y + fh) {
            cursor = 'move';
          }
        }
        const selS = this.getSelectedSketch();
        if (selS) {
          const hs = 10;
          const sw = selS.width || 45;
          const sh = selS.height || 20;
          if (Math.abs(curX - (selS.x + sw)) < hs && Math.abs(curY - (selS.y + sh)) < hs) {
            cursor = 'se-resize';
          } else if (curX >= selS.x && curX <= selS.x + sw && curY >= selS.y && curY <= selS.y + sh) {
            cursor = 'move';
          }
        }
        const selT = this.tableSection(this.getSelectedTable());
        if (selT) {
          const tw = selT.width || 60;
          const th = selT.height || 30;
          const handle = window.TableStudio?.sheet?.hit(this,this.getSelectedTable(),selT,curX,curY);
          if (handle?.kind === 'edge') cursor = 'col-resize';
          else if (curX >= selT.x && curX <= selT.x + tw && curY >= selT.y && curY <= selT.y + th) {
            cursor = 'move';
          }
        }
        const selC = this.getSelectedCodeBlock();
        if (selC) {
          const cw = selC.width || 70;
          const ch = selC.height || 40;
          if (curX >= selC.x && curX <= selC.x + cw && curY >= selC.y && curY <= selC.y + ch) {
            cursor = 'move';
          }
        }

        if (cursor === 'default') {
          for (let i = this.images.length - 1; i >= 0; i--) {
            const im = this.images[i];
            if (this.imagePage(im) !== this.activePageIdx) continue;
            if (curX >= im.x && curX <= im.x + im.width && curY >= im.y && curY <= im.y + im.height) {
              cursor = 'pointer';
              break;
            }
          }
          if (cursor === 'default') {
            for (let i = this.graphs.length - 1; i >= 0; i--) {
              const gr = this.graphs[i];
              if (this.imagePage(gr) !== this.activePageIdx) continue;
              if (curX >= gr.x && curX <= gr.x + gr.width && curY >= gr.y && curY <= gr.y + gr.height) {
                cursor = 'pointer';
                break;
              }
            }
          }
          if (cursor === 'default') {
            for (let i = this.formulas.length - 1; i >= 0; i--) {
              const fo = this.formulas[i];
              if (this.imagePage(fo) !== this.activePageIdx) continue;
              const fw = fo.width || 40;
              const fh = fo.height || 14;
              if (curX >= fo.x && curX <= fo.x + fw && curY >= fo.y && curY <= fo.y + fh) {
                cursor = 'pointer';
                break;
              }
            }
          }
          if (cursor === 'default') {
            for (let i = this.sketches.length - 1; i >= 0; i--) {
              const sk = this.sketches[i];
              if (this.imagePage(sk) !== this.activePageIdx) continue;
              const sw = sk.width || 45;
              const sh = sk.height || 20;
              if (curX >= sk.x && curX <= sk.x + sw && curY >= sk.y && curY <= sk.y + sh) {
                cursor = 'pointer';
                break;
              }
            }
          }
          if (cursor === 'default') {
            for (let i = this.tables.length - 1; i >= 0; i--) {
              const tb = this.tableSection(this.tables[i]);
              if (!tb) continue;
              if (window.TableStudio?.sheet?.hit(this,this.tables[i],tb,curX,curY)?.kind === 'edge') {
                cursor='col-resize';
                break;
              }
              const tw = tb.width || 60;
              const th = tb.height || 30;
              if (curX >= tb.x && curX <= tb.x + tw && curY >= tb.y && curY <= tb.y + th) {
                cursor = 'pointer';
                break;
              }
            }
          }
          if (cursor === 'default') {
            for (let i = this.codeBlocks.length - 1; i >= 0; i--) {
              const cb = this.codeBlocks[i];
              if (this.imagePage(cb) !== this.activePageIdx) continue;
              const cw = cb.width || 70;
              const ch = cb.height || 40;
              if (curX >= cb.x && curX <= cb.x + cw && curY >= cb.y && curY <= cb.y + ch) {
                cursor = 'pointer';
                break;
              }
            }
          }
        }

        // When hovering over the paper sheet, provide Word-like text I-beam cursor
        if (cursor === 'default') {
          if (curX >= 0 && curX <= this.pageWidth && curY >= 0 && curY <= this.pageHeight) {
            cursor = 'text';
          }
        }

        canvas.style.cursor = cursor;
        return;
      }

      const img = this.getSelectedImage();
      if (!img) return;
      
      if (this.isDragging) {
        img.x = Math.max(0, Math.min(this.pageWidth - img.width, this.imgStartX + (curX - this.dragStartX)));
        img.y = Math.max(0, Math.min(this.pageHeight - img.height - (Number(img.photo_caption?.height_mm)||0), this.imgStartY + (curY - this.dragStartY)));
        this.render();
      } else if (this.isResizing) {
        const newW = Math.max(15, this.imgStartW + (curX - this.dragStartX));
        const aspect = img.element ? (img.element.naturalHeight / img.element.naturalWidth) : 1;
        img.width = newW;
        img.height = newW * aspect;
        this.render();
      }
    });

    window.addEventListener('mouseup', () => {
      if (this.isSelectingText) {
        this.isSelectingText = false;
        if (this.selectionStart === this.selectionEnd) {
          this.selectionStart = null;
          this.selectionEnd = null;
        }
        if (this.directInput) {
          this.directInput.focus();
        }
        this.render();
      }
      if (this.isFormulaDragging || this.isFormulaResizing) {
        this.isFormulaDragging = false;
        this.isFormulaResizing = false;
        this.triggerRecompile();
        if (this.history) this.history.push("Перемещение формулы", this._dragHistoryState);
      }
      if (this.isGraphDragging || this.isGraphResizing) {
        this.isGraphDragging = false;
        this.isGraphResizing = false;
        this.triggerRecompile();
        if (this.history) this.history.push("Перемещение графика", this._dragHistoryState);
      }
      if (this.isSketchDragging || this.isSketchResizing) {
        this.isSketchDragging = false;
        this.isSketchResizing = false;
        this.triggerRecompile();
        if (this.history) this.history.push("Перемещение рисунка от руки", this._dragHistoryState);
      }
      if (this.isTableDragging && this._tableGesture && window.TableStudio?.sheet) {
        window.TableStudio.sheet.finish(this);
      } else if (this.isTableDragging) {
        this.isTableDragging = false;
        const table = this.getSelectedTable();
        if (table && (table.x !== this.tableStartX || table.y !== this.tableStartY)) {
          this.triggerRecompile();
          if (this.history) this.history.push("Перемещение таблицы", this._dragHistoryState);
        }
      }
      if (this.isCodeDragging) {
        this.isCodeDragging = false;
        this.triggerRecompile();
        if (this.history) this.history.push("Перемещение блока кода", this._dragHistoryState);
      }
      if (this.isDragging || this.isResizing) {
        this.isDragging = false;
        this.isResizing = false;
        this.updateImageSizeLabel();
        this.triggerRecompile();
        if (this.history) this.history.push("Перемещение картинки", this._dragHistoryState);
      }
    });

    // Word Mode full sheet toggle
    const btnWordMode = document.getElementById('btn-toggle-word-mode');
    const tabEditor = document.getElementById('tab-editor');
    btnWordMode?.addEventListener('click', () => {
      this.isWordMode = !this.isWordMode;
      btnWordMode.classList.toggle('active', this.isWordMode);
      if (tabEditor) {
        tabEditor.classList.toggle('word-mode', this.isWordMode);
      }
      this.fitToScreen();
    });

    // In-place line editor actions
    this.btnInlineApply?.addEventListener('click', () => {
      this.applyInlineEditor();
    });
    this.btnInlineCancel?.addEventListener('click', () => {
      this.closeInlineEditor();
    });
    this.inlineInput?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        this.applyInlineEditor();
      } else if (e.key === 'Escape') {
        e.preventDefault();
        this.closeInlineEditor();
      }
    });


    // Drag & Drop images and documents directly onto sheet
    canvas.addEventListener('dragover', (e) => {
      e.preventDefault();
      e.dataTransfer.dropEffect = 'copy';
    });

    canvas.addEventListener('drop', (e) => {
      e.preventDefault();
      const files = e.dataTransfer.files;
      if (!files || !files.length) return;
      const file = files[0];
      const rect = canvas.getBoundingClientRect();
      const ruler = this.showRuler ? this.rulerSize : 0;
      const pxPerMm = this.scale * this.zoomFactor;
      const dropX = (e.clientX - rect.left - ruler) / pxPerMm;
      const dropY = (e.clientY - rect.top - ruler) / pxPerMm;

      if (file.type.startsWith('image/')) {
        this.addImageFromFile(file, dropX, dropY);
      } else if (file.name.match(/\.(docx|pdf|txt|xlsx|ods|csv|tsv)$/i)) {
        this.uploadDocument(file);
      }
    });
  }
}

