"""Arctic Draft centre lines, font interchange and ordinary sketch compilation."""
import asyncio
import math
import string
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from test_native_print import SOURCE, configure_backend, load_backend, request
from font_engine import FontEngine
from technical_letters import alphabet, build_font, render_label, sample_sheet


class TechnicalLetterTests(unittest.TestCase):
    def test_coverage_and_no_degenerate_paths(self):
        extra='АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯӘҒҚҢӨҰҮҺІЄІЇҐЎ'
        charset=string.ascii_letters+string.digits+string.punctuation+extra+extra.lower()
        charset+='°²³⌀Ø±×∠Ωμ≤≥№'
        self.assertFalse(set(charset)-set(alphabet()))
        for ch,shape in alphabet().items():
            self.assertTrue(shape,ch)
            for path in shape:
                self.assertGreater(len(set(path)),1,ch)
                self.assertTrue(all(math.isfinite(x+y) for x,y in path),ch)

    def test_exact_width_height_alignment_and_rotation(self):
        src={'text':'H','height':7,'width_pct':150}
        upright=render_label(src)
        self.assertAlmostEqual(upright['width'],6.2*1.5*.7)
        self.assertAlmostEqual(upright['height'],7)
        sloped=render_label({**src,'angle':15})
        self.assertAlmostEqual(sloped['width']-upright['width'],7*math.tan(math.pi/12),places=4)
        self.assertEqual(sloped['height'],7)
        rotated=render_label({**src,'rotation':-90})
        self.assertEqual(rotated['width'],7)
        self.assertEqual(rotated['height'],upright['width'])
        label=render_label({'text':'HH\nH','height':7,'align':'center'})
        self.assertAlmostEqual(label['strokes'][6][0][0],(label['width']-6.2*.7)/2)
        framed=render_label({**src,'border':True})
        self.assertEqual(framed['strokes'][-1][0],framed['strokes'][-1][-1])
        self.assertEqual(framed['height'],12.6)

    def test_all_strokes_inside_page_and_unavailable_symbols_visible(self):
        for obj in [sample_sheet(),render_label({'text':'Ёу 45° ± 0,5°\nӘҒҚҢӨҰҮҺІ','angle':15,'rotation':32})]:
            self.assertFalse(obj['missing'])
            self.assertTrue(all(0<=x<=obj['width'] and 0<=y<=obj['height'] for s in obj['strokes'] for x,y in s))
        self.assertEqual(render_label({'text':'Ё🙂🙂'})['missing'],['🙂'])
        self.assertEqual(render_label({'text':'Е\u0308'})['strokes'],render_label({'text':'Ё'})['strokes'])
        for bad in [{'text':''},{'text':'a'*1025},{'text':'x\n'*25},
                    {'text':'a','height':float('nan')},{'text':'a','rotation':444},
                    {'text':'a','angle':False},{'text':'a','align':{}}]:
            with self.assertRaises(ValueError):render_label(bad)

    def test_font_copy_in_main_engine(self):
        for angle in [0,15]:
            font=build_font({'angle':angle})
            self.assertNotIn('id',font)
            self.assertEqual(len(font['glyphs']),len(alphabet())+1)
            engine=FontEngine('no-fonts','no-users')
            engine.fonts={'draft':font}
            text='HHH H'
            pages=engine.layout_text_pages(text,'draft',5,9,210,297,0,0,0,0,False,[],{},dict(paragraph_indent=0))
            label=render_label({'text':text,'angle':angle})
            self.assertEqual(len(pages[0]),len(label['strokes']))
            for real,expected in zip(pages[0],label['strokes']):
                self.assertEqual(len(real),len(expected))
                for pt,xy in zip(real,expected):
                    self.assertLess(math.dist(pt,xy),.001)

    def test_api_round_trip_no_library_side_effects(self):
        async def run(folder):
            backend=load_backend()
            configure_backend(backend,folder,SOURCE,self_test=True)
            app=backend.make_app()
            url='/api/document/technical-letters'
            before=await request(app,'/api/fonts')
            self.assertTrue((await request(app,url,{'action':'font'}))['font'])
            self.assertTrue((await request(app,url,{'action':'sheet'}))['strokes'])
            self.assertFalse((await request(app,url,{'text':'X','height':0},expect=400))['success'])
            obj=await request(app,url,{'text':'Қазақша ⌀12\nSection A-A','angle':15,'height':5})
            self.assertEqual(before,await request(app,'/api/fonts'))
            shape=dict(id='draft',page=1,x=13,y=17,width=obj['width'],height=obj['height'],
                       orig_width=obj['width'],orig_height=obj['height'],strokes=obj['strokes'],
                       vector=dict(type='technical',settings=obj['settings']),wrap=False)
            doc=dict(active_page_idx=1,text=dict(content=''),sketches=[shape])
            preview=await request(app,'/api/compile-document',{**doc,'view_only':True})
            job=await request(app,'/api/compile-document',doc)
            self.assertTrue(job['gcode_full'])
            self.assertEqual(job['editor_strokes'],preview['editor_strokes'])
            expected=[[[round(x+13,3),round(y+17,3)] for x,y in s] for s in obj['strokes']]
            self.assertEqual(job['editor_strokes'],expected)
            doc.update(active_page_idx=0,view_only=True)
            self.assertFalse((await request(app,'/api/compile-document',doc))['editor_strokes'])
        with TemporaryDirectory() as folder:
            asyncio.run(run(Path(folder)))


if __name__=='__main__':
    unittest.main()
