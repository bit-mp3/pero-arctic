"""Local, data-only exchange of GFont and VecScribe StrokeFont v1.

Independently implemented from public data records. Never extract a ZIP, open
a path supplied by a font, contact another app, execute helpers or send motion.
"""
import asyncio
import base64
import collections
import io
import json
import math
import re
import statistics
import struct
import time
import uuid
import zipfile
import zlib

from pathlib import Path
from aiohttp import web
from studio_tools import clean_glyph, visible


MAX_FILE = 16 * 1024 * 1024
MAX_PACKED = 32 * 1024 * 1024
MAX_POINTS = 500_000
MAX_GLYPHS = 4096
MAX_VARIANT = 12000
MAX_FORMS = 512
POSITIONS = {'start': 'initial', 'middle': 'medial', 'end': 'final', 'single': 'isolated'}
CAP = 20
META = 'arctic-paths-v1'
POINT = struct.Struct('>ff')
HEADER = struct.Struct('>HI')
FLAGS = struct.Struct('>I')
ENTRY = re.compile(r'([1-9][0-9]{0,4})|openhand/([1-9][0-9]{0,4})\.(forms|pen)\.json')
ERRORS = {
    'size': ('Файл слишком большой или содержит слишком много точек.',
             'The file is too large or contains too many points.'),
    'zip': ('Выберите обычный GFont без защиты и посторонних записей.',
            'Choose a plain GFont without encryption or unrelated files.'),
    'record': ('Некорректная запись символа. Проверьте формат и координаты.',
               'Invalid character record. Check the format and coordinates.'),
    'json': ('Нужен StrokeFont версии 1 с однолинейными символами.',
             'Choose a version 1 StrokeFont with single-line glyphs.'),
    'select': ('В выбранном наборе нет доступных букв или знаков.',
               'No available characters in this selection.'),
    'file': ('Выберите файл .gfont, .strokefont или .json.',
             'Choose a .gfont, .strokefont or .json file.'),
    'source': ('Выберите сохранённый почерк или нарисуйте буквы в конструкторе.',
               'Choose a saved style or draw letters in the builder.'),
    'ticket': ('Сначала обновите предпросмотр.', 'Refresh the preview first.'),
    'name': ('Введите название почерка без специальных символов.',
             'Enter a style name without special characters.'),
    'save': ('Почерк не сохранён. Проверьте папку почерков.',
             'Style was not saved. Check your handwriting folder.'),
}


class Problem(ValueError):
    pass


def require(ok, code='record'):
    if not ok:
        raise Problem(code)


def number(n, limit=1_000_000):
    require(type(n) in (float, int) and -limit <= n <= limit and math.isfinite(n))
    return n


def positive(n, limit=1_000_000):
    require(number(n, limit) > 0)
    return n


def label(value):
    require(isinstance(value, str) and 1 <= len(value.strip()) <= 80 and
            not re.search(r'[<>"\\/:*?|]', value) and
            all(c == ' ' or visible(c) for c in value), 'name')
    return value.strip()


def allowed(text):
    require(isinstance(text, str) and len(text) <= 50000, 'size')
    chars = ''.join(dict.fromkeys(c for c in text if visible(c)))
    require(not text.strip() or chars, 'select')
    require(len(chars) <= MAX_GLYPHS, 'size')
    return chars


def key_for(ch, slot):
    return ch if slot == 1 else ch + '_v' + str(slot)


def copy_hints(src, target, primary):
    """Keep local overrides separate from source placement and neighbour hints."""
    if 'position' in src:
        value = src['position']
        if value == 'single':
            value = 'isolated'
        target['position'] = value if value in ('any', *POSITIONS.values()) else 'any'
    if isinstance(src.get('context'), dict):
        context = {}
        for side in ('before', 'after'):
            value = src['context'].get(side, '')
            if isinstance(value, str) and len(value) <= 4 and all(visible(c) or c == ' ' for c in value):
                context[side] = value
            else:
                context[side] = ''
        target['context'] = context
    for key in ('leadIn', 'lift'):
        if key in src and src[key] is not None:
            target[key] = number(src[key])
    if primary and isinstance(src.get('word_positions'), dict):
        roles = {k: i for k in POSITIONS if type(i := src['word_positions'].get(k)) is int
                 and 0 <= i <= MAX_FORMS}
        if roles:
            target['word_positions'] = roles
    return target


