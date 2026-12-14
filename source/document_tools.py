"""Local document revisions, completed-print baselines, checks and timing calibration."""
import asyncio
import copy,difflib,gzip,hashlib,json,math,os,re,statistics,tempfile,threading,time,uuid
from collections import OrderedDict
from pathlib import Path
from aiohttp import web

lock=threading.RLock()

def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def semantic(project):
    return {k:v for k,v in project.items() if k not in ('timestamp','uiSettings','thumbnail','_revision')}

def atomic(path,value,compressed=False):
    path=Path(path);path.parent.mkdir(exist_ok=True,parents=True)
    data=json.dumps(value,ensure_ascii=False).encode()
    if compressed:data=gzip.compress(data)
    fd,name=tempfile.mkstemp(dir=path.parent,prefix='.pero-',suffix='.tmp')
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)

def comparison_project(project):
    value=copy.deepcopy(project)
    for image in value.get('images',[]):
        for key in ('base64','original_base64'):
            if image.get(key):image[key]='sha256:'+hashlib.sha256(image[key].encode()).hexdigest()
    for sketch in value.get('sketches',[]):
        if sketch.get('strokes'):sketch['strokes']='sha256:'+digest(sketch['strokes'])
    return value

class DocumentStore:
    def __init__(self,root):self.root=Path(root);self.root.mkdir(exist_ok=True,parents=True)
    def read(self,name,default=None):
        try:
            raw=(self.root/name).read_bytes()
            return json.loads(gzip.decompress(raw) if name.endswith('.gz') else raw)
        except (OSError,ValueError):return copy.deepcopy(default)
    def revisions(self,document_id=None):
        entries=self.read('versions.json',[])
        return [e for e in entries if not document_id or e.get('documentId')==document_id]
    def snapshot(self,project,label='Автоснимок',thumbnail=''):
        if not isinstance(project,dict) or not isinstance(project.get('text'),str):raise ValueError('Некорректный документ')
        if len(json.dumps(project))>48*1024*1024:raise ValueError('Документ слишком большой для снимка (48 МБ)')
        with lock:
            entries=self.revisions();key=digest(semantic(project));docid=str(project.get('documentId','legacy'))[:80]
            if entries and entries[0].get('key')==key:return entries[0]
            item={'id':uuid.uuid4().hex,'key':key,'documentId':docid,'time':time.time(),
                  'label':str(label)[:100],'title':next((s.strip()[:90] for s in project['text'].splitlines() if s.strip()),'Без названия')}
            if isinstance(thumbnail,str) and thumbnail.startswith('data:image/') and len(thumbnail)<180000:item['thumbnail']=thumbnail
            atomic(self.root/(item['id']+'.json.gz'),project,True)
            entries.insert(0,item)
            # Bounded local storage; no user project/font file is removed here.
            total=0;kept=[]
            for entry in entries:
                p=self.root/(entry['id']+'.json.gz');total+=p.stat().st_size if p.exists() else 0
                if len(kept)<60 and total<256*1024*1024:kept.append(entry)
                else:p.unlink(missing_ok=True)
            atomic(self.root/'versions.json',kept)
            return item
    def load(self,revision_id):
        if not re.fullmatch('[0-9a-f]{32}',revision_id):raise ValueError('Снимок не найден')
        try:return json.loads(gzip.decompress((self.root/(revision_id+'.json.gz')).read_bytes()))
        except (OSError,ValueError):raise ValueError('Снимок не найден')
    def printed(self,project,page):
        with lock:
            baselines=self.read('printed.json.gz',{})
            key=str(project.get('documentId','legacy'))+':'+str(page)
            baselines.pop(key,None)
            baselines[key]={'time':time.time(),'page':page,'project':comparison_project(project)}
            while len(baselines)>20:baselines.pop(next(iter(baselines)))
            atomic(self.root/'printed.json.gz',baselines,True)
    def baseline(self,docid,page):return self.read('printed.json.gz',{}).get(str(docid)+':'+str(page))

