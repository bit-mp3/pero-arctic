"""The editor can compile another page while GRBL keeps the first page's job."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_native_print import MockGrbl, SOURCE, configure_backend, load_backend, request, wait_until


async def main(path):
    backend = load_backend()
    configure_backend(backend, path, SOURCE, self_test=False)
    app = backend.make_app()
    engine = backend.serial_engine
    device = MockGrbl(port=None, baudrate=115200, timeout=0.01, write_timeout=1)
    device.acknowledge = False
    payload = {
        'page': {'width': 202, 'height': 16, 'margin_left': 2, 'margin_right': 2,
                 'margin_top': 2, 'margin_bottom': 2},
        'text': {'content': 'Первый лист\nЗдесь печатается первый лист\nВторой лист',
                 'font_id': 'font_01', 'size': 5, 'line_spacing': 8},
        'realism': {'paragraph_indent': 0, '_guide_step': 8, '_guide_origin': 2},
        'machine': {'pen_up_z': 1.75, 'pen_down_z': 4.25, 'pen_speed': 4200},
        'editor_response': True,
    }
    other_page = {**payload, 'active_page_idx': 1,
                  'machine': {'pen_up_z': 2.50, 'pen_down_z': 3.75, 'pen_speed': 3100}}
    realtime_commands = {b'?', b'!', b'~'}

    with patch('serial.Serial', return_value=device):
        try:
            connected = await request(app, '/api/connect', {'port': 'COM8', 'baud': 115200})
            assert connected['success']
            first = await request(app, '/api/compile-document', payload)
            assert first['success'] and first['current_page'] == 1 and first['total_pages'] == 2
            commands = [line.split(';')[0].strip() for line in first['gcode_full']]
            expected = [line.encode() + b'\n' for line in commands if line]
            token = (await request(app, '/api/print-session'))['token']
            before_print = len(device.writes)
            start = await request(app, '/api/start-print', {
                'gcode': first['gcode_full'], 'page': 0, 'print_session': token,
            })
            assert start['success']
            active_token = {'print_session': start['print_session']}
            await wait_until(lambda: engine.sent_lines > 0)
            assert engine.sent_lines < len(expected), 'Must test a partly sent job'
            active_queue = engine.stream_queue

            second = await request(app, '/api/compile-document', other_page)
            assert second['success'] and second['current_page'] == 2
            assert second['gcode_full'] != first['gcode_full']
            assert engine.is_streaming and not engine.is_paused
            assert engine.stream_queue is active_queue
            assert (engine.pen_up_z, engine.pen_down_z, engine.pen_speed) == (1.75, 4.25, 4200)

            assert (await request(app, '/api/pause-print', active_token))['success']
            paused_preview = await request(app, '/api/compile-document', other_page)
            assert paused_preview['gcode_full'] == second['gcode_full']
            assert engine.is_streaming and engine.is_paused and engine.stream_queue is active_queue
            rejected = await request(app, '/api/start-print', {
                'gcode': second['gcode_full'], 'page': 1, **active_token,
            }, expect=409)
            assert not rejected['success'] and 'Печать уже выполняется' in rejected['error']
            assert engine.is_paused and engine.stream_queue is active_queue

            # Release acknowledgements for commands already buffered in the mock.
            queued = [line for line in device.writes[before_print:] if line not in realtime_commands]
            for _ in queued:
                device.incoming.put(b'ok\n')
            device.acknowledge = True
            assert (await request(app, '/api/resume-print', active_token))['success']
            await wait_until(lambda: not engine.is_streaming)
            assert (await request(app, '/api/print-session'))['phase'] == 'complete'
            actual = [line for line in device.writes[before_print:] if line not in realtime_commands]
            assert actual == expected
            print(f'PASS: {len(expected)} first-page commands unchanged after editor page switch, pause and rejected second start')
        finally:
            engine.disconnect()


if __name__ == '__main__':
    with TemporaryDirectory(prefix='arctic-print-page-') as temporary:
        asyncio.run(main(Path(temporary)))
