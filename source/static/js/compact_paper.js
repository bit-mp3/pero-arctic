/* Group existing controls after the asynchronous paper tools have mounted.
   The original nodes keep their listeners, history and saved values. */
(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  function setupRuling(panel, ruling, guides) {
    const ed = window.editor;
    const format = panel.querySelector('[data-section=format]');
    const heading = format.querySelector('.command-heading');
    const paperHeading = guides.querySelector('.command-heading');
    const toggle = byId('write-on-lines');
    const interval = byId('toolbar-line-spacing');
    const intervalName = interval.closest('label').firstElementChild;
    const pitchLabel = document.createElement('label');
    pitchLabel.id = 'paper-pitch-field';
    pitchLabel.setAttribute('translate', 'no');
    pitchLabel.innerHTML = '<span></span><input id="paper-pitch" type="number" min="1" max="50" step="any" inputmode="decimal" required>';
    heading.after(pitchLabel);
    const pitch = byId('paper-pitch');
    const stride = document.createElement('select');
    stride.id = 'paper-stride';
    stride.setAttribute('translate', 'no');
    stride.innerHTML = '<option value="0" disabled></option><option value="1"></option><option value="2"></option>';
    stride.setAttribute('aria-describedby', 'write-on-lines-hint');
    ruling.append(stride);
    intervalName.setAttribute('translate','no');
    const label = toggle.closest('label');
    label.setAttribute('translate', 'no');
    let previous;
    function sync(force=false) {
      const g = ed.gridSettings, lined = ed.gridType === 'lined', grid = ed.gridType === 'squared';
      const ruled = grid || lined, dual = lined && g.copybook;
      const guided = ruled && g.writeOnLines;
      const byCount = lined && g.lineMode === 'count';
      const gap = ed.paperPitchMm(), step = ed.rulingStepMm();
      const en = document.documentElement.lang === 'en';
      const key = [ed.gridType, guided, dual, byCount, gap, step, en].join('/');
      if (guided) interval.value = String(Number(step.toFixed(3)));
      if (!force && previous === key) return;
      previous = key;
      const t = (ru,eng) => en ? eng : ru;
      heading.hidden = ruled;
      pitchLabel.hidden = !ruled;
      pitchLabel.firstChild.textContent = grid ? t('Клетка, мм','Cell, mm') : t('Шаг, мм','Pitch, mm');
      pitch.setAttribute('aria-label',grid ? t('Сторона клетки, мм','Grid cell size, mm') : t('Шаг линейки, мм','Ruled line pitch, mm'));
      pitch.value = String(Number(gap.toFixed(3)));
      pitch.readOnly = !!(byCount || dual);
      pitch.title = pitch.readOnly ? t('Измените настройки в окне «Разлиновка»','Use Grid & lines to change this value') : pitch.getAttribute('aria-label');
      paperHeading.hidden = ruled && !dual;
      stride.hidden = !ruled || !!dual;
      stride.options[0].textContent = t('Вручную','Manual');
      stride.options[1].textContent = t('Каждая строка','Every line');
      stride.options[2].textContent = t('Через одну','Every other');
      stride.value = guided ? String((grid ? g.rowStride : g.lineStride) === 2 ? 2 : 1) : '0';
      stride.setAttribute('aria-label',t('На каких строках писать','Write on lines'));
      label.lastChild.textContent = t('По линиям','Follow lines');
      intervalName.textContent = guided ? t('Шаг письма','Row pitch') : t('Интервал','Spacing');
      interval.setAttribute('aria-label',guided ? t('Интервал по линиям, мм','Spacing from ruling, mm') : t('Межстрочный интервал, мм','Line spacing, mm'));
    }
    function apply() {
      ed.render();
      ed.triggerRecompile();
      window.app.flushAutosave?.();
    }
    pitch.onchange = () => {
      if (pitch.readOnly || !pitch.reportValidity()) {sync(true);return;}
      const value = Number(pitch.value);
      if (value === ed.paperPitchMm()) return;
      ed.history?.push('Шаг разлиновки');
      ed.gridSettings[ed.gridType === 'squared' ? 'cellMm' : 'ruleMm'] = value;
      apply();
    };
    pitch.onkeydown = e => {
      if (e.key === 'Enter') { e.preventDefault(); pitch.blur(); }
      if (e.key === 'Escape') { e.preventDefault(); sync(true); }
    };
    stride.onchange = () => {
      ed.history?.push('Письмо по линиям');
      ed.setPaperBinding(true);
      ed.gridSettings[ed.gridType === 'squared' ? 'rowStride' : 'lineStride'] = Number(stride.value);
      apply();
    };
    ed.syncPaperRibbon = sync;
    sync();
  }

  function arrange(panel) {
    const guides = panel.querySelector('.grid-guide-section');
    const margins = panel.querySelector('[data-section=margins]');
    const spacing = panel.querySelector('[data-section=spacing]');
    const ruling = byId('write-on-lines-section');
    const origin = byId('start-point-section');
    const slot = byId('print-origin-slot');
    if (!slot || !origin || !ruling || !guides || !margins || !spacing ||
        !byId('work-templates-open') || !byId('paper-profiles-open')) return false;

    const baseline = byId('zero-on-baseline').closest('label');
    origin.querySelector('select').after(baseline);
    byId('set-start-point').classList.replace('btn-tool', 'btn-secondary');
    slot.append(origin);
    panel.classList.add('compact-paper');
    byId('toolbar-remove-bottom-margin').hidden = true;

    const guideButtons = guides.querySelector('.grid-guide-controls');
    const paperHeading = guides.querySelector('.command-heading');
    paperHeading.id = 'compact-paper-title';
    guides.removeAttribute('aria-label');
    guides.setAttribute('aria-labelledby', paperHeading.id);
    guideButtons.prepend(byId('open-page-settings'));
    guideButtons.append(byId('work-templates-open'));
    margins.before(guides);
    ruling.querySelector('.command-heading').hidden = true;
    guides.insertBefore(ruling, guideButtons);
    byId('write-on-lines').setAttribute('aria-describedby', 'write-on-lines-hint');
    const status = byId('compact-lines-status');
    status.setAttribute('role', 'status');
    spacing.querySelector('.command-heading').after(status);

    setupRuling(panel, ruling, guides);
    const headings = [
      [byId('paper-margin-left').closest('label').firstElementChild, 'Левое поле', 'Left margin'],
      [byId('paper-margin-right').closest('label').firstElementChild, 'Правое поле', 'Right margin'],
      [paperHeading, 'Бумага', 'Paper'],
      [margins.querySelector('.command-heading'), 'Поля, мм', 'Margins, mm'],
      [spacing.querySelector('.command-heading'), 'Строки, мм', 'Lines, mm'],
      [byId('problem-top-margin-quick').closest('label').firstElementChild, 'Задача', 'Task top'],
      [byId('paragraph-start-drift').closest('label').firstElementChild, 'Разброс', 'Variation'],
      [byId('open-page-settings'), 'Размер листа…', 'Page setup…'],
      [byId('guide-open-count'), 'Разлиновка…', 'Grid & lines…'],
      [byId('paper-profiles-open'), 'Профили…', 'Profiles…'],
      [byId('compact-lines-button').querySelector('span'), 'Уплотнить', 'Compact lines'],
      [byId('remove-blank-lines'), 'Убрать пустые', 'Remove blanks']
    ];
    function localize() {
      const en = document.documentElement.lang === 'en';
      window.editor.syncPaperRibbon(true);
      for (const [node, ruText, enText] of headings) {
        node.setAttribute('translate', 'no');
        node.textContent = en ? enText : ruText;
      }
      baseline.lastChild.textContent = en ? 'Y origin at letter baseline' : 'Ноль Y по нижней линии букв';
      baseline.title = en
        ? 'Place the pen on the first ruled line. Leave room above it for letters and below it for descenders. Use 0° or 180° rotation.'
        : 'Поставьте ручку на первую строку. Оставьте место сверху для букв, снизу для хвостиков. Поворот 0° или 180°.';
      byId('write-on-lines').closest('label').title = en
        ? 'Use the paper ruling instead of manual line spacing'
        : 'Использовать шаг разлиновки вместо ручного интервала';
      byId('open-page-settings').title = en ? 'Paper size and rotation' : 'Размер листа и поворот при печати';
      byId('guide-open-count').title = en ? 'Grid size and ruling' : 'Размер клетки и шаг линейки';
      byId('paper-profiles-open').title = en ? 'Paper profiles' : 'Профили бумаги';
      byId('paragraph-start-drift').setAttribute('aria-label', en ? 'Paragraph start variation, mm' : 'Разброс начала абзаца, мм');
      byId('problem-top-margin-quick').setAttribute('aria-label', en ? 'Task top margin, mm' : 'Верхнее поле задачи, мм');
    }
    localize();
    window.addEventListener('pero-language-change', localize);
    return true;
  }

  function mount() {
    const panel = byId('ribbon-panel-layout');
    if (!panel || arrange(panel)) return;
    const observer = new MutationObserver(() => {
      if (arrange(panel)) observer.disconnect();
    });
    observer.observe(panel, {subtree: true, childList: true});
  }
  if (document.readyState === 'loading') window.addEventListener('DOMContentLoaded', mount, {once: true});
  else mount();
})();
