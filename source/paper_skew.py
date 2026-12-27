"""Volatile two-point paper orientation; capture never issues motion commands."""
import math
import time
import uuid
import asyncio
from aiohttp import web
import precision


def angle_between(first, second):
    dx, dy = second[0]-first[0], second[1]-first[1]
    if not all(math.isfinite(v) for v in (*first, *second)) or not 20 <= dx <= 1000:
        raise ValueError('Вторая точка должна быть правее первой минимум на 20 мм.')
    angle = math.degrees(math.atan2(dy, dx))
    if abs(angle) > 10:
        raise ValueError('Перекос больше 10°. Выровняйте лист и отметьте точки заново.')
    return angle


def rotate(strokes, degrees):
    a = math.radians(degrees); c, s = math.cos(a), math.sin(a)
    return [[[round(x*c-y*s, 6), round(x*s+y*c, 6)] for x, y in st] for st in strokes]


class Calibration:
    def __init__(self, engine):
        self.engine = engine
        self.last_jog = 0
        self.clear()

    def clear(self):
        self.first = None; self.second = None; self.angle = 0.; self.active = False
        self.grid = self.surface = None
        self.points = []
        self.revision = uuid.uuid4().hex

    def update(self, body):
        action = body.get('action')
        if action == 'clear':
            return self.clear()
        if action not in ('point','grid','surface','surface-clear','reset-grid'):
            return self.capture(action)
        if body.get('revision') != self.revision:
            raise ValueError('Калибровка изменилась. Откройте мастер заново.')
        if action == 'point':
            with self.engine._lock:
                pt = self.position()
            idx = body.get('index')
            if type(idx) is not int or not 0 <= idx <= min(4,len(self.points)):
                raise ValueError('Соблюдайте порядок точек.')
            self.points = self.points[:idx] + [pt]
            self.grid = self.first = self.second = None
            self.angle = 0.
        elif action == 'grid':
            self.grid = precision.measure(self.points, body['cols'], body['rows'], body['pitch'])
            self.angle = self.grid['angle']
        elif action == 'reset-grid':
            self.points = []
            self.grid = self.first = self.second = None
            self.angle = 0.
        elif action == 'surface':
            with self.engine._lock:
                self.position()
                profile = precision.surface(body)
                if profile['up'] != self.engine.pen_up_z or profile['down'] != self.engine.pen_down_z:
                    raise ValueError('Обновите высоты пера в редакторе.')
                self.surface = profile
        else:
            self.surface = None
        self.active = bool(self.grid or self.surface or self.second)
        self.revision = uuid.uuid4().hex

    def position(self):
        e = self.engine
        if not e.is_connected or e.is_streaming or e.releasing or e.state != 'Idle':
            raise ValueError('Подключите плоттер и дождитесь остановки (Idle).')
        if time.time()-e.last_work_position_time > 2 or e.last_work_position_time <= self.last_jog or len(e.wpos) < 3:
            raise ValueError('Нет свежих координат. Дождитесь ответа плоттера.')
        if not all(math.isfinite(v) for v in (*e.wpos, e.pen_up_z)) or abs(e.wpos[2]-e.pen_up_z) > .2:
            raise ValueError('Сначала поднимите ручку.')
        return list(e.wpos[:2])

    def capture(self, which):
        with self.engine._lock:
            point = self.position()
            if which == 'first':
                self.clear(); self.first = point
            elif which == 'second':
                if self.first is None: raise ValueError('Сначала отметьте первую точку.')
                angle = angle_between(self.first, point)
                self.second = point; self.angle = angle; self.active = True
                self.revision = uuid.uuid4().hex
            else: raise ValueError('Неизвестная точка.')

    def snapshot(self):
        return dict(success=True, first=self.first, second=self.second,
                    points=self.points, grid=self.grid, surface=self.surface,
                    angle=self.angle, active=self.active, revision=self.revision)

    def validate_start(self, body, bounded=False):
        if not isinstance(body, dict) or not isinstance(body.get('gcode', []), list):
            raise ValueError('Проверьте параметры задания.')
        lines = body.get('gcode') or []
        markers = [line.strip() for line in lines if isinstance(line, str) and line.startswith('; PERO_SKEW ')]
        if markers and markers != ['; PERO_SKEW '+self.revision]:
            raise ValueError('Калибровка изменилась. Пересчитайте лист перед печатью.')
        if self.active:
            if bounded:
                raise ValueError('Отключите привязку к углам перед калибровкой.')
            if body.get('alignment_test') is True:
                if self.surface or body.get('alignment_revision') != self.revision:
                    raise ValueError('Для пяти точек отключите карту высот и обновите расчёт.')
                return
            if not markers:
                raise ValueError('Обновите расчёт листа с текущей компенсацией перекоса.')


