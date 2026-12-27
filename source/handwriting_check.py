"""Advisory geometry checks of rendered text; never modifies font or strokes."""
import asyncio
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


def normalized_ink(ink, samples=32):
    """Uniform arc-length samples, ignoring travel between separate strokes."""
    segments, length = [], 0.
    for path in ink:
        for a, b in zip(path, path[1:]):
            step = math.hypot(b[0]-a[0], b[1]-a[1])
            if step > 1e-8:
                segments.append((length, step, complex(*a[:2]), complex(*b[:2])))
                length += step
    if length <= 1e-8 or not math.isfinite(length):
        return None
    i, points = 0, []
    for j in range(samples):
        target = length * (j+.5) / samples
        while i+1 < len(segments) and sum(segments[i][:2]) < target:
            i += 1
        pos, step, a, b = segments[i]
        points.append(a+(b-a)*((target-pos)/step))
    center = sum(points) / len(points)
    norm = math.sqrt(sum(abs(p-center)**2 for p in points))
    if norm < 1e-8:
        return None
    return len(ink), [(p-center)/norm for p in points]


def shape_difference(a, b):
    """Least-squares residual after translation, rotation and uniform scaling."""
    if a[0] != b[0]:
        return 1.
    similarity = abs(sum(x.conjugate()*y for x, y in zip(a[1], b[1])))
    return math.sqrt(max(0., 2-2*similarity))


def attachment(bridge, ink, outgoing):
    """Measure distance and tangent angle at a drawn join, not at an x bound."""
    ordered = bridge if outgoing else bridge[::-1]
    px, py = ordered[0][:2]
    tangent = None
    for x, y in ordered[1:]:
        length = math.hypot(x-px, y-py)
        if length > .002:
            tangent = (x-px)/length, (y-py)/length
            if length >= .14:
                break
    distances = []
    for stroke in ink:
        if len(stroke) == 1:
            distances.append((math.hypot(px-stroke[0][0], py-stroke[0][1]), None))
        for a, b in zip(stroke, stroke[1:]):
            dx, dy = b[0]-a[0], b[1]-a[1]
            den = dx*dx+dy*dy
            if den < 1e-10:
                continue
            t = max(0., min(1., ((px-a[0])*dx+(py-a[1])*dy)/den))
            gap = math.hypot(px-a[0]-t*dx, py-a[1]-t*dy)
            # A user may draw the source stroke in either direction.
            angle = None
            if tangent:
                cosine = abs(tangent[0]*dx+tangent[1]*dy)/math.sqrt(den)
                angle = math.degrees(math.acos(min(1., cosine)))
            distances.append((gap, angle))
    if not distances:
        return None, None
    distance = min(d for d, _ in distances)
    # A vertex can have two valid tangent segments. Choose the smoothest one.
    angle = min((a for d, a in distances if a is not None and d <= distance+.025), default=None)
    return distance, angle


def analyze(payload,result,minimum=1.5,ratio=1.8,sharp_angle=55):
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
            if box:entries.append((ch,run,box,ink,line))
    groups={}
    for ch,run,box,ink,_ in entries:groups.setdefault(ch,[]).append(box['height'])
    medians={c:statistics.median(v) for c,v in groups.items() if len(v)>=3}
    previous_shapes, repeats = {}, {}
    comparisons = connections = sharp = detached = 0
    peak_angle, prev = None, None
    for ch,run,box,ink,line in entries:
        def add(kind,message,english,outgoing=False):
            # A bridge belongs to the second glyph in the layout. Its exit
            # defect, however, must select the first glyph and its geometry.
            target_char,target_run,target_box = prev[:3] if outgoing and prev else (ch,run,box)
            issues.append(dict(kind=kind,message=message,message_en=english,
                               index=target_run['source_start'],char=target_char,page=page,**target_box))
        height=box['height']
        if height<minimum:
            add('tiny',f'«{ch}» высотой {height:.2f} мм, ниже порога {minimum:g} мм.',
                f'“{ch}” is {height:.2f} mm tall, below the {minimum:g} mm threshold.')
        median=medians.get(ch,0)
        if median>0 and (height>median*ratio or height<median/ratio):
            add('height',f'Высота «{ch}» {height:.2f} мм, медиана на листе {median:.2f} мм.',
                f'“{ch}” is {height:.2f} mm tall. Its median height on this page is {median:.2f} mm.')
        if len(groups[ch]) > 1:
            signature = normalized_ink(ink)
            if signature is not None:
                prior = previous_shapes.get(ch)
                if prior:
                    comparisons += 1
                    if shape_difference(prior,signature) <= .045:
                        repeats[ch] = repeats.get(ch,0)+1
                previous_shapes[ch] = signature
        bridges=strokes[offset+run['stroke_start']:offset+run.get('ink_start',run['stroke_start'])]
        for bridge in bridges:
            if not bridge:continue
            connections += 1
            ends = [(ch, ink, height, False)]
            if prev and prev[4] is line and prev[1]['stroke_end'] == run['stroke_start']:
                ends.append((prev[0], prev[3], prev[2]['height'], True))
            angles, gaps = [], []
            for letter, strokes_at_end, h, outgoing in ends:
                gap, angle = attachment(bridge, strokes_at_end, outgoing)
                if gap is not None and gap > max(.6, h*.25):
                    gaps.append((gap, letter, outgoing))
                elif angle is not None:
                    angles.append((angle, letter, outgoing))
            if gaps:
                detached += 1
                gap, letter, out = max(gaps)
                add('join',f'Связка у «{letter}» отстоит от буквы на {gap:.2f} мм. Проверьте {"выход" if out else "вход"}.',
                    f'The join at “{letter}” is {gap:.2f} mm from the ink. Check the {"exit" if out else "entry"} point.',out)
            elif angles:
                angle, letter, out = max(angles)
                peak_angle = max(peak_angle or 0., angle)
                if angle >= sharp_angle:
                    sharp += 1
                    add('kink', f'Излом {angle:.0f}° у «{letter}». Поверните направляющую {"выхода" if out else "входа"}.',
                        f'The join at “{letter}” turns {angle:.0f}°. Adjust the {"exit" if out else "entry"} handle.',out)
        prev = (ch, run, box, ink, line)
    count=sum(repeats.values())
    metrics=dict(shape_comparisons=comparisons,shape_repeats=count,
                 repeat_pct=round(100*count/comparisons,1) if comparisons else None,
                 most_repeated=sorted(repeats.items(),key=lambda item:-item[1])[:6],
                 connections=connections,sharp=sharp,detached=detached,
                 peak_angle=round(peak_angle,1) if peak_angle is not None else None)
    return dict(success=True,issues=issues[:300],total=len(issues),checked=len(entries),page=page,metrics=metrics)


