"""Offline Windows OCR with explicit per-label review before image replacement."""
import asyncio
import base64
import io
import json
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps
from aiohttp import web

MAX_LABELS = 150
MAX_IMAGE_BYTES = 24 * 1024 * 1024
MAX_IMAGE_PIXELS = 32_000_000
BOX_FIELDS = ('x', 'y', 'width', 'height')


def decode_image(image_data):
    if not isinstance(image_data, str) or len(image_data) > 4 * (MAX_IMAGE_BYTES // 3) + 128:
        raise ValueError('Выберите картинку до 24 МБ.')
    raw = base64.b64decode(image_data.split(',', 1)[-1], validate=True)
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError('Выберите картинку до 24 МБ.')
    with Image.open(io.BytesIO(raw)) as image:
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise ValueError('Картинка слишком большая: максимум 32 мегапикселя.')
        return ImageOps.exif_transpose(image).convert('RGBA')


def white_background(image):
    background = Image.new('RGBA', image.size, 'white')
    return Image.alpha_composite(background, image).convert('RGB')


def ink_components(image):
    gray = np.asarray(image.convert('L'))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(
        (gray < 245).astype(np.uint8), connectivity=8,
    )
    x, y, width, height, area = stats.T
    small_limit = max(6, min(image.size) / 15)
    glyphs = (width >= 3) & (height >= 4) & (area >= 12)
    glyphs &= (width < small_limit) & (height < small_limit)
    typical_height = float(np.median(height[glyphs])) if glyphs.any() else 0
    structure = (width > 4 * typical_height) | (height > 2.5 * typical_height)
    structure[0] = True
    return gray, labels, (x, y, width, height), structure, typical_height


def diagram_ocr_image(image):
    gray = np.asarray(image.convert('L'))
    if (gray >= 245).mean() < .8:
        return image
    gray, labels, _, structure, typical_height = ink_components(image)
    if not typical_height:
        return image
    return Image.fromarray(np.where(structure[labels], 255, gray).astype(np.uint8))


def clean_labels(image_data, boxes, padding=0.2):
    image = decode_image(image_data)
    if not isinstance(boxes, list) or not 1 <= len(boxes) <= MAX_LABELS:
        raise ValueError('Выберите от 1 до 150 подписей.')
    padding = float(padding)
    if not math.isfinite(padding) or not 0 <= padding <= .5:
        raise ValueError('Допустимый запас очистки — от 0 до 50%.')
    # Resolve components on at most the OCR image size, keeping the final raster dimensions.
    sample = white_background(image)
    sample.thumbnail((2600, 2600))
    scale_x, scale_y = sample.width / image.width, sample.height / image.height
    _, labels, (left, top, width, height), structure, typical_height = ink_components(sample)
    right, bottom = left + width, top + height
    remove = np.zeros(len(left), dtype=bool)
    for box in boxes:
        x, y, w, h = (float(box[key]) for key in BOX_FIELDS)
        if (not all(math.isfinite(value) for value in (x, y, w, h)) or w <= 0 or h <= 0
                or x < 0 or y < 0 or x + w > image.width + 1 or y + h > image.height + 1):
            raise ValueError('Рамка подписи выходит за границы изображения.')
        x, y, w, h = x * scale_x, y * scale_y, w * scale_x, h * scale_y
        pad = max(1.5, padding * h)
        contained = (left >= x - pad) & (top >= y - pad)
        contained &= (right <= x + w + pad) & (bottom <= y + h + pad)
        overlap = np.maximum(0, np.minimum(right, x + w) - np.maximum(left, x))
        overlap *= np.maximum(0, np.minimum(bottom, y + h) - np.maximum(top, y))
        near_label = overlap >= .15 * width * height
        if typical_height:
            near_label |= (width < .45 * typical_height) & (height < .45 * typical_height)
        remove |= contained & near_label & ~structure
    selected = remove[labels]
    radius = 2 if sample.width > 1500 else 1
    halo = cv2.dilate(selected.astype(np.uint8), np.ones((2 * radius + 1, 2 * radius + 1), np.uint8))
    mask = Image.fromarray((halo & (selected | (labels == 0))).astype(np.uint8) * 255)
    if mask.size != image.size:
        mask = mask.resize(image.size, Image.Resampling.NEAREST)
    alpha = 255 if image.getextrema()[3] == (255, 255) else 0
    image.paste((255, 255, 255, alpha), mask=mask)
    output = io.BytesIO()
    image.save(output, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode('ascii')


def run_ocr(script,image_data=None,language='ru', *, keep_words=False, page_mode=False):
    executable=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    if not executable.exists():raise ValueError('Распознавание доступно в Windows 10/11 с установленным языковым пакетом.')
    with tempfile.TemporaryDirectory(prefix='pero-ocr-') as folder:
        folder=Path(folder);output=folder/'result.json'
        args=[str(executable),'-NoProfile','-ExecutionPolicy','Bypass','-File',str(script),'-OutputPath',str(output)]
        if image_data is None:args+=['-Languages']
        else:
            image=white_background(decode_image(image_data));width,height=image.size
            image.thumbnail((2600,2600));scale_x=width/image.width;scale_y=height/image.height
            if not page_mode:
                image=diagram_ocr_image(image)
            path=folder/'input.png';image.save(path)
            if not isinstance(language,str) or len(language)>30 or not language.replace('-','').isalnum():raise ValueError('Некорректный язык')
            args+=['-InputPath',str(path),'-Language',language]
        process=subprocess.run(args,capture_output=True,timeout=50,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if process.returncode or not output.exists():raise ValueError('Windows не смог распознать текст. Проверьте выбранный язык и установку его OCR-пакета в настройках Windows.')
        result=json.loads(output.read_text(encoding='utf-8-sig'))
        if image_data is not None:
            result.update(width=width,height=height)
            for line in result['lines']:
                for box in [line, *(line.get('words', []) if keep_words else [])]:
                    for key in BOX_FIELDS:
                        box[key]=round(box[key]*(scale_x if key in ('x','width') else scale_y),2)
                if not keep_words:
                    line.pop('words', None)
            result['lines']=sorted(result['lines'], key=lambda line: (line['y'], line['x']))
            if not (page_mode or keep_words):
                result['lines'] = result['lines'][:MAX_LABELS]
        return result


def read_page(script, body):
    """Local page text import. The existing diagram endpoint keeps its label limits."""
    from pypdf import PdfReader
    en = body.get('lang') == 'en'

    def fail(ru, english):
        raise ValueError(english if en else ru)

    source = body.get('base64')
    if not isinstance(source, str) or len(source) > 4 * (16 * 1024 * 1024 // 3) + 128:
        fail('Нужен скан до 16 МБ.', 'Use a scan up to 16 MB.')
    raw = base64.b64decode(source.split(',', 1)[-1], validate=True)
    if len(raw) > 16 * 1024 * 1024:
        fail('Нужен скан до 16 МБ.', 'Use a scan up to 16 MB.')
    number = int(body.get('page', 1))
    pdf = raw.lstrip().startswith(b'%PDF')
    pages = 1
    if pdf:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            fail('Сохраните PDF без пароля.', 'Save a PDF without a password.')
        pages = len(reader.pages)
    if not 1 <= number <= pages:
        fail('Нет такой страницы.', 'Page not found.')
    if body.get('metadata'):
        return dict(success=True, pages=pages, page=number)
    if pdf:
        pg = reader.pages[number - 1]
        try:
            text = pg.extract_text().strip()
        except (ValueError, KeyError, TypeError, IndexError):
            text = ''
        if text and not body.get('force_ocr'):
            if len(text) > 500000:
                fail('Слишком много текста на странице.', 'The page contains too much text.')
            return dict(success=True, pages=pages, page=number, source='pdf', text=text,
                        lines=[{'text':line} for line in text.splitlines()])
        # Render only embedded scan images in their PDF positions, preserving rotation.
        from table_studio import pdf_scan
        image = pdf_scan(reader, pg)
        if image is None:
            fail('На странице нет текста или скана.', 'No text or scanned image on this page.')
        ok, png = cv2.imencode('.png', image)
        if not ok:
            fail('Не удалось прочитать скан.', 'Could not read the scan.')
        source = base64.b64encode(png).decode('ascii')
    try:
        result = run_ocr(script, source, body.get('language', 'ru'), page_mode=True)
    except (ValueError, subprocess.TimeoutExpired, OSError):
        fail('Проверьте скан и установленный язык распознавания Windows.',
             'Check the scan and the installed Windows recognition language.')
    text = '\n'.join(line['text'] for line in result['lines']).strip()
    result.update(pages=pages, page=number, text=text, source='ocr')
    return result

def render_labels(body,engine):
    font_id=body['font_id'];font=engine.get_font(font_id)
    if not font:raise ValueError('Выберите почерк')
    results=[]
    for label in body.get('labels',[])[:MAX_LABELS]:
        text=str(label.get('text','')).replace('\n',' ').replace('\r',' ')[:200]
        plain = re.sub(r'\$[^$]+\$', '', text)
        missing=sorted({ch for ch in plain if not ch.isspace() and not font['glyphs'].get(ch,{}).get('strokes')})
        if missing:results.append({'success':False,'text':text,'missing':missing});continue
        pages=engine.layout_text_pages(text,font_id,10,15,10000,1000,0,0,0,0,False,[],body.get('humanize') or {},{'_layout_seed':1777,'paragraph_indent':0,'variant_cycle':int(body.get('variant_cycle',0))})
        strokes=pages[0];points=[p for st in strokes for p in st]
        if not points:results.append({'success':False,'text':text,'missing':[]});continue
        left=min(p[0] for p in points);top=min(p[1] for p in points)
        width=max(p[0] for p in points)-left;height=max(p[1] for p in points)-top
        results.append({'success':True,'text':text,'width':max(.1,width),'height':max(.1,height),
            'strokes':[[[round(x-left,3),round(y-top,3)] for x,y in st] for st in strokes]})
    return results

def install(app,backend):
    script=Path(backend.STATIC_DIR)/'tools/recognize_image.ps1'
    page_gate = asyncio.Semaphore(1)
    async def read_page_request(request):
        body = {}
        try:
            async with page_gate:
                body = await request.json()
                if not isinstance(body, dict):
                    body = {}
                return web.json_response(await asyncio.to_thread(read_page, script, body))
        except Exception as exc:
            fallback = ('Could not read the scan.' if body.get('lang') == 'en' else 'Не удалось прочитать скан.')
            return web.json_response({'success':False, 'error':str(exc) if type(exc) is ValueError else fallback},status=400)
    async def recognize(request):
        try:
            if request.method=='GET':return web.json_response({'success':True,'languages':await asyncio.to_thread(run_ocr,script)})
            body=await request.json()
            return web.json_response(await asyncio.to_thread(run_ocr,script,body['base64'],body.get('language','ru')))
        except (ValueError,KeyError,OSError,Image.DecompressionBombError,subprocess.TimeoutExpired) as exc:return web.json_response({'success':False,'error':str(exc)},status=400)
    async def render(request):
        try:return web.json_response({'success':True,'labels':render_labels(await request.json(),backend.font_engine)})
        except (ValueError,KeyError,TypeError) as exc:return web.json_response({'success':False,'error':str(exc)},status=400)
    async def clean(request):
        try:
            body = await request.json()
            image = await asyncio.to_thread(clean_labels, body['base64'], body['boxes'], body.get('padding', 0.2))
            return web.json_response({'success': True, 'base64': image})
        except (ValueError, KeyError, TypeError, OSError, Image.DecompressionBombError) as exc:
            return web.json_response({'success': False, 'error': str(exc)}, status=400)
    app.router.add_get('/api/image/labels',recognize);app.router.add_post('/api/image/labels',recognize)
    app.router.add_post('/api/image/read-page', read_page_request)
    app.router.add_post('/api/image/labels/render',render)
    app.router.add_post('/api/image/labels/clean', clean)
