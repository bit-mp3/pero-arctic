"""DOCX drawing order, cutout labels and generated PDF geometry. No hardware."""
import _app_paths  # Make source modules available to standalone runs.
import base64
import io
import unittest
from xml.etree import ElementTree as ET
import zipfile

from aiohttp import web
from aiohttp.test_utils import TestClient,TestServer
from PIL import Image
from pypdf import PdfReader

from picture_spaces import install, preview, set_offsets, text_positions, word_images
from sheet_export import export_pdf, pack, cutout_label


def png(color):
    data = io.BytesIO()
    im = Image.new('RGB',(90,60),color)
    im.paste('white', (0,0,45,60))
    im.save(data, format='PNG')
    return data.getvalue()


def sample_drawing(rid,w,h,placement='',attrs=''):
    name = 'anchor' if placement else 'inline'
    return f"""<w:r><w:drawing><wp:{name}>
    <wp:extent cx="{int(w*36000)}" cy="{int(h*36000)}"/>{placement}
    <a:graphic><a:graphicData><pic:pic><pic:blipFill><a:blip r:embed="{rid}"/>{attrs}</pic:blipFill>
    </pic:pic></a:graphicData></a:graphic>
    </wp:{name}></w:drawing></w:r>"""


def document(blocks=None):
    if blocks is None:
        blocks = '<w:p><w:r><w:t>Chapter one</w:t></w:r></w:p>'
        blocks += '<w:p><w:pPr><w:jc w:val="center"/></w:pPr>'
        blocks += sample_drawing('first',55.5,31.25)+sample_drawing('second',41.3,36.3)+'</w:p>'
        blocks += '<w:p><w:r><w:br w:type="page"/><w:lastRenderedPageBreak/></w:r>'
        blocks += sample_drawing('first',32,20,placement="""
          <wp:positionH relativeFrom="page"><wp:posOffset>540000</wp:posOffset></wp:positionH>
          <wp:positionV relativeFrom="page"><wp:posOffset>900000</wp:posOffset></wp:positionV>""")+'</w:p>'
    xml = f"""<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
     xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
     xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
     xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"
     xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
     xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"
     xmlns:v="urn:schemas-microsoft-com:vml">
     <w:body>{blocks}</w:body></w:document>"""
    rel = """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
    <Relationship Id="first" Target="media/blue%20box.png" Type="urn:office/image"/>
    <Relationship Id="second" Target="/word/media/red.png" Type="urn:office/image"/>
    <Relationship Id="external" TargetMode="External" Target="https://invalid.example/external.png"/>
    <Relationship Id="traversal" Target="../media/red.png"/>
    <Relationship Id="link" Target="media/green.png" Type="urn:office/hyperlink"/>
    </Relationships>"""
    data = io.BytesIO()
    with zipfile.ZipFile(data,'w') as archive:
        archive.writestr('word/document.xml',xml)
        archive.writestr('word/_rels/document.xml.rels',rel)
        for label in ('red','blue box','green'):
            archive.writestr('word/media/'+label+'.png',png(label.split()[0]))
    return data.getvalue()


