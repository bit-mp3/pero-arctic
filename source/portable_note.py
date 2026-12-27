"""An inert, single-document .arcticnote file.

No uploaded object is used as a path or a command. Only the editor's visible
content and the dependencies it actually selects cross the profile boundary.
A preview owns a private FontEngine snapshot and produces strokes only.
"""
import asyncio
import base64
import hashlib
import io
import json
import math
import os
import re
import secrets
import stat
import tempfile
import time
import unicodedata
import uuid
from copy import copy
from pathlib import Path
from types import SimpleNamespace

from aiohttp import web
from PIL import Image, ImageDraw, ImageOps

import ink_studio
import notes_library
import photo_studio
import settings_transfer
import table_engine
from font_interchange import copy_hints, credit, encode_json, ordered, read_json
from studio_tools import clean_glyph, visible

MIB = 1024 * 1024
MAX_BYTES = 60 * MIB
MAX_USER_FONTS = 32
FORMAT = 'arcticnote'
OBJECTS = ('images', 'formulas', 'graphs', 'sketches', 'tables', 'code_blocks')
BUILTIN = re.compile(r'font_[0-9]{2,3}')
FONT_ID = re.compile(r'[\w-]{1,128}')
INVALID = re.compile(r'[\x00\ud800-\udfff]')
BAD_LABEL = re.compile(r'[\x00-\x1f\x7f\ud800-\udfff\u202a-\u202e\u2066-\u2069]')


class Problem(Exception):
    def __init__(self, code='invalid', status=400):
        self.code, self.status = code, status
        super().__init__(code)


def check(condition, code='invalid', status=400):
    if not condition:
        raise Problem(code, status)


def string(value, limit=500_000):
    check(isinstance(value, str) and len(value) <= limit and not INVALID.search(value))
    return value


def number(value, low=-1_000_000, high=1_000_000):
    check(type(value) in (float, int) and low <= value <= high and math.isfinite(value))
    return value


def integer(value, low=0, high=0xffffffff):
    check(type(value) is int and low <= value <= high)
    return value


def items(value, limit):
    check(isinstance(value, list) and len(value) <= limit)
    return value


def obj(value):
    check(isinstance(value, dict))
    return value


def fields(src, numbers='', switches='', strings='', limit=100):
    obj(src)
    dst = {}
    for key in numbers.split():
        if src.get(key) is not None:
            dst[key] = number(src[key])
    for key in switches.split():
        if src.get(key) is not None:
            check(type(src[key]) is bool)
            dst[key] = src[key]
    for key in strings.split():
        if src.get(key) is not None:
            dst[key] = string(src[key], limit)
    return dst


def label(value, length=100):
    value = unicodedata.normalize('NFC', string(value, length).strip())
    check(value and not BAD_LABEL.search(value), 'name')
    return value


def font_id(value):
    check(isinstance(value, str) and FONT_ID.fullmatch(value), 'font')
    return value


def unique(value, names, limit=160):
    """Match names case-insensitively and after normalizing Unicode."""
    original = value
    n = 1
    while unicodedata.normalize('NFC', value).casefold() in names:
        n += 1
        suffix = ' (' + str(n) + ')'
        value = original[:limit-len(suffix)].rstrip() + suffix
    names.add(unicodedata.normalize('NFC', value).casefold())
    return value


