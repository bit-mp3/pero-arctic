"""A geometry-only transfer format. All file/folder choices stay in the local UI."""
import asyncio
import io
import json
import math
import re
import stat
import unicodedata
import zipfile
from xml.etree import ElementTree as ET

from aiohttp import web

FORMAT = 'arctic.paths.v1'
LIMIT_BYTES = 12 * 1024 * 1024
LIMIT_PATHS = 60000
LIMIT_POINTS = 300000
LIMIT_SIDE_MM = 2000.
LIMIT_TRAVEL_MM = 2_000_000.
TEMPLATE_COUNT = 80
TEMPLATE_BYTES = 2*1024*1024


class LinkError(ValueError):
    def __init__(self, ru, en, status=400):
        super().__init__(ru)
        self.en = en
        self.status = status


def _too_large():
    raise LinkError('До 12 МБ, 60 000 штрихов и 300 000 точек на лист. Разделите лист.',
                    'Use up to 12 MB, 60,000 paths and 300,000 points. Split the page.', 413)


def _schema_error():
    raise LinkError('Нужен файл Arctic с размерами и штрихами. Другие данные не принимаются.',
                    'Use an Arctic file with page dimensions and paths. Extra fields are not accepted.')


def _value(n, maximum, minimum=0.):
    if type(n) not in (float, int) or not minimum <= n <= maximum or not math.isfinite(n):
        raise LinkError('Некорректный размер листа или точка за границей бумаги. Проверьте макет.',
                        'Invalid page size or a point outside the paper. Check the layout.')
    return round(float(n), 3)


def geometry(width, height, strokes):
    """Allow only two finite coordinates per point. Preserve stroke order and direction."""
    width, height = _value(width, LIMIT_SIDE_MM, 1.), _value(height, LIMIT_SIDE_MM, 1.)
    if not isinstance(strokes, list):
        _schema_error()
    if not strokes:
        raise LinkError('На листе нет штрихов для передачи.', 'There are no paths on the page.')
    if len(strokes) > LIMIT_PATHS:
        _too_large()
    result = []
    count, distance, last = 0, 0., None
    for line in strokes:
        if not isinstance(line, list) or len(line) < 2:
            _schema_error()
        count += len(line)
        if count > LIMIT_POINTS:
            _too_large()
        clean = []
        for point in line:
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                _schema_error()
            pos = [_value(point[0], width), _value(point[1], height)]
            if last is not None:
                distance += math.dist(pos, last)
            if distance > LIMIT_TRAVEL_MM:
                raise LinkError('Слишком длинная траектория. Разделите задание.',
                                'The path is too long. Split the job.')
            clean.append(pos)
            last = pos
        result.append(clean)
    return dict(format=FORMAT, width_mm=width, height_mm=height, strokes=result)


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            _schema_error()
        result[key] = value
    return result


def _scalar(value):
    if len(value) > 30:
        _schema_error()
    return float(value)


def pack(data):
    raw = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode('ascii')
    if len(raw) > LIMIT_BYTES:
        _too_large()
    return raw


def decode(raw):
    """Never pass a file dictionary to project import, serial handling or a command parser."""
    if len(raw) > LIMIT_BYTES:
        _too_large()
    if raw.count(b'[') > LIMIT_POINTS + LIMIT_PATHS + 1 or raw.count(b',') > 2 * LIMIT_POINTS + 8:
        _too_large()
    if raw.count(b'{') != 1 or raw.count(b'"') != 10:
        _schema_error()
    try:
        job = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_unique_pairs,
                         parse_constant=lambda _: _schema_error(), parse_float=_scalar, parse_int=_scalar)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        _schema_error()
    if not isinstance(job, dict) or set(job) != {'format', 'width_mm', 'height_mm', 'strokes'} or job['format'] != FORMAT:
        _schema_error()
    return geometry(job['width_mm'], job['height_mm'], job['strokes'])


def export_page(backend, document):
    from sheet_export import compile_layer
    if not isinstance(document, dict):
        _schema_error()
    index = document.get('active_page_idx', 0)
    if type(index) is not int or not 0 <= index < 10000:
        _schema_error()
    layer = compile_layer(backend, document, index)
    if layer.get('active') != index:
        raise LinkError('Номер листа изменился. Обновите просмотр.', 'The page changed. Refresh the preview.')
    return pack(geometry(layer['width'], layer['height'], layer['strokes']))


def _problem(request, reason):
    if not isinstance(reason, LinkError):
        reason = LinkError('Не удалось подготовить лист. Проверьте размеры и формат.', 'Check the page dimensions and file format.')
    return web.json_response({'success': False, 'error': reason.en if request.query.get('lang') == 'en' else str(reason)},
                             status=reason.status, headers={'Cache-Control': 'no-store'})


