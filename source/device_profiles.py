"""Generate typed, bounded plotter programs from geometry only.

The native GRBL sender remains responsible for regular Z jobs. Other protocols
never consume imported command text. A device profile always starts with a pen
lift and carries its own local travel envelope and coordinate convention.
"""
from dataclasses import dataclass
import math
from sheet_export import finite

MODES=('grbl_z','grbl_servo','grbl_valve','marlin_z','marlin_servo','ebb')
EXPORT_ONLY=('marlin_e',)


@dataclass(frozen=True)
class Program:
    mode: str
    commands: tuple
    bounds: tuple
    strokes: int
    distance: float
    dry: bool
    limits: tuple
    profile: dict

    @property
    def protocol(self):
        return self.mode.split('_')[0]

    @property
    def terminator(self):
        return '\r' if self.protocol=='ebb' else '\n'

    def file(self):
        return self.terminator.join(self.commands)+self.terminator


def parameter(data,key,lo,hi,integer=False):
    n=finite(data.get(key),lo,hi)
    if integer and int(n)!=n:
        raise ValueError(f'Требуется целое значение {key}.')
    return int(n) if integer else float(n)


def program(strokes, opts):
    if not isinstance(opts,dict) or opts.get('mode') not in MODES+EXPORT_ONLY:
        raise ValueError('Выберите тип контроллера и подъёма.')
    mode=opts['mode']
    if (not isinstance(strokes,list) or not strokes or len(strokes)>80000
            or any(not isinstance(s,list) or not s for s in strokes)
            or sum(map(len,strokes))>550000):
        raise ValueError('Проверьте объём траекторий на странице.')
    if any(not isinstance(p,(tuple,list)) or len(p)!=2 or
           not all(type(v) in (float,int) and math.isfinite(v) and abs(v)<=2000 for v in p)
           for s in strokes for p in s):
        raise ValueError('Некорректные точки.')
    dry=opts.get('dry',True)
    if type(dry) is not bool:
        raise ValueError('Укажите режим пробы или печати.')
    is_ebb=mode=='ebb'
    marlin=mode.startswith('marlin')
    feed=parameter(opts,'feed',50,15000,True)
    travel=parameter(opts,'travel',50,15000,True)
    delay=parameter(opts,'wait',0,3000,True)
    xmin,ymin,xmax,ymax=(parameter(opts,key,-2000,2000) for key in ('xmin','ymin','xmax','ymax'))
    if not xmin<=0<=xmax or not ymin<=0<=ymax or xmin>=xmax or ymin>=ymax:
        raise ValueError('Границы хода должны охватывать ноль.')
    for key in ('swap_xy','flip_x','flip_y','first_point','corexy','return_home'):
        if key in opts and type(opts[key]) is not bool:
            raise ValueError('Проверьте направления движения.')
    xsign=-1 if opts.get('flip_x') is True else 1
    ysign=-1 if opts.get('flip_y') is True else 1
    ox,oy=strokes[0][0] if opts.get('first_point') else (0.,0.)
    def device_xy(px,py):
        x,y=px-ox,py-oy
        if opts.get('swap_xy'):x,y=y,x
        # A flip can turn an exact origin into -0.000 in a saved motion file.
        return (round(x*xsign,3) or 0.),(round(y*ysign,3) or 0.)
    lowx=lowy=highx=highy=0
    count=0
    for st in strokes:
        for x,y in st:
            a,b=device_xy(x,y)
            lowx,lowy=min(lowx,a),min(lowy,b)
            highx,highy=max(highx,a),max(highy,b)
            count+=1
    if lowx<xmin or lowy<ymin or highx>xmax or highy>ymax:
        raise ValueError(f'Выход за границы хода. Нужен X {lowx:g} … {highx:g}, Y {lowy:g} … {highy:g} мм.')
    if mode.endswith('_z'):
        up=parameter(opts,'up',-100,100)
        down=parameter(opts,'down',-100,100)
        vertical=parameter(opts,'vertical',10,6000,True)
        if not .1<=abs(down-up)<=20:
            raise ValueError('Проверьте ход пера по Z (0,1 до 20 мм).')
    if mode=='marlin_e':
        # A dedicated pen actuator, never an extruder. No automatic homing,
        # firmware override, temperature command or live send for this mode.
        if opts.get('e_pen_raised') is not True:
            raise ValueError('Подтвердите отдельный привод пера на оси E и верхнее положение.')
        e_drop=parameter(opts,'e_drop',-5,5)
        if not .1<=abs(e_drop)<=5:
            raise ValueError('Для опускания задайте ход E от 0,1 до 5 мм со знаком.')
        vertical=parameter(opts,'vertical',10,6000,True)
    if mode.endswith('_servo'):
        limit=180 if marlin else 1000
        high=parameter(opts,'high',0,limit,True)
        low=parameter(opts,'low',0,limit,True)
        if high==low or delay<25:
            raise ValueError('Разведите положения сервопривода и проверьте паузу.')
    if is_ebb:
        sx=parameter(opts,'sx',1,2000)
        sy=parameter(opts,'sy',1,2000)
        core=opts.get('corexy') is True
        if delay<25:raise ValueError('Проверьте время для подъёма EBB.')
    if mode=='grbl_valve' and delay<10:
        raise ValueError('Проверьте время электромагнита.')
    cmds=[] if is_ebb else (['G21','G90'] if marlin else ['G21','G90','G94'])
    prev=[0.,0.]
    last_steps=[0,0]
    distance=0.
    def add(c):
        if len(cmds)>750000:raise ValueError('Слишком много команд, разделите лист.')
        cmds.append(c)
    raised_e=True
    def pen(raised):
        nonlocal raised_e
        if is_ebb:
            add(f'SP,{int(raised)},{delay}')
            return
        if mode=='marlin_e':
            if raised_e==raised:return
            add(f'G1 E{(-e_drop if raised else e_drop):.3f} F{vertical}')
            raised_e=raised
        elif mode.endswith('_z'):
            target=up if raised else down
            if marlin:add('G90')
            add(f'G1 Z{target:.3f} F{vertical}')
            if marlin:add('G91')
        elif mode=='marlin_servo':
            add('M400')
            add(f'M280 P0 S{high if raised else low}')
        elif mode=='grbl_servo':
            add(f'M3 S{high if raised else low}')
        elif mode=='grbl_valve':
            add('M9' if raised else 'M8')
        if delay:add(f'G4 P{delay}' if marlin else f'G4 P{delay/1000:.3f}')
    def move(point,speed,writing):
        nonlocal distance,lowx,lowy,highx,highy
        x,y=device_xy(*point)
        dx,dy=x-prev[0],y-prev[1]
        length=math.hypot(dx,dy)
        if writing and not is_ebb:distance+=length
        if is_ebb:
            # Round absolute steps first to avoid cumulative drift on curved glyphs.
            u,v=round((x+y if core else x)*sx),round((x-y if core else y)*sy)
            du,dv=u-last_steps[0],v-last_steps[1]
            if du or dv:
                # Integer motor positions set the actual travel. This matters on CoreXY
                # with unequal steps/mm, where rounding X can also move the Y carriage.
                def carriage(a,b):
                    one,two=a/sx,b/sy
                    return ((one+two)*.5,(one-two)*.5) if core else (one,two)
                prior=carriage(*last_steps)
                length=math.dist(prior,carriage(u,v))
                duration=max(1,math.ceil(length*60000/speed),math.ceil(max(abs(du),abs(dv))/24))
                n=math.ceil(duration/500)
                if n>10000:raise ValueError('Слишком длинное движение.')
                for k in range(1,n+1):
                    a=round(k*du/n)-round((k-1)*du/n)
                    b=round(k*dv/n)-round((k-1)*dv/n)
                    dt=max(1,round(k*duration/n)-round((k-1)*duration/n))
                    if max(abs(a),abs(b))>25*dt:
                        raise ValueError('Слишком высокая частота шагов EBB.')
                    last_steps[0]+=a
                    last_steps[1]+=b
                    mx,my=carriage(*last_steps)
                    if not (xmin-1e-9<=mx<=xmax+1e-9 and ymin-1e-9<=my<=ymax+1e-9):
                        raise ValueError('Округление шагов EBB выводит ручку за границы хода. Проверьте запас от края и шаги на миллиметр.')
                    lowx,lowy=min(lowx,mx),min(lowy,my)
                    highx,highy=max(highx,mx),max(highy,my)
                    if writing:distance+=math.dist(prior,(mx,my))
                    prior=(mx,my)
                    add(f'SM,{dt},{a},{b}')
        elif marlin:
            # XY motions relative to the manually placed tip. Never write EEPROM or G92.
            if length:add(f'G1 X{dx:.3f} Y{dy:.3f} F{speed}')
        else:
            add(f'G1 X{x:.3f} Y{y:.3f} F{speed}')
        prev[:]=x,y
    if mode=='marlin_e':
        cmds.extend(('G91','M83'))
    pen(True)
    if mode=='marlin_servo':add('G91')
    for st in strokes:
        move(st[0],travel,False)
        if not dry:pen(False)
        for pt in st[1:]:
            move(pt,feed,not dry)
        if not dry:pen(True)
    if opts.get('return_home') is True:
        move((ox,oy),travel,False)
    if marlin:cmds.extend(('M400','G90'))
    if mode=='marlin_e':add('M82')
    if mode=='grbl_valve':add('M9')
    return Program(mode,tuple(cmds),(lowx,lowy,highx,highy),len(strokes),round(distance,3),
                   (dry is True),(xmin,ymin,xmax,ymax),dict(opts))



