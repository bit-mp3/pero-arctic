"""Local-only import and preview for handwritten tables. No Office process, macros or network access."""
import asyncio
import base64
import csv
import io
import math
import posixpath
import re
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

from aiohttp import web

from table_engine import (MAX_ROWS, MAX_COLS, MAX_CELLS, MAX_CHARS, MAX_CELL_CHARS,
                          TableError, check_size, fit_rows, normalize, render_segment, table_engine)

MAX_UPLOAD = 16 * 1024 * 1024
MAX_SHEETS = 64
MAX_PIXELS = 24_000_000


def _check_import(sheets):
    if (len(sheets) > MAX_SHEETS or sum(s['rows'] * s['cols'] for s in sheets) > MAX_CELLS * 4 or
            sum(len(v) for s in sheets for row in s['cells_data'] for v in row) > MAX_CHARS * 2):
        raise TableError('Слишком много данных. Сохраните нужный лист отдельно.',
                         'Too much data. Save the sheet you need separately.')


def _sheet(name, cells, merges=None, **meta):
    rows = len(cells)
    cols = max(map(len, cells), default=0)
    check_size(rows, cols)
    model = normalize(dict(rows=rows, cols=cols, cells_data=cells, merges=merges or [],
                           font_size_mm=4., row_height_mm=9., double_header=False, x=0., y=0., **meta))
    model['name'] = str(name)[:120]
    return model


def _xml(archive, name):
    info = archive.getinfo(name)
    if info.file_size > MAX_UPLOAD:
        raise TableError('Слишком большой лист.', 'Sheet is too large.')
    xml = archive.read(info)
    if re.search(rb'<!\s*(?:DOCTYPE|ENTITY)', xml.replace(b'\x00', b''), re.I):
        raise TableError('Внешние определения XML не поддерживаются.', 'XML document types and entities are not supported.')
    return ET.fromstring(xml)


def _value(node, tag, default=None):
    if node is None:
        return default
    return next((v for k, v in node.attrib.items() if k.split('}')[-1] == tag), default)


def _word_table(node, name):
    from word_math import paragraph_with_math
    if node.find('.//{*}tbl') is not None:
        raise TableError('Вложенная таблица.', 'Nested table.')
    widths = [float(_value(c, 'w', 0)) * 25.4 / 1440 for c in node.findall('{*}tblGrid/{*}gridCol')]
    rows, merges, heights, alignments = [], [], [], {}
    vertical, header = {}, 0
    for r, tr in enumerate(node.findall('{*}tr')):
        if tr.find('{*}trPr/{*}tblHeader') is not None and r == header:
            header += 1
        twips = int(_value(tr.find('{*}trPr/{*}trHeight'), 'val', 0))
        heights.append(max(6., twips * 25.4 / 1440) if twips else 9.)
        start = int(_value(tr.find('{*}trPr/{*}gridBefore'), 'val', 0))
        if not 0 <= start < MAX_COLS:
            raise ValueError('gridBefore')
        row = [''] * start
        continued = {}
        for tc in tr.findall('{*}tc'):
            c = len(row)
            span = int(_value(tc.find('{*}tcPr/{*}gridSpan'), 'val', 1))
            if span < 1:
                raise ValueError('gridSpan')
            check_size(r + 1, c + span)
            vm = tc.find('{*}tcPr/{*}vMerge')
            paragraphs = tc.findall('{*}p')
            val = '\n'.join(paragraph_with_math(p) for p in paragraphs).strip()
            alignment = _value(tc.find('{*}p/{*}pPr/{*}jc'), 'val')
            if alignment in ('center', 'left', 'right'):
                alignments[f'{r}:{c}'] = alignment
            if vm is not None and _value(vm, 'val', 'continue') == 'continue':
                area = vertical.get(c)
                if area is None or area['cols'] != span:
                    raise ValueError('vMerge')
                area['rows'] += 1
                if val:
                    rows[area['r']][c] = (rows[area['r']][c] + '\n' + val).strip()
                    val = ''
            elif span > 1 or vm is not None:
                area = dict(r=r, c=c, rows=1, cols=span)
                merges.append(area)
            if vm is not None:
                continued[c] = area
            row.extend([val] + [''] * (span - 1))
        rows.append(row)
        vertical = continued
    cols = max(map(len, rows), default=0)
    if not widths or len(widths) != cols or min(widths) < .5:
        widths = None
    return _sheet(name, rows, merges, col_widths_mm=widths, row_heights_mm=heights,
                  alignments=alignments, header_rows=header)


def word_tables(tree, tables):
    """Move supported Word tables into editable objects. Leave unsupported ones in the text stream."""
    skip = set()
    for i, node in enumerate(tree.findall('.//{*}body/{*}tbl')):
        try:
            sheet = _word_table(node, f'Word {i + 1}')
            _check_import([*tables, sheet])
        except (ValueError, KeyError, TypeError, IndexError, OverflowError):
            continue
        tables.append(sheet)
        skip.update(node.iterfind('.//{*}p'))
    return skip


def _preview(body, backend):
    if not isinstance(body, dict) or not isinstance(body.get('page'), dict) or not isinstance(body.get('table'), dict):
        raise TableError('Проверьте параметры листа.', 'Check page settings.')
    page = body['page']
    font = backend.font_engine.get_font(str(body.get('font_id', 'font_01'))) or {}
    source = body['table']
    grow = body.get('fit_rows') is True
    if grow:
        source = fit_rows(source, font.get('glyphs'), font.get('cap_height', 20.))
    pages = table_engine.layout_pages([source], font.get('glyphs'), font.get('cap_height', 20.), [], page)
    keys = list(pages)
    index = min(max(int(body.get('index', 0)), 0), len(keys) - 1)
    segment = pages[keys[index]][0]
    t = segment.table
    width = float(page.get('width', 210.))
    if not math.isfinite(width) or not 0 < width <= 2000:
        raise TableError('Проверьте ширину листа.', 'Check page width.')
    if t['x'] < 0 or t['y'] < 0 or t['x'] + t['width'] > width + .001:
        raise TableError('Таблица выходит за лист. Подгоните ширину или измените отступ.',
                         'Table extends beyond the page. Fit its width or change the offset.')
    result = dict(success=True) if body.get('measure') else render_segment(segment)
    if grow:
        result['row_heights_mm'] = t['row_heights_mm']
    result.update(index=index, positions=[p[0].position() for p in pages.values()],
                  header_rows=t['header_rows'], font_name=str(font.get('name', '')))
    return result


