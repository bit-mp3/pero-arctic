(()=>{async function init(){
while(!window.documentToolsReady)await new Promise(r=>setTimeout(r,30));
const ed=window.editor,{api,dialog,button,paragraph}=window.documentTools;
const actions=document.createElement('div');actions.className='image-tools-actions';document.getElementById('image-controls-panel').prepend(actions);
const selected=()=>{const image=ed.getSelectedImage();if(!image)throw Error('Сначала выбери картинку на листе.');return image;};
async function element(base64){const image=new Image();image.src=base64;await image.decode();return image;}
function canvasFor(image){const c=document.createElement('canvas');c.width=image.naturalWidth;c.height=image.naturalHeight;c.getContext('2d').drawImage(image,0,0);return c;}
async function compile(){ed.updateImageSizeLabel();ed.render();ed.triggerRecompile();await ed.flushCompilation();}
button(actions, 'image-fit-page', 'На весь лист', async () => {
 const img = selected();
 const image = img.element?.naturalWidth ? img.element : await element(img.base64);
 if (img !== ed.getSelectedImage()) return;
 const left = Math.max(.5, ed.marginLeft), right = Math.max(.5, ed.marginRight);
 const top = Math.max(.5, ed.marginTop), bottom = Math.max(.5, ed.marginBottom);
 const availableWidth = ed.pageWidth - left - right;
 const availableHeight = ed.pageHeight - top - bottom;
 if (availableWidth <= 0 || availableHeight <= 0) throw Error('Уменьшите поля листа, чтобы поместить изображение.');
 const scale = Math.min(availableWidth / image.naturalWidth, availableHeight / image.naturalHeight);
 const width = image.naturalWidth * scale, height = image.naturalHeight * scale;
 ed.history.push('Изображение на весь лист');
 Object.assign(img, {width, height, x: left + (availableWidth - width) / 2, y: top + (availableHeight - height) / 2});
 await compile();
});
async function crop(){
 const img=selected(),source=await element(img.base64),view=dialog('Обрезка изображения');
 paragraph(view.body,'Выдели нужную область. Углы рамки можно двигать мышью или пальцем. Содержимое сохранит свой размер на листе.');
 if(img.ocrLayer) paragraph(view.body,'После обрезки можно заново заменить подписи на оставшейся части рисунка.');
 const c=document.createElement('canvas');c.id='image-crop-canvas';c.className='image-crop-stage';const scale=Math.min(1,1100/source.naturalWidth,850/source.naturalHeight);c.width=Math.round(source.naturalWidth*scale);c.height=Math.round(source.naturalHeight*scale);view.body.append(c);
 let rect={x:0,y:0,width:source.naturalWidth,height:source.naturalHeight},drag=null;
 const controls=document.createElement('div');controls.className='crop-coordinates';view.body.append(controls);const inputs={};
 for(const [key,name] of [['x','Слева'],['y','Сверху'],['width','Ширина'],['height','Высота']]){const label=document.createElement('label'),input=document.createElement('input');input.type='number';input.min=key==='width'||key==='height'?2:0;input.step=1;input.id='crop-'+key;label.append(document.createTextNode(name+' '),input);controls.append(label);inputs[key]=input;input.onchange=()=>{rect[key]=Number(input.value)||0;clamp();draw();};}
 const status=paragraph(view.body,'');status.id='crop-result-size';
 function clamp(){rect.x=Math.max(0,Math.min(source.naturalWidth-2,rect.x));rect.y=Math.max(0,Math.min(source.naturalHeight-2,rect.y));rect.width=Math.max(2,Math.min(source.naturalWidth-rect.x,rect.width));rect.height=Math.max(2,Math.min(source.naturalHeight-rect.y,rect.height));}
 function draw(){const ctx=c.getContext('2d'),sx=c.width/source.naturalWidth,sy=c.height/source.naturalHeight;ctx.clearRect(0,0,c.width,c.height);ctx.drawImage(source,0,0,c.width,c.height);const x=rect.x*sx,y=rect.y*sy,w=rect.width*sx,h=rect.height*sy;ctx.fillStyle='rgba(15,35,55,.55)';ctx.fillRect(0,0,c.width,y);ctx.fillRect(0,y+h,c.width,c.height-y-h);ctx.fillRect(0,y,x,h);ctx.fillRect(x+w,y,c.width-x-w,h);ctx.strokeStyle='#1681dc';ctx.lineWidth=2;ctx.strokeRect(x,y,w,h);ctx.fillStyle='white';for(const [cx,cy] of [[x,y],[x+w,y],[x,y+h],[x+w,y+h]]){ctx.beginPath();ctx.arc(cx,cy,6,0,Math.PI*2);ctx.fill();ctx.stroke();}for(const [key,input] of Object.entries(inputs))if(document.activeElement!==input)input.value=Math.round(rect[key]);status.textContent=`${Math.round(rect.width)} × ${Math.round(rect.height)} пикселей · на листе ${(img.width*rect.width/source.naturalWidth).toFixed(1)} × ${(img.height*rect.height/source.naturalHeight).toFixed(1)} мм`;}
 function point(e){const r=c.getBoundingClientRect();return {x:Math.max(0,Math.min(source.naturalWidth,(e.clientX-r.left)/r.width*source.naturalWidth)),y:Math.max(0,Math.min(source.naturalHeight,(e.clientY-r.top)/r.height*source.naturalHeight))};}
 c.onpointerdown=e=>{e.preventDefault();const p=point(e),radius=16*source.naturalWidth/c.getBoundingClientRect().width;
  const corners=[[rect.x,rect.y,rect.x+rect.width,rect.y+rect.height],[rect.x+rect.width,rect.y,rect.x,rect.y+rect.height],[rect.x,rect.y+rect.height,rect.x+rect.width,rect.y],[rect.x+rect.width,rect.y+rect.height,rect.x,rect.y]];
  const corner=corners.find(([x,y])=>Math.hypot(x-p.x,y-p.y)<radius);drag=corner?{x:corner[2],y:corner[3]}:p;c.setPointerCapture(e.pointerId);};
 c.onpointermove=e=>{if(!drag)return;const p=point(e);rect={x:Math.min(p.x,drag.x),y:Math.min(p.y,drag.y),width:Math.abs(p.x-drag.x),height:Math.abs(p.y-drag.y)};clamp();draw();};
 c.onpointerup=c.onpointercancel=()=>{drag=null;};
 button(view.footer,'crop-reset-selection','Вся картинка',()=>{rect={x:0,y:0,width:source.naturalWidth,height:source.naturalHeight};draw();});
 button(view.footer,'crop-apply','Обрезать',async()=>{
  const x=Math.round(rect.x),y=Math.round(rect.y),w=Math.min(source.naturalWidth-x,Math.round(rect.width)),h=Math.min(source.naturalHeight-y,Math.round(rect.height));if(w<2||h<2)throw Error('Выдели область побольше.');
  const out=document.createElement('canvas');out.width=w;out.height=h;out.getContext('2d').drawImage(source,x,y,w,h,0,0,w,h);const base64=out.toDataURL('image/png'),image=await element(base64);
  ed.history.push('Обрезка изображения');if(!img.original_base64){img.original_base64=img.base64;img.original_geometry={x:img.x,y:img.y,width:img.width,height:img.height};img.original_ocr_layer=img.ocrLayer;}
  delete img.ocrLayer;
  const px=img.width/source.naturalWidth,py=img.height/source.naturalHeight;Object.assign(img,{x:img.x+x*px,y:img.y+y*py,width:w*px,height:h*py,base64,element:image});await compile();view.d.close();
 });button(view.footer,'crop-cancel','Отмена',()=>view.d.close());draw();
}
button(actions,'image-crop','Обрезать',crop);
button(actions,'image-restore-source','Вернуть исходник',async()=>{const img=selected();if(!img.original_base64)throw Error('Эта картинка ещё не обрезалась.');const image=await element(img.original_ocr_layer?.base64 || img.original_base64);ed.history.push('Вернуть исходник изображения');Object.assign(img,img.original_geometry,{base64:img.original_base64,element:image,ocrLayer:img.original_ocr_layer});await compile();});

button(actions, 'image-handwritten-labels', 'Подписи своим почерком', async () => {
 const img = selected(), original = img.base64, source = await element(original);
 const view = dialog('Подписи на рисунке');
 paragraph(view.body, 'Распознай подписи или выдели нужный текст вручную. Проверь текст, рамки и стрелки в предпросмотре. Формулы можно вводить между знаками $.');
 const controls = document.createElement('div');
 controls.className = 'tools-options';
 view.body.append(controls);
 const languageLabel = document.createElement('label');
 languageLabel.textContent = 'Язык ';
 const language = document.createElement('select');
 language.id = 'ocr-language';
 languageLabel.append(language);
 controls.append(languageLabel);
 language.disabled = true;

 const stage = document.createElement('canvas');
 stage.id = 'ocr-preview';
 stage.className = 'tools-sheet-preview ocr-preview';
 const scale = Math.min(1, 950 / source.naturalWidth, 700 / source.naturalHeight);
 const width = source.naturalWidth, height = source.naturalHeight;
 stage.width = Math.round(width * scale);
 stage.height = Math.round(height * scale);
 stage.setAttribute('aria-label', 'Предпросмотр подписей на рисунке');
 view.body.append(stage);
 const info = paragraph(view.body, img.ocrLayer ? 'Можно исправить сохранённые подписи.' : 'Распознавание выполняется на компьютере.');
 info.id = 'ocr-status';
 info.setAttribute('role', 'status');
 const list = document.createElement('div');
 list.id = 'ocr-label-list';
 view.body.append(list);

 let labels = [], result = null, drawing = null, from = null;
 const chosen = () => labels.filter(label => label.checkbox.checked && label.text.value.trim());
 const records = () => labels.map(label => ({box: {...label.box}, text: label.text.value, enabled: label.checkbox.checked}));
 const signature = () => JSON.stringify([ed.fontId, img.width, img.height, records()]);
 const clampBox = box => {
  box.x = Math.min(width - 2, Math.max(0, box.x));
  box.y = Math.min(height - 2, Math.max(0, box.y));
  box.width = Math.min(width - box.x, Math.max(2, box.width));
  box.height = Math.min(height - box.y, Math.max(2, box.height));
 };
 function paint() {
  const ctx = stage.getContext('2d');
  ctx.clearRect(0, 0, stage.width, stage.height);
  ctx.drawImage(result?.background || source, 0, 0, stage.width, stage.height);
  if (result) {
   ctx.strokeStyle = ed.previewInk || '#1e3a8a';
   ctx.lineWidth = Math.max(.8, stage.width / img.width * .32);
   ctx.lineCap = 'round';
   ctx.lineJoin = 'round';
   for (const stroke of result.strokes) {
    ctx.beginPath();
    for (const [x, y] of stroke) ctx.lineTo(x * stage.width, y * stage.height);
    ctx.stroke();
   }
   return;
  }
  ctx.fillStyle = 'rgba(41,129,211,.17)';
  ctx.strokeStyle = '#1b78c4';
  ctx.lineWidth = 1;
  for (const label of labels.filter(label => label.checkbox.checked)) {
   const {x,y,width: w,height: h} = label.box;
   const rect = [x * stage.width / width, y * stage.height / height,
    w * stage.width / width, h * stage.height / height];
   ctx.fillRect(...rect);
   ctx.strokeRect(...rect);
  }
 }
 function edit() {
  result = null;
  paint();
 }
 function addLabel(saved, open = false) {
  const box = {...saved.box};
  const row = document.createElement('section');
  row.className = 'ocr-label-row';
  const checkbox = document.createElement('input');
  checkbox.type = 'checkbox';
  checkbox.checked = saved.enabled !== false;
  const text = document.createElement('input');
  text.type = 'text';
  text.value = saved.text || '';
  text.maxLength = 200;
  text.placeholder = 'Введи подпись…';
  const number = labels.length + 1;
  checkbox.setAttribute('aria-label', 'Заменить подпись ' + number);
  text.setAttribute('aria-label', 'Текст подписи ' + number);
  checkbox.onchange = text.oninput = edit;
  const details = document.createElement('details');
  const summary = document.createElement('summary');
  summary.textContent = 'Рамка';
  details.append(summary);
  details.open = open;
  const coordinates = document.createElement('div');
  coordinates.className = 'crop-coordinates';
  const fields = {};
  const syncFields = () => {
   for (const [key, field] of Object.entries(fields)) field.value = Math.round(box[key]);
  };
  for (const [key, name] of [['x','Слева'],['y','Сверху'],['width','Ширина'],['height','Высота']]) {
   const title = document.createElement('label'), field = document.createElement('input');
   title.textContent = name + ' ';
   field.type = 'number';
   field.min = key === 'width' || key === 'height' ? '2' : '0';
   field.onchange = () => { box[key] = Number(field.value) || 0; clampBox(box); syncFields(); edit(); };
   fields[key] = field;
   title.append(field);
   coordinates.append(title);
  }
  clampBox(box);
  syncFields();
  details.append(coordinates);
  const label = {box, checkbox, text, syncFields};
  button(details, '', 'Указать на рисунке', () => {
   drawing = label;
   stage.classList.add('is-selecting');
   info.textContent = 'Обведи текст на рисунке мышью. Координаты рамки можно ввести ниже.';
   stage.scrollIntoView({block:'nearest'});
  });
  const warning = document.createElement('small');
  warning.className = 'ocr-label-warning';
  warning.hidden = true;
  label.warning = warning;
  row.append(checkbox, text, details, warning);
  labels.push(label);
  list.append(row);
  return label;
 }
 function point(event) {
  const rect = stage.getBoundingClientRect();
  return [Math.max(0, Math.min(width, width * (event.clientX - rect.left) / rect.width)),
   Math.max(0, Math.min(height, height * (event.clientY - rect.top) / rect.height))];
 }
 stage.onpointerdown = event => {
  if (!drawing) return;
  from = point(event);
  stage.setPointerCapture(event.pointerId);
 };
 stage.onpointermove = event => {
  if (!from || !drawing) return;
  const [x,y] = point(event);
  Object.assign(drawing.box, {x:Math.min(x,from[0]), y:Math.min(y,from[1]),
   width:Math.abs(x-from[0]), height:Math.abs(y-from[1])});
  clampBox(drawing.box);
  drawing.syncFields();
  edit();
 };
 stage.onpointerup = stage.onpointercancel = () => {
  if (!from) return;
  drawing.text.focus();
  from = drawing = null;
  stage.classList.remove('is-selecting');
 };

 for (const saved of img.ocrLayer?.labels || []) addLabel(saved);
 const recognize = button(controls, 'ocr-recognize', 'Распознать', async () => {
  result = null;
  info.textContent = 'Распознаю подписи…';
  const data = await api('/api/image/labels', {base64:original, language:language.value});
  drawing = from = null;
  stage.classList.remove('is-selecting');
  labels = [];
  list.replaceChildren();
  for (const box of data.lines) addLabel({box, text:box.text});
  info.textContent = labels.length ? 'Проверь распознанные подписи. Формулы можно исправить вручную.' :
   'Текст не распознан. Добавь подпись и укажи её область на рисунке.';
  paint();
 });
 recognize.disabled = true;
 button(controls, 'ocr-add-label', 'Добавить подпись', () => {
  const label = addLabel({box:{x:width*.3,y:height*.45,width:width*.4,height:height*.07}}, true);
  label.text.focus();
  edit();
 });

 function placedStrokes(label, rendered) {
  const b = label.box, px = img.width / width, py = img.height / height;
  const fit = Math.min(b.width * px / rendered.width, b.height * py / rendered.height);
  const left = b.x * px + (b.width * px - rendered.width * fit) / 2;
  const top = b.y * py + (b.height * py - rendered.height * fit) / 2;
  return rendered.strokes.map(stroke => stroke.map(([x, y]) =>
   [(left + x * fit) / img.width, (top + y * fit) / img.height]));
 }
 async function preview() {
  const active = chosen();
  if (!active.length) throw Error('Выбери хотя бы одну заполненную подпись.');
  const stamp = signature();
  for (const label of labels) label.warning.hidden = true;
  info.textContent = 'Готовлю предпросмотр…';
  const rendered = await api('/api/image/labels/render', {
   font_id:ed.fontId, humanize:ed.humanize, variant_cycle:ed.realism.variant_cycle || 0,
   labels:active.map(label => ({text:label.text.value})),
  });
  if (stamp !== signature()) throw Error('Подписи изменились. Обнови предпросмотр.');
  const accepted = [];
  const strokes = [];
  active.forEach((label, index) => {
   const ink = rendered.labels[index];
   if (ink?.success) {
    accepted.push(label.box);
    strokes.push(...placedStrokes(label, ink));
   } else {
    label.warning.textContent = ink?.missing?.length ? 'В почерке нет символов ' + ink.missing.join(' ') : 'Не удалось отрисовать подпись.';
    label.warning.hidden = false;
   }
  });
  if (!accepted.length) {
   info.textContent = 'Проверь подписи, отмеченные в списке.';
   return;
  }
  const clean = await api('/api/image/labels/clean', {base64:original, boxes:accepted, padding:.14});
  const background = await element(clean.base64);
  if (stamp !== signature()) throw Error('Подписи изменились. Обнови предпросмотр.');
  result = {base64:clean.base64, background, strokes, stamp};
  paint();
  info.textContent = accepted.length === active.length ? 'Проверь почерк и рамки, затем примени замену.' :
   'Подписи с предупреждениями останутся печатными. Остальные можно заменить.';
 }
 button(view.footer, 'ocr-render', 'Предпросмотр', preview);
 button(view.footer, 'ocr-apply', 'Применить к рисунку', async () => {
  if (!result || result.stamp !== signature()) { await preview(); return; }
  if (!ed.images.includes(img) || img.base64 !== original) throw Error('Рисунок изменился. Открой подписи заново.');
  ed.history.push('Подписи своим почерком');
  img.ocrLayer = {base64:result.base64, strokes:result.strokes, labels:records()};
  img.element = result.background;
  await compile();
  view.d.close();
 });
 if (img.ocrLayer) button(view.footer, 'ocr-reset', 'Вернуть печатные подписи', async () => {
  ed.history.push('Вернуть печатные подписи');
  delete img.ocrLayer;
  img.element = source;
  await compile();
  view.d.close();
 });
 button(view.footer, '', 'Закрыть', () => view.d.close());
 paint();
 try {
  const {languages} = await api('/api/image/labels');
  for (const tag of languages) language.add(new Option(tag, tag));
  if (languages.includes('ru')) language.value = 'ru';
  else if (languages.includes('en-US')) language.value = 'en-US';
  language.disabled = recognize.disabled = !languages.length;
  if (!languages.length) info.textContent = 'Для распознавания нужен языковой пакет Windows. Подпись можно добавить вручную.';
 } catch {
  info.textContent = 'Распознавание Windows недоступно. Подпись можно добавить вручную.';
 }
});
window.imageTools={crop};window.imageToolsReady=true;
}if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else init();})();
