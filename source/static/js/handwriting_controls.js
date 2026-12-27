/* Numeric effect values can extend the slider's range. */
(() => {
  async function init() {
    await window.app.sessionReady;
    const editor = window.editor;
    const fields = [
      ['jitter-y', 'humanize', 'jitter_y', 'Дрожание базовой линии', 0, 10, true],
      ['jitter-x', 'humanize', 'jitter_x', 'Разброс букв по горизонтали', 0, 10],
      ['slant-degrees', 'humanize', 'slant_degrees', 'Наклон букв, °', -45, 45],
      ['jitter-rot', 'humanize', 'jitter_rot', 'Разброс наклона', 0, 6, true],
      ['waviness', 'humanize', 'waviness', 'Дрожание штриха', 0, 8],
      ['line-waviness', 'realism', 'line_waviness', 'Неровность строки', 0, 8, true],
      ['line-curve-up', 'realism', 'line_curve_up_mm', 'Изгиб вверх, мм', 0, 10, true],
      ['line-curve-down', 'realism', 'line_curve_down_mm', 'Изгиб вниз, мм', 0, 10, true],
      ['left-jitter', 'realism', 'left_jitter', 'Разброс начала строк', 0, 10],
      ['spacing-variation', 'realism', 'spacing_variation', 'Разброс пробелов, %', 0, 300, false, 30],
    ];
    const first = document.getElementById('jitter-y')?.closest('.range-field');
    if (!first) return;
    const hint = document.createElement('p');
    hint.className = 'handwriting-guide-hint';
    hint.id = 'handwriting-guide-hint';
    hint.textContent = 'Изгиб и дрожание сохраняются. На листе они появятся после отключения письма по линиям.';
    // Keep the guidance visible even when the first group is collapsed.
    (first.closest('.accordion-item') || first).before(hint);
    const hand = document.getElementById('sidebar-panel-hand') || first.closest('.sidebar-section');
    for (const [i, button] of [...hand.querySelectorAll('.accordion-header')].entries()) {
      const area = button.nextElementSibling;
      const item = button.parentElement;
      area.id = 'hand-effects-' + i;
      button.setAttribute('aria-controls', area.id);
      const expand = open => {
        button.setAttribute('aria-expanded', String(open));
        area.hidden = !open;
        item.classList.toggle('open', open);
      };
      expand(item.classList.contains('open'));
      button.addEventListener('click', () => expand(area.hidden));
    }
    const controls = [];
    for (const [id, group, key, title, min, initialMax, onGuide, scale = 1] of fields) {
      const slider = document.getElementById(id);
      const header = slider?.closest('.range-field')?.querySelector('.range-header');
      if (!header) continue;
      const number = document.createElement('input');
      number.type = 'number';
      number.id = id + '-number';
      number.min = min;
      const fixedAngle = id === 'slant-degrees';
      if (fixedAngle) number.max = initialMax;
      number.step = scale === 30 || id === 'slant-degrees' ? '1' : '0.1';
      const label = document.createElement('label');
      label.htmlFor = number.id;
      label.textContent = title;
      const valueBox = document.createElement('div');
      valueBox.className = 'handwriting-stepper';
      const arrows = document.createElement('div');
      arrows.className = 'handwriting-arrows';
      valueBox.append(number, arrows);
      header.replaceChildren(label, valueBox);
      header.classList.add('handwriting-value');
      slider.setAttribute('aria-label', title);
      slider.min = min;
      slider.max = initialMax;
      slider.step = number.step;
      const originalTitle = slider.title;
      const sync = (guided) => {
        const value = Number(editor[group][key] || 0) * scale;
        if (!fixedAngle && value > Number(slider.max)) {
          slider.max = Math.ceil(value);
        }
        slider.value = value;
        if (document.activeElement !== number) number.value = Number(value.toFixed(3));
        slider.title = guided && onGuide ? hint.textContent : originalTitle;
        if (onGuide) {
          header.parentElement.classList.toggle('guide-holds-value', guided);
          for (const input of [slider, number]) {
            if (guided) input.setAttribute('aria-describedby', hint.id);
            else input.removeAttribute('aria-describedby');
          }
        }
      };
      const step = (direction) => {
        if (!Number.isFinite(number.valueAsNumber)) number.value = Number(editor[group][key] || 0) * scale;
        if (direction > 0) number.stepUp();
        else number.stepDown();
        commit(number);
      };
      for (const [direction, symbol, action] of [[1, '▴', 'Увеличить'], [-1, '▾', 'Уменьшить']]) {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = symbol;
        button.setAttribute('aria-label', action + ' «' + title + '»');
        button.addEventListener('click', () => step(direction));
        arrows.append(button);
      }
      number.addEventListener('keydown', event => {
        if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
        event.preventDefault();
        step(event.key === 'ArrowUp' ? 1 : -1);
      });
      const commit = (input) => {
        const value = input.valueAsNumber;
        if (!Number.isFinite(value)) {
          number.value = Number(editor[group][key] || 0) * scale;
          return;
        }
        const bounded = fixedAngle ? Math.max(min, Math.min(initialMax, value)) : Math.max(min, value);
        editor[group][key] = bounded / scale;
        number.value = bounded;
        editor.syncHandwritingControls();
        editor.triggerRecompile();
      };
      slider.addEventListener('input', () => commit(slider));
      number.addEventListener('change', () => commit(number));
      controls.push(sync);
    }
    const style = document.createElement('style');
    style.textContent = `
      .handwriting-value{gap:8px;align-items:center}
      .handwriting-stepper{display:flex;align-items:center;gap:3px;flex:none}
      .handwriting-stepper input{width:60px;min-width:0;appearance:textfield}
      .handwriting-stepper input::-webkit-inner-spin-button{appearance:none}
      .handwriting-arrows{display:grid;gap:2px}
      .handwriting-arrows button{width:23px;height:20px;padding:0;line-height:1;cursor:pointer}
      .handwriting-guide-hint{font-size:11px;line-height:1.45;color:var(--text-muted)}
    `;
    document.head.append(style);
    editor.syncHandwritingControls = () => {
      const guided = !!editor.gridSettings?.writeOnLines && editor.gridType !== 'none';
      hint.hidden = !guided;
      controls.forEach(sync => sync(guided));
    };
    editor.syncHandwritingControls();
    window.handwritingControlsReady = true;
  }
  if (document.readyState === 'loading') window.addEventListener('DOMContentLoaded', init);
  else init();
})();
