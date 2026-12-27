"""GRBL tools for the connected device. There is no persistent auto-connect switch."""
import asyncio
import hashlib
from datetime import datetime
import math
from pathlib import Path
import re
import secrets
import time
from aiohttp import web
import serial.tools.list_ports


def trim_feed(engine,session,token,step):
    if type(step) is not int or step not in (-10,0,10):
        raise ValueError('Выберите один шаг или возврат к 100%.')
    with engine._lock:
        if (not session.valid(token) or not engine.is_streaming or engine._job_cancelled.is_set()
                or engine.releasing or not engine.serial_port or not engine.is_connected
                or engine.state not in ('Idle','Run','Hold:0','Hold:1') or engine.bridge_transport):
            raise ValueError('Скорость доступна во время текущей печати GRBL.')
        current=engine.feed_override
        if current is None or time.monotonic()-engine.override_time>=10:
            raise ValueError('Дождитесь отчёта GRBL с полем Ov.')
        if engine.override_pending is not None and step:
            raise ValueError('Ожидается подтверждение платы.')
        value=current+step if step else 100
        if not 50<=value<=150:
            raise ValueError('Скорость можно менять от 50% до 150%.')
        if engine.serial_port.write({-10:b'\x92',10:b'\x91',0:b'\x90'}[step])!=1:
            raise OSError('Контроллер не принял изменение подачи.')
        engine.override_pending=value
        engine.feed_touched=True
        return value


def read_config(engine):
    if (engine.state!='Idle' or engine.is_streaming or engine.releasing or not engine.is_connected
            or engine.network_transport or time.time()-engine.last_status_time>3):
        raise ValueError('Подключите свободный локальный контроллер GRBL и дождитесь Idle.')
    response=engine.send_command('$$')
    rows=response.strip().splitlines()
    if not rows or rows[-1]!='ok':
        raise ValueError('Контроллер не подтвердил чтение настроек.')
    values={}
    for line in rows[:-1]:
        if line.startswith('<') and line.endswith('>'):continue
        match=re.fullmatch(r'\$(\d{1,4})=(-?\d{1,10}(?:\.\d{1,10})?)',line)
        if not match or match[1] in values:raise ValueError('Получен неизвестный формат настроек.')
        values[match[1]]=match[2]
    if not values:raise ValueError('Пустой ответ на запрос настроек GRBL.')
    return values


def set_config(engine,data,folder):
    """Only numeric path-planning parameters. No homing, pins, limits or startup."""
    key=data.get('key')
    value=data.get('value')
    if (key not in ('11','12') or type(value) not in (int,float) or not math.isfinite(value)
            or not .001<=value<=.05 or round(value,3)!=value or data.get('confirmed') is not True):
        raise ValueError('Подтвердите значение от 0,001 до 0,050 мм с шагом 0,001 мм.')
    if engine.pin_state:raise ValueError('Проверьте входы контроллера.')
    revision=engine.stop_generation
    saved=read_config(engine)
    if (data.get('port')!=engine.port_name or data.get('previous')!=saved or key not in saved
            or not {'0','1','10','11','12','13','20','21','22','100','101'}.issubset(saved)):
        raise ValueError('Изменились параметры платы. Обновите список.')
    if float(saved[key])==value:raise ValueError('Значение уже установлено.')
    folder.mkdir(parents=True,exist_ok=True)
    name='GRBL-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(3)+'.txt'
    with (folder/name).open('x',encoding='ascii') as f:
        f.writelines('$'+k+'='+v+'\n' for k,v in saved.items())
    if (engine.stop_generation!=revision or engine.state!='Idle' or engine.releasing
            or engine.pin_state or engine.is_streaming):
        raise ValueError('Изменение отменено.')
    response=engine.send_command('$'+key+f'={value:.3f}')
    if not response.strip().endswith('ok'):raise ValueError('Нет подтверждения записи. Копия '+name)
    check=read_config(engine)
    if float(check.get(key,'-1'))!=value:
        raise ValueError('Значение на плате не совпадает. Копия '+name)
    return check,name


def identity(p):
    # A chipset model or a COM number cannot identify an individual plotter.
    number=(getattr(p,'serial_number',None) or '').strip()
    if (not number.strip('0') or getattr(p,'vid',None) is None or getattr(p,'pid',None) is None):
        return None
    return (p.vid,p.pid,number,getattr(p,'interface',None))


def device_fingerprint(port):
    """Keep only an opaque identifier, and only for uniquely identifiable USB devices."""
    try:
        devices = list(serial.tools.list_ports.comports())
        matches = [identity(p) for p in devices if p.device.upper() == port.upper()]
        if len(matches) == 1 and matches[0] and sum(identity(p) == matches[0] for p in devices) == 1:
            return hashlib.sha256(repr(matches[0]).encode('utf-8')).hexdigest()
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None


