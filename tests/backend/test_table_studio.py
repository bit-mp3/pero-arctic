"""Table fixtures generated locally. No office application or connected machine required."""
import _app_paths  # Make source modules available to standalone runs.
import io
import base64
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock, patch

from aiohttp import web, FormData
from aiohttp.test_utils import TestClient, TestServer
import cv2
import numpy as np
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject, DictionaryObject

from table_engine import TableError, table_engine, normalize
from table_studio import detect_tables, import_tables, install, export_workbook
from word_math import W


GLYPHS = {'A': {'width': 14, 'strokes': [[[-1, -3], [6, 20], [13, 0]]]},
          '?': {'width': 10, 'strokes': [[[0, 0], [1, 1]]]},
          'x': {'width': 11, 'strokes': [[[0, 0], [9, 8]]]}}


def pack(parts):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as archive:
        for path, data in parts.items():
            archive.writestr(path, data)
    return buf.getvalue()


def sample_word():
    xml = f"""<w:document xmlns:w="{W}"><w:body>
    <w:p><w:r><w:t>Intro</w:t></w:r></w:p>
    <w:tbl><w:tblGrid><w:gridCol w:w="1440"/><w:gridCol w:w="2880"/></w:tblGrid>
      <w:tr><w:trPr><w:tblHeader/></w:trPr><w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr>
       <w:p><w:r><w:t>Heading</w:t></w:r></w:p></w:tc></w:tr>
      <w:tr><w:tc><w:tcPr><w:vMerge w:val="restart"/></w:tcPr><w:p><w:r><w:t>Group</w:t></w:r></w:p></w:tc>
       <w:tc><w:p><w:r><w:t>A</w:t></w:r></w:p></w:tc></w:tr>
      <w:tr><w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p/></w:tc>
       <w:tc><w:p><w:r><w:t>B</w:t></w:r></w:p></w:tc></w:tr>
    </w:tbl><w:p><w:r><w:t>End</w:t></w:r></w:p></w:body></w:document>"""
    picture = io.BytesIO()
    Image.new('RGB', (32, 32), 'white').save(picture, 'PNG')
    return pack({'word/document.xml': xml, 'word/media/example.png': picture.getvalue()})


def sample_xlsx():
    return pack({
        'xl/workbook.xml': '''<workbook xmlns:r="rel"><sheets>
         <sheet r:id="r1" name="Data"/><sheet r:id="r2" name="Totals"/>
         <sheet r:id="r3" name="External"/></sheets></workbook>''',
        'xl/_rels/workbook.xml.rels': '''<Relationships>
         <Relationship Id="r1" Target="worksheets/one.xml"/>
         <Relationship Id="r2" Target="/xl/worksheets/two.xml"/>
         <Relationship Id="r3" TargetMode="External" Target="file:///not-an-import"/>
         </Relationships>''',
        'xl/sharedStrings.xml': '<sst><si><r><t>Изме</t></r><r><t>рения</t></r></si></sst>',
        'xl/styles.xml': '<styleSheet><cellXfs><xf/><xf numFmtId="9"><alignment horizontal="right"/></xf></cellXfs></styleSheet>',
        'xl/worksheets/one.xml': '''<worksheet><cols><col min="2" max="2" width="25"/></cols>
        <sheetData><row><c r="A1" t="s"><v>0</v></c></row>
        <row><c r="A2" t="inlineStr"><is><t>А</t></is></c><c r="B2" s="1"><v>0.42</v></c></row></sheetData>
        <mergeCells><mergeCell ref="A1:B1"/></mergeCells></worksheet>''',
        'xl/worksheets/two.xml': '''<worksheet><sheetData><row>
        <c r="A1"><f>1+2</f><v>3</v></c><c r="B1"><f>1+5</f></c></row></sheetData></worksheet>''' })


def sample_ods(repeat=2):
    return pack({'content.xml': f'''<root xmlns:t="table" xmlns:a="text"><t:spreadsheet>
        <t:table t:name="Alpha"><t:table-row><t:table-cell t:number-columns-spanned="2"><a:p>Title</a:p></t:table-cell>
        <t:covered-table-cell/></t:table-row>
        <t:table-row t:number-rows-repeated="{repeat}"><t:table-cell t:number-columns-repeated="2"><a:p>Text</a:p></t:table-cell></t:table-row>
        <t:table-row t:number-rows-repeated="1000000"><t:table-cell t:number-columns-repeated="30000"/></t:table-row></t:table>
        <t:table t:name="Beta"><t:table-row><t:table-cell t:value="42"/></t:table-row></t:table>
        </t:spreadsheet></root>'''})


