"""DOCX structure, independent reimport and opt-in profile-only saves."""
import _app_paths  # Make source modules available to standalone runs.
import base64
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
import zipfile

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image, ImageDraw, PngImagePlugin

import word_draft as wd


def sample():
    image=Image.new('RGB',(90,45),'white')
    ImageDraw.Draw(image).line([(0,38),(33,11),(60,28),(89,5)],fill='#146378',width=2)
    extra=PngImagePlugin.PngInfo()
    extra.add_text('title','Original metadata is private')
    stream=io.BytesIO()
    image.save(stream,'PNG',pnginfo=extra)
    picture='data:image/png;base64,'+base64.b64encode(stream.getvalue()).decode('ascii')
    return dict(documentId='id-1',timestamp=1000,text='Вычисления\nA😀 B\nСкорость $v=s/t$\n'
                r'$$\frac{a_1}{\sqrt{x^2}}$$'+'\nТочки графика',
                pageWidth=210,pageHeight=297,fontSize=4.2,lineSpacing=7,
                marginTop=16,marginLeft=20,marginRight=20,marginBottom=16,
                realism=dict(paragraph_styles=[dict(align='center',inline_runs=[dict(start=0,end=10,bold=True,scale=1.5)]),
                    dict(first_line_indent=4,inline_runs=[dict(start=4,end=5,bold=True,italic=True,underline=True,strike=True)]),
                    dict(align='right'),{},dict(page_break_before=True)]),
                tables=[dict(rows=3,cols=3,y=10,x=20,col_widths_mm=[34,48,38],row_height_mm=10,
                    cells_data=[['Результаты','','Значение'],['A','B','10'],['','C','12']],
                    merges=[dict(r=0,c=0,rows=1,cols=2),dict(r=1,c=0,rows=2,cols=1)],alignments={'0:0':'center'})],
                images=[dict(y=60,x=20,width=45,height=22.5,base64=picture,cutout=True,photo_caption=dict(text='Схема'))],
                formulas=[dict(latex=r'x_1^2 + \alpha',y=46)],
                sketches=[dict(page=1,x=20,width=30,height=10,strokes=[[[0,0],[30,10],[3,10],[0,0]]])],
                graphs=[dict(page=1,x=20,y=36,width=90,height=55,expr='sin(x)')],
                code_blocks=[dict(page=1,code_text='for k in values:\n\tprint(k)',y=95,font_size_mm=3.8)],
                last_api_key='do not share')


