"""Measure the actual planned moves in paper coordinates before starting the plotter."""
from collections import deque
import asyncio
import hashlib
import json
import math
import secrets
import time
from aiohttp import web
import plot_guard


def page_from_stats(stats):
    return {'size': [stats.get('print_width'), stats.get('print_height')],
            'origin': [stats.get('print_origin_x',0),stats.get('print_origin_y',0)]}


def _pair(values):
    if (not isinstance(values,(list,tuple)) or len(values)!=2
        or any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>4000 for v in values)):
        raise ValueError('Некорректная геометрия листа.')
    return values


def matrix(calibration):
    if calibration and calibration.active:
        if calibration.grid:
            return calibration.grid['matrix']
        r=math.radians(calibration.angle)
        return math.cos(r),math.sin(r),-math.sin(r),math.cos(r)
    return 1,0,0,1


class Footprint:
    """Inverse calibration maps a relative, rotated XY job back to the physical paper."""
    def __init__(self, sheet, calibration=None, frame=None, mode='check'):
        if not isinstance(sheet,dict):
            raise ValueError('Пересчитайте лист перед печатью.')
        self.size=_pair(sheet.get('size'))
        if min(self.size)<=0 or max(self.size)>2000:
            raise ValueError('Проверьте размер листа.')
        self.origin=_pair(sheet.get('origin'))
        self.shift=_pair(sheet.get('anchor',[0,0]))
        self.frame=frame or ((0,0),(1,1))
        self.a,self.b,self.c,self.d=matrix(calibration)
        self.det=self.a*self.d-self.b*self.c
        if not math.isfinite(self.det) or self.det<.01:
            raise ValueError('Недействительная матрица листа.')
        self.bounds=[math.inf,math.inf,-math.inf,-math.inf]
        self.work=[math.inf,math.inf,-math.inf,-math.inf]
        self.count=0
        self.mode=mode
        self.moves=[]
        self.first=None
        self.xy=list(self.frame[0])
        self.prev=None
        self.length=0.

    def sheet(self,x,y):
        (u,v),(sx,sy)=self.frame
        x=(x-u)*sx+self.shift[0]
        y=(y-v)*sy+self.shift[1]
        return (self.origin[0]+(x*self.d-y*self.c)/self.det,
                self.origin[1]+(y*self.a-x*self.b)/self.det)

    def xy_at(self,x,y):
        (u,v),(sx,sy)=self.frame
        x-=self.origin[0]
        y-=self.origin[1]
        return (u+sx*(self.a*x+self.c*y-self.shift[0]),
                v+sy*(self.b*x+self.d*y-self.shift[1]))

    def add(self,words,speed):
        if 'X' not in words and 'Y' not in words:return
        x=words.get('X',self.xy[0])
        y=words.get('Y',self.xy[1])
        self.length+=math.hypot(x-self.xy[0],y-self.xy[1])
        self.xy=[x,y]
        px,py=self.sheet(x,y)
        if self.first is None:self.first=[px,py]
        if self.mode=='travel':
            self.moves.append(f'G1 X{x:.3f} Y{y:.3f} F{min(2400,int(speed))}')
        self.count+=1
        # The final raised return goes to the origin and is not part of the drawing.
        if self.prev:self.include(*self.prev)
        self.prev=(px,py,x,y)

    def include(self,px,py,x,y):
        for box,a,b in ((self.bounds,px,py),(self.work,x,y)):
            box[0]=min(box[0],a)
            box[1]=min(box[1],b)
            box[2]=max(box[2],a)
            box[3]=max(box[3],b)

    def finish(self,*,enforce):
        if not self.count:
            raise ValueError('На листе нет перемещений XY.')
        if self.count==1 or math.dist(self.xy,self.frame[0])>.001:
            self.include(*self.prev)
        w,h=self.size
        x,y,r,b=self.bounds
        margins=[x,y,w-r,h-b]
        # Include the raised work zero in the check even when it lies outside the ink box.
        zero=self.sheet(*self.frame[0])
        edge=min(*margins,*zero,w-zero[0],h-zero[1])
        ok=edge>=-.002
        if enforce and not ok:
            raise ValueError(f'Траектория выходит за лист на {abs(edge):.2f} мм. Проверьте поля и точку нуля.')
        return dict(ok=ok,clearance=margins,extent=self.bounds,work=self.work,first=self.first,
                    origin=list(zero),size=self.size,positions=self.count,length=round(self.length,2),
                    corners=[self.xy_at(xx,yy) for xx,yy in ((x,y),(r,y),(r,b),(x,b))])

    def rehearsal(self,lines,up,feed):
        if self.mode not in ('frame','travel'):raise ValueError('Выберите режим пробы.')
        report=self.finish(enforce=True)
        marker=[line for line in lines if line.startswith('; PERO_SKEW ')]
        out=marker+['G21','G90','G94',f'G1 Z{up:.2f} F{min(2400,int(feed))}']
        if self.mode=='frame':
            corners=report['corners']
            for x,y in corners+corners[:1]:
                out.append(f'G1 X{x:.3f} Y{y:.3f} F1200')
        else:
            out.extend(self.moves)
        x,y=self.frame[0]
        out.append(f'G1 X{x:.3f} Y{y:.3f} F1200')
        return out


