const galleryEscape=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// Vector SVG renderer for alphabet specimen cards
function generateGlyphSvg(glyph, capH = 20.0, desc = -10.0, color = '#1e3a8a') {
  if (!glyph || !glyph.strokes || glyph.strokes.length === 0) {
    return '<div class="card-empty-placeholder">—</div>';
  }
  const gw = Math.max(6.0, glyph.width || 12.0);
  const pad = 2.5;
  const totalH = Math.max(24.0, capH - desc);
  const viewW = gw + pad * 2;
  const viewH = totalH + pad * 2;
  const baselineSvgY = pad + capH;
  const capSvgY = pad;

  let paths = [];
  for (const st of glyph.strokes) {
    if (!st || st.length === 0) continue;
    if (st.length === 1) {
      const px = pad + st[0][0];
      const py = pad + (capH - st[0][1]);
      paths.push(`M ${px.toFixed(1)} ${py.toFixed(1)} A 1 1 0 1 0 ${(px + 0.1).toFixed(1)} ${py.toFixed(1)}`);
    } else {
      const pts = st.map(p => `${(pad + p[0]).toFixed(1)},${(pad + (capH - p[1])).toFixed(1)}`);
      paths.push(`M ${pts.join(' L ')}`);
    }
  }

  return `
    <svg viewBox="0 0 ${viewW.toFixed(1)} ${viewH.toFixed(1)}" xmlns="http://www.w3.org/2000/svg">
      <line x1="0" y1="${baselineSvgY.toFixed(1)}" x2="${viewW.toFixed(1)}" y2="${baselineSvgY.toFixed(1)}" stroke="#bbf7d0" stroke-width="0.8" stroke-dasharray="2,2"/>
      <line x1="0" y1="${capSvgY.toFixed(1)}" x2="${viewW.toFixed(1)}" y2="${capSvgY.toFixed(1)}" stroke="#bae6fd" stroke-width="0.8" stroke-dasharray="2,2"/>
      <path d="${paths.join(' ')}" stroke="${color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
    </svg>
  `;
}

/**
 * FontManager - Manages font collection, displays alphabet specimen with all handwriting variants,
 * live preview phrases, and switching fonts for editing or document writing.
 */
class FontManager {
  constructor() {
    this.modal = document.getElementById('font-manager-modal');
    this.fonts = {}; // cache of id -> font object
    this.fontList = []; // list of {id, name, path, author, ...}
    this.selectedFontId = null;
    this.activeCategory = 'all';
    this.searchQuery = '';
    this.initialized = false;

    this.initEventListeners();
  }

