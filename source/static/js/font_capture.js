/* Camera sheets, notebook crops and single-line type conversion.
 * Shared by the desktop constructor and the self-contained HTML workshop.
 * All geometry, rasterisation and thinning run locally, without a network or OCR.
 */
(() => {
  'use strict';
  if (window.PeroCapture) return;
  const en = () => (window.PeroI18n?.code || document.documentElement.lang) === 'en';
  const t = (ru, english) => en() ? english : ru;
  const builder = () => window.fontBuilder || window.fontStudio;
  const clamp = (n, low, high) => Math.min(high, Math.max(low, n));
  const nextFrame = () => new Promise(resolve => setTimeout(resolve, 0));
  const characters = string => [...new Set(Array.from(string.normalize('NFC'))
    .filter(ch => !/[\p{C}\s\uFE0E\uFE0F]/u.test(ch)))];
  const canvas = (w, h) => {
    const c = document.createElement('canvas');
    c.width = w; c.height = h;
    return c;
  };
  const ctx2 = c => c.getContext('2d', {willReadFrequently: true});
  const clear = c => {
    const ctx = ctx2(c);
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, c.width, c.height);
    return ctx;
  };
  const glyphKey = (ch, variant) => variant === 1 ? ch : ch + '_v' + variant;
  const ink = g => g?.strokes?.some(s => s?.length) && !g._inheritsFirst;
  const occupied = (b, ch) => ArcticGlyphs.entries(b.fontData.glyphs,ch).some(ink);

  // The printable region and the browser preview use the same millimetre geometry.
  const SHEET = {
    cols: 8, rows: 10, left: 9, top: 56, cw: 24, ch: 22,
    baseline: 16, cap: 6, padX: .8, padY: 4.25, bottom: .7,
    corners: [[11,11],[199,11],[199,286],[11,286]],
    codeX: 19, codeY: 20, step: 1.72, codeCols: 100, codeRows: 18
  };
  const capacity = SHEET.cols * SHEET.rows;
  const maxChars = 1024, vectorChars=4096, tileLimit=100;
  const sheetCell = i => [
    SHEET.left + i % SHEET.cols * SHEET.cw,
    SHEET.top + Math.floor(i / SHEET.cols) * SHEET.ch
  ];

  // Store Unicode scalars, rather than relying on the current alphabet on reload.
  // The signature and checksum reject rotated, misaligned and damaged headers.
  function pack(chars) {
    if (!chars.length || chars.length > capacity) throw new RangeError('1..80');
    const bits = [];
    function put(value, size) {
      for (let b = size - 1; b >= 0; b--) bits.push(value >> b & 1);
    }
    put(0xB4C7, 16); put(chars.length, 7);
    for (const c of chars) put(c.codePointAt(0), 21);
    let sum = 0xFFFF;
    for (const bit of bits) sum = ((sum << 1) ^ ((bit ^ (sum >> 15)) ? 0x1021 : 0)) & 65535;
    put(sum, 16);
    return bits;
  }
  function unpack(get) {
    let pos = 0;
    function take(size) {
      let n = 0;
      for (let b = 0; b < size; b++) n = (n << 1) | get(pos++);
      return n;
    }
    if (take(16) !== 0xB4C7) return null;
    const count = take(7);
    if (!count || count > capacity) return null;
    const chars = [];
    for (let i = 0; i < count; i++) {
      const n = take(21);
      if (n > 0x10FFFF) return null;
      chars.push(String.fromCodePoint(n));
    }
    if (characters(chars.join('')).join('') !== chars.join('')) return null;
    const bits = pack(chars);
    return bits.every((bit, i) => bit === get(i)) ? chars : null;
  }

  function sheet(chars, page = 1, total = 1, preview = false) {
    const s = SHEET, scale = 8;
    const c = canvas(210 * scale, 297 * scale), ctx = clear(c);
    ctx.scale(scale, scale);
    ctx.fillStyle = '#111';
    for (const [x, y] of s.corners) ctx.fillRect(x - 4, y - 4, 8, 8);
    ctx.font = 'bold 4.4px Arial';
    ctx.fillText('ARCTIC   /   ' + t('Почерк', 'Handwriting'), 19, 12);
    ctx.font = '3px Arial';
    ctx.textAlign = 'right';
    ctx.fillText('A4    ' + page + ' / ' + total, 191, 12);
    ctx.textAlign = 'left';
    ctx.font = '2.7px Arial';
    ctx.fillText(t('Пишите тёмной ручкой. Зелёная линия обозначает низ буквы. Сохраните все четыре метки.',
      'Write in dark ink. The green line is the baseline. Include all four corner marks in your photo.'), 19, 17, 172);
    const bits = pack(chars);
    for (const [i, bit] of bits.entries()) if (bit) {
      ctx.fillRect(s.codeX + (i % s.codeCols + .12) * s.step,
        s.codeY + (Math.floor(i / s.codeCols) + .12) * s.step, .76 * s.step, .76 * s.step);
    }
    const lastRow = Math.ceil(bits.length / s.codeCols);
    ctx.fillStyle = '#64798a';
    ctx.fillText(t('Код бланка. Не закрашивайте.', 'Sheet code. Keep this area clear.'),
      s.codeX, s.codeY + lastRow * s.step + 3.2);
    ctx.font = 'bold 3.1px Arial';
    for (let i = 0; i < chars.length; i++) {
      const [x, y] = sheetCell(i);
      ctx.fillStyle = '#e3eef6'; ctx.fillRect(x, y, s.cw, 3.85);
      ctx.strokeStyle = '#96b8ce'; ctx.lineWidth = preview ? .46 : .16;
      ctx.strokeRect(x, y, s.cw, s.ch);
      ctx.fillStyle = '#26435c'; ctx.fillText(chars[i], x + 1, y + 3, 21);
      for (const line of [s.cap, (s.cap + s.baseline)/2, s.baseline]) {
        ctx.strokeStyle = line === s.baseline ? '#91c9ac' : '#c4dbe8';
        ctx.beginPath(); ctx.moveTo(x, y + line); ctx.lineTo(x + s.cw, y + line); ctx.stroke();
      }
    }
    ctx.font = '2.7px Arial'; ctx.fillStyle = '#33485d';
    ctx.fillText(t('Один знак в ячейке. Оставляйте свободное место по краям.', 'One character per cell. Leave space along the edges.'), 19, 287, 145);
    ctx.textAlign = 'right'; ctx.fillText(chars.length + ' / ' + capacity, 191, 287);
    return c;
  }

  function pixels(c) {
    const {width:w, height:h} = c, data = ctx2(c).getImageData(0, 0, w, h).data;
    const gray = new Uint8Array(w * h);
    for (let i = 0, p = 0; i < gray.length; i++, p += 4) {
      gray[i] = (data[p] * 3 + data[p + 1] * 5 + data[p + 2]) / 9;
    }
    return {gray, w, h};
  }
  function sample(img, x, y) {
    const {w,h,gray} = img;
    x = Math.round(x); y = Math.round(y);
    return x < 0 || y < 0 || x >= w || y >= h ? 255 : gray[y * w + x];
  }
  // Project a unit square to a general convex quadrilateral via the corner centres.
  function projection(corners) {
    const [[x0,y0],[x1,y1],[x2,y2],[x3,y3]] = corners;
    const dx = x0 - x1 + x2 - x3, dy = y0 - y1 + y2 - y3;
    const det = (x1 - x2) * (y3 - y2) - (x3 - x2) * (y1 - y2);
    if (Math.abs(det) < 1e-6) return null;
    const g = (dx * (y3 - y2) - dy * (x3 - x2)) / det;
    const h = ((x1 - x2) * dy - (y1 - y2) * dx) / det;
    const a = x1 - x0 + g * x1, b = x3 - x0 + h * x3;
    const d = y1 - y0 + g * y1, e = y3 - y0 + h * y3;
    return (x,y) => {
      const u = (x - 11)/188, v = (y - 11)/275;
      const den = g * u + h * v + 1;
      return [(a * u + b * v + x0) / den, (d * u + e * v + y0) / den];
    };
  }


  // Find filled square components at preview resolution. Evaluate whole quadrilaterals
  // against the header, so dark objects outside the sheet cannot select the letters.
  function marks(img, threshold) {
    const k = Math.max(1, Math.max(img.w, img.h)/1240);
    const w = Math.floor(img.w/k), h = Math.floor(img.h/k);
    const mask = new Uint8Array(w*h), todo = new Int32Array(w*h);
    for (let y=1; y<h-1; y++) for (let x=1; x<w-1; x++) {
      mask[y*w+x] = sample(img, x*k, y*k) < threshold;
    }
    const result = [], min = Math.max(5, Math.min(w,h)*.012);
    const max = Math.max(w,h)*.1;
    const offsets = [1,-1,w,-w];
    for (let p = 0; p < mask.length; p++) {
      if (!mask[p]) continue;
      todo[0] = p; mask[p] = 0;
      let len = 1, sx=0, sy=0, l=w, r=0, t=h, b=0;
      for (let i=0; i<len; i++) {
        const q = todo[i], x=q%w, y=(q/w)|0;
        sx+=x; sy+=y; l=Math.min(l,x); r=Math.max(r,x); t=Math.min(t,y); b=Math.max(b,y);
        for (const off of offsets) if (mask[q+off]) {
          mask[q+off]=0; todo[len++]=q+off;
        }
      }
      const dx = r-l+1, dy = b-t+1, fill = len/(dx*dy);
      if (Math.min(dx,dy)<min || Math.max(dx,dy)>max || fill<.39 ||
          Math.max(dx/dy,dy/dx)>2.35) continue;
      result.push({pt:[sx*k/len,sy*k/len], len, score:len*fill});
    }
    result.sort((a,b)=>b.score-a.score);
    return result.slice(0,16);
  }
  function quads(points, img) {
    const result = [];
    for (let i=0; i<points.length; i++) for (let j=i+1; j<points.length; j++)
    for (let k=j+1; k<points.length; k++) for (let l=k+1; l<points.length; l++) {
      const group = [points[i], points[j], points[k], points[l]];
      const sizes = group.map(item=>item.len);
      if (Math.max(...sizes) > Math.min(...sizes)*8) continue;
      const pts = group.map(item=>item.pt);
      const cx=pts.reduce((a,p)=>a+p[0],0)/4, cy=pts.reduce((a,p)=>a+p[1],0)/4;
      pts.sort((a,b)=>Math.atan2(a[1]-cy,a[0]-cx)-Math.atan2(b[1]-cy,b[0]-cx));
      let area = 0, convex = true;
      for (let m=0;m<4;m++) {
        const [x,y]=pts[m], [u,v]=pts[(m+1)%4], [a,b]=pts[(m+2)%4];
        if ((u-x)*(b-v)-(v-y)*(a-u)<=0) convex=false;
        area+=x*v-y*u;
      }
      area /= 2;
      if (convex && area>img.w*img.h*.085) result.push({pts,area});
    }
    return result.sort((a,b)=>b.area-a.area).slice(0,28);
  }
  function readCode(img, corners) {
    const s = SHEET, map = projection(corners);
    if (!map) return null;
    const read = (x,y) => sample(img, ...map(x,y));
    const black = read(11,11), white = read(12,18);
    if (white - black < 35) return null;
    const ink = [];
    const value = i => {
      if (ink[i] !== undefined) return ink[i];
      const x = s.codeX + (i % s.codeCols + .5)*s.step;
      const y = s.codeY + (Math.floor(i/s.codeCols)+.5)*s.step;
      return ink[i]=(read(x-.17,y)+read(x+.17,y)+read(x,y-.17)+read(x,y+.17)+2*read(x,y))/6;
    };
    for (const ratio of [.5,.63,.36]) {
      const threshold = black + (white-black)*ratio;
      const chars = unpack(i=>Number(value(i) < threshold));
      if (chars) return {map, chars, corners};
    }
    return null;
  }
  function locate(img, manual) {
    const tryOrientations = pts => {
      for (let turn=0; turn<4; turn++) {
        const found = readCode(img, pts.slice(turn).concat(pts.slice(0,turn)));
        if (found) return found;
      }
      return null;
    };
    if (manual) return tryOrientations(manual);
    for (const threshold of [120,75,170]) {
      for (const {pts} of quads(marks(img,threshold),img)) {
        const found = tryOrientations(pts);
        if (found) return found;
      }
    }
    return null;
  }
  function extractCell(img, layout, i) {
    const s = SHEET, [x0,y0]=sheetCell(i), k=6;
    const w=Math.round((s.cw-2*s.padX)*k), h=Math.round((s.ch-s.padY-s.bottom)*k);
    const gray = new Uint8Array(w*h);
    for (let y=0;y<h;y++) for (let x=0;x<w;x++) {
      const pt=layout.map(x0+s.padX+(x+.5)/k,y0+s.padY+(y+.5)/k);
      gray[y*w+x]=sample(img,...pt);
    }
    return {gray,w,h,base:(s.baseline-s.padY)*k,scale:20/((s.baseline-s.cap)*k)};
  }
  function photoCrop(img, rect, basePct) {
    const [l,t,w0,h0]=rect;
    const zoom = Math.min(256/w0,184/h0,3);
    const w = Math.max(1,Math.round(w0*zoom)), h = Math.max(1,Math.round(h0*zoom));
    const gray = new Uint8Array(w*h);
    for (let y=0;y<h;y++) for (let x=0;x<w;x++) {
      gray[y*w+x]=sample(img,l+(x+.5)/zoom,t+(y+.5)/zoom);
    }
    return {gray,w,h,base:h*basePct/100,scale:20/(h*.68)};
  }
  // Estimate the local paper tone before applying the user's ink contrast.
  // Eliminate isolated scanner speckles, but retain real punctuation and accents.
  function binary(raster, sensitivity) {
    const {w,h,gray}=raster, mask=new Uint8Array(gray.length);
    const bins=new Uint32Array(256);
    for (const pixel of gray) bins[pixel]++;
    let paper=255, count=0;
    for (;paper>1;paper--) if ((count+=bins[paper])>gray.length*.22) break;
    const threshold=paper*sensitivity/100;
    const visited = new Uint8Array(gray.length), queue = new Int32Array(gray.length);
    for (let p=0; p<gray.length; p++) mask[p]=gray[p]<threshold ? 1 : 0;
    for (let p=0; p<gray.length; p++) {
      if (visited[p] || !mask[p]) continue;
      let len=1; visited[p]=1; queue[0]=p;
      for (let i=0;i<len;i++) {
        const q=queue[i], x=q%w, y=Math.floor(q/w);
        for (let yy=Math.max(0,y-1); yy<=Math.min(h-1,y+1); yy++) {
          for (let xx=Math.max(0,x-1); xx<=Math.min(w-1,x+1); xx++) {
            const n=yy*w+xx;
            if (mask[n] && !visited[n]) {visited[n]=1; queue[len++]=n;}
          }
        }
      }
      if (len<=2) for (let i=0;i<len;i++) mask[queue[i]]=0;
    }
    return mask;
  }

  // Parallel thinning. Never delete an endpoint or split a connected run.
  function skeleton(mask,w,h) {
    const bw=w+2, bh=h+2, bits=new Uint8Array(bw*bh), drop=new Int32Array(w*h);
    const offsets=[-bw,-bw+1,1,bw+1,bw,bw-1,-1,-bw-1];
    let population=0;
    for (let y=0; y<h; y++) for (let x=0; x<w; x++) if (mask[y*w+x]) {
      bits[(y+1)*bw+x+1]=1; population++;
    }
    if (!population || population > w*h*.8) return null;
    for (let iter=0;iter<Math.max(w,h);iter++) {
      let changed=0;
      for (let phase=0;phase<2;phase++) {
        let n=0;
        for (let p=bw+1; p<bits.length-bw-1; p++) if (bits[p]) {
          const a=bits[p-bw], b=bits[p+1], c=bits[p+bw], d=bits[p-1];
          if (phase ? (a*d*(b+c)) : (b*c*(a+d))) continue;
          let total=0,runs=0,prev=bits[p-bw-1];
          for (let i=0;i<8;i++) {
            const cur=bits[p+offsets[i]];
            total+=cur; runs+=cur&&!prev?1:0; prev=cur;
          }
          if (total>=2 && total<=6 && runs===1) drop[n++]=p;
        }
        for (let i=0;i<n;i++) bits[drop[i]]=0;
        changed+=n;
      }
      if (!changed) break;
    }
    return {bits,bw,offsets};
  }


  // Walk each skeleton edge once. Continue straight through crossings and
  // suppress diagonal edges when a horizontal/vertical neighbour already joins them.
  function paths(sk) {
    const {bits,bw,offsets}=sk, edges=new Uint8Array(bits.length), result=[];
    const xy=p=>[(p%bw)-1,Math.floor(p/bw)-1];
    let length=0;
    for (let p=0; p<bits.length; p++) if (bits[p]) {
      if (++length>4200) return null;
      for (let d=0; d<8; d++) {
        if (!bits[p+offsets[d]]) continue;
        if ((d&1) && (bits[p+offsets[d-1]] || bits[p+offsets[(d+1)%8]])) continue;
        edges[p]|=1<<d;
      }
    }
    const route = start => {
      const line=[xy(start)];
      let p=start, prev=0;
      while (edges[p]) {
        let d=0;
        for (const step of [0,1,-1,2,-2,3,-3,4]) {
          d=(prev+step+8)%8;
          if (edges[p]&(1<<d)) break;
        }
        edges[p]&=~(1<<d); p+=offsets[d]; edges[p]&=~(1<<((d+4)%8));
        line.push(xy(p)); prev=d;
      }
      result.push(line);
    };
    for (let p=0;p<bits.length;p++) if (bits[p] && !edges[p]) route(p);
    for (let p=0;p<bits.length;p++) if (edges[p] && !(edges[p]&(edges[p]-1))) route(p);
    for (let p=0;p<bits.length;p++) while (edges[p]) route(p);
    return result;
  }

  function simplify(line) {
    if (line.length<3) return line;
    const points = line.map(([x,y],i) => i && i<line.length-1 ?
      [(line[i-1][0]+2*x+line[i+1][0])/4, (line[i-1][1]+2*y+line[i+1][1])/4] : [x,y]);
    const keep=new Uint8Array(points.length), todo=[[0,points.length-1]];
    keep[0]=keep[points.length-1]=1;
    while (todo.length) {
      const [i,j]=todo.pop(), [x,y]=points[i], dx=points[j][0]-x, dy=points[j][1]-y;
      const len2=dx*dx+dy*dy || 1;
      let max=.58, index=0;
      for (let k=i+1;k<j;k++) {
        const a=points[k][0]-x, b=points[k][1]-y, f=clamp((a*dx+b*dy)/len2,0,1);
        const dist=(a-dx*f)**2+(b-dy*f)**2;
        if (dist>max) {max=dist; index=k;}
      }
      if (index) {keep[index]=1; todo.push([i,index],[index,j]);}
    }
    return points.filter((_,i)=>keep[i]);
  }
  function trace(raster, sensitivity=64) {
    if (!raster) return null;
    const {w,h,base,scale} = raster;
    const sk=skeleton(binary(raster,sensitivity),w,h);
    const lines=sk && paths(sk);
    if (!lines?.length || lines.length>100) return null;
    const round=n=>Math.round(n*100)/100;
    const simple=lines.map(simplify), xs=simple.flat().map(p=>p[0]);
    const left=Math.min(...xs), right=Math.max(...xs);
    const factor=Math.min(scale,34/Math.max(1,right-left));
    const strokes=simple.map(line=>{
      const points=line.map(([x,y])=>[round(.9+(x-left)*factor), round((base-y)*factor)]);
      if (points.length===1) points.push([round(points[0][0]+.18), points[0][1]]);
      return points;
    });
    return {width:round(Math.max(3, (right-left)*factor+1.8)), strokes, connections_enabled:false};
  }

  // Read only the character map. Canvas fallback fonts must never fill a missing
  // character silently. Actual outline validation and rasterisation use FontFace.
  async function fontCoverage(data) {
    const header = new DataView(data), u16=i=>header.getUint16(i), u32=i=>header.getUint32(i);
    const woff=u32(0)===0x774F4646;
    if (!woff && ![0x10000,0x4F54544F,0x74727565].includes(u32(0))) throw Error('format');
    let cmap;
    for (let n=0;n<u16(woff ? 12 : 4);n++) {
      const p=woff ? 44+20*n : 12+16*n;
      if (u32(p)!==0x636D6170) continue;
      const start=u32(p+(woff?4:8)), len=u32(p+12);
      if (len>8*1024*1024 || len<4) throw Error('cmap');
      if (woff && u32(p+8)<len) {
        const block=new Uint8Array(data,start,u32(p+8));
        const reader=new Blob([block]).stream().pipeThrough(new DecompressionStream('deflate')).getReader();
        const raw=new Uint8Array(len);
        let cursor=0;
        try {
          while (true) {
            const {done,value}=await reader.read();
            if (done) break;
            raw.set(value,cursor); cursor+=value.length;
          }
        } finally { await reader.cancel(); }
        if (cursor!==len) throw Error('cmap');
        cmap=new DataView(raw.buffer);
      } else cmap=new DataView(data,start,len);
      break;
    }
    if (!cmap) throw Error('cmap');
    const read=i=>cmap.getUint16(i), long=i=>cmap.getUint32(i);
    const maps=[];
    for (let i=0;i<read(2);i++) {
      const p=4+i*8, platform=read(p), id=read(p+2);
      if (platform!==0 && !(platform===3 && (id===1||id===10))) continue;
      const addr=long(p+4), format=read(addr);
      if (format===12 || format===13) {
        const count=long(addr+12);
        if (addr+16+count*12>cmap.byteLength) throw Error('cmap');
        maps.push(n=>{
          let lo=0, hi=count-1;
          while (lo<=hi) {
            const mid=(lo+hi)>>1, g=addr+16+mid*12;
            const start=long(g), end=long(g+4);
            if (n<start) hi=mid-1;
            else if (n>end) lo=mid+1;
            else return long(g+8)+(format===12 ? n-start : 0)>0;
          }
          return false;
        });
      } else if (format===4) {
        const count=read(addr+6)/2, ends=addr+14, starts=ends+count*2+2;
        const deltas=starts+count*2, ranges=deltas+count*2;
        maps.push(n=>{
          if (n>=65535) return false;
          let lo=0, hi=count;
          while (lo<hi) {
            const mid=(lo+hi)>>1;
            if (read(ends+2*mid)<n) lo=mid+1;
            else hi=mid;
          }
          if (lo>=count || n<read(starts+2*lo)) return false;
          const range=ranges+2*lo, offset=read(range), delta=read(deltas+2*lo);
          if (!offset) return ((n+delta)&65535)!==0;
          const glyph=read(range+offset+2*(n-read(starts+2*lo)));
          return !!glyph && ((glyph+delta)&65535)!==0;
        });
      } else if (format===6) {
        maps.push(n=>n>=read(addr+6) && n<read(addr+6)+read(addr+8) && !!read(addr+10+(n-read(addr+6))*2));
      } else if (format===0) {
        maps.push(n=>n<256 && !!cmap.getUint8(addr+6+n));
      }
    }
    if (!maps.length) throw Error('cmap');
    return ch=>maps.some(fn=>fn(ch.codePointAt(0)));
  }
  let fontNumber=0;
  async function loadFace(file) {
    const data=await file.arrayBuffer(), has=await fontCoverage(data);
    const family='ArcticCapture'+(++fontNumber);
    const face=await new FontFace(family,data).load();
    document.fonts.add(face);
    const font='116px "'+family+'"', ctx=ctx2(canvas(1,1));
    ctx.font=font;
    const ref=Array.from('HНАAΩ0').find(has);
    const cap=(ref && ctx.measureText(ref).actualBoundingBoxAscent) || 82;
    function glyph(ch) {
      if (!has(ch)) return null;
      const m=ctx.measureText(ch), left=m.actualBoundingBoxLeft, top=m.actualBoundingBoxAscent;
      const width=left+m.actualBoundingBoxRight, height=top+m.actualBoundingBoxDescent;
      if (width<=0 || height<=0) return null;
      const k=Math.min(1,230/width,180/height);
      const c=canvas(Math.ceil(width*k)+10, Math.ceil(height*k)+10);
      const draw=clear(c);
      draw.fillStyle='#000'; draw.scale(k,k); draw.font=font;
      draw.fillText(ch,left+5/k,top+5/k);
      return {...pixels(c),base:top*k+5,scale:20/(cap*k)};
    }
    return {glyph, dispose:()=>document.fonts.delete(face)};
  }


  // Parse SVG 1.1 font data only. No nodes from the file are inserted into the
  // document. No URL, style, external reference or executable content is followed.
  function svgLines(d, factor, precise=false) {
    if (!d || d.length>160000) throw Error('path');
    const number=/[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/y;
    const skip=/[\s,]*/y;
    let pos=0, command='', x=0, y=0, startX=0, startY=0, prev='', cx=0, cy=0;
    let stroke=[], strokes=[], size=0;
    function space() {skip.lastIndex=pos; skip.exec(d); pos=skip.lastIndex;}
    function read() {
      space(); number.lastIndex=pos;
      const match=number.exec(d);
      if (!match || Math.abs(Number(match[0]))>1e7) throw Error('number');
      pos=number.lastIndex; return Number(match[0]);
    }
    function flag() {
      space();
      const f=d[pos++];
      if (f!=='0' && f!=='1') throw Error('flag');
      return Number(f);
    }
    function point(u,v) {
      if (++size>12000 || !Number.isFinite(u+v) || Math.max(Math.abs(u),Math.abs(v))*factor>160) throw Error('bounds');
      stroke.push(precise?[u*factor,v*factor]:[Math.round(u*factor*1000)/1000,Math.round(v*factor*1000)/1000]);
    }
    function flush() {
      if (stroke.length>1) strokes.push(stroke);
      stroke=[];
    }
    // Endpoint-to-centre conversion for elliptical arcs, SVG 1.1 appendix F.6.
    function arc(rx,ry,angle,big,sweep,u,v) {
      rx=Math.abs(rx); ry=Math.abs(ry);
      if (!rx || !ry || (x===u && y===v)) {point(u,v);return;}
      const c=Math.cos(angle), s=Math.sin(angle);
      const a=(c*(x-u)+s*(y-v))/2, b=(-s*(x-u)+c*(y-v))/2;
      const k=Math.max(1,Math.hypot(a/rx,b/ry));
      rx*=k; ry*=k;
      const f=(big===sweep?-1:1)*Math.sqrt(Math.max(0,1/((a/rx)**2+(b/ry)**2)-1));
      const A=f*rx*b/ry, B=-f*ry*a/rx;
      const ox=c*A-s*B+(x+u)/2, oy=s*A+c*B+(y+v)/2;
      const begin=Math.atan2((b-B)/ry,(a-A)/rx);
      let delta=Math.atan2((-b-B)/ry,(-a-A)/rx)-begin;
      if (sweep && delta<0) delta+=Math.PI*2;
      if (!sweep && delta>0) delta-=Math.PI*2;
      const steps=clamp(Math.ceil(Math.abs(delta)*Math.sqrt(Math.max(rx,ry)*factor*2)),4,100);
      for (let n=1;n<steps;n++) {
        const theta=begin+delta*n/steps;
        point(ox+c*rx*Math.cos(theta)-s*ry*Math.sin(theta),
          oy+s*rx*Math.cos(theta)+c*ry*Math.sin(theta));
      }
      point(u,v);
    }
    space();
    while (pos<d.length) {
      if (/[MLHVCSQTAZmlhvcsqtaz]/.test(d[pos])) command=d[pos++];
      if (!command) throw Error('command');
      const op=command.toUpperCase(), rel=op!==command;
      const X=()=>read()+(rel?x:0), Y=()=>read()+(rel?y:0);
      if (!prev && op!=='M') throw Error('move');
      if (op==='M') {
        flush(); startX=x=X(); startY=y=Y(); point(x,y);
        command=rel?'l':'L';
      } else if (op==='Z') {
        if (x!==startX || y!==startY) point(startX,startY);
        x=startX; y=startY; command='';
      } else if (op==='L' || op==='H' || op==='V') {
        if (op!=='V') x=X();
        if (op!=='H') y=Y();
        point(x,y);
      } else if (op==='A') {
        const rx=read(),ry=read(),angle=read()*Math.PI/180,big=flag(),sweep=flag(),u=X(),v=Y();
        arc(rx,ry,angle,big,sweep,u,v); x=u; y=v;
      } else {
        const cubic=op==='C' || op==='S';
        const reflect=cubic?(prev==='C'||prev==='S'):(prev==='Q'||prev==='T');
        const a=op==='S'||op==='T'?(reflect?2*x-cx:x):X();
        const b=op==='S'||op==='T'?(reflect?2*y-cy:y):Y();
        cx=cubic?X():a; cy=cubic?Y():b;
        const u=X(),v=Y();
        const distance=Math.hypot(a-x,b-y)+Math.hypot(cx-a,cy-b)+Math.hypot(u-cx,v-cy);
        const steps=clamp(Math.ceil(Math.sqrt(distance*factor*6)),3,64);
        for (let n=1; n<=steps; n++) {
          const f=n/steps, g=1-f;
          if (cubic) point(x*g**3+3*a*g*g*f+3*cx*g*f*f+u*f**3,y*g**3+3*b*g*g*f+3*cy*g*f*f+v*f**3);
          else point(x*g*g+2*a*g*f+u*f*f,y*g*g+2*b*g*f+v*f*f);
        }
        x=u; y=v;
      }
      prev=op; space();
    }
    flush();
    return strokes;
  }
  // Geometry stays in standard SVG glyph paths. A power-of-two scale lets a
  // drawing make a round trip through decimal SVG without losing binary precision.
  // Metadata is inert text. Parse only the keys shared with the CLI.
  const svgNs='urn:pero-arctic:handwriting:1', svgScale=64;
  const svgCoord=n=>{
    if (!Number.isFinite(n) || Math.abs(n)>160) throw Error('coordinate');
    return n;
  };
  const svgValue=n=>String(svgCoord(n)*svgScale);
  const svgAttr=(g,key)=>g.getAttributeNS(svgNs,key);
  const svgFlagFields=['connections_enabled','connections_disabled','_inheritsFirst'];
  const creditKeys=['license','license_text','copyright','author','source','additional_licenses'];
  const xmlText=value=>String(value).replace(/[&<>"]/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch]));
  function creditRecords(records) {
    if (!Array.isArray(records) || records.length>16) throw Error('credits');
    const out=[];
    for (const record of records) {
      if (!record || typeof record!=='object' || Array.isArray(record)) throw Error('credits');
      if (!['license','license_text','copyright'].some(k=>typeof record[k]==='string'&&record[k])) continue;
      const clean={};
      for (const k of creditKeys.slice(0,5)) {
        const value=record[k];
        if (typeof value==='string') {
          if (value.length>(['license_text','copyright'].includes(k)?80000:1500) || /[\0\ud800-\udfff]/u.test(value)) throw Error('credits');
          clean[k]=value;
        } else if (k==='source' && value && typeof value==='object') {
          clean.source={};
          for (const key of ['repository','revision','directory','filename','name','sha256','license_sha256','conversion']) {
            const v=value[key];
            if (typeof v==='string' && v.length<=480 && !/[\0\ud800-\udfff]/u.test(v)) clean.source[key]=v;
          }
        }
      }
      if (!out.some(a=>JSON.stringify(a)===JSON.stringify(clean))) out.push(clean);
    }
    if (new Blob([JSON.stringify(out)]).size>1024*1024) throw Error('credits');
    return out;
  }
  const fontCredits=font=>creditRecords([font,...(font.additional_licenses||[])]);
  function mergeCredits(font,records) {
    if (!records?.length) return;
    const merged=creditRecords([...fontCredits(font),...records]);
    Object.assign(font,merged[0]);
    if (merged.length>1) font.additional_licenses=merged.slice(1);
  }
  function hints(g,primary) {
    const out={};
    if (['any','initial','medial','final','isolated'].includes(g.position)) out.position=g.position;
    if (g.context && typeof g.context==='object') {
      out.context={};
      for (const key of ['before','after']) {
        const value=g.context[key];
        out.context[key]=typeof value==='string' && Array.from(value).length<=4 &&
          !/[\p{Cc}\p{Cf}\p{Cs}\p{Cn}]/u.test(value)?value:'';
      }
    }
    for (const k of ['leadIn','lift']) if (Number.isFinite(g[k]) && Math.abs(g[k])<=1000000) out[k]=g[k];
    if (primary && g.word_positions) {
      const roles={};
      for (const role of ['start','middle','end','single']) {
        const n=g.word_positions[role];
        if (Number.isInteger(n) && n>=0 && n<=ArcticGlyphs.limit) roles[role]=n;
      }
      if (Object.keys(roles).length) out.word_positions=roles;
    }
    return out;
  }
  function svgMetrics(g,dots,slot) {
    const attrs=[];
    const field=(k,v)=>attrs.push('arctic:'+k+'="'+v+'"');
    const pair=p=>[svgValue(p[0]),svgValue(p[1])].join(' ');
    for (const key of svgFlagFields) if (typeof g[key]==='boolean') field(key,Number(g[key]));
    if (g._editorLeft!=null) field('left',svgValue(g._editorLeft));
    for (const side of ['in','out']) {
      const point=g[side+'_point'], join=g['join_'+side];
      if (point) field(side+'-point',pair(point));
      if (Array.isArray(join)) field('join-'+side,pair(join));
      else if (join?.point) {
        field('join-'+side+'-point',pair(join.point));
        if (join.handle) field('join-'+side+'-handle',pair(join.handle));
      }
    }
    if (dots.length) field('dots',dots.join(' '));
    const rules=hints(g,slot===1);
    if (Object.keys(rules).length) field('hints',xmlText(JSON.stringify(rules)));
    return attrs.join(' ');
  }

  function svgDetails(node,g,factor) {
    const rules=svgAttr(node,'hints');
    if (rules!=null) {
      if (rules.length>2048) throw Error('hints');
      const raw=JSON.parse(rules);
      if (!raw || typeof raw!=='object' || Array.isArray(raw)) throw Error('hints');
      Object.assign(g,hints(raw,svgAttr(node,'variant')==='1'));
    }
    const pair=key=>{
      const s=svgAttr(node,key);
      if (s==null) return null;
      const coords=s.trim().split(/\s+/);
      if (coords.length!==2) throw Error('pair');
      return coords.map(n=>svgCoord(Number(n)*factor));
    };
    for (const key of svgFlagFields) {
      const value=svgAttr(node,key);
      if (value==='1' || value==='0') g[key]=value==='1';
    }
    if (g._inheritsFirst) throw Error('unexpected fallback');
    const left=svgAttr(node,'left');
    if (left!=null) g._editorLeft=svgCoord(Number(left)*factor);
    for (const side of ['in','out']) {
      const point=pair(side+'-point'), key='join-'+side;
      const pos=pair(key+'-point'), handle=pair(key+'-handle'), legacy=pair(key);
      if (point) g[side+'_point']=point;
      if (legacy) g['join_'+side]=legacy;
      else if (pos) g['join_'+side]=handle?{point:pos,handle}:{point:pos};
    }
    const dots=svgAttr(node,'dots');
    if (dots) for (const s of dots.split(' ')) {
      if (!/^\d{1,5}$/.test(s)) throw Error('index');
      const line=g.strokes[Number(s)];
      if (line?.length!==2 || line[0][0]!==line[1][0] || line[0][1]!==line[1][1]) throw Error('dot');
      line.pop();
    }
    return g;
  }
  function svgFont(xml, targetCap=20) {
    if (/<!ENTITY|<!DOCTYPE[^>]*\[|<\?xml-stylesheet/i.test(xml)) throw Error('xml');
    const doc=new DOMParser().parseFromString(xml.replace(/<!DOCTYPE[^>]*>/i,''),'application/xml');
    const tag=(node,name)=>node.getElementsByTagNameNS('*',name);
    const font=tag(doc,'font')[0];
    if (tag(doc,'parsererror').length || tag(doc,'font').length!==1 ||
        ['script','foreignObject','image','use'].some(name=>tag(doc,name).length)) throw Error('font');
    for (const node of doc.getElementsByTagName('*'))
      if (Array.from(node.attributes).some(a=>/^on/i.test(a.localName)||a.localName==='href')) throw Error('font');
    const face=tag(font,'font-face')[0];
    const attr=(node,key,def)=>Number(node?.getAttribute(key))||def;
    const em=attr(face,'units-per-em',1000);
    const cap=attr(face,'cap-height',attr(face,'ascent',em*.75)), factor=targetCap/cap;
    if (cap<1 || cap>1e7 || !(factor>0 && Number.isFinite(factor))) throw Error('cap');
    const precise=svgAttr(font,'format')==='1';
    const blocks=doc.getElementsByTagNameNS(svgNs,'credits');
    if (blocks.length>1 || blocks[0]?.children.length || blocks[0]?.textContent.length>1024*1024) throw Error('credits');
    const credits=precise&&blocks[0]?creditRecords(JSON.parse(blocks[0].textContent)):[];
    const advance=attr(font,'horiz-adv-x',cap*.7), glyphs=new Map();
    let extras=0;
    for (const g of tag(font,'glyph')) {
      const ch=g.getAttribute('unicode'), d=g.getAttribute('d');
      if (!ch || !d || ch.length>2 || Array.from(ch).length!==1 || !characters(ch).length) continue;
      const width=attr(g,'horiz-adv-x',advance)*factor;
      if (!(width>0 && width<=160)) continue;
      if (!glyphs.has(ch)) glyphs.set(ch,new Map());
      const variants=glyphs.get(ch);
      const slot=precise ? Number(svgAttr(g,'variant')||1) : variants.size+1;
      if (!Number.isInteger(slot) || slot<1 || slot>ArcticGlyphs.limit || variants.has(slot)) {extras++;continue;}
      variants.set(slot,{d,width,g});
    }
    for (const [ch,records] of glyphs) if (!records.size) glyphs.delete(ch);
    if (!glyphs.size) throw Error('glyphs');
    let positions=0;
    for (const forms of glyphs.values()) positions+=Math.max(...forms.keys());
    if (positions>500000) throw Error('size');
    return {chars:[...glyphs.keys()], extras,credits,
      slots(ch) {return [...(glyphs.get(ch)?.keys()||[])].sort((a,b)=>a-b);},
      glyph(ch,slot=1) {
        const rec=glyphs.get(ch)?.get(slot);
        if (!rec) return null;
        try {
          const strokes=svgLines(rec.d,factor,precise);
          if (!strokes.length) return null;
          return precise ? svgDetails(rec.g,{strokes,width:rec.width},factor):
            {strokes,width:Math.round(rec.width*1000)/1000,connections_enabled:false};
        } catch (_) {return null;}
      }};
  }
  function exportRows(font,chars,all) {
    const rows=[];
    for (const ch of chars) {
      const forms=ArcticGlyphs.entries(font.glyphs,ch);
      for (const [i,glyph] of forms.entries()) if ((all || !i) && ink(glyph)) {
        rows.push({ch,slot:i+1,glyph});
      }
    }
    return rows;
  }

  function svgProof(rows,count) {
    // A small script-free specimen renders in browsers without SVG font support.
    // The font itself still contains the complete selected set.
    const preview=rows.slice(0,24), height=82+Math.ceil(preview.length/8)*112;
    const picture=[
      '<title>Arctic · '+count+' '+t('символов','characters')+'</title>',
      '<rect width="100%" height="100%" fill="#f3f6fa"/>',
      '<text x="24" y="42" font-family="sans-serif" font-size="24" font-weight="600" fill="#163a63">Arctic</text>',
      '<text x="790" y="41" text-anchor="end" font-family="sans-serif" font-size="15" fill="#3c5a79">'+
        t('Символов ','Characters ')+count+' · '+t('вариантов ','variants ')+rows.length+'</text>'
    ];
    for (const [i,row] of preview.entries()) {
      const x=16+i%8*98,y=65+Math.floor(i/8)*112;
      const points=row.glyph.strokes.flat(), xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
      const left=Math.min(0,...xs),right=Math.max(row.glyph.width||12,...xs);
      const high=Math.max(22,...ys),low=Math.min(-6,...ys);
      const scale=Math.min(70/(right-left),65/(high-low));
      const dx=45-(right+left)*scale/2, dy=60+(high+low)*scale/2;
      picture.push('<g transform="translate('+x+' '+y+')">',
        '<rect width="91" height="103" rx="8" fill="#fff" stroke="#d7e1eb"/>',
        '<text x="10" y="20" font-family="sans-serif" font-size="13" fill="#3c5a79">&#'+row.ch.codePointAt(0)+'; · '+row.slot+'</text>',
        '<path d="M7 '+dy+'h77" stroke="#aad0be" fill="none"/>',
        '<path d="'+row.d+'" fill="none" stroke="#194d93" stroke-width="1.75" vector-effect="non-scaling-stroke" '+
        'stroke-linecap="round" stroke-linejoin="round" transform="translate('+dx+' '+dy+') scale('+
        (scale/svgScale)+' '+(-scale/svgScale)+')"/></g>');
    }
    return {height,picture:picture.join('\n')};
  }

  function svgExport(font, chars, all=true) {
    const entries=[], rows=exportRows(font,chars,all);
    const count=new Set(rows.map(r=>r.ch)).size;
    if (!rows.length) return null;
    if (count>vectorChars) throw Error('size');
    let points=0;
    for (const row of rows) {
      const {ch,slot,glyph:g}=row;
      const dots=[];
      let n=0;
      row.d=g.strokes.filter(line=>line.length).map((line,i)=>{
        if (line.length===1) dots.push(i);
        n+=Math.max(2,line.length);
        if (n>12000) throw Error('size');
        return line.map(([x,y],j)=>(j?'L':'M')+svgValue(x)+' '+svgValue(y)).join('')+(line.length===1?'l0 0':'');
      }).join('');
      points+=n;
      if (row.d.length>160000 || points>500000) throw Error('size');
      const code=ch.codePointAt(0), hex=code.toString(16).toUpperCase().padStart(4,'0');
      const name=(hex.length===4?'uni':'u')+hex+(slot>1?'.alt'+slot:'');
      const width=g.width??12;
      if (!(width>0)) throw Error('width');
      entries.push('<glyph unicode="&#'+code+';" glyph-name="'+name+'" arctic:variant="'+slot+
        '" horiz-adv-x="'+svgValue(width)+'" '+svgMetrics(g,dots,slot)+' d="'+row.d+'"/>');
    }
    const cap=svgCoord(font.cap_height||20), descent=svgCoord(Math.abs(font.descender||-10));
    const proof=svgProof(rows,count);
    const credits=fontCredits(font);
    const xml=['<?xml version="1.0" encoding="UTF-8"?>',
      '<svg xmlns="http://www.w3.org/2000/svg" xmlns:arctic="'+svgNs+'" version="1.1" width="816" height="'+
      proof.height+'" viewBox="0 0 816 '+proof.height+'">',
      credits.length?'<metadata><arctic:credits>'+xmlText(JSON.stringify(credits))+'</arctic:credits></metadata>':'',
      '<defs><font id="Arctic" arctic:format="1" arctic:cursive="'+Number(!!font.cursive_enabled)+'" horiz-adv-x="'+svgValue(font.default_width||12)+'" '+
        'fill="none" stroke="currentColor" stroke-width="24" stroke-linejoin="round" stroke-linecap="round">',
      '<font-face font-family="Arctic" units-per-em="'+Math.round((cap+descent)*svgScale)+'" ascent="'+
        svgValue(cap)+'" descent="'+svgValue(descent)+'" cap-height="'+svgValue(cap)+'" x-height="'+svgValue(cap/2)+'"/>',
      '<missing-glyph horiz-adv-x="768"/><glyph unicode=" " glyph-name="space" horiz-adv-x="512"/>',
      ...entries,'</font></defs>',proof.picture,'</svg>'].join('\n');
    const blob=new Blob([xml],{type:'image/svg+xml;charset=utf-8'});
    if (blob.size>8*1024*1024) throw Error('size');
    return {blob,count,variants:rows.length};
  }

  // A4 PDF made from our own sheet canvases. No third-party PDF runtime is needed
  // on the recipient's laptop and the paper dimensions stay fixed across browsers.
  async function pdf(chars, active) {
    const total=Math.ceil(chars.length/capacity), pieces=[], offsets=[0];
    let len=0;
    const add=piece=>{pieces.push(piece); len+=typeof piece==='string'?piece.length:piece.byteLength;};
    const obj=(n,body)=>{offsets[n]=len; add(n+' 0 obj\n'+body+'\nendobj\n');};
    add('%PDF-1.4\n');
    obj(1,'<< /Type /Catalog /Pages 2 0 R >>');
    obj(2,'<< /Type /Pages /Count '+total+' /Kids ['+Array.from({length:total},(_,i)=>(3+i*3)+' 0 R').join(' ')+'] >>');
    for (let i=0; i<total; i++) {
      if (!active()) return null;
      const c=sheet(chars.slice(i*capacity,(i+1)*capacity),i+1,total);
      const jpg=await new Promise(resolve=>c.toBlob(resolve,'image/jpeg',.98));
      const source=await jpg.arrayBuffer(), p=3+i*3;
      obj(p,'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595.276 841.89] /Resources << /XObject << /S '+(p+2)+' 0 R >> >> /Contents '+(p+1)+' 0 R >>');
      const content='q 595.276 0 0 841.89 0 0 cm /S Do Q\n';
      obj(p+1,'<< /Length '+content.length+' >>\nstream\n'+content+'endstream');
      offsets[p+2]=len;
      add((p+2)+' 0 obj\n<< /Type /XObject /Subtype /Image /ColorSpace /DeviceRGB /BitsPerComponent 8 /Width '+c.width+' /Height '+c.height+' /Filter /DCTDecode /Length '+source.byteLength+' >>\nstream\n');
      add(source); add('\nendstream\nendobj\n');
      c.width=c.height=1;
    }
    const start=len;
    add('xref\n0 '+offsets.length+'\n0000000000 65535 f \n');
    for (const off of offsets.slice(1)) add(String(off).padStart(10,'0')+' 00000 n \n');
    add('trailer\n<< /Size '+offsets.length+' /Root 1 0 R >>\nstartxref\n'+start+'\n%%EOF\n');
    return new Blob(pieces,{type:'application/pdf'});
  }
  function download(blob,name) {
    const url=URL.createObjectURL(blob), a=document.createElement('a');
    a.href=url; a.download=name; a.click();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
  async function loadPhoto(file) {
    if (!/\.(?:jpe?g|png|webp|bmp)$/i.test(file.name)) throw Error('format');
    const image=await createImageBitmap(file,{imageOrientation:'from-image'});
    try {
      const scale=Math.min(1,3200/Math.max(image.width,image.height));
      const c=canvas(Math.round(image.width*scale),Math.round(image.height*scale));
      if (Math.min(c.width,c.height)<8) throw Error('size');
      clear(c).drawImage(image,0,0,c.width,c.height);
      return c;
    } finally {image.close();}
  }


  function drawPreview(c, item, original) {
    const ctx=clear(c), r=item.raster;
    if (r && original) {
      const temp=canvas(r.w,r.h), img=ctx2(temp).createImageData(r.w,r.h);
      for (let i=0;i<r.gray.length;i++) {
        const p=4*i;
        img.data[p]=img.data[p+1]=img.data[p+2]=r.gray[i]; img.data[p+3]=255;
      }
      ctx2(temp).putImageData(img,0,0);
      const k=Math.min(c.width/r.w,c.height/r.h);
      ctx.drawImage(temp,(c.width-r.w*k)/2,(c.height-r.h*k)/2,r.w*k,r.h*k);
    } else if (item.glyph) {
      const lines=item.glyph.strokes, points=lines.flat();
      const xx=points.map(p=>p[0]), yy=points.map(p=>p[1]);
      const low=Math.min(-6,...yy), high=Math.max(22,...yy), left=Math.min(0,...xx),right=Math.max(item.glyph.width,...xx);
      const k=Math.min((c.width-16)/(right-left),(c.height-12)/(high-low));
      const origin=c.width/2-(right+left)*k/2, baseline=(c.height+(high+low)*k)/2;
      ctx.strokeStyle='#91bda3'; ctx.lineWidth=1.5;
      ctx.beginPath(); ctx.moveTo(0,baseline); ctx.lineTo(c.width,baseline); ctx.stroke();
      ctx.strokeStyle='#154c94'; ctx.lineWidth=2.8; ctx.lineJoin=ctx.lineCap='round';
      ctx.beginPath();
      for (const stroke of lines) for (let j=0;j<stroke.length;j++) {
        const [x,y]=stroke[j]; ctx[j?'lineTo':'moveTo'](origin+x*k, baseline-y*k);
        if (stroke.length===1) ctx.lineTo(origin+x*k,baseline-y*k);
      }
      ctx.stroke();
    }
  }

  const modes=[['sheet','Бланк A4','A4 sheet'],['crop','Буква с фото','Photo crop'],
    ['font','TTF / OTF / WOFF','TTF / OTF / WOFF'],['svg','SVG-шрифт','SVG font']];
  function markup() {
    return [
      '<header class="fc-head"><div><h2 id="fc-title">'+t('Импорт почерка','Import handwriting')+'</h2>',
      '<p>'+t('Обработка на этом устройстве. Исходные файлы никуда не отправляются.','Processed locally. Source files stay on this device.')+'</p></div>',
      '<button type="button" class="fc-close" id="fc-close" aria-label="'+t('Закрыть','Close')+'">×</button></header>',
      '<div class="fc-tabs" role="group" aria-label="'+t('Источник','Source')+'">',
      ...modes.map(([id,ru,english])=>'<button type="button" id="fc-'+id+'" data-fc-source="'+id+'">'+t(ru,english)+'</button>'),
      '</div><div class="fc-body"><section class="fc-controls">',
      '<div id="fc-sets" class="fc-field"><label for="fc-set">'+t('Набор символов','Character set')+'</label>',
      '<select id="fc-set"><option value="category">'+t('Текущая категория','Current category')+'</option>',
      '<option value="alphabet">'+t('Весь алфавит','Full alphabet')+'</option>',
      '<option value="missing">'+t('Пустые буквы алфавита','Missing letters')+'</option>',
      '<option value="digits">'+t('Цифры','Digits')+'</option>',
      '<option value="custom">'+t('Свой набор','Custom set')+'</option></select>',
      '<textarea id="fc-chars" rows="2" spellcheck="false" aria-label="'+t('Символы для импорта','Characters to import')+'"></textarea>',
      '<small id="fc-count"></small></div>',
      '<label class="fc-field" id="fc-single">'+t('Какой символ на фото?','Character in the photo')+
        '<input type="text" id="fc-char" spellcheck="false" autocomplete="off"></label>',
      '<div id="fc-print" class="fc-field"><button type="button" id="fc-pdf">'+t('Скачать бланк A4 в PDF','Download A4 sheet as PDF')+'</button>',
      '<small>'+t('Распечатайте при 100%. Заполните тёмной ручкой. Снимите весь лист с четырьмя чёрными метками.','Print at 100%. Use dark ink. Photograph the whole sheet with all four black marks.')+'</small></div>',
      '<div class="fc-field"><input type="file" id="fc-file" aria-label="'+t('Файл','File')+'" hidden>',
      '<button type="button" id="fc-pick" class="fc-primary"></button><small id="fc-filename"></small>',
      '<button type="button" id="fc-reset">'+t('К бланку','Back to sheet')+'</button>',
      '<button type="button" id="fc-manual">'+t('Указать четыре метки','Mark four corners')+'</button></div>',
      '<div class="fc-field" id="fc-svg-tools"><label class="fc-toggle"><input type="checkbox" id="fc-all-svg" checked>'+
        t('Все символы почерка','All characters')+'</label>',
      '<label class="fc-toggle"><input type="checkbox" id="fc-svg-alts" checked>'+t('Все варианты букв','All letter variants')+'</label>',
      '<button type="button" id="fc-current">'+t('Вернуться к своему почерку','Back to my handwriting')+'</button>',
      '<small>'+t('Arctic сохраняет до 512 вариантов на знак, назначения в слове, соединения и лицензии. Для первого варианта снимите вторую отметку.',
        'Arctic keeps up to 512 forms per character, word positions, joins and licenses. Clear the second box to use only the first form.')+'</small></div>',
      '<div class="fc-field" id="fc-crop-tools"><label for="fc-base">'+t('Нижняя линия','Baseline')+' <output id="fc-base-val">76%</output></label>',
      '<input type="range" min="5" max="100" value="76" id="fc-base">',
      '<details><summary>'+t('Координаты рамки, %','Crop coordinates, %')+'</summary><div class="fc-box-inputs">',
      ...[['x','Слева','Left'],['y','Сверху','Top'],['w','Ширина','Width'],['h','Высота','Height']].map(([id,ru,english])=>
        '<label>'+t(ru,english)+'<input type="number" step=".1" min="0" max="100" id="fc-box-'+id+'"></label>'),
      '</div></details></div>',
      '<div class="fc-field" id="fc-contrast"><label for="fc-ink">'+t('Чувствительность','Ink sensitivity')+' <output id="fc-ink-val">64%</output></label>',
      '<input type="range" min="25" max="93" value="64" id="fc-ink"><small>'+
        t('Уменьшите, если захватывается разлиновка. Увеличьте для бледных штрихов.','Reduce to ignore ruling. Increase to pick up pale strokes.')+'</small></div>',
      '<div class="fc-field" id="fc-policy-field"><label for="fc-policy">'+t('Если буква уже есть','Existing characters')+'</label>',
      '<select id="fc-policy"><option value="new">'+t('Пропустить','Skip')+'</option>',
      '<option value="extra">'+t('Занять свободный вариант','Use a free variant')+'</option>',
      '<option value="replace">'+t('Заменить первый вариант','Replace first variant')+'</option>',
      '<option value="match" id="fc-match">'+t('Заменить по номеру варианта','Replace matching variants')+'</option></select></div>',
      '<small id="fc-hint"></small></section>',
      '<section class="fc-work" aria-label="'+t('Предпросмотр','Preview')+'">',
      '<div class="fc-toolbar" id="fc-pager"><button type="button" id="fc-prev" aria-label="'+t('Назад','Back')+'">←</button><span id="fc-page"></span>',
      '<button type="button" id="fc-next" aria-label="'+t('Далее','Next')+'">→</button></div>',
      '<div class="fc-toolbar" id="fc-bulk"><button type="button" id="fc-all">'+t('Выбрать все','Select all')+'</button>',
      '<button type="button" id="fc-none">'+t('Снять выбор','Clear selection')+'</button>',
      '<label class="fc-toggle" id="fc-compare"><input type="checkbox" id="fc-original">'+t('Оригинал','Original')+'</label></div>',
      '<div id="fc-stage"><div id="fc-empty"><span aria-hidden="true" id="fc-sample"></span><p id="fc-empty-text"></p></div>',
      '<section id="fc-proof" hidden aria-labelledby="fc-proof-label"><div class="fc-proof-heading">'+
        '<h3 id="fc-proof-label">'+t('Мой почерк','My handwriting')+'</h3><span id="fc-proof-count"></span></div>'+
        '<div id="fc-proof-grid"></div></section>',
      '<canvas id="fc-canvas" hidden role="img"></canvas>',
      '<div id="fc-grid" role="group" aria-label="'+t('Выберите буквы','Select letters')+'"></div></div></section></div>',
      '<footer class="fc-footer"><div id="fc-status" aria-live="polite" role="status"></div>',
      '<button type="button" id="fc-undo" hidden>'+t('Отменить импорт','Undo import')+'</button>',
      '<button type="button" id="fc-export" class="fc-primary" hidden>'+t('Скачать SVG-шрифт','Download SVG font')+'</button>',
      '<button type="button" id="fc-apply" class="fc-primary" disabled>'+t('Добавить','Import')+'</button></footer>'
    ].join('');
  }

  function open() {
    const b=builder();
    if (!b?.fontData || document.getElementById('font-capture')) return;
    b.syncInheritedVariants?.();
    const d=document.createElement('dialog');
    d.id='font-capture'; d.setAttribute('aria-labelledby','fc-title'); d.setAttribute('translate','no');
    d.innerHTML=markup();
    document.body.append(d);
    const $=id=>d.querySelector('#fc-'+id);
    const hide=(id,yes=true)=>$(id).hidden=!!yes;
    const message=(text,problem=false)=>{$('status').textContent=text; $('status').classList.toggle('fc-warn',problem);};
    const c=$('canvas'), stage=$('stage'), grid=$('grid'), file=$('file');
    let mode='sheet', page=0, photo=null, photoData=null, rect=null, drag=null;
    let manual=null, layout=null, loaded=null, items=[], version=0, timer=0, busy=false, saving=false;
    let undo=null, name='', focusCh=null, cursor=null;
    const category=()=>b.categories[b.currentCategory]||b.currentChar||'';
    const alphabet=()=>b.alphabet ? b.alphabet.lower+b.alphabet.upper :
      (b.currentCategory.startsWith('en') ? b.categories.en_lower+b.categories.en_upper : b.categories.ru_lower+b.categories.ru_upper);
    const sourceGlyphs=()=>{
      const unique=new Set();
      for (const [k,v] of Object.entries(b.fontData.glyphs)) {
        const ch=k.replace(/_v[23]$/,'');
        if ((ink(v)||v?.variants?.some(ink)) && ch.length<=2 && Array.from(ch).length===1 && characters(ch).length) unique.add(ch);
      }
      return [...unique];
    };
    const charList=()=>mode==='crop'?characters($('char').value):
      mode==='svg' && $('all-svg').checked ? (loaded?.chars || sourceGlyphs()) : characters($('chars').value);
    const policy=()=>$('policy').value;
    const allSvg=()=>mode==='svg' && $('all-svg').checked;
    const exporting=()=>mode==='svg' && !loaded;
    function assignSlots() {
      // Resolve the complete set first. Committing a primary must not block
      // its later forms, and unchecked rows must not consume free slots.
      const families=new Map(), option=policy();
      for (const item of items) {
        const {ch,slot}=item;
        if (!families.has(ch)) {
          const forms=ArcticGlyphs.entries(b.fontData.glyphs,ch);
          families.set(ch,{forms,used:forms.some(ink),next:1});
        }
        const family=families.get(ch);
        if (!item.glyph) item.target=0;
        else if (option==='new') item.target=family.used?0:slot;
        else if (option==='extra') {
          while (family.next<=ArcticGlyphs.limit && ink(family.forms[family.next-1])) family.next++;
          item.target=family.next<=ArcticGlyphs.limit?family.next:0;
          if (item.checked && item.target) family.next++;
        } else item.target=option==='match'||slot===1?slot:0;
      }
    }
    function changeSet() {
      const set=$('set').value;
      if (set==='category') $('chars').value=category();
      if (set==='alphabet') $('chars').value=alphabet();
      if (set==='missing') $('chars').value=characters(alphabet()).filter(ch=>!occupied(b,ch)).join('');
      if (set==='digits') $('chars').value=b.categories.digits;
      if (set==='custom') {$('chars').focus(); $('chars').select();}
      page=0;
    }
    function clearSource() {
      version++; clearTimeout(timer);
      loaded?.dispose?.();
      loaded=photo=photoData=manual=layout=rect=drag=cursor=null;
      busy=false; name=''; items=[]; page=0; file.value=''; $('original').checked=false;
      c.width=c.height=1;
    }
    function changed(nextMode) {
      if (saving) return;
      clearSource(); mode=nextMode; page=0;
      $('ink').value=64; $('base').value=76;
      $('policy').value='new';
      file.accept=mode==='font'?'.ttf,.otf,.woff':mode==='svg'?'.svg':'.jpg,.jpeg,.png,.webp,.bmp';
      for (const btn of d.querySelectorAll('[data-fc-source]')) btn.setAttribute('aria-pressed',String(btn.dataset.fcSource===mode));
      $('pick').textContent=mode==='sheet'?t('Открыть фото бланка','Open a sheet photo'):
        mode==='crop'?t('Открыть фото тетради','Open a notebook photo'):
        mode==='svg'?t('Открыть SVG-шрифт','Open SVG font'):t('Выбрать файл шрифта','Choose a font file');
      $('hint').textContent=mode==='sheet'?t('Порядок букв записан на бланке. Загружайте по одной странице.','The sheet records its own letter order. Import one page at a time.'):
        mode==='crop'?t('Обведите букву рамкой. Совместите зелёную линию с низом буквы.','Drag around a letter. Align the green line with its baseline.'):
        mode==='font'?t('Для тонких штрихов лучше подходят простые шрифты. Проверьте соединения и точки.','Simple fonts give cleaner centerlines. Check joins and dots.'):
        t('Используйте SVG с элементами font и glyph. Обычные рисунки не подойдут.','Use an SVG with font and glyph elements. Plain drawings are not supported.');
      render();
    }


    function selected() {
      return items.filter(it=>it.checked && it.glyph && it.target);
    }
    function syncActions() {
      assignSlots();
      const picked=selected().length;
      $('apply').disabled=!picked||busy||saving;
      const replacing=['replace','match'].includes(policy());
      $('apply').textContent=(replacing?t('Заменить','Replace'):t('Добавить','Import'))+(picked?' · '+picked:'');
      hide('undo',!undo);
      $('undo').disabled=busy||saving;
      $('policy').disabled=saving;
      $('pick').disabled=saving;
      $('close').disabled=saving;
      $('export').disabled=saving||busy||!$('proof-grid').childElementCount;
      if (items.length && !busy && !saving) {
        const skipped=items.filter(i=>i.glyph && !i.target).length;
        const empty=items.filter(i=>!i.glyph).length;
        message(t('Выбрано ','Selected ')+picked+' / '+items.length+
          (skipped?' · '+t('пропущено ','skipped ')+skipped:'')+
          (empty?' · '+t('без штрихов ','empty ')+empty:'')+
          (loaded?.extras?' · '+t('сверх лимита вариантов ','extra variants skipped ')+loaded.extras:'')+
          (policy()==='replace'?' · '+t('Первый вариант будет заменён','First variants will be replaced'):
            policy()==='match'?' · '+t('Заменятся только отмеченные варианты','Only checked variants will be replaced'):''),
          replacing);
      }
    }
    function redrawTiles() {
      for (let i=0;i<grid.children.length;i++) {
        drawPreview(grid.children[i].querySelector('canvas'),items[page*tileLimit+i],$('original').checked);
      }
    }
    function tiles() {
      assignSlots();
      const frag=document.createDocumentFragment();
      for (const it of items.slice(page*tileLimit,(page+1)*tileLimit)) {
        const v=it.target, usable=v && it.glyph;
        const row=document.createElement('label');
        row.className='fc-tile';
        const ch=document.createElement('strong'); ch.textContent=it.ch+(it.alts?' · '+it.slot:'');
        const check=document.createElement('input'); check.type='checkbox'; check.disabled=!usable;
        check.checked=!!(usable && it.checked);
        check.addEventListener('change',()=>{
          it.checked=check.checked;
          if (policy()==='extra' && it.alts) {
            const index=items.indexOf(it)-page*tileLimit;
            tiles();
            grid.children[index].querySelector('input').focus({preventScroll:true});
          }
          syncActions();
        });
        const thumbnail=canvas(168,140);
        thumbnail.setAttribute('aria-hidden','true');
        const detail=document.createElement('small');
        detail.textContent=!it.glyph ? (mode==='font'||mode==='svg'?t('Нет знака','Missing'):t('Пусто','Empty')):
          !v ? policy()==='replace' ? t('Пропущен','Skipped') : t('Уже есть','Existing') : t('Вариант ','Variant ')+v;
        row.append(ch,check,thumbnail,detail); frag.append(row);
      }
      grid.replaceChildren(frag);
      redrawTiles();
    }
    function drawSource() {
      if (!photo) return;
      if (c.width!==photo.width || c.height!==photo.height) {c.width=photo.width; c.height=photo.height;}
      const ctx=ctx2(c); ctx.drawImage(photo,0,0);
      const w=c.width, h=c.height, unit=Math.max(w,h)/600;
      ctx.lineWidth=Math.max(1,unit*2.7);
      if (manual) {
        if (cursor && c.matches(':focus-visible')) {
          const [x,y]=cursor;
          ctx.beginPath(); ctx.moveTo(x-unit*12,y); ctx.lineTo(x+unit*12,y);
          ctx.moveTo(x,y-unit*12); ctx.lineTo(x,y+unit*12);
          ctx.strokeStyle='#eb4e16'; ctx.stroke();
        }
        for (const [x,y] of manual) {
          ctx.beginPath(); ctx.arc(x,y,unit*12,0,Math.PI*2); ctx.strokeStyle='#fcfeff'; ctx.stroke();
          ctx.beginPath(); ctx.arc(x,y,unit*15,0,Math.PI*2); ctx.strokeStyle='#165ed2'; ctx.stroke();
        }
      } else if (rect) {
        const [x,y,rw,rh]=rect;
        ctx.fillStyle='rgba(12,21,35,.38)';
        ctx.beginPath(); ctx.rect(0,0,w,h); ctx.rect(x,y,rw,rh); ctx.fill('evenodd');
        ctx.strokeStyle='#165fbd'; ctx.strokeRect(x,y,rw,rh);
        ctx.strokeStyle='#068347';
        const y0=y+rh*Number($('base').value)/100;
        ctx.beginPath(); ctx.moveTo(x,y0); ctx.lineTo(x+rw,y0); ctx.stroke();
      }
    }
    function boxInputs() {
      if (rect) ['x','y','w','h'].forEach((id,i)=>{
        $('box-'+id).value=(rect[i]*100/(i%2?photo.height:photo.width)).toFixed(2);
      });
    }
    function proof(rows) {
      const groups=new Map();
      for (const row of rows) {
        if (!groups.has(row.ch)) groups.set(row.ch,[]);
        groups.get(row.ch).push(row);
      }
      const fragment=document.createDocumentFragment();
      // Keep the live specimen compact even when a whole alphabet is selected.
      // The character-set picker can focus the sample on any custom group.
      for (const [letter,variants] of [...groups].slice(0,36)) {
        const card=document.createElement('article');
        const label=document.createElement('div'), ch=document.createElement('strong');
        ch.textContent=letter;
        const code=document.createElement('small');
        code.textContent='U+'+letter.codePointAt(0).toString(16).toUpperCase().padStart(4,'0');
        label.append(ch,code);card.append(label);
        const samples=document.createElement('div'); samples.className='fc-proof-samples';
        if (variants.length>3) code.textContent+=' · '+t('форм ','forms ')+variants.length;
        for (const row of variants.slice(0,3)) {
          const sample=document.createElement('figure'), image=canvas(160,134);
          const caption=document.createElement('figcaption');
          caption.textContent=t('Вариант ','Variant ')+row.slot;
          image.setAttribute('role','img');
          image.setAttribute('aria-label',letter+' · '+caption.textContent);
          drawPreview(image,row,false);
          sample.append(image, caption);
          samples.append(sample);
        }
        card.append(samples);
        fragment.append(card);
      }
      $('proof-count').textContent=t('Символов ','Characters ')+groups.size+' · '+t('вариантов ','variants ')+rows.length;
      $('proof-grid').replaceChildren(fragment);
      return groups.size;
    }

    function render() {
      const sheetMode=mode==='sheet', crop=mode==='crop', svg=mode==='svg';
      const list=charList(), limit=svg?vectorChars:maxChars;
      const pages=items.length?Math.ceil(items.length/tileLimit):Math.ceil(list.length/capacity);
      page=clamp(page,0,Math.max(0,pages-1));
      const valid=list.length && list.length<=limit;
      const template=sheetMode && !photo && valid;
      const image=!!photo && (crop || !!manual);
      const own=exporting(), allVariants=$('svg-alts').checked;
      const proofCount=proof(own&&valid&&!busy?exportRows(b.fontData,list,allVariants):[]);
      hide('sets',crop||allSvg()||(sheetMode&&photo)); hide('single',!crop);
      hide('print',!sheetMode || photo); hide('svg-tools',!svg);
      hide('policy-field',own); hide('apply',own); hide('export',!own);
      hide('current',!svg || own); hide('proof',!proofCount);
      hide('match',!svg); $('match').disabled=!svg;
      if (svg) $('hint').textContent=own?
        t('SVG можно открыть в браузере как образец. Редактор восстановит штрихи и точки соединений.','Open the SVG as a specimen in a browser. The editor restores pen paths and joins.'):
        t('Цифра рядом с буквой указывает вариант в файле. Внизу показано, куда он попадёт.','The number by a character is its source variant. The label below shows the destination.');
      hide('reset',!sheetMode || !photo); hide('manual',!sheetMode || !photo);
      hide('crop-tools',!crop || !photo); hide('contrast',!layout && !(crop && image));
      hide('filename',!name); hide('pager',(!template&&!items.length) || pages<=1);
      hide('compare',svg); hide('bulk',items.length<=1);
      hide('grid',items.length===0); hide('canvas',!template&&!image);
      hide('empty',template || image || items.length || proofCount);
      $('count').textContent=t('Символов ','Characters ')+list.length+(sheetMode?' · '+t('листов ','sheets ')+pages:'');
      $('count').classList.toggle('fc-warn',!valid);
      $('filename').textContent=name;
      $('pdf').disabled=!valid||busy||saving;
      $('prev').disabled=page===0; $('next').disabled=page>=pages-1;
      $('page').textContent=(page+1)+' / '+pages;
      $('base-val').value=$('base').value+'%'; $('ink-val').value=$('ink').value+'%';
      c.classList.toggle('fc-interactive',image);
      c.tabIndex=manual?0:-1;
      stage.classList.toggle('fc-cropping',crop&&image);
      c.setAttribute('aria-label',template?t('Бланк A4','A4 sheet'):manual?t('Метки по часовой стрелке','Markers in clockwise order'):t('Рамка вокруг буквы','Character crop'));
      if (template) {
        const source=sheet(list.slice(page*capacity,(page+1)*capacity),page+1,pages,true);
        c.width=source.width; c.height=source.height; ctx2(c).drawImage(source,0,0);
      } else if (image) drawSource();
      $('sample').textContent=crop?($('char').value||'А'):'Aa';
      $('empty-text').textContent=crop?t('Выберите снимок и обведите одну букву.','Choose a photo and draw a box around one character.'):
        svg?t('Импортируйте готовые линии или экспортируйте свой почерк.','Import line paths or export your handwriting.'):
        sheetMode?t('Добавьте символы в набор.','Add characters to your set.'):
        t('Откройте шрифт, чтобы увидеть его однолинейные штрихи.','Open a font to preview its single-line strokes.');
      tiles();
      if (!items.length && !busy && !saving) {
        const invalid=!valid && !allSvg() && !layout && !manual;
        if (manual) message(t('Кликните по центрам меток по часовой стрелке или используйте стрелки и Enter. Отмечено ','Click marker centres clockwise or use arrow keys and Enter. Marked ')+manual.length+' / 4');
        else if (own && proofCount) message(t(
          'В образце до 36 символов и по три формы. В файл войдёт весь выбранный набор.',
          'The preview shows up to 36 characters and three forms each. The complete selection is exported.'));
        else if (invalid || (own && !proofCount)) message(list.length>limit?t('Не более ','Select at most ')+limit+t(' символов за раз.',' characters at once.'):
          own?t('В этом наборе ещё нет нарисованных букв.','This set has no drawn characters.') :
          t('Укажите хотя бы один символ.','Choose at least one character.'),true);
        else if (template) message(t('Можно открыть уже заполненный бланк.','You can also open a completed sheet.'));
        else message(t('Почерк изменится только после подтверждения.','The handwriting changes only when you confirm.'));
      }
      syncActions();
    }
    function manualStart() {
      version++; busy=false; layout=null; items=[]; manual=[];
      cursor=[photo.width*.05,photo.height*.04];
      render();
      c.focus();
    }

    async function process() {
      clearTimeout(timer);
      const n=++version;
      const list=layout?.chars || charList();
      const available=layout || (photo && rect) || loaded;
      const last=new Map(items.map(item=>[glyphKey(item.ch,item.slot),item.checked]));
      const limit=mode==='svg'?vectorChars:maxChars;
      if (!available || !list.length || list.length>limit || (mode==='crop' && list.length!==1)) {
        items=[]; busy=false; render();
        if (mode==='crop' && list.length!==1) message(t('Укажите один символ.','Enter one character.'),true);
        if (list.length>limit) message(t('Выберите до ','Select up to ')+limit+t(' символов за раз.',' characters at once.'),true);
        return;
      }
      busy=true; syncActions(); message(t('Подготовка штрихов…','Preparing strokes…'));
      const work=[], sensitivity=Number($('ink').value);
      let totalPoints=0;
      try {
        for (const [i,ch] of list.entries()) {
          if (!(i%10)) {
            message(t('Подготовка штрихов ','Preparing strokes ')+(i+1)+' / '+list.length);
            await nextFrame();
            if (n!==version) return;
          }
          const raster=layout?extractCell(photoData,layout,i):
            mode==='crop'?photoCrop(photoData,rect,Number($('base').value)):
            mode==='font'?loaded.glyph(ch):null;
          const slots=mode==='svg' && $('svg-alts').checked?loaded.slots(ch):[1];
          for (const slot of slots.length?slots:[1]) {
            if (work.length && work.length%100===0) {
              await nextFrame();
              if (n!==version) return;
            }
            const glyph=mode==='svg'?loaded.glyph(ch,slot):trace(raster,sensitivity);
            if (glyph) totalPoints+=glyph.strokes.reduce((sum,line)=>sum+line.length,0);
            if (totalPoints>500000) throw Error('size');
            work.push({ch,slot,alts:slots.length>1||slot!==1,raster,glyph,
              checked:last.get(glyphKey(ch,slot))??true});
          }
        }
        if (n!==version) return;
        busy=false; items=work; render();
      } catch (_) {
        if (n!==version) return;
        busy=false; items=[]; render();
        message(t('Не удалось разобрать набор. Попробуйте выбрать меньше символов.','Could not process this set. Try selecting fewer characters.'),true);
      }
    }
    function delay() {
      clearTimeout(timer); version++; busy=true; syncActions();
      timer=setTimeout(process,140);
    }
    async function useFile(input) {
      if (!input || saving) return;
      clearSource();
      const token=version;
      name=input.name; busy=true; render(); message(t('Читаю файл…','Reading file…'));
      try {
        if (input.size>32*1024*1024 || (mode==='svg' && input.size>8*1024*1024)) throw Error('fileSize');
        if (mode==='svg' || mode==='font') {
          const resource=mode==='font'?await loadFace(input):svgFont(await input.text(),b.fontData.cap_height||20);
          if (token!==version) {resource.dispose?.();return;}
          loaded=resource;
        } else {
          const image=await loadPhoto(input);
          if (token!==version) return;
          photo=image; photoData=pixels(photo);
          if (mode==='sheet') {
            layout=locate(photoData);
            if (!layout) {
              manualStart();
              message(t('Код бланка не прочитан. Нажмите центры четырёх меток по часовой стрелке.','Sheet code unreadable. Click the four marker centers clockwise.'),true);
              return;
            }
          } else {
            rect=[0,0,photo.width,photo.height]; boxInputs();
          }
        }
        await process();
      } catch (e) {
        if (token!==version) return;
        clearSource(); render();
        message(e.message==='fileSize'?t('Файл слишком большой. Лимит 8 МБ для SVG и 32 МБ для остальных.','File too large. Limits are 8 MB for SVG and 32 MB otherwise.'):
          mode==='font'?t('Не удалось открыть шрифт. Выберите TTF, OTF или WOFF.','Could not open font. Choose TTF, OTF or WOFF.'):
          mode==='svg'?t('Не найден безопасный SVG-шрифт с путями букв.','No readable SVG font with glyph paths found.'):
          t('Не удалось открыть фото. Выберите JPEG, PNG, BMP или WebP.','Could not open image. Choose JPEG, PNG, BMP or WebP.'),true);
      }
    }


    const clone=value=>value===undefined?undefined:JSON.parse(JSON.stringify(value));
    function restore(snapshot) {
      const current=b.fontData.glyphs;
      for (const [k,v] of snapshot.entries) {
        if (v===undefined) delete current[k]; else current[k]=v;
      }
      for (const [key,value] of snapshot.credits) {
        if (value===undefined) delete b.fontData[key]; else b.fontData[key]=value;
      }
      if (snapshot.custom) b.customizedGlyphs=new Set(snapshot.custom);
      b.pendingGlyphEdit=null;
    }
    async function commit(revert) {
      if (busy || saving) return;
      const chosen=selected();
      if (revert ? (!undo || undo.font!==b.fontData) : !chosen.length) return;
      saving=true; syncActions();
      d.querySelector('.fc-body').inert=true; d.querySelector('.fc-tabs').inert=true;
      const glyphs=b.fontData.glyphs;
      const before={font:b.fontData, entries:new Map(), custom:b.customizedGlyphs?[...b.customizedGlyphs]:null,
        credits:creditKeys.map(key=>[key,clone(b.fontData[key])])};
      const saveKey=k=>{if (!before.entries.has(k)) before.entries.set(k,clone(glyphs[k]));};
      try {
        message(t('Сохраняю почерк…','Saving handwriting…'));
        if (revert) {
          for (const k of undo.entries.keys()) saveKey(k);
          restore(undo);
          focusCh=null;
        } else {
          if (mode==='svg') mergeCredits(b.fontData,loaded.credits);
          const destinations=new Map();
          for (const item of chosen) {
            if (!destinations.has(item.ch)) {
              destinations.set(item.ch,new Map());
              for (const n of [1,2,3]) saveKey(glyphKey(item.ch,n));
              ArcticGlyphs.normalize(glyphs,item.ch);
            }
            destinations.get(item.ch).set(item.slot,item.target);
          }
          for (const item of chosen) {
            const v=item.target;
            if (!v) continue;
            const ch=item.ch, incoming=ArcticGlyphs.single(item.glyph);
            if (v!==1) delete incoming.word_positions;
            if (v===1) {
              const prior=glyphs[ch];
              if (prior?.variants?.length) incoming.variants=prior.variants;
              if (incoming.word_positions) {
                const roles={}, map=destinations.get(ch);
                for (const [role,slot] of Object.entries(incoming.word_positions)) {
                  if (slot===0 || map.has(slot)) roles[role]=map.get(slot)||0;
                }
                if (Object.keys(roles).length) incoming.word_positions=roles;
                else delete incoming.word_positions;
              } else if (prior?.word_positions) incoming.word_positions=prior.word_positions;
              glyphs[ch]=incoming;
              for (const variant of [2,3]) {
                const child=glyphKey(ch,variant);
                if (glyphs[child]?._inheritsFirst) glyphs[child]=ArcticGlyphs.inherit(incoming);
              }
            } else if (v<=3) glyphs[glyphKey(ch,v)]=incoming;
            else {
              const blank=()=>({width:b.fontData.default_width||12,strokes:[]});
              for (const slot of [1,2,3]) glyphs[glyphKey(ch,slot)] ||= blank();
              const extra=glyphs[ch].variants ||= [];
              while (extra.length<v-3) extra.push(blank());
              extra[v-4]=incoming;
            }
            b.customizedGlyphs?.add(item.ch);
            if (item===chosen[0]) focusCh=[item.ch,v];
          }
        }
        b.undoStack=[]; b.pendingGlyphEdit=null; b.isDirty=true;
        const saved=b.checkpointAutosave ? await b.checkpointAutosave() : false;
        b.renderGlyphGrid(); b.renderGlyphBoard(); b.renderTestPreview();
        undo=revert?null:before;
        $('policy').value='new';
        busy=false; saving=false; render();
        message(saved ? (revert?t('Импорт отменён. Почерк сохранён.','Import undone. Handwriting saved.'):
          t('Сохранено вариантов ','Variants saved ')+chosen.length+'. '+t('Можно закрыть окно или добавить ещё.','Close this window or add more.')):
          t('Почерк изменён в редакторе. Не удалось сохранить автоматически. Скачайте JSON.','Handwriting changed in the editor. Autosave failed. Download JSON.'),!saved);
      } catch (_) {
        restore(before);
        b.renderGlyphGrid(); b.renderGlyphBoard(); b.renderTestPreview();
        message(t('Изменения отменены. Не удалось обновить почерк.','Could not update the handwriting. Changes were undone.'),true);
      } finally {
        saving=false; d.querySelector('.fc-body').inert=false; d.querySelector('.fc-tabs').inert=false;
        $('policy').disabled=$('pick').disabled=$('close').disabled=false;
        $('undo').disabled=false; hide('undo',!undo);
      }
    }

    function position(event) {
      const box=c.getBoundingClientRect();
      return [clamp((event.clientX-box.left)*c.width/box.width,0,c.width),
        clamp((event.clientY-box.top)*c.height/box.height,0,c.height)];
    }
    function mark(point) {
        manual.push(point);
        if (manual.length===4) {
          layout=locate(photoData,manual);
          if (!layout) {
            manualStart();
            message(t('Проверьте код над буквами и снимите лист ровнее. Буквы не изменены.','Check the code above the letters and photograph the sheet straight on. Nothing was changed.'),true);
          } else {
            manual=null; process();
          }
        } else {
          const [i,j]=SHEET.corners[manual.length]; cursor=[i*c.width/210,j*c.height/297];
          render();
        }
    }
    c.onfocus=()=>{if(manual)drawSource();};
    c.onblur=()=>{if(manual)drawSource();};
    c.onkeydown=e=>{
      if (!manual || !cursor) return;
      if (e.key==='Enter'||e.key===' ') {e.preventDefault();mark(cursor.slice());return;}
      const step=e.shiftKey?Math.max(4,Math.round(c.width/80)):1;
      const delta={ArrowLeft:[-step,0],ArrowRight:[step,0],ArrowUp:[0,-step],ArrowDown:[0,step]}[e.key];
      if (!delta) return;
      e.preventDefault();
      cursor=[clamp(cursor[0]+delta[0],0,c.width),clamp(cursor[1]+delta[1],0,c.height)];
      drawSource();
    };
    c.onpointerdown=e=>{
      if (!photo || saving || e.button!==0) return;
      const point=position(e);
      if (manual) mark(point);
      else if (mode==='crop') {
        drag={point, rect, pointer:e.pointerId};
        c.setPointerCapture(e.pointerId);
      }
    };
    c.onpointermove=e=>{
      if (!drag || e.pointerId!==drag.pointer) return;
      const [x,y]=drag.point,[a,z]=position(e);
      rect=[Math.min(x,a),Math.min(y,z),Math.abs(x-a),Math.abs(y-z)];
      drawSource();
    };
    c.onpointercancel=e=>{
      if (!drag) return;
      rect=drag.rect; drag=null; drawSource();
    };
    c.onpointerup=e=>{
      if (!drag||e.pointerId!==drag.pointer) return;
      c.onpointermove(e);
      if (rect[2]<4 || rect[3]<4) rect=drag.rect;
      drag=null; boxInputs(); drawSource(); process();
    };
    for (const key of ['x','y','w','h']) $('box-'+key).onchange=()=>{
      if (!rect) return;
      const read=id=>clamp(Number($('box-'+id).value)||0,0,100)/100;
      const x=Math.min(photo.width-4,read('x')*photo.width), y=Math.min(photo.height-4,read('y')*photo.height);
      rect=[x,y,clamp(read('w')*photo.width,4,photo.width-x),clamp(read('h')*photo.height,4,photo.height-y)];
      boxInputs(); drawSource(); process();
    };
    for (const btn of d.querySelectorAll('[data-fc-source]')) btn.onclick=()=>{if(mode!==btn.dataset.fcSource) changed(btn.dataset.fcSource);};
    $('set').onchange=()=>{changeSet(); process();};
    $('chars').oninput=()=>{$('set').value='custom'; page=0; delay();};
    $('char').oninput=delay;
    $('policy').onchange=render;
    $('all-svg').onchange=process;
    $('svg-alts').onchange=process;
    $('current').onclick=()=>changed('svg');
    $('base').oninput=()=>{$('base-val').value=$('base').value+'%'; drawSource(); delay();};
    $('ink').oninput=()=>{$('ink-val').value=$('ink').value+'%'; delay();};
    $('prev').onclick=()=>{page--;render();stage.scrollTop=0;};
    $('next').onclick=()=>{page++;render();stage.scrollTop=0;};
    $('pick').onclick=()=>file.click();
    file.onchange=()=>useFile(file.files[0]);
    $('reset').onclick=()=>changed('sheet');
    $('manual').onclick=manualStart;
    $('original').onchange=redrawTiles;
    for (const action of ['all','none']) $(action).onclick=()=>{
      items.forEach(item=>{item.checked=action==='all';});
      tiles(); syncActions();
    };
    $('apply').onclick=()=>commit(false);
    $('undo').onclick=()=>commit(true);
    $('pdf').onclick=async()=>{
      if (busy||saving) return;
      const n=++version;
      busy=true; $('pdf').disabled=true; message(t('Готовлю PDF…','Preparing PDF…'));
      try {
        const blob=await pdf(charList(),()=>n===version);
        if (n===version && blob) {download(blob,'Arctic-A4.pdf'); message(t('Бланк A4 готов.','A4 sheet ready.'));}
      } catch (_) {
        if (n===version) message(t('Не удалось создать PDF.','Could not create PDF.'),true);
      } finally {
        if (n===version) {busy=false; $('pdf').disabled=false; syncActions();}
      }
    };
    $('export').onclick=()=>{
      try {
        const source=svgExport(b.fontData,charList(),$('svg-alts').checked);
        if (!source) return message(t('В этом наборе ещё нет букв.','No characters in the selected set yet.'),true);
        download(source.blob,'Arctic-font.svg');
        message(t('SVG готов. Символов ','SVG ready. Characters ')+source.count+' · '+t('вариантов ','variants ')+source.variants);
      } catch (e) {message(e.message==='size'?
        t('Разделите почерк на меньшие наборы. Предел файла 8 МБ.','Split the handwriting into smaller sets. File limit is 8 MB.'):
        t('Проверьте размеры и точки почерка.','Check handwriting dimensions and points.'),true);}
    };
    $('close').onclick=()=>d.close();
    d.oncancel=e=>{if(saving)e.preventDefault();};
    d.addEventListener('keydown',e=>e.stopPropagation());
    d.onclose=()=>{
      clearSource(); d.remove();
      if (focusCh) b.selectChar(...focusCh);
      document.getElementById('font-capture-open')?.focus({preventScroll:true});
    };
    $('char').value=b.currentChar || 'A';
    for (const el of d.querySelectorAll('input,textarea,select')) {
      el.name=el.id; el.autocomplete='off';
    }
    changeSet(); changed(mode);
    d.showModal();
  }
  function mount() {
    if (!builder() || document.getElementById('font-capture-open')) return;
    const host=document.querySelector('.font-creator-header');
    if (!host) return;
    const button=document.createElement('button');
    button.type='button'; button.id='font-capture-open'; button.className='btn btn-sm btn-secondary';
    button.setAttribute('aria-haspopup','dialog'); button.setAttribute('translate','no');
    const label=()=>button.textContent=t('Почерк с фото или из файла','Import photo or font');
    label(); window.addEventListener('pero-language-change',label);
    button.onclick=open;
    const fill=document.getElementById('builder-font-fill-open');
    if (fill?.parentElement===host) fill.after(button); else host.append(button);
  }
  window.PeroCapture={open,copyCredits(font,donor,replace=false){
    const records=fontCredits(donor);
    if(replace)for(const key of creditKeys)delete font[key];
    mergeCredits(font,records);
  }};
  if (document.readyState==='loading') window.addEventListener('DOMContentLoaded',()=>queueMicrotask(mount));
  else queueMicrotask(mount);
})();

