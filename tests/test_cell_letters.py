"""Strict grid placement, handwriting and sketch-to-job equivalence."""
import asyncio
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_native_print import SOURCE, configure_backend, load_backend, request
from cell_letters import CellLimit, layout
from font_engine import FontEngine
from technical_letters import alphabet


class CellLetterTests(unittest.TestCase):
    def setUp(self):
        self.fonts = {'my': {'cap_height': 20, 'glyphs': {
            'А': {'strokes': [[[-10, -5], [6, 20], [28, 4]]]},
            'А_v2': {'strokes': [[[0, -5], [7, 18], [9, 2]]]},
            'x': {'strokes': [[[-15, 20], [16, -100]]]},
            '.': {'strokes': [[[0, 0]]]},
            '2': {'strokes': [[[0, 20], [12, 0]]]},
            '?': {'strokes': [[[0, 20], [3, 0]]]},
        }}}

    def shape(self, text, **opts):
        return layout(dict(text=text, font_id='my', **opts), self.fonts)

    def assert_slot(self, stroke, col, row, pitch=5, density=1):
        self.assertGreaterEqual(len(stroke), 2)
        for x, y in stroke:
            self.assertTrue(col*pitch/density < x < (col+1)*pitch/density, (col, row, x))
            self.assertTrue(row*pitch < y < (row+1)*pitch, (col, row, y))

    def test_strict_cells_at_every_supported_pitch(self):
        for step in (1, 2.5, 5, 5.555, 8, 50):
            for density in (1, 2):
                obj = self.shape('Аx.2'*4, columns=3, step=step, density=density, fill=90)
                self.assertEqual(obj['drawn'], 16)
                self.assertEqual(obj['missing'], [])
                for i, stroke in enumerate(obj['strokes']):
                    row, col = divmod(i, 3 * density)
                    self.assert_slot(stroke, col, row, step, density)
                    self.assertNotEqual(stroke[0], stroke[-1])

    def test_tabs_blank_lines_exact_wrap_crlf_and_trailing_space(self):
        obj = self.shape(' АА2\r\n\r\nА\t2 \nx\u00a0.', columns=2, density=2, stride=2)
        self.assertEqual(obj['rows'], 9)
        self.assertEqual(obj['lines'], 5)
        self.assertEqual((obj['width'], obj['height']), (10, 45))
        expected = [(1, 0), (2, 0), (3, 0), (0, 4), (1, 6), (0, 8), (2, 8)]
        self.assertEqual(len(obj['strokes']), len(expected))
        for stroke, (col, row) in zip(obj['strokes'], expected):
            self.assert_slot(stroke, col, row, density=2)
        self.assertEqual(self.shape('АА\n', columns=2)['rows'], 2)
        self.assertEqual(self.shape('АА', columns=2)['rows'], 1)

    def test_missing_slots_and_scripts(self):
        obj = self.shape('А🙂2🙂₂', columns=2, density=2)
        self.assertEqual(obj['missing'], ['🙂'])
        self.assertEqual(obj['gaps'], [[1, 0], [3, 0]])
        self.assertEqual(len(obj['strokes']), 3)
        self.assert_slot(obj['strokes'][1], 2, 0, density=2)
        self.assert_slot(obj['strokes'][2], 0, 1, density=2)
        self.assertEqual(self.shape('x\x00x')['gaps'], [[1, 0]])
        self.assertEqual(self.shape('Е\u0308', kind='draft')['strokes'], self.shape('Ё', kind='draft')['strokes'])
        self.assertFalse(self.shape('x²\t$\\frac{3}{2}$\n ± 0,5° ⌀12', kind='draft')['missing'])

    def test_draft_alphabet_never_touches_neighboring_slots(self):
        text = ''.join(alphabet())
        for kind in ('draft', 'slant'):
            for density in (1, 2):
                obj = self.shape(text, kind=kind, density=density, step=4.75, columns=20)
                self.assertEqual(obj['missing'], [])
                start = 0
                for i, ch in enumerate(text):
                    row, col = divmod(i, 20*density)
                    for _ in alphabet()[ch]:
                        self.assert_slot(obj['strokes'][start], col, row, 4.75, density)
                        start += 1
                self.assertEqual(start, len(obj['strokes']))

    def test_variants_height_grids_and_reopen(self):
        before = deepcopy(self.fonts)
        obj = self.shape('ААА\nАА', columns=3)
        self.assertNotEqual(obj['strokes'][0], self.shape('ААА\nАА', columns=3, cycle=1)['strokes'][0])
        self.assertEqual(layout(obj['settings'], self.fonts), obj)
        grid = self.shape('ААА\nАА', columns=3, grid=True)
        self.assertEqual(grid['strokes'][:5], obj['strokes'])
        self.assertEqual(len(grid['strokes']), 5+4+3)
        self.assertEqual(grid['strokes'][-1], [[0, 10], [15, 10]])
        for fill in (35, 60, 85):
            shape = self.shape('H', kind='draft', fill=fill)
            yy = [p[1] for s in shape['strokes'] for p in s]
            self.assertAlmostEqual(max(yy)-min(yy), 5*fill/100)
        self.assertEqual(self.fonts, before)

    def test_invalid_and_oversized_inputs_do_not_silently_truncate(self):
        for params in [dict(text=' '), dict(text='A'*2049), dict(step=float('nan')), dict(step=False),
                       dict(step=0), dict(step=51), dict(density=1.5), dict(columns=0),
                       dict(kind='url'), dict(stride=3), dict(fill=100), dict(seed=-1)]:
            with self.assertRaises(ValueError):
                layout({'text':'А','font_id':'my', **params}, self.fonts)
        with self.assertRaises(CellLimit):
            self.shape('А'*1024, columns=1)
        with self.assertRaises(LookupError):
            layout({'text':'x','font_id':'does-not-exist'}, self.fonts)

    def test_shipped_fonts_and_ordinary_text_unchanged(self):
        engine = FontEngine(str(SOURCE / 'fonts'), 'no-users')
        engine.load_all_fonts()
        def body():
            return engine.layout_text_pages('Пример 123', 'font_01', 5, 9, 210, 297, 0, 0, 0, 0,
                                            False, [], {}, dict(paragraph_indent=0))
        before = body()
        for name, font in engine.fonts.items():
            source = ''.join(k for k in font['glyphs'] if len(k)==1 and not k.isspace())
            sample = layout({'font_id':name,'text':source[:2048],'density':2,'columns':18}, engine.fonts)
            for stroke in sample['strokes']:
                x0,y0 = stroke[0]
                self.assert_slot(stroke, int(x0//2.5), int(y0//5), density=2)
        # Font 1 has a nominal height of 20 units but digits around 7.5 units.
        # Their real height must follow the setting, even with those metrics.
        for ch in 'АБВ0123456789':
            for step, fill in ((5,68), (5.5,72), (8,50)):
                obj = layout(dict(font_id='font_01', text=ch, step=step, fill=fill),engine.fonts)
                ys = [xy[1] for stroke in obj['strokes'] for xy in stroke]
                self.assertAlmostEqual(max(ys)-min(ys),step*fill/100,places=3)
                self.assertAlmostEqual((max(ys)+min(ys))/2,step/2,places=3)
        self.assertEqual(before, body())

    def test_api_round_trip_through_regular_job(self):
        async def run(folder):
            backend = load_backend()
            configure_backend(backend, folder, SOURCE, self_test=True)
            app = backend.make_app()
            url = '/api/document/cell-letters'
            before = await request(app, '/api/fonts')
            self.assertFalse((await request(app, url, {'text':'abc','font_id':'absent'}, expect=400))['success'])
            self.assertFalse((await request(app, url, {'text':'X','kind':'draft','density':6}, expect=400))['success'])
            for kind in ('hand', 'draft'):
                data = dict(kind=kind, font_id='font_01', text='Аа Бб Вв\n123 456', columns=5, step=5.5,
                            density=2, stride=2, grid=kind=='draft')
                obj = await request(app, url, data)
                self.assertEqual(obj['missing'], [])
                shape = dict(id='sample', page=1, x=11, y=16.5, width=obj['width'], height=obj['height'],
                             orig_width=obj['width'], orig_height=obj['height'], strokes=obj['strokes'],
                             vector=dict(type='cell-letters', settings=obj['settings']), wrap=True)
                doc = dict(active_page_idx=1, text=dict(content=''), sketches=[shape])
                preview = await request(app, '/api/compile-document', {**doc,'view_only':True})
                job = await request(app, '/api/compile-document', doc)
                self.assertTrue(job['gcode_full'])
                self.assertEqual(job['editor_strokes'], preview['editor_strokes'])
                expected = [[[round(x+11,3), round(y+16.5,3)] for x,y in s] for s in obj['strokes']]
                self.assertEqual(job['editor_strokes'], expected)
                grid_zero = dict(pitch=5.5, column=2, row=3)
                local = await request(app, '/api/compile-document', {**doc,'page':dict(grid_zero=grid_zero)})
                for payload, raw in [(job, expected), (local, obj['strokes'])]:
                    # The normal optimiser removes redundant points. Every
                    # retained drawing coordinate must still match its slot.
                    paths = payload['print_strokes']
                    self.assertEqual(len(paths), len(raw))
                    for actual, original in zip(paths, raw):
                        self.assertEqual([actual[0],actual[-1]], [original[0],original[-1]])
                        self.assertTrue(all(pt in original for pt in actual))
                    xy = [[float(v[1:]) for v in line.split()[1:3]]
                          for line in payload['gcode_full'] if line.startswith('G1 X')]
                    self.assertEqual(xy[:-1], [pt for path in paths for pt in path])
                doc.update(active_page_idx=0, view_only=True)
                self.assertFalse((await request(app, '/api/compile-document', doc))['editor_strokes'])
            self.assertEqual(before, await request(app, '/api/fonts'))
        with TemporaryDirectory() as folder:
            asyncio.run(run(Path(folder)))


if __name__ == '__main__':
    unittest.main()
