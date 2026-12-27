"""CLI table detector and ESP3D storage. HTTP, ports, OCR and desktop mutex are mocked."""
from _app_paths import SOURCE
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np
import serial.tools.list_ports

import esp_storage as esp
import studio_cli as cli
import studio_send
import studio_tools as tools
from table_studio import import_tables
from test_esp_storage import HOST,NAME,listing,item
from test_table_studio import sample_grid,sample_pdf
from test_studio_cli import LINE


class CardHTTP:
    def __init__(self):
        self.rows=[]
        self.file=b'G21\nG90\nG1 X1 Y2 F100\n'
        self.calls=[]
        self.content=self
        self.download_code=200
        self.download_headers={}
        self.change_at=None
        self.interrupt=False

    async def __aenter__(self):
        return self

    async def __aexit__(self,*exc):
        return False

    def request(self,method,url,**options):
        self.calls.append((method,url,options))
        assert not options['allow_redirects']
        assert options['headers']['Accept-Encoding']=='identity'
        self.headers={}
        self.status=200
        if self.change_at==len(self.calls):
            self.rows.append(item('New.NC','23 B'))
        if method=='GET' and url==f'http://{HOST}'+esp.LIST_PATH:
            self.data=json.dumps(listing(*self.rows)).encode('utf-8')
        elif method=='POST' and url==f'http://{HOST}'+esp.UPLOAD_PATH:
            self.file=options['data'].split(b'Content-Type: application/octet-stream\r\n\r\n',1)[1].split(b'\r\n--',1)[0]
            self.rows.append(item(NAME,f'{len(self.file)} B'))
            if self.interrupt:
                raise TimeoutError('partial upload')
            self.data=b'{"status":"ok"}'
        elif method=='GET' and url==f'http://{HOST}/sd/{NAME}':
            self.status=self.download_code
            self.headers=self.download_headers
            self.data=self.file
        else:
            raise AssertionError('Forbidden request')
        return self

    async def iter_chunked(self,n):
        for i in range(0,len(self.data),n):
            yield self.data[i:i+n]


