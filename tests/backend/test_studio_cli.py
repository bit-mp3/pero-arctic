"""Integration checks for the offline renderer. No server, serial or network."""
from _app_paths import SOURCE
import base64
import contextlib
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import cv2
import numpy as np
from pypdf import PdfReader

import app
import studio_cli as cli
from test_table_studio import pack, sample_ods, sample_word, sample_xlsx
from test_drawing_reader import as_pdf, dxf, svg


LINE = svg('<path d="M3 4L13 4"/>')
DRAWING = dxf([0,'LINE',8,'A',10,-2,20,-5,11,0,21,-4,
               0,'LINE',8,'B',10,0,20,0,11,10,21,0],units=1)


def png():
    pixels=np.full((640,480),255,np.uint8)
    cv2.circle(pixels,(250,220),145,0,3)
    cv2.line(pixels,(30,476),(420,500),0,3)
    return cv2.imencode('.png',pixels)[1].tobytes()


def word():
    with ZipFile(io.BytesIO(sample_word())) as z:
        return pack({'word/document.xml':z.read('word/document.xml'),'word/media/image.png':png()})


class CliTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.out=self.root/'renders'
        self.src=self.root/'sources'
        self.src.mkdir()
        # Any attempt to start a GUI backend, detect ports or use a device is a test failure.
        for owner,method in ((app,'make_app'),(app.SerialEngine,'connect'),
                             (app.SerialEngine,'list_ports'),(app.SerialEngine,'start_stream'),
                             (app.SerialEngine,'send_command'),(socket.socket,'connect')):
            guard=patch.object(owner,method,side_effect=AssertionError('unexpected I/O'))
            spy=guard.start()
            self.addCleanup(guard.stop)
            self.addCleanup(spy.assert_not_called)

    def data(self,name,raw):
        file=self.src/name
        if isinstance(raw,dict):
            raw=json.dumps(raw,ensure_ascii=False)
        if isinstance(raw,str):
            raw=raw.encode('utf-8')
        file.write_bytes(raw)
        return file

    def execute(self,*args,code=0):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            status=cli.main(['--out',str(self.out),*map(str,args)])
        result=json.loads(output.getvalue())
        self.assertEqual(status,code,result)
        self.assertEqual(status,result['exit_code'])
        self.assertEqual(result['success'],status==0)
        return result

    def test_batch_samples_and_real_export_files(self):
        examples={'Задача.txt':'Первая строка\nВторая\fThird'.encode('utf-16'),
                  'notes.md':'# Example\n**Bold** and *italic*.',
                  'project.kxplot':{'text':'Text','pageWidth':125,'pageHeight':155},
                  'lab.docx':word(),'table.xlsx':sample_xlsx(),'book.ods':sample_ods(),
                  'file.csv':'A,B\n1,2\n','file.tsv':'A\tB\n3\t4\n','photo.png':png(),
                  'lines.svg':LINE,'model.dxf':DRAWING,'plot.pdf':as_pdf(b'0 0 m 72 72 l S')}
        for name,value in examples.items():
            self.data(name,value)
        self.data('ignored.exe',b'not a supported format')
        report=self.root/'batch.json'
        result=self.execute(self.src,'--format','pdf,gcode','--report',report,'--word-layout','separate')
        self.assertEqual(result,json.loads(report.read_text('utf-8')))
        self.assertEqual(result['summary']['inputs'],len(examples))
        self.assertEqual(result['summary']['pages'],18)
        self.assertEqual(result['summary']['files'],30)
        for doc in result['documents']:
            name=Path(doc['source']).name
            outputs=list(map(Path,doc['outputs']))
            doc_pdf=next(p for p in outputs if p.suffix=='.pdf')
            pdf=PdfReader(io.BytesIO(doc_pdf.read_bytes()))
            self.assertEqual(len(pdf.pages),doc['page_count'])
            self.assertEqual(len(outputs),1+doc['page_count'])
            if name=='lab.docx':
                self.assertEqual(doc['page_count'],3)
                self.assertTrue(doc['warnings'])
            for row,page in zip(doc['pages'],pdf.pages):
                self.assertAlmostEqual(float(page.mediabox.width)*25.4/72,row['width_mm'],places=4)
                self.assertAlmostEqual(float(page.mediabox.height)*25.4/72,row['height_mm'],places=4)
                self.assertTrue(row['can_export_program'])
                self.assertGreater(row['ink_mm'],0)
                self.assertGreater(row['seconds_estimate'],0)
            for path in outputs:
                if path.suffix=='.gcode':
                    program=path.read_text('ascii')
                    self.assertTrue(program.startswith('G21\nG90\nG94\n'))
                    self.assertTrue(program.endswith('G1 Z0.000 F500\n'))

    def test_no_console_help_options_and_desktop_dispatch(self):
        source=self.data('one page.txt','Hello')
        report=self.root/'windowless report.json'
        with patch.object(sys,'stdout',None),patch.object(sys,'stderr',None):
            status=cli.main([str(source),'--out',str(self.out),'--analyze'])
            self.assertEqual(status,0)
            self.assertTrue((self.out/'arctic-report.json').is_file())
            self.assertFalse(any(self.out.glob('*.pdf')))
            status=cli.main(['--report',str(report),'--bad-option'])
            self.assertEqual(status,2)
            self.assertIn('unrecognized',json.loads(report.read_text('utf-8'))['error'])
        launcher=(SOURCE / 'desktop_launcher.py')
        output=self.root/'launcher.json'
        result=subprocess.run([sys.executable,'-B',str(launcher),'--studio-cli',str(source),
                               '--report',str(output),'--analyze'],capture_output=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stderr[:500])
        self.assertEqual(json.loads(output.read_text('utf-8'))['summary']['pages'],1)
        options=self.execute('--list-fonts','--list-profiles')
        self.assertIn('font_01',[x['id'] for x in options['fonts']])
        self.assertEqual(options['profiles'],list(cli.PROFILES))

    def test_markdown_and_no_link_fetch(self):
        md='# Heading\n> **one** and ~~two~~ *three*\n[site](https://example.invalid/a) ![alt](file:///x.png)\n~~~py\nx ** y\n~~~'
        text,style=cli.markdown(md)
        self.assertEqual(text,'Heading\none and two three\nsite alt\nx ** y')
        self.assertGreater(style[0]['inline_runs'][0]['scale'],1)
        self.assertTrue(style[1]['quote'])
        self.assertTrue(style[1]['inline_runs'][0]['bold'])
        self.assertTrue(style[1]['inline_runs'][1]['strike'])
        self.assertTrue(style[1]['inline_runs'][2]['italic'])
        self.assertTrue(style[2]['inline_runs'][0]['underline'])
        self.assertEqual(style[3],{})
        self.assertEqual(self.execute(self.data('memo.md',md),'--analyze')['summary']['pages'],1)
        self.assertFalse(self.out.exists())

    def test_worksheet_and_page_selections(self):
        book=self.data('sheet.xlsx',sample_xlsx())
        doc=self.execute(book,'--sheets','2','--pages','1')['documents'][0]
        self.assertEqual(doc['page_count'],1)
        self.assertEqual(doc['pages'][0]['section'],'Totals')
        pdf=self.data('sample.pdf',as_pdf(b'0 0 m 72 72 l S'))
        doc=self.execute(pdf,'--pages','2,1-2','--format','both')['documents'][0]
        self.assertEqual([row['page'] for row in doc['pages']],[2,1])
        self.assertEqual([row['width_mm'] for row in doc['pages']],[50.8,254.])
        self.assertEqual(Path(doc['outputs'][0]).name,'sample-p002.gcode')
        self.assertEqual(Path(doc['outputs'][1]).name,'sample-p001.gcode')
        pdf_out=PdfReader(io.BytesIO(Path(doc['outputs'][2]).read_bytes()))
        self.assertEqual([float(p.mediabox.width) for p in pdf_out.pages],[144.,720.])
        self.execute(pdf,'--page','3',code=1)
        self.execute(book,'--sheets','0',code=1)

    def test_svg_dxf_scale_distance_duration_and_flip(self):
        svgfile=self.data('test.svg',LINE)
        dxffile=self.data('test.dxf',DRAWING)
        result=self.execute(svgfile,'--analyze','--feed','600','--travel','300')
        row=result['documents'][0]['pages'][0]
        self.assertEqual(row['bounds_mm'],[3.,4.,13.,4.])
        self.assertEqual(row['ink_mm'],10.)
        self.assertEqual(row['travel_mm'],5.)
        self.assertAlmostEqual(row['seconds_estimate'],3.2)
        row=self.execute(dxffile,'--layers','A','--analyze')['documents'][0]['pages'][0]
        self.assertEqual(row['width_mm'],50.8)
        row=self.execute(svgfile,'--fit','--paper','200x300','--margin','10')['documents'][0]['pages'][0]
        self.assertEqual(row['scale'],1.8)
        self.assertEqual(row['bounds_mm'],[15.4,112.2,33.4,112.2])
        profile=self.data('invert.json',{'mode':'grbl_z','flip_y':True,'return_home':True})
        doc=self.execute(svgfile,'--profile',profile,'--format','gcode')['documents'][0]
        self.assertEqual(doc['pages'][0]['machine_bounds_mm'],[0.,-4.,13.,0.])
        program=Path(doc['outputs'][0]).read_text('ascii')
        self.assertIn('Y-4.000',program)
        self.assertTrue(program.endswith('G1 X0.000 Y0.000 F1500\n'))

    def test_profile_bounds_atomic_preflight_and_unknown_chars(self):
        project=self.data('many.txt','First page\fSecond \U0001F9ED')
        result=self.execute(project,'--format','both',code=1)['documents'][0]
        self.assertEqual(result['pages'][1]['missing'],['\U0001F9ED'])
        self.assertEqual(list(self.out.iterdir()),[])
        valid=self.execute(project,'--pages','1','--format','gcode')
        self.assertEqual(valid['summary']['files'],1)
        profile=self.data('short.json',{'mode':'grbl_z','xmax':4})
        drawing=self.data('line.svg',LINE)
        for params in (['--format','both'],['--analyze']):
            doc=self.execute(drawing,'--profile',profile,*params,code=1)['documents'][0]
            self.assertIn('profile_error',doc['pages'][0])
            self.assertEqual(doc['outputs'],[])
        self.assertFalse((self.out/'line.pdf').exists())
        self.assertEqual(self.execute(drawing,'--profile',profile)['summary']['files'],1)
        invalid=self.data('commands.json',{'mode':'grbl_z','header':'G28'})
        self.execute(drawing,'--profile',invalid,code=2)

    def test_export_marlin_e_only_with_explicit_confirmation(self):
        source=self.data('sample.txt','Hello')
        profile=self.data('lift.json',{'mode':'marlin_e','e_drop':1.2,'swap_xy':True})
        doc=self.execute(source,'--profile',profile,'--format','gcode','--e-pen-raised')['documents'][0]
        data=Path(doc['outputs'][0]).read_text('ascii')
        self.assertIn('G1 E1.200 F500',data)
        self.assertEqual(data.count('G1 E1.'),data.count('G1 E-1.'))
        self.assertTrue(data.endswith('M400\nG90\nM82\n'))

    def test_every_profile_and_dry_run(self):
        src=self.data('lines.svg',LINE)
        for mode in ('grbl_z','grbl_valve','marlin_z','grbl_servo','marlin_servo','ebb'):
            is_ebb=mode=='ebb'
            options=['--format','ebb' if is_ebb else 'gcode','--profile',mode]
            if mode.endswith('_servo'):
                self.execute(src,*options,code=2)
                options.extend(['--servo-up','90','--servo-down','40'])
            if is_ebb:
                self.execute(src,*options,code=2)
                options.extend(['--steps-x','80','--steps-y','80'])
            doc=self.execute(src,*options)['documents'][0]
            data=Path(doc['outputs'][0]).read_bytes()
            self.assertTrue(data.startswith(b'SP,1,' if is_ebb else b'G'))
            if is_ebb:
                self.assertNotIn(b'\n',data)
                self.assertIn(b'\rSM,',data)
            if 'servo' in mode:
                self.assertIn(b'S90',data)
                self.assertIn(b'S40',data)
        doc=self.execute(src,'--format','gcode','--travel-only')['documents'][0]
        self.assertEqual(doc['pages'][0]['ink_mm'],0.)
        self.assertEqual(doc['pages'][0]['travel_mm'],15.)
        self.assertNotIn('Z5.000',Path(doc['outputs'][0]).read_text('ascii'))

    def test_inputs_not_overwritten_or_executed(self):
        code=b'G90 G21\nG0X1Y1\nM3\nG1X2 Y1\nM5\nM30\nG1 X1000 Y500\n'
        src=self.data('run.gcode',code)
        unsafe=self.data('bad.docx',pack({'word/document.xml':b'<!DOCTYPE test><test/>'}))
        result=self.execute(src,unsafe,'--format','gcode',code=1)
        self.assertEqual(result['summary']['succeeded'],1)
        self.assertEqual(result['summary']['inputs'],2)
        data=Path(result['documents'][0]['outputs'][0]).read_text('ascii')
        self.assertNotIn('M3',data)
        self.assertNotIn('X1000',data)
        self.assertIn('Word',result['documents'][1]['error'])
        self.assertEqual(src.read_bytes(),code)
        self.execute('https://example.invalid/file.pdf',code=2)
        self.execute(r'\\computer\share\file.pdf',code=2)
        report=self.data('taken.json',{'preserve':1})
        self.execute(src,'--report',report,code=2)
        self.assertEqual(json.loads(report.read_text('utf-8')),{'preserve':1})
        self.execute(src,'--report',report,'--profile',report,'--overwrite',code=2)
        self.assertEqual(json.loads(report.read_text('utf-8')),{'preserve':1})

    def test_globs_aliases_and_copy_on_output_collision(self):
        value=as_pdf(b'0 0 m 72 72 l S')
        src=self.data('a.pdf',value)
        self.data('a.txt','First line')
        self.data('b.txt','Second line')
        self.out=self.src
        result=self.execute(self.src/'*.txt',src,src,'--overwrite')
        self.assertEqual(result['summary']['inputs'],3)
        self.assertEqual(self.src.joinpath('a.pdf').read_bytes(),value)
        self.assertEqual(sorted(p.name for p in self.out.glob('*.pdf')),['a-2.pdf','a-3.pdf','a.pdf','b.pdf'])
        self.execute(src)
        self.assertEqual(self.src.joinpath('a.pdf').read_bytes(),value)
        self.assertTrue((self.out/'a-4.pdf').exists())

    def test_project_shapes_and_personal_font_are_isolated(self):
        before=set(app.font_engine.fonts)
        custom=self.data('personal.plotfont',{'font':{'glyphs':{'A':{'width':15,'strokes':[[[0,0],[0,20],[10,0]]]}},
                                                       'cap_height':20}})
        project={'text':'A','fontId':'absent','pageWidth':140,'pageHeight':190,
                 'marginTop':6,'marginBottom':9,'gridType':'lined','gridSettings':{'lineMode':'count','lineCount':26,
                                                                                  'writeOnLines':True},
                 'machine':{'feed':999999,'header':'G28'}}
        src=self.data('saved.kxplot',project)
        self.execute(src,code=1)
        doc=self.execute(src,'--font',custom,'--background','project','--format','both')['documents'][0]
        self.assertEqual(doc['pages'][0]['strokes'],1)
        self.assertNotIn('G28',Path(doc['outputs'][0]).read_text('ascii'))
        self.assertEqual(set(app.font_engine.fonts),before)
        args=cli.parser().parse_args(['--font',str(custom)])
        body=cli.document(args,cli.backend_for(args),project)
        self.assertEqual(body['text']['line_spacing'],7)
        self.assertEqual(body['realism']['_guide_origin'],6)
        self.assertNotIn('machine',body)
        self.assertEqual(cli.saved_grid(project,body['page']),{'type':'lined','step':7.,'first':6.,'last':181.})
        project['gridSettings']['rowStride']=2
        self.assertEqual(cli.document(args,cli.backend_for(args),project)['text']['line_spacing'],7)
        project['gridSettings']['lineStride']=2
        self.assertEqual(cli.document(args,cli.backend_for(args),project)['text']['line_spacing'],14)
        project.update(gridType='squared',gridSettings={'cellMm':5,'rowStride':2,'writeOnLines':True})
        body=cli.document(args,cli.backend_for(args),project)
        self.assertEqual(body['text']['line_spacing'],10)
        self.assertEqual(body['realism']['_guide_origin'],5)

    def test_guide_lines_only_change_pdf(self):
        src=self.data('ink.svg',LINE)
        first=self.execute(src,'--format','both')['documents'][0]
        second=self.execute(src,'--background','squared','--grid-step','5','--format','both')['documents'][0]
        a,b=map(Path,first['outputs'])
        c,d=map(Path,second['outputs'])
        self.assertEqual(a.read_bytes(),c.read_bytes())
        self.assertNotEqual(b.read_bytes(),d.read_bytes())

    def test_windows_text_and_missing_project_image(self):
        source=self.data('old.txt','Текст'.encode('cp1251'))
        doc=self.execute(source,'--analyze')['documents'][0]
        self.assertIn('Windows-1251',doc['warnings'][0])
        project={'text':'Words','images':[dict(base64='dGVzdA==',x=0,y=0,width=50,height=60)]}
        bad=self.data('missing.kxplot',project)
        doc=self.execute(bad,'--format','both',code=1)['documents'][0]
        self.assertIn('Project image 1',doc['error'])
        self.assertEqual(doc['outputs'],[])
        project['images'][0].update(base64='data:image/png;base64,'+base64.b64encode(png()).decode(),
                                    page=1,mode='line_art',x=10,y=10,wrap=False)
        project['formulas']=[dict(page=2,latex=r'\frac{a}{b}',height=12,x=18,y=18)]
        project['graphs']=[dict(page=3,expr='sin(x)',width=60,height=45,x=20,y=20)]
        doc=self.execute(self.data('blocks.kxplot',project),'--format','both')['documents'][0]
        self.assertEqual(doc['page_count'],4)
        self.assertTrue(all(row['strokes'] for row in doc['pages']))
        self.assertEqual(len(doc['outputs']),5)


if __name__=='__main__':
    unittest.main()

