/* A bookmark can only open an editable document and suggest a stroke range.
 * The regular Print button and all controller interlocks remain independent. */
(() => {
  const tr = (ru, en) => document.documentElement.lang === 'en' ? en : ru;
  const path = '/api/resume-sheet';

  async function fingerprint(strokes, stats) {
    // Re-zeroing translates the whole page. Compare the geometry relative to
    // its first point, preserving stroke boundaries and actual drawing order.
    const [ox, oy] = strokes[0][0];
    const length = strokes.reduce((n, s) => n + 1 + 2 * s.length, 3);
    const data = new Int32Array(length);
    data.set([stats.rotation, stats.print_width * 1000, stats.print_height * 1000]);
    let i = 3;
    for (const stroke of strokes) {
      data[i++] = stroke.length;
      for (const [x, y] of stroke) {
        data[i++] = Math.round((x - ox) * 1000);
        data[i++] = Math.round((y - oy) * 1000);
      }
    }
    const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', data));
    return Array.from(hash, byte => byte.toString(16).padStart(2, '0')).join('');
  }

  async function init() {
    if (window !== window.top || window.PERO_TEXT_DRAFT) return;
    while (!window.documentToolsReady || !window.printSafetyReady) await new Promise(r => setTimeout(r, 50));
    const v = window.visualizer, ed = window.editor, tools = window.documentTools;
    const banner = document.getElementById('print-interrupted-banner');
    if (!v || !banner) return;
    const host = document.createElement('section');
    host.id = 'resume-sheet';
    host.setAttribute('translate', 'no');
    host.style.cssText = 'display:grid;gap:6px;margin-block:8px;font-size:13px;line-height:1.45';
    const label = document.createElement('label');
    label.style.cssText = 'display:flex;align-items:center;gap:8px;cursor:pointer;min-height:32px';
    const check = document.createElement('input');
    check.type = 'checkbox';
    check.id = 'resume-sheet-enable';
    check.style.cssText = 'width:16px;height:16px;flex-shrink:0;margin:0';
    const caption = document.createElement('span');
    label.append(check, caption);
    const note = document.createElement('div');
    note.setAttribute('role', 'status');
    const actions = document.createElement('div');
    actions.style.cssText = 'display:flex;flex-wrap:wrap;gap:6px';
    host.append(label, note, actions);
    banner.before(host);
    let state = {}, active = null, warning = '', serial = Promise.resolve();
    const busy = () => v.printRangeLocked || v.isPaused;
    function render() {
      caption.textContent = tr('Запоминать прерванный лист', 'Remember unfinished sheet');
      label.title = tr('Локальная отметка в истории документа. Отключение убирает отметку.',
        'Local bookmark in document history. Turning this off removes the bookmark.');
      check.checked = !!state.enabled;
      check.disabled = busy();
      const item = state.item;
      note.textContent = warning || (!busy() && item ? tr(
        `Лист ${item.page + 1}, примерно штрих №${item.stroke + 1}. Сверьте с бумагой.`,
        `Page ${item.page + 1}, around stroke #${item.stroke + 1}. Check against paper.`) : '');
      note.hidden = !note.textContent;
      actions.style.display = item && !busy() ? 'flex' : 'none';
      open.textContent = tr('Открыть лист', 'Open sheet');
      forget.textContent = tr('Забыть отметку', 'Forget bookmark');
      if (item) banner.classList.add('hidden');
    }
    function enqueue(work) {
      serial = serial.then(work).catch(() => {
        warning = tr('Не удалось сохранить отметку. Доступна история версий.',
          'Bookmark unavailable. Check version history.');
        render();
      });
      return serial;
    }
    async function update(data) {
      state = await tools.api(path, data);
      warning = '';
      render();
    }
    async function restore() {
      if (busy() || !state.item) return;
      const originalId = state.item.id;
      await update();
      const item = state.item;
      if (busy() || item?.id !== originalId) return;
      if (!item.revision) throw Error(tr('Снимок пока не доступен или удалён из истории.',
        'The snapshot is pending or has expired from history.'));
      const saved = await tools.api('/api/document/history/' + item.revision);
      if (busy() || !confirm(tr(
        'Открыть прошлый макет? Текущий документ сохранится в истории. Плоттер не сдвинется.',
        'Open the previous layout? The current document will be saved in history. The pen will not move.'))) return;
      await tools.snapshot(tr('Перед открытием прерванного листа', 'Before opening unfinished sheet'));
      if (busy() || state.item?.id !== item.id) return;
      ed.history.push(tr('Прерванный лист', 'Unfinished sheet'));
      ed.importProjectState({...saved.project, uiSettings:ed.exportProjectState().uiSettings}, false);
      ed.activePageIdx = item.page;
      v.resetPrintRange();
      ed.triggerRecompile();
      const ok = await ed.flushCompilation();
      const current = v.strokes;
      const matches = ok && current.length > item.end && !v.stats?.missing_glyphs?.length &&
        await fingerprint(current, v.stats) === item.shape;
      if (busy()) return;
      if (!matches || current !== v.strokes || ed.activePageIdx !== item.page ||
          v.simulationPageKey !== `${saved.project.documentId}:${item.page}`) {
        throw Error(tr('Геометрия изменилась. Проверьте почерк и разметку. Диапазон не выбран.',
          'Geometry changed. Check handwriting and layout. No range selected.'));
      }
      if (!confirm(tr(
        `Выбрать штрихи ${item.stroke + 1}... ${item.end + 1}? Начало приблизительное. Сверьте с бумагой и поправьте ползунок. Печать запускается отдельно.`,
        `Select strokes ${item.stroke + 1}... ${item.end + 1}? The start is approximate. Check the paper and adjust the slider. Print separately.`))) return;
      if(item.intervals){
        const parts=item.intervals.filter(([a,b])=>b>=item.stroke).map(([a,b])=>[Math.max(a,item.stroke),b]);
        if(!parts.length||parts[0][0]!==item.stroke||parts.at(-1)[1]!==item.end||!v.setPrintGroups(parts))
          throw Error(tr('Проверьте границы выбранной области.','Review the reprint area.'));
      }else{
        v.setEndStrokeIndex(item.end);
        v.setStartStrokeIndex(item.stroke);
      }
      note.textContent = tr('Проверьте начало на листе и положение поднятой ручки перед запуском.',
        'Check the start on paper and the raised pen position before printing.');
      document.getElementById('slider-start-stroke')?.focus();
    }
    const open = tools.button(actions, 'resume-sheet-open', '', restore);
    const forget = tools.button(actions, 'resume-sheet-clear', '', () => {
      if (!busy() && state.item) return enqueue(() => update({action:'discard', id:state.item.id}));
    });
    check.onchange = () => {
      const value = check.checked;
      check.disabled = true;
      enqueue(() => update({action:'enable', value}));
    };
    window.addEventListener('pero-language-change', render);
    await enqueue(() => update());

    // Keep references to this job only. Editing another page during a print
    // must not change the stored geometry, range or progress calculation.
    const dispatch = v._sendPrint.bind(v);
    v._sendPrint = async function (...args) {
      const track = state.enabled && !v._alignmentTest && !window.app?.isVirtual;
      const strokes = v.strokes, stats = v.stats, priorJob = v.printJob;
      const result = await dispatch(...args);
      const job = v.printJob, session = v._activePrintToken;
      setTimeout(render, 0);
      if (track && job && job !== priorJob && !job.finished && session && v.isStreaming) {
        const run = active = {job, ack:0, saved:0};
        enqueue(async () => {
          const shape = await fingerprint(strokes, stats);
          if (run !== active) return;
          await update({action:'begin', shape, session, page:job.page, start:job.startStroke, end:job.endStroke, intervals:job.intervals});
          run.id = state.item.id;
        });
      }
      return result;
    };
    const progress = v.updateProgress.bind(v);
    v.updateProgress = function (p) {
      const before = busy(), run = active;
      const result = progress(p);
      if (run && v.printJob === run.job && v.isStreaming && run.id &&
          p.completed > run.ack && Date.now() - run.saved >= 1000) {
        const stroke = v.lastStreamingStrokeIndex, completed = run.ack = p.completed;
        run.saved = Date.now();
        enqueue(() => update({action:'progress', id:run.id, stroke, completed}));
      }
      if (before !== busy() || !p.streaming) render();
      return result;
    };
    function complete() {
      const run = active;
      active = null;
      if (run) enqueue(() => run.id && update({action:'discard', id:run.id}));
      render();
    }
    const done = window.app.onJobCompleted.bind(window.app);
    window.app.onJobCompleted = function (...args) {
      const result = done(...args);
      if (active && active.job.finished) complete();
      return result;
    };
    const relative = v.finishRelativeJob.bind(v);
    v.finishRelativeJob = function (kind) {
      if (kind === 'section' && active && v.printJob === active.job) complete();
      return relative(kind);
    };
    const stop = v.stopPrint.bind(v);
    v.stopPrint = async function (...args) {
      const result = await stop(...args);
      render();
      return result;
    };
    window.resumeSheetReady = true;
  }
  init();
})();
