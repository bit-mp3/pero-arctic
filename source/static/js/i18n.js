/* Localize the application chrome. Document data and the alphabet have their own lifecycles. */
(() => {
  'use strict';
  const catalog = window.PERO_EN;
  const preference = 'pero-ui-language-v1';
  const valid = value => value === 'ru' || value === 'en';
  const normalize = s => s.replace(/[\u2013\u2014]/g, '-').replace(/\s+/g, ' ').trim();
  const plain = s => normalize(s.replace(/[\p{Extended_Pictographic}\uFE0F]/gu, ''));
  const russian = /[а-яё]/i;
  const slots = /\{(\d+)\}/g;
  const literals = new Map(), templates = [];
  for (const [source, target] of Object.entries(catalog)) {
    const key = plain(source);
    if (!key || !russian.test(key)) continue;
    if (!/\{\d+\}/.test(key)) {
      if (!literals.has(key) || key === source) literals.set(key, target);
      continue;
    }
    const parts = key.split(/\{\d+\}/g);
    const anchor = parts.reduce((a, b) => a.length >= b.length ? a : b);
    const weight = parts.join('').length;
    templates.push({parts, anchor, target, weight});
  }
  templates.sort((a, b) => b.weight - a.weight);
  // Match fixed delimiters with indexOf, not a chain of unbounded regex captures.
  // This also keeps error messages containing long filenames inexpensive to display.
  function match(message, parts) {
    if (!message.startsWith(parts[0]) || !message.endsWith(parts.at(-1))) return;
    let pos = parts[0].length;
    const values = [];
    for (let i = 1; i < parts.length; i++) {
      const delimiter = parts[i];
      const last = i === parts.length - 1;
      const end = last ? message.length - delimiter.length :
        delimiter ? message.indexOf(delimiter, pos) : pos;
      if (end < pos) return;
      values.push(message.slice(pos, end));
      pos = end + delimiter.length;
    }
    return values;
  }
  function english(raw, depth = 0) {
    if (!raw || !russian.test(raw) || raw.length > 4096) return raw;
    const key = normalize(raw);
    if (Object.hasOwn(catalog, key)) return catalog[key];
    const label = plain(key);
    if (literals.has(label)) return literals.get(label);
    if (depth > 2) return raw;
    for (const {parts, anchor, target} of templates) {
      if (!label.includes(anchor)) continue;
      const values = match(label, parts);
      if (!values) continue;
      // Only nested messages or units are translatable. Names and typed symbols
      // in other slots must survive even if they happen to match a UI label.
      return target.replace(slots, (_, n) => {
        const value = values[n];
        if (!value) return '';
        if (value === ' в отдельной копии' && parts[n].endsWith('Сохранено')) return ' in a separate copy';
        if (/(?:[:.] |· |^(?:Увеличить|Уменьшить) «?)$/.test(parts[n])
            || parts.at(-1) === ' в процентах' || /^\d+[.,\d]*\s*мм/.test(value))
          return english(value, depth + 1);
        return value;
      });
    }
    if (/\r?\n/.test(raw)) return raw.split(/(\r?\n)/).map(s =>
      russian.test(s) ? english(s, depth + 1) : s).join('');
    if (label.endsWith('.') && literals.has(label.slice(0, -1))) return literals.get(label.slice(0, -1)) + '.';
    return raw;
  }

  let stored;
  try { stored = localStorage.getItem(preference); } catch (_) {}
  const platformLanguage = /^ru\b/i.test(navigator.language) ? 'ru' : 'en';
  const nativePreference = document.documentElement.dataset.interfaceLanguage;
  let code = valid(nativePreference) ? nativePreference : valid(stored) ? stored : platformLanguage;
  const t = value => code === 'en' && typeof value === 'string' ? english(value) : value;
  window.peroT = t;
  const excluded = 'script,style,noscript,template,[translate="no"],[contenteditable]:not([contenteditable=false]),' +
    'pre,code,.console-output,#interface-language option,.glyph-char,#current-char-display,.card-char-label,.fill-glyph>span,' +
    '.font-item-name,#specimen-font-name,.custom-section-tabs button:not(:first-child),' +
    '#font-select option,#toolbar-font-select option,#font-fill-source option,' +
    '#missing-glyph-select option,#work-template-select option,#prepared-job-select option,' +
    '#paper-profile-select optgroup[data-custom] option,#updates-notes';
  const attrs = ['title', 'aria-label', 'aria-description', 'aria-valuetext', 'alt', 'placeholder', 'data-tooltip', 'label'];
  const original = new WeakMap();
  function localize(node, attr) {
    const owner = attr ? node : node.parentElement;
    if (!owner || !attr && /^(SCRIPT|STYLE|TEXTAREA|CODE|PRE)$/.test(owner.tagName)) return;
    const current = attr ? node.getAttribute(attr) : node.data;
    const saved = original.get(node);
    const old = saved?.get(attr);
    if (old && current !== old.translated) saved.delete(attr);
    if (!current || !old && (code === 'ru' || !russian.test(current))) return;
    if (owner.closest(excluded)) return;
    const source = current === old?.translated ? old.source : current;
    const body = source.trim();
    let text = t(body);
    if (code === 'en') {
      if (body === 'Перо' && !owner.closest('.logo-title, #specimen-author')) text = 'Pen';
      if (owner.matches('#btn-glyph-undo') && body.includes('Назад')) text = 'Undo';
      if (owner.matches('#font-manager-mobile-select option,#builder-base-font-select option') && owner.value !== 'empty') {
        text = body.replace(/\((\d+) (?:симв\.|знаков)\)$/, '($1 characters)');
      }
    }
    const next = text === body ? source : source.replace(body, () => text);
    if (current === next) return;
    if (next !== source) {
      if (!saved) original.set(node, new Map());
      original.get(node).set(attr, {source, translated:next});
    } else saved?.delete(attr);
    if (attr) node.setAttribute(attr, next);
    else {
      // Changing an option's text would otherwise also change the submitted value.
      if (owner.tagName === 'OPTION' && !owner.hasAttribute('value')) owner.value = owner.value;
      node.data = next;
    }
  }
  function scan(root) {
    if (!root?.isConnected) return;
    if (root.nodeType === Node.TEXT_NODE) return localize(root);
    if (root.nodeType !== Node.ELEMENT_NODE) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
      acceptNode: node => node.nodeType === Node.ELEMENT_NODE && /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE)$/.test(node.tagName)
        ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT
    });
    let node = root;
    do {
      if (node.nodeType === Node.TEXT_NODE) localize(node);
      else for (const key of attrs) if (node.hasAttribute(key)) localize(node, key);
    } while ((node = walker.nextNode()));
  }
  const observer = new MutationObserver(records => {
    for (const rec of records) {
      if (rec.type === 'attributes') localize(rec.target, rec.attributeName);
      else if (rec.type === 'characterData') localize(rec.target);
      else rec.addedNodes.forEach(scan);
    }
  });

  let picker, initialized = false, bridge, touched = false, serial = Promise.resolve();
  function apply(value, force = false) {
    if (!valid(value) || !force && value === code) return;
    code = value;
    document.documentElement.lang = value;
    if (picker) picker.value = value;
    if (!initialized) return;
    observer.disconnect();
    scan(document.body);
    scan(document.querySelector('title'));
    if (code === 'en') {
      observer.observe(document.body, {subtree:true, childList:true, characterData:true, attributes:true, attributeFilter:attrs});
      observer.observe(document.querySelector('title'), {subtree:true, childList:true, characterData:true});
    }
    window.dispatchEvent(new CustomEvent('pero-language-change', {detail:value}));
    if (!force) {
      window.editor?.render?.();
      window.visualizer?.render?.();
    }
  }
  function persist(value) {
    try { localStorage.setItem(preference, value); } catch (_) {}
    if (!bridge) return;
    serial = serial.then(() => bridge(value)).catch(() => null).then(result => {
      if (result !== value && code === value) window.alert('Не удалось сохранить выбор языка.');
    });
  }
  function select(value) {
    if (!valid(value)) return;
    touched = true;
    apply(value);
    persist(value);
  }
  async function connect() {
    if (bridge || window.PERO_TEXT_DRAFT || window.top !== window || !window.pywebview?.api?.interface_language) return;
    bridge = window.pywebview.api.interface_language;
    if (touched) { persist(code); return; }
    try {
      const native = await bridge();
      if (!touched && valid(native)) {
        apply(native);
        try { localStorage.setItem(preference, native); } catch (_) {}
      }
    } catch (_) { /* Browser storage is still available. */ }
  }
  function init() {
    if (initialized) return;
    const host = document.querySelector('#top-bar .logo-group');
    if (host && !window.PERO_EMBEDDED_WRITER) {
      const label = document.createElement('label');
      label.className = 'interface-picker';
      label.title = 'Язык интерфейса';
      label.innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">' +
        '<circle cx="12" cy="12" r="9.5"/><ellipse cx="12" cy="12" rx="4" ry="9.5"/><path d="M3 9h18M3 15h18"/></svg>' +
        '<select id="interface-language" aria-label="Язык интерфейса">' +
        '<option value="ru" lang="ru">Русский</option><option value="en" lang="en">English</option></select>';
      picker = label.querySelector('select');
      picker.addEventListener('change', () => select(picker.value));
      host.append(label);
    }
    if (window.PERO_EMBEDDED_WRITER) {
      try {
        code = window.parent.PeroI18n?.code || code;
        const listener = e => apply(e.detail);
        window.parent.addEventListener('pero-language-change', listener);
        window.addEventListener('pagehide', () => window.parent.removeEventListener('pero-language-change', listener), {once:true});
      } catch (_) { /* Standalone editor. */ }
    }
    initialized = true;
    apply(code, true);
    connect();
  }
  window.PeroI18n = Object.freeze({t, select, get code(){return code;}, get locale(){return code === 'ru' ? 'ru-RU' : 'en-US';}});
  for (const name of ['alert','confirm','prompt']) {
    const show = window[name].bind(window);
    window[name] = (message, ...args) => show(t(message), ...args);
  }
  window.addEventListener('storage', e => {
    if (e.key === preference && valid(e.newValue)) apply(e.newValue);
  });
  window.addEventListener('pywebviewready', connect);
  document.addEventListener('DOMContentLoaded', () => setTimeout(init, 0), {once:true});
})();
