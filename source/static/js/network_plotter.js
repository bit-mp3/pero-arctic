/* No network port opens on startup. A bridge lasts for one explicit, local session. */
(()=>{
'use strict';
const {T,id,el,btn,input,select,number,modal,register}=window.arcticTools;
const api=body=>window.documentTools.api('/api/network-plotter',body);
function open(){
  const m=modal('ast-network',T('Плоттер по сети','Network plotter'));
  if(!m)return;
  const [send,receive]=m.tabs([T('Подключить GRBL','Connect to GRBL'),T('Мост у плоттера','Host a bridge')]);
  const client=el(send,'div','','ast-panes'),left=el(client,'section'),right=el(client,'section');
  el(left,'h3',T('Подключение с этого компьютера','Connect from this computer'));
  const how=select(left,T('Способ','Mode'),[['direct',T('Плата GRBL с TCP','GRBL over TCP')],['bridge',T('Arctic через SSH','Arctic over SSH')]]);
  const conn=el(left,'div','','ast-grid');
  const host=input(conn,T('Локальный IPv4','LAN IPv4'),'',{maxLength:15,placeholder:'192.168.1.40',autoComplete:'off'});
  const port=input(conn,T('Порт','Port'),23,{min:23,max:65535,step:1});
  const code=input(left,T('Одноразовый код с другого ПК','One-time code from host'),'',{type:'password',inputMode:'numeric',autocomplete:'off',maxLength:12});
  code.parentElement.hidden=true;
  const tip=el(right,'p',T('Только доверенная сеть. Обычный TCP не шифрует команды. Поддерживаются платы с ответами GRBL 1.1 через TCP без веб-интерфейса.','Use a trusted network. Raw TCP is unencrypted. This requires GRBL 1.1 status replies on a raw TCP port.'),'ast-note');
  const help=el(right,'div');
  el(help,'p',T('На ПК у плоттера откройте «Мост у плоттера». Если между ПК уже настроен OpenSSH, на этом компьютере откройте туннель. Замените user и host своими значениями.','Open Host a bridge on the plotter computer. If OpenSSH is already configured, open this tunnel locally. Replace user and host with your SSH login and address.'));
  const ssh=el(help,'code','ssh -N -o StrictHostKeyChecking=yes -L 127.0.0.1:7000:127.0.0.1:7000 user@host');
  el(help,'p',T('Оставьте туннель открытым до завершения работы. Введите код с экрана второго ПК. Для отправки используйте обычную печать без переноса нуля.','Keep the tunnel open until finished. Enter the code from the host. Use normal printing with the existing zero.'));
  help.hidden=true;
  how.onchange=()=>{
    const tunnel=how.value==='bridge';
    code.parentElement.hidden=help.hidden=!tunnel;tip.hidden=tunnel;
    host.readOnly=tunnel;host.value=tunnel?'127.0.0.1':'';port.value=tunnel?7000:23;code.value='';
  };
  port.oninput=()=>{ssh.textContent='ssh -N -o StrictHostKeyChecking=yes -L 127.0.0.1:'+port.value+':127.0.0.1:'+port.value+' user@host';};
  el(right,'p',T('Печать начнётся только из обычной панели. Не оставляйте работающее устройство без присмотра.','Start printing from the usual panel. Keep the hardware in sight.'));
  btn(left,T('Подключить','Connect'),async()=>{
    if(!host.value||how.value==='bridge'&&!/^[0-9]{12}$/.test(code.value))throw Error(T('Проверьте адрес и код.','Check address and code.'));
    if(!confirm(T('Перо поднято, на плоттере задан рабочий ноль XY? При подключении положение проверяется без движения.','Pen raised and work zero set on X and Y? The position will be checked without motion.')))return;
    const target={action:'connect',host:host.value,port:number(port),confirmed:true,new_origin:true,code:how.value==='bridge'?code.value:''};
    code.value='';const res=await api(target);
    window.app.handleStatusUpdate(res.status);m.d.close();
  },'net-join').classList.add('ast-primary');
  const setup=el(receive,'div','','ast-panes');
  const hostControls=el(setup,'section'),limit=el(setup,'section');
  el(hostControls,'h3',T('Плата на этом компьютере','Device on this computer'));
  el(hostControls,'p',T('Поднимите перо и задайте рабочий ноль XY. Отключите основной порт. Мост принимает одно соединение по коду только через 127.0.0.1 в течение 5 минут.','Raise the pen and set work zero on X and Y. Disconnect the main port. The bridge accepts one coded connection over 127.0.0.1 for 5 minutes.'));
  const usb=select(hostControls,T('Порт GRBL','GRBL port'),[...id('port-select').options].filter(o=>/^COM\d+$/i.test(o.value)).map(o=>[o.value,o.textContent]));
  const pair=el(hostControls,'div','','ast-grid');
  const baud=select(pair,T('Скорость','Baud'),[9600,19200,38400,57600,115200,230400,250000].map(n=>[n,n]),115200);
  const local=input(pair,T('Локальный порт','Local port'),7000,{min:1024,max:65535,step:1});
  el(limit,'h3',T('Допустимые координаты, мм','Allowed coordinates, mm'));
  const range=el(limit,'div','','ast-grid'),fields={};
  const machine=window.editor.buildCompilePayload().machine;
  for(const [key,label,value] of [['xmin','X min',0],['xmax','X max',window.editor.pageWidth],['ymin','Y min',0],['ymax','Y max',window.editor.pageHeight],['up',T('Z вверх','Z up'),machine.pen_up_z],['down',T('Z вниз','Z down'),machine.pen_down_z]]){
    fields[key]=input(range,label,value,{min:-2000,max:2000,step:.01});
  }
  fields.speed=input(limit,T('Предел скорости, мм/мин','Speed limit, mm/min'),10000,{min:10,max:15000});
  const agree=input(hostControls,T('Проверил крепление, свободный ход и ноль','Holder, travel and zero checked'),false,{type:'checkbox'});
  const output=el(receive,'output','','ast-bridge-state');
  const control=el(receive,'div','','ast-row');
  let active=false,watch=null,starting=false;
  function show(r){
    active=r.active;
    if(active) {
      m.d.querySelector('.ast-tabs button:last-child').click();
      output.textContent=(r.phase==='waiting'?T('Ожидание. Код ','Waiting. Code ')+(r.code||T('уже выдан','already shown')):T('Мост подключён. Команд ','Bridge connected. Commands ')+r.count);
    }else if(r.problem)m.message(r.problem,true);
    setup.hidden=start.hidden=active;
    stop.hidden=!active;output.hidden=!active;
    m.d.querySelector('header button').disabled=close.disabled=active;
    m.d.querySelector('.ast-tabs button:first-child').disabled=active;
    if(!active){output.textContent='';clearInterval(watch);}
  }
  function monitor(){
    clearTimeout(watch);
    watch=setTimeout(async()=>{
      try{const r=await api();if(m.d.open&&(!r.active||r.phase!=='waiting'))show(r);}
      catch(e){m.message(e.message,true);}
      if(m.d.open&&active)monitor();
    },700);
  }
  const start=btn(control,T('Разрешить одно подключение','Allow one connection'),async()=>{
    if(!usb.value||!agree.checked)throw Error(T('Выберите порт и подтвердите параметры.','Select a port and confirm the settings.'));
    const limits=Object.fromEntries(Object.entries(fields).map(([k,node])=>[k,number(node)]));
    if(!confirm(T('Разрешить печать с другого ПК в этих пределах по одноразовому коду?','Allow the other PC to print within these limits using a one-time code?')))return;
    const request={action:'listen',target:{type:'usb',device:usb.value,baud:Number(baud.value)},port:number(local),limits,confirmed:true};
    starting=true;
    show({active:true,phase:'starting',count:0});
    output.textContent=T('Запускаю мост…','Opening bridge…');
    stop.disabled=true;
    try{show(await api(request));}
    catch(e){try{show(await api({action:'stop'}));}catch{} throw e;}
    finally{starting=false;stop.disabled=false;if(active)monitor();}
  },'net-start');
  const stop=btn(control,T('Остановить мост','Stop bridge'),async()=>{await api({action:'stop'});m.message(T('Остановка…','Stopping…'));},'net-stop');
  stop.classList.add('btn-danger');stop.hidden=true;output.hidden=true;
  const close=btn(m.footer,T('Закрыть','Close'),()=>m.d.close());
  m.d.addEventListener('cancel',e=>{if(active||starting)e.preventDefault();});
  m.d.addEventListener('close',()=>clearInterval(watch));
  api().then(r=>{if(r.active&&m.d.open){show(r);monitor();}}).catch(e=>m.message(e.message,true));
}
register('network',3,'Плоттер по сети','Network plotter','GRBL через TCP или мост другого компьютера','GRBL over TCP or a bridge on another computer',open);
window.networkPlotter={open};
})();

