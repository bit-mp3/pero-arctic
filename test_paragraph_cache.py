"""Verify paragraph checkpoint layouts against uncached full renders."""
import asyncio
import copy
import random
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from test_ink_identity import ids
from test_ink_studio import configure_backend, drawing, engine, load_backend, request, SOURCE
from text_layout_cache import TextLayoutCache


class Document:
    def __init__(self,text):
        self.text=text
        self.next=len(text)
        self.keys=list(range(len(text)))

    def update(self,start,n,value):
        self.text=self.text[:start]+value+self.text[start+n:]
        self.keys[start:start+n]=list(range(self.next,self.next+len(value)))
        self.next+=len(value)

    def book(self):
        runs=[]
        for key in self.keys:
            if runs and runs[-2]+runs[-1]==key:
                runs[-1]+=1
            else:
                runs.extend((key,1))
        return ids(self.text,runs)


class ParagraphTests(unittest.TestCase):
    def setUp(self):
        self.engine=engine()
        self.engine.fonts['one']['glyphs'].update(a_v2=drawing(11,top=.75),a_v3=drawing(12,top=.9))
        self.cache=TextLayoutCache()
        self.settings=('one',5,9,142,88,7,9,7,7,False)
        self.humanize=dict(jitter_x=.82,jitter_y=.94,jitter_rot=.68,jitter_size=.85,waviness=.68)
        self.options=dict(paragraph_indent=2,spacing_variation=.5,left_jitter=.6,line_start_drift_mm=.8,
                          line_waviness=.4,natural_typos=False,ink_studio={'loops':50,'tails':44,'flow':64})
        self.doc=Document('\n'.join(['aaaaa bab 12']*84))
        self.obstacles=[]

    def test_explicit_blank_pages(self):
        for compact in (True,False):
            for content, count in (('a\n',2), ('\n',2), ('a\n\n',3), ('a\n\nb',3)):
                self.options.update(compact_lines=compact,paragraph_styles=[{}]+
                                    [dict(page_break_before=True) for _ in range(count-1)])
                pages,lines=self.engine.layout_text_pages(content,*self.settings,self.obstacles,self.humanize,self.options,True)
                self.assertEqual(len(pages),count,(content,compact))
                self.assertEqual(lines[-1]['page'],count-1)
                self.assertEqual(lines[-1]['char_end'],len(content))
                if content.endswith('\n'):
                    self.assertFalse(pages[-1])
                self.doc=Document(content)
                self.checked()

    def checked(self):
        text=self.doc.text
        realism={**self.options,'ink_ids':self.doc.book()}
        actual=self.cache.layout(self.engine,self.engine.fonts['one'],text,self.settings,
                                 self.obstacles,self.humanize,realism)
        expected,rows=self.engine.layout_text_pages(text,*self.settings,self.obstacles,self.humanize,realism,True)
        by_page={}
        for line in rows:
            by_page.setdefault(line['page'],[]).append(line)
        self.assertEqual(len(expected),len(actual[0]))
        for i,(before,after) in enumerate(zip(expected,actual[0])):
            self.assertTrue(before==after,f'Strokes changed on page {i}')
        self.assertEqual(list(by_page),list(actual[1]))
        for i,group in by_page.items():
            self.assertEqual(len(group),len(actual[1][i]))
            for first,second in zip(group,actual[1][i]):
                self.assertEqual(first,second)
        return actual

    def test_insert_prefix_middle_last_and_preserve_original(self):
        before=self.checked()
        untouched=copy.deepcopy(before)
        self.doc.update(0,0,'a')
        edited=self.checked()
        self.assertIs(before[0][-1],edited[0][-1])
        self.doc.update(37*13+1,1,'ba')
        middle=self.checked()
        self.assertIs(edited[0][-1],middle[0][-1])
        self.assertIs(edited[0][0],middle[0][0])
        self.doc.update(len(self.doc.text)-1,1,'1')
        after=self.checked()
        self.assertIs(after[0][0],middle[0][0])
        self.assertEqual(untouched,before)
        self.doc.update(3,0,' xx '*80)
        self.checked()
        self.doc.update(2,0,'a\n')
        self.checked()
        self.doc.update(2,2,'')
        self.checked()

    def test_shifts_guides_page_breaks_mixed_fonts_and_replacements(self):
        self.settings=('one',4,8,186,100,8,5,8,6,True)
        self.options.update(_guide_step=7,_guide_origin=5,paragraph_styles=[
            dict(align=('center','right','left')[i%3],first_line_indent=i%7,
                 quote=i%9==0,page_break_before=i%19==0,
                 inline_runs=[dict(start=0,end=3,scale=1.28,bold=True,underline=True)] if i%7==0 else [])
            for i in range(84)])
        self.options['ink_studio'].update(mix=[{'font_id':'two','percent':20}],sizes={'digits':118})
        self.checked()
        for where,n,value in [(36*13,1,'b'),(0,1,'bb'),(1,1,''),(60*13,6,'a'),(4,3,'ab1')]:
            self.doc.update(where,n,value)
            self.checked()
        self.options['paragraph_styles'][52]['align']='left'
        self.options['paragraph_styles'][40]['first_line_indent']=7
        self.checked()
        self.options['variant_cycle']=2
        self.checked()
        self.options['layout_seed']=321
        self.checked()
        self.engine.fonts['two']=copy.deepcopy(self.engine.fonts['two'])
        self.engine.fonts['two']['glyphs']['a']=drawing(30)
        self.checked()

    def test_invalidate_objects_origin_margins_and_font_size(self):
        self.checked()
        self.obstacles=[dict(x=23,y=13,width=59,height=35,wrap_margin=3,page=2)]
        wrapped=self.checked()
        self.assertIsNone(self.cache.entry[6])
        self.obstacles[0].update(x=61,page=3)
        moved=self.checked()
        self.assertNotEqual(wrapped[0],moved[0])
        self.obstacles=[]
        self.checked()
        for index,value in ((5,18),(6,2),(7,20),(8,15),(1,3.8),(9,True)):
            self.settings=(*self.settings[:index],value,*self.settings[index+1:])
            self.checked()
        self.options.update(_guide_step=6,_guide_origin=10)
        self.checked()
        self.options.update(_guide_origin=12)
        self.checked()

    def test_prior_identity_changes_on_same_content_and_safe_fallbacks(self):
        first=self.checked()
        self.doc.update(5,2,self.doc.text[5:7])
        self.assertNotEqual(first,self.checked())
        self.options.update(compact_lines=True)
        self.checked()
        self.assertIsNone(self.cache.entry[6])
        self.options.update(compact_lines=False)
        for special in ('🙂','$x+1$'):
            text=self.doc.text+special
            settings={**self.options,'ink_ids':ids(text)}
            self.cache.layout(self.engine,self.engine.fonts['one'],text,self.settings,[],self.humanize,settings)
            self.assertIsNone(self.cache.entry[6])
        for book in [None,{'crc':17,'runs':[0,10**18]}]:
            self.cache.layout(self.engine,self.engine.fonts['one'],self.doc.text,self.settings,[],{},
                              {**self.options,'ink_ids':book})
            self.assertIsNone(self.cache.entry[6])

    def test_random_edits_with_simulated_typos_and_line_wrapping(self):
        rng=random.Random(3107)
        self.options.update(natural_typos=True,error_rate=.2,line_curve_up_mm=.7,line_curve_down_mm=.6)
        self.settings=('one',5,9,58,98,4,4,4,4,False)
        self.doc=Document('\n'.join('' if i%17==0 else 'aaaab bab 12 ab aabb' for i in range(57)))
        self.checked()
        for _ in range(22):
            pos=rng.randrange(len(self.doc.text)-4)
            count=min(rng.randrange(5),len(self.doc.text[pos:].split('\n',1)[0]))
            self.doc.update(pos,count,rng.choice(['x','aa','b 1 b',' ','АаБ','~xx~','']))
            self.checked()

    def test_exact_print_job_all_pages_and_moved_picture(self):
        async def run(path):
            backend=load_backend()
            configure_backend(backend,path,SOURCE,self_test=True)
            app=backend.make_app()
            for f in self.engine.fonts.values():
                await request(app,'/api/fonts/save',copy.deepcopy(f))
            backend.image_engine.process_image=lambda raw,x,y,*a,**kw:[[[x,y],[x+2,y+2]]]
            async def compile_page(index,pictures=()):
                payload={'text':{'font_id':'one','content':self.doc.text,'size':5,'humanize':self.humanize,'line_spacing':8},
                         'page':dict(width=145,height=155,margin_left=9,margin_right=10,margin_top=10,margin_bottom=8),
                         'realism':{**self.options,'ink_ids':self.doc.book()},'images':list(pictures),
                         'active_page_idx':index,'editor_response':True,'preview_neighbor':index+1}
                warm=await request(app,'/api/compile-document',payload)
                previous=backend.text_layout_cache
                try:
                    backend.text_layout_cache=TextLayoutCache()
                    cold=await request(app,'/api/compile-document',payload)
                finally:
                    backend.text_layout_cache=previous
                self.assertTrue(warm['gcode_full'])
                for key in ('current_page','total_pages','lines','editor_strokes','print_strokes','stats',
                            'gcode_full','image_stroke_range','neighbor_preview'):
                    self.assertTrue(warm.get(key)==cold.get(key),f'{key} mismatch on page {index}')
                return warm
            original=await compile_page(0)
            self.assertGreater(original['total_pages'],2)
            self.doc.update(0,0,'ab')
            for page in [0,1,original['total_pages']-1]:
                await compile_page(page)
            picture={'base64':'AA==','page':1,'x':40,'y':21,'width':36,'height':42,'wrap':True}
            page=await compile_page(1,[picture])
            self.assertEqual(page['editor_strokes'][-1],[[40,21],[42,23]])
            picture.update(page=2,x=67)
            page=await compile_page(1,[picture])
            self.assertEqual(page['image_stroke_range'][0],page['image_stroke_range'][1])
            page=await compile_page(2,[picture])
            self.assertEqual(page['editor_strokes'][-1],[[67,21],[69,23]])
        with TemporaryDirectory() as path:
            asyncio.run(run(Path(path)))


if __name__=='__main__':
    unittest.main()
