"""Optional handwritten Markdown, Word and the real offline G-code pipeline."""
import io
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from test_ink_studio import engine, layout, runs
from test_paragraph_cache import Document
from text_layout_cache import TextLayoutCache
from line_compaction import inspect_spacing
from writing_styles import Face, PLAIN, WritingStyles, wavy_rule
import studio_cli as cli
import word_draft as wd


class AccentTests(unittest.TestCase):
    def test_face_offsets_and_priority(self):
        source='🙂a b'
        row=dict(inline_runs=[dict(start=2,end=3,underline=True,wavy=True,italic=True,strike=True)])
        styles=WritingStyles(source,[row])
        self.assertEqual(styles.at(0),PLAIN)
        self.assertEqual(styles.at(1),Face(1,True,False,False,True,True))
        self.assertEqual(styles.at(2),PLAIN)
        pages,lines=layout(engine(),source,paragraph_styles=[row])
        self.assertEqual([g['source_start'] for g in runs(lines)],[0,2,4])
        self.assertTrue(runs(lines)[1]['face']['wavy'])
        self.assertEqual(len(pages[0][-2]),2)  # Straight strike through.
        self.assertGreater(len(pages[0][-1]),2)
        self.assertEqual(layout(engine(),source,paragraph_styles=[{'quote_line':False}]),
                         layout(engine(),source))

    def test_waves_are_single_strokes_with_bounded_amplitude(self):
        wave=wavy_rule(1.3,188.4,79.8,5,80)
        self.assertEqual(wave,wavy_rule(1.3,188.4,79.8,5,80))
        self.assertEqual((wave[0][0],wave[-1][0]),(1.3,188.4))
        self.assertEqual(wave[0][1],wave[-1][1])
        self.assertTrue(all(b[0]>a[0] for a,b in zip(wave,wave[1:])))
        self.assertTrue(all(79.4<y<80 for _,y in wave))
        self.assertTrue(any(y<wave[0][1] for _,y in wave))
        self.assertTrue(any(y>wave[0][1] for _,y in wave))
        source='aa aa aa aa aa aa aa'
        pages,lines=layout(engine(),source,width=30,paragraph_styles=[
            dict(inline_runs=[dict(start=0,end=len(source),wavy=True)])])
        self.assertGreater(len(lines),1)
        for line in lines:
            waves=[s for s in pages[0][line['stroke_start']:line['stroke_end']] if len(s)>4]
            self.assertEqual(len(waves),1)
            self.assertGreaterEqual(waves[0][0][0],line['x_start']-.01)
            self.assertLessEqual(waves[0][-1][0],line['x_end']+.01)

    def test_quote_restarts_per_page_column_and_around_obstacles(self):
        style=dict(quote_line=True,quote=True,align='center',first_line_indent=0)
        def book(obstacles):
            return engine().layout_text_pages('aa '*49+'aa\nab','one',5,9,65,41,2,7,2,2,True,obstacles,{},
                     dict(paragraph_indent=0,paragraph_styles=[style]),True)
        pages,rows=book([])
        self.assertGreater(len(pages),1)
        self.assertFalse(rows[-1].get('quote_line'))
        self.assertEqual(rows[-1]['x_start'],40.5 if rows[-1]['col'] else 2)
        seen=set()
        for row in rows[:-1]:
            key=row['page'],row['col']
            if key not in seen:
                self.assertTrue(row['quote_line'])
                self.assertEqual(row['fixed_rules'],[row['stroke_end']-1])
                rail=pages[row['page']][row['stroke_end']-1]
                self.assertEqual(rail[0][0],rail[1][0])
                self.assertLess(rail[0][0],row['x_start'])
                self.assertLess(rail[0][1],row['y'])
                self.assertGreater(rail[-1][1],max(r['y'] for r in rows[:-1] if (r['page'],r['col'])==key))
            else:
                self.assertNotIn('fixed_rules',row)
            seen.add(key)
        blocked,brows=book([dict(page=0,x=2,y=15,width=2,height=10,wrap_margin=0)])
        rails=[blocked[0][r['stroke_end']-1] for r in brows if r['page']==r['col']==0 and r.get('quote_line')]
        self.assertEqual(len(rails),2)
        self.assertTrue(rails[0][-1][1]<15<25<rails[1][0][1])

    def test_alignment_does_not_push_wave_past_paper(self):
        source='aa   aa   aa   aa  aa'
        for align in ('center','right'):
            for kind in ('wavy','underline','strike'):
                pages,lines=layout(engine(),source,width=25,paragraph_styles=[
                    dict(align=align,quote_line=True,inline_runs=[{'start':0,'end':len(source),kind:True}])])
                self.assertGreater(len(lines),1)
                marks=[s for s in pages[0] if len(s)>4 or (len(s)==2 and s[0][1]==s[1][1])]
                self.assertEqual(len(marks),len(lines))
                self.assertLessEqual(max(x for mark in marks for x,_ in mark),23.001)

    def test_compaction_ignores_only_marked_quote_rail(self):
        pages=[[[[11,7],[11,10]],[[2,7],[2,50]],[[2,13],[11,13]]]]
        first=dict(page=0,col=0,y=10,stroke_start=0,stroke_end=2)
        second=dict(page=0,col=0,y=16,stroke_start=2,stroke_end=3)
        for metadata in ({},{'fixed_rules':[1]},{'quote_line':True},{'quote_line':True,'fixed_rules':[0]}):
            _,gap,_=inspect_spacing(pages,[dict(first,**metadata),second],1)
            self.assertEqual(gap,-37)  # Vertical ink, sketch or ordinary rule stays.
        _,gap,_=inspect_spacing(pages,[dict(first,quote_line=True,fixed_rules=[1]),second],1)
        self.assertEqual(gap,3)
        text='aa '*36+'a'
        _,rows=layout(engine(),text,width=27,paragraph_styles=[dict(quote_line=True)],compact_lines=True)
        self.assertGreater(len(rows),3)
        self.assertLess(rows[0]['effective_line_spacing'],9)

    def test_paragraph_cache_rails_are_not_extended_across_edits(self):
        e,cache=engine(),TextLayoutCache()
        args=('one',5,9,46,74,2,7,2,2,False)
        doc=Document('\n'.join(['aa aa aa aa aa aa aa aa']*30))
        rows=[dict(quote_line=i%2==0,inline_runs=[dict(start=0,end=5,wavy=True)]) for i in range(30)]
        for edit in (0,15,113,0):
            if edit:doc.update(edit,0,'aa ')
            settings=dict(paragraph_styles=rows,ink_ids=doc.book(),paragraph_indent=0)
            pages,by_page=cache.layout(e,e.fonts['one'],doc.text,args,[],{},settings)
            actual=e.layout_text_pages(doc.text,*args,[],{},settings,True)
            self.assertEqual(pages,actual[0])
            self.assertEqual([row for group in by_page.values() for row in group],actual[1])

    def test_cli_and_editable_word(self):
        source='> 🙂 **one** *two* __three__ ~~four~~ $x*y*z$ `*a*`\n*italic*'
        plain,old=cli.markdown(source)
        self.assertTrue(old[0]['quote'])
        self.assertNotIn('quote_line',old[0])
        self.assertTrue(old[0]['inline_runs'][0]['bold'])
        self.assertTrue(old[1]['inline_runs'][0]['italic'])
        text,rows=cli.markdown(source,handwritten=True,quote_line=True)
        self.assertEqual(text,'🙂 one two three four $x*y*z$ *a*\nitalic')
        self.assertTrue(rows[0]['quote_line'])
        self.assertTrue(any(r['start']==7 and r.get('wavy') for r in rows[0]['inline_runs']))
        raw,_=wd.make_docx(dict(text=text,realism={'paragraph_styles':rows}))
        with ZipFile(io.BytesIO(raw)) as docx:
            root=ET.fromstring(docx.read('word/document.xml'))
        by_word={r.findtext('w:t','',wd.NS):r for r in root.findall('.//w:r',wd.NS)}
        for word,kind in [('one','single'),('two','wave'),('three','single'),('italic','wave')]:
            self.assertEqual(by_word[word].find('w:rPr/w:u',wd.NS).get('{'+wd.NS['w']+'}val'),kind)
        self.assertIsNotNone(by_word['two'].find('w:rPr/w:i',wd.NS))
        self.assertIsNotNone(by_word['four'].find('w:rPr/w:strike',wd.NS))
        self.assertEqual(len(root.findall('.//w:pPr/w:pBdr/w:left',wd.NS)),1)

    def test_real_offline_export_with_no_port_or_network_access(self):
        from backend.test_studio_cli import CliTests
        case=CliTests()
        self.addCleanup(lambda:self.assertTrue(case.doCleanups()))
        case.setUp()
        source=case.data('emphasis.md','> *Arctic* and **sky**\nA row')
        def export(*options):
            result=case.execute(source,'--format','gcode',*options)
            path=Path(result['documents'][0]['outputs'][0])
            data=path.read_text('ascii')
            self.assertTrue(data.startswith('G21\nG90\nG94\n'))
            self.assertTrue(data.endswith('G1 Z0.000 F500\n'))
            return data
        normal=export()
        wave=export('--md-handwritten')
        quoted=export('--md-handwritten','--md-quote-line')
        self.assertNotEqual(normal,wave)
        self.assertNotEqual(wave,quoted)
        self.assertEqual(quoted,export('--md-handwritten','--md-quote-line'))


if __name__=='__main__':
    unittest.main()
