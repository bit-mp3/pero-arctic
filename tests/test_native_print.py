"""Exercise Arctic's desktop backend against an in-memory GRBL controller."""

import asyncio
import json
from pathlib import Path
from queue import Empty, SimpleQueue
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp.test_utils import make_mocked_request

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'source'
sys.path.insert(0, str(SOURCE))
from desktop_launcher import configure_backend, load_backend


class MockGrbl:
    def __init__(self, *, port, baudrate, timeout, write_timeout):
        assert port is None
        self.baudrate = baudrate
        self.port = port
        self.is_open = False
        self.state = 'Idle'
        self.acknowledge = True
        self.position = '0,0,0'
        self.reset_alarm = None
        self.status_reports = SimpleQueue()
        self.writes = []
        self.incoming = SimpleQueue()

    def open(self):
        assert self.dtr is False and self.rts is False
        if self.port == 'COM99':
            raise PermissionError('Access is denied')
        self.is_open = True

    def close(self):
        self.is_open = False

    @property
    def in_waiting(self):
        return self.incoming.qsize()

    def write(self, data):
        assert self.is_open
        self.writes.append(data)
        if data == b'?':
            try:
                state = self.status_reports.get_nowait()
            except Empty:
                state = self.state
            self.incoming.put(f'<{state}|MPos:{self.position}|WCO:0,0,0>\n'.encode())
        elif data == b'\x18':
            self.state = 'Alarm'
            if self.reset_alarm is not None:
                self.incoming.put(f'ALARM:{self.reset_alarm}\n'.encode())
            self.incoming.put(b"Grbl 1.3a\n")
        elif data == b'$SLP\n':
            self.state = 'Sleep'
            self.incoming.put(b'ok\n')
            self.incoming.put(b'[MSG:Sleeping]\n')
        elif data.rstrip() == b'$X':
            self.state = 'Idle'
            self.incoming.put(b'ok\n')
        elif data.endswith(b'\n') and self.acknowledge:
            self.incoming.put(b'ok\n')

    def readline(self):
        try:
            return self.incoming.get_nowait()
        except Empty:
            return b''

    def read(self, size):
        return b''.join(iter(self.readline, b''))

    def reset_input_buffer(self):
        self.read(0)

    def reset_output_buffer(self):
        pass

    def flush(self):
        pass


async def request(app, path, payload=None, *, expect=200):
    method = 'GET' if payload is None else 'POST'
    req = make_mocked_request(method, path, headers={'Host': '127.0.0.1'}, app=app)

    async def body():
        return payload

    req.json = body
    response = await app._handle(req)
    result = json.loads(response.body)
    assert response.status == expect, (path, response.status, result)
    return result


async def wait_until(condition):
    async def poll():
        while not condition():
            await asyncio.sleep(.01)
    await asyncio.wait_for(poll(), timeout=5)


