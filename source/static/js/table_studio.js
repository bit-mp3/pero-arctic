/* Arctic tables: a logical spreadsheet with page-specific, non-printing guides. */
(() => {
  'use strict';
  const lang = () => document.documentElement.lang === 'en' ? 'en' : 'ru';
  const tr = (ru, en) => lang() === 'en' ? en : ru;
  const MAX_ROWS = 1000, MAX_COLS = 64, MAX_CELLS = 12000, MAX_TEXT = 4096;
  const clone = obj => JSON.parse(JSON.stringify(obj));
  const sum = values => values.reduce((n, v) => n + v, 0);
  const mm = n => Math.round(n * 1000) / 1000;
  const display = n => mm(n).toLocaleString(lang(), {maximumFractionDigits:3});
  const clamp = (n, low, high) => Math.max(low, Math.min(high, n));
  const letters = c => (c >= 26 ? letters(Math.floor(c / 26) - 1) : '') + String.fromCharCode(65 + c % 26);
  const address = (r, c) => letters(c) + (r + 1);
  const pageOf = ed => ({width: ed.pageWidth, height: ed.pageHeight, margin_top: ed.marginTop,
                          margin_bottom: ed.marginBottom, margin_left: ed.marginLeft, margin_right: ed.marginRight});
  const newId = () => 'table_' + crypto.randomUUID();
  const totalWidth = ed => Math.max(1, ed.pageWidth - ed.marginLeft - ed.marginRight);
  const blank = (rows, cols) => Array.from({length: rows}, () => Array(cols).fill(''));
  const checkSize = (rows, cols) => {
    if (!Number.isInteger(rows) || !Number.isInteger(cols) || rows < 1 || cols < 1 ||
        rows > MAX_ROWS || cols > MAX_COLS || rows * cols > MAX_CELLS) {
      throw new Error(tr('Максимум 1 000 строк, 64 столбца и 12 000 ячеек.', 'Use up to 1,000 rows, 64 columns and 12,000 cells.'));
    }
  };
  function fit(values, target) {
    const total = sum(values);
    const fitted = values.map(v => mm(v * target / total));
    fitted[fitted.length - 1] = mm(fitted.at(-1) + target - sum(fitted));
    if (fitted.some(n => !Number.isFinite(n) || n < .5 || n > 2000)) {
      throw new Error(tr('Размер каждой строки и столбца должен быть не меньше 0,5 мм.', 'Rows and columns must measure at least 0.5 mm.'));
    }
    return fitted;
  }

  function tableModel(ed, source = {}, page = ed.activePageIdx) {
    const rows = source.rows ?? 5, cols = source.cols ?? 4;
    checkSize(rows, cols);
    const rowHeight = source.row_height_mm ?? 10;
    const defaults = blank(rows, cols);
    const t = {
      id: source.id || newId(), rows, cols, page: source.page ?? page,
      ...(source.word_block===true?{word_block:true}:{}),
      ...(source.clip_lines===true?{clip_lines:true}:{}),
      ...(source.word_block===true&&source.word_anchor?{word_anchor:{...source.word_anchor}}:{}),
      col_widths_mm: source.col_widths_mm?.length === cols ? source.col_widths_mm.slice() :
        fit(Array(cols).fill(1), Math.min(totalWidth(ed), cols * 32)),
      continuation_y_mm: {...source.continuation_y_mm},
      row_height_mm: rowHeight,
      row_heights_mm: source.row_heights_mm?.length === rows ? source.row_heights_mm.slice() : Array(rows).fill(rowHeight),
      cells_data: defaults.map((row, r) => row.map((_, c) => String(source.cells_data?.[r]?.[c] ?? ''))),
      alignments: {...source.alignments}, align: source.align || 'left', valign: source.valign || 'center',
      merges: clone(source.merges || []), header_rows: source.header_rows ?? (source.header_row === false ? 0 : 1),
      repeat_header: source.repeat_header !== false, double_header: source.double_header ?? !!source.id,
      draw_grid: source.draw_grid !== false, wrap: source.wrap !== false, wrap_margin: source.wrap_margin ?? 1,
      font_size_mm: source.font_size_mm ?? (source.id ? Math.min(6.5, rowHeight * .55) : 4.5),
      x: source.x ?? ed.marginLeft, y: source.y ?? ed.marginTop
    };
    return sync(t);
  }

  function sync(t) {
    t.width = mm(sum(t.col_widths_mm));
    t.height = mm(sum(t.row_heights_mm));
    t.row_height_mm = t.row_heights_mm[0];
    t.header_rows = Math.min(t.rows, t.header_rows);
    t.header_row = t.header_rows > 0;
    return t;
  }

  function fromSheet(ed, s, page) {
    const t = tableModel(ed, {...s, id: newId(), page});
    if (!s.form) {
      t.x = ed.marginLeft;
      t.y = ed.marginTop;
      if (t.width > totalWidth(ed)) t.col_widths_mm = fit(t.col_widths_mm, totalWidth(ed));
    }
    return sync(t);
  }

  function range(a, b) {
    return {r0: Math.min(a.r, b.r), c0: Math.min(a.c, b.c), r1: Math.max(a.r, b.r), c1: Math.max(a.c, b.c)};
  }
  function contains(rect, r, c) {
    return r >= rect.r0 && r <= rect.r1 && c >= rect.c0 && c <= rect.c1;
  }
  function touches(rect, m) {
    return m.r <= rect.r1 && m.r + m.rows > rect.r0 && m.c <= rect.c1 && m.c + m.cols > rect.c0;
  }
  function expand(t, rect) {
    let prev;
    do {
      prev = {...rect};
      for (const m of t.merges) {
        if (!touches(rect, m)) continue;
        rect.r0 = Math.min(rect.r0, m.r);
        rect.c0 = Math.min(rect.c0, m.c);
        rect.r1 = Math.max(rect.r1, m.r + m.rows - 1);
        rect.c1 = Math.max(rect.c1, m.c + m.cols - 1);
      }
    } while (Object.keys(prev).some(k => prev[k] !== rect[k]));
    return rect;
  }
  function cellsIn(rect, op) {
    for (let r = rect.r0; r <= rect.r1; r++)
      for (let c = rect.c0; c <= rect.c1; c++) op(r, c);
  }
  function owners(t) {
    const out = new Map();
    for (const m of t.merges) {
      for (let y = m.r; y < m.r + m.rows; y++) {
        for (let x = m.c; x < m.c + m.cols; x++) out.set(y + ':' + x, m);
      }
    }
    return out;
  }

  // Inserting through an existing span expands it. Deleting its anchor preserves its text.
  function splice(t, axis, at, remove = false) {
    const vertical = axis === 'r', dim = vertical ? 'rows' : 'cols', n = remove ? -1 : 1;
    checkSize(t.rows + (vertical ? n : 0), t.cols + (vertical ? 0 : n));
    const keep = [];
    for (const m of t.merges) {
      if (remove && m[axis] === at && m[dim] > 1) {
        keep.push({area:m, text:t.cells_data[m.r][m.c], align:t.alignments[m.r + ':' + m.c]});
      }
      if (m[axis] > at || (!remove && m[axis] === at)) m[axis] += n;
      else if (at >= m[axis] && at < m[axis] + m[dim]) m[dim] += n;
    }
    t.merges = t.merges.filter(m => m.rows > 0 && m.cols > 0 && m.rows * m.cols > 1);
    const next = {};
    for (const [k, v] of Object.entries(t.alignments)) {
      const pair = k.split(':').map(Number), idx = vertical ? 0 : 1;
      if (remove && pair[idx] === at) continue;
      if (pair[idx] >= at) pair[idx] += n;
      next[pair.join(':')] = v;
    }
    t.alignments = next;
    const sizes = vertical ? t.row_heights_mm : t.col_widths_mm;
    const add = sizes[Math.max(0, at - 1)];
    if (remove) sizes.splice(at, 1);
    else sizes.splice(at, 0, add);
    if (vertical) {
      t.cells_data.splice(at, remove ? 1 : 0, ...(remove ? [] : [Array(t.cols).fill('')]));
      if (at < t.header_rows) t.header_rows += n;
    } else {
      for (const row of t.cells_data) row.splice(at, remove ? 1 : 0, ...(remove ? [] : ['']));
    }
    t[dim] += n;
    for (const {area, text, align} of keep) {
      t.cells_data[area.r][area.c] = text;
      if (align) t.alignments[area.r + ':' + area.c] = align;
    }
    sync(t);
  }

  function clipboardRows(raw) {
    // Excel quotes multiline TSV fields and escapes a quote as a pair.
    if (raw.length > 420000) throw new Error(tr('Вставьте данные частями.', 'Paste the data in smaller batches.'));
    const rows = [[]];
    let value = '', quoted = false;
    const data = raw.replace(/\r\n?/g, '\n').replace(/\n$/, '');
    for (let i = 0; i < data.length; i++) {
      const ch = data[i];
      if (ch === '"' && (quoted || value === '')) {
        if (quoted && data[i + 1] === '"') { value += '"'; i++; }
        else quoted = !quoted;
      } else if (!quoted && (ch === '\n' || ch === '\t')) {
        rows.at(-1).push(value);
        checkSize(rows.length, rows.at(-1).length);
        if (ch === '\n') rows.push([]);
        value = '';
      } else value += ch;
      if (value.length > MAX_TEXT) throw new Error(tr('В ячейке больше 4 096 знаков.', 'A cell exceeds 4,096 characters.'));
    }
    rows.at(-1).push(value);
    return rows;
  }

  function drawGuide(ctx, t, section, left, top, scale) {
    if (!t.row_heights_mm || !t.col_widths_mm || !t.merges ||
        !Number.isInteger(section.last_row) || section.last_row >= MAX_ROWS) return;
    const rows = [];
    for (let r = 0; r < section.repeated; r++) rows.push(r);
    for (let r = section.first_row; r <= section.last_row; r++) rows.push(r);
    const xs = [left], ys = [top], spans = owners(t);
    for (const w of t.col_widths_mm) xs.push(xs.at(-1) + w * scale);
    for (const r of rows) ys.push(ys.at(-1) + t.row_heights_mm[r] * scale);
    ctx.save();
    ctx.strokeStyle = 'rgba(63, 107, 134, .53)';
    ctx.lineWidth = 1;
    ctx.setLineDash([3,3]);
    ctx.beginPath();
    rows.forEach((r, i) => {
      for (let c = 0; c < t.cols; c++) {
        const m = spans.get(r + ':' + c);
        if (m && (m.r !== r || m.c !== c)) continue;
        const x1 = xs[c + (m?.cols || 1)], y1 = ys[i + (m?.rows || 1)];
        ctx.rect(xs[c], ys[i], x1 - xs[c], y1 - ys[i]);
      }
    });
    ctx.stroke();
    ctx.restore();
  }

  async function request(url, body, signal) {
    const res = await fetch('/api/table-studio/' + url, {
      method:'POST', body, signal,
      ...(typeof body === 'string' ? {headers:{'Content-Type':'application/json'}} : {})
    });
    const data = await res.json();
    if (!res.ok || !data.success) throw new Error(data.error || tr('Не удалось построить таблицу.', 'Could not build the table.'));
    return data;
  }

  function preview(ed, table, index, signal, measure = false, grow = false) {
    return request('preview?lang=' + lang(), JSON.stringify({
      page:pageOf(ed), table, index, measure, font_id:ed.fontId, fit_rows:grow
    }), signal);
  }

  async function importWord(ed, sheets, firstPage, flow=null) {
    const added = [];
    let page = firstPage, y = ed.marginTop, fallback = [];
    const boxes = [
      ...ed.images.map(im => ({page:ed.imagePage(im), y:im.y, height:im.height})),
      ...ed.tables.map(t => ({page:t.page ?? 0, y:t.y, height:t.height || t.row_height_mm * t.rows}))
    ];
    // Keep imported images and tables distinct, including on later pages.
    for (const b of boxes) {
      if (flow && b.page>page) continue;
      if (b.page < page) continue;
      if (b.page > page) { page = b.page; y = ed.marginTop; }
      y = Math.max(y, b.y + b.height + 4);
    }
    for (const s of sheets) {
      try {
        if (flow) {
          if (flow.page > page) { page=flow.page; y=ed.marginTop; }
          if (flow.page===page) y=Math.max(y,flow.y);
        }
        if (y + 10 > ed.pageHeight - ed.marginBottom) { page++; y = ed.marginTop; }
        const t = fromSheet(ed, s, page);
        t.y = y;
        if (flow) {
          t.word_block=true;
          t.wrap_margin=1;
        }
        const layout = await preview(ed, t, 0, undefined, true);
        const first = layout.positions[0], last = layout.positions.at(-1);
        t.page = first.page;
        t.y = first.y;
        if (flow && flow.keepAnchor && s.word_anchor) {
          t.word_anchor={paragraph:s.word_anchor.paragraph,page:s.word_anchor.page,
                         placed_page:t.page,x:t.x,y:t.y};
        }
        added.push(t);
        y = last.y + last.height + 4;
        page = last.page;
        if (flow) {
          flow.page=page;
          flow.y=y;
          flow.positions=layout.positions;
        }
      } catch (error) {
        if (flow) throw error;
        fallback.push(s.cells_data.map(row => row.join('\t')).join('\n'));
      }
    }
    if (added.length || fallback.length) ed.history?.push(tr('Импорт таблиц Word', 'Import Word tables'));
    ed.tables.push(...added);
    if (fallback.length) {
      ed.text = [ed.text, ...fallback].filter(Boolean).join('\n\n');
      if (ed.textInput) ed.textInput.value = ed.text;
      if (ed.directInput) ed.directInput.value = ed.text;
      ed.updateTextStats();
    }
    ed._tablePageIndex = null;
    return tr('Редактируемых таблиц Word: ', 'Editable Word tables: ') + added.length +
      (fallback.length ? tr('. Сохранено текстом: ', '. Kept as plain text: ') + fallback.length : '') +
      (added.length ? tr('. Двойной щелчок по таблице открывает редактор.', '. Double-click a table to edit it.') : '');
  }

  function el(parent, tag, cls = '', text) {
    const value = document.createElement(tag);
    if (cls) value.className = cls;
    if (text !== undefined) value.textContent = text;
    parent.append(value);
    return value;
  }
  function button(parent, text, fn, cls = '') {
    const b = el(parent, 'button', cls, text);
    b.type = 'button';
    b.addEventListener('click', fn);
    return b;
  }
  function options(sel, pairs) {
    sel.replaceChildren();
    for (const [value, label] of pairs) sel.add(new Option(label, value));
    return sel;
  }
  function select(parent, label, pairs, fn) {
    const sel = options(el(parent, 'select'), pairs);
    sel.setAttribute('aria-label', label);
    sel.addEventListener('change', () => fn(sel.value));
    return sel;
  }
  function field(parent, title, low, high, step, fn) {
    const label = el(parent, 'label', 'ts-field');
    el(label, 'span', '', title);
    const input = el(label, 'input');
    Object.assign(input, {type:'number', min:low, max:high, step, name:title, autocomplete:'off',
                         inputMode:step === 1 ? 'numeric' : 'decimal'});
    input.addEventListener('change', () => {
      if (!input.checkValidity() || input.value === '') {
        input.setCustomValidity(tr('Допустимые значения от ', 'Enter a value from ') + low + tr(' до ', ' to ') + high);
        input.reportValidity();
        input.setCustomValidity('');
        input.value = input.defaultValue;
      } else fn(input.valueAsNumber);
    });
    return input;
  }
  function check(parent, title, fn) {
    const label = el(parent, 'label', 'ts-check');
    const input = el(label, 'input');
    input.type = 'checkbox';
    el(label, 'span', '', title);
    input.addEventListener('change', () => fn(input.checked));
    return input;
  }


  function preset(ed, kind) {
    if (kind === 'blank') return tableModel(ed);
    const cells = kind === 'physics' ? [
      ['№', tr('Параметр', 'Parameter'), tr('Ед. изм.', 'Unit'), tr('Значение', 'Value')],
      ['1', tr('Напряжение U', 'Voltage U'), tr('В', 'V'), '12.4'],
      ['2', tr('Сила тока I', 'Current I'), tr('А', 'A'), '0.85'],
      ['3', tr('Сопротивление R', 'Resistance R'), tr('Ом', 'Ohm'), '14.6'],
      ['4', tr('Мощность P', 'Power P'), tr('Вт', 'W'), '10.5']
    ] : [
      [tr('Критерий', 'Criterion'), tr('Объект А', 'Object A'), tr('Объект Б', 'Object B')],
      [tr('Тип памяти', 'Memory type'), 'DDR4', 'DDR5'],
      [tr('Частота', 'Frequency'), '3200 ' + tr('МГц', 'MHz'), '6000 ' + tr('МГц', 'MHz')],
      [tr('Пропускная', 'Bandwidth'), '25.6 ' + tr('ГБ/с', 'GB/s'), '48.0 ' + tr('ГБ/с', 'GB/s')]
    ];
    return tableModel(ed, {rows:cells.length, cols:cells[0].length, cells_data:cells,
      col_widths_mm:fit(kind === 'physics' ? [15, 58, 25, 32] : [45, 37, 37], Math.min(totalWidth(ed), 140))});
  }

  function paint(canvas, data) {
    const pos = data.positions[data.index];
    // At thumbnail size a 0.32 mm contour can otherwise vanish entirely
    // between adjacent pixels of a heavily downscaled page.
    const pad = 3, paper = canvas.parentElement;
    const cssWidth = Math.max(100, paper.clientWidth - 18);
    const cssHeight = parseFloat(getComputedStyle(canvas).maxHeight) || Infinity;
    const ratio = 2 * Math.max(1, window.devicePixelRatio || 1);
    const k = Math.min(Math.min(1800, cssWidth * ratio) / (pos.width + pad * 2),
                       Math.min(2600, cssHeight * ratio) / (pos.height + pad * 2), 20);
    canvas.width = Math.max(1, Math.ceil((pos.width + pad * 2) * k));
    canvas.height = Math.max(1, Math.ceil((pos.height + pad * 2) * k));
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.scale(k, k);
    ctx.translate(pad - pos.x, pad - pos.y);
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    const paths = (lines, color, weight, dash) => {
      ctx.setLineDash(dash);
      ctx.strokeStyle = color;
      ctx.lineWidth = Math.max(weight, 1.1 / k);
      ctx.beginPath();
      for (const stroke of lines) {
        stroke.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
      }
      ctx.stroke();
    };
    paths(data.guides || [], '#748ba1', .22, [.9, .8]);
    paths(data.strokes, '#133b78', .32, []);
  }

  // The canvas and the table editor operate on a single logical table.
  // During a gesture only a temporary view changes. Commit once on release.
  const sheet = (() => {
    const validColumns = t => Array.isArray(t?.col_widths_mm) && t.col_widths_mm.length === t.cols &&
      t.cols > 0 && t.cols <= MAX_COLS && t.col_widths_mm.every(n => Number.isFinite(n) && n >= .5);
    function rowsFor(t, part) {
      const first = Math.max(0, part.first_row || 0), last = Math.min(t.rows - 1, part.last_row ?? t.rows - 1);
      const rows = [];
      for (let r=0; r < Math.min(MAX_ROWS,part.repeated || 0); r++) rows.push(r);
      for (let r=first; r <= Math.min(last,MAX_ROWS-1); r++) rows.push(r);
      return rows;
    }
    const rowHeight = (t, r) => t.row_heights_mm?.[r] ?? t.row_height_mm ?? 10;
    const merged = (t, r, c) => t.merges?.find(m => m.r <= r && r < m.r + m.rows && m.c <= c && c < m.c + m.cols);
    function locate(t, part, x, y) {
      let top = part.y, left = part.x, r = part.first_row || 0, c = 0;
      for (const row of rowsFor(t,part)) {
        r = row;
        top += rowHeight(t,row);
        if (y < top) break;
      }
      while (c < t.cols-1 && x >= left + t.col_widths_mm[c]) left += t.col_widths_mm[c++];
      const span = merged(t,r,c);
      return {r:span?.r ?? r,c:span?.c ?? c};
    }

    function hit(ed,t,part,x,y) {
      if (!part || !validColumns(t)) return null;
      const k = ed.scale*ed.zoomFactor, end = part.x+part.width;
      const selected = ed.selectedTableId===t.id;
      const pad = (selected ? 6 : 4)/k;
      if (y < part.y || y > part.y+part.height || x < part.x || x > end+pad) return null;
      const cell = locate(t,part,x,y);
      const widths = t.col_widths_mm;
      if (x >= end - Math.min(pad, widths.at(-1)*.32)) return {kind:'edge',edge:0,cell};
      let left = part.x;
      for (let i=1;i<t.cols;i++) {
        left += widths[i-1];
        if (Math.abs(x-left) > Math.min(pad, Math.min(widths[i-1],widths[i])*.32)) continue;
        // An internal border does not exist inside a merged cell.
        const span = merged(t,cell.r,i-1);
        if (span && span.c+span.cols > i) continue;
        return {kind:'edge',edge:i,cell};
      }
      return {kind:'move',edge:0,cell};
    }

    function limits(ed,t,edge) {
      const widths = t.col_widths_mm;
      if (edge) return {value:widths[edge-1],min:.5,max:mm(widths[edge-1]+widths[edge]-.5)};
      return {value:mm(sum(widths)),min:t.cols*.5,max:mm(Math.max(t.cols*.5,ed.pageWidth-t.x))};
    }
    function widthsFor(ed,t,edge,value) {
      const a = t.col_widths_mm.slice(), bounds = limits(ed,t,edge);
      const target = mm(clamp(value,bounds.min,bounds.max));
      if (edge) {
        a[edge] = mm(a[edge] + a[edge-1] - target);
        a[edge-1] = target;
      } else {
        // Proportional resizing with a physical minimum and exact total in micrometres.
        const ordered = a.map((n,i)=>i).sort((u,v)=>a[u]-a[v]);
        let remaining = Math.round(target*1000), base = sum(a);
        for (const i of ordered) {
          const n = Math.max(500,Math.round(a[i]/base*remaining));
          base -= a[i];
          remaining -= n;
          a[i] = n/1000;
        }
      }
      return a;
    }
    function focus(ed) {
      if (!ed.selectedTableId) return {};
      return {_tableFocus:{id:ed.selectedTableId,page:ed.activePageIdx,edge:ed._tableSelection?.edge || 0,
        cell:ed._tableSelection?.cell}};
    }
    function restore(ed,value) {
      ed._tableGhost = ed._tableGesture = ed._tableSelection = null;
      ed.isTableDragging = false;
      if (!value || !ed.history?._isApplying || !ed.tables.some(t=>t.id===value.id)) return;
      ed.selectedTableId = value.id;
      ed._tableSelection = {...value};
      ed.activePageIdx = value.page;
    }
    function remember(ed,label,prior=null) {
      if (!ed.history) return;
      const state = prior || ed.exportProjectState();
      ed.history.push(label,{...state,...focus(ed)});
    }
    function setWidth(ed,value) {
      const t = ed.getSelectedTable(), selection=ed._tableSelection;
      if (!validColumns(t) || !selection || !ed.tableSection(t) || !Number.isFinite(value)) return;
      const edge=selection.edge;
      const widths=widthsFor(ed,t,edge,value);
      if (widths.every((n,i)=>n===t.col_widths_mm[i])) return;
      remember(ed,edge ? tr('Граница столбцов','Column divider') : tr('Ширина таблицы','Table width'));
      ed._tableGhost=null;
      t.col_widths_mm=widths;
      t.width=mm(sum(widths));
      ed.render();
      ed.triggerRecompile();
    }

    function key(ed,e) {
      if (e.defaultPrevented || e.isComposing || e.altKey || document.querySelector('dialog[open]')) return;
      if (!ed._tableGesture && (e.key==='ArrowUp'||e.key==='ArrowDown'||(!ed.selectedTableId&&e.key==='Enter'))) {
        const choices=ed.tables.filter(t=>validColumns(t)&&ed.tableSection(t));
        if (!choices.length) return;
        const selected=choices.findIndex(t=>t.id===ed.selectedTableId);
        const n=selected<0?(e.key==='ArrowUp'?choices.length-1:0):(selected+(e.key==='ArrowUp'?-1:1)+choices.length)%choices.length;
        ed.selectedImageId=ed.selectedFormulaId=ed.selectedGraphId=ed.selectedSketchId=ed.selectedCodeBlockId=null;
        ed.selectedTableId=choices[n].id;
        ed.selectionStart=ed.selectionEnd=null;
        ed.hideCaret();
        ed.render();
        e.preventDefault();e.stopPropagation();
        return;
      }
      if (!ed.selectedTableId) return;
      const t=ed.getSelectedTable(), selection=ed._tableSelection;
      if (!validColumns(t) || !selection || !ed.tableSection(t)) return;
      if (e.key==='Escape') {
        if (ed._tableGesture) cancel(ed);
        else {ed.selectedTableId=null;ed.render();}
      } else if (ed._tableGesture) return;
      else if (e.key==='Enter') open(ed,t,null,selection.cell);
      else if (e.key==='ArrowLeft'||e.key==='ArrowRight') {
        const direction=e.key==='ArrowRight'?1:-1;
        if (e.ctrlKey||e.metaKey) {
          selection.edge=(selection.edge+direction+t.cols)%t.cols;
          ed.render();
        } else {
          setWidth(ed,limits(ed,t,selection.edge).value+direction*(e.shiftKey ? .1 : 1));
        }
      } else if ((e.ctrlKey||e.metaKey) && (e.code==='KeyZ'||e.code==='KeyY')) {
        if (e.shiftKey||e.code==='KeyY') ed.history?.redo();
        else ed.history?.undo();
      } else return;
      e.preventDefault();
      e.stopPropagation();
    }

    function makeControls(ed) {
      const canvas=ed.canvas;
      const box=el(canvas.parentElement,'div','ts-sheet-controls');
      box.id='ts-sheet-controls';
      box.hidden=true;
      box.setAttribute('role','group');
      box.setAttribute('translate','no');
      canvas.after(box);
      const target=select(box,'',[],value=>{
        if (!ed._tableSelection) return;
        ed._tableSelection.edge=Number(value);
        ed.render();
      });
      target.id='ts-sheet-target';
      const size=el(box,'input');
      Object.assign(size,{type:'number',step:'any',id:'ts-sheet-width',inputMode:'decimal',autocomplete:'off'});
      const unit=el(box,'span');
      const edit=button(box,'',()=>open(ed,ed.getSelectedTable(),null,ed._tableSelection?.cell));
      edit.id='ts-sheet-edit';
      const remove=button(box,'×',()=>ed.deleteSelectedTable(),'ts-sheet-remove');
      remove.id='ts-sheet-delete';
      const note=el(box,'span','ts-sheet-access');
      note.id='ts-sheet-access';
      note.setAttribute('aria-live','polite');
      canvas.addEventListener('keydown',e=>key(ed,e));
      window.addEventListener('blur',()=>{if(ed._tableGesture)cancel(ed);});
      const commit=()=>{
        if (size.value!=='' && size.checkValidity()) setWidth(ed,size.valueAsNumber);
        else {
          size.reportValidity();
          size.value=size.defaultValue;
        }
      };
      size.addEventListener('change',commit);
      size.addEventListener('keydown',e=>{
        if (e.key==='ArrowUp'||e.key==='ArrowDown') {
          e.preventDefault();
          const t=ed.getSelectedTable();
          if (!t) return;
          const now=limits(ed,t,ed._tableSelection.edge).value;
          setWidth(ed,now+(e.key==='ArrowUp'?1:-1)*(e.shiftKey ? .1 : 1));
          size.value=size.defaultValue;
        } else if(e.key==='Enter') {
          e.preventDefault();
          commit(); canvas.focus({preventScroll:true});
        }
      });
      box.addEventListener('keydown',e=>{
        if (e.key==='Escape') {
          e.preventDefault();
          size.value=size.defaultValue;
          canvas.focus({preventScroll:true});
        } else if ((e.key==='Delete'||e.key==='Backspace') && e.target!==size && e.target!==target) {
          e.preventDefault();
          ed.deleteSelectedTable();
        }
        e.stopPropagation();
      });
      return {box,target,size,unit,edit,remove,note,tabIndex:canvas.getAttribute('tabindex'),
        label:canvas.getAttribute('aria-label'),description:canvas.getAttribute('aria-describedby')};
    }
    function update(ed) {
      if (ed.selectedImageId||ed.selectedFormulaId||ed.selectedGraphId||ed.selectedSketchId||ed.selectedCodeBlockId) {
        ed.selectedTableId=null;
      }
      const t=ed.selectedTableId ? ed.getSelectedTable() : null, part=ed.tableSection(t);
      let ui=ed._tableControls;
      if (!t||!part||!validColumns(t)) {
        if (!ed.selectedTableId) ed._tableSelection=null;
        if (ui && ui.engaged) {
          ui.engaged=false;
          ui.box.hidden=true;
          for(const [attr,v] of [['tabindex',ui.tabIndex],['aria-label',ui.label],['aria-describedby',ui.description]]) {
            if (v===null) ed.canvas.removeAttribute(attr);
            else ed.canvas.setAttribute(attr,v);
          }
        }
        if (ed.tables.some(t=>validColumns(t)&&ed.tableSection(t))) {
          if (!ui) ui=ed._tableControls=makeControls(ed);
          const label=tr('Таблицы на листе. Enter для выбора, вверх и вниз для перехода.',
            'Tables on this page. Press Enter to select, up or down to switch.');
          if(ed.canvas.getAttribute('aria-label')!==label) ed.canvas.setAttribute('aria-label',label);
          if (ed.canvas.tabIndex!==0) ed.canvas.tabIndex=0;
          ui.ready=true;
        } else if (ui?.ready) {
          if (ui.tabIndex===null) ed.canvas.removeAttribute('tabindex');
          else ed.canvas.setAttribute('tabindex',ui.tabIndex);
          if (ui.label===null) ed.canvas.removeAttribute('aria-label');
          else ed.canvas.setAttribute('aria-label',ui.label);
          ui.ready=false;
        }
        return;
      }
      if (!ui) ui=ed._tableControls=makeControls(ed);
      const {box,target,size,unit,edit,remove,note}=ui;
      if (ed._tableSelection?.id!==t.id) ed._tableSelection={id:t.id,edge:0,cell:{r:part.first_row||0,c:0}};
      const selection=ed._tableSelection;
      if (!(selection.edge>=0 && selection.edge<t.cols)) selection.edge=0;
      const k=ed.scale*ed.zoomFactor, ruler=ed.showRuler?ed.rulerSize:0;
      const x=ruler+part.x*k, y=ruler+part.y*k, bottom=y+part.height*k;
      const compact=ed.canvas.width<245;
      const variant=t.cols+'-'+lang()+'-'+compact;
      if (ui.variant!==variant) {
        ui.variant=variant;
        box.classList.toggle('ts-narrow',compact);
        box.setAttribute('aria-label',tr('Размеры таблицы на листе','On-page table dimensions'));
        target.setAttribute('aria-label',tr('Граница таблицы или соседних столбцов','Table edge or column divider'));
        options(target,Array.from({length:t.cols},(_,i)=>[i,
          i?letters(i-1)+(compact?'':' | '+letters(i)):(compact?tr('Т','T'):tr('Таблица','Table'))]));
        unit.textContent=tr('мм','mm');
        edit.textContent=compact?'✎':tr('Изменить','Edit');
        edit.title=tr('Редактировать таблицу','Edit table');
        edit.setAttribute('aria-label',tr('Редактировать таблицу','Edit table'));
        remove.title=tr('Удалить таблицу целиком','Delete the entire table');
        remove.setAttribute('aria-label',remove.title);
        box.title=tr('Стрелки меняют ширину на 1 мм. С Shift на 0,1 мм. Ctrl и стрелки выбирают границу.',
          'Arrow keys adjust width by 1 mm. Use Shift for 0.1 mm or Ctrl to choose the divider.');
      }
      const model=ed._tableGesture?.preview || t;
      const edge=selection.edge, values=limits(ed,model,edge);
      const heading=edge ? tr('Ширина столбца ','Column width ')+letters(edge-1) : tr('Ширина таблицы','Table width');
      const text=heading+' '+display(values.value)+' '+unit.textContent;
      target.title=heading;
      size.title=text;
      if (note.textContent!==text+' · '+box.title) note.textContent=text+' · '+box.title;
      if (target.value!==String(edge)) target.value=String(edge);
      size.setAttribute('aria-label',heading+', '+unit.textContent);
      size.min=String(values.min);size.max=String(values.max);
      if (size.defaultValue!==String(values.value)) size.defaultValue=String(values.value);
      if (document.activeElement!==size) size.value=size.defaultValue;
      box.hidden=false;
      ui.engaged=true;
      ed.canvas.tabIndex=0;
      ed.canvas.setAttribute('aria-label',tr('Выбранная таблица','Selected table'));
      ed.canvas.setAttribute('aria-describedby',note.id);
      // Keep the controls on the sheet, outside the selected rows when possible.
      const w=ed.canvas.width, h=ed.canvas.height;
      const bw=Math.min(300,w), bh=compact?24:28;
      box.style.width=bw+'px';
      box.style.left=clamp(x,0,w-bw)+'px';
      box.style.top=(y>=bh+4?y-bh-4:bottom+bh+4<=h?bottom+4:0)+'px';
      box.style.pointerEvents=ed._tableGesture?.moved?'none':'';
    }
    function begin(ed,t,part,hit,x,y) {
      ed._tableSelection={id:t.id,edge:hit.edge,cell:hit.cell};
      ed._tableGesture={id:t.id,original:t,part,hit,x,y,moved:false,preview:null,ink:null};
      ed._tableGhost=null;
      ed.isTableDragging=true;
      ed.selectionStart=ed.selectionEnd=null;
      ed.render();
      ed.canvas.focus({preventScroll:true});
    }
    function ink(ed,drag) {
      const part=drag.part, source=ed.renderedStrokes;
      const start=ed._tableStrokeOffset+part.stroke_start, end=start+part.stroke_count;
      if (!Number.isInteger(start)||start<0||!Number.isInteger(end)||end>source.length||start===end) return null;
      const fixed=new Path2D(),moving=new Path2D();
      for (let i=0;i<source.length;i++) {
        const points=source[i];
        if (!points?.length) continue;
        const path=i>=start&&i<end?moving:fixed;
        path.moveTo(points[0][0],points[0][1]);
        for(let j=1;j<points.length;j++) path.lineTo(points[j][0],points[j][1]);
      }
      return {fixed,moving,source};
    }
    function move(ed,x,y) {
      const g=ed._tableGesture;
      if(!g||g.id!==ed.selectedTableId||g.original!==ed.getSelectedTable()) return cancel(ed);
      const dx=x-g.x,dy=y-g.y,t=g.original,p=g.part;
      if (!g.moved && Math.hypot(dx,dy)*ed.scale*ed.zoomFactor<2) return;
      if (!g.moved) g.ink=ink(ed,g);
      g.moved=true;
      const next={...t},section={...p};
      const {kind,edge}=g.hit;
      if (kind==='move') {
        next.x=section.x=mm(clamp(p.x+dx,0,Math.max(0,ed.pageWidth-p.width)));
        const maxY=p.max_y ?? Math.max(0,ed.pageHeight-p.height);
        section.y=mm(clamp(p.y+dy,0,maxY));
        if (p.part>0) {
          if (section.y!==p.y) next.continuation_y_mm={...t.continuation_y_mm,[p.part]:section.y};
        } else {
          next.y=section.y;
          if (section.y!==p.y) next.page=ed.activePageIdx;
        }
      } else {
        const before=limits(ed,t,edge).value;
        next.col_widths_mm=widthsFor(ed,t,edge,before+dx);
        section.width=next.width=mm(sum(next.col_widths_mm));
      }
      g.preview=next;
      g.section=section;
      ed.canvas.style.cursor=kind==='move'?'grabbing':'col-resize';
      ed.render();
    }
    function cancel(ed) {
      ed._tableGesture=null;
      ed.isTableDragging=false;
      ed.canvas.style.cursor='';
      ed.render();
    }
    function finish(ed) {
      const g=ed._tableGesture;
      if (!g?.moved||g.id!==ed.selectedTableId||g.original!==ed.getSelectedTable()) return cancel(ed);
      const old=g.part, now=g.section;
      if (mm(old.x)===mm(now.x)&&mm(old.y)===mm(now.y)&&
          g.original.col_widths_mm.every((n,i)=>n===g.preview.col_widths_mm[i])) return cancel(ed);
      remember(ed,g.hit.kind==='move'?tr('Перемещение таблицы','Move table'):
        g.hit.edge?tr('Граница столбцов','Column divider'):tr('Ширина таблицы','Table width'),ed._dragHistoryState);
      // Replace the object and its widths. Never mutate the prior undo snapshot.
      ed.tables=ed.tables.map(t=>t===g.original?g.preview:t);
      ed._tableGhost=g;
      cancel(ed);
      ed.triggerRecompile();
    }
    function showPart(ed,t,part) {
      const drag=ed._tableGesture || ed._tableGhost;
      if (drag?.section && drag.id===t.id && drag.part.page===ed.activePageIdx) return drag.section;
      return {...part,width:validColumns(t)?mm(sum(t.col_widths_mm)):part.width,x:t.x,
        y:(t.page??0)===ed.activePageIdx?t.y:part.y};
    }

    // Reuse two paths across frames. For an internal divider only the two
    // adjacent columns scale. The next compile reflows cell text exactly.
    function paintDrag(ed,ctx) {
      const drag=ed._tableGesture || ed._tableGhost;
      if (!drag?.ink || !drag.moved || drag.ink.source!==ed.renderedStrokes ||
          drag.part.page!==ed.activePageIdx || !ed.tables.some(t=>t.id===drag.id)) return false;
      const old=drag.part, next=drag.section;
      ctx.stroke(drag.ink.fixed);
      ctx.save();
      ctx.beginPath();ctx.rect(0,0,ed.pageWidth,ed.pageHeight);ctx.clip();
      const edge=drag.hit.edge;
      if (!edge) {
        ctx.translate(next.x,next.y);
        ctx.scale(next.width/old.width,1);
        ctx.translate(-old.x,-old.y);
        ctx.stroke(drag.ink.moving);
      } else {
        const a=drag.original.col_widths_mm,b=drag.preview.col_widths_mm;
        const start=old.x+sum(a.slice(0,edge-1)), end=start+a[edge-1]+a[edge];
        const from=[old.x,start,start+a[edge-1],end,old.x+old.width];
        const to=[old.x,start,start+b[edge-1],end,old.x+old.width];
        for(let i=0;i<4;i++) {
          const w=to[i+1]-to[i],src=from[i+1]-from[i];
          if (w<.001 || src<.001) continue;
          ctx.save();
          ctx.beginPath();ctx.rect(to[i]-(i===0?1:0),old.y-1,w+(i===0||i===3?1:0),old.height+2);ctx.clip();
          ctx.translate(to[i],0);ctx.scale(w/src,1);ctx.translate(-from[i],0);
          ctx.stroke(drag.ink.moving);
          ctx.restore();
        }
      }
      ctx.restore();
      return true;
    }

    function handles(ed,ctx,t,part,left,top,k) {
      if(!validColumns(t)) return;
      const table=ed._tableGesture?.preview || t;
      const edge=ed._tableSelection?.edge || 0;
      const heights=rowsFor(table,part);
      const widths=table.col_widths_mm;
      const yBottom=top+part.height*k;
      ctx.save();ctx.setLineDash([]);
      function grip(x,y,active) {
        const height=clamp(rowHeight(table,heights[0])*k*.7,6,16),width=clamp(height*.58,4,8);
        ctx.lineWidth=1.5;
        ctx.strokeStyle=active?'#fff':'#0a679d';
        ctx.fillStyle=active?'#0a679d':'#fff';
        ctx.beginPath();
        ctx.roundRect(x-width/2,y-height/2,width,height,Math.min(3,width/2));
        ctx.fill();ctx.stroke();
      }
      let x=left;
      for(let c=1;c<table.cols;c++) {
        x+=widths[c-1]*k;
        let y=top, first=null;
        const active=edge===c;
        if(!active && Math.min(widths[c-1],widths[c])*k<12) continue;
        ctx.strokeStyle='#0a679d';
        ctx.lineWidth=2;
        ctx.beginPath();
        for(const row of heights) {
          const next=y+rowHeight(table,row)*k;
          const m=merged(table,row,c-1);
          if (!m || m.c+m.cols<=c) {
            if(first===null) first=(y+next)/2;
            if(active) {ctx.moveTo(x,y);ctx.lineTo(x,next);}
          }
          y=next;
          if(first!==null && !active) break;
        }
        if (active) ctx.stroke();
        if (first!==null) grip(x,first,active);
      }
      const right=left+part.width*k;
      if(!edge) {
        ctx.beginPath();ctx.moveTo(right,top);ctx.lineTo(right,yBottom);
        ctx.lineWidth=2;ctx.strokeStyle='#0a679d';ctx.stroke();
      }
      grip(Math.min(right,ed.canvas.width-5),(top+yBottom)/2,!edge);
      ctx.restore();
    }
    return {hit,begin,move,finish,cancel,focus,restore,remember,showPart,paintDrag,handles,update,locate};
  })();

  let current = null;
  function open(ed, original = null, file = null, cell = null) {
    if (current?.open) return;
    if (!window.documentTools) return;
    const editing = !!original;
    let t = tableModel(ed, original || {});
    let a = {r:0, c:0}, b = {...a}, selection = range(a, b);
    let imported = null, sourceFile = null, fileIndex = 0, sheetCache = new Map(), pendingLoad = false;
    let index = 0, finalPreview = null, timer = null, controller, uploadController, revision = 0;
    let history = [], redo = [], typing = null, rowsStart = 0, activePdfPage = 1, pickEnd = false;
    const chunk = 40;
    const title = editing ? tr('Редактировать таблицу', 'Edit table') : tr('Вставить таблицу', 'Insert table');
    const {d, body, footer, error} = window.documentTools.dialog(title);
    current = d;
    d.id = 'table-studio';
    d.setAttribute('translate', 'no');
    d.setAttribute('aria-label', title);
    d.querySelector('header button')?.setAttribute('aria-label', tr('Закрыть', 'Close'));
    d.addEventListener('close', () => {
      revision++;
      clearTimeout(timer);
      controller?.abort();
      uploadController?.abort();
      current = null;
    });
    error.setAttribute('role', 'alert');

    const sources = el(body, 'div', 'ts-bar ts-sources');
    const uploadInput = el(sources, 'input');
    uploadInput.type = 'file';
    uploadInput.setAttribute('aria-label', tr('Файл с таблицей', 'Table file'));
    uploadInput.accept = '.xlsx,.ods,.csv,.tsv,.docx,.pdf,.png,.jpg,.jpeg,.bmp,.webp,.tif,.tiff';
    uploadInput.hidden = true;
    button(sources, tr('Открыть файл', 'Open file'), () => {
      uploadInput.value = '';
      uploadInput.click();
    }, 'ts-accent');
    uploadInput.addEventListener('change', () => {
      if (uploadInput.files[0]) importFile(uploadInput.files[0]);
    });
    const types = el(sources, 'span', 'ts-muted', tr('Excel, ODS, CSV, TSV, Word, PDF и фото', 'Excel, ODS, CSV, TSV, Word, PDF and photos'));
    const pdfPage = select(sources, tr('Страница PDF', 'PDF page'), [], v => importFile(sourceFile, Number(v)));
    const sheets = select(sources, tr('Лист или таблица', 'Sheet or table'), [], v => useSheet(Number(v)));
    const rec = el(sources, 'div', 'ts-rec ts-bar');
    const ocrLang = select(rec, tr('Язык распознавания', 'Recognition language'), [['ru', 'Русский'], ['en', 'English']], () => {});
    ocrLang.value = lang();
    const ocrBtn = button(rec, tr('Распознать текст', 'Read text'), () => importFile(sourceFile, activePdfPage, true));
    ocrBtn.title = tr('Локально в Windows. Заполнит только пустые ячейки.', 'Uses Windows OCR locally. Only fills empty cells.');
    pdfPage.hidden = sheets.hidden = rec.hidden = true;
    const templates = select(sources, tr('Шаблон', 'Template'), [
      ['', tr('Шаблоны', 'Templates')], ['blank', tr('Пустая таблица', 'Blank table')],
      ['physics', tr('Измерения', 'Measurements')], ['compare', tr('Сравнение', 'Comparison')]
    ], choice => {
      templates.value = '';
      if (!choice) return;
      change(() => {
        t = preset(ed, choice);
        if (editing) { t.page = original.page ?? 0; t.x = original.x; t.y = original.y; }
        resetSelection();
      });
    });
    const undoBtn = button(sources, tr('Отменить', 'Undo'), () => travel(history, redo));
    const redoBtn = button(sources, tr('Повторить', 'Redo'), () => travel(redo, history));
    const existing = ed.tables.map((x, i) => [x.id, tr('Таблица ', 'Table ') + (i + 1) + tr(' · стр. ', ' · p. ') + ((x.page ?? 0) + 1)]);
    const xlsxText = tr('Скачать XLSX', 'Download XLSX');
    const xlsx = existing.length && (!editing || existing.length>1) ?
      select(sources,xlsxText,[['',xlsxText],['active',tr('Открытая таблица', 'Current table')],
          ['project',tr('Все таблицы проекта', 'All project tables')]],key=>{
        xlsx.value='';
        if (key) saveWorkbook(key==='project');
      }) : button(sources,xlsxText,()=>saveWorkbook(false));
    xlsx.id='ts-xlsx';

    async function saveWorkbook(project) {
      if (pendingLoad || xlsx.disabled) return;
      xlsx.disabled=true;
      try {
        const tables = project ? ed.tables.map(item => item===original ? t : item) : [t];
        const res = await fetch('/api/table-studio/xlsx?lang='+lang(),{
          method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({tables})
        });
        if (!d.open) return;
        if (!res.ok) {
          const reason=await res.json().catch(()=>({}));
          throw Error(reason.error || tr('Не удалось создать XLSX.','Could not create XLSX.'));
        }
        window.arcticTools.download(await res.blob(),project?'Arctic-tables.xlsx':'Arctic-table.xlsx');
        status.textContent=tr('Сохранено листов: ','Worksheets exported: ')+tables.length;
      } catch (reason) { message(reason); }
      finally { xlsx.disabled = false; }
    }
    if (!editing && existing.length) {
      select(sources, tr('Открыть таблицу проекта', 'Open project table'), [['', tr('Из проекта', 'From project')], ...existing], id => {
        const previous = ed.tables.find(x => x.id === id);
        if (!previous) return;
        d.addEventListener('close', () => open(ed, previous), {once:true});
        d.close();
      });
    }

    const layout = el(body, 'div', 'ts-layout');
    const work = el(layout, 'section', 'ts-data');
    const gridBar = el(work, 'div', 'ts-bar ts-grid-bar');
    const marker = button(gridBar, 'A1', () => {
      pickEnd = !pickEnd;
      marker.setAttribute('aria-pressed', String(pickEnd));
      hint.textContent = pickEnd ? tr('Выберите последнюю ячейку диапазона.', 'Select the last cell of the range.') : instructions;
    }, 'ts-marker');
    marker.title = tr('Выделить диапазон. Выберите последнюю ячейку.', 'Select a range. Choose the last cell.');
    marker.setAttribute('aria-label', marker.title);
    marker.setAttribute('aria-pressed', 'false');
    const addRow = button(gridBar, tr('+ Строка', '+ Row'), () => insert('r'));
    const addCol = button(gridBar, tr('+ Столбец', '+ Column'), () => insert('c'));
    const modify = select(gridBar, tr('Изменить структуру', 'Change structure'), [
      ['', tr('Структура', 'Structure')], ['beforeRow', tr('Строка выше', 'Insert above')],
      ['beforeCol', tr('Столбец слева', 'Insert left')], ['delRows', tr('Удалить строки', 'Delete rows')],
      ['delCols', tr('Удалить столбцы', 'Delete columns')], ['clear', tr('Очистить выделенное', 'Clear selected cells')],
      ['all', tr('Выделить всё', 'Select all')]
    ], action => {
      modify.value = '';
      if (action === 'beforeRow') insert('r', true);
      if (action === 'beforeCol') insert('c', true);
      if (action === 'delRows') remove('r');
      if (action === 'delCols') remove('c');
      if (action === 'clear') change(() => cellsIn(selection, (r, c) => t.cells_data[r][c] = ''));
      if (action === 'all') selectAll();
    });
    const mergeBtn = button(gridBar, tr('Объединить', 'Merge'), merge);
    const splitBtn = button(gridBar, tr('Разделить', 'Unmerge'), () => change(() => {
      t.merges = t.merges.filter(m => !touches(selection, m));
    }));
    const settings = el(work, 'div', 'ts-cell-options');
    const colWidth = field(settings, tr('Столбец, мм', 'Column, mm'), .5, 2000, .001, v => change(() => {
      for (let c = selection.c0; c <= selection.c1; c++) t.col_widths_mm[c] = v;
    }, false));
    const rowHeight = field(settings, tr('Строка, мм', 'Row, mm'), .5, 2000, .001, v => change(() => {
      for (let r = selection.r0; r <= selection.r1; r++) t.row_heights_mm[r] = v;
    }, false));
    const alignLabel = el(settings, 'label', 'ts-field');
    el(alignLabel, 'span', '', tr('Текст в ячейках', 'Cell alignment'));
    const align = select(alignLabel, tr('Выравнивание', 'Alignment'), [
      ['left', tr('Слева', 'Left')], ['center', tr('По центру', 'Center')], ['right', tr('Справа', 'Right')]
    ], value => change(() => {
      cellsIn(selection, (r, c) => t.alignments[r + ':' + c] = value);
    }));
    const fontSize = field(settings, tr('Буквы, мм', 'Letters, mm'), .1, 200, .1, v => change(() => {
      t.font_size_mm = v;
    }, false));

    const gridBox = el(work, 'div', 'ts-grid-box');
    const grid = el(gridBox, 'table', 'ts-grid');
    grid.setAttribute('aria-label', tr('Содержимое таблицы', 'Table contents'));
    grid.addEventListener('paste', paste);
    const instructions = tr('Вставка из Excel через Ctrl+V. Для диапазона нажмите адрес ячейки или удерживайте Shift при выборе. Shift+Enter добавляет строку в ячейке.',
                            'Paste from Excel with Ctrl+V. To select a range, tap the cell address or Shift-click. Shift+Enter adds a line in a cell.');
    const hint = el(work, 'p', 'ts-muted', instructions);
    const paging = el(work, 'div', 'ts-bar');
    const prevRows = button(paging, tr('Назад', 'Previous'), () => jumpChunk(-1));
    const rowRange = el(paging, 'span', 'ts-muted');
    const nextRows = button(paging, tr('Дальше', 'Next'), () => jumpChunk(1));
    const geometry = el(work, 'details', 'ts-geometry');
    el(geometry, 'summary', '', tr('Размеры и положение на бумаге', 'Size and position on paper'));
    const fields = el(geometry, 'div', 'ts-fields');
    const nRows = field(fields, tr('Строки', 'Rows'), 1, MAX_ROWS, 1, v => resize('r', v));
    const nCols = field(fields, tr('Столбцы', 'Columns'), 1, MAX_COLS, 1, v => resize('c', v));
    const page = field(fields, tr('Страница', 'Start page'), 1, 10000, 1, v => change(() => t.page = v - 1, false));
    const headerRows = field(fields, tr('Строк шапки', 'Header rows'), 0, MAX_ROWS, 1,
      v => change(() => t.header_rows = Math.min(v, t.rows)));
    const width = field(fields, tr('Ширина, мм', 'Width, mm'), .5, 2000, .001,
      v => change(() => t.col_widths_mm = fit(t.col_widths_mm, v), false));
    const height = field(fields, tr('Высота, мм', 'Height, mm'), .5, 2000000, .001,
      v => change(() => t.row_heights_mm = fit(t.row_heights_mm, v), false));
    const x = field(fields, tr('Слева, мм', 'Left, mm'), 0, 2000, .001, v => change(() => t.x = v, false));
    const y = field(fields, tr('Сверху, мм', 'Top, mm'), 0, 2000, .001, v => change(() => t.y = v, false));
    const extra = el(geometry, 'div', 'ts-bar');
    const valign = select(extra, tr('По вертикали', 'Vertical alignment'), [
      ['top', tr('Сверху', 'Top')], ['center', tr('По середине высоты', 'Middle')], ['bottom', tr('Снизу', 'Bottom')]
    ], v => change(() => t.valign = v, false));
    button(extra, tr('По клетке', 'Snap to grid'), () => change(() => {
      const step = Math.max(.5, Number(ed.gridSettings?.cellMm) || 5);
      const snap = n => mm(Math.max(1, Math.round(n / step)) * step);
      t.col_widths_mm = t.col_widths_mm.map(snap);
      t.row_heights_mm = t.row_heights_mm.map(snap);
      t.x = mm(Math.round(t.x / step) * step);
      t.y = mm(Math.round(t.y / step) * step);
    }, false));
    const double = check(extra, tr('Двойная черта шапки', 'Double header line'), v => change(() => t.double_header = v, false));

    const previewBox = el(layout, 'section', 'ts-preview');
    const previewBar = el(previewBox, 'div', 'ts-bar');
    el(previewBar, 'strong', '', tr('На бумаге', 'On paper'));
    const zoom = button(previewBar, tr('Увеличить', 'Enlarge'), () => {
      const big = d.classList.toggle('ts-zoom');
      zoom.textContent = big ? tr('Свернуть', 'Collapse') : tr('Увеличить', 'Enlarge');
      zoom.setAttribute('aria-pressed', String(big));
      if (finalPreview) paint(canvas, finalPreview);
    });
    const pageselect = select(previewBar, tr('Часть таблицы', 'Table section'), [], v => {
      index = Number(v);
      schedule(0);
    });
    const previewArea = el(previewBox, 'div', 'ts-paper');
    const canvas = el(previewArea, 'canvas');
    let paintFrame = 0;
    function resizePreview() {
      if (!paintFrame) paintFrame = requestAnimationFrame(() => {
        paintFrame = 0;
        if (d.open && finalPreview) paint(canvas, finalPreview);
      });
    }
    window.addEventListener('resize', resizePreview);
    d.addEventListener('close', () => {
      window.removeEventListener('resize', resizePreview);
      cancelAnimationFrame(paintFrame);
    }, {once:true});
    canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', tr('Рукописная таблица', 'Handwritten table'));
    const size = el(previewBox, 'p', 'ts-size');
    const info = el(previewBox, 'p', 'ts-muted');
    const notice = el(previewBox, 'p', 'ts-warning');
    notice.setAttribute('role', 'status');
    const sizing = el(previewBox, 'div', 'ts-sizing');
    const growLabel = tr('По высоте текста', 'Fit rows to text');
    const growRows = button(sizing, growLabel, () => {
      if (growRows.getAttribute('aria-busy') !== 'true') schedule(0, true);
    });
    growRows.id = 'ts-fit-rows';
    const sizingResult = el(previewBox, 'p', 'ts-fit-summary');
    sizingResult.setAttribute('role', 'status');
    sizingResult.hidden = true;
    const toggles = el(previewBox, 'div', 'ts-toggles');
    const formOnly = check(toggles, tr('Готовый бланк, писать только текст', 'Preprinted form, write text only'),
                           v => change(() => t.draw_grid = !v, false));
    const header = check(toggles, tr('Повторять шапку на каждом листе', 'Repeat header on every page'),
                         v => change(() => { t.repeat_header = v; if (v && !t.header_rows) t.header_rows = 1; }));
    const wrap = check(toggles, tr('Обтекание основным текстом', 'Wrap document text around table'),
                       v => change(() => t.wrap = v, false));
    const clip = check(toggles, tr('Обрезать по целым строкам без уменьшения', 'Clip to complete lines at full size'),
      v => change(() => {
        if (v) t.clip_lines = true;
        else delete t.clip_lines;
      }, false));
    clip.id = 'ts-clip-lines';
    clip.setAttribute('aria-describedby', 'ts-clip-notice');
    notice.id = 'ts-clip-notice';
    button(sizing, tr('Подогнать ширину по полям', 'Fit width to margins'), () => change(() => {
      t.col_widths_mm = fit(t.col_widths_mm, totalWidth(ed));
      t.x = ed.marginLeft;
    }, false));
    const status = el(footer, 'div', 'ts-status');
    status.setAttribute('role', 'status');
    button(footer, tr('Отмена', 'Cancel'), () => d.close());
    const apply = button(footer, editing ? tr('Применить', 'Apply') : tr('Вставить', 'Insert'), commit, 'ts-primary');
    footer.append(error);


    function message(reason) {
      error.textContent = reason?.message || String(reason || '');
      error.hidden = !error.textContent;
    }
    function resetSelection(r = 0, c = 0) {
      if (pickEnd) marker.click();
      a = {r:clamp(r, 0, t.rows - 1), c:clamp(c, 0, t.cols - 1)};
      b = {...a};
      selection = expand(t, range(a, b));
      rowsStart = Math.floor(a.r / chunk) * chunk;
      index = 0;
      typing = null;
    }
    function save() {
      history.push(clone(t));
      if (history.length > 25) history.shift();
      redo = [];
      redoBtn.disabled = true;
      undoBtn.disabled = false;
    }
    function travel(from, to) {
      if (!from.length) return;
      to.push(t);
      t = from.pop();
      resetSelection();
      refresh(true);
    }
    function change(op, redraw = true) {
      save();
      try {
        op();
        selection = expand(t, range(a, b));
        refresh(redraw);
      } catch (reason) {
        t = history.pop();
        resetSelection();
        refresh(true);
        message(reason);
      }
    }
    function refresh(redraw) {
      sync(t);
      undoBtn.disabled = !history.length;
      redoBtn.disabled = !redo.length;
      if (redraw) rebuild();
      settingsForSelection();
      schedule();
    }

    function choose(start, end = start) {
      if (pickEnd) marker.click();
      a = start;
      b = end;
      selection = expand(t, range(a, b));
      settingsForSelection();
      const p = finalPreview?.positions.findIndex(part => part.first_row <= end.r && part.last_row >= end.r);
      if (p >= 0 && p !== index) { index = p; schedule(15); }
    }

    function selectAll() { choose({r:0,c:0}, {r:t.rows - 1,c:t.cols - 1}); }

    function settingsForSelection() {
      const {r0, c0, r1, c1} = selection;
      marker.textContent = address(r0, c0) + (r0 === r1 && c0 === c1 ? '' : ':' + address(r1, c1));
      const merges = t.merges.filter(m => touches(selection, m));
      mergeBtn.disabled = (r0 === r1 && c0 === c1) || (merges.length === 1 &&
        merges[0].rows === r1 - r0 + 1 && merges[0].cols === c1 - c0 + 1);
      splitBtn.disabled = merges.length === 0;
      addRow.disabled = t.rows === MAX_ROWS || (t.rows + 1) * t.cols > MAX_CELLS;
      addCol.disabled = t.cols === MAX_COLS || t.rows * (t.cols + 1) > MAX_CELLS;
      for (const [input, value] of [[colWidth, t.col_widths_mm[c0]], [rowHeight, t.row_heights_mm[r0]],
          [fontSize, t.font_size_mm], [nRows, t.rows], [nCols, t.cols], [headerRows, t.header_rows],
          [x, t.x], [y, t.y], [width, t.width], [height, t.height], [page, t.page + 1]]) {
        input.defaultValue = input.value = String(mm(value));
      }
      align.value = t.alignments[r0 + ':' + c0] || t.align;
      valign.value = t.valign;
      headerRows.max = t.rows;
      formOnly.checked = !t.draw_grid;
      header.checked = t.repeat_header && t.header_rows > 0;
      wrap.checked = t.wrap;
      clip.checked = t.clip_lines === true;
      double.checked = t.double_header;
      double.disabled = !t.draw_grid || t.header_rows === 0;
      for (const td of grid.querySelectorAll('td')) {
        const on = contains(selection, Number(td.dataset.r), Number(td.dataset.c));
        td.classList.toggle('ts-selected', on);
        td.setAttribute('aria-selected', String(on));
      }
    }

    function resize(axis, next) {
      const dim = axis === 'r' ? 'rows' : 'cols';
      change(() => {
        checkSize(axis === 'r' ? next : t.rows, axis === 'c' ? next : t.cols);
        while (t[dim] !== next) {
          const remove = t[dim] > next;
          splice(t, axis, t[dim] - (remove ? 1 : 0), remove);
        }
        resetSelection();
      });
    }
    function insert(axis, before = false) {
      change(() => {
        const at = before ? selection[axis + '0'] : selection[axis + '1'] + 1;
        splice(t, axis, at);
        resetSelection(axis === 'r' ? at : a.r, axis === 'c' ? at : a.c);
      });
    }
    function remove(axis) {
      change(() => {
        const start = selection[axis + '0'], end = selection[axis + '1'];
        if ((axis === 'r' ? t.rows : t.cols) === end - start + 1) {
          throw new Error(tr('Оставьте хотя бы одну строку и столбец.', 'Keep at least one row and one column.'));
        }
        for (let i = end; i >= start; i--) splice(t, axis, i, true);
        resetSelection(selection.r0, selection.c0);
      });
    }
    function merge() {
      change(() => {
        const {r0, c0, r1, c1} = selection;
        const values = [];
        cellsIn(selection, (r, c) => {
          if (t.cells_data[r][c]) values.push(t.cells_data[r][c]);
          t.cells_data[r][c] = '';
        });
        if (values.join(' ').length > MAX_TEXT) throw new Error(tr('Слишком много текста для одной ячейки.', 'Too much text for one cell.'));
        t.cells_data[r0][c0] = values.join(' ');
        t.merges = t.merges.filter(m => !touches(selection, m));
        t.merges.push({r:r0, c:c0, rows:r1 - r0 + 1, cols:c1 - c0 + 1});
        if (r0 < t.header_rows && r1 >= t.header_rows) t.header_rows = r1 + 1;
      });
    }
    function paste(event) {
      const raw = event.clipboardData?.getData('text/plain') || '';
      if (!/[\t\n\r]/.test(raw)) return;
      event.preventDefault();
      event.stopPropagation();
      change(() => {
        const rows = clipboardRows(raw);
        const {r0, c0} = selection, r1 = r0 + rows.length - 1, c1 = c0 + Math.max(...rows.map(row => row.length)) - 1;
        checkSize(Math.max(r1 + 1, t.rows), Math.max(c1 + 1, t.cols));
        while (t.rows <= r1) splice(t, 'r', t.rows);
        while (t.cols <= c1) splice(t, 'c', t.cols);
        t.merges = t.merges.filter(m => !touches({r0,c0,r1,c1}, m));
        rows.forEach((row, i) => row.forEach((value, j) => t.cells_data[r0+i][c0+j] = value));
        a = {r:r0,c:c0}; b = {r:r1,c:c1};
        if (sum(t.col_widths_mm) + t.x > ed.pageWidth && t.draw_grid) {
          t.col_widths_mm = fit(t.col_widths_mm, totalWidth(ed));
          t.x = ed.marginLeft;
        }
      });
    }

    function jumpChunk(n) {
      resetSelection(rowsStart + n * chunk);
      rebuild();
      settingsForSelection();
      gridBox.scrollTop = 0;
      choose(a);
    }
    function focusCell(r, c, extend = false) {
      if (r < 0 || c < 0 || r >= t.rows || c >= t.cols) return;
      const m = owners(t).get(r + ':' + c);
      if (m) { r = m.r; c = m.c; }
      const start = {...a};
      if (r < rowsStart || r >= rowsStart + chunk) {
        rowsStart = Math.floor(r / chunk) * chunk;
        rebuild();
      }
      grid.querySelector('td[data-r="' + r + '"][data-c="' + c + '"] textarea')?.focus();
      if (extend) choose(start, {r,c});
    }
    function rebuild() {
      typing = null;
      const scrollX = gridBox.scrollLeft, scrollY = gridBox.scrollTop;
      grid.replaceChildren();
      const spans = owners(t), end = Math.min(rowsStart + chunk, t.rows);
      const head = el(el(grid, 'thead'), 'tr');
      const corner = el(head, 'th');
      const selectBtn = button(corner, '↘', selectAll);
      selectBtn.setAttribute('aria-label', tr('Выделить таблицу', 'Select table'));
      for (let c = 0; c < t.cols; c++) {
        const th = el(head, 'th');
        th.scope = 'col';
        const col = button(th, letters(c), () => choose({r:0,c}, {r:t.rows - 1,c}));
        col.title = tr('Выделить столбец ', 'Select column ') + letters(c);
        col.setAttribute('aria-label', col.title);
      }
      const body = el(grid, 'tbody');
      for (let r = rowsStart; r < end; r++) {
        const row = el(body, 'tr', r < t.header_rows ? 'ts-heading' : '');
        const th = el(row, 'th');
        th.scope = 'row';
        const rowBtn = button(th, String(r + 1), () => choose({r,c:0}, {r,c:t.cols - 1}));
        rowBtn.title = tr('Выделить строку ', 'Select row ') + (r + 1);
        rowBtn.setAttribute('aria-label', rowBtn.title);
        for (let c = 0; c < t.cols; c++) {
          const m = spans.get(r + ':' + c);
          if (m && (m.c !== c || Math.max(rowsStart, m.r) !== r)) continue;
          const root = m?.r ?? r;
          const td = el(row, 'td');
          td.dataset.r = root;
          td.dataset.c = c;
          if (m) {
            td.rowSpan = Math.min(end, m.r + m.rows) - r;
            td.colSpan = m.cols;
          }
          const txt = el(td, 'textarea');
          txt.name = address(root, c);
          txt.autocomplete = 'off';
          txt.rows = 1;
          txt.spellcheck = false;
          txt.maxLength = MAX_TEXT;
          txt.setAttribute('aria-label', address(root, c));
          txt.value = t.cells_data[root][c];
          txt.style.textAlign = t.alignments[root + ':' + c] || t.align;
          const autoSize = () => {
            txt.rows = Math.min(4, Math.max(1, txt.value.split('\n').length));
            txt.title = txt.value.length > 10 ? txt.value : '';
          };
          autoSize();
          txt.addEventListener('pointerdown', e => {
            if (e.shiftKey || pickEnd) {
              e.preventDefault();
              choose(a, {r:root,c});
            } else if (document.activeElement === txt) choose({r:root,c});
          });
          txt.addEventListener('focus', () => {
            typing = null;
            choose({r:root,c});
          });
          txt.addEventListener('input', () => {
            if (typing !== txt) { save(); typing = txt; }
            t.cells_data[root][c] = txt.value;
            autoSize();
            schedule();
          });
          txt.addEventListener('keydown', e => {
            const dr = m?.rows ?? 1, dc = m?.cols ?? 1;
            if (e.shiftKey && e.altKey && e.key.startsWith('Arrow')) {
              e.preventDefault();
              focusCell(root + (e.key === 'ArrowDown' ? dr : e.key === 'ArrowUp' ? -1 : 0),
                        c + (e.key === 'ArrowRight' ? dc : e.key === 'ArrowLeft' ? -1 : 0), true);
              return;
            }
            if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
              e.preventDefault();
              focusCell(root + dr, c);
            }
            if (e.key === 'Tab' && !e.shiftKey && c + dc === t.cols && r + 1 < t.rows) {
              e.preventDefault();
              focusCell(r + 1, 0);
            }
            if (e.key === 'ArrowDown' && !txt.value.includes('\n')) { e.preventDefault(); focusCell(root + dr, c); }
            if (e.key === 'ArrowUp' && !txt.value.includes('\n')) { e.preventDefault(); focusCell(root - 1, c); }
          });
        }
      }
      gridBox.scrollLeft = scrollX;
      gridBox.scrollTop = scrollY;
      paging.hidden = t.rows <= chunk;
      rowRange.textContent = tr('Строки ', 'Rows ') + (rowsStart + 1) + ' - ' + end + tr(' из ', ' of ') + t.rows;
      prevRows.disabled = rowsStart === 0;
      nextRows.disabled = end === t.rows;
    }


    function schedule(delay = 160, grow = false) {
      controller?.abort();
      clearTimeout(timer);
      revision++;
      finalPreview = null;
      apply.disabled = true;
      sizingResult.hidden = true;
      growRows.disabled = !t.draw_grid;
      growRows.setAttribute('aria-busy', String(grow));
      growRows.title = t.draw_grid ?
        tr('Увеличить тесные строки во всей таблице, сохранив размер букв', 'Grow crowded rows throughout the table to keep the chosen letter size') :
        tr('У готового бланка фиксированная высота строк', 'Preprinted forms have fixed row heights');
      growRows.textContent = grow ? tr('Замеряю текст…', 'Measuring text…') : growLabel;
      if (pendingLoad) return;
      message('');
      status.textContent = tr('Предпросмотр…', 'Updating preview…');
      previewArea.setAttribute('aria-busy', 'true');
      timer = setTimeout(() => redrawPreview(revision, grow), delay);
    }
    async function redrawPreview(token, grow) {
      controller = new AbortController();
      try {
        const data = await preview(ed, t, index, controller.signal, false, grow);
        if (!d.open || token !== revision) return;
        if (grow) {
          const count = data.row_heights_mm.filter((h, r) => h > t.row_heights_mm[r]).length;
          if (count) {
            save();
            typing = null;
            t.row_heights_mm = data.row_heights_mm;
            sync(t);
            settingsForSelection();
          }
          sizingResult.textContent = count ?
            tr('Увеличено строк: ', 'Rows enlarged: ') + count + tr('. Листов: ', '. Pages: ') + data.positions.length +
              tr('. Отменить можно по Ctrl+Z.', '. Press Ctrl+Z to undo.') :
            tr('Весь текст уже помещается.', 'All text already fits.');
          sizingResult.hidden = false;
        }
        finalPreview = data;
        index = data.index;
        options(pageselect, data.positions.map((p, i) => [i, tr('Стр. ', 'Page ') + (p.page + 1)]));
        pageselect.value = String(index);
        pageselect.disabled = data.positions.length === 1;
        const pos = data.positions[index];
        canvas.hidden = false;
        paint(canvas, data);
        size.textContent = display(pos.width) + ' × ' + display(pos.height) + tr(' мм', ' mm') +
          tr(' · строки ', ' · rows ') + (pos.first_row + 1) + ' - ' + (pos.last_row + 1) +
          (pos.repeated ? tr(' + шапка', ' + header') : '');
        info.textContent = [data.font_name ? tr('Почерк ', 'Handwriting ') + data.font_name : '', tr('Буквы до ', 'Letters up to ') + display(t.font_size_mm) + tr(' мм', ' mm'),
          !t.draw_grid ? tr('Пунктир не печатается. Сверьте размеры с бланком.', 'Dashed lines do not print. Check the form dimensions.') : ''].filter(Boolean).join(' · ');
        const notes = [];
        const cuts = data.clipped_cells || [], lost = data.omitted_cells || [];
        growRows.classList.toggle('ts-accent', t.draw_grid && (data.reduced_cells > 0 || cuts.length > 0 || lost.length > 0));
        if (t.clip_lines) {
          notes.push(tr('На бумаге останутся только целые строки. В проекте сохранится весь текст.',
                        'Only complete lines will print. The project keeps the full text.'));
          const addresses = list => list.slice(0, 10).join(', ') + (list.length > 10 ? ' +' + (list.length-10) : '') + '.';
          if (cuts.length) notes.push(tr('Обрезаны на этом листе: ', 'Clipped on this page: ') + addresses(cuts));
          if (lost.length) notes.push(tr('Текст не поместился: ', 'No text fits: ') + addresses(lost));
          if (data.positions.length > 1) notes.push(tr('Проверьте все листы.', 'Check every page.'));
        }
        if (data.reduced_cells) notes.push(tr('Подгонка в ячейках: ', 'Cells scaled to fit: ') + data.reduced_cells +
          tr('. Минимум ', '. Smallest ') + display(data.smallest_font_mm) + tr(' мм.', ' mm.'));
        if (data.missing_glyphs.length) notes.push(tr('Нет в почерке: ', 'Missing glyphs: ') + data.missing_glyphs.slice(0, 25).join(' '));
        if (data.positions[0].page !== t.page) notes.push(tr('Начало перенесено на стр. ', 'Starts on page ') + (data.positions[0].page + 1));
        if (data.header_rows !== t.header_rows) notes.push(tr('Высота шапки с объединениями: ', 'Header rows with merges: ') + data.header_rows);
        if (!t.draw_grid && data.positions.length > 1) notes.push(tr('Бланк разбит на листы. Проверьте высоту и отступ.', 'Form spans multiple pages. Check its height and offset.'));
        if (imported?.sheets?.[fileIndex]?.formula_text_count) notes.push(tr('Формулы без сохранённого результата показаны текстом.', 'Uncached formulas are shown as plain text.'));
        notice.textContent = notes.join(' ');
        notice.hidden = !notes.length;
        status.textContent = t.rows + ' × ' + t.cols + tr(' ячеек · листов: ', ' cells · pages: ') + data.positions.length;
        apply.disabled = false;
      } catch (reason) {
        if (token !== revision || reason.name === 'AbortError') return;
        if (grow) {
          // A row or merge may be taller than a page. Keep the existing
          // table usable, with no change to the user's data or undo stack.
          schedule(0);
          message(reason);
          return;
        }
        message(reason);
        status.textContent = '';
        canvas.hidden = true;
        size.textContent = info.textContent = notice.textContent = '';
        notice.hidden = true;
      } finally {
        if (token === revision) {
          previewArea.setAttribute('aria-busy', 'false');
          growRows.disabled = !t.draw_grid;
          growRows.setAttribute('aria-busy', 'false');
          growRows.textContent = growLabel;
        }
      }
    }

    async function readLanguages() {
      try {
        const result = await fetch('/api/image/labels').then(r => r.json());
        const languages = result.languages;
        if (!Array.isArray(languages) || !languages.length || !d.open) return;
        const list = languages.map(s => typeof s === 'string' ? [s,s] : [s.tag || s.code, s.name || s.tag || s.code]).filter(([k]) => k);
        if (!list.length) return;
        options(ocrLang, list);
        ocrLang.value = list.find(([k]) => k.startsWith(lang()))?.[0] || list[0][0];
      } catch { /* Language choice is also available without querying installed packs. */ }
    }
    function useSheet(which) {
      if (!imported?.sheets[which]) return;
      try {
        if (fileIndex >= 0) sheetCache.set(fileIndex, clone(t));
        const source = imported.sheets[which];
        const next = sheetCache.get(which) || fromSheet(ed, source, original?.page ?? ed.activePageIdx);
        fileIndex = which;
        sheets.value = String(which);
        change(() => { t = clone(next); resetSelection(); });
      } catch (reason) {
        message(reason);
      }
    }

    async function importFile(chosen, pdf = 1, recognize = false) {
      if (!chosen || pendingLoad) return;
      if (chosen.size > 16 * 1024 * 1024) return message(tr('Файл больше 16 МБ.', 'File is larger than 16 MB.'));
      pendingLoad = true;
      schedule();
      work.inert = true;
      previewBox.inert = true;
      sources.inert = true;
      message('');
      status.textContent = recognize ? tr('Распознавание в Windows…', 'Reading text in Windows…') : tr('Чтение файла…', 'Reading file…');
      const payload = new FormData();
      payload.append('file', chosen);
      uploadController = new AbortController();
      try {
        const query = new URLSearchParams({lang:lang(), page:pdf, width:ed.pageWidth, height:ed.pageHeight});
        if (recognize) { query.set('ocr', ocrLang.value); query.set('sheet', String(fileIndex)); }
        const data = await request('import?' + query, payload, uploadController.signal);
        if (!d.open) return;
        pendingLoad = false;
        if (recognize) {
          const values = data.sheets[fileIndex];
          if (!values || values.cols !== t.cols || values.rows !== t.rows) {
            throw new Error(tr('Структура изменена. Повторно откройте бланк перед распознаванием.',
                               'The grid changed. Reopen the form before reading text.'));
          }
          let filled = 0;
          change(() => values.cells_data.forEach((row, r) => row.forEach((v, c) => {
            if (v.trim() && !t.cells_data[r][c].trim()) {
              t.cells_data[r][c] = v;
              filled++;
            }
          })));
          types.textContent = tr('Заполнено ячеек: ', 'Cells filled: ') + filled + tr('. Проверьте текст.', '. Check the text.');
          return;
        }
        sourceFile = chosen;
        activePdfPage = pdf;
        imported = data;
        fileIndex = -1;
        sheetCache = new Map();
        types.textContent = chosen.name;
        types.title = chosen.name;
        pdfPage.hidden = data.pages < 2;
        if (data.pages > 1) {
          const pages = Array.from({length:Math.min(data.pages, 10000)}, (_, i) => [i + 1, 'PDF ' + (i + 1) + ' / ' + data.pages]);
          options(pdfPage, pages);
          pdfPage.value = String(pdf);
        }
        options(sheets, data.sheets.map((s, i) => [i, s.name]));
        sheets.hidden = data.sheets.length < 2;
        const wasHidden = rec.hidden;
        rec.hidden = !data.sheets.some(s => s.form);
        if (wasHidden && !rec.hidden) readLanguages();
        if (!data.sheets.length) {
          status.textContent = '';
          message(tr('На этой странице сетка не найдена. Выберите другую страницу PDF.',
                     'No grid was found on this PDF page. Select another page.'));
          return;
        }
        useSheet(0);
      } catch (reason) {
        if (reason.name === 'AbortError') return;
        pendingLoad = false;
        pdfPage.value = String(activePdfPage);
        schedule();
        message(reason);
      } finally {
        pendingLoad = false;
        work.inert = previewBox.inert = sources.inert = false;
      }
    }
    function commit() {
      if (!finalPreview || pendingLoad) return;
      const id = original?.id || newId(), section = finalPreview.positions[0];
      const item = {...clone(t), id, page:section.page, y:section.y, header_rows:finalPreview.header_rows};
      sheet.remember(ed,editing ? tr('Изменение таблицы', 'Edit table') : tr('Добавление таблицы', 'Insert table'));
      if (editing) ed.tables = ed.tables.map(q => q.id === id ? item : q);
      else ed.tables.push(item);
      ed.selectedImageId = ed.selectedFormulaId = ed.selectedGraphId = ed.selectedSketchId = ed.selectedCodeBlockId = null;
      ed.selectedTableId = id;
      ed._tableSelection={id,edge:0,cell:{r:a.r,c:a.c}};
      ed._tablePageIndex = null;
      const visible = finalPreview.positions.some(p => p.page === ed.activePageIdx);
      if (!visible) ed.activePageIdx = section.page;
      ed.hideCaret?.();
      d.close();
      ed.render();
      ed.triggerRecompile();
      ed.canvas.focus({preventScroll:true});
    }

    d.addEventListener('keydown', e => {
      e.stopPropagation();
      if (pendingLoad) return;
      if ((e.ctrlKey || e.metaKey) && (e.code === 'KeyZ' || e.code === 'KeyY')) {
        e.preventDefault();
        if (e.shiftKey || e.code === 'KeyY') travel(redo, history);
        else travel(history, redo);
      }
    });
    d.addEventListener('dragover', e => e.preventDefault());
    d.addEventListener('drop', e => {
      if (e.dataTransfer?.files?.length) {
        e.preventDefault();
        e.stopPropagation();
        importFile(e.dataTransfer.files[0]);
      }
    });
    resetSelection();
    refresh(true);
    if (editing && ed._tablePositions?.get(original.id)) {
      const position = ed._tablePositions.get(original.id);
      resetSelection(cell?.r ?? position.first_row,cell?.c ?? 0);
      index = position.part ?? Math.max(0, ed.activePageIdx - original.page);
      refresh(true);
    }
    if (file) importFile(file);
    else focusCell(a.r, a.c);
  }

  window.TableStudio = {open, close:() => current?.close(), importWord, drawGuide, tableModel, preview, sheet};
})();