def _font(data, fid):
    """Keep inactive slots numbered too. They affect 4+ and position bindings."""
    check(isinstance(data, dict) and 'font' not in data, 'font')
    check(len(encode_json(data)) <= 16*MIB, 'large')
    base = settings_transfer.clean_font({**data, 'id': fid})
    label(base['name'], 160)
    src = data['glyphs']
    check(len(src) <= 3*4096, 'font')
    glyphs = {}
    points = 0

    def glyph(row, main):
        nonlocal points
        check(isinstance(row, dict) and (main or not row.get('variants')), 'font')
        g = clean_glyph({**row, 'strokes': row.get('strokes', [])})
        points += sum(len(line) for line in g['strokes'])
        check(points <= 1_000_000, 'large')
        return copy_hints(row, g, main)

    for key, row in src.items():
        check(isinstance(key, str) and key and key[1:] in ('', '_v2', '_v3')
              and (visible(key[0]) or key[0] == ' '), 'font')
        g = glyph(row, len(key) == 1)
        if row.get('variants'):
            slots = 511 - sum(key + suffix in src for suffix in ('_v2', '_v3'))
            g['variants'] = [glyph(v, False) for v in items(row['variants'], slots)]
        glyphs[key] = g
    base['glyphs'] = glyphs
    # Keep symbols that have been assigned to a category but not drawn yet.
    def symbols(values):
        return [s for s in items(values, 4096) if visible(s)]
    base['custom_symbols'] = symbols(data.get('custom_symbols', []))
    groups = []
    for group in items(data.get('custom_symbol_groups', []), 512):
        name = label(obj(group).get('name'), 120)
        check(not re.search('[<>]', name), 'font')
        groups.append(dict(name=name, symbols=symbols(group.get('symbols', []))))
    base['custom_symbol_groups'] = groups
    # Do not silently drop notices or transfer unrelated editor metadata.
    notices = [credit(v) for v in [data, *items(data.get('additional_licenses') or [], 15)]]
    check(notices[0] or len(notices) == 1, 'license')
    for notice in notices:
        source = notice.get('source')
        origins = list(source.values()) if isinstance(source, dict) else [source]
        for origin in origins:
            if origin:
                check(not re.search(r'(?i)^(?:[a-z]:[\\/]|file:|/|\\\\)|://[^/\s]+@|[?&#][^/]*=', origin),
                      'license')
    for field in ('author', 'license', 'license_text', 'source', 'copyright', 'additional_licenses'):
        base.pop(field, None)
    base.update(notices[0])
    if len(notices) > 1:
        base['additional_licenses'] = notices[1:]
    return base


def clean_font(data, fid):
    try:
        return _font(data, font_id(fid))
    except Problem:
        raise
    except Exception as exc:
        raise Problem('font') from exc


class Assets:
    def __init__(self):
        self.pixels = self.points = 0
        self.flattened = 0

    def strokes(self, values, normalized=False):
        result = []
        low, high = (0, 1) if normalized else (-1e7, 1e7)
        for stroke in items(values, 250_000):
            items(stroke, 500_000)
            self.points += len(stroke)
            check(self.points <= 1_000_000, 'large')
            line = []
            for point in stroke:
                check(isinstance(point, list) and len(point) == 2)
                line.append([number(v, low, high) for v in point])
            if line:
                result.append(line)
        return result

    def image(self, src):
        # Decode and re-encode displayed pixels only. Never include a previous
        # crop, an OCR source image, EXIF GPS, filename, or document history.
        layer = src.get('ocrLayer') or {}
        ref = obj(layer).get('base64') or src.get('base64')
        check(isinstance(ref, str) and re.match(
            r'^data:image/(?:png|jpe?g|bmp|gif|webp);base64,', ref, flags=re.I), 'image')
        if src.get('original_base64') or src.get('original_ocr_layer') or layer.get('base64'):
            self.flattened += 1
        try:
            raw = base64.b64decode(ref.split(',', 1)[1], validate=True)
            out = io.BytesIO()
            with Image.open(io.BytesIO(raw), formats=('PNG', 'JPEG', 'WEBP', 'GIF', 'BMP')) as im:
                n = im.width * im.height
                self.pixels += n
                check(n <= 32_000_000 and self.pixels <= 64_000_000, 'large')
                check(min(im.size) >= 2 and getattr(im, 'n_frames', 1) == 1, 'image')
                pixels = ImageOps.exif_transpose(im)
                transparent = 'A' in pixels.getbands() or 'transparency' in pixels.info
                pixels = pixels.convert('RGBA' if transparent else 'RGB')
                pixels.info.clear()
                pixels.save(out, format='PNG')
            check(out.tell() <= 38*MIB, 'large')
        except Problem:
            raise
        except Exception as exc:
            raise Problem('image') from exc
        return 'data:image/png;base64,' + base64.b64encode(out.getvalue()).decode('ascii')


