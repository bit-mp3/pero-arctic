/* Explicit image alignment and a screen-only, page-local measuring tool. */
(() => {
  async function init() {
    while (!window.compactReviewReady || !window.workspaceOrganizationReady) await new Promise(r => setTimeout(r, 30));
    const ed = window.editor, canvas = ed.canvas;
    const style = document.createElement('style');
    style.textContent = `
      #sheet-measure-overlay{position:absolute;z-index:25;touch-action:none;cursor:crosshair;overflow:hidden;color:var(--text-main,#17212b)}
      #sheet-measure-overlay[hidden]{display:none}
      #sheet-measure-overlay:focus-visible{outline:2px solid var(--accent-color,#2768b2);outline-offset:2px}
      #sheet-measure-status{font-size:12px;line-height:1.4;max-width:240px}
      #image-snap-grid{white-space:normal;min-height:28px}
      @media print{#sheet-measure-overlay,#sheet-measure-status{display:none!important}}
    `;
    document.head.append(style);
    function button(host, id, label) {
      const b = document.createElement('button'); b.id = id; b.type = 'button';
      b.className = 'btn btn-secondary'; b.textContent = label; host.append(b); return b;
    }
    const imageHost = document.getElementById('open-image-properties')?.parentElement || document.getElementById('image-controls-panel');
    const snap = button(imageHost, 'image-snap-grid', 'Картинку к клетке');
    snap.title = 'Совместить левый верхний угол выбранной картинки с ближайшим узлом клетки';
    const viewHost = document.getElementById('btn-toggle-ruler').parentElement;
    const measure = button(viewHost, 'sheet-measure-toggle', 'Измерить расстояние');
    measure.setAttribute('aria-pressed', 'false');
    const status = document.createElement('div'); status.id = 'sheet-measure-status'; status.setAttribute('role', 'status');
    status.setAttribute('aria-live', 'polite'); status.hidden = true; viewHost.append(status);
    const ns = 'http://www.w3.org/2000/svg', overlay = document.createElementNS(ns, 'svg');
    overlay.id = 'sheet-measure-overlay'; overlay.style.display = 'none'; overlay.setAttribute('tabindex', '0');
    overlay.setAttribute('role', 'application'); overlay.setAttribute('aria-label', 'Измерение: две точки на листе. Стрелки — перемещение, Enter — точка, Escape — выход');
    canvas.parentElement.append(overlay);
    let active = false, first = null, last = null, complete = false, page = ed.activePageIdx;
    let cursor = {x: ed.pageWidth / 2, y: ed.pageHeight / 2};
    const hint = 'Укажите две точки. Стрелки и Enter — с клавиатуры. Esc — выход.';
    const mm = n => n.toLocaleString(window.PeroI18n?.locale || 'ru-RU', {minimumFractionDigits: 1, maximumFractionDigits: 1});
    function sync() {
      const cell = Number(ed.gridSettings?.cellMm);
      snap.disabled = !ed.getSelectedImage() || ed.gridType !== 'squared' || ed.regularTextMode || !Number.isFinite(cell) || cell <= 0;
      snap.hidden = snap.disabled;
      snap.title = snap.disabled ? 'Выберите картинку и включите клетку листа' : `К ближайшему узлу клетки ${mm(cell)} мм; размер картинки сохранится`;
      if (!active) return;
      if (page !== ed.activePageIdx) { page = ed.activePageIdx; first = last = null; complete = false; status.textContent = hint; }
      overlay.style.left = canvas.offsetLeft + 'px'; overlay.style.top = canvas.offsetTop + 'px';
      overlay.style.width = canvas.offsetWidth + 'px'; overlay.style.height = canvas.offsetHeight + 'px';
      overlay.setAttribute('viewBox', `0 0 ${canvas.width} ${canvas.height}`);
      draw();
    }
    snap.onclick = () => {
      sync(); if (snap.disabled) return;
      const img = ed.getSelectedImage(), step = Number(ed.gridSettings.cellMm);
      // Grid starts at the physical page origin, independent of writing margins.
      if (img.width > ed.pageWidth || img.height > ed.pageHeight) return;
      const x = Math.max(0,Math.min(Math.floor((ed.pageWidth-img.width)/step)*step,Math.round(img.x / step)*step));
      const y = Math.max(0,Math.min(Math.floor((ed.pageHeight-img.height)/step)*step,Math.round(img.y / step)*step));
      if (x === img.x && y === img.y) return;
      ed.history?.push('Картинка к клетке'); img.x = x; img.y = y;
      ed.updateImageControlsUI(img); ed.render(); ed.triggerRecompile(); // Existing autosave hook observes this change.
    };
    function setActive(value) {
      active = value; first = last = null; complete = false; page = ed.activePageIdx;
      overlay.hidden = !active; overlay.style.display = active ? 'block' : 'none';
      status.hidden = !active; status.textContent = hint;
      measure.setAttribute('aria-pressed', String(active)); measure.classList.toggle('active', active);
      if (active) { sync(); overlay.focus({preventScroll: true}); } else measure.focus({preventScroll: true});
    }
    measure.onclick = () => setActive(!active);
    function point(e) {
      const r = overlay.getBoundingClientRect(), scale = ed.scale * ed.zoomFactor, origin = ed.showRuler ? ed.rulerSize : 0;
      const p = {x: ((e.clientX - r.left) * canvas.width / r.width - origin) / scale,
        y: ((e.clientY - r.top) * canvas.height / r.height - origin) / scale};
      return p.x >= 0 && p.y >= 0 && p.x <= ed.pageWidth && p.y <= ed.pageHeight ? p : null;
    }
    function choose(p) {
      if (!p) return;
      cursor = {...p};
      if (!first || complete) { first = p; last = p; complete = false; status.textContent = 'Первая точка выбрана. Укажите вторую.'; }
      else { last = p; complete = true; status.textContent = `Расстояние ${mm(Math.hypot(last.x-first.x, last.y-first.y))} мм. Следующая точка начнёт новое измерение. Esc — выход.`; }
      draw();
    }
    overlay.addEventListener('pointerdown', e => { e.preventDefault(); e.stopPropagation(); if (e.button === 0) choose(point(e)); overlay.focus({preventScroll:true}); });
    overlay.addEventListener('pointermove', e => { if (first && !complete) { const p = point(e); if (p) { last = p; draw(); } } });
    for (const type of ['mousedown', 'dblclick', 'click']) overlay.addEventListener(type, e => {e.preventDefault(); e.stopPropagation();});
    window.addEventListener('keydown', e => {
      if (!active) return;
      if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); setActive(false); return; }
      if (document.activeElement !== overlay) return;
      const delta = e.shiftKey ? 5 : 1;
      if (['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Enter',' '].includes(e.key)) {
        e.preventDefault(); e.stopImmediatePropagation();
        if (e.key === 'Enter' || e.key === ' ') choose({...cursor});
        else {
          cursor.x = Math.max(0, Math.min(ed.pageWidth, cursor.x + (e.key === 'ArrowRight' ? delta : e.key === 'ArrowLeft' ? -delta : 0)));
          cursor.y = Math.max(0, Math.min(ed.pageHeight, cursor.y + (e.key === 'ArrowDown' ? delta : e.key === 'ArrowUp' ? -delta : 0)));
          if (first && !complete) last = {...cursor}; draw();
        }
      }
    }, true);
    function draw() {
      overlay.replaceChildren();
      const scale = ed.scale * ed.zoomFactor, origin = ed.showRuler ? ed.rulerSize : 0;
      const pos = p => ({x: origin + p.x * scale, y: origin + p.y * scale});
      function node(tag, attrs) { const n = document.createElementNS(ns, tag); for (const [k,v] of Object.entries(attrs)) n.setAttribute(k,v); overlay.append(n); return n; }
      const a = pos(first || cursor), b = pos(last || first || cursor);
      if (first && last) {
        node('line', {x1:a.x,y1:a.y,x2:b.x,y2:b.y,stroke:'#fff','stroke-width':5});
        node('line', {x1:a.x,y1:a.y,x2:b.x,y2:b.y,stroke:'#185ca3','stroke-width':2});
        const x = Math.max(5,Math.min(canvas.width-140,(a.x+b.x)/2)), y = Math.max(22,Math.min(canvas.height-8,(a.y+b.y)/2-12));
        node('rect', {x:x-3,y:y-17,width:140,height:24,rx:3,fill:'#fff',stroke:'#185ca3'});
        node('text', {x,y,fill:'#17212b','font-size':14,'font-family':'sans-serif'}).textContent = `${mm(Math.hypot(last.x-first.x,last.y-first.y))} мм`;
      }
      for (const p of [a,b]) node('circle', {cx:p.x,cy:p.y,r:4,fill:'#fff',stroke:'#185ca3','stroke-width':2});
    }
    // Only DOM preview is extended; export state, strokes, compile payloads and print paths are untouched.
    const render = ed.render;
    ed.render = function(...args) { const result = render.apply(this,args); sync(); return result; };
    new ResizeObserver(sync).observe(canvas);
    sync(); window.sheetToolsReady = true;
  }
  if (document.readyState === 'loading') window.addEventListener('DOMContentLoaded', init); else init();
})();
