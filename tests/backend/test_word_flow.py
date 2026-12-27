"""Opt-in styled DOCX import. The default plain importer is a separate contract."""
import _app_paths  # Make source modules available to standalone runs.
from io import BytesIO
import unittest
from zipfile import ZipFile

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def docx(body, styles="", preamble=""):
    xml = f'{preamble}<w:document xmlns:w="{W}" xmlns:m="{M}"><w:body>{body}</w:body></w:document>'
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("word/document.xml", xml.encode())
        if styles:
            archive.writestr("word/styles.xml", styles.encode())
    return data.getvalue()


def sample():
    return docx("""
    <w:p><w:pPr><w:pStyle w:val="Heading"/></w:pPr>
     <w:r><w:t>Измерение скорости</w:t></w:r>
    </w:p>
    <w:p><w:pPr><w:ind w:firstLine="340"/></w:pPr>
     <w:r><w:t>Первый опыт. </w:t></w:r>
     <w:r><w:rPr><w:i/><w:u w:val="single"/></w:rPr><w:t>Начало движения.</w:t></w:r>
    </w:p>
    <w:tbl><w:tblGrid><w:gridCol w:w="1700"/><w:gridCol w:w="1700"/></w:tblGrid>
      <w:tr><w:tc><w:p><w:r><w:t>Путь</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>Время</w:t></w:r></w:p></w:tc></w:tr>
      <w:tr><w:tc><w:p><w:r><w:t>12 м</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>3 с</w:t></w:r></w:p></w:tc></w:tr>
    </w:tbl>
    <w:p><w:pPr><w:pBdr><w:left w:val="single"/></w:pBdr></w:pPr>
     <w:r><w:t>Скорость </w:t></w:r><m:oMath><m:r><m:t>v=s/t</m:t></m:r></m:oMath>
    </w:p>
    <w:p><w:r><w:br w:type="page"/></w:r></w:p>
    <w:p><w:r><w:rPr><w:u w:val="wave"/></w:rPr><w:t>Результаты</w:t></w:r>
     <w:r><w:t> второго опыта</w:t></w:r>
    </w:p>
    <w:p><w:pPr><w:jc w:val="right"/></w:pPr>
     <w:r><w:rPr><w:strike/></w:rPr><w:t>3 м/с</w:t></w:r>
     <w:r><w:t>  4 м/с</w:t></w:r></w:p>
    """, f"""<w:styles xmlns:w="{W}">
    <w:docDefaults><w:rPrDefault><w:rPr><w:sz w:val="24"/></w:rPr></w:rPrDefault></w:docDefaults>
    <w:style w:type="paragraph" w:styleId="Base"><w:rPr><w:b/></w:rPr></w:style>
    <w:style w:type="paragraph" w:styleId="Heading"><w:basedOn w:val="Base"/>
     <w:pPr><w:jc w:val="center"/></w:pPr><w:rPr><w:sz w:val="36"/></w:rPr></w:style>
    </w:styles>""")


def unpack(blob):
    import app
    info, tables = {}, []
    text, images, count = app.extract_docx(blob, with_count=True, tables=tables, formatting=info)
    return text, info['paragraph_styles'], tables, images, count


