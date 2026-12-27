"""Short free tails and intra-letter joins in the final millimetre geometry."""
import asyncio
import copy
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_ink_identity import ids
from test_ink_studio import SOURCE, configure_backend, engine, layout, load_backend, request, runs
from ink_studio import StrokeFinish


EXIT = [[0,0],[.5,-1.7],[1.2,-2.1],[1.6,-1.8],[1.6,-.6],[1.7,0],[2,-.12],[2.25,-.30]]
BREAK = [[[0,0],[.45,.95],[.8,1.55]],[[1,1.73],[1.36,2.1],[2,2.75]]]
ON = dict(tail_chance=100,tail_limit_mm=.7,stroke_gap_mm=.4)
OFF = dict(tail_chance=0,tail_limit_mm=1.5,stroke_gap_mm=0)


def fixture():
    e=engine()
    glyphs=e.fonts['one']['glyphs']
    for ch,paths in [('a',[EXIT]),('b',BREAK),('2',[EXIT]),('и',[EXIT]),('а',[EXIT])]:
        glyphs[ch]=dict(width=12,strokes=[[[x*4,-y*4] for x,y in path] for path in paths])
    return e


class FinishTests(unittest.TestCase):
    def setUp(self):
        self.finish=StrokeFinish.create(dict(ink_studio=ON))
        self.e=fixture()

    def test_tail_only_whole_short_exit_and_no_font_mutation(self):
        source=copy.deepcopy(self.e.fonts)
        paths,cut,joins=self.finish.apply('a',[EXIT],0,123)
        self.assertEqual((paths,cut,joins),([EXIT[:-2]],1,0))
        self.assertIsNone(self.finish.apply('a',[EXIT],0,123,True))
        self.assertIsNone(self.finish.apply('a',[EXIT],2,123))
        self.assertIsNone(self.finish.apply('a',[[[2,0],[2.3,-.05]]],0,123))
        longer=EXIT[:-1]+[[2.9,-.35]]
        self.assertIsNone(self.finish.apply('a',[longer],0,123))
        # A downward pen movement, a loop closure, and an intersecting stem
        # cannot safely be treated as a decorative terminal.
        self.assertIsNone(self.finish.apply('а',[EXIT[:-1]+[[2.25,.1]]],0,123))
        self.assertIsNone(self.finish.apply('a',[[EXIT[-1],*EXIT]],0,123))
        self.assertIsNone(self.finish.apply('a',[[[2.1,-.8],[2.1,0]],EXIT],0,123))
        for limit in (0,.30,.56):
            low=StrokeFinish.create(dict(ink_studio={**ON,'tail_limit_mm':limit}))
            self.assertIsNone(low.apply('а',[EXIT],0,20))
        for identity in (None,ids('aab 2')):
            layout(self.e,'aab 2',ON,ink_ids=identity)
        self.assertEqual(self.e.fonts,source)

    def test_curved_join_only_in_same_letter_and_within_limit(self):
        output,cut,joins=self.finish.apply('b',BREAK,0,100)
        self.assertEqual((len(output),cut,joins),(1,0,1))
        line=output[0]
        self.assertEqual(line[:3],BREAK[0])
        self.assertEqual(line[-3:],BREAK[1])
        self.assertGreater(len(line),6)
        self.assertTrue(all(p[0]<q[0] and p[1]<q[1] for p,q in zip(line,line[1:])))
        # At least one interior point differs from a straight chord.
        x,y=BREAK[0][-1]
        self.assertTrue(any(abs((px-x)*.18-(py-y)*.2)>.0005 for px,py in line[3:-3]))
        for gap in (0,.26):
            low=StrokeFinish.create(dict(ink_studio={**ON,'stroke_gap_mm':gap}))
            self.assertIsNone(low.apply('b',BREAK,0,100))
        self.assertIsNone(self.finish.apply('b',[BREAK[0],BREAK[1][::-1]],0,100))
        self.assertIsNone(self.finish.apply('b',[*BREAK,[[.9,1.3],[.9,1.9]]],0,100))
        self.assertIsNone(self.finish.apply('b',[BREAK[0],[[.84,1.59]]],0,100))
        self.assertIsNone(self.finish.apply('b',[BREAK[0],[[.84,1.59],[.84,1.63]]],0,100))
        # Neighbours never share a pen stroke, even without any spacing.
        page,rows=layout(self.e,'bb',ON)
        self.assertEqual(len(page[0]),2)
        self.assertEqual([(g['ink_start'],g['stroke_end']) for g in runs(rows)],[(0,1),(1,2)])

    def test_preserve_accent_dots_numbers_and_math(self):
        for ch in '0123456789ijйёéäñ!+-=Ⅳ中Ω':
            for sample in ([EXIT],BREAK):
                self.assertIsNone(self.finish.apply(ch,sample,0,42),ch)
        for source in ['2','a\u0301','b\u0308','$a+b$','$a^{2}+b$','$\\frac{a}{b}$']:
            self.assertEqual(layout(self.e,source,ON),layout(self.e,source),source)
        p,rows=layout(self.e,'ab $a+b$ 2',ON)
        q,_=layout(self.e,'ab $a+b$ 2')
        self.assertEqual(p[0][2:],q[0][3:])
        self.assertEqual([g.get('finish') for g in runs(rows)],[(1,0),(0,1),None])

    def test_attached_exits_and_millimetres_at_different_scales(self):
        g=self.e.fonts['one']['glyphs']['a']
        g.update(connections_enabled=True,in_point=[0,0],out_point=g['strokes'][0][-1])
        pages,rows=layout(self.e,'aa',ON)
        first,last=runs(rows)
        self.assertNotIn('finish',first)
        self.assertEqual(last['finish'],(1,0))
        self.assertEqual(pages[0][0][-1],pages[0][1][0])
        larger={**ON,'sizes':dict(latin=200)}
        _,rows=layout(self.e,'a b',larger)
        self.assertTrue(all('finish' not in run for run in runs(rows)))
        _,rows=layout(self.e,'a. b',ON)
        self.assertEqual(runs(rows)[0]['finish'],(1,0))

    def test_independent_probability_seed_legacy_and_identity_stability(self):
        for opts in ({},OFF,{'tail_limit_mm':.7},{'tail_chance':10,'tail_limit_mm':0},
                     {'tail_chance':'nan','stroke_gap_mm':math.inf}):
            self.assertIsNone(StrokeFinish.create(dict(ink_studio=opts)))
        opts={**ON,'tail_chance':40}
        text='a'*360
        def choices(value,book,cycle=0):
            return [bool(g.get('finish')) for g in runs(layout(self.e,value,opts,
                ink_ids=book,layout_seed=937,variant_cycle=cycle,hyphenation=False)[1])]
        first=choices(text,ids(text))
        self.assertEqual(len(first),360)
        self.assertTrue(105<sum(first)<180,sum(first))
        self.assertEqual(first,choices(text,ids(text)))
        self.assertNotEqual(first,choices(text,ids(text),1))
        other='aa'+text
        self.assertEqual(first,choices(other,ids(other,[360,2,0,360]))[2:])
        # Turning off both controls keeps the very same legacy / stable schedule.
        for book in (None,ids(text)):
            self.assertEqual(layout(self.e,text,ink_ids=book),layout(self.e,text,OFF,ink_ids=book))

    def test_rust_and_python_same_placed_ink(self):
        text='ab и а ab 2 $a+b$'
        opts={**ON,'loops':37,'tails':16}
        def render():
            return layout(self.e,text,opts,ink_ids=ids(text),humanize={'slant_degrees':5,'jitter_rot':.1})
        native=render()
        with patch('rust_trajectory.glyph_transform',return_value=None):
            self.assertEqual(native,render())
        self.assertTrue(any('finish' in g for g in runs(native[1])))

    def test_real_commands_default_off_before_after_and_reload(self):
        async def run(folder):
            backend=load_backend()
            configure_backend(backend,folder,SOURCE,self_test=True)
            app=backend.make_app()
            await request(app,'/api/fonts/save',self.e.fonts['one'])
            backend.font_engine.load_all_fonts()
            for name,text in (('one','a b a b 2 $a+b$'),('font_01','Ищи щенка в роще. Ink 12345')):
                payload={'text':dict(font_id=name,content=text,size=5),
                         'realism':dict(paragraph_indent=0,layout_seed=1777)}
                active={**ON,'stroke_gap_mm':1}
                for stable in (False,True):
                    if stable:payload['realism']['ink_ids']=ids(text)
                    async def compile_with(settings,preview=False):
                        data=copy.deepcopy(payload)
                        data['view_only']=preview
                        if settings is not None:data['realism']['ink_studio']=settings
                        return await request(app,'/api/compile-document',data)
                    original=await compile_with(None)
                    disabled=await compile_with(OFF)
                    changed=await compile_with(active)
                    self.assertTrue(changed['gcode_full'])
                    self.assertEqual(original['gcode_full'],disabled['gcode_full'])
                    self.assertEqual(original['editor_strokes'],disabled['editor_strokes'])
                    self.assertNotEqual(changed['gcode_full'],original['gcode_full'])
                    self.assertEqual(changed['editor_strokes'],(await compile_with(active,True))['editor_strokes'])
                    self.assertEqual(changed['gcode_full'],(await compile_with(active))['gcode_full'])
                    self.assertEqual(original['gcode_full'],(await compile_with(OFF))['gcode_full'])
                sample=dict(text=text,font_id=name,size=5,compare=True,repeat=3,guide_step=7)
                base=await request(app,'/api/document/ink-sample',sample)
                after=await request(app,'/api/document/ink-sample',{**sample,'ink_studio':active})
                self.assertEqual(base['strokes'],after['before_strokes'])
                self.assertEqual(base['baselines'],after['baselines'])
                self.assertIsNone(base['before_strokes'])
                self.assertGreater(after['finish']['tails'],0)
                self.assertGreater(after['finish']['joins'],0)
                self.assertEqual(len(base['strokes'])-len(after['strokes']),after['finish']['joins'])
        with TemporaryDirectory() as path:
            asyncio.run(run(Path(path)))


if __name__=='__main__':
    unittest.main()
