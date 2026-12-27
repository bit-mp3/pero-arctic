"""ESP3D 3.x shared/direct SD storage. No controller commands or file access."""
import asyncio
import ipaddress
import json
import re
import secrets
import time
import unicodedata
from dataclasses import dataclass

import aiohttp
from aiohttp import web

import print_preflight


MAX_REPLY = 256 * 1024
MAX_FILES = 1000
MAX_REQUEST = 2048
TTL = 120
PRIVATE = tuple(map(ipaddress.IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))
RESERVED = ('AUTO', 'BOOT', 'INIT', 'START', 'FIRM', 'UPDATE', 'CONF', 'ESP', 'RUN', 'MACRO', 'MAIN', 'FW')
LIST_PATH = '/sdfiles?action=list&path=/'
UPLOAD_PATH = '/sdfiles'
ERRORS = {
    'address': ('Введите частный IPv4 без порта и пути.', 'Enter a private IPv4 address without a port or path.'),
    'name': ('Выберите имя из 1-8 латинских букв и цифр. Начните с буквы. Служебные имена запрещены.',
             'Use 1-8 ASCII letters and digits, starting with a letter. System names are reserved.'),
    'request': ('Проверьте параметры запроса.', 'Check the request parameters.'),
    'disabled': ('На тестовом стенде связь с оборудованием отключена.', 'Hardware connections are disabled in test mode.'),
    'busy': ('Дождитесь окончания печати и других операций с плоттером.', 'Wait for printing and other device operations to finish.'),
    'auth': ('ESP3D требует авторизации. Эта версия Arctic не поддерживает вход на устройство.',
             'ESP3D requires authentication. This version of Arctic does not support device login.'),
    'offline': ('Карта не ответила. Проверьте адрес ESP3D и локальную сеть.', 'No response. Check the ESP3D address and local network.'),
    'card': ('Нет доступа к карте. Проверьте наличие карты и поддержку прямого или общего SD в ESP3D.',
             'Card unavailable. Check that the card is inserted and ESP3D supports direct or shared SD.'),
    'reply': ('Не удалось проверить весь список файлов на карте.', 'Could not verify the full directory listing.'),
    'large': ('В корневом каталоге слишком много файлов для проверки.', 'Too many items in the root directory to check.'),
    'changed': ('Содержимое карты изменилось. Обновите список.', 'The card contents changed. Refresh the list.'),
    'exists': ('Это имя или его короткий вариант уже заняты. Выберите другое имя.',
               'The name or its short alias is in use. Choose another name.'),
    'space': ('Недостаточно свободного места для записи.', 'Not enough free space for this file.'),
    'snapshot': ('Подготовьте непустой лист без компенсации перекоса и пропущенных символов. Лимит задания 4 МБ.',
                 'Prepare a non-empty page without skew compensation or missing glyphs. Job limit is 4 MB.'),
    'calibration': ('Сохранённое задание нельзя привязывать к калибровке текущего листа. Проверьте перекос, сетку и карту высот.',
                    'Stored jobs cannot depend on the current sheet calibration. Check skew, grid and surface settings.'),
    'invalid': ('Проверьте команды пера, границы хода, размер листа и точку нуля.',
                'Check pen commands, travel limits, sheet size and work zero.'),
    'expired': ('Подтверждение устарело. Заново прочитайте карту и подготовьте лист.',
                'Confirmation expired. Refresh the card and prepare the page again.'),
    'confirm': ('Подтвердите адрес, файл и свободную карту.', 'Confirm the device, file and exclusive access to an idle card.'),
    'uncertain': ('Запись не подтверждена. Файл мог сохраниться частично. Проверьте карту перед следующей попыткой.',
                  'Write unconfirmed. A partial file may exist. Check the card before trying again.'),
}


class Problem(Exception):
    def __init__(self, code, status=400):
        self.code, self.status = code, status
        super().__init__(code)


def address(raw):
    if not isinstance(raw, str) or not re.fullmatch(r'[0-9.]{7,15}', raw):
        raise Problem('address')
    try:
        ip = ipaddress.IPv4Address(raw)
    except ValueError:
        raise Problem('address') from None
    if str(ip) != raw or ip.packed[-1] in (0, 255) or not any(ip in block for block in PRIVATE):
        raise Problem('address')
    return raw


