"""Line profile parity, spacing and fallback without any hardware access."""
import json
import math
from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'source'
sys.path.insert(0, str(SOURCE))

import line_compaction as lc
import rust_trajectory as rt


class ProfileCompatibility(unittest.TestCase):
    def test_previous_library_and_no_library(self):
        strokes = [[(i / 10, i / 30) for i in range(60)]]
        self.addCleanup(rt._profile_function.cache_clear)
        for library in (object(), OSError('no library')):
            rt._profile_function.cache_clear()
            with patch.object(rt, 'native', side_effect=[library]):
                self.assertIsNone(rt._profile_function())
                self.assertEqual(lc.profile(strokes, .75), lc._python_profile(strokes, .75))

    def test_generators_and_small_rows(self):
        for strokes in ([], [[]], [[[-1., 0.]]], [[(0., -0.), (0., 0.)]]):
            self.assertEqual(lc.profile(iter(strokes)), lc._python_profile(strokes))
            self.assertEqual(lc.profile(strokes), lc._python_profile(strokes))


class LineProfile(unittest.TestCase):
    def setUp(self):
        if rt._profile_function() is None:
            self.skipTest('Build the library with pero_line_profile first')

    def check_profile(self, strokes, padding):
        actual = rt.line_profile(strokes, padding, lc.BIN)
        self.assertIsNotNone(actual)
        expected = lc._python_profile(strokes, padding)
        # Compare insertion order, decimal precision and the sign of zero.
        self.assertEqual(json.dumps(actual), json.dumps(expected))

    def test_boundaries_and_negative_keys(self):
        strokes = [[], [(12.5, -0.0)], [(12.5, 0.0)], [(9., 7.), (-5., 3.)]]
        for x in (-5.5, -.5, -0., 0., .5, 1., 3.5):
            left = math.nextafter(x, -math.inf)
            right = math.nextafter(x, math.inf)
            strokes.extend([
                [(x, 0.), (x, -2.), (x, -2.)], [(right, .7), (left, 4.)],
                [(x, .1), (x + 1e-9, 1.), (x - 1e-9, -1.)],
            ])
        for padding in (0, .15, .5, math.nextafter(.5, 1.), .65, 1.75, 32):
            self.check_profile(strokes, padding)

    def test_random_profiles(self):
        rng = Random(765)
        for _ in range(30):
            strokes = [[(rng.uniform(-5, 5), rng.uniform(-5, 297))
                        for _ in range(rng.randrange(3, 10))] for _ in range(12)]
            self.check_profile(strokes, rng.choice((0., .5, .65, 1.45)))

    def test_unsupported_values_use_reference(self):
        base = [[(1., 2.)] * 40]
        for strokes, padding in (
            (base + [[(0, 3)]], .15),
            (base + [[(1_000_001., 1.)]], .5),
            (base + [[(1500., 2.)]], .5),
            (base, -.5),
            (base, 32.5),
        ):
            self.assertIsNone(rt.line_profile(strokes, padding, lc.BIN))
            self.assertEqual(json.dumps(lc.profile(strokes, padding)),
                             json.dumps(lc._python_profile(strokes, padding)))

    def test_real_compaction_keeps_each_page_and_line(self):
        from font_engine import FontEngine
        fonts = SOURCE / 'fonts'
        engine = FontEngine(str(fonts), str(fonts / '__no_user_fonts__'))
        text = ('Проверка строк 12 и 34.\n\nФормула $y=\\frac{2}{3}$ и x².\n' * 8)
        args = (text, 'font_01', 5, 8, 140, 72, 10, 8, 10, 8, False, [],
                dict(jitter_x=.8, jitter_y=1, jitter_rot=.6, jitter_size=.5, waviness=.8),
                dict(compact_lines=True, compact_gap_mm=.8, layout_seed=1777,
                     natural_typos=False, paragraph_styles=[dict(quote_line=True)]))
        with patch.object(lc, 'line_profile', None):
            expected = engine.layout_text_pages(*args, return_lines=True)
        with patch.object(lc, 'line_profile', wraps=rt.line_profile) as native:
            actual = engine.layout_text_pages(*args, return_lines=True)
            self.assertGreater(native.call_count, 0)
        self.assertGreater(len(actual[0]), 1)
        self.assertEqual(actual, expected)


if __name__ == '__main__':
    unittest.main()
