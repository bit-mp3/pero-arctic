(() => {
  function init() {
    const studio=window.fontStudio, manager=window.fontManager;
    if(!studio&&!manager)return;
    const host=document.querySelector('.font-specimen-actions');
    if(!host)return;
    const storageKey='pero-font-library-v1';
    const defaults=studio?JSON.parse(JSON.stringify(studio.embeddedFonts)):null;
    let records={names:{},removed:[],custom:{}};
    function persist() {
      if(!studio)return;
      const next={names:{},removed:[],custom:{}};
      for(const id of Object.keys(defaults)) {
        if(!studio.embeddedFonts[id])next.removed.push(id);
        else if(studio.embeddedFonts[id].name!==defaults[id].name)next.names[id]=studio.embeddedFonts[id].name;
      }
      for(const [id,font] of Object.entries(studio.embeddedFonts))if(!defaults[id])next.custom[id]=font;
      localStorage.setItem(storageKey,JSON.stringify(next));
      records=next;
    }
    function options() {
      if(!studio)return;
      const select=document.getElementById('builder-base-font-select'),value=select.value;
      select.replaceChildren(new Option('Пустой (с чистого листа)','empty'));
      for(const [id,font] of Object.entries(studio.embeddedFonts))select.add(new Option(font.name||id,id));
      select.value=studio.embeddedFonts[value]?value:'empty';
    }
    if(studio) {
      try {
        const saved=JSON.parse(localStorage.getItem(storageKey)||'null');
        if(saved&&saved.names&&Array.isArray(saved.removed)&&saved.custom)records=saved;
        Object.assign(studio.embeddedFonts,records.custom);
        for(const [id,name] of Object.entries(records.names))if(studio.embeddedFonts[id])studio.embeddedFonts[id].name=name;
        for(const id of records.removed)delete studio.embeddedFonts[id];
      } catch(e) { console.warn('Font library unavailable',e); }
      studio.selectedManagerFontId=Object.keys(studio.embeddedFonts)[0]||'';
      options();
      const refresh=studio.updateFontManagerLists.bind(studio);
      studio.updateFontManagerLists=()=>{refresh();options();try{persist()}catch(e){showToast('Коллекция не сохранена: скачайте почерк в файл');}};
      const save=document.createElement('button');save.type='button';save.className='btn btn-sm btn-secondary';save.textContent='Сохранить в коллекцию';
      document.getElementById('custom-font-name').parentElement.append(save);
      save.onclick=()=>{
        const font=JSON.parse(JSON.stringify(studio.fontData));
        font.name=document.getElementById('custom-font-name').value.trim()||'Мой почерк';
        const previous=studio.embeddedFonts[font.id];
        studio.embeddedFonts[font.id]=font;
        try{persist();studio.updateFontManagerLists();showToast('Почерк сохранён в коллекции этого браузера');}
        catch(e){if(previous)studio.embeddedFonts[font.id]=previous;else delete studio.embeddedFonts[font.id];alert('Не удалось сохранить коллекцию. Скачайте почерк в файл.');}
      };
    }
    async function refresh(id) {
      if(studio) {
        studio.updateFontManagerLists();
        const selected=studio.embeddedFonts[id]?id:Object.keys(studio.embeddedFonts)[0];
        if(selected)studio.selectManagerFont(selected);
        else {studio.selectedManagerFontId='';document.getElementById('specimen-font-name').textContent='Коллекция пуста';document.getElementById('specimen-alphabet-container').replaceChildren();}
      } else {
        manager.fonts={};await manager.refreshFontList();
        const selected=manager.fontList.find(f=>f.id===id)?.id||manager.fontList[0]?.id;
        if(selected)await manager.selectFont(selected);
        else {manager.selectedFontId=null;document.getElementById('specimen-font-name').textContent='Коллекция пуста';document.getElementById('specimen-alphabet-container').replaceChildren();}
        await window.fontBuilder?.loadAvailableBaseFonts(false);
        await window.app?.refreshFontList?.();
      }
    }
    async function change(action) {
      const id=studio?studio.selectedManagerFontId:manager.selectedFontId;
      if(!id)return;
      const font=studio?studio.embeddedFonts[id]:await manager.getFont(id);
      if(!font)return;
      let name=font.name||id;
      if(action==='rename') {
        const result=prompt('Новое название почерка:',name);
        if(result===null)return;
        name=result.trim();if(!name||name.length>100){alert('Введите название от 1 до 100 символов');return;}
      } else if(!confirm(`Удалить почерк «${name}» из коллекции?`))return;
      try {
        if(studio) {
          const previous=font.name;
          if(action==='rename')font.name=name;else delete studio.embeddedFonts[id];
          try {persist();}catch(e){font.name=previous;studio.embeddedFonts[id]=font;throw e;}
          if(action==='rename'&&studio.fontData.id===id){studio.fontData.name=name;document.getElementById('custom-font-name').value=name;}
          if(action==='delete'&&studio.baseFontId===id){studio.baseFontId='empty';studio.baseFontData={glyphs:{}};}
        } else {
          const response=await fetch('/api/font-library',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id,action,name})});
          const result=await response.json();if(!response.ok)throw Error(result.error||'Ошибка сохранения');
        }
        await refresh(id);
      }catch(e){alert('Не удалось изменить коллекцию: '+e.message);}
    }
    for(const [action,title] of [['rename','Переименовать'],['delete','Удалить почерк']]) {
      const button=document.createElement('button');button.type='button';button.className='btn btn-sm btn-secondary';button.id='font-library-'+action;button.textContent=title;button.onclick=()=>change(action);host.append(button);
    }
  }
  if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',init);else setTimeout(init,0);
})();
