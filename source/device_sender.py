"""Exclusive single-job adapters for local plotters. No retries or firmware changes."""
import asyncio
import ipaddress
import math
import re
import secrets
import threading
import time
import serial
import serial.tools.list_ports
import serial.urlhandler.protocol_socket  # also required by frozen builds
from aiohttp import web
from device_profiles import program
from pen_monitor import keep_awake

NETS=tuple(ipaddress.ip_network(cidr) for cidr in ('127.0.0.1/32','192.168.0.0/16','172.16.0.0/12','10.0.0.0/8'))
SPEEDS=(9600,19200,38400,57600,115200,230400,250000)


def tcp_endpoint(host,port):
    if not isinstance(host,str) or not re.fullmatch(r'[0-9.]{7,15}',host):
        raise ValueError('Укажите IPv4 в локальной сети.')
    ip=ipaddress.ip_address(host)
    if not any(ip in net for net in NETS) or host.endswith(('.0','.255')) and not ip.is_loopback:
        raise ValueError('Доступны только локальные адреса.')
    if type(port) is not int or (port not in (23,80) and not 1024<=port<=65535):
        raise ValueError('Проверьте номер порта.')
    return f'socket://{ip}:{port}'


def open_port(target):
    if target.get('type')=='tcp':
        endpoint=tcp_endpoint(target.get('host'),target.get('port'))
        return serial.serial_for_url(endpoint,timeout=.1,write_timeout=.5)
    port=target.get('device','')
    baud=target.get('baud')
    if (not isinstance(port,str) or not re.fullmatch(r'COM[1-9]\d{0,3}',port)
            or type(baud) is not int or baud not in SPEEDS
            or port not in {p.device for p in serial.tools.list_ports.comports()}):
        raise ValueError('Выберите доступный COM-порт и скорость.')
    serial_port=serial.Serial(port=None,baudrate=baud,timeout=.1,write_timeout=.5)
    serial_port.dtr=serial_port.rts=False
    serial_port.port=port
    serial_port.open()
    return serial_port


class Cancelled(Exception):pass


