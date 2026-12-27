/* Capture orientation only after explicit jog; never move on opening a dialog. */
(()=>{async function init(){
  while(!window.documentToolsReady)await new Promise(r=>setTimeout(r,30));
  const t=window.documentTools, ed=window.editor;
  const parent=document.getElementById('btn-alignment-test')?.parentElement;
  if(!parent)return;
  const opener=t.button(parent,'paper-skew-open','Компенсация перекоса…',async()=>{
    const link=window.visualizer?.link;
    const v=t.dialog('Компенсация перекоса листа');v.d.classList.add('paper-tools-dialog');
    v.d.setAttribute('aria-label','Компенсация перекоса листа');v.d.querySelector('header button').setAttribute('aria-label','Закрыть');
    t.paragraph(v.body,'Поднимите ручку. Подведите её кнопками к точке на линии тетради и запомните первую точку. Затем подведите правее по той же линии минимум на 20 мм и запомните вторую.');
    t.paragraph(v.body,'Коррекция поворачивает траектории вокруг вашего нуля; положение нуля не меняется. После установки нуля сначала калибруйте лист. Остановка, переподключение и смена нуля отключают коррекцию.');
    const status=t.paragraph(v.body,'Читаем калибровку…');status.id='paper-skew-status';status.setAttribute('role','status');
    const label=document.createElement('label');label.className='paper-field';label.textContent='Шаг перемещения';
    const step=document.createElement('select');step.id='paper-skew-step';
    for(const value of [0.1,1,5,10])step.add(new Option(value+' мм',value));step.value='5';label.append(step);v.body.append(label);
    const actions=document.createElement('div');actions.className='paper-skew-actions';v.body.append(actions);
    for(const [text,dx,dy] of [['X −',-1,0],['X +',1,0],['Y −',0,-1],['Y +',0,1]]){
      t.button(actions,'',text,()=>t.api('/api/paper-skew/jog',{dx:dx*Number(step.value),dy:dy*Number(step.value),link}));
    }
    t.button(actions,'','Поднять ручку',()=>t.api('/api/pen',{action:'up',link:link??null}));
    const marks=document.createElement('div');marks.className='paper-skew-actions';v.body.append(marks);
    t.button(marks,'paper-skew-first','Запомнить первую точку',()=>change('first'));
    const second=t.button(marks,'paper-skew-second','Запомнить вторую точку',()=>change('second'));second.disabled=true;
    t.paragraph(v.body,'После двух точек верните поднятую ручку к началу печати кнопками перемещения. Здесь нет автоматического возврата. Пробы и печать с выбранного штриха доступны при выключенной коррекции.');
    t.button(v.footer,'paper-skew-clear','Отключить коррекцию',()=>change('clear'));
    t.button(v.footer,'','Готово',()=>v.d.close());
    v.d.addEventListener('close',()=>opener.focus());
    function show(s){second.disabled=!s.first;status.textContent=s.active?`Коррекция включена: ${s.angle.toFixed(3)}°. Расстояние по X: ${(s.second[0]-s.first[0]).toFixed(1)} мм.`:s.first?'Первая точка записана. Отметьте вторую на той же линии.':'Коррекция выключена. Первая точка ещё не записана.';}
    async function change(action){v.error.hidden=true;show(await t.api('/api/paper-skew',{action}));ed.triggerRecompile();await ed.flushCompilation();}
    try{show(await t.api('/api/paper-skew'));}catch(e){v.error.hidden=false;v.error.textContent=e.message;}
  });
  window.paperSkewReady=true;
}init();})();
