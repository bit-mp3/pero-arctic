"""Exact page geometry, cache invalidation and bounded storage on large documents."""
import math
import unittest
from unittest.mock import patch

from test_ink_identity import ids
from test_ink_studio import engine, drawing
from page_ink import InkPages, Letter
from text_layout_cache import TextLayoutCache


class DeferredPagesTests(unittest.TestCase):
    def setUp(self):
        self.engine = engine()
        self.font = self.engine.fonts['one']
        self.font['glyphs'].update(a_v2=drawing(11, top=.75), a_v3=drawing(12, top=.9))
        for glyph in self.font['glyphs'].values():
            if glyph['strokes']:
                glyph.update(connections_enabled=True, in_point=[0, 0], out_point=[9, 2])
                glyph['strokes'].extend([[], [[1, 0], [3, 5]]])
        self.settings = ('one', 5, 9, 142, 88, 7, 9, 7, 7, False)
        self.human = dict(jitter_x=.82, jitter_y=.94, jitter_rot=.68,
                          jitter_size=.85, slant_degrees=12, waviness=.68)
        self.realism = dict(paragraph_indent=2, spacing_variation=.5, left_jitter=.6,
                            line_start_drift_mm=.8, line_waviness=.4, natural_typos=False)
        self.text = '\n'.join(['aaaaa bab 12 xy aab'] * 94)
        self.obstacles = []
        self.cache = TextLayoutCache()

    def cached(self):
        return self.cache.layout(self.engine, self.font, self.text, self.settings, self.obstacles,
                                 self.human, self.realism, defer_ink=True)

    def verify(self):
        expected, lines = self.engine.layout_text_pages(self.text, *self.settings, self.obstacles,
                                                        self.human, self.realism, return_lines=True)
        sheets, groups = self.cached()
        self.assertIsInstance(sheets, InkPages)
        self.assertEqual(len(expected), len(sheets))
        self.assertEqual(lines, [row for rows in groups.values() for row in rows])
        for page in [*range(len(sheets)-1, -1, -1), 0, -1]:
            self.assertEqual(expected[page], sheets[page], page)
            self.assertLessEqual(sheets.hot_points, sheets.MAX_HOT_POINTS)
            self.assertLessEqual(len(sheets.hot), sheets.MAX_HOT_PAGES)
        self.assertIs(self.cached()[0], sheets)
        return sheets

    def test_skip_offscreen_then_reuse_and_invalidate(self):
        original = Letter.draw
        with patch.object(Letter, 'draw', autospec=True, side_effect=original) as draw:
            pages, rows = self.cached()
            self.assertEqual(draw.call_count, 0)
            first = pages[0]
            count = draw.call_count
            self.assertGreater(count, 0)
            self.assertLess(count, len(self.text)//2)
            self.assertIs(first, self.cached()[0][0])
            self.assertEqual(draw.call_count, count)
        self.realism.update(layout_seed=12345)
        self.assertIsNot(self.cached()[0], pages)
        self.human.update(slant_degrees=-11)
        self.obstacles.append(dict(page=1, x=10, y=12, width=30, height=18, wrap_margin=2))
        self.verify()
        eager, _ = self.cache.layout(self.engine, self.font, self.text, self.settings,
                                     self.obstacles, self.human, self.realism)
        self.assertIs(type(eager), list)
        self.assertEqual(eager, self.cached()[0][:])

    def test_curve_alignment_styles_and_resume_after_edits(self):
        self.realism.update(ink_ids=ids(self.text), line_curve_up_mm=1, line_curve_down_mm=.6,
            paragraph_styles=[
                dict(align=('center', 'right', 'left', 'justify')[i % 4],
                     first_line_indent=i % 7, quote=i % 9 == 0, page_break_before=i % 19 == 0,
                     inline_runs=[dict(start=0, end=3, scale=1.28, bold=True, underline=True,
                                       italic=True)] if i % 7 == 0 else [])
                for i in range(94)])
        self.verify()
        self.assertIsNotNone(self.cache.entry[6])
        self.text = self.text[:900] + 'by' + self.text[902:]
        self.verify()
        self.realism.update(ink_ids=ids(self.text))
        self.verify()

    def test_python_fallback_guides_formulas_and_unicode(self):
        self.text = '\n'.join(['aaaa $x^2$ 🙂 12', '~aaa~ bbb', 'a aa b'] * 18)
        self.realism.update(_guide_step=7, _guide_origin=5, ink_ids=ids(self.text),
                            ink_studio={'flow': 50})
        with patch('rust_trajectory.glyph_transform', return_value=None):
            self.verify()

    def test_bounded_layout_beyond_5000_rows(self):
        self.text = 'aa\n' * 5100
        pages, _ = self.cached()
        self.assertIs(self.cached()[0], pages)
        self.assertEqual(len(pages.hot), 0)
        self.assertTrue(pages[-2])
        with patch.object(InkPages, 'MAX_BYTES', 1):
            self.realism.update(layout_seed=2929)
            self.assertTrue(self.cached()[0][0])
            self.assertIsNone(self.cache.entry)

    def test_many_short_notebook_paragraphs_and_cold_rows(self):
        self.assertTrue(self.cache.defer_for('a\n'*75))
        self.assertFalse(self.cache.defer_for('a few words'))
        self.assertTrue(self.cache.defer_for('xy'*1800))
        self.realism.update(ink_ids=ids(self.text))
        with patch.object(InkPages, 'MAX_BYTES', 2_000_000):
            sheets, rows = self.cached()
            self.assertIsNotNone(self.cache.entry)
            self.assertTrue(hasattr(rows, 'cost'))
            self.assertGreater(rows.cost, 0)
            self.assertIs(self.verify(), sheets)
            self.text = self.text[:1100] + 'xb' + self.text[1102:]
            self.realism.update(ink_ids=ids(self.text))
            self.verify()

    def test_compaction_reuses_exact_converged_spacing(self):
        self.realism.update(compact_lines=True, compact_gap_mm=.6)
        sheets = self.verify()
        spacing = self.cache.entry[4][0][0]['effective_line_spacing']
        self.settings = self.settings[:2] + (spacing,) + self.settings[3:]
        self.assertIs(self.cached()[0], sheets)
        self.verify()
        self.realism.update(compact_gap_mm=1.1)
        self.assertIsNot(self.cached()[0], sheets)

    def test_mixed_dense_pages_and_checkpoint_slices(self):
        for glyph in self.font['glyphs'].values():
            if glyph['strokes']:
                glyph['strokes'] = [[[i/5, math.sin(i)] for i in range(48)]]
        self.human['waviness'] = 0
        self.text = '\n'.join(['aaabbb abba aabbba abba abba aaababaaa baaba'] * 52)
        self.realism.update(ink_ids=ids(self.text), paragraph_styles=[
            dict(align='left' if i%8 == 0 else 'justify') for i in range(52)])
        pages = self.verify()
        self.assertTrue(any(not isinstance(raw, list) for raw in pages.raw))
        self.text = self.text[:1100] + 'xb' + self.text[1102:]
        self.realism.update(ink_ids=ids(self.text))
        self.verify()


if __name__ == '__main__':
    unittest.main()
