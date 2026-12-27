"""DOCX CLI integration. Fixtures use real embedded PNG, DrawingML, OMML and Word tables."""
import _app_paths  # Make source modules available to standalone runs.
import io
from pathlib import Path
import unittest
from zipfile import ZipFile

from pypdf import PdfReader

import studio_cli as cli
import studio_word
import test_studio_cli
from test_picture_spaces import document,sample_drawing
from test_table_studio import pack


def para(text):
    return '<w:p><w:r><w:t>'+text+'</w:t></w:r></w:p>'


def table(count=4,extra=''):
    header='<w:trPr><w:tblHeader/></w:trPr>'
    return '<w:tbl>'+''.join(
        f'<w:tr>{header if i==0 else ""}<w:tc><w:p><w:r><w:t>row {i}</w:t></w:r>{extra if i==1 else ""}</w:p></w:tc></w:tr>'
        for i in range(count))+'</w:tbl>'


def word(blocks=None):
    raw=document(blocks)
    with ZipFile(io.BytesIO(raw)) as z:
        return pack({name:z.read(name) if not name.endswith('.png') else test_studio_cli.png()
                     for name in z.namelist()})


def floating(side='left',width=52,height=34):
    return sample_drawing('first',width,height,
        f'<wp:positionH relativeFrom="margin"><wp:align>{side}</wp:align></wp:positionH>'
        '<wp:wrapSquare wrapText="bothSides"/>')


def kinds(page):
    return [b['kind'] for b in page['blocks']]


