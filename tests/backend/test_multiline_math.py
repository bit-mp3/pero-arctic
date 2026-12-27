"""Synthetic formula geometry, round-trip OMML and G-code. No serial port or hardware."""
from _app_paths import SOURCE
import io
import json
import math
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

from formula_engine import (formula_engine, formula_warnings, HandwrittenFormulaLayout,
                            parse_latex, latex_to_unicode)
from formula_notation import ARROW_SYMBOLS, FormulaLimit, MARKS, MAX_CELLS, MAX_COLS, MAX_ROWS
from formula_blocks import symbol_paths
from text_math import split_math
from word_draft import make_docx
from word_math import NS, M, omml_to_latex

FONTS = SOURCE / 'fonts'
REAL = json.loads((FONTS / 'font_01.json').read_bytes())['glyphs']
CUSTOM = {
    'a': {'width': 9, 'strokes': [[[-3, 0], [1, 13], [14, -2]]]},
    'b': {'width': 22, 'strokes': [[[0, 0], [1, 21], [24, 3]]]},
    'c': {'width': 12, 'strokes': [[[0, -6], [1, 16], [11, 0]]]},
    'd': {'width': 15, 'strokes': [[[1, -3], [4, 17], [12, 0]]]},
}


def extents(paths):
    xs, ys = zip(*(point for stroke in paths for point in stroke))
    return min(xs), min(ys), max(xs), max(ys)


def read_equations(expressions):
    raw, stats = make_docx(dict(text='\n'.join('$$' + x + '$$' for x in expressions)))
    assert stats['equations'] == len(expressions), stats
    with zipfile.ZipFile(io.BytesIO(raw)) as docx:
        root = ET.fromstring(docx.read('word/document.xml'))
    return [omml_to_latex(node) for node in root.findall('.//m:oMath', NS)]


