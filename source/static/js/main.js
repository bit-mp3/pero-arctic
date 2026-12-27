/**
 * Main Application Orchestrator for Pero Arctic
 * Features:
 * - Direct on-page typing integration
 * - Web Audio API completion chime
 * - Multi-page flip reminder modal
 * - Quick pen height adjustment (Z Up / Z Down)
 * - Explicit device connection; no port is opened on startup
 */

// Treat formula and graph output as a static image, never as document markup.
function showVectorPreview(container, source, description) {
  const image = new Image();
  image.alt = description;
  image.style.cssText = 'display:block;max-width:100%;max-height:100%;object-fit:contain';
  image.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(source);
  container.replaceChildren(image);
}

function showPreviewError(container, message) {
  const error = document.createElement('div');
  error.setAttribute('role', 'status');
  error.style.cssText = 'color:var(--accent-red);font-size:12px;padding:10px';
  error.textContent = String(message);
  container.replaceChildren(error);
}

function playChimeSound() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const notes = [523.25, 659.25, 783.99, 1046.50]; // C5, E5, G5, C6 pleasant chime
    notes.forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.value = freq;
      const startTime = ctx.currentTime + i * 0.12;
      gain.gain.setValueAtTime(0, startTime);
      gain.gain.linearRampToValueAtTime(0.25, startTime + 0.04);
      gain.gain.exponentialRampToValueAtTime(0.001, startTime + 0.45);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(startTime);
      osc.stop(startTime + 0.5);
    });
  } catch (e) {
    console.warn("Audio chime error:", e);
  }
}

class PlotterStudioApp {
  constructor() {
    try {
      this.editor = new CanvasEditor('document-canvas');
      window.editor = this.editor;
    } catch (e) {
      console.error("Editor init error:", e);
    }
    try {
      this.fontBuilder = new FontBuilder();
      window.fontBuilder = this.fontBuilder;
    } catch (e) {
      console.error("FontBuilder init error:", e);
    }
    try {
      this.controller = new MachineController();
      window.controller = this.controller;
    } catch (e) {
      console.error("Controller init error:", e);
    }
    try {
      this.visualizer = new Visualizer('sim-canvas');
      window.visualizer = this.visualizer;
    } catch (e) {
      console.error("Visualizer init error:", e);
    }
    window.app = this;
    
    this.ws = null;
    this.isConnected = false;
    
    try { this._initNavigation(); } catch(e) { console.error(e); }
    try { this._initEditorControls(); } catch(e) { console.error(e); }
    try { this._initQuickPenControls(); } catch(e) { console.error(e); }
    try { this._initModal(); } catch(e) { console.error(e); }
    try { this._initPrintPageControls(); } catch(e) { console.error(e); }
    try { this._initFormulaModal(); } catch(e) { console.error(e); }
    try { this._initGraphModal(); } catch(e) { console.error(e); }
    try { this._initSketchModal(); } catch(e) { console.error(e); }
    try { this._initCodeModal(); } catch(e) { console.error(e); }
    try { this._initTableModal(); } catch(e) { console.error(e); }
    if (!window.PERO_EMBEDDED_WRITER) {
      try { this._initConnection(); } catch(e) { console.error(e); }
      try { this._initWebSocket(); } catch(e) { console.error(e); }
    }
    try { this.fontsReady = this.refreshFontList(); } catch(e) { console.error(e); }
    try { this._initProjectAutosaveAndStorage(); } catch(e) { console.error(e); }
  }

  _initNavigation() {
    const tabs = document.querySelectorAll('.nav-tab');
    const panes = document.querySelectorAll('.tab-pane');

    tabs.forEach(tab => {
      tab.addEventListener('click', () => {
        const targetTab = tab.getAttribute('data-tab');
        
        tabs.forEach(t => t.classList.remove('active'));
        panes.forEach(p => p.classList.remove('active'));
        
        tab.classList.add('active');
        const pane = document.getElementById(`tab-${targetTab}`);
        if (pane) pane.classList.add('active');
        
        if (targetTab === 'editor') {
          setTimeout(() => {
            if (this.editor) {
              if (!this.editor._userHasManuallyZoomed) {
                this.editor.fitToScreen();
              } else {
                this.editor.render();
              }
            }
          }, 50);
        } else if (targetTab === 'font-creator') {
          setTimeout(() => {
            this.fontBuilder.renderGlyphBoard();
            this.fontBuilder.renderTestPreview();
          }, 50);
        } else if (targetTab === 'visualizer') {
          this.updatePrintPageUI();
          setTimeout(() => this.visualizer.render(), 50);
        }
      });
    });

    document.getElementById('btn-generate-gcode')?.addEventListener('click', async () => {
      if (await this.editor.flushCompilation()) {
        document.querySelector('.nav-tab[data-tab="visualizer"]')?.click();
      }
    });
  }