class Driver:
    def __init__(self, opener=open_port):
        self.open_port=opener
        self.lock=threading.RLock()
        self.stop_event=threading.Event()
        self.hold=threading.Event()
        self.port=None
        self.ready=False
        self.active=False
        self.phase='idle'
        self.job=None
        self.token=''
        self.sent=0
        self.failure=''
        self.reader=b''
        self.worker=None
        self.acknowledge=None

    def status(self):
        with self.lock:
            return dict(success=True,phase=self.phase,active=self.active,completed=self.sent,
                        count=len(self.job.commands) if self.job else 0,problem=self.failure,session=self.token)

    def start(self,job,target,callback=None,*,session=None):
        from device_profiles import MODES
        if job.mode not in MODES:
            raise ValueError('Этот профиль доступен только для экспорта в файл.')
        with self.lock:
            if self.active or self.worker and self.worker.is_alive():
                raise ValueError('Предыдущее задание ещё выполняется.')
            self.stop_event.clear()
            self.hold.clear()
            self.active=True
            self.phase='connecting'
            self.sent=0
            self.token=session or secrets.token_urlsafe(18)
            self.ready=False
            self.job=job
            self.acknowledge=callback
            self.failure=''
            self.reader=b''
            self.worker=threading.Thread(target=self.run,args=(target,),daemon=True)
            self.worker.start()
            return self.status()

    def cancel(self):
        self.stop_event.set()
        self.hold.clear()
        with self.lock:
            if not self.active:return
            self.phase='stopping'
            if self.port and self.ready:
                self.abort()
                self.ready=False

    def abort(self):
        # No return-to-origin or auto-unlock sequence after a cancellation.
        abort={'marlin':b'M112\n','ebb':b'ES,1\r','grbl':b'!\x18'}[self.job.protocol]
        try:
            if self.port.write(abort)!=len(abort):
                raise ValueError('Short write')
        except (OSError,ValueError):
            self.failure='Потеряна связь. Остановка контроллера не подтверждена.'

    def check(self):
        if self.stop_event.is_set():raise Cancelled()

    def send(self,data):
        with self.lock:
            self.check()
            if self.port.write(data)!=len(data):
                raise ValueError('Передана неполная команда.')

    def line(self,deadline):
        while time.monotonic()<deadline:
            self.check()
            if b'\n' in self.reader:
                data,self.reader=self.reader.split(b'\n',1)
                line=data.decode('ascii',errors='replace').strip()
                if not line:continue
                if self.ready and re.match(r'(?i)^(?:start(?:\s|$)|grbl(?:hal)?[\s_]|EBBv|FIRMWARE_NAME:)',line):
                    raise ValueError('Плата перезапустилась во время задания. Проверьте позицию пера.')
                if re.match(r'(?i)^(error|alarm|!!|!\s|resend|rs\s|unknown command|echo:unknown)',line):
                    raise ValueError('Контроллер отклонил команду. '+line[:150])
                return line
            self.reader+=self.port.read(max(1,min(2048,self.port.in_waiting)))
            if len(self.reader)>32768:
                raise ValueError('Неизвестный ответ устройства.')
        raise ValueError('Нет ответа контроллера. Проверьте плоттер.')

    def ack(self,command,timeout=40):
        self.send((command+self.job.terminator).encode('ascii'))
        end=time.monotonic()+timeout
        for _ in range(500):
            line=self.line(end)
            if re.match(r'(?i)^ok(?:\s|$)',line):return
            if line.startswith(('!','<Alarm','<Door','<Hold','<Sleep')):raise ValueError('Остановка контроллера.')
        raise ValueError('Контроллер не подтвердил команду.')

    def ebb_state(self):
        self.send(b'QG\r')
        value=self.line(time.monotonic()+1.5)
        if not re.fullmatch('[A-Fa-f0-9]{2}',value):
            raise ValueError('Нужен EBB с поддержкой QG и обычным форматом ответов.')
        s=int(value,16)
        if s & 0xE0:raise ValueError('EBB сообщает о концевике, потере питания или нажатой кнопке.')
        return not (s&15)

    def grbl_state(self,*,origin=False):
        self.send(b'?')
        end=time.monotonic()+1.8
        offset=None
        while True:
            s=self.line(end)
            if s.startswith('<'):
                if not re.fullmatch(r'<(Idle|Run)\|(?:WPos|MPos):[+\d.,-]+(?:\|[^<>]*)?>',s) or re.search(r'\|Pn:[^|>]*[XYZD]',s):
                    raise ValueError('Проверьте состояние и концевики GRBL.')
                if origin and s.startswith('<Idle|'):
                    report=dict(re.findall(r'\|(MPos|WPos|WCO):([^>|]+)',s))
                    def coords(key):
                        values=[float(v) for v in report[key].split(',')]
                        if len(values)!=3 or not all(map(math.isfinite,values)):
                            raise ValueError('Проверьте координаты GRBL.')
                        return values
                    if 'WCO' in report:offset=coords('WCO')
                    if 'WPos' in report:pos=coords('WPos')
                    elif offset is not None:pos=[a-b for a,b in zip(coords('MPos'),offset)]
                    else:
                        if time.monotonic()>=end:raise ValueError('Нет рабочих координат GRBL.')
                        time.sleep(.075)
                        self.send(b'?')
                        continue
                    ref=[0.,0.]
                    if self.job.mode=='grbl_z':ref.append(float(self.job.profile['up']))
                    if any(abs(a-b)>.05 for a,b in zip(pos,ref)):
                        raise ValueError('Поднимите перо и проверьте рабочий ноль XY и уровень подъёма Z.')
                return s.startswith('<Idle|')

    def sync(self,timeout=65):
        if self.job.protocol=='marlin':
            self.ack('M400',timeout)
        else:
            deadline=time.monotonic()+timeout
            while not (self.ebb_state() if self.job.protocol=='ebb' else self.grbl_state()):
                if time.monotonic()>=deadline:raise ValueError('Ожидание остановки истекло.')
                time.sleep(.075)

    def handshake(self):
        if self.job.protocol=='marlin':
            self.send(b'M115\n')
            deadline=time.monotonic()+5
            found=False
            for _ in range(200):
                l=self.line(deadline)
                if re.search(r'FIRMWARE_NAME:\s*Marlin\b',l,re.I):found=True
                if l.lower().startswith('ok') and found:
                    self.ack('M400',10)
                    self.ack('G21',3)
                    if self.job.mode=='marlin_z':
                        self.send(b'M114\n')
                        point=None
                        while True:
                            reply=self.line(deadline)
                            m=re.search(r'(?:^|\s)Z:\s*([-+]?\d+(?:\.\d+)?)(?:\s|$)',reply)
                            if m:point=float(m.group(1))
                            if re.match(r'(?i)^ok(?:\s|$)',reply):break
                        if point is None or abs(point-float(self.job.profile['up']))>.05:
                            raise ValueError('Проверьте координату Z поднятого пера на Marlin.')
                    return
            raise ValueError('Marlin не подтвердил версию.')
        if self.job.protocol=='ebb':
            self.send(b'V\r')
            response=self.line(time.monotonic()+2)
            if not re.search('EBB',response,re.I) or not self.ebb_state():
                raise ValueError('Проверьте модель и состояние EBB.')
            return
        if not self.grbl_state(origin=True):
            raise ValueError('Перед запуском дождитесь Idle.')

    def run(self,target):
        begin=time.monotonic()
        try:
            with keep_awake():
                self.check()
                self.port=self.open_port(target)
                self.check()
                self.handshake()
                with self.lock:
                    self.check()
                    self.ready=True
                    self.phase='printing'
                for i,command in enumerate(self.job.commands):
                    self.check()
                    if self.hold.is_set():
                        self.phase='pausing'
                        self.sync()
                        self.phase='paused'
                        while self.hold.is_set():
                            self.check()
                            self.stop_event.wait(.04)
                        self.phase='printing'
                    self.ack(command)
                    self.sent=i+1
                    if self.job.protocol=='ebb' and self.sent%48==0 and not self.ebb_state():
                        self.check()
                self.phase='finishing'
                self.sync()
                self.check()
                with self.lock:
                    self.check()
                    self.ready=False
                    self.phase='done'
                if self.acknowledge and not self.job.dry:
                    try:self.acknowledge(self.job,time.monotonic()-begin)
                    except (ValueError,OSError):pass
        except Cancelled:
            self.phase='cancelled'
        except Exception as exc:
            with self.lock:
                self.phase='failed'
                self.failure=str(exc)[:220]
                if self.ready:self.abort()
                self.ready=False
        finally:
            with self.lock:
                if self.port:
                    try:self.port.close()
                    except OSError:pass
                self.port=None
                self.ready=False
                self.active=False


