"""Regression checks that need neither a user profile nor a serial connection."""
import _app_paths  # Make source modules available to standalone runs.
import asyncio
import io
import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp.test_utils import make_mocked_request

import app
from desktop_launcher import configure_backend
from font_engine import FontEngine
from user_backup import build_backup


class ProfileTests(unittest.TestCase):
    def test_import_never_writes_to_the_installation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fonts, user = root/'fonts', root/'user'
            with patch('font_engine.os.makedirs', side_effect=PermissionError):
                engine = FontEngine(str(fonts), str(user))
            self.assertFalse(fonts.exists() or user.exists())
            engine.save_user_font({'id': 'demo', 'glyphs': {}})
            self.assertIn('demo', engine.fonts)
            (user/'demo.json').rename(root/'moved.json')
            engine.load_all_fonts()
            self.assertNotIn('demo', engine.fonts)

    def test_backup_covers_drafts_but_not_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = ['text-editor-draft.json']
            for name in files:
                (root/name).write_text('{"text":"paper","api_key":"omit"}')
            with zipfile.ZipFile(io.BytesIO(build_backup(root, root/'user_fonts'))) as archive:
                for name in files:
                    self.assertIn(name, archive.namelist())
                    self.assertEqual(json.loads(archive.read(name)), {'text': 'paper'})

    def test_no_docx_expansion_before_checks(self):
        invalid = io.BytesIO()
        with zipfile.ZipFile(invalid, 'w', compression=zipfile.ZIP_DEFLATED) as doc:
            doc.writestr('word/document.xml', b'<root/>')
        with patch.object(app, 'MAX_DOCX_XML', 4, create=True):
            with self.assertRaises(ValueError):
                app.extract_docx(invalid.getvalue())


class LocalServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        configure_backend(app, Path(folder.name), Path(app.BASE_DIR), self_test=True)
        self.api = app.make_app()
        self.api.freeze()

    async def test_local_api_and_websocket_accept_only_the_local_origin(self):
        for path, headers in [
                ('/api/status', {'Host': 'example.org'}),
                ('/ws', {'Host': '127.0.0.1:8894', 'Origin': 'https://example.org'}),
                ('/api/status', {'Host': 'localhost', 'Origin': 'null'}),
                ('/api/status', {'Host': 'localhost:8894', 'Origin': 'http://localhost:8895'}),
                ('/api/status', {'Host': 'localhost', 'Sec-Fetch-Site': 'cross-site'}),
                ('/api/status', {'Host': '127.0.0.1', 'Sec-Fetch-Site': 'same-site'})]:
            with self.subTest(path=path, headers=headers):
                request = make_mocked_request('GET', path, headers=headers, app=self.api)
                response = await self.api._handle(request)
                self.assertEqual(response.status, 403)
        for host in ['localhost', '127.0.0.1:8894', '[::1]:8894']:
            request = make_mocked_request('GET', '/api/status',
                                          headers={'Host':host, 'Origin':'http://' + host}, app=self.api)
            self.assertEqual((await self.api._handle(request)).status, 200)

    async def test_layout_does_not_hold_the_control_loop(self):
        async def payload():
            return {'text': {'content': 'Sample', 'font_id': 'default'}, 'view_only': True}

        original = app.calculate_print_job
        entered = asyncio.Event()
        loop = asyncio.get_running_loop()

        def delayed(*args, **kwargs):
            loop.call_soon_threadsafe(entered.set)
            time.sleep(.25)
            return original(*args, **kwargs)

        with patch.object(app, 'calculate_print_job', side_effect=delayed):
            compile_task = asyncio.create_task(app.api_compile_document(SimpleNamespace(json=payload)))
            await asyncio.wait_for(entered.wait(), 3)
            ongoing = not compile_task.done()
            reply = await compile_task
            self.assertEqual(reply.status, 200)
            self.assertTrue(ongoing, 'The control loop was blocked for the entire compile')


if __name__ == '__main__':
    unittest.main()
