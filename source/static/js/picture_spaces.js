/* Numbered placement marks and true-size picture sheets share the same document order. */
(() => {
  'use strict';
  const {T, el, btn, input, select} = window.arcticTools;
  const preference = 'arctic.picture-spaces.v1';
  const mm = n => Number(n).toLocaleString(document.documentElement.lang,{maximumFractionDigits:2});
  const round = n => Math.round(n * 1000) / 1000;
  const clamp = (n,low,high) => Math.max(low,Math.min(n,high));
  const usable = s => /^data:image\/(?:png|jpeg|jpg|gif|webp|bmp);base64,/i.test(s || '');
  const overlap = (a,b,gap=0) => a.page === b.page && a.x + a.width + gap > b.x &&
    b.x + b.width + gap > a.x && a.y + a.height + gap > b.y && b.y + b.height + gap > a.y;

  function preferenceMode() {
    try {
      const mode = localStorage.getItem(preference);
      if (mode === 'all' || mode === 'word') return mode;
    } catch {}
    return 'manual';
  }
  function defaultEnabled(word = false) {
    const mode = preferenceMode();
    return mode === 'all' || word === true && mode === 'word';
  }

  function bounds(ed) {
    const left = Math.max(0,ed.marginLeft), top = Math.max(0,ed.marginTop);
    const right = ed.pageWidth - Math.max(0,ed.marginRight), bottom = ed.pageHeight - Math.max(0,ed.marginBottom);
    if (!(right - left > 1 && bottom - top > 1)) throw Error(T('Проверьте поля бумаги.', 'Check the paper margins.'));
    return {left,top,right,bottom,w:right-left,h:bottom-top};
  }

  function obstacles(ed, excluded) {
    const result = [];
    for (const group of [ed.images,ed.tables,ed.formulas,ed.sketches,ed.graphs,ed.codeBlocks]) {
      for (const obj of group || []) {
        if (excluded?.has(obj) || obj.vector?.guide) continue;
        const width = Number(obj.width) || obj.col_widths_mm?.reduce((a,b)=>a+b,0);
        const height = Number(obj.height) || obj.rows * obj.row_height_mm;
        if (!(width > 0 && height > 0)) continue;
        result.push({page:ed.imagePage(obj),x:obj.x,y:obj.y,width,
          height:Math.min(height+(obj.cutout ? 0 : obj.photo_caption?.height_mm || 0),ed.pageHeight-obj.y)});
      }
    }
    return result;
  }

  async function textPositions(ed) {
    if (!ed.text || !window.documentTools) return [];
    try {
      const payload = ed.buildCompilePayload();
      payload.images = payload.images.map(({x,y,width,height,page,wrap,wrap_margin}) => ({x,y,width,height,page,wrap,wrap_margin}));
      const result = await window.documentTools.api('/api/compile-document',{
        ...payload, view_only:true, picture_anchors:true, editor_response:true
      });
      return Array.isArray(result.lines) ? result.lines.filter(a=>Array.isArray(a) && a.length === 5) : [];
    } catch { return []; }
  }

  function targetY(b, item, lines, offset, ed) {
    const meta = item.word;
    let page = offset + meta.page, y = b.top;
    if (meta.offset && lines.length) {
      // The last text baseline before the picture, from this document's handwriting and paper settings.
      let anchor;
      for (const row of lines) {
        if (row[0] >= meta.offset) break;
        anchor = row;
      }
      if (anchor && anchor[2] >= page) {
        page = anchor[2];
        y = Math.max(b.top,anchor[3]+Math.max(3,anchor[4]*.55));
      }
    } else if (meta.preceding_text) {
      const perLine = Math.max(1,Math.floor(b.w/(Math.max(1,ed.fontSize)*.65)));
      y += Math.ceil(meta.preceding_text/perLine)*ed.lineSpacing;
      page += Math.floor((y-b.top)/b.h);
      y = b.top + ((y-b.top) % b.h);
    }
    return {page,y};
  }

  function anchor(meta,axis,start,end,length,size,fallback) {
    const origin = meta[axis+'_origin'];
    if (!origin) return fallback;
    const a = origin === 'page' ? 0 : start, b = origin === 'page' ? length : end;
    const align = meta[axis+'_align'], n = meta[axis+'_mm'];
    if (Number.isFinite(n)) return a+n;
    if (align === 'center') return a+(b-a-size)/2;
    if (align === 'right' || align === 'bottom') return b-size;
    return a;
  }

  function place(ed,b,used,items,where,gap=4) {
    const width = items.reduce((x,p)=>x+p.width,0)+gap*(items.length-1);
    const height = Math.max(...items.map(item=>item.height));
    const meta = items[0].word || {};
    const align = meta.align || 'left';
    const inline = align === 'center' ? b.left+(b.w-width)/2 : align === 'right' ? b.right-width : b.left;
    let x = anchor(meta,'x',b.left,b.right,ed.pageWidth,width,inline);
    let y = anchor(meta,'y',b.top,b.bottom,ed.pageHeight,height,where.y);
    x = clamp(x,0,Math.max(0,ed.pageWidth-width));
    y = Math.max(0,y);
    let page = where.page;
    const yEnd = meta.y_origin === 'page' ? ed.pageHeight : b.bottom;
    if (height > yEnd-b.top+.0001 && !meta.y_origin) throw new Error(T('Рисунок выше области печати.', 'An image exceeds the printable height.'));
    const proposed = {x,y,width,height,page};
    let remaining = used.length+3;
    while (remaining-- > 0) {
      if (proposed.y+height > yEnd+.0001) {
        proposed.page++;
        proposed.y = b.top;
      }
      if (proposed.page >= 10000) throw Error(T('Слишком много страниц.', 'Too many pages.'));
      const blockers = used.filter(box => overlap(proposed,box,gap));
      if (!blockers.length) break;
      proposed.y = Math.max(...blockers.map(box => box.y+box.height+gap));
    }
    if (remaining < 0 || proposed.y+height > ed.pageHeight+.001) {
      throw Error(T('Не удалось разместить рисунки.', 'Could not place all images.'));
    }
    for (const item of items) {
      Object.assign(item,{x:round(x),y:round(proposed.y),page:proposed.page});
      x += item.width+gap;
      used.push(item);
    }
    return {page:proposed.page,y:proposed.y+height+gap};
  }

  function arrange(ed,items,firstPage,lines=[],custom=false,exclusions=null) {
    const b = bounds(ed);
    const used = obstacles(ed,exclusions);
    const start = custom ? Math.max(b.top,items[0]?.y || b.top) : b.top;
    let where = {page:firstPage,y:start};
    for (let n=0;n<items.length;) {
      const item=items[n++], meta=item.word || {};
      if (!custom) {
        const pos = targetY(b,item,lines,firstPage,ed);
        if (meta.y_origin) where={page:firstPage+meta.page,y:b.top};
        else if (pos.page > where.page || pos.page === where.page && pos.y > where.y) where = pos;
      }
      const row = [item];
      let total = item.width;
      while (n<items.length) {
        const next=items[n], m=next.word;
        if (!custom && (m.paragraph !== meta.paragraph || m.page !== meta.page ||
            m.x_origin || m.y_origin || meta.x_origin || meta.y_origin)) break;
        if (total + 4 + next.width > b.w+.0001) break;
        total += 4+next.width;
        row.push(next);
        n++;
      }
      where = place(ed,b,used,row,where);
    }
  }

  async function importWord(ed, records, initialPage) {
    const b = bounds(ed), items=[];
    const cutout = defaultEnabled(true);
    let failed = 0, scaled = 0, limited = 0;
    const pending = textPositions(ed);
    for (const entry of records) {
      const encoded = entry.base64 || records[entry.source_index]?.base64;
      if (!usable(encoded)) { failed++; continue; }
      const image = new Image();
      image.src = encoded;
      try { await image.decode(); } catch { failed++; continue; }
      if (!image.naturalWidth || image.naturalWidth*image.naturalHeight > 32000000) { failed++; continue; }
      const word = entry.word || {page:0,paragraph:items.length};
      const width = word.width_mm || 50;
      const height = word.height_mm || width*image.naturalHeight/image.naturalWidth;
      const k = Math.min(1,b.w/width,b.h/height);
      if (k < .99999) scaled++;
      if (word.unsupported_rotation || word.unsupported_crop || !word.width_mm) limited++;
      items.push({
        id:'img_'+crypto.randomUUID(), base64:encoded, element:image, word,
        width:Math.max(1,round(width*k)),height:Math.max(1,round(height*k)),wrap:true,wrap_margin:2,
        mode:'contour',hatch_spacing:1.2,hatch_angle:45,contrast:1.4,brightness:1,invert:false,
        threshold:100,min_detail:1.2,smoothing:.35,opacity:25,cutout
      });
    }
    const lines = await pending;
    if (items.length) {
      arrange(ed,items,initialPage,lines);
      ed.history?.push(T('Рисунки Word','Word pictures'));
      ed.images.push(...items);
      const focus = items.find(item=>item.page===ed.activePageIdx);
      if (focus) {
        ed.selectedImageId = focus.id;
        ed.updateImageControlsUI(focus);
      }
      ed.render();
    }
    const notice = [];
    if (scaled) notice.push(T('Подогнано под поля: ', 'Scaled to margins: ')+scaled);
    if (limited) notice.push(T('Сверьте размеры или поворот: ', 'Check size or rotation: ')+limited);
    if (cutout) notice.push(T('Вместо рисунков будут напечатаны номера.','The plotter will draw placement numbers.'));
    return {loaded:items.length,failed,notice:notice.join(' ')};
  }

  function drawPreview(canvas, ed, rows, isA4, page) {
    const w=isA4 ? 210 : ed.pageWidth, h=isA4 ? 297 : ed.pageHeight;
    const c=canvas.getContext('2d');
    const k=Math.min((canvas.width-60)/w,(canvas.height-60)/h);
    c.resetTransform();
    c.fillStyle='#e7eef4';
    c.fillRect(0,0,canvas.width,canvas.height);
    c.translate((canvas.width-w*k)/2,(canvas.height-h*k)/2);
    c.scale(k,k);
    c.fillStyle='#fff';
    c.fillRect(0,0,w,h);
    c.strokeStyle='#c2cfdb';c.lineWidth=.25;c.strokeRect(0,0,w,h);
    if (!isA4) {
      const area = bounds(ed);
      c.strokeStyle='#afc4ce'; c.setLineDash([2,1.3]);
      c.strokeRect(area.left,area.top,area.w,area.h); c.setLineDash([]);
    }
    for (const shape of rows) {
      const {x,y,width:a,height:b,number,turned} = shape;
      const image = ed.images[number-1]?.element;
      if (isA4 && image?.complete && image.naturalWidth) {
        c.save();
        if (turned) {
          c.translate(x,y+b);c.rotate(-Math.PI/2);
          c.drawImage(image,0,0,b,a);
        } else c.drawImage(image,x,y,a,b);
        c.restore();
      } else {
        c.fillStyle='#e6f4f9';
        c.fillRect(x,y,a,b);
        c.setLineDash([1.5,1.2]);
        c.strokeStyle='#7fa0bd';c.lineWidth=.2;c.strokeRect(x,y,a,b);
        c.setLineDash([]);
      }
      c.strokeStyle=isA4 ? '#263339' : '#115b8b';
      c.lineWidth=.38;
      c.beginPath();
      for (let dx=0;dx<2;dx++) for (let dy=0;dy<2;dy++) {
        if (!isA4 && dx!==dy) continue;
        const u=x+dx*a,v=y+dy*b;
        if (isA4) {
          c.moveTo(u+(2*dx-1)*.6,v);c.lineTo(u+(2*dx-1)*2.7,v);
          c.moveTo(u,v+(2*dy-1)*.6);c.lineTo(u,v+(2*dy-1)*2.7);
        } else {
          const sz=Math.min(2.5,a*.18,b*.18);
          c.moveTo(u-(2*dx-1)*sz,v);c.lineTo(u,v);c.lineTo(u,v-(2*dy-1)*sz);
        }
      }
      c.stroke();
      const f = isA4 ? 4.5 : Math.min(7,a/(String(number).length+1),b*.6);
      c.fillStyle=c.strokeStyle;c.font='bold '+f+'px sans-serif';
      c.fillText(String(number),isA4 ? x : x+a*.16,isA4 ? y-1 : y+b*.16+f*.8);
    }
    canvas.ariaLabel = (isA4 ? T('Лист A4 ', 'A4 sheet ') : T('Места на странице ', 'Slots on page ')) + (page+1) +
                       T(', номера ', ', numbers ') + rows.map(r=>r.number).join(', ');
  }

  function attach(ed,m,root,preview,save) {
    const scope = select(root,T('Новые иллюстрации','New pictures'),[
      ['manual',T('Рисовать ручкой','Plot with pen')],
      ['word',T('Места для вклейки только из Word','Reserve spaces for Word pictures')],
      ['all',T('Места для всех новых картинок','Reserve spaces for all new pictures')]
    ],preferenceMode());
    scope.id='ps-pref';
    scope.addEventListener('change',()=>{
      try {
        localStorage.setItem(preference,scope.value);
        m.message(T('Сохранено для новых картинок. Уже вставленные выберите ниже.',
                    'Saved for new pictures. Choose existing pictures below.'));
      } catch {
        scope.value=preferenceMode();
        m.message(T('Не удалось сохранить выбор.', 'Could not save this preference.'),true);
      }
    });
    if (!ed.images.length) {
      el(root,'p',T('Вставьте рисунок или откройте Word. Здесь появятся размеры, номера и предпросмотр вырезок.',
                    'Insert a picture or open Word to see sizes, numbers and a preview of the cutouts.'),'ast-note');
      return;
    }
    const original = ed.images.slice();
    const defaults = ()=>original.map((img,i)=>({
      page:ed.imagePage(img), x:img.x, y:img.y, width:img.width, height:img.height,number:i+1,cutout:!!img.cutout
    }));
    let draft = defaults(), pages=[], timer=0, controller, revision=0, lastPage=0;
    const split=el(root,'div','','ps-split');
    const menu=el(split,'div','','ps-menu'), view=el(split,'div','','ps-view');
    const counts=el(menu,'h3');
    const group=el(menu,'div','','ast-row');
    const choose = test=>{draft.forEach((v,i)=>{v.cutout=test(original[i]);checks[i].checked=v.cutout;});refresh();};
    btn(group,T('Все','All'),()=>choose(()=>true),'ps-all');
    if (original.some(im=>im.word)) btn(group,T('Только Word','Word only'),()=>choose(im=>!!im.word),'ps-word');
    btn(group,T('Снять все','Clear all'),()=>choose(()=>false),'ps-none');
    const list=el(menu,'div','','ps-list');
    const labels=[],checks=[];
    original.forEach((img,i)=>{
      const row=el(list,'label','','ps-line');
      const check=el(row,'input');
      check.type='checkbox';check.checked=!!img.cutout;check.id='ps-item-'+(i+1);
      checks.push(check);
      const thumb=el(row,'img');thumb.alt='';thumb.loading='lazy';
      if (usable(img.base64)) thumb.src=img.base64;
      const text=el(row,'span');
      el(text,'strong','№ '+(i+1)+(img.word ? '  ·  Word' : ''));
      labels.push(el(text,'span'));
      check.onchange=()=>{draft[i].cutout=check.checked;refresh();};
      if (img.word?.width_mm) row.title='Word · '+mm(img.word.width_mm)+' × '+mm(img.word.height_mm)+T(' мм',' mm');
    });
    const organize=el(menu,'div','','ast-row');
    const pack=btn(organize,T('Разложить в ряд','Arrange in rows'),()=>{
      const active=draft.filter(s=>s.cutout).map(s=>({...s}));
      if (!active.length) return;
      const ignore=new Set(active.map(s=>original[s.number-1]));
      if (active.some(it=>it.width>bounds(ed).w+.0001)) throw Error(T('Уменьшите ширину рисунков до ширины полей.', 'Reduce picture widths to fit the margins.'));
      arrange(ed,active,active[0].page,[],true,ignore);
      for(const row of active) draft[row.number-1]=row;
      as.value='marks';refresh();
    },'ps-pack');
    btn(organize,T('Как на листе','Reset positions'),()=>{
      const prev=draft;draft=defaults();draft.forEach((a,i)=>{a.cutout=prev[i].cutout;});
      refresh();
    },'ps-reset');
    const hint=el(menu,'p','','ps-hint');
    const nav=el(view,'div','','ast-grid');
    const as=select(nav,T('Просмотр','Show'),[
      ['marks',T('Места на листе','On the page')],['cut',T('Вырезки A4','A4 cutouts')]
    ],'marks');
    as.id='ps-view';
    const page=select(nav,T('Страница','Page'),[]);page.id='ps-page';
    const canvas=el(view,'canvas','','ast-plot ps-plot');
    canvas.id='ps-canvas';canvas.width=900;canvas.height=990;
    const blurb=el(view,'p','','ps-hint');
    const out=el(root,'div','','ps-final');
    el(out,'span',T('В PDF попадут только отмеченные рисунки. Печатайте в масштабе 100%.',
                    'Only checked images go to the PDF. Print at actual size (100%).'));
    const actions=el(out,'div','','ast-row');
    const apply=btn(actions,T('Применить к листу','Apply to sheet'),()=>commit(false),'pdf-slots');
    const pdf=btn(actions,T('Применить и скачать A4','Apply and download A4'),()=>commit(true),'pdf-cut');
    pdf.classList.add('ast-primary');
    as.onchange=()=>{lastPage=0;render();};
    page.onchange=()=>{lastPage=Number(page.value);render();};
    function render() {
      const cut=as.value==='cut';
      const indices=cut ? pages.map((_,i)=>i) : [...new Set(draft.filter(v=>v.cutout).map(v=>v.page))].sort((a,b)=>a-b);
      if(!indices.includes(lastPage)) lastPage=indices[0]??0;
      page.replaceChildren(...indices.map((key,i)=>new Option(String(key+1)+' / '+(cut ? pages.length :
        Math.max(ed.totalPages, indices.at(-1)+1)),String(key))));
      page.value=String(lastPage);
      page.disabled=indices.length<2;
      const rows=cut ? pages[lastPage]||[] : draft.filter(v=>v.cutout && v.page===lastPage);
      drawPreview(canvas,ed,rows,cut,lastPage);
      blurb.textContent=cut ? T('Уголки показывают линии реза. Поворот изображения сохраняет масштаб.',
                                    'Corner marks show the trim lines. Rotated pictures stay at actual size.') :
                              T('Печатаются только номер и два уголка. Заливка нужна для просмотра.',
                                'Only the number and two corners print. Shading is a preview guide.');
    }
    function refresh() {
      const token=++revision;
      clearTimeout(timer);
      controller?.abort();
      m.message();pages=[];
      const positions=defaults();
      draft.forEach((v,i)=>{
        if (!v.cutout) Object.assign(v,positions[i],{cutout:false});
        labels[i].textContent=mm(v.width)+' × '+mm(v.height)+T(' мм · стр. ',' mm · p. ')+(v.page+1);
      });
      const selected=draft.filter(v=>v.cutout);
      counts.textContent=T('Места для вклейки ','Picture slots ')+selected.length+' / '+draft.length;
      const bad=selected.find(v=>v.x<-.001 || v.y<-.001 || v.x+v.width>ed.pageWidth+.001 ||
                                    v.y+v.height>ed.pageHeight+.001 || v.page>=10000);
      const collision=selected.find(v=>draft.some(b=>b!==v&&overlap(v,b,-.001)));
      const invalid = bad || collision;
      pack.disabled=!selected.length;
      apply.disabled=!!invalid;
      pdf.disabled=true;
      hint.setAttribute('role','status');
      hint.classList.toggle('ps-warning',!!invalid);
      if (bad) hint.textContent='№ '+bad.number+T(' выходит за бумагу. Измените размер или положение на листе.',
          ' extends outside the paper. Adjust its size or position on the page.');
      else if(collision) hint.textContent='№ '+collision.number+T(' пересекается с другой картинкой. Попробуйте разложить в ряд.',
          ' overlaps another picture. Try arranging them in rows.');
      else hint.textContent=selected.length ?
        T('Снятые отметки вернут отрисовку ручкой. Раскладка меняет положение на листе после применения.',
          'Unchecked pictures are drawn with the pen. New positions take effect when applied.') :
        T('Отметьте нужные картинки или примените пустой выбор, чтобы снова рисовать их ручкой.',
          'Check images to reserve space, or apply an empty selection to plot all images with the pen.');
      render();
      if (!selected.length) return;
      controller=new AbortController();
      const signal=controller.signal;
      timer=setTimeout(async()=>{
        try {
          const res=await fetch('/api/picture-spaces/layout?lang='+T('ru','en'),{
            method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({images:draft}),signal
          });
          const data=await res.json();
          if(!m.d.open || token!==revision) return;
          if(!data.success) throw Error(data.error);
          pages=data.pages;
          pdf.disabled=!!invalid || !pages.length;
          render();
        } catch(e) {
          if(e.name!=='AbortError' && m.d.open && token===revision) {
            hint.textContent=e.message;hint.classList.add('ps-warning');
          }
        }
      },80);
    }
    async function commit(exportPictures) {
      if (apply.disabled && exportPictures || !m.d.open || ed.images.length!==original.length ||
           original.some((obj,i)=>ed.images[i]!==obj)) {
        throw Error(T('Рисунки изменились. Откройте окно заново.', 'Pictures changed. Reopen this window.'));
      }
      if(exportPictures && !pages.length) return;
      const changed=draft.some((slot,i)=>slot.cutout!==!!original[i].cutout ||
            slot.cutout && ['page','x','y'].some(k=>slot[k]!==original[i][k]));
      if (changed) {
        ed.history?.push(T('Места для картинок','Picture slots'));
        original.forEach((img,i)=>{
          const slot=draft[i];
          if (slot.cutout) {
            if (!img.cutout) img.cutout_previous_wrap=img.wrap!==false;
            Object.assign(img,{wrap:true,x:slot.x,y:slot.y,page:slot.page});
          } else if (img.cutout && typeof img.cutout_previous_wrap==='boolean') {
            img.wrap=img.cutout_previous_wrap;
            delete img.cutout_previous_wrap;
          }
          img.cutout=slot.cutout;
        });
        if (ed.getSelectedImage()) ed.updateImageControlsUI(ed.getSelectedImage());
        ed.triggerRecompile();ed.render();
        await ed.flushCompilation();
        await window.app.flushAutosave?.();
        await preview();
      }
      if (exportPictures) await save(true,true);
      else m.message(T('Режим картинок применён.','Picture settings applied.'));
    }
    m.d.addEventListener('close',()=>{revision++;clearTimeout(timer);controller?.abort();},{once:true});
    refresh();
  }
  window.PictureSpaces={attach,importWord,defaultEnabled};
})();
