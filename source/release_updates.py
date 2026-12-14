"""Read public release metadata, never download or run code in the background."""
import http.client
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from urllib.parse import urlsplit


REPO = 'bit-mp3/pero-arctic'
HOST = 'api.github.com'
ENDPOINT = f'/repos/{REPO}/releases/latest'
RELEASES = f'https://github.com/{REPO}/releases'
SETUP, PACKAGE = 'Pero-Arctic-Setup.exe', 'Pero-Arctic-Windows-x64.zip'
# Public tags are vMAJOR.MINOR or vMAJOR.MINOR.PATCH. Retired four-part
# preview releases must not reappear as available updates from the old cache.
VERSION = re.compile(r'(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){1,2}')
MAX_RESPONSE = 512 * 1024
CHECK_INTERVAL = 3600
DAY = 86400


def version(value):
    if not isinstance(value, str) or not VERSION.fullmatch(value):
        raise ValueError('Invalid version')
    parts = tuple(map(int, value.split('.')))
    if max(parts) > 65534:
        raise ValueError('Version out of range')
    return parts + (0,) * (4 - len(parts))


def file_version(path):
    # This file is also the source of the Windows FileVersion resource.
    info = path.read_text(encoding='utf-8-sig')
    match = re.search(r"""StringStruct\(['"]FileVersion['"],\s*['"]([0-9.]+)['"]\)""", info)
    if not match:
        raise ValueError('Missing version')
    version(match[1])
    return match[1]


def download_url(number, filename):
    version(number)
    if filename not in (SETUP, PACKAGE):
        raise ValueError('Unknown asset')
    return f'{RELEASES}/download/v{number}/{filename}'


def release_notes(body, language='ru'):
    """Keep short list items as plain text, never expose release-supplied navigation."""
    if not isinstance(body, str):
        return []
    russian = r'(?im)^##[ \t]+(?:что нового|изменения)[ \t]*\r?$'
    english = r"(?im)^##[ \t]+what['’]s new[ \t]*\r?$"
    section = re.search(english if language == 'en' else russian, body)
    if not section and language == 'en':
        return []
    section = section or re.search(english, body)
    highlights = body[section.end():] if section else body
    result = []
    for line in highlights.splitlines():
        if line.startswith('#') and (section or result):
            break
        if not re.match(r'^[-*] ', line):
            continue
        line = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', line[2:])
        line = re.sub(r'[*\x60<>\x00-\x1f\u202a-\u202e\u2066-\u2069]', '', line)
        line = ' '.join(line.split())
        if line and '://' not in line:
            result.append(line if len(line) <= 165 else line[:162].rstrip() + '...')
        if len(result) == 4:
            break
    return result


def parse_release(data):
    if not isinstance(data, dict) or data.get('draft') is not False or data.get('prerelease') is not False:
        raise ValueError('Not a stable release')
    tag = data.get('tag_name')
    if not isinstance(tag, str) or not tag.startswith('v'):
        raise ValueError('Invalid tag')
    number = tag[1:]
    version(number)
    if data.get('html_url') != f'{RELEASES}/tag/{tag}':
        raise ValueError('Unexpected release URL')
    assets = data.get('assets')
    if not isinstance(assets, list):
        raise ValueError('No assets')
    sizes = {}
    for filename in (SETUP, PACKAGE):
        found = [a for a in assets if isinstance(a, dict) and a.get('name') == filename]
        if len(found) != 1 or found[0].get('state') != 'uploaded':
            raise ValueError('Incomplete release')
        asset = found[0]
        if asset.get('browser_download_url') != download_url(number, filename):
            raise ValueError('Unexpected repository or tag')
        size = asset.get('size')
        if type(size) is not int or not 0 < size <= 2**31:
            raise ValueError('Bad asset size')
        sizes[filename] = size
    return {'version': number, 'notes': release_notes(data.get('body')),
            'notes_en': release_notes(data.get('body'), 'en'),
            'setup': sizes[SETUP], 'package': sizes[PACKAGE]}


def valid_etag(value):
    return value if isinstance(value, str) and re.fullmatch(r'(?:W/)?"[a-zA-Z0-9._:-]{1,128}"', value) else ''


class RateLimit(Exception):
    pass