def ordered(entries, ch):
    """Slots 2 and 3 consume inline forms only when the explicit key is absent."""
    def usable(g):
        return isinstance(g, dict) and any(g.get('strokes') or ()) and g.get('_inheritsFirst') is not True
    base = entries.get(ch)
    if usable(base):
        yield 1, base
    extra = base.get('variants') if isinstance(base, dict) else None
    # Empty dictionaries reserve a form number in sparse SVG imports. Skip
    # their geometry after resolving the slot, never while enumerating it.
    inline = (g for g in extra if isinstance(g, dict)) if isinstance(extra, list) else iter(())
    for slot in (2, 3):
        key = key_for(ch, slot)
        g = entries[key] if key in entries else next(inline, None)
        if usable(g):
            yield slot, g
    for slot, g in enumerate(inline, 4):
        if usable(g):
            yield slot, g


def encode_json(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')


def read_json(raw):
    def pairs(items):
        obj = dict(items)
        require(len(items) == len(obj), 'json')
        return obj

    def reject(_):
        raise Problem('json')

    try:
        val = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=pairs, parse_constant=reject)
        require(isinstance(val, dict), 'json')
        return val
    except (ValueError, RecursionError, OverflowError) as exc:
        raise Problem('json') from exc


def credit(data):
    """Retain the license and origin as inert text, never arbitrary object keys."""
    out = {}
    for prop in ('license', 'license_text', 'copyright', 'author', 'source'):
        value = data.get(prop)
        if isinstance(value, str):
            require(len(value) <= (80000 if prop in ('license_text', 'copyright') else 1500), 'size')
            require(not re.search(r'[\ud800-\udfff\x00]', value))
            out[prop] = value
        elif prop == 'source' and isinstance(value, dict):
            keys = ('repository', 'revision', 'directory', 'filename', 'name',
                    'sha256', 'license_sha256', 'conversion')
            out[prop] = {k: v for k in keys if isinstance(v := value.get(k), str) and
                         len(v) <= 480 and not re.search(r'[\ud800-\udfff\x00]', v)}
    return out


def all_credits(data):
    """Keep distinct notices when a single font was assembled from several sources."""
    out=credit(data)
    extra=data.get('additional_licenses') or []
    require(isinstance(extra,list) and len(extra)<=15,'size')
    notices=[]
    for record in extra:
        require(isinstance(record,dict))
        clean=credit(record)
        if (any(clean.get(k) for k in ('license','license_text','copyright'))
                and clean!=out and clean not in notices):
            notices.append(clean)
    if notices:
        out['additional_licenses']=notices
        require(len(json.dumps(out,ensure_ascii=False).encode())<=1024*1024,'size')
    return out


class Budget:
    def __init__(self):
        self.points = 0

    def take(self, n):
        self.points += n
        require(0 < n <= MAX_VARIANT and self.points <= MAX_POINTS, 'size')