def _error(request, exc):
    if isinstance(exc, TableError):
        ru, en = str(exc), exc.en
    else:
        ru = 'Не удалось прочитать таблицу. Проверьте формат, размеры и содержимое файла.'
        en = 'Could not read the table. Check the file format, size and contents.'
    return web.json_response({'success': False, 'error': en if request.query.get('lang') == 'en' else ru}, status=400)


def install(app, backend):
    """Local table endpoints never use the serial connection or live print session."""
    gate = asyncio.Semaphore(2)

    async def preview(request):
        try:
            async with gate:
                body = await request.json()
                return await asyncio.to_thread(lambda: web.json_response(_preview(body, backend)))
        except (ValueError, TypeError, OverflowError, KeyError, IndexError) as exc:
            return _error(request, exc)

    async def upload(request):
        try:
            async with gate:
                reader = await request.multipart()
                part = await reader.next()
                if not part or part.name != 'file' or not part.filename:
                    raise TableError('Выберите файл с таблицей.', 'Select a table file.')
                data = bytearray()
                while True:
                    chunk = await part.read_chunk()
                    if not chunk:
                        break
                    data.extend(chunk)
                    if len(data) > MAX_UPLOAD:
                        raise TableError('Файл больше 16 МБ.', 'File is larger than 16 MB.')
                target = int(request.query.get('page', 1))
                aspect = (float(request.query.get('width', 210)), float(request.query.get('height', 297)))
                ocr = None
                if request.query.get('ocr'):
                    language = request.query['ocr']
                    if not re.fullmatch(r'[A-Za-z]{2,3}(?:-[a-zA-Z0-9]{2,8}){0,3}', language):
                        raise TableError('Проверьте язык распознавания.', 'Check the OCR language.')
                    ocr = (Path(backend.STATIC_DIR) / 'tools' / 'recognize_image.ps1', language,
                           int(request.query.get('sheet', 0)))
                result = await asyncio.to_thread(import_tables, part.filename, bytes(data), target, aspect, ocr)
                return web.json_response(result)
        except Exception as exc:
            return _error(request, exc)

    async def workbook(request):
        try:
            if request.content_length is not None and request.content_length > MAX_UPLOAD:
                raise TableError('Таблицы занимают больше 16 МБ.', 'The tables exceed 16 MB.')
            async with gate:
                body = await request.json()
                en = request.query.get('lang') == 'en'
                result = await asyncio.to_thread(export_workbook, body.get('tables'), en)
                return web.Response(body=result,content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                                    headers={'Content-Disposition':'attachment; filename="Arctic.xlsx"','Cache-Control':'no-store'})
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError,UnicodeError) as exc:
            return _error(request,exc)

    app.router.add_post('/api/table-studio/preview', preview)
    app.router.add_post('/api/table-studio/import', upload)
    app.router.add_post('/api/table-studio/xlsx', workbook)


def _cell_ref(ref):
    coord = re.fullmatch(r'\$?([A-Za-z]{1,3})\$?([1-9]\d*)', ref or '')
    if not coord:
        raise TableError('Неверный адрес ячейки.', 'Invalid cell address.')
    col = 0
    for ch in coord.group(1).upper():
        col = col * 26 + ord(ch) - 64
    return int(coord.group(2)) - 1, col - 1


def _csv_sheet(data, ext):
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        text = data.decode('utf-16')
    else:
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = data.decode('cp1251')
    if '\0' in text:
        raise TableError('Бинарный файл не похож на CSV.', 'This binary file is not a CSV.')
    if ext == 'tsv':
        delimiter = '\t'
    elif text.lower().startswith('sep=') and len(text) > 5 and text[5] in '\r\n' and text[4] in ',;\t|':
        delimiter, text = text[4], text[5:].lstrip('\r\n')
    else:
        try:
            delimiter = csv.Sniffer().sniff(text[:4096], delimiters=',;\t|').delimiter
        except csv.Error:
            delimiter = ','
    rows = []
    for row in csv.reader(io.StringIO(text, newline=''), delimiter=delimiter, strict=True):
        check_size(len(rows) + 1, max(1, len(row)))
        rows.append(row)
    return _sheet(ext.upper(), rows)


def _xlsx_styles(z):
    if 'xl/styles.xml' not in z.namelist():
        return []
    styles = _xml(z, 'xl/styles.xml')
    fmts = {int(f.get('numFmtId')): f.get('formatCode', '') for f in styles.findall('{*}numFmts/{*}numFmt')}
    result = []
    for xf in styles.findall('{*}cellXfs/{*}xf'):
        fid = int(xf.get('numFmtId', 0))
        result.append((fid, fmts.get(fid, ''), _value(xf.find('{*}alignment'), 'horizontal')))
    return result


