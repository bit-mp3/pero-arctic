"""Editable lettering for squared paper. All returned points are in mm.

Work in the same unplaced, positive-up glyph space as the handwriting editor.
Only the final sketch is translated to its page position by the document
compiler. A cell never affects line wrapping or spacing in ordinary text.
"""
import asyncio
import math
import unicodedata
from functools import lru_cache
from statistics import median

from aiohttp import web

from ink_studio import InkStudio
from handwriting_breaks import script_base
from technical_letters import build_font


class CellLimit(ValueError):
    pass


def _value(data, name, default, low, high, whole=True):
    n = data.get(name, default)
    if isinstance(n, bool) or not isinstance(n, (int, float)) or not low <= n <= high:
        raise ValueError(name)
    if whole and n != int(n):
        raise ValueError(name)
    return int(n) if whole else round(n, 3)


@lru_cache(maxsize=2)
def _draft(slant):
    return build_font({'angle': 15 if slant else 0})


def _lowercase_unit(font, cap):
    """Estimate x-height from short letters, independent of the current text."""
    if font.get('native_lowercase'):
        return cap
    heights = []
    for ch in 'оеимнпхaenosux':
        glyph = font['glyphs'].get(ch) or {}
        ys = [p[1] for s in glyph.get('strokes') or () for p in s if len(p) >= 2]
        if ys and max(ys) > min(ys):
            heights.append(max(ys)-min(ys))
    return max(.12*cap, median(heights) / .62) if heights else cap


def _fit(plan, ch, cap, lowercase_unit, slot, pitch, fill):
    """Keep punctuation and descenders on the same baseline whenever possible."""
    paths = [s for s in plan.glyph.get('strokes', ()) if s]
    points = [p for s in paths for p in s]
    if not points or any(len(p) < 2 or not (math.isfinite(p[0]) and math.isfinite(p[1]))
                         for p in points):
        return []
    x0 = min(p[0] for p in points)
    x1 = max(p[0] for p in points)
    y0 = min(p[1] for p in points)
    y1 = max(p[1] for p in points)
    # Several shipped fonts have caps 12 units tall and digits only 7 units
    # tall on a nominal 20-unit grid. Fit their actual ink, not that grid.
    # Punctuation and super/subscripts must keep their authored placement.
    normal = not script_base(ch) and (ch.isdecimal() or ch.isalpha())
    capital = normal and not ch.islower()
    target = pitch * fill / 100
    height = y1 - y0
    scale = target * plan.scale / cap
    if capital and height:
        scale = target / height
    elif normal and height and not plan.glyph.get('native_lowercase'):
        scale = target / max(lowercase_unit, height)
    pad = min(slot*.18, max(.16, pitch*.065))
    pad_y = max(.05*pitch, min(.15, .12*pitch))
    if height:
        scale = min(scale, (pitch - 2*pad_y) / height)
    sx = scale
    if x1 > x0:
        sx = min(scale, (slot - 2*pad) / (x1 - x0))
        # A small horizontal squeeze keeps adjacent code digits aligned.
        # Very wide forms shrink along both axes instead of flattening.
        scale = min(scale, sx / .78) if normal else sx
    centre_x = (x0 + x1) / 2
    baseline = (pitch+(y0+y1)*scale)/2 if capital else min(
        pitch - pad_y + y0*scale, max(pad_y + y1*scale, (pitch+target)/2))
    result = []
    for path in paths:
        stroke = [[slot/2 + (p[0] - centre_x)*sx, baseline - p[1]*scale] for p in path]
        # A tap in a user font is a real dot. Sketch compilation skips
        # one-point strokes, so give the dot a short, inward-facing stroke.
        if all(p == stroke[0] for p in stroke):
            x, y = stroke[0]
            stroke = [[x, y], [x + (.06 if x < slot/2 else -.06), y]]
        result.append(stroke)
    return result