def binary_record(raw, cp, budget):
    require(len(raw) >= 10)
    char, count = HEADER.unpack_from(raw)
    require(char == cp and count % 2 == 0 and len(raw) == 10 + count // 2 * 9)
    points = count // 2
    tail = HEADER.size + POINT.size * points
    require(FLAGS.unpack_from(raw, tail)[0] == points)
    if not points:
        return []
    budget.take(points)
    flags = raw[tail + FLAGS.size:]
    require(flags[0] == 0)
    lines = []
    for i, flag in enumerate(flags):
        require(flag in (0, 1))
        if not flag:
            lines.append([])
        x, y = POINT.unpack_from(raw, HEADER.size + POINT.size * i)
        lines[-1].append([number(x), number(y)])
    return lines


def form_record(form):
    require(isinstance(form, dict))
    lines = form.get('strokes')
    require(isinstance(lines, list) and lines)
    require(all(isinstance(line, list) and line for line in lines))
    require(sum(len(line) for line in lines) <= MAX_VARIANT, 'size')
    result = []
    for line in lines:
        stroke = []
        for point in line:
            require(isinstance(point, dict))
            stroke.append([number(point.get('x')), number(point.get('y'))])
        result.append(stroke)
    return result


def same_shape(a, b):
    # The binary member uses float32, while the corresponding JSON keeps
    # more digits. A matching primary must not use a second variant slot.
    return (len(a) == len(b) and all(len(x) == len(y) for x, y in zip(a, b)) and
            all(math.isclose(s, t, rel_tol=1e-6, abs_tol=.0001)
                for x, y in zip(a, b) for p, q in zip(x, y) for s, t in zip(p, q)))


def members(data):
    require(22 <= len(data) <= MAX_FILE, 'size')
    # Bound central-directory work before asking zipfile to enumerate it.
    pos = data.rfind(b'PK\x05\x06', max(0, len(data) - 65557))
    require(pos >= 0 and pos + 22 <= len(data), 'zip')
    disk, first, n, total, size, offset, comment = struct.unpack_from('<HHHHIIH', data, pos + 4)
    require(not disk and not first and n == total and offset + size == pos and
            pos + 22 + comment == len(data), 'zip')
    require(0 < total <= MAX_GLYPHS * 3 + 1 and size <= 3_000_000, 'size')
    outputs = {}
    total_size = 0
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            require(len(archive.infolist()) == total, 'zip')
            for info in archive.infolist():
                require(info.orig_filename == info.filename and not info.flag_bits & (1 | 64)
                        and info.compress_type in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)
                        and info.volume == 0, 'zip')
                if info.filename == 'openhand/' and not info.file_size:
                    continue
                match = ENTRY.fullmatch(info.filename)
                require(match, 'zip')
                cp = int(match[1] or match[2])
                kind = match[3] or 'base'
                require(0 < cp <= 65535 and not 0xD800 <= cp <= 0xDFFF, 'zip')
                record = outputs.setdefault(chr(cp), {})
                require(kind not in record, 'zip')
                total_size += info.file_size
                require(len(outputs) <= MAX_GLYPHS and total_size <= MAX_PACKED and
                        0 < info.file_size <= (110000 if kind == 'base' else 4_000_000), 'size')
                # No extraction. Reading through EOF also validates the member CRC.
                raw = archive.read(info)
                require(len(raw) == info.file_size, 'zip')
                record[kind] = raw
    except (zipfile.BadZipFile, RuntimeError, EOFError, OSError, UnicodeError,
            zlib.error, NotImplementedError, struct.error) as exc:
        raise Problem('zip') from exc
    return outputs


def gfont_data(data, stats):
    records, meta = {}, {}
    budget = Budget()
    files_by_char = members(data)
    base = {}
    # Reserve room for every primary before accepting optional context forms.
    for ch, files in files_by_char.items():
        require('base' in files, 'zip')
        base[ch] = binary_record(files['base'], ord(ch), budget)
    for ch, files in files_by_char.items():
        lines = base[ch]
        forms = [(lines, {})] if lines else []
        matched = False
        if 'forms' in files:
            obj = read_json(files['forms'])
            require(type(obj.get('version')) is int and obj['version'] == 1 and
                    isinstance(obj.get('forms'), list))
            if isinstance(obj.get('arctic'), dict) and obj['arctic'].get('format') == META:
                require(not meta)
                meta = obj['arctic']
            stats['limited'] += max(0, len(obj['forms']) - MAX_FORMS)
            for form in obj['forms'][:MAX_FORMS]:
                current = form_record(form)
                if any('pressure' in p or 'time' in p for line in form['strokes'] for p in line):
                    stats['pen'] = True
                if lines and not matched and same_shape(lines, current):
                    forms[0] = (current, form)
                    matched = True
                else:
                    count = sum(map(len, current))
                    if len(forms) >= MAX_FORMS or budget.points + count > MAX_POINTS:
                        stats['limited'] += 1
                        continue
                    budget.take(count)
                    forms.append((current, form))
        if 'pen' in files:
            stats['pen'] = True
        if not visible(ch) or not forms:
            stats['skipped'] += 1
            continue
        records[ch] = forms
    return records, meta


def stroke_data(data, stats):
    obj = read_json(data)
    require(obj.get('format') == 'strokefont' and type(obj.get('version')) is int and
            obj['version'] == 1 and isinstance(obj.get('glyphs'), dict), 'json')
    units = positive(obj.get('units'))
    require(len(obj['glyphs']) <= MAX_GLYPHS, 'size')
    records = {}
    meta = obj.get('arctic')
    if not isinstance(meta, dict) or meta.get('format') != META:
        meta = {}
    meta = {**all_credits(obj), **meta, 'units': units}
    details = meta.get('metrics', {})
    require(isinstance(details, dict))
    budget = Budget()
    for ch, strokes in obj['glyphs'].items():
        require(len(ch) == 1 and isinstance(strokes, list), 'json')
        if not visible(ch) or not strokes:
            stats['skipped'] += 1
            continue
        lines = []
        size = 0
        for line in strokes:
            require(isinstance(line, list) and line and len(line) % 2 == 0, 'json')
            size += len(line) // 2
            require(size <= MAX_VARIANT, 'size')
            lines.append([[number(line[i]), number(line[i + 1])] for i in range(0, len(line), 2)])
        budget.take(size)
        details_for_char = details.get(ch, {})
        require(isinstance(details_for_char, dict))
        records[ch] = [(lines, {'arctic': details_for_char})]
    return records, meta


