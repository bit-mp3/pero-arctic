"""Arrow shortcuts should never turn into question marks at print time."""
from copy import deepcopy
import unittest
from test_ink_studio import SOURCE,engine,layout,mix,runs,FontEngine,drawing
from ink_studio import InkStudio,glyph_options
from table_engine import _Pen


class PenArrows(unittest.TestCase):
    def test_included_fonts_render(self):
        e=FontEngine(SOURCE/'fonts','no-users')
        self.assertEqual(len(e.fonts),10)
        for name,font in e.fonts.items():
            f=engine()
            f.fonts['one']={**font,'id':'one'}
            for c in ('→','⇒'):
                with self.subTest(font=name,char=c):
                    pages,lines=layout(f,c)
                    self.assertNotEqual(pages,layout(f,'?')[0])
                    self.assertNotIn('missing',runs(lines)[0])
    def test_arrow_only_if_missing(self):
        e=engine()
        gs=e.fonts['one']['glyphs']
        gs['→']={'strokes':[]}
        gs['→_v3']=drawing(9)
        gs['←']=drawing(11)
        before=deepcopy(gs)
        for ch in '⇐⇒⇔←→↔↑↓↕⇑⇓⇕':
            p=InkStudio(e.fonts['one'],e.fonts,ch,{},True).choose(ch,0)
            self.assertTrue(p.drawn)
            if ch=='→':self.assertEqual(p.glyph,gs['→_v3'])
            if ch=='←':self.assertEqual(p.glyph,gs['←'])
            self.assertFalse(_Pen(gs,20,1e6).choices(ch).slots=={})
        self.assertEqual(gs,before)
        self.assertTrue(runs(layout(e,'☂')[1])[0]['missing'])
        # Real glyphs from another face in the chosen mixture have priority.
        e.fonts['two']['glyphs']['⇒']=drawing(17,40)
        self.assertEqual(runs(layout(e,'⇒',mix())[1])[0]['ink_font'],'two')
    def test_original_shaft_shape(self):
        glyphs={'-':{'width':7,'strokes':[[[0,2],[3,2.1],[6,2]]]}}
        g=glyph_options(glyphs,'→',20).slots[1]
        self.assertGreater(g['strokes'][0][1][1],g['strokes'][0][0][1])
        self.assertTrue(0<g['width']<30)
        self.assertNotIn('→',glyphs)


if __name__=='__main__':unittest.main()
