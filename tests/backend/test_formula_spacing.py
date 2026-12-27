import _app_paths  # Make source modules available to standalone runs.
import unittest

from formula_engine import HandwrittenFormulaLayout, formula_engine, parse_latex


class FormulaSpacingTest(unittest.TestCase):
    def setUp(self):
        self.formula_glyphs = {
            "y": {"width": 9, "strokes": [[[1, 13], [11, -3]]]},
            "A": {"width": 10, "strokes": [[[0, 0], [5, 20], [10, 0]]]},
            "₂": {"width": 7, "strokes": [[[0, -4], [6, 2]]]},
        }
        self.layout = HandwrittenFormulaLayout(self.formula_glyphs, cap_height=20)

    def test_subscripts_grow_without_moving_their_bottom(self):
        for expression, expected_height, bottom in (("y_A", 14.4, -5.6), ("y_2", 7.2, -4)):
            with self.subTest(expression=expression):
                result = self.layout.layout_tokens(parse_latex(expression))
                base, index = result["strokes"]
                bottom_of_index = min(y for _, y in index)
                self.assertAlmostEqual(bottom_of_index, bottom)
                self.assertAlmostEqual(max(y for _, y in index) - bottom_of_index, expected_height)
                self.assertGreater(min(x for x, _ in index), max(x for x, _ in base))

    def test_denominator_clears_the_lowest_point_of_the_bar(self):
        result = formula_engine.render_latex(
            r"\frac{A}{y_A}", font_glyphs=self.formula_glyphs, cap_height=20, glyph_size_mm=5,
        )
        self.assertTrue(result["success"], result)
        bar, _, *denominator = result["strokes"]
        lowest_bar = max(y for _, y in bar)
        highest_denominator = min(y for stroke in denominator for _, y in stroke)
        self.assertGreaterEqual(highest_denominator - lowest_bar, .499)


if __name__ == "__main__":
    unittest.main()