def filename(raw):
    if not isinstance(raw, str) or not re.fullmatch(r'[A-Z][A-Z0-9]{0,7}\.NC', raw):
        raise Problem('name')
    stem = raw[:-3]
    if stem.startswith(RESERVED) or re.fullmatch(r'(?:CON|AUX|NUL|PRN|COM[0-9]|LPT[0-9])', stem):
        raise Problem('name')
    return raw


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


def _json(raw, code):
    try:
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
        if isinstance(data, dict):
            return data
    except (ValueError, RecursionError):
        pass
    raise Problem(code)


def _size(label):
    """Report a conservative uncertainty interval for rounded ESP3D sizes."""
    if not isinstance(label, str):
        raise Problem('reply', 502)
    match = re.fullmatch(r'([0-9]{1,14})(?:\.([0-9]{1,4}))? *(B|BYTES?|KB|MB|GB|TB)', label.upper())
    if not match:
        raise Problem('reply', 502)
    integer, fraction, unit = match.groups()
    scale = 1024 ** {'KB': 1, 'MB': 2, 'GB': 3, 'TB': 4}.get(unit, 0)
    digits = fraction or ''
    value = int(integer + digits) * scale / (10 ** len(digits))
    precision = scale / (10 ** len(digits)) if scale > 1 else 0
    return max(0, value - precision), value + precision


def _entry(raw):
    if not isinstance(raw, str) or not 1 <= len(raw) <= 256:
        raise Problem('reply', 502)
    name = raw.removeprefix('/')
    if (not name.rstrip(' .') or '/' in name or '\\' in name
            or any(unicodedata.category(c) in ('Cc', 'Cf', 'Cs') for c in name)):
        raise Problem('reply', 502)
    return name


def _key(name):
    return unicodedata.normalize('NFKC', name).strip(' .').casefold()


def _possible_alias(name):
    # Native SD drivers can return the long name twice. Reject even a plausible
    # compact alias. The user-chosen 8.3 name cannot itself include a tilde.
    stem, _, ext = _key(name).rpartition('.')
    return re.sub('[^a-z0-9]', '', stem)[:8] + '.' + re.sub('[^a-z0-9]', '', ext)[:3]


@dataclass(frozen=True)
class Card:
    total: str
    used: str
    occupation: int
    files: tuple

    def summary(self):
        return dict(total=self.total, used=self.used, occupation=self.occupation,
                    files=[{'name': n, 'alias': alias, 'size': s} for n, alias, s in self.files])

    def check(self, name, size):
        if any(_key(name) in (_key(n), _key(alias), _possible_alias(n)) for n, alias, _ in self.files):
            raise Problem('exists', 409)
        if self.occupation >= 100 or _size(self.total)[0] - _size(self.used)[1] < size:
            raise Problem('space', 409)

    def verify(self, name, size):
        return any(_key(n) == _key(name) and s != '-1' and _size(s)[0] <= size <= _size(s)[1]
                   for n, _, s in self.files)


def card(data):
    if data.get('status') != 'ok':
        raise Problem('card', 502)
    files = data.get('files')
    if data.get('path') != '/' or not isinstance(files, list):
        raise Problem('reply', 502)
    if len(files) > MAX_FILES:
        raise Problem('large', 502)
    pct = str(data.get('occupation'))
    total, used = data.get('total'), data.get('used')
    if (not re.fullmatch(r'[0-9]{1,3}', pct) or int(pct) > 100 or _size(total)[0] <= 0
            or _size(used)[0] > _size(total)[1]):
        raise Problem('reply', 502)
    entries, seen = [], set()
    for item in files:
        if not isinstance(item, dict):
            raise Problem('reply', 502)
        n = _entry(item.get('name'))
        alias = _entry(item.get('shortname', n))
        s = item.get('size')
        if s != '-1':
            _size(s)
        keys = {_key(n), _key(alias)}
        if keys & seen:
            raise Problem('reply', 502)
        seen.update(keys)
        entries.append((n, alias, s))
    return Card(total, used, int(pct), tuple(sorted(entries)))


