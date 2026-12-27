/* Copybook ruling is a background. Only the original writing bases guide the plotter. */
(() => {
  'use strict';
  const T = (ru, en) => document.documentElement.lang === 'en' ? en : ru;
  const $ = id => document.getElementById(id);
  const number = value => new Intl.NumberFormat(T('ru-RU','en-US'), {maximumFractionDigits:2}).format(value);

  function options(gs, step) {
    const requested = Number(gs?.copybookHeight);
    const gap = requested >= .1 && requested < step && requested <= 49.9 ? requested : step / 2;
    return {gap, slant:gs?.copybookSlant === true};
  }

  // One line every 15 mm, leaning right by 15 degrees from the vertical.
  // Clip explicitly so the same segments can be reproduced in a vector PDF.
  function guides(w, first, last, step, gap, slant) {
    if (![w,first,last,step,gap].every(Number.isFinite) || !(w>0 && w<=2000 && first>=0 &&
        last>=first && last<=2000 && step>0 && gap>0 && gap<step)) return [];
    const count = Math.floor((last-first)/step+1e-8);
    if (count > 4000) return [];
    const segments = [];
    for (let i=0;i<=count;i++) {
      const y=first+i*step-gap;
      if (y>=-1e-8) segments.push([[0,Math.max(0,y)],[w,Math.max(0,y)]]);
    }
    const top=Math.max(0,first-gap), bottom=first+count*step;
    if (slant && bottom>top) {
      const k=Math.tan(Math.PI/12), run=k*(bottom-top);
      for (let x=15;x<w+run-1e-8;x+=15) {
        const a=Math.max(0,(x-w)/k), b=Math.min(bottom-top,x/k);
        if (b>a) segments.push([[Math.min(w,x-k*a),top+a],[Math.max(0,x-k*b),top+b]]);
      }
    }
    return segments;
  }

  function paint(ctx,w,first,last,step,gs) {
    const {gap,slant}=options(gs,step);
    const segments=guides(w,first,last,step,gap,slant);
    ctx.save();
    ctx.strokeStyle='#c2d8e9';
    ctx.beginPath();
    for (const [a,b] of segments) {ctx.moveTo(...a);ctx.lineTo(...b);}
    ctx.stroke();
    ctx.restore();
  }

  function sample(canvas,step,gap,slant) {
    const ctx=canvas.getContext('2d');
    const x=canvas.width, y=canvas.height;
    const s=Math.min(105/step,95/gap);
    ctx.save();
    ctx.fillStyle='#fdfdfc';ctx.fillRect(0,0,x,y);
    ctx.scale(s,s);
    const h=y/s, w=x/s;
    const first=h/2-(step-gap)/2;
    ctx.lineWidth=2.2/s;
    paint(ctx,w,first,first+step,step,{copybookHeight:gap,copybookSlant:slant});
    ctx.strokeStyle='#6396c2';ctx.lineWidth=2.7/s;
    ctx.beginPath();
    for(const base of [first,first+step]) {ctx.moveTo(0,base);ctx.lineTo(w,base);}
    ctx.stroke();
    // A small original pen sample. Its x-height is the distance between the guides.
    const reps=Math.max(1,Math.min(14,Math.floor((w-54/s)/(gap*3.1))));
    const advance=Math.min(3.55,(w-54/s)/(gap*reps));
    ctx.translate((w-gap*(advance*(reps-1)+3.03))/2,first);ctx.scale(gap,gap);
    ctx.transform(1,0,slant?-Math.tan(Math.PI/12):0,1,0,0);
    ctx.strokeStyle='#194381';ctx.lineCap='round';ctx.lineJoin='round';
    ctx.lineWidth=Math.max(.052,2.1/(gap*s));
    for (let i=0;i<reps;i++) {
      ctx.beginPath();
      ctx.moveTo(.88,-.75);ctx.bezierCurveTo(.56,-1.28,-.1,-.82,.05,-.21);
      ctx.bezierCurveTo(.15,.23,.8,-.01,.88,-.93);ctx.lineTo(.86,-.2);
      ctx.bezierCurveTo(.82,.3,1.56,-.23,1.56,-.97);ctx.lineTo(1.54,-.27);
      ctx.bezierCurveTo(1.5,.27,2.36,-.03,2.38,-.97);ctx.lineTo(2.36,-.2);
      ctx.bezierCurveTo(2.35,.16,2.64,.04,2.86,-.25);ctx.stroke();ctx.translate(advance,0);
    }
    ctx.restore();
  }

  function attach(modal, ed) {
    const option=document.createElement('option');
    option.value='copybook';option.setAttribute('translate','no');
    $('guide-type').querySelector('[value=lined]').after(option);
    const panel=document.createElement('section');
    panel.id='guide-copybook-panel';panel.setAttribute('translate','no');panel.hidden=true;
    panel.innerHTML='<label for="guide-copybook-height"><span></span><input id="guide-copybook-height" name="copybookHeight" type="number" min=".1" max="49.9" step=".1" inputmode="decimal" autocomplete="off" aria-describedby="guide-copybook-error" required></label>'+
      '<p id="guide-copybook-error" role="alert" hidden></p>'+
      '<label class="copybook-slant" for="guide-copybook-slant"><input id="guide-copybook-slant" type="checkbox" name="copybookSlant"><span></span></label>'+
      '<canvas width="680" height="232" role="img"></canvas><p class="grid-guide-note"></p>';
    $('grid-guide-result').before(panel);
    const height=$('guide-copybook-height'),slant=$('guide-copybook-slant'),
      canvas=panel.querySelector('canvas'),error=$('guide-copybook-error');
    const note=panel.querySelector('.grid-guide-note');
    const title=$('grid-guide-title'), result=$('grid-guide-result');
    const baseNote=modal.querySelector('.grid-guide-body > .grid-guide-note');
    function labels() {
      option.textContent=T('Прописи в две линии','Double ruling');
      panel.querySelector('label span').textContent=T('Высота для строчных, мм','Lowercase guide height, mm');
      panel.querySelector('.copybook-slant span').textContent=T('Косые направляющие','Slant guides');
      if(!panel.hidden) preview();
    }
    labels();
    window.addEventListener('pero-language-change',labels);
    function open(gs) {
      const step=gs.lineMode==='count'?
        Math.max(1,ed.pageHeight-ed.marginTop-ed.marginBottom)/(gs.lineCount-1):gs.ruleMm;
      const {gap}=options(gs,step);
      height.value=Math.max(.1,Math.min(49.9,Math.round(gap*10)/10));
      slant.checked=gs.copybookSlant===true;
    }
    function preview() {
      const active=$('guide-type').value==='copybook';
      modal.classList.toggle('is-copybook',active);
      panel.hidden=!active; baseNote.hidden=active;
      height.disabled=!active;
      $('guide-apply').disabled=false;
      for(const field of [title,result]) {
        if (active) field.setAttribute('translate','no');
        else field.removeAttribute('translate');
      }
      if(!active)return;
      title.textContent=T('Прописи в две линии','Double ruling');
      const countMode=$('guide-line-mode').value==='count',
        input=$(countMode?'guide-line-count':'guide-dialog-step'),
        usable=Math.max(1,ed.pageHeight-ed.marginTop-ed.marginBottom),
        step=countMode?usable/(input.valueAsNumber-1):input.valueAsNumber,
        gap=height.valueAsNumber, validStep=input.value!=='' && input.validity.valid && Number.isFinite(step);
      const issue=!validStep?T('Проверьте шаг или количество линий.','Check the spacing or line count.'):
        step<.5?T('Уменьшите число строк. Минимальный шаг для PDF и профилей 0,5 мм.','Reduce the line count. PDF and profiles need at least 0.5 mm between lines.'):
        gap>=step?T('Высота строчных должна быть меньше шага строк.','Set the lowercase height below the line spacing.'):
        !height.value || !height.validity.valid?T('Укажите высоту от 0,1 до 49,9 мм с шагом 0,1 мм.','Use 0.1 to 49.9 mm in steps of 0.1 mm.'):'';
      error.textContent=issue;error.hidden=!issue;canvas.hidden=!!issue;
      height.setAttribute('aria-invalid',String(!!issue&&validStep&&step>=.5));
      $('guide-apply').disabled=!!issue;
      if(!issue) {
        const lines=Math.max(0,Math.floor(usable/step+1e-8)+1-(ed.marginTop===0?1:0));
        sample(canvas,step,gap,slant.checked);
        canvas.setAttribute('aria-label',T('Образец строчных между направляющими','Lowercase letters between the guides'));
        result.textContent=T('Строк на листе '+lines+'. Шаг '+number(step)+' мм.\nРасстояние между линиями '+number(gap)+' мм.',
          lines+' writing lines, spaced '+number(step)+' mm apart.\nLowercase guide height '+number(gap)+' mm.');
      }else result.textContent=T('Исправьте параметры для предпросмотра.','Check the settings to preview the ruling.');
      const warning=ed.marginTop>0 && ed.marginTop<gap ? T(' Для полной первой пары увеличьте верхнее поле до '+number(gap)+' мм.',
        ' Allow at least '+number(gap)+' mm above the first line for both guides.'):'';
      note.textContent=T('Низ букв привяжется к основной линии. Размер почерка задаётся отдельно. Плоттер не рисует разлиновку.',
        'The baseline follows the main rule. Set handwriting size separately. The plotter skips paper guides.')+warning;
    }
    function apply(gs) {
      Object.assign(gs,{copybook:true,copybookHeight:height.valueAsNumber,copybookSlant:slant.checked});
    }
    return {open,preview,apply};
  }
  window.ArcticCopybook={attach,options,guides,paint};
})();

