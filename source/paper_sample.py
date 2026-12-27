"""Three short handwriting samples at distributed, bounded page positions."""
import copy,json,math,time,uuid
from aiohttp import web
from page_geometry import rotate_page
from gcode_engine import calculate
from font_engine import paper_guides

def number(value, low, high):
    v=float(value)
    if not math.isfinite(v) or not low<=v<=high:raise ValueError('Некорректные размеры листа или параметры печати.')
    return v

async def create_sample(backend, body):
    original=body.get('payload') or {}
    phrase=' '.join(str(body.get('phrase','Проба строки')).split())
    if not phrase or len(phrase)>60 or any(ch in phrase for ch in '$\\{}'):
        raise ValueError('Введите короткую фразу до 60 символов, без формул.')
    page=copy.deepcopy(original.get('page') or {})
    w=number(page.get('width',210),40,1200);h=number(page.get('height',297),40,1200)
    left=number(page.get('margin_left',10),0,w);right=number(page.get('margin_right',10),0,w)
    top=number(page.get('margin_top',10),0,h);bottom=number(page.get('margin_bottom',10),0,h)
    if w-left-right<15 or h-top-bottom<30:raise ValueError('Для пробы нужно больше свободного места внутри полей.')
    text=copy.deepcopy(original.get('text') or {})
    text['size']=number(text.get('size',8),.5,100);text['content']=phrase
    font=backend.font_engine.get_font(text.get('font_id'))
    if not font:raise ValueError('Выберите почерк.')
    missing=[c for c in dict.fromkeys(phrase) if not c.isspace() and not (font.get('glyphs',{}).get(c) or {}).get('strokes')]
    if missing:raise ValueError('В выбранном почерке нет символов: '+', '.join(missing)+'. Измените пробную фразу.')
    machine=copy.deepcopy(original.get('machine') or {})
    for key,default in [('feed_rate',8000),('travel_speed',10000)]:machine[key]=number(machine.get(key,default),1,100000)
    for key,default in [('pen_up_z',0),('pen_down_z',5)]:machine[key]=number(machine.get(key,default),-100,100)
    if machine['pen_up_z']==machine['pen_down_z']:raise ValueError('Задайте разные положения поднятого и опущенного пера.')
    realism=copy.deepcopy(original.get('realism') or {})
    guides=paper_guides(page,realism,top,h-bottom)
    guide=guides.step if guides else 0
    realism.update(compact_lines=False,natural_typos=False,paragraph_indent=0,line_start_drift_mm=0)
    # Measure ink without guides. Snap the three placements afterwards.
    for key in ('_guide_step','_guide_origin','_guide_pitch'):
        realism.pop(key,None)
    page.pop('first_rule',None)
    page.update(preset='A4',is_double_page=False,rotation=0,zero_on_baseline=False,zero_at_first_line_x=False)
    payload={'page':page,'text':text,'machine':machine,'realism':realism,'active_page_idx':0,'view_only':True}
    class Request:
        async def json(self):return payload
    response=await backend.api_compile_document(Request());result=json.loads(response.text)
    lines=[l for l in result.get('lines',[]) if l.get('stroke_end',0)>l.get('stroke_start',0)]
    if not result.get('success') or len(lines)!=1 or result.get('total_pages',1)!=1:raise ValueError('Фраза не помещается в одну строку. Сократите её или уменьшите размер букв.')
    ink=result.get('editor_strokes',[])
    points=[p for s in ink for p in s]
    if not points:raise ValueError('Пробная фраза не содержит нарисованных букв.')
    if not all(math.isfinite(c) for p in points for c in p[:2]):raise ValueError('Некорректные точки в почерке.')
    xmin=min(p[0] for p in points);xmax=max(p[0] for p in points)
    ymin=min(p[1] for p in points);ymax=max(p[1] for p in points)
    base=lines[0]['y'];ascent=base-ymin;descent=ymax-base;ink_width=xmax-xmin
    lo=top+max(0,ascent)+1;hi=h-bottom-max(0,descent)-1
    if guide:
        guide_origin=guides.resume if guides.resume is not None else guides.start
        lo=guide_origin+math.ceil(max(0,lo-guide_origin)/guide)*guide
        hi=guide_origin+math.floor((hi-guide_origin)/guide)*guide
    mid=(lo+hi)/2
    if guide:mid=guide_origin+round((mid-guide_origin)/guide)*guide
    if min(mid-lo,hi-mid)<max(3,ymax-ymin+1):raise ValueError('На листе не хватает высоты для трёх отдельных проб.')
    if ink_width>w-left-right:raise ValueError('Фраза выходит за поля. Сократите её.')
    positions=[(left,lo),(left+(w-left-right-ink_width)/2,mid),(w-right-ink_width,hi)]
    strokes=[]
    for x,y in positions:
        strokes.extend([[[round(px-xmin+x,6),round(py-base+y,6)] for px,py in s] for s in ink])
    angle=int(original.get('page',{}).get('rotation',0))
    physical,pw,ph=rotate_page(strokes,w,h,angle)
    anchors,_,_=rotate_page([[list(p) for p in positions]],w,h,angle)
    anchor=anchors[0][0]
    cal=getattr(backend,'paper_skew',None)
    relative, gcode, stats = calculate(
        [[[x-anchor[0], y-anchor[1]] for x, y in st] for st in physical],
        backend.gcode_engine,
        calibration=cal, sheet_size=(pw,ph), sheet_origin=anchor,
        **{k: machine[k] for k in ('feed_rate', 'travel_speed', 'pen_up_z', 'pen_down_z')},
    )
    stats['source_points'] = stats['prepared_points']
    if cal and cal.active:
        stats['paper_skew_degrees']=cal.angle
    # End at the last word with pen lifted; never park automatically after a probe.
    if len(gcode)>=2 and gcode[-2].startswith('G1 X0 Y0 '):gcode.pop(-2)
    stats.update(print_width=pw,print_height=ph,print_origin_x=anchor[0],print_origin_y=anchor[1],rotation=angle,total_lines=len(gcode))
    return {'success':True,'phrase':phrase,'width':pw,'height':ph,'strokes':physical,'print_strokes':relative,'anchors':anchors[0],'origin':anchor,'stats':stats,'gcode':gcode,'baseline_step':guide}

def install(app,backend):
    backend.paper_samples={}
    async def sample(request):
        try:
            result=await create_sample(backend,await request.json())
            now=time.monotonic();backend.paper_samples={k:v for k,v in backend.paper_samples.items() if now-v['created']<600}
            while len(backend.paper_samples)>=12:backend.paper_samples.pop(next(iter(backend.paper_samples)))
            key=uuid.uuid4().hex;backend.paper_samples[key]={'created':now,**result};return web.json_response({**result,'sample_id':key})
        except (ValueError,TypeError,KeyError,OverflowError) as exc:return web.json_response({'success':False,'error':str(exc)},status=400)
    app.router.add_post('/api/paper-sample',sample)
