/* Sheet measurements live only in the controller session. No motion on open or apply. */
(() => {
  const button = document.getElementById('precision-open');
  const T = (ru,en) => document.documentElement.lang === 'en' ? en : ru;
  const labels = () => [T('Сетка','Grid'),T('Высота бумаги','Paper height'),T('Ручка и люфт','Pen and backlash')];
  const mm = n => Number(n.toFixed(3)).toLocaleString(document.documentElement.lang) + T(' мм',' mm');
  const el = (parent,tag,text='',cls='') => {
    const node=document.createElement(tag);node.className=cls;node.textContent=text;parent.append(node);return node;
  };
  function field(parent,name,value,min,max,step=1){
    const l=el(parent,'label',name), input=el(l,'input');
    Object.assign(input,{type:'number',min,max,step,value,required:true});
    return input;
  }
  async function open(){
    const t=window.documentTools, ed=window.editor, vis=window.visualizer;
    if(!t||!window.writeOnLinesReady||!vis)return;
    if(vis.isStreaming||vis._startingPrint||vis._stoppingPrint){
      alert(T('Сначала завершите печать.','Finish printing first.'));return;
    }
    const link=vis.link;
    const {d,body,footer,error}=t.dialog(T('Калибровка тетради и пера','Paper and pen calibration'));
    d.id='precision-dialog';d.classList.add('paper-tools-dialog');
    d.setAttribute('translate','no');error.setAttribute('role','alert');
    d.setAttribute('aria-labelledby','precision-title');
    d.querySelector('header strong').id='precision-title';
    d.querySelector('header button').ariaLabel=T('Закрыть','Close');
    d.addEventListener('close',()=>button.focus());
    const nav=el(body,'nav','','pc-nav'), panel=el(body,'section','','pc-panel');
    body.before(nav);
    nav.setAttribute('aria-label',T('Калибровка','Calibration'));
    panel.after(error);
    const status=el(footer,'span','','pc-status');status.setAttribute('role','status');
    t.button(footer,'',T('Готово','Done'),()=>d.close());
    const heightDraft=[];
    let state, busy=false, tab=0, followDraft;
    const api=(args)=>t.api('/api/paper-skew',args);
    function render(){
      const items=labels();
      Array.from(nav.children).forEach((n,i)=>n.setAttribute('aria-pressed',String(tab===i)));
      status.textContent=[state.grid?T('Сетка включена','Grid active'):state.second?T('Поворот включён','Rotation active'):'',
        state.surface?T('Карта включена','Map active'):''].filter(Boolean).join(' · ') ||
        T('Без поправок','No corrections');
      panel.replaceChildren();
      if(tab===0)grid();
      else if(tab===1)height();
      else window.renderPenTrials(panel);
    }
    async function run(fn){
      if(busy)return;
      error.hidden=true;busy=true;
      try{await fn();}
      catch(e){error.hidden=false;error.textContent=window.peroT?.(e.message)||e.message;error.scrollIntoView({block:'nearest'});}
      finally{busy=false;}
    }
    function act(parent,id,name,fn,primary=false){
      const b=el(parent,'button',name,'btn '+(primary?'btn-primary':'btn-secondary'));
      b.type='button'; if(id)b.id=id;
      b.onclick=()=>run(async()=>{b.disabled=true;try{await fn();}finally{b.disabled=false;}});return b;
    }
    async function change(action,data={},after=null){
      state=await api({action,revision:state.revision,...data});
      after?.();
      render();
      ed.triggerRecompile();await ed.flushCompilation();
    }
    const gridDraft={pitch:ed.gridSettings.cellMm,cols:20,rows:20,step:5,stride:ed.gridSettings.rowStride||1};
    function grid(){
      const pane=el(panel,'div','','pc-panes'), left=el(pane,'section'), right=el(pane,'section');
      const p=state.points;
      el(left,'h3',T('Совместите сетку с бумагой','Match the paper grid'));
      const note=el(left,'p',T('Выберите прямоугольник по клеткам. Считайте промежутки между линиями. Для центра удобнее чётные числа.','Choose a rectangle. Count spaces between grid lines. Even counts make the centre easier to locate.'));
      const fields=el(left,'div','','pc-fields');
      const entries=[['pitch',T('Клетка, мм','Cell, mm'),1,50,.01],['cols',T('По ширине','Across'),2,500,1],['rows',T('По высоте','Down'),2,500,1]];
      const inputs=entries.map(([key,name,min,max,step])=>{
        const input=field(fields,name,gridDraft[key],min,max,step);
        input.id='pc-'+key;
        input.oninput=()=>{gridDraft[key]=input.valueAsNumber; draw();};return input;
      });
      const fig=el(left,'div','','pc-paper'), dim=el(left,'div','','pc-dim');
      const names=[T('Слева сверху','Top left'),T('Справа сверху','Top right'),T('Слева снизу','Bottom left'),T('Справа снизу','Bottom right'),T('Центр','Centre')];
      const letters='ABCDE';
      function draw(){
        fig.replaceChildren();
        const {pitch,cols,rows}=gridDraft;
        fig.style.aspectRatio=String(Math.max(.6,Math.min(3,cols/rows)) || 1);
        fig.style.backgroundSize=(100/Math.min(50,cols))+'% '+(100/Math.min(50,rows))+'%';
        ['0,0','100,0','0,100','100,100','50,50'].forEach((str,i)=>{
          const dot=el(fig,'span',letters[i],i<p.length?'done':i===p.length?'current':'');
          const [x,y]=str.split(',');Object.assign(dot.style,{left:x+'%',top:y+'%'});dot.title=names[i];
        });
        dim.textContent=inputs.every(i=>i.validity.valid)?mm(pitch*cols)+' × '+mm(pitch*rows):T('Проверьте размеры','Check dimensions');
      }
      draw();
      const stride=el(left,'label','','pc-check'),check=el(stride,'input');check.type='checkbox';check.checked=gridDraft.stride===2;
      check.onchange=()=>gridDraft.stride=check.checked?2:1;
      el(stride,'span',T('Писать через строку','Write on alternate lines'));
      el(right,'h3',p.length===5?T('Проверьте измерения','Review measurements'):letters[p.length]+' · '+names[p.length]);
      const connected=!!window.app.isConnected;
      const start=window.arcticOrigin;
      if(start){
        const label=start.options().find(([key])=>key===start.current())?.[1];
        el(right,'p',T('Под ручкой при старте · ','Pen starts at · ')+label+' '+start.explain(start.current()),'pc-note');
      }
      el(right,'p',connected?T('Сначала задайте ноль. Ведите поднятую ручку кнопками по точкам A, B, C, D и E. Перед печатью вернитесь к нулю, не меняя его.',
        'Set zero first. Jog with the pen up to A, B, C, D and E. Return to zero before printing without resetting it.'):
        T('Плоттер отключён. Схему можно проверить сейчас. Для замера подключите плоттер, задайте ноль и поднимите ручку.','Offline preview. Connect your plotter, set zero and raise the pen before measuring.'),'pc-note');
      const stepLabel=el(right,'label',T('Шаг','Jog step'),'pc-step'), step=el(stepLabel,'select');
      for(const value of [.1,1,5,10])step.add(new Option(mm(value),value));
      step.value=gridDraft.step;step.onchange=()=>gridDraft.step=Number(step.value);
      const arrows=el(right,'div','','pc-arrows');
      for(const [text,x,y] of [['X −',-1,0],['X +',1,0],['Y −',0,-1],['Y +',0,1]]){
        act(arrows,'',text,()=>t.api('/api/paper-skew/jog',{dx:x*gridDraft.step,dy:y*gridDraft.step,link})).disabled=!connected;
      }
      const result=el(right,'div','','pc-readings');
      p.forEach(([x,y],i)=>el(result,'span',letters[i]+'   '+mm(x)+' / '+mm(y)));
      if(state.grid){
        const g=state.grid;
        el(right,'p','X '+mm(g.dx)+' · Y '+mm(g.dy)+' · '+g.angle.toFixed(2)+'° · '+T('Ошибка центра ','Centre error ')+mm(g.error),'pc-note');
      }
      const actions=el(right,'div','','pc-actions');
      if(p.length<5)act(actions,'pc-record',T('Запомнить ','Record ')+letters[p.length],()=>change('point',{index:p.length}),true).disabled=!connected;
      else act(actions,'pc-apply',T('Применить сетку','Apply grid'),async()=>{
        if(!inputs.every(i=>i.reportValidity()))return;
        if(ed.gridSettings.gridOrigin&&ed.gridSettings.gridOrigin.pitch!==gridDraft.pitch)
          throw Error(T('Сначала поменяйте клетку и заново выберите пересечение в «Ноль и первая строка».','Update the grid and choose a new crossing in Origin and start row first.'));
        await change('grid',gridDraft,()=>{
          ed.history?.push(T('Калибровка сетки','Grid calibration'));
          const gs=ed.gridSettings;
          if(!gs.writeOnLines){gs.manualSpacing=ed.lineSpacing;gs.manualCompact=!!ed.realism.compact_lines;}
          Object.assign(gs,{cellMm:gridDraft.pitch,rowStride:gridDraft.stride,writeOnLines:true});
          ed.realism.compact_lines=false;ed.setGridType('squared');ed.render();window.app.flushAutosave?.();
        });
      },true).disabled=!connected;
      if(p.length)act(actions,'pc-retake',T('Повторить ','Retake ')+letters[p.length-1],()=>change('point',{index:p.length-1})).disabled=!connected;
      if(p.length||state.second||state.first)act(actions,'pc-reset',T('Сбросить сетку','Clear grid'),()=>change('reset-grid'));
      el(panel,'p',T('После переподключения или смены нуля измерьте лист заново. Поправки действуют только в текущем сеансе.','Measure again after reconnecting or setting zero. Corrections last for this session only.'),'pc-muted');
    }
    function height(){
      const {machine:m,page}=ed.buildCompilePayload();
      const [width,height]=[90,270].includes(Number(page.rotation))?[page.height,page.width]:[page.width,page.height];
      const up=Number(m.pen_up_z),down=Number(m.pen_down_z);
      el(panel,'h3',T('Карта раскрытой тетради','Notebook height map'));
      el(panel,'p',T('Введите проверенные значения касания Z в шести местах. Обычно высота выбирается один раз в начале штриха.','Enter the six measured contact heights. By default the pen height is set once at the start of each stroke.'));
      const box=el(panel,'div','','pc-map');
      const vals=[];
      [T('Левый край','Left edge'),T('Середина','Centre'),T('Правый край','Right edge')].forEach((name,i)=>{
        const col=el(box,'div');el(col,'strong',name);
        for(let j=0;j<2;j++){
          const input=field(col,j?T('Низ','Bottom'):T('Верх','Top'),heightDraft[i*2+j]??state.surface?.values[i*2+j]??down,Math.min(up,down),Math.max(up,down),.01);
          input.oninput=()=>{heightDraft[i*2+j]=input.value; drawProfile();};
          input.setAttribute('aria-label',name+' '+input.parentElement.textContent);vals.push(input);
        }
      });
      window.mountPenProbe(panel,vals);
      const label=el(panel,'label','','pc-check'), follow=el(label,'input');
      Object.assign(follow,{type:'checkbox',id:'pc-follow',checked:followDraft??state.surface?.continuous??false});
      el(label,'span',T('Следовать изгибу листа во время штриха','Follow the paper curve throughout the stroke'));
      const profile=el(panel,'div','','pc-profile');
      const graph=el(profile,'canvas');
      graph.width=960;graph.height=94;graph.setAttribute('aria-hidden','true');
      const explanation=el(profile,'div');explanation.setAttribute('role','status');
      function drawProfile(){
        profile.hidden=!follow.checked;
        if(!follow.checked)return;
        const ctx=graph.getContext('2d'),zs=vals.map(v=>v.valueAsNumber);
        ctx.clearRect(0,0,960,94);
        if(!zs.every(z=>Number.isFinite(z)&&Math.abs(z-down)<=1.00001&&Math.abs(z-up)>=.09999&&z>=Math.min(up,down)&&z<=Math.max(up,down))){
          explanation.textContent=T('Проверьте шесть высот.','Check all six heights.');return;
        }
        ctx.lineWidth=4;ctx.strokeStyle=getComputedStyle(graph).color;
        for(let side=0;side<2;side++){
          ctx.setLineDash(side?[14,10]:[]);ctx.beginPath();
          for(let col=0;col<3;col++)ctx.lineTo(12+col*468,82-70*Math.abs(zs[col*2+side]-down));
          ctx.stroke();
        }
        explanation.textContent=T('Срез поперёк листа. Верх показан сплошной линией, низ пунктиром. Перепад ','Across the page. Solid for the top edge, dashed for the bottom. Height difference ')+mm(Math.max(...zs)-Math.min(...zs))+'.';
      }
      follow.onchange=()=>{followDraft=follow.checked;drawProfile();};
      drawProfile();
      el(panel,'p',mm(width)+' × '+mm(height)+' · Z↑ '+mm(up)+' · Z↓ '+mm(down)+'. '+T('Можно уменьшить глубину до 1 мм относительно Z↓. Значения не усиливают нажим.','You can reduce the depth by up to 1 mm from Z↓. This cannot increase pressure.'),'pc-note');
      const row=el(panel,'div','','pc-actions');
      act(row,'pc-map-apply',T('Применить карту','Apply map'),async()=>{
        if(!vals.every(i=>i.reportValidity()))return;
        await change('surface',{values:vals.map(v=>v.valueAsNumber),up,down,width,height,continuous:follow.checked});
      },true).disabled=!window.app.isConnected;
      if(state.surface)act(row,'pc-map-clear',T('Отключить карту','Disable map'),()=>change('surface-clear',{},()=>{heightDraft.length=0;followDraft=undefined;}));
      if(!window.app.isConnected)el(panel,'p',T('Для применения подключите плоттер и поднимите ручку.','Connect the plotter and raise the pen to apply.'));
    }
    await run(async()=>{
      state=await api();
      if(state.grid)Object.assign(gridDraft,{cols:state.grid.cols,rows:state.grid.rows,pitch:state.grid.pitch});
      labels().forEach((name,i)=>act(nav,'pc-tab-'+i,name,()=>{tab=i;render();}));
      render();nav.firstElementChild.focus();
    });
  }
  button.addEventListener('click',open);
})();