class Timing:
    def __init__(self,root):self.root=Path(root);self.pending=OrderedDict();self.active=None
    def profile(self,engine,machine):
        return digest(['feed-controlled-travel',getattr(engine,'port_name',getattr(engine,'port','')),getattr(engine,'baud_rate',getattr(engine,'baudrate',115200)),
            *(machine.get(k) for k in ('feed_rate','travel_speed','pen_up_z','pen_down_z'))])[:24]
    def learn_data(self):
        try:return json.loads((self.root/'timing.json').read_text(encoding='utf-8'))
        except (OSError,ValueError):return {}
    def remember(self,gcode,stats,profile,machine=None):
        raw=float(stats['estimated_sec']);samples=self.learn_data().get(profile,[])
        ratios=[s['actual']/s['base'] for s in samples[-20:] if s['base']>0]
        factor=max(.25,min(8,statistics.median(ratios))) if ratios else 1
        stats.update(base_estimated_sec=raw,estimated_sec=round(raw*factor,1),timing_samples=len(ratios),timing_factor=round(factor,3))
        seconds=stats['estimated_sec'];stats['estimated_str']=f'{int(seconds//60)} мин {int(seconds%60):02d} сек'
        key=digest(gcode);self.pending[key]={'base':raw,'profile':profile,'machine':copy.deepcopy(machine)}
        self.pending.move_to_end(key)
        while len(self.pending)>40:self.pending.popitem(last=False)
    def begin(self,gcode,project,page,partial=False,engine=None):
        sample=copy.deepcopy(self.pending.get(digest(gcode)))
        if sample and engine is not None:sample['profile']=self.profile(engine,sample.get('machine') or {})
        self.active={'sample':sample if not partial else None,'project':None if partial else copy.deepcopy(project),'page':page,'started':time.monotonic()}
    def complete(self,elapsed,store):
        active=self.active;self.active=None
        if not active:return
        if isinstance(active['project'],dict) and active['project'].get('documentId'):store.printed(active['project'],active['page'])
        sample=active['sample']
        if not sample or sample['base']<1 or elapsed<1:return
        ratio=elapsed/sample['base']
        if not .2<=ratio<=10:return
        with lock:
            data=self.learn_data();entries=data.setdefault(sample['profile'],[])
            entries.append({'time':time.time(),'base':sample['base'],'actual':round(elapsed,2)})
            data[sample['profile']]=entries[-20:]
            while len(data)>40:data.pop(next(iter(data)))
            atomic(self.root/'timing.json',data)

