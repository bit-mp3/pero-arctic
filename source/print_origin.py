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
        if self.port.in_waiting:
            self.check_recovery_reply(self.port.read(self.port.in_waiting).decode('latin1'),
                                      allow_stop_alarm=self.waking or self.stopping)
        self.check()
        self.port.write(command)
        received = ''
        deadline = time.monotonic() + 1.2
        while time.monotonic() < deadline:
            self.check()
            if self.port.in_waiting:
                received += self.port.read(self.port.in_waiting).decode('latin1')
                if self.waking or self.stopping:
                    self.check_recovery_reply(received, allow_stop_alarm=True)
                error_pattern = r'(?im)^error:' if allow_alarm or self.waking or self.stopping else r'(?im)^(?:error:|ALARM:)'
                if re.search(error_pattern, received):
                    raise ValueError('Контроллер отклонил команду: ' + received.strip()[:160])
                if re.search(pattern, received):
                    return received
            time.sleep(.01)
        raise ValueError('Контроллер не подтвердил команду')

    def status(self, *, check_limits=False, allow_stop_alarm=False):
        reply = self.exchange(b'?', r'<[^<>]+>', allow_alarm=True)
        if check_limits:
            self.check_recovery_reply(reply, allow_stop_alarm=allow_stop_alarm)
        report = re.findall(r'<[^<>]+>', reply)[-1]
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


def prepare(engine, generation, *, unlock_alarm):
    with engine._lock:
        controller = Controller(engine, generation)
        # A cancelled session also means "choose a fresh origin" after a
        # successful relative job. It never gives permission to clear an alarm.
        released = unlock_alarm and engine.released_port == engine.port_name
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
        controller.command(b'G21 G90')
        controller.command(b'G92 X0 Y0')
        controller.check()
        engine.wco = None
        engine.last_work_position_time = 0


def alignment_gcode(engine):
    up, down = float(engine.pen_up_z), float(engine.pen_down_z)
    if not all(math.isfinite(z) for z in (up, down)) or up == down:
        raise ValueError('Укажите разные высоты подъёма и касания пера.')
    lines = ['G21', 'G90', f'G1 Z{up:.3f} F500']
    for x in range(0, 101, 25):
        if x:
            lines.append(f'G1 X{x} Y0 F1200')
        lines.extend((f'G1 Z{down:.3f} F500', 'G4 P0.15', f'G1 Z{up:.3f} F500'))
    return lines


