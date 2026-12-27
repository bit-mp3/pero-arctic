/* Logical page placement and the explicit, non-moving work-zero action are independent. */
(()=>{
'use strict';
async function init(){
  await window.app.sessionReady;
  while(!window.writeOnLinesReady)await new Promise(r=>setTimeout(r,20));
  const ed=window.editor,panel=document.getElementById('ribbon-panel-layout');
  if(!ed||!panel)return;
  const T=(ru,en)=>document.documentElement.lang==='en'?en:ru;
  const group=document.createElement('section');
  group.id='start-point-section';
  group.className='command-section';
  group.setAttribute('translate','no');
  group.style='flex:none;min-width:208px;max-width:230px';
  group.innerHTML='<div class="command-heading"></div><select id="start-point-mode" style="font-size:11px;min-height:25px;padding:2px 5px;width:195px"></select><button type="button" id="set-start-point" class="btn btn-sm btn-tool" style="display:block;min-height:25px;font-size:11px;margin-top:4px"></button>';
  panel.append(group);
  const select=group.querySelector('select'),button=group.querySelector('button');
  const grid=()=>window.motionStudio?.gridZero(ed);
  const current=()=>grid()?'grid':ed.gridSettings?.zeroAtFirstStroke?'ink':
    ed.gridSettings?.zeroAtFirstLineX?'letter':ed.gridSettings?.zeroOnBaseline?'base':'page';
  const explicit=()=>!!(grid()||ed.gridSettings?.zeroAtFirstStroke||ed.gridSettings?.keepPageOrigin);
  function rule(number){
    const gs=ed.gridSettings;
    if(!gs||ed.gridType==='none'||!Number.isSafeInteger(number)||number<1)return null;
    const pitch=ed.paperPitchMm();
    const start=(ed.gridType==='squared'?pitch:(ed.marginTop||pitch))+(number-1)*pitch;
    const top=ed.problemLayout?.enabled?Number(ed.problemLayout.top_margin??Math.min(5,ed.marginTop)):ed.marginTop;
    return start>=top-.001&&start<=ed.pageHeight-ed.marginBottom+.001?start:null;
  }
  function options(){
    return [
      ['page',T('Левый верхний угол','Top left of paper')],
      ['base',T('Край на первой строке','Left edge on first line')],
      ['letter',T('Начало текста','Text origin')],
      ['ink',T('Первый штрих','First ink point')],
      ['grid',ed.gridType!=='squared'&&grid()?T('Точка на бумаге…','Point on paper…'):T('Пересечение сетки…','Grid crossing…')]
    ];
  }
  function explain(mode){
    return ({
      page:T('Рабочий ноль в левом верхнем углу бумаги. Поля отсчитываются от него.','The origin is the top left of the sheet. Page margins start there.'),
      base:T('Левый край на высоте первой строки. Зелёная линия соответствует низу букв.','Left edge at the first baseline. The green line marks the letter baseline.'),
      letter:T('У заголовка по центру ноль находится у левого поля на высоте первой строки.','For a centered heading the origin stays at the left margin on the first baseline.'),
      ink:T('Ноль в точке первого касания. Следующие штрихи могут уйти левее и выше неё. После изменения текста проверьте новую точку.',
        'Origin at the first ink point. Later strokes can move left and above it. Check the new point after editing.'),
      grid:T('Привязка к выбранному пересечению клеток.','Use the selected grid crossing.')
    })[mode];
  }
  function language(){
    group.firstElementChild.textContent=T('Под ручкой в начале','Start under the pen');
    select.replaceChildren(...options().map(([key,label])=>new Option(label,key)));
    select.setAttribute('aria-label',T('Положение рабочего нуля на бумаге','Work zero on paper'));
    select.value=current();
    select.title=explain(current());
    button.textContent=T('Запомнить точку XY','Set XY zero here');
    button.title=T('Только запомнить ноль X и Y. Высота Z и разметка останутся прежними.','Set only X and Y. Z and the page layout stay unchanged.');
  }
  const build=ed.buildCompilePayload.bind(ed);
  const issue=()=>{
    const gs=ed.gridSettings;
    if(gs?.gridOrigin&&!grid())return T('Сетка изменилась. Выберите пересечение или другой ноль.','Grid changed. Pick a crossing or another origin.');
    if(gs?.firstRule&&gs.writeOnLines&&ed.gridType!=='none'&&!rule(gs.firstRule))return T(
      'Строка '+gs.firstRule+' недоступна на этой бумаге. Выберите новую строку или укажите 0.',
      'Rule '+gs.firstRule+' is not available on this paper. Choose another rule or enter 0.');
    return '';
  };
  ed.buildCompilePayload=function(...args){
    const payload=build(...args);
    const mode=current();
    const recover=window.visualizer?._newOrigin===true&&!explicit();
    payload.page.zero_at_first_line_x=recover||mode==='letter';
    const gs=ed.gridSettings;
    if(issue())payload.page.placement_invalid=true;
    if(gs?.writeOnLines&&rule(gs.firstRule)){
      payload.page.first_rule=gs.firstRule;
    }
    if(mode==='ink')payload.page.zero_at_first_stroke=true;
    if(mode==='grid'||mode==='ink')payload.page.zero_on_baseline=false;
    else if(recover)payload.page.zero_on_baseline=true;
    return payload;
  };
  const change=async(mode)=>{
    if(!options().some(([k])=>k===mode))return;
    if(mode==='grid'){
      select.value=current();
      window.motionStudio?.open(1);
      return;
    }
    ed.history?.push(T('Точка отсчёта','Page origin'));
    window.motionStudio?.clearGrid();
    Object.assign(ed.gridSettings,{
      zeroAtFirstStroke:mode==='ink',keepPageOrigin:mode==='page'||mode==='base',
      zeroAtFirstLineX:mode==='letter',zeroOnBaseline:mode==='letter'||mode==='base'
    });
    select.value=mode;
    select.title=explain(mode);
    ed.render();
    ed.triggerRecompile();
    await window.app.flushAutosave?.();
  };
  select.onchange=()=>change(select.value);
  document.getElementById('zero-on-baseline')?.addEventListener('change',event=>{
    // Let write_on_lines.js snapshot the old grid and origin before clearing them.
    const on=event.currentTarget.checked;
    queueMicrotask(()=>{
      ed.gridSettings.zeroAtFirstStroke=false;
      if(!on)ed.gridSettings.zeroAtFirstLineX=false;
      ed.gridSettings.keepPageOrigin=!ed.gridSettings.zeroAtFirstLineX;
      window.motionStudio?.clearGrid();
      select.value=current();ed.render();ed.triggerRecompile();window.app.flushAutosave?.();
    });
  },true);
  let feedback,lastLink=null,confirmed=null;
  const signature=()=>{
    const stats=window.visualizer?.stats||{};
    const mm=v=>Math.round((v||0)*100)/100;
    return JSON.stringify([current(),mm(stats.print_origin_x),mm(stats.print_origin_y),stats.rotation||0]);
  };
  function observe(s){
    if(!s||s.link===undefined||s.link===lastLink)return;
    lastLink=s.link;confirmed=null;
    if(!lastLink)return;
    // The local simulator starts on its virtual sheet. A real, freshly
    // connected machine cannot inherit another controller's confirmation.
    if(s.virtual)confirmed=signature();
  }
  function acknowledge(link){
    if(!link||link!==window.visualizer?.link)return;
    lastLink=link;confirmed=signature();
  }
  const needsReview=link=>!!link&&(!confirmed||link!==lastLink||signature()!==confirmed);
  async function setXY(){
    if(button.disabled)return false;
    button.disabled=true;
    try{
      const link=window.visualizer?.link;
      const status=await fetch('/api/status').then(r=>r.json());
      if(!status.connected)throw Error(T('Сначала подключите плоттер.','Connect a plotter first.'));
      if(!link||link!==status.link)throw Error(T('Подключение изменилось. Проверьте положение.','Connection changed. Recheck position.'));
      if(status.streaming||status.state!=='Idle'||status.pin_state)
        throw Error(T('Дождитесь готовности плоттера.','Wait for the plotter to be idle.'));
      const response=await fetch('/api/zero',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({axes:'XY',link})});
      const result=await response.json();
      if(!response.ok||!result.success)throw Error(result.error||T('Не удалось задать точку.','Could not set the origin.'));
      if(window.visualizer?.link!==link)throw Error(T('Подключение изменилось. Проверьте положение.','Connection changed. Recheck position.'));
      acknowledge(link);
      button.textContent=T('XY сохранены · Z прежний','XY set · Z unchanged');
      clearTimeout(feedback);feedback=setTimeout(language,2200);
      ed.triggerRecompile();
      return true;
    }catch(error){alert(error.message);return false;}
    finally{button.disabled=false;}
  }
  button.onclick=setXY;
  const render=ed.render.bind(ed);
  ed.render=function(...args){
    const result=render(...args);
    const mode=current();
    const crossing=select.options[4];
    if(crossing&&crossing.text!==options()[4][1])crossing.text=options()[4][1];
    if(select.value!==mode){select.value=mode;select.title=explain(mode);}
    const anchor=mode==='grid'?{x:grid().column*grid().pitch,y:grid().row*grid().pitch}:ed.referenceAnchor;
    if(['letter','ink','grid'].includes(mode)&&!ed.regularTextMode&&anchor){
      const ctx=ed.ctx,s=ed.scale*ed.zoomFactor,r=ed.showRuler?ed.rulerSize:0,x=r+anchor.x*s,y=r+anchor.y*s;
      ctx.save();ctx.strokeStyle='#237748';ctx.lineWidth=1;ctx.beginPath();
      if(mode==='letter'){
        ctx.setLineDash([4,4]);ctx.moveTo(x,r);ctx.lineTo(x,r+ed.pageHeight*s);
      }else{
        ctx.moveTo(x-9,y);ctx.lineTo(x+9,y);ctx.moveTo(x,y-9);ctx.lineTo(x,y+9);
      }
      ctx.stroke();ctx.setLineDash([]);ctx.beginPath();ctx.arc(x,y,5,0,Math.PI*2);ctx.stroke();ctx.restore();
    }
    return result;
  };
  window.arcticOrigin={current,change,options,explain,explicit,rule,issue,observe,acknowledge,needsReview,setXY,signature};
  observe({link:window.visualizer?.link,virtual:window.app?.isVirtual});
  language();window.addEventListener('pero-language-change',language);
  window.startPointReady=true;
  if(current()!=='page')ed.triggerRecompile();
}
if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);
else init();
})();
