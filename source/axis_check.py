"""Small, deliberate local jogs for checking the sign and travel of each axis."""
import math
import time
from aiohttp import web
from print_origin import Controller


def snapshot(engine):
    fresh=(engine.is_connected and not engine.network_transport and engine.state=='Idle'
           and not engine.pin_state and not engine.is_streaming and not engine.releasing
           and time.time()-engine.last_work_position_time<=1.5 and len(engine.wpos)==3
           and all(math.isfinite(v) for v in engine.wpos))
    return dict(success=True,connected=engine.is_connected,virtual=engine.virtual,port=engine.port_name,link=engine.link_id,
                ready=bool(fresh),state=engine.state,revision=engine.coordinate_revision,
                generation=engine.stop_generation,position=engine.wpos[:] if fresh else None,
                up=engine.pen_up_z,down=engine.pen_down_z,network=engine.network_transport,
                limits=engine.travel_limits,travel_stale=engine.travel_stale,travel_next_zero=engine.travel_next_zero)


def step(engine,body):
    data=snapshot(engine)
    axis=body.get('axis')
    delta=body.get('step')
    if (axis not in ('X','Y','Z') or type(delta) not in (int,float)
        or abs(delta) not in ((.1,.2) if axis=='Z' else (.1,1,5,10))
        or body.get('confirmed') is not True):
        raise ValueError('Подтвердите один допустимый шаг оси.')
    if (not data['ready'] or not data['link']
            or any(data[k]!=body.get(k) for k in ('link','revision','generation','port','up','down','virtual'))
            or body.get('position')!=data['position']):
        raise ValueError('Положение изменилось. Проверьте координаты перед шагом.')
    controller=Controller(engine,data['generation'])
    if controller.status(check_limits=True)!='Idle' or engine.pin_state or not snapshot(engine)['ready']:
        raise ValueError('Проверьте входы контроллера и состояние Idle.')
    if math.dist(engine.wpos,data['position'])>.015 or engine.coordinate_revision!=data['revision']:
        raise ValueError('Положение изменилось. Проверьте рабочий ноль.')
    x,y,z=engine.wpos
    if axis=='Z':
        if not min(data['up'],data['down'])-.001<=z+delta<=max(data['up'],data['down'])+.001:
            raise ValueError('Шаг за пределами установленного хода пера.')
    else:
        if abs(z-data['up'])>.03:raise ValueError('Перед шагом XY полностью поднимите ручку.')
        if engine.travel_limits and (engine.travel_stale or engine.travel_next_zero):
            raise ValueError('Сначала уточните границы хода от рабочего нуля в настройках контроллера.')
        if engine.travel_limits:
            xmin,ymin,xmax,ymax=engine.travel_limits
            if not (xmin<=x+(delta if axis=='X' else 0)<=xmax and ymin<=y+(delta if axis=='Y' else 0)<=ymax):
                raise ValueError('Шаг выйдет за доступный ход.')
    controller.check()
    offset={'d'+axis.lower():delta}
    return engine.jog(**offset,feed=60 if axis=='Z' else 600)


def install(app,backend):
    async def api(request):
        engine=backend.serial_engine
        if request.method=='GET':
            return web.json_response(snapshot(engine))
        data=await backend._machine_body(request)
        if ((getattr(backend,'disable_physical',False) and not engine.virtual) or engine.network_transport):
            return backend._machine_error('Нужен локальный порт или симулятор.')
        def move():
            try:return step(engine,data)
            except (ValueError,TypeError,OSError) as exc:
                engine.manual_error=str(exc)
                return False
        return await backend._manual_action(move)
    app.router.add_get('/api/axis-check',api)
    app.router.add_post('/api/axis-check',api)
