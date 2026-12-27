"""Reproduce the rendered page, mixed-font cache hits and handwriting checks."""
import asyncio
import copy
from pathlib import Path
import statistics
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_native_print import SOURCE, configure_backend, load_backend, request
from font_engine import FontEngine
from handwriting_check import analyze, normalized_ink, shape_difference
from handwriting_breaks import text_tokens, word_lexicon
from ink_studio import ShapeCache, shape_cache, word_position
from text_layout_cache import TextLayoutCache
from problem_layout import render_problem_layout


def drawing(width=10, cap=20, top=1):
    return {'width':width, 'strokes':[[[0,0],[width/4,cap*top],[width/2,cap*.44],[width*.8,0]]]}


def font(name='one', width=10, cap=20):
    return dict(id=name, name=name, native_lowercase=True, cap_height=cap, glyphs={
        **{ch:drawing(width, cap) for ch in 'abxy123АаБéäΩ!я🙂-?'}, ' ':{'width':5,'strokes':[]}})


def mix(percent=100):
    return {'mix':[{'font_id':'two','percent':percent}]}


def engine():
    e=FontEngine('no-fonts', 'no-users')
    e.fonts={'one':font(),'two':font('two', 32, 40),'three':font('three',4)}
    return e


def layout(e, text, settings=None, *, width=210, humanize=None, **options):
    return e.layout_text_pages(text,'one',5,9,width,297,2,7,2,2,False,[],humanize or {},
                               dict(paragraph_indent=0,ink_studio=settings,_ink_sample=True,**options),True)


def runs(lines):
    return [g for line in lines for g in line['glyph_ranges']]


