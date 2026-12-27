"""Check that progress notifications leave the GRBL transport unchanged."""
from time import monotonic

from test_native_print import MockGrbl
from serial_engine import SerialEngine


def main():
    plotter = MockGrbl(port=None, baudrate=115200, timeout=0, write_timeout=0)
    plotter.port = 'COM8'
    plotter.dtr = plotter.rts = False
    plotter.open()
    engine = SerialEngine()
    engine.serial_port = plotter
    engine.is_connected = True
    engine.state = 'Idle'
    reports = []
    engine.on_progress = lambda progress: reports.append((monotonic(), progress))

    for count in (650, 12):
        reports.clear()
        plotter.writes.clear()
        commands = [f'G1 X{i % 100} Y{i // 100} F1200' for i in range(count)]
        assert engine.start_stream(commands)
        engine._stream_thread.join(timeout=5)
        assert not engine._stream_thread.is_alive()
        assert not engine.is_streaming
        assert engine.completed_lines == count
        assert [line for line in plotter.writes if line != b'?'] == [
            (command + '\n').encode('latin1') for command in commands
        ]
        assert reports[0][1]['completed'] == 1 and reports[0][1]['streaming']
        assert reports[-2][1]['completed'] == count and reports[-2][1]['streaming']
        assert reports[-1][1]['completed'] == count and not reports[-1][1]['streaming']
        print(f'{count} exact commands, {len(reports)} progress notifications')
        assert len(reports) < 30, len(reports)
        regular = reports[:-2]
        assert all(later[0] - earlier[0] >= 0.09 for earlier, later in zip(regular, regular[1:]))


if __name__ == '__main__':
    main()
