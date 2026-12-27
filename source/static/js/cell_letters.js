/* A local, editable vector block. Never changes the sheet, font or body text. */
(() => {
  'use strict';
  if (!window.arcticTools || window.PERO_EMBEDDED_WRITER || window.PERO_TEXT_DRAFT) return;
  const {T,el,btn,input,select,number,modal,register}=window.arcticTools;
  const round=n=>Number(n.toFixed(3));
  const mm=n=>round(n).toLocaleString(document.documentElement.lang)+T(' мм',' mm');
  const ink='#163e70';
  const samples=()=>[
    T('Аа Аа Аа Аа\nБб Бб Бб Бб\nВв Вв Вв Вв','Aa Aa Aa Aa\nBb Bb Bb Bb\nCc Cc Cc Cc'),
    'AK-024 / B-16.05\nXY-007 / 5.6 A\nK5   24 V   +12°'
  ];
  function crossesFold(ed,left,width) {
    return ed.pagePreset==='NOTEBOOK_DOUBLE' && left<ed.pageWidth/2+8 && left+width>ed.pageWidth/2-8;
  }
  function occupied(ed,page,ignore,x,y,w,h){
    return ed.sketches.some(s=>s!==ignore&&s.page===page&&s.vector?.type==='cell-letters'&&
      x<s.x+s.width-.0001&&y<s.y+s.height-.0001&&x+w>s.x+.0001&&y+h>s.y+.0001);
  }
  function snap(ed,sk) {
    const step=sk.vector?.settings?.step;
    if(!Number.isFinite(step)||step<1||step>50)return;
    const cell=(at,room)=>round(step*Math.max(0,Math.min(Math.floor((room+.0001)/step),Math.round(at/step))));
    const x=cell(sk.x,ed.pageWidth-sk.width),y=cell(sk.y,ed.pageHeight-sk.height);
    if(crossesFold(ed,x,sk.width)||occupied(ed,sk.page,sk,x,y,sk.width,sk.height)) {
      sk.x=ed.sketchStartX;sk.y=ed.sketchStartY;
    }else{
      sk.x=x;sk.y=y;
    }
  }
  function open(ed=window.editor,drawing) {
    const tab=document.querySelector('#main-nav [data-tab="editor"]');
    if(!tab?.classList.contains('active'))tab?.click();
    const m=modal('ast-cell-block',T('Письмо по клеткам','Cell lettering'));
    if(!m)return;
    const page=ed.activePageIdx;
    const selected=drawing||ed.getSelectedSketch?.();
    const prior=selected?.vector?.type==='cell-letters' && selected.page===page ? selected:null;
    const cfg=prior?.vector?.settings||{};
    const squared=ed.gridType==='squared',gridStep=Number(ed.gridSettings?.cellMm)||5;
    const initial=cfg.step??(squared?gridStep:5);
    const layout=el(m.body,'div','','ast-panes');
    const form=el(layout,'section','','cl-form'),preview=el(layout,'section','','cl-view');
    const caption=el(form,'label',T('Текст блока','Block text'),'ast-field');
    const text=el(caption,'textarea');
    text.id='cl-text';text.rows=3;text.maxLength=2048;text.spellcheck=false;text.wrap='off';
    const selection=ed.selectionStart!=null&&ed.selectionEnd!=null?ed.text.slice(ed.selectionStart,ed.selectionEnd):'';
    text.value=cfg.text??(selection.trim()&&selection.length<=2048?selection:samples()[0]);
    const examples=el(form,'div','','cl-examples');
    el(examples,'span',T('Примеры','Samples'));
    btn(examples,T('Прописи','Practice'),()=>sample(0),'cl-practice');
    btn(examples,T('Коды','Codes'),()=>sample(1),'cl-codes');
    const styles=[
      ['draft',T('Arctic Draft, прямой','Arctic Draft, upright')],
      ['slant',T('Arctic Draft, наклонный','Arctic Draft, oblique')]
    ];
    const hands=Array.from(document.querySelectorAll('#font-select option'),o=>o.value?
      ['hand:'+o.value,T('Почерк ','Handwriting ')+o.textContent]:null).filter(Boolean);
    const current='hand:'+ed.fontId;
    if(!hands.some(([id])=>id===current))hands.unshift([current,T('Текущий почерк','Current handwriting')]);
    const chosen=cfg.kind&&cfg.kind!=='hand'?cfg.kind:'hand:'+(cfg.font_id||ed.fontId);
    if(chosen.startsWith('hand:')&&!hands.some(([id])=>id===chosen))hands.push([chosen,T('Почерк недоступен','Unavailable handwriting')]);
    const face=select(form,T('Начертание','Lettering style'),hands.concat(styles),chosen);
    face.id='cl-font';
    const grid=el(form,'div','','ast-grid');
    function field(container,id,ru,en,value,min,max,step=1){
      return input(container,T(ru,en),value,{min,max,step,id:'cl-'+id,required:true});
    }
    const density=select(grid,T('Знаков в клетке','Characters per cell'),[
      ['1',T('Один','One')],['2',T('Два','Two')]
    ],String(cfg.density??1));
    density.id='cl-density';
    const stride=select(grid,T('Писать','Write on'),[
      ['1',T('В каждой строке','Every row')],['2',T('Через строку','Every other row')]
    ],String(cfg.stride??(squared&&ed.gridSettings?.rowStride===2?2:1)));
    stride.id='cl-stride';
    const pitch=field(grid,'step','Клетка, мм','Cell side, mm',initial,1,50,.001);
    const columns=field(grid,'columns','Клеток в строке','Cells per row',cfg.columns??12,1,512);
    const fill=field(grid,'fill','Высота букв, %','Cap height, %',cfg.fill??68,20,90);
    fill.title=T('От стороны клетки. Широкие знаки уменьшаются до границ своего места.',
                 'Percentage of cell size. Wide characters shrink to fit their slot.');
    const reset=btn(grid,T('Шаг листа ','Page grid ')+mm(gridStep),()=>{
      pitch.value=gridStep;stride.value=ed.gridSettings?.rowStride===2?'2':'1';refresh();
    },'cl-page-step');
    reset.hidden=!squared;
    const printGrid=input(form,T('Напечатать сетку','Print grid lines'),cfg.grid===true,{type:'checkbox',id:'cl-grid'});
    el(form,'p',T('Без соединений. Формулы печатаются как текст. Пробел занимает одно место, табуляция четыре.',
      'Letters are separate. Formulas print as text. A space takes one slot, a tab takes four.'),'cl-hint');
    const nav=el(preview,'div','','cl-tabs');
    const detail=el(nav,'button',T('Крупно','Detail'));
    const paper=el(nav,'button',T('На листе','On page'));
    detail.type=paper.type='button';detail.id='cl-detail';paper.id='cl-page';
    const view=el(preview,'canvas','','ast-plot');
    view.id='cl-proof';view.width=960;view.height=600;view.setAttribute('role','img');
    const summary=el(preview,'output','','ast-summary');summary.setAttribute('aria-live','polite');
    const note=el(preview,'p','','cl-hint');
    const pos=el(preview,'div','','ast-grid');
    const start=(prior,margin)=>1+(prior==null?Math.ceil(margin/initial):Math.round(prior/initial));
    const x=field(pos,'x','Первый столбец','First column',start(prior?.x,ed.marginLeft),1,10000);
    const first=!page&&!prior&&squared&&ed.gridSettings?.writeOnLines&&window.arcticOrigin?.rule(ed.gridSettings.firstRule)
      ?ed.gridSettings.firstRule:start(prior?.y,ed.marginTop);
    const y=field(pos,'y','Первая строка','First row',first,1,10000);
    const wrap=input(preview,T('Обтекание текстом','Wrap body text'),prior?.wrap??true,{type:'checkbox',id:'cl-wrap'});
    const info=el(preview,'p','','ast-note');
    const copy=prior?btn(m.footer,T('Как копию','As copy'),()=>commit(false),'cl-copy'):null;
    const apply=btn(m.footer,prior?T('Сохранить','Save'):T('На лист','Insert on page'),()=>commit(!!prior),'cl-apply');
    apply.classList.add('ast-primary');
    let data=null,full=false,revision=0,timer,controller,origin;
    const coord=(axis)=>round((axis.valueAsNumber-1)*data.settings.step);
    function sample(index) {
      text.value=samples()[index];face.value=index?'draft':current;
      stride.value=index?'1':'2';density.value=index?'2':'1';
      columns.value=index?8:12;fill.value=68;refresh();
    }
    function problem(asCopy=false) {
      if(!data)return '';
      if(data.missing.length){
        const names=data.missing.slice(0,12).map(ch=>/[\p{C}\p{M}]/u.test(ch)?
          'U+'+ch.codePointAt(0).toString(16).toUpperCase().padStart(4,'0'):ch);
        return T('Нет знаков в почерке. ','Missing characters. ')+names.join(' ');
      }
      if(!x.checkValidity()||!y.checkValidity())return T('Укажите столбец и строку от 1.','Enter a column and row starting at 1.');
      const left=coord(x),top=coord(y),right=left+data.width,bottom=top+data.height;
      if(right>ed.pageWidth+.0001||bottom>ed.pageHeight+.0001)
        return T('Блок выходит за лист. Измените размер или положение.','Block exceeds page bounds. Adjust size or position.');
      if(crossesFold(ed,left,data.width))
        return T('Блок попал на сгиб. Выберите другую начальную клетку.','Block overlaps the fold. Choose another starting cell.');
      if(occupied(ed,page,asCopy?null:prior,left,top,data.width,data.height))
        return T('Здесь уже есть блок. Выберите другую клетку.','This area is occupied. Choose another cell.');
      return '';
    }
    function commit(edit){
      if(!data || problem(!edit) || ed.activePageIdx!==page || (edit && !ed.sketches.includes(prior)))
        throw Error(T('Проверьте положение блока на текущем листе.','Check placement on the current page.'));
      const {strokes,width:w,height:h,settings}=data;
      const vector={type:'cell-letters',settings},px=coord(x),py=coord(y);
      if(edit) {
        ed.history?.push(T('Изменение блока по клеткам','Edit cell lettering'));
        Object.assign(prior,{x:px,y:py,width:w,height:h,strokes,orig_width:w,orig_height:h,
          min_x:0,min_y:0,vector,wrap:wrap.checked});
      }else {
        const obj=ed.addSketch(strokes,w,h,px,py,w,h,0,0,ink,1.25,wrap.checked);
        obj.vector=vector;
      }
      ed.triggerRecompile();ed.render();window.app.flushAutosave?.();m.d.close();
    }
    function draw(ctx,scale,error) {
      const {settings:s,rows,strokes,width:w,height:h,gaps}=data;
      const slot=s.step/s.density;
      ctx.beginPath();
      for(let c=0;c<=s.columns;c++){ctx.moveTo(c*s.step,0);ctx.lineTo(c*s.step,h);}
      for(let r=0;r<=rows;r++){ctx.moveTo(0,r*s.step);ctx.lineTo(w,r*s.step);}
      ctx.lineWidth=1.8/scale;ctx.strokeStyle='#98b9d1';ctx.stroke();
      if(s.density===2&&!full){
        ctx.beginPath();
        for(let c=0;c<s.columns;c++){ctx.moveTo(c*s.step+slot,0);ctx.lineTo(c*s.step+slot,h);}
        ctx.setLineDash([5/scale,7/scale]);ctx.strokeStyle='#aec2d3';ctx.stroke();ctx.setLineDash([]);
      }
      ctx.fillStyle='#ffcbcb';
      for(const [col,row] of gaps)ctx.fillRect(col*slot,row*s.step,slot,s.step);
      ctx.beginPath();
      for(const path of strokes) {
        ctx.moveTo(...path[0]);
        for(let i=1;i<path.length;i++)ctx.lineTo(...path[i]);
      }
      ctx.strokeStyle=ink;ctx.lineWidth=Math.max(1.7/scale,Math.min(.24,slot*.085));
      ctx.lineCap=ctx.lineJoin='round';ctx.stroke();
      if(full||error) {
        ctx.lineWidth=2/scale;ctx.strokeStyle=error?'#a13430':'#006e60';
        ctx.setLineDash([8/scale,6/scale]);ctx.strokeRect(0,0,w,h);
      }
    }
    function render() {
      detail.setAttribute('aria-pressed',String(!full));paper.setAttribute('aria-pressed',String(full));
      view.classList.toggle('is-paper',full);
      const ctx=view.getContext('2d');ctx.resetTransform();ctx.setLineDash([]);
      ctx.fillStyle=full?'#e1e9f1':'#fbfdff';ctx.fillRect(0,0,view.width,view.height);
      const error=problem();
      apply.disabled=!data||!!error;
      if(copy)copy.disabled=!data||!!problem(true);
      if(!data){
        note.textContent=summary.textContent=info.textContent='';
        view.setAttribute('aria-label',T('Предпросмотр блока','Block preview'));
        return;
      }
      const {settings:s,rows,width:w,height:h,drawn}=data;
      const px=coord(x)||0,py=coord(y)||0;
      const pw=full?ed.pageWidth:w,ph=full?ed.pageHeight:h;
      const scale=Math.min((view.width-62)/pw,(view.height-62)/ph);
      const left=(view.width-pw*scale)/2,top=(view.height-ph*scale)/2;
      origin={left,top,scale};
      ctx.translate(left,top);ctx.scale(scale,scale);
      if(full){
        ctx.fillStyle='#fff';ctx.fillRect(0,0,pw,ph);
        const r=ed.showRuler?ed.rulerSize:0;
        if(ed.canvas.width>r&&ed.canvas.height>r){
          ctx.globalAlpha=.4;ctx.drawImage(ed.canvas,r,r,ed.canvas.width-r,ed.canvas.height-r,0,0,pw,ph);ctx.globalAlpha=1;
        }
        ctx.translate(px,py);
        ctx.fillStyle='#fff';ctx.fillRect(0,0,w,h);
      }
      draw(ctx,scale,error);
      summary.textContent=s.columns+' × '+rows+T(' клеток',' cells')+' · '+mm(w)+' × '+mm(h);
      view.setAttribute('aria-label',summary.textContent+' · '+drawn+T(' зн.',' characters'));
      note.textContent=full?T('Нажмите на лист, чтобы выбрать верхнюю левую клетку блока.',
                              'Click the page to set the top left cell of the block.'):
        T('Высота прописных до ','Cap height up to ')+mm(s.step*s.fill/100)+'. '+
        (s.grid?T('Тёмная сетка печатается с буквами.','The dark grid prints with the letters.'):
                T('Светлая сетка видна только здесь.','The pale grid is only a preview.'));
      info.textContent=T('Отсчёт от края листа. Слева ','Measured from paper edges. Left ')+mm(px)+T(', сверху ', ', top ')+mm(py)+'. '+
        (squared&&Math.abs(s.step-gridStep)>.0005?
          T('Шаг отличается от клетки листа.','Cell size differs from the page grid.'):
          T('Чтобы изменить блок, дважды нажмите на него.','Double-click the block to edit it.'));
      if(prior&&copy.disabled&&!error)copy.title=T('Для копии укажите другое место.','Place the copy in another cell.');
      else if(copy)copy.title='';
      m.message(error||T('Лист ','Page ')+(page+1)+' · '+T('Знаков ','Characters ')+drawn,!!error);
    }
    function refresh(){
      clearTimeout(timer);controller?.abort();
      const key=++revision;
      data=null;render();
      if(!text.value.trim()){m.message(T('Введите текст.','Enter text.'));return;}
      if(text.value.length>2048||![pitch,columns,fill].every(e=>e.checkValidity())){
        m.message(T('Проверьте параметры. До 2048 знаков.','Check the settings. Limit 2048 characters.'),true);return;
      }
      const hand=face.value.startsWith('hand:');
      const body={text:text.value,kind:hand?'hand':face.value,font_id:hand?face.value.slice(5):'',
        cycle:cfg.cycle??((ed.realism.variant_cycle??0)&0x7fffffff),seed:cfg.seed??((ed.realism.layout_seed??1777)>>>0),
        step:number(pitch),columns:number(columns),fill:number(fill),
        density:Number(density.value),stride:Number(stride.value),grid:printGrid.checked};
      m.message(T('Готовим образец…','Preparing a sample…'));
      timer=setTimeout(async()=>{
        controller=new AbortController();
        try {
          const r=await fetch('/api/document/cell-letters',{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify(body),signal:controller.signal});
          const result=await r.json();
          if(key!==revision||!m.d.open)return;
          if(!r.ok||!result.success)throw Error(T(result.error,result.error_en)||T('Проверьте параметры.','Check the settings.'));
          data=result;render();
        }catch(error){
          if(key===revision&&m.d.open&&error.name!=='AbortError')m.message(error.message,true);
        }
      },85);
    }
    form.addEventListener('input',refresh);
    x.oninput=y.oninput=render;
    detail.onclick=()=>{full=false;render();};paper.onclick=()=>{full=true;render();};
    view.onclick=event=>{
      if(!full||!data||!origin)return;
      const rect=view.getBoundingClientRect(),size=origin.scale*data.settings.step;
      x.value=Math.max(1,1+Math.floor(((event.clientX-rect.left)*view.width/rect.width-origin.left)/size));
      y.value=Math.max(1,1+Math.floor(((event.clientY-rect.top)*view.height/rect.height-origin.top)/size));
      render();
    };
    m.d.addEventListener('close',()=>{clearTimeout(timer);controller?.abort();},{once:true});
    text.focus();text.select();refresh();
  }
  register('cells',1,'Письмо по клеткам','Cell lettering',
    'Один или два знака в клетке, прописи и коды','One or two characters per cell, handwriting practice and codes',()=>open());
  window.ArcticCells={open,snap};
})();