def preflight_page(payload,result,engine):
    issues=[];page=int(payload.get('active_page_idx',0));size=result.get('stats',{})
    def add(kind,message,**more):issues.append({'kind':kind,'message':message,'page':page,**more})
    width=size.get('print_width',payload['page']['width']);height=size.get('print_height',payload['page']['height'])
    points=[p for st in result.get('print_strokes',[]) for p in st]
    if size.get('paper_skew_degrees'):
        from paper_skew import rotate
        points=rotate([points],-float(size['paper_skew_degrees']))[0]
    # Printable stroke coordinates are relative to print_origin. Restore the
    # physical page position before checking edges, matching the visualizer.
    origin_x=float(size.get('print_origin_x',0) or 0);origin_y=float(size.get('print_origin_y',0) or 0)
    if any(not all(math.isfinite(v) for v in p[:2]) or not(-.05<=p[0]+origin_x<=width+.05 and -.05<=p[1]+origin_y<=height+.05) for p in points):
        add('error','Рисунок выходит за физические края листа.')
    if not points:add('info','Пустой лист: нет траекторий для печати.')
    lines=result.get('lines',[]);offset=result.get('text_stroke_offset',0);strokes=result.get('editor_strokes',[])
    from line_compaction import profile
    profiles=[profile(strokes[offset+l['stroke_start']:offset+l['stroke_end']],.15) for l in lines]
    for i,upper in enumerate(profiles):
        for j in range(i+1,min(i+5,len(lines))):
            if lines[j].get('col')!=lines[i].get('col'):continue
            shared=upper.keys()&profiles[j].keys()
            if shared and min(profiles[j][k][0]-upper[k][1] for k in shared)<-.1:
                add('warning','Соседние строки могут пересекаться.',index=lines[j]['char_start'],x=lines[j]['x_start'],y=lines[j]['y']);break
    font=engine.get_font(payload['text']['font_id']) or {};glyphs=font.get('glyphs',{});missing={}
    source=payload['text']['content'];covered=set()
    for line in lines:
        for r in line.get('formula_regions',[]):covered.update(range(r['source_start'],r['source_end']))
    # Source metadata uses UTF-16 indices, like the browser caret.
    active_indices=set(i for l in lines for i in range(l['char_start'],l['char_end']))
    index=0
    for ch in source:
        if index in active_indices and index not in covered and not ch.isspace() and ch not in '~$' and not glyphs.get(ch,{}).get('strokes'):
            missing.setdefault(ch,index)
        index+=2 if ord(ch)>0xffff else 1
    for ch,index in list(missing.items())[:30]:add('warning',f'В почерке отсутствует символ «{ch}».',index=index)
    for layer in (result.get('problem_preview') or {}).get('text_layers',[]):
        covered=set(i for l in layer.get('lines',[]) for r in l.get('formula_regions',[]) for i in range(r['source_start'],r['source_end']))
        for index,ch in enumerate(layer.get('source','')):
            if index not in covered and not ch.isspace() and ch not in '~$' and not glyphs.get(ch,{}).get('strokes') and ch not in missing:
                missing[ch]=index;add('warning',f'В блоке задачи нет символа «{ch}».')
    objects=[]
    for field in ('images','formulas','graphs','tables','code_blocks','sketches'):
        for obj in payload.get(field,[]):
            if int(obj.get('page',0 if field=='images' else page))!=page:continue
            objects.append((field,obj))
    for i,(field,a) in enumerate(objects):
        for _,b in objects[i+1:]:
            overlap=min(a['x']+a.get('width',0),b['x']+b.get('width',0))-max(a['x'],b['x'])
            vertical=min(a['y']+a.get('height',0),b['y']+b.get('height',0))-max(a['y'],b['y'])
            if overlap>1 and vertical>1:add('warning','Объекты на листе перекрываются.',x=a['x'],y=a['y'])
    return issues

