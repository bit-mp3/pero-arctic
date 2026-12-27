"""GRBL origin and motor release operations that do not command axis movement."""
import math
import re
import time


class Controller:
    """Used under the serial lock so polling cannot consume acknowledgements."""

    def __init__(self, engine, generation):
        self.engine = engine
        self.generation = generation
        self.port = engine.serial_port
        self.waking = False
        self.stopping = False
        self.before_job = False

    def check(self):
        engine = self.engine
        if self.generation != engine.stop_generation:
            raise ValueError('Операция отменена аварийным стопом')
        if (not engine.is_connected or not self.port or engine.serial_port is not self.port
                or not self.port.is_open or engine.is_streaming):
            raise ValueError('Плоттер отключён или занят')
        if engine._stream_thread and engine._stream_thread.is_alive():
            raise ValueError('Контроллер ещё завершает остановку. Повторите запуск.')

    def exchange(self, command, pattern, *, allow_alarm=False):
        self.check()
        deadline = time.monotonic() + 1.2
        while self.port.in_waiting:
            self.check()
            if time.monotonic() >= deadline:
                raise ValueError('Не удалось отделить новый ответ от старых сообщений GRBL.')
            line=self.engine.read_report()
            if self.before_job:check_start_line(self.engine,line)
            self.check_recovery_reply(line, allow_stop_alarm=self.waking or self.stopping)
        self.check()
        self.port.write(command)
        received = ''
        deadline = time.monotonic() + 1.2
        while time.monotonic() < deadline:
            self.check()
            if self.port.in_waiting:
                line=self.engine.read_report()
                if self.before_job:check_start_line(self.engine,line)
                received += line + '\n'
                if len(received) > 32768:
                    raise ValueError('Превышен размер ответа GRBL.')
                if self.waking or self.stopping:
                    self.check_recovery_reply(received, allow_stop_alarm=True)
                error_pattern = r'(?im)^error:' if allow_alarm or self.waking or self.stopping else r'(?im)^(?:error:|ALARM:)'
                if re.search(error_pattern, received):
                    raise ValueError('Контроллер отклонил команду: ' + received.strip()[:160])
                if re.search(pattern, received) and not self.port.in_waiting:
                    return received
            else:
                time.sleep(.005)
        raise ValueError('Контроллер не подтвердил команду')

    def status(self, *, check_limits=False, allow_stop_alarm=False):
        reply = self.exchange(b'?', r'<[^<>]+>', allow_alarm=True)
        if check_limits:
            self.check_recovery_reply(reply, allow_stop_alarm=allow_stop_alarm)
        report = re.findall(r'<[^<>]+>', reply)[-1]
        self.latest_report = report
        self.engine._parse_status_report(report)
        pins = re.search(r'\|Pn:([^|>]+)', report)
        active = ''.join(pin for pin in 'XYZD' if pins and pin in pins.group(1))
        state = report[1:].split('|', 1)[0]
        xy_ready = state in ('Idle', 'Sleep')
        if check_limits and active and not (xy_ready and set(active) <= {'X', 'Y'}):
            raise ValueError(f'Активен вход {active}. Отведите каретку от концевика или проверьте блокировку.')
        return state

    def check_recovery_reply(self, reply, *, allow_stop_alarm=False):
        # GRBL deliberately enters alarm lock after waking from $SLP.
        # A buffered reset-while-moving report can still arrive from our stop.
        alarms = re.findall(r'(?im)^ALARM:(\d+)', reply)
        if allow_stop_alarm:
            alarms = [code for code in alarms if code != '3']
        if alarms:
            if self.waking:
                # The last status was Sleep, but the wake reply already says
                # Alarm. Surface it before the next status poll.
                self.engine.state = 'Alarm'
                self.engine.invalidate_coordinates()
            self.engine.last_error = '\n'.join('ALARM:' + code for code in alarms)
            raise ValueError('Контроллер сообщил аппаратную ошибку при пробуждении: ' + ', '.join(alarms))
        protection = re.search(r'\[MSG:(?:Check Limits|Check Door)[^\]]*\]', reply, re.I)
        if protection:
            self.engine.last_error = protection.group()
            raise ValueError('Контроллер сообщает о сработавшей аппаратной защите.')

    def command(self, data):
        return self.exchange(data + b'\n', r'(?m)^ok\r?$')

    def wait_for(self, states, *, timeout=1.5):
        deadline = time.monotonic() + timeout
        while True:
            state = self.status()
            if state in states:
                return state
            if time.monotonic() >= deadline:
                raise ValueError('Контроллер ещё не остановился: ' + state)
            time.sleep(.04)


def release_motors(engine, generation):
    previous = engine._stream_thread
    if previous and previous.is_alive():
        previous.join(timeout=.6)
    with engine._lock:
        controller = Controller(engine, generation)
        controller.stopping = True
        controller.check_recovery_reply(engine.last_error, allow_stop_alarm=True)
        if engine.alarm_before_stop:
            raise ValueError('Контроллер уже сообщал об аварии до остановки. Проверьте плоттер.')
        state = controller.wait_for({'Alarm', 'Idle', 'Sleep'})
        if state == 'Sleep':
            controller.check()
            engine.released_port = engine.port_name
            engine.released_id = engine.board_id
            return
        if state == 'Idle':
            # GRBL can park before sleeping from Idle if built with PARKING_ENABLE.
            info = controller.command(b'$I')
            options = re.search(r'\[OPT:([^,\]]*),', info)
            if not options or 'P' in options.group(1):
                raise ValueError('Контроллер не подтвердил возможность отпустить моторы без парковки.')
        controller.exchange(b'$SLP\n', r'(?m)^ok\r?$|\[MSG:Sleeping\]')
        controller.wait_for({'Sleep'})
        controller.check()
        engine.released_port = engine.port_name
        engine.released_id = engine.board_id


