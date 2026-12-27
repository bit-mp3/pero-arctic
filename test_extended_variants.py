"""Large imported glyph banks, literal neighbours and stable pen coordinates."""
import asyncio
import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from test_ink_identity import ids, normalized
from test_ink_studio import SOURCE, configure_backend, drawing, engine, layout, load_backend, request, runs
from cell_letters import layout as cell_layout
from formula_engine import HandwrittenFormulaLayout, formula_engine
from ink_studio import InkStudio, _slots, formula_options
from table_engine import _Pen, table_engine


def marked(n, **data):
    """Use a unique, measurable peak rather than relying on metadata alone."""
    return {'width':8+n%5,'strokes':[[[0,0],[4,6+.02*n],[7,0]]],'mark':n,**data}


def bank(size):
    e=engine()
    glyphs=e.fonts['one']['glyphs']
    glyphs.update(a=marked(1),a_v2=marked(2),a_v3=marked(3))
    glyphs['a']['variants']=[marked(i) for i in range(4,size+1)]
    return e


def studio(e,text,*,identity=None,**opts):
    return InkStudio(e.fonts['one'],e.fonts,text,opts,identities=identity)


def marker(stroke):
    return round(((stroke[0][1]-stroke[1][1])*4-6)/.02)


def fitted_marker(stroke):
    """Recover the mark after a table or cell resizes ink uniformly."""
    return round(((stroke[0][1]-stroke[1][1])/(stroke[2][0]-stroke[0][0])*7-6)/.02)


