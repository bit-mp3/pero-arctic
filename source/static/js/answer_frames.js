/* Shared by the insertion keypad and the editor on a handwritten page. */
(() => {
  const options = [
    ['boxed','Рамка ответа','Box answer'],
    ['overline','Черта сверху','Overline'],
    ['underline','Подчеркнуть','Underline']
  ];
  function read(value) {
    const s = String(value || '').trim(), match = /^\\(boxed|overline|underline|bar)\s*\{/.exec(s);
    if (!match || !s.endsWith('}')) return {key:'', body:value};
    let depth=1;
    for(let i=match[0].length;i<s.length-1;i++){
      if (s[i]==='\\' && /[{}]/.test(s[i+1])) { i++; continue; }
      if(s[i]==='{')depth++;
      if(s[i]==='}' && !--depth)return {key:'',body:value};
    }
    return depth===1 ? {key:match[1]==='bar'?'overline':match[1],body:s.slice(match[0].length,-1)}
      : {key:'',body:value};
  }
  function apply(key,body) { return key?'\\'+key+'{'+body+'}':body; }
  function mount(anchor,get,set) {
    if(!anchor)return ()=>{};
    const group=document.createElement('div');
    group.className='af-tools'; group.translate=false; group.setAttribute('role','group');
    anchor.after(group);
    for(const [key] of options){
      const btn=document.createElement('button');
      btn.type='button';btn.className='btn btn-sm btn-secondary';btn.dataset.frame=key;
      btn.onclick=()=>{
        const {key:current,body}=read(get());
        const next=key===current?'':key;
        set(apply(next,body),next);
        update();
      };
      group.append(btn);
    }
    const updatePalette=window.formulaPalette?.mount(group,get,set);
    function update(){
      updatePalette?.();
      const en=document.documentElement.lang==='en';
      group.setAttribute('aria-label',en?'Formula decoration':'Оформление формулы');
      const current=read(get()).key;
      options.forEach(([key,ru,eng],i)=>{
        const btn=group.children[i];
        if(btn.textContent!==(en?eng:ru))btn.textContent=en?eng:ru;
        btn.setAttribute('aria-pressed',String(key===current));
      });
    }
    update();
    new MutationObserver(update).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
    return update;
  }
  window.answerFrames = Object.freeze({read,apply,mount});
})();
