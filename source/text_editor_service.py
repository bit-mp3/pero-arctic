"""Independent plain-text drafts; no changes to the print document until Apply."""
import asyncio,hashlib,json,os,tempfile,threading,uuid,copy
from pathlib import Path
from aiohttp import web
from functools import lru_cache

@lru_cache(maxsize=256)
def printed_formula(latex):
    from formula_engine import formula_engine,unicode_to_latex
    result=formula_engine.render_classic_latex(unicode_to_latex(latex),font_size=20)
    return {key:result.get(key) for key in ('success','error','strokes','width_mm','height_mm','baseline_offset_mm','em_mm','unicode_math')}
sessions={};lock=threading.RLock();native_open=None;native_close=None;native_maximize=None;native_close_children=None
FIELDS=('documentId','version','timestamp','pagePreset','printRotation','pageWidth','pageHeight','showRedMargins','marginLeft','marginTop','marginRight','marginBottom','gridType','showRuler','text','fontId','fontSize','lineSpacing','humanize','realism','problemLayout','images','formulas','graphs','sketches','tables','code_blocks','uiSettings')

def save_draft(token,draft,backend):
    with lock:
        if token not in sessions:raise ValueError('Окно редактора уже закрыто')
        if not isinstance(draft,dict) or not isinstance(draft.get('text'),str):raise ValueError('Некорректный текст')
        if len(draft['text'])>500000:raise ValueError('Разделите текст на документы до 500000 символов')
        revision=int(draft.get('_revision',draft.get('timestamp',0)))
        if revision<sessions[token].get('revision',0):return sessions[token]['draft']
        sessions[token]['revision']=revision
        value={key:copy.deepcopy(draft.get(key,sessions[token]['draft'].get(key))) for key in FIELDS}
        for key in ('fontSize','lineSpacing','pageWidth','pageHeight','marginLeft','marginRight','marginTop','marginBottom'):
            value[key]=float(value[key])
        if not 4<=value['fontSize']<=22 or not .5<=value['lineSpacing']<=80:raise ValueError('Проверьте размер и интервал')
        if value['pageWidth']-value['marginLeft']-value['marginRight']<15 or value['pageHeight']-value['marginTop']-value['marginBottom']<15:raise ValueError('Поля не оставляют места для текста')
        sessions[token]['draft']=value
        if sessions[token].get('embedded'):return value
        path=Path(backend.AUTOSAVE_FILE).parent/'text-editor-draft.json';path.parent.mkdir(exist_ok=True,parents=True)
        record={'base_key':sessions[token]['base_key'],'draft':value}
        fd,temp=tempfile.mkstemp(dir=path.parent,prefix='.text-editor-',suffix='.tmp')
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(record,f,ensure_ascii=False);f.flush();os.fsync(f.fileno())
            os.replace(temp,path)
        finally:
            if os.path.exists(temp):os.unlink(temp)
        return value