def multipart(name, payload):
    """Match the ESP3D SD form field order, preserving the literal leading slash."""
    name = filename(name)
    boundary = 'Arctic' + secrets.token_hex(18)
    prefix = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="path"\r\n\r\n/\r\n'
        f'--{boundary}\r\nContent-Disposition: form-data; name="/{name}S"\r\n\r\n{len(payload)}\r\n'
        f'--{boundary}\r\nContent-Disposition: form-data; name="myfiles"; filename="/{name}"\r\n'
        'Content-Type: application/octet-stream\r\n\r\n'
    ).encode('ascii')
    return {'Content-Type': 'multipart/form-data; boundary=' + boundary}, prefix + payload + f'\r\n--{boundary}--\r\n'.encode('ascii')


async def _exchange(host, *, job=None):
    """One HTTP request, one private IPv4, no DNS, proxy, cookies or redirects."""
    host = address(host)
    upload = job is not None
    method, path = ('POST', UPLOAD_PATH) if upload else ('GET', LIST_PATH)
    headers, body = multipart(job.name, job.payload) if upload else ({}, None)
    headers['Accept-Encoding'] = 'identity'
    headers['Cache-Control'] = 'no-store'
    timeout = aiohttp.ClientTimeout(total=45 if upload else 8, sock_connect=3, sock_read=15 if upload else 6)
    try:
        async with aiohttp.ClientSession(timeout=timeout, trust_env=False, cookie_jar=aiohttp.DummyCookieJar(),
                                         auto_decompress=False, connector=aiohttp.TCPConnector(force_close=True)) as session:
            async with session.request(method, f'http://{host}{path}', headers=headers, data=body,
                                       allow_redirects=False) as response:
                if response.status in (401, 403):
                    raise Problem('auth', 403)
                if response.status != 200 or response.headers.get('Content-Encoding', 'identity').lower() != 'identity':
                    raise Problem('card', 502)
                raw = bytearray()
                async for chunk in response.content.iter_chunked(8192):
                    if len(raw) + len(chunk) > MAX_REPLY:
                        raise Problem('large', 502)
                    raw.extend(chunk)
                result = _json(raw, 'reply')
                if result.get('status') != 'ok':
                    raise Problem('card', 502)
                return result
    except (aiohttp.ClientError, OSError, asyncio.TimeoutError):
        raise Problem('offline', 502) from None


@dataclass(frozen=True)
class Job:
    name: str
    payload: bytes
    page: int
    count: int
    strokes: int


def _build(backend, compile_id, name):
    """Only take immutable server-generated snapshots. Strip comments and metadata."""
    if not isinstance(compile_id, str) or not re.fullmatch(r'[0-9a-f]{32}', compile_id):
        raise Problem('snapshot')
    store = backend.prepared_jobs
    with store.store.lock:
        entry = store.cache.get(compile_id)
    if not entry or time.monotonic() - entry[0] >= 600:
        raise Problem('snapshot', 409)
    snapshot = entry[1]
    try:
        machine = snapshot['settings'].get('machine', {})
        lines = [text.partition(';')[0].strip() for text in snapshot['gcode_full']]
        lines = [text for text in lines if text]
        if (not snapshot['print_strokes'] or not any('X' in s or 'Y' in s for s in lines)
                or any(not re.fullmatch(r'[A-Z0-9 .-]+', line) for line in lines)):
            raise ValueError()
        up, down = float(machine.get('pen_up_z', 0)), float(machine.get('pen_down_z', 5))
        sheet = print_preflight.page_from_stats(snapshot['stats'])
        limits = print_preflight.export_context(backend.serial_engine)[1] or None
        print_preflight.inspect(lines, sheet, None, None, (up, down, machine.get('pen_speed'), limits, False))
        payload = ('\n'.join(lines) + '\n').encode('ascii')
        if not 0 < len(payload) <= 4 * 1024 * 1024:
            raise ValueError()
        return Job(name, payload, int(snapshot['current_page']), len(lines), len(snapshot['print_strokes']))
    except (AttributeError, ValueError, TypeError, KeyError, OverflowError):
        raise Problem('invalid') from None


def _fields(data, *fields):
    if set(data) != set(fields):
        raise Problem('request')