def _style(row, paragraph):
    row = obj(row) if row is not None else {}
    clean = fields(row, 'first_line_indent', 'page_break_before horizontal_rule quote quote_line', 'align')
    if 'inline_runs' in row:
        runs = []
        for run in items(row['inline_runs'], 500_000):
            face = fields(run, 'scale', 'italic bold underline strike wavy')
            face['start'] = integer(run.get('start'))
            face['end'] = integer(run.get('end'))
            runs.append(face)
        clean['inline_runs'] = runs
    if row.get('formula_sizes'):
        # Keys can contain text of deleted formulas. Keep only active entries.
        sizes = {}
        for key, size in obj(row['formula_sizes']).items():
            expression, sep, index = string(key, 16384).rpartition('\u241f')
            if sep and expression and index.isdigit() and expression in paragraph:
                sizes[key] = number(size, .1, 500)
        clean['formula_sizes'] = sizes
    return clean


def _realism(src, text):
    dst = fields(src, 'paragraph_indent error_rate line_waviness line_curve_up_mm line_curve_down_mm '
                 'left_jitter line_start_drift_mm spacing_variation compact_gap_mm compact_formula_spacing',
                 'hyphenation natural_typos compact_lines',
                 'strikethrough_style standalone_math_alignment')
    for key in ('variant_cycle', 'layout_seed', 'compact_seed'):
        if src.get(key) is not None:
            dst[key] = integer(src[key], -2**53, 2**53)
    if src.get('paragraph_styles'):
        dst['paragraph_styles'] = [_style(row, text_line) for row, text_line in
                                   zip(items(src['paragraph_styles'], 500_001), text.split('\n'))]
    if src.get('ink_ids'):
        book = obj(src['ink_ids'])
        ids = {k: integer(book[k]) for k in ('v', 'units', 'next', 'crc')}
        ids['runs'] = [integer(i) for i in items(book.get('runs'), 2_000_000)]
        check(ids['units'] == len(text.encode('utf-16-le')) // 2 and ids['v'] == 1
              and len(ids['runs']) % 2 == 0 and sum(ids['runs'][1::2]) == ids['units'])
        dst['ink_ids'] = ids
    if src.get('ink_studio'):
        opts = obj(src['ink_studio'])
        ink = fields(opts, 'loops tails flow')
        for key, high in (('tail_chance', 100), ('tail_limit_mm', 1.5), ('stroke_gap_mm', 1)):
            if opts.get(key) is not None:
                ink[key] = number(opts[key], 0, high)
        if opts.get('sizes'):
            ink['sizes'] = fields(opts['sizes'], 'cyrillic latin digits other')
        if opts.get('cjk_terms'):
            ink['cjk_terms'] = [string(word, 64) for word in items(opts['cjk_terms'], 4096)]
        # Match the layout engine, including the 100% cap and duplicate rule.
        ink['mix'] = [dict(font_id=font_id(fid), percent=pct)
                      for fid, pct in ink_studio.settings(opts)[1]]
        dst['ink_studio'] = ink
    return dst


def _vector(src):
    vector = fields(src, 'pen pitch', 'guide', 'type ext')
    if 'text' in src:
        vector['text'] = string(src['text'], 16384)
    if src.get('settings'):
        settings = src['settings']
        if vector.get('type') == 'cell-letters':
            cfg = fields(settings, 'step columns density stride fill', 'grid', 'kind')
            for key in ('seed', 'cycle'):
                if key in settings:
                    cfg[key] = integer(settings[key])
            if cfg.get('kind', 'hand') == 'hand':
                cfg['font_id'] = font_id(settings.get('font_id'))
        elif vector.get('type') == 'technical':
            cfg = fields(settings, 'height width_pct angle spacing_pct rotation', 'border', 'align')
        else:
            raise Problem('drawing')
        cfg['text'] = string(settings.get('text', ''))
        vector['settings'] = cfg
    return vector


