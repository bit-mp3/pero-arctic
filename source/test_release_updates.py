"""Network-free tests of the Windows release notification service."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
import release_updates as u


def metadata(number='1.1'):
    return {'tag_name': 'v' + number, 'draft': False, 'prerelease': False,
            'html_url': f'{u.RELEASES}/tag/v{number}',
            'body': '## Что нового\n\n- Выбор языка\n- [Схема](https://example.invalid)\n## Установка\n- EXE',
            'assets': [dict(name=name, state='uploaded', size=size, browser_download_url=u.download_url(number, name))
                       for name, size in [(u.SETUP, 80896), (u.PACKAGE, 74448880)]]}


class Checks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        self.path = self.data / 'updates.json'
        self.clock = 1740000000
        self.printing = False
        self.fetch = Mock(return_value=(u.parse_release(metadata()), '"hash"'))
        self.open_url = Mock()
        self.s = self.start()

    def start(self, current='1.0', **kw):
        return u.UpdateService(self.path, current, busy=lambda: self.printing, open_url=self.open_url,
                               fetch=self.fetch, now=lambda: self.clock, **kw)

    def test_numeric_version_order_and_resource(self):
        root = Path(__file__).resolve().parents[1]
        num = u.file_version(root/'version_info.txt')
        info = (root/'version_info.txt').read_text('utf-8')
        numeric = ','.join(map(str, u.version(num)))
        for key in ('filevers', 'prodvers'):
            self.assertIn(f'{key}=({numeric})', info)
        self.assertIn(f"StringStruct('ProductVersion', '{num}')", info)
        for script in ('installer/build.ps1', 'installer/tests/check.ps1'):
            self.assertIn(f"$Version = '{num}'", (root/script).read_text('utf-8'))
        for value in (None, '', '2', '1.', '.1', '01.0', '1.00', '2.0.01', 'v1.0', '1.0rc', '1.0.0.0',
                      '1.65535', '1.8.76.113', '1.0/other', '1.0\n', '1.０', '1.0.99999'):
            with self.assertRaises(ValueError):
                u.version(value)
        self.assertEqual(u.version('1.0'), (1, 0, 0, 0))
        self.assertEqual(u.version('1.0.0'), u.version('1.0'))
        self.assertGreater(u.version('1.0.1'), u.version('1.0'))
        self.assertGreater(u.version('1.10'), u.version('1.9.9'))
        self.assertGreater(u.version('2.0'), u.version('1.10'))
        for current in ('1.1', '1.1.0', '1.1.1', '2.0'):
            self.assertIsNone(self.start(current).request('manual')['latest'])

    def test_first_public_release_and_patch(self):
        for name in (u.SETUP, u.PACKAGE):
            self.assertEqual(u.download_url('1.0', name), f'{u.RELEASES}/download/v1.0/{name}')
        self.fetch.return_value = u.parse_release(metadata('1.0')), '"first"'
        self.assertIsNone(self.start('1.0').request('manual')['latest'])
        self.assertTrue(self.start('0.9').request('manual')['notify'])
        self.fetch.return_value = u.parse_release(metadata('1.0.1')), '"patch"'
        self.assertTrue(self.start('1.0').request('manual')['notify'])
        self.assertIsNone(self.start('1.0.1').request('state')['latest'])

    def test_legacy_cache_never_offers_retired_releases(self):
        for number in ('1.8.76.111', '1.8.76.112', '1.8.76.113'):
            cached = dict(u.parse_release(metadata()), version=number)
            self.path.write_text(json.dumps(dict(release=cached, etag='"old"', checked=self.clock, enabled=False)))
            client = self.start('1.0')
            self.assertFalse(client.request('state')['enabled'])
            self.assertIsNone(client.request('state')['latest'])
            self.assertEqual(client.request('download', number)['error'], 'changed')
            self.open_url.assert_not_called()
            self.fetch.reset_mock()
            client.request('enable')
            self.assertEqual(client.request('auto')['latest']['version'], '1.1')
            self.fetch.assert_called_once_with('')

    def test_release_is_complete_stable_and_uses_fixed_repository(self):
        self.assertEqual(u.parse_release(metadata())['notes'], ['Выбор языка', 'Схема'])
        for changes in ({'draft': True}, {'prerelease': True}, {'draft': None}, {'assets': []},
                        {'tag_name': 'v1.2'}, {'html_url':'https://example.invalid/'},
                        {'assets': metadata()['assets'][:1]}, {'assets':metadata()['assets']*2}):
            with self.assertRaises(ValueError):
                u.parse_release({**metadata(), **changes})
        for item in ({'name': 'alternative'}, {'state': 'processing'}, {'size': True}, {'size':0},
                     {'browser_download_url':'https://example.invalid/Pero-Arctic-Setup.exe'}):
            m = metadata()
            m['assets'][0].update(item)
            with self.assertRaises(ValueError):
                u.parse_release(m)

    def test_wire_limits_no_redirects_no_cookies_no_tokens(self):
        with patch.object(u.http.client, 'HTTPSConnection') as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.getheader.return_value = 'W/"v1"'
            response.read.return_value = json.dumps(metadata()).encode()
            latest, tag = u.fetch_release('unsafe\r\nheader')
            self.assertEqual(latest['version'], '1.1')
            self.assertEqual(tag, 'W/"v1"')
            conn.assert_called_once_with('api.github.com', timeout=7)
            request = conn.return_value.request.call_args
            self.assertEqual(request.args, ('GET', '/repos/bit-mp3/pero-arctic/releases/latest'))
            self.assertEqual(set(request.kwargs['headers']), {'Accept', 'User-Agent', 'X-GitHub-Api-Version'})
            response.status = 304
            self.assertEqual(u.fetch_release(tag), (None, tag))
            self.assertEqual(conn.return_value.request.call_args.kwargs['headers']['If-None-Match'], tag)
            for status in (301, 302, 307, 308, 404, 500):
                response.status = status
                with self.assertRaises(OSError):
                    u.fetch_release('')
            for status in (403, 429):
                response.status = status
                with self.assertRaises(u.RateLimit):
                    u.fetch_release('')
            response.status = 200
            for raw in (b'{', b' ' * (u.MAX_RESPONSE+1)):
                response.read.return_value = raw
                with self.assertRaises(ValueError):
                    u.fetch_release('')
            conn.return_value.close.assert_called()

    def test_auto_manual_and_304_across_launches(self):
        self.assertTrue(self.s.request('auto')['notify'])
        self.fetch.assert_called_once_with('')
        self.assertTrue(self.start().request('auto')['notify'])
        self.assertEqual(self.fetch.call_count, 1)
        self.fetch.return_value = (None, '"hash"')
        self.clock += 30
        self.assertTrue(self.s.request('manual')['notify'])
        self.fetch.assert_called_with('"hash"')
        self.assertEqual(self.s.request('manual')['error'], 'wait')
        self.assertEqual(self.fetch.call_count, 2)
        self.clock += u.CHECK_INTERVAL
        self.assertTrue(self.s.request('auto')['notify'])
        self.assertEqual(self.fetch.call_count, 3)
        self.open_url.assert_not_called()

    def test_remind_tomorrow_skip_and_subsequent_release(self):
        number = self.s.request('auto')['latest']['version']
        self.assertTrue(self.s.request('later', number)['suppressed'])
        self.clock += u.DAY - 1
        self.assertFalse(self.start().request('auto')['notify'])
        self.clock += 2
        self.assertTrue(self.start().request('auto')['notify'])
        self.assertFalse(self.s.request('skip', number)['notify'])
        self.clock += u.DAY*2
        self.assertFalse(self.start().request('auto')['notify'])
        self.assertEqual(self.start().request('manual')['latest']['version'], number)
        self.fetch.return_value = u.parse_release(metadata('1.2')), '"next"'
        self.assertTrue(self.start().request('manual')['notify'])

    def test_explicit_download_and_no_arbitrary_links(self):
        self.assertTrue(self.s.request('auto')['notify'])
        for value in (None, '../alternative', '1.0', 'https://example.invalid'):
            self.assertEqual(self.s.request('download',value)['error'],'changed')
        self.open_url.assert_not_called()
        self.s.request('details', '1.1')
        self.open_url.assert_called_once_with(u.RELEASES + '/tag/v1.1')
        result = self.s.request('download','1.1')
        self.open_url.assert_called_with(u.RELEASES + '/download/v1.1/Pero-Arctic-Setup.exe')
        self.assertTrue(result['opened'])
        self.assertFalse(result['notify'])
        self.open_url.side_effect = OSError()
        self.assertEqual(self.s.request('details', '1.1')['error'], 'browser')

    def test_offline_and_disabled(self):
        self.s.request('disable')
        self.assertFalse(self.start().request('auto')['enabled'])
        self.fetch.assert_not_called()
        self.fetch.side_effect = TimeoutError()
        self.assertEqual(self.s.request('manual')['error'], 'offline')
        self.s.request('enable')
        self.s.request('auto')
        self.assertEqual(self.fetch.call_count, 1)
        self.fetch.side_effect = u.RateLimit()
        self.clock += 901
        self.assertEqual(self.s.request('auto')['error'],'limit')
        self.assertEqual(self.start().request('manual')['error'],'limit')
        self.assertEqual(self.fetch.call_count, 2)
        self.clock += u.CHECK_INTERVAL
        self.fetch.side_effect = None
        self.assertTrue(self.s.request('auto')['notify'])

    def test_self_test_and_printing_never_check_or_open(self):
        self.assertEqual(self.start(self_test=True).request('auto')['error'], 'busy')
        self.printing = True
        self.assertEqual(self.s.request('manual')['error'], 'busy')
        self.fetch.assert_not_called()
        self.printing = False
        self.s.request('auto')
        self.printing = True
        self.assertFalse(self.s.request('state')['notify'])
        self.assertEqual(self.s.request('download', '1.1')['error'], 'busy')
        self.open_url.assert_not_called()

    def test_race_no_duplicate_requests_or_popups(self):
        waiting, done = threading.Event(), threading.Event()
        def slow(_):
            waiting.set()
            done.wait(5)
            return self.fetch.return_value
        self.fetch.side_effect = slow
        result = []
        worker = threading.Thread(target=lambda:result.append(self.s.request('auto')))
        worker.start()
        self.assertTrue(waiting.wait(3))
        self.assertTrue(self.s.request('manual')['checking'])
        self.printing = True
        self.s.request('disable')
        done.set()
        worker.join(5)
        self.assertFalse(result[0]['notify'])
        self.assertFalse(self.start().request('state')['enabled'])
        self.fetch.assert_called_once()
        self.open_url.assert_not_called()

    def test_invalid_cached_release_ignored(self):
        self.path.write_text('{"release":{"version":"../bad"},"etag":"bad"}')
        self.assertIsNone(self.start().request('state')['latest'])
        self.path.write_bytes(b'\xff')
        self.assertTrue(self.start().request('state')['enabled'])
        with patch.object(u,'write_settings', side_effect=OSError()):
            self.assertEqual(self.s.request('disable')['error'], 'storage')

    def test_bilingual_notes_survive_cache_and_ignore_other_sections(self):
        body = "## What's new\r\n- English\r\n## Что нового\r\n- Русский\r\n## Notes\r\n- Other"
        release = u.parse_release({**metadata(), 'body':body})
        self.assertEqual(release['notes'], ['Русский'])
        self.assertEqual(release['notes_en'], ['English'])
        self.fetch.return_value = (release, '"bilingual"')
        self.start().request('manual')
        self.assertEqual(self.start().request('state')['latest']['notes_en'], ['English'])
        self.assertEqual(u.release_notes(metadata()['body'], 'en'), [])

    def test_native_origin_and_alphabet_between_ports(self):
        window = Mock()
        backend = SimpleNamespace(serial_engine=SimpleNamespace(is_streaming=False, is_paused=False),
                                  job_session=SimpleNamespace(phase='idle'))
        for port in (12044, 31580):
            origin = f'http://127.0.0.1:{port}'
            with patch.object(u.os,'startfile',create=True):
                u.install(window,origin,backend,self.data,Path(__file__).parent,self_test=True)
            updates, alphabet, interface = window.expose.call_args.args
            window.get_current_url.return_value = 'https://example.invalid/'
            self.assertEqual(updates('state')['error'], 'invalid')
            self.assertIsNone(alphabet('uk'))
            self.assertIsNone(interface('en'))
            window.get_current_url.return_value = origin + '/'
            self.assertIn('current', updates('state'))
            if port == 12044:
                self.assertEqual(alphabet('tr'), 'tr')
                self.assertEqual(interface(), 'ru')
                self.assertEqual(interface('en'), 'en')
                self.assertIsNone(interface('tr'))
                self.assertIsNone(interface('../en'))
                self.assertIsNone(interface([]))
                self.assertIsNone(alphabet('../bad'))
            else:
                self.assertEqual(alphabet(), 'tr')
                self.assertEqual(interface(), 'en')
                self.assertEqual(interface('ru'), 'ru')
                self.assertEqual(alphabet(), 'tr')
                (self.data / 'ui-language.json').write_text('invalid')
                self.assertEqual(interface(), 'ru')


if __name__ == '__main__':
    unittest.main()