class Storage:
    """One view and one short-lived immutable proposal per Arctic process."""

    def __init__(self, backend):
        self.backend = backend
        self.view = self.pending = None

    def _idle(self):
        backend = self.backend
        if getattr(backend, 'disable_physical', False) or getattr(backend.serial_engine,'virtual',False):
            raise Problem('disabled', 403)
        if (backend.serial_engine.is_streaming or backend.serial_engine.releasing
                or backend.job_session.phase in ('running', 'paused')
                or getattr(getattr(backend, 'plot_bridge', None), 'active', False)
                or getattr(getattr(backend, 'device_driver', None), 'active', False)):
            raise Problem('busy', 409)

    def _remember(self, host, status):
        key = secrets.token_urlsafe(24)
        self.view = (key, host, time.monotonic() + TTL, status)
        self.pending = None
        return dict(view=key, card=status.summary())

    def _portable(self):
        if getattr(getattr(self.backend, 'paper_skew', None), 'active', False):
            raise Problem('calibration', 409)
        try:
            return print_preflight.export_context(self.backend.serial_engine)
        except ValueError:
            raise Problem('invalid', 409) from None

    async def run(self, action, data):
        self._idle()
        if self.backend._machine_busy() is not None or self.backend._connection_lock.locked():
            raise Problem('busy', 409)
        host = address(data.get('host'))
        async with self.backend._connection_lock:
            self._idle()
            if action == 'list':
                _fields(data, 'host', 'idle')
                if data['idle'] is not True:
                    raise Problem('confirm', 409)
                self.view = self.pending = None
                return self._remember(host, card(await _exchange(host)))
            if action == 'prepare':
                _fields(data, 'host', 'view', 'name', 'compile_id')
                self.pending = None
                if (not self.view or data['view'] != self.view[0] or host != self.view[1]
                        or time.monotonic() >= self.view[2]):
                    raise Problem('expired', 409)
                name = filename(data['name'])
                guard = self._portable()
                job = await asyncio.to_thread(_build, self.backend, data['compile_id'], name)
                self._idle()
                if guard != self._portable():
                    raise Problem('expired', 409)
                status = self.view[3]
                status.check(name, len(job.payload))
                token = secrets.token_urlsafe(24)
                self.pending = (token, host, time.monotonic() + TTL, status, job, guard)
                return dict(token=token, name=name, host=host, page=job.page, lines=job.count,
                            strokes=job.strokes, size=len(job.payload), expires=TTL)
            if action != 'upload':
                raise Problem('request')
            _fields(data, 'host', 'name', 'token', 'confirmed', 'idle')
            pending, self.pending = self.pending, None
            self.view = None
            if (not pending or data['token'] != pending[0] or host != pending[1]
                    or time.monotonic() >= pending[2]):
                raise Problem('expired', 409)
            original, job, guard = pending[3:]
            if data['confirmed'] is not True or data['idle'] is not True or data['name'] != job.name:
                raise Problem('confirm', 409)
            if guard != self._portable():
                raise Problem('expired', 409)
            # ESP3D has no conditional create. Refresh immediately before sending.
            current = card(await _exchange(host))
            current.check(job.name, len(job.payload))
            if current != original:
                raise Problem('changed', 409)
            if time.monotonic() >= pending[2]:
                raise Problem('expired', 409)
            self._idle()
            if guard != self._portable():
                raise Problem('expired', 409)
            try:
                await _exchange(host, job=job)
                after = card(await _exchange(host))
                if after.total != current.total or not after.verify(job.name, len(job.payload)):
                    raise Problem('uncertain', 502)
            except Problem:
                # The device may already have written bytes. Never retry a POST.
                raise Problem('uncertain', 502) from None
            return dict(name=job.name, size=len(job.payload), **self._remember(host, after))


def install(app, backend):
    storage = Storage(backend)

    async def handle(request):
        try:
            if (request.content_type != 'application/json' or request.query_string
                    or request.headers.get('Content-Encoding', 'identity').lower() != 'identity'):
                raise Problem('request')
            raw = bytearray()
            async for chunk in request.content.iter_chunked(MAX_REQUEST + 1):
                if len(raw) + len(chunk) > MAX_REQUEST:
                    raise Problem('request', 413)
                raw.extend(chunk)
            result = await storage.run(request.match_info['action'], _json(raw, 'request'))
            return web.json_response(dict(success=True, **result))
        except Problem as exc:
            ru, en = ERRORS[exc.code]
            return web.json_response(dict(success=False, code=exc.code, error=ru, error_en=en), status=exc.status)

    app.router.add_post('/api/esp-storage/{action:list|prepare|upload}', handle)
    return storage