def _object(kind, row, uid, assets):
    obj(row)
    if kind == 'tables':
        # The table editor already has a strict full-schema validator.
        return table_engine.normalize({**row, 'id': uid})
    item = fields(row, 'x y wrap_margin', 'wrap')
    item.update(id=uid, page=integer(row.get('page', 0), 0, 9999))
    for k in ('width', 'height'):
        if row.get(k) is not None:
            item[k] = number(row[k], .001, 1000 if kind == 'images' else 5000)
    if kind == 'images':
        check('width' in item and 'height' in item, 'image')
        item.update(fields(row, 'hatch_spacing hatch_angle contrast brightness threshold min_detail smoothing opacity',
                           'cutout cutout_previous_wrap invert', 'mode'))
        try:
            photo_studio._current_settings(item, item['width'], item['height'])
        except photo_studio.PhotoError as exc:
            raise Problem('image') from exc
        item['base64'] = assets.image(row)
        if row.get('ocrLayer', {}) and row['ocrLayer'].get('strokes'):
            item['ocrLayer'] = dict(strokes=assets.strokes(row['ocrLayer']['strokes'], True))
        if row.get('photo_caption'):
            item['photo_caption'] = fields(row['photo_caption'], 'size_mm height_mm', '', 'text align', 8192)
        if row.get('word'):
            item['word'] = fields(row['word'], 'page offset preceding_text x_mm y_mm width_mm height_mm',
                                  'inline', 'x_origin y_origin x_align y_align align')
    elif kind == 'sketches':
        item.update(fields(row, 'orig_width orig_height min_x min_y line_width', 'ocr_label', 'color'))
        item['strokes'] = assets.strokes(row.get('strokes', []))
        if row.get('ocr_label') and row.get('source_text'):
            item['source_text'] = string(row['source_text'], 32768)
        if row.get('vector'):
            item['vector'] = _vector(row['vector'])
    elif kind == 'formulas':
        item.update(fields(row, 'stroke_width'))
        item['latex'] = string(row.get('latex', ''), 16384)
    elif kind == 'graphs':
        item.update(fields(row, 'x_min x_max y_min y_max', 'show_axes show_grid show_ticks show_arrows show_labels'))
        item['expr'] = string(row.get('expr', ''), 4096)
    elif kind == 'code_blocks':
        item.update(fields(row, 'font_size_mm line_spacing_mm', 'show_border show_line_numbers', 'lang'))
        item['code_text'] = string(row.get('code_text', ''))
    return item


def project_data(src):
    """Project allowlist. No previous document ID, origin, controller or panel state."""
    doc = fields(src, 'marginLeft marginRight marginTop marginBottom',
                 'showRedMargins showRuler', 'gridType pagePreset')
    doc['version'] = '5.3'
    doc['text'] = string(src.get('text'))
    fid = font_id(src.get('fontId', 'font_01'))
    doc['fontId'] = 'font_01' if fid in ('default', 'handwriting_cyr') else fid
    for key, default in (('pageWidth', 210), ('pageHeight', 297), ('lineSpacing', 8), ('fontSize', 5.5)):
        doc[key] = number(src.get(key, default), .1, 500 if key == 'fontSize' else 2000)
    for side in ('Left', 'Right', 'Top', 'Bottom'):
        doc['margin' + side] = number(doc.get('margin' + side, 2), 0, 2000)
    check(doc['marginLeft'] + doc['marginRight'] < doc['pageWidth']
          and doc['marginTop'] + doc['marginBottom'] < doc['pageHeight'])
    doc['humanize'] = fields(src.get('humanize', {}),
                             'jitter_x jitter_y jitter_rot slant_degrees jitter_size waviness')
    doc['realism'] = _realism(src.get('realism', {}), doc['text'])
    doc['gridSettings'] = fields(src.get('gridSettings', {}),
                                 'rowStride lineStride cellMm ruleMm lineCount manualSpacing copybookHeight firstRule',
                                 'writeOnLines manualCompact copybook copybookSlant', 'lineMode')
    task = src.get('problemLayout')
    if task and obj(task).get('enabled') is True:
        doc['problemLayout'] = fields(task, 'top_margin intro_size intro_spacing given_size given_spacing width diagram_height',
                                      'enabled intro_compact given_compact',
                                      'intro given_label find_label given find solution_position', 100_000)
    assets = Assets()
    total = 0
    for key in OBJECTS:
        values = items(src.get(key, []), 5000)
        total += len(values)
        check(total <= 5000, 'large')
        doc[key] = []
        for index, row in enumerate(values):
            uid = key + '_' + str(index+1)
            doc[key].append(_object(key, row, uid, assets))
            if (key == 'images' and 'problemLayout' in doc and row.get('id') is not None
                    and row['id'] == task.get('diagram_image_id')):
                doc['problemLayout']['diagram_image_id'] = uid
    check(len(encode_json(doc)) <= 46*MIB, 'large')
    return doc, assets.flattened


