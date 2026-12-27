"""Offline Markdown import for Arctic, with the same page flow as CLI Word input.

A source reference is only a key into the explicitly supplied attachment list.
Never turn an input string from Markdown into a filesystem or network request.
"""
from __future__ import annotations

import base64
import io
import math
import re


_FENCE = re.compile(r'[ \t]*([`]{3,}|~{3,})[ \t]*(.*)')
_PREFIX = re.compile(r'^(#{1,6}|>|->|<-|[-*+][ \t]+\[[ xX]\]|[-*+]|\d+\.)([ \t]+)')
_END = re.compile(r'[ \t]+(<-|->)[ \t]*$')
_IMAGE = re.compile(
    r'!\[([^\]\n]{0,400})\]\(([^/\\:*?"<>|\x00-\x1f]{1,255})\)'
    r'(?:[ \t]*\{[ \t]*width[ \t]*=[ \t]*(\d+(?:[.,]\d+)?)[ \t]*(?:mm|мм)?[ \t]*\})?',
    re.I,
)
_NUMBER = re.compile(r'[+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)(?:[eE][+-]?\d+)?')


def _paragraph(line, marks, handwritten, quote_line):
    """Paragraph offsets use UTF-16 code units, including astral characters."""
    style = {}
    face = {}
    prefix = _PREFIX.match(line)
    tail = _END.search(line) if line.rstrip().endswith(('<-', '->')) else None
    if prefix:
        op = prefix[1]
        if op in ('->', '<-') and tail and tail.start() >= prefix.end():
            line = line[:tail.start()]
        line = line[prefix.end():]
        if op.startswith('#'):
            style.update(align='center' if len(op) == 1 else 'left', first_line_indent=0)
            face.update(bold=True, scale={1:1.42, 2:1.23, 3:1.12}.get(len(op), 1.05))
            if len(op) == 2:
                face['underline'] = True
        elif op == '>':
            style.update(quote=True, first_line_indent=0 if quote_line else 7)
            if quote_line:
                style['quote_line'] = True
                face['italic'] = True
        elif op in ('->', '<-'):
            align = 'left' if op == '<-' else ('center' if tail and tail[1] == '<-' else 'right')
            style.update(align=align, first_line_indent=0)
        else:
            if op.endswith(']'):
                marker = '☑' if op[-2].lower() == 'x' else '☐'
            else:
                marker = '-' if op in ('*', '+') else op
            line = marker + ' ' + line
            style.update(align='left', first_line_indent=5)
    elif tail:
        style.update(align='left' if tail[1] == '<-' else 'right', first_line_indent=0)
        line = line[:tail.start()]

    flags = {1:{}, 2:{'underline':True}, 3:{'underline' if handwritten else 'bold':True},
             4:{'strike':True}, 5:{'wavy' if handwritten else 'italic':True},
             6:{}, 7:{'underline':True}, 8:{}}
    chunks = []
    runs = []
    pos = offset = 0

    def append(value, attrs):
        nonlocal offset
        if not value:
            return
        chunks.append(value)
        end = offset + len(value.encode('utf-16-le')) // 2
        if attrs:
            runs.append(dict(attrs, start=offset, end=end))
        offset = end

    for match in marks.finditer(line):
        if match.lastindex == 7 and not handwritten:
            # Existing CLI jobs can contain Python __names__.
            continue
        if match.start() and line[match.start()-1] == '\\':
            continue
        append(line[pos:match.start()], face)
        append(match[match.lastindex], {**face, **flags[match.lastindex]})
        pos = match.end()
    append(line[pos:], face)
    if runs:
        style['inline_runs'] = runs
    return ''.join(chunks), style


def _pipe(line):
    raw = line.strip()
    if len(raw) < 2 or not (raw.startswith('|') and raw.endswith('|')):
        return None
    cells, cell = [], []
    i = 1
    while i < len(raw):
        c = raw[i]
        if c == '\\' and i+1 < len(raw) and raw[i+1] in ('|', '\\'):
            i += 1
            cell.append(raw[i])
        elif c == '|':
            cells.append(''.join(cell).strip())
            cell = []
        else:
            cell.append(c)
        i += 1
    return cells if cells and not cell else None


