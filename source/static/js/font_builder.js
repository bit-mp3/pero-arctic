/**
 * Font Builder Module for Pero Arctic
 * Allows user to create, draw, and customize their own handwriting font
 * with mouse, drawing tablet / stylus, or touch screen.
 */

class FontBuilder {
  constructor() {
    this.canvas = document.getElementById('glyph-canvas');
    this.ctx = this.canvas ? this.canvas.getContext('2d') : null;
    this.testCanvas = document.getElementById('font-test-canvas');
    this.testCtx = this.testCanvas ? this.testCanvas.getContext('2d') : null;

    // Grid coordinates (units in mm / font points)
    // Canvas height is 480px.
    // Cap height at y=70 (20 units), Midline at y=155 (10 units), Baseline at y=240 (0 units)
    // Descender at y=325 (-10 units, tails of д, р, у, з), Deep descender at y=393 (-18 units)
    // Massive room below baseline: 240px (down to y=480) for long cursive tails and loops!
    this.gridCapY = 55;
    this.gridMidY = 170;
    this.gridBaselineY = 285;
    this.gridDescY = 377;
    this.gridDeepDescY = 411;
    this.gridScale = 11.5; // pixels per font unit (170px / 20 = 8.5)

    this.categories = {
      ru_lower: "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
      ru_upper: "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ",
      en_lower: "abcdefghijklmnopqrstuvwxyz",
      en_upper: "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
      digits: "0123456789",
      punct: ".,:;!?-+=/()\"'%@#$^&*~`",
      math_greek: "αβγδεζηθικλμνξοπρσςτυφχψωΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ",
      math_scripts: "⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉",
      math_symbols: "+-=±×÷·<>≤≥≠∞√∫∑∂"
    };

    for(const [key,group] of Object.entries(window.mathSymbolCatalog?.groups||{}))this.categories[key]=group.chars;
    this.categories.math_greek+='ϑϕϵϖϱϰ';
    this.categories.math_scripts+='⁺⁻⁼⁽⁾₊₋₌₍₎';
    this.currentCategory = "ru_lower";
    this.currentChar = "а";
    this.currentVariant = 1;

    // Base template font (used for cloning and starting base)
    this.baseFontData = null;
    this.baseFontId = "font_01";

    // Working font data
    this.fontData = {
      id: "user_font_" + Date.now().toString(36),
      name: window.peroT?.("Мой Почерк") ?? "Мой Почерк",
      author: "User",
      is_user: true,
      cap_height: 20.0,
      descender: -10.0,
      default_width: 12.0,
      glyphs: {}
    };

    this.isDrawing = false;
    this.currentStroke = [];
    this.isDirty = false;
    this.loadSequence = 0;
    this.undoStack=[];

    this._initEvents();
    this.ready = this.loadAvailableBaseFonts();
  }

  getCurrentGlyphKey() {
    if (this.currentVariant === 2) return `${this.currentChar}_v2`;
    if (this.currentVariant === 3) return `${this.currentChar}_v3`;
    return this.currentChar;
  }

      getCurrentGlyph() {
        const key = this.getCurrentGlyphKey();
        if (!this.fontData.glyphs[key]) {
          const base = this.fontData.glyphs[this.currentChar] || { width: 12.0, strokes: [] };
          this.fontData.glyphs[key] = JSON.parse(JSON.stringify(base));
          if (this.currentVariant !== 1) this.fontData.glyphs[key]._inheritsFirst = true;
        }
        this.normalizeAnchors(this.fontData.glyphs[key]);
        return this.fontData.glyphs[key];
      }

      beginGlyphEdit() {
        const glyph = this.getCurrentGlyph();
        if (this.currentVariant !== 1) glyph._inheritsFirst = false;
        this.pendingGlyphEdit = this.currentChar;
      }

      syncInheritedVariants() {
        const char = this.pendingGlyphEdit;
        if (!char) return;
        this.pendingGlyphEdit = null;
        const base = this.fontData.glyphs[char];
        if (!base) return;
        for (const suffix of ['_v2', '_v3']) {
          const key = char + suffix;
          const variant = this.fontData.glyphs[key];
          // Existing fonts without inheritance metadata remain independent.
          if (!variant || variant._inheritsFirst === true) {
            this.fontData.glyphs[key] = JSON.parse(JSON.stringify(base));
            this.fontData.glyphs[key]._inheritsFirst = true;
          }
        }
      }

