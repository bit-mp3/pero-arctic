/* Arctic Draft. Lettering is page geometry. A separate, explicit action can
   add a new font copy, without changing the handwriting of the document. */
(() => {
  'use strict';
  if (!window.arcticTools || window.PERO_EMBEDDED_WRITER || window.PERO_TEXT_DRAFT) return;
  const {T,el,btn,input,select,number,modal,register,download}=window.arcticTools;
  const mm=n => Number(n.toFixed(3)).toLocaleString(document.documentElement.lang);
  const units=()=>T(' мм',' mm');
  const endpoint='/api/document/technical-letters';
  const blue='#163e70';
  async function request(data,signal) {
    const r=await fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify(data),signal});
    const result=await r.json();
    if(!r.ok||!result.success)throw Error(T(result.error,result.error_en)||T('Проверьте параметры.','Check the settings.'));
    return result;
  }
  function draw(ctx,data) {
    ctx.beginPath();
    for (const stroke of data.strokes) {
      ctx.moveTo(...stroke[0]);
      for (let i=1;i<stroke.length;i++)ctx.lineTo(...stroke[i]);
    }
    ctx.lineJoin=ctx.lineCap='round';
    ctx.stroke();
  }
  function svg(data,weight=.29) {
    const pad=weight/2, width=data.width+weight, height=data.height+weight;
    const paths=data.strokes.map(p=>'M'+p.map(point=>point.join(' ')).join('L')).join('');
    return '<svg xmlns="http://www.w3.org/2000/svg" width="'+width+'mm" height="'+height+'mm" viewBox="'+
      [-pad,-pad,width,height].join(' ')+'"><path fill="none" stroke="'+blue+'" stroke-width="'+weight+
      '" stroke-linecap="round" stroke-linejoin="round" d="'+paths+'"/></svg>';
  }
  function downloadSvg(data,name){
    download(new Blob([svg(data)],{type:'image/svg+xml'}),name+'.svg');
  }
  async function sheet() {
    const m=modal('technical-sheet',T('Пробный лист Arctic Draft','Arctic Draft specimen'));
    if(!m)return;
    m.message(T('Строим образец…','Drawing a specimen…'));
    try {
      const data=await request({action:'sheet'});
      if(!m.d.open)return;
      const proof=el(m.body,'img');
      proof.alt=T('Два начертания, алфавиты, инженерные знаки и пример чертежа с размерами.',
                  'Two styles, alphabets, engineering symbols and a dimensioned plate.');
      const url=URL.createObjectURL(new Blob([svg(data)],{type:'image/svg+xml'}));
      proof.src=url;
      m.d.addEventListener('close',()=>URL.revokeObjectURL(url),{once:true});
      btn(m.footer,T('Скачать SVG','Download SVG'),()=>downloadSvg(data,'Arctic-Draft-sheet'),'technical-save-sheet')
        .classList.add('ast-primary');
      m.message(mm(data.width)+' × '+mm(data.height)+units()+T(' по осям штрихов',' between stroke centres'));
    }catch(error){m.message(error.message,true);}
  }
  function open(){
    const editor=document.querySelector('#main-nav [data-tab="editor"]');
    if(!editor?.classList.contains('active'))editor?.click();
    const ed=window.editor;
    const m=modal('ast-technical',T('Техническая надпись','Technical lettering'));
    if(!m)return;
    const page=ed.activePageIdx;
    const selected=ed.getSelectedSketch?.();
    const prior=selected?.vector?.type==='technical' && selected.page===page ? selected:null;
    const cfg=prior?.vector?.settings||{};
    const layout=el(m.body,'div','','ast-panes');
    const left=el(layout,'section','','tech-form'),right=el(layout,'section','','tech-preview');
    const caption=el(left,'label',T('Текст подписи','Label text'),'ast-field');
    const content=el(caption,'textarea');
    content.id='tech-text';content.rows=2;content.maxLength=1024;content.spellcheck=false;
    content.value=cfg.text??T('Отв. ⌀12 H7','Hole ⌀12 H7');
    const symbols=el(left,'div','','tech-symbols');
    for (const ch of '⌀±°×²³µΩ∠№') {
      const b=el(symbols,'button',ch);b.type='button';
      b.title=T('Вставить ','Insert ')+ch;
      b.addEventListener('mousedown',e=>e.preventDefault());
      b.onclick=()=>{
        if(content.value.length>=content.maxLength && content.selectionStart===content.selectionEnd)return;
        content.setRangeText(ch,content.selectionStart,content.selectionEnd,'end');
        content.focus({preventScroll:true});refresh();
      };
    }
    const styles=el(left,'div','','tech-style');
    const stylesList=[
      [T('Прямой','Upright'),0], [T('Наклонный','Oblique'),15]
    ].map(([label,angle])=>{
      const b=el(styles,'button',label);
      b.type='button';b.id='tech-style-'+angle;
      b.onclick=()=>{slant.value=angle;refresh();};
      return b;
    });
    const grid=el(left,'div','','ast-grid');
    function field(parent,ru,en,value,id,min,max,step='any') {
      return input(parent,T(ru,en),value,{id:'tech-'+id,min,max,step,required:true});
    }
    const height=field(grid,'Высота букв, мм','Cap height, mm',cfg.height??5,'height',1,100);
    const width=field(grid,'Ширина букв, %','Letter width, %',cfg.width_pct??100,'width',50,180);
    const slant=field(grid,'Наклон вправо, °','Right slant, °',cfg.angle??0,'slant',0,30);
    const tracking=field(grid,'Промежуток, %','Letter gap, %',cfg.spacing_pct??16,'spacing',5,75);
    tracking.title=T('В процентах от высоты прописной буквы','Percentage of the capital height');
    const rotation=field(grid,'Поворот, °','Rotation, °',cfg.rotation??0,'rotation',-180,180);
    const align=select(grid,T('Выравнивание','Alignment'),[
      ['left',T('Слева','Left')],['center',T('По центру','Center')],['right',T('Справа','Right')]
    ],cfg.align||'left');
    align.id='tech-align';
    const border=input(left,T('Рамка вокруг подписи','Border around label'),cfg.border===true,{type:'checkbox',id:'tech-border'});
    const library=el(left,'details');
    el(library,'summary',T('Сохранить как почерк','Save as handwriting'));
    el(library,'p',T('В копию войдут все буквы и знаки с выбранной шириной, интервалом и наклоном. Размер основного текста задаётся на вкладке «Главная».',
                    'The copy includes all letters and symbols with your current width, spacing and slant. Set the text size on Home.'));
    const options=el(library,'div','','ast-row');
    async function saveFont(add) {
      const fontData={action:'font',width_pct:number(width),angle:number(slant),spacing_pct:number(tracking)};
      const {font}=await request(fontData);
      if(!m.d.open)return;
      if(!add) {
        download(new Blob([JSON.stringify(font)],{type:'application/json'}),'Arctic-Draft.json');
        return;
      }
      const current=new Set(Array.from(document.querySelectorAll('#font-select option'),o=>o.textContent));
      let n=2,name=font.name;
      while(current.has(name))name=font.name+' ('+(n++)+')';
      font.id='draft_'+crypto.randomUUID().replaceAll('-','');
      font.name=name;
      await window.documentTools.api('/api/fonts/save',font);
      await window.app.refreshFontList();
      if(window.fontManager?.fonts)window.fontManager.fonts[font.id]=font;
      await window.fontManager?.refreshFontList?.();
      await window.fontBuilder?.loadAvailableBaseFonts?.(false);
      m.message(T('В списке почерков появился ','Added to handwriting styles, ')+font.name+'.');
    }
    btn(options,T('В галерею','Add to gallery'),()=>saveFont(true),'tech-add-font');
    btn(options,T('Скачать JSON','Download JSON'),()=>saveFont(false),'tech-save-font');

    const nav=el(right,'div','','tech-style');
    const detail=el(nav,'button',T('Крупно','Detail'));
    const onPage=el(nav,'button',T('На листе','On page'));
    detail.type=onPage.type='button';detail.id='tech-detail';onPage.id='tech-page';
    const view=el(right,'canvas','','ast-plot');
    view.id='tech-proof';view.width=960;view.height=600;
    const summary=el(right,'output','','ast-summary');summary.setAttribute('aria-live','polite');
    const note=el(right,'p','','tech-hint');
    const pos=el(right,'div','','ast-grid');
    const x=field(pos,'Слева, мм','From left, mm',prior?.x??ed.marginLeft,'x',0,ed.pageWidth);
    const y=field(pos,'Сверху, мм','From top, mm',prior?.y??ed.marginTop,'y',0,ed.pageHeight);
    const wrap=input(right,T('Обтекание текстом','Wrap body text'),prior?.wrap??false,{type:'checkbox',id:'tech-wrap'});
    const actions=el(right,'div','','ast-row');
    const center=btn(actions,T('По центру листа','Center on page'),()=>move(ed.pageWidth/2,ed.pageHeight/2),'tech-center');
    const save=btn(actions,T('Скачать SVG','Download SVG'),()=>downloadSvg(geometry,'Arctic-Draft-label'),'tech-svg');
    if(prior)el(right,'p',T('Высота запомнена при создании надписи. Здесь можно заново задать её в миллиметрах.',
                            'The saved height is the one used to create the label. Set the exact height here.'),'ast-note');
    let geometry=null,full=false,revision=0,timer,controller,origin;
    const test=btn(m.footer,T('Пробный лист','Specimen'),sheet,'tech-sheet');
    test.title=T('Оба начертания и образец чертежа','Both styles and a sample drawing');
    const copy=prior?btn(m.footer,T('Как копию','As copy'),()=>commit(false),'tech-copy'):null;
    const apply=btn(m.footer,prior?T('Сохранить','Save'):T('На лист','Insert on page'),()=>commit(!!prior),'tech-apply');
    apply.classList.add('ast-primary');
    function valid() {
      return geometry && !geometry.missing.length && x.checkValidity() && y.checkValidity() &&
        x.valueAsNumber+geometry.width<=ed.pageWidth+.0001 && y.valueAsNumber+geometry.height<=ed.pageHeight+.0001;
    }
    function commit(edit){
      if(!valid()||ed.activePageIdx!==page || (edit && !ed.sketches.includes(prior)))
        throw Error(T('Проверьте положение надписи на текущем листе.','Check placement on the current page.'));
      const {strokes,width:w,height:h,settings}=geometry;
      const px=number(x),py=number(y);
      const vector={type:'technical',settings};
      if(edit) {
        ed.history?.push(T('Изменение надписи','Edit label'));
        Object.assign(prior,{x:px,y:py,width:w,height:h,strokes,orig_width:w,orig_height:h,
          min_x:0,min_y:0,vector,wrap:wrap.checked});
      }else {
        const obj=ed.addSketch(strokes,w,h,px,py,w,h,0,0,blue,1.25,wrap.checked);
        obj.vector=vector;
      }
      ed.triggerRecompile();ed.render();window.app.flushAutosave?.();m.d.close();
    }
    function move(cx,cy){
      if(!geometry)return;
      x.value=Math.max(0,Math.min(ed.pageWidth-geometry.width,cx-geometry.width/2)).toFixed(4);
      y.value=Math.max(0,Math.min(ed.pageHeight-geometry.height,cy-geometry.height/2)).toFixed(4);
      full=true;render();
    }
    function render() {
      detail.setAttribute('aria-pressed',String(!full));
      onPage.setAttribute('aria-pressed',String(full));
      view.classList.toggle('is-paper',full);
      view.setAttribute('aria-label',full?T('Положение надписи на листе','Label position on the page'):
                                           T('Траектории надписи','Lettering paths'));
      view.height=full?820:545;
      const ctx=view.getContext('2d');
      ctx.fillStyle=full?'#e1e9f1':'#fbfdff';ctx.fillRect(0,0,view.width,view.height);
      const ready=!!valid();
      center.disabled=!geometry;save.disabled=!geometry||!!geometry.missing.length;
      if(copy)copy.disabled=!ready;
      apply.disabled=!ready;
      if(!geometry){summary.textContent=note.textContent='';return;}
      const {width:w,height:h,strokes,missing}=geometry;
      const pw=full?ed.pageWidth:w, ph=full?ed.pageHeight:h;
      const pad=full?24:55;
      const scale=Math.min((view.width-2*pad)/pw,(view.height-2*pad)/ph);
      const left=(view.width-pw*scale)/2,top=(view.height-ph*scale)/2;
      origin={left,top,scale};
      ctx.translate(left,top);ctx.scale(scale,scale);
      if(full) {
        const r=ed.showRuler?ed.rulerSize:0;
        ctx.fillStyle='#fff';ctx.fillRect(0,0,pw,ph);
        if(ed.canvas.width>r && ed.canvas.height>r){
          ctx.globalAlpha=.55;
          ctx.drawImage(ed.canvas,r,r,ed.canvas.width-r,ed.canvas.height-r,0,0,pw,ph);
          ctx.globalAlpha=1;
        }
        ctx.translate(Number(x.value),Number(y.value));
        ctx.strokeStyle=ready?'#3b85ac':'#a13329';
        ctx.lineWidth=1.6/scale;ctx.setLineDash([6/scale,5/scale]);ctx.strokeRect(0,0,w,h);ctx.setLineDash([]);
      }else{
        ctx.strokeStyle='#c9d8e8';ctx.lineWidth=2/scale;ctx.setLineDash([8/scale,6/scale]);
        ctx.strokeRect(0,0,w,h);ctx.setLineDash([]);
      }
      ctx.lineWidth=full?Math.max(.22,2.4/scale):Math.max(3,Math.min(11,scale*.23))/scale;
      ctx.strokeStyle=ready?blue:'#a13329';draw(ctx,geometry);
      summary.textContent=mm(w)+' × '+mm(h)+units()+' · '+strokes.length+T(' штр.',' strokes');
      note.textContent=full?T('Щёлкните на листе, чтобы поставить центр надписи. Можно задать координаты вручную.',
                          'Click the page to position the centre, or enter coordinates below.'):
                        T('Высота задаётся по заглавной букве. Размер блока включает рамку и выступающие части.',
                          'Height is measured on a capital letter. Block dimensions include overhangs and the border.');
      if(missing.length)m.message(T('Не хватает знаков ','Unsupported characters ')+missing.slice(0,20).join(' '),true);
      else if(!ready)m.message(T('Надпись выходит за лист. Проверьте размер и координаты.',
                                   'The label extends beyond the page. Check its size and position.'),true);
      else m.message(T('Лист ','Page ')+(page+1));
    }
    function refresh(){
      clearTimeout(timer);controller?.abort();
      const key=++revision;
      geometry=null;render();
      stylesList[0].setAttribute('aria-pressed',String(slant.valueAsNumber===0));
      stylesList[1].setAttribute('aria-pressed',String(slant.valueAsNumber>0));
      if(!content.value.trim()){m.message(T('Введите текст подписи.','Enter a label.'));return;}
      if(![height,width,slant,tracking,rotation].every(e=>e.checkValidity())){
        m.message(T('Проверьте числовые поля.','Check the numeric fields.'),true);return;
      }
      const data={text:content.value,width_pct:number(width),height:number(height),angle:number(slant),
        rotation:number(rotation),spacing_pct:number(tracking),border:border.checked,align:align.value};
      m.message(T('Строим надпись…','Drawing the label…'));
      timer=setTimeout(async()=>{
        controller=new AbortController();
        try {
          const result=await request(data,controller.signal);
          if(key!==revision||!m.d.open)return;
          geometry=result;render();
        }catch(error){
          if(key===revision&&m.d.open&&error.name!=='AbortError')m.message(error.message,true);
        }
      },95);
    }
    view.onclick=event=>{
      if(!full||!geometry||!origin)return;
      const b=view.getBoundingClientRect();
      move(((event.clientX-b.left)*view.width/b.width-origin.left)/origin.scale,
           ((event.clientY-b.top)*view.height/b.height-origin.top)/origin.scale);
    };
    left.addEventListener('input',refresh);
    x.oninput=y.oninput=render;
    detail.onclick=()=>{full=false;render();};
    onPage.onclick=()=>{full=true;render();};
    m.d.addEventListener('close',()=>{clearTimeout(timer);controller?.abort();},{once:true});
    content.focus();content.select();refresh();
  }
  register('lettering',1,'Техническая надпись','Technical lettering',
    'Arctic Draft, прямой и наклонный шрифт, подписи на чертеже',
    'Arctic Draft, upright and oblique letters, drawing labels',open);
  window.technicalLetters={open,sheet};
})();
