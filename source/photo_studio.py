"""Local photographic plot presets. Previews and plotted pages use the same path generator."""
import asyncio
import base64
import io
import math

import cv2
import numpy as np
from aiohttp import web
from PIL import Image, ImageOps

from table_engine import table_engine


class PhotoError(ValueError):
    def __init__(self, ru, en):
        super().__init__(ru)
        self.en = en


def _number(value, lo=.1, hi=1000):
    try:
        v = float(value)
        if math.isfinite(v) and lo <= v <= hi:
            return v
    except (ValueError, TypeError, OverflowError):
        pass
    raise PhotoError('Проверьте размеры и параметры изображения.', 'Check image dimensions and settings.')


def caption_height(img):
    spec = img.get('photo_caption')
    if not isinstance(spec, dict) or not str(spec.get('text', '')).strip() or img.get('cutout'):
        return 0.
    return _number(spec.get('height_mm', 9.), 2, 100)


def _caption(img, glyphs, cap_height):
    h = caption_height(img)
    if not h:
        return {'strokes': [], 'missing_glyphs': [], 'smallest_font_mm': None}
    spec = img['photo_caption']
    text = str(spec.get('text', '')).strip()
    if len(text) > 400:
        raise PhotoError('Подпись до 400 знаков.', 'Use a caption of up to 400 characters.')
    return table_engine.render_table(
        rows=1, cols=1, col_widths_mm=[_number(img.get('width'), .5)],
        row_height_mm=h, font_glyphs=glyphs, cap_height=cap_height,
        x_mm=float(img.get('x', 0)), y_mm=float(img.get('y', 0)) + float(img.get('height', 0)),
        cells_data=[[text]], font_size_mm=_number(spec.get('size_mm', 4), .5, 40),
        align=spec.get('align', 'center'), draw_grid=False, header_row=False)


def caption_strokes(img, glyphs, cap_height):
    return _caption(img, glyphs, cap_height)['strokes']


def _gray(data):
    with Image.open(io.BytesIO(data)) as original:
        if original.width * original.height > 32_000_000 or min(original.size) < 2:
            raise PhotoError('Выберите изображение до 32 мегапикселей.', 'Use an image up to 32 megapixels.')
        image = ImageOps.exif_transpose(original)
        image.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
        if 'A' in image.getbands() or 'transparency' in image.info:
            rgba = image.convert('RGBA')
            gray = Image.new('L', image.size, 255)
            gray.paste(rgba.convert('L'), mask=rgba.getchannel('A'))
        else:
            gray = image.convert('L')
        return np.asarray(gray)


def classify(gray):
    """Distinguish strong ink on predominantly flat paper from continuous tone."""
    h, w = gray.shape
    scale = min(1., 640 / max(h, w))
    gray = cv2.resize(gray, (max(2, round(w * scale)), max(2, round(h * scale))), interpolation=cv2.INTER_AREA)
    bright = float((gray >= 235).mean())
    dark = float((gray <= 24).mean())
    hist = np.histogram(gray, bins=32, range=(0, 256))[0].astype(float)
    hist = hist[hist > 0] / gray.size
    entropy = float(-(hist * np.log2(hist)).sum())
    drawing = max(bright, dark) > .7 or bright + dark > .79 or entropy < 1.9
    return dict(kind='drawing' if drawing else 'photo', invert=bool(drawing and dark > bright),
                preset='drawing' if drawing else 'portrait')


