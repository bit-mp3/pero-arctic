"""Bounded pen trials. The standard sample print path owns all machine I/O."""
import json
import math
import time
import uuid
from pathlib import Path

from aiohttp import web
from paper_profiles import Store


def number(obj, key, low, high, units=10):
    v = obj.get(key) if isinstance(obj, dict) else None
    if (type(v) not in (int, float) or not low <= v <= high
            or not math.isclose(v * units, round(v * units), abs_tol=1e-8, rel_tol=0)):
        raise ValueError('Invalid setting / Проверьте параметр ' + key)
    return round(v * units) / units


def validate(machine):
    up = number(machine, 'pen_up_z', -5, 20)
    down = number(machine, 'pen_down_z', 0, 25)
    if up == down:
        raise ValueError('Z Up = Z Down')
    return dict(pen_up_z=up, pen_down_z=down,
                feed_rate=number(machine, 'feed_rate', 500, 15000, 1/500),
                travel_speed=number(machine, 'travel_speed', 1000, 15000, 1/500))


def build(data):
    m = validate(data.get('machine'))
    up, down, feed = m['pen_up_z'], m['pen_down_z'], m['feed_rate']
    kind = data.get('kind')
    levels, strokes, moves = [], [], []
    across,step=False,None
    xy = (0, 0)
    lift = f'G1 Z{up:.1f} F500'
    lines = ['G21', 'G90', 'G94', lift]
    draw = travel = 0.

    def mark(path, z=down, speed=min(feed, 1200), via=None):
        nonlocal xy, draw, travel
        for pt in ([via] if via else []) + path[:1]:
            travel += math.dist(xy, pt)
            moves.append(pt)
            lines.append(f'G1 X{pt[0]} Y{pt[1]} F{min(m["travel_speed"], 1200):.0f}')
            xy = pt
        lines.append(f'G1 Z{z:.1f} F500')
        for pt in path[1:]:
            draw += math.dist(xy, pt)
            lines.append(f'G1 X{pt[0]} Y{pt[1]} F{speed:.0f}')
            xy = pt
        strokes.append(path)
        lines.append(lift)

    if kind == 'contact':
        start = number(data, 'start', 0, 25)
        end = number(data, 'end', 0, 25)
        sign = 1 if down > up else -1
        if not 0 < (start-up)*sign < (end-up)*sign <= (down-up)*sign:
            raise ValueError('Z Up → Z1 → Z2 → Z Down')
        across=data.get('across',False)
        if type(across) is not bool:raise ValueError('Проверьте ориентацию пробы.')
        step=number(data,'step',.1,.3) if 'step' in data else .1
        span=round(abs(end-start)*10)
        stride=round(step*10)
        count=(span+stride-1)//stride+1
        if count>(12 if across else 11):
            raise ValueError('Уменьшите диапазон Z или увеличьте шаг. / Reduce the Z span or increase the step.')
        levels = [round(start + min(span,i*stride)*sign/10, 1) for i in range(count)]
        for i, z in enumerate(levels):
            if across:
                x=2+i*3.5
                mark([(x,2),(x,8),(x+1,9)],z=z)
            else:
                y = 2 + i*4
                mark([(2, y), (19, y), (21, y+1), (23, y-1), (25, y)], z=z)
    elif kind == 'trace':
        # A first dot, connected loops, a wave and three short lifts stress pen contact.
        # No movement beyond the current profile, no overshoot or hidden delay.
        mark([(2.,3.),(2.15,3.)])
        def curve(fn,steps):
            return [tuple(round(v,3) for v in fn(i/steps)) for i in range(steps+1)]
        mark(curve(lambda t:(4+27*t+1.4*math.cos(8*math.pi*t),5+2.6*math.sin(8*math.pi*t)),128))
        mark(curve(lambda t:(2+31*t,12+2*math.sin(6*math.pi*t)),90))
        for i in range(3):
            start=2+i*11
            mark([(start,19),(start+1,17),(start+3,22),(start+5,17),(start+7,19)])
    elif kind == 'speed':
        if feed < 1000:
            raise ValueError('Speed test / Проба скорости ≥ 1000 mm/min')
        levels = sorted({max(500, round(feed*i/2500)*500) for i in range(1, 6)})
        for i, rate in enumerate(levels):
            y = i*6+3
            mark([(2, y), (13, y), (15, y-2), (17, y+2), (19, y-2),
                  (21, y+2), (23, y), (36, y)], speed=rate)
    elif kind == 'backlash':
        # Two collinear half-strokes approached from opposite directions.
        # A visible step indicates an alignment issue; no firmware compensation.
        for i in range(4):
            x = 5 + i*8
            mark([(x, 2), (x, 7)], via=(x-3, 2))
            mark([(x, 7), (x, 12)], via=(x+3, 7))
            y = 18 + i*7
            mark([(9, y), (17, y)], via=(9, y-3))
            mark([(17, y), (25, y)], via=(17, y+3))
    else:
        raise ValueError('Unknown test / Выберите пробу')
    points = moves + [p for st in strokes for p in st]
    width, height = (max(p[k] for p in points) + 2 for k in (0, 1))
    assert 0 < width <= 45 and 0 < height <= 45
    return dict(kind=kind, machine=m, gcode=lines, print_strokes=strokes, levels=levels,
                across=across, step=step,
                stats=dict(print_width=width, print_height=height, stroke_count=len(strokes),
                           draw_length_mm=round(draw, 1), travel_length_mm=round(travel, 1),
                           total_lines=len(lines), estimated_str='...'))