def layout(data, fonts):
    """Return a literal, fixed-pitch sample. No parser or machine interaction."""
    if not isinstance(data, dict):
        raise ValueError('settings')
    raw = data.get('text')
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 2048:
        raise ValueError('text')
    text = unicodedata.normalize('NFC', raw.replace('\r\n', '\n').replace('\r', '\n'))
    text = text.replace('\t', '    ').replace('\u2028', '\n').replace('\u2029', '\n')
    pitch = _value(data, 'step', 5, 1, 50, False)
    columns = _value(data, 'columns', 12, 1, 512)
    density = _value(data, 'density', 1, 1, 2)
    stride = _value(data, 'stride', 1, 1, 2)
    fill = _value(data, 'fill', 68, 20, 90)
    cycle = _value(data, 'cycle', 0, 0, 2**31-1)
    seed = _value(data, 'seed', 1777, 0, 2**32-1)
    kind = data.get('kind', 'hand')
    source = data.get('font_id', '')
    if kind not in ('hand', 'draft', 'slant') or not isinstance(source, str):
        raise ValueError('font')
    if kind == 'hand':
        font = fonts.get(source)
        if not font:
            raise LookupError('font')
    else:
        font = _draft(kind == 'slant')
    studio = InkStudio(font, fonts, text, {'layout_seed': seed, 'variant_cycle': cycle},
                       force_schedule=True)
    lowercase_unit = _lowercase_unit(font, studio.cap)
    slot = pitch / density
    capacity = columns * density
    count = sum(max(1, (len(line) + capacity - 1) // capacity) for line in text.split('\n'))
    rows = (count - 1) * stride + 1
    if rows > 512 or columns*rows > 32768:
        raise CellLimit('rows')
    width = round(columns*pitch, 3)
    height = round(rows*pitch, 3)
    strokes, gaps, missing, fitted = [], [], {}, {}
    drawn = total = index = row = 0
    for line in text.split('\n'):
        for offset, ch in enumerate(line):
            if ch.isspace() and unicodedata.category(ch) == 'Zs':
                continue
            col = offset % capacity
            ycell = (row + offset // capacity) * stride
            plan = studio.choose(ch, index + offset)
            key = ch, id(plan.glyph)
            if key not in fitted:
                fitted[key] = _fit(plan, ch, studio.cap, lowercase_unit, slot, pitch, fill) if plan.drawn else []
            paths = fitted[key]
            if not paths:
                missing[ch] = None
                gaps.append([col, ycell])
                continue
            drawn += 1
            for path in paths:
                total += len(path)
                if total > 160000:
                    raise CellLimit('ink')
                strokes.append([[round(col*slot + x, 3), round(ycell*pitch + y, 3)] for x, y in path])
        row += max(1, (len(line) + capacity - 1) // capacity)
        index += len(line) + 1
    grid = data.get('grid') is True
    if grid:
        for i in range(columns + 1):
            x = round(i*pitch, 3)
            strokes.append([[x, 0], [x, height]])
        for i in range(rows + 1):
            y = round(i*pitch, 3)
            strokes.append([[0, y], [width, y]])
    return dict(width=width, height=height, rows=rows, lines=count, drawn=drawn,
                strokes=strokes, gaps=gaps, missing=list(missing),
                settings=dict(text=raw, step=pitch, columns=columns, density=density, stride=stride,
                              fill=fill, kind=kind, font_id=source, cycle=cycle, seed=seed, grid=grid))


def install(app, backend):
    async def endpoint(request):
        try:
            data = await request.json()
            sample = await asyncio.to_thread(layout, data, backend.font_engine.fonts.copy())
            return web.json_response({'success': True, **sample})
        except CellLimit:
            ru = 'Слишком большой блок. Разделите его на несколько частей.'
            en = 'This block is too large. Split it into smaller parts.'
        except LookupError:
            ru = 'Выбранного почерка нет в галерее. Выберите другой.'
            en = 'The selected handwriting is unavailable. Choose another style.'
        except (ValueError, TypeError, OverflowError):
            ru = 'Проверьте текст и размеры клеток.'
            en = 'Check the text and cell dimensions.'
        return web.json_response(dict(success=False, error=ru, error_en=en), status=400)

    app.router.add_post('/api/document/cell-letters', endpoint)