def _excel_number(value, fmt, date1904):
    """Preserve common date, time, percent and zero-padded numeric formats."""
    from datetime import datetime, timedelta
    fid, pattern, _ = fmt
    if not value or not (fid or pattern):
        return value
    try:
        n = float(value)
        if not math.isfinite(n):
            return value
        pattern = re.sub(r'"[^"]*"|\\.', '', pattern.lower().split(';', 1)[0])
        date = 14 <= fid <= 17 or fid == 22 or bool(re.search('[yd]', pattern))
        clock = 18 <= fid <= 22 or 45 <= fid <= 47 or bool(re.search('[hs]', pattern))
        if date or clock:
            epoch = datetime(1904, 1, 1) if date1904 else datetime(1899, 12, 30 if n >= 60 else 31)
            stamp = epoch + timedelta(days=n)
            parts = []
            if date:
                parts.append(stamp.strftime('%d.%m.%Y'))
            if clock:
                parts.append(stamp.strftime('%H:%M:%S' if fid in (19, 21, 45, 46, 47) or 's' in pattern else '%H:%M'))
            return ' '.join(parts)
        if not pattern:
            pattern = {1: '0', 2: '0.00', 3: '0', 4: '0.00', 9: '0%', 10: '0.00%'}.get(fid, '')
        if re.fullmatch(r'[#,]*0{1,32}(\.0{1,12})?%?', pattern):
            percent = '%' if pattern.endswith('%') else ''
            left, _, right = pattern.rstrip('%').partition('.')
            n = n * 100 if percent else n
            padded = f'{n:.{len(right)}f}'.zfill(left.count('0') + (len(right) + 1 if right else 0) + int(n < 0))
            return padded + percent
    except (ValueError, OverflowError):
        pass
    return value


def _rich_text(node):
    if node is None:
        return ''
    chunks = []
    for child in node:
        tag = child.tag.rsplit('}', 1)[-1]
        if tag == 't':
            chunks.append(child.text or '')
        elif tag == 'r':
            chunks.append(child.findtext('{*}t', ''))
    return ''.join(chunks)


def _xlsx_sheet(name, root, strings, styles, date1904, own=False):
    values, merges, aligns = {}, [], {}
    nr = nc = chars = unresolved = 0
    for ri, row in enumerate(root.findall('{*}sheetData/{*}row')):
        fallback = 0
        for cell in row.findall('{*}c'):
            if cell.get('r'):
                r, c = _cell_ref(cell.get('r'))
            else:
                r, c = int(row.get('r', ri + 1)) - 1, fallback
            fallback = c + 1
            if r < 0:
                raise ValueError('row')
            typ = cell.get('t', 'n')
            raw = cell.findtext('{*}v', '')
            formula = cell.findtext('{*}f', '')
            style = int(cell.get('s', 0))
            fmt = styles[style] if 0 <= style < len(styles) else (0, '', None)
            if typ == 'inlineStr':
                raw = _rich_text(cell.find('{*}is'))
            elif typ == 's':
                idx = int(raw)
                if not 0 <= idx < len(strings):
                    raise ValueError('sharedStrings')
                raw = strings[idx]
            elif typ == 'b' and raw:
                raw = 'TRUE' if raw == '1' else 'FALSE'
            elif typ == 'n':
                raw = _excel_number(raw, fmt, date1904)
            if not raw and formula:
                raw = '=' + formula
                unresolved += 1
            if not raw and typ != 'inlineStr':
                continue
            nr, nc = max(nr, r + 1), max(nc, c + 1)
            check_size(nr, nc)
            chars += len(raw)
            if chars > MAX_CHARS:
                raise TableError('Слишком много текста на листе.', 'Too much sheet text.')
            values[r, c] = raw
            if fmt[2] in ('left', 'center', 'right'):
                aligns[f'{r}:{c}'] = fmt[2]
    for merge in root.findall('{*}mergeCells/{*}mergeCell'):
        start, _, end = merge.get('ref', '').partition(':')
        r, c = _cell_ref(start)
        rr, cc = _cell_ref(end or start)
        nr, nc = max(nr, rr + 1), max(nc, cc + 1)
        check_size(nr, nc)
        if r > rr or c > cc or len(merges) >= MAX_CELLS:
            raise ValueError('merge')
        merges.append(dict(r=r, c=c, rows=rr - r + 1, cols=cc - c + 1))
    if not nr or not nc:
        return _sheet(name, [['']], header_rows=0)
    widths, heights = [22.] * nc, [9.] * nr
    for col in root.findall('{*}cols/{*}col'):
        lo, hi = max(0, int(col.get('min', 1)) - 1), min(nc, int(col.get('max', nc)))
        for c in range(lo, hi):
            widths[c] = min(500., max(5., float(col.get('width', 11)) * 1.85))
    for ri, row in enumerate(root.findall('{*}sheetData/{*}row')):
        r = int(row.get('r', ri + 1)) - 1
        if row.get('ht') and 0 <= r < nr:
            heights[r] = min(500., max(6., float(row.get('ht')) * 25.4 / 72))
    cells = [[values.get((r, c), '') for c in range(nc)] for r in range(nr)]
    pane = root.find('{*}sheetViews/{*}sheetView/{*}pane')
    header = min(nr, max(0, int(float(pane.get('ySplit',1))))) if pane is not None and pane.get('state')=='frozen' else (0 if own else 1)
    sheet = _sheet(name, cells, merges, col_widths_mm=widths, row_heights_mm=heights, alignments=aligns, header_rows=header)
    sheet['formula_text_count'] = unresolved
    return sheet


def _xlsx(z):
    workbook = _xml(z, 'xl/workbook.xml')
    rels = _xml(z, 'xl/_rels/workbook.xml.rels')
    date1904 = _value(workbook.find('{*}workbookPr'), 'date1904') in ('true', '1')
    targets = {}
    for rel in rels:
        if rel.get('TargetMode', '').lower() == 'external':
            continue
        target = rel.get('Target', '')
        path = posixpath.normpath(posixpath.join('xl', target)).lstrip('/')
        if path.startswith('xl/worksheets/') and path.endswith('.xml') and '\\' not in path:
            targets[rel.get('Id')] = path
    strings = []
    if 'xl/sharedStrings.xml' in z.namelist():
        strings = [_rich_text(node) for node in _xml(z, 'xl/sharedStrings.xml').findall('{*}si')]
    styles = _xlsx_styles(z)
    result = []
    for sheet in workbook.findall('{*}sheets/{*}sheet'):
        target = targets.get(_value(sheet, 'id'))
        if not target:
            continue
        own = _value(workbook.find('{*}fileVersion'),'appName') == 'Arctic'
        result.append(_xlsx_sheet(sheet.get('name', 'Sheet'), _xml(z, target), strings, styles, date1904,own))
        _check_import(result)
    return result


