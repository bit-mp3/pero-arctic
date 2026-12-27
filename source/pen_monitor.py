"""Local pen statistics, Windows print power request and measured GRBL Z round-trip."""
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import threading
import time
from aiohttp import web


@contextmanager
def keep_awake():
    # The request is local to this stream thread, including restoration on stop/error.
    restore = None
    if os.name == 'nt':
        try:
            import ctypes
            method = ctypes.windll.kernel32.SetThreadExecutionState
            method.argtypes = [ctypes.c_uint32]
            method.restype = ctypes.c_uint32
            previous = method(0x80000001)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
            if previous:
                restore = lambda: method(previous | 0x80000000)
        except (AttributeError, OSError):
            pass
    try:
        yield
    finally:
        if restore:
            try:
                restore()
            except OSError:
                pass


_AXIS = re.compile(r'([XYZ])\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+))')


def estimate(queue, accepted):
    x = y = mm = 0.
    z = up = None
    lifts = 0
    writing = False
    for i, line in enumerate(queue):
        if i >= accepted:
            break
        if not line.startswith(('G1 ', 'G0 ')):
            continue
        coords = {k:float(v) for k,v in _AXIS.findall(line)}
        if not coords or any(not math.isfinite(n) or abs(n)>10000 for n in coords.values()):
            continue
        nz = coords.get('Z',z)
        if 'X' not in coords and 'Y' not in coords and nz is not None:
            if up is None:
                up = nz
            elif abs(nz-up)>abs(z-up)+.0001:
                writing = True
            elif abs(nz-up)<abs(z-up)-.0001:
                if writing:
                    lifts += 1
                writing = False
        nx,ny = coords.get('X',x),coords.get('Y',y)
        if writing:
            mm += math.hypot(nx-x,ny-y)
        x,y,z = nx,ny,nz
    return round(mm,3), lifts


class Ledger:
    """Only totals. No document text, coordinates, serial numbers or port names."""
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        try:
            self.data = json.loads(self.path.read_text(encoding='utf-8'))
            if (not isinstance(self.data,dict) or not isinstance(self.data.get('pens'),dict)
                    or not isinstance(self.data.get('selected'),str)):
                raise ValueError()
        except (OSError,ValueError):
            self.data = dict(pens={},selected='1')

    def save(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.data,ensure_ascii=False),encoding='utf-8')
        os.replace(tmp,self.path)

    def update(self, action, name):
        with self.lock:
            if action=='select':
                if not isinstance(name,str) or not 1<=len(name.strip())<=48 or not name.isprintable():
                    raise ValueError('Укажите название ручки до 48 знаков.')
                name=name.strip()
                if name not in self.data['pens'] and len(self.data['pens'])>=100:
                    raise ValueError('Достигнут предел 100 ручек.')
                self.data['selected']=name
                self.data['pens'].setdefault(name,{})
            elif action=='reset':
                self.data['pens'][self.data['selected']]={}
            elif action!='read':
                raise ValueError('Неизвестная операция.')
            if action!='read':
                self.save()
            return dict(success=True,**self.data)

    def record(self, queue, accepted, elapsed, complete):
        if not accepted:
            return
        mm, lifts = estimate(queue,accepted)
        self.add(mm,lifts,elapsed,complete)

    def add(self,mm,lifts,elapsed,complete=True):
        with self.lock:
            pen = self.data['pens'].setdefault(self.data['selected'],{})
            for k,n in dict(mm=mm,lifts=lifts,seconds=round(elapsed,1),jobs=int(complete),partial=int(not complete)).items():
                pen[k] = round(pen.get(k,0)+n,3)
            self.save()


def measure(engine, up, down, feed, controller=None):
    """Time one down/up cycle, without XY, zeroing, automatic unlocking or retries."""
    from print_origin import Controller
    if (not all(math.isfinite(z) for z in (up,down,feed)) or abs(up-engine.pen_up_z)>.001
            or abs(down-engine.pen_down_z)>.001 or not .1<=abs(down-up)<=10
            or not -5<=min(up,down)<=max(up,down)<=20 or not 50<=feed<=min(600,engine.pen_speed)):
        raise ValueError('Проверьте Z вверх и вниз, скорость и ход пера.')
    c = controller or Controller(engine,engine.stop_generation)
    def check():
        t = time.time()
        state = c.status(check_limits=True)
        if (state not in ('Idle','Run') or engine.last_work_position_time < t
                or any(pin in engine.pin_state for pin in 'XYZD')
                or len(engine.wpos)<3 or not all(math.isfinite(x) for x in engine.wpos[:3])):
            raise ValueError('Нет свежей рабочей позиции или сработала блокировка.')
        return state
    if check()!='Idle' or abs(engine.wpos[2]-up)>.05:
        raise ValueError('Поднимите перо и дождитесь Idle.')
    result={}
    for name,target in (('down',down),('up',up)):
        start=time.monotonic()
        c.command(f'G21 G90 G94 G1 Z{target:.3f} F{feed:.0f}'.encode('ascii'))
        while time.monotonic()-start < 3+abs(down-up)*60/feed:
            if check()=='Idle' and abs(engine.wpos[2]-target)<=.05:
                break
            time.sleep(.025)
        else:
            raise ValueError('Контроллер не подтвердил высоту. Проверьте положение пера.')
        result[name]=round((time.monotonic()-start)*1000)
        engine.is_pen_down=name=='down'
    return result


def install(app, backend):
    ledger = Ledger(Path(backend.AUTOSAVE_FILE).with_name('pen_counts.json'))
    backend.serial_engine.account_pen = ledger.record
    backend.serial_engine.account_direct = ledger.add

    async def usage(request):
        try:
            data = await request.json() if request.method=='POST' else {}
            if not isinstance(data,dict):
                raise ValueError('Проверьте ручку.')
            if request.method=='POST' and (backend.serial_engine.is_streaming or
                getattr(getattr(backend,'device_driver',None),'active',False) or
                getattr(getattr(backend,'plot_bridge',None),'active',False)):
                raise ValueError('Дождитесь окончания печати.')
            return web.json_response(ledger.update(data.get('action','read'),data.get('name')))
        except (OSError,TypeError,ValueError) as exc:
            return web.json_response(dict(success=False,error=str(exc)),status=400)

    async def timing(request):
        data = await backend._machine_body(request)
        if not isinstance(data,dict) or data.get('confirmed') is not True:
            return backend._machine_error('Подтвердите пробу пера на черновике.',400)
        extra={}
        engine=backend.serial_engine
        def probe():
            try:
                extra['timing']=measure(engine,float(data['up']),float(data['down']),float(data['feed']))
                return True
            except (TypeError,KeyError,ValueError,OSError) as exc:
                engine.manual_error=str(exc)
                return False
        return await backend._manual_action(probe,extra=extra)

    app.router.add_get('/api/pen-counts',usage)
    app.router.add_post('/api/pen-counts',usage)
    app.router.add_post('/api/lift-time',timing)

