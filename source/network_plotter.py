"""Optional GRBL TCP and one-shot, loopback-only pen bridge for an SSH tunnel."""
import asyncio
import math
import re
import secrets
import select
import socket
import threading
import time
from aiohttp import web
import serial
from device_sender import open_port,tcp_endpoint
from pen_monitor import keep_awake
from sheet_export import finite


def check_origin(report,engine):
    """Network connections never implicitly reset, unlock, move or change a work offset."""
    if (not re.fullmatch(r'<Idle\|(?:WPos|MPos):[+\d.,-]+(?:\|[^<>]*)?>',report)
            or re.search(r'\|Pn:[^|>]*[XYZD]',report)):
        raise ValueError('Нужен статус GRBL Idle без блокировки.')
    fields = [field for field in report[1:-1].split('|') if field.startswith(('WPos:','MPos:','WCO:'))]
    if (sum(field.startswith(('MPos:','WPos:')) for field in fields)!=1
            or sum(field.startswith('WCO:') for field in fields)>1):
        raise ValueError('Неоднозначный отчёт о координатах GRBL.')
    for field in fields:
        coords = field.partition(':')[2].split(',')
        if len(coords)!=3 or not all(re.fullmatch(r'[+-]?\d+(?:\.\d+)?',c) and math.isfinite(float(c)) for c in coords):
            raise ValueError('Некорректный отчёт о координатах GRBL.')
    if ('|WPos:' not in report and engine.wco is None):
        return False
    expected=(0,0,float(engine.pen_up_z))
    if (len(engine.wpos)!=3 or time.time()-engine.last_work_position_time>1
            or any(not math.isfinite(a) or abs(a-b)>.05 for a,b in zip(engine.wpos,expected))):
        raise ValueError('Перед подключением установите рабочий ноль XY и поднимите ручку в заданное положение Z.')
    return True


def connect(network):
    url=tcp_endpoint(network.get('host'),network.get('port'))
    code=network.get('code','')
    if code and (network['host']!='127.0.0.1' or not re.fullmatch('[0-9]{12}',code)):
        raise ValueError('Подключайте мост через локальный SSH-туннель, код из 12 цифр.')
    port=serial.serial_for_url(url,timeout=.18,write_timeout=.5)
    try:
        if code:
            port.write(('ARCTIC/1 '+code+'\n').encode('ascii'))
            port.timeout=5
            result=port.read_until(b'\n',64)
            if result!=b'READY\n':raise ValueError('Мост не подтвердил подключение.')
            port.timeout=.18
        return port
    except Exception:
        port.close()
        raise


class Envelope:
    """Only absolute, millimetre pen jobs. No $ writes, homing, jog or spindle."""
    def __init__(self,box):
        self.x0,self.y0,self.x1,self.y1=tuple(finite(box.get(k),-2000,2000)
                                             for k in ('xmin','ymin','xmax','ymax'))
        self.up=finite(box.get('up'),-100,100)
        self.down=finite(box.get('down'),-100,100)
        self.speed=finite(box.get('speed'),10,15000)
        if (not self.x0<=0<=self.x1 or not self.y0<=0<=self.y1 or self.x0>=self.x1
                or self.y0>=self.y1 or not .1<=abs(self.down-self.up)<=20):
            raise ValueError('Проверьте границы листа и пера.')
        self.begin=set()
        self.lifted=False
        self.feed=False

    def command(self,row):
        if not 0<len(row)<=96 or not row.isascii():
            raise ValueError('Недопустимая команда моста.')
        if row in ('G21','G90','G94'):
            self.begin.add(row)
            return
        if row in ('$$','$I','$G','$#'):
            return
        if row.startswith('G4 ') and re.fullmatch(r'G4 P\d(?:\.\d{1,4})?',row) and float(row[4:])<=3:
            return
        if not row.startswith('G1 ') or len(self.begin)!=3:
            raise ValueError('Для моста допустима только печать GRBL в мм от заданного нуля.')
        args={}
        for word in row.split()[1:]:
            if not re.fullmatch(r'[XYZF]-?\d{1,6}(?:\.\d{1,5})?',word) or word[0] in args:
                raise ValueError('Проверьте перемещение.')
            args[word[0]]=float(word[1:])
        if 'F' in args:
            finite(args['F'],1,self.speed)
            self.feed=True
        if not self.feed or not {'X','Y','Z'}.intersection(args):
            raise ValueError('Проверьте скорость и координаты.')
        if 'X' in args:finite(args['X'],self.x0,self.x1)
        if 'Y' in args:finite(args['Y'],self.y0,self.y1)
        if 'Z' in args:finite(args['Z'],min(self.up,self.down),max(self.up,self.down))
        if not self.lifted:
            if 'X' in args or 'Y' in args or args.get('Z')!=self.up:
                raise ValueError('Первая команда должна поднять перо на известный Z.')
            self.lifted=True


