"""Transport and manual API regressions. All serial I/O stays in memory."""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_native_print import MockGrbl, SOURCE, configure_backend, load_backend, request, wait_until
from print_origin import prepare, release_motors
from print_session import PrintSession
from serial_engine import SerialEngine


class Device(MockGrbl):
    def __init__(self):
        super().__init__(port=None, baudrate=115200, timeout=.01, write_timeout=.1)
        self.dtr = self.rts = False
        self.port = 'COM8'
        self.fail_prefix = b''
        self.open()

    def write(self, data):
        if self.fail_prefix and data.startswith(self.fail_prefix):
            self.writes.append(data)
            self.incoming.put(b'error:9\n')
        else:
            super().write(data)


def connected():
    engine = SerialEngine()
    engine.serial_port = device = Device()
    engine.is_connected = True
    engine.port_name = device.port
    engine.state = device.state
    engine.on_log = lambda *_: None
    return engine, device


class PrintSafetyTest(unittest.TestCase):
    def setUp(self):
        self.engine, self.device = connected()

    def test_return_is_aborted_on_pen_error(self):
        self.engine.is_pen_down = True
        self.device.fail_prefix = b'G21 G90 G94 G1 Z'
        self.assertFalse(self.engine.return_to_zero())
        self.assertEqual(len(self.device.writes), 1)
        self.assertTrue(self.engine.is_pen_down)

    def test_stale_ack_does_not_mask_command_error(self):
        self.device.incoming.put(b'ok\n')
        self.device.fail_prefix = b'G21 G90 G94 G1 Z'
        self.assertFalse(self.engine.pen_down())
        self.assertFalse(self.engine.is_pen_down)
        self.assertTrue(self.engine.set_zero('XY'))

    def test_fault_after_pen_ack_blocks_return(self):
        write = self.device.write

        def delayed_alarm(data):
            write(data)
            if data.startswith(b'G21 G90 G94 G1 Z'):
                self.device.incoming.put(b'ALARM:1\n')

        self.device.write = delayed_alarm
        self.assertFalse(self.engine.return_to_zero())
        self.assertEqual(len(self.device.writes), 1)
        self.assertIn('ALARM:1', self.engine.last_error)

    def test_manual_reset_cannot_interrupt_the_queue(self):
        self.engine.is_streaming = True
        self.engine.stream_queue = ['G21']
        self.assertFalse(self.engine.soft_reset())
        self.assertFalse(self.device.writes)
        self.assertTrue(self.engine.is_streaming)
        self.assertEqual(self.engine.stream_queue, ['G21'])

    def test_terminal_failure_before_first_ack(self):
        self.device.fail_prefix = b'G21'
        events = []
        self.engine.on_progress = events.append
        self.assertTrue(self.engine.start_stream(['G21']))
        self.engine._stream_thread.join(2)
        self.assertFalse(self.engine._stream_thread.is_alive())
        self.assertEqual(len(events), 1)
        self.assertFalse(events[-1]['streaming'])
        self.assertTrue(events[-1]['failed'])
        self.assertFalse(events[-1]['cancelled'])
        self.assertEqual(events[-1]['total'], 1)
        self.assertEqual(events[-1]['completed'], 0)
        self.assertIn('error:9', events[-1]['error'])
        self.assertFalse(self.engine.stream_queue)
        self.assertEqual(self.device.writes[-2:], [b'!', b'\x18'])

    def test_unlock_while_released_keeps_the_next_print_origin(self):
        self.engine.state = self.device.state = 'Sleep'
        self.engine.released_port = self.engine.port_name
        self.assertFalse(self.engine.unlock())
        self.assertEqual(self.device.writes, [])
        self.assertIn('Sleep', self.engine.manual_error)
        self.assertEqual(self.engine.released_port, self.engine.port_name)
        self.engine.state = self.device.state = 'Alarm'
        self.assertTrue(self.engine.unlock())
        self.assertEqual(self.device.writes, [b'$X\n'])

    def test_unknown_alarm_does_not_authorize_unlock(self):
        self.device.state = 'Alarm'
        with self.assertRaises(ValueError):
            prepare(self.engine, self.engine.stop_generation, unlock_alarm=True)
        self.assertEqual(self.device.writes, [b'?'])

    def test_pressing_stop_cannot_authorize_an_existing_alarm(self):
        self.engine.state = self.device.state = 'Alarm'
        self.assertTrue(self.engine.stop_stream())
        with self.assertRaisesRegex(ValueError, 'до остановки'):
            release_motors(self.engine, self.engine.stop_generation)
        self.assertIsNone(self.engine.released_port)
        self.assertEqual(self.device.writes, [b'!', b'\x18'])

    def test_relative_job_does_not_rearm_a_reset_on_reconnect(self):
        with TemporaryDirectory() as folder:
            backend = SimpleNamespace(AUTOSAVE_FILE=Path(folder) / 'doc.json', serial_engine=self.engine)
            session = PrintSession(backend)
            self.assertTrue(session.begin(session.token()))
            self.engine.relative_job = 'paper-sample'
            self.assertTrue(session.complete())
            session = PrintSession(backend)
            self.assertEqual(session.phase, 'cancelled')
            self.assertFalse(self.engine._job_cancelled.is_set())

    def test_sleep_requires_prior_confirmed_release(self):
        self.device.state = 'Sleep'
        with self.assertRaises(ValueError):
            prepare(self.engine, self.engine.stop_generation, unlock_alarm=True)
        self.assertEqual(self.device.writes, [b'?'])

    def test_expected_sleep_and_alarm_can_be_recovered_once(self):
        self.assertTrue(self.engine.stop_stream())
        release_motors(self.engine, self.engine.stop_generation)
        self.device.reset_alarm = 3
        self.device.writes.clear()
        prepare(self.engine, self.engine.stop_generation, unlock_alarm=True)
        actions = [item for item in self.device.writes if item != b'?']
        self.assertEqual(actions, [b'\x18', b'$X\n', b'G21 G90\n', b'G92 X0 Y0\n'])
        self.device.writes.clear()
        self.device.state = 'Alarm'
        with self.assertRaises(ValueError):
            prepare(self.engine, self.engine.stop_generation, unlock_alarm=True)
        self.assertEqual(self.device.writes, [b'?'])

    def test_limit_alarm_during_wake_is_not_unlocked(self):
        self.assertTrue(self.engine.stop_stream())
        release_motors(self.engine, self.engine.stop_generation)
        self.device.status_reports.put('Sleep')
        self.device.status_reports.put('Alarm|Pn:X')
        self.device.writes.clear()
        with self.assertRaisesRegex(ValueError, 'Активен вход X'):
            prepare(self.engine, self.engine.stop_generation, unlock_alarm=True)
        self.assertNotIn(b'$X\n', self.device.writes)

    def test_release_is_preserved_across_app_restart_only_for_matching_board_and_port(self):
        with TemporaryDirectory() as folder:
            self.engine.board_id = 'a' * 64
            backend = SimpleNamespace(AUTOSAVE_FILE=Path(folder) / 'doc.json', serial_engine=self.engine)
            session = PrintSession(backend)
            self.engine.on_job_cancelled = session.cancel
            self.assertTrue(self.engine.stop_stream())
            release_motors(self.engine, self.engine.stop_generation)
            session.remember_release(self.engine.stop_generation)
            engine, device = connected()
            device.state = 'Sleep'
            backend.serial_engine = engine
            restarted = PrintSession(backend)
            self.assertFalse(engine._job_cancelled.is_set())
            self.assertEqual(restarted.phase, 'cancelled')
            engine.port_name = 'COM9'
            with self.assertRaises(ValueError):
                prepare(engine, engine.stop_generation, unlock_alarm=True)
            self.assertEqual(device.writes, [b'?'])
            engine.port_name = 'COM8'
            engine.board_id = 'b' * 64
            with self.assertRaises(ValueError):
                prepare(engine, engine.stop_generation, unlock_alarm=True)
            self.assertEqual(device.writes, [b'?', b'?'])
            engine.board_id = 'a' * 64
            prepare(engine, engine.stop_generation, unlock_alarm=True)
            self.assertEqual(device.writes.count(b'$X\n'), 1)

    def test_fragments_and_incomplete_ack(self):
        for fragment in (b'o', b'k\r\n', b'AL', b'ARM:1\r\n'):
            self.device.incoming.put(fragment)
        self.assertEqual(self.engine.read_report(), 'ok')
        self.assertEqual(self.engine.read_report(), 'ALARM:1')
        self.device.incoming.put(b'ok')
        with self.assertRaises(OSError):
            self.engine.read_report()

    def test_cancellation_does_not_authorize_resetting_a_new_port(self):
        device=Device()
        device.state='Run'
        engine=SerialEngine()
        engine.on_log=lambda *_:None
        engine._job_cancelled.set()
        with patch('serial.Serial',return_value=device),patch('serial.tools.list_ports.comports',return_value=[]):
            try:
                self.assertTrue(engine.connect('COM33'))
                self.assertFalse(engine.start_stream(['G21']))
            finally:
                engine.disconnect()
        self.assertEqual(set(device.writes),{b'?'})

    def test_explicit_millimetres_and_pen_mode(self):
        self.assertTrue(self.engine.jog(dx=1))
        self.assertTrue(self.engine.pen_up())
        self.assertEqual(self.device.writes,[b'$J=G21 G91 X1.000 F8000\n',b'G21 G90 G94 G1 Z0.00 F8000\n'])

    def test_corrupt_command_never_enters_the_queue(self):
        for commands in ('G21', [None], ['G21\nG90'], ['G0 ~'], ['G0 \x18'], ['G1 X☃']):
            with self.subTest(commands=commands):
                self.assertFalse(self.engine.start_stream(commands))
                self.assertFalse(self.device.writes)
                self.assertFalse(self.engine.is_streaming)


