/* Named formatting never imports a project or overwrites document contents. */
(() => {
  async function init() {
    while (!window.documentToolsReady || !window.paperProfilesReady || !window.compactReviewReady) await new Promise(resolve => setTimeout(resolve, 30));
    const ed = window.editor, ui = window.documentTools;
    const host = document.getElementById('open-page-settings')?.parentElement;
    if (!host) return;
    const realismKeys = ['paragraph_indent', 'line_start_drift_mm', 'hyphenation', 'compact_lines'];
    function capture() {
      return {...window.paperProfiles.capture(), fontSize: ed.fontSize,
        realism: Object.fromEntries(realismKeys.map(key => [key, ed.realism[key]]))};
    }
    async function apply(row) {
      // paperProfiles.apply records a single undo snapshot and touches only paper keys.
      await window.paperProfiles.apply({name: row.name, paper: row.format});
      ed.fontSize = row.format.fontSize;
      for (const key of realismKeys) if (key in row.format.realism) ed.realism[key] = row.format.realism[key];
      if (ed.gridSettings.writeOnLines) ed.realism.compact_lines = false;
      for (const id of ['font-size', 'toolbar-font-size']) {
        const input = document.getElementById(id); if (input) input.value = ed.fontSize;
      }
      ed.triggerRecompile();
      await ed.flushCompilation();
      await window.app?.flushAutosave?.();
    }
    function dialog(title, id) {
      const focus = document.activeElement, view = ui.dialog(title);
      view.d.id = id; view.d.classList.add('paper-tools-dialog'); view.d.setAttribute('aria-label', title);
      view.d.querySelector('header button')?.setAttribute('aria-label', 'Закрыть');
      view.d.addEventListener('close', () => { if (focus?.isConnected) focus.focus(); }, {once: true});
      return view;
    }
    async function open() {
      const view = dialog('Шаблоны оформления', 'work-templates-dialog');
      ui.paragraph(view.body, 'Сохраните формат листа, поля, разметку, размер букв, шаг письма и общие настройки абзацев. Текст, изображения, почерк и настройки плоттера сохраняются в документе.');
      const label = document.createElement('label'); label.textContent = 'Шаблон';
      const select = document.createElement('select'); select.id = 'work-template-select'; label.append(select); view.body.append(label);
      const status = ui.paragraph(view.body, 'Загрузка шаблонов…'); status.setAttribute('role', 'status');
      const nameLabel = document.createElement('label'); nameLabel.textContent = 'Название нового шаблона';
      const name = document.createElement('input'); name.id = 'work-template-name'; name.maxLength = 80; name.placeholder = 'Например, конспект в клетку'; nameLabel.append(name); view.body.append(nameLabel);
      let rows = [];
      function describe() {
        const row = rows.find(item => item.id === select.value);
        use.disabled = !row;
        remove.disabled = !row;
        status.textContent = row ? `${row.format.pageWidth} × ${row.format.pageHeight} мм · буквы ${row.format.fontSize} мм · шаг ${row.format.lineSpacing} мм` : 'Пока нет шаблонов. Сохраните текущее оформление.';
      }
      function render(items, id) {
        rows = items; select.replaceChildren();
        for (const row of rows) { const option = document.createElement('option'); option.value = row.id; option.textContent = row.name; select.append(option); }
        if (id) select.value = id;
        describe();
      }
      ui.button(view.footer, 'work-template-save', 'Сохранить текущее', async () => {
        const result = await ui.api('/api/work-templates', {action: 'save', name: name.value, format: capture()});
        render(result.templates, result.id); name.value = ''; view.error.hidden = true;
      });
      const use = ui.button(view.footer, 'work-template-apply', 'Применить', async () => {
        const row = rows.find(item => item.id === select.value); if (row) { await apply(row); view.d.close(); }
      });
      const remove = ui.button(view.footer, 'work-template-delete', 'Удалить', async () => {
        const row = rows.find(item => item.id === select.value);
        if (!row || !confirm(`Удалить шаблон «${row.name}»? Оформление документа сохранится.`)) return;
        render((await ui.api('/api/work-templates', {action: 'delete', id: row.id})).templates);
        setTimeout(describe, 0);
      });
      remove.disabled = true;
      use.classList.add('btn-primary'); use.disabled = true;
      ui.button(view.footer, '', 'Закрыть', () => view.d.close());
      select.onchange = describe;
      try { render((await ui.api('/api/work-templates')).templates); }
      catch (error) { view.error.hidden = false; view.error.textContent = error.message; status.textContent = 'Не удалось загрузить шаблоны'; }
    }
    async function backup() {
      const view = dialog('Резервная копия', 'user-backup-dialog');
      ui.paragraph(view.body, 'ZIP-архив содержит сохранённые в приложении проекты, пользовательские почерки, предпочтения, профили бумаги, шаблоны, подготовленные задания и историю. Файлы проектов в других папках нужно скопировать отдельно.');
      ui.paragraph(view.body, 'Ключи доступа, пароли, журналы и файлы программы исключены. Восстановление из архива пока выполняется вручную.');
      const status = ui.paragraph(view.body, ''); status.setAttribute('role', 'status');
      ui.button(view.footer, 'user-backup-download', 'Скачать ZIP', async () => {
        await window.app?.flushAutosave?.(); status.textContent = 'Подготовка архива…';
        const response = await fetch('/api/user-backup');
        if (!response.ok) { status.textContent = ''; throw Error('Не удалось создать резервную копию'); }
        const url = URL.createObjectURL(await response.blob()), link = document.createElement('a');
        link.href = url; link.download = 'Pero-backup-' + new Date().toISOString().slice(0, 10) + '.zip';
        document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 30000);
        status.textContent = 'Архив передан браузеру для сохранения.';
      });
      ui.button(view.footer, '', 'Закрыть', () => view.d.close());
    }
    ui.button(host, 'work-templates-open', 'Шаблоны…', open);
    ui.button(document.getElementById('document-history').parentElement, 'user-backup-open', 'Резервная копия…', backup);
    window.workTemplates = {capture, apply, open};
    window.workTemplatesReady = true;
  }
  if (document.readyState === 'loading') window.addEventListener('DOMContentLoaded', init); else init();
})();