def _response(data):
    return web.Response(body=data, content_type='application/json',
                        headers={'Content-Disposition': 'attachment; filename="Arctic.paths.json"', 'Cache-Control': 'no-store'})


def install(app, backend):
    # There is no socket or path API here. The normal Arctic web application
    # accepts an explicit in-memory upload and returns validated geometry.
    limit = asyncio.Semaphore(1)

    async def send(request):
        try:
            async with limit:
                doc = await request.json()
                data = await asyncio.get_running_loop().run_in_executor(backend._layout_worker, export_page, backend, doc)
                return _response(data)
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError, IndexError, OSError) as exc:
            return _problem(request, exc)

    async def receive(request):
        try:
            if request.content_length is not None and request.content_length > LIMIT_BYTES:
                _too_large()
            async with limit:
                data = bytearray()
                async for chunk in request.content.iter_chunked(65536):
                    data.extend(chunk)
                    if len(data) > LIMIT_BYTES:
                        _too_large()
                return _response(await asyncio.to_thread(lambda: pack(decode(data))))
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError, IndexError, OSError) as exc:
            return _problem(request, exc)

    app.router.add_post('/api/sheet-link/export', send)
    app.router.add_post('/api/sheet-link/validate', receive)

    async def templates(request):
        create = request.match_info.get('op') == 'pack'
        try:
            async with limit:
                if create:
                    stream = await request.multipart()
                    entries = []
                    total = 0
                    while True:
                        field = await stream.next()
                        if field is None:break
                        if field.name!='file' or not field.filename or len(entries)>=TEMPLATE_COUNT:
                            _limits()
                        data = bytearray()
                        while True:
                            part = await field.read_chunk(65536)
                            if not part:break
                            total += len(part)
                            if total>LIMIT_BYTES or len(data)+len(part)>TEMPLATE_BYTES:_limits()
                            data.extend(part)
                        entries.append((field.filename,bytes(data)))
                    result=await asyncio.to_thread(template_zip,entries)
                    return web.Response(body=result,content_type='application/zip',
                        headers={'Content-Disposition':'attachment; filename="Arctic-SVG.zip"','Cache-Control':'no-store'})
                raw=bytearray()
                async for part in request.content.iter_chunked(65536):
                    if len(raw)+len(part)>LIMIT_BYTES:_limits()
                    raw.extend(part)
                items=await asyncio.to_thread(read_templates,bytes(raw))
                return web.json_response(dict(success=True,entries=items),headers={'Cache-Control':'no-store'})
        except Exception as exc:
            if not isinstance(exc,LinkError):
                exc=LinkError('Не удалось прочитать набор SVG. Проверьте формат и размеры.',
                              'Could not load the SVG collection. Check the format and size.')
            return _problem(request,exc)

    app.router.add_post('/api/sheet-link/templates/{op:pack|open}',templates)


def _limits():
    raise LinkError('До 80 шаблонов, 2 МБ на SVG, всего 12 МБ, 60 000 штрихов и 300 000 точек.',
                    'Use up to 80 templates, 2 MB per SVG, 12 MB total, 60,000 paths and 300,000 points.',413)


def _template_error():
    raise LinkError('Нужны отдельные SVG без подпапок, ссылок, сценариев и повторяющихся имён.',
                    'Use individual SVG files without folders, links, scripts or duplicate names.')


def _name(name,seen):
    name = unicodedata.normalize('NFC',name)
    if (len(name)>100 or name!=name.strip() or name.startswith('.') or not name.lower().endswith('.svg') or
        any(char in '/\\:*?"<>|' or unicodedata.category(char).startswith('C') for char in name) or
        re.match(r'^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])\.',name,re.I) or name.casefold() in seen):
        _template_error()
    seen.add(name.casefold())
    return name