def install(app,backend):
    async def open_editor(request):
        body=await request.json();project=body.get('project',{});embedded=body.get('embedded') is True
        if not isinstance(project.get('text'),str):return web.json_response({'success':False,'error':'Сначала откройте документ'},status=400)
        base={k:copy.deepcopy(project.get(k)) for k in FIELDS}
        key=hashlib.sha256(json.dumps({k:v for k,v in base.items() if k not in ('timestamp','uiSettings')},sort_keys=True,ensure_ascii=False).encode()).hexdigest();draft=copy.deepcopy(base)
        path=Path(backend.AUTOSAVE_FILE).parent/'text-editor-draft.json'
        try:
            old=json.loads(path.read_text(encoding='utf-8'))
            if not embedded and old.get('base_key')==key:draft=old['draft']
        except (OSError,ValueError,KeyError):pass
        token=uuid.uuid4().hex;sessions[token]={'embedded':embedded,'base_key':key,'draft':draft,'base':base,'status':'editing','request_id':None,'force':False}
        if native_open and not embedded:
            try:await asyncio.to_thread(native_open,token)
            except Exception as exc:
                sessions.pop(token,None);return web.json_response({'success':False,'error':str(exc)},status=500)
        return web.json_response({'success':True,'token':token,'native':bool(native_open) and not embedded,'url':'/?text-editor='+token+('&embedded=1' if embedded else '')})
    async def get_editor(request):
        item=sessions.get(request.match_info['token'])
        if not item:return web.json_response({'success':False,'error':'Редактор не найден'},status=404)
        if request.query.get('status')=='1' and item['status']!='pending':return web.json_response({'success':True,'status':item['status'],'error':item.get('error',''),'loaded':item.get('loaded',False)})
        return web.json_response({'success':True,**item})
    async def draft(request):
        try:value=save_draft(request.match_info['token'],await request.json(),backend)
        except (ValueError,TypeError,KeyError) as exc:return web.json_response({'success':False,'error':str(exc)},status=400)
        return web.json_response({'success':True})
    async def apply(request):
        token=request.match_info['token'];body=await request.json()
        try:save_draft(token,body['draft'],backend)
        except (ValueError,TypeError,KeyError) as exc:return web.json_response({'success':False,'error':str(exc)},status=400)
        with lock:sessions[token].update(status='pending',request_id=uuid.uuid4().hex,force=bool(body.get('force')))
        return web.json_response({'success':True})
    async def ack(request):
        token=request.match_info['token'];body=await request.json()
        with lock:
            item=sessions.get(token)
            if item and item['request_id']==body.get('request_id'):item.update(status=body['status'],error=body.get('error',''))
        return web.json_response({'success':True})
    async def formula(request):
        if request.match_info['token'] not in sessions:
            return web.json_response({'success':False,'error':'Редактор не найден'},status=404)
        latex=(await request.json()).get('latex')
        if not isinstance(latex,str) or not latex.strip() or len(latex)>5000:
            return web.json_response({'success':False,'error':'Некорректная формула'},status=400)
        # Rendering stays on the backend event loop: Matplotlib is not thread-safe.
        return web.json_response(printed_formula(latex))
    async def ready(request):
        item=sessions.get(request.match_info['token'])
        if item:item['loaded']=True
        return web.json_response({'success':True})
    async def maximize(request):
        if native_maximize:await asyncio.to_thread(native_maximize,request.match_info['token'])
        return web.json_response({'success':True,'native':bool(native_maximize)})
    async def close(request):
        token=request.match_info['token']
        if sessions.get(token,{}).get('embedded'):
            with lock:sessions.pop(token,None)
            return web.json_response({'success':True})
        if native_close and not sessions.get(token,{}).get('embedded'):await asyncio.to_thread(native_close,token)
        else:
            if token in sessions:sessions[token]['status']='closed'
        return web.json_response({'success':True})
    app.router.add_post('/api/text-editor/open',open_editor)
    for suffix,handler in (('',get_editor),('/draft',draft),('/apply',apply),('/ack',ack),('/close',close),('/maximize',maximize),('/ready',ready),('/formula',formula)):
        app.router.add_route('GET' if not suffix else 'POST','/api/text-editor/{token}'+suffix,handler)

def configure_native(webview,url,backend):
    global native_open,native_close,native_maximize,native_close_children
    windows={}
    def open_window(token):
        title='Pero - Text editor' if getattr(backend,'desktop_language',lambda:'ru')()=='en' else 'Перо - редактор текста'
        w=webview.create_window(title,url+'/?text-editor='+token,width=1180,height=900,min_size=(800,600))
        windows[token]=w;state={'saving':False,'allowed':False}
        def closing():
            if state['allowed']:return
            if not state['saving']:
                state['saving']=True
                def save_close():
                    try:
                        raw=w.evaluate_js('JSON.stringify(window.textEditor?.exportDraft()||null)')
                        value=json.loads(raw) if isinstance(raw,str) else raw
                        if isinstance(value,dict):save_draft(token,value,backend)
                        state['allowed']=True
                        sessions[token]['status']='closed';windows.pop(token,None);w.destroy()
                    except Exception:
                        state['saving']=False
                threading.Thread(target=save_close,daemon=True).start()
            return False
        w.events.closing+=closing
    def close_window(token):
        if token in windows:windows[token].destroy()
    native_close_children=lambda:[w.destroy() for w in list(windows.values())]
    native_open=open_window;native_close=close_window
    native_maximize=lambda token:windows[token].toggle_fullscreen() if token in windows else None

def close_children():
    if native_close_children:native_close_children()