def inspect(lines,sheet,calibration,frame,profile,mode='check'):
    up,down,speed,limits,network=profile
    view=Footprint(sheet,calibration,frame,mode)
    plot_guard.validate(lines,up,down,network=network,limits=limits,observer=view)
    report=view.finish(enforce=mode!='preview')
    if mode in ('frame','travel'):
        dry=view.rehearsal(lines,up,speed)
        plot_guard.validate(dry,up,down,network=network,limits=limits)
        return report,dry
    return report,lines


def profile(engine):
    return (engine.pen_up_z,engine.pen_down_z,engine.pen_speed,
            getattr(engine,'travel_limits',None),getattr(engine,'network_transport',False))


def require_current_limits(engine):
    if getattr(engine,'travel_limits',None) and getattr(engine,'travel_stale',False):
        raise ValueError('Ноль изменился. Откройте «Контроллер» и заново измерьте доступный ход от нового нуля.')


def check_jog(engine, dx, dy):
    """Require a position from the just-received status before a bounded jog."""
    if not getattr(engine,'travel_limits',None) or not (dx or dy):
        return
    require_current_limits(engine)
    if (getattr(engine,'travel_next_zero',False) or not engine.last_work_position_time
            or engine.last_work_position_time!=engine.last_status_time or len(engine.wpos)<2
            or engine.state!='Idle' or getattr(engine,'pin_state','')):
        raise ValueError('Проверьте рабочий ноль, состояние Idle и границы хода.')
    x,y=engine.wpos[:2]
    xmin,ymin,xmax,ymax=engine.travel_limits
    if (not xmin<=x<=xmax or not ymin<=y<=ymax
            or not xmin<=x+round(dx,3)<=xmax or not ymin<=y+round(dy,3)<=ymax):
        raise ValueError('Шаг выйдет за доступный ход. Проверьте границы в настройках контроллера.')


def export_context(engine):
    """Keep local travel constraints consistent until a file is delivered."""
    require_current_limits(engine)
    return (getattr(engine,'coordinate_revision',None),
            tuple(getattr(engine,'travel_limits',None) or ()))


def stamp(rows,sheet,job,engine,calibration):
    data=[sheet,job,engine.stop_generation,engine.coordinate_revision,profile(engine),
          calibration.revision if calibration and calibration.active else None]
    digest=hashlib.sha256(json.dumps(data,sort_keys=True,allow_nan=False).encode())
    for line in rows:
        digest.update(line.encode('utf-8'))
        digest.update(b'\n')
    return digest.digest()


class Tickets:
    def __init__(self):
        self.items=deque(maxlen=6)

    def issue(self,key):
        token=secrets.token_urlsafe(24)
        self.items.append((token,key,time.monotonic()))
        return token

    def consume(self,token,key):
        for row in list(self.items):
            if row[0]==token:
                self.items.remove(row)
                if time.monotonic()-row[2]<120 and secrets.compare_digest(row[1],key):
                    return
                break
        raise ValueError('Проверка устарела. Проверьте лист ещё раз.')


def install(app,backend):
    tickets=Tickets()

    async def preflight(request):
        data=await backend._machine_body(request)
        busy=backend._machine_busy()
        if busy is not None:return busy
        rows=request.get('paper_gcode',data.get('gcode',[]))
        engine=backend.serial_engine
        job=backend.job_session.token()
        sheet=data.get('sheet')
        try:
            if data.get('print_session')!=job:raise ValueError('Обновите задание перед проверкой.')
            calibration=backend.paper_skew
            calibration.validate_start(data,'paper_gcode' in request)
            rev=engine.coordinate_revision
            require_current_limits(engine)
            params=profile(engine)
            report,_=await asyncio.to_thread(inspect,rows,sheet,calibration,request.get('paper_frame'),params,'preview')
            if (job!=backend.job_session.token() or rev!=engine.coordinate_revision
                    or params!=profile(engine) or not request['paper_bounds_unchanged']()):
                raise ValueError('Положение или параметры изменились. Проверьте лист ещё раз.')
            ready=bool((engine.virtual or not getattr(backend,'disable_physical',False)) and engine.is_connected
                       and not engine.is_streaming and engine.state in ('Idle','Sleep') and report['ok'])
            if ready:
                report['ticket']=tickets.issue(stamp(rows,sheet,job,engine,calibration))
            return web.json_response(dict(success=True,report=report,connected=engine.is_connected,
                                          ready=ready,virtual=engine.virtual,limited=bool(params[3]),up=params[0]))
        except (ValueError,TypeError,OverflowError,KeyError) as exc:
            return backend._machine_error(str(exc),400)
    app.router.add_post('/api/print-preflight',preflight)
    return tickets