def read(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        root=ET.fromstring(archive.read('word/document.xml'))
        media=[dict(name=file.split('/')[-1],base64=base64.b64encode(archive.read(file)).decode())
               for file in archive.namelist() if file.endswith('.png')]
        return root,word_images(archive,root,media)


def sheet_items():
    return [dict(width=w,height=h,cutout=on,base64=base64.b64encode(png('navy')).decode())
            for w,h,on in [(43,34,False),(78.125,62,True),(73,33,False),(94,60,True),(254,74,True)]]


class PictureSpaces(unittest.TestCase):
    def test_occurrences_preserve_office_order_sizes_repeats_and_pages(self):
        tree,pics=read(document())
        self.assertEqual([x['name'] for x in pics],['blue box.png','red.png','blue box.png'])
        self.assertEqual([p['width'] for p in pics],[55.5,41.3,32.])
        self.assertEqual(pics[-1]['source_index'],0)
        self.assertNotIn('base64',pics[-1])
        self.assertEqual(pics[0]['word']['align'],'center')
        self.assertEqual([p['word']['page'] for p in pics],[0,0,1])
        self.assertEqual((pics[2]['word']['x_mm'],pics[2]['word']['y_mm']),(15.,25.))
        set_offsets(tree,pics,['Chapter one','',''],set())
        self.assertEqual(pics[0]['word']['offset'],13)
        self.assertEqual(pics[1]['word']['offset'],13)

    def test_alt_content_and_untrusted_embeds_are_ignored(self):
        block='<w:p><mc:AlternateContent><mc:Choice>'+sample_drawing('first',60,25)
        block+='</mc:Choice><mc:Fallback><v:shape style="width:2in;height:15pt"><v:imagedata r:id="second"/></v:shape>'
        block+='</mc:Fallback></mc:AlternateContent><w:del>'+sample_drawing('first',10,20)+'</w:del>'
        block+=''.join(sample_drawing(rid,40,30) for rid in ('external','traversal','link'))+'</w:p>'
        _,pics=read(document(block))
        self.assertEqual(len(pics),1)
        self.assertEqual(pics[0]['width'],60.)
        _,old=read(document('<w:p><v:shape style="width:2in;height:72pt"><v:imagedata r:id="second"/></v:shape></w:p>'))
        self.assertEqual((old[0]['width'],old[0]['height']),(50.8,25.4))

    def test_crop_and_right_angle_rotation_apply_to_pixels(self):
        _,items=read(document('<w:p>'+sample_drawing('second',60,45,
            attrs='<a:srcRect l="50000"/><a:xfrm rot="5400000"/>')+'</w:p>'))
        self.assertEqual((items[0]['width'],items[0]['height']),(45,60))
        data=base64.b64decode(items[0]['base64'].split(',')[-1])
        with Image.open(io.BytesIO(data)) as img:
            self.assertEqual(img.size,(60,45))
            self.assertEqual(img.getpixel((34,20))[:3],(255,0,0))

    def test_table_paragraphs_and_utf16_alignment(self):
        tree,pics=read(document('<w:p><w:r><w:t>Cell</w:t></w:r></w:p><w:p><w:r><w:t>🐦A</w:t></w:r>'+
                                sample_drawing('first',10,10)+'</w:p>'))
        nodes=list(tree.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p'))
        set_offsets(tree,pics,['🐦A'],{nodes[0]})
        self.assertEqual(pics[0]['word']['offset'],3)
        info=text_positions({2:[dict(char_start=0,char_end=3,y=34.56782,font_size=3,text='private')]})
        self.assertEqual(info,dict(success=True,lines=[[0,3,2,34.5678,3.]]))

    def test_true_size_row_packing_and_sparse_document_numbers(self):
        items=sheet_items()
        pages=preview(items)
        slots={shape['number']:shape for page in pages for shape in page}
        self.assertEqual(set(slots),{2,4,5})
        first = {s['number']:s for s in pages[0]}
        self.assertEqual(first[2]['y'],first[5]['y'])
        self.assertGreater(first[2]['x'],first[5]['x']+first[5]['width'])
        self.assertEqual(slots[2]['width'],78.125)
        self.assertEqual((slots[5]['width'],slots[5]['height'],slots[5]['turned']),(74,254,True))
        self.assertEqual(len([s for p in pack(items) for s in p]),5)
        for n in (2,4,5):
            for path in cutout_label(10,25,25,30,n):
                self.assertTrue(all(10<=x<=35 and 25<=y<=55 for x,y in path))

    def test_bad_geometry_and_repetition_limits(self):
        for records in ([],[{}],[dict(width=200,height=220,cutout=True)],[dict(width=float('nan'),height=4,cutout=True)]):
            with self.assertRaises(ValueError):preview(records)
        with self.assertRaises(ValueError):
            read(document('<w:p>'+sample_drawing('first',20,30)*251+'</w:p>'))


class SpaceAPI(unittest.IsolatedAsyncioTestCase):
    async def test_marked_only_pdf_matches_exact_preview_coordinates(self):
        items=sheet_items()
        positions=preview(items)
        items[0]=items[2]={}
        data=await export_pdf(None,{'images':items},{'mode':'pictures','selected_only':True})
        pdf=PdfReader(io.BytesIO(data))
        self.assertEqual(len(pdf.pages),len(positions))
        for page, shapes in zip(pdf.pages,positions):
            ops=page.get_contents().get_data().decode('ascii')
            self.assertEqual(len(page.images),len(shapes))
            for s in shapes:
                x,y,w,h,n=(s[k] for k in ('x','y','width','height','number'))
                self.assertIn(f'{w:.5f} 0 0 {-h:.5f} {x:.5f} {y+h:.5f} cm /Pic{n} Do',ops)

    async def test_layout_api(self):
        app=web.Application()
        install(app,None)
        async with TestClient(TestServer(app)) as client:
            response=await client.post('/api/picture-spaces/layout',json={'images':sheet_items()})
            data=await response.json()
            self.assertEqual(data['pages'],preview(sheet_items()))
            res=await client.post('/api/picture-spaces/layout?lang=en',json={'images':[{}]})
            self.assertEqual(res.status,400)
            self.assertIn('image',(await res.json())['error'])


if __name__=='__main__':
    unittest.main()