class PrintAsyncTest(unittest.IsolatedAsyncioTestCase):
    async def test_real_callback_chain_cancels_session_before_terminal_event(self):
        backend = load_backend()
        engine, device = connected()
        device.fail_prefix = b'G21'
        with TemporaryDirectory() as folder, patch.object(backend, 'serial_engine', engine):
            configure_backend(backend, Path(folder), SOURCE, self_test=False)
            app = backend.make_app()
            app.freeze()
            events = []
            engine.on_progress = lambda data: events.append((backend.job_session.phase, data))
            token = backend.job_session.token()
            await request(app, '/api/start-print', {'gcode': ['G21'], 'print_session': token})
            await wait_until(lambda: bool(events))
            engine._stream_thread.join(2)
            self.assertEqual(len(events), 1)
            phase, data = events[0]
            self.assertEqual(phase, 'cancelled')
            self.assertEqual((await request(app, '/api/print-session'))['phase'], 'cancelled')
            self.assertNotEqual(token, backend.job_session.token())
            self.assertTrue(data['failed'])
            self.assertIn('error:9', data['error'])
            self.assertFalse(data['streaming'])

    async def test_rejected_manual_operations_preserve_calibration(self):
        backend = load_backend()
        engine, device = connected()
        with TemporaryDirectory() as folder, patch.object(backend, 'serial_engine', engine):
            configure_backend(backend, Path(folder), SOURCE, self_test=False)
            app = backend.make_app()
            app.freeze()
            for action, pos in [('first', '0,0,0'), ('second', '150,20,0')]:
                engine._parse_status_report(f'<Idle|MPos:{pos}|WCO:0,0,0>')
                bounds = await request(app, '/api/paper-bounds', {'action': action})
                skew = await request(app, '/api/paper-skew', {'action': action})
            self.assertTrue(bounds['active'] and skew['active'])
            wco = list(engine.wco)
            self.assertTrue(backend.job_session.begin(backend.job_session.token()))
            for path, body in [('connect', {'port': 'COM9'}), ('disconnect', {}), ('reset', {}),
                               ('zero', {'axes': 'XY'}), ('command', {'cmd': 'G21'}),
                               ('paper-bounds', {'action': 'clear'}), ('paper-skew', {'action': 'clear'}),
                               ('paper-skew/jog', {'dy': 1})]:
                result = await request(app, '/api/' + path, body, expect=409)
                self.assertFalse(result['success'])
                self.assertEqual(engine.wco, wco)
                self.assertEqual(await request(app, '/api/paper-bounds'), bounds)
                self.assertEqual(await request(app, '/api/paper-skew'), skew)
            self.assertFalse(device.writes)
            self.assertTrue(backend.job_session.complete())
            device.fail_prefix = b'G92'
            failed = await request(app, '/api/zero', {'axes': 'XY'}, expect=409)
            self.assertIn('error:9', failed['error'])
            self.assertEqual(engine.wco, wco)
            self.assertEqual(await request(app, '/api/paper-bounds'), bounds)
            self.assertEqual(await request(app, '/api/paper-skew'), skew)
            device.fail_prefix = b'$J='
            failed = await request(app, '/api/paper-skew/jog', {'dx': 1}, expect=409)
            self.assertIn('error:9', failed['error'])
            self.assertEqual(backend.paper_skew.last_jog, 0)
            async with backend._connection_lock:
                before = list(device.writes)
                rejected = await request(app, '/api/paper-skew/jog', {'dx': 1}, expect=409)
                self.assertFalse(rejected['success'])
                self.assertEqual(before, device.writes)
            device.fail_prefix = b''
            self.assertTrue((await request(app, '/api/command', {'cmd': '?'}))['success'])
            self.assertEqual(await request(app, '/api/paper-bounds'), bounds)
            self.assertEqual(await request(app, '/api/paper-skew'), skew)
            self.assertTrue((await request(app, '/api/zero', {'axes': 'XY'}))['success'])
            self.assertIsNone(engine.wco)
            self.assertEqual(engine.last_work_position_time, 0)
            self.assertFalse((await request(app, '/api/paper-bounds'))['active'])
            self.assertFalse((await request(app, '/api/paper-skew'))['active'])

    async def test_cancel_reports_last_progress_and_stops_before_persisting(self):
        engine, device = connected()
        device.acknowledge = False
        events = []
        writes_at_cancel = []
        engine.on_progress = events.append
        engine.on_job_cancelled = lambda: writes_at_cancel.extend(device.writes)
        self.assertTrue(engine.start_stream(['G21', 'G90']))
        await wait_until(lambda: engine.sent_lines == 2)
        device.incoming.put(b'ok\n')
        await wait_until(lambda: bool(events))
        self.assertTrue(engine.stop_stream())
        engine._stream_thread.join(2)
        self.assertEqual(writes_at_cancel[-2:], [b'!', b'\x18'])
        self.assertEqual(sum(not event['streaming'] for event in events), 1)
        self.assertTrue(events[-1]['cancelled'])
        self.assertFalse(events[-1]['failed'])
        self.assertEqual((events[-1]['completed'], events[-1]['total']), (1, 2))
        self.assertFalse(engine.resume_stream())
        self.assertFalse(engine.stream_queue)
        self.assertEqual(engine.total_lines, 0)

    async def test_completion_timeout_excludes_paused_time(self):
        engine, device = connected()
        events = []
        engine.on_progress = events.append
        device.state = 'Run'
        offset = 0
        clock = SimpleNamespace(time=time.time, sleep=time.sleep, monotonic=lambda: time.monotonic() + offset)
        with patch('serial_engine.time', clock):
            self.assertTrue(engine.start_stream(['G21']))
            try:
                await wait_until(lambda: engine.completed_lines == 1 and device.writes.count(b'?') >= 2)
                self.assertTrue(engine.pause_stream())
                offset += 1200
                device.state = 'Idle'
                await asyncio.sleep(.25)
                self.assertTrue(engine.is_streaming)
                self.assertTrue(engine.resume_stream())
                await wait_until(lambda: not engine.is_streaming)
                engine._stream_thread.join(2)
                self.assertFalse(events[-1]['failed'])
                self.assertLess(events[-1]['elapsed'], 5.0)
            finally:
                if engine.is_streaming:
                    engine.stop_stream()
                    engine._stream_thread.join(2)

    async def test_manual_errors_preparation_block_and_immediate_stop(self):
        backend = load_backend()
        engine, device = connected()
        with TemporaryDirectory() as folder, patch.object(backend, 'serial_engine', engine):
            configure_backend(backend, Path(folder), SOURCE, self_test=False)
            app = backend.make_app()
            app.freeze()
            engine.is_connected = False
            configured = await request(app, '/api/pen', {'up_z': 1.0, 'down_z': 5.5})
            self.assertEqual(configured['pen_down_z'], 5.5)
            self.assertFalse(device.writes)
            disconnected = await request(app, '/api/pen', {'action': 'up'}, expect=409)
            self.assertFalse(disconnected['success'])
            engine.is_connected = True
            for path, body in [('pen', {'up_z': 'nan', 'down_z': 1.0}), ('jog', {'dy': 'Infinity'}),
                               ('zero', {'axes': 'ABC'}), ('return-zero', {'feed': 0})]:
                result = await request(app, '/api/' + path, body, expect=400)
                self.assertFalse(result['success'])
            self.assertEqual(engine.pen_down_z, 5.5)
            self.assertFalse(device.writes)
            for path, body, command in [
                ('jog', {'dx': 1}, b'$J'), ('pen', {'action': 'down'}, b'G21 G90 G94 G1 Z'),
                ('zero', {'axes': 'XY'}, b'G92'), ('return-zero', {}, b'G21 G90 G94 G1 Z'),
                ('unlock', {}, b'$X'), ('command', {'cmd': 'G21'}, b'G21'),
                ('jog', {'raw_cmd': 'G21'}, b'G21'),
            ]:
                device.writes.clear()
                device.fail_prefix = command
                result = await request(app, '/api/' + path, body, expect=409)
                self.assertFalse(result['success'])
                self.assertIn('error:9', result['error'])
                self.assertEqual(len(device.writes), 1)
            device.writes.clear()
            device.fail_prefix = b''
            self.assertTrue(backend.job_session.begin(backend.job_session.token()))
            for path, body in [('connect', {'port': 'COM9'}), ('disconnect', {}), ('reset', {}),
                               ('unlock', {}), ('pen', {'up_z': 9}), ('pen', {'action': 'down'}),
                               ('zero', {'axes': 'XY'}), ('jog', {'dx': 1}), ('return-zero', {}),
                               ('command', {'cmd': 'G21'})]:
                result = await request(app, '/api/' + path, body, expect=409)
                self.assertFalse(result['success'])
                self.assertFalse(device.writes)
            self.assertTrue(backend.job_session.complete())
            self.assertTrue((await request(app, '/api/pen', {'action': 'down'}))['pen_down'])
            status = await request(app, '/api/command', {'cmd': '?'})
            self.assertIn('<Idle', status['response'])
            self.assertTrue(status['success'])
            device.writes.clear()
            device.acknowledge = False
            pending = asyncio.create_task(request(app, '/api/return-zero', {}, expect=409))
            await wait_until(lambda: bool(device.writes))
            token = backend.job_session.token()
            delayed = await request(app, '/api/start-print', {'gcode': ['G21'], 'print_session': token}, expect=409)
            self.assertFalse(delayed['success'])
            started = time.monotonic()
            response = await request(app, '/api/stop-print', {})
            self.assertTrue(response['released'])
            self.assertLess(time.monotonic() - started, .8)
            self.assertFalse((await pending)['success'])
            self.assertEqual([cmd for cmd in device.writes if cmd != b'?'],
                             [b'G21 G90 G94 G1 Z1.00 F8000\n', b'!', b'\x18', b'$SLP\n'])


if __name__ == '__main__':
    unittest.main()