class InkStudioTests(unittest.TestCase):
    def setUp(self):
        self.e=engine()

    def test_positions_survive_explicit_breaks_fallback_and_hard_wraps(self):
        g=self.e.fonts['one']['glyphs']
        g['a']['word_positions']=dict(start=3,middle=1,end=2,single=2)
        g['a_v2']=drawing(12)
        g['a_v3']=drawing(16)
        _,lines=layout(self.e, 'aaaa a', width=10)
        self.assertGreater(len(lines),1)
        self.assertEqual([r['ink_variant'] for r in runs(lines)], [3,1,1,2,2])
        self.assertTrue(all(l['x_end']<=8.01 for l in lines))
        del g['a_v3']
        self.assertIn(runs(layout(self.e,'ab')[1])[0]['ink_variant'],(1,2))
        self.assertEqual(word_position('a\u0301b',0),'start')
        self.assertEqual(word_position('a\u0301b',2),'end')
        self.assertEqual(word_position('!а!',1),'single')

    def test_mixing_balanced_sources_fallback_and_resizing(self):
        settings={'mix':[{'font_id':'two','percent':35},{'font_id':'three','percent':25}]}
        _,lines=layout(self.e,'a'*100,settings)
        choices=[g['ink_font'] for g in runs(lines)]
        for name,expected in [('one',40),('two',35),('three',25)]:
            self.assertLessEqual(abs(choices.count(name)-expected),2)
        del self.e.fonts['two']['glyphs']['a']
        del self.e.fonts['one']['glyphs']['b']
        pages,lines=layout(self.e,'ab',mix(),_guide_step=7)
        self.assertEqual([g['ink_font'] for g in runs(lines)],['one','two'])
        self.assertAlmostEqual(pages[0][0][1][1],pages[0][1][1][1],delta=.11)
        self.assertNotIn('missing_glyphs',lines[0])
        _,lines=layout(self.e,'a?☃',mix())
        self.assertEqual(lines[0]['missing_glyphs'],['☃'])

    def test_sizes_scale_ink_and_advance_independently(self):
        text='aА1Ω!é🙂'
        sizes={'latin':150,'digits':120,'cyrillic':80,'other':70}
        pages,lines=layout(self.e,text,{'sizes':sizes},_guide_step=7)
        self.assertEqual(runs(lines)[-1]['source_end'],8)
        for path, target in zip(pages[0],[7.5,4,6,3.5,3.5,7.5,3.5]):
            self.assertAlmostEqual(max(y for x,y in path)-min(y for x,y in path),target,delta=.16)
        _,lines=layout(self.e,'aaaaa',{'sizes':{'latin':200}},width=15)
        self.assertEqual([len(l['glyph_ranges']) for l in lines],[2,2,1])
        _,lines=layout(self.e,'aaaaa',mix(),width=15)
        self.assertEqual([len(l['glyph_ranges']) for l in lines],[2,2,1])

    def test_auto_scripts_keep_the_original_utf16_selection_and_ink(self):
        primary=self.e.fonts['one']['glyphs']
        primary.update(n=drawing(11),**{'5':drawing(11)})
        text='🙂xⁿ a₂ 1⁵'
        pages,lines=layout(self.e,text,_guide_step=7)
        self.assertNotIn('missing_glyphs',lines[0])
        indices=[(r['source_start'],r['source_end'],r.get('script_source')) for r in runs(lines)]
        self.assertEqual(indices,[(0,2,None),(2,3,None),(3,4,'n'),(5,6,None),
                                  (6,7,'2'),(8,9,None),(9,10,'5')])
        for i in [2,4,6]:
            ys=[y for _,y in pages[0][i]]
            self.assertAlmostEqual(max(ys)-min(ys),2.8,delta=.01)
            if i==4:
                self.assertGreater(max(ys),7)
            else:
                self.assertLess(max(ys),5)
        self.assertNotIn('ⁿ',primary)  # Synthesis never writes a glyph back to the library.
        with patch('rust_trajectory.glyph_transform',return_value=None):
            self.assertEqual((pages,lines),layout(self.e,text,_guide_step=7))
        primary['ⁿ']=drawing(11)
        _,lines=layout(self.e,'xⁿ',mix())
        native=runs(lines)[1]
        self.assertNotIn('script_source',native)
        self.assertEqual(native['ink_font'],'one')
        _,lines=layout(self.e,'x⁴²⁻')
        self.assertEqual(lines[0]['missing_glyphs'],['⁴'])
        self.assertEqual([r.get('script_source') for r in runs(lines)],[None,None,'2','-'])
        token='aa1⁵xxx'
        _,lines=layout(self.e,token,width=12)
        self.assertIn('1⁵',next(r['text'] for r in lines if '⁵' in r['text']))
        self.assertEqual(''.join(r['text'] for r in lines),token)
        self.assertTrue(all(r['text']==token[r['char_start']:r['char_end']] for r in lines))
        self.assertEqual([s for s,_,_ in text_tokens('甲字⁵甲字₂甲')],['甲','字⁵','甲','字₂','甲'])

    def test_line_flow_is_stable_until_the_user_asks_for_variation(self):
        glyph=self.e.fonts['one']['glyphs']['a']
        glyph['word_positions']=dict(start=1,middle=1,end=1,single=1)
        text='\n'.join(['aa aa aa']*8)
        original=layout(self.e,text)
        self.assertEqual(original,layout(self.e,text,{'flow':0}))
        live=layout(self.e,text,{'flow':100})
        self.assertNotEqual(original[0],live[0])
        self.assertEqual(live,layout(self.e,text,{'flow':100}))
        self.assertEqual(live[0][0],layout(self.e,text+'\na',{'flow':100})[0][0][:-1])
        self.assertNotEqual(live[0],layout(self.e,text,{'flow':100},variant_cycle=1)[0])
        self.assertNotEqual(live[0],layout(self.e,text,{'flow':100},layout_seed=333)[0])
        with patch('rust_trajectory.glyph_transform',return_value=None):
            self.assertEqual(live,layout(self.e,text,{'flow':100}))
        starts=[path[0][0] for path in live[0][0][::6]]
        heights=[path[0][1]-path[1][1] for path in live[0][0][::6]]
        leans=[path[1][0]-path[0][0] for path in live[0][0][::6]]
        self.assertGreater(max(starts)-min(starts),.8)
        self.assertGreater(max(heights)-min(heights),.2)
        self.assertGreater(max(leans)-min(leans),.3)
        self.assertGreater(len({p[0][1] for p in live[0][0][6:12:2]}),1)
        self.assertTrue(all(2<=start<=4.8 for start in starts))
        for pitch in (5,10):
            pages,lines=layout(self.e,text,{'flow':100},_guide_step=pitch,_guide_origin=5,
                               humanize={'jitter_y':3,'jitter_rot':2,'waviness':.9},
                               line_waviness=1.5,line_curve_up_mm=1,line_curve_down_mm=1)
            self.assertEqual([l['y'] for l in lines],[5+pitch*(row+1) for row in range(8)])
            for i,path in enumerate(pages[0]):
                self.assertEqual(path[0][1],lines[i//6]['y'])
                self.assertEqual(path[-1][1],lines[i//6]['y'])

    def test_checkboxes_do_not_need_a_drawn_character(self):
        pages,lines=layout(self.e,'☐ x\n☑ y')
        self.assertTrue(all('missing_glyphs' not in l for l in lines))
        self.assertEqual(len(pages[0]),5)
        self.assertEqual(pages[0][0][0],pages[0][0][-1])
        self.assertEqual(len(pages[0][3]),3)
        self.e.fonts['one']['glyphs']['☑']=drawing()
        self.assertEqual(len(layout(self.e,'☑')[0][0]),1)

    def test_cjk_punctuation_and_latin_digit_token(self):
        test='甲乙丙、丁「一二」甲24H。乙（丙）丁！'
        pieces=list(text_tokens(test))
        self.assertIn('24H。',[piece for piece,_,_ in pieces])
        self.assertEqual([s for s,_,_ in text_tokens('甲２４Ｈ字2４H。')],['甲','２４Ｈ','字','2４H。'])
        self.assertTrue(all(test[start:end]==piece for piece,start,end in pieces))
        g=self.e.fonts['one']['glyphs']
        for ch in test:
            g[ch]=drawing()
        for width in (15,18,23):
            _,lines=layout(self.e,test,{'loops':10},width=width)
            self.assertTrue(any('24H' in row['text'] for row in lines),lines)
            self.assertEqual(''.join(row['text'] for row in lines),test)
            self.assertTrue(all(not row['text'].startswith(tuple('、」！）。')) and
                                not row['text'].endswith(tuple('「（')) for row in lines))
            self.assertTrue(all(row['x_end']<=width-2+.01 for row in lines))
            self.assertEqual([r['source_start'] for r in runs(lines)],list(range(len(test))))
        special='甲$y=あ+1$ ~乙丙~ 24H'
        self.assertEqual([s for s,_,_ in text_tokens(special)],['甲','$y=あ+1$',' ','~乙丙~',' ','24H'])

    def test_chinese_document_terms_longest_match_and_narrow_fallback(self):
        opts={'cjk_terms':['北京','北京大学','北京大學','中国香港','中國香港','𠮷野家','서울市',
                           'abc', '！',None,{},'长'*65,'!中国','a b','a$中文']}
        lex=word_lexicon(opts)
        self.assertNotIn('a',lex)
        self.assertNotIn('长',lex)
        self.assertFalse(word_lexicon(opts,'Latin 24H Русский $x^2$'))
        self.assertFalse(word_lexicon({'cjk_terms':'invalid'}))
        token='甲乙北京大学，中国香港。丙丁'
        other='甲乙北京大學，中國香港。丙丁'
        cases={token:['甲','乙','北京大学，','中国香港。','丙','丁'],
               other:['甲','乙','北京大學，','中國香港。','丙','丁'],
               '「北京大學」ABC中文24H俄语Тест，𠮷野家！서울市。':
                 ['「北京大學」','ABC','中','文','24H','俄','语','Тест，','𠮷野家！','서울市。']}
        for text,expected in cases.items():
            groups=list(text_tokens(text,lex))
            self.assertEqual([k[0] for k in groups],expected)
            self.assertTrue(all(text[a:b]==part for part,a,b in groups))
        self.assertEqual([k[0] for k in text_tokens('甲乙北京大学')],list('甲乙北京大学'))
        glyphs=self.e.fonts['one']['glyphs']
        glyphs.update({ch:drawing(10) for ch in token+other+'𠮷野家'})
        for text in [token,other]:
            pages,lines=layout(self.e,text,opts,width=18)
            self.assertEqual([l['text'] for l in lines],[text[:2],text[2:7],text[7:12],text[12:]])
            self.assertEqual(''.join(l['text'] for l in lines),text)
            self.assertTrue(all(r['x_end']<=16 for r in lines))
            # A large term may need a hard wrap. A comma or full stop stays
            # with the preceding character whenever the pair fits.
            for width in [11,12,15]:
                _,rows=layout(self.e,text,opts,width=width)
                self.assertEqual(''.join(r['text'] for r in rows),text)
                self.assertTrue(all(r['text'][0] not in '，。' for r in rows))
        _,lines=layout(self.e,'甲乙𠮷野家。',opts,width=15)
        self.assertEqual([(r['source_start'],r['source_end']) for r in runs(lines)],
                         [(0,1),(1,2),(2,4),(4,5),(5,6),(6,7)])
        self.assertEqual(layout(self.e,'abc Аа $x+1$'),layout(self.e,'abc Аа $x+1$',opts))
        punctuated='甲乙（汉），北京大学。乙丙'
        glyphs.update({ch:drawing(10) for ch in punctuated})
        for width in range(8,20):
            _,rows=layout(self.e,punctuated,width=width)
            self.assertEqual(''.join(r['text'] for r in rows),punctuated)
            self.assertTrue(all(r['x_end']<=width-2+.01 for r in rows))
            self.assertTrue(all(not r['text'].endswith('（') and not r['text'].startswith(('）','，','。')) for r in rows))

    def test_cjk_inline_formula_marks_and_caret_offsets(self):
        text='🙂甲乙（$x+1$），丙丁'
        self.e.fonts['one']['glyphs'].update({c:drawing(10) for c in '甲乙（），丙丁'})
        opts={'cjk_terms':['甲乙','丙丁']}
        self.assertIn('（$x+1$），',[s for s,_,_ in text_tokens(text)])
        for width in (10,11,16,20,24,28,30):
            pages,lines=layout(self.e,text,opts,width=width)
            self.assertTrue(all(r['x_end']<=width-2+.01 for r in lines),lines)
            self.assertTrue(all(not r['text'].endswith('（') and not r['text'].startswith(('）','，')) for r in lines))
            self.assertEqual(''.join(r['text'] for r in lines),text)
            region=next(l['formula_regions'][0] for l in lines if l['formula_regions'])
            self.assertEqual((region['source_start'],region['source_end']),(5,10))
            self.assertEqual((region['expr_start'],region['expr_end']),(6,9))
            self.assertEqual(region['latex'],'x+1')
            self.assertTrue(all(not l.get('missing_glyphs') for l in lines))
            with patch('rust_trajectory.glyph_transform',return_value=None):
                self.assertEqual((pages,lines),layout(self.e,text,opts,width=width))
        self.assertEqual([s for s,_,_ in text_tokens('a $x$ b ($x+1$).')],
                         ['a',' ','$x$',' ','b',' ','(','$x+1$',').'])

    def test_cache_on_font_replacement_and_no_op(self):
        cache=TextLayoutCache()
        def cached():
            return cache.layout(self.e,self.e.fonts['one'],'a',('one',5,9,210,297,2,7,2,2,False),
                                [],{},dict(paragraph_indent=0,ink_studio=mix()))[0]
        old=cached()
        self.assertIs(old,cached())
        self.e.fonts['two']=font('two',width=8)
        self.assertNotEqual(old,cached())
        original=layout(self.e,'Привет ab1')
        for v in ({},{'mix':[{'font_id':'bad','percent':100}]},
                  {'loops':'nan','tails':None,'sizes':{'latin':100}},['bad']):
            self.assertEqual(original,layout(self.e,'Привет ab1',v))

    def test_deformation_joins_baseline_and_thread_safety(self):
        g=self.e.fonts['one']['glyphs']['a']
        g.update(connections_enabled=True,join_in=dict(point=[0,0],handle=[-1,0]),
                 join_out=dict(point=[8,0],handle=[9,0]))
        original=copy.deepcopy(g)
        opts={'loops':70,'tails':80}
        pages,lines=layout(self.e,'aaaa',opts,_guide_step=7)
        self.assertEqual(original,g)
        self.assertEqual(len(pages[0]),7)
        for i in [1,3,5]:
            self.assertEqual(pages[0][i][0],pages[0][i-1][-1])
            self.assertEqual(pages[0][i][-1],pages[0][i+1][0])
        self.assertTrue(all(path[0][1]==lines[0]['y'] for path in pages[0]))
        self.assertNotEqual(pages,layout(self.e,'aaaa',{'loops':1},_guide_step=7)[0])
        with patch('rust_trajectory.glyph_transform',return_value=None):
            self.assertEqual((pages,lines),layout(self.e,'aaaa',opts,_guide_step=7))
        with ThreadPoolExecutor(max_workers=4) as pool:
            output=list(pool.map(lambda i:layout(self.e,'aaaa',opts,_guide_step=7),range(12)))
        self.assertTrue(all(v==(pages,lines) for v in output))
        g['strokes'][0][1][1]+=6
        self.assertNotEqual(pages,layout(self.e,'aaaa',opts,_guide_step=7)[0])

    def test_scaled_rows_keep_headroom_on_page_and_column_wraps(self):
        opts = dict(paragraph_indent=0,ink_studio={'sizes':{'latin':200}})
        for spread in [False,True]:
            pages, rows = self.e.layout_text_pages('a '*60,'one',5,9,65 if spread else 30,40,
                                                   2,2,2,2,spread,[],{},opts,True)
            self.assertGreater(len(pages),1)
            self.assertTrue(all(min(p[1] for st in page for p in st)>0 for page in pages))
            seen = set()
            for row in rows:
                loc = row['page'],row['col']
                if loc not in seen:
                    self.assertEqual(row['y'],12)
                    seen.add(loc)
        _, rows = layout(self.e,'a\n\na\na',opts['ink_studio'],compact_lines=True)
        a,b,c = [row['y'] for row in rows]
        self.assertEqual(a,17)
        self.assertAlmostEqual(b-a,c-b,places=2)
        self.assertLess(b-a,12)

    def test_bounded_cache_and_edit_benchmark(self):
        cache=ShapeCache(max_entries=20,max_points=9)
        reference=drawing()
        for i in range(10):
            cache.get(i,reference,lambda:reference)
        self.assertEqual(cache.stats()['entries'],2)
        real=FontEngine(str(SOURCE/'fonts'),'no-users')
        settings={'loops':55,'tails':45}
        text='Арктика, полярный круг. Arctic 2026. Пример рукописного текста. '*7
        def render(text):
            t=time.perf_counter()
            result=real.layout_text_pages(text,'font_01',5,8,210,297,3,4,3,3,False,[],{},
                                          dict(ink_studio=settings),True)
            return result,(time.perf_counter()-t)*1000
        render(text)
        cold,warm=[],[]
        for i in range(3):
            shape_cache.clear()
            _,t=render(text)
            cold.append(t)
            stats=shape_cache.stats()
            edited,t=render(text+'a')
            warm.append(t)
            final=shape_cache.stats()
            self.assertGreater(final['hits']-stats['hits'],50)
            self.assertLessEqual(final['misses']-stats['misses'],1)
            self.assertEqual(edited,render(text+'a')[0])
        print('Shape cache, 3 runs, median cold %.1f ms, edited %.1f ms, hits %d, new shapes %d' %
              (statistics.median(cold),statistics.median(warm),final['hits']-stats['hits'],
               final['misses']-stats['misses']))

    def test_shape_metrics_real_ink_and_angles(self):
        path=[[[0,0],[1,1],[2,0]]]
        same=[[[10-y*2,15+x*2] for x,y in path[0]]]
        self.assertLess(shape_difference(normalized_ink(path),normalized_ink(same)),.001)
        self.assertGreater(shape_difference(normalized_ink(path),normalized_ink([[[0,0],[2,0]]])),.2)
        def report(second,first=None):
            source={'text':{'content':'aa'}}
            result={'editor_strokes':[first or [[2,0],[0,0]],[[2,0],[3,0]],second],
                    'lines':[{'glyph_ranges':[dict(source_start=0,source_end=1,stroke_start=0,stroke_end=1),
                                              dict(source_start=1,source_end=2,stroke_start=1,ink_start=2,stroke_end=3)]}]}
            return analyze(source,result)
        straight=report([[3,0],[5,0]])
        self.assertEqual(straight['metrics']['sharp'],0)
        self.assertEqual(straight['metrics']['repeat_pct'],100)
        right=report([[3,0],[3,3]])
        self.assertEqual(right['metrics']['sharp'],1)
        self.assertIn('kink',[v['kind'] for v in right['issues']])
        gap=report([[6,0],[6,3]])
        self.assertEqual(gap['metrics']['detached'],1)
        self.assertIsNone(gap['metrics']['peak_angle'])
        exit_kink=report([[3,0],[5,0]],[[2,0],[2,4]])
        issue=next(i for i in exit_kink['issues'] if i['kind']=='kink')
        self.assertEqual((issue['index'],issue['x']),(0,2))
        exit_gap=report([[3,0],[5,0]],[[0,0],[0,4]])
        issue=next(i for i in exit_gap['issues'] if i['kind']=='join')
        self.assertEqual((issue['index'],issue['x']),(0,0))

    def test_inline_math_and_print_api(self):
        async def run(data):
            backend=load_backend()
            configure_backend(backend,data,SOURCE,self_test=True)
            app=backend.make_app()
            self.e.fonts['one']['glyphs'].update({c:drawing(10) for c in '甲乙北京大学北京大學，。丙丁（）'})
            for f in self.e.fonts.values():
                await request(app,'/api/fonts/save',copy.deepcopy(f))
            chinese={'text':{'font_id':'one','content':'甲乙北京大学，北京大學。丙丁（$x+1$）。','size':5},
                     'realism':{'ink_studio':{'cjk_terms':['北京大学','北京大學']},'paragraph_indent':0},
                     'page':{'width':60,'margin_left':20,'margin_right':26}}
            plotted=await request(app,'/api/compile-document',chinese)
            self.assertTrue(plotted['gcode_full'])
            self.assertEqual([l['text'] for l in plotted['lines']][:3],['甲乙','北京大学，','北京大學。'])
            self.assertEqual(plotted['editor_strokes'],(await request(app,'/api/compile-document',
                             {**chinese,'view_only':True}))['editor_strokes'])
            for content,expected in [('🙂 $数𠮷$',[[4,5,0],[5,7,0]]),('$数𠮷$',[[1,2,0],[2,4,0]])]:
                document={'text':{'font_id':'one','content':content,'size':5}}
                bad=await request(app,'/api/compile-document',document)
                self.assertEqual(bad['stats']['missing_glyphs']['characters'],['数','𠮷'])
                self.assertEqual(bad['gcode_full'],[])
                idx=await request(app,'/api/compile-document',{**document,'view_only':True,'writing_index':True})
                self.assertEqual(idx['missing'],expected)
            self.assertTrue((await request(app,'/api/compile-document',
                             {'text':{'font_id':'one','content':'$甲+乙$','size':5}}))['gcode_full'])
            payload={'text':{'font_id':'one','content':'a1a1 $x+1$','size':5,'line_spacing':8},
                     'realism':{'paragraph_indent':0,'ink_studio':mix()}}
            preview=await request(app,'/api/compile-document',{**payload,'view_only':True})
            printing=await request(app,'/api/compile-document',payload)
            self.assertEqual(preview['editor_strokes'],printing['editor_strokes'])
            self.assertTrue(printing['gcode_full'])
            self.assertTrue(printing['lines'][0]['formula_regions'])
            alternate=await request(app,'/api/compile-document',{**payload,'realism':{'paragraph_indent':0}})
            self.assertNotEqual(printing['gcode_full'],alternate['gcode_full'])
            self.assertNotEqual(printing['lines'][0]['formula_regions'][0]['width'],
                                alternate['lines'][0]['formula_regions'][0]['width'])
            specimen=await request(app,'/api/document/ink-sample',dict(font_id='one',text='ab',ink_studio=mix()))
            self.assertEqual(specimen['counts'],{'two':2})
            specimen=await request(app,'/api/document/ink-sample',
                dict(font_id='one',text='a₂',ink_studio={'flow':80},guide_step=5,repeat=3))
            self.assertEqual(specimen['counts'],{'one':6})
            self.assertEqual(specimen['baselines'],[15,20,25])
            self.assertFalse(specimen['missing'])
            script={'text':{'font_id':'one','content':'x²a₂','size':5},
                    'realism':{'ink_studio':{'flow':80}}}
            scripted=await request(app,'/api/compile-document',script)
            self.assertTrue(scripted['gcode_full'])
            self.assertEqual(scripted['editor_strokes'],(await request(app,'/api/compile-document',
                             {**script,'view_only':True}))['editor_strokes'])
            script['text']['content']='🙂x⁴'
            unknown=await request(app,'/api/compile-document',script)
            self.assertEqual(unknown['gcode_full'],[])
            self.assertEqual(unknown['stats']['missing_glyphs']['characters'],['⁴'])
            check=await request(app,'/api/compile-document',{**script,'view_only':True,'writing_index':True})
            self.assertEqual(check['missing'],[[3,4,0]])
            script['text']['content']='🙂x\n\u2063\n☑ y'
            check=await request(app,'/api/compile-document',{**script,'view_only':True,'writing_index':True})
            self.assertEqual(check['missing'],[])
            self.assertEqual(check['anchors'][0][:3],[4,0,0])
            self.assertTrue((await request(app,'/api/compile-document',script))['gcode_full'])
            check=await request(app,'/api/document/handwriting-check',dict(payload=payload))
            self.assertEqual(check['metrics']['shape_comparisons'],2)
            index=await request(app,'/api/compile-document',{
                'text':{'font_id':'one','content':'a🎓b\nx!','size':5},
                'realism':{'paragraph_styles':[{}, {'page_break_before':True}]},
                'view_only':True,'writing_index':True})
            self.assertEqual(index['missing'],[[1,3,0]])
            self.assertEqual(index['pages'],[[0,4,0],[5,7,1]])
            self.assertNotIn('gcode_full',index)
            block={'text':{'font_id':'one','content':'a','size':5},
                   'formulas':[{'id':'one','latex':'x+1','x':30,'y':20,'height':8,'wrap':False}]}
            a=await request(app,'/api/compile-document',block)
            b=await request(app,'/api/compile-document',{**block,'realism':{'ink_studio':mix()}})
            self.assertNotEqual(a['object_previews']['one']['width'],b['object_previews']['one']['width'])
        with TemporaryDirectory() as data:
            asyncio.run(run(Path(data)))

    def test_styles_keep_source_offsets_and_make_real_strokes(self):
        run={'start':2,'end':4,'bold':True,'italic':True,'underline':True,'strike':True,'scale':1.4}
        styles=[{'inline_runs':[run]},{'horizontal_rule':True},{'page_break_before':True,'quote':True}]
        text='🙂aa\n\na'
        args=dict(paragraph_styles=styles,compact_lines=True,compact_gap_mm=.6)
        pages,lines=layout(self.e,text,**args)
        with patch('rust_trajectory.glyph_transform',return_value=None):
            self.assertEqual((pages,lines),layout(self.e,text,**args))
        self.assertEqual(len(pages),2)
        self.assertEqual(len(pages[0]),8)  # 1 plain + 4 bold passes + 2 rules + 1 divider
        self.assertEqual(len(pages[1]),2)
        self.assertEqual(lines[0]['glyph_ranges'][1]['source_start'],2)
        self.assertNotIn('face',lines[0]['glyph_ranges'][0])
        self.assertTrue(lines[0]['glyph_ranges'][2]['face']['underline'])
        self.assertTrue(lines[1]['fixed_rules'])
        self.assertTrue(lines[2]['fixed_rules'])
        self.assertEqual(lines[2]['page'],1)
        self.assertGreaterEqual(min(point[1] for stroke in pages[0] for point in stroke),6.8)

    def test_ink_settings_in_problem_and_intro(self):
        config=dict(enabled=True, intro='a', given='a',given_label='a',diagram_height=0)
        def problem(ink):
            return render_problem_layout(config,self.e,'one',5,9,210,297,3,3,3,3,False,
                                         realism={'ink_studio':ink})[0]
        self.assertNotEqual(problem({}),problem(mix()))


if __name__=='__main__':
    unittest.main()
