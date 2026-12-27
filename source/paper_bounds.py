import math
import re
import time
from aiohttp import web


def paper_geometry(first, second, margin):
    size=[abs(second[i]-first[i])-2*margin for i in (0,1)]
    direction=[1 if second[i]>first[i] else -1 for i in (0,1)]
    if min(size)<10:raise ValueError('Область листа слишком мала')
    origin = [first[i] + direction[i] * margin for i in (0, 1)]
    return size, (origin, direction)


def transform(lines, first, second, margin):
    size, (_, direction) = paper_geometry(first, second, margin)
    result=["G21", "G90"]
    for number,line in enumerate(lines,1):
        code=re.sub(r'\([^)]*\)','',str(line)).split(';')[0].strip().upper()
        if not code:continue
        tokens=re.findall(r'([A-Z])\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+))',code)
        if re.sub(r'([A-Z])\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+))','',code).strip():
            raise ValueError('Неподдерживаемый G-code: повторите компиляцию документа')
        values={k:float(v) for k,v in tokens}
        if len(values)!=len(tokens) or any(k not in 'GXYZFP' for k in values) or not all(math.isfinite(v) for v in values.values()):
            raise ValueError('Неподдерживаемая команда для режима границ листа')
        if values.get('G') not in (0,1,4,21,90,94):
            raise ValueError('Границы листа поддерживают только абсолютный G-code в миллиметрах')
        if any(k in values for k in 'XY') and values['G'] not in (0,1):
            raise ValueError('Неподдерживаемое перемещение')
        for i,axis in enumerate('XY'):
            if axis in values:
                pos=values[axis]
                if not -.001<=pos<=size[i]+.001:
                    raise ValueError(f'Печать отменена: строка {number}, {axis}={pos:.2f} мм выходит за лист ({size[i]:.2f} мм). Примените размер листа и проверьте поворот.')
                values[axis]=first[i]+direction[i]*(margin+max(0,min(size[i],pos)))
        result.append(' '.join(k+(f'{values[k]:.3f}' if k in 'XYZ' else f'{values[k]:g}') for k,_ in tokens))
    return result


def install(app,backend):
    state={'first':None,'second':None,'margin':2.0,'active':False,'required':False,'reason':'Границы ещё не заданы'}
    backend.sheet_limits_required=lambda: bool(state['required'])
    invalidated_by_stop = False
    engine=backend.serial_engine
    revision = engine.coordinate_revision
    generation = engine.stop_generation
    def position():
        if not engine.is_connected or engine.is_streaming or engine.releasing or engine.state!='Idle':
            raise ValueError('Подключите плоттер и дождитесь Idle')
        if time.time()-engine.last_work_position_time>2:
            raise ValueError('Нет свежих рабочих координат. Дождитесь ответа GRBL с WPos или MPos + WCO')
        if len(engine.wpos)<3 or not all(math.isfinite(v) for v in engine.wpos):
            raise ValueError('Некорректные координаты плоттера')
        if not math.isfinite(engine.pen_up_z) or abs(engine.wpos[2]-engine.pen_up_z)>.2:
            raise ValueError('Сначала поднимите ручку кнопкой «Поднять»')
        return engine.wpos[:2]
    def clear(reason):
        state.update(active=False,first=None,second=None,reason=reason)
        if not engine.is_streaming:
            engine.preview_bounds_frame = None

    def sync_coordinates():
        nonlocal revision, generation, invalidated_by_stop
        # A request can be refused before it touches the machine. Only a
        # changed frame, a real Stop or a lost connection invalidates points.
        if generation != engine.stop_generation:
            invalidated_by_stop = state['required']
            clear('После остановки отметьте углы заново')
        elif (state['active'] or state['first']) and (
                revision != engine.coordinate_revision or not engine.is_connected):
            invalidated_by_stop = False
            clear('Рабочие координаты изменились. Отметьте углы заново')
        revision = engine.coordinate_revision
        generation = engine.stop_generation

    async def settings(request):
        nonlocal invalidated_by_stop
        try:
            if request.method=='POST':
                body = await request.json()
                if not isinstance(body, dict):
                    raise ValueError('Проверьте параметры границ листа.')
                busy = backend._machine_busy()
                if busy is not None:
                    return busy
                sync_coordinates()
                action = body.get('action')
                if action=='first':
                    p=position();state.update(first=p,second=None,active=False,required=True,reason='Теперь отметьте противоположный угол')
                    invalidated_by_stop = False
                elif action=='second':
                    p=position()
                    if not state['first']:raise ValueError('Сначала отметьте начало листа')
                    margin=float(body.get('margin',2))
                    if not math.isfinite(margin) or not 0<=margin<=20:raise ValueError('Запас от края: от 0 до 20 мм')
                    transform(['G21','G90'],state['first'],p,margin)
                    state.update(second=p,margin=margin,active=True,reason='Границы включены')
                elif action=='clear':
                    clear('Границы отключены');state['required']=False
                    invalidated_by_stop = False
                else:
                    raise ValueError('Неизвестная настройка границ листа.')
            size=[round(abs(state['second'][i]-state['first'][i])-2*state['margin'],2) for i in (0,1)] if state['second'] else None
            return web.json_response({**state,'size':size})
        except (ValueError,TypeError,OverflowError) as exc:return web.json_response({'success':False,'error':str(exc)},status=400)
    @web.middleware
    async def guard(request,handler):
        nonlocal invalidated_by_stop
        sync_coordinates()
        if request.method=='POST':
            if request.path=='/api/paper-bounds':
                origin=request.headers.get('Origin')
                if origin and origin!=f'{request.scheme}://{request.host}':raise web.HTTPForbidden()
            check_job = request.path in ('/api/start-print','/api/print-preflight')
            if check_job:
                body = await backend._machine_body(request)
                busy = backend._machine_busy()
                if busy is not None:
                    return busy
                sync_coordinates()
                before = dict(state)
                request['paper_bounds_unchanged'] = lambda: state == before
            if check_job and state['required'] and not state['active']:
                session = backend.job_session
                relative_restart = isinstance(body, dict) and (
                    body.get('new_origin') is True
                )
                if (not invalidated_by_stop or not relative_restart or session.phase != 'cancelled'
                        or body.get('print_session') != session.token()):
                    return web.json_response({'success':False,'error':'Сначала заново отметьте оба угла листа или явно отключите ограничение'},status=409)
                # The explicitly chosen origin replaces a calibration invalidated by Stop.
                request['replace_paper_bounds'] = True
            if check_job and state['active']:
                try:
                    if not isinstance(body.get('gcode'), list) or not body['gcode']:
                        raise ValueError('Подготовьте команды для листа.')
                    position()
                    request['paper_gcode']=transform(body.get('gcode',[]),state['first'],state['second'],state['margin'])
                    _, request['paper_frame'] = paper_geometry(state['first'], state['second'], state['margin'])
                except ValueError as exc:return web.json_response({'success':False,'error':str(exc)},status=400)
        response = await handler(request)
        sync_coordinates()
        if request.get('replace_paper_bounds') and request.get('print_started') and invalidated_by_stop:
            state.update(required=False, reason='Начало задано по текущему положению ручки')
            invalidated_by_stop = False
        return response
    app.middlewares.append(guard)
    app.router.add_get('/api/paper-bounds',settings)
    app.router.add_post('/api/paper-bounds',settings)
