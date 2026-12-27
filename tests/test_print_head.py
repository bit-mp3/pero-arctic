"""Exercise GRBL work coordinates without opening a serial port."""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'source'))
from paper_bounds import paper_geometry, transform
from serial_engine import SerialEngine


class PrintHeadTest(unittest.TestCase):
    def setUp(self):
        self.engine = SerialEngine()
        self.engine.is_connected = True

    def head(self, report):
        self.engine._parse_status_report(report)
        return self.engine.get_status()['print_head']

    def test_machine_position_requires_offset(self):
        self.assertIsNone(self.head('<Run|MPos:150,60,0>'))
        self.assertEqual(self.head('<Run|MPos:150,60,0|WCO:100,40,0>'), [50, 20])
        self.assertEqual(self.head('<Run|MPos:152,63,0>'), [52, 23])
        self.engine.wco = None
        self.engine.last_work_position_time = 0
        self.assertIsNone(self.head('<Run|MPos:155,64,0>'))

    def test_work_position_and_stale_status(self):
        self.assertEqual(self.head('<Hold:0|WPos:12.345,4,-1|FS:0,0>'), [12.345, 4])
        self.engine.last_work_position_time = time.time() - 3
        self.assertIsNone(self.engine.get_status()['print_head'])
        self.engine.is_connected = False
        self.assertIsNone(self.head('<Run|WPos:12.345,4,-1>'))

    def test_reflected_bounded_job_reports_preview_coordinates(self):
        first, second, margin = [80, 100], [-30, 200], 2
        _, self.engine.preview_bounds_frame = paper_geometry(first, second, margin)
        commands = transform(['G1 X12.5 Y17.25 F800'], first, second, margin)
        self.assertEqual(commands[-1], 'G1 X65.500 Y119.250 F800')
        self.assertEqual(self.head('<Run|WPos:65.5,119.25,0>'), [12.5, 17.25])


if __name__ == '__main__':
    unittest.main()
