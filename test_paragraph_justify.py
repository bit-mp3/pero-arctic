"""Paragraph justification never edits the text or scales pen strokes."""
from io import BytesIO
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from test_ink_studio import engine, SOURCE
from font_engine import FontEngine
from page_geometry import NOTEBOOK_FOLD_MARGIN_MM
from word_draft import make_docx, NS
from word_flow import read


def stops(line):
    return {p['index']:p['x'] for p in line['caret_positions']}


class Justification(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real = FontEngine(str(Path(SOURCE)/'fonts'), 'no-users')

    def render(self, text, align='justify', *, width=38, height=121, obstacles=None,
               double=False, style=None, real=False, **options):
        machine = self.real if real else engine()
        face = 'font_01' if real else 'one'
        params = dict(paragraph_indent=0, hyphenation=False, natural_typos=False,
                      paragraph_styles=[dict(align=align,**(style or {}))])
        params.update(options)
        return machine.layout_text_pages(text,face,5,9,width,height,5,4,5,4,double,obstacles or [],{},params,True)

    def test_translate_words_and_carets_without_scaling(self):
        text = 'ab  bb  ab aaaaa'
        base, left = self.render(text,'left')
        ink, rows = self.render(text)
        self.assertEqual(''.join(r['text'] for r in rows),text)
        self.assertEqual([r['text'] for r in left],[r['text'] for r in rows])
        self.assertEqual(rows[0]['x_end'],33)
        self.assertEqual(rows[-1]['x_end'],left[-1]['x_end'])
        self.assertFalse(rows[-1].get('justified'))
        self.assertTrue(rows[0]['justified'])
        old, new = stops(left[0]), stops(rows[0])
        delta = (33-old[10])/4
        for i in [2,3,6,7]:
            self.assertAlmostEqual(new[i+1]-new[i],old[i+1]-old[i]+delta,delta=.003)
        self.assertEqual(new[10],new[11])
        for glyph in rows[0]['glyph_ranges']:
            i = glyph['source_start']
            dx = new[i]-old[i]
            for k in range(glyph['stroke_start'],glyph['stroke_end']):
                for (x,y),(a,b) in zip(base[0][k],ink[0][k]):
                    self.assertAlmostEqual(a-x,dx,delta=.003)
                    self.assertEqual(y,b)

    def test_inline_math_positions(self):
        text = 'ab $x^2$ ab aaaaaaaaaaaaaa'
        base, old = self.render(text,'left')
        ink, new = self.render(text)
        r0, r1 = [rows[0]['formula_regions'][0] for rows in (old,new)]
        dx = r1['x']-r0['x']
        self.assertGreater(dx,.5)
        self.assertEqual(r0['width'],r1['width'])
        self.assertAlmostEqual(stops(new[0])[r1['source_start']],r1['x'],delta=.002)
        self.assertAlmostEqual(stops(new[0])[r1['source_end']],r1['x']+r1['width'],delta=.002)
        for k in range(r1['stroke_start'],r1['stroke_end']):
            for (x,y),(a,b) in zip(base[0][k],ink[0][k]):
                self.assertAlmostEqual(a-x,dx,delta=.003)
                self.assertEqual(y,b)
        _, blocks=self.render(r'$$\boxed{x^2}$$')
        self.assertFalse(blocks[0].get('justified'))

    def test_trailing_spaces_and_soft_hyphen_overhang(self):
        body='ab ab ab ab     '
        _, rows=self.render(body)
        self.assertFalse(any(row.get('justified') for row in rows))
        self.assertEqual(''.join(row['text'] for row in rows),body)
        text='Анализ результатов показал, что значения достаточно близки. '*5
        _, rows=self.render(text,real=True,width=210,height=297,hyphenation=True)
        self.assertTrue(rows[0]['wrap_hyphen'])
        for row in rows[:-1]:
            self.assertTrue(row['justified'])
            self.assertLessEqual(row['x_end'],205.01)
            self.assertLessEqual(max(stops(row).values()),205.01)

    def test_tabs_multiple_spaces_and_utf16(self):
        text='ab ab\txy xy ab ab ab'
        _,old=self.render(text,'left')
        _,rows=self.render(text)
        for pos in range(7):
            self.assertEqual(stops(rows[0])[pos],stops(old[0])[pos])
        self.assertTrue(rows[0]['justified'])
        _,rows=self.render('🙂 ab ab ab ab ab ab')
        self.assertNotIn(1,stops(rows[0]))
        self.assertIn(2,stops(rows[0]))
        self.assertEqual(rows[-1]['char_end'],len('🙂 ab ab ab ab ab ab')+1)
        _,rows=self.render('ab\u00a0xy aaaaaaaaaaa')
        self.assertFalse(rows[0].get('justified'))

    def test_decorations_and_neighbours(self):
        body='ab ab ab ab ab ab'
        text='ab\n'+body+'\nxy'
        styles=[{'align':'center'},{'align':'justify','inline_runs':[
            {'start':0,'end':len(body),'underline':True,'wavy':True,'strike':True}]},{'align':'right'}]
        ink, rows=self.render(text,paragraph_styles=styles)
        self.assertEqual((rows[0]['alignment'],rows[-1]['alignment']),('center','right'))
        self.assertEqual(rows[1]['x_end'],33)
        self.assertFalse(rows[-2].get('justified'))
        self.assertTrue(rows[1]['justified'])
        self.assertEqual(rows[-1]['x_end'],33)
        edge=rows[1]['stroke_end']
        for rule in ink[0][edge-2:edge]:
            self.assertAlmostEqual(rule[-1][0],33,delta=.01)
        styles[1]['inline_runs'][0]['wavy']=False
        ink,rows=self.render(text,paragraph_styles=styles)
        edge=rows[1]['stroke_end']
        for rule in ink[0][edge-2:edge]:
            self.assertAlmostEqual(rule[-1][0],33,delta=.01)

    def test_narrow_obstacle_and_hard_wrap(self):
        _, rows=self.render('ab ab ab ab ab ab ab ab ab ab ab ab ab ab ab ab ab ab ab ab',
                            obstacles=[dict(x=21,y=1,width=15,height=8,page=0,wrap_margin=1)])
        self.assertTrue(rows[0].get('justified'))
        self.assertLessEqual(max(stops(rows[0]).values()),20)
        self.assertTrue(any(r.get('justified') for r in rows[1:]))
        for x,w in [(5,9),(14,7)]:
            ink, rows=self.render('ab ab ab ab ab ab ab ab',obstacles=[
                dict(x=x,y=1,width=w,height=8,page=0,wrap_margin=1)])
            for path in ink[0][:rows[0]['stroke_end']]:
                self.assertTrue(all(p[0]<x-1 or p[0]>x+w+1 for p in path))
            self.assertEqual(bool(rows[0].get('justified')),x==5)
        longword='a'*136
        _, rows=self.render(longword,width=25)
        self.assertFalse(any(r.get('justified') for r in rows))
        self.assertEqual(''.join(r['text'] for r in rows),longword)

    def test_real_cyrillic_hyphenation_double_columns(self):
        text='Высокая культура формируется различными сообществами по всему миру. '*17
        pages,rows=self.render(text,width=140,height=83,real=True,double=True,
                               hyphenation=True,left_jitter=4,style=dict(first_line_indent=4))
        self.assertEqual(rows[0]['x_start'],9)
        self.assertGreater(len(pages),1)
        self.assertTrue(any(r.get('wrap_hyphen') for r in rows))
        self.assertEqual(rows[-1]['char_end'],len(text))
        self.assertEqual({r['col'] for r in rows},{0,1})
        for row in rows:
            if row.get('wrap_hyphen'):
                self.assertTrue(row['text'].endswith('-'))
                self.assertEqual(row['text'][:-1],text[row['char_start']:row['char_end']])
            if row.get('justified'):
                bound=135 if row['col'] else 70-NOTEBOOK_FOLD_MARGIN_MM
                self.assertAlmostEqual(row['x_end'],bound,delta=.5)
                self.assertLessEqual(max(stops(row).values()),bound+.01)
        self.assertFalse(rows[-1].get('justified'))

    def test_docx_preserves_source_and_both(self):
        text='Заголовок\nСвободное пространство между словами.'
        styles=[{'align':'center'},{'align':'justify','first_line_indent':6}]
        raw,_=make_docx(dict(text=text,realism={'paragraph_styles':styles}))
        with ZipFile(BytesIO(raw)) as archive:
            root=ET.fromstring(archive.read('word/document.xml'))
            align=[e.get('{'+NS['w']+'}val') for e in root.findall('.//w:jc',NS)]
            self.assertEqual(align,['center','both'])
            copy, imported=read(archive,root,[],[],set())
            self.assertEqual(copy,text)
            self.assertEqual(imported[1]['align'],'justify')
            self.assertAlmostEqual(imported[1]['first_line_indent'],6,delta=.01)


if __name__ == '__main__':
    unittest.main()