class Bridge:
    def __init__(self,opener=open_port):
        self.guard=threading.RLock()
        self.off=threading.Event()
        self.active=False
        self.worker=None
        self.state='idle'
        self.code=''
        self.error=''
        self.opener=opener
        self.count=0
        self.number=None

    def info(self,reveal=False):
        with self.guard:
            info=dict(success=True,active=self.active,phase=self.state,problem=self.error,count=self.count,port=self.number)
            if reveal:info['code']=self.code
            return info

    def start(self,target,box,port):
        if type(port) is not int or not 1024<=port<=65535:
            raise ValueError('Укажите локальный порт от 1024 до 65535.')
        envelope=Envelope(box)
        if target.get('type')!='usb':
            raise ValueError('Для моста нужен локальный COM-порт.')
        with self.guard:
            if self.active or self.worker and self.worker.is_alive():
                raise ValueError('Мост уже запущен.')
            listener=socket.socket()
            try:
                listener.bind(('127.0.0.1',port))
                listener.listen(1)
                listener.settimeout(.2)
            except Exception:
                listener.close()
                raise
            self.number=port;self.active=True;self.state='waiting'
            self.code=f'{secrets.randbelow(10**12):012d}'
            self.error='';self.count=0;self.off.clear()
            self.worker=threading.Thread(target=self.serve,args=(listener,target,envelope),daemon=True)
            self.worker.start()
            return self.info(reveal=True)

    def stop(self):
        self.off.set()

    def pair(self,conn):
        conn.settimeout(.2)
        buf=b'';end=time.monotonic()+3
        while len(buf)<32 and time.monotonic()<end and not self.off.is_set():
            try:part=conn.recv(32-len(buf))
            except socket.timeout:continue
            if not part:return False
            buf+=part
            if b'\n' in buf:
                return secrets.compare_digest(buf,('ARCTIC/1 '+self.code+'\n').encode('ascii'))
        return False

    def serve(self,listener,target,box):
        try:
            with listener:
                expiry=time.monotonic()+300
                failures=0
                while not self.off.is_set() and time.monotonic()<expiry and failures<4:
                    try:conn,_=listener.accept()
                    except socket.timeout:continue
                    with conn:
                        if not self.pair(conn):
                            failures+=1
                            continue
                        self.code=''
                        listener.close()
                        self.state='connecting'
                        if self.off.is_set():return
                        with self.opener(target) as device,keep_awake():
                            self.relay(conn,device,box)
                        break
                self.state='closed'
        except (OSError,ValueError,TypeError) as exc:
            self.state='failed';self.error=str(exc)[:200]
        finally:
            self.code=''
            self.active=False
            if self.off.is_set() and not self.error:self.state='closed'

    def relay(self,conn,device,box):
        # Check for Idle and the previously set, raised work zero before remote motion.
        device.reset_input_buffer()
        end=time.monotonic()+3
        offset=None
        while time.monotonic()<end and not self.off.is_set():
            device.write(b'?')
            response=device.readline().decode('ascii','replace').strip()
            if response.startswith('<'):
                if not response.startswith('<Idle|') or re.search(r'\|Pn:[^|>]*[XYZD]',response):
                    raise ValueError('Мост ожидает свободный контроллер без блокировки.')
                values=dict(re.findall(r'\|(MPos|WPos|WCO):([-+.\d,]+)',response))
                def axes(key):
                    coords=[float(v) for v in values[key].split(',')]
                    if len(coords)!=3 or not all(map(math.isfinite,coords)):raise ValueError('Проверьте координаты GRBL.')
                    return coords
                if 'WCO' in values:offset=axes('WCO')
                if 'WPos' in values:pos=axes('WPos')
                elif 'MPos' in values and offset is not None:pos=[a-b for a,b in zip(axes('MPos'),offset)]
                else:continue
                if any(abs(a-b)>.05 for a,b in zip(pos,(0,0,box.up))):
                    raise ValueError('До подключения поставьте поднятую ручку в рабочий ноль XY.')
                break
        else:
            raise ValueError('Не удалось проверить рабочие координаты GRBL.')
        conn.sendall(b'READY\n')
        buffer=bytearray()
        last=time.monotonic()
        self.state='connected'
        moving=False
        pending=0
        outstanding=0
        ack_sizes=[]
        response_buffer=bytearray()
        held=False
        confirm_idle=False
        def send(data):
            if device.write(data)!=len(data):raise ValueError('Команда передана не полностью.')
        try:
            while not self.off.is_set():
                if time.monotonic()-last>8:raise ValueError('Нет связи с отправителем.')
                if select.select([conn],[],[],.005)[0]:
                    data=conn.recv(4096)
                    if not data:break
                    last=time.monotonic()
                    for byte in data:
                        if self.off.is_set():return
                        if byte in (33,63,126,24):
                            if byte==24:
                                send(b'!\x18');moving=False;return
                            if byte==126 and not held:raise ValueError('Нет приостановленного задания.')
                            if byte!=63:held=byte==33
                            elif moving and not pending:confirm_idle=True
                            send(bytes([byte]))
                            continue
                        if byte in (13,10):
                            if buffer:
                                row=buffer.decode('ascii')
                                box.command(row)
                                if self.off.is_set():return
                                if outstanding+len(buffer)+1>127:raise ValueError('Переполнение очереди GRBL.')
                                if row.startswith('G1 '):moving=True;confirm_idle=False
                                outstanding+=len(buffer)+1
                                ack_sizes.append(len(buffer)+1)
                                pending+=1
                                send(bytes(buffer)+b'\n')
                                buffer.clear();self.count+=1
                        elif 32<=byte<127 and len(buffer)<96:
                            buffer.append(byte)
                        else:
                            raise ValueError('Недопустимый формат данных.')
                if device.in_waiting:
                    response_buffer.extend(device.read(min(8192,device.in_waiting)))
                    if len(response_buffer)>32768:raise ValueError('Слишком длинный ответ GRBL.')
                    while b'\n' in response_buffer:
                        chunk,_,response_buffer=response_buffer.partition(b'\n')
                        line=bytes(chunk).strip()
                        if re.match(br'(?i)^(?:error|alarm|grbl|start\b|<(?:alarm|door|sleep)|\[MSG:Check (?:Limits|Door))',line):
                            raise ValueError('Ошибка или перезапуск контроллера. Сеанс завершён.')
                        if line==b'ok':
                            if not pending:raise ValueError('Лишнее подтверждение GRBL.')
                            pending-=1
                            outstanding-=ack_sizes.pop(0)
                        elif confirm_idle and not pending and line.startswith(b'<Idle|'):
                            moving=False
                        conn.sendall(bytes(chunk)+b'\n')
        finally:
            if moving:send(b'!\x18')