def references(doc):
    yield doc, 'fontId', 'primary'
    for m in doc['realism'].get('ink_studio', {}).get('mix', []):
        yield m, 'font_id', 'mix'
    for sketch in doc['sketches']:
        cfg = sketch.get('vector', {}).get('settings', {})
        if cfg.get('font_id'):
            yield cfg, 'font_id', 'cells'


def rebind(doc, mapping):
    for parent, key, _ in references(doc):
        parent[key] = mapping[parent[key]]


def builtin(engine, fid, raw):
    if not BUILTIN.fullmatch(fid):
        return False
    # An installed personal font may shadow a bundled ID.
    return any(not user and value[1] == fid and value[2] is raw
               for (_, user), value in engine._font_files.items())


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _source(engine, doc):
    assigned, embedded, builtins = {}, {}, {}
    for parent, key, _ in references(doc):
        fid = parent[key]
        if fid in assigned:
            continue
        raw = engine.fonts.get(fid)
        check(raw is not None, 'missing')
        if builtin(engine, fid, raw):
            builtins[fid] = fingerprint(raw)
            assigned[fid] = fid
        else:
            check(len(embedded) < MAX_USER_FONTS, 'large')
            alias = 'embedded_' + str(len(embedded) + 1)
            embedded[alias] = clean_font(raw, alias)
            assigned[fid] = alias
    rebind(doc, assigned)
    return embedded, builtins


def _read(doc, src):
    requested = {row[key] for row, key, _ in references(doc)}
    raw, builtins = obj(src.get('fonts')), obj(src.get('builtins'))
    check(len(raw) <= MAX_USER_FONTS and len(builtins) <= 64, 'large')
    check(requested == set(raw) | set(builtins) and raw.keys().isdisjoint(builtins), 'dependencies')
    embedded = {}
    for fid, font in raw.items():
        check(re.fullmatch(r'embedded_[1-9]\d?', fid) and obj(font).get('id') == fid, 'dependencies')
        embedded[fid] = clean_font(font, fid)
    return embedded, builtins


def _bundled(engine, builtins):
    selected = {}
    for fid, signature in builtins.items():
        raw = engine.fonts.get(fid)
        check(raw and builtin(engine, fid, raw) and signature == fingerprint(raw), 'builtin')
        selected[fid] = raw
    return selected


def make_package(engine, source, importing):
    obj(source)
    if importing:
        check(source.get('format') == FORMAT and type(source.get('version')) is int
              and source['version'] == 1, 'format')
    title = label(source.get('title'))
    doc, flattened = project_data(source.get('project'))
    if importing:
        embedded, builtins = _read(doc, source)
        _bundled(engine, builtins)
    else:
        embedded, builtins = _source(engine, doc)
    package = dict(format=FORMAT, version=1, title=title, project=doc, fonts=embedded, builtins=builtins)
    check(len(encode_json(package)) <= MAX_BYTES, 'large')
    return package, flattened


