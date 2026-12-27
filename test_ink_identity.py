"""Verify stable letters on the layout, cache and actual G-code paths."""
import asyncio
import copy
import gc
import os
import random
import statistics
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zlib import crc32

from test_ink_studio import configure_backend, drawing, engine, layout, load_backend, request, SOURCE
from ink_identity import decode_ids
from cursive_links import bridge
from font_engine import FontEngine
from text_layout_cache import TextLayoutCache


def ids(text, runs=None):
    encoded=text.encode('utf-16-le')
    n=len(encoded)//2
    runs=runs or [0,n]
    return {'v':1,'next':max(a+b for a,b in zip(runs[::2],runs[1::2])),
            'units':n,'crc':crc32(encoded),'runs':runs}


def local_paths(paths):
    x0,y0=paths[0][0]
    return [(x-x0,y-y0) for stroke in paths for x,y in stroke]


def original_bridge(previous,current):
    a,b=previous
    c,d=current[1],current[0]
    return [[round((1-t)**3*a[j]+3*(1-t)**2*t*b[j]+3*(1-t)*t*t*c[j]+t**3*d[j],3)
             for j in (0,1)] for t in [i/16 for i in range(17)]]


def normalized(data,book):
    pages,rows=data
    keys=[key for a,n in zip(book['runs'][::2],book['runs'][1::2]) for key in range(a,a+n)]
    shapes={}
    for row in rows:
        for glyph in row['glyph_ranges']:
            first,last=glyph['ink_start'],glyph['stroke_end']
            shapes[keys[glyph['source_start']]]=(glyph['ink_font'],glyph['ink_variant'],
                local_paths(pages[row['page']][first:last]))
    return shapes


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.e=engine()
        self.e.fonts['one']['glyphs'].update(a_v2=drawing(11,top=.75),a_v3=drawing(12,top=.9))
        self.humanize=dict(jitter_x=.82,jitter_y=.94,jitter_rot=.68,jitter_size=.85,waviness=.68)
        self.options={'mix':[{'font_id':'two','percent':27}],'loops':76,'tails':50}

    def check_ink(self,first,second,expected):
        keys=set(first)&set(second)
        self.assertEqual(len(keys),expected)
        for i in sorted(keys):
            self.assertEqual(first[i][:2],second[i][:2],i)
            a,b=first[i][2],second[i][2]
            self.assertEqual(len(a),len(b))
            for pair1,pair2 in zip(a,b):
                for x,y in zip(pair1,pair2):
                    # Points are rounded to .001 mm before translation.
                    self.assertAlmostEqual(x,y,delta=.00201,msg=f'ID {i}')

    def test_native_js_ids_and_bad_imports(self):
        raw={'v':1,'next':6,'units':6,'crc':937458077,'runs':[0,6]}
        self.assertEqual(list(decode_ids('а🙂b𠮷',raw)),[0,1,3,4])
        self.assertIsNone(decode_ids('а🙂x𠮷',raw))
        for bad in ([1,4,0,2],[0,2,1],[-1,3,1,3],[0,10**18],[0,True,1,5],None):
            self.assertIsNone(decode_ids('а🙂b𠮷',{**raw,'runs':bad}))
        original=layout(self.e,'a🙂a')
        self.assertEqual(original,layout(self.e,'a🙂a',ink_ids=raw))

    def test_exact_join_and_runtime(self):
        rng=random.Random(45)
        pairs=[[[[round(rng.uniform(-25,330),3) for _ in range(2)] for _ in range(2)] for _ in range(2)]
               for _ in range(3000)]
        for pair in pairs:
            self.assertEqual(bridge(*pair),original_bridge(*pair))
        def speed(function):
            durations=[]
            for _ in range(3):
                mark=time.perf_counter()
                for pair in pairs:function(*pair)
                durations.append((time.perf_counter()-mark)*1000)
            return statistics.median(durations)
        print(f'3000 exact cursive joins, {speed(original_bridge):.1f} ms original, {speed(bridge):.1f} ms prepared')

    def test_new_start_and_same_letter_in_middle_preserve_every_other_shape(self):
        for options in [None,self.options,{**self.options,'flow':80}]:
            before='ababaa aba'
            prefix='aba aba '
            middle='a'
            for where,change in [(0,prefix),(3,middle),(7,'🙂')]:
                after=before[:where]+change+before[where:]
                n=len(change.encode('utf-16-le'))//2
                runs=([0,where] if where else [])+[len(before),n,where,len(before)-where]
                a,b=ids(before),ids(after,runs)
                def render(text,book):
                    return layout(self.e,text,options,humanize=self.humanize,ink_ids=book,
                                  spacing_variation=.45,line_waviness=.55)
                old=render(before,a)
                new=render(after,b)
                with self.subTest(options=options,where=where,change=change):
                    self.check_ink(normalized(old,a),normalized(new,b),9)
                with patch('rust_trajectory.glyph_transform',return_value=None):
                    self.assertEqual(new,render(after,b))

    def test_delete_emoji_and_reflow_across_pages(self):
        before='a🙂a aba aba '*140
        after=before[2:]
        a,b=ids(before),ids(after,[3,len(before.encode('utf-16-le'))//2-3])
        def render(text,book):
            return layout(self.e,text,self.options,width=47,humanize=self.humanize,ink_ids=book,
                          _guide_step=7,spacing_variation=.6)
        old,new=render(before,a),render(after,b)
        self.assertGreater(len(new[0]),1)
        self.assertTrue(all(not row['y']%7 for row in new[1]))
        self.check_ink(normalized(old,a),normalized(new,b),9*140-2)

    def test_cache_identity_and_deliberate_refresh(self):
        text='a'*32
        cache=TextLayoutCache()
        def cached(book,cycle=0):
            return cache.layout(self.e,self.e.fonts['one'],text,('one',5,9,210,297,2,7,2,2,False),
                                [],self.humanize,dict(paragraph_indent=0,ink_ids=book,variant_cycle=cycle,
                                                     _ink_sample=True))[0]
        a=ids(text)
        initial=cached(a)
        self.assertIs(initial,cached(copy.deepcopy(a)))
        self.assertNotEqual(initial,cached(a,1))
        self.assertEqual(initial,cached(a))
        self.assertNotEqual(initial,cached(ids(text,[32,1,1,31])))
        self.assertEqual(initial,cached(a))
        self.assertNotEqual(initial,layout(self.e,text,ink_ids=a,layout_seed=12,humanize=self.humanize)[0])

    def test_preview_print_and_saved_metadata(self):
        async def run(data):
            backend=load_backend()
            configure_backend(backend,data,SOURCE,self_test=True)
            app=backend.make_app()
            for f in self.e.fonts.values():
                await request(app,'/api/fonts/save',copy.deepcopy(f))
            text='aba aba ababaa aba $x+1$'
            book=ids(text,[len(text)-8,8,0,len(text)-8])
            body={'text':{'font_id':'one','content':text,'size':5,'humanize':self.humanize},
                  'realism':{'ink_ids':book,'ink_studio':self.options,'paragraph_indent':0}}
            preview=await request(app,'/api/compile-document',{**body,'view_only':True})
            saved=await request(app,'/api/compile-document',body)
            self.assertTrue(saved['gcode_full'])
            self.assertEqual(preview['editor_strokes'],saved['editor_strokes'])
            self.assertEqual(saved['gcode_full'],(await request(app,'/api/compile-document',body))['gcode_full'])
            body['realism']['variant_cycle']=1
            other=await request(app,'/api/compile-document',body)
            self.assertNotEqual(saved['gcode_full'],other['gcode_full'])
            body['realism']['variant_cycle']=0
            self.assertEqual(saved['gcode_full'],(await request(app,'/api/compile-document',body))['gcode_full'])
        with TemporaryDirectory() as path:
            asyncio.run(run(Path(path)))

    def test_cost_of_stable_schedule(self):
        text='aaba abba aa 12 '*140
        legacy,stable=[],[]
        book=ids(text)
        for _ in range(4):
            for times,metadata in ((legacy,None),(stable,book)):
                started=time.perf_counter()
                layout(self.e,text,self.options,humanize=self.humanize,ink_ids=metadata)
                times.append(1000*(time.perf_counter()-started))
        print(f'{len(text)} source characters, {statistics.median(legacy):.1f} ms legacy, '
              f'{statistics.median(stable):.1f} ms with IDs')

    def test_shipped_font_layout(self):
        writing=FontEngine(str(SOURCE/'fonts'),'no-user-fonts')
        extended=os.environ.get('ARCTIC_INK_BENCH')=='1'
        text='Процесс подготовки текста и почерка. Повторяемость образцов. '*(70 if extended else 28)
        book=ids(text)
        def render(registered):
            return writing.layout_text_pages(text,'font_01',5,8,210,297,12,12,14,14,False,
                [],self.humanize,{'ink_ids':book if registered else None},True)
        times=[[],[],[]]
        for i in range(9 if extended else 3):
            for index in (i%3,(i+1)%3,(i+2)%3):
                with patch('cursive_links.bridge',original_bridge if index<2 else bridge):
                    prior=gc.isenabled()
                    if extended:
                        gc.collect()
                        gc.disable()
                    try:
                        start=time.perf_counter()
                        result=render(bool(index))
                        times[index].append((time.perf_counter()-start)*1000)
                    finally:
                        if extended and prior:gc.enable()
                    if i==0 and index==1:
                        reference=result
                    if i==0 and index==2:
                        self.assertEqual(reference,result)
        before,old,new=map(statistics.median,times)
        print(f'{len(text)} font_01 characters, legacy {before:.1f} ms, IDs with original joins {old:.1f} ms, '
              f'same points with prepared joins {new:.1f} ms')


if __name__=='__main__':
    unittest.main()