def _ods_value(cell):
    def paragraph(p):
        parts = []
        for n in p.iter():
            if n.text:
                parts.append(n.text)
            if n.tag.endswith('}s'):
                parts.append(' ' * min(MAX_CELL_CHARS, max(1, int(_value(n, 'c', 1)))))
            if n.tag.endswith('}tab'):
                parts.append('\t')
            if n.tag.endswith('}line-break'):
                parts.append('\n')
            if n is not p and n.tail:
                parts.append(n.tail)
        return ''.join(parts)
    display = '\n'.join(paragraph(p) for p in cell.findall('{*}p'))
    return display or next((_value(cell, attr) for attr in ('string-value', 'value', 'date-value',
                                                              'time-value', 'boolean-value', 'formula') if _value(cell, attr)), '')


def _ods(z):
    root = _xml(z, 'content.xml')
    results = []
    for tab in root.findall('.//{*}spreadsheet/{*}table'):
        # LibreOffice writes up to a million repeated *empty* trailing rows.
        # Keep their offsets lazily and never expand an unbounded repeat.
        values, merges, nr, nc, r, chars = {}, [], 0, 0, 0, 0
        for row in tab.iterfind('.//{*}table-row'):
            repeat = int(_value(row, 'number-rows-repeated', 1))
            if repeat < 1:
                raise ValueError('row repeat')
            c = 0
            for cell in row:
                if not cell.tag.endswith(('}table-cell', '}covered-table-cell')):
                    continue
                count = int(_value(cell, 'number-columns-repeated', 1))
                rs = int(_value(cell, 'number-rows-spanned', 1))
                cs = int(_value(cell, 'number-columns-spanned', 1))
                if min(count, rs, cs) < 1:
                    raise ValueError('column repeat')
                val = _ods_value(cell)
                if val or rs > 1 or cs > 1:
                    nr = max(nr, r + repeat + rs - 1)
                    nc = max(nc, c + count + cs - 1)
                    check_size(nr, nc)
                    chars += len(val) * repeat * count
                    if chars > MAX_CHARS:
                        raise TableError('Слишком много текста на листе.', 'Too much sheet text.')
                    for y in range(r, r + repeat):
                        for x in range(c, c + count):
                            values[y, x] = val
                            if rs > 1 or cs > 1:
                                merges.append(dict(r=y, c=x, rows=rs, cols=cs))
                c += count
            r += repeat
        cells = [[values.get((r, c), '') for c in range(max(nc, 1))] for r in range(max(nr, 1))]
        results.append(_sheet(_value(tab, 'name', 'Sheet'), cells, merges))
        _check_import(results)
    return results


def _office_file(data, ext):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        parts = archive.infolist()
        if (len(parts) > 3000 or len({p.filename for p in parts}) != len(parts) or
                sum(p.file_size for p in parts) > 96 * 1024 * 1024 or any(p.flag_bits & 1 for p in parts)):
            raise TableError('Защищённый, повреждённый или слишком большой файл.',
                             'The file is encrypted, invalid or too large.')
        if ext == 'xlsx':
            return _xlsx(archive)
        if ext == 'ods':
            return _ods(archive)
        result = []
        word_tables(_xml(archive, 'word/document.xml'), result)
        return result


def import_tables(filename, data, page_number=1, page_size=(210., 297.), ocr=None):
    if not data or len(data) > MAX_UPLOAD:
        raise TableError('Выберите непустой файл до 16 МБ.', 'Select a non-empty file of up to 16 MB.')
    if len(page_size) != 2 or any(not 0 < v <= 2000 for v in page_size):
        raise TableError('Проверьте размер листа.', 'Check page size.')
    ext = filename.rpartition('.')[-1].lower()
    pages = 1
    if ext in ('csv', 'tsv'):
        sheets = [_csv_sheet(data, ext)]
    elif ext in ('xlsx', 'ods', 'docx'):
        sheets = _office_file(data, ext)
    elif ext in ('jpg', 'jpeg', 'png', 'webp', 'bmp', 'tif', 'tiff'):
        sheets = detect_tables(_read_scan(data), page_size, 'Scan', ocr=ocr)
    elif ext == 'pdf':
        sheets, pages = _pdf_tables(data, page_number, ocr)
    else:
        raise TableError('Нужны XLSX, ODS, CSV, TSV, DOCX, PDF или фото.', 'Use XLSX, ODS, CSV, TSV, DOCX, PDF or an image.')
    _check_import(sheets)
    if not sheets and ext != 'pdf':
        raise TableError('Таблица не найдена. Нужна видимая сетка с внешней рамкой.',
                         'No table found. Use a visible grid with an outer border.')
    return dict(success=True, sheets=sheets, page=page_number, pages=pages)


def _read_scan(data):
    import numpy as np
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(data)) as original:
        if original.width * original.height > MAX_PIXELS or min(original.size) < 24:
            raise TableError('Нужно фото до 24 мегапикселей.', 'Use a photo of up to 24 megapixels.')
        img = ImageOps.exif_transpose(original)
        img.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
        if 'A' in img.getbands() or 'transparency' in img.info:
            rgba = img.convert('RGBA')
            gray = Image.new('L', img.size, 'white')
            gray.paste(rgba.convert('L'), mask=rgba.getchannel('A'))
        else:
            gray = img.convert('L')
        return np.asarray(gray)


def _line_centers(mask, axis):
    import numpy as np
    projection = np.count_nonzero(mask, axis=axis)
    hits = np.where(projection >= max(9, mask.shape[axis] * .105))[0]
    groups = []
    for pos in hits.tolist():
        if not groups or pos - groups[-1][-1] > 3:
            groups.append([])
        groups[-1].append(pos)
    return [int(round(float(np.average(g, weights=projection[g])))) for g in groups]


def _divider(mask, at, lo, hi):
    import numpy as np
    cut = max(1, round((hi - lo) * .17))
    region = mask[max(0, at - 2):at + 3, lo + cut:hi - cut]
    return region.size > 0 and np.any(region, axis=0).mean() > .52