def sample_grid():
    im = np.full((1200, 900), 255, np.uint8)
    for y in [100, 220, 340, 460]:
        cv2.line(im, (300 if y == 340 else 100, y), (800, y), 0, 3)
    for x in [100, 300, 550, 800]:
        cv2.line(im, (x, 220 if x == 300 else 100), (x, 460), 0, 3)
    return im


def sample_pdf():
    writer = PdfWriter()
    writer.add_blank_page(width=600, height=840)
    page = writer.add_blank_page(width=600, height=840)
    stream = DecodedStreamObject()
    stream.set_data(b'100 300 400 400 re S 300 300 m 300 500 l S 100 500 m 500 500 l S BT /F1 14 Tf 150 550 Td (Table) Tj ET')
    page.replace_contents(stream)
    fonts = DictionaryObject({NameObject('/F1'): DictionaryObject({NameObject('/Type'): NameObject('/Font'),
                                NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): fonts})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


class Imports(unittest.TestCase):
    def test_xlsx_sheets_merges_widths_and_cached_values(self):
        a, b = import_tables('file.XLSX', sample_xlsx())['sheets']
        self.assertEqual(a['name'], 'Data')
        self.assertEqual(a['cells_data'], [['Измерения', ''], ['А', '42%']])
        self.assertEqual(a['alignments'], {'1:1': 'right'})
        self.assertEqual(a['merges'][0]['cols'], 2)
        self.assertGreater(a['col_widths_mm'][1], a['col_widths_mm'][0])
        self.assertEqual(b['cells_data'], [['3', '=1+5']])
        self.assertEqual(b['formula_text_count'], 1)

    def test_ods_repeated_cells_and_empty_tail(self):
        a, b = import_tables('t.ods', sample_ods())['sheets']
        self.assertEqual(a['cells_data'], [['Title', ''], ['Text', 'Text'], ['Text', 'Text']])
        self.assertEqual(b['cells_data'], [['42']])

    def test_word_no_duplicate_paragraphs_and_image_preserved(self):
        import app
        tables = []
        text, images = app.extract_docx(sample_word(), tables=tables)
        self.assertEqual(text, 'Intro\n\nEnd')
        self.assertEqual(len(images), 1)
        self.assertEqual(tables[0]['cells_data'], [['Heading', ''], ['Group', 'A'], ['', 'B']])
        self.assertEqual(tables[0]['merges'], [dict(r=0, c=0, rows=1, cols=2), dict(r=1, c=0, rows=2, cols=1)])
        self.assertEqual(tables[0]['col_widths_mm'], [25.4, 50.8])
        self.assertIn('Heading', app.extract_docx(sample_word())[0])
        self.assertEqual(import_tables('grid.docx', sample_word())['sheets'], tables)

    def test_csv_quotes_cp1251_tsv_utf16(self):
        sheet = import_tables('f.csv', 'sep=;\r\nГод;"A;B"\r\n2;"x\ny"'.encode('cp1251'))['sheets'][0]
        self.assertEqual(sheet['cells_data'], [['Год', 'A;B'], ['2', 'x\ny']])
        self.assertEqual(import_tables('f.tsv', 'Код\t02'.encode('utf-16'))['sheets'][0]['cells_data'], [['Код', '02']])

    def test_reject_oversized_xml_and_external_entities(self):
        with self.assertRaises(TableError):
            import_tables('t.ods', sample_ods(999999999))
        evil = b'<!DOCTYPE a [<!ENTITY x SYSTEM "file:///fake">]><a>&x;</a>'
        with self.assertRaises(TableError):
            import_tables('t.ods', pack({'content.xml': evil}))

    def test_grid_merges_and_perspective(self):
        normal = sample_grid()
        matrix = cv2.getPerspectiveTransform(np.float32([[100,100],[800,100],[800,460],[100,460]]),
                                             np.float32([[75,175],[755,50],[800,460],[160,530]]))
        angled = cv2.warpPerspective(normal, matrix, (900, 1200), borderValue=255)
        for gray in [normal, angled]:
            sheet, = detect_tables(gray)
            self.assertEqual((sheet['rows'], sheet['cols']), (3, 3))
            self.assertFalse(sheet['draw_grid'])
            self.assertEqual(sheet['merges'], [dict(r=0, c=0, rows=1, cols=2), dict(r=1, c=0, rows=2, cols=1)])
        sheet, = detect_tables(np.minimum(normal, np.roll(normal, 500, axis=0)))[:1]
        self.assertAlmostEqual(sheet['x'], 100 / 900 * 210, delta=.25)
        self.assertEqual(len(detect_tables(np.minimum(normal, np.roll(normal, 500, axis=0)))), 2)

    def test_pdf_vector_page_and_text(self):
        pdf = sample_pdf()
        self.assertEqual(import_tables('t.pdf', pdf)['pages'], 2)
        t, = import_tables('t.pdf', pdf, 2)['sheets']
        self.assertEqual(t['cells_data'], [['Table', ''], ['', '']])
        self.assertAlmostEqual(t['x'], 100 * 25.4 / 72, delta=.2)
        self.assertAlmostEqual(t['y'], 140 * 25.4 / 72, delta=.2)
        self.assertFalse(t['draw_grid'])

    def test_pdf_scanned_form(self):
        buf = io.BytesIO()
        Image.fromarray(sample_grid()).convert('RGB').save(buf, 'PDF', resolution=100.)
        sheet, = import_tables('scan.pdf', buf.getvalue())['sheets']
        self.assertEqual((sheet['rows'], sheet['cols']), (3, 3))
        self.assertEqual(len(sheet['merges']), 2)

    def test_windows_ocr_word_centres_after_rectification(self):
        image = sample_grid()
        matrix = cv2.getPerspectiveTransform(np.float32([[100,100],[800,100],[800,460],[100,460]]),
                                             np.float32([[75,175],[755,50],[800,460],[160,530]]))
        angled = cv2.warpPerspective(image, matrix, (900, 1200), borderValue=255)
        words = [dict(x=30, y=40, width=50, height=28, text='First'),
                 dict(x=300, y=40, width=50, height=28, text='cell'),
                 dict(x=530, y=40, width=50, height=28, text='Other')]
        with patch('image_labels.run_ocr', return_value={'lines':[dict(words=words)]}) as run:
            t, = detect_tables(angled, ocr=('script', 'ru', 0))
            self.assertEqual(t['cells_data'][0], ['First cell', '', 'Other'])
            self.assertTrue(run.call_args.kwargs['keep_words'])

    def test_page_reader_text_pdf_scans_and_long_lines(self):
        from image_labels import read_page
        data = dict(base64=base64.b64encode(sample_pdf()).decode('ascii'), page=2)
        self.assertEqual(read_page(None, dict(data, metadata=True))['pages'], 2)
        self.assertEqual(read_page(None, data)['text'], 'Table')
        scan = io.BytesIO()
        Image.fromarray(sample_grid()).convert('RGB').save(scan, 'PDF', resolution=100.)
        lines = [dict(text='a' * 310), *[dict(text=str(n)) for n in range(175)]]
        with patch('image_labels.run_ocr', return_value=dict(success=True, lines=lines)) as run:
            result = read_page(None, dict(base64=base64.b64encode(scan.getvalue()).decode('ascii')))
            self.assertTrue(run.call_args.kwargs['page_mode'])
            self.assertEqual(len(result['lines']), 176)
            self.assertEqual(result['text'], '\n'.join(line['text'] for line in lines))


class TableLayout(unittest.TestCase):
    def test_move_continuation_keeps_headers_and_groups(self):
        t = dict(id='tbl', page=1, x=5, y=15, rows=42, cols=2, header_row=True, row_height_mm=10,
                 merges=[dict(r=12,c=0,rows=3,cols=1)], continuation_y_mm={'1': 125, '2': 14.5})
        obstacles = []
        pages = table_engine.layout_pages([t], GLYPHS, 20, obstacles, dict(height=150, margin_top=5, margin_bottom=3))
        self.assertEqual(pages[1][0].y, 15)
        self.assertEqual(pages[2][0].y, 107)
        self.assertEqual(pages[2][0].rows, [0,12,13,14])
        self.assertEqual(pages[3][0].y, 14.5)
        self.assertEqual(pages[3][0].position()['part'], 2)
        self.assertEqual(obstacles[1]['y'], 107)
        self.assertEqual([r for seg, in pages.values() for r in seg.rows[seg.repeated:]], list(range(42)))
        for bad in ([], {'0':10}, {'2':float('nan')}, {'x':1}, {'7':-1}, {'1000':4}):
            with self.assertRaises(TableError):
                normalize(dict(t,continuation_y_mm=bad))

    def test_range_of_ink_for_each_table_is_on_the_current_page(self):
        tables = [dict(id=str(n),rows=3,cols=3,y=n*40,x=10) for n in range(3)]
        pages = table_engine.layout_pages(tables, GLYPHS, 20, [], dict(height=200))
        strokes, _ = table_engine.render_page(pages[0])
        positions = table_engine.positions(pages[0])
        self.assertEqual(sum(p['stroke_count'] for p in positions),len(strokes))
        for p in positions:
            ink = strokes[p['stroke_start']:p['stroke_start']+p['stroke_count']]
            self.assertTrue(ink)
            self.assertTrue(all(p['y'] <= y <= p['y']+p['height'] for path in ink for _, y in path))

    def test_paginated_only_requested_page_and_repeated_header(self):
        t = dict(id='tbl', page=1, x=5, y=15, rows=42, cols=2, header_row=True, row_height_mm=10,
                 cells_data=[['A', '']] + [['', 'x']] * 41, merges=[dict(r=12, c=0, rows=3, cols=1)])
        obstacles = []
        pages = table_engine.layout_pages([t], GLYPHS, 20, obstacles, dict(height=150, margin_top=5, margin_bottom=3))
        self.assertNotIn(0, pages)
        self.assertEqual(pages[1][0].rows, list(range(12)))
        self.assertEqual(pages[2][0].rows[:4], [0, 12, 13, 14])
        self.assertEqual([r for p in pages.values() for r in p[0].rows[p[0].repeated:]], list(range(42)))
        self.assertEqual(len(obstacles), len(pages))
        self.assertEqual([o['page'] for o in obstacles], list(pages))
        self.assertEqual(table_engine.render_page([]), ([], []))
        self.assertTrue(table_engine.render_page(pages[1])[0])
        self.assertTrue(all(o['height'] + o['y'] <= 147 for o in obstacles))

    def test_merged_grid_skips_internal_strokes(self):
        t = table_engine.render_table(rows=2, cols=3, x_mm=0, y_mm=0, header_row=False,
                                      merges=[dict(r=0, c=0, rows=1, cols=2)])
        self.assertIn([[25., 10.], [25., 20.]], t['strokes'])
        self.assertNotIn([[25., 0.], [25., 20.]], t['strokes'])

    def test_no_truncation_or_overflow_on_long_values(self):
        value = 'A' * 40 + '\n' + 'x' * 40
        result = table_engine.render_table(rows=1, cols=1, x_mm=0, y_mm=0, col_widths_mm=[23], cells_data=[[value]],
                                           font_glyphs=GLYPHS, draw_grid=False, align='right')
        self.assertEqual(len(result['strokes']), 80)
        self.assertEqual(len(result['guides']), 1)
        self.assertEqual(result['reduced_cells'], 1)
        for stroke in result['strokes']:
            self.assertTrue(all(0 < x < 23 and 0 < y < 10 for x, y in stroke))

    def test_alignment_and_missing_glyph(self):
        opts = dict(rows=1, cols=1, x_mm=0, y_mm=0, cells_data=[['A!']], font_glyphs=GLYPHS, draw_grid=False)
        aligned = [table_engine.render_table(**opts, align=a) for a in ('left', 'center', 'right')]
        left, center, right = [r['strokes'][0][0][0] for r in aligned]
        self.assertLess(left, center)
        self.assertLess(center, right)
        self.assertEqual(aligned[2]['missing_glyphs'], ['!'])

    def test_reject_invalid_geometry_or_impossible_split(self):
        for t in (dict(x=float('inf')), dict(cols=999), dict(row_heights_mm=[0]), dict(rows=1, cols=2,
                   merges=[dict(r=0, c=0, cols=2), dict(r=0, c=0, cols=2)])):
            with self.assertRaises(TableError):
                normalize(t)
        with self.assertRaises(TableError):
            table_engine.layout_pages([dict(rows=2, row_height_mm=75)], GLYPHS, 20, [], dict(height=80))

    def test_new_page_required_at_the_bottom(self):
        t = dict(y=97, rows=2, cols=2, header_row=True)
        p = table_engine.layout_pages([t], GLYPHS, 20, [], dict(height=100, margin_top=6))
        self.assertEqual(list(p), [1])
        self.assertEqual(p[1][0].y, 6)


class Export(unittest.TestCase):
    def test_roundtrip_text_merges_alignment_dimensions_worksheets(self):
        source = dict(rows=4,cols=3,cells_data=[['A & B','','Scope'],['A','B','C'],
            ['=2+2',' 001 ','X\nY'],['@category','','']],header_rows=2,merges=[dict(r=0,c=0,rows=1,cols=2)],
            alignments={'2:0':'right','2:1':'center'},col_widths_mm=[23.5,31,44],row_heights_mm=[10,11,12,16])
        content=export_workbook([source,dict(rows=2,cols=2,header_rows=0)])
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            page=z.read('xl/worksheets/sheet1.xml')
            self.assertNotIn(b'<f>',page)
            self.assertIn(b'inlineStr',page)
            self.assertIn(b'A &amp; B',page)
            self.assertNotIn(b'TargetMode="External"',z.read('xl/_rels/workbook.xml.rels'))
        one,two=import_tables('tables.xlsx',content)['sheets']
        self.assertEqual(one['name'],'Таблица 1')
        self.assertEqual(two['cells_data'],[['',''],['','']])
        self.assertEqual(two['header_rows'],0)
        self.assertEqual(one['header_rows'],2)
        self.assertEqual(one['cells_data'],source['cells_data'])
        self.assertEqual(one['merges'],source['merges'])
        self.assertEqual(one['alignments']['2:0'],'right')
        self.assertEqual(one['alignments']['2:1'],'center')
        for key in ('col_widths_mm','row_heights_mm'):
            np.testing.assert_allclose(one[key],source[key],atol=.00001)

    def test_xlsx_limits_and_unrepresentable_values(self):
        for data in ([],[{}]*65,[dict(rows=10,cols=64)]*64,[dict(rows=1,cols=1,cells_data=[['x\x00']])]):
            if len(data)==64:
                data[0].update(rows=1000)
            with self.assertRaises(TableError):export_workbook(data)


class Api(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.backend = SimpleNamespace(font_engine=SimpleNamespace(get_font=lambda _: dict(glyphs=GLYPHS, cap_height=20)),
                                       serial_engine=Mock())
        app = web.Application()
        install(app, self.backend)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def test_preview_equals_print_and_cannot_move_pen(self):
        entry = dict(rows=2, cols=2, page=2, cells_data=[['A'], ['x']], draw_grid=False, header_row=False)
        geometry = dict(width=210, height=297)
        res = await self.client.post('/api/table-studio/preview', json=dict(table=entry, page=geometry))
        data = await res.json()
        self.assertTrue(data['success'])
        p = table_engine.layout_pages([entry], GLYPHS, 20, [], geometry)
        self.assertEqual(data['strokes'], table_engine.render_page(p[2])[0])
        self.assertEqual(data['positions'][0]['page'], 2)
        self.assertFalse(self.backend.serial_engine.mock_calls)
        entry['x'] = 200
        res = await self.client.post('/api/table-studio/preview?lang=en', json=dict(table=entry, page=geometry))
        self.assertEqual(res.status, 400)
        self.assertIn('width', (await res.json())['error'])

    async def test_workbook_api(self):
        response=await self.client.post('/api/table-studio/xlsx?lang=en',
            json={'tables':[dict(rows=2,cols=1,cells_data=[['=1+3'],['A']])]})
        self.assertEqual(response.status,200)
        body=await response.read()
        sheet=import_tables('workbook.xlsx',body)['sheets'][0]
        self.assertEqual(sheet['name'],'Table 1')
        self.assertEqual(sheet['cells_data'],[['=1+3'],['A']])
        self.assertFalse(self.backend.serial_engine.mock_calls)

    async def test_import_multipart(self):
        form = FormData()
        form.add_field('file', sample_xlsx(), filename='workbook.xlsx', content_type='application/octet-stream')
        result = await self.client.post('/api/table-studio/import', data=form)
        self.assertEqual(result.status, 200)
        self.assertEqual(len((await result.json())['sheets']), 2)
        self.assertFalse(self.backend.serial_engine.mock_calls)


if __name__ == '__main__':
    unittest.main()