  initEventListeners() {
    // Open triggers
    const openBtn1 = document.getElementById('btn-open-font-manager');
    const openBtn2 = document.getElementById('btn-open-font-manager-from-editor');
    const openBtn3 = document.getElementById('btn-sidebar-font-manager');
    const closeBtn = document.getElementById('btn-close-font-manager');

    openBtn1?.addEventListener('click', () => this.open());
    openBtn2?.addEventListener('click', () => this.open());
    openBtn3?.addEventListener('click', () => this.open());
    closeBtn?.addEventListener('click', () => this.close());

    this.modal?.addEventListener('click', (e) => {
      if (e.target === this.modal) this.close();
    });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && this.modal && this.modal.classList.contains('active')) {
        this.close();
      }
    });

    // Mobile select
    const mobSelect = document.getElementById('font-manager-mobile-select');
    mobSelect?.addEventListener('change', (e) => {
      this.selectFont(e.target.value);
    });

    // Category filter tabs
    document.querySelectorAll('.specimen-cat-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('.specimen-cat-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        this.activeCategory = btn.getAttribute('data-sec') || 'all';
        this.renderAlphabet();
      });
    });

    // Search
    const searchInput = document.getElementById('specimen-search-input');
    searchInput?.addEventListener('input', (e) => {
      this.searchQuery = e.target.value.trim().toLowerCase();
      this.renderAlphabet();
    });

    // Live phrase test input
    const testInput = document.getElementById('specimen-test-text');
    testInput?.addEventListener('input', () => {
      this.renderSentenceTest();
    });

    // Actions
    document.getElementById('btn-specimen-use-document')?.addEventListener('click', () => {
      if (!this.selectedFontId) return;
      const select = document.getElementById('font-select');
      if (select) {
        select.value = this.selectedFontId;
        select.dispatchEvent(new Event('change'));
      }
      if (window.editor && typeof window.editor.setFont === 'function') {
        window.editor.setFont(this.selectedFontId);
      }
      // Switch to Document tab
      const tabBtn = document.querySelector('[data-tab="editor"]');
      if (tabBtn) tabBtn.click();
      this.close();
      if (typeof showToast === 'function') {
        const font = this.fonts[this.selectedFontId];
        showToast(`Шрифт "${font?.name || this.selectedFontId}" выбран для документа!`);
      }
    });

    document.getElementById('btn-specimen-use-builder')?.addEventListener('click', async () => {
      if (!this.selectedFontId) return;
      const font = await this.getFont(this.selectedFontId);
      if (!font || !font.glyphs) return;

      if (!await this.editSelected()) return;

      // Switch to Font Creator tab
      const tabBtn = document.querySelector('[data-tab="font-creator"]');
      if (tabBtn) tabBtn.click();
      this.close();
      if (typeof showToast === 'function') {
        showToast(`Шрифт "${font.name}" загружен в Конструктор!`);
      }
    });

    document.getElementById('btn-specimen-export-plotfont')?.addEventListener('click', () => {
      this.exportFont('plotfont');
    });

    document.getElementById('btn-specimen-export-json')?.addEventListener('click', () => {
      this.exportFont('json');
    });

    // Import inside Font Manager
    const mgrImportBtn = document.getElementById('btn-font-manager-import');
    const mgrFileInput = document.getElementById('file-font-manager-import');
    mgrImportBtn?.addEventListener('click', () => mgrFileInput?.click());
    mgrFileInput?.addEventListener('change', (e) => {
      if (e.target.files && e.target.files[0]) {
        this.importFont(e.target.files[0]);
        mgrFileInput.value = '';
      }
    });
  }

  async editSelected(fontId = this.selectedFontId, {keepWorking = false} = {}) {
    const b=window.fontBuilder;
    if (!b) return false;
    if (keepWorking && b.fontData.id === fontId) return true;
    if (b.isDirty && !confirm('Заменить несохранённые изменения в конструкторе выбранным шрифтом?')) return false;
    if (!await b.loadBaseFontData(fontId, true)) return false;
    if(b.baseFontData.is_user){
      b.fontData=JSON.parse(JSON.stringify(b.baseFontData));
      b.undoStack=[];b.pendingGlyphEdit=null;
      b.setStatus('Редактирование почерка. «Сохранить в приложении» обновит этот почерк.');
    } else b.fontData.name=(b.baseFontData.name || 'Шрифт')+' (Копия)';
    document.getElementById('custom-font-name').value=b.fontData.name;
    b.renderTestPreview();
    return true;
  }

  async open() {
    if (!this.modal) return;
    this.modal.classList.add('active');
    this.fonts = {};
    await this.refreshFontList();

    // Default select current font from editor or builder, or first available
    let defaultId = null;
    const wordSelect = document.getElementById('font-select');
    if (wordSelect && wordSelect.value && this.fonts[wordSelect.value]) {
      defaultId = wordSelect.value;
    } else if (this.selectedFontId && this.fonts[this.selectedFontId]) {
      defaultId = this.selectedFontId;
    } else if (this.fontList.length > 0) {
      defaultId = this.fontList[0].id;
    }

    if (defaultId) {
      this.selectFont(defaultId);
    }
  }

  close() {
    if (!this.modal) return;
    this.modal.classList.remove('active');
  }

  async refreshFontList() {
    try {
      const resp = await fetch('/api/fonts');
      if (resp.ok) {
        this.fontList = await resp.json();
      }
    } catch (e) {
      console.warn("Could not fetch /api/fonts:", e);
    }

    // Populate sidebar and mobile select
    const listContainer = document.getElementById('font-manager-list');
    const mobileSelect = document.getElementById('font-manager-mobile-select');
    const badge = document.getElementById('font-manager-count-badge');
    if (listContainer) listContainer.innerHTML = '';
    if (mobileSelect) mobileSelect.innerHTML = '';
    if (badge) badge.textContent = this.fontList.length;

    for (const f of this.fontList) {
      // Desktop item
      if (listContainer) {
        const item = document.createElement('button');
        item.type = 'button';
        item.style.width = '100%';
        item.style.textAlign = 'left';
        item.className = 'font-list-item' + (f.id === this.selectedFontId ? ' active' : '');
        item.setAttribute('data-fid', f.id);
        item.innerHTML = `
          <div class="font-item-name">${galleryEscape(f.name || f.id)}</div>
          <div class="font-item-meta">
            <span>${f.is_user ? '👤 Пользовательский' : '📚 Встроенный'}</span>
          </div>
        `;
        item.addEventListener('click', () => this.selectFont(f.id));
        listContainer.appendChild(item);
      }

      // Mobile option
      if (mobileSelect) {
        const opt = document.createElement('option');
        opt.value = f.id;
        opt.textContent = f.name || f.id;
        if (f.id === this.selectedFontId) opt.selected = true;
        mobileSelect.appendChild(opt);
      }
    }
  }

  async getFont(fontId) {
    if (this.fonts[fontId]) return this.fonts[fontId];
    try {
      const resp = await fetch(`/api/fonts/${encodeURIComponent(fontId)}`);
      if (resp.ok) {
        const data = await resp.json();
        const font = data.font || data;
        this.fonts[fontId] = font;
        return font;
      }
    } catch (e) {
      console.error(`Error loading font ${fontId}:`, e);
    }
    return null;
  }

  async selectFont(fontId) {
    this.selectedFontId = fontId;

    // Update active highlight in sidebar
    document.querySelectorAll('.font-list-item').forEach(el => {
      el.classList.toggle('active', el.getAttribute('data-fid') === fontId);
      el.setAttribute('aria-pressed', String(el.getAttribute('data-fid') === fontId));
    });

    const mobSelect = document.getElementById('font-manager-mobile-select');
    if (mobSelect) mobSelect.value = fontId;

    const font = await this.getFont(fontId);
    if (!font || this.selectedFontId !== fontId) return;

    // Banner details
    const nameEl = document.getElementById('specimen-font-name');
    if (nameEl) nameEl.textContent = font.name || fontId;

    const glyphs = font.glyphs || {};
    const glyphCount = Object.keys(glyphs).length;
    const varCount = Object.keys(glyphs).filter(k => k.includes('_v')).length;

    const countEl = document.getElementById('specimen-glyph-count');
    if (countEl) countEl.textContent = glyphCount;

    const capEl = document.getElementById('specimen-cap-height');
    if (capEl) capEl.textContent = font.cap_height || 20;

    const authorEl = document.getElementById('specimen-author');
    if (authorEl) authorEl.textContent = font.author || "KX-02";

    const varBadge = document.getElementById('specimen-variant-badge');
    if (varBadge) {
      varBadge.style.display = varCount > 0 ? 'inline-block' : 'none';
      varBadge.textContent = `🔀 Вариантов букв: ${varCount}`;
    }

    this.renderAlphabet();
    this.renderSentenceTest();
  }

  renderAlphabet() {
    const container = document.getElementById('specimen-alphabet-container');
    if (!container) return;
    container.innerHTML = '';

    const font = this.fonts[this.selectedFontId];
    if (!font || !font.glyphs) {
      container.innerHTML = '<div style="padding: 24px; color: #94a3b8; text-align: center;">Загрузка символов…</div>';
      return;
    }

    const glyphs = font.glyphs;
    const capH = font.cap_height || 20.0;
    const desc = font.descender ?? -10.0;

    const sections = [
      {
        id: 'ru',
        title: 'Русский алфавит (Кириллица)',
        chars: "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя"
      },
      {
        id: 'en',
        title: 'Английский алфавит (Латиница)',
        chars: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
      },
      {
        id: 'digits_punct',
        title: 'Цифры и знаки препинания',
        chars: "0123456789.,:;!?-+=/()\"'%@#$^&*~`"
      },
      {
        id: 'math',
        title: 'Математические символы, степени и греческие буквы',
        chars: "αβγδεζηθικλμνξοπρσςτυφχψωΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉+-=±×÷·<>≤≥≠∞√∫∑∂"
      }
    ];

    const mathSection=sections.find(s=>s.id==='math');
    if(mathSection)mathSection.chars=[...new Set(Array.from(mathSection.chars+'ϑϕϵϖϱϰ⁺⁻⁼⁽⁾₊₋₌₍₎'+Object.values(window.mathSymbolCatalog?.groups||{}).map(g=>g.chars).join('')))].join('');
    const known=new Set(sections.flatMap(s=>Array.from(s.chars)));
    const custom=[...new Set([...(font.custom_symbols||[]),...Object.keys(glyphs).filter(k=>Array.from(k).length===1&&!known.has(k))])];
    if(custom.length)sections.push({id:'custom',title:'Свои символы',chars:custom.join('')});
    let totalRendered = 0;

    for (const sec of sections) {
      if (this.activeCategory !== 'all' && this.activeCategory !== 'variants' && this.activeCategory !== sec.id) {
        continue;
      }

      const matchingChars = [];
      for (const ch of sec.chars) {
        const v1 = glyphs[ch];
        const v2 = glyphs[`${ch}_v2`];
        const v3 = glyphs[`${ch}_v3`];
        const hasAny = (v1 && v1.strokes && v1.strokes.length > 0) || (v2 && v2.strokes && v2.strokes.length > 0);

        if (!hasAny && !v1) continue;

        const hasMultipleVariants = (v2 && v2.strokes && v2.strokes.length > 0) || (v3 && v3.strokes && v3.strokes.length > 0);

        if (this.activeCategory === 'variants' && !hasMultipleVariants) {
          continue;
        }

        if (this.searchQuery) {
          if (!ch.toLowerCase().includes(this.searchQuery)) continue;
        }

        matchingChars.push({ ch, v1, v2, v3, hasMultipleVariants });
      }

      if (matchingChars.length === 0) continue;

      totalRendered += matchingChars.length;

      const secBlock = document.createElement('div');
      secBlock.className = 'specimen-section';

      const secTitle = document.createElement('div');
      secTitle.className = 'specimen-section-title';
      secTitle.innerHTML = `<span>${sec.title}</span> <span style="font-size: 11px; font-weight: 500; color: #94a3b8;">(${matchingChars.length})</span>`;
      secBlock.appendChild(secTitle);

      const grid = document.createElement('div');
      grid.className = 'specimen-grid';

      for (const item of matchingChars) {
        const ch = item.ch;

        if (item.hasMultipleVariants) {
          const cluster = document.createElement('div');
          cluster.className = 'specimen-variant-cluster';

          const clusterHead = document.createElement('div');
          clusterHead.className = 'variant-cluster-header';
          clusterHead.innerHTML = `
            <div style="display: flex; align-items: center; gap: 6px;">
              <span style="font-weight: 700; font-size: 14px; color: #1e40af;">[ ${galleryEscape(ch)} ]</span>
              <span style="font-size: 10.5px; font-weight: 600; color: #16a34a; background: #dcfce7; padding: 1px 6px; border-radius: 4px;">🔀 Варианты написания</span>
            </div>
            <span style="font-size: 10px; color: #64748b;">нажмите для редактирования</span>
          `;
          cluster.appendChild(clusterHead);

          const row = document.createElement('div');
          row.className = 'variant-cluster-row';

          // Var 1
          row.appendChild(this.createCard(ch, 1, item.v1, capH, desc));

          // Var 2
          if (item.v2 && item.v2.strokes && item.v2.strokes.length > 0) {
            row.appendChild(this.createCard(ch, 2, item.v2, capH, desc));
          }

          // Var 3
          if (item.v3 && item.v3.strokes && item.v3.strokes.length > 0) {
            row.appendChild(this.createCard(ch, 3, item.v3, capH, desc));
          }

          cluster.appendChild(row);
          grid.appendChild(cluster);
        } else {
          grid.appendChild(this.createCard(ch, 1, item.v1, capH, desc));
        }
      }

      secBlock.appendChild(grid);
      container.appendChild(secBlock);
    }

    if (totalRendered === 0) {
      container.innerHTML = `
        <div style="padding: 40px 20px; text-align: center; color: #64748b;">
          <div style="font-size: 28px; margin-bottom: 8px;">🔍</div>
          <div style="font-weight: 600; font-size: 14px;">Ничего не найдено</div>
          <div style="font-size: 12px; margin-top: 4px;">Попробуйте выбрать другую вкладку или изменить поисковый запрос</div>
        </div>
      `;
    }
  }

  createCard(char, variantNum, glyph, capH, desc) {
    const card = document.createElement('div');
    card.className = 'specimen-card';
    card.title = `Нажмите, чтобы открыть букву "${char}" (вар. ${variantNum}) в Конструкторе`;

    const badgeClass = variantNum === 1 ? 'var1' : (variantNum === 2 ? 'var2' : 'var3');
    const badgeLabel = variantNum === 1 ? 'Вар. 1' : `Вар. ${variantNum}`;
    const widthMm = glyph ? Math.round(glyph.width || 12.0) : 12;

    card.innerHTML = `
      <div class="specimen-card-header">
        <span class="card-char-label">${galleryEscape(char)}</span>
        <span class="card-var-badge ${badgeClass}">${badgeLabel}</span>
      </div>
      <div class="card-svg-wrap">
        ${generateGlyphSvg(glyph, capH, desc, '#1e3a8a')}
      </div>
      <span class="card-width-label">${widthMm} мм</span>
    `;

    const edit = card.querySelector('.card-svg-wrap');
    edit.setAttribute('role', 'button');
    edit.setAttribute('aria-label', `Редактировать символ ${char}, вариант ${variantNum}`);
    edit.tabIndex = 0;
    edit.addEventListener('keydown', event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        event.stopPropagation();
        card.click();
      }
    });
    card.addEventListener('click', async () => {
      if (!await this.editSelected()) return;
      // Switch to font creator tab and select this glyph & variant
      const tabBtn = document.querySelector('[data-tab="font-creator"]');
      if (tabBtn) tabBtn.click();
      if (window.fontBuilder) {
        window.fontBuilder.selectChar(char, variantNum);
      }
      this.close();
      if (typeof showToast === 'function') {
        showToast(`Буква "${char}" (Вариант ${variantNum}) открыта на холсте`);
      }
    });

    return card;
  }

  renderSentenceTest() {
    const canvas = document.getElementById('specimen-test-canvas');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const w = canvas.width;
    const h = canvas.height;

    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, w, h);

    const font = this.fonts[this.selectedFontId];
    if (!font || !font.glyphs) return;

    ctx.strokeStyle = '#e2e8f0';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, 50); ctx.lineTo(w, 50);
    ctx.stroke();

    const sentence = (document.getElementById('specimen-test-text')?.value || "Привет мир");
    const scale = 1.9;
    const baseY = 50;
    let curX = 14;

    ctx.save();
    ctx.strokeStyle = '#1e3a8a';
    ctx.lineWidth = 1.8;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    const sentenceChars=Array.from(sentence);
    for (let i = 0; i < sentenceChars.length; i++) {
      const ch = sentenceChars[i];
      if (ch === ' ') {
        curX += 7.0 * scale;
        continue;
      }

      const v1 = font.glyphs[ch];
      const v2 = font.glyphs[`${ch}_v2`];
      const v3 = font.glyphs[`${ch}_v3`];
      const variants = [v1, v2, v3].filter(g => g && g.strokes && g.strokes.length > 0);
      const glyph = variants.length > 0 ? variants[i % variants.length] : (font.glyphs[ch] || null);
      if (!glyph) {
        curX += 9.0 * scale;
        continue;
      }

      const gw = glyph.width || 12.0;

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
          for (let sI = 1; sI < stroke.length; sI++) {
            ctx.lineTo(curX + stroke[sI][0] * scale, baseY - stroke[sI][1] * scale);
          }
          ctx.stroke();
        }
      }

      curX += gw * scale + 0.8;
      if (curX > w - 20) break;
    }
    ctx.restore();
  }

  exportFont(format = 'plotfont') {
    const font = this.fonts[this.selectedFontId];
    if (!font) return;
    const safeName = (font.name || "font").replace(/[^\wа-яА-ЯёЁ-]/g, '_');
    const ext = (format === 'json') ? 'json' : 'plotfont';
    const filename = `${safeName}.${ext}`;

    const cleanedData = JSON.parse(JSON.stringify(font));
    if (cleanedData.glyphs) {
      for (const [k, g] of Object.entries(cleanedData.glyphs)) {
        if ((k.endsWith('_v2') || k.endsWith('_v3')) && (!g.strokes || g.strokes.length === 0)) {
          delete cleanedData.glyphs[k];
        }
      }
    }

    const jsonStr = JSON.stringify(cleanedData, null, 2);
    const blob = new Blob([jsonStr], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  importFont(file) {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async (e) => {
      try {
        const parsed = JSON.parse(e.target.result);
        const data = parsed.font || parsed;
        if (!data.glyphs || typeof data.glyphs !== 'object') {
          alert("Ошибка: не найден ключ 'glyphs' в файле шрифта");
          return;
        }
        const newId = data.id || ('user_' + Date.now().toString(36));
        const fontObj = {
          id: newId,
          name: data.name || file.name.replace(/\.[^/.]+$/, ''),
          author: data.author || 'User',
          is_user: true,
          cap_height: data.cap_height || 20.0,
          descender: data.descender ?? -10.0,
          default_width: data.default_width || 12.0,
          cursive_enabled: data.cursive_enabled === true,
          glyphs: data.glyphs
        };

        fontObj.id='user_gallery_'+Date.now().toString(36);
        const response=await fetch('/api/fonts/save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(fontObj)});
        const result=await response.json();
        if (!response.ok || !result.success) throw Error(result.error || 'Не удалось сохранить шрифт');
        await this.refreshFontList();
        await this.selectFont(result.font_id);
        await window.fontBuilder?.loadAvailableBaseFonts(false);

        if (typeof showToast === 'function') {
          showToast(`Шрифт "${fontObj.name}" успешно загружен в коллекцию!`);
        }
      } catch (err) {
        alert("Ошибка чтения файла шрифта: " + err.message);
      }
    };
    reader.readAsText(file);
  }
}

// Auto-initialize FontManager on DOMContentLoaded if modal is present
if (typeof window !== 'undefined') {
  document.addEventListener('DOMContentLoaded', () => {
    if (document.getElementById('font-manager-modal') && !window.fontManager) {
      window.fontManager = new FontManager();
    }
  });
}

