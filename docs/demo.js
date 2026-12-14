(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const english = document.documentElement.lang === 'en';
  const svgNS = 'http://www.w3.org/2000/svg';
  function stroke(target, d, width, opacity = 1) {
    const path = document.createElementNS(svgNS, 'path');
    path.setAttribute('d', d);
    path.setAttribute('stroke-width', width);
    path.setAttribute('opacity', opacity);
    target.appendChild(path);
    return path;
  }

  // A small original pen drawing. Keep the terrain fixed when switching styles.
  function landscape() {
    const target = $('drawing');
    let seed = 937;
    const random = () => (seed = (Math.imul(seed,1664525)+1013904223)>>>0) / 4294967296;
    const line = (points, width=1.6, alpha=1) => {
      const pairs = [];
      for(let i=1;i<points.length;i++){
        const [x0,y0]=points[i-1], [x1,y1]=points[i];
        const steps=Math.max(1,Math.floor(Math.hypot(x1-x0,y1-y0)/4));
        for(let j=0;j<steps;j++){
          pairs.push((x0+(x1-x0)*j/steps+(random()-.5)*1.25).toFixed(1)+','+
                     (y0+(y1-y0)*j/steps+(random()-.5)*1.25).toFixed(1));
        }
      }
      stroke(target,'M'+pairs.join(' ')+' '+points[points.length-1],width,alpha);
    };
    function shadow(x,y,dx,dy,count,depth,slope=1){
      for(let i=0;i<count;i++){
        const a=i/count, sx=x+a*dx+random()*2, sy=y+a*dy+random()*2;
        const h=depth*(.18+random()*.72)*Math.pow(Math.sin(Math.PI*(.1+.8*a)),.8);
        line([[sx,sy],[sx+h*.44*slope,sy+h*.36],[sx+h*slope,sy+h]],
          .65+random()*.5,.68+random()*.23);
      }
    }
    const ink = (d,w=1.6,o=1) => stroke(target,d,w,o);
    // Moon and high alpine ridges.
    ink('M369 250a29 29 0 1 1 50 0',1.45);
    ink('M391 206l1 -9m17 14 5 -10m6 22 9 -4m-54 -7 -5 -8m-8 22 -9 -5',1.4);
    line([[127,302],[163,269],[174,270],[205,235],[221,249],[234,252],[244,267]],1.65);
    line([[205,236],[202,247],[211,256],[208,268],[221,276],[217,282]],1.22);
    shadow(208,240,26,22,10,19);
    line([[95,314],[120,300],[135,303],[153,289],[164,290],[184,270],[196,281],[201,279],[213,286]],1.8);
    line([[171,309],[201,292],[211,292],[236,269],[245,267],[260,247],[265,247],[282,223],
          [290,222],[303,200],[308,202],[325,228],[334,228],[346,251],[351,248],[379,276],[391,280],[421,306]],2.25);
    line([[303,201],[298,225],[302,230],[292,244],[299,242],[296,259],[302,268],[300,278],[319,296]],1.8);
    line([[280,227],[277,241],[271,243],[269,255],[246,282],[237,284],[224,297]],1.06);
    line([[286,240],[280,259],[270,269],[263,281]],.91);
    line([[305,213],[316,240],[324,247],[326,255],[342,278]],1.3);
    shadow(305,210,16,22,13,22);
    shadow(305,231,3,33,23,29);
    shadow(335,234,22,34,11,26);
    shadow(358,267,36,23,14,18);
    line([[358,256],[372,244],[382,251],[389,245],[403,254],[419,235],[425,241],[430,241],[455,273],[466,271],[483,296]],1.4);
    line([[419,236],[413,256],[433,272],[437,286]],1.18);
    shadow(423,246,29,30,12,17);
    line([[426,299],[447,282],[462,293],[474,289],[498,306]],1.45);
    // Rolling snowfields behind the trees.
    ink('M102 323Q147 307 181 313T265 300T368 292T433 309Q465 306 490 313',1.6);
    ink('M127 332Q201 318 264 322T376 315T483 335',1.2);
    function fir(x,y,h) {
      line([[x,y],[x+1,y-h*.7],[x,y-h]],1.4);
      for(let n=1;n<14;n++){
        const a=n/15, h0=y-h+a*h*.9;
        for (const dir of [-1,1]){
          const spread=(.025+a*.23)*h*(.57+random()*.57)*dir;
          line([[x,h0],[x+spread*.63,h0+h*.087],[x+spread,h0+h*.109],
            [x+spread*.66,h0+h*.1],[x+spread*1.08,h0+h*.142]],1.15,.88);
        }
      }
    }
    for (const [x,y,h] of [[169,325,31],[181,322,25],[437,321,40],[449,323,29],[459,324,52],[397,318,27],[135,329,46],[102,341,56],[150,335,73],[119,348,92],[471,340,86],[489,343,65],[505,340,47],[423,332,58]]) fir(x,y,h);
    ink('M80 349Q128 348 186 338T272 335C342 342 342 351 402 341S448 330 518 341',2);
    ink('M201 348Q257 342 277 345Q294 349 269 351T233 360Q229 365 286 364T356 372Q358 376 288 385',1.65);
    ink('M281 352q-29 5 54 7t43 18m-239-22 52-5m187 4 46-5m23-1 35 3m-295 19 34-3m205-4 18-3',1.3);
    for(let i=0;i<36;i++){
      const x=92+random()*400, y=340+random()*31;
      if(x>219&&x<378) continue;
      line([[x,y],[x+random()*17+3,y-1.6]],.92,.79);
    }
    ink('M131 235q9 -5 16 4 4 -11 14 -11m-2 -12q8 -1 12 4 3 -8 12 -9m-71 43q7 -3 12 3 4 -6 11 -7',1.65);
  }
  landscape();

  const fonts=window.peroGlyphs || [];
  const input=$('phrase');
  let style=0;
  function paint() {
    if (!fonts.length) return;
    const font=fonts[style], script=$('script');
    const words=input.value.trim();
    const missing=new Set();
    script.replaceChildren();
    let x=0, lo=Infinity, hi=-Infinity, top=Infinity,bottom=-Infinity,pen='';
    for(const c of words) {
      if(c===' '){x+=92;continue;}
      const glyph=font[c];
      if(!glyph){missing.add(c);x+=76;continue;}
      for(const path of glyph[1]) {
        for(let i=0;i<path.length;i+=2){
          const px=x+path[i],py=path[i+1];
          lo=Math.min(lo,px); hi=Math.max(hi,px); top=Math.min(top,py);bottom=Math.max(bottom,py);
          pen+=(i?'L':'M')+px+' '+py;
        }
        if(path.length===2)pen+='l.15 .15';
      }
      x+=Math.max(12,glyph[0])+4;
    }
    $('current').textContent=(english?'Style ':'Почерк ')+(style+1)+' / '+fonts.length;
    $('missing').textContent=missing.size?(english?'Missing characters: ':'Нет знаков в этом образце: ')+[...missing].join(' '):'';
    $('drawing-desc').textContent=(english?'Mountain landscape. Style ':'Горный пейзаж. Почерк ')+(style+1)+'. '+words;
    let end=0;
    if(pen){
      const size=Math.min(371/Math.max(1,hi-lo),62/Math.max(1,bottom-top),.6);
      const ox=293-(hi+lo)*size*.5;
      const oy=141-(bottom+top)*size*.5;
      script.setAttribute('transform','translate('+ox+' '+oy+') scale('+size+')');
      stroke(script,pen,Math.min(16,3.55/size));
      end=(ox+hi*size)/560;
    }
    document.querySelector('.carriage').style.left=Math.min(86,Math.max(19,5+90*end+1.5))+'%';
  }
  let customPhrase = false;
  input.addEventListener('input', () => { customPhrase = true; paint(); });
  function cycle(step) {
    style=(style+step+fonts.length)%fonts.length;
    // Styles 5 and 10 only have Cyrillic letters. Keep all user-entered text intact.
    if (english && !customPhrase) input.value=fonts[style].f?'first snow':'первый снег';
    paint();
  }
  $('prev').addEventListener('click',()=>cycle(-1));
  $('next-font').addEventListener('click',()=>cycle(1));
  paint();

  const captions=english ? {
    editor:[$('caption').textContent,$('shot').alt],
    handwriting:['Choose one of 52 alphabets and draw your letters. Set entry and exit points to join adjacent letters in a word.','The German alphabet, a handwritten ü and its two join points.'],
    gallery:['Compare handwriting styles using the same phrase. Copy missing characters or adjust the height of one letter or all its variants.','Ten handwriting styles and letter variants in the gallery.'],
    printing:['Choose the first and last strokes. Blue strokes will print. The plotter will skip the gray strokes.','Part of a page selected in print preview.']
  } : {
    editor:[$('caption').textContent,$('shot').alt],
    handwriting:['Выберите один из 52 языков и рисуйте буквы. Поставьте вход и выход, чтобы соединить соседние буквы в слове.','Немецкий алфавит, рукописная ü и две точки соединения на холсте.'],
    gallery:['Сравните почерки на одной фразе. Переносите недостающие символы, меняйте высоту отдельной буквы или сразу всех её вариантов.','Десять почерков в галерее и три варианта буквы А.'],
    printing:['Выберите первую и последнюю точки нужного участка. Синим показаны штрихи для печати, серым отмечено то, что плоттер пропустит.','Фрагмент страницы выбран в предпросмотре печати.']
  };
  document.querySelectorAll('[data-shot]').forEach(button=>button.addEventListener('click',()=>{
    document.querySelectorAll('[data-shot]').forEach(item=>item.setAttribute('aria-pressed',String(item===button)));
    const id=button.dataset.shot;
    $('caption').textContent=captions[id][0];
    $('shot').alt=captions[id][1];
    $('shot').src=(english?'./images/en/':'./images/')+id+'.png';
  }));
  $('enlarge').addEventListener('click',()=>{
    $('large-shot').src=$('shot').src;
    $('large-shot').alt=$('shot').alt;
    $('zoom').showModal();
  });
  $('zoom').addEventListener('click',e=>{ if(e.target===$('zoom'))$('zoom').close(); });
})();