def font_preview(fid, font, package, name):
    roles, pct = [], 0
    for row, key, role in references(package['project']):
        if row[key] == fid:
            if role not in roles:
                roles.append(role)
            if role == 'mix':
                pct += row['percent']
    glyphs = font['glyphs']
    chars = dict.fromkeys(k[0] for k in glyphs if k)
    variants, count = 0, 0
    for ch in chars:
        drawn = sum(1 for _ in ordered(glyphs, ch))
        count += int(drawn > 0)
        variants += drawn
    return dict(name=font.get('name') or fid, target=name, roles=roles, percent=pct,
                embedded=fid in package['fonts'], chars=count, variants=variants,
                licenses=[v for v in (credit(f) for f in [font, *font.get('additional_licenses', [])]) if v])


def page_image(layer, guides):
    w, h = layer['width'], layer['height']
    scale = 920 / max(w, h)
    width, height = max(1, round(w * scale)), max(1, round(h * scale))
    img = Image.new('RGB', (width, height), 'white')
    draw = ImageDraw.Draw(img)
    if guides['type'] in ('squared', 'lined', 'double'):
        n = math.floor((guides['last'] - guides['first']) / guides['step']) + 1
        for i in range(min(n, 2000)):
            y = (guides['first'] + i*guides['step']) * scale
            draw.line((0, y, width, y), fill='#dae3f0')
            if guides.get('type') == 'double':
                y -= guides['gap'] * scale
                draw.line((0, y, width, y), fill='#e7edf5')
        if guides['type'] == 'squared':
            for i in range(min(2000, math.floor(w/guides['step'])+1)):
                x = i * guides['step'] * scale
                draw.line((x, 0, x, height), fill='#dae3f0')
    if 'margin' in guides:
        x = guides['margin'] * scale
        draw.line((x, 0, x, height), fill='#f4a7b3')

    def coord(v):
        return max(-1e6, min(1e6, v*scale))

    for lines, color in ((layer.get('templates', []), '#8e9da7'), (layer['strokes'], '#193f89')):
        for line in lines:
            if line:
                draw.line([(coord(x), coord(y)) for x, y in line], fill=color,
                          width=max(1, min(3, round(scale*.4))))
    result = io.BytesIO()
    img.save(result, format='JPEG', quality=87, optimize=True, subsampling=0)
    if result.tell() > 265000:
        result = io.BytesIO()
        img.thumbnail((640, 640), Image.Resampling.LANCZOS)
        img.save(result, format='JPEG', quality=79, optimize=True)
    return 'data:image/jpeg;base64,' + base64.b64encode(result.getvalue()).decode('ascii')


def render(backend, package, index, state):
    """Compile into paper-space paths only, on the serialized layout worker."""
    from sheet_export import compile_layer
    import studio_cli
    doc = package['project']
    if not state:
        engine = copy(backend.font_engine)
        engine.fonts = {**_bundled(engine, package['builtins']), **package['fonts']}
        engine._font_files = {}
        local = SimpleNamespace(override_font=None, font_engine=engine,
                                _compile_document=backend._compile_document)
        options = SimpleNamespace(paper=None, size=None, margin=None, line_spacing=None)
        body = studio_cli.document(options, local, doc)
        grid = studio_cli.saved_grid(doc, body['page'])
        state.update(local=local, body=body, grid=grid)
    layer = compile_layer(state['local'], state['body'], index)
    check(layer['active'] == index and layer['total_pages'] > index, 'layout')
    return dict(page=index, pages=layer['total_pages'], image=page_image(layer, state['grid']),
                missing=''.join(layer.get('missing', []))[:150])


def destinations(engine, notes, package):
    known = {unicodedata.normalize('NFC', str(f.get('name', '')).strip()).casefold()
             for f in engine.fonts.values()}
    names = {fid: unique(f['name'], known) for fid, f in package['fonts'].items()}
    titles = set()
    if notes.root.exists():
        offset = 0
        while True:
            result = notes.run(dict(action='list', offset=offset))
            titles.update(item['title'].strip().casefold() for item in result['entries'])
            offset += len(result['entries'])
            if offset >= result['count'] or not result['entries']:
                break
    return unique(package['title'], titles, 100), names


