"""A print must reach an in-memory GRBL controller while its history write waits."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter
from unittest.mock import patch

from test_native_print import MockGrbl, SOURCE, configure_backend, load_backend, request, wait_until


async def main(path):
    backend = load_backend()
    configure_backend(backend, path, SOURCE, self_test=False)
    app = backend.make_app()
    engine = backend.serial_engine
    device = MockGrbl(port=None, baudrate=115200, timeout=0.01, write_timeout=1)
    entered = Event()
    release = Event()
    saved = Event()
    snapshot = backend.document_store.snapshot

    def slow_snapshot(project, label, thumbnail):
        entered.set()
        if not release.wait(5):
            raise TimeoutError('Print failed to start while history was pending')
        result = snapshot(project, label, thumbnail)
        saved.set()
        return result

    backend.document_store.snapshot = slow_snapshot
    project = {'documentId': 'latency-check', 'text': 'Snapshot retains the printed text'}
    thumbnail = 'data:image/jpeg;base64,AA=='
    gcode = ['G21', 'G90', 'G94', 'G1 Z0 F800', 'G1 X10 Y10 F1200']
    with patch('serial.Serial', return_value=device):
        try:
            connected = await request(app, '/api/connect', {'port': 'COM8', 'baud': 115200})
            assert connected['success']
            token = (await request(app, '/api/print-session'))['token']
            before = len(device.writes)
            start = perf_counter()
            launched = await request(app, '/api/start-print', {
                'gcode': gcode, 'print_session': token, 'project': project,
                'page': 0, 'snapshot_thumbnail': thumbnail,
            })
            assert launched['success'], launched
            commands = [line.encode() + b'\n' for line in gcode]
            await wait_until(lambda: commands[-1] in device.writes[before:])
            latency_ms = (perf_counter() - start) * 1000
            await wait_until(entered.is_set)
            assert not saved.is_set() and not release.is_set()
            assert [data for data in device.writes[before:] if data != b'?'] == commands
            release.set()
            await wait_until(saved.is_set)
            revisions = backend.document_store.revisions(project['documentId'])
            assert len(revisions) == 1
            assert revisions[0]['label'] == 'Перед печатью'
            assert revisions[0]['thumbnail'] == thumbnail
            assert backend.document_store.load(revisions[0]['id']) == project
            await wait_until(lambda: not engine.is_streaming)
            print(f'PASS: G-code sent in {latency_ms:.0f} ms while the history write was blocked')
        finally:
            release.set()
            engine.disconnect()


if __name__ == '__main__':
    with TemporaryDirectory(prefix='arctic-start-history-') as temporary:
        asyncio.run(main(Path(temporary)))