def _rows(source, marks, handwritten, quote_line, *, objects=False):
    """Yield page, line and object records without visiting any image path."""
    lines = source.split('\n')
    i = 0
    while i < len(lines):
        line = lines[i]
        raw = line.strip()
        i += 1
        fence = _FENCE.fullmatch(line)
        if fence:
            token, language = fence[1], fence[2].strip().lower()
            first = i
            while i < len(lines):
                end = lines[i].strip()
                if len(end) >= len(token) and not end.strip(token[0]):
                    break
                i += 1
            if objects and language in ('qr', 'graph'):
                if i == len(lines):
                    raise ValueError(f'Unclosed {language} fence at line {first}.')
                yield language, '\n'.join(lines[first:i])
            else:
                for code_line in lines[first:i]:
                    yield 'line', (code_line, {})
            i += 1
            continue
        if raw in ('$$', r'\['):
            close = '$$' if raw == '$$' else r'\]'
            first = i
            while i < len(lines) and lines[i].strip() != close:
                i += 1
            if i == len(lines):
                raise ValueError(f'Unclosed display formula at line {first}.')
            yield 'line', ('$$' + ' '.join(s.strip() for s in lines[first:i]) + '$$', {})
            i += 1
            continue
        # A legacy divider followed immediately by \newpage stays a divider.
        if (raw == r'\newpage' or
                (raw == '===' and i < len(lines) and lines[i].strip() != r'\newpage')):
            yield 'break', None
            continue
        if re.fullmatch(r'={3,}|-{4,}', raw):
            yield 'line', ('', {'horizontal_rule':True})
            continue
        if objects:
            match = _IMAGE.fullmatch(raw)
            if match and re.search(r'.\.(?:gif|bmp|tiff?|png|jpe?g|webp)$', match[2].strip(), re.I):
                width = float((match[3] or '60').replace(',', '.'))
                if not 1 <= width <= 500:
                    raise ValueError('Specify an image width from 1 to 500 mm.')
                yield 'image', (match[2].strip().casefold(), match[1].strip(), width)
                continue
            row = _pipe(line)
            if row:
                rows = [row]
                while i < len(lines) and (following := _pipe(lines[i])):
                    if len(following) != len(row):
                        raise ValueError(f'Markdown table has inconsistent columns at line {i+1}.')
                    rows.append(following)
                    i += 1
                yield 'table', rows
                continue
        yield 'line', _paragraph(line, marks, handwritten, quote_line)


def _paragraphs(records):
    lines, styles = [], []
    pending = False
    for kind, value in records:
        if kind == 'break':
            pending = True
        else:
            line, style = value
            if pending and (line.strip() or style.get('horizontal_rule')):
                if lines:
                    style = dict(style, page_break_before=True)
                pending = False
            lines.append(line)
            styles.append(style)
    return '\n'.join(lines), styles


def markdown(source, marks, *, handwritten=False, quote_line=False):
    """Return formatted text without resolving objects or performing any I/O."""
    return _paragraphs(_rows(source, marks, handwritten, quote_line))


def _table(rows, size):
    from table_engine import check_size
    columns = len(rows[0])
    alignments = {}
    if len(rows) > 1 and all(re.fullmatch(r':?-{2,}:?', s) for s in rows[1]):
        signs = rows.pop(1)
        check_size(len(rows), columns)
        for c, sign in enumerate(signs):
            align = ('center' if sign.startswith(':') else 'right') if sign.endswith(':') else 'left'
            for r in range(len(rows)):
                alignments[f'{r}:{c}'] = align
    else:
        check_size(len(rows), columns)
    weights = [max(2, math.sqrt(3+min(100, max(map(len, col))))) for col in zip(*rows)]
    return dict(rows=len(rows), cols=columns, cells_data=rows, col_widths_mm=weights,
                alignments=alignments, header_rows=int(len(rows)>1), repeat_header=True,
                row_height_mm=max(10., size/.56), font_size_mm=size)


def _graph(raw, w, h):
    from graph_engine import graph_engine
    spec = {}
    if len(raw) > 1024:
        raise ValueError('Graph block exceeds 1024 characters.')
    for line in raw.replace('−', '-').splitlines():
        line = line.strip()
        if not line:
            continue
        limits = re.fullmatch(r'([xy])\s*:\s*(.+)', line, re.I)
        if limits:
            axis = limits[1].lower()
            parts = [s.strip() for s in limits[2].split('..')]
            if axis+'_min' in spec or len(parts)!=2 or not all(_NUMBER.fullmatch(s) for s in parts):
                raise ValueError('Specify each graph range once, for example x: -6..6.')
            a,b = [float(s.replace(',', '.')) for s in parts]
            if not (-1e6 <= a < b <= 1e6 and b-a >= 1e-6):
                raise ValueError('Invalid graph range.')
            spec.update({axis+'_min':a, axis+'_max':b})
        else:
            expr = re.sub(r'^(?:y|f\s*\(\s*x\s*\))\s*=\s*', '', line, flags=re.I)
            if 'expr' in spec or not re.fullmatch(r'[a-zA-Z0-9 +*/%^().,\t-]{1,512}', expr):
                raise ValueError('Specify one graph function.')
            spec['expr'] = expr
    if 'expr' not in spec or min(w,h) < 18:
        raise ValueError('Missing graph expression or insufficient space.')
    result = graph_engine.render_graph(**{'x_min':-6,'x_max':6,**spec}, width_mm=w, height_mm=h)
    if not result['success']:
        raise ValueError(result['error'])
    return result


