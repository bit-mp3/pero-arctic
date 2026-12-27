"""The optional fast path must be bit-for-bit reversible for all pen coordinates."""
import json
import math
import struct
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'source'))
from editor_wire import MIN_POINTS, TYPE, sheet_response


def decode(body):
    size, = struct.unpack_from('<I', body)
    data = json.loads(body[4:4+size])
    at = 4+size
    for part, key in ((data, 'editor_strokes'), (data, 'print_strokes'),
                      (data.get('neighbor_preview'), 'editor_strokes')):
        if part is None:
            continue
        paths = []
        for n in part[key]:
            paths.append([list(xy) for xy in struct.iter_unpack('<dd', body[at:at+16*n])])
            at += n*16
        part[key] = paths
    if at != len(body):
        raise AssertionError('Spare coordinates')
    return data


class WireTests(unittest.TestCase):
    def test_exact_coordinates_empty_paths_neighbor_and_gcode(self):
        points = [[-0.0, math.pi], [100.125, -1.7e-12], [1/3, 5/7]] * (MIN_POINTS//3+1)
        data = dict(editor_strokes=[points, [], [[3.5, 5.]]], print_strokes=[points[::-1]],
                    gcode_full=['G1 X1.745 F3000'], lines=[{'text': 'Буквы 🙂'}])
        for neighbor in (None, dict(editor_strokes=[[], points], lines=[])):
            if neighbor:
                data['neighbor_preview'] = neighbor
            response = sheet_response(data)
            self.assertEqual(response.content_type, TYPE)
            actual = decode(response.body)
            self.assertEqual(actual, data)
            self.assertEqual(math.copysign(1, actual['editor_strokes'][0][0][0]), -1.)
            self.assertIs(data['editor_strokes'][0], points)

    def test_plain_json_fallback(self):
        for strokes in ([], [[[1., 2.]]], [[[0., 1., 2.]] * MIN_POINTS]):
            data = dict(editor_strokes=strokes, print_strokes=[])
            response = sheet_response(data)
            self.assertEqual(response.content_type, 'application/json')
            self.assertEqual(json.loads(response.body), data)


if __name__ == '__main__':
    unittest.main()