  _initEditorControls() {
    const ed = this.editor;
    const selectedObject = () => ed.getSelectedFormula() || ed.getSelectedGraph();
    for (const id of ['object-wrap', 'object-gap']) document.getElementById(id)?.addEventListener('change', () => {
      const obj = selectedObject(); if (!obj) return;
      ed.history.push('Обтекание объекта');
      obj.wrap = document.getElementById('object-wrap').checked;
      obj.wrap_margin = Math.max(0, Math.min(15, Number(document.getElementById('object-gap').value) || 0));
      ed.triggerRecompile(); ed.render();
    });
    const presetSelect = document.getElementById('page-preset');
    const pageWInput = document.getElementById('page-w');
    const pageHInput = document.getElementById('page-h');
    const infoLabel = document.getElementById('canvas-info');
    
    const updateSize = (w, h, preset, labelText) => {
      pageWInput.value = w;
      pageHInput.value = h;
      ed.setPageSize(w, h, preset);
      this.visualizer.pageWidth = w;
      this.visualizer.pageHeight = h;
      this.visualizer.resizeCanvas();
      if (infoLabel) infoLabel.textContent = `${labelText} | ${w} × ${h} мм`;
    };

    const orient = landscape => {
      ed.history?.push('Ориентация листа');
      const short = Math.min(ed.pageWidth, ed.pageHeight), long = Math.max(ed.pageWidth, ed.pageHeight);
      updateSize(landscape ? long : short, landscape ? short : long, ed.pagePreset, landscape ? 'Альбомная' : 'Книжная');
    };
    document.getElementById('page-portrait')?.addEventListener('click', () => orient(false));
    document.getElementById('page-landscape')?.addEventListener('click', () => orient(true));
    document.getElementById('print-rotation')?.addEventListener('change', e => {
      ed.history?.push('Поворот печати'); ed.printRotation = Number(e.target.value); ed.triggerRecompile();
    });
    presetSelect?.addEventListener('change', (e) => {
      const val = e.target.value;
      if (val === 'NOTEBOOK_DOUBLE') updateSize(340, 205, 'NOTEBOOK_DOUBLE', "Двойной лист");
      else if (val === 'NOTEBOOK_SINGLE') updateSize(170, 205, 'NOTEBOOK_SINGLE', "Тетрадь");
      else if (val === 'A4') updateSize(210, 297, 'A4', "A4");
      else if (val === 'A5') updateSize(148, 210, 'A5', "A5");
      else if (val === 'LETTER') updateSize(215.9, 279.4, 'LETTER', "Letter");
      document.querySelectorAll('.btn-preset-toggle').forEach(b => {
        b.classList.toggle('active', b.getAttribute('data-preset') === val);
      });
      ed.triggerRecompile();
    });

    document.querySelectorAll('.btn-preset-toggle').forEach(btn => {
      btn.addEventListener('click', () => {
        const val = btn.getAttribute('data-preset');
        if (presetSelect) presetSelect.value = val;
        if (val === 'NOTEBOOK_DOUBLE') updateSize(340, 205, 'NOTEBOOK_DOUBLE', "Двойной лист");
        else if (val === 'NOTEBOOK_SINGLE') updateSize(170, 205, 'NOTEBOOK_SINGLE', "Тетрадь");
        else if (val === 'A4') updateSize(210, 297, 'A4', "A4");
        else if (val === 'A5') updateSize(148, 210, 'A5', "A5");
        else if (val === 'LETTER') updateSize(215.9, 279.4, 'LETTER', "Letter");
        document.querySelectorAll('.btn-preset-toggle').forEach(b => {
          b.classList.toggle('active', b.getAttribute('data-preset') === val);
        });
        ed.triggerRecompile();
      });
    });

    document.querySelectorAll('.btn-grid-toggle').forEach(btn => {
      btn.addEventListener('click', () => {
        const grid = btn.getAttribute('data-grid');
        ed.setGridType(grid);
      });
    });

    document.getElementById('btn-toggle-ruler')?.addEventListener('click', () => {
      ed.toggleRuler();
    });

    pageWInput?.addEventListener('change', (e) => {
      const w = parseFloat(e.target.value) || 210;
      updateSize(w, ed.pageHeight, 'CUSTOM', "Пользовательский");
      ed.triggerRecompile();
    });

    pageHInput?.addEventListener('change', (e) => {
      const h = parseFloat(e.target.value) || 297;
      updateSize(ed.pageWidth, h, 'CUSTOM', "Пользовательский");
      ed.triggerRecompile();
    });

    document.getElementById('page-grid-type')?.addEventListener('change', (e) => {
      ed.setGridType(e.target.value);
    });

    document.getElementById('font-select')?.addEventListener('change', (e) => {
      ed.fontId = e.target.value;
      ed.triggerRecompile();
    });

    const fSize = document.getElementById('font-size');
    const fSizeVal = document.getElementById('font-size-val');
    fSize?.addEventListener('input', (e) => {
      fSizeVal.textContent = e.target.value;
      ed.fontSize = parseFloat(e.target.value);
      ed.triggerRecompile();
    });

    const lSpace = document.getElementById('line-spacing');
    const lSpaceVal = document.getElementById('line-spacing-val');
    lSpace?.addEventListener('input', (e) => {
      lSpaceVal.textContent = e.target.value;
      ed.lineSpacing = parseFloat(e.target.value);
      ed.triggerRecompile();
    });

    document.getElementById('chk-natural-typos')?.addEventListener('change', (e) => {
      ed.realism.natural_typos = e.target.checked;
      ed.triggerRecompile();
    });

    // Resizable Sidebar
    const sidebar = document.querySelector('.sidebar');
    const resizer = document.getElementById('sidebar-resizer');
    if (sidebar && resizer) {
      const savedWidth = localStorage.getItem('plotter_sidebar_width');
      if (savedWidth) {
        const parsed = parseInt(savedWidth, 10);
        if (parsed >= 240 && parsed <= 680) {
          sidebar.style.width = `${parsed}px`;
        }
      }

      let isResizingSidebar = false;
      resizer.addEventListener('mousedown', () => {
        isResizingSidebar = true;
        resizer.classList.add('resizing');
        document.body.style.cursor = 'col-resize';
        document.body.style.userSelect = 'none';
      });

      window.addEventListener('mousemove', (e) => {
        if (!isResizingSidebar) return;
        const newWidth = Math.max(250, Math.min(680, e.clientX));
        sidebar.style.width = `${newWidth}px`;
      });

      window.addEventListener('mouseup', () => {
        if (isResizingSidebar) {
          isResizingSidebar = false;
          resizer.classList.remove('resizing');
          document.body.style.cursor = '';
          document.body.style.userSelect = '';
          localStorage.setItem('plotter_sidebar_width', parseInt(sidebar.style.width, 10));
          ed.resizeCanvas();
        }
      });
    }

    // Zoom & Viewport Auto-fit
    document.getElementById('btn-zoom-in')?.addEventListener('click', () => {
      ed._userHasManuallyZoomed = true;
      ed.zoomFactor = Math.min(5, ed.zoomFactor + 0.15);
      ed.resizeCanvas();
      const btnFit = document.getElementById('btn-zoom-fit');
      if (btnFit) btnFit.textContent = `${Math.round(ed.zoomFactor * 100)}%`;
    });
    document.getElementById('btn-zoom-out')?.addEventListener('click', () => {
      ed._userHasManuallyZoomed = true;
      ed.zoomFactor = Math.max(0.15, ed.zoomFactor - 0.15);
      ed.resizeCanvas();
      const btnFit = document.getElementById('btn-zoom-fit');
      if (btnFit) btnFit.textContent = `${Math.round(ed.zoomFactor * 100)}%`;
    });
    document.getElementById('btn-zoom-fit')?.addEventListener('click', () => {
      ed._userHasManuallyZoomed = false;
      ed.fitToScreen();
    });

    // Smooth Ctrl+Wheel Zooming directly on canvas
    document.getElementById('canvas-viewport')?.addEventListener('wheel', (e) => {
      if (e.ctrlKey) {
        e.preventDefault();
        ed._userHasManuallyZoomed = true;
        const delta = e.deltaY < 0 ? 0.08 : -0.08;
        ed.zoomFactor = Math.max(0.15, Math.min(5, ed.zoomFactor + delta));
        ed.resizeCanvas();
        const btnFit = document.getElementById('btn-zoom-fit');
        if (btnFit) btnFit.textContent = `${Math.round(ed.zoomFactor * 100)}%`;
      }
    }, { passive: false });

    // Realism Controls
    const chkIndent = document.getElementById('chk-indent');
    const rngIndent = document.getElementById('rng-indent');
    const valIndent = document.getElementById('val-indent');
    const groupIndent = document.getElementById('group-indent-slider');

    chkIndent?.addEventListener('change', (e) => {
      if (groupIndent) groupIndent.style.display = e.target.checked ? 'block' : 'none';
      ed.realism.paragraph_indent = e.target.checked ? (parseFloat(rngIndent?.value) || 15.0) : 0.0;
      ed.triggerRecompile();
    });

    rngIndent?.addEventListener('input', (e) => {
      if (valIndent) valIndent.textContent = `${e.target.value} мм`;
      if (chkIndent && chkIndent.checked) {
        ed.realism.paragraph_indent = parseFloat(e.target.value) || 15.0;
        ed.triggerRecompile();
      }
    });

    document.getElementById('chk-hyphenation')?.addEventListener('change', (e) => {
      ed.realism.hyphenation = e.target.checked;
      ed.triggerRecompile();
    });

    const rngError = document.getElementById('rng-error-rate');
    const valError = document.getElementById('val-error-rate');
    rngError?.addEventListener('input', (e) => {
      const v = parseFloat(e.target.value) || 0.0;
      if (valError) valError.textContent = `${v.toFixed(1)}%`;
      ed.realism.error_rate = v / 100.0;
      ed.triggerRecompile();
    });

    document.getElementById('select-strikethrough-style')?.addEventListener('change', (e) => {
      ed.realism.strikethrough_style = e.target.value;
      ed.triggerRecompile();
    });

    document.getElementById('select-print-order')?.addEventListener('change', () => {
      ed.triggerRecompile();
    });

    // Document Upload (Word .docx, PDF, TXT)
    const triggerDocDialog = () => {
      let fileDoc = document.getElementById('file-doc-input');
      if (!fileDoc) {
        fileDoc = document.createElement('input');
        fileDoc.type = 'file';
        fileDoc.id = 'file-doc-input';
        fileDoc.style.display = 'none';
        document.body.appendChild(fileDoc);
      }
      fileDoc.accept = window.arcticImport?.accept || '.docx,.pdf,.txt,.md,.xlsx,.ods,.csv,.tsv,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain';
      fileDoc.value = '';
      fileDoc.onchange = (e) => {
        if (e.target.files && e.target.files[0]) {
          const file=e.target.files[0];
          if (window.arcticImport && !/\.txt$/i.test(file.name)) {
            window.arcticImport.receive(file);
          } else ed.uploadDocument(file);
        }
      };
      fileDoc.click();
    };

    document.getElementById('btn-upload-doc')?.addEventListener('click', triggerDocDialog);

    document.getElementById('btn-strikethrough-selection')?.addEventListener('click', () => {
      ed.strikethroughSelection();
    });
    document.getElementById('btn-strikethrough-sidebar')?.addEventListener('click', () => {
      ed.strikethroughSelection();
    });
    document.getElementById('btn-insert-sample')?.addEventListener('click', () => {
      this.insertSampleText();
    });
    document.getElementById('btn-clear-text')?.addEventListener('click', () => {
      if (!ed.text || !confirm('Очистить текст на всех страницах?')) return;
      ed.history?.push('Очистить текст');
      const input = document.getElementById('document-text-input');
      if (input) input.value = "";
      ed.text = "";
      if (ed.directInput) ed.directInput.value = "";
      ed.hideCaret();
      ed.updateTextStats();
      ed.triggerRecompile();
    });

    // Image Upload (Toolbar Button & Sidebar Drop Zone)
    const triggerImageDialog = () => {
      let fileImg = document.getElementById('file-image-input');
      if (!fileImg) {
        fileImg = document.createElement('input');
        fileImg.type = 'file';
        fileImg.id = 'file-image-input';
        fileImg.accept = 'image/*';
        fileImg.style.display = 'none';
        document.body.appendChild(fileImg);
      }
      fileImg.value = '';
      fileImg.onchange = (e) => {
        if (e.target.files && e.target.files[0]) {
          this.loadImageFile(e.target.files[0]);
        }
      };
      fileImg.click();
    };

    document.getElementById('btn-toolbar-add-image')?.addEventListener('click', (e) => {
      e.stopPropagation();
      triggerImageDialog();
    });

    // Canvas drop for docs (.docx, .pdf, .txt) & images
    const viewport = document.getElementById('canvas-viewport');
    viewport?.addEventListener('dragover', (e) => {
      e.preventDefault();
    });
    viewport?.addEventListener('drop', (e) => {
      if (e.defaultPrevented) return; // the sheet itself already handles drops
      e.preventDefault();
      if (e.dataTransfer.files && e.dataTransfer.files[0]) {
        const f = e.dataTransfer.files[0];
        const name = f.name.toLowerCase();
        if (/\.(docx|txt|pdf|xlsx|ods|csv|tsv)$/i.test(name)) {
          ed.uploadDocument(f);
        } else if (f.type.startsWith('image/')) {
          this.loadImageFile(f);
        }
      }
    });

    // Sidebar Image Drop Zone
    const dropZone = document.getElementById('image-drop-zone');
    dropZone?.addEventListener('click', (e) => {
      e.stopPropagation();
      triggerImageDialog();
    });
    
    dropZone?.addEventListener('dragover', (e) => {
      e.preventDefault();
      dropZone.classList.add('dragover');
    });
    dropZone?.addEventListener('dragleave', () => dropZone.classList.remove('dragover'));
    dropZone?.addEventListener('drop', (e) => {
      e.preventDefault();
      dropZone.classList.remove('dragover');
      if (e.dataTransfer.files && e.dataTransfer.files[0]) {
        this.loadImageFile(e.dataTransfer.files[0]);
      }
    });

    // Image Controls & Rendering Modes
    document.getElementById('img-render-mode')?.addEventListener('change', (e) => {
      const img = ed.getSelectedImage();
      if (img) {
        img.mode = e.target.value;
        ed.updateImageControlsUI(img);
        ed.triggerRecompile();
      }
    });
    document.getElementById('img-wrap-toggle')?.addEventListener('change', (e) => {
      const img = ed.getSelectedImage();
      if (img) { img.wrap = e.target.checked; ed.render(); ed.triggerRecompile(); }
    });
    document.getElementById('img-wrap-margin')?.addEventListener('input', (e) => {
      const img = ed.getSelectedImage();
      if (img) { img.wrap_margin = parseFloat(e.target.value) || 0; ed.render(); ed.triggerRecompile(); }
    });
    document.getElementById('img-hatch-spacing')?.addEventListener('input', (e) => {
      const img = ed.getSelectedImage();
      if (img) { img.hatch_spacing = parseFloat(e.target.value) || 1.2; ed.triggerRecompile(); }
    });
    document.getElementById('img-contrast')?.addEventListener('input', (e) => {
      const img = ed.getSelectedImage();
      const val = parseFloat(e.target.value);
      document.getElementById('img-contrast-val').textContent = val.toFixed(1);
      if (img) { img.contrast = val; ed.triggerRecompile(); }
    });
    document.getElementById('img-brightness')?.addEventListener('input', (e) => {
      const img = ed.getSelectedImage();
      const val = parseFloat(e.target.value);
      document.getElementById('img-brightness-val').textContent = val.toFixed(1);
      if (img) { img.brightness = val; ed.triggerRecompile(); }
    });
    document.getElementById('img-hatch-angle')?.addEventListener('input', (e) => {
      const img = ed.getSelectedImage();
      document.getElementById('img-angle-val').textContent = `${e.target.value}°`;
      if (img) { img.hatch_angle = parseFloat(e.target.value); ed.triggerRecompile(); }
    });
    document.getElementById('img-threshold')?.addEventListener('input', (e) => {
      const img = ed.getSelectedImage();
      document.getElementById('img-threshold-val').textContent = e.target.value;
      if (img) { img.threshold = parseInt(e.target.value); ed.triggerRecompile(); }
    });
    document.getElementById('img-min-detail')?.addEventListener('input', (e) => {
      const img = ed.getSelectedImage();
      const val = parseFloat(e.target.value);
      document.getElementById('img-min-detail-val').textContent = `${val.toFixed(1)}мм`;
      if (img) { img.min_detail = val; ed.triggerRecompile(); }
    });
    document.getElementById('img-smoothing')?.addEventListener('input', (e) => {
      const img = ed.getSelectedImage();
      const val = parseFloat(e.target.value);
      document.getElementById('img-smoothing-val').textContent = val.toFixed(2);
      if (img) { img.smoothing = val; ed.triggerRecompile(); }
    });
    document.getElementById('img-invert-toggle')?.addEventListener('change', (e) => {
      const img = ed.getSelectedImage();
      if (img) { img.invert = e.target.checked; ed.triggerRecompile(); }
    });
    document.getElementById('img-opacity')?.addEventListener('input', (e) => {
      const img = ed.getSelectedImage();
      const val = parseInt(e.target.value);
      document.getElementById('img-opacity-val').textContent = `${val}%`;
      if (img) { img.opacity = val; ed.render(); }
    });
    document.getElementById('btn-delete-image')?.addEventListener('click', () => {
      ed.deleteSelectedImage();
    });
    document.getElementById('btn-delete-all-images')?.addEventListener('click', () => {
      ed.deleteAllImages(true);
    });
    document.getElementById('btn-quick-delete-all-images')?.addEventListener('click', () => {
      ed.deleteAllImages(true);
    });
    document.getElementById('btn-clear-all')?.addEventListener('click', () => {
      ed.clearAll(true);
    });
  }

  _initQuickPenControls() {
    const zUpVal = document.getElementById('header-val-z-up');
    const zDownVal = document.getElementById('header-val-z-down');
    
    document.getElementById('btn-z-up-minus')?.addEventListener('click', () => {
      let v = Math.max(-5.0, parseFloat(zUpVal.textContent) - 0.5);
      zUpVal.textContent = v.toFixed(1);
      this.updatePenHeights();
    });
    document.getElementById('btn-z-up-plus')?.addEventListener('click', () => {
      let v = Math.min(20.0, parseFloat(zUpVal.textContent) + 0.5);
      zUpVal.textContent = v.toFixed(1);
      this.updatePenHeights();
    });
    document.getElementById('btn-z-down-minus')?.addEventListener('click', () => {
      let v = Math.max(0.0, parseFloat(zDownVal.textContent) - 0.5);
      zDownVal.textContent = v.toFixed(1);
      this.updatePenHeights();
    });
    document.getElementById('btn-z-down-plus')?.addEventListener('click', () => {
      let v = Math.min(25.0, parseFloat(zDownVal.textContent) + 0.5);
      zDownVal.textContent = v.toFixed(1);
      this.updatePenHeights();
    });

    document.getElementById('btn-header-test-down')?.addEventListener('click', async () => {
      const downZ = parseFloat(zDownVal.textContent);
      await this.controller.sendManual('pen', {action: 'down', down_z: downZ});
    });

    document.getElementById('btn-header-test-up')?.addEventListener('click', async () => {
      const upZ = parseFloat(zUpVal.textContent);
      await this.controller.sendManual('pen', {action: 'up', up_z: upZ});
    });
  }

  async updatePenHeights() {
    const upZ = parseFloat(document.getElementById('header-val-z-up').textContent);
    const downZ = parseFloat(document.getElementById('header-val-z-down').textContent);
    this.editor.triggerRecompile();
    await this.controller.sendManual('pen', {up_z: upZ, down_z: downZ});
  }

  _initModal() {
    const modal = document.getElementById('flip-page-modal');
    const continueBtn = document.getElementById('btn-modal-continue');
    const closeBtn = document.getElementById('btn-modal-close');
    
    closeBtn?.addEventListener('click', () => {
      if(this.nextPrintPage?.runStamp)window.arcticRun?.clear();
      this.nextPrintPage = null;
      modal.classList.add('hidden');
    });

    continueBtn?.addEventListener('click', async () => {
      const target = this.nextPrintPage;
      const v = this.visualizer;
      if (!target || target.link!==v?.link || modal.classList.contains('hidden') || v?.isStreaming || v?.cancelledByUser ||
          v?._startingPrint || v?._stoppingPrint || this.editor.documentId !== target.documentId ||
          target.page >= this.editor.totalPages) return;
      if(target.runStamp){
        try{await window.arcticRun.verify(target.page,target.runStamp);}
        catch(e){window.arcticRun.clear();this.nextPrintPage=null;modal.classList.add('hidden');alert(e.message);return;}
        if(this.nextPrintPage!==target||v.printRangeLocked||v.cancelledByUser)return;
      }
      this.nextPrintPage = null;
      modal.classList.add('hidden');
      await this.switchPrintPage(target.page);
      if(target.link!==v.link||this.editor.activePageIdx!==target.page||this.editor.documentId!==target.documentId)return;
      await v.startPrint();
    });
  }

  _initPrintPageControls() {
    document.getElementById('btn-print-prev-page')?.addEventListener('click', () => {
      if (this.editor && this.editor.activePageIdx > 0) {
        this.switchPrintPage(this.editor.activePageIdx - 1);
      }
    });

    document.getElementById('btn-print-next-page')?.addEventListener('click', () => {
      if (this.editor && this.editor.activePageIdx < this.editor.totalPages - 1) {
        this.switchPrintPage(this.editor.activePageIdx + 1);
      }
    });
  }

