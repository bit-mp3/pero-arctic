"""Advisory geometry checks of rendered text; never modifies font or strokes."""
import copy
import json
import math
import statistics
from aiohttp import web


def bounds(strokes):
    points=[p for s in strokes for p in s if len(p)>=2 and all(math.isfinite(v) for v in p[:2])]
    if not points:return None
    x,y=min(p[0] for p in points),min(p[1] for p in points)
    return dict(x=x,y=y,width=max(p[0] for p in points)-x,height=max(p[1] for p in points)-y)


def analyze(payload,result,minimum=1.5,ratio=1.8):
    source=payload.get('text',{}).get('content','').encode('utf-16-le')
    strokes=result.get('editor_strokes',[]);offset=result.get('text_stroke_offset',0)
    entries=[];issues=[];page=int(payload.get('active_page_idx',0))
    for line in result.get('lines',[]):
        for run in line.get('glyph_ranges',[]):
            start=run['source_start'];end=run['source_end']
            ch=source[start*2:end*2].decode('utf-16-le',errors='replace')
            if len(ch)!=1 or not ch.isalnum():continue
            ink=strokes[offset+run.get('ink_start',run['stroke_start']):offset+run['stroke_end']]
            box=bounds(ink)
            if box:entries.append((ch,run,box,ink))
    groups={}
    for ch,run,box,ink in entries:groups.setdefault(ch,[]).append(box['height'])
    for ch,run,box,ink in entries:
        def add(kind,message):issues.append(dict(kind=kind,message=message,index=run['source_start'],char=ch,page=page,**box))
        height=box['height']
        if height<minimum:add('tiny',f'«{ch}»: высота чернил {height:.2f} мм, меньше порога {minimum:g} мм.')
        peers=groups[ch]
        if len(peers)>=3:
            median=statistics.median(peers)
            if median>0 and (height>median*ratio or height<median/ratio):
                add('height',f'«{ch}»: {height:.2f} мм; медиана этой же буквы на листе {median:.2f} мм.')
        bridges=strokes[offset+run['stroke_start']:offset+run.get('ink_start',run['stroke_start'])]
        for bridge in bridges:
            if not bridge:continue
            # Incoming bridge must land near this glyph's ink. Missing anchors are
            # intentional and are not errors; only an actual drawn bridge is checked.
            p=bridge[-1]
            def distance(a,b):
                dx,dy=b[0]-a[0],b[1]-a[1];den=dx*dx+dy*dy
                t=max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/den)) if den else 0
                return math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy)
            gaps=[distance(s[i-1],s[i]) for s in ink for i in range(1,len(s))]
            gaps.extend(math.hypot(p[0]-s[0][0],p[1]-s[0][1]) for s in ink if len(s)==1)
            if gaps and min(gaps)>max(.6,height*.25):
                add('join',f'«{ch}»: конец входящей связки удалён от чернил на {min(gaps):.2f} мм. Проверьте точку входа.')
                break
    return dict(success=True,issues=issues[:300],total=len(issues),checked=len(entries),page=page)


def install(app,backend):
    async def check(request):
        try:
            body=await request.json();payload=copy.deepcopy(body['payload']);payload['view_only']=True
            minimum=float(body.get('minimum',1.5));ratio=float(body.get('ratio',1.8))
            if not math.isfinite(minimum) or not .1<=minimum<=20 or not math.isfinite(ratio) or not 1.1<=ratio<=10:raise ValueError('Проверьте пороги: высота 0,1–20 мм; отличие 1,1–10 раз.')
            class CompileRequest:
                async def json(self):return payload
            response=await backend.api_compile_document(CompileRequest());result=json.loads(response.text)
            if not result.get('success'):return web.json_response(result,status=400)
            return web.json_response(analyze(payload,result,minimum,ratio))
        except (KeyError,ValueError,TypeError) as exc:return web.json_response(dict(success=False,error=str(exc)),status=400)
    app.router.add_post('/api/document/handwriting-check',check)
