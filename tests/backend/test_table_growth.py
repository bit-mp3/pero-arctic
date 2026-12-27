"""Sizes from real glyph advances, no plotter needed."""
from _app_paths import SOURCE
import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from table_engine import TableError, fit_rows, render_segment, table_engine
from table_studio import _preview

VALUE = 'Сопротивление цепи постоянного тока'
FONTS = SOURCE / 'fonts'
PAPER = dict(width=210, height=297, margin_top=10, margin_bottom=10)


def sample(rows=None, widths=None, **extra):
    rows = rows or [[VALUE]]
    widths = widths or [20]
    return dict(dict(rows=len(rows), cols=len(widths), cells_data=rows, col_widths_mm=widths,
                     header_rows=0, row_height_mm=8, font_size_mm=5, x=10, y=10), **extra)


class TableGrowth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.font = json.loads((FONTS / 'font_01.json').read_text('utf-8'))
        cls.glyphs, cls.cap = cls.font['glyphs'], cls.font['cap_height']
        cls.backend = SimpleNamespace(font_engine=SimpleNamespace(get_font=lambda _: cls.font))

    def test_long_cell_keeps_requested_size_and_source(self):
        for copies, original in ((1, 2.12), (6, .68)):
            with self.subTest(copies=copies):
                source = sample([[' '.join([VALUE]*copies)]])
                unchanged = copy.deepcopy(source)
                body = dict(table=source, page=PAPER)
                before = _preview(body, self.backend)
                self.assertAlmostEqual(before['smallest_font_mm'], original, places=2)
                self.assertEqual(before['reduced_cells'], 1)
                result = _preview(dict(body, fit_rows=True), self.backend)
                self.assertEqual(source, unchanged)
                self.assertEqual(result['smallest_font_mm'], 5.)
                self.assertEqual(result['reduced_cells'], 0)
                self.assertGreater(result['row_heights_mm'][0], 8)
                applied = dict(source, row_heights_mm=result['row_heights_mm'])
                segments = table_engine.layout_pages([applied], self.glyphs, self.cap, [], PAPER)
                self.assertEqual(table_engine.render_page(segments[0])[0], result['strokes'])
                self.assertEqual(fit_rows(applied, self.glyphs, self.cap)['row_heights_mm'],
                                 result['row_heights_mm'])

    def test_all_bundled_handwriting_and_multiline_content(self):
        src = sample([[VALUE, 'u\n\nU', 'д1н?'], ['x','',VALUE]], [40,12,24],
                     double_header=True, header_rows=1, row_height_mm=6)
        paths = sorted(FONTS.glob('font_*.json'))
        self.assertGreaterEqual(len(paths), 10)
        for path in paths:
            with self.subTest(font=path.stem):
                f = json.loads(path.read_text('utf-8'))
                args = f['glyphs'], f['cap_height']
                grown = fit_rows(src, *args)
                parts = table_engine.layout_pages([grown], *args, [], PAPER)
                for segments in parts.values():
                    rendered = render_segment(segments[0])
                    self.assertEqual(rendered['reduced_cells'], 0)
                    self.assertAlmostEqual(rendered['smallest_font_mm'], 5)

    def test_pagination_merges_header_and_unchanged_columns(self):
        template = [['Параметр', ''], [VALUE, '1'], ['', '2']]
        source = sample([template[0]] + template[1:]*6, [20, 12], header_rows=1,
                        merges=[dict(r=0, c=0, rows=1, cols=2)] +
                               [dict(r=r, c=0, rows=2, cols=1) for r in range(1,13,2)])
        grown = fit_rows(source, self.glyphs, self.cap)
        self.assertEqual(grown['merges'], source['merges'])
        self.assertEqual(grown['cells_data'], source['cells_data'])
        self.assertEqual(grown['col_widths_mm'], source['col_widths_mm'])
        paper = dict(PAPER, height=88)
        parts = table_engine.layout_pages([grown], self.glyphs, self.cap, [], paper)
        self.assertGreater(len(parts), 1)
        written = []
        for segments in parts.values():
            section = segments[0]
            self.assertEqual(section.rows[0], 0)
            for idx in section.rows[1:]:
                self.assertIn(idx + (1 if idx % 2 else -1), section.rows)
            self.assertLessEqual(section.y + section.position()['height'], 78.001)
            self.assertEqual(render_segment(section)['reduced_cells'], 0)
            written += section.rows[1:]
        self.assertEqual(written, list(range(1,13)))

    def test_wide_rows_do_not_shrink_and_blank_rows_keep_size(self):
        s = sample([['X'], [''], ['abc']], [32], row_heights_mm=[32, 4, 17])
        self.assertEqual(fit_rows(s, self.glyphs, self.cap)['row_heights_mm'], [32,4,17])

    def test_form_is_locked_even_on_direct_request(self):
        s = sample(draw_grid=False)
        body = dict(page=PAPER, table=s)
        self.assertEqual(_preview(body, self.backend)['height_mm'], 8)
        with self.assertRaisesRegex(TableError, 'бланка'):
            _preview(dict(body, fit_rows=True), self.backend)
        self.assertEqual(_preview(body, self.backend)['height_mm'], 8)

    def test_explicit_clip_preserves_full_text_and_all_strokes_of_first_line(self):
        source = sample([['Число\nВторое\nТретье']], [35], draw_grid=False, row_height_mm=9)
        before = copy.deepcopy(source)
        all_text = _preview(dict(page=PAPER,table=source), self.backend)
        self.assertEqual(all_text['reduced_cells'], 1)
        first = _preview(dict(page=PAPER, table=dict(source,cells_data=[['Число']])), self.backend)
        out = _preview(dict(page=PAPER,table=dict(source,clip_lines=True)), self.backend)
        self.assertEqual(out['reduced_cells'], 0)
        self.assertEqual(out['clipped_cells'], ['A1'])
        self.assertFalse(out['omitted_cells'])
        self.assertEqual(out['strokes'], first['strokes'])
        self.assertEqual(out['smallest_font_mm'], 5)
        self.assertEqual(source, before)

    def test_report_empty_clipped_cell_and_default_fitting(self):
        source = sample([['А']], [.6], row_height_mm=.5, draw_grid=False)
        out = _preview(dict(page=PAPER, table=dict(source,clip_lines=True)), self.backend)
        self.assertEqual(out['omitted_cells'], ['A1'])
        self.assertFalse(out['strokes'])
        for flag in (None, False, 'false', 1):
            full = _preview(dict(page=PAPER, table=dict(source,clip_lines=flag)), self.backend)
            self.assertTrue(full['strokes'])
            self.assertEqual(full['reduced_cells'], 1)

    def test_impossible_size_explains_location_and_leaves_contents_intact(self):
        s = sample([[''] * 26 + ['A']], [2.] * 26 + [.6])
        with self.assertRaisesRegex(TableError, 'AA1'):
            fit_rows(s, self.glyphs, self.cap)
        s = sample([['\n'.join([VALUE]*19)]])
        src = copy.deepcopy(s)
        with self.assertRaisesRegex(TableError, 'Строка 1'):
            _preview(dict(page=PAPER, table=s, fit_rows=True), self.backend)
        self.assertEqual(s, src)


if __name__ == '__main__':
    unittest.main()
