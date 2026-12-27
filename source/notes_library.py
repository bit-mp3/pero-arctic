"""Local named projects with immutable, independently recoverable revisions."""
import asyncio
import base64
import gzip
import io
import json
import math
import os
import re
import stat
import tempfile
import threading
import time
import unicodedata
import uuid
import zlib
from collections import OrderedDict, defaultdict
from pathlib import Path

from aiohttp import web
from PIL import Image

from document_tools import digest, semantic
from user_backup import redact


_NAME = re.compile(r'([a-f0-9]{32})\.([0-9]{8})\.json\.gz')
_ID = re.compile(r'[a-f0-9]{32}')
_IMAGE = re.compile(r'data:image/[a-z0-9.+-]+;base64,', re.I)
_LIMIT = 48 * 1024 * 1024
_OBJECTS = ('images', 'formulas', 'graphs', 'sketches', 'tables', 'code_blocks')
_FIELDS = frozenset((
    'documentId', 'version', 'timestamp', 'pagePreset', 'printRotation', 'pageWidth', 'pageHeight',
    'showRedMargins', 'marginLeft', 'marginTop', 'marginRight', 'marginBottom', 'gridType',
    'gridSettings', 'showRuler', 'text', 'fontId', 'fontSize', 'lineSpacing', 'humanize',
    'realism', 'problemLayout', *_OBJECTS,
))


class Problem(Exception):
    def __init__(self, code, status=400):
        self.code, self.status = code, status


