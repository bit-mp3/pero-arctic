import _app_paths  # Make source modules available to standalone runs.
import gzip
import io
import json
import math
from pathlib import Path
import tempfile
import unittest
import zipfile
from types import SimpleNamespace
from aiohttp import web

from work_templates import Store, validate_format
from user_backup import build_backup, register_routes


class FormattingTests(unittest.TestCase):
    def test_whitelist(self):
        result = validate_format({'text': 'private', 'fontId': 'other', 'images': [{}],
            'feed_rate': 999, 'fontSize': 10, 'gridSettings': {'secret': 'no'},
            'realism': {'paragraph_indent': 12, 'paragraph_styles': [{'text': 'no'}], 'api_key': 'no'}})
        self.assertEqual(result['fontSize'], 10)
        self.assertEqual(result['realism']['paragraph_indent'], 12)
        for key in ('text', 'fontId', 'images', 'feed_rate'):
            self.assertNotIn(key, result)
        self.assertNotIn('secret', result['gridSettings'])
        self.assertNotIn('paragraph_styles', result['realism'])

    def test_invalid_numbers_and_geometry(self):
        for data in ({'fontSize': math.nan}, {'fontSize': True}, {'pageWidth': 100, 'marginLeft': 100}):
            with self.assertRaises(ValueError):
                validate_format(data)

    def test_persistence_and_duplicate_preserves_file(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / 'templates.json')
            first = store.change({'action': 'save', 'name': 'Конспект', 'format': {}})
            self.assertEqual(Store(store.path).list(), first['templates'])
            before = store.path.read_bytes()
            with self.assertRaises(ValueError):
                store.change({'action': 'save', 'name': 'КОНСПЕКТ', 'format': {}})
            self.assertEqual(before, store.path.read_bytes())
            store.change({'action': 'delete', 'id': first['id']})
            self.assertEqual(store.list(), [])


class BackupTests(unittest.TestCase):
    def test_manifest_content_secrets_and_boundaries(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fonts = root / 'user_fonts'; fonts.mkdir()
            (fonts / 'hand.json').write_text('{"glyphs": {}}')
            (fonts / 'program.exe').write_bytes(b'MZ')
            (fonts / 'debug.json').write_text('{"text":"log"}')
            (fonts / 'api-key.json').write_text('{"value":"secret"}')
            (root / 'appearance.json').write_text('{"accent":"blue","api_key":"SECRET","nested":{"password":"SECRET","valid":1}}')
            (root / 'autosave_project.json').write_text('{"text":"Document","fontId":"hand"}')
            (root / 'prepared_jobs.json').write_text('{"jobs": [{"gcode_full": ["G1 X1"]}]}')
            history = root / 'document-history'; history.mkdir()
            (history / 'sample.json.gz').write_bytes(gzip.compress(b'{"text":"history","token":"SECRET"}'))
            (root / 'credentials.json').write_text('{"password":"SECRET"}')
            with zipfile.ZipFile(io.BytesIO(build_backup(root, fonts))) as archive:
                names = archive.namelist()
                self.assertIn('prepared_jobs.json', names)
                self.assertIn('user_fonts/hand.json', names)
                self.assertNotIn('credentials.json', names)
                self.assertNotIn('user_fonts/program.exe', names)
                self.assertNotIn('user_fonts/debug.json', names)
                self.assertNotIn('user_fonts/api-key.json', names)
                self.assertNotIn(b'SECRET', archive.read('appearance.json'))
                self.assertNotIn(b'SECRET', gzip.decompress(archive.read('document-history/sample.json.gz')))
                self.assertEqual(json.loads(archive.read('autosave_project.json'))['text'], 'Document')
                manifest = json.loads(archive.read('manifest.json'))
                self.assertFalse(manifest['restore_supported'])
                self.assertEqual(set(names) - {'manifest.json', 'README.txt'}, {row['path'] for row in manifest['files']})
                self.assertTrue(all(len(row['sha256']) == 64 for row in manifest['files']))


class BackupRouteTests(unittest.TestCase):
    def test_arbitrary_path_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            app = web.Application()
            register_routes(app, folder, Path(folder) / 'fonts')
            handler = next(route.handler for route in app.router.routes() if route.method == 'GET')
            # Query validation must finish synchronously before any filesystem await.
            pending = handler(SimpleNamespace(query={'path': 'C:/'}))
            with self.assertRaises(StopIteration) as result:
                pending.send(None)
            self.assertEqual(result.exception.value.status, 400)


if __name__ == '__main__':
    unittest.main()