class FormulaBlocks(unittest.TestCase):
    def layout(self, expr):
        self.assertEqual(formula_warnings(expr), [])
        return HandwrittenFormulaLayout(CUSTOM).layout_tokens(parse_latex(expr))['strokes']

    def test_cells_clear_overhanging_ink_and_share_column_centres(self):
        ink = self.layout(r'\begin{matrix}a&b\\c&d\end{matrix}')
        self.assertEqual(len(ink), 4)
        top, lower = extents(ink[:2]), extents(ink[2:])
        self.assertGreater(top[1] - lower[3], 5)
        for i in (0, 1):
            a, b = [extents([ink[j]]) for j in (i, i+2)]
            self.assertAlmostEqual(a[0]+a[2], b[0]+b[2], places=2)
        self.assertGreater(extents(ink[1::2])[0] - extents(ink[::2])[2], 8)

    def test_nested_blocks_do_not_split_on_inner_separators(self):
        expr = r'\begin{pmatrix}\begin{bmatrix}a&b\\c&d\end{bmatrix}&\frac{c}{d}\\\vec{a}&\sqrt{d}\end{pmatrix}'
        matrix = parse_latex(expr)[0]
        self.assertEqual([len(r) for r in matrix['rows']], [2, 2])
        self.assertEqual(matrix['rows'][0][0][0]['kind'], 'bmatrix')
        paths = self.layout(expr)
        a, b, ink = extents(paths[:1]), extents(paths[-1:]), extents(paths[1:-1])
        self.assertLess(a[2], ink[0])
        self.assertGreater(b[0], ink[2])
        self.assertLess(a[1], ink[1])
        self.assertGreater(a[3], ink[3])

    def test_alignment_and_array(self):
        p = self.layout(r'\begin{aligned}a&=a\\bbb&=c\end{aligned}')
        self.assertEqual(len(p), 10)
        self.assertAlmostEqual(p[1][0][0], p[7][0][0], places=2)
        arr = self.layout(r'\left\{\begin{array}{c|c}a&b\\c&d\end{array}\right.')
        self.assertEqual(len(arr), 6)
        self.assertEqual(arr[-1][0][0], arr[-1][-1][0])
        self.assertLess(extents(arr[0:1])[2], extents(arr[1:])[0])

    def test_each_accent_clears_its_base(self):
        for cmd in MARKS:
            with self.subTest(cmd=cmd):
                paths = self.layout('\\' + cmd + '{b}')
                base, marks = extents(paths[:1]), extents(paths[1:])
                if cmd == 'underbrace':
                    self.assertLess(marks[3], base[1] - 2)
                else:
                    self.assertGreater(marks[1], base[3] + 2)
                self.assertAlmostEqual(base[0]+base[2], marks[0]+marks[2], places=2)

    def test_brace_annotations_are_centered(self):
        for expr, above in [(r'\overbrace{ab}^{c}', True), (r'\underbrace{ab}_{d}', False)]:
            p = self.layout(expr)
            brace, label = extents(p[-2:-1]), extents(p[-1:])
            self.assertAlmostEqual(brace[0]+brace[2], label[0]+label[2], places=2)
            self.assertTrue(label[1] > brace[3] if above else label[3] < brace[1])

    def test_explicit_limits_straddle_the_operator(self):
        p = self.layout(r'\sum\limits_{ab}^{c}')
        sign, lower, upper = extents(p[:1]), extents(p[1:3]), extents(p[3:])
        self.assertGreater(sign[1], lower[3])
        self.assertGreater(upper[1], sign[3])
        self.assertAlmostEqual(lower[0]+lower[2], upper[0]+upper[2], places=2)

    def test_arrow_fallback_keeps_personal_glyph(self):
        for cmd, ch in ARROW_SYMBOLS.items():
            shape = symbol_paths(ch, 20)
            self.assertGreaterEqual(len(shape['strokes']), 2)
            self.assertEqual(parse_latex('\\' + cmd), [{'type': 'char', 'char': ch}])
            self.assertEqual(formula_warnings('\\'+cmd), [])
        hand = HandwrittenFormulaLayout({'→': CUSTOM['a']})
        self.assertEqual(hand.layout_tokens(parse_latex(r'\to'))['strokes'], CUSTOM['a']['strokes'])

    def test_reader_preserves_literal_punctuation_and_text(self):
        expr = r'\begin{cases}a&\text{Путь A \& B}\\b&\text{меньше 4}\end{cases}'
        self.assertEqual(len(parse_latex(expr)[0]['rows'][0]), 2)
        self.assertIn('Путь A & B', latex_to_unicode(expr))
        self.assertNotIn('begin', latex_to_unicode(expr))
        self.assertEqual(latex_to_unicode(r'\leftarrow'), '←')

    def test_unknown_commands_and_malformed_input_reported(self):
        self.assertEqual(formula_warnings(r'\foo{a}+\foo{x}+\bar{\unknown{z}}'), [r'\foo', r'\unknown'])
        for expr in (r'\left(x', r'\frac{a}', r'\begin{matrix}a&b', r'\begin{cases}a\end{matrix}',
                     r'\begin{nomatrix}a\end{nomatrix}', r'\sqrt[3{1}', r'\right)', r'\dot{x',
                     r'\begin{matrix}\end{matrix}', r'\hat{}', r'\frac{a}{}'):
            self.assertTrue(formula_warnings(expr), expr)
        for p in formula_engine.presets.values():
            self.assertEqual(formula_warnings(p['latex']), [], p)
        self.assertEqual(len(formula_warnings(''.join('\\bad'+c for c in 'abcdefghijklmnop'))), 12)

    def test_bounded_grids_and_depth(self):
        for content in ('&' * MAX_COLS + 'x', r'\\' * MAX_ROWS + 'x',
                        r'\\'.join(['&'.join(['x']*MAX_COLS)]*(1+MAX_CELLS//MAX_COLS))):
            expr = r'\begin{matrix}' + content + r'\end{matrix}'
            self.assertEqual(formula_warnings(expr), ['limit'])
            with self.assertRaises(FormulaLimit):
                parse_latex(expr)
        for bad in ('{'*37+'x'+'}'*37, r'\vec'*1024+'x', 'a'*16385):
            self.assertEqual(formula_warnings(bad), ['limit'])
            result = formula_engine.render_latex(bad, font_glyphs=CUSTOM)
            self.assertFalse(result['success'])
        from unittest.mock import patch
        with patch('formula_engine.MAX_POINTS', 8):
            result = formula_engine.render_latex('aabb',font_glyphs=CUSTOM)
            self.assertFalse(result['success'])
            self.assertEqual(result['warnings'],['limit'])



    def test_native_word_roundtrip_both_renderers(self):
        formulas = [r'\begin{pmatrix}a_1&\frac{b}{c}\\\vec{x}&\sqrt{2}\end{pmatrix}',
                    r'\begin{aligned}x&=5\\y&=\frac{a}{b}\end{aligned}',
                    r'\begin{cases}a&x<0\\b&x\ge 0\end{cases}',
                    r'\overbrace{x+y}^{a}+\underbrace{q-p}_{b}',
                    r'\left\langle \vec{x},\vec{y}\right\rangle',
                    r'\vec{r}=\dot{x}+\ddot{y}+\dddot{z}',
                    r'\text{время пути }t=2\text{ с}']
        formulas += [r'\begin{'+kind+r'}a&b\\c&d\end{'+kind+'}'
                     for kind in ('bmatrix', 'Bmatrix', 'vmatrix', 'Vmatrix')]
        output = read_equations(formulas)
        self.assertEqual(len(output), len(formulas))
        self.assertIn(r'\begin{pmatrix}',output[0])
        self.assertIn(r'\vec{x}',output[0])
        self.assertEqual(output[1].count('&'), 2)
        self.assertTrue(output[2].startswith(r'\begin{cases}'))
        self.assertIn(r'\text{время пути }',output[6])
        self.assertEqual(read_equations(output), output)
        for expr in output:
            self.assertEqual(formula_warnings(expr), [], expr)
            printed = formula_engine.render_classic_latex(expr)
            written = formula_engine.render_latex(expr, font_glyphs=REAL, glyph_size_mm=5)
            for render in (printed, written):
                self.assertTrue(render.get('success'), (expr,render.get('error')))
                self.assertGreater(render['stroke_count'],0)
                self.assertIn('<svg',render['svg'])
                self.assertTrue(all(math.isfinite(x) for path in render['strokes'] for pt in path for x in pt))
            self.assertEqual(formula_engine.render_latex(expr, font_glyphs=REAL, glyph_size_mm=5)['strokes'],
                             written['strokes'])

    def test_native_malformed_depth_and_limits(self):
        arg = '<m:e><m:r><m:t>x</m:t></m:r></m:e>'
        matrix = '<m:m xmlns:m="'+M+'"><m:mr>'+arg*(MAX_COLS+1)+'</m:mr></m:m>'
        with self.assertRaises(FormulaLimit):
            omml_to_latex(ET.fromstring(matrix))
        node = ET.fromstring('<m:limLow xmlns:m="'+M+'">'+arg+'<m:lim><m:r><m:t>0</m:t></m:r></m:lim></m:limLow>')
        self.assertEqual(omml_to_latex(node),r'\underset{0}{x}')

    def test_narrow_print_job_breaks_only_outside_whole_system(self):
        import app
        from font_engine import FontEngine
        expr = r'\begin{cases}x&=1+2+3+4\\y&=3-4\end{cases}'
        self.assertEqual(len(split_math(expr)),1)
        self.assertEqual(len(split_math(expr+'+b')),2)
        self.assertEqual(len(split_math(r'\left\{x+y=6\right.+2')),2)
        with tempfile.TemporaryDirectory() as root:
            engine = FontEngine(str(FONTS), root)
            results = []
            for width in (210,32):
                data = dict(text=dict(content='$$'+expr+'$$',font_id='font_01',size=5),
                            page=dict(width=width,height=100,margin_left=10,margin_top=10,
                                      margin_right=10,margin_bottom=10))
                raw = app._compile_document(data,engine,None,export_only=True)
                result = json.loads(raw.body) if hasattr(raw,'body') else raw
                results.append(result)
                self.assertTrue(result['success'])
                self.assertEqual(len(result['lines']),1)
                self.assertGreater(len(result['gcode_full']),20)
                self.assertEqual(len(result['print_strokes']),len(result['editor_strokes']))
                self.assertEqual(len(result['lines'][0]['formula_regions']),1)
                area = result['lines'][0]['formula_regions'][0]
                self.assertEqual(area['latex'],expr)
                self.assertLessEqual(area['width'],width-20+.01)
                x0,_,x1,_ = extents(result['editor_strokes'])
                self.assertGreaterEqual(x0,9.99)
                self.assertLessEqual(x1,width-10+.01)
            self.assertEqual(len(results[0]['print_strokes']),len(results[1]['print_strokes']))
            self.assertEqual(results[0]['lines'][0]['formula_regions'][0]['height'],
                             results[1]['lines'][0]['formula_regions'][0]['height'])


if __name__ == '__main__':
    unittest.main()

