from pathlib import Path
import base64, unittest,tempfile,io,json,sys
from PIL import Image
from pypdf import PdfReader
from test_native_print import load_backend,configure_backend,SOURCE
sys.path.insert(0,str(SOURCE))
from sheet_export import export_pdf,compile_layer,pack,PT


def image(w,h):
    data=io.BytesIO()
    Image.new('RGB',(22,20),'blue').save(data,format='PNG')
    return dict(width=w,height=h,base64=base64.b64encode(data.getvalue()).decode('ascii'),cutout=True)


class Export(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.b=load_backend();self.temp=tempfile.TemporaryDirectory()
        configure_backend(self.b,Path(self.temp.name),SOURCE,self_test=True)
        self.server=self.b.make_app()
        self.body={'text':{'font_id':'font_01','content':'A'},'page':{'width':210,'height':297},'images':[image(104,30)],
                   'sketches':[dict(page=1,x=10,y=30,width=100,height=100,strokes=[[[0,0],[100,100]]])]}
    async def asyncTearDown(self):
        self.temp.cleanup()
    async def test_sheet(self):
        a,b=[compile_layer(self.b,self.body,i) for i in [0,1]]
        self.assertEqual(a['total_pages'],2)
        self.assertNotIn([[10,30],[110,130]],a['strokes'])
        self.assertEqual(b['strokes'],[[[10,30],[110,130]]])
        self.assertGreater(len(a['strokes']),2)
        pdf=await export_pdf(self.b,self.body,dict(all=True,background=True,paper=dict(type='squared',step=5)))
        pages=PdfReader(io.BytesIO(pdf)).pages
        self.assertEqual(len(pages),2)
        self.assertAlmostEqual(float(pages[1].mediabox.width)/PT,210,places=4)
        content=pages[1].get_contents().get_data()
        self.assertIn(b'10.0000 30.0000 m',content)
        self.assertIn(b'110.0000 130.0000 l',content)
        bg=await export_pdf(self.b,self.body,dict(ink=False,background=True,paper=dict(type='lined',step=8)))
        self.assertNotIn(b'0.3200 w',PdfReader(io.BytesIO(bg)).pages[0].get_contents().get_data())
        with self.assertRaises(ValueError):await export_pdf(self.b,self.body,dict(ink=False,background=False))

    async def test_natural_ink_preserves_vectors(self):
        body=self.body
        body['text']['content']='Перо Arctic 0123'
        page=compile_layer(self.b,body,0)
        self.assertGreater(page['ink_count'],1)
        pdf=await export_pdf(self.b,body,dict(ink=True,natural_ink=True,all=True))
        doc=PdfReader(io.BytesIO(pdf))
        one,two=doc.pages
        stream=one.get_contents().get_data()
        self.assertIn(b'/Ink gs',stream)
        self.assertIn(b'0.1856 w',stream)
        self.assertIn(b'0.3584 w',stream)
        self.assertAlmostEqual(one['/Resources']['/ExtGState']['/Ink']['/CA'],.79)
        self.assertNotIn(b'/Ink',two.get_contents().get_data())
        self.assertIn(b'110.0000 130.0000 l',two.get_contents().get_data())
        self.assertEqual(page['strokes'],compile_layer(self.b,body,0)['strokes'])
    async def test_cut_marks(self):
        self.body['images']=[image(61,50),image(89,40),image(258,90),image(176,179)]
        data=await export_pdf(self.b,self.body,dict(mode='pictures'))
        pages=PdfReader(io.BytesIO(data)).pages
        self.assertEqual(len(pages),2)
        streams=b''.join(p.get_contents().get_data() for p in pages)
        self.assertIn(b'61.00000 0 0 -50.00000',streams)
        self.assertIn(b'90.00000 0 0 -258.00000',streams)
        self.assertEqual(sum(len(p.images) for p in pages),4)
        self.assertTrue(all(i.image.getpixel((0,0))==(0,0,255) for p in pages for i in p.images))
        with self.assertRaises(ValueError):pack([image(200,201)])

    async def test_grid_zero(self):
        body=dict(self.body,active_page_idx=1)
        for angle,pos in ((0,(10,15)),(90,(282,10)),(180,(200,282)),(270,(15,200))):
            body['page'].update(rotation=angle,zero_on_baseline=True,zero_at_first_line_x=True,grid_zero=dict(pitch=5,row=3,column=2))
            out=json.loads(self.b._compile_document(body,self.b.font_engine,None).text)
            self.assertEqual((out['stats']['print_origin_x'],out['stats']['print_origin_y']),pos)
            self.assertEqual(out['stats']['reference_anchor'],dict(x=10,y=15))
        body['page']['grid_zero']['column']=500
        with self.assertRaises(ValueError):self.b._compile_document(body,self.b.font_engine,None)

if __name__=='__main__':unittest.main()


class QR(unittest.TestCase):
    def test_scannable_paths(self):
        import cv2,numpy as np
        from vector_studio import qr
        for text,size,pen in [('https://example.com',32,.30),('Проба пера 123',45,.46)]:
            data=qr(text,size,pen)
            img=np.full((size*20,)*2,255,np.uint8)
            for path in data['strokes']:
                cv2.polylines(img,[np.round(np.asarray(path)*20).astype(np.int32)],False,0,round(pen*20))
            actual=cv2.QRCodeDetector().detectAndDecode(img)[0]
            self.assertEqual(actual,text)
        with self.assertRaises(ValueError):qr('abc',10,1)

    def test_drawing_import(self):
        from vector_studio import import_drawing
        class Font:
            def get_font(self,key):return {'glyphs':{}}
        data=b'<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="40mm" viewBox="0 0 100 40"><path fill="none" stroke="black" d="M1 1L41 1L41 21"/></svg>'
        result=import_drawing(dict(ext='svg',base64=base64.b64encode(data).decode()),Font())
        self.assertAlmostEqual(result['strokes'][0][-1][0]-result['strokes'][0][0][0],40,places=2)

