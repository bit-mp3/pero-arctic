"""Portable writing presets. Only scalar style fields, no commands or paths."""
import json
import math
import re

from studio_settings import subject

MAX_BYTES = 256 * 1024
_NUMBER = re.compile(r'[+-]?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?', re.ASCII)


def template(name='Arctic'):
    return subject(dict(name=name, fontId='font_01', fontName='1', fontSize=5,
                        paper={'pagePreset': 'A4', 'showRedMargins': False},
                        humanize={}, realism={}))


def _tables(data):
    return {'': data, 'paper': data['paper'], 'paper.gridSettings': data['paper']['gridSettings'],
            'humanize': data['humanize'], 'realism': data['realism']}


def dumps(data):
    """Emit the complete canonical subject as a small, editable TOML document."""
    normalized = subject(data)
    lines = ['arctic_style = 1']
    for section, values in _tables(normalized).items():
        if section:
            lines.extend(['', '[' + section + ']'])
        for key, value in values.items():
            if not isinstance(value, dict):
                if isinstance(value, str) and any(c in value for c in '\x7f\u0085\u2028\u2029'):
                    raise ValueError('Unsupported character in writing preset.')
                lines.append(key + ' = ' + json.dumps(value, ensure_ascii=False, allow_nan=False))
    return ('\n'.join(lines) + '\n').encode('utf-8')


def _scalar(value, ini=False):
    if ini:
        value = value.strip().strip('"')
        if value.lower() in ('true', 'false'):
            return value.lower() == 'true'
        if value in ('A4', 'A5', 'Letter', 'Vertical', 'Horizontal', 'StandardPaper'):
            return value
    if value in ('true', 'false'):
        return value == 'true'
    if _NUMBER.fullmatch(value) and len(value) < 60:
        number = float(value)
        if math.isfinite(number):
            return number
    if not ini and value.startswith('"'):
        item = json.loads(value)
        if isinstance(item, str):
            item.encode('utf-8')
            return item
    if not ini and len(value) >= 2 and value[0] == value[-1] == "'" and "'" not in value[1:-1]:
        return value[1:-1]
    raise ValueError('Unsupported style field.')


def _records(text, ini, wanted, *, penkaku=False):
    section = ''
    result = {}
    ignored = False
    for line in text.split('\n'):
        line = line.strip()
        if not line or line.startswith(('#', ';')):
            continue
        if line.startswith('['):
            section = line.partition(']')[0][1:].strip().lower() if ']' in line else '?'
            continue
        key, sep, val = line.partition('=')
        path = (section + '.' if section else '') + key.strip().lower()
        if penkaku and path.startswith('handwriting.') and not path.startswith('handwriting.deformation.'):
            path = path.removeprefix('handwriting.')
        if not sep or path not in wanted:
            ignored = True
            continue
        val = val.strip()
        if not ini:
            if val.startswith('"'):
                _, n = json.JSONDecoder().raw_decode(val)
                if val[n:].strip() and not val[n:].strip().startswith('#'):
                    raise ValueError('Invalid string.')
                val = val[:n]
            elif not val.startswith("'"):
                val = val.partition('#')[0].strip()
        if path in result:
            raise ValueError('Duplicate style field.')
        result[path] = _scalar(val, ini)
    return result, ignored