  selectVariant(varNum) {
    this.undoStack=[];
    this.currentVariant = parseInt(varNum) || 1;
    document.querySelectorAll('.btn-glyph-variant').forEach(btn => {
      if (parseInt(btn.getAttribute('data-variant')) === this.currentVariant) {
        btn.classList.add('active');
      } else {
        btn.classList.remove('active');
      }
    });

    const glyph = this.getCurrentGlyph();
    const slider = document.getElementById('glyph-width-slider');
    const valLabel = document.getElementById('glyph-width-val');
    if (slider && valLabel) {
      slider.value = Math.round(glyph.width || 12.0);
      valLabel.textContent = Math.round(glyph.width || 12.0);
    }
    this.renderGlyphBoard();
    this.renderTestPreview();
  }

  setStatus(message, isError = false) {
    const status = document.getElementById('builder-font-status');
    if (status) {
      status.textContent = message;
      status.style.color = isError ? '#dc2626' : 'var(--text-muted)';
    }
  }

  async loadAvailableBaseFonts(reloadTemplate = true) {
    try {
      const res = await fetch('/api/fonts');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      const fonts = Array.isArray(data) ? data : data.fonts;
      if (!Array.isArray(fonts)) throw new Error('Не удалось прочитать список почерков');
      if (fonts.length) {
        if (!fonts.some(f => f.id === this.baseFontId)) this.baseFontId = fonts[0].id;
        const select = document.getElementById('builder-base-font-select');
        if (select) {
          select.innerHTML = '';
          fonts.forEach(f => {
            const opt = document.createElement('option');
            opt.value = f.id;
            opt.textContent = `${f.name} (${f.glyph_count ?? f.char_count ?? 0} знаков)`;
            if (f.id === this.baseFontId) opt.selected = true;
            select.appendChild(opt);
          });
        }
        if (reloadTemplate) await this.loadBaseFontData(this.baseFontId, !this.isDirty);
      } else {
        this.renderGlyphGrid();
        this.selectChar(this.currentChar);
        this.setStatus('Нет сохранённых почерков. Можно нарисовать свой.', true);
      }
    } catch (e) {
      console.warn("Could not load base fonts list:", e);
      this.setStatus('Не удалось загрузить почерки: ' + e.message, true);
    }
  }

