"""Advisory grid fit and observed outline repetition, without glyph edits."""
import copy,json,math
from aiohttp import web

def candidates(step,current):
    return sorted(set(max(4,min(22,round(v*2)/2)) for v in (step*.65,step*.85,current)))

def repeated(payload,result,font):
    source=payload.get('text',{}).get('content','').encode('utf-16-le');strokes=result.get('editor_strokes',[]);offset=result.get('text_stroke_offset',0);last={};counts={}
    for line in result.get('lines',[]):
        for run in line.get('glyph_ranges',[]):
            ch=source[run['source_start']*2:run['source_end']*2].decode('utf-16-le',errors='replace')
            if len(ch)!=1 or not ch.isalnum():continue
            ink=strokes[offset+run.get('ink_start',run['stroke_start']):offset+run['stroke_end']];pts=[p for s in ink for p in s]
            if not pts:continue
            x=min(p[0] for p in pts);y=min(p[1] for p in pts)
            shape=tuple(tuple((round(p[0]-x,2),round(p[1]-y,2)) for p in s) for s in ink)
            if last.get(ch)==shape:counts[ch]=counts.get(ch,0)+1
            last[ch]=shape
    return [dict(char=ch,repeats=n,alternatives=sum(bool(v.get('strokes')) for v in (font.get('glyphs',{}).get(ch) or {}).get('variants',[]) if isinstance(v,dict))+sum(bool((font.get('glyphs',{}).get(f'{ch}_v{i}') or {}).get('strokes')) for i in (2,3))) for ch,n in counts.items()]

def install(app,backend):
    async def check(request):
        try:
            body=await request.json();original=body['payload'];step=float(body.get('step',5));current=float(original.get('text',{}).get('size',8))
            if not math.isfinite(step) or not .1<=step<=100 or not math.isfinite(current):raise ValueError('Проверьте шаг строк.')
            async def compile(p):
                class R:
                    async def json(self):return p
                r=await backend.api_compile_document(R());v=json.loads(r.text)
                if not v.get('success'):raise ValueError(v.get('error','Ошибка расчёта'))
                return v
            full=copy.deepcopy(original);full['view_only']=True;result=await compile(full)
            font=backend.font_engine.get_font(original.get('text',{}).get('font_id')) or {}
            phrase=' '.join(str(body.get('phrase') or original.get('text',{}).get('content') or 'Проба строки').split())[:45]
            previews=[]
            for size in candidates(step,current):
                p={'page':{'width':210,'height':297,'margin_left':5,'margin_top':10,'margin_right':5,'margin_bottom':5},'text':{**copy.deepcopy(original.get('text',{})),'content':phrase,'size':size},'realism':{'natural_typos':False},'view_only':True}
                v=await compile(p);lines=v.get('lines',[]);st=v.get('editor_strokes',[])
                if lines:st=st[lines[0]['stroke_start']:lines[0]['stroke_end']]
                points=[q for s in st for q in s]
                if not points:continue
                lo=min(q[1] for q in points);hi=max(q[1] for q in points);left=min(q[0] for q in points);right=max(q[0] for q in points);baseline=lines[0]['y']
                previews.append(dict(size=size,height=round(hi-lo,2),fits=hi-lo<=step-.5,strokes=[[[x-left+2,y-lo+2] for x,y in s] for s in st],width=right-left+4,canvas_height=max(hi-lo+4,step+4),baseline=baseline-lo+2,step=step))
            return web.json_response(dict(success=True,candidates=previews,repetitions=repeated(original,result,font),phrase=phrase,step=step))
        except (ValueError,KeyError,TypeError) as e:return web.json_response(dict(success=False,error=str(e)),status=400)
    app.router.add_post('/api/font-fit',check)
