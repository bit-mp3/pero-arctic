/* A user-initiated walkthrough. No print, machine or calibration actions. */
(() => {
  'use strict';
  const docTab = '#main-nav [data-tab="editor"]';
  const steps = [
    [docTab, 'Документ', 'Document',
      'Введите текст или откройте файл. В режиме «Текст + почерк» можно сразу сравнить наборный текст с рукописным листом.',
      'Type or open a file. In Text + handwriting you can compare the typed text with the handwritten page as you edit.'],
    ['#text-font-toolbar', 'Почерк и размер', 'Handwriting and size',
      'На вкладке «Главная» выберите почерк и укажите размер в миллиметрах. Свои буквы можно нарисовать в разделе «Почерк».',
      'Choose a handwriting style on Home and set its size in millimetres. You can draw your own letters in Handwriting.', 'home'],
    ['#ribbon-tab-insert', 'Вставка', 'Insert',
      'Здесь добавляют картинки, формулы, таблицы и графики. Для задачи с «Дано» и «Найти» выберите шаблон задачи.',
      'Add images, formulas, tables and graphs here. For a problem with Given and Find sections, choose the problem template.', 'insert'],
    ['#ribbon-tab-layout', 'Разметка', 'Layout',
      'Выберите формат листа и поля. Для тетради укажите размер клетки или шаг линейки и решите, писать на каждой строке или через одну.',
      'Set paper size and margins. For a notebook, choose the grid or ruling spacing, then write on every line or every other line.', 'layout'],
    ['#ast-open', 'Инструменты', 'Tools',
      'Нажмите Ctrl+Shift+K и введите название инструмента. Здесь есть поиск по тексту, работа с почерком и повторный запуск этого тура.',
      'Press Ctrl+Shift+K and type a tool name. You can find and replace text, tune handwriting or open this tour again.'],
    ['#main-nav [data-tab="visualizer"]', 'Печать', 'Print',
      'Перед печатью проверьте страницу и границы участка в симуляции. Этот тур не подключает плоттер и не отправляет команды.',
      'Before printing, check the page and stroke range in the simulation. This tour does not connect to a plotter or send commands.'],
    ['#ast-calibration', 'Калибровка тетради и пера', 'Paper and pen calibration',
      'Откройте этот пункт в «Инструментах», чтобы проверить положение листа и касание пера. Сейчас показана только кнопка.',
      'Open this tool to check paper alignment and pen contact. The tour only highlights the button.']
  ];

  function init() {
    const api = window.arcticTools;
    if (!api || window.PERO_EMBEDDED_WRITER || window.PERO_TEXT_DRAFT || window.studioTour) return;
    const {T, el, id} = api;
    const launch = id('ast-open');
    if (!launch) return;
    const find = selector => document.querySelector(selector);
    const label = () => T('Знакомство с Arctic', 'Arctic tour');
    let active = null;
    function button(parent, key, run, text) {
      const b = el(parent, 'button', text);
      b.id = 'studio-tour-' + key;
      b.type = 'button';
      b.onclick = run;
      return b;
    }
    function closeButton(parent, key, run) {
      const b = button(parent, key, run, '×');
      b.className = 'tour-close';
      return b;
    }
    function setCloseLabel(b) {
      b.title = T('Закрыть', 'Close');
      b.setAttribute('aria-label', b.title);
    }
    function finish(restore = true) {
      const s = active;
      if (!s) return;
      active = null;
      s.guard.abort();
      cancelAnimationFrame(s.frame);
      s.card.remove();
      s.ring.remove();
      if (!restore) return;
      if (s.hub?.open) s.hub.close();
      if (!window.app?.visualizer?.isStreaming) {
        if (s.ribbon?.isConnected && s.ribbon.getAttribute('aria-selected') !== 'true') s.ribbon.click();
        if (s.tab?.isConnected && !s.tab.classList.contains('active')) s.tab.click();
      }
      launch.focus({preventScroll:true});
    }
    function place() {
      const s = active;
      if (!s) return;
      const b = s.target?.getBoundingClientRect();
      if (!b?.width || !b.height) { finish(); return; }
      const margin = 12, gap = 14, width = innerWidth, height = innerHeight;
      const clamp = (x, max) => Math.max(margin, Math.min(x, max - margin));
      const set = (node,x,y) => {
        node.style.left = Math.round(x) + 'px';
        node.style.top = Math.round(y) + 'px';
      };
      set(s.ring, b.left-3, b.top-3);
      s.ring.style.width = (b.width+6) + 'px';
      s.ring.style.height = (b.height+6) + 'px';
      const w = s.card.offsetWidth, h = s.card.offsetHeight;
      let x = b.left + (b.width-w)/2, y = b.top + (b.height-h)/2;
      if (b.left < 116 && b.width < 120 && width-b.right >= w+gap+margin) x = b.right + gap;
      else if (height-b.bottom >= h+gap+margin) y = b.bottom + gap;
      else if (b.top >= h+gap+margin) y = b.top - h - gap;
      else if (width-b.right >= w+gap+margin) x = b.right + gap;
      else if (b.left >= w+gap+margin) x = b.left - w - gap;
      else y = b.top > height-b.bottom ? b.top - h - gap : b.bottom + gap;
      set(s.card,clamp(x,width-w),clamp(y,height-h));
    }
    function schedule() {
      if (!active) return;
      cancelAnimationFrame(active.frame);
      active.frame = requestAnimationFrame(place);
    }
    function describe() {
      const s = active;
      const [,ru,en,details,translation] = steps[s.index];
      s.count.textContent = label() + ' · ' + (s.index + 1) + ' / ' + steps.length;
      s.title.textContent = T(ru,en);
      s.message.textContent = T(details,translation);
      s.prev.disabled = !s.index;
      s.prev.textContent = T('Назад','Back');
      s.next.textContent = s.index === steps.length-1 ? T('Готово','Done') : T('Дальше','Next');
      setCloseLabel(s.close);
      s.card.dataset.step = s.index + 1;
    }
    function show(i) {
      const s = active;
      if (!s || i < 0) return;
      if (i >= steps.length || window.app?.visualizer?.isStreaming) { finish(); return; }
      const selector = steps[i][0], ribbon = steps[i][5];
      if (ribbon || i === 0) {
        const doc = find(docTab);
        if (!doc?.classList.contains('active')) doc?.click();
        const tab = id('ribbon-tab-' + ribbon);
        if (tab && tab.getAttribute('aria-selected') !== 'true') tab.click();
      }
      let root = document.body;
      if (selector === '#ast-calibration') {
        // Show only the catalogue entry, never launch the calibration tool.
        api.open();
        const hub = id('ast-hub');
        if (!hub?.open) { finish(); return; }
        s.hub = root = hub;
        hub.addEventListener('close', () => {
          if (active === s && s.hub === hub) finish();
        }, {once:true});
      } else if (s.hub) {
        s.hub.close();
        s.hub = null;
      }
      root.append(s.ring, s.card);
      s.index = i;
      s.target = find(selector);
      if (!s.target) { finish(); return; }
      s.target.scrollIntoView({block:s.hub?'center':'nearest', inline:'nearest',behavior:'instant'});
      describe();
      place();
      schedule();
      s.next.focus({preventScroll:true});
    }
    function start() {
      if (active || window.app?.visualizer?.isStreaming) return;
      const hub = id('ast-hub');
      if (hub?.open) hub.close();
      if (find('dialog[open]')) return;
      const s = active = {
        guard:new AbortController(),
        tab:find('#main-nav .nav-tab.active'),
        ribbon:find('#editor-ribbon [role=tab][aria-selected="true"]'),
        ring:el(document.body,'div'),
        card:el(document.body,'aside')
      };
      const {signal} = s.guard;
      s.ring.id = 'studio-tour-ring';
      s.ring.setAttribute('aria-hidden','true');
      s.card.id = 'studio-tour-card';
      s.card.setAttribute('translate','no');
      s.card.setAttribute('role','dialog');
      s.card.setAttribute('aria-labelledby','studio-tour-heading');
      s.card.setAttribute('aria-describedby','studio-tour-text');
      const content = el(s.card,'div');
      content.setAttribute('aria-live','polite');
      content.setAttribute('aria-atomic','true');
      s.count = el(content,'div','','tour-count');
      s.title = el(content,'h2');
      s.title.id = 'studio-tour-heading';
      s.message = el(content,'p');
      s.message.id = 'studio-tour-text';
      s.close = closeButton(s.card,'close',() => finish());
      const row = el(s.card,'div','','tour-actions');
      s.prev = button(row,'back',() => show(s.index-1),'');
      s.next = button(row,'next',() => show(s.index+1),'');
      document.addEventListener('keydown', e => {
        if (e.key === 'Escape') {
          e.preventDefault();
          e.stopPropagation();
          finish();
        } else if (s.card.contains(e.target) && ['ArrowLeft','ArrowRight'].includes(e.key)) {
          e.preventDefault();
          e.stopPropagation();
          show(s.index + (e.key === 'ArrowLeft' ? -1 : 1));
        }
      }, {capture:true,signal});
      document.addEventListener('pointerdown', e => {
        if (!s.card.contains(e.target)) finish(false);
      }, {capture:true,signal});
      document.addEventListener('scroll', schedule, {capture:true,passive:true,signal});
      window.addEventListener('resize', schedule, {passive:true,signal});
      window.addEventListener('pero-language-change', () => { describe(); schedule(); }, {signal});
      show(0);
    }
    api.register('tour',3,'Знакомство с Arctic','Arctic tour',
      'Семь шагов от документа до калибровки','Seven steps from document to calibration',start);
    window.studioTour = {start,close:() => finish()};
  }
  if (document.readyState === 'loading') window.addEventListener('DOMContentLoaded', init);
  else init();
})();