def xml(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return ET.fromstring(z.read('word/document.xml'))


class Document(unittest.TestCase):
    def test_roundtrip(self):
        import app
        state=sample()
        raw,stats=wd.make_docx(state)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(len(set(z.namelist())),len(z.namelist()))
            for name in z.namelist():
                body=z.read(name)
                self.assertNotIn(b'Original metadata is private',body)
                self.assertNotIn(b'do not share',body)
                if name.endswith(('.xml','.rels')):
                    ET.fromstring(body)
            for name,prefix in [('_rels/.rels',''),('word/_rels/document.xml.rels','word/')]:
                rels=ET.fromstring(z.read(name))
                for rel in rels:
                    self.assertIn(prefix+rel.get('Target'),z.namelist())
                    self.assertNotIn('TargetMode',rel.attrib)
            self.assertEqual(len(rels),4)
        self.assertEqual((stats['equations'],stats['pictures'],stats['tables']),(3,3,1))
        self.assertEqual(stats['flags'],['cutout','raster','reflow'])
        doc=xml(raw)
        ns=wd.NS
        for tag in ['m:rad','m:f','m:sSub','m:sSubSup','m:sSup','w:gridSpan','w:tblHeader','w:tab']:
            self.assertIsNotNone(doc.find('.//'+tag,ns),tag)
        display=doc.find('.//m:oMathPara/../w:pPr/w:spacing',ns)
        self.assertGreater(int(display.get('{'+ns['w']+'}after')),100)
        main=list(doc.find('w:body',ns))
        prior=main[main.index(doc.find('.//w:tbl',ns))-1]
        self.assertEqual(prior.find('w:pPr/w:spacing',ns).get('{'+ns['w']+'}lineRule'),'exact')
        self.assertEqual([it.get('{'+ns['w']+'}val') for it in doc.findall('.//w:vMerge',ns)],['restart','continue'])
        rows=doc.findall('w:body/w:p',ns)
        self.assertEqual(rows[0].find('w:pPr/w:jc',ns).get('{'+ns['w']+'}val'),'center')
        self.assertIsNotNone(rows[1].find('w:pPr/w:ind',ns))
        marked=rows[1].findall('w:r',ns)[-1]
        self.assertEqual(marked.find('w:t',ns).text,'B')
        for tag in ('b','i','u','strike'):
            self.assertIsNotNone(marked.find('w:rPr/w:'+tag,ns),tag)
        tables=[]
        text,images,n=app.extract_docx(raw,with_count=True,tables=tables)
        self.assertIn('Вычисления',text)
        self.assertIn(r'\frac',text)
        self.assertIn('sin(x)',text)
        self.assertIn('print(k)',text)
        self.assertEqual((len(images),n,len(tables)),(3,3,1))
        self.assertAlmostEqual(images[0]['width'],45,places=1)
        self.assertEqual(tables[0]['cells_data'],state['tables'][0]['cells_data'])
        self.assertCountEqual(tables[0]['merges'],state['tables'][0]['merges'])

    def test_native_matrices_cases_equation_arrays_and_accents(self):
        examples=[
            r'A=\begin{matrix}1&2\\3&4\end{matrix}',
            r'\begin{pmatrix}a_1&\frac{b}{c}\\ \vec{x}&\sqrt{2}\end{pmatrix}',
            r'\begin{cases}a&x<0\\b&x\ge 0\end{cases}',
            r'\begin{cases}a\\b\end{cases}',
            r'\begin{aligned}x&=5\\y&=\frac{a}{b}\end{aligned}',
            r'\begin{gathered}x+2y=1\\x-y=0\end{gathered}',
            r'\overbrace{x+y}^{a}+\underbrace{q-p}_{b}',
            r'\left\langle \vec{x},\vec{y}\right\rangle',
            r'\left\{\begin{aligned}x&=y\\b&=3\end{aligned}\right.',
            r'\hat{v} + \overrightarrow{AB} + \overleftarrow{BC} + \overleftrightarrow{CD}',
            r'\vec{r}=\dot{x}+\ddot{y}+\dddot{z}',
            r'\text{время пути }t=2\text{ с}']
        examples += [r'\begin{'+kind+r'}a&b\\c&d\end{'+kind+'}'
                     for kind in ['bmatrix','Bmatrix','vmatrix','Vmatrix']]
        raw,stats=wd.make_docx(dict(text='\n'.join('$$'+line+'$$' for line in examples)))
        self.assertEqual(stats['equations'],len(examples))
        self.assertFalse(stats['flags'])
        doc=xml(raw)
        ns=wd.NS
        find=lambda path:doc.findall('.//'+path,ns)
        self.assertEqual(len(find('m:m')),7)
        self.assertEqual(len(find('m:m/m:mr/m:e')),28)
        self.assertEqual(len(find('m:eqArr')),4)
        self.assertEqual(len(find('m:rPr/m:aln')),4)
        self.assertEqual(len(find('m:d')),9)
        self.assertEqual(len(find('m:groupChr')),2)
        self.assertEqual(len(find('m:rPr/m:nor')),2)
        self.assertIn('время пути ',''.join(doc.itertext()))
        accents={item.get('{'+ns['m']+'}val') for item in find('m:accPr/m:chr')}
        self.assertTrue({'\u20d7','→','←','↔','\u0302','\u0307','\u0308','\u20db'}<=accents)
        self.assertIsNotNone(doc.find('.//m:m/m:mr/m:e/m:f',ns))

    def test_malformed_environments_remain_source_text(self):
        for expr in [r'\begin{matrix}a&b',r'\begin{aligned}x&=1\end{matrix}',
                     r'\left(x',r'\hat{}',r'\text{unclosed',r'\begin{matrix}\end{matrix}',
                     r'\begin{pmatrix}'+'a&'*64+r'b\end{pmatrix}']:
            text='$$'+expr+'$$'
            raw,stats=wd.make_docx(dict(text=text))
            self.assertEqual(stats['source'],1,expr)
            self.assertEqual(''.join(xml(raw).itertext()),text)
            self.assertFalse(xml(raw).findall('.//m:oMath',wd.NS))

    def test_text_source_and_plain_fallback(self):
        raw,stats=wd.make_docx(dict(text=r'$$\begin{unsupported}A\end{unsupported}$$'+'\n'+r'$x^2$'))
        self.assertEqual((stats['equations'],stats['source']),(1,1))
        self.assertIn('math',stats['flags'])
        self.assertIn(r'$$\begin{unsupported}A\end{unsupported}$$',''.join(xml(raw).itertext()))
        state=sample()
        raw,stats=wd.make_docx(state,False)
        self.assertFalse(xml(raw).findall('.//m:oMath',wd.NS))
        self.assertEqual(stats['source'],3)
        text=''.join(xml(raw).itertext())
        self.assertIn('$$'+state['formulas'][0]['latex']+'$$',text)
        self.assertIn(r'$$\frac{a_1}{\sqrt{x^2}}$$',text)

    def test_plain_task_and_protected_text(self):
        project=dict(text='a < b & c\x01',problemLayout=dict(enabled=True,intro='Проверка',given='Дано',find='Найти'))
        raw,stats=wd.make_docx(project)
        self.assertIn('task',stats['flags'])
        self.assertIn('ПроверкаДаноНайтиa < b & c\ufffd',''.join(xml(raw).itertext()))

    def test_refuse_paths_external_content_and_invalid_models(self):
        for img in ('C:/ABC/photos.png','https://arctic.invalid/file.png','file:///c:/test.png',
                    'data:image/svg+xml;base64,PHN2Zy8+'):
            with self.assertRaises(ValueError):
                wd.make_docx(dict(text='a',images=[dict(base64=img)]))
        for state in [dict(text=''),dict(text='z'*400001),dict(text='a',tables=[dict(rows=1,cols=64)]),
                      dict(text='a',sketches=[dict(strokes=[[[0,float('inf')]]])])]:
            with self.assertRaises(ValueError):
                wd.make_docx(state)

    def test_no_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile=Path(tmp)
            autosave=profile/'autosave.json'
            old=profile/'draft.docx'
            old.write_bytes(b'already exists')
            local=wd.LocalCopy(autosave)
            state=dict(text='Original',documentId='doc',timestamp=1)
            session=local.start(state,True)
            path=Path(session['path'])
            token=session['token']
            self.assertEqual(path.parent.parent,profile.resolve())
            self.assertEqual(path.name,'draft.docx')
            self.assertEqual(old.read_bytes(),b'already exists')
            first=path.read_bytes()
            autosave.write_text(json.dumps(state),encoding='utf8')
            self.assertTrue(local.update(token)['unchanged'])
            autosave.write_text(json.dumps(dict(state,timestamp=1.5,showRuler=True)),encoding='utf8')
            with patch('word_draft.make_docx',side_effect=AssertionError('no document change')):
                self.assertTrue(local.update(token)['unchanged'])
            with self.assertRaisesRegex(wd.CopyError,'expired'):
                wd.LocalCopy(autosave).update(token)
            autosave.write_text(json.dumps(dict(state,text='Updated',timestamp=2)),encoding='utf8')
            with patch('word_draft.os.replace',side_effect=PermissionError()):
                with self.assertRaises(PermissionError):
                    local.update(token)
            self.assertEqual(list(path.parent.iterdir()),[path])
            self.assertEqual(path.read_bytes(),first)
            local.update(token)
            self.assertIn('Updated',''.join(xml(path.read_bytes()).itertext()))
            autosave.write_text(json.dumps(dict(state,documentId='other',timestamp=3)),encoding='utf8')
            with self.assertRaisesRegex(wd.CopyError,'document'):
                local.update(token)
            path.write_bytes(b'user edited')
            with self.assertRaisesRegex(wd.CopyError,'changed'):
                local.update(token)
            self.assertEqual(path.read_bytes(),b'user edited')
            local.stop(token)
            with self.assertRaisesRegex(wd.CopyError,'expired'):
                local.update(token)
            new=local.start(state,True)
            self.assertNotEqual(path,Path(new['path']))
            self.assertEqual(old.read_bytes(),b'already exists')
            self.assertEqual(path.read_bytes(),b'user edited')


class Routes(unittest.IsolatedAsyncioTestCase):
    async def test_real_routes_user_opt_in_and_pause(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            backend=SimpleNamespace(AUTOSAVE_FILE=root/'save.json',serial_engine=SimpleNamespace(is_streaming=False))
            app=web.Application()
            wd.install(app,backend)
            async with TestClient(TestServer(app)) as client:
                async def post(action,**data):
                    return await client.post('/api/word-draft/'+action,json=data)
                payload=dict(project=dict(text='Example',documentId='id'),native=True)
                reply=await post('export',**payload)
                self.assertEqual(reply.content_type,wd.MIME)
                blank=await post('export',project=dict(text=' ',problemLayout=dict(enabled=False)),native=True)
                self.assertEqual((await blank.json())['code'],'empty')
                self.assertIn('Example',''.join(xml(await reply.read()).itertext()))
                for extra in ({},{'confirmed':False},{'confirmed':1},{'confirmed':True,'path':'x.docx'}):
                    self.assertEqual((await post('start',**payload,**extra)).status,400)
                backend.serial_engine.is_streaming=True
                self.assertEqual((await post('start',**payload,confirmed=True)).status,409)
                self.assertEqual(list(root.iterdir()),[])
                backend.serial_engine.is_streaming=False
                session=await (await post('start',**payload,confirmed=True)).json()
                token=session['token']
                self.assertEqual((await post('update',token=token,filename='x')).status,400)
                backend.job_session=SimpleNamespace(phase='paused')
                self.assertEqual((await post('update',token=token)).status,409)
                self.assertEqual((await post('stop',token=token)).status,200)
                self.assertTrue(Path(session['path']).is_file())
                backend.job_session.phase='ended'
                self.assertEqual((await post('update',token=token)).status,400)


if __name__=='__main__':
    unittest.main()