def install(app,backend):
    store=DocumentStore(Path(backend.AUTOSAVE_FILE).parent/'document-history');timing=Timing(store.root)
    backend.document_store=store;backend.print_timing=timing
    print_snapshots = set()
    print_snapshot_lock = asyncio.Lock()

    async def save_print_snapshot(project, thumbnail):
        try:
            async with print_snapshot_lock:
                await asyncio.to_thread(store.snapshot, project, 'Перед печатью', thumbnail)
        except Exception as exc:
            backend.serial_engine.log(f'Снимок перед печатью не сохранён: {exc}', 'warning')

    def queue_print_snapshot(project, thumbnail):
        task = asyncio.create_task(save_print_snapshot(project, thumbnail))
        print_snapshots.add(task)
        task.add_done_callback(print_snapshots.discard)

    async def finish_print_snapshots(_app):
        await asyncio.gather(*print_snapshots)

    backend.queue_print_snapshot = queue_print_snapshot
    app.on_cleanup.append(finish_print_snapshots)

    original=backend.serial_engine.on_job_completed
    def completed():
        try:timing.complete(backend.serial_engine.active_elapsed(),store)
        except Exception as exc:backend.serial_engine.log('Не удалось сохранить статистику печати: '+str(exc),'warning')
        finally:
            if original:original()
    backend.serial_engine.on_job_completed=completed
    async def history(request):
        if request.method=='GET':return web.json_response({'success':True,'items':store.revisions(request.query.get('documentId'))})
        try:
            body=await request.json()
            entry = await asyncio.to_thread(store.snapshot, body['project'], body.get('label','Снимок'), body.get('thumbnail',''))
            return web.json_response({'success':True,'item':entry})
        except (KeyError,ValueError,TypeError) as exc:return web.json_response({'success':False,'error':str(exc)},status=400)
    async def revision(request):
        try:return web.json_response({'success':True,'project':store.load(request.match_info['revision'])})
        except ValueError as exc:return web.json_response({'success':False,'error':str(exc)},status=404)
    async def baseline(request):
        return web.json_response({'success':True,'baseline':store.baseline(request.query.get('documentId','legacy'),int(request.query.get('page',0)))})
    async def changes(request):
        body=await request.json();project=comparison_project(body['project']);base=store.baseline(project.get('documentId','legacy'),int(body.get('page',0)))
        if not base:return web.json_response({'success':True,'baseline':False,'changes':[],'ranges':[]})
        before=base['project'];changes=[];ranges=[];old=before.get('text','');new=project.get('text','')
        def utf16(index):return len(new[:index].encode('utf-16-le'))//2
        if old!=new:
            # Word-level diff keeps large documents responsive, including repeated prose.
            tokens=lambda value:list(re.finditer(r'\s+|[^\s]+',value))
            a=tokens(old);b=tokens(new)
            matcher=difflib.SequenceMatcher(None,[m.group() for m in a],[m.group() for m in b],autojunk=True)
            for tag,i,j,k,l in matcher.get_opcodes():
                if tag=='equal':continue
                start=b[k].start() if k<len(b) else len(new);end=b[l-1].end() if l>k else min(len(new),start+1)
                ranges.append({'start':utf16(start),'end':utf16(end)})
                changes.append({'label':{'replace':'Текст изменён','delete':'Текст удалён','insert':'Текст добавлен'}[tag],
                    'before':''.join(m.group() for m in a[i:j])[:1000],'after':''.join(m.group() for m in b[k:l])[:1000]})
        labels={'fontId':'Почерк','fontSize':'Размер почерка','lineSpacing':'Межстрочный интервал','realism':'Оформление и варианты букв','humanize':'Реализм почерка','problemLayout':'Блок задачи','images':'Картинки','formulas':'Формулы','graphs':'Графики','sketches':'Рисунки и подписи','tables':'Таблицы','code_blocks':'Блоки кода','marginTop':'Поле сверху','marginBottom':'Поле снизу','marginLeft':'Поле слева','marginRight':'Поле справа','pageWidth':'Ширина листа','pageHeight':'Высота листа','printRotation':'Поворот печати'}
        for key,label in labels.items():
            if before.get(key)!=project.get(key):
                changes.append({'label':label+': настройки изменены'})
                if key in ('fontId','fontSize','humanize','realism'):ranges=[{'start':0,'end':utf16(len(new))}]
        return web.json_response({'success':True,'baseline':True,'time':base['time'],'changes':changes[:100],'ranges':ranges})
    async def timing_info(request):
        data=timing.learn_data()
        return web.json_response({'success':True,'samples':sum(len(v) for v in data.values()),'profiles':len(data)})
    async def preflight(request):
        body=await request.json();payload=copy.deepcopy(body['payload']);payload['view_only']=True;issues=[]
        class CompileRequest:
            async def json(self):return payload
        first=int(payload.get('active_page_idx',0));pages=[first]
        for page in pages:
            payload['active_page_idx']=page
            response=await backend.api_compile_document(CompileRequest());result=json.loads(response.text)
            if not result.get('success'):return web.json_response(result,status=400)
            issues.extend(preflight_page(payload,result,backend.font_engine))
            if body.get('all_pages') and len(pages)==1:
                pages.extend(i for i in range(min(200,result.get('total_pages',1))) if i!=first)
        return web.json_response({'success':True,'issues':issues,'pages':len(pages)})
    app.router.add_get('/api/document/history',history);app.router.add_post('/api/document/history',history)
    app.router.add_get('/api/document/history/{revision}',revision)
    app.router.add_get('/api/document/printed',baseline)
    app.router.add_post('/api/document/preflight',preflight)
    app.router.add_get('/api/document/timing',timing_info)
    app.router.add_post('/api/document/changes',changes)
