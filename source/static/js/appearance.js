(() => {
  const accent = document.getElementById('appearance-accent');
  const theme = document.getElementById('appearance-interface');
  const ink = document.getElementById('appearance-ink');
  const status = document.getElementById('appearance-status');
  let saveTimer;
  let edited = false;
  function apply(broadcast = true) {
    document.getElementById('material-you-theme').disabled=theme.value==='classic';
    document.documentElement.dataset.interface=theme.value;
    const style = document.documentElement.style;
    for (const key of ['--accent-blue','--accent-cyan','--color-primary','--border-focus']) style.setProperty(key, accent.value);
    const c=accent.value;
    const palette={
      '--atelier-frame':`color-mix(in srgb, ${c} 28%, #14272b)`,
      '--atelier-frame-raised':`color-mix(in srgb, ${c} 24%, #263f43)`,
      '--atelier-frame-muted':`color-mix(in srgb, ${c} 12%, #d0e0da)`,
      '--atelier-leaf':`color-mix(in srgb, ${c} 18%, #f4f1e6)`,
      '--atelier-leaf-ink':`color-mix(in srgb, ${c} 20%, #18352f)`,
      '--atelier-desk':`color-mix(in srgb, ${c} 5%, #e8e5dc)`,
      '--atelier-result':`color-mix(in srgb, ${c} 13%, #f3e8cf)`,
      '--atelier-result-soft':`color-mix(in srgb, ${c} 5%, #faf1df)`,
      '--atelier-press':c,
      '--atelier-press-hover':`color-mix(in srgb, ${c} 80%, #14272b)`
    };
    for(const [name,value] of Object.entries(palette))style.setProperty(name,value);
    const rgb=c.slice(1).match(/../g).map(v=>parseInt(v,16)/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);
    const lum=.2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];style.setProperty('--atelier-on-press',lum>.179?'#14272b':'#ffffff');
    if(window.materialPalette){for(const [name,value] of Object.entries(window.materialPalette(c)))style.setProperty('--md-sys-color-'+name,value);}
    style.setProperty('--bg-main', `color-mix(in srgb, ${accent.value} 6%, #f8fafc)`);
    if (window.editor) {
      window.editor.previewInk = ink.value;
      window.editor.render();
    }
    if(broadcast)window.dispatchEvent(new CustomEvent('pero-appearance-changed',{detail:{accent:accent.value,ink:ink.value,interface:theme.value}}));
    document.querySelectorAll('[data-accent]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.accent===accent.value)));
  }
  window.setStudioColors=(nextAccent,nextInk,nextInterface)=>{edited=true;if(['classic','material'].includes(nextInterface))theme.value=nextInterface;if(/^#[0-9a-f]{6}$/i.test(nextAccent))accent.value=nextAccent;if(/^#[0-9a-f]{6}$/i.test(nextInk))ink.value=nextInk;apply(false);};
  function update() {
    edited = true;
    apply();
    clearTimeout(saveTimer);
    saveTimer = setTimeout(async () => {
      try {
        const res = await fetch('/api/appearance', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({accent:accent.value,ink:ink.value,interface:theme.value})});
        if (!res.ok) throw new Error();
        status.textContent = 'Сохранено';
      } catch (_) { status.textContent = 'Не удалось сохранить оформление'; }
    }, 180);
  }
  window.addEventListener('material-you-ready',()=>apply());
  theme.addEventListener('change',update);
  accent.addEventListener('input', update);
  ink.addEventListener('input', update);
  document.querySelectorAll('[data-accent]').forEach(b=>b.addEventListener('click',()=>{accent.value=b.dataset.accent;update();}));
  fetch('/api/appearance').then(r=>r.json()).then(data=>{
    if (edited) return;
    if (['classic','material'].includes(data.interface))theme.value=data.interface;
    if (/^#[0-9a-f]{6}$/i.test(data.accent)) accent.value=data.accent;
    if (/^#[0-9a-f]{6}$/i.test(data.ink)) ink.value=data.ink;
    apply();
  }).catch(()=>{});
})();
