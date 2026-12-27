"""Named, immutable project versions. No filesystem outside TemporaryDirectory."""
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import gzip
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from aiohttp.test_utils import make_mocked_request
from PIL import Image
from test_native_print import SOURCE, configure_backend, load_backend
from notes_library import Notes, Problem, _NAME
from user_backup import build_backup


def ref(note):
    return {k:note[k] for k in ('id','version','key')}


def image():
    f = io.BytesIO()
    Image.new('RGB',(16,22),'white').save(f,'JPEG')
    return 'data:image/jpeg;base64,'+base64.b64encode(f.getvalue()).decode()


def project(text='Письмо в клетку', doc='first'):
    return dict(text=text,documentId=doc,version='5.3',fontId='font_01',pageWidth=210,pageHeight=297,
                gridSettings=dict(cellMm=5.5,firstRule=4,rowStride=2,writeOnLines=True,
                                  gridOrigin=dict(column=3,row=5,pitch=5.5,width=210,height=297)),
                realism=dict(ink_studio=dict(loops=42),ink_ids=dict(v=1,runs=[1,4])),
                formulas=[dict(latex='x^2')], code_blocks=[dict(code_text='print("ok")')],
                tables=[dict(cells=[[dict(text='Себестоимость')]])],graphs=[dict(expr='sin(x)')],
                images=[dict(base64=image(),width=8,height=12)],problemLayout=dict(given='Масса'),
                sketches=[dict(vector=dict(type='cell-letters',settings=dict(text='Вектор')),
                               strokes=[[[1,2],[4,5]]])])


class NotesTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.notes = Notes(self.data)

    def create(self, title='Черновик', content=None):
        return self.notes.run(dict(action='save',title=title,project=content or project(),thumbnail=image()))['note']

    def test_roundtrip_preview_search_and_immutable_versions(self):
        original = project('Ёлка   плоттер\n'+'Б'*500+' найти здесь')
        first = self.create('ЭКОЛОГИЯ 1', original)
        self.assertEqual(self.notes.run(dict(action='load',**ref(first)))['project'],original)
        preview = self.notes.run(dict(action='preview',**ref(first)))
        self.assertEqual(preview['thumbnail'],image())
        self.assertTrue(preview['sample'].startswith('Ёлка'))
        for word in ('экология','елка плоттер','найти здЕсь','Себестоимость','МАССА','x^2','print','вектор','sin(x)'):
            self.assertEqual(self.notes.run(dict(action='list',query=word))['count'],1,word)
        self.assertEqual(self.notes.run(dict(action='list',query='нет совпадения'))['count'],0)
        saved = self.notes.run(dict(action='save', title=first['title'], **ref(first),
                                    project={**original,'timestamp':456}))
        self.assertFalse(saved['changed'])
        second = self.notes.run(dict(action='save',title=first['title'],project=project('Текст 2'),**ref(first)))['note']
        self.assertEqual(second['version'],2)
        count = self.notes.run(dict(action='list'))['count']
        self.assertEqual(count,1)
        self.assertEqual(Notes(self.data).run(dict(action='load',**ref(first)))['project'],original)
        renamed = self.notes.run(dict(action='rename',title='Новая тема',**ref(second)))['note']
        self.assertEqual((renamed['version'],renamed['title']),(3,'Новая тема'))
        old = self.notes.run(dict(action='versions',id=first['id']))['entries']
        self.assertEqual([x['version'] for x in old],[3,2,1])
        copy = self.notes.run(dict(action='copy',title='Вторая',**ref(first)))['note']
        self.assertNotEqual(copy['id'],first['id'])
        self.assertNotEqual(copy['documentId'],first['documentId'])
        self.assertEqual(self.notes.run(dict(action='load',**ref(copy)))['project']['text'],original['text'])
        self.assertEqual(self.notes.run(dict(action='list'))['count'],2)
        fork=self.notes.run(dict(action='save',title='Моя текущая версия',fork=True,project=original))['note']
        self.assertNotEqual(fork['documentId'],original['documentId'])
        self.assertEqual(self.notes.run(dict(action='load',**ref(fork)))['project']['text'],original['text'])
        related=Notes(self.data).run(dict(action='list',documentId=original['documentId']))
        self.assertEqual(related['count'],1)
        self.assertEqual(related['entries'][0]['id'],first['id'])

    def test_one_winner_across_independent_windows_and_document_guard(self):
        first=self.create()
        with self.assertRaises(Problem) as ex:
            self.notes.run(dict(action='save',title='X',project=project(doc='other'),**ref(first)))
        self.assertEqual(ex.exception.code,'identity')
        barrier=threading.Barrier(6)
        def append(i):
            barrier.wait(timeout=4)
            try:
                Notes(self.data).run(dict(action='save',title='A',project=project(str(i)),**ref(first)))
                return 'ok'
            except Problem as ex:
                return ex.code
        with ThreadPoolExecutor(max_workers=6) as pool:
            results=list(pool.map(append,range(6)))
        self.assertEqual(results.count('ok'),1,results)
        self.assertEqual(results.count('conflict'),5,results)
        self.assertEqual(self.notes.run(dict(action='versions',id=first['id']))['count'],2)
        self.assertFalse(list(self.notes.root.glob('*.tmp')))

    def test_files_are_server_named_no_controller_or_secrets_and_real_backup(self):
        obj=project()
        obj.update(uiSettings={'controls':{'cfg-feed':'1'}},machine={'pen_speed':500},secret='private')
        obj['realism']['nested']={'api_key':'secret','pressure':1}
        before=deepcopy(obj)
        note=self.create('../Диск C:/проект',obj)
        self.assertEqual(obj,before)
        self.assertEqual(len(list(self.notes.root.iterdir())),1)
        path=next(self.notes.root.iterdir())
        self.assertTrue(_NAME.fullmatch(path.name))
        value=self.notes.run(dict(action='load',**ref(note)))['project']
        self.assertNotIn('uiSettings',value)
        self.assertNotIn('machine',value)
        self.assertNotIn('secret',value)
        self.assertEqual(value['realism']['nested'],{'pressure':1})
        with ZipFile(io.BytesIO(build_backup(self.data,self.data/'user_fonts'))) as archive:
            item=archive.read('notes-library/'+path.name)
        path.write_bytes(item)
        self.assertEqual(Notes(self.data).run(dict(action='load',**ref(note)))['project'],value)
        for action in ('preview','load','copy','versions','save','rename'):
            for uid in ('..','../../test','C:/data','a'*32+'.txt',None,[]):
                with self.assertRaises(Problem):
                    self.notes.run(dict(action=action,id=uid,version=1,title='X',key=note['key']))
        self.assertEqual(len(list(self.notes.root.iterdir())),1)

    def test_damaged_and_stale_revisions_never_overwrite_another_file(self):
        a = self.create()
        b = self.notes.run(dict(action='rename',title='B',**ref(a)))['note']
        target=self.notes._path(b['id'],2)
        saved=target.read_bytes()
        tamper=json.loads(gzip.decompress(saved))
        tamper['project']['text']='Unexpected'
        for raw in (b'bad',saved[:len(saved)//2],gzip.compress(json.dumps(tamper).encode()),
                    self.notes._path(a['id'],1).read_bytes()):
            target.write_bytes(raw)
            with self.assertRaises(Problem):
                self.notes.run(dict(action='load',**ref(b)))
            index=self.notes.run(dict(action='list'))
            self.assertEqual(index['unavailable'],1)
            self.assertEqual(index['entries'][0]['version'],1)
            with self.assertRaises(Problem):
                self.notes.run(dict(action='save',title='X',project=project(),**ref(a)))
            self.assertEqual(target.read_bytes(),raw)
        self.assertEqual(self.notes.run(dict(action='load',**ref(a)))['project'],project())

    def test_reparse_and_hard_link_protection(self):
        first=self.create()
        path=self.notes._path(first['id'],1)
        outside=self.data/'outside.gz'
        path.rename(outside)
        try:
            os.link(outside,path)
        except PermissionError:
            # Restricted Windows sandboxes disallow creating any hard link.
            # A normal desktop run exercises the actual NTFS link above.
            self.skipTest('Creating an NTFS hard link requires a desktop test profile.')
        with self.assertRaises(Problem) as ex:
            self.notes.run(dict(action='load',**ref(first)))
        self.assertEqual(ex.exception.code,'unsafe')
        self.assertEqual(self.notes.run(dict(action='list'))['count'],0)
        self.assertEqual(json.loads(gzip.decompress(outside.read_bytes()))['project'],project())
        self.notes.root.rename(self.data/'old')
        self.notes.root.mkdir()
        with self.assertRaises(Problem):
            self.create('Unsafe')
        self.assertFalse(list(self.notes.root.iterdir()))

    def test_bad_values_and_interrupted_publication_leave_existing_revision(self):
        entry=self.create()
        for invalid in [dict(title=' '),dict(title='a'*101),dict(project={}),dict(project='x'),
                        dict(project={**project(),'images':[dict(base64='https://invalid')]}),
                        dict(project={**project(),'fontSize':-1}),dict(thumbnail='data:image/jpeg;base64,abc'),
                        dict(project={**project(),'tables':['invalid']}), dict(path='file')]:
            with self.assertRaises(Problem):
                self.notes.run({'action':'save','title':'Example','project':project(),**invalid})
        with patch('notes_library.os.fsync',side_effect=OSError('full')):
            with self.assertRaises(OSError):
                self.notes.run(dict(action='rename',title='Update',**ref(entry)))
        self.assertFalse(list(self.notes.root.glob('*.tmp')))
        self.assertEqual(self.notes.run(dict(action='load',**ref(entry)))['project'],project())

    def test_more_than_history_retention_and_page_boundaries(self):
        current=self.create()
        for i in range(63):
            current=self.notes.run(dict(action='rename',title=f'X {i}',**ref(current)))['note']
        old=self.notes.run(dict(action='versions',id=current['id'],offset=60))
        self.assertEqual(old['count'],64)
        self.assertEqual([e['version'] for e in old['entries']],[4,3,2,1])

    def test_isolated_app_endpoint_and_strict_content_type(self):
        async def run():
            backend=load_backend()
            configure_backend(backend, self.data, SOURCE, self_test=True)
            app=backend.make_app()
            async def post(payload,status=200,ctype='application/json'):
                req=make_mocked_request('POST','/api/document/notes',headers={'Host':'127.0.0.1','Content-Type':ctype},app=app)
                async def body():return payload
                req.json=body
                response=await app._handle(req)
                self.assertEqual(response.status,status,response.body)
                return json.loads(response.body)
            value=dict(action='save',title='Проект',project=project())
            self.assertFalse((await post(value,400,'text/plain'))['success'])
            first=(await post(value))['note']
            self.assertEqual((await post(dict(action='load',**ref(first))))['project'],value['project'])
            self.assertEqual((await post(dict(action='list')))['count'],1)
            self.assertEqual((await post(dict(action='save',**ref(first),project=project(doc='bad'),title='X'),409))['code'],'identity')
        asyncio.run(run())


if __name__ == '__main__':
    unittest.main()
