"""DOCX illustration occurrences and exact-size placement marks for paper cutouts."""
import base64
import io
import math
import posixpath
import re
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from aiohttp import web
from PIL import Image, ImageOps

from sheet_export import pack

EMU = 36000
MAX_IMAGES = 250
MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_PIXELS = 32_000_000


def _tag(node):
    return node.tag.rsplit('}', 1)[-1]


def _attr(node, name, default=''):
    if node is not None:
        for key, value in node.attrib.items():
            if key.rsplit('}',1)[-1] == name:
                return value
    return default


def _first(parent, tag):
    if parent is not None:
        return next((child for child in parent.iter() if _tag(child) == tag), None)


def _float(value, default=0.):
    try:
        n = float(value)
        return n if math.isfinite(n) else default
    except (ValueError,TypeError,OverflowError):
        return default


def _style_length(text):
    item = re.fullmatch(r'\s*([-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+))\s*(mm|cm|in|pt|px)?\s*', text.strip().lower())
    factor = {'mm':1.,'cm':10.,'in':25.4,'pt':25.4/72.,'px':25.4/96.}
    return _float(item.group(1))*factor.get(item.group(2),25.4/96.) if item else None


def _relationships(archive):
    """Only internal image parts. Never fetch, resolve or open a filesystem/remote path."""
    try:
        part = archive.getinfo('word/_rels/document.xml.rels')
        if part.file_size > 4_000_000:
            return {}
        raw = archive.read(part)
        checked = raw.replace(b'\x00', b'').upper()
        if b'<!DOCTYPE' in checked or b'<!ENTITY' in checked:
            return {}
        tree = ET.fromstring(raw)
    except (KeyError, ET.ParseError):
        return {}
    ids = {}
    for rel in tree:
        if _tag(rel) != 'Relationship' or _attr(rel,'TargetMode').lower() == 'external':
            continue
        if _attr(rel,'Type') and not _attr(rel,'Type').endswith('/image'):
            continue
        dest = unquote(_attr(rel,'Target')).replace('\\','/')
        if not dest or ':' in dest or '?' in dest or '#' in dest or dest.startswith('//'):
            continue
        target = posixpath.normpath(posixpath.join('word',dest)).lstrip('/')
        if not target.startswith('word/media/') or '..' in target.split('/'):
            continue
        name = posixpath.basename(target)
        if _attr(rel,'Id') and target in archive.NameToInfo:
            ids[_attr(rel,'Id')] = name
    return ids


def _picture(thing, ids):
    """Return one Office drawing, including VML fallback when no supported DrawingML is present."""
    variant = _tag(thing)
    if variant in ('inline', 'anchor'):
        refs = (_attr(e, 'embed') for e in thing.iter() if _tag(e) == 'blip')
    elif variant == 'shape':
        refs = (_attr(e, 'id') for e in thing.iter() if _tag(e) == 'imagedata')
    else:
        return
    name = next((ids[rid] for rid in refs if rid in ids), None)
    if not name:
        return
    bounds = _first(thing, 'extent')
    if bounds is None:
        bounds = _first(thing, 'ext')
    w, h = [_float(_attr(bounds, key)) / EMU for key in ('cx','cy')]
    meta = {}
    if variant == 'shape':
        css = {k.strip().lower(): v.strip() for item in _attr(thing, 'style').split(';')
               if ':' in item for k, v in [item.split(':', 1)]}
        w = _style_length(css.get('width','')) or w
        h = _style_length(css.get('height','')) or h
    if 1 <= w <= 1000 and 1 <= h <= 1000:
        meta.update(width_mm=round(w,5),height_mm=round(h,5))
    if variant == 'anchor':
        for attr,key in [('positionH','x'),('positionV','y')]:
            pos = _first(thing,attr)
            offset = _first(pos,'posOffset')
            origin = _attr(pos,'relativeFrom')
            align = _first(pos,'align')
            if origin not in ('page','margin'):
                continue
            if offset is not None:
                value = _float(offset.text, math.nan) / EMU
                if -1000 <= value <= 2000:
                    meta[key+'_mm'] = round(value,5)
                    meta[key+'_origin'] = origin
            elif align is not None and align.text in ('left','center','right','top','bottom'):
                meta[key+'_align'] = align.text
                meta[key+'_origin'] = origin
    crop = _first(thing, 'srcRect')
    inset = tuple(max(0., min(.999, _float(_attr(crop, key))/100000)) for key in 'ltrb')
    transform = _first(thing, 'xfrm')
    flip = tuple(_attr(transform,key).lower() in ('true','1') for key in ('flipH','flipV'))
    rotation = (_float(_attr(transform,'rot')) / 60000) % 360.
    # Right-angle rotations preserve the source pixels and exchange the sides of the physical box.
    turns = round(rotation / 90.) % 4 if abs(rotation / 90. - round(rotation / 90.)) < .00001 else 0
    if turns % 2 and 'width_mm' in meta:
        meta['width_mm'], meta['height_mm'] = meta['height_mm'], meta['width_mm']
    if not turns and rotation:
        meta['unsupported_rotation'] = True
    return name,meta,(inset,flip,turns)


