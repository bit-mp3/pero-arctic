/* Saved commands are fetched from the server; browser data never authorizes motion. */
(() => { async function init() {
  while (!window.documentToolsReady || !window.compactReviewReady) await new Promise(r => setTimeout(r, 30));
  const ui = window.documentTools, ed = window.editor, v = window.visualizer;
  const host = document.getElementById('document-history')?.parentElement;
  if (!host) return;
  async function open() {
    const view = ui.dialog('Готовые задания и журнал');
    view.d.id = 'prepared-jobs-dialog'; view.d.classList.add('paper-tools-dialog');
    view.d.setAttribute('aria-label', 'Готовые задания и журнал');
    view.d.querySelector('header button')?.setAttribute('aria-label', 'Закрыть готовые задания');
    ui.paragraph(view.body, 'Сохраняются точные траектории и команды активной страницы. При повторной печати почерк заново не генерируется. Перед запуском задайте новую точку начала.');
    const nameLabel = document.createElement('label'); nameLabel.textContent = 'Название задания';
    const name = document.createElement('input'); name.id = 'prepared-job-name'; name.maxLength = 80; name.autocomplete = 'off'; nameLabel.append(name); view.body.append(nameLabel);
    const label = document.createElement('label'); label.textContent = 'Сохранённые задания';
    const select = document.createElement('select'); select.id = 'prepared-job-select'; label.append(select); view.body.append(label);
    const note = ui.paragraph(view.body, 'Загрузка…'); note.setAttribute('role', 'status');
    const preview = document.createElement('div'); preview.className = 'paper-sample-preview'; view.body.append(preview);
    const actions = document.createElement('div'); actions.className = 'paper-profile-actions'; view.body.append(actions);
    const journalTitle = document.createElement('h3'); journalTitle.textContent = 'Журнал печати'; view.body.append(journalTitle);
    const journal = document.createElement('ol'); journal.style.cssText = 'max-height:180px;overflow:auto;padding-inline-start:24px'; view.body.append(journal);
    let selected = null, revision = 0, alive = true;
    view.d.addEventListener('close', () => {alive = false; revision++;});
    const save = ui.button(actions, 'prepared-job-save', 'Сохранить активную страницу', async () => {
      if (!name.value.trim()) throw Error('Введите название задания.');
      const compiled = await ui.api('/api/compile-document', ed.buildCompilePayload());
      if (window.missingGlyphs.show(compiled.stats?.missing_glyphs, () => view.d.close())) return;
      if (!compiled.prepared_compile_id) throw Error('Задание нельзя сохранить. Отключите компенсацию перекоса или уменьшите размер документа.');
      const result = await ui.api('/api/prepared-jobs', {action:'save', name:name.value, compile_id:compiled.prepared_compile_id});
      if (alive) await render(result, result.id);
    });
    const remove = ui.button(actions, 'prepared-job-delete', 'Удалить выбранное', async () => {
      if (!selected || !confirm(`Удалить готовое задание «${selected.name}»?`)) return;
      const result = await ui.api('/api/prepared-jobs', {action:'delete', id:selected.id});
      if (alive) await render(result);
      setTimeout(sync, 0);
    });
    const start = ui.button(view.footer, 'prepared-job-start', 'Напечатать выбранное', async () => {
      if (!selected) return;
      if (v.isStreaming || v._startingPrint || v._stoppingPrint) throw Error('Сначала завершите текущее задание.');
      if (!window.app.isConnected) throw Error('Сначала подключите плоттер.');
      const current = selected, s = current.snapshot, st = s.stats;
      if (!confirm(`Печатать «${current.name}» с новой точки? Поднимите ручку и поставьте её в начало координат сохранённого задания (X: ${st.print_origin_x ?? 0}, Y: ${st.print_origin_y ?? 0} мм). Проверьте лист и свободный ход по предпросмотру. Настройки углов и перекоса должны быть отключены.`)) return;
      const epoch = v._requestEpoch; v._startingPrint = true;
      try {
        const session = await fetch('/api/print-session').then(r => r.json());
        if (epoch !== v._requestEpoch || v._stoppingPrint || !alive) return;
        const result = await ui.api('/api/start-print', {print_session:session.token, prepared_job_id:current.id, new_origin:true});
        if (epoch !== v._requestEpoch || v._stoppingPrint) return;
        v.setSimulationData(s.print_strokes, s.gcode_full, s.stats); v._activePrintToken = result.print_session;
        v.cancelledByUser = false; v._alignmentActive = true; v.isStreaming = true; v.setStartStrokeIndex(0);
        v.updateProgress({streaming:true, paused:false, total:s.gcode_full.length, completed:0, percent:0});
        document.querySelector('[data-tab="visualizer"]')?.click(); view.d.close();
      } finally { if (epoch === v._requestEpoch) v._startingPrint = false; }
    });
    start.classList.add('btn-primary');
    ui.button(view.footer, '', 'Закрыть', () => view.d.close());
    function sync() {remove.disabled = start.disabled = !selected;}
    async function describe() {
      const rev = ++revision; selected = null; sync(); preview.replaceChildren();
      if (!select.value) {note.textContent = 'Сохранённых заданий пока нет.'; return;}
      const row = await ui.api('/api/prepared-jobs?id=' + encodeURIComponent(select.value));
      if (!alive || rev !== revision) return;
      selected = row; sync();
      const s = row.snapshot, stats = s.stats, width = Math.max(1, stats.print_width || 210), height = Math.max(1, stats.print_height || 297);
      note.textContent = `Страница ${s.current_page} · ${width} × ${height} мм · ${s.gcode_full.length} команд. Сохранено ${new Date(row.created * 1000).toLocaleString('ru-RU')}.`;
      const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg');
      svg.setAttribute('viewBox', `0 0 ${width} ${height}`); svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', 'Точные сохранённые траектории печати');
      const ox = stats.print_origin_x || 0, oy = stats.print_origin_y || 0;
      for (const stroke of s.print_strokes) {const path = document.createElementNS(ns, 'path'); path.setAttribute('d', stroke.map((p, i) => `${i ? 'L' : 'M'}${p[0] + ox} ${p[1] + oy}`).join(' ')); path.setAttribute('fill', 'none'); path.setAttribute('stroke', 'currentColor'); path.setAttribute('stroke-width', '.35'); svg.append(path);}
      const cross = document.createElementNS(ns, 'path'); cross.setAttribute('d', `M${ox - 2} ${oy}h4M${ox} ${oy - 2}v4`); cross.setAttribute('stroke', '#228345'); cross.setAttribute('stroke-width', '1.5'); cross.setAttribute('vector-effect', 'non-scaling-stroke'); svg.append(cross);
      note.textContent += ' Зелёный крестик — точка начала координат для ручки.';
      preview.append(svg);
    }
    async function render(result, wanted) {
      select.replaceChildren();
      for (const row of result.jobs) {const option = document.createElement('option'); option.value = row.id; option.textContent = row.name; select.append(option);}
      if (wanted) select.value = wanted;
      journal.replaceChildren();
      const states = {started:'Начато', completed:'Завершено', cancelled:'Отменено', failed:'Ошибка / прервано'};
      for (const row of result.journal) {const li = document.createElement('li'); li.textContent = `${new Date(row.started * 1000).toLocaleString('ru-RU')} · ${row.name} · ${states[row.state] || row.state}`; journal.append(li);}
      if (!result.journal.length) {const li = document.createElement('li'); li.textContent = 'Печати пока не было.'; journal.append(li);}
      await describe();
    }
    select.onchange = () => describe().catch(e => {view.error.hidden = false; view.error.textContent = e.message;});
    sync();
    try {await render(await ui.api('/api/prepared-jobs'));}
    catch (e) {view.error.hidden = false; view.error.textContent = e.message; note.textContent = 'Библиотека недоступна';}
  }
  ui.button(host, 'prepared-jobs-open', 'Готовые задания и журнал', open);
  window.preparedJobs = {open}; window.preparedJobsReady = true;
} if (document.readyState === 'loading') window.addEventListener('DOMContentLoaded', init); else init(); })();