def _hatch(dark, x, y, w, h, angle, spacing, low, high):
    """Sample an angled lattice in physical units. Clip every drawn segment to the paper."""
    theta = math.radians(angle % 180)
    co, si = math.cos(theta), math.sin(theta)
    u_width = abs(co) * w + abs(si) * h
    v_height = abs(si) * w + abs(co) * h
    rows = min(1200, max(1, round(v_height / spacing)))
    cols = min(4096, max(10, math.ceil(u_width / .16)), 1_500_000 // rows)
    du = u_width / cols
    u = (np.arange(cols, dtype=np.float32) + .5) * du - u_width / 2
    v = ((np.arange(rows, dtype=np.float32) + .5) * v_height / rows - v_height / 2)[:, None]
    xx = u * co - v * si + w / 2
    yy = u * si + v * co + h / 2
    inside = (xx >= 0) & (xx <= w) & (yy >= 0) & (yy <= h)
    values = cv2.remap(dark, xx * ((dark.shape[1] - 1) / w), yy * ((dark.shape[0] - 1) / h),
                       cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    # Interleave threshold levels so neighbouring rows do not turn on together.
    pattern = np.array([0, 4, 2, 6, 1, 5, 3, 7], np.float32)
    thresholds = low + (high - low) * ((pattern[np.arange(rows) % 8] + .5) / 8)
    hits = np.asarray(values >= thresholds[:, None], np.uint8)
    hits = cv2.morphologyEx(hits, cv2.MORPH_CLOSE, np.ones((1, 3), np.uint8))
    hits[~inside] = 0
    changes = np.diff(np.pad(hits.astype(np.int8), ((0, 0), (1, 1))), axis=1)
    result = []
    min_len = max(.26, spacing * .47)
    for r in range(rows):
        limits = np.flatnonzero(changes[r]).reshape((-1, 2))
        if r % 2:
            limits = limits[::-1]
        for a, end in limits:
            if (end - a) * du < min_len:
                continue
            b = end - 1
            if b <= a:
                continue
            if r % 2:
                a, b = b, a
            result.append([[round(x + float(xx[r, j]), 3), round(y + float(yy[r, j]), 3)] for j in (a, b)])
    return result


def _details(gray, x, y, w, h, spacing):
    """Sparse edge accents for the portrait preset, independent of photo resolution."""
    smooth = cv2.GaussianBlur(gray, (5, 5), 1.15)
    edge = cv2.Canny(smooth, 55, 120, L2gradient=True)
    contours, _ = cv2.findContours(edge, cv2.RETR_LIST, cv2.CHAIN_APPROX_TC89_L1)
    sx, sy = w / gray.shape[1], h / gray.shape[0]
    pixel = max(.001, (sx + sy) / 2)
    result = []
    for path in contours:
        if cv2.arcLength(path, False) * pixel < max(2., spacing * 4):
            continue
        approx = cv2.approxPolyDP(path, max(.6, spacing * .12 / pixel), False)
        if len(approx) > 1:
            result.append([[round(x + float(u) * sx, 3), round(y + float(v) * sy, 3)] for u, v in approx[:, 0]])
    result.sort(key=lambda s: (round(s[0][1] / 8), s[0][0]))
    return result


def photo_paths(gray, x, y, width, height, pitch, angle, mode):
    """Three additional modes for the normal Arctic image object and its sidebar."""
    w, h = _number(width), _number(height)
    x, y = _number(x, -2000, 2000), _number(y, -2000, 2000)
    spacing = _number(pitch, .1, 100)
    angle = _number(angle, -3600, 3600)
    work_w = max(4, min(1600, round(w * 7)))
    work_h = max(4, min(1600, round(h * 7)))
    gray = cv2.resize(gray, (work_w, work_h), interpolation=cv2.INTER_AREA)
    if mode == 'photo_portrait':
        adaptive = cv2.createCLAHE(clipLimit=1.6, tileGridSize=(8, 8)).apply(gray)
        adaptive = cv2.addWeighted(gray, .47, adaptive, .53, 0)
        adaptive = cv2.bilateralFilter(adaptive, 7, 28, 4)
        dark = (1 - adaptive.astype(np.float32) / 255.) ** .86
        dark[gray >= 246] = 0.
        paths = _hatch(dark, x, y, w, h, angle, spacing, .08, .74)
        paths += _hatch(dark, x, y, w, h, angle + 78, spacing * 1.2, .56, .96)
        paths += _details(adaptive, x, y, w, h, spacing)
        return paths
    blur = cv2.GaussianBlur(gray, (5, 5), .95)
    dark = 1 - blur.astype(np.float32) / 255.
    if mode == 'photo_lines':
        return _hatch(dark, x, y, w, h, angle, spacing, .02, .92)
    if mode == 'photo_tone':
        paths = _hatch(dark, x, y, w, h, angle, spacing, .06, .55)
        paths += _hatch(dark, x, y, w, h, angle + 90, spacing, .36, .86)
        paths += _hatch(dark, x, y, w, h, angle + 45, spacing * 1.45, .72, .98)
        return paths
    raise PhotoError('Неизвестный режим рисунка.', 'Unknown photo rendering mode.')


PRESETS = {
    # Engine mode, stroke pitch, angle, contrast, brightness, threshold, minimum detail, smoothing.
    'portrait': ('photo_portrait', .8, 35., 1.05, 1., 100, 1.2, .35),
    'tone': ('photo_tone', 1., 45., 1.15, 1., 100, 1.2, .35),
    'lines': ('photo_lines', .6, 0., 1.15, 1., 100, 1.2, .35),
    'wave': ('continuous_wave', 1.1, 0., 1.15, 1., 100, 1.2, .35),
    'drawing': ('line_art', 1.2, 45., 1., 1., 100, 1.2, .35),
    'details': ('adaptive_contour', 1.2, 45., 1.2, 1., 108, 1.1, .32),
}


def _settings(preset, quality, recommendation):
    keys = ('mode', 'hatch_spacing', 'hatch_angle', 'contrast', 'brightness', 'threshold', 'min_detail', 'smoothing')
    values = dict(zip(keys, PRESETS[preset]))
    factor = {'draft': 1.65, 'balanced': 1., 'fine': .68}.get(quality, 1.)
    minimum = .7 if preset == 'wave' else .4
    values['hatch_spacing'] = max(minimum, round(values['hatch_spacing'] * factor, 1))
    values['min_detail'] = round(values['min_detail'] * factor, 2)
    values['smoothing'] = round(values['smoothing'] * factor, 2)
    values['invert'] = preset == 'drawing' and recommendation['invert']
    return values


def _current_settings(source, w, h):
    """Keep the original sidebar settings when changing placement or the caption only."""
    modes = {v[0] for v in PRESETS.values()} | {
        'contour', 'sketch', 'continuous_ribbon', 'serpentine_hatch', 'cross_hatch',
        'spiral', 'concentric', 'wave', 'stipple', 'hatch'
    }
    if not isinstance(source, dict) or source.get('mode', 'contour') not in modes:
        raise PhotoError('Выберите другой стиль.', 'Select a different style.')
    mode = source.get('mode', 'contour')
    spacing = _number(source.get('hatch_spacing', 1.2), .4, 100)
    if mode in {'spiral','concentric','wave','stipple','hatch','serpentine_hatch','cross_hatch'} and (
        max(w, h) > 500 or w * h / spacing > 320_000):
        raise PhotoError('Для такого размера выберите «Линии».', 'Choose Lines for an image this large.')
    return dict(mode=mode, hatch_spacing=spacing, hatch_angle=_number(source.get('hatch_angle', 45),-360,360),
                contrast=_number(source.get('contrast', 1.4), .1, 5), brightness=_number(source.get('brightness', 1), .1, 5),
                invert=bool(source.get('invert',False)), threshold=int(_number(source.get('threshold',100),0,255)),
                min_detail=_number(source.get('min_detail',1.2), .1, 50), smoothing=_number(source.get('smoothing',.35),.01,2))


def _labels(raw, width, height):
    if not raw:
        return []
    if not isinstance(raw, list):
        raise PhotoError('Проверьте подписи рисунка.', 'Check image labels.')
    lines = []
    count = 0
    for stroke in raw:
        count += len(stroke)
        if count > 200000:
            raise PhotoError('Слишком много точек подписей.', 'Too many label points.')
        if len(stroke) >= 2:
            lines.append([[_number(x, 0, 1) * width, _number(y, 0, 1) * height] for x, y in stroke])
    return lines


def _report(paths, width, height, machine):
    """Estimate XY time at constant configured feed. Actual travel includes lifts and acceleration."""
    feed = _number(machine.get('feed_rate', 8000), 1, 200000)
    travel = _number(machine.get('travel_speed', 10000), 1, 200000)
    k = min(1150 / max(width, height), 32)
    image = np.full((max(2, round(height * k)) + 6, max(2, round(width * k)) + 6, 3), 255, np.uint8)
    pen = max(1, round(.32 * k))
    count, ink, moves = 0, 0., 0.
    last = None
    for line in paths:
        if len(line) < 2:
            continue
        count += len(line)
        if count > 850000:
            raise PhotoError('Слишком много точек. Выберите быстрый режим или увеличьте шаг.',
                             'Too many points. Use a faster preset or increase the pitch.')
        if last is not None:
            moves += math.dist(last, line[0])
        last = line[-1]
        ink += sum(math.dist(a, b) for a, b in zip(line, line[1:]))
        contour = np.rint(np.asarray(line, np.float32) * k + 3).astype(np.int32)
        cv2.polylines(image, [contour], False, (116, 62, 18), pen, cv2.LINE_AA)
    ok, encoded = cv2.imencode('.png', image, [cv2.IMWRITE_PNG_COMPRESSION, 2])
    if not ok:
        raise PhotoError('Не удалось построить предпросмотр.', 'Preview could not be generated.')
    stats = dict(strokes=len(paths), points=count, lifts=max(0, len(paths) - 1),
                 ink_mm=round(ink, 1), travel_mm=round(moves, 1),
                 xy_seconds=round(60 * (ink / feed + moves / travel), 1),
                 heavy=count > 90000 or len(paths) > 4000)
    return 'data:image/png;base64,' + base64.b64encode(encoded).decode('ascii'), stats


def preview(body, backend):
    if not isinstance(body, dict) or not isinstance(body.get('base64'), str):
        raise PhotoError('Выберите фото или рисунок.', 'Choose a photo or drawing.')
    data = body['base64']
    if len(data) > 32 * 1024 * 1024 + 128:
        raise PhotoError('Размер фото не должен превышать 24 МБ.', 'Use an image up to 24 MB.')
    raw = base64.b64decode(data.split(',', 1)[-1], validate=True)
    recommendation = classify(_gray(raw))
    preset = body.get('preset', 'auto')
    if preset == 'auto':
        preset = recommendation['preset']
    w, h = _number(body.get('width'), .5), _number(body.get('height'), .5)
    if preset == 'current':
        settings = _current_settings(body.get('current_settings'), w, h)
    elif preset in PRESETS:
        settings = _settings(preset, body.get('quality', 'balanced'), recommendation)
    else:
        raise PhotoError('Выберите стиль рисунка.', 'Choose a rendering style.')
    paths = backend.image_engine.process_image(
        raw, 0., 0., w, h, mode=settings['mode'],
        hatch_angle_deg=settings['hatch_angle'], hatch_spacing_mm=settings['hatch_spacing'],
        contrast=settings['contrast'], brightness=settings['brightness'], invert=settings['invert'],
        threshold=settings['threshold'], min_detail_mm=settings['min_detail'], smoothing=settings['smoothing'])
    paths.extend(_labels(body.get('label_strokes'), w, h))
    image_paths = len(paths)
    font = backend.font_engine.get_font(str(body.get('font_id', 'font_01'))) or {}
    img = dict(width=w, height=h, x=0., y=0., photo_caption=body.get('photo_caption'))
    caption = _caption(img, font.get('glyphs'), font.get('cap_height', 20.))
    paths.extend(caption['strokes'])
    image, stats = _report(paths, w, h + caption_height(img), body.get('machine') or {})
    return dict(success=True, preset=preset, kind=recommendation['kind'], settings=settings,
                preview=image, stats=stats, image_strokes=image_paths,
                missing_glyphs=caption['missing_glyphs'], caption_size_mm=caption['smallest_font_mm'])


def install(app, backend):
    gate = asyncio.Semaphore(1)
    async def photo_preview(request):
        try:
            async with gate:
                body = await request.json()
                return web.json_response(await asyncio.to_thread(preview, body, backend))
        except Exception as exc:
            ru = 'Не удалось прочитать изображение. Проверьте формат и размеры.'
            en = 'Could not load the image. Check its format and dimensions.'
            if isinstance(exc, PhotoError):
                ru, en = str(exc), exc.en
            return web.json_response(dict(success=False, error=en if request.query.get('lang') == 'en' else ru), status=400)

    app.router.add_post('/api/photo-studio/preview', photo_preview)