def _external(data, fields, ini):
    copied = False
    def span(base, low, high):
        a, b = (base + '.min', base + '.max') if not ini else tuple(
            base.split('.')[0] + '.' + p + '_' + base.split('.')[1] for p in ('min','max'))
        if a not in fields and b not in fields:
            return None
        x, y = fields.get(a), fields.get(b)
        if type(x) is not float or type(y) is not float or not low <= x <= y <= high:
            raise ValueError('Invalid interval.')
        return x, y

    if ini and fields.get('drawconfig.papertype', 'StandardPaper') == 'StandardPaper':
        size = fields.get('drawconfig.papername')
        direction = fields.get('drawconfig.paperorientation', 'Vertical')
        if size in ('A4', 'A5', 'Letter') and direction in ('Horizontal', 'Vertical'):
            w, h = {'A4': (210, 297), 'A5': (148, 210), 'Letter': (215.9, 279.4)}[size]
            if direction == 'Horizontal':
                w, h = h, w
            data['paper'].update(pagePreset=size.upper(), pageWidth=w, pageHeight=h)
            copied = True

    if ini or fields.get('enabled', True) is True:
        indent = span('writeconfig.first_line_indent' if ini else 'first_line_indent', 0, 60)
        if indent:
            data['realism']['paragraph_indent'] = sum(indent) / 2
            copied = True
        if ini:
            drift = fields.get('writeconfig.first_text_not_align_range')
            if fields.get('writeconfig.first_text_not_align') is False:
                drift = 0.
        else:
            interval = span('line_start_offset', 0, 6)
            drift = interval[1] - interval[0] if interval else None
        if drift is not None:
            if type(drift) is not float or not 0 <= drift <= 6:
                raise ValueError('Invalid drift.')
            data['realism']['line_start_drift_mm'] = drift
            copied = True

    enable = ('characterdeformation.enablecharacterdeformation', 'characterdeformation.enable_base_deform') if ini else ('deformation.enabled', 'deformation.base')
    if all(fields.get(k, True) is True for k in enable):
        rotation = span('characterdeformation.rotation_angle' if ini else 'deformation.rotation_deg', -45, 45)
        if rotation:
            data['humanize']['jitter_rot'] = math.radians(rotation[1] - rotation[0]) / .18
            copied = True
    if not copied:
        raise ValueError('No supported style fields.')


def loads(data, ext, lang='ru'):
    """Read Arctic TOML or selected public ChiXie3/PenKaku settings."""
    en = lang == 'en'
    try:
        if not isinstance(data, bytes) or len(data) > MAX_BYTES or not isinstance(ext, str):
            raise ValueError()
        kind = ext.lower().removeprefix('.')
        if kind not in ('ini', 'toml'):
            raise ValueError()
        text = data.decode('utf-8-sig')
        if '\0' in text or '"""' in text or "'''" in text:
            raise ValueError()
        result = template()
        known = {(section + '.' + key if section else key).lower(): (d, key)
                 for section, d in _tables(result).items() for key, v in d.items() if not isinstance(v, dict)}
        if kind == 'toml' and re.search(r'(?im)^\s*arctic_style\s*=', text):
            fields, ignored = _records(text, False, set(known) | {'arctic_style'})
            version = fields.pop('arctic_style', None)
            if type(version) is not float or version != 1 or not fields:
                raise ValueError()
            for path, value in fields.items():
                target, key = known[path]
                expected = type(target[key])
                if type(value) is not (float if expected in (int, float) else expected):
                    raise ValueError()
                target[key] = value
            warnings = []
            if ignored:
                warnings.append('Unknown settings were skipped.' if en else 'Неизвестные параметры пропущены.')
        else:
            ini = kind == 'ini'
            allowed = {'drawconfig.papertype','drawconfig.papername','drawconfig.paperorientation',
                       'writeconfig.min_first_line_indent','writeconfig.max_first_line_indent',
                       'writeconfig.first_text_not_align','writeconfig.first_text_not_align_range',
                       'characterdeformation.enablecharacterdeformation','characterdeformation.enable_base_deform',
                       'characterdeformation.min_rotation_angle','characterdeformation.max_rotation_angle'} if ini else {
                       'enabled','deformation.enabled','deformation.base',
                       'first_line_indent.min','first_line_indent.max','line_start_offset.min',
                       'line_start_offset.max','deformation.rotation_deg.min','deformation.rotation_deg.max'}
            fields, _ = _records(text, ini, allowed, penkaku=not ini)
            _external(result, fields, ini)
            warnings = [('Partial import. Check the paper, font and offsets. Ranges were approximated. '
                         'Other fields use Arctic defaults.') if en else
                        ('Частичный импорт. Проверьте бумагу, почерк и отступы. Диапазоны перенесены приближённо. '
                         'Для остальных полей взяты настройки Arctic.')]
        return subject(result), warnings
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        raise ValueError('Check the file format and supported writing settings.' if en else
                         'Проверьте формат файла и допустимые параметры письма.') from None
