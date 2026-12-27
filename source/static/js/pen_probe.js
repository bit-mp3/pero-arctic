/* Deliberate, one-click travel. No machine movement on render, open, sampling or apply. */
(() => {
  const T=(ru,en)=>document.documentElement.lang==='en'?en:ru;
  const mm=n=>Number(n).toLocaleString(document.documentElement.lang,{maximumFractionDigits:3});
  const api=(args)=>window.documentTools.api('/api/axis-check',args);
  function node(parent,tag,text='',cls=''){
    const n=document.createElement(tag); n.textContent=text;n.className=cls;parent.append(n);return n;
  }
  window.mountPenProbe=(parent,fields=null)=>{
    const sheet=!!fields, root=node(parent,'details','','ap-probe');
    const capturedLink=window.visualizer?.link;
    root.id=sheet?'pc-probe':'pt-probe';
    if(!capturedLink||!window.app?.isConnected){root.hidden=true;return root;}
    node(root,'summary',T('Подвести ручку и считать Z','Position the pen and read Z'));
    const top=node(root,'div','','ap-line');
    const state=node(top,'output');state.setAttribute('aria-live','polite');
    let sample,armed=false,busy=false,epoch=0;
    function control(parent,title,id,run){
      const b=node(parent,'button',title,'btn btn-sm btn-secondary');b.type='button';b.id=root.id+'-'+id;
      b.onkeydown=e=>{if(e.repeat)e.preventDefault();};
      b.onclick=async()=>{
        if(busy||b.disabled)return;
        busy=true;feedback.textContent='';sync();
        try{await run();}
        catch(e){arm.checked=armed=false;feedback.textContent=window.peroT?.(e.message)||e.message;}
        finally{busy=false;sync();}
      };
      return b;
    }
    const refresh=control(top,T('Обновить','Refresh'),'read',async()=>{sample=await read();});
    const stop=node(top,'button',T('Стоп','Stop'),'btn btn-sm btn-danger');
    stop.type='button';stop.id=root.id+'-stop';
    stop.onclick=()=>{epoch++;arm.checked=armed=false;sample=null;sync();window.visualizer.stopPrint();};
    const armBox=node(root,'label','','pc-check'),arm=node(armBox,'input');
    arm.type='checkbox';arm.id=root.id+'-arm';
    node(armBox,'span',T('Путь свободен. Разрешить отдельные шаги','Path clear. Enable single steps'));
    arm.onchange=()=>{armed=arm.checked;sync();};
    const steps=[];
    for(const axes of sheet?[['Z'],['X','Y']]:[['Z']]){
      const z=axes[0]==='Z';
      const row=node(root,'div','','ap-line ap-jogs');
      const field=node(row,'label',axes.join('')+' '+T('мм','mm'));
      const length=node(field,'select');length.id=root.id+'-step-'+axes[0];
      for(const size of z?[.1,.2]:[.1,1,5,10])length.add(new Option(mm(size),String(size)));
      length.value=z?'0.1':'5';
      length.onchange=()=>sync();
      for(const axis of axes)for(const sign of [-1,1]){
        const idx='XYZ'.indexOf(axis);
        const delta=()=>sign*Number(length.value);
        const b=control(row,axis+(sign<0?' −':' +'),axis+(sign<0?'-less':'-more'),async()=>{
          if(!armed||!sample?.ready||capturedLink!==window.visualizer?.link||!root.open)return;
          const before=sample,d=delta(),tick=epoch;
          await api({...before,axis,step:d,confirmed:true});
          const end=performance.now()+3600;
          while(tick===epoch&&root.isConnected&&root.open&&performance.now()<end){
            await new Promise(resolve=>setTimeout(resolve,130));
            const now=await read();
            if(tick!==epoch||now.revision!==before.revision)break;
            if(now.ready&&Math.abs(now.position[idx]-before.position[idx]-d)<.02){
              sample=now;return;
            }
          }
          sample=null;
          throw Error(T('Положение не подтверждено. Проверьте ручку и обновите координаты.','Position unconfirmed. Check the pen and refresh.'));
        });
        steps.push({idx,b,delta,length});
      }
    }
    node(root,'div',T('Убедитесь в касании визуально. ','Confirm contact visually. ')+(sheet?
      T('Для движения XY верните Z на высоту подъёма. Значения карты меняются только по кнопке.','Return to the raised Z level before XY moves. Map values change only when recorded.'):
      T('После замера нажмите «Запомнить касание».','Choose Record contact after measuring.')),'ap-copy');
    let point,record;
    if(sheet){
      const line=node(root,'div','','ap-line ap-select');
      const field=node(line,'label',T('Точка карты','Map point'));
      point=node(field,'select');point.id=root.id+'-point';
      fields.forEach((v,i)=>point.add(new Option(v.getAttribute('aria-label'),i)));
      record=control(line,T('Взять текущую Z','Use current Z'),'capture',async()=>{
        const s=await read(),i=point.selectedIndex,f=fields[i];
        if(!sample||!s.ready||s.revision!==sample.revision||
           s.position.some((v,i)=>Math.abs(v-sample.position[i])>.015)){
          sample=s;throw Error(T('Координаты изменились. Проверьте точку.','Position changed. Verify this point.'));
        }
        const sign=Math.sign(s.down-s.up);
        const z=sign*Math.floor(sign*s.position[2]*100+.0001)/100;
        if(Math.abs(z-s.down)>1.00001||Math.abs(z-s.up)<.09999||z<+f.min||z>+f.max)
          throw Error(T('Высота вне диапазона карты. Проверьте Z с шагом 0,1 мм.','Outside the map range. Check Z with 0.1 mm steps.'));
        f.value=String(z);f.dispatchEvent(new Event('input',{bubbles:true}));
        feedback.textContent=point.selectedOptions[0].text+' · Z '+mm(z)+T(' мм.',' mm.');
        sample=s;
      });
      record.classList.add('btn-primary');
    }
    const feedback=node(root,'output','','ap-msg');feedback.setAttribute('aria-live','polite');
    async function read(){
      const now=await api();
      if(capturedLink!==now.link||capturedLink!==window.visualizer?.link){
        sample=null;
        throw Error(T('Подключение изменилось. Откройте калибровку заново.','Connection changed. Reopen calibration.'));
      }
      return now;
    }
    function sync(){
      const ok=!busy&&sample?.ready&&root.open&&capturedLink===window.visualizer?.link;
      refresh.disabled=busy;
      arm.disabled=!ok;
      if(record)record.disabled=!ok;
      state.textContent=sample?.position?.length?
        sample.position.map((n,i)=>'XYZ'[i]+' '+mm(n)).join('  ·  '):
        busy?T('Читаю координаты…','Reading position…'):T('Нужны свежие координаты Idle','Refresh an idle position');
      for(const {idx,b,delta,length} of steps){
        const z=(sample?.position?.[2]??0)+delta();
        length.disabled=busy;
        b.disabled=!ok||!armed||(idx===2?
          (z<Math.min(sample.up,sample.down)-.001||z>Math.max(sample.up,sample.down)+.001):
          Math.abs(sample.position[2]-sample.up)>.03);
      }
    }
    root.ontoggle=()=>{
      epoch++;armed=arm.checked=false;sample=null;sync();
      if(root.open&&!busy)refresh.click();
    };
    sync();return root;
  };
})();
