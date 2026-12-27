/* Photo presets reuse the existing image object, manual controls and document history. */
(() => {
  'use strict';
  const translate = (ru, en) => document.documentElement.lang === 'en' ? en : ru;
  const round = n => Math.round(n * 1000) / 1000;
  const clamp = (v, min, max) => Math.max(min, Math.min(v, max));
  const display = (n, decimals = 1) => n.toLocaleString(document.documentElement.lang, {maximumFractionDigits:decimals});
  const presets = [
    ['auto', 'Авто', 'Auto'], ['portrait', 'Портрет', 'Portrait'], ['tone', 'Штриховка', 'Hatching'],
    ['lines', 'Линии', 'Lines'], ['wave', 'Волна', 'Wave'], ['drawing', 'Тонкий рисунок', 'Line art'],
    ['details', 'Контуры', 'Contours']
  ];
  const engineModes = {photo_portrait:'portrait', photo_tone:'tone', photo_lines:'lines'};
  const imageSettings = item => Object.fromEntries(
    ['mode', 'hatch_spacing', 'hatch_angle', 'contrast', 'brightness', 'invert',
     'threshold', 'min_detail', 'smoothing'].map(key => [key, item[key]]));
  const presetName = key => {
    if (key === 'current') return translate('Как на листе', 'As on page');
    const row = presets.find(([k]) => k === key) || presets[0];
    return translate(row[1], row[2]);
  };
  const imageFrom = async src => {
    if (!/^data:image\/(?:png|jpe?g|bmp|gif|webp|tiff);base64,/i.test(src || '')) {
      throw new Error(translate('Выберите PNG, JPEG, BMP или WebP.', 'Choose PNG, JPEG, BMP or WebP.'));
    }
    const image = new Image();
    image.src = src;
    try {
      await image.decode();
    } catch {
      throw new Error(translate('Не удалось открыть изображение.', 'Could not open this image.'));
    }
    return image;
  };

  function encode(image, rect) {
    const canvas = document.createElement('canvas');
    const scale = Math.min(1, 3300 / Math.max(rect.w, rect.h));
    canvas.width = Math.max(2, Math.round(rect.w * scale));
    canvas.height = Math.max(2, Math.round(rect.h * scale));
    const ctx = canvas.getContext('2d', {alpha:false});
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(image, rect.x, rect.y, rect.w, rect.h, 0, 0, canvas.width, canvas.height);
    let result = canvas.toDataURL('image/png');
    if (result.length > 24 * 1024 * 1024) result = canvas.toDataURL('image/jpeg', .97);
    return {base64:result, width:canvas.width, height:canvas.height};
  }

  async function sourceFile(file) {
    if (file.size > 24 * 1024 * 1024 || !/^image\/(?:png|jpe?g|bmp|gif|webp)$/i.test(file.type)) {
      throw new Error(translate('Выберите PNG, JPEG, BMP или WebP до 24 МБ.', 'Choose a PNG, JPEG, BMP or WebP file up to 24 MB.'));
    }
    const url = URL.createObjectURL(file);
    try {
      const image = new Image();
      image.src = url;
      await image.decode();
      if (image.naturalWidth * image.naturalHeight > 32000000 || Math.min(image.naturalWidth, image.naturalHeight) < 2) {
        throw new Error(translate('Выберите фото до 32 мегапикселей.', 'Choose a photo up to 32 megapixels.'));
      }
      const orig = encode(image, {x:0, y:0, w:image.naturalWidth, h:image.naturalHeight});
      return {base64:orig.base64, image:await imageFrom(orig.base64), name:file.name};
    } finally { URL.revokeObjectURL(url); }
  }

  function cropLayer(layer, clean, rect, w, h, out) {
    if (!layer) return null;
    const pixelX = out.width / rect.w, pixelY = out.height / rect.h;
    const labels = (layer.labels || []).flatMap(label => {
      const box = label.box;
      if (!box) return [];
      const x = clamp(box.x - rect.x, 0, rect.w), y = clamp(box.y - rect.y, 0, rect.h);
      const width = Math.min(rect.w, box.x + box.width - rect.x) - x;
      const height = Math.min(rect.h, box.y + box.height - rect.y) - y;
      if (width < 2 || height < 2) return [];
      return [{...label, box:{x:x*pixelX, y:y*pixelY, width:width*pixelX, height:height*pixelY}}];
    });
    const strokes = [];
    // Clip each segment. Joining points across discarded portions creates spurious ink lines.
    for (const stroke of layer.strokes || []) {
      let run = [];
      const flush = () => { if (run.length > 1) strokes.push(run); run = []; };
      for (let i = 1; i < stroke.length; i++) {
        const x = (stroke[i - 1][0] * w - rect.x) / rect.w;
        const y = (stroke[i - 1][1] * h - rect.y) / rect.h;
        const dx = (stroke[i][0] - stroke[i - 1][0]) * w / rect.w;
        const dy = (stroke[i][1] - stroke[i - 1][1]) * h / rect.h;
        let lo = 0, hi = 1;
        for (const [p, q] of [[-dx, x], [dx, 1-x], [-dy, y], [dy, 1-y]]) {
          if (p === 0 && q < 0) { hi = -1; break; }
          if (p < 0) lo = Math.max(lo, q/p);
          else if (p > 0) hi = Math.min(hi, q/p);
        }
        if (hi <= lo) { flush(); continue; }
        const at = u => [clamp(x + dx*u, 0, 1), clamp(y + dy*u, 0, 1)];
        if (!run.length) run.push(at(lo));
        run.push(at(hi));
        if (hi < 1) flush();
      }
      flush();
    }
    return {...layer, base64:encode(clean, rect).base64, strokes, labels};
  }

  function placement(ed, src, mode, reserved, focalX, focalY) {
    const w = src.image.naturalWidth, h = src.image.naturalHeight;
    const l = Math.max(0, ed.marginLeft), top = Math.max(0, ed.marginTop);
    const spaceW = ed.pageWidth - l - Math.max(0, ed.marginRight);
    const spaceH = ed.pageHeight - top - Math.max(0, ed.marginBottom) - reserved;
    if (Math.min(spaceW, spaceH) < 1) {
      throw new Error(translate('Не хватает места. Измените поля или подпись.', 'Not enough space. Adjust margins or caption.'));
    }
    let width = spaceW, height = spaceH, x = l, y = top, crop = null;
    if (mode === 'current' && src.item) {
      ({width, height, x, y} = src.item);
      if (x + width > ed.pageWidth || height + reserved > ed.pageHeight || x < 0 || y < 0) {
        throw new Error(translate('Изображение выходит за край. Выберите «Вписать».', 'Image exceeds the page. Select Fit.'));
      }
      y = Math.min(y, ed.pageHeight - height - reserved);
    } else if (mode === 'cover') {
      const factor = Math.min(w / spaceW, h / spaceH);
      const cw = Math.round(spaceW * factor), ch = Math.round(spaceH * factor);
      crop = {x:Math.round((w-cw) * focalX / 100), y:Math.round((h-ch) * focalY / 100), w:cw, h:ch};
    } else if (mode !== 'stretch') {
      const scale = Math.min(spaceW / w, spaceH / h);
      width = scale * w;
      height = scale * h;
      x += (spaceW - width) / 2;
      y += (spaceH - height) / 2;
    }
    if (Math.min(width, height) < .5 || Math.max(width, height) > 1000) {
      throw new Error(translate('Недопустимый размер рисунка.', 'Image size is out of range.'));
    }
    return {geometry:{x:round(x), y:round(y), width:round(width), height:round(height)}, crop};
  }

  function adjusted(src, crop) {
    if (!crop) return {base64:src.base64, ocrLayer:src.item?.ocrLayer};
    const key = JSON.stringify(crop);
    if (src.cache?.key === key) return src.cache.value;
    const result = encode(src.image, crop);
    const ocrLayer = cropLayer(src.item?.ocrLayer, src.clean, crop,
                               src.image.naturalWidth, src.image.naturalHeight, result);
    const value = {base64:result.base64, ocrLayer};
    src.cache = {key, value};
    return value;
  }

  async function open(chosen) {
    const tools = window.arcticTools, ed = window.app?.editor;
    if (!tools || !ed || !window.documentTools) return;
    const {T, modal, el, btn, input, select, number} = tools;
    const selected = ed.getSelectedImage();
    const m = modal('photo-studio', T('Фото и рисунки', 'Photos and drawings'));
    if (!m) return;
    let src, pending, controller, debounce, version = 0, sourceVersion = 0, busy = false;
    const presetBtns = new Map();
    let style = 'auto';
    const {d, body, footer, message} = m;
    const top = el(body, 'div', '', 'ph-top');
    const file = el(top, 'input');
    file.type = 'file';
    file.hidden = true;
    file.accept = 'image/png,image/jpeg,image/webp,image/bmp,image/gif';
    file.setAttribute('aria-label', T('Файл изображения', 'Image file'));
    const chooseFile = () => { file.value = ''; file.click(); };
    btn(top, T('Открыть файл', 'Open file'), chooseFile, 'photo-browse');
    if (selected) btn(top, T('С листа', 'Use selection'), () => source(selected));
    const name = el(top, 'span', '', 'ph-name');
    const kind = el(top, 'strong', '', 'ph-kind');
    const main = el(body, 'div', '', 'ph-main');
    const stage = el(main, 'section', '', 'ph-left');
    const switcher = el(stage, 'div', '', 'ph-switch');
    const rendering = btn(switcher, T('Как напечатается', 'Plot preview'), () => show(false));
    const original = btn(switcher, T('Исходник', 'Original'), () => show(true));
    const zoom = btn(switcher, T('Увеличить', 'Enlarge'), () => {
      const active = d.classList.toggle('ph-enlarged');
      zoom.setAttribute('aria-pressed', String(active));
      zoom.textContent = active ? T('Свернуть', 'Collapse') : T('Увеличить', 'Enlarge');
    });
    const frame = el(stage, 'div', '', 'ph-frame');
    const hint = el(frame, 'div', '', 'ph-empty');
    el(hint, 'strong', T('Перетащите фото или рисунок', 'Drop a photo or drawing here'));
    el(hint, 'span', T('PNG, JPEG, WebP или BMP до 24 МБ', 'PNG, JPEG, WebP or BMP up to 24 MB'));
    btn(hint, T('Выбрать изображение', 'Select image'), chooseFile).classList.add('ast-primary');
    const result = el(frame, 'img');
    result.alt = T('Линии, которые нарисует плоттер', 'Paths that the plotter will draw');
    const before = el(frame, 'img');
    before.alt = T('Исходное изображение', 'Source image');
    result.hidden = before.hidden = true;
    const meta = el(stage, 'p', '', 'ph-meta');
    const metrics = el(stage, 'dl', '', 'ph-metrics');
    const values = [T('Чернила', 'Pen down'), T('Подъёмы', 'Pen lifts'), T('Точки', 'Points'), T('Ход XY', 'XY time')].map(label => {
      const row = el(metrics, 'div');
      el(row, 'dt', label);
      return el(row, 'dd', '…');
    });
    const metricHint = el(stage, 'p', T('Ход XY рассчитан по скоростям рисунка и перемещения. Подъёмы ручки и разгон увеличат общее время.',
      'XY time uses the configured draw and travel speeds. Acceleration and pen lifts add time.'), 'ph-meta');
    const panel = el(main, 'section', '', 'ph-options');
    el(panel, 'h3', T('Стиль печати', 'Plot style'));
    const keep = btn(panel,T('Сохранить настройки рисунка', 'Keep image settings'), () => chooseStyle('current'), 'ph-original-style');
    presetBtns.set('current', keep);
    keep.hidden = true;
    const variants = el(panel, 'div', '', 'ph-variants');
    for (const [key, ru, en] of presets) {
      const b = btn(variants, T(ru,en), () => chooseStyle(key));
      b.dataset.style = key;
      presetBtns.set(key, b);
    }
    const row = el(panel, 'div', '', 'ast-grid');
    const quality = select(row, T('Детальность', 'Detail'),
      [['draft', T('Быстро', 'Quick')], ['balanced', T('Обычно', 'Balanced')], ['fine', T('Точно', 'Fine')]], 'balanced');
    const geometry = select(row, T('На листе', 'Placement'), [
      ['fit', T('Вписать', 'Fit')], ['cover', T('Обрезать под поля', 'Crop to margins')],
      ['stretch', T('Растянуть', 'Stretch')]
    ], 'fit');
    const explanation = el(panel, 'p', '', 'ph-meta');
    const cropControls = el(panel, 'div', '', 'ph-crop');
    const fx = input(cropControls, T('Кадр по горизонтали', 'Crop horizontally'), 50, {type:'range', min:0, max:100});
    const fy = input(cropControls, T('Кадр по вертикали', 'Crop vertically'), 50, {type:'range', min:0, max:100});
    cropControls.hidden = true;
    const legend = input(panel, T('Подпись почерком документа', 'Caption in document handwriting'), '',
      {type:'text', maxLength:400, autocomplete:'off', placeholder:T('По желанию…', 'Optional…')});
    const captionRow = el(panel, 'div', '', 'ast-grid');
    const capSize = input(captionRow, T('Буквы, мм', 'Letters, mm'), 4, {min:.5, max:40, step:.1});
    const capAlign = select(captionRow, T('Подпись', 'Alignment'), [
      ['left', T('Слева', 'Left')], ['center', T('По центру', 'Center')], ['right', T('Справа', 'Right')]
    ], 'center');
    captionRow.hidden = true;
    const notes = el(panel, 'p', '', 'ph-notes');
    notes.setAttribute('role','status');
    notes.hidden = true;
    btn(footer, T('Отмена', 'Cancel'), () => d.close());
    const apply = btn(footer, T('Вставить', 'Insert'), commit, 'photo-apply');
    apply.classList.add('ast-primary');
    apply.disabled = true;
    show(false);
    chooseStyle('auto');


    function show(sourceView) {
      rendering.setAttribute('aria-pressed', String(!sourceView));
      original.setAttribute('aria-pressed', String(sourceView));
      rendering.disabled = original.disabled = zoom.disabled = !src;
      before.hidden = !src || !sourceView;
      result.hidden = !src || sourceView || !result.getAttribute('src');
      hint.hidden = !!src;
    }

    function chooseStyle(key) {
      style = key;
      for (const [k, button] of presetBtns) button.setAttribute('aria-pressed', String(key === k));
      quality.disabled = style === 'drawing' || style === 'current';
      if (src) schedule(60);
    }

    function updatePlacement() {
      const mode = geometry.value;
      explanation.textContent = ({
        current:T('Сохраняется положение и размер выбранного рисунка.', 'Keep the selected image position and size.'),
        fit:T('Изображение целиком между полями, пропорции сохранены.', 'Keep the whole image inside the margins without distortion.'),
        cover:T('Заполнить область между полями. Часть изображения обрежется.', 'Fill the printable area. Part of the image will be cropped.'),
        stretch:T('Занять всю область. Пропорции могут измениться.', 'Fill the printable area. The proportions can change.')
      })[mode];
      cropControls.hidden = mode !== 'cover' || !src;
      captionRow.hidden = !legend.value.trim();
    }
    function caption() {
      const text = legend.value.trim();
      if (!text) return null;
      const size_mm = number(capSize);
      return {text, size_mm, height_mm:round(Math.max(4, size_mm * 2.15 + .7)), align:capAlign.value};
    }

    function schedule(delay = 195) {
      updatePlacement();
      clearTimeout(debounce);
      controller?.abort();
      pending = null;
      apply.disabled = true;
      const token = ++version;
      if (!src || busy) return;
      frame.setAttribute('aria-busy','true');
      message(T('Строю траектории…', 'Calculating paths…'));
      debounce = setTimeout(() => paint(token), delay);
    }

    async function source(item) {
      const token = ++sourceVersion;
      busy = true;
      schedule();
      message(T('Читаю изображение…', 'Loading image…'));
      let next;
      try {
        if (item instanceof Blob) next = await sourceFile(item);
        else next = {
          item, image:await imageFrom(item.base64), base64:item.base64,
          clean:item.ocrLayer ? await imageFrom(item.ocrLayer.base64) : null,
          name:T('Выбранный рисунок на листе', 'Selected image on page')
        };
        if (token !== sourceVersion || !d.open) return;
        src = next;
        name.textContent = src.name;
        name.title = src.name;
        before.src = src.base64;
        result.removeAttribute('src');
        show(false);
        apply.textContent = src.item ? T('Применить', 'Apply') : T('Вставить', 'Insert');
        geometry.querySelector('[value="current"]')?.remove();
        if (src.item) geometry.add(new Option(T('Как сейчас', 'Keep current'), 'current'), 0);
        geometry.value = src.item ? 'current' : 'fit';
        legend.value = src.item?.photo_caption?.text || '';
        capSize.value = src.item?.photo_caption?.size_mm ?? 4;
        capAlign.value = src.item?.photo_caption?.align || 'center';
        fx.value = fy.value = 50;
        keep.hidden = !src.item;
        chooseStyle(src.item ? 'current' : 'auto');
        busy = false;
        schedule(0);
      } catch (reason) {
        if (token !== sourceVersion || !d.open) return;
        busy = false;
        frame.setAttribute('aria-busy','false');
        message(reason.message || T('Не удалось прочитать файл.', 'Could not load file.'), true);
      }
    }

    async function paint(token) {
      controller = new AbortController();
      try {
        const photo_caption = caption();
        const {geometry:box, crop} = placement(ed, src, geometry.value, photo_caption?.height_mm || 0,
                                               Number(fx.value), Number(fy.value));
        const pixels = adjusted(src, crop);
        fx.parentElement.hidden = !crop || crop.w === src.image.naturalWidth;
        fy.parentElement.hidden = !crop || crop.h === src.image.naturalHeight;
        const payload = {
          ...box, base64:pixels.ocrLayer?.base64 || pixels.base64, label_strokes:pixels.ocrLayer?.strokes,
          preset:style, quality:quality.value, font_id:ed.fontId, photo_caption,
          current_settings:style === 'current' ? imageSettings(src.item) : undefined,
          machine:{feed_rate:parseFloat(document.getElementById('cfg-feed')?.value || 8000),
                   travel_speed:parseFloat(document.getElementById('cfg-travel')?.value || 10000)}
        };
        const response = await fetch('/api/photo-studio/preview?lang=' + T('ru','en'), {
          method:'POST', headers:{'Content-Type':'application/json'}, signal:controller.signal, body:JSON.stringify(payload)
        });
        const data = await response.json();
        if (!d.open || token !== version) return;
        if (!response.ok || !data.success) throw new Error(data.error || T('Ошибка предпросмотра.', 'Preview failed.'));
        result.src = data.preview;
        show(false);
        kind.textContent = data.kind === 'drawing' ? T('Рисунок', 'Drawing') : T('Фотография', 'Photo');
        quality.disabled = data.preset === 'drawing' || data.preset === 'current';
        const {stats} = data;
        const dimensions = display(box.width) + ' × ' + display(box.height) + T(' мм', ' mm');
        meta.textContent = presetName(data.preset) + ' · ' + dimensions +
          T(' · слева ', ' · left ') + display(box.x) + T(' мм, сверху ', ' mm, top ') + display(box.y) + T(' мм', ' mm');
        values[0].textContent = stats.ink_mm >= 1000 ? display(stats.ink_mm / 1000) + T(' м',' m') : display(stats.ink_mm) + T(' мм',' mm');
        values[1].textContent = display(stats.lifts, 0);
        values[2].textContent = display(stats.points, 0);
        values[3].textContent = stats.xy_seconds < 60 ? display(stats.xy_seconds) + T(' с', ' s') : display(stats.xy_seconds / 60) + T(' мин', ' min');
        const remarks = [];
        if (stats.heavy) remarks.push(T('Много перемещений или точек. Для ускорения попробуйте «Линии» с быстрой детализацией.',
                                         'Many points or moves. Try Lines with Quick detail for a faster plot.'));
        if (data.missing_glyphs.length) remarks.push(T('В почерке нет символов: ', 'Missing glyphs: ') + data.missing_glyphs.join(' '));
        if (photo_caption && data.caption_size_mm && data.caption_size_mm < photo_caption.size_mm - .05) {
          remarks.push(T('Размер подписи уменьшен до ', 'Caption scaled to ') + display(data.caption_size_mm) + T(' мм.', ' mm.'));
        }
        if (src.item?.cutout) remarks.push(T('Применение вернёт рисунок в печать вместо места под вклейку.',
                                             'Applying will draw the image instead of reserving a cutout.'));
        notes.textContent = remarks.join(' ');
        notes.hidden = !remarks.length;
        if (!data.image_strokes) {
          message(T('Линий нет. Попробуйте другой стиль.', 'No paths. Try a different style.'), true);
          return;
        }
        pending = {geometry:box, pixels, photo_caption, settings:data.settings, crop};
        message(src.item ? T('Изменится выбранный рисунок.', 'The selected image will be updated.') :
                           T('Рисунок появится на текущем листе.', 'The image will be added to the current page.'));
        apply.disabled = false;
      } catch (reason) {
        if (token !== version || !d.open || reason.name === 'AbortError') return;
        message(reason.message || T('Не удалось получить предпросмотр.', 'Preview failed.'), true);
        result.hidden = true;
      } finally {
        if (token === version) frame.setAttribute('aria-busy','false');
      }
    }

    async function commit() {
      if (!src || !pending || busy) return;
      const item = src.item, ready = pending;
      const element = await imageFrom(ready.pixels.ocrLayer?.base64 || ready.pixels.base64);
      if (pending !== ready || !d.open) return;
      if (item && !ed.images.includes(item)) throw new Error(T('Снова выберите изображение.', 'Select the image again.'));
      ed.history?.push(item ? T('Обработка рисунка', 'Change photo style') : T('Добавление фото', 'Add photo'));
      const image = item || {id:'img_' + crypto.randomUUID(), page:ed.activePageIdx, wrap:true,
                             wrap_margin:2, opacity:15};
      if (ready.crop && !image.original_base64) {
        image.original_base64 = src.base64;
        image.original_geometry = item ? {x:item.x,y:item.y,width:item.width,height:item.height} :
          placement(ed, src, 'fit', ready.photo_caption?.height_mm || 0).geometry;
        image.original_ocr_layer = item?.ocrLayer;
      }
      Object.assign(image, ready.settings, ready.geometry, ready.pixels,
                    {element, photo_caption:ready.photo_caption, cutout:false});
      if (!item) ed.images.push(image);
      ed.selectedImageId = image.id;
      ed.selectedTableId = ed.selectedFormulaId = ed.selectedGraphId = ed.selectedSketchId = ed.selectedCodeBlockId = null;
      ed.hideCaret?.();
      ed.updateImageControlsUI(image);
      ed.render();
      ed.triggerRecompile();
      d.close();
    }

    for (const control of [geometry, quality, capAlign]) control.addEventListener('change', () => schedule(60));
    for (const control of [legend, capSize, fx, fy]) control.addEventListener('input', () => schedule());
    file.onchange = () => file.files[0] && source(file.files[0]);
    d.addEventListener('keydown', e => e.stopPropagation());
    d.addEventListener('dragover', e => { e.preventDefault(); e.stopPropagation(); });
    d.addEventListener('drop', e => {
      e.preventDefault();
      e.stopPropagation();
      if (e.dataTransfer?.files?.[0]) source(e.dataTransfer.files[0]);
    });
    d.addEventListener('close', () => {
      version++;
      sourceVersion++;
      clearTimeout(debounce);
      controller?.abort();
    });
    updatePlacement();
    if (chosen instanceof Blob || selected) await source(chosen instanceof Blob ? chosen : selected);
  }

  function register() {
    const tools = window.arcticTools;
    if (!tools) return;
    tools.register('photo', 0, 'Фото и рисунки', 'Photos and drawings',
                   'Портрет, стиль штриховки, размер и подпись', 'Portrait, hatching, size and caption', () => open());
    const modes = document.getElementById('img-render-mode');
    if (!modes) return;
    for (const mode of ['photo_portrait', 'photo_tone', 'photo_lines']) {
      if (!modes.querySelector('[value="' + mode + '"]')) {
        const option = new Option(presetName(engineModes[mode]), mode);
        option.setAttribute('translate','no');
        modes.add(option);
      }
    }
    if (!document.getElementById('photo-shape-open')) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.id = 'photo-shape-open';
      btn.className = 'btn';
      btn.setAttribute('translate', 'no');
      btn.onclick = () => open();
      modes.after(btn);
    }
    const label = () => {
      for (const option of modes.options) {
        if (option.value.startsWith('photo_')) option.textContent = presetName(engineModes[option.value]);
      }
      document.getElementById('photo-shape-open').textContent = translate('Подобрать стиль и размер', 'Choose style and size');
    };
    label();
    window.addEventListener('pero-language-change', label);
  }
  window.PhotoStudio = {open, sourceFile};
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register, {once:true});
  else register();
})();