class FlowTests(unittest.TestCase):
    setUp=test_studio_cli.CliTests.setUp
    data=test_studio_cli.CliTests.data
    execute=test_studio_cli.CliTests.execute

    def pages(self,raw,*options):
        source=self.data('pages.docx',raw)
        args=cli.parser().parse_args([*options,str(source)])
        self.warnings=[]
        parts=list(cli.parts_for(source,args,cli.backend_for(args),self.warnings))
        return [part.render(index) for part in parts for index in range(part.count)]

    def test_real_batch_preserves_order_in_pdf_and_gcode(self):
        drawing=sample_drawing('first',35,24)
        raw=word('<w:p><w:r><w:t>First</w:t></w:r>'+drawing+'<w:r><w:t>Second</w:t></w:r></w:p>'
                 +table()+para('After table')+'<w:p>'+drawing+'</w:p>'+para('Last'))
        source=self.data('mixed.docx',raw)
        result=self.execute(source,'--format','pdf,gcode','--photo-style','drawing')
        item=result['documents'][0]
        self.assertEqual(item['page_count'],1)
        page=item['pages'][0]
        self.assertEqual(kinds(page),['text','image','text','table','text','image','text'])
        end=0
        ink=0
        for block in page['blocks']:
            self.assertGreater(block['strokes'],0,block)
            self.assertGreaterEqual(block['y_mm'],end)
            end=block['y_mm']+block['height_mm']
            self.assertEqual(block['first_stroke'],ink)
            ink+=block['strokes']
        self.assertEqual(ink,page['strokes'])
        pdf=next(Path(p) for p in item['outputs'] if p.endswith('.pdf'))
        self.assertEqual(len(PdfReader(io.BytesIO(pdf.read_bytes())).pages),1)
        machine=next(Path(p) for p in item['outputs'] if p.endswith('.gcode'))
        self.assertEqual(len(machine.read_text('ascii').splitlines()),page['commands'])

    def test_repeated_images_and_hard_page_break(self):
        sheets=self.pages(word())
        self.assertEqual(list(map(kinds,sheets)),[['text','image','image'],['image']])
        box=sheets[0]['blocks'][1]
        self.assertEqual(box['width_mm'],55.5)
        self.assertEqual(box['height_mm'],31.25)
        self.assertEqual(box['x_mm'],(210-55.5)/2)
        last=sheets[-1]['blocks'][0]
        self.assertEqual(last['width_mm'],32)
        self.assertEqual(last['x_mm'],15)
        self.assertGreater(last['strokes'],0)
        self.assertEqual(len(self.pages(word(),'--word-layout','separate')),4)

    def test_wrap_both_directions_without_overlap(self):
        for side in ('left','right'):
            with self.subTest(side=side):
                raw=word(para('Title')+'<w:p>'+floating(side)+'</w:p>'+para('test word '*30))
                page=self.pages(raw)[0]
                self.assertEqual(kinds(page),['text','image','text'])
                box,text=page['blocks'][1:]
                self.assertTrue(box['wrap'])
                self.assertLess(text['y_mm'],box['y_mm']+box['height_mm'])
                lines=page['strokes'][text['first_stroke']:]
                rect=[box[k+'_mm'] for k in ('x','y','width','height')]
                self.assertFalse(studio_word.touches(lines,rect,.5))
                self.assertEqual(box['x_mm'],10 if side=='left' else 148)

    def test_next_page_restores_full_text_area(self):
        raw=word('<w:p>'+sample_drawing('first',64,49)+'</w:p>'+para('line')*24)
        sheets=self.pages(raw,'--paper','105x90','--margin','8','--line-spacing','7')
        self.assertGreater(len(sheets),2)
        self.assertEqual(kinds(sheets[0])[0],'image')
        self.assertLess(sheets[1]['blocks'][0]['y_mm'],15)
        self.assertGreater(sheets[1]['blocks'][0]['height_mm'],55)
        self.assertTrue(all(b['y_mm']+b['height_mm']<=84 for p in sheets for b in p['blocks']))

    def test_multiple_table_pages_repeat_header_and_return_to_text(self):
        sheets=self.pages(word(para('Title')+table(22)+para('After')),'--paper','110x100')
        blocks=[b for p in sheets for b in p['blocks']]
        self.assertEqual(blocks[0]['kind'],'text')
        self.assertEqual(blocks[-1]['kind'],'text')
        tables=blocks[1:-1]
        self.assertGreater(len(tables),2)
        self.assertEqual(tables[0]['first_row'],1)
        self.assertEqual(tables[-1]['last_row'],22)
        self.assertEqual(tables[0]['repeated_rows'],0)
        for a,b in zip(tables,tables[1:]):
            self.assertEqual(b['first_row'],a['last_row']+1)
            self.assertEqual(b['repeated_rows'],1)
        for page in sheets:
            for a,b in zip(page['blocks'],page['blocks'][1:]):
                self.assertGreater(b['y_mm'],a['y_mm']+a['height_mm'])

    def test_no_external_images_and_no_duplicate_fallback(self):
        blocks=para('Start')+'<w:p>'+sample_drawing('external',12,9)+sample_drawing('traversal',12,9)
        blocks+='<mc:AlternateContent><mc:Choice>'+sample_drawing('first',21,15)+'</mc:Choice>'
        blocks+='<mc:Fallback>'+sample_drawing('second',52,36)+'</mc:Fallback></mc:AlternateContent></w:p>'
        page=self.pages(word(blocks))[0]
        self.assertEqual(kinds(page),['text','image'])
        self.assertEqual(page['blocks'][1]['width_mm'],21)
        self.assertTrue(any('linked' in w for w in self.warnings))

    def test_text_fallback_for_nested_cells_and_table_pictures(self):
        blocks=table(2,sample_drawing('first',24,18))+para('Hi')
        page=self.pages(word(blocks))[0]
        self.assertEqual(kinds(page),['table','image','text'])
        self.assertTrue(any('table cells' in w for w in self.warnings))
        raw=word('<w:tbl><w:tr><w:tc>'+table(2)+'</w:tc></w:tr></w:tbl>')
        self.assertEqual(kinds(self.pages(raw)[0]),['text'])
        self.assertTrue(any('unsupported' in w for w in self.warnings))

    def test_formula_and_merged_cells_legacy_media(self):
        formula='<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        formula+='<m:f><m:num><m:r><m:t>1</m:t></m:r></m:num>'
        formula+='<m:den><m:r><m:t>2</m:t></m:r></m:den></m:f></m:oMath>'
        page=self.pages(word('<w:p>'+formula+'</w:p>'+table()+'<w:p>'+formula+'</w:p>'))[0]
        self.assertEqual(kinds(page),['text','table','text'])
        self.assertGreater(page['blocks'][0]['strokes'],2)
        for a,b in zip(page['blocks'],page['blocks'][1:]):
            self.assertGreater(b['y_mm'],a['y_mm']+a['height_mm'])
        old=self.pages(test_studio_cli.word())
        self.assertEqual(kinds(old[0]),['text','table','text','image'])
        self.assertTrue(any('Unanchored' in w for w in self.warnings))


if __name__=='__main__':
    unittest.main()