def _events(root, ids):
    stack = [root]
    while stack:
        node = stack.pop()
        kind = _tag(node)
        if kind in ('del','moveFrom','delText'):
            continue
        if kind == 'AlternateContent':
            choices = [c for c in node if _tag(c) in ('Choice','Fallback')]
            if choices:
                first = next((c for c in choices if any(_attr(r,'embed') in ids for r in c.iter()
                                                         if _tag(r)=='blip')), choices[-1])
                stack.append(first)
            continue
        if kind in ('inline','anchor','shape'):
            picture = _picture(node, ids)
            if picture:
                yield 'picture', picture
                continue
        if kind == 'p':
            jc = _first(next((c for c in node if _tag(c)=='pPr'),None),'jc')
            yield 'p', _attr(jc,'val')
        elif kind == 'pageBreakBefore' and _attr(node,'val','true') not in ('0','false'):
            yield 'break', None
        elif kind == 'br' and _attr(node,'type') == 'page':
            yield 'break', None
        elif kind == 'lastRenderedPageBreak':
            yield 'hint', None
        elif kind == 't' and node.text and node.text.strip():
            yield 'text', len(node.text.encode('utf-16-le')) // 2
        stack.extend(reversed(list(node)))


def _rendered_image(image, transform):
    inset,flip,turns = transform
    if not any(inset) and not any(flip) and not turns:
        return image['base64']
    try:
        raw = base64.b64decode(image['base64'].split(',',1)[-1], validate=True)
        with Image.open(io.BytesIO(raw)) as im:
            if im.width * im.height > MAX_PIXELS:
                return None
            pix = ImageOps.exif_transpose(im)
            if any(inset):
                l,t,r,b = inset
                box = (round(l*pix.width),round(t*pix.height),round((1-r)*pix.width),round((1-b)*pix.height))
                if box[2] <= box[0] or box[3] <= box[1]:
                    return None
                pix = pix.crop(box)
            if flip[0]:
                pix = ImageOps.mirror(pix)
            if flip[1]:
                pix = ImageOps.flip(pix)
            if turns:
                pix = pix.transpose([None,Image.Transpose.ROTATE_270,Image.Transpose.ROTATE_180,Image.Transpose.ROTATE_90][turns])
            stream = io.BytesIO()
            pix.convert('RGBA').save(stream, 'PNG')
            if stream.tell() > MAX_IMAGE_BYTES:
                return None
            return 'data:image/png;base64,' + base64.b64encode(stream.getvalue()).decode('ascii')
    except (ValueError, OSError, Image.DecompressionBombError):
        return None


