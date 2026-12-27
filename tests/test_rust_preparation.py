"""Verify the optional page mask against Python without connecting to a plotter."""
import json
import math
from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'source'
sys.path.insert(0, str(SOURCE))

import print_paths
import rust_trajectory
from gcode_engine import GCodeEngine, calculate


def reference(strokes):
    return [print_paths.simplify(stroke) for stroke in strokes if stroke]


class Compatibility(unittest.TestCase):
    def test_old_library_or_no_library(self):
        strokes = [[(i, 0), (i + .5, .01), (i + 1, 0)] for i in range(100)]
        function = rust_trajectory._mask_function
        self.addCleanup(function.cache_clear)
        for library in (object(), OSError('no library')):
            function.cache_clear()
            with patch.object(rust_trajectory, 'native', side_effect=[library]):
                self.assertIsNone(function())
                self.assertEqual(print_paths.prepare(strokes), reference(strokes))

    def test_small_input_iterators_and_invalid_coordinates(self):
        self.assertIsNone(rust_trajectory.preparation_mask([[[0, 0], [1, 1]]]))
        strokes = [[(0, 0), (1, 1), (2, 2)] for _ in range(100)]
        self.assertEqual(print_paths.prepare(iter(strokes)), reference(strokes))
        strokes[0] = [(0,), (1, 1, 1), (2, 2)]
        self.assertIsNone(rust_trajectory.preparation_mask(strokes))
        with self.assertRaises(ValueError):
            print_paths.prepare(strokes)


class PagePreparation(unittest.TestCase):
    def setUp(self):
        if rust_trajectory._mask_function() is None:
            self.skipTest('Build the library with pero_preparation_mask first')

    def check_paths(self, strokes):
        original = json.dumps(strokes)
        mask = rust_trajectory.preparation_mask(strokes)
        self.assertIsNotNone(mask)
        self.assertEqual(len(mask), sum(map(len, strokes)))
        self.assertIn(1, mask)
        self.assertIn(0, mask)
        expected = reference(strokes)
        actual = print_paths.prepare(strokes)
        self.assertEqual(actual, expected)
        self.assertEqual(json.dumps(actual), json.dumps(expected))
        self.assertEqual(json.dumps(strokes), original)
        self.assertIsNot(actual[0][0], next(s for s in strokes if s)[0])
        return mask

    def test_boundary_and_duplicate_retries(self):
        strokes = [
            [], [[0, -0.0], [.5, .02], [1, 0]], [],
            [[0, 0], [.4, .03], [.6, .03], [1, 0]],
            [[0, -0.0], [0, 0.0], [1, 0.0]], [[0, 0]], [],
        ]
        rng = Random(742)
        for height in (.02, math.nextafter(.02, 0), math.nextafter(.02, 1), .019, .021):
            for _ in range(25):
                strokes.append([(0, 0), (rng.random(), height), (1, 0)])
        strokes.extend([[(-2, -0.0), (x, y), (0, 0), (-2, -0.0)]
                        for x, y in ((-3, 0), (0, 0), (1, 0), (0, 1))])
        mask = self.check_paths(strokes)
        self.assertEqual([mask[i] for i in (0, 3, 7)], [2, 2, 2])
        for invalid in (math.inf, math.nan, 1_000_001, 10 ** 400):
            self.assertIsNone(rust_trajectory.preparation_mask(strokes + [[[invalid, 0]]]))

    def test_random_strokes_and_gcode(self):
        rng = Random(741)
        strokes = [[(round(rng.uniform(-2, 210), 3), round(rng.uniform(-2, 297), 3))
                    for _ in range(rng.randrange(3, 60))] for _ in range(200)]
        strokes += [[(0, 0), (1, 0), (2, 0)]]
        self.check_paths(strokes)
        self.check_commands(strokes, rotation=90, width=210, height=297,
                            initial_y=5, skew=.15, line_ranges=[(0, 100), (100, 200)])

    def check_commands(self, strokes, **kwargs):
        args = (strokes, GCodeEngine(), 8000, 10000, 0, 5)
        with patch.object(print_paths, 'preparation_mask', None):
            expected = calculate(*args, **kwargs)
        with patch.object(print_paths, 'preparation_mask',
                          wraps=rust_trajectory.preparation_mask) as mask:
            actual = calculate(*args, **kwargs)
            mask.assert_called_once()
        self.assertEqual(actual, expected)

    def test_real_handwriting(self):
        from font_engine import FontEngine
        fonts = SOURCE / 'fonts'
        engine = FontEngine(str(fonts), str(fonts / '__no_user_fonts__'))
        text = 'Конспект. Выберите почерк и проверьте печать. 12 и 34. $y=\\frac{2}{3}$\n' * 24
        page = engine.layout_text_pages(
            text, 'font_01', 5, 8, 210, 297, 12, 14, 12, 14, False, [],
            dict(jitter_x=.8, jitter_y=1, jitter_rot=.6, jitter_size=.5, waviness=.8),
            dict(layout_seed=1777, natural_typos=False),
        )[0]
        mask = self.check_paths(page)
        self.assertLess(mask.count(2), len(page) // 10)
        self.check_commands(page)


if __name__ == '__main__':
    unittest.main()