def extents(lines):
    points = [p for stroke in lines for p in stroke]
    return min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)


def metrics(records, meta, kind, stats):
    if meta.get('format') == META:
        cap = positive(meta.get('cap_height'), 160)
        return cap, 0, cap / (320 if kind == 'gfont' else meta['units'])
    # Measure the complete source before filtering. The same small 'g' should
    # keep its descender even if the user imports just this one character.
    boxes = {ch: extents(rows[0][0]) for ch, rows in records.items()}
    reference = 'HEНПАКВТШМБЕКЛРСAPBFRMTNWXYZ018'
    guides = [boxes[ch] for ch in dict.fromkeys(reference) if ch in boxes and boxes[ch][3] > boxes[ch][1]]
    if not guides:
        guides = [b for ch, b in boxes.items() if ch.isupper() and b[3] > b[1]]
    if guides:
        height = statistics.median(b[3] - b[1] for b in guides)
        baseline = statistics.median(b[3] for b in guides) if kind == 'gfont' else 0
    elif kind == 'strokefont':
        baseline, height = 0, meta['units']
    else:
        stats['estimate'] = True
        fallback = [b for ch, b in boxes.items() if ch.islower() and b[3] > b[1]]
        if fallback:
            height = statistics.median(b[3] - b[1] for b in fallback) / .7
            baseline = statistics.median(b[3] for b in fallback)
        else:
            height, baseline = 320, 0
    return CAP, baseline, CAP / positive(height, 2_000_000)


def converted(lines, form, scale, baseline, cap, own, shift):
    left, _, right, _ = extents(lines)
    x0 = number(form.get('originX', left))
    width = max(cap * .2, (right - left) * scale + cap * .08)
    if 'advance' in form:
        width = positive(form['advance']) * scale
    info = form.get('arctic', {}) if own else {}
    require(isinstance(info, dict))
    if own:
        x0 = 0
        width = positive(info.get('width', width), 160)
    def convert(p):
        return [round((p[0] - x0) * scale, 6), round((baseline - p[1]) * scale + shift, 6)]
    raw = dict(info, width=round(width, 6), strokes=[[convert(p) for p in line] for line in lines])
    if not own:
        for name, anchor in (('entry', 'in_point'), ('exit', 'out_point')):
            item = form.get(name)
            if isinstance(item, dict):
                i = item.get('stroke')
                require(type(i) is int and 0 <= i < len(lines) and item.get('end') in ('start', 'end'))
                raw[anchor] = convert(lines[i][0 if item['end'] == 'start' else -1])
    elif shift:
        for side in ('in_point', 'out_point', 'join_in', 'join_out'):
            a = raw.get(side)
            for p in (a.get('point'), a.get('handle')) if isinstance(a, dict) else (a,):
                if p is not None:
                    require(isinstance(p, list) and len(p) == 2)
                    p[1] = number(p[1]) + shift
    return clean_glyph(raw)


