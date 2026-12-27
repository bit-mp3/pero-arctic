"""
Serial Engine for GRBL 1.3a Plotter Controller
Handles USB-Serial connection, realtime status polling, jogging,
auto-connection, and high-speed streaming using character-counting buffer management.
"""

import time
import threading
import uuid
import re
import math
from typing import Optional, Callable, Dict, Any, List
import serial
import serial.tools.list_ports
from pen_checkpoint import PenCheckpoint, next_full_lift


PROGRESS_INTERVAL = 0.1
HEAD_STATUS_INTERVAL = 0.25


class SerialEngine:
    def __init__(self):
        self.serial_port: Optional[serial.Serial] = None
        self.link_id = uuid.uuid4().hex
        self.port_name: str = ""
        self.baud_rate: int = 115200
        self.is_connected: bool = False
        self.network_transport = False
        self.virtual = False
        self.bridge_transport = False
        self.travel_limits = None
        self.travel_stale = False
        self.travel_next_zero = False
        self.feed_override = None
        self.override_time = 0.
        self.override_pending = None
        self.feed_touched = False
        self.last_error: str = ""
        self.manual_error: str = ""
        self.releasing = False
        self.released_port = None
        self.board_id = None
        self.released_id = None
        self.alarm_before_stop = False
        
        # Machine state
        self.state: str = "Disconnected"
        self.mpos = [0.0, 0.0, 0.0]
        self.wpos = [0.0, 0.0, 0.0]
        self.wco = None
        self.last_work_position_time = 0
        self.coordinate_revision = 0
        self.preview_bounds_frame = None
        self.feed_rate: float = 0.0
        self.spindle_speed: float = 0.0
        self.pin_state: str = ""
        self.last_status_time: float = 0
        
        # Streaming state
        self._job_cancelled = threading.Event()
        self.is_streaming: bool = False
        self.is_paused: bool = False
        self.lift_request = None
        self.raised_at = None
        self.checkpoint = None
        self.stream_queue: List[str] = []
        self.total_lines: int = 0
        self.sent_lines: int = 0
        self.completed_lines: int = 0
        self.stream_start_time: float = 0
        
        # Pen settings (defaults from machine config)
        self.pen_up_z: float = 0.0
        self.pen_down_z: float = 5.0
        self.pen_speed: float = 8000.0
        self.is_pen_down: bool = False
        
        # Threading
        self._lock = threading.RLock()
        self.stop_generation = 0
        self._stop_event = threading.Event()
        self._stream_thread: Optional[threading.Thread] = None
        self._poll_thread: Optional[threading.Thread] = None
        
        # Callbacks
        self.on_status: Optional[Callable[[Dict[str, Any]], None]] = None
        self.on_log: Optional[Callable[[str, str], None]] = None # (type, message)
        self.on_progress: Optional[Callable[[Dict[str, Any]], None]] = None
        self.on_job_cancelled: Optional[Callable[[], None]] = None
        self.on_job_completed: Optional[Callable[[], None]] = None
        self.on_job_failed: Optional[Callable[[], None]] = None

    @staticmethod
    def list_ports() -> List[Dict[str, str]]:
        ports = []
        for p in serial.tools.list_ports.comports():
            desc = p.description or ""
            hwid = p.hwid or ""
            bt = "BTHENUM" in hwid.upper() or "BLUETOOTH" in desc.upper()
            match = re.search(r"&([0-9A-F]{12})_", hwid.upper()) if bt else None
            address = match.group(1) if match else ""
            incoming = bt and (not address or address == "000000000000")
            if incoming:
                continue  # Incoming Windows service is not a remote plotter.
            is_ch340 = "CH340" in desc.upper() or "1A86" in hwid.upper()
            label = "Bluetooth · " + address if bt else "USB · " + desc
            ports.append({"port": p.device, "description": label, "hwid": hwid,
                          "transport": "bluetooth" if bt else "usb", "recommended": is_ch340})
        return ports

    def log(self, msg: str, msg_type: str = "info"):
        if self.on_log:
            self.on_log(msg_type, msg)
        else:
            print(f"[{msg_type.upper()}] {msg}")

    def invalidate_coordinates(self):
        """Invalidate captured paper points only when the work frame can have changed."""
        if self.travel_limits:
            self.travel_stale = True
            self.travel_next_zero = False
        self.coordinate_revision += 1
        self.wco = None
        self.last_work_position_time = 0
        if not self.is_streaming:
            self.preview_bounds_frame = None

    def read_report(self):
        """One LF-terminated GRBL frame. Never accept half an ACK, alarm or status."""
        generation = self.stop_generation
        port = self.serial_port
        deadline = time.monotonic() + .65
        data = port.readline()
        if not data:
            return ''
        while not data.endswith(b'\n'):
            if (generation != self.stop_generation or port is not self.serial_port
                    or len(data) > 4096 or time.monotonic() > deadline):
                raise OSError('Оборван ответ GRBL. Проверьте соединение и положение пера.')
            if port.in_waiting:
                data += port.readline()
            else:
                time.sleep(.002)
        if len(data) > 4096 or b'\n' in data[:-1] or b'\r' in data.rstrip(b'\r\n'):
            raise OSError('Некорректный ответ GRBL.')
        return data.decode('latin1').strip()

    def connect(self, port: str, baud: int = 115200, silent: bool = False, *, network=None, probe_only=False) -> bool:
        self.last_error = ""
        if self.virtual:
            self.last_error='Сначала отключите виртуальный плоттер.'
            return False
        if self.is_connected:
            if self.port_name == port:
                return True
            self.disconnect()
            
        self.port_name = port
        self.link_id = uuid.uuid4().hex
        self.feed_override = self.override_pending = None
        self.feed_touched = False
        self.pin_state = ''
        self.baud_rate = baud
        self.network_transport = bool(network)
        self.bridge_transport = bool(network and network.get('code'))
        self.invalidate_coordinates()
        self.board_id = None
        if not network:
            from controller_studio import device_fingerprint
            self.board_id = device_fingerprint(port)
        if not self.board_id or self.released_id != self.board_id or self.released_port != port:
            self.released_port = self.released_id = None
        
        try:
            if network:
                from network_plotter import connect
                self.serial_port = connect(network)
            else:
                self.serial_port = serial.Serial(
                    port=None,
                    baudrate=self.baud_rate,
                    timeout=0.2,
                    write_timeout=0.5
                )
                # Set control lines before opening; do not deliberately reset the MCU via DTR.
                self.serial_port.dtr = False
                self.serial_port.rts = False
                self.serial_port.port = self.port_name
                self.serial_port.open()
            # A COM number can be recycled. A cancelled job is never permission
            # to hold, wake or reset an arbitrary controller at connect time.
            # A status query identifies GRBL without resetting the controller or
            # changing its work origin. This is also the Bluetooth SPP handshake.
            self.serial_port.reset_input_buffer()
            deadline = time.monotonic() + 6.0
            reply = ""
            while time.monotonic() < deadline:
                self.serial_port.write(b"?")
                chunk = self.serial_port.read(1024).decode('latin1', errors='replace')
                reply += chunk
                statuses = re.findall(r"<[^>]+>", reply)
                if statuses:
                    if probe_only and (not re.fullmatch(r'<Idle\|(?:WPos|MPos):[+\d.,-]+(?:\|[^<>]*)?>',statuses[-1])
                            or re.search(r'\|Pn:[^|>]*[XYZD]',statuses[-1])):
                        raise RuntimeError('Подключите плоттер вручную после проверки его состояния.')
                    if network and not re.match(r'<Idle\|(?:WPos|MPos):[+\d.,-]+[|>]',statuses[-1]):
                        raise RuntimeError('Сетевой контроллер должен подтвердить состояние GRBL Idle.')
                    self._parse_status_report(statuses[-1])
                    if network:
                        from network_plotter import check_origin
                        if not check_origin(statuses[-1],self):
                            reply=''
                            time.sleep(.075)
                            continue
                    break
                time.sleep(0.15)
            else:
                raise RuntimeError("Нет ответа GRBL. Проверьте питание и отключите плоттер от телефона или другой программы.")
            self.is_connected = True
            self.log(f"Плоттер подключён на {port}: {statuses[-1]}")

            # Start status polling thread
            self._stop_event.clear()
            self._poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
            self._poll_thread.start()
            
            if self.on_status:
                self.on_status(self.get_status())
            return True
        except Exception as e:
            detail = str(e)
            if isinstance(e, PermissionError) or "PermissionError" in detail or "Access is denied" in detail:
                self.last_error = f"Порт {port} занят другой программой или недоступен. Закройте старую Plotter Studio / программу Antigravity и подключитесь снова."
            else:
                self.last_error = f"Не удалось открыть {port}: {detail}"
            if self.serial_port is not None:
                try:
                    self.serial_port.close()
                except Exception:
                    pass
                self.serial_port = None
            if not silent:
                self.log(f"Не удалось подключиться к {port}: {e}", "error")
            self.is_connected = False
            self.state = "Disconnected"
            if self.on_status:
                self.on_status(self.get_status())
            return False

    def disconnect(self):
        self._stop_event.set()
        if self.is_streaming:
            self.stop_stream()
            
        if self._poll_thread and self._poll_thread.is_alive():
            self._poll_thread.join(timeout=1.0)
            
        with self._lock:
            if self.serial_port and self.serial_port.is_open:
                try:
                    self.serial_port.close()
                except Exception:
                    pass
            self.serial_port = None
            self.is_connected = False
            self.state = "Disconnected"
            self.invalidate_coordinates()
        self.log(f"Отключено от {self.port_name}")
        if self.on_status:
            self.on_status(self.get_status())

    def send_command(self, cmd: str) -> str:
        """Sends a single direct command synchronously and returns response."""
        generation = self.stop_generation
        if not self.is_connected or not self.serial_port:
            return "Not connected"
        if self.is_streaming or self.releasing:
            self.log(f"Команда '{cmd}' отклонена: выполняется печать", "warning")
            return "Busy: active streaming in progress"

        with self._lock:
            try:
                if self.is_streaming or self.releasing or generation != self.stop_generation:
                    return "Busy: command cancelled"
                clean_cmd = cmd.strip()
                if not clean_cmd or not clean_cmd.isascii() or not clean_cmd.isprintable():
                    return "Error: укажите одну команду GRBL"
                if clean_cmd != '?' and any(c in clean_cmd for c in '!~?'):
                    return "Error: используйте отдельные кнопки управления печатью"
                # Do not silently drop a limit/alarm report arriving between the
                # Z acknowledgement and the XY part of a return operation.
                waiting = self.serial_port.in_waiting
                if waiting:
                    prior = self.serial_port.read(waiting).decode('latin1', errors='replace')
                    for line in prior.splitlines():
                        if line.startswith(('ALARM:', '[MSG:Check Limits', '[MSG:Check Door')):
                            self.last_error = line
                            self.invalidate_coordinates()
                            if clean_cmd.upper() not in ('?', '$X'):
                                return line
                if self.releasing or generation != self.stop_generation:
                    return "Busy: command cancelled"
                # CR and LF are each a separate GRBL terminator. A second empty
                # line could acknowledge the next command in error.
                self.serial_port.write(b'?' if clean_cmd == '?' else (clean_cmd + "\n").encode('ascii'))

                resp_lines = []
                deadline = time.monotonic() + 1.0
                while time.monotonic() < deadline:
                    if generation != self.stop_generation:
                        return "Error: операция отменена"
                    if self.serial_port.in_waiting:
                        line = self.read_report()
                        if line:
                            resp_lines.append(line)
                            if line.startswith('<'):
                                self._parse_status_report(line)
                                if clean_cmd == '?':
                                    break
                            if line.startswith(('ALARM:', '[MSG:Check Limits', '[MSG:Check Door')):
                                self.last_error = line
                                self.invalidate_coordinates()
                                break
                            if line == "ok" or line.startswith(("error", "ALARM:")):
                                break
                    time.sleep(0.01)
                else:
                    # The command may have run even though its reply was lost.
                    self.invalidate_coordinates()
                return "\n".join(resp_lines)
            except Exception as e:
                self.invalidate_coordinates()
                self.log(f"Ошибка отправки команды '{cmd}': {e}", "error")
                return f"Error: {e}"

    def command_accepted(self, cmd: str, response: str, *, preserve_origin=False) -> bool:
        lines = response.strip().splitlines()
        accepted = bool(lines) and (lines[-1] == 'ok' or
                  (cmd.strip() == '?' and re.fullmatch(r'<[^<>]+\|[^<>]+>', lines[-1]) is not None))
        if not accepted or any(line.startswith(('error', 'Error:', 'ALARM:', '[MSG:Check Limits',
                                                '[MSG:Check Door')) for line in lines):
            self.manual_error = 'Контроллер не подтвердил команду'
            if lines:
                self.manual_error += ': ' + response.strip()[:160]
            return False
        self.manual_error = ''
        command = cmd.strip().upper()
        if not preserve_origin and command not in ('?', '$G', '$#', '$I', '$$', '$N', '$X'):
            self.invalidate_coordinates()
        if command == '$X':
            self.last_error = ''
            self.released_port = None
        return True

    def _acknowledge(self, cmd: str, *, preserve_origin=True) -> bool:
        return self.command_accepted(cmd, self.send_command(cmd), preserve_origin=preserve_origin)

    def jog(self, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0, feed: float = 8000.0):
        if not all(math.isfinite(value) for value in (dx, dy, dz, feed)) or round(feed) < 1:
            raise ValueError('Проверьте смещение и скорость перемещения.')
        parts = []
        if dx != 0: parts.append(f"X{dx:.3f}")
        if dy != 0: parts.append(f"Y{dy:.3f}")
        if dz != 0: parts.append(f"Z{dz:.3f}")
        if not parts:
            raise ValueError('Укажите смещение хотя бы по одной оси.')
        jog_cmd = f"$J=G21 G91 {''.join(parts)} F{feed:.0f}"
        if (dx or dy) and self.travel_next_zero:
            self.travel_stale=True
            self.travel_next_zero=False
        return self._acknowledge(jog_cmd)

    def pen_up(self):
        if not self._move_pen(self.pen_up_z):
            return False
        self.is_pen_down = False
        self.log(f"Перо ПОДНЯТО (Z={self.pen_up_z:.1f} мм)")
        return True

    def pen_down(self):
        if not self._move_pen(self.pen_down_z):
            return False
        self.is_pen_down = True
        self.log(f"Перо ОПУЩЕНО (Z={self.pen_down_z:.1f} мм)")
        return True

    def _move_pen(self, height):
        if not math.isfinite(height) or not math.isfinite(self.pen_speed) or round(self.pen_speed) < 1:
            raise ValueError('Проверьте высоту и скорость пера.')
        return self._acknowledge(f"G21 G90 G94 G1 Z{height:.2f} F{self.pen_speed:.0f}")

    def set_zero(self, axes: str = "XYZ"):
        if not isinstance(axes, str) or not re.fullmatch('[XYZxyz]{1,3}', axes):
            raise ValueError('Выберите оси X, Y или Z.')
        parts = []
        if "X" in axes.upper(): parts.append("X0")
        if "Y" in axes.upper(): parts.append("Y0")
        if "Z" in axes.upper(): parts.append("Z0")
        cmd = f"G92 {' '.join(parts)}"
        if not self._acknowledge(cmd, preserve_origin=False):
            return False
        self.log(f"Установлен ноль: {cmd}")
        return True

    def return_to_zero(self, feed: float = 8000.0):
        if not math.isfinite(feed) or round(feed) < 1:
            raise ValueError('Проверьте скорость возврата.')
        generation = self.stop_generation
        with self._lock:
            if not self.pen_up() or generation != self.stop_generation:
                return False
            if not self._acknowledge(f"G21 G90 G94 G1 X0 Y0 F{feed:.0f}"):
                return False
        self.log("Контроллер подтвердил команду возврата в X0 Y0")
        return True

    def unlock(self):
        # A stopped, sleeping GRBL is already released. Do not lose the
        # released port that the next explicit print needs for a fresh origin.
        if self.state == 'Sleep':
            self.manual_error = 'Контроллер в режиме Sleep. Команда снятия аварии не отправлена.'
            return False
        if self._acknowledge("$X"):
            self.log("Аварийное состояние Grbl снято ($X)")
            return True
        return False

    def soft_reset(self):
        generation = self.stop_generation
        with self._lock:
            if (not self.is_connected or not self.serial_port or self.is_streaming
                    or self.releasing or generation != self.stop_generation):
                self.manual_error = 'Сброс недоступен. Проверьте подключение и завершите печать.'
                return False
            try:
                self.released_port = None
                self.invalidate_coordinates()
                self.serial_port.reset_input_buffer()
                self.serial_port.write(b"\x18")
                self.state = 'Unknown'
                deadline = time.monotonic() + 1.2
                while generation == self.stop_generation and time.monotonic() < deadline:
                    if self.serial_port.in_waiting:
                        line = self.read_report()
                        if line.startswith(('error', 'ALARM:')):
                            self.last_error = self.manual_error = line
                            return False
                        if line.lower().startswith('grbl '):
                            self.manual_error = ''
                            self.log("Мягкий сброс выполнен")
                            return True
                    time.sleep(.01)
                self.manual_error = 'Контроллер не подтвердил сброс.'
            except Exception as e:
                self.manual_error = f"Ошибка сброса: {e}"
                self.log(self.manual_error, "error")
            return False

    def active_elapsed(self):
        with self._lock:
            now = time.monotonic()
            paused = getattr(self, '_pause_total', 0)
            started = getattr(self, '_pause_started', None)
            if started is not None:
                paused += now - started
            return max(0, now - getattr(self, '_active_started', now) - paused)

    def pause_after_lift(self):
        """Drain to an existing full lift. No realtime hold or injected Z motion."""
        with self._lock:
            if (not self.is_connected or not self.serial_port or not self.is_streaming
                    or self.is_paused or self._job_cancelled.is_set()):
                return False
            if self.lift_request is None:
                self.lift_request = next_full_lift(self.stream_queue, self.sent_lines, self.pen_up_z)
            return self.lift_request is not None

    def _raised_pause(self, target):
        with self._lock:
            if (self.lift_request != target or self.is_paused or not self.is_streaming or
                    self._job_cancelled.is_set() or self.state != 'Idle' or self.pin_state or
                    self.last_work_position_time != self.last_status_time or
                    len(self.wpos) != 3 or not all(math.isfinite(v) for v in self.wpos)
                    or abs(self.wpos[2]-self.pen_up_z) > .03):
                return False
            self.raised_at = tuple(self.wpos)
            self.lift_request = None
            self._pause_started = time.monotonic()
            self.is_paused = True
            self.checkpoint.idle_at_lift(target)
            self._report_progress()
            self.log("Пауза после полного подъёма пера")
            return True

    def pause_stream(self):
        if not self.is_connected or not self.serial_port:
            return
        with self._lock:
            try:
                if not self.is_streaming or self._job_cancelled.is_set():return False
                if self.is_paused:return True
                self.lift_request = None
                self.serial_port.write(b"!")
                if not self.is_paused:self._pause_started=time.monotonic()
                self.is_paused = True
                self.log("Печать ПРИОСТАНОВЛЕНА (!)")
                return True
            except Exception as e:
                self.log(f"Ошибка паузы: {e}", "error")

    def resume_stream(self):
        if self._job_cancelled.is_set() or not self.is_streaming or not self.is_paused:
            return False
        if not self.is_connected or not self.serial_port:
            return
        with self._lock:
            try:
                if self._job_cancelled.is_set() or not self.is_streaming or not self.is_paused:return False
                raised = self.raised_at is not None
                if raised:
                    if (self.state != 'Idle' or self.pin_state or len(self.wpos)!=3
                            or time.time()-self.last_work_position_time > 1.5
                            or not math.dist(self.raised_at, self.wpos) <= .03):
                        return False
                    self.raised_at = None
                else:
                    self.serial_port.write(b"~")
                if getattr(self,'_pause_started',None) is not None:self._pause_total+=time.monotonic()-self._pause_started;self._pause_started=None
                self.is_paused = False
                self.log("Продолжение после подъёма" if raised else "Печать ВОЗОБНОВЛЕНА (~)")
                return True
            except Exception as e:
                self.log(f"Ошибка продолжения: {e}", "error")

    def finish_at_lift(self):
        """Discard unsent moves only at a drained, stationary, verified pen-up pause."""
        with self._lock:
            if (not self.is_streaming or not self.is_paused or not self.is_connected or
                    self._job_cancelled.is_set() or self.releasing or not self.serial_port or
                    self.raised_at is None or self.sent_lines!=self.completed_lines or
                    self.state!='Idle' or self.pin_state or len(self.wpos)!=3 or
                    self.last_status_time!=self.last_work_position_time or
                    time.time()-self.last_work_position_time>1.5 or
                    not math.dist(self.raised_at,self.wpos)<=.03 or
                    not abs(self.wpos[2]-self.pen_up_z)<=.03):
                return False
            if self.feed_touched:
                # This realtime override reset cannot start a motion.
                try:
                    if self.serial_port.write(b'\x90') not in (None,1):return False
                except Exception:
                    return False
                self.feed_override=self.override_pending=None
                self.feed_touched=False
            # The worker owns its local queue and final partial usage report.
            self.is_streaming=False
            self.is_paused=False
            self.lift_request=self.raised_at=None
            self.stream_queue=[]
            self.log('Задание завершено после подъёма. Ручка оставлена на месте.')
            return True

    def stop_stream(self, *, failure=None):
        self.releasing = True
        self.alarm_before_stop = self.state == 'Alarm'
        self.stop_generation += 1
        generation = self.stop_generation
        sent = False
        self._job_cancelled.set()
        self.is_streaming = False
        self.is_paused = False
        self.lift_request = self.raised_at = None
        self.released_port = None
        self.stream_queue = []
        self.invalidate_coordinates()
        # A running worker owns its counters until its final status notification.
        if not self._stream_thread or not self._stream_thread.is_alive():
            self.total_lines = self.sent_lines = self.completed_lines = 0
        if self.is_connected and self.serial_port:
            with self._lock:
                try:
                    self.serial_port.reset_output_buffer()
                    self.serial_port.write(b"!")
                    self.serial_port.flush()
                    self.serial_port.write(b"\x18")
                    self.serial_port.flush()
                    self.state = 'Unknown'
                    sent = True
                    self.log("Аварийный стоп: задание отменено. Автоматических движений и возврата нет.")
                except Exception as e:
                    self.log(f"Ошибка остановки: {e}", "error")
        # Persist only after realtime stop has been sent, including disconnected cases.
        if failure is not None and self.on_job_failed:
            try:self.on_job_failed()
            except Exception as e:self.log(f"Не удалось сохранить ошибку печати: {e}", "error")
        if self.on_job_cancelled:
            try:self.on_job_cancelled()
            except Exception as e:self.log(f"Не удалось сохранить отмену задания: {e}","error")
        if generation == self.stop_generation:
            self.releasing = False
        return sent

    def start_stream(self, gcode_lines: List[str], *, preview_bounds_frame=None):
        if not self.is_connected or not self.serial_port:
            self.last_error = "Невозможно запустить: плоттер не подключен"
            self.log(self.last_error, "error")
            return False

        if self.is_streaming or self.releasing or (self._stream_thread and self._stream_thread.is_alive()):
            self.last_error = "Предыдущая операция ещё не завершена"
            return False
        if self.state != "Idle":
            self.last_error = "Перед печатью дождитесь состояния Idle"
            return False
        if not isinstance(gcode_lines, list) or not all(isinstance(line, str) for line in gcode_lines):
            self.last_error = "Задание должно содержать список команд G-кода"
            return False
        filtered = []
        for line in gcode_lines:
            c = line.split(';')[0].split('(')[0].strip()
            if c:
                # The character-counting protocol assumes exactly one ACK per line.
                if not c.isascii() or not c.isprintable() or any(ch in c for ch in '!~?'):
                    self.last_error = "В строке G-кода обнаружен недопустимый символ"
                    return False
                if len(c) + 1 > 127:
                    self.last_error = "Команда длиннее буфера GRBL (127 байт)"
                    return False
                filtered.append(c)
                
        if not filtered:
            self.last_error = "Пустой список G-кода"
            self.log(self.last_error, "warning")
            return False

        self.last_error = ''
        self.released_port = None
        self._job_cancelled.clear()
        self.stream_queue = filtered
        self.checkpoint = PenCheckpoint(filtered, self.pen_up_z, self.wpos)
        self.lift_request = self.raised_at = None
        self.total_lines = len(filtered)
        self.sent_lines = 0
        self.completed_lines = 0
        self.preview_bounds_frame = preview_bounds_frame
        self.is_streaming = True
        self.is_paused = False
        self.stream_start_time = time.time()
        self._active_started=time.monotonic();self._pause_total=0;self._pause_started=None
        
        self._stream_thread = threading.Thread(target=self._stream_loop, daemon=True)
        self._stream_thread.start()
        self.log(f"Запущена печать {self.total_lines} команд G-кода")
        return True

    def _stream_loop(self):
        from pen_monitor import keep_awake
        with keep_awake():
            self._transmit_stream()

    def _transmit_stream(self):
        queue = self.stream_queue
        complete = False
        pending = []
        failure = None
        try:
            with self._lock:
                if not self.is_streaming:
                    return
                # Polling may have left a final status or a controller reset
                # between the live check and dispatch. Never discard it.
                from print_origin import check_start_line
                deadline=time.monotonic()+.65
                while self.serial_port.in_waiting:
                    if not self.is_streaming or self._job_cancelled.is_set():
                        return
                    if time.monotonic()>deadline:
                        raise RuntimeError('Не удалось проверить ответы плоттера перед стартом.')
                    check_start_line(self,self.read_report())
            index = 0
            last_ack = self.active_elapsed()
            last_query = 0
            last_progress = None
            drained = None
            wrong_height_since = None
            while self.is_streaming and (index < len(self.stream_queue) or pending):
                now = time.monotonic()
                while self.is_streaming and not self.is_paused and index < len(self.stream_queue):
                    with self._lock:
                        if (not self.is_streaming or self.is_paused or self._job_cancelled.is_set()
                                or index >= len(self.stream_queue)
                                or (self.lift_request is not None and index >= self.lift_request)):
                            break
                        data = (self.stream_queue[index] + '\n').encode('latin1')
                        if sum(pending) + len(data) > 127:
                            break
                        written=self.serial_port.write(data)
                        if written is not None and written!=len(data):
                            raise RuntimeError('Контроллер получил неполную строку. Передача прервана.')
                        pending.append(len(data))
                        index += 1
                        self.sent_lines = index
                target = self.lift_request
                if target is not None and index == target and not pending:
                    if drained is None:
                        drained = time.time()
                        wrong_height_since = None
                        last_query = 0
                    elif self.last_status_time > drained and self._raised_pause(target):
                        drained = None
                    elif time.time()-max(self.last_status_time,drained) > 5 or time.time()-drained > 600:
                        raise TimeoutError('Нет подтверждения подъёма от контроллера.')
                    elif self.last_status_time > drained and self.state == 'Idle':
                        # Wait through transient or partial status frames. Repeated
                        # Idle without a confirmed lift is not a resumable pause.
                        if wrong_height_since is None:
                            wrong_height_since = now
                        elif now - wrong_height_since > 3:
                            raise RuntimeError('Контроллер остановился без подтверждённого подъёма пера. Проверьте Z.')
                    else:
                        wrong_height_since = None
                else:
                    drained = None
                if self.is_streaming and now - last_query >= HEAD_STATUS_INTERVAL:
                    with self._lock:
                        if not self.is_streaming:
                            return
                        self.serial_port.write(b'?')
                    last_query = now
                while self.is_streaming and self.serial_port.in_waiting:
                    with self._lock:
                        if not self.is_streaming:
                            return
                        response = self.read_report()
                    if response.startswith('<'):
                        self._parse_status_report(response)
                        if self.state in ('Alarm', 'Sleep') or self.state.startswith('Door'):
                            raise RuntimeError('Контроллер остановил печать: ' + self.state)
                    elif re.match(r'(?i)^(?:grbl(?:hal)?[\s_]|start(?:\s|$))',response):
                        raise RuntimeError('Контроллер перезапустился во время печати. Проверьте положение пера.')
                    elif response.startswith(('error', 'ALARM', '[MSG:Check Limits', '[MSG:Check Door')):
                        raise RuntimeError(response)
                    elif response == 'ok' and pending:
                        pending.pop(0)
                        self.completed_lines += 1
                        last_ack = self.active_elapsed()
                        # Show all commands accepted even if the machine is still moving.
                        if (last_progress is None or last_ack - last_progress >= PROGRESS_INTERVAL
                                or self.completed_lines == self.total_lines):
                            self._report_progress()
                            last_progress = last_ack
                if self.is_streaming and pending and self.active_elapsed() - last_ack > 45:
                    raise TimeoutError('Нет подтверждения от плоттера. Проверьте Bluetooth/USB; автоматического продолжения нет.')
                time.sleep(0.005)
            if not self.is_streaming:
                return
            # GRBL acknowledgements only mean queued. Wait for physical completion.
            finished_sending = time.time()
            deadline = self.active_elapsed() + 600
            while self.is_streaming:
                with self._lock:
                    if not self.is_streaming:
                        return
                    self.serial_port.write(b'?')
                    line = self.read_report()
                if line.startswith('<'):
                    self._parse_status_report(line)
                    if self.state in ('Alarm', 'Sleep') or self.state.startswith('Door'):
                        raise RuntimeError('Контроллер остановил печать: ' + self.state)
                elif re.match(r'(?i)^(?:grbl(?:hal)?[\s_]|start(?:\s|$))',line):
                    raise RuntimeError('Контроллер перезапустился до окончания печати.')
                elif line.startswith(('error', 'ALARM', '[MSG:Check Limits', '[MSG:Check Door')):
                    raise RuntimeError(line)
                if not self.is_paused and self.state == 'Idle' and self.last_status_time > finished_sending:
                    break
                if self.active_elapsed() > deadline:
                    raise TimeoutError('Плоттер не завершил движение')
                time.sleep(0.1)
            if self.is_streaming:
                # Changes made with the live speed buttons belong only to this page.
                if self.feed_touched:
                    with self._lock:
                        if self.is_streaming and self.state=='Idle' and not self._job_cancelled.is_set():
                            self.serial_port.write(b'\x90')
                            self.feed_override=None
                            self.override_pending=None
                            self.feed_touched=False
                complete = True
                self.log(f'Печать завершена ({self.completed_lines}/{self.total_lines})')
                if self.on_job_completed and not self._job_cancelled.is_set():
                    self.on_job_completed()
        except Exception as e:
            if not self._job_cancelled.is_set():
                failure = self.last_error = str(e) or type(e).__name__
                self.stop_stream(failure=failure)
                self.log(f'Передача прервана: {failure}', 'error')
        finally:
            self.is_streaming = False
            self.is_paused = False
            self.lift_request = self.raised_at = None
            self._report_progress(failure=failure)
            if self.checkpoint:
                # The hint is retained without keeping the full job in a bookmark.
                self.checkpoint.queue = ()
                self.checkpoint._recent.clear()
            account = getattr(self,'account_pen',None)
            if account and self.completed_lines and not getattr(self,'simulation_only',False):
                try:
                    account(queue,self.completed_lines,self.active_elapsed(),complete)
                except Exception:
                    self.log('Не удалось сохранить расход ручки.','error')
            if self._job_cancelled.is_set():
                self.total_lines = self.sent_lines = self.completed_lines = 0

    def _report_progress(self, *, failure=None):
        if self.on_progress and self.total_lines > 0:
            elapsed = self.active_elapsed()
            pct = (self.completed_lines / self.total_lines) * 100.0 if self.total_lines else 0
            est_total = (elapsed / pct * 100.0) if pct > 1.0 else 0
            remaining = max(0.0, est_total - elapsed) if self.is_streaming else 0
            
            self.on_progress({
                "streaming": self.is_streaming,
                "paused": self.is_paused,
                "pause_pending": self.lift_request is not None,
                "pause_raised": self.raised_at is not None,
                "pen_strokes": self.checkpoint.lifts if self.checkpoint is not None else None,
                "failed": failure is not None,
                "cancelled": failure is None and self._job_cancelled.is_set(),
                "error": failure or "",
                "total": self.total_lines,
                "completed": self.completed_lines,
                "percent": round(pct, 1),
                "elapsed": round(elapsed, 1),
                "remaining": round(remaining, 1)
            })

    def _poll_loop(self):
        while not self._stop_event.is_set() and self.is_connected:
            try:
                if not self.is_streaming:
                    with self._lock:
                        if not self.is_streaming and not self.releasing and self.serial_port and self.serial_port.is_open:
                            self.serial_port.write(b"?")
                            time.sleep(0.02)
                            while not self.releasing and not self.is_streaming and self.serial_port.in_waiting:
                                line = self.read_report()
                                if line.startswith('<'):
                                    self._parse_status_report(line)
                                elif line.startswith(('ALARM:', '[MSG:Check Limits', '[MSG:Check Door')):
                                    self.last_error = line
                                    self.state = 'Alarm'
                                    self.invalidate_coordinates()
                                elif re.match(r'(?i)^(?:grbl(?:hal)?[\s_]|start(?:\s|$))',line):
                                    self.released_port = self.released_id = None
                                    self.state = 'Unknown'
                                    self.invalidate_coordinates()
                time.sleep(0.25)
            except Exception as e:
                self.last_error = f"Связь потеряна: {e}"
                self.is_connected = False
                self.state = "Disconnected"
                self.invalidate_coordinates()
                if self.on_status:
                    self.on_status(self.get_status())
                break

    def _parse_status_report(self, line: str):
        try:
            m = re.match(r'<([^|]+)\|([^>]+)>', line)
            if not m:
                return
            state, data = m.groups()
            if state == 'Alarm' and self.state != 'Alarm':
                self.invalidate_coordinates()
            self.state = state
            self.last_status_time = time.time()
            
            fields = data.split('|')
            report = dict(f.split(':', 1) for f in fields if ':' in f)
            self.pin_state = report.get('Pn','')
            if re.fullmatch(r'\d{1,3},\d{1,3},\d{1,3}', report.get('Ov','')):
                pct=int(report['Ov'].split(',')[0])
                self.feed_override=pct if 10<=pct<=200 else None
                self.override_time=time.monotonic()
                if self.override_pending==self.feed_override:self.override_pending=None
            if 'WCO' in report:
                self.wco = [float(x) for x in report['WCO'].split(',')]
            for f in fields:
                if f.startswith('MPos:'):
                    coords = [float(x) for x in f[5:].split(',')]
                    self.mpos = coords
                elif f.startswith('WPos:'):
                    coords = [float(x) for x in f[5:].split(',')]
                    self.wpos = coords
                    self.last_work_position_time = self.last_status_time
                elif f.startswith('FS:'):
                    speeds = [float(x) for x in f[3:].split(',')]
                    self.feed_rate = speeds[0]
                    if len(speeds) > 1:
                        self.spindle_speed = speeds[1]
                elif f.startswith('Pn:'):
                    self.pin_state = f[3:]
                    
            if 'WPos' not in report and 'MPos' in report and self.wco is not None:
                self.wpos = [a-b for a,b in zip(self.mpos,self.wco)]
                self.last_work_position_time = self.last_status_time
            if (self.checkpoint is not None and self.is_streaming and
                    self.last_work_position_time == self.last_status_time):
                self.checkpoint.observe(self.wpos, self.completed_lines)
            if self.on_status:
                self.on_status(self.get_status())
        except Exception:
            pass

    def get_status(self) -> Dict[str, Any]:
        measured_at = time.monotonic()
        head = None
        work_position = self.wpos
        if (self.is_connected and time.time() - self.last_work_position_time <= 2
                and len(work_position) >= 2 and all(math.isfinite(v) for v in work_position[:2])):
            head = work_position[:2]
            frame = self.preview_bounds_frame
            if frame is not None:
                origin, direction = frame
                head = [(head[i] - origin[i]) * direction[i] for i in (0, 1)]
            head = [round(v, 3) for v in head]
        return {
            "connected": self.is_connected,
            "virtual": self.virtual and self.is_connected,
            "link": self.link_id if self.is_connected else None,
            "network": self.network_transport and self.is_connected,
            "bridge": self.bridge_transport and self.is_connected,
            "connection_error": self.last_error,
            "port": self.port_name,
            "baud": self.baud_rate,
            "state": self.state,
            "mpos": [round(x, 2) for x in self.mpos],
            "wpos": [round(x, 2) for x in self.wpos],
            "print_head": head,
            "print_head_at": measured_at,
            "feed": self.feed_rate,
            "feed_override": self.feed_override if self.is_connected and measured_at-self.override_time<10 else None,
            "feed_pending": self.override_pending,
            "travel_limits": self.travel_limits,
            "travel_stale": self.travel_stale,
            "travel_next_zero": self.travel_next_zero,
            "pen_down": self.is_pen_down,
            "pen_up_z": self.pen_up_z,
            "pen_down_z": self.pen_down_z,
            "streaming": self.is_streaming,
            "paused": self.is_paused,
            "pause_pending": self.lift_request is not None,
            "pause_raised": self.raised_at is not None,
            "releasing": self.releasing,
            "progress": {
                "total": self.total_lines,
                "completed": self.completed_lines,
                "pen_strokes": self.checkpoint.lifts if self.checkpoint is not None else None,
                "percent": round((self.completed_lines / self.total_lines * 100) if self.total_lines else 0, 1)
            }
        }


engine = SerialEngine()
# No connection or port access at import/startup. User must click Connect.

