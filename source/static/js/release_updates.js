/* Only the main, native editor checks for releases. No iframe or HTML workshop traffic. */
(() => {
  'use strict';
  if (window.self !== window.top || window.PERO_TEXT_DRAFT) return;
  let initialized = false;
  const $ = id => document.getElementById(id);
  const printing = () => {
    const v = window.visualizer;
    return !!(v?.printRangeLocked || v?.isPaused || v?.isStreaming || v?._alignmentActive);
  };
  const working = () => document.hidden || printing() ||
    document.querySelector('dialog[open], #font-manager-modal.active, #main-nav .active[data-tab="visualizer"]');

  async function init() {
    const api = window.pywebview?.api;
    if (initialized || !api?.app_updates || document.readyState === 'loading') return;
    initialized = true;
    await window.app?.sessionReady;
    const logo = document.querySelector('#top-bar .logo-group');
    if (!logo) return;
    const icon = '<svg width="18" height="18" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 0 0-14-4L4 9m0-5v5h5m-5 4a8 8 0 0 0 14 4l2-2m0 5v-5h-5"/></svg>';
    const button = document.createElement('button');
    button.type = 'button';
    button.id = 'updates-open';
    button.setAttribute('aria-haspopup','dialog');
    button.setAttribute('aria-controls','updates-dialog');
    button.title = 'Обновления';
    button.innerHTML = icon + '<span>Обновления</span>';
    logo.append(button);

    const toast = document.createElement('aside');
    toast.id = 'updates-notice';
    toast.setAttribute('aria-label','Предложение обновить программу');
    toast.hidden = true;
    toast.innerHTML = '<button type="button" id="updates-dismiss" aria-label="Скрыть уведомление">×</button>' +
      '<div class="update-message"><strong id="updates-headline" role="status"></strong>' +
      '<span>Готов новый установщик для Windows.</span></div>' +
      '<div class="updates-actions"><button type="button" class="updates-primary" id="updates-review">Что нового и загрузка</button>' +
      '<button type="button" id="updates-snooze">Напомнить завтра</button></div>';
    const dialog = document.createElement('dialog');
    dialog.id = 'updates-dialog';
    dialog.setAttribute('aria-labelledby','updates-title');
    dialog.innerHTML =
      '<header><div class="updates-logo">' + icon + '</div><div><h2 id="updates-title">Обновления</h2>' +
      '<p id="updates-current"></p></div><button id="updates-close" type="button" aria-label="Закрыть обновления">×</button></header>' +
      '<div class="updates-scroll"><div class="updates-state"><h3 id="updates-summary"></h3>' +
      '<p id="updates-status" role="status" aria-live="polite"></p></div>' +
      '<div id="updates-release" hidden><ul id="updates-notes"></ul>' +
      '<p id="updates-edition" hidden>Публичная сборка установится отдельно. У неё свой профиль и ярлык.</p>' +
      '<div class="updates-actions"><button type="button" class="updates-primary" id="updates-download"></button>' +
      '<button type="button" id="updates-details">Выпуск на GitHub ↗</button></div>' +
      '<p class="updates-hint" id="updates-size"></p>' +
      '<div class="updates-actions" id="updates-defer"><button type="button" id="updates-later">Напомнить завтра</button>' +
      '<button type="button" id="updates-skip">Пропустить эту версию</button></div></div>' +
      '<footer><label><input id="updates-enabled" type="checkbox" aria-describedby="updates-info">Проверять автоматически</label>' +
      '<p class="updates-hint" id="updates-info">«Перо» проверяет выпуски на GitHub при запуске и затем раз в час. Текст, почерки и настройки остаются на компьютере.</p>' +
      '<div class="updates-actions"><button type="button" id="updates-check">Проверить сейчас</button><small id="updates-time"></small></div></footer></div>';
    document.body.append(toast, dialog);

    let state, checking = false, presented = '', nextCheck = 0, visibleUntil = 0;
    const errorText = {
      offline:'Не удалось связаться с GitHub или выпуск ещё не готов. Снова проверить можно позже.',
      limit:'GitHub ограничил число запросов. Повторите проверку через час.',
      storage:'Не удалось сохранить настройку. Проверьте доступ к папке профиля.',
      browser:'Не удалось открыть браузер. Проверьте браузер по умолчанию в Windows.',
      wait:'Подождите несколько секунд перед повторной проверкой.',
      busy:'Дождитесь завершения печати. Проверка не вмешивается в задание.',
      changed:'Список выпусков изменился. Проверьте обновления ещё раз.',
      invalid:'Не удалось получить сведения о версии.'
    };
    const closeToast = () => {toast.hidden = true;};
    window.addEventListener('pero-language-change', () => { if (state) render(); });
    function render() {
      const current = state?.current;
      const latest = state?.latest;
      const busy = checking || state?.checking;
      const problem = state?.error;
      const active = latest && state.notify;
      const label = active ? 'Доступна версия ' + latest.version : 'Обновления';
      button.classList.toggle('has-update', !!active);
      button.title = label;
      button.setAttribute('aria-label', label);
      button.dataset.current = current || '';
      button.querySelector('span').textContent = active ? 'Есть обновление' : 'Обновления';
      $('updates-current').textContent = current ? 'Перо Arctic ' + current : 'Перо Arctic';
      $('updates-enabled').checked = state?.enabled === true;
      $('updates-enabled').disabled = !current;
      $('updates-check').disabled = !!busy || printing();
      $('updates-check').textContent = busy ? 'Проверяем…' : 'Проверить сейчас';
      $('updates-time').textContent = state?.checked ? 'Проверено ' + new Date(state.checked * 1000)
        .toLocaleString(window.PeroI18n?.locale || 'ru-RU', {day:'2-digit', month:'2-digit', hour:'2-digit', minute:'2-digit'}) : '';
      $('updates-summary').textContent = latest ? 'Доступна версия ' + latest.version :
        busy ? 'Проверяем выпуски на GitHub' : problem ? 'Проверка не завершена' :
        state?.checked ? 'Новых версий нет' : 'Проверить новую версию';
      $('updates-status').classList.toggle('update-error', !!problem);
      $('updates-status').textContent = errorText[problem] || (state?.opened ?
        'Открылся браузер. После загрузки сохраните работу, закройте «Перо» и запустите скачанный EXE.' :
        latest ? 'Что нового в этом выпуске' :
        !state?.enabled ? 'Автоматическая проверка выключена. Проверить вручную можно в любое время.' :
        state?.checked ? 'У вас установлена актуальная версия.' : 'Обновления устанавливаются только с вашего согласия.');
      $('updates-release').hidden = !latest;
      if (!latest || !active) closeToast();
      if (!latest) return;
      const list = $('updates-notes');
      list.replaceChildren();
      const notes = window.PeroI18n?.code === 'en' && latest.notes_en?.length ? latest.notes_en : latest.notes;
      for (const note of notes) {
        const li = document.createElement('li');
        li.textContent = note;
        list.append(li);
      }
      list.hidden = !list.childElementCount;
      if (list.hidden && !problem && !state.opened) $('updates-status').textContent = 'Описание доступно на странице выпуска.';
      $('updates-edition').hidden = !state.personal;
      $('updates-download').textContent = 'Скачать EXE · ' + Math.ceil(latest.setup / 1024) + ' КиБ';
      $('updates-download').disabled = $('updates-details').disabled = !!busy || printing();
      $('updates-size').textContent = 'Ссылка откроется в браузере. Установщик загрузит ещё около ' +
        Math.ceil(latest.package / 1048576) + ' МиБ. Перед установкой сохраните проект и закройте «Перо».';
      $('updates-defer').hidden = state.suppressed || !state.enabled;
    }
    function offer() {
      if (!state?.notify || !state.latest || working() || checking || presented === state.latest.version) return;
      presented = state.latest.version;
      $('updates-headline').textContent = 'Доступно обновление ' + presented;
      toast.hidden = false;
      visibleUntil = Date.now() + 25000;
    }
    async function request(action) {
      const check = action === 'manual' || action === 'auto';
      if (check && checking) return;
      if (check) {
        checking = true;
        if (state) {state.error = ''; render();}
      }
      try {
        const result = await api.app_updates(action, state?.latest?.version || null);
        if (!result?.current) throw Error('Version missing');
        state = result;
      } catch (_) {
        state = {...state, error:'invalid', notify:false};
      } finally {
        if (check) checking = false;
      }
      if (check) nextCheck = Date.now() + (state.error === 'busy' ? 10000 : state.error ? 900000 :
        Math.max(60000, Math.min(3600000, state.checked * 1000 + 3600000 - Date.now())));
      if (action === 'enable') {nextCheck = 0; presented = '';}
      if (state?.suppressed) presented = '';
      if (!state?.error && state?.enabled && state?.latest && !state.suppressed && !state.notify) {
        nextCheck = Date.now() + 15000;
      }
      if (action === 'later' || action === 'skip') {
        if (!state.error) {closeToast(); dialog.close();}
      }
      render();
      if (action === 'auto') offer();
    }
    function show() {
      if (printing()) return;
      closeToast();
      if (state?.latest) presented = state.latest.version;
      render();
      dialog.showModal();
      $('updates-close').focus({preventScroll:true});
      dialog.querySelector('.updates-scroll').scrollTop = 0;
    }
    button.onclick = $('updates-review').onclick = show;
    $('updates-dismiss').onclick = () => {closeToast(); button.focus({preventScroll:true});};
    $('updates-close').onclick = () => dialog.close();
    dialog.addEventListener('close', () => button.focus({preventScroll:true}));
    for (const action of ['download','details','skip','later']) {
      $('updates-' + action).onclick = async event => {
        const target = event.currentTarget;
        target.disabled = true;
        await request(action);
        target.disabled = false;
      };
    }
    $('updates-snooze').onclick = () => request('later');
    $('updates-enabled').onchange = async e => {
      e.target.disabled = true;
      await request(e.target.checked ? 'enable' : 'disable');
    };
    $('updates-check').onclick = () => request('manual');
    await request('state');
    window.peroUpdatesReady = true;

    function tick() {
      button.disabled = printing();
      if (printing()) {
        if (!toast.hidden) {presented = ''; closeToast();}
        if (dialog.open) dialog.close();
        return;
      }
      if (working()) {
        if (!toast.hidden) {presented = ''; closeToast();}
        return;
      }
      if (!toast.hidden && Date.now() >= visibleUntil && !toast.matches(':hover,:focus-within')) closeToast();
      if (state?.enabled && !checking && Date.now() >= nextCheck) {
        nextCheck = Date.now() + 60000;
        request('auto');
      } else if (nextCheck) offer();
    }
    // Timers exist only in the open application. No service or background task is installed.
    setTimeout(() => {tick(); setInterval(tick, 1500);}, 3000);
    document.addEventListener('visibilitychange', tick);
    $('main-nav')?.addEventListener('click', () => queueMicrotask(tick));
  }
  window.addEventListener('pywebviewready', init, {once:true});
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, {once:true});
  else init();
})();