class USBRecovery:
    def __init__(self,backend,ports=serial.tools.list_ports.comports):
        self.backend=backend
        self.ports=ports
        self.task=None
        self.phase='off'
        self.error=''

    def stop(self):
        if self.task and not self.task.done() and self.phase!='checking':self.task.cancel()
        self.task=None
        self.phase='off'
        self.error=''

    def arm(self):
        engine=self.backend.serial_engine
        if (not engine.is_connected or engine.network_transport or getattr(engine,'virtual',False) or engine.state!='Idle'
                or engine.is_streaming or engine._job_cancelled.is_set() or engine.releasing):
            raise ValueError('Сначала подключите свободный USB-порт вручную.')
        devices=list(self.ports())
        matches=[identity(p) for p in devices if p.device==engine.port_name]
        if len(matches)!=1 or not matches[0] or sum(identity(p)==matches[0] for p in devices)!=1:
            raise ValueError('Нет уникального серийного номера. Подключайте этот порт вручную.')
        self.stop()
        self.phase='armed'
        self.task=asyncio.create_task(self.watch(matches[0],engine.baud_rate))

    async def watch(self,wanted,baud):
        engine=self.backend.serial_engine
        try:
            while engine.is_connected:await asyncio.sleep(.8)
            # One recovery attempt only. Never resume, jog, re-zero or clear an alarm.
            self.phase='waiting'
            deadline=time.monotonic()+90
            while time.monotonic()<deadline:
                await asyncio.sleep(1.)
                if engine.is_connected or self.backend._machine_busy() is not None:
                    self.phase='off'
                    return
                devices=await asyncio.to_thread(lambda:list(self.ports()))
                candidates=[p for p in devices if identity(p)==wanted]
                if not candidates:continue
                if len(candidates)!=1:break
                async with self.backend._connection_lock:
                    if engine.is_connected or engine.is_streaming or engine.releasing:break
                    engine.disconnect()
                    limits=engine.travel_limits
                    self.phase='checking'
                    ok=await asyncio.to_thread(engine.connect,candidates[0].device,baud,silent=True,probe_only=True)
                    if self.phase!='checking':
                        if ok:engine.disconnect()
                        return
                    self.phase='restored' if ok else 'manual'
                    if ok:engine.travel_limits=limits
                    else:self.error=engine.last_error
                    return
            self.phase='manual'
        except (OSError,ValueError,TypeError) as exc:
            self.phase='manual'
            self.error=str(exc)[:160]


def limits_from(data):
    coords=data.get('limits')
    if coords is None:return None
    if (not isinstance(coords,list) or len(coords)!=4
            or any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>2000 for v in coords)
            or not coords[0]<=0<=coords[2] or not coords[1]<=0<=coords[3]
            or min(coords[2]-coords[0],coords[3]-coords[1])<1):
        raise ValueError('Укажите границы хода в мм относительно рабочего нуля.')
    return tuple(coords)


def install(app,backend):
    recovery=USBRecovery(backend)
    folder=Path(backend.AUTOSAVE_FILE).parent/'grbl-backups'

    async def handle(request):
        engine=backend.serial_engine
        if request.method=='GET':
            return web.json_response(dict(success=True,usb=recovery.phase,message=recovery.error,
                limits=engine.travel_limits,travel_stale=engine.travel_stale,travel_next_zero=engine.travel_next_zero,
                revision=engine.coordinate_revision,phase=backend.job_session.phase,
                connected=engine.is_connected,port=engine.port_name))
        data=await backend._machine_body(request)
        kind=data.get('action')
        if getattr(backend,'disable_physical',False) and not (getattr(engine,'virtual',False) and kind in ('limits','read','feed')):
            return backend._machine_error('В проверочном режиме связь с платой отключена.')
        try:
            if kind=='feed':
                percent=await asyncio.to_thread(trim_feed,engine,backend.job_session,
                    data.get('print_session'),data.get('step'))
                return web.json_response(dict(success=True,pending=percent))
            busy=backend._machine_busy()
            if busy is not None:return busy
            if kind=='usb':
                if data.get('enabled') is True:recovery.arm()
                else:recovery.stop()
                return web.json_response(dict(success=True,usb=recovery.phase))
            fresh_start=backend.job_session.phase=='cancelled' and not engine.network_transport
            if kind=='limits' and engine.is_connected and (engine.state=='Idle' or (fresh_start and engine.state=='Sleep')):
                if 'revision' in data and data['revision']!=engine.coordinate_revision:
                    raise ValueError('Начало координат изменилось. Повторите замер.')
                limits=limits_from(data)
                if limits and fresh_start and data.get('at_next_zero') is not True:
                    raise ValueError('Для старта после остановки измерьте ход от нового положения ручки.')
                if limits and engine.travel_stale and data.get('revision')!=engine.coordinate_revision:
                    raise ValueError('Отсчёт изменился. Уточните границы хода.')
                engine.travel_limits=limits
                engine.travel_stale=False
                engine.travel_next_zero=bool(limits and fresh_start)
                return web.json_response(dict(success=True,limits=engine.travel_limits,travel_next_zero=engine.travel_next_zero))
            if kind not in ('read','set'):
                raise ValueError('Подключите свободный контроллер.')
            extra={}
            def command():
                try:
                    if kind=='read':extra['values']=read_config(engine)
                    else:extra['values'],extra['backup']=set_config(engine,data,folder)
                    extra['port']=engine.port_name
                    return True
                except (ValueError,OSError) as exc:
                    engine.manual_error=str(exc)
                    return False
            return await backend._manual_action(command,extra=extra)
        except (TypeError,ValueError,OSError,OverflowError) as exc:
            return backend._machine_error(str(exc)[:250],400)
    async def cleanup(_):
        task=recovery.task
        recovery.stop()
        if task:await asyncio.gather(task,return_exceptions=True)
    app.on_cleanup.append(cleanup)
    app.router.add_get('/api/controller-studio',handle)
    app.router.add_post('/api/controller-studio',handle)
    return recovery