def check_start_line(engine, line):
    """Reject an unsolicited reset or protection even if Idle follows it."""
    if re.match(r'(?i)^(?:grbl(?:hal)?[\s_]|start(?:\s|$))',line):
        engine.released_port=engine.released_id=None
        engine.state='Unknown'
        engine.invalidate_coordinates()
        raise ValueError('Контроллер перезапустился. Проверьте рабочий ноль перед печатью.')
    if line.startswith(('ALARM:', '[MSG:Check Limits', '[MSG:Check Door')):
        engine.last_error=line
        engine.state='Alarm'
        engine.invalidate_coordinates()
        raise ValueError('Контроллер сообщил о блокировке. Проверьте плоттер. '+line[:80])
    if line.startswith('error:'):
        raise ValueError('Проверьте отклонённую команду. '+line[:80])
    if line.startswith('<') and not line.startswith('<Idle|'):
        engine._parse_status_report(line)
        raise ValueError('Плоттер ещё не готов к новому заданию. '+engine.state)


def verify_idle(engine, generation):
    """Ordinary USB jobs require a live status. Never reset, move or rebase here."""
    with engine._lock:
        controller=Controller(engine,generation)
        controller.before_job=True
        if controller.status(check_limits=True)!='Idle':
            raise ValueError('Перед печатью дождитесь состояния Idle.')
        controller.check()
        return engine.coordinate_revision


def prepare(engine, generation, *, unlock_alarm):
    with engine._lock:
        controller = Controller(engine, generation)
        limits=getattr(engine,'travel_limits',None)
        if limits and getattr(engine,'travel_stale',False):
            raise ValueError('Перемерьте доступный ход от нового нуля в настройках контроллера.')
        measured_here=bool(limits and getattr(engine,'travel_next_zero',False) and unlock_alarm)
        # A cancelled session also means "choose a fresh origin" after a
        # successful relative job. It never gives permission to clear an alarm.
        released = (unlock_alarm and engine.released_port == engine.port_name
                    and engine.released_id == engine.board_id)
        if getattr(engine,'network_transport',False):
            from network_plotter import check_origin
            controller.before_job=True
            # MPos requires a fresh WCO. A controller can report it intermittently.
            engine.wco = None
            engine.last_work_position_time = 0
            for attempt in range(14):
                controller.status(check_limits=True)
                if check_origin(controller.latest_report,engine):
                    controller.check()
                    return engine.coordinate_revision
                time.sleep(.04)
            raise ValueError('Проверьте ноль на стороне плоттера. Не получены рабочие координаты.')
        controller.check_recovery_reply(engine.last_error, allow_stop_alarm=released)
        state = controller.status(check_limits=True, allow_stop_alarm=released)
        if state == 'Sleep' and released:
            engine.released_port = None
            controller.waking = True
            reply = controller.exchange(b'\x18', r'(?im)^Grbl\b', allow_alarm=True)
            controller.check_recovery_reply(reply, allow_stop_alarm=True)
            state = controller.status(check_limits=True, allow_stop_alarm=True)
            # Only the lock observed immediately after our own wake is expected.
            if state == 'Alarm':
                controller.command(b'$X')
                state = controller.status(check_limits=True, allow_stop_alarm=True)
        elif state != 'Sleep':
            engine.released_port = None
        if state != 'Idle':
            raise ValueError('Плоттер ещё не готов к новому заданию: ' + state)
        if limits and not measured_here:
            if (getattr(engine,'travel_stale',False) or not engine.last_work_position_time
                    or engine.last_work_position_time!=engine.last_status_time or len(engine.wpos)<2
                    or not all(math.isfinite(x) for x in engine.wpos[:2])):
                engine.travel_stale=True
                raise ValueError('Не подтверждено положение ручки. Перемерьте ход от новой точки.')
            x,y=engine.wpos[:2]
            translated=tuple(round(v-(x if i%2==0 else y),6) for i,v in enumerate(limits))
            if not (translated[0]<=0<=translated[2] and translated[1]<=0<=translated[3]):
                engine.travel_stale=True
                raise ValueError('Текущая точка за границей доступного хода. Проверьте ноль.')
            limits=translated
        controller.command(b'G21 G90')
        try:
            controller.command(b'G92 X0 Y0')
            controller.check()
        except (ValueError,OSError):
            engine.invalidate_coordinates()
            raise
        if limits:
            engine.travel_limits=limits
            engine.travel_stale=False
            engine.travel_next_zero=False
        engine.wco = None
        engine.last_work_position_time = 0
        # A deliberate wake may itself produce an Alarm status before Idle.
        # Report the verified revision while still holding the controller lock.
        return engine.coordinate_revision


def alignment_gcode(engine, calibration=None):
    up, down = float(engine.pen_up_z), float(engine.pen_down_z)
    if not all(math.isfinite(z) for z in (up, down)) or up == down:
        raise ValueError('Укажите разные высоты подъёма и касания пера.')
    lines = ['G21', 'G90', 'G94', f'G1 Z{up:.3f} F500']
    for x in range(0, 101, 25):
        if x and calibration:
            from precision import apply_calibration
            paths, _, _ = apply_calibration([[[x,0]]],calibration,None,(0,0),up,down)
            px,py = paths[0][0]
            lines.append(f'G1 X{px:.3f} Y{py:.3f} F1200')
        elif x:
            lines.append(f'G1 X{x} Y0 F1200')
        lines.extend((f'G1 Z{down:.3f} F500', 'G4 P0.15', f'G1 Z{up:.3f} F500'))
    return lines


