/* No jog, contact or serial command when opening a trial or choosing a profile. */
(() => {
  const byId = id => document.getElementById(id);
  const api = (path, body) => window.documentTools.api(path, body);
  const endpoint = '/api/pen-trials';
  let lastTrial = null;
  const t = (ru, en) => document.documentElement.lang === 'en' ? en : ru;
  const settings = () => ({
    pen_up_z: Number(byId('header-val-z-up').textContent),
    pen_down_z: Number(byId('header-val-z-down').textContent),
    feed_rate: Number(byId('cfg-feed').value),
    travel_speed: Number(byId('cfg-travel').value)
  });
  const units = () => t('мм/мин', 'mm/min');
  const summary = m => 'Z ↑ ' + m.pen_up_z + '   ↓ ' + m.pen_down_z + '   ·   ' +
    m.feed_rate + ' / ' + m.travel_speed + ' ' + units();

  function checkIdle() {
    if (window.visualizer.printRangeLocked) throw Error(t('Сначала завершите печать.', 'Finish printing first.'));
  }
  function apply(m) {
    checkIdle();
    if (!confirm(t('Применить к документу? Перо останется на месте.', 'Apply to document? The pen will stay still.') + '\n' + summary(m))) return false;
    for (const [dir, value] of [['up', m.pen_up_z], ['down', m.pen_down_z]]) {
      byId('cfg-pen-' + dir + '-z').value = value;
      byId('header-val-z-' + dir).textContent = value.toFixed(1);
    }
    for (const [key, value] of [['feed', m.feed_rate], ['travel', m.travel_speed]]) {
      byId('cfg-' + key).value = value;
      byId('cfg-' + key + '-val').textContent = value + ' ' + units();
    }
    window.editor.triggerRecompile();
    return true;
  }

  window.renderPenTrials = host => {
    const root = document.createElement('section');
    root.className = 'pen-trials';
    root.setAttribute('translate', 'no');
    host.replaceChildren(root);
    function add(parent, tag, text='', cls='') {
      const el = document.createElement(tag);
      if (cls) el.className = cls;
      el.textContent = text;
      parent.append(el);
      return el;
    }
    function button(parent, label, fn, cls='') {
      const b = add(parent, 'button', label, cls);
      b.type = 'button';
      b.onclick = async () => {
        if (b.disabled || b.dataset.busy) return;
        b.dataset.busy = '1';
        note.textContent = '';
        try { await fn(); }
        catch (e) { note.textContent = e.message; }
        finally { delete b.dataset.busy; }
      };
      return b;
    }
    const current = add(root, 'p', '', 'pt-current');
    const profiles = add(root, 'details');
    add(profiles, 'summary', t('Профили ручек', 'Pen profiles'));
    const controls = add(profiles, 'div', '', 'pt-row');
    const name = add(controls,'input');
    name.placeholder = t('Название ручки', 'Pen name');
    name.setAttribute('aria-label', name.placeholder);
    name.maxLength = 60;
    const saved = add(profiles, 'div', '', 'pt-list');
    let existing = {};
    async function refresh(body) {
      const {profiles: rows} = await api(endpoint, body);
      existing = rows;
      saved.replaceChildren();
      for (const [label,m] of Object.entries(rows)) {
        const row = add(saved,'div','','pt-row');
        const text = add(row,'div','','pt-info');
        add(text,'strong',label);
        add(text,'small',summary(m));
        button(row,t('Применить','Apply'),()=>use(m));
        button(row,t('Удалить','Delete'),async()=>{
          if (confirm(t('Удалить профиль ','Delete profile ') + label + '?'))
            await refresh({action:'delete',name:label});
        });
      }
    }
    button(controls,t('Сохранить текущие','Save current'), async()=>{
      const key = name.value.trim();
      if (!key) {name.focus();throw Error(t('Введите название ручки.', 'Enter a pen name.'));}
      const replace = Object.hasOwn(existing,key);
      if (replace && !confirm(t('Заменить профиль ', 'Replace profile ') + key + '?')) return;
      await refresh({action:'save',name:key,machine:settings(),replace});
      name.value = '';
      note.textContent = t('Профиль сохранён.', 'Profile saved.');
    });
    const kind = add(root,'select');
    kind.id = 'pen-trial-kind';
    kind.setAttribute('aria-label', t('Вид пробы','Trial type'));
    for (const [id,label] of [
      ['contact',t('Касание бумаги','Paper contact')],
      ['trace',t('Проверить начало штриха','Test stroke starts')],
      ['speed',t('Скорость письма','Writing speed')],
      ['backlash',t('Проверка люфта X и Y','Check X and Y backlash')]
    ]) kind.add(new Option(label,id));
    const guide = add(root,'p');
    const fields = add(root,'div','','pt-row pt-range');
    function input(title, id) {
      const label = add(fields,'label',title);
      const n = add(label,'input');
      Object.assign(n, {id, type:'number', step:'.1', min:'0', max:'25', required:true});
      n.oninput = invalidate;
      return n;
    }
    const first = input(t('Первое Z, мм', 'First Z, mm'),'pen-trial-from');
    const last = input(t('Последнее Z, мм','Last Z, mm'),'pen-trial-to');
    const stepLabel=add(fields,'label',t('Шаг Z, мм','Z step, mm'));
    const spacing=add(stepLabel,'select');
    spacing.id='pt-step';
    for(const n of [.1,.2,.3])spacing.add(new Option(n.toLocaleString(t('ru-RU','en-US')),String(n)));
    spacing.onchange=invalidate;
    const arrangement=add(fields,'label',t('Разместить','Arrange'));
    const order=add(arrangement,'select');
    order.id='pt-across';
    order.add(new Option(t('Сверху вниз','Top to bottom'),'rows'));
    order.add(new Option(t('Слева направо','Left to right'),'across'));
    order.onchange=invalidate;
    button(fields,t('Подобрать 12 штрихов','Fit 12 strokes'),()=>{
      const {pen_up_z:up,pen_down_z:down}=settings(),sign=Math.sign(down-up);
      const n=Math.min(11,Math.floor((Math.min(Math.abs(up-down)-.1,sign>0?down:25-down)+1e-8)/Number(spacing.value)));
      if(n<1)throw Error(t('Слишком малый ход Z для выбранного шага.','The selected step is too large for this Z travel.'));
      order.value='across';last.value=down;first.value=(down-sign*n*Number(spacing.value)).toFixed(1);
      invalidate();
      note.textContent=t('Число штрихов ','Strokes ')+(n+1)+t('. Проверьте диапазон до печати.','. Check the range before printing.');
    }).id='pt-fit';
    button(fields,t('Запомнить касание','Record contact'),async()=>{
      checkIdle();
      const active=window.visualizer.link;
      const info=await api('/api/axis-check');
      const m=settings(),sign=Math.sign(m.pen_down_z-m.pen_up_z);
      const z=info.position?.[2];
      if(!root.isConnected||!info.ready||!active||info.link!==active||active!==window.visualizer.link||!Number.isFinite(z))
        throw Error(t('Нужны свежие координаты свободного контроллера.','A fresh position from an idle controller is required.'));
      const value=+(sign>0?Math.floor(z*10+.0001)/10:Math.ceil(z*10-.0001)/10).toFixed(1);
      if(value<0||value>25||sign*(value-m.pen_up_z)<=0||sign*(value-m.pen_down_z)>0)
        throw Error(t('Текущая высота вне заданного хода или ручка поднята.','The current height is outside the configured travel or the pen is raised.'));
      chooseContact(value,m);
      note.textContent=t('Считано Z ','Measured Z ')+z.toFixed(2)+t(' мм. Касание определяете вы. После проверки выберите «Применить высоты».',' mm. Confirm contact visually, then choose Apply heights.');
    }).id='pt-record';
    const probe=window.mountPenProbe(root);
    const contactPanel=add(root,'details','','pt-contact');
    add(contactPanel,'summary',t('Отсчитать прижим и подъём от касания','Set pressure and lift from contact'));
    const cols=add(contactPanel,'div','','pt-row');
    function adjust(label,id,value){
      const box=add(cols,'label',label),n=add(box,'input');
      Object.assign(n,{id,type:'number',step:'0.1',min:0,max:25,value,required:true});
      n.oninput=updateHeights;
      return n;
    }
    const edge=adjust(t('Касание Z, мм','Contact Z, mm'),'pt-edge','');
    const press=adjust(t('Прижим, мм','Pressure, mm'),'pt-press',0);
    const raise=adjust(t('Подъём, мм','Lift, mm'),'pt-raise','');
    raise.min=.1;
    const calculated=add(contactPanel,'output');
    const capture=add(contactPanel,'div','','pt-row');
    const commit=button(capture,t('Применить высоты','Apply heights'),()=>{
      const profile=updateHeights();
      if(profile)use(profile,edge.valueAsNumber);
    });
    commit.id='pt-apply';commit.disabled=true;
    const about=add(contactPanel,'p',t('Возьмите Z первой чёткой линии. Прижим отсчитывается от касания в сторону бумаги. Подъём отсчитывается от касания вверх. Обе позиции должны оставаться в проверенном диапазоне.','Use the first clean line. Pressure is measured from contact toward paper, lift in the opposite direction. Both positions must stay within the verified range.'));
    function updateHeights(){
      const profile=settings(),up=profile.pen_up_z,down=profile.pen_down_z,sign=Math.sign(down-up);
      const c=edge.valueAsNumber,raised=+(c-sign*raise.valueAsNumber).toFixed(1),draw=+(c+sign*press.valueAsNumber).toFixed(1);
      const ok=[edge,raise,press].every(f=>f.checkValidity())&&sign!==0&&
        sign*(c-up)>0&&sign*(c-down)<=0&&sign*(raised-up)>=-.001&&sign*(draw-down)<=.001&&raised>=-5&&raised<=20&&draw>=0&&draw<=25;
      commit.disabled=!ok;
      calculated.textContent=ok?'Z ↑ '+raised.toFixed(1)+'   ↓ '+draw.toFixed(1):t('Проверенный диапазон ','Verified range ')+up+' … '+down+' mm';
      return ok?{...profile,pen_up_z:raised,pen_down_z:draw}:null;
    }
    function chooseContact(z,m){
      contactPanel.open=true;
      edge.value=z.toFixed(1);raise.value=Math.abs(z-m.pen_up_z).toFixed(1);press.value=0;
      markContact();
      updateHeights();edge.focus({preventScroll:true});contactPanel.scrollIntoView({block:'nearest'});
    }
    function markContact(){
      const idx=[...root.querySelectorAll('.pt-results [data-z]')].findIndex(x=>Number(x.dataset.z)===edge.valueAsNumber);
      root.querySelectorAll('.pt-results [data-z]').forEach((x,i)=>x.setAttribute('aria-pressed',String(i===idx)));
      root.querySelectorAll('.pt-preview svg polyline').forEach((x,i)=>x.classList.toggle('pt-mark',i===idx));
    }
    edge.addEventListener('input',markContact);
    const actions = add(root,'div','','pt-row');
    const note = add(root,'p','','pt-note');
    note.setAttribute('role','status');
    const display = add(root,'div','','pt-preview');
    let trial, revision=0;
    button(actions,t('Показать пробу','Preview trial'),async()=>{
      invalidate();
      const seq = revision;
      if (!fields.hidden && (!first.reportValidity() || !last.reportValidity())) return;
      const data = await api(endpoint,{action:'preview',kind:kind.value,machine:settings(),
        start:first.valueAsNumber,end:last.valueAsNumber,step:Number(spacing.value),across:order.value==='across'});
      if (seq!==revision || !root.isConnected) return;
      trial = data;
      draw(data);
      print.disabled = !window.app.isConnected;
      if(print.disabled)note.textContent=t('Показана схема. Для печати подключите плоттер и обновите пробу.', 'Preview only. Connect the plotter and refresh the trial to print.');
    }).id='pt-preview';
    const print = button(actions,t('Напечатать пробу','Print trial'),start,'pt-print');
    function invalidate() {
      revision++;
      trial = null;
      display.replaceChildren();
      print.disabled = true;
      note.textContent = '';
    }
    function use(m,contact=null) {
      if (!apply(m)) return;
      window.motionStudio?.recordContact(contact);
      first.value = last.value = '';
      sync();
      note.textContent = t('Настройки документа обновлены. Перо не двигалось.', 'Document updated. Pen unchanged.');
    }
    function sync() {
      invalidate();
      const m = settings();
      current.textContent = t('Подъём, касание и скорости   ', 'Lift, contact and speeds   ') + summary(m);
      fields.hidden = kind.value !== 'contact';
      contactPanel.hidden=fields.hidden;
      probe.hidden=fields.hidden||!window.app?.isConnected;
      if(probe.hidden)probe.open=false;
      updateHeights();
      guide.textContent = ({
        trace:t('Точка, четыре петли, волна и короткие штрихи. Сравните, где пропадает начало. Если ручка сползает в креплении, остановитесь и проверьте держатель.','A dot, four loops, a wave and short strokes. Compare missing starts. If the pen slips, stop and inspect the holder.'),
        contact:t('Если видно касание, подведите ручку по Z и запомните высоту. Иначе выберите диапазон от лёгкого касания к более глубокому. На пробе отметьте первый чёткий штрих. Если шаг не делит диапазон, последний шаг короче.',
          'If you see the pen touch paper, record its Z. Otherwise choose a range from light to deeper contact and select the first clear stroke after the trial. The final step may be shorter.'),
        speed:t('Скорость растёт сверху вниз до текущей. Выберите строку с ровными поворотами без пропусков.',
          'Speed increases down the page to the current setting. Pick a clean line with no missing turns.'),
        backlash:t('В каждой паре ручка подходит с разных сторон. Ступенька между половинками вертикалей указывает на возможный люфт X, горизонталей на люфт Y. Настройки платы не меняются.',
          'Each pair is approached from opposite sides. A step in verticals suggests X play, in horizontals Y play. No firmware changes.')
      })[kind.value];
    }
    function draw(data) {
      const {print_width:w,print_height:h} = data.stats;
      const pane = add(display,'div');
      const ns = 'http://www.w3.org/2000/svg';
      const svg = document.createElementNS(ns,'svg');
      svg.setAttribute('viewBox','0 0 '+w+' '+h);
      svg.setAttribute('role','img');
      svg.setAttribute('aria-label',kind.selectedOptions[0].textContent);
      for (const path of data.print_strokes) {
        const line = document.createElementNS(ns,'polyline');
        line.setAttribute('points',path.join(' '));
        line.setAttribute('stroke','#184575');
        line.setAttribute('fill','none');
        line.setAttribute('stroke-width','.3');
        line.setAttribute('stroke-linecap','round');
        svg.append(line);
      }
      pane.append(svg);
      add(pane,'small','+X '+w+' × +Y '+h+' '+t('мм','mm'));
      const right = add(display,'div','','pt-results');
      if (data.levels.length) {
        add(right,'strong',data.across?t('Штрихи слева направо','Strokes from left'):t('Строки сверху вниз','Rows from top'));
        const options = add(right,'div','','pt-row');
        data.levels.forEach((value,i)=>{
          const contact = data.kind === 'contact';
          const option=button(options,(i+1)+' · '+(contact?'Z '+value.toFixed(1):value+' '+units()),
            ()=>contact?chooseContact(value,data.machine):use({...data.machine,feed_rate:value}));
          if(contact)option.dataset.z=String(value);
        });
        markContact();
      }
      add(right,'p',t('Текущая точка станет X0/Y0. Проба идёт в сторону +X и +Y без возврата. Используйте черновик. Отключите поправки листа.',
        'Current point becomes X0/Y0. Trial moves toward +X and +Y without parking. Use scrap paper and disable sheet corrections.'));
    }
    async function start() {
      checkIdle();
      const v = window.visualizer, data = trial, dialog = root.closest('dialog');
      if (!window.app.isConnected) throw Error(t('Сначала подключите плоттер.', 'Connect a plotter first.'));
      if (!data || Object.keys(data.machine).some(k=>data.machine[k]!==settings()[k])) {
        invalidate();
        throw Error(t('Обновите пробу.', 'Refresh the trial.'));
      }
      const epoch = v._requestEpoch;
      v._startingPrint = true;
      try {
        const session=await v.captureSession();
        if (epoch!==v._requestEpoch || trial!==data || !dialog?.open || !root.isConnected || !root.getClientRects().length) return;
        const {print_width:w,print_height:h} = data.stats;
        const range = data.kind==='contact' ? 'Z '+data.levels[0]+' → '+data.levels.at(-1) : summary(data.machine);
        if (!confirm(kind.selectedOptions[0].textContent+' · '+range+'\n+X '+w+' × +Y '+h+' '+t('мм','mm')+'\n'+
          t('Перо поднято над черновиком, указанный ход по всем осям свободен? Начать с текущей точки, заменив ноль X/Y?', 'Pen raised above scrap paper, travel clear on every axis? Start here and replace X/Y zero?'))) return;
        dialog.close();
        document.querySelector('[data-tab="visualizer"]')?.click();
        const result = await api('/api/start-print',{print_session:session.token,paper_sample_id:data.sample_id,confirm_pen_trial:true});
        lastTrial = {print_strokes:data.print_strokes, stats:data.stats, levels:data.levels, kind:data.kind, machine:data.machine,across:data.across,step:data.step};
        if (epoch!==v._requestEpoch || v._stoppingPrint) return;
        v.setSimulationData(data.print_strokes,data.gcode,data.stats,'pen-trial');
        v._activePrintToken = result.print_session;
        v.cancelledByUser = false;
        v._alignmentActive = true;
        v.isStreaming = true;
        v.resetPrintRange();
        v.updateProgress({streaming:true,paused:false,total:data.gcode.length,completed:0,percent:0});
      } catch(e) {
        if (dialog?.open) throw e;
        alert(e.message);
      } finally {
        if (epoch===v._requestEpoch) {v._startingPrint=false;v.updateRestartLabel();}
      }
    }
    kind.onchange=sync;
    sync();
    if(lastTrial && Object.keys(lastTrial.machine).every(k=>lastTrial.machine[k]===settings()[k])){
      kind.value=lastTrial.kind;
      sync();
      if(kind.value==='contact'){
        first.value=lastTrial.levels[0];
        last.value=lastTrial.levels.at(-1);
        spacing.value=String(lastTrial.step||.1);
        order.value=lastTrial.across?'across':'rows';
      }
      draw(lastTrial);
      note.textContent=t('Последняя отправленная проба. Сверьте строки с бумажным образцом.','Last submitted trial. Compare these rows with your paper sample.');
    }
    refresh().catch(e=>{note.textContent=e.message;});
  };
})();
