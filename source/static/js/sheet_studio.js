/* Document integrations. Uploaded files become inert ink, never controller input. */
(()=>{
'use strict';
const {T,id,el,btn,input,select,number,modal,download,register,launchTab}=window.arcticTools;
const mm=n=>Number(n.toFixed(3)).toLocaleString(document.documentElement.lang);
const api=(...args)=>window.documentTools.api(...args);
const dataUrl=(file,limit=16)=>new Promise((resolve,reject)=>{
  if(!file||file.size>limit*1024*1024)return reject(Error(T('Выберите файл до ','Choose a file up to ')+limit+T(' МБ',' MB')));
  const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(Error(T('Не удалось прочитать файл.','Cannot read the file.')));r.readAsDataURL(file);
});
function currentEditor(){
  if(!document.querySelector('#main-nav [data-tab="editor"].active'))document.querySelector('#main-nav [data-tab="editor"]')?.click();
  return window.editor;
}
function paper(ed,dual=false){
  const g=ed.gridSettings||{},type=ed.gridType,grid=type==='squared';
  const step=grid?(g.cellMm||5):g.lineMode==='count'?(ed.pageHeight-ed.marginTop-ed.marginBottom)/(g.lineCount-1):g.ruleMm||8;
  const copybook=dual&&type==='lined'&&g.copybook&&window.ArcticCopybook;
  const extra=copybook?window.ArcticCopybook.options(g,step):{};
  return {type:dual?'double':type,step,first:grid?0:ed.marginTop,last:grid?ed.pageHeight:ed.pageHeight-ed.marginBottom,margin:ed.showRedMargins?ed.marginLeft:null,...extra};
}
function fit(ctx,w,h,pad=14){
  const {width:W,height:H}=ctx.canvas,s=Math.min((W-2*pad)/w,(H-2*pad)/h);
  ctx.resetTransform();ctx.fillStyle='#e7eef4';ctx.fillRect(0,0,W,H);
  ctx.translate((W-s*w)/2,(H-s*h)/2);ctx.scale(s,s);ctx.fillStyle='#fff';ctx.fillRect(0,0,w,h);ctx.lineJoin='round';ctx.lineCap='round';return s;
}
function draw(c,paths){
  c.beginPath();
  for(const row of paths){
    if(!row.length)continue;
    c.moveTo(...row[0]);for(let i=1;i<row.length;i++)c.lineTo(...row[i]);
  }
  c.stroke();
}
async function pdf(mode=false){
  const ed=currentEditor(),m=modal('ast-pdf',T('Листы PDF','PDF sheets'));
  if(!m)return;
  const [ink,pics]=m.tabs([T('Векторный PDF','Vector PDF'),T('Картинки для вырезания','Pictures to cut out')],mode?1:0);
  const layout=el(ink,'div','','ast-panes'),left=el(layout,'div');
  el(left,'h3',mm(ed.pageWidth)+' × '+mm(ed.pageHeight)+T(' мм',' mm'));
  const scope=select(left,T('Страницы','Pages'),[['all',T('Весь документ','Whole document')],['page',T('Текущая страница','Current page')]],'all');
  const writing=input(left,T('Почерк и рисунки','Handwriting and drawings'),true,{type:'checkbox',id:'pdf-ink'});
  const realistic=input(left,T('Живые чернила для текста','Natural ink for text'),!!window.arcticInk?.settings().enabled,{type:'checkbox',id:'pdf-natural'});
  const background=input(left,T('Линии и поля бумаги','Paper guides and margins'),ed.gridType!=='none',{type:'checkbox',id:'pdf-paper'});
  const copybook=ed.gridType==='lined'&&ed.gridSettings?.copybook===true;
  const dual=input(left,copybook?T('Направляющие прописей','Copybook guides'):T('Дополнительная линия на полстроки','Add a half-line guide'),copybook,{type:'checkbox',id:'pdf-double'});
  dual.parentNode.hidden=ed.gridType!=='lined';
  const settings=el(left,'div','','ast-grid');
  const color=input(settings,T('Цвет чернил','Ink colour'),'#163c91',{type:'color',id:'pdf-color'});
  const pen=input(settings,T('Толщина, мм','Pen width, mm'),window.arcticInk?.settings().width||.32,{min:.05,max:3,step:.01,id:'pdf-width'});
  el(left,'p',T('Масштаб 1:1. При печати выберите «Фактический размер». Калибровка плоттера не меняет PDF.','Use actual size when printing. Plotter calibration does not affect the PDF.'),'ast-note');
  const view=el(layout,'canvas','','ast-plot');view.width=660;view.height=760;view.style.maxHeight='48vh';view.style.objectFit='contain';
  view.ariaLabel=T('Текущая страница PDF','Current PDF page');
  const ctx=view.getContext('2d');let lines=[],templates=[];
  let inkStart=0,inkCount=0;
  function render(){
    const w=ed.pageWidth,h=ed.pageHeight,s=fit(ctx,w,h);
    dual.disabled=!background.checked;
    if(background.checked){
      const o=paper(ed,dual.checked),grid=[];
      if(o.type!=='none')for(let y=o.first;y<=o.last+.0001;y+=Math.max(.5,o.step)){
        grid.push([[0,y],[w,y]]);
        if(o.type==='double'&&!o.gap&&y>=o.step/2)grid.push([[0,y-o.step/2],[w,y-o.step/2]]);
      }
      if(o.type==='squared')for(let x=0;x<w;x+=Math.max(.5,o.step))grid.push([[x,0],[x,h]]);
      ctx.strokeStyle=o.gap?'#92bddf':'#c2d8e9';ctx.lineWidth=.25;draw(ctx,grid);
      if(o.type==='double'&&o.gap)window.ArcticCopybook?.paint(ctx,w,o.first,o.last,o.step,ed.gridSettings);
      ctx.strokeStyle='#90a9bc';draw(ctx,templates);
      if(o.margin){ctx.strokeStyle='#e17272';draw(ctx,[[[o.margin,0],[o.margin,h]]]);}
    }
    realistic.disabled=!writing.checked;
    if(writing.checked){
      ctx.strokeStyle=color.value;ctx.lineWidth=Math.max(.85/s,pen.valueAsNumber||.3);
      if(!realistic.checked||!window.arcticInk?.paint(ctx,lines,inkStart,inkCount,ctx.lineWidth))draw(ctx,lines);
    }
  }
  ink.addEventListener('input',render);render();
  async function save(pictures,selectedOnly=false){
    m.message(T('Подготовка PDF…','Creating PDF…'));
    const payload=pictures?{}:ed.buildCompilePayload();
    const opts=pictures?{mode:'pictures',selected_only:selectedOnly}:{ink:writing.checked,background:background.checked,all:scope.value==='all',color:color.value,pen:number(pen),paper:paper(ed,dual.checked)};
    if(!pictures&&!opts.ink&&(!opts.background||ed.gridType==='none'&&!ed.showRedMargins&&!ed.sketches.some(s=>s.vector?.guide)))throw Error(T('Выберите хотя бы один видимый слой.','Choose at least one visible layer.'));
    if(!pictures)opts.natural_ink=realistic.checked;
    if(pictures)payload.images=ed.images.map(img=>selectedOnly&&!img.cutout?{}:
      {width:img.width,height:img.height,cutout:img.cutout===true,base64:img.base64});
    const res=await fetch('/api/export/sheet',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({document:pictures?{images:payload.images}:payload,options:opts})});
    if(!res.ok){
      const body=await res.json().catch(()=>({}));throw Error(body.error||T('Проверьте размер документа.','Check document size.'));
    }
    download(await res.blob(),pictures?'Arctic-pictures-A4.pdf':'Arctic-'+(opts.all?'document':ed.activePageIdx+1)+'.pdf');
    m.message(T('PDF подготовлен.','PDF is ready.'));
  }
  btn(left,T('Скачать PDF','Download PDF'),()=>save(false),'pdf-save').classList.add('ast-primary');
  if(window.PictureSpaces){
    window.PictureSpaces.attach(ed,m,pics,preview,save);
  }else if(ed.images.length){
    el(pics,'h3',T('Иллюстрации в исходном размере','Actual-size illustrations'));
    el(pics,'p',T('PDF собирает все картинки на листах A4. Для отмеченных картинок плоттер оставит свободное место с номером и двумя уголками.','The A4 PDF includes all images. Checked pictures become numbered placement marks on the plotter sheet.'));
    const list=el(pics,'div','','ast-pics'),checks=[];
    ed.images.forEach((img,i)=>{
      const row=el(list,'div','','ast-pic');
      const view=el(row,'img');view.alt='';if(/^data:image\/(?:jpeg|png|webp|gif|bmp);base64,/.test(img.base64))view.src=img.base64;
      checks.push(input(row,'№ '+(i+1)+' · '+mm(img.width)+' × '+mm(img.height)+T(' мм  ·  стр. ',' mm  ·  p. ')+(ed.imagePage(img)+1),!!img.cutout,{type:'checkbox'}));
    });
    const row=el(pics,'div','','ast-row');
    btn(row,T('Отметить все','Check all'),()=>checks.forEach(c=>c.checked=true));
    btn(row,T('Применить к листу','Apply to sheet'),async()=>{
      ed.history?.push(T('Места для картинок','Image slots'));
      ed.images.forEach((img,i)=>{img.cutout=checks[i].checked;if(img.cutout)img.wrap=true;});
      ed.triggerRecompile();ed.render();await ed.flushCompilation();window.app.flushAutosave?.();await preview();
      m.message(T('Места на листе обновлены.','Image slots updated.'));
    },'pdf-slots');
    btn(row,T('Скачать листы A4','Download A4 sheets'),()=>save(true),'pdf-cut').classList.add('ast-primary');
  }else{
    el(pics,'p',T('Вставьте картинку на лист или импортируйте Word с иллюстрациями. Размеры задаются на листе.','Insert a picture or import a Word document with images first. Size images on the sheet.'),'ast-note');
  }
  btn(m.footer,T('Закрыть','Close'),()=>m.d.close());
  async function preview(){
    const payload=ed.buildCompilePayload();
    const data=await api('/api/export/layer',payload);lines=data.strokes;templates=data.templates||[];
    inkStart=data.ink_start;inkCount=data.ink_count;render();
  }
  try{await preview();}catch(e){m.message(e.message,true);}
}
function insertText(ed,value){
  const target=ed.textInput;
  if(!target)throw Error(T('Текстовый редактор недоступен.','Open the editor first.'));
  const a=target.selectionStart??ed.caretIndex,b=target.selectionEnd??a;
  if(target.value!==ed.text)target.value=ed.text;
  target.setRangeText(value,Math.min(a,b),Math.max(a,b),'end');
  target.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertFromPaste',data:value}));
  ed.render();window.app.flushAutosave?.();
}
async function ocr(file){
  const ed=currentEditor(),m=modal('ast-read',T('Текст с фото или PDF','Text from image or PDF'));
  if(!m)return;
  const panes=el(m.body,'div','','ast-panes'),left=el(panes,'section'),right=el(panes,'section');
  const picker=input(left,T('Фото, скан или PDF до 16 МБ','Photo, scan or PDF up to 16 MB'),null,{type:'file',accept:'image/*,.pdf',id:'read-file'});
  let chosen=file;
  const preview=el(left,'img','','ast-read-image');preview.alt=T('Источник','Source');preview.hidden=true;
  const controls=el(left,'div','','ast-grid');
  const lang=select(controls,T('Язык распознавания','OCR language'),[['ru','ru'],['en','en']],document.documentElement.lang);
  const page=input(controls,T('Страница PDF','PDF page'),1,{min:1,max:9999,step:1,id:'read-page'});
  const force=input(left,T('Распознать скан вместо текстового слоя','Prefer scanned image over PDF text'),false,{type:'checkbox'});
  function source(){
    const f=picker.files[0]||chosen,pdf=f?.name.toLowerCase().endsWith('.pdf');
    page.parentNode.hidden=force.parentNode.hidden=!pdf;preview.hidden=true;
    if(f&&!pdf&&f.type.startsWith('image/')&&f.type!=='image/svg+xml')dataUrl(f,16).then(u=>{preview.src=u;preview.hidden=false;}).catch(e=>m.message(e.message,true));
  }
  source();picker.onchange=()=>{chosen=picker.files[0];page.value=1;page.max=9999;source();};
  const label=el(right,'label',T('Проверьте и поправьте текст','Review and edit text'),'ast-field');
  const area=el(label,'textarea');area.id='read-result';area.style.height='min(40vh,330px)';
  el(right,'p',T('Обработка идёт на компьютере. На печать попадёт только вставленный в документ текст.','Recognition runs on this computer. Only text inserted into the document is printed.'),'ast-note');
  btn(left,T('Прочитать','Read text'),async()=>{
    m.message(T('Распознавание…','Reading…'));
    const f=picker.files[0]||chosen;
    const r=await api('/api/image/read-page',{base64:await dataUrl(f,16),page:number(page),language:lang.value,force_ocr:force.checked});
    area.value=r.text||'';page.max=r.pages||1;
    m.message((r.source==='pdf'?'PDF':'OCR')+' · '+r.page+'/'+r.pages+T(' · Знаков ',' · Characters ')+area.value.length);
    area.focus();
  },'read-run');
  btn(m.footer,T('Вставить в текст','Insert text'),()=>{if(!area.value.trim())throw Error(T('Текст пуст.','No text.'));insertText(ed,area.value);m.d.close();},'read-apply').classList.add('ast-primary');
  try{const r=await api('/api/image/labels');if(r.languages?.length){
    lang.replaceChildren(...r.languages.map(l=>new Option(l,l)));lang.value=r.languages.find(l=>l.startsWith(document.documentElement.lang))||r.languages[0];}
  }catch(e){m.message(e.message,true);}
}


function vectors(isQR=false,file=null){
  const ed=currentEditor();
  const prior=ed.getSelectedSketch?.();
  const existing=!file&&prior?.vector?.type===(isQR?'qr':'drawing')?prior:null;
  const m=modal('ast-vectors',isQR?T('QR-код','QR code'):T('Чертёж в масштабе','Scale drawing'));
  if(!m)return;
  const panes=el(m.body,'div','','ast-panes'),left=el(panes,'section'),right=el(panes,'section');
  let fileInput,page,qrText,width,pen,scale,layerList=null,source=null,base64=null,ext='',ticket=0,labels=[];
  let gcodeOptions=()=>({});
  const maxW=ed.pageWidth-ed.marginLeft-ed.marginRight,maxH=ed.pageHeight-ed.marginTop-ed.marginBottom;
  if(isQR){
    const box=el(left,'label',T('Адрес или текст','URL or text'),'ast-field');
    qrText=el(box,'textarea');qrText.id='vec-text';qrText.maxLength=1200;qrText.value=existing?.vector.text||'';qrText.placeholder=T('Ссылка, номер или короткая заметка','Link, number or short note');
    const g=el(left,'div','','ast-grid');g.style.marginTop='12px';
    width=input(g,T('Сторона, мм','Side, mm'),existing?.width||32,{min:8,max:Math.min(500,ed.pageHeight,ed.pageWidth),step:'any',id:'vec-width'});
    pen=input(g,T('Толщина пера, мм','Pen width, mm'),existing?.vector.pen||.3,{min:.08,max:1.5,step:.01,id:'vec-pen'});
    el(left,'p',T('Оставьте белое поле вокруг кода. Размер учитывает четыре свободных модуля с каждой стороны.','The size includes a four-module clear border on every side. Keep this area blank.'),'ast-note');
  }else{
    fileInput=input(left,T('DXF, SVG, PDF или G-code до 16 МБ','DXF, SVG, PDF or G-code up to 16 MB'),null,{type:'file',accept:'.dxf,.svg,.pdf,.gcode,.nc,.ngc,.tap',id:'vec-file'});
    const g=el(left,'div','','ast-grid');g.style.marginTop='12px';
    page=input(g,T('Страница PDF','PDF page'),1,{min:1,max:9999,step:1,id:'vec-page'});
    scale=select(g,T('Масштаб','Scale'),[['fit',T('По полям','Fit margins')],['1','1:1'],['0.5','1:2'],['0.2','1:5'],['0.1','1:10'],['0.05','1:20'],['0.02','1:50'],['2','2:1'],['custom',T('Своя ширина','Custom width')]],existing?'custom':'1');
    scale.id='vec-scale';
    width=input(left,T('Ширина на листе, мм','Width on paper, mm'),existing?.width||60,{min:.1,max:2000,step:'any',id:'vec-width'});
    width.readOnly=scale.value!=='custom';
    el(left,'p',T('Используются только линии. Команды из файла на плоттер не передаются. Перед печатью сверьте масштаб и подписи.','Only geometry is imported. Commands from a file never reach the machine. Check dimensions and labels before printing.'),'ast-note');
    const fold=el(left,'details');el(fold,'summary',T('Слои чертежа','Drawing layers'));fold.hidden=true;
    const readLabels=input(left,T('Читать подписи','Read labels'),true,{type:'checkbox',id:'vec-labels'});
    readLabels.onchange=clear;
    const gc=el(left,'div'),mode=select(gc,T('Чтение G-code','G-code interpretation'),[
      ['auto',T('Авто по заголовку','Automatic by header')],
      ['arctic',T('Arctic · уровни Z','Arctic · Z levels')],
      ['z',T('Свои уровни Z','Custom Z levels')],
      ['standard',T('Обычный G-code','Standard G-code')]
    ],'auto');
    mode.id='vec-gcode-mode';
    const levels=el(gc,'div','','ast-grid');
    const level=(key,fallback)=>{
      const n=parseFloat(id('header-val-z-'+key)?.textContent?.replace(',','.'));
      return Number.isFinite(n)?n:fallback;
    };
    const up=input(levels,T('Подъём Z, мм','Lift Z, mm'),level('up',0),{id:'vec-z-up',min:-10000,max:10000,step:'any',required:true});
    const down=input(levels,T('Касание Z, мм','Contact Z, mm'),level('down',5),{id:'vec-z-down',min:-10000,max:10000,step:'any',required:true});
    const orientation=select(gc,T('Направление оси Y','Positive Y direction'),[['auto',T('По режиму','From mode')],['down',T('Вниз','Down')],['up',T('Вверх','Up')]]);
    orientation.id='vec-down';
    const modeHint=el(gc,'p','','ast-note');
    function showFileControls(){
      const suffix=file?.name.split('.').pop().toLowerCase();
      gc.hidden=!['nc','ngc','tap','gcode'].includes(suffix);
      readLabels.parentElement.hidden=!gc.hidden;
      page.parentElement.hidden=suffix!=='pdf';
      scale.parentElement.style.gridColumn=page.parentElement.hidden?'1 / -1':'';
      levels.hidden=!['arctic','z'].includes(mode.value);
      modeHint.textContent={
        auto:T('Для .NC из Arctic без заголовка выберите режим Arctic.','Choose Arctic for a headerless .NC file from Arctic.'),
        arctic:T('Введите уровни из файла. Учитываются нажим и короткие подъёмы. Ось Y по умолчанию направлена вниз.','Use the signed levels from your file. Pressure changes and short lifts are supported. Y defaults to down.'),
        z:T('Оба уровня могут быть отрицательными. Линия начинается при достижении уровня касания.','Both levels may be negative. Ink starts at the contact level.'),
        standard:T('Обычный G-code с осью Y вверх. Заголовок Arctic игнорируется.','Standard G-code with Y up. The Arctic header is ignored.')
      }[mode.value];
    }
    function reparse(){
      showFileControls();
      const next=ticket+1;
      if(file)refresh().catch(e=>{if(ticket===next&&m.d.isConnected)m.message(e.message,true);});
      else clear();
    }
    gcodeOptions=()=>gc.hidden?{}:{
      gcode_mode:mode.value,y_down:({up:false,down:true})[orientation.value],
      ...(levels.hidden?{}:{z_up:number(up),z_down:number(down)})
    };
    mode.onchange=orientation.onchange=reparse;
    for(const field of [up,down]){
      let dirty=false;
      field.oninput=()=>{dirty=true;clear();m.message();};
      field.onchange=field.onblur=()=>{if(dirty){dirty=false;reparse();}};
      field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();field.onchange();}};
    }
    showFileControls();
    layerList=el(fold,'div','','ast-layers');
    fileInput.onchange=()=>{file=fileInput.files[0];base64=null;source=null;page.value=1;page.max=9999;page.disabled=false;labels=[];layerList.replaceChildren();fold.hidden=true;mode.value=orientation.value='auto';reparse();};
  }
  const action=btn(left,isQR?T('Построить QR','Generate QR'):T('Прочитать файл','Read file'),()=>refresh(),'vec-run');
  const view=el(right,'canvas','','ast-plot');view.width=view.height=750;view.ariaLabel=T('Траектории на листе','Paths on the page');
  const detail=input(right,T('Показать крупно','Enlarge artwork'),isQR,{type:'checkbox'});detail.onchange=render;
  const ctx=view.getContext('2d'),desc=el(right,'output','','ast-summary');
  const position=el(right,'div','','ast-grid');
  const x=input(position,T('Слева, мм','Left, mm'),existing?.x??ed.marginLeft,{min:0,max:ed.pageWidth,step:'any',id:'vec-x'});
  const y=input(position,T('Сверху, мм','Top, mm'),existing?.y??ed.marginTop,{min:0,max:ed.pageHeight,step:'any',id:'vec-y'});
  const wrap=input(right,T('Обтекание текстом','Wrap text'),existing?.wrap??true,{type:'checkbox'});
  const background=input(right,T('Только подложка, без печати','Template only, omit from print'),!!existing?.vector?.guide,{type:'checkbox'});
  background.parentElement.hidden=isQR;
  background.onchange=()=>{if(background.checked)wrap.checked=false;wrap.disabled=background.checked;};
  const notes=el(right,'div','','ast-warning');
  const center=btn(right,T('По центру листа','Center on page'),()=>{const {w,h}=dims();x.value=Math.max(0,+((ed.pageWidth-w)/2).toFixed(3));y.value=Math.max(0,+((ed.pageHeight-h)/2).toFixed(3));render();},'vec-center');
  function dims(){
    if(!source)throw Error(T('Сначала постройте предпросмотр.','Create a preview first.'));
    const a=source.width||.1,b=source.height||.1;
    const k=isQR?1:scale.value==='custom'?Number(width.value)/a:scale.value==='fit'?Math.min(maxW/a,maxH/b):Number(scale.value);
    return {w:a*k,h:b*k,k};
  }
  function render(){
    let s=fit(ctx,ed.pageWidth,ed.pageHeight);const left=Number(x.value),top=Number(y.value);
    ctx.strokeStyle='#9ebacc';ctx.lineWidth=1/s;ctx.setLineDash([6/s,4/s]);ctx.strokeRect(ed.marginLeft,ed.marginTop,maxW,maxH);ctx.setLineDash([]);
    center.disabled=!source;apply.disabled=!source;
    if(!source){desc.textContent=T('Здесь появится предпросмотр.','The preview will appear here.');return;}
    const {w,h,k}=dims();if(!isQR&&scale.value!=='custom')width.value=Number(w.toFixed(5));
    const valid=left>=0&&top>=0&&w>0&&h>0&&left+w<=ed.pageWidth+.00001&&top+h<=ed.pageHeight+.00001;
    apply.disabled=!valid;
    if(detail.checked&&w>0&&h>0)s=fit(ctx,w,h);else ctx.translate(left,top);
    ctx.strokeStyle=valid?'#c5dbe5':'#b73a31';ctx.strokeRect(0,0,w,h);
    ctx.scale(k,k);ctx.strokeStyle=valid?'#1a4683':'#b73a31';ctx.lineWidth=isQR?Number(pen.value):Math.max(.22,1/s)/k;
    draw(ctx,source.strokes);
    desc.textContent=mm(w)+' × '+mm(h)+T(' мм',' mm')+' · '+source.strokes.length+T(' штр.',' paths')+(isQR?' · '+mm(source.pitch)+T(' мм/модуль',' mm/module'):'');
    if(source.gcode){
      const method={arctic:'Arctic',z:T('Уровни Z','Z levels'),standard:T('Обычный','Standard')}[source.gcode.mode];
      desc.textContent+=' · '+method+' · '+(source.gcode.y_down?'Y ↓':'Y ↑');
    }
    // The persistent file guidance already explains the inert import and the
    // selected input convention. Keep the warning area for actual omissions.
    const warnings=(source.warnings||[]).slice(source.gcode?.advisories||0);
    notes.textContent=valid?warnings.slice(0,5).join(' '):T('Рисунок выходит за лист. Скорректируйте положение или масштаб.','The drawing exceeds the page. Adjust placement or scale.');
  }
  function clear(){
    ++ticket;source=null;notes.textContent='';render();
  }
  async function refresh(){
    clear();const seq=ticket;
    m.message(T('Подготовка линий…','Preparing lines…'));
    let result;
    if(isQR)result=await api('/api/vector/qr',{text:qrText.value,size:number(width),pen:number(pen)});
    else{
      if(!file)throw Error(T('Выберите файл.','Choose a file.'));
      const data=base64||await dataUrl(file);if(seq!==ticket)return;
      base64=data;ext=file.name.split('.').pop().toLowerCase();
      const layers=labels.length?labels.filter(v=>v.checked).map(v=>v.value):null;
      if(layers&&!layers.length)throw Error(T('Выберите хотя бы один слой.','Choose at least one layer.'));
      result=await api('/api/vector/open',{base64,ext,page:number(page),layers,font_id:ed.fontId,
        lang:document.documentElement.lang,labels:id('vec-labels').checked,...gcodeOptions()});
    }
    if(seq!==ticket||!m.d.isConnected)return;
    source=result;
    if(!isQR){
      page.max=source.pages||1;page.disabled=page.max==='1';
      if(!labels.length&&source.layers?.length){
        layerList.parentNode.hidden=false;
        for(const name of source.layers){
          const c=input(layerList,name,true,{type:'checkbox'});c.value=name;c.onchange=clear;labels.push(c);
        }
      }
    }
    render();m.message(isQR?T('Код построен.','Code ready.'):T('Размер в файле ','Source size ')+mm(result.width)+' × '+mm(result.height)+T(' мм',' mm'));
  }
  const apply=btn(m.footer,existing?T('Сохранить','Save'):T('Вставить на лист','Insert on page'),()=>{
    if(!source)throw Error(T('Обновите предпросмотр.','Refresh the preview.'));
    const {w,h}=dims(),px=number(x),py=number(y);
    if(!(w>0&&h>0&&px+w<=ed.pageWidth+.00001&&py+h<=ed.pageHeight+.00001))throw Error(T('Рисунок выходит за лист.','Drawing outside paper.'));
    let item=existing;
    if(existing)ed.history?.push(T('Изменение графики','Edit artwork'));
    else item=ed.addSketch(source.strokes,w,h,px,py,source.width||.1,source.height||.1,0,0,'#1b4987',1.25,wrap.checked);
    Object.assign(item,{x:px,y:py,width:w,height:h,strokes:source.strokes,orig_width:source.width||.1,orig_height:source.height||.1,wrap:wrap.checked,vector:isQR?{type:'qr',text:qrText.value,pen:number(pen),pitch:source.pitch}:{type:'drawing',guide:background.checked,ext}});
    ed.triggerRecompile();ed.render();window.app.flushAutosave?.();m.d.close();
  },'vec-insert');apply.classList.add('ast-primary');
  if(existing&&!isQR&&window.ArcticPaths?.accepts(existing)){
    btn(m.footer,T('Правка штрихов','Edit paths'),()=>{
      m.d.close();window.ArcticPaths.open(ed,existing);
    },'vec-edit-strokes');
  }
  x.oninput=y.oninput=render;
  if(isQR)qrText.oninput=pen.oninput=width.oninput=clear;
  else{
    scale.onchange=()=>{width.readOnly=scale.value!=='custom';render();};
    width.oninput=render;page.oninput=clear;
  }
  if(existing&&!isQR){
    source={strokes:existing.strokes,width:existing.orig_width,height:existing.orig_height,warnings:[]};
    background.onchange();
  }
  render();
  if(file||existing&&isQR)action.click();
}
window.sheetStudio={pdf,vectors,ocr};
register('pdf',0,'Экспорт PDF','Export PDF','Векторный почерк, разметка, все страницы','Ink, paper guides and all pages',()=>pdf());
register('table',0,'Таблицы и бланки','Tables and forms','Word, Excel, CSV, ODS, PDF или фото','Word, Excel, CSV, ODS, PDF or photo',()=>{
  const ed=currentEditor();window.TableStudio.open(ed,ed.getSelectedTable?.()||null);
});
register('vector',0,'Чертёж в масштабе','Scale drawing','DXF, SVG, векторный PDF или G-code','DXF, SVG, vector PDF or G-code',()=>vectors());
register('qr',0,'QR-код','QR code','Ссылка или текст с учётом толщины пера','Size a code for your pen width',()=>vectors(true));
register('read',0,'Текст с фото или PDF','Text from image or PDF','Местное распознавание OCR и правка','Local OCR and editing',()=>ocr());
register('cut',0,'Картинки для вырезания','Pictures to cut out','Места на листе, номера и метки реза A4','Picture slots, numbers and A4 crop marks',()=>pdf(true));
register('capture',1,'Импорт букв','Import letters','Фото бланка, TTF, OTF, WOFF и SVG','Template photo, TTF, OTF, WOFF and SVG',()=>launchTab('font-creator','font-capture-open'));
register('nodes',1,'Точки и штрихи','Points and strokes','Перемещение, разрез и соединение','Move, split and join strokes',()=>launchTab('font-creator','glyph-nodes-open'));
register('ink',1,'Варианты почерка','Handwriting variations','Смешать почерки, изменить размер групп','Mix fonts and scale character groups',()=>launchTab('editor','ink-studio-open'));
document.addEventListener('drop',ev=>{
  if((window.PERO_EMBEDDED_WRITER?window.parent:window).arcticImport)return;
  const file=ev.dataTransfer?.files?.[0];
  if(!file||!/\.(svg|dxf|gcode|nc|tap|ngc)$/i.test(file.name)||!ev.target.closest('#canvas-viewport'))return;
  ev.preventDefault();ev.stopImmediatePropagation();vectors(false,file);
},true);
})();

