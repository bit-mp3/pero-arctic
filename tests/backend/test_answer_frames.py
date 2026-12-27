"""Answer frames must reach handwriting, Word and the physical path together."""
import _app_paths  # Make source modules available to standalone runs.
import io
import unittest
import zipfile
import xml.etree.ElementTree as ET
from formula_engine import parse_latex, HandwrittenFormulaLayout, formula_engine, latex_to_unicode
from word_draft import make_docx
from word_math import omml_to_latex, NS


class AnswerFrames(unittest.TestCase):
    def setUp(self):
        self.font = {c:dict(width=12.,strokes=[[[-2,18],[3,-4],[11,8]]]) for c in 'xy123'}
        self.layout = HandwrittenFormulaLayout(self.font,cap_height=20)

    def test_bounds_and_strokes(self):
        expr = r'\boxed{\frac{x_1}{\sqrt[3]{y^2}}}'
        tokens = parse_latex(expr)
        self.assertEqual(len(tokens),1)
        self.assertEqual(tokens[0]['type'],'boxed')
        result = self.layout.layout_tokens(tokens)
        *ink, frame = result['strokes']
        self.assertEqual(frame[0], frame[-1])
        xs,ys = zip(*frame)
        for st in ink:
            for x,y in st:
                self.assertTrue(min(xs)+1<x<max(xs)-1)
                self.assertTrue(min(ys)+1<y<max(ys)-1)
        self.assertAlmostEqual(result['min_y'], min(ys))
        self.assertAlmostEqual(result['max_y'], max(ys))
        self.assertGreater(result['width'],max(xs))
        output = formula_engine.render_latex(expr,font_glyphs=self.font,cap_height=20,glyph_size_mm=5)
        self.assertTrue(output['success'])
        self.assertEqual(output['strokes'][-1][0],output['strokes'][-1][-1])
        self.assertNotIn('boxed',latex_to_unicode(expr))
        self.assertEqual(output['strokes'],formula_engine.render_latex(expr,font_glyphs=self.font,cap_height=20,glyph_size_mm=5)['strokes'])

    def test_bars(self):
        for command in ('underline','overline','bar'):
            result = self.layout.layout_tokens(parse_latex('\\'+command+'{xy}'))
            *ink, rule = result['strokes']
            self.assertEqual(len(ink),2)
            heights = [y for st in ink for x,y in st]
            if command=='underline':
                self.assertLess(max(y for x,y in rule),min(heights)-.5)
            else:
                self.assertGreater(min(y for x,y in rule),max(heights)+.5)

    def test_word_roundtrip(self):
        text = r'$$\boxed{\frac{x}{y}}+\overline{x}+\underline{y}$$'
        data,_=make_docx(dict(text=text,pageWidth=210,pageHeight=297,fontSize=5,lineSpacing=8))
        doc=ET.fromstring(zipfile.ZipFile(io.BytesIO(data)).read('word/document.xml'))
        eq=doc.find('.//m:oMath', NS)
        self.assertIsNotNone(eq)
        self.assertIsNotNone(eq.find('m:borderBox/m:e/m:f', NS))
        self.assertEqual(len(eq.findall('m:bar', NS)),2)
        self.assertEqual(omml_to_latex(eq).replace(' ',''),text.strip('$'))

if __name__=='__main__':unittest.main()
