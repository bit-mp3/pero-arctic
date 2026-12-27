/* Fine editing of the active glyph. The draft stays isolated until Apply. */
(() => {
  'use strict';
  if (window.PeroGlyphNodes) return;
  const builder=()=>window.fontBuilder || window.fontStudio;
  const t=(ru,en)=>(window.PeroI18n?.code || document.documentElement.lang)==='en'?en:ru;
  const clone=v=>JSON.parse(JSON.stringify(v));
  const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
  const bound=(x,min,max)=>Math.min(max,Math.max(min,x));
  const round=x=>Math.round(x*1000)/1000;
  const numeric=p=>Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1]);
  function anchor(g,side) {
    const join=g['join_'+side];
    const p=join?.point || (Array.isArray(join)?join:g[side+'_point']);
    if (!numeric(p)) return null;
    const h=join?.handle;
    return {point:p,handle:numeric(h)?h:[p[0]+(side==='in'?-2:2),p[1]]};
  }
  function setAnchor(g,side,point,handle) {
    // Desktop draws join_* and the offline workshop also reads *_point.
    if (!point) {
      delete g['join_'+side];delete g[side+'_point'];
      if (!anchor(g,'in') && !anchor(g,'out')) {
        g.connections_enabled=false; g.connections_disabled=true;
      }
      return;
    }
    g.connections_enabled=true; g.connections_disabled=false;
    g['join_'+side]={point:point.slice(),handle:handle.slice()};
    g[side+'_point']=point.slice();
  }
  function nearest(p,a,b) {
    const dx=b[0]-a[0],dy=b[1]-a[1];
    const f=bound(((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy||1),0,1);
    return [a[0]+f*dx,a[1]+f*dy];
  }
  function joined(a,b) {
    // Keep the first stroke's order when distances tie. Reversing either
    // stroke is allowed only inside this explicit merge operation.
    let best;
    for (const flipA of [false,true]) for (const flipB of [false,true]) {
      const gap=dist(a[flipA?0:a.length-1],b[flipB?b.length-1:0]);
      if (!best || gap<best.gap) best={gap,flipA,flipB};
    }
    const left=best.flipA?a.slice().reverse():a;
    const right=best.flipB?b.slice().reverse():b;
    return {stroke:left.concat(best.gap<.001?right.slice(1):right),index:left.length-1};
  }

  function markup() {
    const button=(id,label,extra='')=>'<button type="button" id="gn-'+id+'" '+extra+'>'+label+'</button>';
    const input=(key,label)=>'<label>'+label+'<input id="gn-'+key+'" name="gn-'+key+'" type="number" step="0.1" inputmode="decimal" autocomplete="off"></label>';
    return [
      '<header><h2 id="gn-title">'+t('Узлы буквы','Glyph nodes')+' <span id="gn-letter"></span></h2>',
      '<span id="gn-variant"></span>',
      button('close','×','aria-label="'+t('Закрыть без сохранения','Close without saving')+'"'),'</header>',
      '<div class="gn-body"><div class="gn-work"><div class="gn-toolbar">',
      button('undo',t('Назад','Undo'),'aria-keyshortcuts="Control+z"'),
      button('redo',t('Повторить','Redo'),'aria-keyshortcuts="Control+y"'),
      '<span class="gn-space"></span>',button('out','−','aria-label="'+t('Уменьшить','Zoom out')+'"'),
      button('fit','100%','title="'+t('Вписать букву','Fit glyph')+'"'),
      button('in','+','aria-label="'+t('Увеличить','Zoom in')+'"'),'</div>',
      '<div class="gn-board"><canvas id="gn-canvas" tabindex="0" role="img" aria-label="'+
        t('Узлы буквы. Стрелки перемещают выбранную точку.','Glyph nodes. Arrow keys move the selected point.')+
        '" aria-describedby="gn-help"></canvas></div>',
      '<div class="gn-caption" id="gn-help">'+
        t('Тяните точки. Двойной щелчок по линии добавит узел. Тяните фон для перемещения.','Drag points. Double-click a line to insert a node. Drag the background to pan.')+'</div></div>',
      '<section class="gn-inspector" aria-label="'+t('Параметры точки','Point properties')+'">',
      '<div class="gn-tools" role="group" aria-label="'+t('Выбор точки','Point selection')+'">',
      button('nodes',t('Узлы','Nodes')),button('entry',t('Вход','Entry')),button('exit',t('Выход','Exit')),'</div>',
      '<div id="gn-point-controls"><label>'+t('Штрих','Stroke')+'<select id="gn-stroke" name="gn-stroke"></select></label>',
      '<div class="gn-nav">'+button('prev','←','aria-label="'+t('Предыдущий узел','Previous node')+'"'),
      '<input type="number" inputmode="numeric" name="gn-index" id="gn-index" min="1" step="1" aria-label="'+t('Номер узла','Node number')+'">',
      '<span id="gn-length"></span>',button('next','→','aria-label="'+t('Следующий узел','Next node')+'"'),'</div></div>',
      '<div id="gn-anchor-controls" class="gn-pair">'+button('point',t('Точка','Point'))+button('handle',t('Направление','Direction'))+'</div>',
      '<div class="gn-pair">'+input('x','X')+input('y','Y')+'</div>',
      '<label class="gn-snap"><input type="checkbox" name="gn-snap" id="gn-snap">'+t('Привязка с шагом 0,5','Snap at 0.5 units')+'</label>',
      '<div id="gn-actions">',
      '<div class="gn-pair">'+button('add',t('Вставить узел','Insert node'))+button('remove',t('Удалить узел','Delete node'))+'</div>',
      '<div class="gn-pair">'+button('new',t('Новый штрих','New stroke'))+button('split',t('Разделить','Split'))+'</div>',
      '<div class="gn-merge"><label>'+t('Объединить со штрихом','Join to stroke')+'<select id="gn-other" name="gn-other"></select></label>',
      button('merge',t('Объединить','Join'))+'</div>',
      '<p>'+t('Соединяются ближайшие концы. Разделить можно по внутреннему узлу.','Join connects the closest ends. Select an interior node to split.')+'</p>',
      button('delete',t('Удалить штрих','Delete stroke')),
      '</div><div id="gn-link-actions"><p>'+t('Точка задаёт место соединения букв. Направление меняет изгиб связки.','The point locates the join. The direction handle controls its curve.')+'</p>',
      button('clear',t('Удалить связку','Remove join')),'</div></section></div>',
      '<footer><span id="gn-status" role="status" aria-live="polite"></span>',
      button('cancel',t('Отмена','Cancel')),button('apply',t('Применить','Apply')),'</footer>'
    ].join('');
  }

  function open() {
    const b=builder();
    if (!b || b.isDrawing || document.getElementById('glyph-nodes')) return;
    b.syncInheritedVariants?.();
    const key=b.getCurrentGlyphKey(), font=b.fontData;
    const original=clone(b.getCurrentGlyph());
    const d=document.createElement('dialog');
    d.id='glyph-nodes'; d.setAttribute('translate','no'); d.setAttribute('aria-labelledby','gn-title');
    d.innerHTML=markup();
    document.body.append(d);
    const $=id=>d.querySelector('#gn-'+id), c=$('canvas'), ctx=c.getContext('2d');
    const history=[],future=[];
    let g=clone(original), s=0, i=0, side=null, handle=false, drag=null, saving=false;
    let zoom=1, center=[6,6], fitScale=1, width=0, height=0, oldCount=-1, oldStroke=-1;
    g.strokes=(g.strokes||[]).filter(st=>st.length);
    const line=()=>g.strokes[s];
    const point=()=>side?anchor(g,side)?.[handle?'handle':'point']:line()?.[i];
    const project=p=>[width/2+(p[0]-center[0])*fitScale*zoom,height/2-(p[1]-center[1])*fitScale*zoom];
    const unproject=p=>[(p[0]-width/2)/(fitScale*zoom)+center[0],(height/2-p[1])/(fitScale*zoom)+center[1]];
    const position=e=>{const r=c.getBoundingClientRect();return [e.clientX-r.left,e.clientY-r.top];};
    const snap=p=>p.map(n=>bound($('snap').checked?Math.round(n*2)/2:round(n),-500,500));
    function status(text) {$('status').textContent=text;}
    function fit() {
      const extra=['in','out'].flatMap(a=>{const v=anchor(g,a);return v?[v.point,v.handle]:[];});
      let left=0, right=g.width||12, bottom=-5, top=21;
      for (const list of [...g.strokes,extra]) for (const [x,y] of list) {
        left=Math.min(x,left);right=Math.max(x,right);bottom=Math.min(y,bottom);top=Math.max(y,top);
      }
      center=[(left+right)/2,(top+bottom)/2]; zoom=1;
      fitScale=Math.max(.25,Math.min(width/(right-left+7),height/(top-bottom+5)));
    }
    function draw() {
      if (!width || !height) return;
      ctx.fillStyle='white';ctx.fillRect(0,0,width,height);
      const segment=(a,b,color,widthPx=1,dash=[])=>{
        ctx.strokeStyle=color;ctx.lineWidth=widthPx;ctx.setLineDash(dash);ctx.beginPath();
        ctx.moveTo(...a);ctx.lineTo(...b);ctx.stroke();ctx.setLineDash([]);
      };
      const dot=(pt,r,color,border)=>{
        ctx.beginPath();ctx.arc(...pt,r,0,Math.PI*2);ctx.fillStyle=color;ctx.fill();
        if (border) {ctx.strokeStyle=border;ctx.lineWidth=1.6;ctx.stroke();}
      };
      const scale=fitScale*zoom;
      const start=unproject([0,height]), end=unproject([width,0]);
      if (scale>8) {
        for (let x=Math.ceil(start[0]);x<=end[0];x++) {
          const px=project([x,0])[0];
          segment([px,0],[px,height],'#ecf0f3');
        }
        for (let y=Math.ceil(start[1]);y<=end[1];y++) {
          const py=project([0,y])[1];
          segment([0,py],[width,py],'#ecf0f3');
        }
      }
      for (const x of [0,g.width||12]) {
        const px=project([x,0])[0];segment([px,0],[px,height],'#8baac9',1,[4,4]);
      }
      ctx.font='12px "Segoe UI",sans-serif';
      for (const y of [20,10,0,-8]) {
        const py=project([0,y])[1], color=y===0?'#27925c':'#88a4bb';
        segment([0,py],[width,py],color,y===0?1.7:1,y===0?[]:[4,4]);
        ctx.fillStyle=y===0?'#167548':'#516e8b';ctx.fillText(String(y),7,py-5);
      }
      ctx.lineCap=ctx.lineJoin='round';
      g.strokes.forEach((st,j)=>{
        const active=j===s && !side, color=active?'#105caa':'#5b7792';
        ctx.strokeStyle=color;ctx.lineWidth=active?2.7:2.1;ctx.beginPath();
        st.forEach((p,k)=>ctx[k?'lineTo':'moveTo'](...project(p)));
        ctx.stroke();
        st.forEach((p,k)=>{
          const endpoint=k===0||k===st.length-1;
          dot(project(p),endpoint?4.7:active?3.7:2.4,endpoint?color:'#fff',color);
        });
      });
      for (const a of ['in','out']) {
        const link=anchor(g,a);
        if (!link) continue;
        const p=project(link.point),h=project(link.handle),color=a==='in'?'#097548':'#b53c21';
        segment(p,h,color,2,[4,3]);dot(p,5.6,color,'#fff');dot(h,4.5,'white',color);
        ctx.fillStyle=color;ctx.fillText(a==='in'?t('Вход','Entry'):t('Выход','Exit'),h[0]+7,h[1]-6);
      }
      if (point()) {
        const p=project(point());
        ctx.beginPath();ctx.arc(...p,9,0,Math.PI*2);
        ctx.lineWidth=2.2;ctx.strokeStyle='#d67300';ctx.stroke();
        dot(p,4.8,'#d67300','#fff');
      }
    }
    function resize() {
      const box=c.parentElement.getBoundingClientRect();
      width=Math.max(1,box.width);height=Math.max(1,box.height);
      const dpr=bound(devicePixelRatio||1,1,3);
      c.width=Math.round(width*dpr);c.height=Math.round(height*dpr);
      ctx.setTransform(dpr,0,0,dpr,0,0);fit();draw();zoomUI();
    }
    function zoomUI() {
      $('fit').textContent=Math.round(zoom*100)+'%';
      $('out').disabled=zoom<=.5; $('in').disabled=zoom>=8;
    }
    function magnify(ratio,origin) {
      const pivot=origin || (point()?project(point()):[width/2,height/2]);
      const old=unproject(pivot);
      zoom=bound(zoom*ratio,.5,8);
      const now=unproject(pivot);
      center=[center[0]+old[0]-now[0],center[1]+old[1]-now[1]];
      zoomUI();draw();
    }


    const state=()=>({g:clone(g),s,i,side,handle});
    function restore(snapshot) {
      ({g,s,i,side,handle}=snapshot);
      oldCount=-1;refresh();
    }
    function push(snapshot) {
      if (JSON.stringify(snapshot.g)===JSON.stringify(g)) return false;
      history.push(snapshot);
      if (history.length>60) history.shift();
      future.length=0;return true;
    }
    function edit(fn) {
      if (saving || drag) return;
      const before=state();fn();push(before);refresh();
    }
    function step(from,to) {
      if (!from.length || saving || drag) return;
      to.push(state());restore(from.pop());
    }
    function coordinates() {
      const current=point();
      for (const [j,key] of ['x','y'].entries()) {
        $(key).disabled=!current;
        $(key).value=current?String(round(current[j])):'';
      }
    }
    function refresh() {
      s=bound(s,0,Math.max(0,g.strokes.length-1));
      i=bound(i,0,Math.max(0,(line()?.length||0)-1));
      for (const [id,yes] of [['nodes',!side],['entry',side==='in'],['exit',side==='out'],
        ['point',!handle],['handle',handle]]) $(id).setAttribute('aria-pressed',String(yes));
      $('point-controls').hidden=$('actions').hidden=!!side;
      $('anchor-controls').hidden=$('link-actions').hidden=!side;
      const count=g.strokes.length, n=line()?.length||0;
      if (oldCount!==count || oldStroke!==s) {
        $('stroke').replaceChildren();$('other').replaceChildren();
        g.strokes.forEach((st,j)=>{
          const label=t('Штрих ','Stroke ')+(j+1);
          $('stroke').add(new Option(label,String(j)));
          if (j!==s) $('other').add(new Option(label,String(j)));
        });
        oldCount=count;oldStroke=s;
      }
      $('stroke').value=String(s);$('index').value=n?String(i+1):'';
      $('index').max=String(n||1);$('length').textContent='/ '+n;
      $('prev').disabled=!n||i<=0;$('next').disabled=!n||i>=n-1;
      $('stroke').disabled=$('index').disabled=$('delete').disabled=!n;
      $('split').disabled=!n||i<=0||i>=n-1;
      $('add').disabled=!n;$('remove').disabled=n<2;
      $('merge').disabled=$('other').disabled=count<2;
      $('undo').disabled=!history.length;$('redo').disabled=!future.length;
      $('apply').disabled=saving||JSON.stringify(g)===JSON.stringify(original);
      coordinates();draw();
      status(count?t('Штрихов ','Strokes ')+count+' · '+t('узлов ','nodes ')+g.strokes.reduce((a,line)=>a+line.length,0):
        t('Создайте первый штрих.','Create the first stroke.'));
    }
    function selectStroke(j,index=0) {
      side=null;handle=false;s=j;i=index;refresh();
    }
    function selectAnchor(name) {
      edit(()=>{
        side=name; handle=false;
        const existing=anchor(g,name), entry=name==='in';
        const p=existing?.point || (entry?g.strokes[0]?.[0]:g.strokes.at(-1)?.at(-1)) ||
          [entry?0:(g.width||12),0];
        if (!existing || g.connections_disabled || !g.connections_enabled)
          setAnchor(g,name,p,existing?.handle||[p[0]+(entry?-2:2),p[1]]);
      });
    }
    function relocate(q) {
      const p=point();
      if (!p) return;
      const next=snap(q);
      if (side) {
        const a=anchor(g,side);
        if (handle) setAnchor(g,side,a.point,next);
        else setAnchor(g,side,next,a.handle.map((v,k)=>round(v+next[k]-p[k])));
      } else {
        const old=line()[i];
        line()[i]=[...next,...old.slice(2)];
      }
    }
    function addPoint(j,k,p) {
      edit(()=>{
        s=j;i=k+1;side=null;handle=false;
        line().splice(i,0,snap(p));
      });
    }
    function hit(pos) {
      let best=14, target=null;
      function visit(point,match) {
        const gap=dist(pos,project(point));
        if (gap<best) {best=gap;target=match;}
      }
      const links=()=>{
        for (const name of ['in','out']) {
          const a=anchor(g,name);
          if (!a) continue;
          visit(a.point,{s,i,side:name,handle:false});
          visit(a.handle,{s,i,side:name,handle:true});
        }
      };
      if (side) links();
      g.strokes.forEach((st,j)=>st.forEach((p,k)=>visit(p,{s:j,i:k,side:null,handle:false})));
      if (!side) links();
      return target;
    }
    c.onpointerdown=e=>{
      if (e.button!==0 || drag || saving) return;
      e.preventDefault();c.focus({preventScroll:true});
      const start=position(e), target=hit(start);
      if (target) {({s,i,side,handle}=target);refresh();}
      drag={id:e.pointerId,start,center:center.slice(),before:state(),p:target?point().slice():null};
      c.setPointerCapture(e.pointerId);
      c.style.cursor=target?'grabbing':'move';
    };
    c.onpointermove=e=>{
      const pos=position(e);
      if (!drag) {c.style.cursor=hit(pos)?'grab':'default';return;}
      if (drag.id!==e.pointerId) return;
      const dx=(pos[0]-drag.start[0])/(fitScale*zoom),dy=(pos[1]-drag.start[1])/(fitScale*zoom);
      if (drag.p) {relocate([drag.p[0]+dx,drag.p[1]-dy]);coordinates();}
      else center=[drag.center[0]-dx,drag.center[1]+dy];
      draw();
    };
    c.onpointerup=e=>{
      if (!drag || e.pointerId!==drag.id) return;
      const old=drag; drag=null;
      if (old.p) push(old.before);
      refresh(); c.style.cursor='default';
    };
    c.onpointercancel=e=>{
      if (!drag || e.pointerId!==drag.id) return;
      const old=drag;drag=null;center=old.center;restore(old.before);
    };
    c.ondblclick=e=>{
      const p=unproject(position(e));
      let best=13/(fitScale*zoom), target=null;
      g.strokes.forEach((st,j)=>{
        for (let k=1;k<st.length;k++) {
          const q=nearest(p,st[k-1],st[k]),gap=dist(q,p);
          if (gap<best && dist(q,st[k-1])>.015 && dist(q,st[k])>.015) {target=[j,k-1,q];best=gap;}
        }
      });
      if (target) addPoint(...target);
    };
    c.addEventListener('wheel',e=>{
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();magnify(e.deltaY<0?1.2:1/1.2,position(e));
    },{passive:false});
    $('nodes').onclick=()=>selectStroke(s,i);
    $('entry').onclick=()=>selectAnchor('in');
    $('exit').onclick=()=>selectAnchor('out');
    $('point').onclick=()=>{handle=false;refresh();};
    $('handle').onclick=()=>{handle=true;refresh();};
    $('clear').onclick=()=>edit(()=>{setAnchor(g,side,null);side=null;handle=false;});
    $('stroke').onchange=()=>selectStroke(Number($('stroke').value));
    $('prev').onclick=()=>selectStroke(s,i-1);$('next').onclick=()=>selectStroke(s,i+1);
    $('index').onchange=()=>selectStroke(s,bound(Math.round(Number($('index').value)),1,line().length)-1);
    for (const [j,id] of ['x','y'].entries()) {
      $(id).onchange=()=>{
        if (!point() || !Number.isFinite($(id).valueAsNumber)) return coordinates();
        const q=point().slice(0,2);q[j]=$(id).valueAsNumber;
        edit(()=>relocate(q));
      };
    }
    $('add').onclick=()=>{
      const k=i===line().length-1?Math.max(0,i-1):i;
      const a=line()[k],z=line()[k+1]||[a[0]+2,a[1]];
      addPoint(s,k,[(a[0]+z[0])/2,(a[1]+z[1])/2]);
    };
    $('remove').onclick=()=>edit(()=>{
      if (line()?.length>1) line().splice(i,1);
    });
    $('new').onclick=()=>edit(()=>{
      side=null;handle=false;
      const mid=snap(center);
      g.strokes.push([[round(mid[0]-2),mid[1]],[round(mid[0]+2),mid[1]]]);
      s=g.strokes.length-1;i=0;
    });
    $('split').onclick=()=>edit(()=>{
      const current=line();
      if (!current || i<=0 || i>=current.length-1) return;
      const tail=clone(current.slice(i));
      current.length=i+1;g.strokes.splice(s+1,0,tail);
    });
    $('merge').onclick=()=>edit(()=>{
      const j=Number($('other').value);
      if (!line() || !g.strokes[j] || s===j) return;
      const merged=joined(line(),g.strokes[j]);
      g.strokes[s]=merged.stroke;i=merged.index;
      g.strokes.splice(j,1);if (j<s) s--;
    });
    $('delete').onclick=()=>edit(()=>{g.strokes.splice(s,1);i=0;});
    $('undo').onclick=()=>step(history,future);
    $('redo').onclick=()=>step(future,history);
    $('fit').onclick=()=>{fit();draw();zoomUI();};
    $('in').onclick=()=>magnify(1.4);
    $('out').onclick=()=>magnify(1/1.4);


    d.addEventListener('keydown',e=>{
      e.stopPropagation();
      if (saving || drag) return;
      if (e.target.matches('input[type=number]') && e.key==='Enter') {
        e.preventDefault();e.target.blur();c.focus();return;
      }
      if (e.target.matches('input,select,textarea')) return;
      if (e.ctrlKey || e.metaKey) {
        if (e.code==='KeyZ' || e.code==='KeyY') {
          e.preventDefault();$(e.code==='KeyY'||e.shiftKey?'redo':'undo').click();
        }
        return;
      }
      if (e.key==='Delete' && e.target===c) {
        e.preventDefault();$(side?'clear':'remove').click();return;
      }
      const step=e.shiftKey?1:$('snap').checked?.5:.1;
      const delta={ArrowLeft:[-step,0],ArrowRight:[step,0],ArrowUp:[0,step],ArrowDown:[0,-step]}[e.key];
      if (delta && point() && e.target===c) {
        e.preventDefault();edit(()=>relocate([point()[0]+delta[0],point()[1]+delta[1]]));
      }
    });
    function close() {if (!saving) d.close();}
    $('close').onclick=$('cancel').onclick=close;
    $('apply').onclick=async()=>{
      if (saving || drag) return;
      if (b.fontData!==font || b.getCurrentGlyphKey()!==key || JSON.stringify(b.getCurrentGlyph())!==JSON.stringify(original)) {
        status(t('Буква изменилась в конструкторе. Откройте редактор заново.','The glyph changed in the workshop. Reopen this editor.'));
        return;
      }
      saving=true;d.querySelector('.gn-body').inert=true;
      $('apply').disabled=$('cancel').disabled=$('close').disabled=true;
      try {
        b.saveUndo();
        const final=clone(g);
        for (const stroke of final.strokes) {
          if (stroke.length===1) stroke.push([round(stroke[0][0]+.12),stroke[0][1]]);
        }
        ArcticGlyphs.replace(b,final);
        b.beginGlyphEdit();b.customizedGlyphs?.add(b.currentChar);b.isDirty=true;
        b.syncInheritedVariants?.();
        b.renderGlyphBoard();b.renderGlyphGrid();b.renderTestPreview();b.updateAnchorUI?.();
        status(t('Сохранение…','Saving…'));
        const ok=await b.checkpointAutosave?.();
        if (ok) {saving=false;d.close();}
        else status(t('Применено. Автосохранение недоступно, скачайте JSON.','Applied. Autosave unavailable, download JSON.'));
      } catch (_) {
        status(t('Проверьте почерк в редакторе и сохраните JSON.','Check the handwriting in the editor and save JSON.'));
      } finally {
        saving=false; $('cancel').disabled=$('close').disabled=false;
      }
    };
    $('letter').textContent=b.currentChar;
    $('variant').textContent=t('Вариант ','Variant ')+b.currentVariant;
    const observer=new ResizeObserver(resize);
    d.oncancel=e=>{if(saving)e.preventDefault();};
    d.onclose=()=>{observer.disconnect();d.remove();document.getElementById('glyph-nodes-open')?.focus({preventScroll:true});};
    d.showModal();observer.observe(c.parentElement);resize();refresh();
    c.focus({preventScroll:true});
  }
  function mount() {
    const b=builder();
    if (!b || document.getElementById('glyph-nodes-open')) return;
    const host=b.canvas?.parentElement.querySelector('.creator-right,.html-right') || document.querySelector('.glyph-tools');
    if (!host) return;
    const button=document.createElement('button');
    button.type='button';button.id='glyph-nodes-open';button.className='btn btn-sm';
    button.setAttribute('aria-haspopup','dialog');button.setAttribute('translate','no');
    const label=()=>{
      button.textContent=t('Узлы','Nodes');
      button.title=t('Изменить точки и штрихи текущей буквы','Edit the points and strokes of this glyph');
    };
    label(); window.addEventListener('pero-language-change',label);
    button.onclick=open;host.append(button);
  }
  window.PeroGlyphNodes={open};
  if (document.readyState==='loading') window.addEventListener('DOMContentLoaded',()=>queueMicrotask(mount));
  else queueMicrotask(mount);
})();

