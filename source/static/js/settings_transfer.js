/* Portable profiles are inert. Import never changes the open sheet or arms a machine. */
(()=>{
'use strict';
const {T,id,el,btn,input,download,modal,register}=window.arcticTools;
const endpoint='/api/settings-transfer';
function open(){
  const m=modal('settings-transfer',T('Перенос настроек','Transfer settings'));
  if(!m)return;
  const [send,receive]=m.tabs([T('Создать ZIP','Create ZIP'),T('Восстановить из ZIP','Import from ZIP')]);
  el(send,'h3',T('Почерки и наборы','Handwriting and presets'));
  el(send,'p',T('Для переноса на другой компьютер. В архив входят почерки, профили бумаги, пера и контроллеров, шаблоны и наборы по предметам.',
    'Transfer saved handwriting, paper, pen and controller profiles, templates and subject presets to a new computer.'),'ast-note');
  el(send,'p',T('Документы, ключи, задания, история, порты и рабочий ноль остаются на этом компьютере.',
    'Documents, keys, jobs, history, ports and work zero stay on this computer.'),'tr-copy');
  btn(send,T('Скачать настройки ZIP','Download settings ZIP'),async()=>{
    m.message(T('Создаю архив…','Creating archive…'));
    const res=await fetch(endpoint,{cache:'no-store'});
    if(!res.ok)throw Error(T('Не удалось создать ZIP. Проверьте размер коллекции.','ZIP export failed. Check the library size.'));
    download(await res.blob(),'Arctic-Settings.zip');
    m.message(T('Файл передан для сохранения.','File ready to save.'));
  },'tr-save').classList.add('ast-primary');
  el(send,'h3',T('Полная резервная копия','Full backup'));
  el(send,'p',T('Для личного архива с документами и историей. Состав можно проверить перед сохранением.',
    'For your personal backup including documents and history. Review its scope before saving.'),'tr-copy');
  const backup=btn(send,T('Открыть резервное копирование','Open backup options'),()=>{m.d.close();id('user-backup-open')?.click();},'tr-backup');
  backup.disabled=!id('user-backup-open');
  el(receive,'p',T('Выберите архив настроек или резервную копию Arctic. Программа добавит новые наборы. Существующие названия и почерки с тем же идентификатором останутся без изменений.',
    'Choose a settings ZIP or an Arctic backup. New items are added. Existing names and font IDs are kept.'),'ast-note');
  el(receive,'p',T('Профили ручек сохраняются без применения. Перед использованием проверьте высоту и скорость. Документы и команды из архива не загружаются.',
    'Pen profiles are saved without being applied. Check the lift and speed before use. Documents and commands are excluded.'),'tr-copy');
  const file=el(receive,'input');file.id='tr-zip';file.type='file';file.accept='.zip';file.hidden=true;
  file.setAttribute('aria-label',T('ZIP с настройками','Settings ZIP'));
  const load=btn(receive,T('Выбрать ZIP до 60 МБ','Choose ZIP, up to 60 MB'),()=>file.click(),'tr-choose');
  const results=el(receive,'div','','tr-groups');
  const ok=btn(receive,T('Добавить выбранные','Add selected'),apply,'tr-add');ok.classList.add('ast-primary');ok.hidden=true;
  const labels={fonts:T('Почерки','Handwriting'),paper:T('Бумага','Paper'),templates:T('Шаблоны','Templates'),subjects:T('Предметы','Subjects'),pens:T('Ручки','Pens'),devices:T('Контроллеры','Controllers')};
  let check=[],token=null,inFlight=false;
  async function sendData(body,type){
    const res=await fetch(endpoint,{method:'POST',headers:{'Content-Type':type},body,redirect:'error'});
    const data=await res.json();
    if(!res.ok||!data.success)throw Error(T(data.error||'Проверьте архив.','Check the Arctic ZIP and finish any current print first.'));
    return data;
  }
  function toggle(){ok.disabled=!check.some(([k,n])=>n.checked)||!token||inFlight;}
  file.onchange=async()=>{
    const source=file.files[0];file.value='';
    if(!source||inFlight)return;
    inFlight=true;load.disabled=true;results.replaceChildren();check=[];ok.hidden=true;token=null;
    m.message(T('Сверяю состав…','Checking files…'));
    try{
      if(source.size>60*1024*1024)throw Error(T('Выберите файл до 60 МБ.','Choose a file up to 60 MB.'));
      const data=await sendData(source,'application/zip');
      if(!m.d.open)return;
      token=data.token;
      for(const [k,items] of Object.entries(data.groups)){
        if(!items.length)continue;
        const row=el(results,'div','','tr-entry');
        const c=input(row,labels[k]+' ('+items.length+')',!['pens','devices'].includes(k),{type:'checkbox',id:'tr-'+k});
        c.onchange=toggle;check.push([k,c]);el(row,'span',items.join(', '));
      }
      el(results,'p',T('Повторы или недоступные почерки ','Skipped duplicates or unavailable fonts ')+data.skipped+
        T(' · неподдерживаемые файлы почерка ',' · unsupported fonts ')+data.rejected,'tr-copy');
      ok.hidden=!check.length;
      m.message(check.length?T('Проверьте выбор.','Review before adding.'):T('Новых наборов нет.','No new items.'));
    }catch(e){m.message(e.message,true);}
    finally{inFlight=false;load.disabled=false;toggle();}
  };
  async function apply(){
    if(!token||inFlight)return;
    const selected=check.filter(([k,c])=>c.checked).map(([k])=>k);
    if(!selected.length)return;
    if(window.visualizer?.printRangeLocked)throw Error(T('Завершите печать.','Complete the print first.'));
    inFlight=true;load.disabled=true;
    try{
      const data=await sendData(JSON.stringify({token,selected,confirm:true}),'application/json');
      const added=Object.values(data.groups).flat().length;
      token=null;results.replaceChildren();ok.hidden=true;
      if(data.groups.fonts.length)await window.app?.refreshFontList();
      m.message(T('Добавлено ','Added ')+added+'.');
      el(results,'p',T('Текущий лист и настройки оборудования сохранены.','The current sheet and device settings are unchanged.'),'ast-note');
    }finally{inFlight=false;load.disabled=false;}
  }
  btn(m.footer,T('Закрыть','Close'),()=>m.d.close(),'tr-close');
}
register('transfer',5,'Перенос настроек','Transfer settings','Почерки, бумага, ручки и наборы из резервной копии','Import or back up fonts, paper and pen profiles',open);
})();