  updatePrintPageUI() {
    if (!this.editor) return;
    const locked = this.visualizer?.isStreaming || this.visualizer?._dispatchingPrint;
    const job = locked ? this.visualizer?.printJob : null;
    const cur = job?.page ?? this.editor.activePageIdx ?? 0;
    const total = Math.max(1, job?.total ?? this.editor.totalPages ?? 1);
    
    const label = document.getElementById('print-page-label');
    if (label) label.textContent = `Лист ${cur + 1} из ${total}`;

    const summaryTitle = document.getElementById('print-summary-title');
    if (summaryTitle) {
      summaryTitle.textContent = `Сводка задачи: Лист ${cur + 1} из ${total}`;
    }
    
    const btnPrev = document.getElementById('btn-print-prev-page');
    const btnNext = document.getElementById('btn-print-next-page');
    if (btnPrev) btnPrev.disabled = locked || cur <= 0;
    if (btnNext) btnNext.disabled = locked || cur >= total - 1;
    
    const chipsContainer = document.getElementById('print-page-chips');
    if (chipsContainer) {
      chipsContainer.innerHTML = '';
      for (let p = 0; p < total; p++) {
        const chip = document.createElement('button');
        chip.className = `print-page-chip ${p === cur ? 'active' : ''}`;
        chip.textContent = `Лист ${p + 1}`;
        chip.title = `Переключиться на печать листа ${p + 1}`;
        chip.disabled = Boolean(locked);
        chip.addEventListener('click', () => {
          this.switchPrintPage(p);
        });
        chipsContainer.appendChild(chip);
      }
    }
  }

  async switchPrintPage(pageIdx) {
    if (!this.editor || this.visualizer?.isStreaming || this.visualizer?._dispatchingPrint) return;
    if (pageIdx < 0 || pageIdx >= this.editor.totalPages) return;
    this.editor.setPage(pageIdx);
    if (this.visualizer) {
      this.visualizer.resetPrintRange();
      document.getElementById('print-interrupted-banner')?.classList.add('hidden');
    }
    this.updatePrintPageUI();
  }

  _initFormulaModal() {
    const modal = document.getElementById('formula-modal');
    if (!modal) return;

    const openBtns = [
      document.getElementById('btn-toolbar-add-formula')
    ];
    const closeBtn = document.getElementById('btn-close-formula-modal');
    const input = document.getElementById('formula-latex-input');
    const unicodeInput = document.getElementById('formula-unicode-input');
    const visualScreen = document.getElementById('pm-rendered-math');
    const previewBox = document.getElementById('formula-preview-box');
    const dimsLabel = document.getElementById('formula-preview-dims');
    const heightSelect = document.getElementById('formula-height-select');
    const strokeWidthSelect = document.getElementById('formula-stroke-width-select');
    const wrapToggle = document.getElementById('formula-wrap-toggle');
    const btnInsertText = document.getElementById('btn-insert-formula-text');
    const btnInsertBlock = document.getElementById('btn-insert-formula-block');

    let currentFormula = "x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}";
    let cursorPos = currentFormula.length;
    let debounceTimer = null;
    const frames = window.answerFrames;
    const feedback=document.createElement('output');
    feedback.id='formula-warning';
    feedback.className='af-alert';
    feedback.translate=false;
    feedback.setAttribute('aria-live','polite');
    previewBox?.after(feedback);
    const updateDecoration = frames.mount(unicodeInput?.closest('.formula-unicode-row'),()=>currentFormula,(next,key)=>{
      currentFormula=next;
      cursorPos=next.length-(key?1:0);
      updateAll();
    });

    const SUPER_ASCII = {'0':'⁰','1':'¹','2':'²','3':'³','4':'⁴','5':'⁵','6':'⁶','7':'⁷','8':'⁸','9':'⁹','n':'ⁿ','i':'ⁱ','x':'ˣ','y':'ʸ','+':'⁺','-':'⁻'};
    const SUB_ASCII   = {'0':'₀','1':'₁','2':'₂','3':'₃','4':'₄','5':'₅','6':'₆','7':'₇','8':'₈','9':'₉','a':'ₐ','e':'ₑ','i':'ᵢ','o':'ₒ','r':'ᵣ','u':'ᵤ','v':'ᵥ','x':'ₓ','+':'₊','-':'₋'};
    const SUPER_REVERSE = Object.fromEntries(Object.entries(SUPER_ASCII).map(([k,v]) => [v,k]));
    const SUB_REVERSE   = Object.fromEntries(Object.entries(SUB_ASCII).map(([k,v]) => [v,k]));

    const latexToUnicode = (str) => {
      if (!str) return "";
      let s = str.trim();
      while (s.startsWith('$') && s.endsWith('$') && s.length >= 2) s = s.substring(1, s.length - 1).trim();
      s = s.replace(/\\(left|right)\s*/g, '');

      const extractBraced = (text, idx) => {
        while (idx < text.length && /\s/.test(text[idx])) idx++;
        if (idx >= text.length || text[idx] !== '{') return ["", idx];
        let depth = 1, j = idx + 1, out = [];
        while (j < text.length && depth > 0) {
          if (text[j] === '{') depth++;
          else if (text[j] === '}') {
            depth--;
            if (depth === 0) return [out.join(''), j + 1];
          }
          if (depth > 0) out.push(text[j]);
          j++;
        }
        return [out.join(''), j];
      };

      while (s.includes('\\frac')) {
        const idx = s.indexOf('\\frac');
        const p1 = s.substring(0, idx);
        let after = idx + 5;
        const [numRaw, a1] = extractBraced(s, after);
        const [denRaw, a2] = extractBraced(s, a1);
        const numU = latexToUnicode(numRaw);
        const denU = latexToUnicode(denRaw);
        const numS = (numU.includes(' ') || numU.includes('+') || numU.includes('-')) ? `(${numU})` : numU;
        const denS = (denU.includes(' ') || denU.includes('+') || denU.includes('-')) ? `(${denU})` : denU;
        s = p1 + `${numS} / ${denS}` + s.substring(a2);
      }

      while (s.includes('\\sqrt')) {
        const idx = s.indexOf('\\sqrt');
        const p1 = s.substring(0, idx);
        let after = idx + 5;
        let deg = "";
        while (after < s.length && /\s/.test(s[after])) after++;
        if (after < s.length && s[after] === '[') {
          const cb = s.indexOf(']', after);
          if (cb !== -1) {
            deg = s.substring(after + 1, cb);
            after = cb + 1;
          }
        }
        const [innerRaw, a1] = extractBraced(s, after);
        const innerU = latexToUnicode(innerRaw);
        if (deg) {
          const degU = deg.split('').map(c => SUPER_ASCII[c] || c).join('');
          s = p1 + `${degU}√(${innerU})` + s.substring(a1);
        } else {
          s = p1 + `√(${innerU})` + s.substring(a1);
        }
      }

      s = s.replace(/\^\{([^{}]+)\}/g, (m, v) => v.split('').map(c => SUPER_ASCII[c] || c).join(''));
      s = s.replace(/\^([0-9nixy+-])/g, (m, c) => SUPER_ASCII[c] || c);
      s = s.replace(/_\{([^{}]+)\}/g, (m, v) => v.split('').map(c => SUB_ASCII[c] || c).join(''));
      s = s.replace(/_([0-9aeioruvx+-])/g, (m, c) => SUB_ASCII[c] || c);

      const syms = {
        '\\pm': '±', '\\times': '×', '\\cdot': '·', '\\div': '÷',
        '\\le': '≤', '\\leq': '≤', '\\ge': '≥', '\\geq': '≥',
        '\\neq': '≠', '\\approx': '≈', '\\infty': '∞', '\\partial': '∂',
        '\\int': '∫', '\\sum': '∑', '\\prod': '∏',
        '\\alpha': 'α', '\\beta': 'β', '\\gamma': 'γ', '\\delta': 'δ', '\\epsilon': 'ε',
        '\\theta': 'θ', '\\lambda': 'λ', '\\mu': 'μ', '\\pi': 'π', '\\rho': 'ρ',
        '\\sigma': 'σ', '\\tau': 'τ', '\\phi': 'φ', '\\psi': 'ψ', '\\omega': 'ω',
        '\\Sigma': 'Σ', '\\Gamma': 'Γ', '\\Delta': 'Δ', '\\Theta': 'Θ', '\\Lambda': 'Λ',
        '\\Pi': 'Π', '\\Phi': 'Φ', '\\Omega': 'Ω'
      };
      for (const [k, v] of Object.entries(syms)) {
        s = s.split(k).join(v);
      }
      s = s.replace(/\\(sin|cos|tan|cot|ln|log|lim|exp)(?![a-zA-Z])/g, '$1');
      s = s.replace(/\\text\{([^}]+)\}/g, '$1');
      s = s.replace(/\{([^{}]+)\}/g, '$1');
      s = s.replace(/\s+/g, ' ').trim();
      return s;
    };

