/* Paper presets are separate from handwriting, documents and physical machine origin. */
(() => {
  async function init() {
    while (!window.documentToolsReady || !window.gridSettingsReady) await new Promise(r => setTimeout(r, 30));
    const ed = window.editor, ui = window.documentTools;
    const host = document.querySelector('.grid-guide-controls');
    if (!ed || !host) return;
    const keys = ['pagePreset', 'pageWidth', 'pageHeight', 'marginLeft', 'marginRight', 'marginTop', 'marginBottom', 'gridType', 'showRedMargins', 'lineSpacing'];
    const gridKeys = ['cellMm', 'ruleMm', 'lineMode', 'lineCount', 'rowStride', 'lineStride', 'writeOnLines', 'manualSpacing',
      'copybook','copybookHeight','copybookSlant'];
    function capture() {
      const paper = Object.fromEntries(keys.map(k => [k, ed[k]]));
      paper.gridSettings = Object.fromEntries(gridKeys.map(k => [k, ed.gridSettings[k]]));
      return paper;
    }
    async function apply(profile) {
      const p = profile.paper;
      ed.history?.push('Профиль бумаги: ' + profile.name);
      // Assign only the paper whitelist. Do not round-trip images, text or machine state.
      for (const key of keys) if (key in p) ed[key] = p[key];
      const previouslyBound = !!ed.gridSettings.writeOnLines;
      if (!previouslyBound && p.gridSettings.writeOnLines) ed.gridSettings.manualCompact = !!ed.realism.compact_lines;
      Object.assign(ed.gridSettings,{lineStride:1,copybook:false,copybookHeight:4,copybookSlant:false});
      for (const key of gridKeys) if (key in p.gridSettings) ed.gridSettings[key] = p.gridSettings[key];
      if (p.gridSettings.writeOnLines) ed.realism.compact_lines = false;
      else if (previouslyBound) ed.realism.compact_lines = !!ed.gridSettings.manualCompact;
      for (const [id, key] of [['page-preset', 'pagePreset'], ['page-w', 'pageWidth'], ['page-h', 'pageHeight'], ['toolbar-page-top-margin', 'marginTop'], ['toolbar-page-bottom-margin', 'marginBottom'], ['line-spacing', 'lineSpacing'], ['toolbar-line-spacing', 'lineSpacing']]) {
        const input = document.getElementById(id);
        if (input) input.value = ed[key];
      }
      const spacing = document.getElementById('line-spacing-val');
      if (spacing) spacing.textContent = ed.lineSpacing + ' мм';
      document.querySelectorAll('.btn-preset-toggle').forEach(b => b.classList.toggle('active', b.dataset.preset === ed.pagePreset));
      ed.setGridType(p.gridType);
      ed.fitToScreen();
      ed.triggerRecompile();
      await ed.flushCompilation();
      await window.app.flushAutosave?.();
    }
    async function open() {
      const view = ui.dialog('Профили бумаги');
      view.d.classList.add('paper-tools-dialog');view.d.setAttribute('aria-label','Профили бумаги');
      view.d.id = 'paper-profiles-dialog';
      view.d.querySelector('header button')?.setAttribute('aria-label', 'Закрыть профили бумаги');
      const label = document.createElement('label'); label.textContent = 'Выберите бумагу';
      const select = document.createElement('select'); select.id = 'paper-profile-select'; select.name = 'paperProfile'; label.append(select); view.body.append(label);
      const summary = ui.paragraph(view.body, 'Загрузка профилей…'); summary.id = 'paper-profile-summary'; summary.setAttribute('role', 'status');
      const nameLabel = document.createElement('label'); nameLabel.textContent = 'Название своего профиля';
      const name = document.createElement('input'); name.id = 'paper-profile-name'; name.name = 'paperProfileName'; name.type = 'text'; name.maxLength = 80; name.autocomplete = 'off'; name.placeholder = 'Например, тетрадь для механики'; nameLabel.append(name); view.body.append(nameLabel);
      const actions = document.createElement('div'); actions.className = 'paper-profile-actions'; actions.style.cssText = 'display:flex;flex-wrap:wrap;gap:8px;margin:16px 0'; view.body.append(actions);
      let profiles = [];
      function selected() { return profiles.find(p => p.id === select.value); }
      function syncActions() {
        const row = selected();
        rename.disabled = update.disabled = remove.disabled = !row || row.builtin;
        applyButton.disabled = !row;
      }
      function describe() {
        const row = selected();
        syncActions();
        if (!row) { summary.textContent = 'Профиль не выбран'; return; }
        const p = row.paper, gs = p.gridSettings;
        const grid = p.gridType === 'squared' ? `клетка ${gs.cellMm} мм, ${gs.rowStride === 2 ? 'через строку' : 'каждая строка'}` : p.gridType === 'lined' ? (gs.lineMode === 'count' ? `${gs.lineCount} линий` : `линейка ${gs.ruleMm} мм`) : 'без разметки';
        summary.textContent = `${p.pageWidth} × ${p.pageHeight} мм · ${grid}. Поля: слева ${p.marginLeft}, справа ${p.marginRight}, сверху ${p.marginTop}, снизу ${p.marginBottom} мм.`;
        if (gs.copybook && p.gridType==='lined') {
          const pitch=gs.lineMode==='count'?(p.pageHeight-p.marginTop-p.marginBottom)/(gs.lineCount-1):gs.ruleMm;
          const gap=window.ArcticCopybook.options(gs,pitch).gap;
          const en=document.documentElement.lang==='en';
          const fmt=n=>Number(n.toFixed(2)).toLocaleString(en?'en-US':'ru-RU');
          summary.setAttribute('translate','no');
          const description=en?'Double ruling, lowercase '+fmt(gap)+' mm, spacing '+fmt(pitch)+' mm':'Прописи, высота строчных '+fmt(gap)+' мм, шаг '+fmt(pitch)+' мм';
          const sides=[p.marginLeft,p.marginRight,p.marginTop,p.marginBottom].map(fmt).join(', ');
          summary.textContent=p.pageWidth+' × '+p.pageHeight+(en?' mm. ':' мм. ')+description+
            (gs.copybookSlant?(en?', slant guides':', косые направляющие'):'')+
            (en?'. Margins (left, right, top, bottom) ':'. Поля (слева, справа, сверху, снизу) ')+sides+(en?' mm.':' мм.');
        }else summary.removeAttribute('translate');
        name.value = row.builtin ? '' : row.name;
      }
      function render(rows, wanted = select.value) {
        profiles = rows; select.replaceChildren();
        for (const [builtin, title] of [[true, 'Базовые'], [false, 'Мои профили']]) {
          const group = document.createElement('optgroup'); group.label = title;
          if (!builtin) group.dataset.custom = 'true';
          for (const row of rows.filter(p => !!p.builtin === builtin)) {
            const option = document.createElement('option'); option.value = row.id;
            option.textContent = row.id==='builtin-copybook'&&document.documentElement.lang==='en'?'A4 · double ruling 4 / 8 mm':row.name;
            group.append(option);
          }
          if (group.children.length) select.append(group);
        }
        if (rows.some(p => p.id === wanted)) select.value = wanted;
        describe();
      }
      async function change(body) {
        view.error.hidden = true;
        const result = await ui.api('/api/paper-profiles', body);
        render(result.profiles, result.id || select.value);
        // Shared button helper re-enables its clicked button after awaiting us.
        setTimeout(() => { if (view.d.isConnected) syncActions(); }, 0);
      }
      const save = ui.button(actions, 'paper-profile-save', 'Сохранить текущую бумагу', () => change({action: 'save', name: name.value, paper: capture()}));
      save.title = 'Создать собственный профиль из текущих настроек листа';
      const update = ui.button(actions, 'paper-profile-update', 'Обновить выбранный', async () => {
        const row = selected(); if (!row || row.builtin) return;
        if (!confirm(`Заменить настройки профиля «${row.name}» текущими настройками бумаги?`)) return;
        await change({action: 'save', id: row.id, name: name.value, paper: capture()});
      });
      const rename = ui.button(actions, 'paper-profile-rename', 'Переименовать', () => change({action: 'rename', id: select.value, name: name.value}));
      const remove = ui.button(actions, 'paper-profile-delete', 'Удалить профиль', async () => {
        const row = selected(); if (!row || row.builtin) return;
        if (confirm(`Удалить профиль «${row.name}»? Документы и почерки останутся.`)) await change({action: 'delete', id: row.id});
      });
      ui.paragraph(view.body, 'Сохраняются формат, поля, клетка или линейка и шаг письма. Почерк, текст и положение ручки не меняются. Применение к листу можно отменить через Ctrl+Z.');
      const applyButton = ui.button(view.footer, 'paper-profile-apply', 'Применить к листу', async () => { const row = selected(); if (row) { await apply(row); view.d.close(); } });
      applyButton.classList.add('btn-primary');
      ui.button(view.footer, '', 'Закрыть', () => view.d.close());
      select.onchange = describe;
      update.disabled = rename.disabled = remove.disabled = applyButton.disabled = true;
      try { const result = await ui.api('/api/paper-profiles'); render(result.profiles); }
      catch (error) { view.error.hidden = false; view.error.textContent = error.message; summary.textContent = 'Не удалось загрузить профили'; }
    }
    ui.button(host, 'paper-profiles-open', 'Профили бумаги…', open);
    window.paperProfiles = {capture, apply, open};
    window.paperProfilesReady = true;
  }
  if (document.readyState === 'loading') window.addEventListener('DOMContentLoaded', init); else init();
})();