  async loadBaseFontData(fontId, replaceWorking = false) {
    const sequence = ++this.loadSequence;
    try {
      const res = await fetch(`/api/fonts/${encodeURIComponent(fontId)}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const base = await res.json();
      if (sequence !== this.loadSequence) return false;
      if (base && base.glyphs) {
        this.baseFontData = base;
        this.baseFontId = fontId;
        if (replaceWorking) {
          if(base.is_user){this.fontData=JSON.parse(JSON.stringify(base));this.undoStack=[];this.pendingGlyphEdit=null;this.isDirty=false;document.getElementById('custom-font-name').value=base.name||'Мой Почерк';}
          else this.useTemplate();
        }
        this.setStatus(base.is_user?'Открыт ваш почерк. «Сохранить изменения» обновит его.':`Загружен шаблон. Для сохранения используйте «Сохранить как новый».`);
      } else {
        throw new Error('В почерке отсутствуют символы');
      }
    } catch (e) {
      console.warn(`Error loading font ${fontId}:`, e);
      this.setStatus('Ошибка загрузки почерка: ' + e.message, true);
      return false;
    }

    this.renderGlyphGrid();
    this.selectChar(this.currentChar || "а");
    return true;
  }

  useTemplate() {
    const base = this.baseFontData;
    this.fontData.id = 'user_font_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 8);
    this.fontData.cursive_enabled = base.cursive_enabled === true;
    this.fontData.glyphs = JSON.parse(JSON.stringify(base.glyphs));
    this.fontData.cap_height = base.cap_height || 20;
    this.fontData.descender = base.descender ?? -10;
    this.fontData.default_width = base.default_width || 12;
    this.isDirty = false;
  }

  async copyAllFromTemplate() {
    if (!this.baseFontData || !this.baseFontData.glyphs) {
      alert("Сначала выберите базовый шрифт!");
      return;
    }
    if (confirm(`Скопировать все ${Object.keys(this.baseFontData.glyphs).length} символов из шаблона "${this.baseFontData.name || this.baseFontId}" в ваш почерк?`)) {
      this.useTemplate();
      this.isDirty = true;
      this.renderGlyphGrid();
      this.selectChar(this.currentChar);
      this.renderTestPreview();
    }
  }

  renderGlyphGrid() {
    const container = document.getElementById('glyph-grid');
    if (!container) return;
    container.innerHTML = "";

    const chars = this.categories[this.currentCategory] || "";
    for (const ch of chars) {
      const tile = document.createElement('button');
      tile.type = 'button';
      tile.setAttribute('aria-pressed', String(ch === this.currentChar));
      const hasStrokes = this.fontData.glyphs[ch] && this.fontData.glyphs[ch].strokes && this.fontData.glyphs[ch].strokes.length > 0;
      tile.title=(window.mathSymbolCatalog?.names?.[ch]||ch)+' · U+'+ch.codePointAt(0).toString(16).toUpperCase().padStart(4,'0');
      tile.className = 'glyph-tile' + (ch === this.currentChar ? ' active' : '') + (hasStrokes ? ' has-strokes' : '');
      const character=document.createElement("span");character.className="glyph-char";character.textContent=ch;tile.append(character);
      tile.addEventListener('click', () => {
        this.selectChar(ch);
      });
      container.appendChild(tile);
    }
  }

  selectChar(ch, variant) {
    const changed = this.currentChar !== ch;
    this.syncInheritedVariants();
    this.currentChar = ch;
    if(changed || variant !== undefined){
      this.undoStack=[];
      this.currentVariant=[1,2,3].includes(Number(variant))?Number(variant):1;
      document.querySelectorAll('.btn-glyph-variant').forEach(btn=>btn.classList.toggle('active',Number(btn.dataset.variant)===this.currentVariant));
    }
    const charDisplay = document.getElementById('current-char-display');
    if (charDisplay) charDisplay.textContent = ch;

    // Update active state in grid
    document.querySelectorAll('.glyph-tile').forEach(tile => {
      const selected = tile.querySelector('.glyph-char')?.textContent === ch;
      tile.classList.toggle('active', selected);
      tile.setAttribute('aria-pressed', String(selected));
    });

    if (!this.fontData.glyphs[ch]) {
      // If base font has it, copy width, else default
      let defaultW = 12.0;
      if (this.baseFontData && this.baseFontData.glyphs && this.baseFontData.glyphs[ch]) {
        defaultW = this.baseFontData.glyphs[ch].width || 12.0;
      }
      this.fontData.glyphs[ch] = { width: defaultW, strokes: [] };
    }

    const slider = document.getElementById('glyph-width-slider');
    const valLabel = document.getElementById('glyph-width-val');
    if (slider && valLabel) {
      const w = this.fontData.glyphs[ch].width || 12.0;
      slider.value = Math.round(w);
      valLabel.textContent = Math.round(w);
    }

    this.renderGlyphBoard();
    this.renderTestPreview();
  }

  getStartX(charWidthMm) {
    return (this.canvas.width-12*this.gridScale)/2+(Number(this.getCurrentGlyph()._editorLeft)||0)*this.gridScale;
  }

      setBoundary(side, value) {
        if (!Number.isFinite(value)) return;
        const g=this.getCurrentGlyph(), left=Number(g._editorLeft)||0;
        const right=left+(g.width||12);
        value=Math.max(-16,Math.min(40,value));
        if(side==='left')value=Math.min(value,right-1);
        else value=Math.max(value,left+1);
        if(Math.abs(value-(side==='left'?left:right))<0.000001)return;
        if(!this.boundaryGesture || !this.boundaryGestureSaved){this.saveUndo();this.boundaryGestureSaved=true;}
        this.beginGlyphEdit();
        if(side==='left') {
          const delta=value-left;
          // Keep canvas positions fixed, while preserving standard font coordinates for export.
          g.strokes=(g.strokes||[]).map(st=>st.map(([x,y])=>[x-delta,y]));
          for(const key of ['in_point','out_point','join_in','join_out']) {
            if(Array.isArray(g[key]))g[key]=[g[key][0]-delta,g[key][1]];
            else if(g[key]?.point){g[key].point=[g[key].point[0]-delta,g[key].point[1]];if(g[key].handle)g[key].handle=[g[key].handle[0]-delta,g[key].handle[1]];}
          }
          g._editorLeft=value;g.width=right-value;
        } else g.width=value-left;
        this.renderGlyphBoard();this.renderTestPreview();this.isDirty=true;
      }


  renderGlyphBoard() {
    if (!this.ctx || !this.canvas) return;
    const ctx = this.ctx;
    const w = this.canvas.width;
    const h = this.canvas.height;

    ctx.clearRect(0, 0, w, h);

    const glyph = this.getCurrentGlyph();
        const active=this.getCurrentGlyph(), left=Number(active._editorLeft)||0;
        const right=left+(active.width||12);
        document.getElementById('bounds-left-value').textContent=left.toFixed(1);
        document.getElementById('bounds-right-value').textContent=right.toFixed(1);
        const track=document.getElementById('bounds-selection');
        const leftRatio=(left+16)/56, rightRatio=(right+16)/56;
        track.style.left=`calc(10px + (100% - 20px) * ${leftRatio})`;
        track.style.width=`calc((100% - 20px) * ${rightRatio - leftRatio})`;
        const leftThumb=document.getElementById('glyph-bound-left');
        const rightThumb=document.getElementById('glyph-bound-right');
        leftThumb.style.left=`calc(10px + (100% - 20px) * ${leftRatio})`;
        rightThumb.style.left=`calc(10px + (100% - 20px) * ${rightRatio})`;
        leftThumb.setAttribute('aria-valuenow', left.toFixed(1));
        rightThumb.setAttribute('aria-valuenow', right.toFixed(1));
        document.getElementById('glyph-width-slider').value=active.width||12;
        document.getElementById('glyph-width-val').textContent=Number((active.width||12).toFixed(2));

    const charW_mm = glyph.width || 12.0;
    const startX = this.getStartX(charW_mm);
    const charW_px = charW_mm * this.gridScale;

    ctx.fillStyle='rgba(15,108,189,0.04)';ctx.fillRect(startX,0,charW_px,h);
    ctx.lineWidth=1.2;ctx.strokeStyle='#94a3b8';ctx.setLineDash([3,3]);ctx.beginPath();ctx.moveTo(startX,0);ctx.lineTo(startX,h);ctx.moveTo(startX+charW_px,0);ctx.lineTo(startX+charW_px,h);ctx.stroke();
    for(const [y,color,dash] of [[55,'#38bdf8',[3,3]],[170,'#fbbf24',[3,3]],[285,'#22c55e',[]],[377,'#f87171',[3,3]],[411,'#c084fc',[3,3]]]){ctx.strokeStyle=color;ctx.lineWidth=1.2;ctx.setLineDash(dash);ctx.beginPath();ctx.moveTo(15,y);ctx.lineTo(w-15,y);ctx.stroke();}
    ctx.save();const upper=this.currentChar===this.currentChar.toUpperCase()&&this.currentChar!==this.currentChar.toLowerCase();ctx.font='600 '+(upper?220:155)+'px "Inter", "Segoe UI", Arial, sans-serif';ctx.textAlign='center';ctx.textBaseline='alphabetic';ctx.fillStyle='rgba(15,23,42,0.09)';ctx.fillText(this.currentChar,w/2,this.gridBaselineY);ctx.restore();
    ctx.setLineDash([]);ctx.strokeStyle='#1e3a8a';ctx.fillStyle='#1e3a8a';ctx.lineWidth=3.5;ctx.lineCap='round';ctx.lineJoin='round';
    for(const stroke of [...(glyph.strokes||[]),this.currentStroke||[]]){if(!stroke.length)continue;ctx.beginPath();stroke.forEach((pt,i)=>{const p=this.fontToScreen(pt,startX);ctx[i?'lineTo':'moveTo'](p.x,p.y);});if(stroke.length===1){const p=this.fontToScreen(stroke[0],startX);ctx.arc(p.x,p.y,1.75,0,Math.PI*2);ctx.fill();}else ctx.stroke();}
  }

  screenToFont(screenX, screenY, startX) {
    const fx = (screenX - startX) / this.gridScale;
    const fy = (this.gridBaselineY - screenY) / this.gridScale;
    return [Math.round(fx * 10) / 10, Math.round(fy * 10) / 10];
  }

  fontToScreen(pt, startX) {
    return {
      x: startX + pt[0] * this.gridScale,
      y: this.gridBaselineY - pt[1] * this.gridScale
    };
  }

  saveUndo() {
    this.undoStack.push({key:this.getCurrentGlyphKey(),glyph:JSON.parse(JSON.stringify(this.getCurrentGlyph()))});
    if(this.undoStack.length>50)this.undoStack.shift();
  }

  eraseAt(pt) {
    const glyph=this.getCurrentGlyph(),radius=0.9;
    let changed=false;const result=[];
    for(const stroke of glyph.strokes||[]) {
      let run=[];
      for(let i=0;i<stroke.length;i++) {
        const a=stroke[i],next=stroke[i+1];
        const steps=next?Math.max(1,Math.ceil(Math.hypot(next[0]-a[0],next[1]-a[1])/0.25)):1;
        for(let j=0;j<steps;j++) {
          const t=j/steps,q=next?[a[0]+(next[0]-a[0])*t,a[1]+(next[1]-a[1])*t]:a;
          if(Math.hypot(q[0]-pt[0],q[1]-pt[1])<=radius){changed=true;if(run.length>1)result.push(run);run=[];}
          else run.push([Math.round(q[0]*100)/100,Math.round(q[1]*100)/100]);
        }
      }
      if(run.length>1)result.push(run);
    }
    if(changed){glyph.strokes=result;this.beginGlyphEdit();this.isDirty=true;this.renderGlyphBoard();this.renderGlyphGrid();this.renderTestPreview();}
    return changed;
  }

  clearCurrentGlyph() {
    this.saveUndo();
    this.beginGlyphEdit();
    this.isDirty = true;
    const key = this.getCurrentGlyphKey();
    if (this.fontData.glyphs[key]) {
      this.fontData.glyphs[key].strokes = [];
      this.renderGlyphBoard();
      this.renderGlyphGrid();
      this.renderTestPreview();
    }
  }

  undoStroke() {
    const saved=this.undoStack.pop();
    if(!saved||saved.key!==this.getCurrentGlyphKey())return;
    this.fontData.glyphs[saved.key]=saved.glyph;
    if(this.currentVariant===1)this.pendingGlyphEdit=this.currentChar;
    this.isDirty=true;this.renderGlyphBoard();this.renderGlyphGrid();this.renderTestPreview();
  }

  cloneFromTemplate() {
    if (!this.baseFontData || !this.baseFontData.glyphs) {
      alert("Базовый шрифт ещё не загружен!");
      return;
    }
    const baseGlyph = this.baseFontData.glyphs[this.currentChar];
    if (baseGlyph) {
      const key = this.getCurrentGlyphKey();
      this.saveUndo();
      this.fontData.glyphs[key] = JSON.parse(JSON.stringify(baseGlyph));
      this.beginGlyphEdit();
      this.isDirty = true;
      const slider = document.getElementById('glyph-width-slider');
      const valLabel = document.getElementById('glyph-width-val');
      if (slider && valLabel) {
        slider.value = Math.round(baseGlyph.width || 12.0);
        valLabel.textContent = Math.round(baseGlyph.width || 12.0);
      }
      this.renderGlyphBoard();
      this.renderGlyphGrid();
      this.renderTestPreview();
    } else {
      alert(`Символ "${this.currentChar}" отсутствует в выбранном базовом шаблоне.`);
    }
  }

  connectionsOn(glyph) {
    return !glyph.connections_disabled && (glyph.connections_enabled ?? this.fontData.cursive_enabled ?? false);
  }

  normalizeAnchors(glyph) {
    if (glyph.connections_disabled) return;
    for (const [field, legacy, dx] of [['in_point','join_in',-2],['out_point','join_out',2]]) {
      const pt = glyph[field];
      if (!glyph[legacy]?.point && Array.isArray(pt) && pt.length === 2 && pt.every(Number.isFinite))
        glyph[legacy] = {point: [...pt], handle: [pt[0]+dx,pt[1]]};
    }
  }

  renderTestPreview() {
    for (const glyph of Object.values(this.fontData.glyphs)) this.normalizeAnchors(glyph);
    this.syncInheritedVariants();
    if (!this.testCtx || !this.testCanvas) return;
    const ctx = this.testCtx;
    const w = this.testCanvas.width = 600;
    const input = document.getElementById('builder-test-sentence');
    const sample = input ? input.value : '';
    const scale = 1.5;
    const sampleChars=Array.from(sample);
    let estimateX=14,rows=1;
    for(const ch of sampleChars){if(ch==='\n'){estimateX=14;rows++;continue;}const glyph=ch===this.currentChar?this.getCurrentGlyph():this.fontData.glyphs[ch]||this.baseFontData?.glyphs?.[ch];const advance=(/\s/.test(ch)?8:(glyph?.width||12))*scale+.8;if(estimateX+advance>w-20&&estimateX>14){estimateX=14;rows++;}estimateX+=advance;}
    const h = this.testCanvas.height = Math.max(90,rows*52+25);
    const caretStops=[];let utfIndex=0;


    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, w, h);

    // Subtle lined paper guidelines in preview
    ctx.strokeStyle = '#e2e8f0';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, 25); ctx.lineTo(w, 25);
    ctx.moveTo(0, 60); ctx.lineTo(w, 60);
    ctx.moveTo(0, 80); ctx.lineTo(w, 80);
    ctx.stroke();

    let curX = 14.0;
    let previousJoin = null;
    let baseY = 60.0;

    ctx.strokeStyle = '#1e3a8a'; // fountain pen dark blue
    ctx.lineWidth = 1.9;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    for (let ci = 0; ci < sampleChars.length; ci++) {
      const ch = sampleChars[ci];
      const estimatedGlyph=ch===this.currentChar?this.getCurrentGlyph():this.fontData.glyphs[ch]||this.baseFontData?.glyphs?.[ch];
      const estimatedWidth=(/\s/.test(ch)?8:(estimatedGlyph?.width||12))*scale+.8;
      if(ch!=='\n'&&curX+estimatedWidth>w-20&&curX>14){curX=14;baseY+=52;previousJoin=null;}
      caretStops.push({index:utfIndex,x:curX,y:baseY});utfIndex+=ch.length;
      if(ch==='\n'){curX=14;baseY+=52;previousJoin=null;continue;}
      if (/\s/.test(ch)) {
        previousJoin = null;
        curX += 8.0 * scale;
        continue;
      }

      // Check current font variants and cycle across duplicates
      const v1 = this.fontData.glyphs[ch];
      const v2 = this.fontData.glyphs[`${ch}_v2`];
      const v3 = this.fontData.glyphs[`${ch}_v3`];
      const variants = [v1, v2, v3].filter(g => g && g.strokes && g.strokes.length > 0);
      
      let glyph = null;
      if (variants.length > 0) {
        glyph = variants[0];
      } else if (this.baseFontData && this.baseFontData.glyphs && this.baseFontData.glyphs[ch]) {
        glyph = this.baseFontData.glyphs[ch];
      }

      if(ch===this.currentChar)glyph=this.getCurrentGlyph();
      if (!glyph) {
        previousJoin = null;
        curX += 8.0 * scale;
        continue;
      }

      const gw = glyph.width || 12.0;
      const tr=p=>[curX+p[0]*scale,baseY-p[1]*scale];
      const entry=this.connectionsOn(glyph) && /^\p{L}$/u.test(ch)?glyph.join_in:null;
      if(previousJoin&&entry){const p=tr(entry.point),h=tr(entry.handle||entry.point);ctx.beginPath();ctx.moveTo(...previousJoin.point);ctx.bezierCurveTo(...previousJoin.handle,...h,...p);ctx.stroke();}
      previousJoin=this.connectionsOn(glyph) && /^\p{L}$/u.test(ch)&&glyph.join_out?{point:tr(glyph.join_out.point),handle:tr(glyph.join_out.handle||glyph.join_out.point)}:null;

      for (const stroke of (glyph.strokes || [])) {
        if (!stroke || stroke.length === 0) continue;
        ctx.beginPath();
        const p0x = curX + stroke[0][0] * scale;
        const p0y = baseY - stroke[0][1] * scale;
        ctx.moveTo(p0x, p0y);

        if (stroke.length === 1) {
          ctx.arc(p0x, p0y, 1.2, 0, Math.PI * 2);
          ctx.fillStyle = '#1e3a8a';
          ctx.fill();
        } else {
          for (let i = 1; i < stroke.length; i++) {
            ctx.lineTo(curX + stroke[i][0] * scale, baseY - stroke[i][1] * scale);
          }
          ctx.stroke();
        }
      }

      curX += gw * scale + 0.8;

    }
    caretStops.push({index:utfIndex,x:curX,y:baseY});this.testCaretStops=caretStops;
    if(input && document.activeElement===input){
      const cursor=caretStops.find(p=>p.index===input.selectionStart)||caretStops[caretStops.length-1];
      ctx.save();ctx.strokeStyle='#1673d1';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(cursor.x,cursor.y-33);ctx.lineTo(cursor.x,cursor.y+4);ctx.stroke();ctx.restore();
    }
  }

  async saveCustomFont() {
    this.syncInheritedVariants();
    const nameInput = document.getElementById('custom-font-name');
    if (nameInput && nameInput.value.trim()) {
      this.fontData.name = nameInput.value.trim();
    }

    try {
      const res = await fetch('/api/fonts/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(this.fontData)
      });
      const data = await res.json();
      if (!res.ok || !data.success) throw new Error(data.error || `HTTP ${res.status}`);
      if (data.success) {
        this.fontData.id = data.font_id;
        if(window.fontManager){window.fontManager.fonts[data.font_id]=JSON.parse(JSON.stringify(this.fontData));await window.fontManager.refreshFontList();}
        this.isDirty = false;
        await this.loadAvailableBaseFonts(false);
        alert(`Шрифт "${this.fontData.name}" успешно сохранён!\nОн добавлен в список шрифтов и выбран для печати.`);

        // Refresh editor fonts and select this new font
        if (window.app && window.app.refreshFontList) {
          await window.app.refreshFontList();
          const select = document.getElementById('font-select');
          if (select) {
            select.value = data.font_id || this.fontData.id;
            if (window.editor) {
              window.editor.fontId = select.value;
              window.editor.triggerRecompile();
            }
          }
        }
      }
    } catch (e) {
      alert("Ошибка при сохранении шрифта: " + e);
    }
  }

  _initEvents() {
    // Base template selector
    document.getElementById('builder-base-font-select')?.addEventListener('change', async (e) => {
      const selected = e.target.value;
      if (this.isDirty && !confirm('Заменить несохранённые изменения выбранным почерком?')) {
        e.target.value = this.baseFontId;
        return;
      }
      if (!await this.loadBaseFontData(selected, true)) e.target.value = this.baseFontId;
    });

    // Copy all from template button
    document.getElementById('btn-load-all-template')?.addEventListener('click', () => {
      this.copyAllFromTemplate();
    });

    // Category tabs
    document.querySelectorAll('.glyph-cat-btn').forEach(btn => {
      btn.addEventListener('click', (e) => {
        document.querySelectorAll('.glyph-cat-btn').forEach(b => b.classList.remove('active'));
        e.target.classList.add('active');
        this.currentCategory = e.target.getAttribute('data-cat');
        this.renderGlyphGrid();
        const first = (this.categories[this.currentCategory] || "")[0];
        if (first) this.selectChar(first);
      });
    });

        const boundsSlider=document.getElementById('glyph-bounds-slider');
        const boundsMin=-16, boundsMax=40, boundsStep=0.1;
        let activeBoundThumb=null;
        const boundaryValueFromPointer=(clientX)=>{
          const rect=boundsSlider.getBoundingClientRect();
          const usable=Math.max(1,rect.width-20);
          const ratio=Math.max(0,Math.min(1,(clientX-rect.left-10)/usable));
          const raw=boundsMin+ratio*(boundsMax-boundsMin);
          return Math.round(raw/boundsStep)*boundsStep;
        };
        const startBoundaryGesture=(side,el,pointerId)=>{
          activeBoundThumb=side;
          this.boundaryGesture=true;
          this.boundaryGestureSaved=false;
          el.classList.add('dragging');
          el.style.zIndex=3;
          document.getElementById('glyph-bound-'+(side==='left'?'right':'left')).style.zIndex=2;
          if(pointerId!=null && el.setPointerCapture){try{el.setPointerCapture(pointerId);}catch(err){}}
        };
        for(const side of ['left','right']) {
          const el=document.getElementById('glyph-bound-'+side);
          el.addEventListener('pointerdown',(e)=>{e.preventDefault();startBoundaryGesture(side,el,e.pointerId);});
          el.addEventListener('pointermove',(e)=>{
            if(activeBoundThumb!==side)return;
            e.preventDefault();
            this.setBoundary(side,boundaryValueFromPointer(e.clientX));
          });
          el.addEventListener('keydown',(e)=>{
            const keys=['ArrowLeft','ArrowDown','ArrowRight','ArrowUp','Home','End'];
            if(!keys.includes(e.key))return;
            e.preventDefault();
            const g=this.getCurrentGlyph(), left=Number(g._editorLeft)||0, right=left+(g.width||12);
            let next=side==='left'?left:right;
            if(e.key==='Home') next=boundsMin;
            else if(e.key==='End') next=boundsMax;
            else next += (e.key==='ArrowLeft'||e.key==='ArrowDown'?-boundsStep:boundsStep);
            this.boundaryGesture=true;this.boundaryGestureSaved=false;
            this.setBoundary(side,Math.round(next*10)/10);
            this.boundaryGesture=false;this.boundaryGestureSaved=false;
          });
        }
        boundsSlider.addEventListener('pointerdown',(e)=>{
          if(e.target.classList.contains('bounds-thumb'))return;
          const value=boundaryValueFromPointer(e.clientX);
          const g=this.getCurrentGlyph(), left=Number(g._editorLeft)||0, right=left+(g.width||12);
          const side=Math.abs(value-left)<=Math.abs(value-right)?'left':'right';
          const el=document.getElementById('glyph-bound-'+side);
          startBoundaryGesture(side,el,e.pointerId);
          this.setBoundary(side,value);
        });
        boundsSlider.addEventListener('pointermove',(e)=>{
          if(!activeBoundThumb || e.target.classList.contains('bounds-thumb'))return;
          e.preventDefault();
          this.setBoundary(activeBoundThumb,boundaryValueFromPointer(e.clientX));
        });
        const finishBoundary=()=>{
          document.querySelectorAll('.bounds-thumb.dragging').forEach(el=>el.classList.remove('dragging'));
          activeBoundThumb=null;
          this.boundaryGesture=false;
          this.boundaryGestureSaved=false;
        };
        window.addEventListener('pointerup',finishBoundary);
        window.addEventListener('pointercancel',finishBoundary);


    // Character width slider
    const wSlider = document.getElementById('glyph-width-slider');
    const wVal = document.getElementById('glyph-width-val');
    if (wSlider && wVal) {
      wSlider.addEventListener('input', (e) => {
        const val = parseFloat(e.target.value);
        wVal.textContent = val;
        if (this.getCurrentGlyph()) {
    this.beginGlyphEdit();
          this.getCurrentGlyph().width = val;
          this.isDirty = true;
          this.renderGlyphBoard();
          this.renderTestPreview();
        }
      });
    }

    // Variant selector buttons
    document.querySelectorAll('.btn-glyph-variant').forEach(btn => {
      btn.addEventListener('click', (e) => {
        this.selectVariant(e.target.getAttribute('data-variant'));
      });
    });

    // Buttons
    document.getElementById('btn-glyph-clear')?.addEventListener('click', () => this.clearCurrentGlyph());
    document.getElementById('btn-glyph-undo')?.addEventListener('click', () => this.undoStroke());
    document.getElementById('btn-glyph-clone-base')?.addEventListener('click', () => this.cloneFromTemplate());
    document.getElementById('btn-save-custom-font')?.addEventListener('click', () => this.saveCustomFont());

    // Live test sentence input
    const testInput=document.getElementById('builder-test-sentence');
    for(const event of ['input','click','keyup','select','focus','blur'])testInput?.addEventListener(event,()=>this.renderTestPreview());
    this.testCanvas?.addEventListener('pointerdown',event=>{
      if(!testInput||!this.testCaretStops?.length)return;
      event.preventDefault();const rect=this.testCanvas.getBoundingClientRect(),x=(event.clientX-rect.left)*this.testCanvas.width/rect.width,y=(event.clientY-rect.top)*this.testCanvas.height/rect.height;
      let nearest=this.testCaretStops[0],distance=Infinity;for(const p of this.testCaretStops){const d=(x-p.x)**2+((y-(p.y-15))*2)**2;if(d<distance){nearest=p;distance=d;}}
      testInput.focus();testInput.setSelectionRange(nearest.index,nearest.index);this.renderTestPreview();
    });

    // Canvas pointer events (mouse + stylus + touch)
    const canvas = this.canvas;
    if (!canvas) return;
    canvas.style.touchAction = 'none';

    const getCanvasPoint = (e) => {
      const rect = canvas.getBoundingClientRect();
      const scaleX = canvas.width / rect.width;
      const scaleY = canvas.height / rect.height;
      const screenX = (e.clientX - rect.left) * scaleX;
      const screenY = (e.clientY - rect.top) * scaleY;

      const glyph = this.getCurrentGlyph();
      const startX = this.getStartX(glyph.width || 12.0);
      return this.screenToFont(screenX, screenY, startX);
    };

    canvas.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      this.saveUndo();
      canvas.setPointerCapture(e.pointerId);
      this.isDrawing = true;
      const pt = getCanvasPoint(e);
      this.currentStroke = [pt];
      this.renderGlyphBoard();
    });

    canvas.addEventListener('pointermove', (e) => {
      if (!this.isDrawing) return;
      e.preventDefault();
      const pt = getCanvasPoint(e);
      const last = this.currentStroke[this.currentStroke.length - 1];
      if (Math.hypot(pt[0] - last[0], pt[1] - last[1]) > 0.3) {
        this.currentStroke.push(pt);
        this.renderGlyphBoard();
      }
    });

    const finishStroke = (e) => {
      if (!this.isDrawing) return;
      this.isDrawing = false;
      try { canvas.releasePointerCapture(e.pointerId); } catch (_) {}

      if (this.currentStroke.length > 0) {
        const glyph = this.getCurrentGlyph();
        // If single point (click / dot), add micro-line so plotter leaves an ink dot
        if (this.currentStroke.length === 1) {
          const pt = this.currentStroke[0];
          this.currentStroke.push([roundNum(pt[0] + 0.15, 2), pt[1]]);
        }
    this.beginGlyphEdit();
        // A drawn accent or tall ascender must not trigger the legacy capital-size correction.
        if (!glyph.strokes.length) glyph.native_lowercase = true;
        glyph.strokes.push(this.currentStroke);
        this.isDirty = true;
      }
      this.currentStroke = [];
      this.renderGlyphBoard();
      this.renderGlyphGrid();
      this.renderTestPreview();
    };

    canvas.addEventListener('pointerup', finishStroke);
    canvas.addEventListener('pointercancel', finishStroke);
  }
}

function roundNum(val, dec) {
  const p = Math.pow(10, dec);
  return Math.round(val * p) / p;
}