def fetch_release(etag):
    # No redirects or credentials. No document, device details or user identifier.
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'Pero-Arctic-Updates',
               'X-GitHub-Api-Version': '2026-03-10'}
    if valid_etag(etag):
        headers['If-None-Match'] = etag
    conn = http.client.HTTPSConnection(HOST, timeout=7)
    try:
        conn.request('GET', ENDPOINT, headers=headers)
        response = conn.getresponse()
        if response.status == 304 and 'If-None-Match' in headers:
            return None, etag
        if response.status in (403, 429):
            raise RateLimit()
        if response.status != 200:
            raise OSError('Release lookup failed')
        raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError('Oversized release')
        return parse_release(json.loads(raw.decode('utf-8'))), valid_etag(response.getheader('ETag'))
    finally:
        conn.close()


def read_settings(path):
    try:
        with path.open('rb') as handle:
            state = json.loads(handle.read(32769).decode('utf-8'))
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(state, dict):
        return {}
    result = {key: value for key, value in state.items()
              if key in ('checked', 'retry', 'later_until', 'rate_limit') and type(value) is int
              and 0 <= value <= time.time() + DAY}
    result['enabled'] = state.get('enabled') is not False
    if isinstance(state.get('dismissed'), str):
        result['dismissed'] = state['dismissed'][:24]
    latest = state.get('release')
    if isinstance(latest, dict):
        try:
            version(latest.get('version'))
            if (isinstance(latest.get('notes'), list) and len(latest['notes']) <= 4
                and all(isinstance(s, str) and len(s) <= 165 for s in latest['notes'])
                and all(type(latest.get(k)) is int and 0 < latest[k] <= 2**31 for k in ('setup', 'package'))):
                result['release'] = {key: latest[key] for key in ('version', 'setup', 'package', 'notes')}
                en = latest.get('notes_en')
                if isinstance(en, list) and len(en) <= 4 and all(isinstance(s, str) and len(s) <= 165 for s in en):
                    result['release']['notes_en'] = en
                result['etag'] = valid_etag(state.get('etag'))
        except ValueError:
            pass
    return result


def write_settings(path, state):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(state, handle, ensure_ascii=False)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class UpdateService:
    """Called on WebView bridge workers, independent of the plotter event loop."""
    def __init__(self, path, current, *, busy, open_url, self_test=False, personal=False,
                 fetch=fetch_release, now=time.time):
        version(current)
        self.current, self.path, self.data = current, path, read_settings(path)
        self.open_url, self.busy, self.fetch, self.now = open_url, busy, fetch, now
        self.self_test, self.personal = self_test, personal
        self.guard = threading.RLock()
        self.pending = False
        self.last_manual = None

    def _snapshot(self, error=''):
        state = self.data
        enabled = state.get('enabled', True)
        latest = state.get('release')
        if latest and version(latest['version']) <= version(self.current):
            latest = None
        now = int(self.now())
        suppressed = bool(latest and latest['version'] == state.get('dismissed')
                          and (not state.get('later_until') or state['later_until'] > now))
        return dict(current=self.current, enabled=enabled, latest=latest,
                    checked=state.get('checked', 0), checking=self.pending, error=error,
                    personal=self.personal, suppressed=suppressed,
                    notify=bool(enabled and latest and not suppressed and not self.busy() and not error
                                and not self.pending and not self.self_test))

    def _save(self):
        try:
            write_settings(self.path, self.data)
            return self._snapshot()
        except OSError:
            return self._snapshot('storage')

    def request(self, action, selected=None):
        with self.guard:
            if action == 'state':
                return self._snapshot()
            if action in ('enable', 'disable'):
                self.data['enabled'] = action == 'enable'
                return self._save()
            now = int(self.now())
            if action in ('later', 'skip', 'download', 'details'):
                latest = self._snapshot()['latest']
                if not latest or selected != latest['version']:
                    return self._snapshot('changed')
                if action in ('later', 'skip'):
                    self.data.update(dismissed=selected, later_until=now + DAY if action == 'later' else 0)
                    return self._save()
                if self.self_test or self.busy():
                    return self._snapshot('busy')
                url = download_url(selected, SETUP) if action == 'download' else f'{RELEASES}/tag/v{selected}'
                try:
                    self.open_url(url)
                except OSError:
                    return self._snapshot('browser')
                if action == 'download':
                    self.data.update(dismissed=selected, later_until=now + DAY)
                    return dict(self._save(), opened=True)
                return self._snapshot()
            if action not in ('manual', 'auto'):
                return self._snapshot('invalid')
            if self.self_test or self.busy():
                return self._snapshot('busy')
            if self.pending:
                return self._snapshot()
            if self.data.get('rate_limit', 0) > now:
                return self._snapshot('limit')
            if action == 'auto':
                if not self.data.get('enabled', True) or self.data.get('retry', 0) > now:
                    return self._snapshot()
                if self.data.get('release') and 0 <= now - self.data.get('checked', 0) < CHECK_INTERVAL:
                    return self._snapshot()
            else:
                if self.last_manual is not None and 0 <= now - self.last_manual < 10:
                    return self._snapshot('wait')
                self.last_manual = now
            self.pending = True
            etag = self.data.get('etag', '')
        # A check may finish after the user chose to disable notifications or started printing.
        try:
            latest, etag = self.fetch(etag)
            if latest is None and not self.data.get('release'):
                raise ValueError('No cached release')
            error = ''
        except RateLimit:
            error = 'limit'
        except (ValueError, OSError, http.client.HTTPException, RecursionError):
            error = 'offline'
        except Exception:
            with self.guard:
                self.pending = False
            raise
        with self.guard:
            self.pending = False
            now = int(self.now())
            if not error:
                if latest:
                    self.data.update(release=latest, etag=valid_etag(etag))
                self.data.update(checked=now, retry=0, rate_limit=0)
            elif error == 'limit':
                self.data['rate_limit'] = now + CHECK_INTERVAL
            else:
                self.data['retry'] = now + 900
            result = self._save()
            if error:
                result.update(error=error, notify=False)
            return result


