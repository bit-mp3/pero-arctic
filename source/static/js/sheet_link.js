/* Sharing is manual. Remember directory handles only in the current window, never on the server. */
(() => {
  'use strict';
  const {T, el, btn, input, select, modal, download, register} = window.arcticTools;
  const maxBytes = 12 * 1024 * 1024;
  const knownFolders = {library:[],receive:[]};
  const mm = n => Number(n.toFixed(3)).toLocaleString(document.documentElement.lang);
  const title = () => 'Arctic-' + crypto.randomUUID().slice(0, 12) + '.paths.json';
  const niceError = e => {
    if (e.name === 'NotAllowedError' || e.name === 'SecurityError') {
      return T('Нет доступа к папке. Выберите отдельный файл.', 'Folder unavailable. Choose a single file.');
    }
    if (e.name === 'NotFoundError') return T('Файл недоступен. Перечитайте папку.', 'File unavailable. Refresh the folder.');
    return e.message || T('Операция не выполнена.', 'Operation failed.');
  };

  async function local(endpoint, source) {
    const url = '/api/sheet-link/' + endpoint + '?lang=' + T('ru','en');
    const page = endpoint === 'export';
    const response = await fetch(url, {
      method:'POST', headers:{'Content-Type':page ? 'application/json' : 'application/octet-stream'},
      body: page ? JSON.stringify(source) : source, cache:'no-store'
    });
    if (!response.ok) {
      const problem = await response.json().catch(() => ({}));
      throw new Error(problem.error || T('Проверьте размер и формат листа.', 'Check the page size and format.'));
    }
    const blob = await response.blob();
    const data = JSON.parse(await blob.text());
    if (data.format !== 'arctic.paths.v1' || !Array.isArray(data.strokes) || !data.strokes.length) {
      throw new Error(T('Нет траекторий для обмена.', 'No paths to share.'));
    }
    return {blob, data};
  }

  function bounds(job) {
    let right = 0, bottom = 0, left = job.width_mm, top = job.height_mm, points = 0;
    for (const stroke of job.strokes) {
      points += stroke.length;
      for (const [x, y] of stroke) {
        left = Math.min(left,x); top = Math.min(top,y);
        right = Math.max(right,x); bottom = Math.max(bottom,y);
      }
    }
    return {left, top, right, bottom, points};
  }

  function placement(ed, job, fit) {
    if (!fit) return {x:0, y:0, scale:1, valid:job.width_mm <= ed.pageWidth && job.height_mm <= ed.pageHeight};
    const left = Math.max(0, ed.marginLeft), top = Math.max(0, ed.marginTop);
    const w = ed.pageWidth - left - Math.max(0, ed.marginRight);
    const h = ed.pageHeight - top - Math.max(0, ed.marginBottom);
    const scale = Math.min(w / job.width_mm, h / job.height_mm);
    return {x:left+(w-job.width_mm*scale)/2, y:top+(h-job.height_mm*scale)/2,
      scale, valid:Number.isFinite(scale) && scale > 0};
  }

  function draw(canvas, job, w, h, place) {
    const k = 1280 / Math.max(w, h);
    canvas.width = Math.max(2, Math.ceil(w * k));
    canvas.height = Math.max(2, Math.ceil(h * k));
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.scale(k, k);
    ctx.translate(place.x, place.y);
    ctx.scale(place.scale, place.scale);
    ctx.strokeStyle = '#17437c';
    ctx.lineWidth = Math.max(1 / k, .34) / place.scale;
    ctx.lineJoin = ctx.lineCap = 'round';
    let count = 0;
    ctx.beginPath();
    for (const line of job.strokes) {
      ctx.moveTo(...line[0]);
      for (let i=1;i<line.length;i++) ctx.lineTo(...line[i]);
      count += line.length;
      if (count > 16000) { ctx.stroke(); ctx.beginPath(); count = 0; }
    }
    ctx.stroke();
  }

  async function saveToDirectory(directory, blob) {
    if (!directory) throw Error(T('Выберите папку для записи.', 'Choose an output folder.'));
    if (directory.requestPermission && await directory.requestPermission({mode:'readwrite'}) !== 'granted') {
      throw Error(T('Запись запрещена. Скачайте лист как файл.', 'Write access denied. Download the file instead.'));
    }
    // A random, generated file name never incorporates paths or names supplied by a document.
    const name = title();
    try {
      await directory.getFileHandle(name);
      throw Error(T('Имя уже занято. Повторите запись.', 'Name already in use. Try again.'));
    } catch (e) {
      if (e.name !== 'NotFoundError') throw e;
    }
    const handle = await directory.getFileHandle(name, {create:true});
    const sink = await handle.createWritable();
    try {
      await sink.write(blob);
      await sink.close();
    } catch (e) {
      await sink.abort().catch(() => {});
      throw e;
    }
    const file = await handle.getFile();
    if (file.size !== blob.size || await file.text() !== await blob.text()) {
      throw Error(T('Файл не прошёл контрольное чтение.', 'Could not verify the saved file.'));
    }
    return name;
  }

  function open(start = 'export') {
    const ed = window.app?.editor;
    if (!ed || !window.documentTools) return;
    const m = modal('sheet-link', T('Обмен листами', 'Share pages'));
    if (!m) return;
    const {d, body, footer, message} = m;
    const keys = ['export','import','library'];
    let mode = keys.includes(start) ? start : 'export';
    const [send, receive, gallery] = m.tabs(
      [T('Передать', 'Send'), T('Получить', 'Receive'), T('Шаблоны SVG', 'SVG templates')], keys.indexOf(mode));
    const link = {handle:null, entries:[], scan:0}, library = {handle:null, entries:[], scan:0};
    let outgoing = null, incoming = null, exportToken = 0, importToken = 0;

    function panel(section, alt) {
      const panes = el(section, 'div', '', 'sl-panes');
      const info = el(panes, 'div', '', 'sl-info');
      const stage = el(panes, 'div', '', 'sl-stage');
      const empty = el(stage, 'span', alt, 'ast-note');
      const canvas = el(stage, 'canvas');
      canvas.setAttribute('role','img');
      canvas.setAttribute('aria-label', T('Траектории на листе', 'Page paths'));
      canvas.hidden = true;
      const summary = el(info, 'output', '', 'ast-summary');
      summary.setAttribute('aria-live', 'polite');
      return {info, stage, empty, canvas, summary};
    }
    function clear(view) {
      view.empty.hidden = false;
      view.canvas.hidden = true;
      view.summary.textContent = '';
    }
    function describe(view, obj, extra = '') {
      const {data, blob} = obj;
      view.summary.textContent = mm(data.width_mm) + ' × ' + mm(data.height_mm) + T(' мм', ' mm') +
        ' · ' + mm(data.strokes.length) + T(' штрихов', ' paths') +
        ' · ' + mm(Math.ceil(blob.size/1024)) + T(' КБ', ' KB') + extra;
      view.canvas.hidden = false;
      view.empty.hidden = true;
    }
    const from = panel(send, T('Здесь появится текущий лист.', 'Your current page will appear here.'));
    const heading = el(from.info, 'h3', T('Лист ', 'Page ') + (ed.activePageIdx + 1));
    from.info.prepend(heading);
    el(from.info, 'p', T('Файл содержит размеры бумаги и линии. Надписи можно прочесть по штрихам. Проверьте содержимое на просмотре.',
                       'The file contains paper dimensions and paths. Writing remains readable from its shape. Check the preview before sharing.'));
    el(from.info, 'p', T('Без команд плоттера, текста документа, шрифтов, исходных изображений, ключей и параметров устройства.',
                       'Excludes machine commands, editable text, fonts, source pictures, keys and device settings.'), 'ast-note');
    const output = el(from.info, 'div', '', 'ast-row');
    const save = btn(output, T('Скачать лист', 'Download page'), () => {
      if (outgoing) download(outgoing.blob, title());
    }, 'sl-download');
    save.classList.add('ast-primary');
    const refresh = btn(output, T('Обновить', 'Refresh'), build, 'sl-refresh');
    const pickerSupported = typeof window.showDirectoryPicker === 'function';
    const folderSave = btn(from.info, T('Записать в папку', 'Save to folder'), async () => {
      if (!outgoing) return;
      try {
        const handle = await window.showDirectoryPicker({id:'arctic-share', mode:'readwrite'});
        const filename = await saveToDirectory(handle, outgoing.blob);
        link.handle = handle;
        message(T('Сохранено и проверено: ', 'Saved and verified: ') + filename);
      } catch (e) {
        if (e.name !== 'AbortError') message(niceError(e),true);
      }
    }, 'sl-save-folder');
    folderSave.hidden = !pickerSupported;
    save.disabled = folderSave.disabled = true;
    el(from.info,'p',T('Для обмена между компьютерами можно вручную выбрать общую папку. Автоматической отправки нет.',
                       'For another computer, manually select a shared folder. Nothing is sent automatically.'),'ast-note');

    async function build() {
      const token = ++exportToken;
      outgoing = null;
      clear(from);
      save.disabled = folderSave.disabled = true;
      refresh.disabled = true;
      heading.textContent = T('Лист ', 'Page ') + (ed.activePageIdx + 1);
      message(T('Собираю траектории…', 'Preparing paths…'));
      try {
        const data = await local('export', ed.buildCompilePayload());
        if (!d.open || token !== exportToken) return;
        outgoing = data;
        describe(from, outgoing);
        const job = data.data;
        draw(from.canvas, job, job.width_mm, job.height_mm, {x:0,y:0,scale:1});
        save.disabled = folderSave.disabled = false;
        if (mode === 'export') message(T('Проверьте лист перед сохранением.', 'Review the page before saving.'));
      } catch (reason) {
        if (d.open && token === exportToken && mode === 'export') message(niceError(reason), true);
      } finally { refresh.disabled = false; }
    }

    const dest = panel(receive, T('Выберите файл .paths.json', 'Choose a .paths.json file'));
    el(dest.info, 'p', T('Проверьте масштаб и края. Из файла добавляется рисунок на отдельный лист. Текущий документ и его текст сохраняются.',
                         'Check size and edges. The file becomes a drawing on a separate page in this document.'));
    const openFile = el(dest.info, 'input');
    openFile.type = 'file';
    openFile.hidden = true;
    openFile.accept = '.json,.arctic';
    openFile.id = 'sl-file';
    openFile.setAttribute('aria-label', T('Лист Arctic', 'Arctic page'));
    const direct = el(dest.info,'div','','ast-row');
    btn(direct, T('Открыть файл', 'Open file'), () => {openFile.value='';openFile.click();}, 'sl-import-file');
    openFile.onchange = () => { if (openFile.files[0]) inspect(openFile.files[0]); };
    const dimensions = select(dest.info, T('Масштаб', 'Scale'), [
      ['exact', T('1:1, от верхнего левого угла', '1:1 from top left')],
      ['fit', T('Вписать между полями', 'Fit to margins')]
    ], 'exact');
    dimensions.disabled = true;
    const accept = btn(dest.info, T('Добавить на новый лист', 'Add to new page'), addPage, 'sl-add');
    accept.classList.add('ast-primary');
    accept.disabled = true;
    dimensions.onchange = redraw;
    el(dest.info,'p', T('Печать запускается отдельно. Размер до 12 МБ, не более 300 000 точек.',
                       'Printing is a separate step. Maximum file size 12 MB and 300,000 points.'),'ast-note');

    async function inspect(file) {
      const token = ++importToken;
      clear(dest);
      incoming = null;
      accept.disabled = dimensions.disabled = true;
      message(T('Проверяю файл…', 'Validating file…'));
      try {
        if (!file || file.size > maxBytes || !file.size) throw Error(T('Выберите файл до 12 МБ.', 'Choose a file up to 12 MB.'));
        const job = await local('validate', file);
        if (!d.open || token !== importToken) return;
        incoming = job;
        dimensions.value = 'exact';
        dimensions.disabled = false;
        redraw();
      } catch (e) {
        if (d.open && token === importToken) message(niceError(e), true);
      }
    }

    function redraw() {
      if (!incoming) return;
      const job = incoming.data;
      const pos = placement(ed, job, dimensions.value === 'fit');
      describe(dest, incoming, ' · ' + mm(pos.scale * 100) + '%');
      if (pos.valid) draw(dest.canvas, job, ed.pageWidth, ed.pageHeight, pos);
      else draw(dest.canvas, job, job.width_mm, job.height_mm, {x:0,y:0,scale:1});
      accept.disabled = !pos.valid;
      if (mode !== 'import') return;
      if (!pos.valid) message(T('Исходный лист больше бумаги. Впишите его между полями или выберите бумагу нужного размера.',
                                'The source exceeds your paper. Fit it to margins or select a larger page.'), true);
      else message(T('На бумаге ', 'On paper ') + mm(job.width_mm * pos.scale) + ' × ' + mm(job.height_mm * pos.scale) + T(' мм.', ' mm.'));
    }

    async function addPage() {
      if (!incoming) return;
      const selected = incoming;
      const ready = await ed.flushCompilation();
      if (!d.open || selected !== incoming || mode !== 'import') return;
      if (!ready) throw Error(T('Сначала исправьте ошибки документа.', 'Resolve the current document errors first.'));
      const job = selected.data, pos = placement(ed, job, dimensions.value === 'fit');
      if (!pos.valid || ed.totalPages >= 10000) throw Error(T('Проверьте размер или число страниц.', 'Check paper size or page count.'));
      const b = bounds(job);
      const left = Math.min(b.left, job.width_mm - .001), top = Math.min(b.top, job.height_mm - .001);
      const w = Math.max(.001, b.right - left), h = Math.max(.001, b.bottom - top);
      const page = ed.totalPages;
      const item = ed.addSketch(job.strokes, w*pos.scale, h*pos.scale, pos.x + left*pos.scale, pos.y + top*pos.scale,
                                w, h, left, top, '#16417b', 1.25, false);
      item.page = page;
      item.vector = {type:'sheet-link', guide:false};
      ed.selectedTableId = ed.selectedCodeBlockId = null;
      ed.activePageIdx = page;
      ed.hideCaret?.();
      ed.triggerRecompile();
      ed.render();
      d.close();
      window.app.flushAutosave?.();
    }


    function folder(section, state, svg) {
      const recent = svg ? knownFolders.library : knownFolders.receive;
      let watchId=0, scanning=false, pendingZip=null;
      const area = el(section, 'section', '', 'sl-folder');
      el(area, 'h3', svg ? T('Библиотека SVG', 'SVG library') : T('Папка обмена', 'Shared folder'));
      el(area, 'p', svg ?
        T('Выберите папку с рисунками. После выбора шаблона откроется редактор масштаба. В документ попадут только линии.',
          'Select a drawing folder. Choose a template to open scale settings. Only paths are added to the document.') :
        T('Здесь видны только файлы .paths.json. Перечитывайте папку вручную.',
          'Only .paths.json files are listed. Refresh the folder manually.'), 'ast-note');
      const controls = el(area,'div','','ast-row');
      const pick = el(area,'input');
      pick.type = 'file';
      pick.hidden = true;
      pick.multiple = true;
      pick.webkitdirectory = true;
      pick.setAttribute('aria-label', svg ? T('Папка шаблонов', 'Template folder') : T('Папка листов', 'Page folder'));
      const upload = el(area,'input');
      upload.type = 'file';
      upload.hidden = true;
      upload.accept = '.svg,image/svg+xml';
      upload.setAttribute('aria-label', T('Файл SVG', 'SVG file'));
      upload.onchange = () => { if (upload.files[0]) openTemplate(upload.files[0]); };
      if (svg) btn(controls, T('Открыть SVG', 'Open SVG'), () => { upload.value=''; upload.click(); }, 'sl-open-svg');
      const pickButton = btn(controls, T('Выбрать папку', 'Choose folder'), choose, svg ? 'sl-svg-folder' : 'sl-open-folder');
      const refreshButton = btn(controls,T('Перечитать', 'Refresh'),()=>refreshFolder());
      const forget = btn(controls,T('Забыть папку','Forget folder'),() => {
        stopWatching();
        if (state.handle && recent.includes(state.handle)) recent.splice(recent.indexOf(state.handle),1);
        state.handle = null;
        state.archive = false;
        state.entries = [];
        state.scan++;
        pick.value = '';
        location.textContent = '';
        search.value = '';
        renderList();
        message();
      });
      const shortcuts=el(area,'div','','sl-shortcuts');
      const folders=select(shortcuts,T('Выбранные папки в этом окне','Folders in this window'),[],'');
      folders.id=svg?'sl-svg-recent':'sl-recent';
      folders.addEventListener('change',async()=>{
        const handle=recent[Number(folders.value)];
        if(!handle||folders.value==='')return;
        try {
          if (handle.queryPermission && await handle.queryPermission({mode:'read'})!=='granted' &&
              await handle.requestPermission({mode:'read'})!=='granted') throw new DOMException('Denied','NotAllowedError');
          await useDirectory(handle);
        } catch(e) {message(niceError(e),true);renderList();}
      });
      const watch = svg ? input(shortcuts,T('Обновлять список, пока библиотека открыта','Refresh while the library is open'),
                                false,{type:'checkbox',id:'sl-auto'}) : null;
      if (watch) watch.onchange=()=>{
        if (watch.checked && state.handle && d.open && mode==='library') {
          clearInterval(watchId);
          watchId=setInterval(()=>refreshFolder(true),3000);
          message(T('Список обновляется раз в 3 секунды. Файлы открываются только по нажатию.',
                    'Names refresh every 3 seconds. Files open only when selected.'));
        } else stopWatching();
      };
      function stopWatching() {
        clearInterval(watchId);
        watchId=0;
        if (watch) watch.checked=false;
      }
      function visible() {
        return d.open && !document.hidden && !section.hidden && (!svg || mode==='library');
      }
      async function useDirectory(handle) {
        if(!d.open)return;
        stopWatching();
        let idx=recent.indexOf(handle);
        if (idx<0 && handle.isSameEntry) {
          for(let i=0;i<recent.length;i++) {
            try {if(await handle.isSameEntry(recent[i])){idx=i;break;}}catch{}
          }
        }
        if(!d.open)return;
        if(idx<0) {
          if(recent.length>=12)recent.shift();
          recent.push(handle);
        } else recent[idx]=handle;
        state.handle=handle;
        state.archive=false;
        state.entries=[];
        search.value='';
        pick.value='';
        await refreshFolder();
      }
      let readZip,sendZip;
      if(svg) {
        const zip=el(controls,'input');
        Object.assign(zip,{type:'file',accept:'.zip,application/zip',hidden:true,id:'sl-zip-file'});
        zip.setAttribute('aria-label',T('Архив шаблонов','Template archive'));
        readZip=btn(controls,T('Открыть ZIP','Open ZIP'),()=>{zip.value='';zip.click();},'sl-open-zip');
        sendZip=btn(controls,T('Скачать ZIP','Download ZIP'),()=>archiveRequest(),'sl-save-zip');
        zip.onchange=()=>{if(zip.files[0])archiveRequest(zip.files[0]);};
      }
      const location = el(area, 'p', '', 'sl-path');
      const search = input(area,T('Фильтр по имени', 'Filter by name'),'',{type:'search',autocomplete:'off'});
      const list = el(area, 'div', '', 'sl-list');
      const zipHelp=svg?el(area,'p',T('В ZIP войдут имена и контуры из списка после фильтра. Без цвета и подписей. До 80 SVG по 2 МБ, всего до 12 МБ.',
        'ZIP contains names and paths from the filtered list. No colours or text labels. Up to 80 SVGs, 2 MB each and 12 MB total.'),'ast-note'):null;
      const matches = name => svg ? /\.svg$/i.test(name) : /\.paths\.json$/i.test(name);
      const max = svg ? 8 * 1024 * 1024 : maxBytes;
      function filtered() {
        const query=search.value.toLocaleLowerCase().trim();
        return state.entries.filter(item=>item.name.toLocaleLowerCase().includes(query));
      }
      async function archiveRequest(file=null) {
        if (pendingZip)return;
        stopWatching();
        const task=pendingZip=new AbortController();
        const ticket=++state.scan;
        readZip.disabled=sendZip.disabled=true;
        try {
          message(file?T('Проверяю архив…','Checking archive…'):T('Проверяю шаблоны…','Checking templates…'));
          let body=file;
          if(file) {
            if(!/\.zip$/i.test(file.name)||!file.size||file.size>maxBytes)
              throw Error(T('Выберите ZIP до 12 МБ.', 'Choose a ZIP up to 12 MB.'));
          } else {
            const items=filtered();
            if(!items.length||items.length>80)throw Error(T('Оставьте от 1 до 80 SVG с помощью фильтра.','Filter to 1 to 80 SVG files.'));
            body=new FormData();
            let bytes=0;
            for(const item of items) {
              const child=item.getFile?await item.getFile():item;
              if (!d.open||ticket!==state.scan) return;
              bytes+=child.size;
              if(!child.size||child.size>2*1024*1024||bytes>maxBytes)
                throw Error(T('Нужны непустые SVG до 2 МБ, всего до 12 МБ.','Choose nonempty SVGs up to 2 MB each, 12 MB total.'));
              body.append('file',child,child.name);
            }
          }
          const res=await fetch('/api/sheet-link/templates/'+(file?'open':'pack')+'?lang='+T('ru','en'),
                                {method:'POST',body,signal:task.signal,cache:'no-store'});
          if(!res.ok){
            const err=await res.json().catch(()=>({}));
            throw Error(err.error||T('Проверьте набор SVG.','Check this SVG collection.'));
          }
          if (file) {
            const data=await res.json();
            if(!d.open||ticket!==state.scan)return;
            const files=data.entries.map(item=>new File([item.svg],item.name,{type:'image/svg+xml'}));
            state.handle=null;
            state.archive=true;
            pick.value='';
            search.value='';
            setList(files,file.name,false);
            message(T('Шаблоны открыты для просмотра. Исходная папка не изменена.',
                      'Templates are open for review. The original directory is unchanged.'));
          } else {
            const blob=await res.blob();
            if(!d.open||ticket!==state.scan)return;
            download(blob,'Arctic-SVG-'+crypto.randomUUID().slice(0,8)+'.zip');
            message(T('Архив SVG подготовлен.','SVG archive ready.'));
          }
        } catch(e) {
          if (d.open&&ticket===state.scan&&e.name!=='AbortError')message(niceError(e),true);
        } finally {
          if(pendingZip===task) {
            pendingZip=null;
            readZip.disabled=false;
            sendZip.disabled=!filtered().length;
          }
        }
      }
      function openTemplate(file) {
        if (!matches(file.name) || !file.size || file.size > max) {
          message(T('Выберите SVG до 8 МБ.', 'Choose an SVG up to 8 MB.'), true);
          return;
        }
        // Never attach SVG markup as HTML, a URL, an image or an embedded document.
        if (!window.sheetStudio?.vectors) {
          message(T('Редактор чертежей недоступен.', 'Scale drawing tool unavailable.'),true);
          return;
        }
        d.close();
        window.requestAnimationFrame(() => window.sheetStudio.vectors(false,file));
      }
      function renderList() {
        list.replaceChildren();
        const active = !!state.handle || !!pick.files.length || !!state.archive;
        const recentIndex=recent.indexOf(state.handle);
        folders.parentElement.hidden=!recent.length || (recent.length===1 && recentIndex===0);
        folders.replaceChildren(new Option(T('Выберите папку','Choose folder'),''),
            ...recent.map((h,i)=>new Option((i+1)+' · '+h.name,String(i))));
        folders.value=recentIndex>=0?String(recentIndex):'';
        if (watch) watch.parentElement.hidden=!state.handle;
        search.parentElement.hidden = !active;
        refreshButton.hidden = !active || !!state.archive;
        forget.hidden = list.hidden = !active;
        forget.textContent = state.archive ? T('Закрыть ZIP','Close ZIP') : T('Забыть папку','Forget folder');
        const matches = filtered();
        if(svg) {
          sendZip.hidden = !active;
          sendZip.disabled = !!pendingZip || !matches.length;
          sendZip.textContent = T('Скачать ZIP','Download ZIP')+' ('+matches.length+')';
          zipHelp.hidden = !active;
        }
        if (active && !matches.length) el(list, 'span', T('Подходящих файлов нет.', 'No matching files.'), 'ast-note');
        for (const item of matches) {
          const b = el(list,'button',item.name,'sl-item');
          b.type = 'button';
          b.onclick = async () => {
            const ticket = state.scan;
            b.disabled = true;
            try {
              const file = item.getFile ? await item.getFile() : item;
              if (!d.open || ticket !== state.scan) return;
              if (svg) openTemplate(file);
              else await inspect(file);
            } catch (e) { message(niceError(e),true); }
            finally { b.disabled=false; }
          };
        }
      }
      async function choose() {
        try {
          if (pickerSupported) {
            const handle = await window.showDirectoryPicker({id:svg?'arctic-templates':'arctic-share',mode:'read'});
            if (!d.open) return;
            await useDirectory(handle);
          } else {
            pick.value='';
            pick.click();
          }
        } catch (e) {
          if (e.name !== 'AbortError') message(niceError(e),true);
        }
      }
      async function refreshFolder(auto=false) {
        if(auto && (!visible()||!watch?.checked||!state.handle||scanning||pendingZip))return;
        if (!state.handle) {
          pick.value='';
          pick.click();
          return;
        }
        const ticket = auto ? state.scan : ++state.scan, handle = state.handle;
        scanning=true;
        try {
          const entries = [];
          let seen = 0;
          for await (const item of handle.values()) {
            if (!d.open || ticket !== state.scan || auto && (!visible()||!watch.checked)) return;
            if (item.kind === 'file' && matches(item.name)) entries.push(item);
            if (++seen >= 5000 || entries.length >= 500) break;
          }
          if (!d.open || ticket !== state.scan || auto && (!visible()||!watch.checked)) return;
          setList(entries, handle.name, seen >= 5000 || entries.length >= 500,auto);
        } catch (e) {
          if (ticket === state.scan) { stopWatching();state.entries=[]; renderList(); message(niceError(e),true); }
        } finally {scanning=false;}
      }
      function setList(entries, name, truncated, auto=false) {
        entries.sort((a,b) => a.name.localeCompare(b.name,undefined,{numeric:true}));
        const changed=entries.length!==state.entries.length||entries.some((f,i)=>f.name!==state.entries[i].name);
        if(auto&&!changed)return;
        const focused=list.contains(document.activeElement)?document.activeElement.textContent:null;
        const scroll=list.scrollTop;
        state.entries = entries;
        location.textContent = name + ' · ' + entries.length + (truncated ? T(' · показана часть', ' · partial list') : '');
        renderList();
        if(auto) {
          list.scrollTop=scroll;
          if(focused) ([...list.children].find(el=>el.textContent===focused)||search).focus({preventScroll:true});
          message(T('Список обновлён.','List updated.'));
        } else message();
      }
      pick.onchange = () => {
        stopWatching();
        state.handle=null;
        state.archive=false;
        search.value='';
        state.scan++;
        const files = Array.from(pick.files).slice(0,5000);
        const entries = files.filter(f => matches(f.name) && (f.webkitRelativePath || '').split('/').length <= 2 && f.size && f.size <= max);
        setList(entries.slice(0,500), files[0]?.webkitRelativePath?.split('/')[0] || T('Папка','Folder'),
                pick.files.length>5000 || entries.length>500);
      };
      search.oninput=renderList;
      renderList();
      d.addEventListener('close',()=>{stopWatching();pendingZip?.abort();},{once:true});
      return {refreshFolder, renderList,stopWatching};
    }
    const incomingFolder = folder(receive, link, false);
    const svgLibrary=folder(gallery, library, true);
    // Both pointer selection and keyboard arrows change the tab through the shared dialog.
    const panels=[send,receive,gallery];
    const tabObserver = new MutationObserver(()=>{
      if(!d.open)return;
      const active=keys[panels.findIndex(section=>!section.hidden)];
      if (!active||active===mode)return;
      mode=active;
      if(mode!=='library')svgLibrary.stopWatching();
      if (mode === 'export' && !outgoing && !refresh.disabled) build();
      if (mode === 'import') {
        redraw();
        if (link.handle) incomingFolder.renderList();
      }
    });
    for (const panel of panels) tabObserver.observe(panel,{attributes:true,attributeFilter:['hidden']});
    d.addEventListener('close', () => {
      tabObserver.disconnect();
      link.scan++; library.scan++; exportToken++; importToken++;
      outgoing = incoming = null;
      link.handle = library.handle = null;
    });
    d.addEventListener('keydown', e => e.stopPropagation());
    btn(footer,T('Закрыть','Close'),()=>d.close());
    if (mode === 'export') build();
  }

  window.SheetLink = {open};
  register('sheet-link',3,'Обмен листами','Share pages',
    'Передать траектории, принять файл или выбрать SVG из папки',
    'Export paths, receive a file or select a local SVG', () => open());
})();