def _safe_dir(path):
    info = path.lstat()
    check(stat.S_ISDIR(info.st_mode) and not path.is_symlink() and
          not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT, 'storage')
    return info


def _publish(engine, fonts, notes, record):
    """Create-only writes. No source path, title or uploaded ID becomes a filename."""
    if not fonts:
        return notes.run(record)['note']
    folder = Path(engine.user_fonts_dir).absolute()
    folder.mkdir(exist_ok=True)
    checked = _safe_dir(folder)
    with tempfile.TemporaryDirectory(prefix='.arcticnote-', dir=folder) as temp:
        prepared = []
        for font in fonts.values():
            fid = font['id']
            dest = folder / (fid + '.json')
            check(fid not in engine.fonts and not os.path.lexists(dest), 'changed', 409)
            path = Path(temp) / (fid + '.tmp')
            with path.open('xb') as f:
                f.write(encode_json(font))
                f.flush()
                os.fsync(f.fileno())
            prepared.append((path, dest, path.stat()))
        published = []
        try:
            for path, dest, created in prepared:
                check(os.path.samestat(checked, _safe_dir(folder)), 'storage')
                if os.name == 'nt':
                    os.rename(path, dest)  # CREATE_NEW semantics on Windows.
                else:
                    os.link(path, dest, follow_symlinks=False)
                published.append((dest, created))
            return notes.run(record)['note']
        except Exception:
            # Only roll back new files made by this one failed transaction.
            for dest, created in published:
                if os.path.samestat(checked, _safe_dir(folder)) and os.path.samestat(created, dest.lstat()):
                    dest.unlink()
            raise


class Transfer:
    """One bounded, short-lived preview per local app, consumed by confirmation."""
    def __init__(self, backend):
        self.backend = backend
        self.notes = notes_library.Notes(Path(backend.USER_FONTS_DIR).parent)
        self.clear()

    def clear(self):
        self.ticket = self.package = self.names = self.raw = None
        self.first = self.importing = None
        self.state = {}
        self.expires = 0

    def begin(self, data, importing):
        self.clear()
        engine = self.backend.font_engine
        package, flattened = make_package(engine, data, importing)
        doc = package['project']
        bundled = _bundled(engine, package['builtins'])
        if importing:
            target, names = destinations(engine, self.notes, package)
        else:
            names = {k: v['name'] for k, v in package['fonts'].items()}
            target = package['title']
        fonts = {**bundled, **package['fonts']}
        order = dict.fromkeys(row[key] for row, key, _ in references(doc))
        inventory = [font_preview(k, fonts[k], package, names.get(k)) for k in order]
        check(len(encode_json(inventory)) <= 4*MIB, 'large')
        self.raw = encode_json(package) if not importing else None
        self.package, self.names, self.importing = package, (target, names), importing
        self.ticket = secrets.token_urlsafe(24)
        self.expires = time.monotonic() + 900
        return dict(ticket=self.ticket, name=package['title'], target=target,
                    size=len(self.raw) if self.raw else None, flattened=flattened,
                    width=doc['pageWidth'], height=doc['pageHeight'], chars=len(doc['text']),
                    excerpt=doc['text'][:600], fonts=inventory,
                    objects={k: len(doc[k]) for k in OBJECTS})

    def verify(self, token):
        if time.monotonic() > self.expires:
            self.clear()
        check(self.ticket and self.ticket == token, 'expired', 409)

    def preview(self, index):
        index = integer(index, 0, 9999)
        if index == 0 and self.first:
            return self.first
        try:
            result = render(self.backend, self.package, index, self.state)
        except Exception as exc:
            raise Problem('layout') from exc
        if not index:
            self.first = result
        return result

    def download(self):
        check(self.importing is False and self.raw and self.first, 'expired', 409)
        return self.raw

    def commit(self):
        check(self.importing is True and self.first, 'expired', 409)
        backend, pkg, notes = self.backend, self.package, self.notes
        check(not (backend.serial_engine.is_streaming or backend.serial_engine.releasing or
                   getattr(backend.job_session, 'phase', None) == 'running'), 'printing', 409)
        engine = backend.font_engine
        engine.load_all_fonts()
        _bundled(engine, pkg['builtins'])
        check(destinations(engine, notes, pkg) == self.names, 'changed', 409)
        title, names = self.names
        remap = {k: k for k in pkg['builtins']}
        fonts = {}
        for key, font in pkg['fonts'].items():
            fid = 'user_note_' + uuid.uuid4().hex
            check(fid not in remap.values(), 'changed', 409)
            fonts[key] = dict(font, id=fid, name=names[key], is_user=True)
            remap[key] = fid
        # A new library identity keeps history and recovery separate, even when
        # opening a second copy in the very profile it was exported from.
        doc = json.loads(encode_json(pkg['project']))
        rebind(doc, remap)
        doc['documentId'] = str(uuid.uuid4())
        doc['timestamp'] = int(time.time()*1000)
        check(notes_library._clean(doc) == doc, 'invalid')
        record = dict(action='save', title=title, project=doc, thumbnail=self.first['image'], page=0)
        self.clear()
        note = _publish(engine, fonts, notes, record)
        if fonts:
            engine.load_all_fonts()
        return dict(note={**note, 'head': note['version']}, added=len(fonts))