def _safe_svg(data):
    """Only coordinates and physical sizes cross the archive boundary, never the source XML."""
    from drawing_reader import read
    if not isinstance(data,(bytes,bytearray)) or not data or len(data)>TEMPLATE_BYTES:
        _limits()
    if b'\x00' in data or re.search(br'<!DOCTYPE|<!ENTITY|<\?xml-stylesheet|@import',data,re.I):
        _template_error()
    try:
        text=data.decode('utf-8-sig')
        if text.count('<')>50000:
            _limits()
        tree=ET.fromstring(text)
        for node in tree.iter():
            tag=node.tag.rsplit('}',1)[-1].lower()
            if tag in {'script','image','foreignobject','iframe','video','audio','audioelement','object','embed',
                       'animate','animatemotion','animatetransform','set','a','text','tspan'}:
                _template_error()
            if tag=='style' and re.search(r'url\s*\(|@import|expression\s*\(',node.text or '',re.I):
                _template_error()
            for key,raw in node.attrib.items():
                key=key.rsplit('}',1)[-1].lower()
                value=raw.strip()
                if (key.startswith('on') or (key in {'href','src','base'} and not value.startswith('#')) or
                    re.search(r'javascript\s*:|data\s*:|@import|url\s*\(\s*[^#\s]',value,re.I)):
                    _template_error()
        drawing=read(data,'svg',lang='en')
        if drawing.get('warnings'):
            raise LinkError('SVG содержит неподдерживаемые объекты. Преобразуйте их в контуры.',
                            'Unsupported SVG objects. Convert them to paths before sharing.')
        width,height=drawing['width'],drawing['height']
        job=geometry(width,height,drawing['strokes'])
    except LinkError:
        raise
    except Exception as exc:
        raise LinkError('Повреждённый или пустой SVG. Проверьте линии шаблона.',
                        'Invalid or empty SVG. Check the template paths.') from exc
    # Fixed SVG vocabulary and finite, already-clipped coordinates. No original tags, links,
    # text labels, editor metadata or markup are copied to the downloadable archive.
    result=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}mm" height="{height}mm" viewBox="0 0 {width} {height}">',
            '<g fill="none" stroke="#172536" stroke-width="0.28" stroke-linejoin="round" stroke-linecap="round">']
    paths=job['strokes']
    points=sum(map(len,paths))
    if points>100000:
        _limits()
    def coord(v):
        return f'{v:.5f}'.rstrip('0').rstrip('.') or '0'
    for k in range(0,len(paths),256):
        commands=['M'+' '.join(coord(x)+','+coord(y) for x,y in path) for path in paths[k:k+256]]
        result.append('<path d="'+' '.join(commands)+'"/>')
    result.append('</g></svg>')
    svg='\n'.join(result)
    if len(svg)>TEMPLATE_BYTES:_limits()
    return dict(svg=svg,width=width,height=height,points=points,paths=len(paths))


def _templates(items):
    seen=set()
    nbytes=points=paths=clean=0
    records=[]
    for name,data in items:
        if len(records)>=TEMPLATE_COUNT:_limits()
        safe_name=_name(name,seen)
        nbytes+=len(data)
        if nbytes>LIMIT_BYTES:_limits()
        try:
            item=_safe_svg(data)
        except LinkError as exc:
            raise LinkError(safe_name+'. '+str(exc),safe_name+'. '+exc.en,exc.status) from exc
        points+=item['points']
        paths+=item['paths']
        clean+=len(item['svg'])
        if clean>LIMIT_BYTES or points>LIMIT_POINTS or paths>LIMIT_PATHS:_limits()
        records.append(dict(name=safe_name,**item))
    if not records:_template_error()
    return records


def template_zip(entries):
    payload=io.BytesIO()
    with zipfile.ZipFile(payload,'w') as archive:
        for record in _templates(entries):
            # Fixed timestamps avoid including file dates or local paths.
            z=zipfile.ZipInfo(record['name'],(1980,1,1,0,0,0))
            archive.writestr(z,record['svg'].encode('ascii'))
    if payload.tell()>LIMIT_BYTES:_limits()
    return payload.getvalue()


def read_templates(raw):
    """In-memory only. No path is passed to the OS or extracted to a directory."""
    if len(raw)>LIMIT_BYTES or raw.count(b'PK\x01\x02')>TEMPLATE_COUNT:_limits()
    if not raw.startswith(b'PK\x03\x04'):_template_error()
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            items=archive.infolist()
            if len(items)>TEMPLATE_COUNT or sum(q.file_size for q in items)>LIMIT_BYTES:_limits()
            seen=set()
            for q in items:
                kind=stat.S_IFMT(q.external_attr>>16)
                if (q.is_dir() or q.filename!=q.orig_filename or q.flag_bits & 1 or
                    kind not in (0,stat.S_IFREG) or q.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED)):
                    _template_error()
                _name(q.filename,seen)
                if q.file_size>TEMPLATE_BYTES or q.file_size>max(65536,q.compress_size*180):
                    _limits()
            return _templates((q.filename,archive.read(q)) for q in items)
    except LinkError:
        raise
    except (ValueError,RuntimeError,zipfile.BadZipFile,UnicodeError,NotImplementedError,EOFError) as exc:
        raise LinkError('Повреждённый или защищённый ZIP.', 'Invalid or encrypted ZIP.') from exc