    const unicodeToLatex = (str) => {
      if (!str) return "";
      let s = str.trim();
      while (s.startsWith('$') && s.endsWith('$') && s.length >= 2) s = s.substring(1, s.length - 1).trim();

      const vulgar = {'½': '\\frac{1}{2}', '⅓': '\\frac{1}{3}', '¼': '\\frac{1}{4}', '¾': '\\frac{3}{4}', '⅔': '\\frac{2}{3}'};
      for (const [vf, ltx] of Object.entries(vulgar)) {
        s = s.split(vf).join(ltx);
      }

      s = s.replace(/√\(([^)]+)\)/g, (m, inner) => `\\sqrt{${unicodeToLatex(inner)}}`);
      s = s.replace(/√\{([^}]+)\}/g, (m, inner) => `\\sqrt{${unicodeToLatex(inner)}}`);
      s = s.replace(/√([a-zA-Z0-9]+)/g, (m, inner) => `\\sqrt{${inner}}`);
      s = s.replace(/([⁰¹²³⁴⁵⁶⁷⁸⁹ⁿ]+)√\(([^)]+)\)/g, (m, deg, inner) => {
        const d = deg.split('').map(c => SUPER_REVERSE[c] || c).join('');
        return `\\sqrt[${d}]{${unicodeToLatex(inner)}}`;
      });
      s = s.replace(/∛\(([^)]+)\)/g, (m, inner) => `\\sqrt[3]{${unicodeToLatex(inner)}}`);
      s = s.replace(/∜\(([^)]+)\)/g, (m, inner) => `\\sqrt[4]{${unicodeToLatex(inner)}}`);

      const fracParen = /\(([^()]+)\)\s*\/\s*\(([^()]+)\)/;
      while (fracParen.test(s)) {
        s = s.replace(fracParen, (m, n, d) => `\\frac{${unicodeToLatex(n)}}{${unicodeToLatex(d)}}`);
      }

      s = s.replace(/[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿⁱˣʸ]+/g, (m) => `^{${m.split('').map(c => SUPER_REVERSE[c] || c).join('')}}`);
      s = s.replace(/[₀₁₂₃₄₅₆₇₈₉₊₋ₐₑᵢₒᵣᵤᵥₓ]+/g, (m) => `_{${m.split('').map(c => SUB_REVERSE[c] || c).join('')}}`);

      const syms = {
        '±': '\\pm ', '×': '\\times ', '·': '\\cdot ', '÷': '\\div ',
        '≤': '\\le ', '≥': '\\ge ', '≠': '\\neq ', '≈': '\\approx ',
        '∞': '\\infty ', '∂': '\\partial ', '∫': '\\int ', '∑': '\\sum ', '∏': '\\prod ',
        'α': '\\alpha ', 'β': '\\beta ', 'γ': '\\gamma ', 'δ': '\\delta ', 'ε': '\\epsilon ',
        'θ': '\\theta ', 'λ': '\\lambda ', 'μ': '\\mu ', 'π': '\\pi ', 'ρ': '\\rho ',
        'σ': '\\sigma ', 'τ': '\\tau ', 'φ': '\\phi ', 'ψ': '\\psi ', 'ω': '\\omega ',
        'Σ': '\\Sigma ', 'Γ': '\\Gamma ', 'Δ': '\\Delta ', 'Θ': '\\Theta ', 'Λ': '\\Lambda ',
        'П': '\\Pi ', 'Φ': '\\Phi ', 'Ω': '\\Omega '
      };
      for (const [k, v] of Object.entries(syms)) {
        s = s.split(k).join(v);
      }
      return s.trim();
    };

    // Tab switching
    const tabBtns = document.querySelectorAll('.formula-tab-switcher .tab-btn');
    const tabPanels = {
      photomath: document.getElementById('tab-panel-photomath'),
      presets: document.getElementById('tab-panel-presets'),
      latex: document.getElementById('tab-panel-latex')
    };

    tabBtns.forEach(btn => {
      btn.addEventListener('click', () => {
        const tabKey = btn.getAttribute('data-tab');
        if (tabKey === 'sketch') {
          this._sketchReturnToFormula = true;
          const backButton = document.getElementById('btn-back-to-formula'); if (backButton) backButton.hidden = false;
          modal.classList.add('hidden');
          const sketchModal = document.getElementById('sketch-modal');
          if (sketchModal) {
            sketchModal.classList.remove('hidden');
            if (window._sketchRedraw) window._sketchRedraw();
          }
          return;
        }

        tabBtns.forEach(b => b.classList.toggle('active', b === btn));
        Object.keys(tabPanels).forEach(k => {
          if (tabPanels[k]) {
            tabPanels[k].classList.toggle('hidden', k !== tabKey);
            tabPanels[k].classList.toggle('active', k === tabKey);
          }
        });
        if (tabKey === 'latex' && input) {
          input.value = currentFormula;
          input.focus();
        }
      });
    });

    // Helper: Convert LaTeX string into friendly formatted Photomath HTML display
    const renderVisualMath = (latex) => {
      updateDecoration();
      if (!visualScreen) return;
      if (!latex || !latex.trim()) {
        visualScreen.innerHTML = '<span class="pm-placeholder">Нажимайте кнопки ниже, чтобы собрать формулу...</span><span class="pm-cursor"></span>';
        return;
      }

      const literal = document.createElement('span');
      const wrapper=frames.read(latex);
      if(window.formulaPalette?.display(visualScreen,latex))return;
      literal.textContent = wrapper.body;
      let html = literal.innerHTML;

      // Handle nested or simple fractions: \frac{A}{B}
      const fracRegex = /\\frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}/g;
      let prevHtml = "";
      while (prevHtml !== html) {
        prevHtml = html;
        html = html.replace(fracRegex, (m, num, den) => {
          return `<span class="pm-vis-frac"><span class="pm-vis-num">${num}</span><span class="pm-vis-bar"></span><span class="pm-vis-den">${den}</span></span>`;
        });
      }

      // Handle nth roots: \sqrt[n]{A}
      html = html.replace(/\\sqrt\s*\[(.*?)\]\s*\{([^{}]+)\}/g, (m, root, rad) => {
        return `<span class="pm-vis-sqrt"><sup>${root}</sup>√<span class="pm-vis-radicand">${rad}</span></span>`;
      });

      // Handle square roots: \sqrt{A}
      html = html.replace(/\\sqrt\s*\{([^{}]+)\}/g, (m, rad) => {
        return `<span class="pm-vis-sqrt">√<span class="pm-vis-radicand">${rad}</span></span>`;
      });

      // Handle powers: ^{expr} or ^2
      html = html.replace(/\^\{([^{}]+)\}/g, `<span class="pm-vis-sup">$1</span>`);
      html = html.replace(/\^([0-9a-zA-Z])/g, `<span class="pm-vis-sup">$1</span>`);

      // Handle subscripts: _{expr} or _1
      html = html.replace(/_\{([^{}]+)\}/g, `<span class="pm-vis-sub">$1</span>`);
      html = html.replace(/_([0-9a-zA-Z])/g, `<span class="pm-vis-sub">$1</span>`);

      // Handle standard math symbols & Greek letters
      const symbolMap = {
        '\\cdot': ' · ',
        '\\times': ' × ',
        '\\pm': ' ± ',
        '\\neq': ' ≠ ',
        '\\approx': ' ≈ ',
        '\\le': ' ≤ ',
        '\\ge': ' ≥ ',
        '\\infty': ' ∞ ',
        '\\pi': 'π',
        '\\alpha': 'α',
        '\\beta': 'β',
        '\\gamma': 'γ',
        '\\delta': 'δ',
        '\\Delta': 'Δ',
        '\\lambda': 'λ',
        '\\mu': 'μ',
        '\\sigma': 'σ',
        '\\Sigma': 'Σ',
        '\\theta': 'θ',
        '\\omega': 'ω',
        '\\Omega': 'Ω',
        '\\int': '∫',
        '\\sum': '∑',
        '\\lim': 'lim',
        '\\sin': 'sin',
        '\\cos': 'cos',
        '\\tan': 'tg',
        '\\ctg': 'ctg',
        '\\ln': 'ln',
        '\\log': 'log',
        '\\left(': '(',
        '\\right)': ')',
        '\\left[': '[',
        '\\right]': ']',
        '\\left|': '|',
        '\\right|': '|'
      };

      for (const [tex, sym] of Object.entries(symbolMap)) {
        html = html.split(tex).join(sym);
      }

      // Clean remaining stray backslashes for simple word macros
      html = html.replace(/\\([a-zA-Z]+)/g, '$1');

      if(wrapper.key)html='<span class="af-'+wrapper.key+'">'+html+'</span>';
      visualScreen.innerHTML = html + '<span class="pm-cursor"></span>';
    };

    // Live Ink Preview from backend vector generator
    let previewRevision=0;
    const requestPreview = delay => {
      if(!previewBox)return;
      clearTimeout(debounceTimer);
      previewBox.setAttribute('aria-busy','true');
      feedback.textContent='';
      const rev=++previewRevision;
      if(dimsLabel)dimsLabel.textContent='…';
      debounceTimer=setTimeout(()=>renderInkPreview(rev),delay);
    };
    const renderInkPreview = async (rev) => {
      if (!previewBox) return;
      if (!currentFormula || !currentFormula.trim()) {
        previewBox.removeAttribute('aria-busy');
        previewBox.innerHTML = '<div style="color: var(--text-muted); font-size: 13px;">Введите формулу для предпросмотра</div>';
        if (dimsLabel) dimsLabel.textContent = 'Ширина: -- • Высота: --';
        return;
      }
      const h = parseFloat(heightSelect?.value || 12.0);
      const strokeW = parseFloat(strokeWidthSelect?.value || 0.35);
      try {
        const fontId = this.editor?.fontId || document.getElementById('font-select')?.value || 'default';
        const res = await fetch('/api/render-formula', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ latex: currentFormula, height: h, stroke_width: strokeW, font_id: fontId, with_svg: true })
        });
        const data = await res.json();
        if(rev!==previewRevision)return;
        feedback.textContent=window.formulaPalette?.warning(data.warnings)||'';
        if (data.success && data.svg) {
          showVectorPreview(previewBox, data.svg, 'Предпросмотр формулы');
          if (dimsLabel) {
            const en=document.documentElement.lang==='en';
            const fmt=n=>Number(n).toLocaleString(en?'en':'ru',{maximumFractionDigits:2});
            const unit=en?' mm':' мм';
            const wLabel = data.stroke_width_mm || strokeW;
            dimsLabel.textContent=fmt(data.width_mm)+' × '+fmt(data.height_mm)+unit+' · '+
              (en?'line ':'линия ')+fmt(wLabel)+unit+' · '+(en?'strokes ':'штрихов ')+data.stroke_count;
          }
        } else {
          if(dimsLabel)dimsLabel.textContent='';
          showPreviewError(previewBox, data.error || 'Ошибка в формуле');
        }
      } catch (e) {
        if(rev!==previewRevision)return;
        if(dimsLabel)dimsLabel.textContent='';
        showPreviewError(previewBox, e);
      } finally {
        if(rev===previewRevision)previewBox.removeAttribute('aria-busy');
      }
    };

    const showLinearFormula = () => {
      if(!unicodeInput)return;
      const bare=frames.read(currentFormula).body;
      const grid=window.formulaPalette?.unpack(bare);
      const literal=window.formulaPalette?.structured(bare);
      unicodeInput.dataset.structure=grid?.kind||'';
      unicodeInput.dataset.raw=literal?'1':'';
      unicodeInput.value=grid?grid.cells.map(row=>row.join(' & ')).join(' \\\\ '):
        literal?bare:latexToUnicode(bare);
      unicodeInput.title=grid?(document.documentElement.lang==='en'?'Use & for columns, \\\\ for rows.':'Разделитель столбцов &, разделитель строк \\\\.'):'';
    };
    const updateAll = () => {
      renderVisualMath(currentFormula);
      if (input) input.value = currentFormula;
      showLinearFormula();
      requestPreview(110);
    };

    // Live sync for Unicode Input
    unicodeInput?.addEventListener('input', (e) => {
      const uVal = e.target.value;
      const key=frames.read(currentFormula).key;
      const kind=unicodeInput.dataset.structure;
      const raw=kind&&uVal.trim()?'\\begin{'+kind+'}'+uVal+'\\end{'+kind+'}':
        unicodeInput.dataset.raw?uVal:unicodeToLatex(uVal);
      if(!uVal.trim()){unicodeInput.dataset.structure='';unicodeInput.dataset.raw='';}
      currentFormula = frames.apply(key,raw);
      cursorPos = currentFormula.length-(key?1:0);
      renderVisualMath(currentFormula);
      if (input) input.value = currentFormula;
      requestPreview(110);
    });

    // Insert token helper
    const insertToken = (token) => {
      const before = currentFormula.substring(0, cursorPos);
      const after = currentFormula.substring(cursorPos);
      currentFormula = before + token + after;
      cursorPos += token.length;
      updateAll();
    };

    // Photomath Keypad button click handlers
    document.querySelectorAll('.pm-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        const action = btn.getAttribute('data-action');
        const token = btn.getAttribute('data-token');

        if (action) {
          if (action === 'fraction') {
            const before = currentFormula.substring(0, cursorPos).trim();
            const after = currentFormula.substring(cursorPos).trim();
            const lastTokenMatch = before.match(/([a-zA-Z0-9\)]+)$/);
            if (lastTokenMatch) {
              const prevTerm = lastTokenMatch[1];
              const restBefore = before.substring(0, before.length - prevTerm.length);
              currentFormula = restBefore + `\\frac{${prevTerm}}{}` + after;
              cursorPos = currentFormula.length - after.length - 1; // inside denominator
            } else {
              currentFormula = before + `\\frac{}{}` + after;
              cursorPos = currentFormula.length - after.length - 3; // inside numerator
            }
          } else if (action === 'sqrt') {
            insertToken('\\sqrt{}');
            cursorPos -= 1;
          } else if (action === 'nroot') {
            insertToken('\\sqrt[n]{}');
            cursorPos -= 1;
          } else if (action === 'square') {
            insertToken('^{2}');
          } else if (action === 'power') {
            insertToken('^{}');
            cursorPos -= 1;
          } else if (action === 'subscript') {
            insertToken('_{}');
            cursorPos -= 1;
          } else if (action === 'parens') {
            insertToken('\\left( \\right)');
            cursorPos -= 8;
          } else if (action === 'abs') {
            insertToken('\\left| \\right|');
            cursorPos -= 8;
          } else if (action === 'integral') {
            insertToken('\\int ');
          } else if (action === 'sum') {
            insertToken('\\sum ');
          } else if (action === 'divide') {
            insertToken(' / ');
          }
          updateAll();
          return;
        }

        if (token) {
          insertToken(token);
        }
      });
    });

    // Control buttons: Clear (AC), Backspace (⌫), Cursor left/right
    document.getElementById('btn-pm-clear-all')?.addEventListener('click', () => {
      currentFormula = "";
      cursorPos = 0;
      updateAll();
    });

    document.getElementById('btn-pm-backspace')?.addEventListener('click', () => {
      if (cursorPos > 0) {
        const before = currentFormula.substring(0, cursorPos);
        const after = currentFormula.substring(cursorPos);
        const macroMatch = before.match(/(\\[a-zA-Z]+|\^\{|\_\{|\s*\+\s*|\s*\-\s*|\s*\=\s*)$/);
        if (macroMatch) {
          currentFormula = before.substring(0, before.length - macroMatch[1].length) + after;
          cursorPos -= macroMatch[1].length;
        } else {
          currentFormula = before.slice(0, -1) + after;
          cursorPos = Math.max(0, cursorPos - 1);
        }
        updateAll();
      }
    });

    document.getElementById('btn-pm-cursor-left')?.addEventListener('click', () => {
      cursorPos = Math.max(0, cursorPos - 1);
      renderVisualMath(currentFormula);
    });

    document.getElementById('btn-pm-cursor-right')?.addEventListener('click', () => {
      cursorPos = Math.min(currentFormula.length, cursorPos + 1);
      renderVisualMath(currentFormula);
    });

    // Textbook Preset Cards click
    document.querySelectorAll('.pm-preset-card').forEach(card => {
      card.addEventListener('click', () => {
        const tex = card.getAttribute('data-latex');
        if (tex) {
          currentFormula = tex;
          cursorPos = currentFormula.length;
          updateAll();
          document.getElementById('tab-btn-pm')?.click();
        }
      });
    });

    // Raw LaTeX textarea sync
    input?.addEventListener('input', () => {
      currentFormula = input.value;
      cursorPos = input.selectionStart ?? currentFormula.length;
      showLinearFormula();
      renderVisualMath(currentFormula);
      requestPreview(110);
    });

    heightSelect?.addEventListener('change', () => {
      requestPreview(45);
    });

    strokeWidthSelect?.addEventListener('change', () => {
      requestPreview(45);
    });

    let restoreFocus=null;
    modal.addEventListener('keydown',e=>{
      if(e.key==='Escape'){
        e.preventDefault();
        closeBtn.click();
      }
      if(e.key!=='Tab')return;
      const list=[...modal.querySelectorAll('button,input,textarea,select')].filter(n=>n.getClientRects().length&&!n.disabled);
      if(!list.length)return;
      const pos=list.indexOf(document.activeElement);
      if(pos===-1||(e.shiftKey?pos===0:pos===list.length-1)){
        e.preventDefault();list[e.shiftKey?list.length-1:0].focus();
      }
    });
    openBtns.forEach(btn => {
      btn?.addEventListener('click', () => {
        restoreFocus=document.activeElement;
        modal.classList.remove('hidden');
        if (!currentFormula.trim()) {
          currentFormula = "x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}";
        }
        cursorPos = currentFormula.length-(frames.read(currentFormula).key?1:0);
        updateAll();
        modal.querySelector('.modal-formula-body').scrollTop=0;
        unicodeInput?.focus({preventScroll:true});
      });
    });

    closeBtn?.addEventListener('click', () => {
      modal.classList.add('hidden');
      restoreFocus?.focus?.({preventScroll:true});
    });

    modal.addEventListener('click', (e) => {
      if (e.target === modal) closeBtn.click();
    });

    // Insert into lecture text as $$...$$
    btnInsertText?.addEventListener('click', () => {
      const latex = currentFormula.trim();
      if (!latex) return;
      const ta = this.editor.textInput || document.getElementById('document-text-input');
      if (ta) {
        let start = (this.editor.caretIndex !== null && this.editor.caretIndex !== undefined) 
          ? this.editor.caretIndex 
          : (ta.selectionStart || ta.value.length);
        let end = (this.editor.caretIndex !== null && this.editor.caretIndex !== undefined) 
          ? this.editor.caretIndex 
          : (ta.selectionEnd || ta.value.length);
        const before = ta.value.substring(0, start);
        const after = ta.value.substring(end);
        const insertSnippet = btnInsertText.dataset.display === 'yes'
          ? (before && !before.endsWith('\n')?'\n':'')+'$$'+latex+'$$'+(after.startsWith('\n')?'':'\n')
          : '$'+latex+'$';
        this.editor.history.pushText();
        ta.value = before + insertSnippet + after;
        this.editor.text = ta.value;
        this.editor.caretIndex = start + insertSnippet.length;
        if (this.editor.directInput) this.editor.directInput.value = ta.value;
        this.editor.updateTextStats();
        this.editor.triggerRecompile();
      }
      modal.classList.add('hidden');
    });

    document.getElementById('btn-insert-formula-display')?.addEventListener('click', () => {
      btnInsertText.dataset.display = 'yes'; btnInsertText.click(); delete btnInsertText.dataset.display;
    });
    // Insert as movable/resizable block on sheet
    btnInsertBlock?.addEventListener('click', () => {
      const latex = currentFormula.trim();
      if (!latex) return;
      const h = parseFloat(heightSelect?.value || 12.0);
      const strokeW = parseFloat(strokeWidthSelect?.value || 0.35);
      const wrap = wrapToggle ? wrapToggle.checked : true;
      this.editor.addFormula(latex, h, undefined, undefined, wrap, strokeW);
      modal.classList.add('hidden');
    });

  }

  _initGraphModal() {
    const modal = document.getElementById('graph-modal');
    if (!modal) return;

    const openBtn = document.getElementById('btn-toolbar-add-graph');
    const closeBtn = document.getElementById('btn-close-graph-modal');
    const cancelBtn = document.getElementById('btn-cancel-graph-modal');
    const insertBtn = document.getElementById('btn-insert-graph-block');

    const presetSelect = document.getElementById('graph-preset-select');
    const exprInput = document.getElementById('graph-expr-input');
    const xminInput = document.getElementById('graph-xmin');
    const xmaxInput = document.getElementById('graph-xmax');
    const wInput = document.getElementById('graph-w');
    const hInput = document.getElementById('graph-h');

    const optAxes = document.getElementById('graph-opt-axes');
    const optTicks = document.getElementById('graph-opt-ticks');
    const optArrows = document.getElementById('graph-opt-arrows');
    const optLabels = document.getElementById('graph-opt-labels');
    const optWrap = document.getElementById('graph-opt-wrap');

    const previewBox = document.getElementById('graph-preview-box');
    const statsLabel = document.getElementById('graph-preview-stats');

    const graphPresets = {
      sin: { expr: "sin(x)", xmin: -6.28, xmax: 6.28, w: 65, h: 45 },
      parabola: { expr: "x^2 - 2", xmin: -3.0, xmax: 3.0, w: 60, h: 45 },
      cubic: { expr: "x^3 - 3*x", xmin: -2.5, xmax: 2.5, w: 60, h: 45 },
      hyperbola: { expr: "1/x", xmin: -4.0, xmax: 4.0, w: 60, h: 45 },
      gaussian: { expr: "exp(-x^2)", xmin: -3.0, xmax: 3.0, w: 60, h: 40 },
      damped: { expr: "exp(-0.3*x)*cos(3*x)", xmin: 0.0, xmax: 12.0, w: 70, h: 45 },
      abs_poly: { expr: "abs(x^2 - 4)", xmin: -4.0, xmax: 4.0, w: 60, h: 45 },
      tan: { expr: "tan(x)", xmin: -3.5, xmax: 3.5, w: 60, h: 45 },
      log: { expr: "ln(x)", xmin: 0.1, xmax: 6.0, w: 60, h: 45 }
    };

    let debounceTimer = null;

    const renderGraphPreview = async () => {
      if (!exprInput || !previewBox) return;
      const expr = exprInput.value.trim();
      if (!expr) {
        previewBox.innerHTML = '<div style="color: var(--text-muted); font-size: 13px;">Введите выражение функции</div>';
        return;
      }
      const xmin = parseFloat(xminInput?.value || -5.0);
      const xmax = parseFloat(xmaxInput?.value || 5.0);
      const w = parseFloat(wInput?.value || 65.0);
      const h = parseFloat(hInput?.value || 45.0);

      try {
        const fontId = document.getElementById('font-select')?.value || 'default';
        const res = await fetch('/api/render-graph', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            expr: expr,
            x_min: xmin,
            x_max: xmax,
            width_mm: w,
            height_mm: h,
            show_axes: !!optAxes?.checked,
            show_ticks: !!optTicks?.checked,
            show_arrows: !!optArrows?.checked,
            show_labels: !!optLabels?.checked,
            font_id: fontId
          })
        });
        const data = await res.json();
        if (data.success && data.svg) {
          showVectorPreview(previewBox, data.svg, 'Предпросмотр графика');
          if (statsLabel) {
            statsLabel.textContent = `Ширина: ${data.width_mm} мм • Высота: ${data.height_mm} мм • Штрихов: ${data.stroke_count} • Точек: ${data.point_count}`;
          }
        } else {
          showPreviewError(previewBox, data.error || 'Ошибка построения графика');
        }
      } catch (e) {
        showPreviewError(previewBox, e);
      }
    };

    const triggerPreview = () => {
      if (debounceTimer) clearTimeout(debounceTimer);
      debounceTimer = setTimeout(renderGraphPreview, 160);
    };

    presetSelect?.addEventListener('change', () => {
      const key = presetSelect.value;
      if (graphPresets[key]) {
        const p = graphPresets[key];
        if (exprInput) exprInput.value = p.expr;
        if (xminInput) xminInput.value = p.xmin;
        if (xmaxInput) xmaxInput.value = p.xmax;
        if (wInput) wInput.value = p.w;
        if (hInput) hInput.value = p.h;
        triggerPreview();
      }
    });

    [exprInput, xminInput, xmaxInput, wInput, hInput].forEach(el => {
      el?.addEventListener('input', triggerPreview);
    });
    [optAxes, optTicks, optArrows, optLabels, optWrap].forEach(el => {
      el?.addEventListener('change', triggerPreview);
    });

    openBtn?.addEventListener('click', () => {
      modal.classList.remove('hidden');
      triggerPreview();
    });

    [closeBtn, cancelBtn].forEach(b => {
      b?.addEventListener('click', () => modal.classList.add('hidden'));
    });

    modal.addEventListener('click', (e) => {
      if (e.target === modal) modal.classList.add('hidden');
    });

    insertBtn?.addEventListener('click', () => {
      const expr = exprInput?.value.trim();
      if (!expr) return;
      const xmin = parseFloat(xminInput?.value || -5.0);
      const xmax = parseFloat(xmaxInput?.value || 5.0);
      const w = parseFloat(wInput?.value || 65.0);
      const h = parseFloat(hInput?.value || 45.0);
      const showAxes = !!optAxes?.checked;
      const showTicks = !!optTicks?.checked;
      const showArrows = !!optArrows?.checked;
      const showLabels = !!optLabels?.checked;
      const wrap = !!optWrap?.checked;

      this.editor.addGraph(
        expr, w, h, undefined, undefined,
        xmin, xmax, null, null,
        showAxes, false, showTicks, showArrows, showLabels, wrap
      );
      modal.classList.add('hidden');
    });
  }

  _initSketchModal() {
    const modal = document.getElementById('sketch-modal');
    const openBtn = document.getElementById('btn-toolbar-draw-sketch');
    const closeBtn = document.getElementById('btn-close-sketch-modal');
    const cancelBtn = document.getElementById('btn-cancel-sketch');
    const insertBtn = document.getElementById('btn-insert-sketch-canvas');
    const canvas = document.getElementById('sketch-canvas');
    const boardWrapper = document.getElementById('sketch-board-wrapper');
    if (!modal || !canvas) return;

    const ctx = canvas.getContext('2d');
    let currentTool = 'pen';
    let currentSize = 2.5;
    let currentColor = '#1e3a8a';
    let isDrawing = false;
    let strokes = [];
    let undoStack = [];
    let currentStroke = null;

    const resizeSketchCanvas = () => {
      const rect = boardWrapper.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      canvas.width = Math.round(rect.width * dpr);
      canvas.height = Math.round(rect.height * dpr);
      canvas.style.width = `${rect.width}px`;
      canvas.style.height = `${rect.height}px`;
      redraw();
    };

    const redraw = () => {
      const dpr = window.devicePixelRatio || 1;
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.scale(dpr, dpr);

      for (const st of strokes) {
        if (!st || !st.points || st.points.length < 1) continue;
        ctx.save();
        ctx.strokeStyle = st.color || '#1e3a8a';
        ctx.lineWidth = st.size || 2.5;
        ctx.lineCap = 'round';
        ctx.lineJoin = 'round';
        ctx.beginPath();
        const pts = st.points;
        ctx.moveTo(pts[0][0], pts[0][1]);
        for (let i = 1; i < pts.length; i++) {
          ctx.lineTo(pts[i][0], pts[i][1]);
        }
        ctx.stroke();
        ctx.restore();
      }

      updateStats();
    };

    window._sketchRedraw = () => {
      setTimeout(resizeSketchCanvas, 50);
    };

    const updateStats = () => {
      const countEl = document.getElementById('sketch-strokes-count');
      const dimsEl = document.getElementById('sketch-dims-label');
      const targetW = parseFloat(document.getElementById('sketch-target-width')?.value || 45);

      if (countEl) countEl.textContent = `Штрихов: ${strokes.length}`;

      if (strokes.length === 0) {
        if (dimsEl) dimsEl.textContent = `На листе: ${targetW.toFixed(1)} × -- мм`;
        return;
      }

      let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
      for (const st of strokes) {
        for (const pt of st.points) {
          if (pt[0] < minX) minX = pt[0];
          if (pt[0] > maxX) maxX = pt[0];
          if (pt[1] < minY) minY = pt[1];
          if (pt[1] > maxY) maxY = pt[1];
        }
      }
      const rawW = Math.max(1, maxX - minX);
      const rawH = Math.max(1, maxY - minY);
      const targetH = Math.max(5, (targetW * (rawH / rawW)));

      if (dimsEl) dimsEl.textContent = `На листе: ${targetW.toFixed(1)} × ${targetH.toFixed(1)} мм`;
    };

    const pushUndo = () => {
      undoStack.push(JSON.parse(JSON.stringify(strokes)));
      if (undoStack.length > 30) undoStack.shift();
    };

    document.getElementById('btn-sketch-pen')?.addEventListener('click', (e) => {
      currentTool = 'pen';
      document.querySelectorAll('.btn-sketch-tool').forEach(b => b.classList.remove('active'));
      e.currentTarget.classList.add('active');
    });
    document.getElementById('btn-sketch-eraser')?.addEventListener('click', (e) => {
      currentTool = 'eraser';
      document.querySelectorAll('.btn-sketch-tool').forEach(b => b.classList.remove('active'));
      e.currentTarget.classList.add('active');
    });

    document.querySelectorAll('.btn-sketch-size').forEach(btn => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('.btn-sketch-size').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        currentSize = parseFloat(btn.getAttribute('data-size') || 2.5);
      });
    });

    document.querySelectorAll('.btn-sketch-color').forEach(btn => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('.btn-sketch-color').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        currentColor = btn.getAttribute('data-color') || '#1e3a8a';
      });
    });

    document.querySelectorAll('.btn-sketch-bg').forEach(btn => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('.btn-sketch-bg').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        const bg = btn.getAttribute('data-bg') || 'grid';
        boardWrapper.classList.remove('bg-grid', 'bg-lines', 'bg-blank');
        boardWrapper.classList.add(`bg-${bg}`);
      });
    });

    document.getElementById('btn-sketch-undo')?.addEventListener('click', () => {
      if (undoStack.length > 0) {
        strokes = undoStack.pop();
        redraw();
      }
    });

    document.getElementById('btn-sketch-clear')?.addEventListener('click', () => {
      if (strokes.length > 0) {
        pushUndo();
        strokes = [];
        redraw();
      }
    });

    document.getElementById('sketch-target-width')?.addEventListener('input', updateStats);

    const getPos = (e) => {
      const rect = canvas.getBoundingClientRect();
      return [e.clientX - rect.left, e.clientY - rect.top];
    };

    canvas.addEventListener('pointerdown', (e) => {
      canvas.setPointerCapture(e.pointerId);
      isDrawing = true;
      const [x, y] = getPos(e);

      if (currentTool === 'pen') {
        pushUndo();
        currentStroke = {
          color: currentColor,
          size: currentSize,
          points: [[x, y]]
        };
        strokes.push(currentStroke);
        redraw();
      } else if (currentTool === 'eraser') {
        pushUndo();
        eraseAt(x, y);
      }
    });

    const eraseAt = (x, y) => {
      const radius = 15;
      const beforeLen = strokes.length;
      strokes = strokes.filter(st => {
        for (const pt of st.points) {
          const dx = pt[0] - x;
          const dy = pt[1] - y;
          if (dx * dx + dy * dy <= radius * radius) {
            return false;
          }
        }
        return true;
      });
      if (strokes.length !== beforeLen) redraw();
    };

    canvas.addEventListener('pointermove', (e) => {
      if (!isDrawing) return;
      const [x, y] = getPos(e);

      if (currentTool === 'pen' && currentStroke) {
        const lastPt = currentStroke.points[currentStroke.points.length - 1];
        const distSq = (x - lastPt[0]) ** 2 + (y - lastPt[1]) ** 2;
        if (distSq >= 2.0) {
          currentStroke.points.push([x, y]);
          redraw();
        }
      } else if (currentTool === 'eraser') {
        eraseAt(x, y);
      }
    });

    const finishDrawing = (e) => {
      if (!isDrawing) return;
      isDrawing = false;
      currentStroke = null;
      try { canvas.releasePointerCapture(e.pointerId); } catch(err) {}
      updateStats();
    };

    canvas.addEventListener('pointerup', finishDrawing);
    canvas.addEventListener('pointercancel', finishDrawing);

    openBtn?.addEventListener('click', () => {
      this._sketchReturnToFormula = false; document.getElementById('btn-back-to-formula').hidden = true;
      modal.classList.remove('hidden');
      setTimeout(resizeSketchCanvas, 60);
    });

    const closeSketch = () => {
      modal.classList.add('hidden');
      if (this._sketchReturnToFormula) document.getElementById('formula-modal')?.classList.remove('hidden');
      this._sketchReturnToFormula = false;
    };
    [closeBtn, cancelBtn, document.getElementById('btn-back-to-formula')].forEach(b => b?.addEventListener('click', closeSketch));

    modal.addEventListener('click', (e) => {
      if (e.target === modal) closeSketch();
    });

    const smoothPoints = (pts) => {
      if (pts.length < 3) return pts;
      const res = [pts[0]];
      for (let i = 0; i < pts.length - 1; i++) {
        const p0 = pts[i];
        const p1 = pts[i + 1];
        const q = [0.75 * p0[0] + 0.25 * p1[0], 0.75 * p0[1] + 0.25 * p1[1]];
        const r = [0.25 * p0[0] + 0.75 * p1[0], 0.25 * p0[1] + 0.75 * p1[1]];
        res.push(q);
        res.push(r);
      }
      res.push(pts[pts.length - 1]);
      return res;
    };

    insertBtn?.addEventListener('click', () => {
      if (strokes.length === 0) {
        alert("Пожалуйста, нарисуйте формулу или рисунок на холсте!");
        return;
      }

      let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
      for (const st of strokes) {
        for (const pt of st.points) {
          if (pt[0] < minX) minX = pt[0];
          if (pt[0] > maxX) maxX = pt[0];
          if (pt[1] < minY) minY = pt[1];
          if (pt[1] > maxY) maxY = pt[1];
        }
      }

      const origW = Math.max(1, maxX - minX);
      const origH = Math.max(1, maxY - minY);
      const targetW = parseFloat(document.getElementById('sketch-target-width')?.value || 45.0);
      const targetH = Math.max(5.0, targetW * (origH / origW));
      const wrap = document.getElementById('sketch-wrap-toggle')?.checked !== false;
      const smooth = document.getElementById('sketch-smooth-toggle')?.checked !== false;

      const processedStrokes = strokes.map(st => {
        const pts = smooth ? smoothPoints(st.points) : st.points;
        return pts.map(p => [Math.round(p[0] * 10) / 10, Math.round(p[1] * 10) / 10]);
      });

      this.editor.addSketch(
        processedStrokes,
        targetW,
        targetH,
        undefined,
        undefined,
        origW,
        origH,
        minX,
        minY,
        currentColor,
        currentSize,
        wrap
      );

      modal.classList.add('hidden');
    });
  }

  _initCodeModal() {
    const modal = document.getElementById('modal-insert-code');
    if (!modal) return;

    const openBtns = [
      document.getElementById('btn-toolbar-add-code')
    ];
    const closeBtn = document.getElementById('btn-close-code-modal');
    const cancelBtn = document.getElementById('btn-cancel-code');
    const confirmBtn = document.getElementById('btn-insert-code-confirm');
    const codeArea = document.getElementById('code-input-area');
    const langSelect = document.getElementById('code-language');
    const modeSelect = document.getElementById('code-insert-mode');
    const fontSizeInput = document.getElementById('code-font-size');
    const lineSpacingInput = document.getElementById('code-line-spacing');
    const showLinesChk = document.getElementById('code-show-line-numbers');
    const showFrameChk = document.getElementById('code-show-frame');
    const autoNewlinesChk = document.getElementById('code-auto-newlines');
    const plotterDelaySelect = document.getElementById('code-plotter-delay');

    const btnAutoformat = document.getElementById('btn-code-autoformat');
    const btnInsertPause = document.getElementById('btn-code-insert-pause');

    const tplPython = document.getElementById('btn-code-tpl-python');
    const tplCpp = document.getElementById('btn-code-tpl-cpp');
    const tplJs = document.getElementById('btn-code-tpl-js');
    const tplPascal = document.getElementById('btn-code-tpl-pascal');
    const tplSql = document.getElementById('btn-code-tpl-sql');

    const openModal = () => {
      modal.classList.remove('hidden');
      if (codeArea && !codeArea.value.trim()) {
        codeArea.value = "import time\n\ndef bubble_sort(arr):\n    \"\"\"Сортировка пузырьком с паузой для плоттера\"\"\"\n    n = len(arr)\n    for i in range(n):\n        for j in range(0, n - i - 1):\n            if arr[j] > arr[j + 1]:\n                arr[j], arr[j + 1] = arr[j + 1], arr[j]\n                time.sleep(0.05)  # Задержка визуализации\n    return arr\n\nnumbers = [64, 34, 25, 12, 22]\nprint(\"Результат:\", bubble_sort(numbers))";
      }
      setTimeout(() => codeArea?.focus(), 50);
    };

    const closeModal = () => {
      modal.classList.add('hidden');
    };

    window.openCodeModal = openModal;
    window.closeCodeModal = closeModal;
    this._openCodeModal = openModal;

    openBtns.forEach(btn => btn?.addEventListener('click', openModal));
    closeBtn?.addEventListener('click', closeModal);
    cancelBtn?.addEventListener('click', closeModal);
    modal.addEventListener('click', (e) => {
      if (e.target === modal) closeModal();
    });

    codeArea?.addEventListener('keydown', (e) => {
      if (e.key === 'Tab') {
        e.preventDefault();
        const start = codeArea.selectionStart;
        const end = codeArea.selectionEnd;
        codeArea.value = codeArea.value.substring(0, start) + "    " + codeArea.value.substring(end);
        codeArea.selectionStart = codeArea.selectionEnd = start + 4;
      }
    });

    // Formatting according to programming rules (clean indents, newlines, operator spacing)
    const formatCode = (rawCode, lang, splitSemicolons) => {
      if (!rawCode) return "";
      let text = rawCode.replace(/\r\n/g, "\n").replace(/\r/g, "\n");

      if (splitSemicolons) {
        const lines = text.split("\n");
        const newLines = [];
        for (let line of lines) {
          const trimmed = line.trim();
          if (trimmed.startsWith("//") || trimmed.startsWith("#") || trimmed.startsWith("/*")) {
            newLines.push(line);
            continue;
          }
          if (/for\s*\(.*\)/.test(line)) {
            newLines.push(line);
            continue;
          }
          if (line.includes(";") && !line.trim().endsWith(";") && !line.includes('";"')) {
            const parts = line.split(";");
            for (let i = 0; i < parts.length; i++) {
              const p = parts[i].trim();
              if (p) {
                newLines.push((i === parts.length - 1 && !line.trim().endsWith(";")) ? p : (p + ";"));
              }
            }
          } else {
            newLines.push(line);
          }
        }
        text = newLines.join("\n");
      }

      const lines = text.split("\n");
      let indentLevel = 0;
      const formatted = [];
      const isPython = (lang === "python");
      const isPascal = (lang === "pascal");

      for (let rawLine of lines) {
        let line = rawLine.trim();
        if (!line) {
          formatted.push("");
          continue;
        }

        if (isPython) {
          if (/^(elif\b|else:|except\b|finally:)/.test(line)) {
            indentLevel = Math.max(0, indentLevel - 1);
          }
        } else if (isPascal) {
          if (/^(end\b|until\b)/i.test(line)) {
            indentLevel = Math.max(0, indentLevel - 1);
          }
        } else {
          const leadingCloses = (line.match(/^[\}\]\)]+/g) || [""])[0].length;
          if (leadingCloses > 0) {
            indentLevel = Math.max(0, indentLevel - leadingCloses);
          }
        }

        // Space after commas
        line = line.replace(/,([^\s])/g, ", $1");

        // Format with 4 spaces per indent level
        const indentStr = "    ".repeat(indentLevel);
        formatted.push(indentStr + line);

        if (isPython) {
          if (line.endsWith(":")) {
            indentLevel++;
          }
        } else if (isPascal) {
          if (/^(begin\b|then\b|else\b|do\b)/i.test(line) || line.endsWith("begin")) {
            indentLevel++;
          }
        } else {
          const opens = (line.match(/\{/g) || []).length;
          const closes = (line.match(/\}/g) || []).length;
          indentLevel = Math.max(0, indentLevel + (opens - closes));
        }
      }

      return formatted.join("\n");
    };

    btnAutoformat?.addEventListener('click', () => {
      if (!codeArea) return;
      const lang = langSelect?.value || "python";
      const splitSemicolons = autoNewlinesChk ? autoNewlinesChk.checked : true;
      const formatted = formatCode(codeArea.value, lang, splitSemicolons);
      codeArea.value = formatted;

      const origText = btnAutoformat.innerHTML;
      btnAutoformat.innerHTML = "✅ Отформатировано!";
      setTimeout(() => { btnAutoformat.innerHTML = origText; }, 1200);
    });

    btnInsertPause?.addEventListener('click', () => {
      if (!codeArea) return;
      const lang = langSelect?.value || "python";
      let pauseSnippet = "";
      let headerImport = "";

      if (lang === "python") {
        pauseSnippet = "time.sleep(1.0)  # Пауза 1 сек\n";
        headerImport = "import time\n";
      } else if (lang === "cpp") {
        pauseSnippet = "this_thread::sleep_for(chrono::milliseconds(500)); // Пауза 500 мс\n";
        headerImport = "#include <chrono>\n#include <thread>\n";
      } else if (lang === "javascript") {
        pauseSnippet = "await new Promise(res => setTimeout(res, 500)); // Пауза 500 мс\n";
      } else if (lang === "pascal") {
        pauseSnippet = "Delay(1000);  { Пауза 1 сек }\n";
      } else {
        pauseSnippet = "// Пауза 500 мс\n";
      }

      let cur = codeArea.value;
      if (headerImport && !cur.includes(headerImport.trim())) {
        cur = headerImport + (cur ? "\n" : "") + cur;
      }
      const s = codeArea.selectionStart || cur.length;
      const e = codeArea.selectionEnd || cur.length;
      codeArea.value = cur.substring(0, s) + "\n    " + pauseSnippet + cur.substring(e);
      codeArea.focus();
      codeArea.selectionStart = codeArea.selectionEnd = s + pauseSnippet.length + 5;
    });

    // Preset button events
    tplPython?.addEventListener('click', () => {
      if (langSelect) langSelect.value = "python";
      if (codeArea) {
        codeArea.value = "import time\n\ndef bubble_sort(arr):\n    \"\"\"Сортировка пузырьком с паузой для плоттера\"\"\"\n    n = len(arr)\n    for i in range(n):\n        for j in range(0, n - i - 1):\n            if arr[j] > arr[j + 1]:\n                arr[j], arr[j + 1] = arr[j + 1], arr[j]\n                time.sleep(0.05)  # Задержка визуализации\n    return arr\n\nnumbers = [64, 34, 25, 12, 22, 11, 90]\nprint(\"Отсортировано:\", bubble_sort(numbers))";
      }
    });

    tplCpp?.addEventListener('click', () => {
      if (langSelect) langSelect.value = "cpp";
      if (codeArea) {
        codeArea.value = "#include <iostream>\n#include <vector>\n#include <chrono>\n#include <thread>\n\nusing namespace std;\n\nint main() {\n    vector<int> data = {5, 2, 9, 1, 5, 6};\n    cout << \"Обработка данных...\" << endl;\n    this_thread::sleep_for(chrono::milliseconds(500));\n    cout << \"Готово! Размер: \" << data.size() << endl;\n    return 0;\n}";
      }
    });

    tplJs?.addEventListener('click', () => {
      if (langSelect) langSelect.value = "javascript";
      if (codeArea) {
        codeArea.value = "async function runProcessing(items) {\n    const results = [];\n    for (const item of items) {\n        console.log(\"Элемент:\", item);\n        results.push(item * 2);\n        await new Promise(r => setTimeout(r, 300)); // Пауза 300 мс\n    }\n    return results;\n}";
      }
    });

    tplPascal?.addEventListener('click', () => {
      if (langSelect) langSelect.value = "pascal";
      if (codeArea) {
        codeArea.value = "program FactorialCalc;\nvar\n    i, n: Integer;\n    fact: LongInt;\nbegin\n    Write('Введите N: ');\n    ReadLn(n);\n    fact := 1;\n    for i := 1 to n do\n    begin\n        fact := fact * i;\n        Delay(200); { Пауза для плоттера }\n    end;\n    WriteLn('Факториал = ', fact);\nend.";
      }
    });

    tplSql?.addEventListener('click', () => {
      if (langSelect) langSelect.value = "sql";
      if (codeArea) {
        codeArea.value = "SELECT\n    student_id,\n    full_name,\n    math_score,\n    physics_score,\n    ROUND((math_score + physics_score) / 2.0, 2) AS avg_score\nFROM students_exam\nWHERE status = 'PASSED'\nORDER BY avg_score DESC;";
      }
    });

    confirmBtn?.addEventListener('click', () => {
      const code = codeArea?.value || "";
      if (!code.trim()) {
        alert("Пожалуйста, введите код программы.");
        return;
      }
      const lang = langSelect?.value || "python";
      const mode = modeSelect?.value || "block";
      const fontSize = parseFloat(fontSizeInput?.value) || 5.5;
      const lineSpacing = parseFloat(lineSpacingInput?.value) || 7.5;
      const showLines = showLinesChk ? showLinesChk.checked : true;
      const showFrame = showFrameChk ? showFrameChk.checked : true;
      const plotterDelay = parseInt(plotterDelaySelect?.value, 10) || 0;

      if (mode === "inline_text") {
        const ta = this.editor.textInput || document.getElementById('document-text-input');
        const insertText = "\n\n" + code + "\n\n";
        if (ta) {
          const s = ta.selectionStart || ta.value.length;
          const e = ta.selectionEnd || ta.value.length;
          ta.value = ta.value.substring(0, s) + insertText + ta.value.substring(e);
          ta.selectionStart = ta.selectionEnd = s + insertText.length;
        }
        this.editor.text = ta ? ta.value : (this.editor.text + insertText);
        this.editor.updateTextStats();
        this.editor.triggerRecompile();
      } else {
        this.editor.addCodeBlock(
          code,
          lang,
          undefined,
          undefined,
          fontSize,
          lineSpacing,
          showFrame,
          showLines,
          true,
          plotterDelay
        );
      }
      closeModal();
    });
  }

  _initTableModal() {
    const modal = document.getElementById('modal-insert-table');
    if (!modal) return;

    const openBtns = [
      document.getElementById('btn-toolbar-add-table')
    ];
    const closeBtn = document.getElementById('btn-close-table-modal');
    const cancelBtn = document.getElementById('btn-cancel-table');
    const confirmBtn = document.getElementById('btn-insert-table-confirm');
    const colsInput = document.getElementById('table-cols-input');
    const rowsInput = document.getElementById('table-rows-input');
    const rowHSelect = document.getElementById('table-row-h-select');
    const fontSizeInput = document.getElementById('table-font-size-input');
    const gridContainer = document.getElementById('table-builder-grid-container');
    const snapChk = document.getElementById('table-snap-cells');
    const boldHeaderChk = document.getElementById('table-bold-header');
    const wrapChk = document.getElementById('table-wrap-text');

    const btnPhysics = document.getElementById('btn-table-preset-physics');
    const btnCompare = document.getElementById('btn-table-preset-compare');

    let tableState = {
      cols: 3,
      rows: 4,
      colWidths: [15, 30, 25],
      cells: [
        ["№", "Величина", "Значение"],
        ["1", "Масса m", "0.5 кг"],
        ["2", "Скорость v", "12 м/с"],
        ["3", "Импульс p", "6 кг·м/с"]
      ]
    };

    const renderGrid = () => {
      if (!gridContainer) return;
      let html = '<table class="table-builder-grid">';
      html += '<tr style="background: #f8fafc;">';
      html += '<th style="width: 45px; text-align: center; color: var(--text-muted); font-size: 10px;">Ширина</th>';
      for (let c = 0; c < tableState.cols; c++) {
        const w = tableState.colWidths[c] || 25;
        html += `<th><input type="number" class="table-col-width-input" data-col="${c}" value="${w}" min="10" max="150" step="5"> мм</th>`;
      }
      html += '</tr>';

      for (let r = 0; r < tableState.rows; r++) {
        const isHeader = (r === 0);
        html += `<tr style="${isHeader ? 'background: rgba(15, 108, 189, 0.06); font-weight: 600;' : ''}">`;
        html += `<td style="text-align: center; color: var(--text-muted); font-size: 11px;">${isHeader ? 'Шапка' : r}</td>`;
        for (let c = 0; c < tableState.cols; c++) {
          const val = (tableState.cells[r] && tableState.cells[r][c] !== undefined) ? tableState.cells[r][c] : '';
          html += `<td><input type="text" class="table-cell-input" data-row="${r}" data-col="${c}" value="${val.replace(/"/g, '&quot;')}" placeholder="..."></td>`;
        }
        html += '</tr>';
      }
      html += '</table>';
      gridContainer.innerHTML = html;

      gridContainer.querySelectorAll('.table-col-width-input').forEach(inp => {
        inp.addEventListener('input', (e) => {
          const c = parseInt(e.target.getAttribute('data-col'), 10);
          let w = parseFloat(e.target.value) || 20;
          if (snapChk && snapChk.checked) {
            w = Math.max(10, Math.round(w / 5) * 5);
          }
          tableState.colWidths[c] = w;
        });
      });

      gridContainer.querySelectorAll('.table-cell-input').forEach(inp => {
        inp.addEventListener('input', (e) => {
          const r = parseInt(e.target.getAttribute('data-row'), 10);
          const c = parseInt(e.target.getAttribute('data-col'), 10);
          if (!tableState.cells[r]) tableState.cells[r] = [];
          tableState.cells[r][c] = e.target.value;
        });
      });
    };

    const updateDimensions = () => {
      const newCols = Math.max(1, Math.min(8, parseInt(colsInput?.value, 10) || 3));
      const newRows = Math.max(1, Math.min(20, parseInt(rowsInput?.value, 10) || 4));
      
      while (tableState.colWidths.length < newCols) {
        tableState.colWidths.push(25);
      }
      tableState.colWidths = tableState.colWidths.slice(0, newCols);

      const newCells = [];
      for (let r = 0; r < newRows; r++) {
        const row = [];
        for (let c = 0; c < newCols; c++) {
          row.push((tableState.cells[r] && tableState.cells[r][c] !== undefined) ? tableState.cells[r][c] : "");
        }
        newCells.push(row);
      }
      tableState.cols = newCols;
      tableState.rows = newRows;
      tableState.cells = newCells;
      renderGrid();
    };

    colsInput?.addEventListener('change', updateDimensions);
    rowsInput?.addEventListener('change', updateDimensions);

    btnPhysics?.addEventListener('click', () => {
      tableState = {
        cols: 4,
        rows: 5,
        colWidths: [15, 30, 20, 25],
        cells: [
          ["№", "Параметр", "Ед. изм.", "Значение"],
          ["1", "Напряжение U", "В", "12.4"],
          ["2", "Сила тока I", "А", "0.85"],
          ["3", "Сопротивление R", "Ом", "14.6"],
          ["4", "Мощность P", "Вт", "10.5"]
        ]
      };
      if (colsInput) colsInput.value = 4;
      if (rowsInput) rowsInput.value = 5;
      renderGrid();
    });

    btnCompare?.addEventListener('click', () => {
      tableState = {
        cols: 3,
        rows: 4,
        colWidths: [30, 35, 35],
        cells: [
          ["Критерий", "Объект А", "Объект Б"],
          ["Тип памяти", "DDR4", "DDR5"],
          ["Частота", "3200 МГц", "6000 МГц"],
          ["Пропускная", "25.6 ГБ/с", "48.0 ГБ/с"]
        ]
      };
      if (colsInput) colsInput.value = 3;
      if (rowsInput) rowsInput.value = 4;
      renderGrid();
    });

    const openModal = () => {
      if (window.TableStudio) return window.TableStudio.open(this.editor);
      modal.classList.remove('hidden');
      renderGrid();
    };

    const closeModal = () => {
      window.TableStudio?.close();
      modal.classList.add('hidden');
    };

    window.openTableModal = openModal;
    window.closeTableModal = closeModal;
    this._openTableModal = openModal;

    openBtns.forEach(btn => btn?.addEventListener('click', openModal));
    closeBtn?.addEventListener('click', closeModal);
    cancelBtn?.addEventListener('click', closeModal);
    modal.addEventListener('click', (e) => {
      if (e.target === modal) closeModal();
    });

    confirmBtn?.addEventListener('click', () => {
      const rowH = parseFloat(rowHSelect?.value) || 10.0;
      const wrap = wrapChk ? wrapChk.checked : true;
      const boldHeader = boldHeaderChk ? boldHeaderChk.checked : true;

      this.editor.addTable(
        tableState.cols,
        tableState.rows,
        tableState.colWidths,
        rowH,
        tableState.cells,
        undefined,
        undefined,
        wrap,
        boldHeader
      );
      closeModal();
    });
  }

  _initProjectAutosaveAndStorage() {
    let autosaveTimer = null;
    let autosaveReady=false;

    let savedContent = null;
    let saveSequence = 0;
    const performAutosave = async (scheduled=false) => {
      if (!this.editor || !autosaveReady) return;
      if (window.PERO_EMBEDDED_WRITER) return window.parent.app.flushAutosave();
      try {
        const state = this.editor.exportProjectState();
        // Page navigation and menu clicks can request a save without edits.
        // Ignore only the generated timestamp. Explicit saves always reach disk.
        const {timestamp, ...project}=state;
        const content=JSON.stringify(project);
        if(scheduled && content===savedContent)return;
        const sequence=++saveSequence;
        savedContent=null;
        const jsonStr='{"timestamp":'+timestamp+','+content.slice(1);
        try {
          localStorage.setItem('kxplot_autosave_project', jsonStr);
        } catch (e) {
          console.warn("LocalStorage save error:", e);
        }
        const response=await fetch('/api/project/autosave', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          // The unload beacon has its own path. Regular saves must not share
          // Chromium's 64 KiB aggregate limit for in-flight keepalive requests.
          body: jsonStr
        });
        if(!response.ok)throw Error('Не удалось сохранить');
        if(sequence!==saveSequence)return;
        if((await response.json()).written!==false && sequence===saveSequence)savedContent=content;
        document.dispatchEvent(new CustomEvent('project-save-status',{detail:'saved'}));
      } catch (e) {
        console.warn("Autosave error:", e);
        document.dispatchEvent(new CustomEvent('project-save-status',{detail:'error'}));
      }
    };

    const scheduleAutosave = () => {
      if (autosaveTimer) clearTimeout(autosaveTimer);
      autosaveTimer = setTimeout(()=>performAutosave(true), 700);
    };

    this.flushAutosave=()=>performAutosave();
    if (!window.PERO_EMBEDDED_WRITER) {
      const trigger=this.editor.triggerRecompile.bind(this.editor);
      this.editor.triggerRecompile=(...args)=>{const result=trigger(...args);if(autosaveReady)scheduleAutosave();return result;};
      for(const event of ['input','change','click','pointerup'])document.addEventListener(event,()=>{if(autosaveReady)scheduleAutosave();});
      window.addEventListener('beforeunload',()=>{
        if(!autosaveReady)return;
        const jsonStr=JSON.stringify(this.editor.exportProjectState());
        try{localStorage.setItem('kxplot_autosave_project',jsonStr);}catch(e){}
        navigator.sendBeacon('/api/project/autosave',new Blob([jsonStr],{type:'application/json'}));
      });
    }

    // Check & restore autosave session on page load
    const restoreSession = async () => {
      let restored = false;
      try {
        let local=null,server=null;
        try{local=JSON.parse(localStorage.getItem('kxplot_autosave_project')||'null');}catch(e){}
        try{const response=await fetch('/api/project/autosave');const result=await response.json();if(result.success)server=result.project;}catch(e){}
        const candidates=[server,local].filter(p=>p&&typeof p==='object'&&typeof p.text==='string');
        candidates.sort((a,b)=>(Number(b.timestamp)||0)-(Number(a.timestamp)||0));
        if(candidates.length){this.editor.importProjectState(candidates[0],false);restored=true;}
      } catch(e){console.warn('Session restore error:',e);}
      this.sessionRestored=restored;
      if (!restored) {
        this.insertSampleText();
      }
    };

    // Export Project (.kxplot file download)
    document.getElementById('btn-save-project')?.addEventListener('click', () => {
      if (!this.editor) return;
      const state = this.editor.exportProjectState();
      const blob = new Blob([JSON.stringify(state, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `plotter_project_${new Date().toISOString().slice(0, 10)}.kxplot`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    });

    // Import Project file
    const triggerProjectDialog = () => {
      let fileProj = document.getElementById('file-project-input');
      if (!fileProj) {
        fileProj = document.createElement('input');
        fileProj.type = 'file';
        fileProj.id = 'file-project-input';
        fileProj.accept = '.kxplot,.json';
        fileProj.style.display = 'none';
        document.body.appendChild(fileProj);
      }
      fileProj.value = '';
      fileProj.onchange = (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        const reader = new FileReader();
        reader.onload = (ev) => {
          try {
            const project = JSON.parse(ev.target.result);
            this.editor.importProjectState(project, true);
            alert(`Проект "${file.name}" успешно загружен!`);
            performAutosave();
          } catch (err) {
            alert("Ошибка чтения файла проекта: " + err);
          }
        };
        reader.readAsText(file);
      };
      fileProj.click();
    };

    document.getElementById('btn-load-project')?.addEventListener('click', triggerProjectDialog);

    this.sessionReady = restoreSession();
    this.sessionReady.then(()=>{autosaveReady=true;});
  }

  onJobCompleted() {
    const v = this.visualizer;
    const job = v?.printJob;
    if (!job || job.finished || v.cancelledByUser) return;
    job.finished = true;
    if(window.arcticRun?.sound()!==false)playChimeSound();
    const modal = document.getElementById('flip-page-modal');
    const title = document.getElementById('modal-title');
    const text = document.getElementById('modal-text');
    const continueBtn = document.getElementById('btn-modal-continue');
    
    const series=window.arcticRun?.next(job);
    const next = series?.page ?? job.page + 1;
    this.nextPrintPage = !series?.done && !job.partial && job.documentId === this.editor.documentId && next < Math.min(job.total, this.editor.totalPages)
      ? series || {page: next, documentId: job.documentId} : null;
    if(this.nextPrintPage)this.nextPrintPage.link=job.link??v.link;
    title.textContent = job.partial ? 'Участок напечатан' : `Страница ${job.page + 1} напечатана`;
    text.textContent = this.nextPrintPage
      ? `Переверните лист или вложите новый для печати страницы ${next + 1}.`
      : 'Плоттер завершил задание.';
    const en=document.documentElement.lang==='en';
    if(series?.changed)text.textContent=en?'The document changed. Review the sheet order.':'Документ изменился. Проверьте порядок листов.';
    else if(series?.done)text.textContent=en?'Print run complete.':'Серия завершена.';
    if(this.isVirtual)title.textContent=(en?'Simulation complete · page ':'Симуляция завершена · лист ')+(job.page+1);
    if(this.nextPrintPage&&this.isVirtual)text.textContent=(en?'Continue on virtual sheet ':'Продолжить на виртуальном листе ')+(next+1)+'?';
    window.arcticRun?.signal(this.nextPrintPage?(en?'Next page ':'Следующий лист ')+(next+1):(en?'Done':'Готово'));
    continueBtn.style.display = this.nextPrintPage ? 'block' : 'none';
    modal.classList.remove('hidden');
  }

  loadImageFile(file) {
    const page = this.editor.activePageIdx;
    const reader = new FileReader();
    reader.onload = (e) => {
      const b64 = e.target.result;
      const img = new Image();
      img.onload = () => {
        this.editor.addImage(img, b64, undefined, undefined, page);
      };
      img.src = b64;
    };
    reader.readAsDataURL(file);
  }

  insertSampleText() {
    const sample = [
      'Первый лист',
      '',
      'Слева можно изменить текст.',
      'Справа виден каждый штрих.',
      '',
      'Выберите почерк вверху или нарисуйте',
      'свои буквы и цифры в конструкторе.',
      '',
      'Попробуйте формулу',
      '$$c = \\sqrt{a^2+b^2}$$',
      '',
      'Проверьте размер листа и положение',
      'пера. Начните с пробы на черновике.'
    ].map(line => window.peroT?.(line) ?? line).join('\n');
    const textInput = document.getElementById('document-text-input');
    if (textInput) {
      textInput.value = sample;
    }
    if (this.editor) {
      this.editor.text = sample;
      this.editor.updateTextStats();
      this.editor.triggerRecompile();
    }
  }

  async refreshFontList() {
    try {
      const res = await fetch('/api/fonts');
      const fonts = await res.json();
      this.editor?.invalidatePagePreviews();
      const select = document.getElementById('font-select');
      if (!select) return;
      const previousFont = this.editor?.fontId || select.value;
      select.innerHTML = "";
      
      // Sort with Russian and imported fonts first
      fonts.sort((a, b) => (b.name.includes("Рус") || b.name.includes("рус")) - (a.name.includes("Рус") || a.name.includes("рус")));
      
      fonts.forEach(f => {
        const opt = document.createElement('option');
        opt.value = f.id;
        opt.textContent = f.name;
        if (f.id === "font_01") opt.selected = true;
        select.appendChild(opt);
      });
      if (fonts.some(f => f.id === previousFont)) select.value = previousFont;
      if (select.value) {
        this.editor.fontId = select.value;
      }
    } catch (e) {
      console.warn("Font list error:", e);
    }
  }

  async _initConnection() {
    const portSelect = document.getElementById('port-select');
    const refreshBtn = document.getElementById('btn-refresh-ports');
    const connectBtn = document.getElementById('btn-connect');
    const connectText = document.getElementById('connect-text');
    
    const loadPorts = async () => {
      try {
        const res = await fetch('/api/ports');
        const ports = await res.json();
        const previousPort = portSelect.value;
        portSelect.innerHTML = "";
        ports.forEach(p => {
          const opt = document.createElement('option');
          opt.value = p.port;
          opt.textContent = `${p.port} (${p.description || 'UART'})`;
          if (p.recommended) opt.selected = true;
          portSelect.appendChild(opt);
        });
        if (ports.some(p => p.port === previousPort)) portSelect.value = previousPort;
        if (!ports.length) {
          const opt = document.createElement('option');
          opt.value = '';
          opt.textContent = 'Нет портов';
          portSelect.appendChild(opt);
        }
        portSelect.add(new Option(document.documentElement.lang==='en'?'Virtual plotter':'Виртуальный плоттер','Arctic SIM'));
        if(previousPort==='Arctic SIM')portSelect.value=previousPort;
      } catch (e) {
        console.error(e);
      }
    };
    
    refreshBtn?.addEventListener('click', loadPorts);
    window.addEventListener('focus', () => { if (!this.isConnected) loadPorts(); });
    setInterval(() => { if (!this.isConnected) loadPorts(); }, 4000);
    await loadPorts();
    
    // Initial connection status check and immediate UI update
    try {
      const link=this.visualizer?.link;
      const statusRes = await (await fetch('/api/status')).json();
      if (link===this.visualizer?.link) this.handleStatusUpdate(statusRes);
      
      // Connecting is always an explicit user action; opening a port can reset hardware.
    } catch (e) {
      console.warn("Initial status fetch error:", e);
    }

    connectBtn?.addEventListener('click', async () => {
      if (this.isConnected) {
        const wasVirtual=this.isVirtual;
        connectText.textContent = "Отключение...";
        try {
          const res = await (await fetch('/api/disconnect', { method: 'POST' })).json();
          if (!res.success) throw Error(res.error || 'Отключение не подтверждено.');
          this.handleStatusUpdate(res.status || {connected: false});
          if(wasVirtual)window.arcticVirtual?.restore(res);
        } catch (e) {
          alert(e.message);
          connectText.textContent = "Отключить";
        }
      } else {
        const port = portSelect.value;
        if(port==='Arctic SIM'){window.arcticVirtual?.open();return;}
        if (!port) {
          await loadPorts();
          alert('COM-порт не найден. Проверьте питание и USB или подключите плоттер в настройках Bluetooth Windows. Затем обновите порты.');
          return;
        }
        connectText.textContent = "Подключение...";
        try {
          const res = await fetch('/api/connect', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ port, baud: 115200 })
          });
          const data = await res.json();
          if (data && data.status) {
            this.handleStatusUpdate(data.status);
          }
          if (!data.success) {
            alert(data.error || `Не удалось подключиться к ${port}. Закройте другую программу управления плоттером и повторите подключение.`);
            connectText.textContent = "Подключить";
          }
        } catch (e) {
          alert("Ошибка соединения: " + e);
          connectText.textContent = "Подключить";
        }
      }
    });

    // Keep a fallback when the socket drops. A delayed response must not
    // resurrect a connection replaced in the meantime.
    let pollTicket=0,lastPoll=0;
    setInterval(async () => {
      try {
        const link=this.visualizer?.link, ticket=++pollTicket;
        const res = await fetch('/api/status');
        if (res.ok) {
          const status = await res.json();
          if (link===this.visualizer?.link&&ticket>lastPoll) {
            lastPoll=ticket;
            this.handleStatusUpdate(status);
          }
        }
      } catch (_) {}
    }, 1200);
  }

  _initWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws`;
    this.ws = new WebSocket(wsUrl);

    this.ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === 'status') {
          this.handleStatusUpdate(msg.data);
        } else if (msg.type === 'progress') {
          this.visualizer.updateProgress(msg.data);
        } else if (msg.type === 'log') {
          this.controller.logConsole(msg.data.message, msg.data.type);
        } else if (msg.type === 'job_completed') {
          if(this.visualizer.acceptsReceipt(msg.data?.receipt))this.onJobCompleted();
        } else if (msg.type === 'relative_job_completed') {
          if(!msg.data?.receipt||this.visualizer.acceptsReceipt(msg.data.receipt))this.visualizer.finishRelativeJob(msg.data.kind);
        }
      } catch (e) {
        console.error("WS error:", e);
      }
    };

    this.ws.onclose = () => {
      setTimeout(() => this._initWebSocket(), 2000);
    };
  }

  handleStatusUpdate(status) {
    if (!status) return;
    window.arcticController?.status(status);
    this.isConnected = Boolean(status.connected);
    this.isVirtual=!!status.virtual;
    this.visualizer?.changeLink?.(status.link);
    window.arcticOrigin?.observe(status);
    this.visualizer?.reconcile?.(status);
    window.arcticVirtual?.status(status);
    if (this.controller) {
      this.controller._machineBusy = !!(status.streaming || status.paused || status.releasing);
      this.controller._sleeping = status.state === 'Sleep';
      this.controller.updateUnlockControls();
    }
    const indicator = document.querySelector('.status-indicator');
    const connectText = document.getElementById('connect-text');
    const badge = document.getElementById('machine-state-badge');
    const portSelect = document.getElementById('port-select');
    
    if (status.port && portSelect && portSelect.value !== status.port) {
      let optExists = Array.from(portSelect.options).some(o => o.value === status.port);
      if (optExists) portSelect.value = status.port;
    }

    if (this.isConnected) {
      if (indicator) indicator.classList.add('connected');
      if (connectText) connectText.textContent = "Отключить";
      if (badge) {
        const stateLower = (status.state || 'idle').toLowerCase();
        badge.className = `badge-${stateLower}`;
        if(status.virtual){
          badge.textContent=(document.documentElement.lang==='en'?'Simulator':'Симулятор')+' · '+status.state;
        }else if (stateLower === 'alarm') {
          badge.textContent = `⚠️ ALARM (${status.port})`;
        } else {
          badge.textContent = `● Подключено: ${status.port} (${status.state || 'Idle'})`;
        }
      }
    } else {
      if (indicator) indicator.classList.remove('connected');
      if (connectText) connectText.textContent = "Подключить";
      if (badge) {
        badge.className = "badge-disconnected";
        badge.textContent = status.connection_error || "Отключен";
        badge.title = status.connection_error || '';
      }
    }
    
    if (status.mpos) {
      this.controller.updateCoordinates(status.mpos, status.wpos);
    }
    if (Number.isFinite(status.print_head_at) &&
        status.print_head_at >= (this._lastPrintHeadStatus ?? -Infinity)) {
      this._lastPrintHeadStatus = status.print_head_at;
      this.visualizer.updateHeadPosition(status.print_head?.[0], status.print_head?.[1]);
    }
  }
}

if (document.readyState === 'loading') {
  window.addEventListener('DOMContentLoaded', () => {
    window.app = new PlotterStudioApp();
  });
} else {
  window.app = new PlotterStudioApp();
}