def preset(options):
    """Persist only bounded mechanical settings. Omit transport and start/return choices."""
    if not isinstance(options,dict) or options.get('mode') not in MODES+EXPORT_ONLY:
        raise ValueError('Укажите модель контроллера.')
    mode=options['mode']
    keep={'mode','feed','travel','wait','xmin','xmax','ymin','ymax','flip_x','flip_y','swap_xy'}
    if mode=='ebb':keep.update(('corexy','sx','sy'))
    if mode.endswith('_servo'):keep.update(('high','low'))
    if mode.endswith('_z'):keep.update(('up','down','vertical'))
    if mode=='marlin_e':keep.update(('e_drop','vertical'))
    clean={key:options[key] for key in keep if key in options}
    # Validate settings, but never store a physical placement confirmation.
    program([[[0,0]]],dict(clean,dry=True,e_pen_raised=True))
    return clean


def install_presets(app,backend):
    import json
    from pathlib import Path
    from aiohttp import web
    from document_tools import atomic
    from studio_settings import name
    path=Path(backend.AUTOSAVE_FILE).parent/'device-presets.json'

    def read():
        try:items=json.loads(path.read_bytes())
        except FileNotFoundError:return {}
        if not isinstance(items,dict) or len(items)>50:raise ValueError('Проверьте наборы устройств.')
        return {name(k):preset(options) for k,options in items.items()}

    async def library(request):
        try:
            if request.method=='GET':
                return web.json_response(dict(success=True,items=read()))
            if not request.content_length or request.content_length>16384:
                raise ValueError('Слишком большой набор.')
            data=await request.json()
            if not isinstance(data,dict):raise ValueError('Проверьте набор.')
            title=name(data.get('name'))
            items=read()
            if data.get('action')=='save':
                if any(k.casefold()==title.casefold() for k in items):
                    raise ValueError('Такое имя уже существует. Выберите другое.')
                if len(items)>=50:raise ValueError('Сохранено 50 профилей.')
                items[title]=preset(data.get('options'))
            elif data.get('action')=='remove' and title in items and data.get('confirmed') is True:
                del items[title]
            else:raise ValueError('Выберите профиль.')
            atomic(path,items)
            return web.json_response(dict(success=True,items=items))
        except (ValueError,TypeError,KeyError,OSError,RecursionError,OverflowError) as error:
            return web.json_response(dict(success=False,error=str(error)[:160]),status=400)
    app.router.add_get('/api/device-presets',library)
    app.router.add_post('/api/device-presets',library)