def install(app,backend):
    async def sample(request):
        """Render a disposable specimen without replacing the open print job."""
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError('Некорректный образец.')
            from ink_studio import number
            engine = copy.copy(backend.font_engine)
            engine.fonts = engine.fonts.copy()
            font_id = str(body.get('font_id', 'default'))
            if not engine.get_font(font_id):
                raise ValueError('Выберите почерк.')
            text = ' '.join(str(body.get('text','')).split())[:100]
            size = number(body.get('size'), 6, 2, 30)
            repeats = 3 if body.get('repeat') == 3 and len(text)<=48 and size<=16 else 1
            guide_step = number(body.get('guide_step'),0,0,500)
            if repeats > 1:
                text = '\n'.join([text]*repeats)
            humanize = body.get('humanize')
            humanize = humanize if isinstance(humanize, dict) else {}
            realism = dict(ink_studio=body.get('ink_studio'), paragraph_indent=0,
                           hyphenation=False, natural_typos=False, _ink_sample=True,
                           _ink_compare=body.get('compare') is True,
                           _guide_step=guide_step,
                           layout_seed=int(number(body.get('layout_seed'), 1777, 0, 2**32-1)),
                           variant_cycle=int(number(body.get('variant_cycle'), 0, 0, 2**32-1)))
            # Only pass appearance fields, never the active document or its paragraph layout.
            effects = body.get('effects')
            if isinstance(effects, dict):
                for key in ('spacing_variation', 'line_waviness', 'line_curve_up_mm', 'line_curve_down_mm'):
                    realism[key] = number(effects.get(key), 0, 0, 1000)
            pages, lines = await asyncio.to_thread(
                engine.layout_text_pages, text, font_id, size, size*(1.4 if repeats>1 else 3.3), 190, 5000,
                3, size*2, 3, 3, False, [], humanize, realism, True)
            counts = {}
            tails = joins = last = 0
            before = []
            for line in lines:
                for run in line.get('glyph_ranges', []):
                    name = run.get('ink_font', font_id)
                    counts[name] = counts.get(name, 0)+1
                    if 'finish' in run and line['page']==0:
                        tails += run['finish'][0]
                        joins += run['finish'][1]
                        if 'original' in run:
                            before.extend(pages[0][last:run['ink_start']])
                            before.extend(run['original'])
                            last = run['stroke_end']
            if before:
                before.extend(pages[0][last:])
            return web.json_response(dict(success=True,strokes=pages[0],counts=counts,
                                         finish=dict(tails=tails,joins=joins),before_strokes=before or None,
                                         baselines=[line['y'] for line in lines if line['page']==0],
                                         missing=sorted({ch for line in lines for ch in line.get('missing_glyphs', [])})))
        except (KeyError,ValueError,TypeError) as exc:
            return web.json_response(dict(success=False,error=str(exc)),status=400)

    async def check(request):
        try:
            body=await request.json();payload=copy.deepcopy(body['payload']);payload['view_only']=True
            minimum=float(body.get('minimum',1.5));ratio=float(body.get('ratio',1.8))
            angle=float(body.get('sharp_angle',55))
            if not (.1<=minimum<=20 and 1.1<=ratio<=10 and 10<=angle<=90):
                raise ValueError('Проверьте высоту от 0,1 до 20 мм, отличие от 1,1 до 10 раз и угол от 10 до 90°.')
            class CompileRequest:
                async def json(self):return payload
            response=await backend.api_compile_document(CompileRequest());result=json.loads(response.text)
            if not result.get('success'):return web.json_response(result,status=400)
            return web.json_response(analyze(payload,result,minimum,ratio,angle))
        except (KeyError,ValueError,TypeError) as exc:return web.json_response(dict(success=False,error=str(exc)),status=400)
    app.router.add_post('/api/document/handwriting-check',check)
    app.router.add_post('/api/document/ink-sample',sample)
