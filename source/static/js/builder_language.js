/* The selected alphabet is a view into a font, not a second copy of its glyphs. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const {languages, options, hasInk, unique} = window.peroAlphabets;
  const preference = 'pero-alphabet-v1';
  const isLetterCategory = key => /^(?:ru|en|alphabet)_(lower|upper)$/.test(key);
  function mount(b) {
    if (!b || b.alphabet) return;
    const tabs = document.querySelector('.glyph-category-tabs');
    const input = $('builder-test-sentence');
    const specimen = $('specimen-test-text');
    // The gallery phrase is a sample until the first edit. The live test
    // below the drawing canvas follows the separately chosen alphabet.
    if (specimen) {
      let edited = specimen.value !== specimen.defaultValue, updating = false;
      const localizePhrase = () => {
        if (edited) return;
        const en = window.PeroI18n?.code === 'en';
        const phrase = en ? 'The quick brown fox jumps over the lazy dog' : specimen.defaultValue;
        if (specimen.value === phrase) return;
        specimen.value = phrase;
        if ($('font-manager-modal')?.classList.contains('active')) {
          updating = true;
          specimen.dispatchEvent(new Event('input'));
          updating = false;
        }
      };
      specimen.addEventListener('input', () => { if (!updating) edited = true; });
      window.addEventListener('pero-language-change', localizePhrase);
      localizePhrase();
    }
    const sampleButton = document.createElement('button');
    sampleButton.id = 'alphabet-sample';
    sampleButton.type = 'button';
    sampleButton.className = 'alphabet-link';
    const originalPunctuation = b.categories.punct;
    const picker = document.createElement('section');
    picker.className = 'alphabet-picker';
    picker.setAttribute('aria-label', 'Алфавит почерка');
    picker.innerHTML =
      '<div class="alphabet-heading"><label for="builder-language">Алфавит</label>' +
      '<select id="builder-language" aria-label="Язык алфавита"></select>' +
      '<button class="alphabet-shortcut" type="button" data-lang="ru" title="Русский" aria-label="Русский">RU</button>' +
      '<button class="alphabet-shortcut" type="button" data-lang="en" title="Английский" aria-label="Английский">EN</button></div>' +
      '<div class="alphabet-register" role="group" aria-label="Буквы и знаки">' +
      '<button type="button" id="alphabet-lower">Строчные</button>' +
      '<button type="button" id="alphabet-upper">Прописные</button>' +
      '<button type="button" id="alphabet-symbols" aria-controls="alphabet-more" aria-expanded="false">Знаки <span aria-hidden="true">⌄</span></button></div>' +
      '<div id="alphabet-more" hidden></div>' +
      '<div class="alphabet-meter"><span id="alphabet-progress" role="status" aria-atomic="true"></span>' +
      '<button type="button" id="alphabet-next" class="alphabet-link" title="Перейти к следующей букве без штрихов">К пустой букве →</button></div>';
    tabs.before(picker);
    const select = $('builder-language'), more = $('alphabet-more'), symbols = $('alphabet-symbols');
    // Keep the original symbol tabs, custom groups, pointer handlers and file actions.
    const add = $('add-unicode-symbol');
    const groups = document.querySelector('.custom-section-tabs');
    for (const child of [...tabs.children]) {
      if (isLetterCategory(child.dataset.cat)) child.remove();
      if (child.dataset.cat === 'punct') child.textContent = 'Пунктуация';
      if (child.dataset.cat === 'math_greek') child.textContent = 'Греческие';
    }
    more.append(tabs);
    if (add) more.append(add);
    if (groups) more.append(groups);
    const lower = $('alphabet-lower'), upper = $('alphabet-upper');
    const progress = $('alphabet-progress'), next = $('alphabet-next');
    const grid = $('glyph-grid');
    let all = '', sampleTouched = false, previousSample = input.value;
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem(preference) || '{}') || {}; } catch (_) {}
    const remember = () => {
      const cursor = {id:b.alphabet.id, char:b.currentChar, category:b.currentCategory};
      if (cursor.id === saved.id && cursor.char === saved.char && cursor.category === saved.category) return;
      saved = cursor;
      try { localStorage.setItem(preference, JSON.stringify(cursor)); } catch (_) {}
    };
    function revealSymbols(open) {
      more.hidden = !open;
      symbols.setAttribute('aria-expanded', String(open));
    }
    function syncCategories() {
      const key = b.currentCategory;
      lower.setAttribute('aria-pressed', String(key === lower.dataset.cat));
      upper.setAttribute('aria-pressed', String(key === upper.dataset.cat));
      symbols.setAttribute('aria-pressed', String(!isLetterCategory(key)));
      for (const tab of tabs.querySelectorAll('[data-cat]')) {
        const selected = tab.dataset.cat === key;
        tab.classList.toggle('active', selected);
        tab.setAttribute('aria-pressed', String(selected));
      }
      grid.lang = isLetterCategory(key) ? b.alphabet.id : '';
    }
    function updateProgress() {
      const ready = [...all].filter(ch => hasInk(b.fontData, ch)).length;
      const text = 'Готово ' + ready + ' из ' + [...all].length;
      if (progress.textContent !== text) progress.textContent = text;
      next.disabled = ready === [...all].length;
      next.textContent = next.disabled ? 'Все буквы готовы' : 'К пустой букве →';
      for (const tile of grid.querySelectorAll('.glyph-tile')) {
        const ch = tile.querySelector('.glyph-char')?.textContent;
        const ink = hasInk(b.fontData, ch);
        tile.classList.toggle('has-strokes', ink);
        tile.setAttribute('aria-label', ch + (ink ? ', есть рисунок' : ', пусто'));
        tile.setAttribute('aria-pressed', String(ch === b.currentChar));
      }
    }
    const originalGrid = b.renderGlyphGrid.bind(b);
    b.renderGlyphGrid = function(...args) {
      // Recount inherited variants after erasing or undoing the primary glyph.
      b.syncInheritedVariants?.();
      const result = originalGrid(...args);
      syncCategories();
      updateProgress();
      return result;
    };
    // Keep the alphabet and grid accessible in short desktop windows. Only the
    // picker column scrolls. A page resize must not reset the drawing surface.
    const sidebar = picker.closest('.glyph-picker-sidebar');
    function revealRows(activeOnly = false) {
      if (!sidebar.clientHeight || sidebar.scrollHeight <= sidebar.clientHeight || matchMedia('(max-width:900px)').matches) return;
      const tile = grid.querySelector(activeOnly ? '.glyph-tile.active' : '.glyph-tile');
      if (!tile) return;
      const host = sidebar.getBoundingClientRect(), box = tile.getBoundingClientRect();
      const bottom = box.bottom + (activeOnly ? 0 : box.height + 4) + 10;
      if (bottom > host.bottom) sidebar.scrollTop += bottom - host.bottom;
      else if (activeOnly && box.top < host.top + picker.offsetHeight) {
        sidebar.scrollTop -= host.top + picker.offsetHeight + 8 - box.top;
      }
    }
    if (window.fontBuilder) {
      const observer = new ResizeObserver(() => {
        if (sidebar.scrollTop === 0) revealRows();
        revealRows(true);
      });
      observer.observe(sidebar);
      more.addEventListener('click', () => requestAnimationFrame(() => revealRows()));
    }
    grid.addEventListener('focusin', e => {
      if (e.target.matches('.glyph-tile:focus-visible')) {
        e.target.scrollIntoView({block:'nearest',inline:'nearest'});
      }
    });
    const originalSelect = b.selectChar.bind(b);
    b.selectChar = function(ch, ...args) {
      const language = b.alphabet;
      if (language && !b.categories[b.currentCategory]?.includes(ch)) {
        const target = language.lower.includes(ch) ? lower.dataset.cat :
          language.upper.includes(ch) ? upper.dataset.cat :
          Object.keys(b.categories).find(key => !isLetterCategory(key) && b.categories[key].includes(ch));
        if (target) {
          b.currentCategory = target;
          revealSymbols(!isLetterCategory(target));
          b.renderGlyphGrid();
        }
      }
      const result = originalSelect(ch, ...args);
      if (language) {
        syncCategories();
        remember();
        grid.querySelectorAll('.glyph-tile').forEach(tile => {
          tile.setAttribute('aria-pressed', String(tile.querySelector('.glyph-char')?.textContent === ch));
        });
      }
      return result;
    };
    function openCase(button, ch) {
      const category = button.dataset.cat;
      revealSymbols(false);
      if (b.currentCategory === category && b.categories[category].includes(b.currentChar) && !ch) return;
      b.currentCategory = category;
      b.renderGlyphGrid();
      b.selectChar(ch || [...b.categories[category]][0], 1);
      if (matchMedia('(max-width:900px)').matches) {
        grid.querySelector('.glyph-tile.active')?.scrollIntoView({block:'nearest', inline:'nearest'});
      } else revealRows(true);
    }
    lower.onclick = () => openCase(lower);
    upper.onclick = () => openCase(upper);
    symbols.onclick = () => revealSymbols(more.hidden);
    picker.addEventListener('keydown', e => {
      if (e.key === 'Escape' && !more.hidden) {
        revealSymbols(false);
        symbols.focus();
        e.stopPropagation();
      }
    });
    next.onclick = () => {
      const letters = [...all];
      const index = letters.indexOf(b.currentChar) + 1;
      const target = [...letters.slice(index), ...letters.slice(0, index)].find(ch => !hasInk(b.fontData, ch));
      if (!target) return;
      openCase(b.alphabet.lower.includes(target) ? lower : upper, target);
    };
    input.addEventListener('input', () => { sampleTouched = true; });
    const insertSample = () => {
      input.value = previousSample = b.alphabet.sample;
      input.lang = b.alphabet.id;
      sampleTouched = false;
      b.renderTestPreview();
    };
    sampleButton.onclick = () => {
      if (input.value && (sampleTouched || input.value !== previousSample)) {
        input.setRangeText((input.selectionStart > 0 ? ' ' : '') + b.alphabet.sample,
          input.selectionStart, input.selectionEnd, 'end');
        input.dispatchEvent(new Event('input',{bubbles:true}));
      } else insertSample();
      input.focus();
    };
    input.after(sampleButton);
    input.setAttribute('aria-label', 'Живой тест почерка');
    const galleryAll = document.querySelector('.specimen-cat-btn[data-sec="all"]');
    const galleryButton = document.createElement('button');
    galleryButton.type = 'button';
    galleryButton.className = 'specimen-cat-btn';
    galleryButton.dataset.sec = 'alphabet';
    galleryAll?.after(galleryButton);
    galleryButton.onclick = () => {
      document.querySelectorAll('.specimen-cat-btn').forEach(btn => btn.classList.toggle('active', btn === galleryButton));
      if (window.fontManager) {
        window.fontManager.activeCategory = 'alphabet';
        window.fontManager.renderAlphabet();
      } else {
        b.managerCategory = 'alphabet';
        b.renderSpecimenAlphabet();
      }
    };
    function setLanguage(id, restore = false) {
      const language = languages.get(id);
      if (!language || (!restore && language === b.alphabet && isLetterCategory(b.currentCategory))) return;
      const oldCategory = b.currentCategory;
      const oldChar = b.currentChar;
      // Changing only the language is not a font edit. Pending ink still belongs to the old character.
      if (!restore) b.checkpointAutosave?.();
      b.alphabet = language;
      const prefix = id === 'ru' || id === 'en' ? id : 'alphabet';
      lower.dataset.cat = prefix + '_lower';
      upper.dataset.cat = prefix + '_upper';
      b.categories.alphabet_lower = language.lower;
      b.categories.alphabet_upper = language.upper;
      b.categories.punct = unique(originalPunctuation + language.punctuation);
      all = language.lower + language.upper;
      select.value = id;
      for (const key of picker.querySelectorAll('[data-lang]')) key.setAttribute('aria-pressed', String(key.dataset.lang === id));
      if (galleryButton.classList.contains('active')) galleryAll?.click();
      galleryButton.textContent = language.label;
      galleryButton.hidden = prefix !== 'alphabet';
      const stored = restore && saved.id === id ? saved.char : '';
      let target = stored && all.includes(stored) ? stored : all.includes(oldChar) ? oldChar : '';
      let category = target ? (language.upper.includes(target) ? upper.dataset.cat : lower.dataset.cat)
        : oldCategory.endsWith('_upper') ? upper.dataset.cat : lower.dataset.cat;
      // The last edited glyph in the draft can predate navigation without edits.
      // Prefer the current picker cursor, including when leaving a symbol category.
      const restoreCategory = stored ? saved.category : oldCategory;
      const restoreChar = stored || oldChar;
      if (restore && !isLetterCategory(restoreCategory) && b.categories[restoreCategory]?.includes(restoreChar)) {
        target = restoreChar;
        category = restoreCategory;
      }
      b.currentCategory = category;
      revealSymbols(!isLetterCategory(category));
      b.renderGlyphGrid();
      const ch = target || [...b.categories[category]][0];
      if (ch !== b.currentChar) b.selectChar(ch, 1);
      else remember();
      sampleButton.textContent = 'Пример · ' + language.label;
      sampleButton.title = 'Вставить пример в живой тест';
      if (!sampleTouched && input.value === previousSample) insertSample();
      if (!restore) requestAnimationFrame(() => revealRows(true));
      window.dispatchEvent(new CustomEvent('pero:alphabet', {detail:language}));
    }
    select.onchange = () => setLanguage(select.value);
    for (const key of picker.querySelectorAll('[data-lang]')) key.onclick = () => setLanguage(key.dataset.lang);
    const defaultAlphabet = b.currentCategory.startsWith('en_') || window.PeroI18n?.code === 'en' ? 'en' : 'ru';
    const locale = [saved.id, window.PERO_SHARED_LANGUAGE, defaultAlphabet]
      .find(id => languages.has(id));
    options(select, locale);
    setLanguage(locale, true);
    b.firstAlphabetChar = () => [...(b.currentCategory.endsWith('_upper') ? b.alphabet.upper : b.alphabet.lower)][0];
    b.setAlphabet = setLanguage;
    if (window.fontBuilder && window.top === window && !window.PERO_TEXT_DRAFT) {
      // The desktop server uses a fresh loopback port per session.
      // Serialize preference changes and never overwrite a selection made during startup.
      let linked = false, picked = false, restoring = false, queue = Promise.resolve();
      const storeLanguage = id => {
        queue = queue.then(() => window.pywebview.api.workshop_language(id)).catch(() => null);
      };
      window.addEventListener('pero:alphabet', e => {
        if (restoring) return;
        picked = true;
        if (linked) storeLanguage(e.detail.id);
      });
      async function linkPreference() {
        const api = window.pywebview?.api;
        if (linked || !api?.workshop_language) return;
        linked = true;
        try {
          if (picked) storeLanguage(b.alphabet.id);
          else {
            const code = await api.workshop_language(null);
            if (!picked && languages.has(code) && code !== b.alphabet.id) {
              restoring = true;
              setLanguage(code, true);
            }
          }
        } catch (_) {
          // Local storage is still available in browser previews.
        } finally {
          restoring = false;
          window.peroAlphabetLinked = true;
        }
      }
      window.addEventListener('pywebviewready', linkPreference, {once:true});
      linkPreference();
    }
    b.openGalleryChar = (ch, variant) => {
      if (!all.includes(ch) && /^\p{L}$/u.test(ch)) {
        const found = [...languages.values()].find(language => (language.lower + language.upper).includes(ch));
        if (found) setLanguage(found.id);
      }
      b.selectChar(ch, variant);
      requestAnimationFrame(() => revealRows(true));
    };
    window.builderLanguageReady = true;
  }
  const init = () => mount(window.fontBuilder || window.fontStudio);
  if (window.builderAutosaveReady) init();
  else window.addEventListener('pero:builder-ready', init, {once:true});
})();