def _merged_rectangles(hmask, vmask, xs, ys):
    """Infer a span only if every interior divider of the rectangle is absent."""
    nr, nc = len(ys) - 1, len(xs) - 1
    parent = list(range(nr * nc))

    def root(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    absent = set()
    for r in range(nr):
        for c in range(nc):
            i = r * nc + c
            if c > 0 and not _divider(vmask.T, xs[c], ys[r], ys[r + 1]):
                parent[root(i)] = root(i - 1)
                absent.add((i, i - 1))
            if r > 0 and not _divider(hmask, ys[r], xs[c], xs[c + 1]):
                parent[root(i)] = root(i - nc)
                absent.add((i, i - nc))
    groups = {}
    for i in range(len(parent)):
        groups.setdefault(root(i), []).append(i)
    merges = []
    for cells in groups.values():
        if len(cells) < 2:
            continue
        r0, r1 = cells[0] // nc, cells[-1] // nc
        c0, c1 = min(i % nc for i in cells), max(i % nc for i in cells)
        if ((r1 - r0 + 1) * (c1 - c0 + 1) == len(cells) and
                all((i % nc == c0 or (i, i - 1) in absent) and
                    (i // nc == r0 or (i, i - nc) in absent) for i in cells)):
            merges.append(dict(r=r0, c=c0, rows=r1 - r0 + 1, cols=c1 - c0 + 1))
    return merges


def _scan_grid(ink):
    import cv2
    import numpy as np
    height, width = ink.shape
    # Short closing heals small gaps. Opening separates pen-size text from long ruling.
    def lines(direction):
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, direction)
        return cv2.morphologyEx(ink, cv2.MORPH_OPEN, kernel)
    hmask = lines((max(10, width // 40), 1))
    vmask = lines((1, max(10, height // 40)))
    xs, ys = _line_centers(vmask, 0), _line_centers(hmask, 1)
    if len(xs) < 2 or len(ys) < 2 or len(xs) + len(ys) < 5:
        return None
    if len(xs) > MAX_COLS * 3 or len(ys) > MAX_ROWS + 1:
        return None
    crossings = cv2.bitwise_and(cv2.dilate(vmask, np.ones((5, 3), np.uint8)),
                                cv2.dilate(hmask, np.ones((3, 5), np.uint8)))

    def crosses(x, y):
        return bool(crossings[max(0, y - 3):y + 4, max(0, x - 3):x + 4].any())
    xs = [x for x in xs if sum(crosses(x, y) for y in ys) >= 2]
    ys = [y for y in ys if sum(crosses(x, y) for x in xs) >= 2]
    if len(xs) < 2 or len(ys) < 2 or len(xs) + len(ys) < 5:
        return None
    if (min(np.diff(xs)) < 5 or min(np.diff(ys)) < 5 or
            not all(_divider(vmask.T, x, ys[0], ys[-1]) for x in (xs[0], xs[-1])) or
            not all(_divider(hmask, y, xs[0], xs[-1]) for y in (ys[0], ys[-1]))):
        return None
    check_size(len(ys) - 1, len(xs) - 1)
    return xs, ys, _merged_rectangles(hmask, vmask, xs, ys)


def _map_pdf_text(texts, xs, ys, transform, rows, merges):
    import bisect
    import cv2
    import numpy as np
    owners = {(y, x): (a['r'], a['c']) for a in merges
              for y in range(a['r'], a['r'] + a['rows']) for x in range(a['c'], a['c'] + a['cols'])}
    if not texts:
        return
    points = np.float32([[[x, y]] for x, y, _ in texts])
    projected = cv2.perspectiveTransform(points, transform)
    parts = {}
    for (_, _, text), ((x, y),) in zip(texts, projected):
        r, c = bisect.bisect_right(ys, y) - 1, bisect.bisect_right(xs, x) - 1
        if 0 <= r < len(rows) and 0 <= c < len(rows[r]):
            parts.setdefault(owners.get((r, c), (r, c)), []).append((round(y / 3), x, text))
    for (r, c), pieces in parts.items():
        rows[r][c] = ' '.join(v[2] for v in sorted(pieces))


def _read_grid_cells(gray, model, script, language, geometry):
    """Run Windows OCR once on a straightened, de-ruled scan. No text leaves the PC."""
    import bisect
    import cv2
    import numpy as np
    from image_labels import run_ocr
    xs, ys, transform, size = geometry
    flat = cv2.warpPerspective(gray, transform, size, borderValue=255)
    owners = {(y, x): (a['r'], a['c']) for a in model['merges']
              for y in range(a['r'], a['r'] + a['rows']) for x in range(a['c'], a['c'] + a['cols'])}
    for r in range(model['rows']):
        for c in range(model['cols']):
            start = xs[c], ys[r]
            weight = max(2, min(8, round(min(xs[c + 1] - xs[c], ys[r + 1] - ys[r]) / 10)))
            anchor = owners.get((r, c), (r, c))
            if anchor[0] == r:
                cv2.line(flat, start, (xs[c + 1], ys[r]), 255, weight)
            if anchor[1] == c:
                cv2.line(flat, start, (xs[c], ys[r + 1]), 255, weight)
    cv2.rectangle(flat, (xs[0], ys[0]), (xs[-1], ys[-1]), 255, 7)
    ok, encoded = cv2.imencode('.png', flat)
    if not ok:
        raise TableError('Не удалось подготовить снимок.', 'Could not prepare image.')
    try:
        read = run_ocr(script, base64.b64encode(encoded).decode('ascii'), language, keep_words=True, page_mode=True)
    except Exception as exc:
        raise TableError('Проверьте язык распознавания в Windows. Можно заполнить таблицу вручную.',
                         'Check your Windows OCR language pack. You can fill cells manually.') from exc
    parts = {}
    for i, line in enumerate(read.get('lines', ())):
        for word in line.get('words') or [line]:
            x = word['x'] + word['width'] / 2
            y = word['y'] + word['height'] / 2
            r, c = bisect.bisect_right(ys, y) - 1, bisect.bisect_right(xs, x) - 1
            if 0 <= r < model['rows'] and 0 <= c < model['cols']:
                anchor = owners.get((r, c), (r, c))
                parts.setdefault(anchor, {}).setdefault(i, []).append((x, word['text']))
    for (r, c), lines in parts.items():
        if not model['cells_data'][r][c].strip():
            value = '\n'.join(' '.join(t for _, t in sorted(words)) for words in lines.values())
            if len(value) > MAX_CELL_CHARS:
                raise TableError('Слишком много текста в ячейке.', 'Too much text in a cell.')
            model['cells_data'][r][c] = value


def detect_tables(gray, page_size=(210., 297.), label='Scan', texts=(), ocr=None):
    """Rectify each grid independently. Absolute image placement assumes a full page image."""
    import cv2
    import numpy as np
    height, width = gray.shape
    if height * width > MAX_PIXELS or min(height, width) < 24:
        raise TableError('Недопустимый размер изображения.', 'Invalid image dimensions.')
    ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                cv2.THRESH_BINARY_INV, 31, 12)
    ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(ink, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    candidates = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < max(400, width * height * .0025):
            continue
        quad = cv2.approxPolyDP(cnt, .018 * cv2.arcLength(cnt, True), True)
        if len(quad) != 4 or not cv2.isContourConvex(quad):
            continue
        corners = np.float32(quad[:, 0])
        x, y, w, h = cv2.boundingRect(quad)
        if min(w, h) < 22 or area / (w * h) < .48:
            continue
        candidates.append((area, corners))
    candidates.sort(key=lambda t: -t[0])
    accepted, imported, regions = [], [], {}
    # Keep a whole-page alternative for imperfect outer contours.
    for i, (_, points) in enumerate(candidates[:72] + [(0, None)]):
        if points is None:
            if imported:
                break
            matrix = np.eye(3, dtype=np.float64)
            roi = ink
        else:
            if any(cv2.pointPolygonTest(q, tuple(float(v) for v in points.mean(axis=0)), False) >= 0 for q in accepted):
                continue
            # Order the corners clockwise starting from the top left.
            center = points.mean(axis=0)
            points = points[np.argsort(np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0]))]
            points = np.roll(points, -int(points.sum(axis=1).argmin()), axis=0)
            sides = np.linalg.norm(np.roll(points, 1, axis=0) - points, axis=1)
            w, h = int(round((sides[1] + sides[3]) / 2)), int(round((sides[0] + sides[2]) / 2))
            if min(w, h) < 20:
                continue
            pad = 5
            corners = np.float32([[0, 0], [w, 0], [w, h], [0, h]]) + pad
            matrix = cv2.getPerspectiveTransform(points, corners)
            roi = cv2.warpPerspective(ink, matrix, (w + pad * 2, h + pad * 2), flags=cv2.INTER_NEAREST)
        found = _scan_grid(roi)
        if found is None:
            continue
        xs, ys, merges = found
        rect = np.float32([[[xs[0], ys[0]], [xs[-1], ys[0]], [xs[-1], ys[-1]], [xs[0], ys[-1]]]])
        outline = cv2.perspectiveTransform(rect, np.linalg.inv(matrix))[0]
        accepted.append(outline)
        sx, sy = page_size[0] / width, page_size[1] / height
        widths = [round(max(.5, (b - a) * sx), 3) for a, b in zip(xs, xs[1:])]
        heights = [round(max(.5, (b - a) * sy), 3) for a, b in zip(ys, ys[1:])]
        cells = [['' for _ in widths] for _ in heights]
        _map_pdf_text(texts, xs, ys, matrix, cells, merges)
        model = _sheet(label, cells, merges, col_widths_mm=widths, row_heights_mm=heights,
                       header_rows=0, draw_grid=False, repeat_header=False)
        model.update(x=round(max(0., float(outline[:, 0].mean()) * sx - sum(widths) / 2), 3),
                     y=round(max(0., float(outline[:, 1].mean()) * sy - sum(heights) / 2), 3),
                     form=True, original_page=list(page_size))
        imported.append(model)
        if ocr:
            regions[id(model)] = (xs, ys, matrix, (roi.shape[1], roi.shape[0]))
        _check_import(imported)
    imported.sort(key=lambda t: (t['y'], t['x']))
    for i, t in enumerate(imported):
        t['name'] += f' / {i + 1}'
        if ocr and i == ocr[2]:
            _read_grid_cells(gray, t, ocr[0], ocr[1], regions[id(t)])
    return imported


def _pdf_tables(data, number, ocr=None):
    """Rasterise ruling only, preserving PDF page geometry and text where available."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted:
        raise TableError('Сохраните PDF без пароля.', 'Save a PDF without a password.')
    pages = len(reader.pages)
    if not 1 <= number <= pages:
        raise TableError('Такой страницы нет в PDF.', 'Page not found in PDF.')
    page = reader.pages[number - 1]
    canvas, page_size, texts = _raster_pdf_page(reader, page)
    result = detect_tables(canvas, page_size, f'PDF {number}', texts, ocr)
    return result, pages


def pdf_scan(reader, page):
    return _raster_pdf_page(reader, page, scan_only=True)[0]


def _raster_pdf_page(reader, page, scan_only=False):
    import cv2
    import numpy as np
    from pypdf.generic import ContentStream

    if page.rotation:
        page.transfer_rotation_to_content()
    box = page.cropbox
    pw, ph = float(box.width), float(box.height)
    mm = float(page.user_unit) * 25.4 / 72
    if not (10 <= pw * mm <= 2000 and 10 <= ph * mm <= 2000):
        raise TableError('Проверьте размер страницы PDF.', 'Check the PDF page dimensions.')
    scale = min(3., 2400. / max(pw, ph))
    height, width = round(ph * scale), round(pw * scale)
    canvas = np.full((height, width), 255, np.uint8)

    def affine(args):
        a, b, c, d, x, y = map(float, args)
        return np.array([[a, c, x], [b, d, y], [0., 0., 1.]])

    view = affine([scale, 0, 0, -scale, -float(box.left) * scale, float(box.top) * scale])
    texts, scans = [], []
    budget = 200000

    def draw(stream, resources, matrix, depth=0):
        nonlocal budget
        if stream is None or depth > 5:
            return

        def point(x, y):
            a, b, _ = matrix @ [float(x), float(y), 1.]
            return max(-99999, min(99999, round(a))), max(-99999, min(99999, round(b)))

        paths, stack = [], []
        if not isinstance(stream, ContentStream):
            stream = ContentStream(stream, reader)
        if len(stream.get_data()) > 12 * 1024 * 1024:
            raise TableError('Сложная графика PDF. Сохраните страницу как фото.',
                             'Complex PDF graphics. Save this page as an image.')
        for args, op in stream.operations:
            budget -= 1
            if budget < 0:
                raise TableError('Слишком много объектов на странице PDF.', 'Too many objects on the PDF page.')
            if op == b'q':
                stack.append(matrix)
            elif op == b'Q' and stack:
                matrix = stack.pop()
            elif op == b'cm':
                matrix = matrix @ affine(args)
            elif op == b'm':
                paths.append([point(*args)])
            elif op == b'l' and paths:
                paths[-1].append(point(*args))
            elif op == b'h' and paths and paths[-1]:
                paths[-1].append(paths[-1][0])
            elif op == b're':
                x, y, w, h = map(float, args)
                paths.append([point(x, y), point(x + w, y), point(x + w, y + h),
                              point(x, y + h), point(x, y)])
            elif op in (b'S', b's', b'f', b'f*', b'F', b'B', b'b', b'B*', b'b*', b'n'):
                if op != b'n' and not scan_only:
                    for path in paths:
                        if op in (b'f', b'f*', b'F') and path:
                            # Filled cells and large white background rectangles are not ruling.
                            x, y, w, h = cv2.boundingRect(np.asarray(path, np.int32))
                            if min(w, h) > 10:
                                continue
                        if op in (b's', b'b', b'b*') and path:
                            path.append(path[0])
                        for a, b in zip(path, path[1:]):
                            if (abs(a[0] - b[0]) <= 3 or abs(a[1] - b[1]) <= 3) and math.dist(a, b) > 5:
                                cv2.line(canvas, a, b, 0, 2)
                paths = []
            elif op == b'Do' and resources and args:
                objects = resources.get('/XObject')
                obj = objects.get_object().get(args[0]) if objects else None
                if obj is None:
                    continue
                obj = obj.get_object()
                if obj.get('/Subtype') == '/Form':
                    local = matrix @ affine(obj.get('/Matrix', [1, 0, 0, 1, 0, 0]))
                    inner = obj.get('/Resources')
                    draw(obj, inner.get_object() if inner else resources, local, depth + 1)
                elif obj.get('/Subtype') == '/Image':
                    area = abs(np.linalg.det(matrix[:2, :2]))
                    if area > width * height * .01 and len(scans) < 16:
                        scans.append((area, obj, matrix))

    resources = page.get('/Resources')
    draw(page.get_contents(), resources.get_object() if resources else None, view)

    def visit(text, cm, tm, font, size):
        if not text.strip() or len(texts) >= MAX_CELLS:
            return
        transform = view @ affine(cm) @ affine(tm)
        px, py, _ = transform @ [0., float(size) * .22, 1.]
        if math.isfinite(px) and math.isfinite(py):
            texts.append((px, py, text.strip()[:MAX_CELL_CHARS]))

    if budget > 0 and not scan_only:
        try:
            page.extract_text(visitor_text=visit)
        except Exception:
            texts.clear()

    decoded = 0
    for _, obj, matrix in sorted(scans, key=lambda a: -a[0]):
        w, h = int(obj.get('/Width', 0)), int(obj.get('/Height', 0))
        if min(w, h) < 10 or w * h > MAX_PIXELS or decoded + w * h > MAX_PIXELS * 2:
            continue
        decoded += w * h
        try:
            img = obj.decode_as_image()
            if img is None or img.width * img.height > MAX_PIXELS:
                continue
            image = np.asarray(img.convert('L'))
        except (ValueError, KeyError, TypeError, OSError, NotImplementedError):
            continue
        # The image's first scanline is its top. PDF uses the bottom-left origin.
        transform = matrix @ affine([1 / image.shape[1], 0, 0, -1 / image.shape[0], 0, 1])
        raster = cv2.warpAffine(image, transform[:2], (width, height), borderValue=255)
        cv2.min(canvas, raster, dst=canvas)
    if scan_only and not decoded:
        return None, None, None
    return canvas, (pw * mm, ph * mm), texts


# XLSX is written as portable SpreadsheetML. All input is literal text, never an Excel expression.
_BOOK_NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
_REL_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
_PACK_NS = 'http://schemas.openxmlformats.org/package/2006/relationships'


def _excel_address(r,c):
    out = ''
    while c >= 0:
        c,n = divmod(c,26)
        out = chr(n+65)+out
        c -= 1
    return out+str(r+1)


def _xml_bytes(node):
    return ET.tostring(node,encoding='utf-8',xml_declaration=True)


def _style_sheet():
    root=ET.Element('styleSheet',xmlns=_BOOK_NS)
    fonts=ET.SubElement(root,'fonts',count='2')
    for bold in (False,True):
        font=ET.SubElement(fonts,'font')
        if bold:ET.SubElement(font,'b')
        ET.SubElement(font,'sz',val='11')
        ET.SubElement(font,'name',val='Calibri')
    fills=ET.SubElement(root,'fills',count='3')
    for kind in ('none','gray125','solid'):
        pattern=ET.SubElement(ET.SubElement(fills,'fill'),'patternFill',patternType=kind)
        if kind=='solid':
            ET.SubElement(pattern,'fgColor',rgb='FFE7EEF5')
            ET.SubElement(pattern,'bgColor',indexed='64')
    borders=ET.SubElement(root,'borders',count='2')
    for line in (False,True):
        border=ET.SubElement(borders,'border')
        for side in ('left','right','top','bottom','diagonal'):
            edge=ET.SubElement(border,side)
            if line and side!='diagonal':
                edge.set('style','thin')
                ET.SubElement(edge,'color',rgb='FF8797AE')
    normal=dict(numFmtId='0',fontId='0',fillId='0',borderId='0')
    ET.SubElement(ET.SubElement(root,'cellStyleXfs',count='1'),'xf',**normal)
    formats=ET.SubElement(root,'cellXfs',count='19')
    ET.SubElement(formats,'xf',xfId='0',**normal)
    ids={}
    for header in (False,True):
        for v in ('top','center','bottom'):
            for h in ('left','center','right'):
                ids[(header,v,h)]=str(len(formats))
                item=ET.SubElement(formats,'xf',xfId='0',numFmtId='49',fontId='1' if header else '0',
                                   fillId='2' if header else '0',borderId='1',applyAlignment='1',
                                   applyBorder='1',applyFill='1',applyNumberFormat='1',applyFont='1')
                ET.SubElement(item,'alignment',horizontal=h,vertical=v,wrapText='1')
    ET.SubElement(ET.SubElement(root,'cellStyles',count='1'),'cellStyle',name='Normal',xfId='0',builtinId='0')
    return ids,_xml_bytes(root)


def _excel_sheet(t,ids):
    root=ET.Element('worksheet',xmlns=_BOOK_NS)
    last=_excel_address(t['rows']-1,t['cols']-1)
    ET.SubElement(root,'dimension',ref='A1:'+last)
    view=ET.SubElement(ET.SubElement(root,'sheetViews'),'sheetView',workbookViewId='0')
    count=t['header_rows']
    if count:
        ET.SubElement(view,'pane',state='frozen',activePane='bottomLeft',ySplit=str(count),topLeftCell='A'+str(count+1))
    cols=ET.SubElement(root,'cols')
    for i,w in enumerate(t['col_widths_mm'],1):
        ET.SubElement(cols,'col',min=str(i),max=str(i),width=f'{min(255,w/1.85):.6f}',customWidth='1')
    grid=ET.SubElement(root,'sheetData')
    for i,row in enumerate(t['cells_data']):
        height=min(409.,t['row_heights_mm'][i]*72/25.4)
        line=ET.SubElement(grid,'row',r=str(i+1),ht=f'{height:.6f}',customHeight='1')
        for c,text in enumerate(row):
            align=t['alignments'].get(f'{i}:{c}',t['align'])
            cell=ET.SubElement(line,'c',r=_excel_address(i,c),s=ids[(i<count,t['valign'],align)],t='inlineStr')
            if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]',text):
                raise TableError('Уберите управляющие символы из ячейки '+_excel_address(i,c),
                                 'Remove control characters from cell '+_excel_address(i,c))
            value=ET.SubElement(ET.SubElement(cell,'is'),'t',{'xml:space':'preserve'})
            value.text=text
    if t['merges']:
        merges=ET.SubElement(root,'mergeCells',count=str(len(t['merges'])))
        for area in t['merges']:
            r,c=area['r'],area['c']
            interval=_excel_address(r,c)+':'+_excel_address(r+area['rows']-1,c+area['cols']-1)
            ET.SubElement(merges,'mergeCell',ref=interval)
    return _xml_bytes(root)


def export_workbook(tables, en=False):
    if not isinstance(tables,list) or not 1<=len(tables)<=MAX_SHEETS or any(not isinstance(t,dict) for t in tables):
        raise TableError('Выберите от 1 до 64 таблиц.','Choose 1 to 64 tables.')
    models=[]
    for src in tables:
        models.append(normalize(src))
        _check_import(models)
    ids,styles=_style_sheet()
    types=ET.Element('Types',xmlns='http://schemas.openxmlformats.org/package/2006/content-types')
    ET.SubElement(types,'Default',Extension='rels',ContentType='application/vnd.openxmlformats-package.relationships+xml')
    ET.SubElement(types,'Default',Extension='xml',ContentType='application/xml')
    ns='application/vnd.openxmlformats-officedocument.spreadsheetml.'
    ET.SubElement(types,'Override',PartName='/xl/workbook.xml',ContentType=ns+'sheet.main+xml')
    ET.SubElement(types,'Override',PartName='/xl/styles.xml',ContentType=ns+'styles+xml')
    main=ET.Element('Relationships',xmlns=_PACK_NS)
    ET.SubElement(main,'Relationship',Id='rBook',Type=_REL_NS+'/officeDocument',Target='xl/workbook.xml')
    rels=ET.Element('Relationships',xmlns=_PACK_NS)
    ET.SubElement(rels,'Relationship',Id='rStyles',Type=_REL_NS+'/styles',Target='styles.xml')
    book=ET.Element('workbook',{'xmlns':_BOOK_NS,'xmlns:r':_REL_NS})
    ET.SubElement(book,'fileVersion',appName='Arctic')
    ET.SubElement(ET.SubElement(book,'bookViews'),'workbookView',activeTab='0')
    sheets=ET.SubElement(book,'sheets')
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for i,t in enumerate(models,1):
            path=f'worksheets/sheet{i}.xml'
            rel='r'+str(i)
            sheet_name=('Table ' if en else 'Таблица ')+str(i)
            ET.SubElement(sheets,'sheet',{'name':sheet_name,'sheetId':str(i),'r:id':rel})
            ET.SubElement(rels,'Relationship',Id=rel,Type=_REL_NS+'/worksheet',Target=path)
            ET.SubElement(types,'Override',PartName='/xl/'+path,ContentType=ns+'worksheet+xml')
            z.writestr('xl/'+path,_excel_sheet(t,ids))
        z.writestr('xl/workbook.xml',_xml_bytes(book))
        z.writestr('xl/styles.xml',styles)
        z.writestr('xl/_rels/workbook.xml.rels',_xml_bytes(rels))
        z.writestr('_rels/.rels',_xml_bytes(main))
        z.writestr('[Content_Types].xml',_xml_bytes(types))
    return out.getvalue()
