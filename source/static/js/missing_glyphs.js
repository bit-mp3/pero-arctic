(() => {
  function show(problem, onEdit) {
    const characters = problem?.characters;
    if (!characters?.length) return false;
    if (document.getElementById('missing-glyphs-dialog')?.open) return true;

    const ui = window.documentTools;
    if (!ui) throw Error('Проверка почерка ещё загружается. Повторите попытку.');
    const title = 'Не хватает символов в почерке';
    const view = ui.dialog(title);
    view.d.id = 'missing-glyphs-dialog';
    view.d.classList.add('paper-tools-dialog');
    view.d.setAttribute('aria-label', title);
    view.d.querySelector('header button')?.setAttribute('aria-label', 'Закрыть');
    view.error.setAttribute('role', 'alert');
    ui.paragraph(view.body, `На текущем листе есть символы, которых нет в почерке «${problem.font_name || problem.font_id}».`);

    const label = document.createElement('label');
    label.textContent = 'Символы для рисования';
    const select = document.createElement('select');
    select.id = 'missing-glyph-select';
    select.size = Math.min(6, Math.max(2, characters.length));
    for (const char of characters) {
      const option = document.createElement('option');
      const code = char.codePointAt(0).toString(16).toUpperCase().padStart(4, '0');
      option.value = char;
      option.textContent = `${/\p{M}/u.test(char) ? '◌' : ''}${char} · U+${code}`;
      select.append(option);
    }
    select.selectedIndex = 0;
    label.append(select);
    view.body.append(label);
    ui.paragraph(view.body, 'Нарисуйте символы, сохраните почерк и повторите печать.');

    ui.button(view.footer, 'missing-glyph-close', 'Закрыть', () => view.d.close());
    const draw = ui.button(view.footer, 'missing-glyph-draw', 'Нарисовать', async () => {
      const builder = window.fontBuilder;
      const manager = window.fontManager;
      const tab = document.querySelector('[data-tab="font-creator"]');
      if (!builder?.openMissingSymbols || !manager || !tab) {
        throw Error('Редактор почерка недоступен.');
      }
      view.error.hidden = true;
      const selected = select.value;
      await builder.ready;
      if (!view.d.open || !await manager.editSelected(problem.font_id, {keepWorking: true})) return;
      if (!view.d.open) return;
      if (!builder.openMissingSymbols(characters, selected)) throw Error('Не удалось открыть выбранный символ.');
      view.d.close();
      onEdit?.();
      tab.click();
      tab.focus();
    });
    draw.classList.add('btn-primary');
    select.focus();
    return true;
  }

  window.missingGlyphs = {show};
})();