def install(app,backend):
    driver=Driver()
    pending={}
    async def api(request):
        try:
            if request.method=='GET':return web.json_response(driver.status())
            data=await backend._machine_body(request)
            action=data.get('action')
            if action=='stop' and data.get('session') in pending:
                # The stop may overtake an in-flight start. Invalidate this exact plan.
                pending.pop(data['session'],None)
                return web.json_response(driver.status())
            if action=='preview':
                job=await asyncio.to_thread(program,data.get('strokes'),data.get('options'))
                token=secrets.token_urlsafe(20)
                pending.clear()
                pending[token]=(time.monotonic(),job)
                return web.json_response(dict(success=True,preview=token,count=len(job.commands),
                    bounds=job.bounds,protocol=job.protocol,strokes=job.strokes,dry=job.dry,
                    start=job.commands[:10],end=job.commands[-3:]))
            if action in ('file','start'):
                preview=pending.get(data.get('preview'))
                if not preview or time.monotonic()-preview[0]>300:
                    raise ValueError('Обновите команды перед использованием.')
                job=preview[1]
                if action=='file':
                    return web.Response(body=job.file().encode('ascii'),content_type='application/octet-stream')
                if job.mode=='marlin_e':
                    raise ValueError('Профиль Marlin E доступен только для экспорта в файл.')
                if getattr(backend,'disable_physical',False):
                    raise ValueError('В проверочном режиме подключение отключено.')
                if data.get('confirmed')!=job.mode or not isinstance(data.get('target'),dict):
                    raise ValueError('Подтвердите модель и рабочий ход.')
                if not job.dry and data.get('draw') is not True:
                    raise ValueError('Подтвердите опускание пера.')
                if (backend._machine_busy() is not None or backend.serial_engine.is_connected or
                    backend.job_session.phase=='running' or
                    backend.paper_skew.active or backend.sheet_limits_required()):
                    raise ValueError('Отключите основное устройство. Завершите печать и калибровку.')
                if job.mode in ('grbl_servo','grbl_valve') and data.get('pen_only') is not True:
                    raise ValueError('Нужен контроллер только с пером.')
                if job.mode=='grbl_z' and not job.dry:
                    raise ValueError('Для обычной печати GRBL по Z используйте основную панель.')
                async with backend._connection_lock:
                    if getattr(backend,'usb_recovery',None):backend.usb_recovery.stop()
                    pending.clear()
                    def account(job,elapsed):
                        ledger=getattr(backend.serial_engine,'account_direct',None)
                        if ledger:ledger(job.distance,job.strokes,elapsed)
                    result=driver.start(job,dict(data['target']),account,session=data['preview'])
                return web.json_response(result)
            if action in ('pause','resume','stop') and data.get('session')==driver.token and driver.active:
                if action=='stop':driver.cancel()
                elif action=='pause':driver.hold.set()
                else:driver.hold.clear()
                return web.json_response(driver.status())
            raise ValueError('Устаревшее состояние устройства.')
        except (ValueError,TypeError,KeyError,OverflowError,IndexError) as exc:
            return web.json_response(dict(success=False,error=str(exc)[:220]),status=400)
    async def shutdown(_):
        if driver.active:
            driver.cancel()
            await asyncio.to_thread(driver.worker.join,3)
    app.on_cleanup.append(shutdown)
    app.router.add_get('/api/device-profile',api)
    app.router.add_post('/api/device-profile',api)
    return driver