def word_images(archive, tree, images):
    """Read body order and geometry. Fall back to the existing media list for older documents."""
    if not images:
        return images
    sources = {i['name']:i for i in images}
    ids = _relationships(archive)
    if not ids or not sources:
        return images
    items, cache = [], {}
    page = 0
    para = -1
    align = 'left'
    text_length = prefix = 0
    size = 0
    after_break = False
    for kind, data in _events(tree,ids):
        if kind == 'p':
            para += 1
            prefix = 0
            align = data if data in ('center','right') else 'left'
        elif kind in ('break', 'hint'):
            if kind == 'break' or not after_break:
                page += 1
                text_length = 0
            after_break = True
        elif kind == 'text':
            text_length += data
            prefix += data
            after_break = False
        elif kind == 'picture':
            after_break = False
            name,meta,transform = data
            if name not in sources:
                continue
            if len(items) >= MAX_IMAGES or page >= 9999:
                raise ValueError('Много картинок или страниц Word. Разделите документ на части.')
            info = dict(sources[name])
            key = name,transform
            if key in cache:
                # A repeated illustration may be large. The UI resolves the first occurrence by index.
                info['source_index'] = cache[key]
                info.pop('base64',None)
                if items[cache[key]]['word'].get('unsupported_crop'):
                    meta['unsupported_crop'] = True
            else:
                value = _rendered_image(info, transform)
                if value is None:
                    meta['unsupported_crop'] = True
                else:
                    info['base64'] = value
                size += len(info['base64'])
                if size > (MAX_IMAGE_BYTES*4//3) + 128*MAX_IMAGES:
                    raise ValueError('Объём иллюстраций после обрезки превысил 32 МБ. Разделите документ.')
                cache[key] = len(items)
            info['word'] = dict(meta,page=page,paragraph=max(0,para),align=align,preceding_text=text_length,prefix=prefix)
            if 'width_mm' in meta:
                info.update(width=meta['width_mm'],height=meta['height_mm'])
            items.append(info)
    return items or images


def set_offsets(tree, images, paragraphs, skipped):
    """Track UTF-16 offsets in precisely the text returned by extract_docx."""
    if not any(img.get('word') for img in images):
        return
    size = lambda value: len(value.encode('utf-16-le')) // 2
    paragraphs = iter(paragraphs)
    positions = {}
    length = leading = 0
    previous = None
    for i, p in enumerate(tree.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p')):
        if p in skipped:
            positions[i] = (length,0)
            continue
        text = next(paragraphs,'')
        if not text and not previous:
            positions[i] = (length,0)
            continue
        if previous is not None:
            length += 2
        else:
            leading = size(text) - size(text.lstrip())
        n = size(text)
        positions[i] = (length,n)
        previous = text
        length += n
    for img in images:
        word = img.get('word')
        if not word:
            continue
        start,n = positions.get(word['paragraph'],(0,0))
        word['offset'] = max(0,start + min(n,word.pop('prefix',0)) - leading)


def text_positions(lines_by_page):
    """Return layout anchors for inline pictures without exposing text, glyphs or paths."""
    lines = []
    for page, rows in sorted(lines_by_page.items()):
        lines.extend([int(row.get('char_start',0)),int(row.get('char_end',0)),int(page),
                      round(float(row['y']),4),round(float(row.get('font_size',0)),4)]
                     for row in rows if 'y' in row and row.get('char_end',0)>row.get('char_start',0))
    return dict(success=True,lines=lines)


def preview(images, selected=True):
    """Send only coordinates, never the source pixels, to the A4 preview planner."""
    sheets = pack(images, selected_only=selected)
    return [[dict(number=n,x=x,y=y,width=w,height=h,turned=turned) for n,_,x,y,w,h,turned in row] for row in sheets]


def install(app, backend):
    async def layout(request):
        try:
            if request.content_length is not None and request.content_length > 256000:
                raise ValueError('Слишком много иллюстраций.')
            body = await request.json()
            if not isinstance(body,dict) or not isinstance(body.get('images'),list):
                raise ValueError('Проверьте параметры иллюстраций.')
            pages = preview(body['images'],body.get('selected',True) is not False)
            return web.json_response(dict(success=True,pages=pages))
        except (ValueError,TypeError,KeyError,OverflowError) as exc:
            text = ('Choose at least one image and check each size. The cutout must fit A4 at actual size.'
                    if request.query.get('lang') == 'en' else str(exc)[:240])
            return web.json_response(dict(success=False,error=text),status=400)
    app.router.add_post('/api/picture-spaces/layout', layout)