def install(app, backend):
    calibration = Calibration(backend.serial_engine)
    backend.paper_skew = calibration
    revision = backend.serial_engine.coordinate_revision

    def sync_coordinates():
        nonlocal revision
        engine = backend.serial_engine
        if revision != engine.coordinate_revision or not engine.is_connected:
            if calibration.active or calibration.first is not None or calibration.points:
                calibration.clear()
            revision = engine.coordinate_revision

    async def settings(request):
        try:
            if request.method == 'POST':
                body = await backend._machine_body(request)
                busy = backend._machine_busy()
                if busy is not None:
                    return busy
                sync_coordinates()
                calibration.update(body)
            return web.json_response(calibration.snapshot())
        except (ValueError, TypeError, KeyError, OverflowError) as e:
            return web.json_response(dict(success=False, error=str(e)), status=409)

    async def jog(request):
        try:
            body = await backend._machine_body(request)
            busy = backend._machine_busy()
            if busy is not None:
                return busy
            dx=float(body.get('dx',0));dy=float(body.get('dy',0))
            if not all(math.isfinite(v) and abs(v)<=10 for v in (dx,dy)) or not (bool(dx)^bool(dy)):
                raise ValueError('Выберите одну ось и шаг до 10 мм.')
            generation=backend.serial_engine.stop_generation
            def move():
                from print_origin import Controller
                from print_preflight import check_jog
                engine=backend.serial_engine
                with engine._lock:
                    if 'link' in body and body['link']!=engine.link_id:
                        raise ValueError('Подключение изменилось. Откройте калибровку заново.')
                    controller=Controller(engine,generation)
                    controller.status(check_limits=True)
                    calibration.position()
                    check_jog(engine,dx,dy)
                    controller.check()
                    try:
                        controller.command(f'$J=G21 G91 X{dx:.3f} Y{dy:.3f} F600'.encode('ascii'))
                        controller.check()
                    finally:
                        # Even an unacknowledged movement may have started.
                        engine.last_work_position_time = 0
                    calibration.last_jog=time.time()
            async with backend._connection_lock:
                await asyncio.to_thread(move)
            return web.json_response(dict(success=True))
        except (ValueError,TypeError,OverflowError,OSError) as e:
            return web.json_response(dict(success=False,error=str(e)),status=409)

    @web.middleware
    async def guard(request, handler):
        sync_coordinates()
        if request.method == 'POST':
            if request.path.startswith('/api/paper-skew'):
                origin=request.headers.get('Origin')
                if origin and origin != f'{request.scheme}://{request.host}':raise web.HTTPForbidden()
            if request.path == '/api/start-print':
                try:
                    body = await request.json()
                    sync_coordinates()
                    if isinstance(body,dict) and isinstance(body.get('paper_sample_id'),str):
                        sample = backend.paper_samples.get(body['paper_sample_id'])
                        if sample:
                            body = dict(body,gcode=sample['gcode'])
                    calibration.validate_start(body, 'paper_gcode' in request)
                except ValueError as e:
                    return web.json_response(dict(success=False,error=str(e)),status=409)
        response = await handler(request)
        sync_coordinates()
        return response

    app.middlewares.append(guard)
    app.router.add_get('/api/paper-skew', settings)
    app.router.add_post('/api/paper-skew', settings)
    app.router.add_post('/api/paper-skew/jog', jog)
