/* ESP3D storage only. The browser never opens a device URL or sends program text. */
(() => {
  'use strict';
  const {T, el, input, modal, register} = window.arcticTools;
  const title = () => T('Карта памяти ESP3D', 'ESP3D SD card');
  const number = n => Number(n).toLocaleString(document.documentElement.lang);
  const uncertain = () => T('Статус записи неизвестен. Проверьте карту перед новой попыткой.',
    'Write status unknown. Check the card before any new attempt.');

  async function api(action, data) {
    let response, result;
    try {
      response = await fetch('/api/esp-storage/' + action, {
        method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data),
        redirect:'error', cache:'no-store'
      });
      result = await response.json();
    } catch {
      throw Error(action === 'upload' ? uncertain() :
        T('Связь с Arctic прервана.', 'Connection to Arctic lost.'));
    }
    if (!response.ok || !result.success) {
      const error = Error(T(result.error, result.error_en) ||
        (action === 'upload' ? uncertain() : T('Операция недоступна.', 'Operation unavailable.')));
      error.code = result.code;
      throw error;
    }
    return result;
  }

  function preview(canvas, strokes, stats) {
    const {print_width: width, print_height: height, print_origin_x: x0 = 0, print_origin_y: y0 = 0} = stats;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    if (!strokes.length) return;
    const k = Math.min((canvas.width - 20) / width, (canvas.height - 20) / height);
    ctx.save();
    ctx.translate((canvas.width - width*k)/2, (canvas.height - height*k)/2);
    ctx.scale(k, k);
    ctx.lineWidth = 1.4/k;
    ctx.strokeStyle = '#bfcdd9';
    ctx.strokeRect(0, 0, width, height);
    ctx.translate(x0, y0);
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.lineWidth = Math.max(1.3/k, .27);
    ctx.strokeStyle = '#204a85';
    ctx.beginPath();
    for (const stroke of strokes) {
      if (!stroke.length) continue;
      ctx.moveTo(stroke[0][0],stroke[0][1]);
      for (const [x,y] of stroke) ctx.lineTo(x,y);
    }
    ctx.stroke();
    ctx.restore();
  }

  function open() {
    const m = modal('esp-storage', title());
    if (!m) return;
    const {d, body, footer, message} = m;
    if(window.app?.isVirtual){
      el(body,'p',T('Отключите симулятор перед работой с настоящей картой ESP3D.','Disconnect the simulator before using an ESP3D card.'));
      return;
    }
    const close = d.querySelector('header button');
    const button = (parent, id, label) => {
      const b = el(parent, 'button', label, 'btn btn-sm btn-tool');
      b.id = id;
      b.type = 'button';
      return b;
    };
    let view = null, proposal = null, busy = false, writing = false, deadline;
    const columns = el(body,'div','','ast-panes');
    const card = el(columns,'section');
    el(card,'h3', T('Устройство и карта','Device and card'));
    const controls = el(card,'div','','esp-inputs');
    const host = input(controls,T('Локальный IPv4','Local IPv4'),'',{
      id:'esp-host',placeholder:'192.168.1.50', inputMode:'decimal', maxLength:15, spellcheck:false,
      required:true, autocomplete:'off', pattern:'[0-9]{1,3}([.][0-9]{1,3}){3}'
    });
    const read = button(controls,'esp-read',T('Прочитать карту','Read card'));
    const idle = input(card,T('Печать остановлена, картой пользуюсь только я.',
      'Printing is idle and I have exclusive access to this card.'),false,{id:'esp-idle',type:'checkbox'});
    const empty = el(card,'p',T('Для прямой или общей карты microSD / TF в ESP3D 3.x. Передача по HTTP без шифрования. Используйте доверенную сеть.',
      'For direct or shared microSD / TF cards on ESP3D 3.x. HTTP is unencrypted. Use a trusted network.'),'esp-empty');
    const listing = el(card,'div','','esp-listing');
    const usage = el(listing,'div','','esp-usage');
    const quota = el(usage,'strong');
    const percent = el(usage,'span');
    const meter = el(listing,'progress');
    meter.max = 100;
    meter.setAttribute('aria-label', T('Занято на карте','Space used'));
    const dir = el(listing,'div','','esp-dir');
    dir.tabIndex = 0;
    dir.setAttribute('role','region');
    dir.setAttribute('aria-label',T('Файлы в корне карты','Card root directory'));

    const panel = el(columns,'section');
    el(panel,'h3',T('Файл текущей страницы','Current page file'));
    const range=input(panel,T('Только выбранные штрихи','Selected strokes only'),!!window.visualizer?.hasRange,{type:'checkbox',id:'esp-selected'});
    range.parentElement.hidden=!window.visualizer?.hasRange;
    const naming = el(panel,'div','','esp-inputs');
    const name = input(naming,T('Имя файла без .NC','File name without .NC'),'',{
      id:'esp-name',placeholder:'PAGE01',spellcheck:false,autocomplete:'off',maxLength:8,
      autoCapitalize:'characters',pattern:'[A-Za-z][A-Za-z0-9]{0,7}',required:true
    });
    const prepare = button(naming,'esp-prepare',T('Подготовить','Prepare page'));
    const nameHint = el(panel,'p',T('От 1 до 8 латинских букв и цифр. Начните с буквы. Файл сохранится в корне карты с расширением .NC.',
      'Use 1 to 8 letters A-Z and digits, starting with a letter. The .NC file goes in the card root.'),'esp-hint');
    nameHint.id = 'esp-name-hint';
    name.setAttribute('aria-describedby', nameHint.id);
    const notice = el(panel,'p',T('На карту уйдут только команды пера для этого листа. Печать не запустится.',
      'Only pen commands for this page go on the card. Printing will not start.'),'ast-note');
    const summary = el(panel,'div','','esp-summary');
    const canvas = el(summary,'canvas');
    canvas.id = 'esp-preview';
    canvas.setAttribute('role','img');
    canvas.width = 380;
    canvas.height = 402;
    const job = el(summary,'div','','esp-job');
    const destination = el(job,'strong');
    const info = el(job,'span');
    const detail = el(job,'span');
    const consent = input(panel,'',false,{id:'esp-confirm',type:'checkbox'});
    const consentText = el(consent.parentElement,'span');
    consent.parentElement.prepend(consentText);
    consent.parentElement.classList.add('esp-confirm-label');
    const send = button(footer, 'esp-upload',T('Записать на карту','Write to card'));
    send.classList.add('ast-primary');
    const help = el(body,'details','','esp-help');
    el(help,'summary',T('Совместимость и ограничения','Compatibility and limitations'));
    el(help,'p',T('Нужен доступ к /sdfiles по HTTP, порт 80. Авторизация и карты, доступные только контроллеру, не поддерживаются. Адрес не сохраняется.',
      'Requires HTTP access to /sdfiles on port 80. Sign-in and controller-only cards are unsupported. The address is not saved.'));
    el(help,'p',T('Arctic проверяет занятые имена перед отправкой. ESP3D не умеет резервировать имя, поэтому не меняйте карту и не записывайте файлы с других устройств. Если ответ потерян, сначала проверьте содержимое карты.',
      'Arctic checks existing names before sending. ESP3D cannot reserve a name. Keep the same card inserted and do not write from other devices. If the response is lost, check the card first.'));

    function resetJob() {
      clearTimeout(deadline);
      proposal = null;
      consent.checked = false;
      destination.textContent = info.textContent = detail.textContent = consentText.textContent = '';
      canvas.getContext('2d').clearRect(0,0,canvas.width,canvas.height);
    }
    function resetView() {
      resetJob();
      view = null;
      dir.replaceChildren();
    }
    function sync() {
      close.disabled = writing;
      host.disabled = idle.disabled = busy;
      read.disabled = busy || !host.value.trim() || !idle.checked;
      name.disabled = busy || !view;
      range.disabled=busy;
      prepare.disabled = busy || !view || !name.value;
      send.disabled = busy || !view || !proposal || !idle.checked || !consent.checked;
      consent.disabled = busy || !proposal;
      empty.hidden = !!view;
      listing.hidden = !view;
      summary.hidden = consent.parentElement.hidden = !proposal;
      nameHint.hidden = notice.hidden = !!proposal;
      read.textContent = view ? T('Обновить','Refresh') : T('Прочитать карту','Read card');
      body.setAttribute('aria-busy',String(busy));
    }
    function showCard(result) {
      const {card} = result;
      const {files} = card;
      view = result.view;
      quota.textContent = card.used + T(' из ',' of ') + card.total;
      percent.textContent = card.occupation + '%';
      meter.value = card.occupation;
      dir.replaceChildren();
      if (!files.length) el(dir,'p',T('Корневой каталог пуст.','Root directory is empty.'));
      else {
        const table = el(dir,'table');
        const head = el(el(table,'thead'),'tr');
        for (const label of [T('Имя','Name')+' ('+number(files.length)+')',T('Размер','Size')]) el(head,'th',label).scope='col';
        const rows = el(table,'tbody');
        for (const item of files) {
          const tr = el(rows,'tr');
          const cell = el(tr,'td',item.name);
          if (item.alias && item.alias.toUpperCase() !== item.name.toUpperCase()) el(cell,'small',item.alias);
          el(tr,'td',item.size === '-1' ? T('Папка','Folder') : item.size);
        }
      }
    }
    async function run(status, task, upload = false) {
      if (busy) return;
      busy = true;
      writing = upload;
      message(status);
      sync();
      try {
        await task();
      } catch (error) {
        if (error.code === 'expired' || upload) resetView();
        if (d.open) message(error.message, true);
      } finally {
        busy = writing = false;
        if (d.open) sync();
      }
    }

    host.oninput = idle.onchange = () => {resetView();message();sync();};
    name.oninput = () => {resetJob();message();sync();};
    range.onchange=name.oninput;
    consent.onchange = sync;
    host.onkeydown = e => {if (e.key === 'Enter' && !read.disabled) {e.preventDefault();read.click();}};
    name.onkeydown = e => {if (e.key === 'Enter' && !prepare.disabled) {e.preventDefault();prepare.click();}};
    d.addEventListener('cancel',e => { if (writing) e.preventDefault(); });
    d.addEventListener('close',resetView,{once:true});
    read.onclick = () => {
      if (!idle.checked || !host.reportValidity()) return;
      resetView();
      run(T('Читаю карту...','Reading card...'),async () => {
        const result = await api('list',{host:host.value,idle:true});
        if (!d.open) return;
        showCard(result);
        message(T('Список обновлён.','Directory refreshed.'));
        requestAnimationFrame(() => name.focus());
      });
    };
    prepare.onclick = () => {
      if (!view || !name.reportValidity()) return;
      resetJob();
      name.value = name.value.toUpperCase();
      run(T('Готовлю текущую страницу...','Preparing the current page...'),async () => {
        const ed = window.editor;
        if (!ed || !ed.buildCompilePayload || window.visualizer?.isStreaming)
          throw Error(T('Откройте лист и дождитесь окончания печати.', 'Open a page and wait for printing to finish.'));
        const payload = ed.buildCompilePayload();
        const part=range.checked?window.visualizer.exportRange(true):null;
        if(part)payload.export_intervals=part.intervals;
        let compiled;
        try {
          compiled = await window.documentTools.api('/api/compile-document',{...payload,view_only:false,editor_response:false});
        } catch (error) {
          throw Error(T(error.message,'Could not prepare the page. Check document settings.'));
        }
        if (!d.open) return;
        if (compiled.stats?.missing_glyphs)
          throw Error(T('Добавьте в почерк недостающие символы.', 'Add missing characters to your handwriting.'));
        if(part&&(!part.valid()||JSON.stringify(part.strokes)!==JSON.stringify(compiled.print_strokes)))
          throw Error(T('Выделение изменилось. Откройте печать и снова выберите штрихи.','The selection changed. Select strokes again in Print.'));
        if (!compiled.prepared_compile_id)
          throw Error(T('Нужен непустой лист до 4 МБ без компенсации перекоса.',
            'Prepare a non-empty page up to 4 MB without skew compensation.'));
        const next = await api('prepare',{host:host.value, view, name:name.value + '.NC', compile_id:compiled.prepared_compile_id});
        if (!d.open) return;
        preview(canvas,compiled.print_strokes,compiled.stats);
        canvas.setAttribute('aria-label',T('Лист ','Page ') + next.page + ', ' + next.name);
        destination.textContent = next.name;
        info.textContent = T('Лист ','Page ') + next.page + ' · ' + number(next.size) + T(' байт',' bytes');
        detail.textContent = T('Штрихов ','Strokes ') + number(next.strokes) + ' · ' + T('Команд ','Commands ') + number(next.lines);
        consentText.textContent = T('Записать ','Write ') + next.name + T(' на карту ',' to ') + next.host +
          T(' без запуска печати.',' without starting a print.');
        proposal = next;
        proposal.range = part;
        deadline = setTimeout(() => {
          if (!writing && proposal === next) {
            resetView();
            message(T('Время подтверждения истекло. Обновите список.', 'Confirmation expired. Refresh the directory.'),true);
            sync();
          }
        },next.expires*1000);
        message(T('Проверьте лист и адрес устройства.', 'Check the page and device address.'));
        requestAnimationFrame(() => consent.focus());
      });
    };
    send.onclick = () => {
      if (!proposal || !consent.checked || !idle.checked || busy) return;
      if(proposal.range&&!proposal.range.valid()){
        resetJob();sync();message(T('Обновите выделение.','Select the strokes again.'),true);return;
      }
      if (proposal.host !== host.value || proposal.name !== name.value + '.NC') {
        resetView(); sync(); return;
      }
      const {token,host:target,name:file} = proposal;
      clearTimeout(deadline);
      run(T('Проверяю имя и записываю файл. Не извлекайте карту.',
        'Checking the file name and writing. Keep the card inserted.'),async () => {
        const done = await api('upload',{token,host:target,name:file,confirmed:true,idle:true});
        resetJob();
        showCard(done);
        name.value = '';
        message(T('В списке карты появился ','Card now lists ') + done.name +
          T('. Печать не запущена.', '. Printing has not started.'));
        requestAnimationFrame(() => read.focus());
      },true);
    };
    sync();
    host.focus();
  }
  window.EspStorage = {open};
  register('esp-storage',3,'Карта памяти ESP3D','ESP3D SD card',
    'Список файлов и запись листа на microSD / TF', 'Browse and save a page to microSD / TF',open);
})();