def decode(data, kind, characters='', shift=0):
    """Return a separate Arctic font and structured progress/warning counters."""
    require(isinstance(data, bytes) and 0 < len(data) <= MAX_FILE, 'size')
    require(kind in ('gfont', 'strokefont'), 'file')
    desired = allowed(characters)
    shift = number(shift, 15)
    stats = collections.Counter()
    records, meta = gfont_data(data, stats) if kind == 'gfont' else stroke_data(data, stats)
    require(records, 'select')
    cap, baseline, scale = metrics(records, meta, kind, stats)
    shift *= cap / CAP
    own = meta.get('format') == META
    glyphs = {}
    budget = Budget()
    keep = []
    for ch in desired or records:
        if ch not in records:
            continue
        keep.append(ch)
        for i, (lines, form) in enumerate(records[ch], 1):
            glyph = converted(lines, form, scale, baseline, cap, own, shift)
            hints = form.get('arctic', {}) if own else form
            copy_hints(hints, glyph, i == 1)
            budget.take(sum(len(line) for line in glyph['strokes']))
            if i <= 3:
                glyphs[key_for(ch, i)] = glyph
            else:
                glyphs[ch].setdefault('variants', []).append(glyph)
        stats['maximum'] = max(stats['maximum'], len(records[ch]))
        stats['variants'] += len(records[ch])
    require(glyphs, 'select')
    stats.update({'points': budget.points, 'count': len(keep)})
    stats['missing'] = ''.join(c for c in desired if c not in records)
    font = dict(name='Arctic', is_user=True, glyphs=glyphs, cap_height=cap, **all_credits(meta))
    font['default_width'] = positive(meta.get('default_width', 12), 160) if own else 12
    font['descender'] = number(meta.get('descender', -10), 160) if own else -10
    font['cursive_enabled'] = own and meta.get('cursive_enabled') is True
    if own:
        special = meta.get('custom_symbols', [])
        require(isinstance(special, list))
        special = [ch for ch in special if visible(ch) and ch in glyphs]
    else:
        special = [ch for ch in keep if not re.fullmatch('[A-Za-zА-Яа-яЁё0-9]', ch)]
    font['custom_symbols'] = list(dict.fromkeys(special))
    return font, dict(stats)


def collect(font, kind, characters, variant, stats):
    require(isinstance(font, dict) and isinstance(font.get('glyphs'), dict), 'source')
    require(type(variant) is int and 1 <= variant <= MAX_FORMS)
    desired = allowed(characters)
    entries = font['glyphs']
    require(len(entries) <= MAX_GLYPHS * 4, 'size')
    chars = dict.fromkeys(k[0] for k in entries if isinstance(k, str) and k and visible(k[0])
                          and (len(k) == 1 or k[1:] in ('_v2', '_v3')))
    choices = {}
    budget = Budget()
    for ch in desired or chars:
        if ord(ch) > 65535 and kind == 'gfont':
            stats['bmp'] += 1
            continue
        variants = {}
        for i, g in ordered(entries, ch):
            if i > MAX_FORMS:
                stats['limited'] += 1
                continue
            variants[i] = g
        if not variants:
            continue
        stats['maximum'] = max(stats['maximum'], max(variants))
        if kind == 'strokefont':
            if variant not in variants:
                stats['fallback'] += 1
            stats['extra'] += len(variants) - 1
            i = variant if variant in variants else next(iter(variants))
            choices[ch] = [(i, variants[i])]
        else:
            choices[ch] = list(variants.items())
    selected = {}
    remap = collections.defaultdict(dict)
    # Keep one complete form per character when the file reaches the point limit.
    for primary in (True, False):
        for ch, forms in choices.items():
            for slot, raw in (forms[:1] if primary else forms[1:]):
                glyph = clean_glyph(raw)
                require(glyph['strokes'])
                count = sum(map(len, glyph['strokes']))
                if not primary and budget.points + count > MAX_POINTS:
                    stats['limited'] += 1
                    continue
                budget.take(count)
                copy_hints(raw, glyph, primary and kind == 'gfont')
                selected.setdefault(ch, []).append(glyph)
                remap[ch][slot] = len(selected[ch])
    if kind == 'gfont':
        for ch, glyphs in selected.items():
            hints = entries.get(ch)
            if not isinstance(hints, dict) or not isinstance(hints.get('word_positions'), dict):
                continue
            roles = {}
            for role, index in hints['word_positions'].items():
                if role in POSITIONS and type(index) is int and (index == 0 or index in remap[ch]):
                    roles[role] = remap[ch].get(index, 0)
            if roles:
                glyphs[0]['word_positions'] = roles
            else:
                glyphs[0].pop('word_positions', None)
    require(selected, 'select')
    require(len(selected) <= MAX_GLYPHS, 'size')
    stats.update({'count': len(selected), 'variants': sum(map(len, selected.values())), 'points': budget.points})
    stats['missing'] = ''.join(c for c in desired if c not in selected)
    return selected


def export_meta(font, records):
    cap = positive(font.get('cap_height', 20), 160)
    require(cap >= .1)
    symbols = font.get('custom_symbols') or []
    require(isinstance(symbols, list))
    return dict(format=META, cap_height=cap,
                descender=number(font.get('descender', -10), 160),
                default_width=positive(font.get('default_width', 12), 160),
                cursive_enabled=font.get('cursive_enabled') is True,
                custom_symbols=[c for c in symbols if visible(c) and c in records], **all_credits(font))