def install(app,backend):
    bridge=Bridge()
    async def api(request):
        if request.method=='GET':return web.json_response(bridge.info())
        data=await backend._machine_body(request)
        action=data.get('action')
        if action=='stop':
            bridge.stop()
            return web.json_response(bridge.info())
        if getattr(backend,'disable_physical',False):
            return backend._machine_error('В проверочном режиме связь с оборудованием отключена.')
        busy=backend._machine_busy()
        if busy is not None:return busy
        if backend.serial_engine.is_connected:
            return backend._machine_error('Закончите локальное задание и отключите COM-порт.')
        if data.get('confirmed') is not True:
            return backend._machine_error('Подтвердите параметры подключения.')
        try:
            async with backend._connection_lock:
                if getattr(backend,'usb_recovery',None):backend.usb_recovery.stop()
                if action=='listen' and not backend.sheet_limits_required() and not backend.paper_skew.active:
                    if not isinstance(data.get('target'),dict) or not isinstance(data.get('limits'),dict):
                        raise ValueError('Проверьте параметры моста.')
                    return web.json_response(bridge.start(data['target'],data['limits'],data.get('port')))
                if action=='connect':
                    if backend.serial_engine._job_cancelled.is_set() and data.get('new_origin') is not True:
                        raise ValueError('Проверьте ноль и подтвердите новое подключение после остановки.')
                    target={k:data.get(k) for k in ('host','port','code')}
                    endpoint=tcp_endpoint(target['host'],target['port'])
                    ok=await asyncio.to_thread(backend.serial_engine.connect,endpoint,network=target)
                    engine=backend.serial_engine
                    return web.json_response(dict(success=ok,status=engine.get_status(),error=engine.last_error))
                raise ValueError('Проверьте границы и режим работы.')
        except (OSError,TypeError,ValueError) as exc:
            return backend._machine_error(str(exc)[:220],400)
    async def cleanup(_):
        if bridge.active:
            bridge.stop()
            await asyncio.to_thread(bridge.worker.join,2)
    app.on_cleanup.append(cleanup)
    app.router.add_get('/api/network-plotter',api)
    app.router.add_post('/api/network-plotter',api)
    return bridge