def install(app, backend):
    transfer = Transfer(backend)
    lock = asyncio.Lock()
    headers = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'}
    timer = None

    def forget(ticket):
        nonlocal timer
        if transfer.ticket != ticket:
            return
        if lock.locked():
            timer = asyncio.get_running_loop().call_later(2, forget, ticket)
        else:
            transfer.clear()

    async def render_page(index):
        return await asyncio.get_running_loop().run_in_executor(
            backend._layout_worker, transfer.preview, index)

    async def execute(action, raw):
        nonlocal timer
        try:
            body = await asyncio.to_thread(read_json, raw)
        except Exception as exc:
            raise Problem('format') from exc
        if action in ('inspect', 'export'):
            if timer:
                timer.cancel()
            try:
                result = await asyncio.to_thread(transfer.begin, body, action == 'inspect')
                result.update(await render_page(0))
            except Exception:
                transfer.clear()
                raise
            timer = asyncio.get_running_loop().call_later(905, forget, transfer.ticket)
        else:
            transfer.verify(body.get('ticket'))
            if action == 'cancel':
                transfer.clear()
                result = {}
            elif action == 'page':
                result = await render_page(body.get('page'))
            else:
                check(body.get('confirm') is True, 'consent')
                if action == 'download':
                    return web.Response(body=transfer.download(), content_type='application/json', headers=headers)
                result = await asyncio.to_thread(transfer.commit)
        return web.json_response(dict(success=True, **result), headers=headers)

    async def api(request):
        try:
            action = request.query.get('action')
            check(len(request.query) == 1 and action in ('inspect', 'export', 'download', 'page', 'commit', 'cancel'))
            check(request.content_type == 'application/json' and 'Content-Encoding' not in request.headers)
            limit = MAX_BYTES if action in ('inspect', 'export') else 1024
            check(request.content_length is not None and 0 < request.content_length <= limit, 'large', 413)
            async with lock:
                data = await request.read()
                result = await execute(action, data)
                return result
        except Problem as ex:
            code, status = ex.code, ex.status
        except (OSError, notes_library.Problem):
            code, status = 'storage', 503
        except (TypeError, ValueError, KeyError, AttributeError, IndexError, OverflowError, RecursionError):
            code, status = 'invalid', 400
        return web.json_response(dict(success=False, code=code), status=status, headers=headers)

    async def close(_):
        if timer:
            timer.cancel()
        transfer.clear()
    app.router.add_post('/api/portable-note', api)
    app.on_cleanup.append(close)