class Local(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.out=self.root/'renders'
        self.http=CardHTTP()
        self.net=self.start(patch.object(esp.aiohttp,'ClientSession',return_value=self.http))
        self.start(patch.object(esp.aiohttp,'TCPConnector'))
        self.lock=self.start(patch.object(studio_send,'exclusive_device',side_effect=lambda d:contextlib.nullcontext()))
        for obj,key in [(serial.Serial,'open'),(serial.tools.list_ports,'comports')]:
            spy=self.start(patch.object(obj,key,side_effect=AssertionError('No real ports')))
            self.addCleanup(spy.assert_not_called)

    def start(self,patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def data(self,name,raw):
        path=self.root/name
        if isinstance(raw,dict):
            raw=json.dumps(raw).encode('utf-8')
        path.write_bytes(raw)
        return path

    def execute(self,*argv,code=0):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            status=cli.main([*map(str,argv),'--out',str(self.out)])
        report=json.loads(output.getvalue())
        self.assertEqual(status,code,str(report)[:900])
        self.assertEqual(report['exit_code'],status)
        self.assertEqual(report['success'],status==0)
        return report


class Tables(Local):
    def test_multiple_project_tables_have_separate_editing_ids(self):
        image=sample_grid()
        source=self.data('two.png',cv2.imencode('.png',np.minimum(image,np.roll(image,500,axis=0)))[1].tobytes())
        output=self.root/'two.kxplot'
        self.execute(source,'--detect-tables',output)
        project=json.loads(output.read_bytes())
        self.assertEqual(len(project['tables']),2)
        ids={tbl['id'] for tbl in project['tables']}
        self.assertEqual(len(ids),2)
        self.assertTrue(all(i.startswith('table_') for i in ids))
        self.assertTrue(all(not t['draw_grid'] for t in project['tables']))
        self.net.assert_not_called()

    def test_windowless_cli_through_launcher(self):
        launcher=(SOURCE / 'desktop_launcher.py')
        grid=self.data('sheet.pdf',sample_pdf())
        for i,options in enumerate(([grid,'--detect-tables',self.root/'grid.xlsx','--page',2],
                                  ['--font','font_01','--convert-font',self.root/'hand.svg','--characters','AB'],
                                  ['--esp-list','--card-idle','--esp-host',HOST]),1):
            cmd=[str(launcher),'--studio-cli',*map(str,options),'--out',str(self.out)]
            with patch.object(sys,'argv',cmd),patch.object(sys,'frozen',True,create=True),\
                    patch.object(sys,'stdout',None),patch.object(sys,'stderr',None),\
                    patch.dict(os.environ,{'LOCALAPPDATA':str(self.root)}),self.assertRaises(SystemExit) as end:
                runpy.run_path(str(launcher),run_name='__main__')
            report=self.out/('arctic-report'+('' if i==1 else f'-{i}')+'.json')
            result=json.loads(report.read_bytes())
            self.assertEqual(end.exception.code,0,result)
            self.assertTrue(result['success'])
        self.assertEqual(len(self.http.calls),1)
        self.assertEqual(self.http.calls[0][0],'GET')
    def test_scanned_grid_coordinates_merges_and_xlsx(self):
        source=self.data('photo.png',cv2.imencode('.png',sample_grid())[1].tobytes())
        target=self.root/'grid.xlsx'
        result=self.execute(source,'--detect-tables',target,'--paper','180x240')
        sheet=result['tables'][0]
        self.assertEqual((sheet['rows'],sheet['columns'],sheet['merges']),(3,3,2))
        self.assertAlmostEqual(sheet['x_mm'],20,delta=.3)
        workbook=import_tables(target.name,target.read_bytes())['sheets'][0]
        self.assertEqual(len(workbook['merges']),2)
        self.assertTrue(result['warnings'])
        self.net.assert_not_called()

    def test_two_page_pdf_json_and_arctic_roundtrip(self):
        source=self.data('form.pdf',sample_pdf())
        output=self.root/'tables.json'
        result=self.execute(source,'--detect-tables',output)
        self.assertEqual(result['source_pages'],2)
        self.assertEqual(result['tables'][0]['source_page'],2)
        self.assertTrue(result['warnings'])
        self.assertEqual(json.loads(output.read_bytes())['sheets'][0]['cells_data'][0][0],'Table')
        project=self.root/'fields.kxplot'
        self.execute(source,'--detect-tables',project,'--pages','2')
        t=json.loads(project.read_bytes())['tables'][0]
        self.assertEqual(t['page'],0)
        self.assertFalse(t['draw_grid'])
        self.assertEqual(self.execute(project,'--analyze')['summary']['pages'],1)
        self.execute(source,'--detect-tables',project,code=2)
        self.net.assert_not_called()

    def test_opt_in_windows_ocr_uses_bundled_script(self):
        source=self.data('photo.png',cv2.imencode('.png',sample_grid())[1].tobytes())
        target=self.root/'form.json'
        with patch('image_labels.run_ocr',return_value=dict(lines=[dict(text='OK',x=15,y=15,width=10,height=10)])) as spy:
            result=self.execute(source,'--detect-tables',target,'--ocr-lang','en-US','--ocr-table',1)
        self.assertEqual(result['tables'][0]['filled_cells'],1)
        self.assertEqual(Path(spy.call_args.args[0]).name,'recognize_image.ps1')
        self.assertEqual(spy.call_args.args[2],'en-US')
        self.execute(source,'--detect-tables',self.root/'bad.json','--ocr-lang','xx/evil',code=2)
        self.net.assert_not_called()

    def test_saved_copybook(self):
        page=dict(margin_top=3.,margin_bottom=4.,height=100.)
        config=dict(gridType='lined',gridSettings=dict(copybook=True,ruleMm=9.,copybookHeight=4.,copybookSlant=True))
        self.assertEqual(cli.saved_grid(config,page),dict(type='double',step=9.,first=3.,last=96.,gap=4.,slant=True))
        config['gridSettings']['ruleMm']=3.
        self.assertEqual(cli.saved_grid(config,page)['gap'],1.5)
        args=cli.parser().parse_args(['--background','project','--grid-step','1'])
        self.assertEqual(cli.ruling(args,config,page)['gap'],.5)


class Card(Local):
    def setUp(self):
        super().setUp()
        self.common=['--esp-host',HOST,'--card-idle']
        self.source=self.data('drawing.svg',LINE)
        self.profile=self.data('pen.json',dict(mode='grbl_z',xmin=0,xmax=210,ymin=0,ymax=297,up=0,down=5))
        self.plan=self.root/'out.json'
        self.opts=[*self.common,'--profile',self.profile,'--esp-name',NAME]
        self.preview=[self.source,'--esp-prepare',self.plan,*self.opts]
        self.download=['--esp-get',NAME,*self.common,'--save-as',self.root/'copy.nc']

    def prepare(self):
        self.details=self.execute(*self.preview)
        self.digest=self.details['sha256']
        self.assertEqual(self.digest,hashlib.sha256(self.plan.read_bytes()).hexdigest())
        self.assertTrue(Path(self.details['preview']).is_file())
        self.assertEqual([m for m,_,_ in self.http.calls],['GET'])
        self.commit=['--esp-put',self.plan,*self.opts,'--confirm-upload',self.digest]

    def test_sd_snapshot_uses_sheet_in_device_axes(self):
        drawing=dict(width=210,height=297,page=1,strokes=[[[10,20],[210,297],[0,0]]])
        profile=dict(mode='grbl_z',xmin=-400,xmax=400,ymin=-400,ymax=400,
                     up=0,down=5,feed=1000,travel=2000,vertical=500,wait=0,
                     first_point=True,swap_xy=True,flip_x=True,flip_y=True)
        storage=tools.isolated_storage(self.root)
        key,job=tools.sd_snapshot(storage,drawing,profile,NAME)
        self.assertEqual(storage.backend.prepared_jobs.cache[key][1]['stats'],
                         dict(print_width=297,print_height=210,print_origin_x=277,print_origin_y=200))
        self.assertIn(b'X-277.000 Y-200.000',job.payload)
        drawing['width']=209
        with self.assertRaisesRegex(ValueError,'does not fit'):
            tools.sd_snapshot(storage,drawing,profile,NAME)

    def test_transfer_one_page_no_launch_no_retry(self):
        self.prepare()
        result=self.execute(*self.commit,'--report',self.root/'receipt.json')
        self.assertEqual([m for m,_,_ in self.http.calls],['GET','GET','GET','POST','GET'])
        self.assertEqual(hashlib.sha256(self.http.file).hexdigest(),result['program_sha256'])
        self.assertTrue(self.http.file.startswith(b'G21\nG90\nG94\n'))
        self.assertNotIn(b'$',self.http.file)
        self.assertFalse(result['started_print'])
        self.execute(*self.commit,code=2)
        self.assertEqual(len(self.http.calls),5)
        self.assertEqual(self.lock.call_count,2)

    def test_list_and_checked_download(self):
        self.http.rows=[item(NAME,f'{len(self.http.file)} B')]
        self.assertEqual(self.execute('--esp-list',*self.common)['card']['files'][0]['name'],NAME)
        result=self.execute(*self.download)
        self.assertEqual(Path(result['output']).read_bytes(),self.http.file)
        self.assertEqual(self.http.calls[2][1],f'http://{HOST}/sd/{NAME}')
        for call in self.net.call_args_list:
            self.assertFalse(call.kwargs['trust_env'])
            self.assertFalse(call.kwargs['auto_decompress'])
        self.execute(*self.download,code=2)
        self.assertEqual(len(self.http.calls),4)

    def test_download_redirect_changed_list_oversize_and_binary_blocked(self):
        original=self.http.file
        self.http.rows=[item(NAME,f'{len(original)} B')]
        for status,headers,data in [(302,{},original),(401,{},original),(200,{'Content-Encoding':'gzip'},original),
                (200,{},original+b'trailing'),(200,{},b'\0'*len(original)),(200,{},b'x'*(tools.ESP_MAX+1))]:
            self.http.download_code=status
            self.http.download_headers=headers
            self.http.file=data
            self.execute(*self.download,code=1)
            self.assertFalse(self.download[-1].exists())
        self.http.file=original
        self.http.change_at=len(self.http.calls)+3
        self.execute(*self.download,code=1)
        self.assertFalse(self.download[-1].exists())
        self.assertTrue(all(call[0]=='GET' for call in self.http.calls))

    def test_named_target_collision_alias_and_directory_change(self):
        self.http.rows=[item('Page 12.nc','100B',NAME)]
        result=self.execute(*self.preview,code=1)
        self.assertEqual(result['problem'],'exists')
        self.assertFalse(self.plan.exists())
        self.http.rows=[]
        self.http.calls.clear()
        self.prepare()
        self.http.change_at=3
        result=self.execute(*self.commit,code=1)
        self.assertEqual(result['problem'],'changed')
        self.assertTrue(all(m=='GET' for m,_,_ in self.http.calls))

    def test_uncertain_upload_is_single_use(self):
        self.prepare()
        self.http.interrupt=True
        result=self.execute(*self.commit,code=1)
        self.assertEqual(result['problem'],'uncertain')
        self.execute(*self.commit,code=2)
        self.assertEqual(sum(m=='POST' for m,_,_ in self.http.calls),1)

    def test_reject_plan_changes_before_network(self):
        self.prepare()
        self.http.calls.clear()
        self.execute(*self.commit[:-1],'0'*64,code=1)
        self.execute(*[('CARD.NC' if x==NAME else x) for x in self.commit],code=1)
        original=json.loads(self.plan.read_bytes())
        for changes in (dict(created=0),dict(commands=['$X']),dict(program_sha256='0'*64),
                        dict(drawing=dict(original['drawing'],strokes=[[[999,0]]]))):
            raw=tools.encode(dict(original,**changes))
            self.plan.write_bytes(raw)
            self.execute(*self.commit[:-1],tools.sha(raw),code=1)
        self.assertFalse(self.http.calls)

    def test_invalid_args_do_not_connect(self):
        for args in (['--esp-list'],['--esp-list','--esp-host',HOST],['--esp-list',*self.common,'--overwrite'],
                     ['--esp-list','--card-idle','--esp-host','127.0.0.1'],
                     ['--esp-list','--card-idle','--esp-host','https://invalid.example'],
                     self.download[:-1]+[self.root/'system.exe'],self.download+['--fake-grbl'],
                     ['--esp-get','../PAGE12.NC',*self.common,'--save-as',self.root/'ab.nc'],
                     ['--esp-get','AUTOEXEC.NC',*self.common,'--save-as',self.root/'ab.nc'],
                     self.preview+['--send-plan',self.plan],self.preview+['--confirm-upload','0'*64]):
            self.execute(*args,code=2)
        self.net.assert_not_called()
        self.lock.assert_not_called()

    def test_locked_desktop_and_bad_travel_profile_open_no_network(self):
        with patch.object(studio_send,'exclusive_device',side_effect=ValueError('busy')):
            self.assertEqual(self.execute('--esp-list',*self.common,code=1)['error'],'busy')
        for changes in (dict(mode='grbl_valve'),dict(return_home=True),dict(ymax=1),dict(up=26,down=28)):
            profile=dict(mode='grbl_z',xmin=0,xmax=210,ymin=0,ymax=297,up=0,down=5)
            self.data('pen.json',dict(profile,**changes))
            self.execute(*self.preview,code=1)
        self.assertFalse(self.plan.exists())
        self.net.assert_not_called()

    def test_plain_nc_input_never_forwarded_to_card(self):
        raw=b';metadata\nG21\nG90\nG0 X5 Y3\nM3\nG1 X20 Y7 F300\nM5\n'
        self.preview[0]=self.data('raw.nc',raw)
        self.prepare()
        self.execute(*self.commit)
        self.assertNotEqual(self.http.file,raw)
        self.assertNotIn(b'metadata',self.http.file)
        self.assertNotIn(b'M3',self.http.file)
        self.assertTrue(self.http.file.startswith(b'G21\nG90\nG94\n'))


if __name__=='__main__':
    unittest.main()