async def main(data):
    opened = []

    def serial_factory(**kwargs):
        device = MockGrbl(**kwargs)
        opened.append(device)
        return device

    usb = SimpleNamespace(device='COM8', description='USB-SERIAL CH340', hwid='USB VID:PID=1A86:7523')
    bluetooth = SimpleNamespace(device='COM12', description='Bluetooth SPP', hwid='BTHENUM&0123456789AB_')
    incoming = SimpleNamespace(device='COM13', description='Bluetooth incoming', hwid='BTHENUM&000000000000_')
    with patch('serial.Serial', side_effect=serial_factory), patch(
        'serial.tools.list_ports.comports', return_value=[usb, bluetooth, incoming]
    ), patch('rust_trajectory.calculate', side_effect=AssertionError('Print must use Python')):
        backend = load_backend()
        configure_backend(backend, data, SOURCE, self_test=False)
        app = backend.make_app()
        app.freeze()
        engine = backend.serial_engine
        try:
            assert not (await request(app, '/api/status'))['connected'] and not opened
            ports = await request(app, '/api/ports')
            assert [(p['port'], p['transport'], p['recommended']) for p in ports] == [
                ('COM8', 'usb', True), ('COM12', 'bluetooth', False),
            ]
            assert not opened

            failure = await request(app, '/api/connect', {'port': 'COM99', 'baud': 115200})
            assert not failure['success'] and 'Порт COM99 занят' in failure['error']
            for port, baud in [('COM8', 115200), ('COM12', 9600)]:
                connected = await request(app, '/api/connect', {'port': port, 'baud': baud})
                assert connected['success'] and connected['status']['state'] == 'Idle'
                device = opened[-1]
                assert device.port == port and device.baudrate == baud
                assert set(device.writes) == {b'?'}
                if port == 'COM8':
                    disconnected = await request(app, '/api/disconnect', {})
                    assert disconnected['success'] and not device.is_open

            compiled = await request(app, '/api/compile-document', {
                'page': {'width': 210, 'height': 297},
                'text': {'content': 'Перо', 'font_id': 'font_01', 'size': 4},
                'view_only': True,
            })
            assert compiled['success'] and compiled['print_strokes']
            gcode = compiled['gcode_full']
            section = await request(app, '/api/compile-print-range', {
                'strokes': [[[0, 0], [.5, 1]]],
                'machine': {'feed_rate': 850, 'travel_speed': 1200, 'pen_up_z': 0, 'pen_down_z': 5.5},
            })
            assert 'G1 Z5.50 F8000' in section['gcode'] and 'G1 X0.500 Y1.000 F850' in section['gcode']
            token = (await request(app, '/api/print-session'))['token']
            before_print = len(device.writes)
            started = await request(app, '/api/start-print', {'gcode': gcode, 'print_session': token})
            assert started['success']
            await wait_until(lambda: not engine.is_streaming)
            assert (await request(app, '/api/print-session'))['phase'] == 'complete'
            commands = [line.split(';')[0].strip().encode() + b'\n' for line in gcode if line.split(';')[0].strip()]
            assert [line for line in device.writes[before_print:] if line != b'?'] == commands

            device.acknowledge = False
            token = (await request(app, '/api/print-session'))['token']
            before_print = len(device.writes)
            running = await request(app, '/api/start-print', {'gcode': gcode, 'print_session': token})
            assert running['success']
            await wait_until(lambda: any(line.endswith(b'\n') for line in device.writes[before_print:]))
            running_token = {'print_session': running['print_session']}
            assert (await request(app, '/api/pause-print', running_token))['status']['paused']
            assert (await request(app, '/api/resume-print', running_token))['success']
            assert b'!' in device.writes[before_print:] and b'~' in device.writes[before_print:]
            # Hold the stream before stop so only realtime stop/sleep writes may follow.
            assert (await request(app, '/api/pause-print', running_token))['success']
            before_stop = len(device.writes)
            device.status_reports.put('Hold:1')
            assert (await request(app, '/api/stop-print', {})) == {'success': True, 'released': True}
            assert [line for line in device.writes[before_stop:] if line != b'?'] == [
                b'!', b'\x18', b'$SLP\n',
            ]
            assert not (await request(app, '/api/resume-print', running_token, expect=409))['success']

            device.acknowledge = True
            device.reset_alarm = 3
            token = (await request(app, '/api/print-session'))['token']
            before_resume = len(device.writes)
            restarted = await request(app, '/api/start-print', {
                'gcode': gcode, 'print_session': token, 'new_origin': True,
            })
            assert restarted['success'], restarted
            await wait_until(lambda: not engine.is_streaming)
            writes = [line for line in device.writes[before_resume:] if line != b'?']
            assert writes == [b'\x18', b'$X\n', b'G21 G90\n', b'G92 X0 Y0\n', *commands]

            await request(app, '/api/paper-bounds', {'action': 'first'})
            device.position = '100,100,0'
            await wait_until(lambda: engine.wpos[:2] == [100, 100])
            assert (await request(app, '/api/paper-bounds', {'action': 'second'}))['active']
            assert (await request(app, '/api/stop-print', {}))['released']
            assert (await request(app, '/api/paper-bounds'))['required']
            device.reset_alarm = 1
            token = (await request(app, '/api/print-session'))['token']
            before_fault = len(device.writes)
            blocked = await request(app, '/api/start-print', {
                'gcode': gcode, 'print_session': token, 'new_origin': True,
            }, expect=409)
            assert 'аппаратную ошибку' in blocked['error']
            assert engine.state == 'Alarm', engine.state
            assert [line for line in device.writes[before_fault:] if line != b'?'] == [b'\x18']
            assert (await request(app, '/api/paper-bounds'))['required']

            device.reset_alarm = None
            token = (await request(app, '/api/print-session'))['token']
            before_retry = len(device.writes)
            await request(app, '/api/start-print', {
                'gcode': gcode, 'print_session': token, 'new_origin': True,
            }, expect=409)
            assert all(line == b'?' for line in device.writes[before_retry:])

            # Acknowledging a genuine fault is still separate from a normal stop.
            await request(app, '/api/unlock', {})
            token = (await request(app, '/api/print-session'))['token']
            assert (await request(app, '/api/start-print', {
                'gcode': gcode, 'print_session': token, 'new_origin': True,
            }))['success']
            await wait_until(lambda: not engine.is_streaming)
            assert not (await request(app, '/api/paper-bounds'))['required']
        finally:
            engine.disconnect()

        # The same launcher configuration used by a packaged self-test blocks all serial opens.
        self_test_data = data / 'self-test'
        self_test_data.mkdir()
        configure_backend(backend, self_test_data, SOURCE, self_test=True)
        before_open = len(opened)
        blocked = await request(app, '/api/connect', {'port': 'COM8', 'baud': 115200})
        assert not blocked['success'] and len(opened) == before_open
    print('PASS: USB/Bluetooth, Python G-code, pause/resume, motor release, local restart, hardware alarm, bounds, isolation')


if __name__ == '__main__':
    with TemporaryDirectory(prefix='arctic-print-', dir=ROOT) as temporary:
        asyncio.run(main(Path(temporary)))