class WordFlow(unittest.TestCase):
    def test_following_paragraph_clears_last_table_segment_until_moved(self):
        from font_engine import FontEngine
        from table_engine import table_engine
        glyphs={'A':dict(width=12, strokes=[[[1,0],[6,20],[11,0]]])}
        engine=FontEngine.__new__(FontEngine)
        engine.fonts={'test':dict(glyphs=glyphs,cap_height=20)}
        table=dict(rows=7,cols=1,page=0,x=10,y=45,row_height_mm=10,word_block=True,
                   word_anchor=dict(paragraph=1,placed_page=0,x=10,y=45))
        def place(**changes):
            obstacles=[]
            table_engine.layout_pages([dict(table,**changes)],glyphs,20,obstacles,
                                      dict(width=120,height=95,margin_top=5,margin_bottom=5))
            _, lines=engine.layout_text_pages('A\nA','test',5,10,120,95,5,5,5,5,False,
                                               obstacles,{},dict(_guide_step=5),return_lines=True)
            return lines[-1], obstacles[-1]
        row,last=place()
        self.assertEqual(row['page'],1)
        self.assertGreater(row['y']-5,last['y']+last['height'])
        self.assertAlmostEqual(row['y']%5,0.)
        moved,_=place(y=50)
        self.assertEqual(moved['page'],0)
        self.assertLess(moved['y'],50)

    def test_roundtrip(self):
        import app, word_draft
        project = dict(text='Описание\nОтвет $x_1$\nС новой страницы',
                       realism=dict(paragraph_styles=[
                           dict(align='right', first_line_indent=4, inline_runs=[
                               dict(start=0, end=4, bold=True, underline=True)]),
                           dict(align='center'), dict(page_break_before=True)]))
        data, _ = word_draft.make_docx(project)
        plain, _ = app.extract_docx(data, tables=[])
        self.assertIn('Описание\n\nОтвет', plain)
        text, styles, _, _, count = unpack(data)
        self.assertEqual(text, 'Описание\nОтвет ${x}_{1}$\nС новой страницы')
        self.assertEqual([s['align'] for s in styles], ['right','center','left'])
        self.assertAlmostEqual(styles[0]['first_line_indent'], 4, delta=0.01)
        self.assertEqual(styles[0]['inline_runs'], project['realism']['paragraph_styles'][0]['inline_runs'])
        self.assertTrue(styles[2]['page_break_before'])
        self.assertEqual(count, 1)

    def test_styles_order_and_omml(self):
        text, styles, tables, images, n = unpack(sample())
        self.assertEqual(len(styles), 5)
        self.assertEqual((len(tables), len(images), n), (1, 0, 1))
        self.assertIn('Скорость $v=s/t$', text)
        self.assertNotIn('12 м', text)
        self.assertEqual(tables[0]['word_anchor']['offset'], text.index('\nСкорость'))
        self.assertEqual(tables[0]['cells_data'][1], ['12 м', '3 с'])
        self.assertEqual(styles[0]['align'], 'center')
        self.assertEqual(styles[0]['inline_runs'][0], dict(start=0, end=18, bold=True, scale=1.5))
        self.assertAlmostEqual(styles[1]['first_line_indent'], 6, delta=.01)
        self.assertTrue(styles[1]['inline_runs'][0]['italic'])
        self.assertTrue(styles[1]['inline_runs'][0]['underline'])
        self.assertTrue(styles[2]['quote_line'])
        self.assertTrue(styles[3]['page_break_before'])
        self.assertTrue(styles[3]['inline_runs'][0]['wavy'])
        self.assertTrue(styles[4]['inline_runs'][0]['strike'])
        self.assertEqual(styles[4]['align'], 'right')

    def test_word_draft_pictures_and_offsets(self):
        from word_draft import make_docx
        from test_word_draft import sample as complex_case
        project = complex_case()
        data, _ = make_docx(project)
        text, styles, tables, images, n = unpack(data)
        self.assertEqual((n, len(tables), len(images)), (3,1,3))
        self.assertEqual(styles[1]['inline_runs'], project['realism']['paragraph_styles'][1]['inline_runs'])
        self.assertEqual(tables[0]['cells_data'], project['tables'][0]['cells_data'])
        self.assertCountEqual(tables[0]['merges'], project['tables'][0]['merges'])
        self.assertLess(tables[0]['word_anchor']['order'], images[0]['word']['order'])
        self.assertEqual([im['word']['page'] for im in images], [0,1,1])
        self.assertEqual(images[0]['word']['offset'], len(text[:text.index("Схема")].encode("utf-16-le")) // 2)
        self.assertTrue(styles[text.split('\n').index('Точки графика')]['page_break_before'])

    def test_explicit_break_and_boxed_equations(self):
        import word_draft
        text = r'$$\boxed{X+Y}$$' + '\n' + r'$q = \overline{a}$'
        data, _ = word_draft.make_docx(dict(text=text, realism={'paragraph_styles':[
            dict(align='right'),dict(page_break_before=True)]}))
        restored, styles, _, _, n = unpack(data)
        self.assertEqual(restored, text)
        self.assertEqual(n, 2)
        self.assertTrue(styles[1]['page_break_before'])
        self.assertEqual(styles[0]['align'], 'right')

    def test_keeps_anchored_table_until_moved(self):
        import word_draft
        text, styles, tables, _, _ = unpack(sample())
        anchor = tables[0]['word_anchor']
        self.assertEqual(anchor['paragraph'], 2)
        tables[0].update(word_block=True, page=0, x=10, y=29.5)
        anchor.update(placed_page=0, x=10, y=29.5)
        project = dict(text=text, realism=dict(paragraph_styles=styles), tables=tables)
        copy, _ = word_draft.make_docx(project)
        restored, second_styles, second_tables, _, _ = unpack(copy)
        self.assertEqual(restored, text)
        self.assertEqual(second_tables[0]['word_anchor']['paragraph'], 2)
        self.assertTrue(second_styles[3]['page_break_before'])
        self.assertEqual(second_tables[0]['cells_data'], tables[0]['cells_data'])
        tables[0]['y'] = 85
        moved, _ = word_draft.make_docx(project)
        self.assertEqual(unpack(moved)[2][0]['word_anchor']['paragraph'], 3)
        tables[0].pop('word_block')
        plain, _ = word_draft.make_docx(project)
        self.assertEqual(unpack(plain)[2][0]['word_anchor']['paragraph'], 3)

    def test_controls_and_character_styles(self):
        text, styles, *_ = unpack(docx("""
         <w:p><w:pPr><w:pageBreakBefore/></w:pPr>
          <w:r><w:t>A😀 </w:t></w:r>
          <w:r><w:rPr><w:rStyle w:val="em"/><w:b w:val="false"/></w:rPr><w:t>B</w:t>
               <w:br/><w:t>C</w:t><w:br w:type="page"/><w:t>D</w:t></w:r>
         </w:p><w:p><w:pPr><w:pageBreakBefore/><w:ind w:firstLine="-200"/></w:pPr>
          <w:r><w:t>F</w:t></w:r></w:p>
         <w:p><w:pPr><w:pBdr><w:bottom w:val="single"/></w:pBdr></w:pPr></w:p>""",
         f"""<w:styles xmlns:w="{W}"><w:style w:type="character" w:styleId="em">
          <w:rPr><w:b/><w:i/><w:dstrike/></w:rPr></w:style></w:styles>"""))
        self.assertEqual(text, 'A😀 B\nC\nD\nF\n')
        self.assertEqual(styles[0]['inline_runs'], [dict(start=4,end=5,italic=True,strike=True)])
        self.assertEqual([i for i,s in enumerate(styles) if s.get('page_break_before')], [2,3])
        self.assertTrue(styles[-1]['horizontal_rule'])
        self.assertEqual(styles[3]['first_line_indent'], 0)

    def test_ignore_codes_and_revisions(self):
        text, styles, *_ = unpack(docx("""
         <w:p><w:r><w:instrText>INCLUDETEXT "external"</w:instrText></w:r>
         <w:del><w:r><w:t>deleted</w:t></w:r></w:del>
         <w:hyperlink><w:r><w:t>visible</w:t></w:r></w:hyperlink>
         <w:r><w:rPr><w:vanish/></w:rPr><w:t>hidden</w:t></w:r>
         </w:p><w:altChunk/>"""))
        self.assertEqual(text, "visible")
        self.assertEqual(len(styles), 1)
        with self.assertRaisesRegex(ValueError, 'DTD'):
            unpack(docx('', '<!DOCTYPE test><w/>'))
        with self.assertRaisesRegex(ValueError, 'DTD'):
            unpack(docx('', preamble='<!DOCTYPE test>'))


class Upload(unittest.IsolatedAsyncioTestCase):
    async def test_only_opt_in(self):
        from aiohttp import web, FormData
        from aiohttp.test_utils import TestClient, TestServer
        import app
        server = web.Application()
        server.router.add_post('/upload', app.api_upload_document)
        async with TestClient(TestServer(server)) as client:
            for query, formatted in [('', False), ('?word_styles=0', False), ('?word_styles=1', True)]:
                data = FormData()
                data.add_field("file", sample(), filename="Test.docx")
                async with client.post("/upload"+query, data=data) as req:
                    info = await req.json()
                    self.assertEqual(req.status, 200, info.get('error'))
                    self.assertEqual('paragraph_styles' in info, formatted)
                    self.assertEqual('word_anchor' in info['tables'][0], formatted)
                    self.assertEqual('\n\n' not in info['text'], formatted)


if __name__ == "__main__":
    unittest.main()