def detail(glyph):
    return {k: v for k, v in glyph.items() if k != 'strokes'}


def write_forms(ch, glyphs, scale):
    flags = bytearray()
    coords = bytearray()
    forms = []
    for index, g in enumerate(glyphs):
        strokes = []
        for line in g['strokes']:
            pts = []
            for i, (x, y) in enumerate(line):
                x, y = round(x * scale, 6), round(-y * scale, 6)
                pts.append({'x': x, 'y': y})
                if index == 0:
                    flags.append(int(i != 0))
                    coords.extend(POINT.pack(x, y))
            strokes.append(pts)
        roles = [position for key, position in POSITIONS.items()
                 if glyphs[0].get('word_positions', {}).get(key) == index + 1]
        position = roles[0] if len(roles) == 1 else g.get('position', 'any')
        form = dict(strokes=strokes, position=position, originX=0,
                    advance=round(g['width'] * scale, 6), arctic=detail(g))
        for prop in ('context','leadIn','lift'):
            if prop in g:
                form[prop] = g[prop]
        for prop, anchor in (('entry', 'in_point'), ('exit', 'out_point')):
            pt = g.get(anchor)
            if pt is not None:
                for i, line in enumerate(g['strokes']):
                    if pt == line[0] or pt == line[-1]:
                        form[prop] = {'stroke': i, 'end': 'start' if pt == line[0] else 'end'}
                        break
        forms.append(form)
    binary = HEADER.pack(ord(ch), len(flags) * 2) + coords + FLAGS.pack(len(flags)) + flags
    return binary, dict(version=1, forms=forms)


def write_gfont(records, meta):
    output = io.BytesIO()
    total = 0
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=5) as archive:
        for i, (ch, glyphs) in enumerate(records.items()):
            binary, obj = write_forms(ch, glyphs, 320 / meta['cap_height'])
            if not i:
                obj['arctic'] = meta
            forms = encode_json(obj)
            total += len(binary) + len(forms)
            require(total <= MAX_PACKED and len(forms) <= 4_000_000, 'size')
            for path, data in ((str(ord(ch)), binary), (f'openhand/{ord(ch)}.forms.json', forms)):
                info = zipfile.ZipInfo(path)
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, data)
    return output.getvalue()


def write_strokefont(records, meta, name):
    s = 1000 / meta['cap_height']
    glyphs = {}
    meta['metrics'] = {}
    for ch, (g,) in records.items():
        glyphs[ch] = [[v for x, y in path for v in (round(x * s), round(-y * s))] for path in g['strokes']]
        meta['metrics'][ch] = detail(g)
    source = meta.get('source')
    if isinstance(source, dict):
        source = ' · '.join(source[k] for k in ('repository', 'name', 'revision') if source.get(k))
    return encode_json(dict(format='strokefont', version=1, name=name, units=1000,
                            license=meta.get('license', ''), source=source or 'Arctic',
                            glyphs=glyphs, arctic=meta))


def encode(font, kind, characters='', variant=1):
    """Return a file, export counts and the chosen native glyphs for preview."""
    require(kind in ('gfont', 'strokefont'), 'file')
    stats = collections.Counter()
    records = collect(font, kind, characters, variant, stats)
    meta = export_meta(font, records)
    if kind == 'gfont':
        data = write_gfont(records, meta)
    else:
        data = write_strokefont(records, meta, label(font.get('name') or 'Arctic'))
    require(len(data) <= MAX_FILE, 'size')
    return data, dict(stats), records



def proof(records, requested):
    sample = []
    remaining = 24000
    order = dict.fromkeys((requested or 'АБЁЖабвуярдAgHxq10°') + ''.join(records))
    for ch in order:
        if ch not in records:
            continue
        for i, g in enumerate(records[ch], 1):
            count = sum(map(len, g['strokes']))
            if len(sample) >= 24 or count > remaining:
                break
            sample.append(dict(ch=ch, slot=i, lines=g['strokes']))
            remaining -= count
        if len(sample) >= 24 or remaining <= 0:
            break
    return sample