def read_interface_language(data, default=None):
    """Only trusted, fixed language codes can be used to initialize the native UI."""
    try:
        code = json.loads((data / 'ui-language.json').read_text(encoding='utf-8-sig')).get('code')
        if code in ('ru', 'en'):
            return code
    except (OSError, ValueError, AttributeError, RecursionError):
        pass
    if default in ('ru', 'en'):
        return default
    try:
        import ctypes
        return 'ru' if (ctypes.windll.kernel32.GetUserDefaultUILanguage() & 1023) == 25 else 'en'
    except (AttributeError, OSError):
        return 'ru'


def install(window, origin, backend, data, resources, *, self_test=False, personal=False):
    """Only the main local editor has the native bridge. Standalone HTML stays offline."""
    version_path = resources / 'version_info.txt'
    if not version_path.is_file() and resources.name == 'source':
        version_path = resources.parent / 'version_info.txt'
    current = file_version(version_path)

    def printing():
        serial = backend.serial_engine
        return bool(serial.is_streaming or serial.is_paused or getattr(serial, 'releasing', False)
                    or backend.job_session.phase == 'running')

    def permitted():
        url = urlsplit(window.get_current_url() or '')
        return (url.scheme + '://' + url.netloc == origin and url.path in ('', '/')
                and not url.query and not url.fragment)

    service = UpdateService(data / 'updates.json', current, busy=printing, open_url=os.startfile,
                            self_test=self_test, personal=personal)

    def app_updates(action, selected=None):
        if not permitted():
            return {'error':'invalid'}
        return service.request(action, selected)

    # WebView uses a different localhost port on each run. Its localStorage
    # cannot persist the language between two desktop launches.
    alphabet_path = data / 'alphabet.json'
    alphabet_lock = threading.Lock()

    def workshop_language(code=None):
        if not permitted():
            return None
        with alphabet_lock:
            try:
                if code is None:
                    code = json.loads(alphabet_path.read_text(encoding='utf-8')).get('code')
                elif isinstance(code, str) and re.fullmatch('[a-z]{2}', code):
                    write_settings(alphabet_path, {'code': code})
                else:
                    return None
            except (OSError, ValueError, AttributeError, RecursionError):
                return None
        return code if isinstance(code, str) and re.fullmatch('[a-z]{2}', code) else None

    def interface_language(code=None):
        if not permitted():
            return None
        with alphabet_lock:
            if code is None:
                return read_interface_language(data, 'ru' if self_test else None)
            if code not in ('ru', 'en'):
                return None
            try:
                write_settings(data / 'ui-language.json', {'code': code})
            except OSError:
                return None
        window.set_title(('Pero • Arctic' if code == 'en' else 'Перо • Arctic') + (' (Rust)' if personal else ''))
        return code

    window.expose(app_updates, workshop_language, interface_language)
