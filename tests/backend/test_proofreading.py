"""Local dictionary checks. All native calls run behind the child-process boundary."""
from _app_paths import SOURCE
import asyncio
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient,TestServer
import proofreading as p


class WorkerTests(unittest.TestCase):
    def test_allowed_word_data_only(self):
        for value in (None, 'hello', [], {'language': 'en-US'}, {'language': 'en_US', 'words': ['example']},
                      {'language': 'ru-RU', 'words': ['повтор','повтор']},
                      {'language': 'en-US', 'words': ['c:/s']},
                      {'language': 'en-US', 'words': ['two words']},
                      {'language': 'en-US', 'words': ['a\0b']},
                      {'language': 'en-US', 'words': ['a'*73]},
                      {'language': 'en-US', 'words': ['a'], 'add': True}):
            with self.assertRaises(ValueError):
                p.validate(value)
        words=['Привет','l’avion','Núñez','по-русски','día','cafe\u0301','День']
        self.assertEqual(p.validate({'language':'ru-RU','words':words})['words'],words)

    @unittest.skipUnless(sys.platform=='win32','Windows-only spell provider')
    def test_system_dictionaries_read_only(self):
        tags=p.run({}).get('languages',[])
        if not tags:
            self.skipTest('No available Windows spell checking dictionaries')
        self.assertEqual(p.run({'language':'zz-YY','words':['Hi']})['reason'],'language')
        for tag,misspelling,correct in [('ru-RU','Приввет','Привет'),('en-US','mistakke','mistake')]:
            if tag in tags:
                with self.subTest(tag=tag):
                    reply=p.run({'language':tag,'words':[correct,misspelling]})
                    self.assertEqual(reply['checked'],2)
                    self.assertEqual(len(reply['issues']),1)
                    self.assertEqual(reply['issues'][0]['index'],1)
                    self.assertIn(correct,reply['issues'][0]['suggestions'])

    @unittest.skipUnless(sys.platform=='win32','Windows-only pipe transport')
    def test_windowed_worker_does_not_need_console(self):
        # The desktop entry-point worker must run before any GUI or COM port initialization.
        command=[sys.executable,'-B',str((SOURCE / 'desktop_launcher.py')),'--proofread-worker']
        run=subprocess.run(command,input=b'{}',capture_output=True,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW)
        if run.returncode and not p.run({}).get('languages'):
            self.skipTest('Windows dictionaries unavailable')
        self.assertEqual(run.returncode,0,run.stderr[:200])
        self.assertIn('languages',json.loads(run.stdout))
        self.assertNotIn('Traceback',run.stderr.decode('utf-8',errors='ignore'))

    @unittest.skipUnless(sys.platform=='win32','Windows-only child transport')
    def test_timeouts_fallback_and_no_word_in_command_line(self):
        with patch.object(p.subprocess,'run',side_effect=subprocess.TimeoutExpired('worker',1)) as proc:
            reply=p.run({'language':'en-US','words':['privateword']})
            self.assertEqual(reply['reason'],'unavailable')
            self.assertNotIn('privateword',str(proc.call_args.args))
            self.assertFalse(proc.call_args.kwargs.get('shell',False))
            self.assertIn(b'privateword',proc.call_args.kwargs['input'])


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app=web.Application()
        p.install(app)
        self.client=TestClient(TestServer(app))
        await self.client.start_server()
        self.path='/api/proofreading'

    async def asyncTearDown(self):
        await self.client.close()

    async def test_protocol(self):
        with patch.object(p,'run',return_value={'languages':['en-US']}) as run:
            page=await self.client.get(self.path)
            self.assertEqual(await page.json(),{'success':True,'languages':['en-US']})
            self.assertEqual(page.headers.get('Cache-Control'),'no-store')
            self.assertEqual(run.call_args.args,({},))
            run.reset_mock()
            for data in ({}, {'language':'en-US','words':['$x$']}, {'settings':{'add':'hello'}}):
                reply=await self.client.post(self.path,json=data)
                self.assertEqual(reply.status,400)
            self.assertFalse(run.called)
            reply=await self.client.post(self.path,data=b'{"language":"en-US","words":["word"]}')
            self.assertEqual(reply.status,400)
            self.assertFalse(run.called)
            run.return_value={'checked':1,'issues':[]}
            reply=await self.client.post(self.path,json={'language':'en-US','words':['word']})
            self.assertEqual((await reply.json())['checked'],1)
            self.assertTrue(run.called)

    async def test_reject_concurrent_run(self):
        started=asyncio.Event()
        resume=asyncio.Event()
        async def hold(*args):
            started.set()
            await resume.wait()
            return {'languages':[]}
        with patch.object(p.asyncio,'to_thread',hold):
            first=asyncio.create_task(self.client.get(self.path))
            await asyncio.wait_for(started.wait(),timeout=3)
            try:
                reply=await self.client.get(self.path)
                self.assertEqual(reply.status,409)
            finally:
                resume.set()
            self.assertTrue((await (await first).json())['success'])


if __name__=='__main__':
    unittest.main()