class ExtendedVariantTests(unittest.TestCase):
    def test_orders_with_both_flags_single_flags_and_legacy_inline(self):
        for explicit in [(),(2,),(3,),(2,3)]:
            glyphs={'a':marked(1)}
            for n in explicit:
                glyphs[f'a_v{n}']=marked(n)
            glyphs['a']['variants']=[marked(i) for i in range(2,260) if i not in explicit]
            slots,_=_slots(glyphs,'a')
            self.assertEqual(list(slots),list(range(1,260)))
            self.assertTrue(all(k==v['mark'] for k,v in slots.items()))
        legacy={'a':marked(1,variants=[marked(2),marked(3)])}
        self.assertEqual(list(_slots(legacy,'a')[0]),[1,2,3])
        self.assertFalse(InkStudio({'glyphs':legacy},{},'aaa',{}).active)
        larger=bank(520)
        slots,_=_slots(larger.fonts['one']['glyphs'],'a')
        self.assertEqual(len(slots),512)
        self.assertEqual(slots[512]['mark'],512)

    def test_deleted_slots_never_renumber_context_references(self):
        e=bank(12)
        glyphs=e.fonts['one']['glyphs']
        glyphs['a_v2']={'strokes':[]}
        glyphs['a_v3']=None
        glyphs['a']['variants'][1]={'strokes':[]}
        glyphs['a']['variants'][3]=None
        glyphs['a']['word_positions']=dict(start=12,middle=5,end=7,single=8)
        slots,_=_slots(glyphs,'a')
        self.assertEqual(list(slots),[1,4,6,8,9,10,11,12])
        self.assertTrue(all(k==v['mark'] for k,v in slots.items()))
        plans=studio(e,'aaa a')
        self.assertEqual(plans.choose('a',0).slot,12)
        self.assertEqual(plans.choose('a',4).slot,8)
        self.assertIn(plans.choose('a',1).slot,slots)
        self.assertIn(plans.choose('a',2).slot,slots)

    def test_complete_cycle_at_arbitrary_ids_and_refresh(self):
        for n in (4,17,256,512):
            e=bank(n)
            for start in (None,0,2,1033):
                text='a'*(n*2)
                identity=None if start is None else range(start,start+len(text))
                initial=studio(e,text,identity=identity)
                next_cycle=studio(e,text,identity=identity,variant_cycle=1)
                chosen=[initial.choose('a',i) for i in range(len(text))]
                self.assertEqual({p.slot for p in chosen[:n]},set(range(1,n+1)))
                self.assertEqual(chosen[:n],chosen[n:])
                self.assertTrue(all(p.drawn and p.glyph['mark']==p.slot for p in chosen))
                self.assertEqual([next_cycle.choose('a',i).slot for i in range(n)],
                                 [p.slot for p in chosen[1:n+1]])

    def test_gfont_roundtrip_reaches_all_512_drawings_in_the_editor(self):
        from font_interchange import decode, encode
        e=bank(512)
        raw,info,_=encode(e.fonts['one'],'gfont','a')
        restored,stat=decode(raw,'gfont')
        self.assertEqual((info['variants'],stat['variants']),(512,512))
        e.fonts['one']={**restored,'id':'one'}
        text='a'*512
        pages,rows=layout(e,text,width=188,hyphenation=False,ink_ids=ids(text,[13,512]))
        drawn=[fitted_marker(path) for page in pages for path in page]
        self.assertEqual(drawn,[g['ink_variant'] for g in runs(rows)])
        self.assertEqual(sorted(drawn),list(range(1,513)))

    def test_position_specificity_neighbour_ties_and_manual_override(self):
        e=bank(8)
        g=e.fonts['one']['glyphs']
        g['a_v2']=marked(2,position='initial')
        g['a_v3']=marked(3,position='medial')
        g['a']['variants']=[
            marked(4,position='final'),marked(5,position='isolated'),
            marked(6,position='medial',context=dict(before='b')),
            marked(7,context=dict(before='b',after='x')),
            marked(8,position='medial',context=dict(before='b',after='x'),leadIn=20,lift=7)]
        for source,index,expected in [('ab',0,2),('xaa',1,3),('ba',1,4),('!a!',1,5),('ba1',1,6),
                                      ('bax',1,8),('b\u0301ax',2,8),('Bax',1,3)]:
            plan=studio(e,source).choose('a',index)
            self.assertEqual(plan.slot,expected,(source,index))
        g['a']['word_positions']={'middle':4}
        self.assertEqual(studio(e,'bax').choose('a',1).slot,4)
        g['a']['word_positions']['middle']=0
        g['a']['variants'][-1]={'strokes':[]}
        chosen={studio(e,'bax',variant_cycle=i).choose('a',1).slot for i in range(8)}
        self.assertEqual(chosen,{6,7})
        g['a']['variants'][1]=marked(5,context={'before':' ','after':'!'})
        self.assertEqual(studio(e,' a!').choose('a',1).slot,5)
        self.assertEqual(studio(e,'a!').choose('a',0).slot,1)
        g['a']['position']='initial'
        fallback={studio(e,'a!',variant_cycle=i).choose('a',0).slot for i in range(10)}
        self.assertEqual(fallback,set(range(1,8)))

    def test_measured_advances_and_actual_shapes_after_wrap(self):
        e=bank(256)
        text='a'*256
        for book in [None,ids(text,[41,256])]:
            pages,rows=layout(e,text,width=33,hyphenation=False,ink_ids=book)
            slots=[g['ink_variant'] for g in runs(rows)]
            self.assertEqual(sorted(slots),list(range(1,257)))
            self.assertGreater(len(rows),10)
            for row in rows:
                glyphs=row['glyph_ranges']
                width=sum(marked(g['ink_variant'])['width']/4 for g in glyphs)
                self.assertAlmostEqual(row['x_end']-row['x_start'],width,delta=.001)
                self.assertLessEqual(row['x_end'],31.001)
                for g in glyphs:
                    self.assertEqual(marker(pages[row['page']][g['ink_start']]),g['ink_variant'])

    def test_context_matching_uses_original_neighbours_across_wraps(self):
        e=bank(4)
        g=e.fonts['one']['glyphs']
        g['a_v2']=marked(2,position='initial',width=12)
        g['a_v3']=marked(3,position='final',width=18)
        g['a']['variants'][0]=marked(4,position='medial',width=16,context={'before':'a','after':'a'})
        text='a'*19
        pages,rows=layout(e,text,width=14,ink_ids=ids(text),hyphenation=False)
        self.assertGreater(len(rows),5)
        self.assertEqual([g['ink_variant'] for g in runs(rows)],[2]+[4]*17+[3])
        for row in rows:
            self.assertLessEqual(row['x_end'],12.001)
        self.assertEqual([marker(s) for s in pages[0]],[2]+[4]*17+[3])
        g['a']['word_positions']={'single':4}
        lookup=formula_options(e.fonts['one'],e.fonts,{}, {})['_ink_schedule']
        self.assertEqual(lookup.formula('a',0,drawing())['mark'],4)

    def test_stable_shapes_after_insertions_with_mixed_font_and_curves(self):
        e=bank(256)
        e.fonts['two']['glyphs']['a']=marked(1,variants=[marked(i) for i in range(2,13)])
        text='a'*256
        before=ids(text,[19,256])
        oldfont=copy.deepcopy(e.fonts)
        def proof(source,book):
            return layout(e,source,{'mix':[{'font_id':'two','percent':18}],'loops':48,'tails':23},
                          width=60,ink_ids=book,hyphenation=False,humanize={'jitter_x':.8,'jitter_rot':.43})
        initial=normalized(proof(text,before),before)
        other=text[:83]+'aa'+text[83:]
        book=ids(other,[19,83,275,2,102,173])
        new=normalized(proof(other,book),book)
        self.assertEqual(len(initial),256)
        for index,(font,slot,paths) in initial.items():
            self.assertEqual(new[index][:2],(font,slot))
            for p,q in zip(paths,new[index][2]):
                for a,b in zip(p,q):
                    self.assertAlmostEqual(a,b,delta=.00201)
        self.assertEqual(e.fonts,oldfont)

    def test_context_bank_is_indexed_once_not_per_character(self):
        e=bank(512)
        slots,_=_slots(e.fonts['one']['glyphs'],'a')
        for number,shape in slots.items():
            shape['context']={'before':'a','after':chr(0x410+number%30)}
        text='a'*16384
        with patch('ink_studio._slots',wraps=_slots) as resolve:
            plan=studio(e,text,identity=range(len(text)))
            start=time.perf_counter()
            used={plan.choose('a',i).slot for i in range(len(text))}
            elapsed=time.perf_counter()-start
            self.assertEqual(used,set(range(1,513)))
            self.assertEqual(resolve.call_count,1)
            self.assertLessEqual(len(plan._options(0,'a').cache),3)
            print(f'512 variants, {len(text)} lookups in {elapsed*1000:.1f} ms, one slot index')

    def test_formula_full_512_form_cycle_single_index_and_operator_fallback(self):
        e=bank(512)
        font=e.fonts['one']
        g=font['glyphs']
        for use_schedule in (False,True):
            humanize=formula_options(font,e.fonts,{}, {}) if use_schedule else {}
            with patch('ink_studio._slots',wraps=_slots) as resolve:
                rendered=formula_engine.render_handwritten('a'*1024,g,glyph_size_mm=5,humanize=humanize)
                self.assertTrue(rendered['success'])
                self.assertEqual(resolve.call_count,1)
            selected=[marker(stroke) for stroke in rendered['strokes']]
            self.assertEqual(sorted(selected[:512]),list(range(1,513)))
            self.assertEqual(selected[:512],selected[512:])
        direct=HandwrittenFormulaLayout(g,humanize={'variant_cycle':510})
        self.assertEqual([direct.get_glyph('a')['mark'] for _ in range(5)],[511,512,1,2,3])
        g['a']['variants'][365]['position']='isolated'
        for humanize in ({},formula_options(font,e.fonts,{},{})):
            self.assertEqual(HandwrittenFormulaLayout(g,humanize=humanize).get_glyph('a')['mark'],369)
        g['a']['word_positions']={'single':512}
        g.pop('+',None)
        for humanize in ({},formula_options(font,e.fonts,{},{})):
            expr=HandwrittenFormulaLayout(g,humanize=humanize)
            self.assertEqual(expr.get_glyph('a')['mark'],512)
            self.assertEqual(expr.get_glyph('+'),HandwrittenFormulaLayout({}).get_glyph('+'))

    def test_table_and_cell_shapes_obey_word_rules_and_lazy_metrics(self):
        e=bank(512)
        g=e.fonts['one']['glyphs']

        def table(text):
            return table_engine.render_table(rows=1,cols=1,col_widths_mm=[140],row_height_mm=150,
                    draw_grid=False,header_row=False,font_glyphs=g,font_size_mm=5,cells_data=[[text]])['strokes']

        def cells(text):
            return cell_layout(dict(text=text,font_id='one',step=10,columns=32),e.fonts)['strokes']

        for render in (table,cells):
            self.assertEqual(sorted(map(fitted_marker,render('a'*512))),list(range(1,513)))
        g['b']=marked(7)
        self.assertEqual(list(map(fitted_marker,table('ab'*512)[::2])),list(range(1,513)))
        g['a']['variants'][507].update(position='medial',context={'before':'a','after':'a'})
        g['a']['variants'][508].update(position='isolated')
        g['a']['word_positions']=dict(start=376,middle=512,end=260,single=4)
        for render in (table,cells):
            self.assertEqual(list(map(fitted_marker,render('aaaa a'))),[376,512,512,260,4])
        g['a']['word_positions'].pop('middle')
        g['a']['word_positions'].pop('single')
        for render in (table,cells):
            self.assertEqual(list(map(fitted_marker,render('aaaa a'))),[376,511,511,260,512])
        pen=_Pen(g,20,160000)
        with patch.object(pen,'_metrics',wraps=pen._metrics) as measure:
            paths=list(pen.write('a '*50,0,0,100,100,5,'left','center',0))
            self.assertEqual(list(map(fitted_marker,paths)),[512]*50)
            self.assertEqual(measure.call_count,1)

    def test_live_sample_and_real_compiler_agree_after_font_reload(self):
        async def run(folder):
            backend=load_backend()
            configure_backend(backend,folder,SOURCE,self_test=True)
            app=backend.make_app()
            face=bank(256).fonts['one']
            await request(app,'/api/fonts/save',face)
            backend.font_engine.load_all_fonts()
            sampled=set()
            for cycle in (0,100,200):
                sample=await request(app,'/api/document/ink-sample',
                                     dict(font_id='one',text='a'*100,size=5,variant_cycle=cycle))
                self.assertFalse(sample['missing'])
                sampled.update(marker(path) for path in sample['strokes'])
            self.assertEqual(sampled,set(range(1,257)))
            text='a'*256
            data={'text':{'font_id':'one','content':text,'size':5},
                  'realism':{'ink_ids':ids(text,[11,256]),'paragraph_indent':0,'hyphenation':False}}
            preview=await request(app,'/api/compile-document',{**data,'view_only':True})
            saved=await request(app,'/api/compile-document',data)
            self.assertTrue(saved['gcode_full'])
            self.assertEqual(preview['editor_strokes'],saved['editor_strokes'])
            self.assertEqual(sorted(marker(path) for path in saved['print_strokes']),list(range(1,257)))
            self.assertEqual(saved['gcode_full'],(await request(app,'/api/compile-document',data))['gcode_full'])
            # Compare the real table dialog, main canvas and print payload after
            # saving the font again with explicit roles beyond workshop slot 3.
            face['glyphs']['a']['word_positions']=dict(start=196,middle=256,end=155,single=8)
            await request(app,'/api/fonts/save',face)
            backend.font_engine.load_all_fonts()
            page=dict(width=210,height=297)
            table=dict(rows=1,cols=1,draw_grid=False,header_row=False,font_size_mm=5,
                       col_widths_mm=[100],row_height_mm=15,cells_data=[['aaaa a']])
            sample=await request(app,'/api/table-studio/preview',dict(table=table,page=page,font_id='one'))
            with_table=await request(app,'/api/compile-document',
                dict(text=dict(font_id='one',content='',size=5),tables=[table],page=page))
            self.assertTrue(with_table['gcode_full'])
            self.assertEqual(with_table['editor_strokes'],sample['strokes'])
            self.assertEqual(list(map(fitted_marker,sample['strokes'])),[196,256,256,155,8])
            self.assertEqual(list(map(fitted_marker,with_table['print_strokes'])),[196,256,256,155,8])
        with TemporaryDirectory() as path:
            asyncio.run(run(Path(path)))


if __name__=='__main__':
    unittest.main()