def render(section, marks, cli, args, backend, warnings, title):
    from studio_word import Flow
    background = cli.ruling(args)
    records = list(_rows(section, marks, args.md_handwritten, args.md_quote_line, objects=True))
    count = sum(kind not in ('line','break') for kind,_ in records)
    if not count:
        body = cli.document(args,backend)
        body['text']['content'],body['realism']['paragraph_styles'] = _paragraphs(records)
        return cli.body_part(backend,body,title,background)
    if count > cli.MAX_PAGES or len(args.md_asset)>100:
        raise ValueError('Too many Markdown blocks or attachments.')
    assets = {}
    for value in args.md_asset:
        path = cli.local(value)
        key = path.name.casefold()
        if key in assets:
            raise ValueError('Name every --md-asset uniquely.')
        assets[key] = path

    flow = Flow(warnings,backend.font_engine,lambda:cli.document(args,backend),cli.content_box,
                lambda body:cli.body_part(backend,body,title,background),
                lambda model,x,y,w:cli.table_model(args,model,x,y,w),
                lambda raw:cli.photo_settings(args,raw),cli.MAX_PAGES,cli.MAX_TOTAL_POINTS)
    pending = []
    for kind,value in records+[('end',None)]:
        if kind == 'line':
            pending.append((kind,value))
            continue
        if pending:
            content,styles = _paragraphs(pending)
            if not content.strip() and any(s.get('horizontal_rule') for s in styles):
                for s in styles:
                    if s.get('horizontal_rule'):
                        if flow.cursor+flow.gap>flow.bottom:
                            flow.start_page()
                        y = flow.cursor+flow.gap
                        flow.append('rule',dict(strokes=[[[flow.x,y],[flow.x+flow.width,y]]]))
            else:
                flow.text(content,styles)
            pending.clear()
        if kind == 'break' and flow.layers['blocks']:
            flow.start_page()
        elif kind == 'table':
            flow.table(_table(value,flow.letter))
        elif kind in ('qr','graph'):
            if kind == 'qr':
                from vector_studio import qr
                w=h=min(40.,flow.width,flow.height)
                layer=qr(value,w,args.pen)
            else:
                w,h=min(76.,flow.width),min(46.,flow.height)
                layer=_graph(value,w,h)
            if flow.cursor+h>flow.bottom:
                flow.start_page()
            x,y=flow.x+(flow.width-w)/2,flow.cursor
            lines=[[[x+u,y+v] for u,v in line] for line in layer['strokes']]
            flow.append(kind,dict(strokes=lines),(x,y,w,h))
        elif kind == 'image':
            name,caption,width = value
            if name not in assets:
                raise ValueError('Supply the named image using --md-asset: '+name)
            raw = cli.read_bytes(assets[name],24*1024*1024)
            from PIL import Image
            with Image.open(io.BytesIO(raw)) as im:
                if im.width*im.height > 32_000_000 or min(im.size)<2:
                    raise ValueError('Image exceeds 32 megapixels or is too small.')
                width=min(width,flow.width)
                ratio=im.width/im.height if im.getexif().get(274) in (5,6,7,8) else im.height/im.width
            gap=flow.gap+9.3 if caption else 0
            width=min(width,(flow.height-gap)/ratio)
            if min(width,width*ratio)<1:
                raise ValueError('Image and caption do not fit.')
            if flow.cursor+width*ratio+gap>flow.bottom:
                flow.start_page()
            flow.image(dict(base64=base64.b64encode(raw).decode('ascii'),
                            word=dict(width_mm=width,height_mm=width*ratio)),'center',False)
            if caption:
                from photo_studio import _caption
                font=flow.fonts.get_font(flow.document()['text']['font_id'])
                x,y=flow.x+(flow.width-width)/2,flow.cursor
                data=_caption(dict(photo_caption=dict(text=caption,size_mm=4.,height_mm=9.3),
                              width=width,height=0,x=x,y=y),font['glyphs'],font.get('cap_height',20.))
                flow.append('caption',dict(strokes=data['strokes'],missing=data['missing_glyphs']),(x,y,width,9.3))
    if len(flow.pages)>1 and not flow.pages[-1]['blocks'] and not flow.pages[-1]['missing']:
        flow.pages.pop()
    return cli.Part(title,len(flow.pages),flow.pages.__getitem__,background)