def _title(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 100:
        raise Problem('title')
    if any(unicodedata.category(ch) in ('Cc', 'Cs') for ch in value):
        raise Problem('title')
    return unicodedata.normalize('NFC', value.strip())


def _preview(value):
    if not value:
        return ''
    if not isinstance(value, str) or len(value) > 360_000 or not value.startswith('data:image/jpeg;base64,'):
        raise Problem('thumbnail')
    try:
        image = base64.b64decode(value.split(',', 1)[1], validate=True)
        with Image.open(io.BytesIO(image), formats=('JPEG',)) as pic:
            if max(pic.size) > 1024:
                raise Problem('thumbnail')
            pic.verify()
    except (ValueError, OSError, Image.DecompressionBombError):
        raise Problem('thumbnail') from None
    return value


def _page(value):
    if type(value) is not int or not 0 <= value < 100000:
        raise Problem('project')
    return value


def _clean(project):
    # Document data only. Do not copy UI, machine controls, credentials or
    # configuration into the library, including on an old clipboard import.
    if not isinstance(project, dict) or not isinstance(project.get('text'), str):
        raise Problem('project')
    doc = project.get('documentId')
    if not isinstance(doc, str) or not 1 <= len(doc) <= 128:
        raise Problem('project')
    for key in ('realism', 'gridSettings', 'problemLayout', 'humanize'):
        if project.get(key) is not None and not isinstance(project[key], dict):
            raise Problem('project')
    for key in _OBJECTS:
        if key in project and (not isinstance(project[key], list)
                               or any(not isinstance(obj, dict) for obj in project[key])):
            raise Problem('project')
    for key in ('pageWidth', 'pageHeight', 'lineSpacing', 'fontSize'):
        if key in project and (type(project[key]) not in (int, float)
                               or not 0 < project[key] <= (500 if key == 'fontSize' else 2000)):
            raise Problem('project')
    for img in project.get('images', ()):
        for layer in (img, img.get('ocrLayer'), img.get('original_ocr_layer')):
            if layer is None:
                continue
            if not isinstance(layer, dict):
                raise Problem('project')
            for key in ('base64', 'original_base64'):
                data = layer.get(key)
                if data and (not isinstance(data, str) or not _IMAGE.match(data)):
                    raise Problem('project')
    return redact({k:v for k,v in project.items() if k in _FIELDS})


def _normal(text):
    return ' '.join(unicodedata.normalize('NFKC', text).casefold().replace('ё','е').split())


def _content(project):
    """Include the body, school problem text, code and drawn table cells."""
    parts = [project['text']]

    def add(value):
        if isinstance(value, str):
            if not value.startswith('data:image/'):
                parts.append(value)
        elif isinstance(value, list):
            for item in value:
                add(item)
        elif isinstance(value, dict):
            for key in ('text', 'cells', 'rows', 'value', 'code_text', 'latex', 'expr', 'given',
                        'find', 'solution', 'before', 'title', 'intro', 'source_text'):
                if key in value:
                    add(value[key])

    for key in ('problemLayout', 'code_blocks', 'formulas', 'graphs', 'tables'):
        add(project.get(key))
    for sketch in project.get('sketches', ()):
        add(sketch)
        vector = sketch.get('vector')
        if isinstance(vector, dict):
            add(vector.get('settings'))
    return '\n'.join(parts).strip()


def _safe(info, directory=False):
    if getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return False
    return stat.S_ISDIR(info.st_mode) if directory else (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)


def _identity(data):
    uid, version = data.get('id'), data.get('version')
    if not isinstance(uid, str) or not _ID.fullmatch(uid) or type(version) is not int or not 1 <= version <= 99999999:
        raise Problem('invalid')
    return uid, version


def _encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()


class Notes:
    """No mutable manifest. The filename is a server UUID plus the revision.

    Appending revision N+1 is a compare-and-swap on a previously read head.
    A second process can win publication, but cannot overwrite an existing
    revision. No cleanup or retention policy touches user projects.
    """
    def __init__(self, data_folder):
        self.root = Path(data_folder).resolve() / 'notes-library'
        self._lock = threading.RLock()
        self._folder = None
        self._cache = OrderedDict()
        self._cached_chars = 0

    def _check_root(self):
        self.root.mkdir(exist_ok=True)
        info = self.root.lstat()
        if (not _safe(info, directory=True) or self.root.resolve(strict=True) != self.root
                or self._folder and not os.path.samestat(info, self._folder)):
            raise Problem('unsafe', 409)
        self._folder = info

    def _path(self, uid, version):
        _identity(dict(id=uid,version=version))
        return self.root / f'{uid}.{version:08d}.json.gz'

    def _groups(self):
        groups = defaultdict(list)
        for path in self.root.iterdir():
            match = _NAME.fullmatch(path.name)
            if match and int(match[2]) > 0:
                groups[match[1]].append(int(match[2]))
        for nums in groups.values():
            nums.sort(reverse=True)
        return groups

    def _read(self, uid, version):
        path = self._path(uid, version)
        self._check_root()
        try:
            info = path.lstat()
            if not _safe(info) or info.st_size > _LIMIT+65536:
                raise Problem('unsafe', 409)
            fd = os.open(path, os.O_RDONLY | getattr(os,'O_BINARY',0) | getattr(os,'O_NOFOLLOW',0))
            with os.fdopen(fd, 'rb') as f:
                opened = os.fstat(f.fileno())
                if not _safe(opened) or not os.path.samestat(opened, info):
                    raise Problem('unsafe', 409)
                self._check_root()
                with gzip.GzipFile(fileobj=f) as z:
                    raw = z.read(_LIMIT+1)
            if len(raw) > _LIMIT or not os.path.samestat(info, path.lstat()):
                raise Problem('damaged', 409)
            data = json.loads(raw)
            signature = data.pop('key')
            if (_identity(data) != (uid,version) or data['format'] != 'arctic-note-1'
                    or not math.isfinite(data['time']) or _title(data['title']) != data['title']
                    or _page(data['page']) != data['page']
                    or _clean(data['project']) != data['project']
                    or _preview(data['thumbnail']) != data['thumbnail']
                    or digest(data) != signature):
                raise Problem('damaged', 409)
            data['key'] = signature
            return data
        except FileNotFoundError:
            raise Problem('missing', 404) from None
        except (ValueError, TypeError, KeyError, AttributeError, OSError, EOFError, OverflowError, RecursionError, zlib.error):
            raise Problem('damaged', 409) from None

    def _info(self, data):
        project = data['project']
        text = _content(project)
        summary = {k:data[k] for k in ('id','title','time','version','key','page')}
        summary.update(documentId=project['documentId'], excerpt=' '.join(text[:512].split())[:110],
                       chars=len(project['text']), objects=sum(len(project.get(k, ())) for k in _OBJECTS),
                       fontId=project.get('fontId',''), width=project.get('pageWidth'), height=project.get('pageHeight'))
        return summary, _normal(data['title']+'\n'+text)

    def _index(self, uid, version):
        # A file is always revalidated on open. The cache holds only labels and
        # searchable text, never raw project objects, thumbnails or paths.
        path = self._path(uid,version)
        try:
            info = path.lstat()
        except OSError:
            raise Problem('missing',404) from None
        if not _safe(info):
            raise Problem('unsafe',409)
        stamp = (info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        old = self._cache.get(path.name)
        if old and stamp == old[0]:
            self._cache.move_to_end(path.name)
            return old[1:]
        summary, text = self._info(self._read(uid,version))
        if old:
            self._cached_chars -= len(old[2])
        self._cache[path.name] = stamp, summary, text
        self._cached_chars += len(text)
        while len(self._cache) > 3000 or self._cached_chars > 4_000_000:
            self._cached_chars -= len(self._cache.popitem(last=False)[1][2])
        return summary, text

    def _publish(self, uid, version, title, project, thumbnail, page):
        path = self._path(uid,version)
        data = dict(format='arctic-note-1', id=uid, version=version, title=title,
                    project=project, thumbnail=thumbnail, page=page, time=time.time())
        data['key'] = digest(data)
        raw = _encode(data)
        if len(raw)>_LIMIT:
            raise Problem('size',413)
        self._check_root()
        fd, tmp = tempfile.mkstemp(prefix='.new-', suffix='.tmp', dir=self.root)
        try:
            with os.fdopen(fd,'wb') as f:
                temp_info = os.fstat(f.fileno())
                self._check_root()
                f.write(gzip.compress(raw,compresslevel=3))
                f.flush()
                os.fsync(f.fileno())
            self._check_root()
            if not os.path.samestat(os.lstat(tmp),temp_info):
                raise Problem('unsafe',409)
            try:
                if os.name == 'nt':
                    os.rename(tmp,path)  # On Windows rename fails if the target already exists.
                else:
                    os.link(tmp,path,follow_symlinks=False)
            except FileExistsError:
                raise Problem('conflict',409) from None
        finally:
            try:
                self._check_root()
                if os.path.samestat(os.lstat(tmp),temp_info):
                    os.unlink(tmp)
            except FileNotFoundError:
                pass
        return dict(note=self._info(data)[0], changed=True)

    def _catalogue(self, body):
        query = body.get('query','')
        offset = body.get('offset',0)
        document = body.get('documentId')
        if document is not None and (not isinstance(document,str) or not 1<=len(document)<=128):
            raise Problem('invalid')
        if not isinstance(query,str) or len(query)>256 or type(offset) is not int or offset<0:
            raise Problem('invalid')
        query = _normal(query)
        uid = body.get('id')
        versions = body['action']=='versions'
        if versions and (not isinstance(uid,str) or not _ID.fullmatch(uid)):
            raise Problem('invalid')
        unavailable, entries = 0, []
        for current, nums in self._groups().items():
            if versions and current!=uid:
                continue
            for version in nums:
                try:
                    summary, searchable = self._index(current,version)
                except Problem as ex:
                    if ex.code == 'unsafe' and not self.root.is_dir():
                        raise
                    unavailable += 1
                    continue
                if (document is None or summary['documentId']==document) and (not query or query in searchable):
                    entries.append({**summary, 'head':nums[0]})
                if not versions:
                    break
        if not versions:
            entries.sort(key=lambda e:(e['time'],e['id']),reverse=True)
        return dict(entries=entries[offset:offset+60], count=len(entries), unavailable=unavailable)

    def run(self, body):
        if not isinstance(body,dict) or 'path' in body:
            raise Problem('invalid')
        action = body.get('action')
        with self._lock:
            self._check_root()
            if action in ('list','versions'):
                return self._catalogue(body)
            if action not in ('preview','load','save','copy','rename'):
                raise Problem('invalid')
            if action=='save' and 'id' not in body:
                project = _clean(body.get('project'))
                if body.get('fork') is True:
                    project['documentId'] = str(uuid.uuid4())
                return self._publish(uuid.uuid4().hex, 1, _title(body.get('title')),
                                     project, _preview(body.get('thumbnail')), _page(body.get('page',0)))
            uid, version = _identity(body)
            data = self._read(uid,version)
            if data['key'] != body.get('key'):
                raise Problem('conflict',409)
            if action=='preview':
                return dict(note=self._info(data)[0], thumbnail=data['thumbnail'], sample=_content(data['project'])[:800])
            if action=='load':
                return dict(note=self._info(data)[0], project=data['project'])
            title = _title(body.get('title'))
            if action=='copy':
                new_doc = {**data['project'],'documentId':str(uuid.uuid4()),'timestamp':int(time.time()*1000)}
                return self._publish(uuid.uuid4().hex, 1, title, new_doc, data['thumbnail'], data['page'])
            if self._groups().get(uid,[None])[0]!=version:
                raise Problem('conflict',409)
            project = data['project'] if action=='rename' else _clean(body.get('project'))
            if project['documentId']!=data['project']['documentId']:
                raise Problem('identity',409)
            if title==data['title'] and semantic(project)==semantic(data['project']):
                return dict(note=self._info(data)[0], changed=False)
            thumb = data['thumbnail'] if action=='rename' else _preview(body.get('thumbnail'))
            page = data['page'] if action=='rename' else _page(body.get('page',0))
            return self._publish(uid, version+1, title, project, thumb, page)


def install(app, backend):
    notes = Notes(Path(backend.USER_FONTS_DIR).parent)

    async def endpoint(request):
        try:
            if request.query or request.content_type!='application/json':
                raise Problem('invalid')
            data = await request.json()
            result = await asyncio.to_thread(notes.run, data)
            return web.json_response(dict(success=True,**result), headers={'Cache-Control':'no-store'})
        except Problem as ex:
            code, status = ex.code, ex.status
        except (TypeError, ValueError, OverflowError, RecursionError):
            code, status = 'invalid',400
        except OSError:
            code, status = 'storage',503
        return web.json_response(dict(success=False,code=code),status=status,headers={'Cache-Control':'no-store'})

    app.router.add_post('/api/document/notes', endpoint)