def preview(body, native=None):
    """Build the exact byte payload now. A later commit cannot change its source."""
    kind = body.get('kind')
    desired = allowed(body.get('characters', ''))
    if body.get('direction') == 'import':
        raw = body.get('file')
        require(isinstance(raw, str) and len(raw) <= 23 * 1024 * 1024, 'size')
        try:
            raw = base64.b64decode(raw, validate=True)
        except ValueError as exc:
            raise Problem('file') from exc
        font, stats = decode(raw, kind, desired, body.get('shift', 0))
        data = encode_json(font)
        require(len(data) <= MAX_PACKED, 'size')
        glyphs = font['glyphs']
        records = {ch: [glyph for _, glyph in ordered(glyphs, ch)] for ch in glyphs if len(ch) == 1}
        mode = 'add'
    else:
        require(body.get('direction') == 'export', 'source')
        font = native if native is not None else body.get('draft')
        data, stats, records = encode(font, kind, desired, body.get('variant', 1))
        mode = 'download'
    return (mode, kind, data), dict(stats=stats, size=len(data), cap=font.get('cap_height', 20),
                                    sample=proof(records, desired), license=credit(font).get('license', ''))


class Prepared:
    """Bounded, process-local previews. Only the exact prepared object is committed."""
    def __init__(self):
        self.items = collections.OrderedDict()

    def put(self, result):
        token = uuid.uuid4().hex
        self.items[token] = (time.monotonic(), *result)
        while len(self.items) > 8 or sum(len(v[3]) for v in self.items.values()) > MAX_PACKED * 2:
            self.items.popitem(last=False)
        return token

    def get(self, body):
        token = body.get('ticket')
        require(isinstance(token, str) and token in self.items and body.get('confirm') is True, 'ticket')
        stamp, action, kind, data = self.items[token]
        require(action == body.get('action') and time.monotonic() - stamp <= 900, 'ticket')
        del self.items[token]
        return kind, data


def save_new(engine, font, name):
    """Never use imported filenames, paths or IDs as a local storage key."""
    engine.load_all_fonts()
    names = {str(f.get('name', '')).strip().casefold() for f in engine.fonts.values()}
    name = label(name)
    font['name'] = name
    suffix = 2
    while font['name'].casefold() in names:
        font['name'] = f'{name[:70]} ({suffix})'
        suffix += 1
    font['id'] = fid = 'user_exchange_' + uuid.uuid4().hex
    target = Path(engine.user_fonts_dir) / (fid + '.json')
    require(fid not in engine.fonts and not target.exists() and not target.is_symlink(), 'save')
    font['is_user'] = True
    if 'author' in font:
        font['author'] = re.sub(r'[<>"&]', '', font['author'])[:120]
    try:
        engine.save_user_font(font)
    except (OSError, ValueError) as exc:
        raise Problem('save') from exc
    return dict(name=font['name'], id=fid)


def install(app, backend):
    pending = Prepared()
    queue = asyncio.Semaphore(1)

    async def api(request):
        lang = 0
        try:
            require(request.content_length is not None and 0 < request.content_length <= 24 * 1024 * 1024, 'size')
            async with queue:
                body = await request.json()
                require(isinstance(body, dict), 'file')
                lang = int(body.get('lang') == 'en')
                action = body.get('action')
                if action == 'preview':
                    native = None
                    if body.get('direction') == 'export' and 'id' in body:
                        # Use an exact ID, never the default-font fallback.
                        fid = body['id']
                        require(isinstance(fid, str) and fid in backend.font_engine.fonts, 'source')
                        native = backend.font_engine.fonts[fid]
                    result, details = await asyncio.to_thread(preview, body, native)
                    return web.json_response(dict(success=True, ticket=pending.put(result), **details))
                if action == 'add':
                    name = label(body.get('name'))
                    _, payload = pending.get(body)
                    font = await asyncio.to_thread(json.loads, payload)
                    saved = save_new(backend.font_engine, font, name)
                    return web.json_response(dict(success=True, **saved))
                if action == 'download':
                    kind, data = pending.get(body)
                    return web.Response(body=data, content_type='application/octet-stream',
                                        headers={'Content-Disposition': 'attachment; filename="Arctic.' + kind + '"',
                                                 'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store'})
                raise Problem('file')
        except (ValueError, KeyError, TypeError, RecursionError, AttributeError,
                IndexError, OverflowError, OSError, ZeroDivisionError, struct.error) as exc:
            key = str(exc) if isinstance(exc, Problem) else 'record'
            return web.json_response(dict(success=False, error=ERRORS.get(key, ERRORS['record'])[lang]), status=400)

    app.router.add_post('/api/font-exchange', api)

