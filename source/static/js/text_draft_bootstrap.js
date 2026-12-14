(()=>{const token=new URLSearchParams(location.search).get('text-editor');if(!token)return;window.PERO_TEXT_DRAFT=token;window.PERO_EMBEDDED_WRITER=new URLSearchParams(location.search).get('embedded')==='1';if(window.PERO_EMBEDDED_WRITER)document.documentElement.classList.add('split-text-mode');document.documentElement.classList.add('text-draft-mode');
const original=window.fetch.bind(window),beacon=navigator.sendBeacon.bind(navigator),endpoint='/api/text-editor/'+token;window.textDraftFetch=original;
const json=value=>new Response(JSON.stringify(value),{status:200,headers:{'Content-Type':'application/json'}});
const seed=window.textDraftSeed=original(endpoint).then(r=>r.json());
const oldGet=Storage.prototype.getItem,oldSet=Storage.prototype.setItem,oldRemove=Storage.prototype.removeItem;
const scoped=key=>key==='kxplot_autosave_project'?'pero-text-draft-'+token:key;
Storage.prototype.getItem=function(key){if(window.PERO_EMBEDDED_WRITER&&key==='kxplot_autosave_project')return null;return oldGet.call(this,scoped(key));};Storage.prototype.setItem=function(key,value){return oldSet.call(this,scoped(key),value);};Storage.prototype.removeItem=function(key){return oldRemove.call(this,scoped(key));};
window.fetch=async(input,options={})=>{const url=new URL(typeof input==='string'?input:input.url,location.href),method=(options.method||'GET').toUpperCase();
 if(url.pathname==='/api/project/autosave'){
  if(method==='GET'){const item=await seed;return json({success:true,project:{...item.draft,timestamp:Date.now()}});}
  return original(endpoint+'/draft',{...options,method:'POST'});
 }
 if(url.pathname==='/api/compile-document'&&options.body){const body=JSON.parse(options.body);return original(input,{...options,body:JSON.stringify({...body,view_only:true})});}
 if(url.pathname==='/api/editor-preferences'){const item=await seed;return json({font_id:item.draft.fontId,font_size:item.draft.fontSize});}
 if(method!=='GET'&&/^\/api\/(connect|disconnect|command|jog|pen|zero|return-zero|unlock|reset|start-print|stop-print|resume-print|pause-print)(?:$|\/)/.test(url.pathname))return new Response(JSON.stringify({success:false,error:'Печать и управление плоттером доступны в основном окне'}),{status:403,headers:{'Content-Type':'application/json'}});
 return original(input,options);
};
navigator.sendBeacon=(url,data)=>{const path=new URL(url,location.href).pathname;if(path==='/api/editor-preferences')return true;return path==='/api/project/autosave'?beacon(endpoint+'/draft',data):beacon(url,data);};
})();
