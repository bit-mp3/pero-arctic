// Local trajectory playback. Applying a box changes only the standard range controls.
(() => {
  'use strict';
  const tr = (ru, en) => document.documentElement.lang === 'en' ? en : ru;
  const byId = id => document.getElementById(id);
  const clamp = (x, min, max) => Math.min(max, Math.max(min, x));
  const norm = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  // Keep the frame while the exact same compiled paths remain loaded.
  const savedBoxes = new WeakMap();

  // Keep the original stroke order and whole strokes. Never bridge a gap in a box.
  function groups(box, bounds) {
    const ranges = [];
    bounds.forEach(([left, top, right, bottom], i) => {
      if (left < box.x || top < box.y || right > box.x + box.w || bottom > box.y + box.h) return;
      if (ranges.at(-1)?.[1] === i - 1) ranges.at(-1)[1] = i;
      else ranges.push([i, i]);
    });
    return ranges;
  }

  function open(v, opener) {
    if (!v || v.printRangeLocked || v.isPaused || !v.strokes.length || byId('precision-sim')) return;
    const source=v.strokes, page = v.simulationPageKey;
    let strokes=source;
    const width = v.pageWidth, height = v.pageHeight;
    const modal = document.createElement('dialog');
    modal.id = 'precision-sim';
    modal.setAttribute('translate', 'no');
    modal.setAttribute('aria-labelledby', 'ps-title');
    const el = key => modal.querySelector('#ps-' + key);
    modal.innerHTML = `
      <header><h2 id="ps-title">${tr('Симуляция и допечатка','Playback and reprint')}</h2>
        <button id="ps-close" aria-label="${tr('Закрыть','Close')}">✕</button></header>
      <div class="ps-work">
        <div id="ps-desk"><canvas id="ps-sheet" role="img" aria-label="${tr('Лист с траекториями пера','Page with pen paths')}"></canvas></div>
        <div class="ps-settings">
          <div class="ps-line"><strong>${width} × ${height} ${tr('мм','mm')}</strong>
            <select id="ps-zoom" aria-label="${tr('Масштаб','Zoom')}"><option value="1">${tr('Весь лист','Fit page')}</option><option value="2">200%</option><option value="4">400%</option></select></div>
          <h3>${tr('Ход пера','Pen motion')}</h3>
          <p>${tr('Пробный просмотр без плоттера. Время условное.','Offline preview. Timing is approximate.')}</p>
          <div class="ps-line"><button id="ps-play"></button>
            <select id="ps-speed" aria-label="${tr('Скорость','Speed')}">${[1, 4, 16, 64].map(x => '<option value="'+x+'">'+x+'×</option>').join('')}</select></div>
          <input id="ps-seek" type="range" min="0" max="10000" value="0" aria-label="${tr('Позиция пера','Pen position')}">
          <div class="ps-line"><span id="ps-step"></span><span id="ps-progress"></span></div>
          <div id="ps-readout" hidden></div>
          <details id="ps-model" hidden><summary>${tr('Виртуальная бумага','Virtual paper')}</summary>
            <label>${tr('Касание от поднятого пера, мм','Contact travel from pen up, mm')}<input id="ps-contact" type="number" step="0.05" min="0" max="200" value="0"></label>
            <label><input id="ps-ink" type="checkbox" checked> ${tr('Имитация чернил','Simulate ink')}</label>
            <p>${tr('Штрихи выше порога не оставят след. Это модель, настройки плоттера не меняются.','The pen leaves no ink above the contact threshold. This model does not affect the machine.')}</p>
          </details>
          <hr>
          <h3>${tr('Допечатка','Reprint')}</h3>
          <select id="ps-kind" aria-label="${tr('Режим выбора','Selection mode')}">
            <option value="box">${tr('Обвести рамкой','Draw a box')}</option>
            <option value="char">${tr('Одна буква','One letter')}</option>
            <option value="from">${tr('С буквы до конца','From letter to end')}</option>
            <option value="line">${tr('Строка текста','Text line')}</option>
          </select>
          <p>${tr('Обведите участок на листе. Войдут только целые штрихи. Синим показан выбранный диапазон.','Drag a box on the page. Only complete strokes are included. Blue marks the selected range.')}</p>
          <details><summary>${tr('Границы в миллиметрах','Bounds in millimetres')}</summary>
            <div class="ps-coords">${['X','Y',tr('Ширина','Width'),tr('Высота','Height')].map((label,i)=>`<label>${label}<input type="number" step="any" min="0" max="${i%2?height:width}" id="ps-${'xywh'[i]}"></label>`).join('')}</div>
          </details>
          <div id="ps-info" role="status"></div>
          <label id="ps-combine" hidden><input type="checkbox" checked id="ps-all"> ${tr('Все части одним заданием','All parts in one job')}</label>
          <select id="ps-groups" aria-label="${tr('Диапазон','Range')}" hidden></select>
          <button id="ps-apply" disabled>${tr('Выбрать для печати','Set print range')}</button>
          <button id="ps-reset">${tr('Сбросить рамку','Clear selection')}</button>
          <p>${tr('Печать запускается отдельно в основной панели.','Start printing separately from the main panel.')}</p>
        </div>
      </div>`;
    document.body.append(modal);
    modal.showModal();
    const canvas = el('sheet'), ctx = canvas.getContext('2d');
    const base = document.createElement('canvas'), bg = base.getContext('2d');
    const ink = document.createElement('canvas'), pen = ink.getContext('2d');
    const play = el('play'), seek = el('seek'), speed = el('speed');
    const vp=window.virtualPaper, fullMotion=vp?.timing(v.gcode,strokes);
    let motion=fullMotion,ticket=0;
    el('model').hidden=el('readout').hidden=!motion;
    el('kind').hidden=!vp||!v.stats?.character_ranges?.length;
    const settings={min:0,ink:true};
    function redrawInk(){
      settings.min=clamp(Number(el('contact').value)||0,0,200);settings.ink=el('ink').checked;
      clearInk();paint();
    }
    el('contact').oninput=el('ink').onchange=redrawInk;
    speed.value = '16';
    // Use the very same page origin and rotation as the normal print preview.
    v._applyPrintTransform(ctx, 1);
    const projection = ctx.getTransform();
    const bounds = [], originalLengths = [];
    let lengths=originalLengths;
    for (const stroke of strokes) {
      let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity, length = 0;
      stroke.forEach(([x, y], i) => {
        const u = projection.a*x + projection.c*y + projection.e;
        const w = projection.b*x + projection.d*y + projection.f;
        left = Math.min(left,u); right = Math.max(right,u);
        top = Math.min(top,w); bottom = Math.max(bottom,w);
        if (i) length += norm(stroke[i], stroke[i-1]);
      });
      bounds.push([left,top,right,bottom]); lengths.push(length);
    }
    let start, end, scale, box, drag, ranges = [], total, tickId, last, position, painted;
    const time = [], arrival = [];
    const write = Math.max(1, Number(byId('cfg-feed')?.value) || 8000) / 60;
    const travel = Math.max(1, Number(byId('cfg-travel')?.value) || 10000) / 60;
    function draw(c, stroke, fraction = 1, length = 0) {
      let p = stroke[0], remain = fraction * length;
      c.beginPath(); c.moveTo(...p);
      for (let j = 1; j < stroke.length; j++) {
        const next = stroke[j];
        if (fraction < 1) {
          const d = norm(next,p);
          if (d > remain) {
            p = [p[0]+(next[0]-p[0])*remain/d,p[1]+(next[1]-p[1])*remain/d];
            c.lineTo(...p); break;
          }
          remain -= d;
        }
        c.lineTo(...next); p = next;
      }
      c.stroke(); return p;
    }
    function prepare(c) {
      c.resetTransform(); c.scale(scale, scale);
      c.transform(projection.a,projection.b,projection.c,projection.d,projection.e,projection.f);
      c.lineJoin = c.lineCap = 'round'; c.lineWidth = Math.max(.31, 1.25/scale);
    }
    function clearInk() {
      pen.resetTransform(); pen.clearRect(0,0,ink.width,ink.height); prepare(pen);
      pen.strokeStyle = '#0958a3'; painted = start;
    }
    function paint() {
      let i = start, high = end;
      while (i < high) {
        const mid = Math.floor((i + high) / 2);
        if (time[mid] < position) i = mid + 1; else high = mid;
      }
      if (painted > i) clearInk();
      while (painted < i) {
        if(motion)vp.paint(pen,strokes[painted],motion[painted],strokes[painted].length-1,settings,scale);
        else draw(pen, strokes[painted]);
        painted++;
      }
      ctx.resetTransform(); ctx.drawImage(base,0,0); ctx.drawImage(ink,0,0); prepare(ctx);
      let down = position >= arrival[i];
      let dot,phase;
      if (motion) {
        const row=motion[i], pos=vp.state(row,position+motion[start].at,strokes[i]);
        down=pos.phase===2&&Math.abs(pos.z-row.up)>=settings.min;
        dot=pos.pt;
        phase=[tr('Переезд','Travel'),tr('Опускание','Lowering'),down?tr('Письмо','Writing'):tr('Без следа','No ink'),tr('Подъём','Lifting')][pos.phase];
        if(pos.phase>=2)vp.paint(ctx,strokes[i],row,pos.n,settings,scale);
        el('readout').textContent='X '+dot[0].toFixed(2)+'    Y '+dot[1].toFixed(2)+'    Z '+pos.z.toFixed(2)+' '+tr('мм','mm');
      } else if (down) {
        ctx.strokeStyle = pen.strokeStyle;
        dot = draw(ctx,strokes[i],(position-arrival[i])/(time[i]-arrival[i]), lengths[i]);
      } else {
        const p = i === start ? [0,0] : strokes[i-1].at(-1), q = strokes[i][0];
        const t = i === start ? 0 : time[i-1];
        const f = clamp((position-t)/Math.max(.000001,arrival[i]-t),0,1);
        dot = [p[0]+(q[0]-p[0])*f, p[1]+(q[1]-p[1])*f];
      }
      ctx.beginPath(); ctx.arc(...dot, Math.max(1.05,6/scale),0,Math.PI*2);
      ctx.fillStyle = down ? '#075a42' : '#ab4500'; ctx.fill();
      ctx.strokeStyle = '#fff'; ctx.lineWidth = 1.7/scale; ctx.stroke();
      if (box) {
        ctx.resetTransform(); ctx.scale(scale,scale);
        ctx.fillStyle = '#1984d716'; ctx.fillRect(box.x,box.y,box.w,box.h);
        ctx.strokeStyle = '#0566c0'; ctx.lineWidth = 3/scale;
        ctx.strokeRect(box.x,box.y,box.w,box.h);
      }
      seek.value = Math.round(position / total * 10000);
      el('step').textContent = (phase || (down ? tr('Письмо','Writing') : tr('Переезд','Travel'))) + ' · ' + (i+1) + '/' + strokes.length;
      el('progress').textContent = Math.floor(position / total * 100) + '%';
    }
    function resize() {
      const desk = el('desk');
      const s = Math.max(.1, Math.min((desk.clientWidth-34)/width,(desk.clientHeight-34)/height)) * Number(el('zoom').value);
      scale = Math.min(s*Math.max(devicePixelRatio,2),4096/Math.max(width,height));
      canvas.style.width = width*s + 'px'; canvas.style.height = height*s + 'px';
      for (const c of [base,ink,canvas]) {
        c.width = Math.ceil(width*scale); c.height = Math.ceil(height*scale);
      }
      bg.fillStyle = '#fff'; bg.fillRect(0,0,base.width,base.height);
      if(v.stats?.paper_view){
        bg.save();bg.scale(scale,scale);window.arcticPaper?.paint(bg,v.stats.paper_view,scale);bg.restore();
      }
      prepare(bg);
      if(strokes!==source){
        bg.strokeStyle='#d8dfe6';source.forEach(stroke=>draw(bg,stroke));
      }
      strokes.forEach((stroke,i)=>{
        bg.strokeStyle = i >= start && i <= end ? '#7694ae' : '#d8dfe6'; draw(bg,stroke);
      });
      clearInk(); paint();
    }
    function stop() {
      cancelAnimationFrame(tickId); tickId = null;
      play.textContent = position >= total ? tr('Повторить','Replay') : tr('Смотреть','Play');
    }
    function tick(now) {
      position = Math.min(total, position + Math.max(0,now-last)/1000 * Number(speed.value));
      last = now; paint();
      if (position >= total) stop(); else tickId = requestAnimationFrame(tick);
    }
    play.onclick = () => {
      if (tickId) return stop();
      if (position >= total) position = 0;
      play.textContent = tr('Пауза','Pause');
      last = performance.now(); tickId = requestAnimationFrame(tick);
    };
    seek.oninput = () => {position = total*Number(seek.value)/10000; stop(); paint();};
    function show(a,b,complete) {
      start = a; end = b; total = 0;
      for (let i=start; i<=end; i++) {
        if(motion){
          time[i]=total=motion[i].end-motion[start].at;
          continue;
        }
        const p = i === start ? [0,0] : strokes[i-1].at(-1);
        arrival[i] = total + norm(p,strokes[i][0])/travel;
        time[i] = total = arrival[i] + Math.max(.005,lengths[i]/write);
      }
      position = complete ? total : 0; stop(); resize();
    }
    function setRange() {
      const task=++ticket;
      const multi=ranges.length>1&&el('all').checked;
      el('combine').hidden=ranges.length<=1;
      strokes=source;lengths=originalLengths;motion=fullMotion;
      el('model').hidden=el('readout').hidden=!motion;
      if(multi||(!ranges.length&&v.subset&&!v.subset.stale)){
        const ids=multi?ranges.flatMap(([a,b])=>Array.from({length:b-a+1},(_,i)=>a+i)):v.subset.indices;
        strokes=ids.map(i=>source[i]);lengths=ids.map(i=>originalLengths[i]);
        motion=null;el('model').hidden=el('readout').hidden=true;
        show(0,strokes.length-1,!!ranges.length);
        if(fullMotion&&window.documentTools&&v.generateGCodeFromStrokes){
          v.generateGCodeFromStrokes(source,ids[0],ids.at(-1),ids).then(code=>{
            if(task!==ticket||!modal.open||drag||tickId)return;
            motion=vp.timing(code,strokes);
            el('model').hidden=el('readout').hidden=!motion;
            show(0,strokes.length-1,!!ranges.length);
          }).catch(e=>{if(task===ticket&&modal.open)el('info').textContent=e.message;});
        }
        return;
      }
      const [a,b] = ranges[Number(el('groups').value)] || [v.startStrokeIndex,v.endStrokeIndex];
      show(a,b,!!ranges.length);
    }
    const fields = [...'xywh'].map(el);
    function choose(rect, selected = 0) {
      box = rect;
      const valid = rect && rect.w > 0 && rect.h > 0 && rect.x >= 0 && rect.y >= 0 &&
        rect.x + rect.w <= width+1e-6 && rect.y + rect.h <= height+1e-6;
      ranges = valid ? groups(box,bounds) : [];
      const select = el('groups');
      const options = document.createDocumentFragment();
      ranges.forEach(([a,b],i) => options.append(new Option(tr('Штрихи ','Strokes ') + (a+1) + ' - ' + (b+1),i)));
      select.replaceChildren(options);
      if (ranges[selected]) select.selectedIndex = selected;
      select.hidden = !ranges.length;
      el('apply').disabled = !ranges.length;
      el('reset').disabled = !box;
      el('info').textContent = !rect ? '' : !valid ? tr('Проверьте границы листа.','Check page bounds.') :
        !ranges.length ? tr('Нет целых штрихов. Увеличьте рамку.','No complete strokes. Enlarge the box.') :
        ranges.length > 1 ? tr('Частей в рамке · ','Ranges inside · ')+ranges.length+
          tr('   Штрихов · ','   Strokes · ')+ranges.reduce((n,[a,b])=>n+b-a+1,0) : tr('Штрихов ','Strokes ') + (ranges[0][1]-ranges[0][0]+1);
      setRange();
    }
    fields.forEach(input=>input.onchange=()=>{
      const [x,y,w,h] = fields.map(f=>f.valueAsNumber);
      choose({x,y,w,h});
    });
    function point(ev) {
      const r = canvas.getBoundingClientRect();
      return [clamp((ev.clientX-r.left)/r.width*width,0,width),clamp((ev.clientY-r.top)/r.height*height,0,height)];
    }
    canvas.onpointerdown = ev => {
      if (ev.button !== 0 || drag) return;
      if(el('kind').value!=='box'){
        stop();box=null;savedBoxes.delete(source);
        const record=vp.chooseCharacter(v.stats.character_ranges,bounds,...point(ev),el('kind').value,source.length);
        ranges=record?.intervals||[];
        const select=el('groups');
        select.replaceChildren(...ranges.map(([a,b],i)=>new Option(tr('Штрихи ','Strokes ')+(a+1)+' - '+(b+1),i)));
        select.hidden=ranges.length<2;
        el('apply').disabled=!ranges.length;el('reset').disabled=!ranges.length;
        el('info').textContent=record?tr('Буква «','Letter “')+record.ch+tr('», строка ','”, line ')+(record.row+1)+
          (ranges.length>1?tr('. Частей · ','. Parts · ')+ranges.length:''):tr('Нажмите ближе к букве.','Click closer to a letter.');
        setRange();return;
      }
      stop(); drag = {from:point(ev), id:ev.pointerId, previous:box};
      canvas.setPointerCapture(ev.pointerId);
      el('apply').disabled = true;
    };
    canvas.onpointermove = ev=>{
      if (drag?.id !== ev.pointerId) return;
      const [a,b] = drag.from,[x,y] = point(ev);
      box = {x:Math.min(a,x),y:Math.min(b,y),w:Math.abs(x-a),h:Math.abs(y-b)}; paint();
    };
    canvas.onpointerup = ev=>{
      if (drag?.id !== ev.pointerId) return;
      canvas.onpointermove(ev); drag = null;
      fields.forEach((field,i)=>field.value = +Object.values(box)[i].toFixed(4));
      choose(box);
    };
    canvas.onlostpointercapture = ev=>{
      if (drag?.id === ev.pointerId) {box = drag.previous; drag = null; choose(box);}
    };
    el('groups').onchange = ()=>{el('all').checked=false;setRange();};
    el('all').onchange = setRange;
    el('kind').onchange=()=>{
      const byBox=el('kind').value==='box';
      fields[0].closest('details').hidden=!byBox;
      el('kind').nextElementSibling.textContent=byBox?tr('Обведите целые штрихи.','Enclose complete strokes.'):tr('Нажмите на букву в тексте.','Click a letter in the text.');
      el('reset').click();choose(null);
    };
    el('zoom').onchange = resize;
    el('reset').onclick = () => { savedBoxes.delete(source); fields.forEach(f=>f.value=''); choose(null); };
    el('close').onclick = () => modal.close();
    el('apply').onclick = () => {
      if (drag || !ranges.length || v.printRangeLocked || v.isPaused) return;
      if (page !== v.simulationPageKey || v.strokes !== source) {
        el('info').textContent = tr('Лист изменился. Откройте просмотр снова.','Page changed. Reopen this preview.');
        el('apply').disabled = true; return;
      }
      if (box && ranges.length > 1) savedBoxes.set(source,{box,selected:el('groups').selectedIndex,all:el('all').checked});
      else savedBoxes.delete(source);
      if(!v.setPrintGroups(ranges.length>1&&el('all').checked?ranges:[[start,end]]))return;
      modal.close();
    };
    const observer = new ResizeObserver(resize);
    const guard = setInterval(()=>{if(v.printRangeLocked || v.isPaused)modal.close();},150);
    modal.onclose = () => {
      stop(); clearInterval(guard); observer.disconnect(); modal.remove(); opener.focus();
    };
    const saved = savedBoxes.get(source);
    el('all').checked=saved?.all??true;
    if (saved) fields.forEach((f,i)=>f.value=+Object.values(saved.box)[i].toFixed(4));
    choose(saved?.box || null,saved?.selected);
    observer.observe(el('desk'));
  }
  function init() {
    const pick = byId('btn-pick-print-end');
    if (window.PERO_TEXT_DRAFT || !pick || byId('precision-sim-open')) return;
    const opener = document.createElement('button');
    opener.type = 'button'; opener.id = 'precision-sim-open';
    opener.className = 'btn btn-sm btn-tool';
    opener.setAttribute('translate','no'); opener.setAttribute('aria-haspopup','dialog');
    const sync = () => {
      const v=window.visualizer;
      opener.disabled=v?!!(v.printRangeLocked||v.isPaused||!v.strokes?.length):pick.disabled;
    };
    const translate = () => {opener.textContent = tr('Симуляция и рамка','Playback and area');};
    opener.onclick = () => open(window.visualizer,opener);
    pick.after(opener); sync(); translate();
    new MutationObserver(sync).observe(pick,{attributes:true,attributeFilter:['disabled']});
    window.addEventListener('pero-language-change',translate);
  }
  if(document.readyState === 'loading') document.addEventListener('DOMContentLoaded',init);
  else init();
})();