def check_start(backend, row, data):
    e = backend.serial_engine
    if (data.get('confirm_pen_trial') is not True or data.get('partial')
            or data.get('alignment_test') or data.get('prepared_job_id')
            or backend.paper_skew.active):
        raise ValueError('Confirm a separate trial / Подтвердите отдельную пробу без коррекции')
    if (not e.is_connected or e.is_streaming or e.releasing or e.state != 'Idle'
            or row['revision'] != e.coordinate_revision or row['epoch'] != e.stop_generation):
        raise ValueError('Wait for Idle and refresh / Дождитесь Idle и обновите пробу')
    m = row['machine']
    if (time.time() - e.last_work_position_time > 2 or len(e.wpos) < 3
            or not math.isclose(e.wpos[2], m['pen_up_z'], abs_tol=.05)
            or e.pen_up_z != m['pen_up_z'] or e.pen_down_z != m['pen_down_z']):
        raise ValueError('Raise the pen and refresh / Поднимите ручку и обновите пробу')


def install(app, backend):
    store = Store(Path(backend.AUTOSAVE_FILE).with_name('pen_profiles.json'))

    async def api(request):
        origin = request.headers.get('Origin')
        if origin and origin != f'{request.scheme}://{request.host}':
            raise web.HTTPForbidden()
        try:
            data = await request.json() if request.method == 'POST' else {}
            if not isinstance(data, dict):
                raise ValueError('Invalid request')
            if data.get('action') == 'preview':
                trial = build(data)
                e = backend.serial_engine
                key = uuid.uuid4().hex
                cache = backend.paper_samples
                while len(cache) >= 12:
                    cache.pop(next(iter(cache)))
                cache[key] = dict(trial, created=time.monotonic(), pen_trial=True,
                                  revision=e.coordinate_revision, epoch=e.stop_generation)
                return web.json_response(dict(trial, success=True, sample_id=key))
            rows = json.loads(store.path.read_text(encoding='utf-8')) if store.path.exists() else {}
            if not isinstance(rows, dict) or len(rows) > 100:
                raise ValueError('Invalid profiles')
            profiles = {name: validate(values) for name, values in rows.items()}
            if request.method == 'POST':
                name = data.get('name')
                if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
                    raise ValueError('Name / Название · 1-60')
                name = name.strip()
                if data.get('action') == 'save' and (name in profiles or len(profiles) < 100):
                    if name in profiles and data.get('replace') is not True:
                        raise ValueError('Already exists / Название занято')
                    profiles[name] = validate(data.get('machine'))
                elif data.get('action') == 'delete' and name in profiles:
                    del profiles[name]
                else:
                    raise ValueError('Check profiles / Проверьте профили (до 100)')
                store.save(profiles)
            return web.json_response(dict(success=True, profiles=profiles))
        except (ValueError, TypeError, OSError, OverflowError) as err:
            msg = str(err) if not isinstance(err, OSError) else 'File error / Ошибка записи профилей'
            return web.json_response(dict(success=False, error=msg), status=400)

    @web.middleware
    async def guard(request, handler):
        if request.method == 'POST' and request.path == '/api/start-print':
            try:
                data = await request.json()
                key = data.get('paper_sample_id') if isinstance(data, dict) else None
                row = backend.paper_samples.get(key) if isinstance(key, str) else None
                if row and row.get('pen_trial'):
                    check_start(backend, row, data)
            except ValueError as err:
                return web.json_response(dict(success=False, error=str(err)), status=409)
        return await handler(request)

    app.middlewares.append(guard)
    app.router.add_get('/api/pen-trials', api)
    app.router.add_post('/api/pen-trials', api)
