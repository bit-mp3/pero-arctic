"""Table geometry shared by preview, project pages and the plotter.

All units are millimetres. Rows and columns are zero-based. The project keeps
one logical table. Only the rows on the requested page generate pen strokes.
"""
from dataclasses import dataclass
from functools import lru_cache
from itertools import accumulate
import math
import re

MAX_ROWS, MAX_COLS, MAX_CELLS = 1000, 64, 12000
MAX_CHARS, MAX_CELL_CHARS = 200000, 4096
MAX_POINTS = 2_000_000


class TableError(ValueError):
    def __init__(self, ru, en):
        super().__init__(ru)
        self.en = en


def _number(value, low=0, high=2000):
    try:
        v = float(value)
        if math.isfinite(v) and low <= v <= high:
            return v
    except (ValueError, TypeError, OverflowError):
        pass
    raise TableError(f'Число должно быть от {low} до {high}.', f'Enter a number between {low} and {high}.')


def _index(value, high, low=0):
    v = _number(value, low, high)
    if not v.is_integer():
        raise TableError('Нужно целое число.', 'Enter a whole number.')
    return int(v)


def check_size(rows, cols):
    if not (1 <= rows <= MAX_ROWS and 1 <= cols <= MAX_COLS and rows * cols <= MAX_CELLS):
        raise TableError(f'Допустимо до {MAX_ROWS} строк, {MAX_COLS} столбцов и {MAX_CELLS} ячеек. Разделите таблицу.',
                         f'Use at most {MAX_ROWS} rows, {MAX_COLS} columns and {MAX_CELLS} cells. Split the table.')


def _sizes(values, size, fallback):
    if values is None or values == []:
        return [fallback] * size
    if not isinstance(values, list) or len(values) != size:
        raise TableError('Количество размеров не совпадает с таблицей.', 'Table dimensions do not match the grid.')
    return [_number(v, .5) for v in values]


def _merge_owners(table):
    # A missing entry is a normal unmerged cell.
    owners = {}
    for area in table['merges']:
        r, c = area['r'], area['c']
        for y in range(r, r + area['rows']):
            for x in range(c, c + area['cols']):
                if (y, x) in owners:
                    raise TableError('Объединения ячеек пересекаются.', 'Cell merges overlap.')
                owners[y, x] = (r, c)
    return owners


def normalize(t):
    if not isinstance(t, dict):
        raise TableError('Ожидалась таблица.', 'Expected a table.')
    rows, cols = _index(t.get('rows', 3), MAX_ROWS, 1), _index(t.get('cols', 3), MAX_COLS, 1)
    check_size(rows, cols)
    row_h = _number(t.get('row_height_mm', 10), .5)
    widths = _sizes(t.get('col_widths_mm'), cols, 25.)
    heights = _sizes(t.get('row_heights_mm'), rows, row_h)
    data = t.get('cells_data', [])
    if not isinstance(data, list) or len(data) > rows:
        raise TableError('Проверьте строки таблицы.', 'Check the number of rows.')
    cells, chars = [], 0
    for r in range(rows):
        row = data[r] if r < len(data) else []
        if not isinstance(row, list) or len(row) > cols:
            raise TableError('Проверьте столбцы таблицы.', 'Check the number of columns.')
        values = []
        for value in row:
            if not isinstance(value, (str, int, float, type(None))):
                raise TableError('Ожидался текст ячейки.', 'Expected cell text.')
            value = '' if value is None else str(value)
            chars += len(value)
            if len(value) > MAX_CELL_CHARS or chars > MAX_CHARS:
                raise TableError(f'Не больше {MAX_CELL_CHARS} знаков в ячейке и {MAX_CHARS} в таблице.',
                                 f'Use at most {MAX_CELL_CHARS} characters per cell and {MAX_CHARS} per table.')
            values.append(value)
        cells.append(values + [''] * (cols - len(values)))
    areas = t.get('merges', [])
    if not isinstance(areas, list) or len(areas) > rows * cols:
        raise TableError('Проверьте объединения.', 'Check merged cells.')
    merges = []
    for area in areas:
        if not isinstance(area, dict):
            raise TableError('Проверьте объединения.', 'Check merged cells.')
        r, c = _index(area.get('r'), rows - 1), _index(area.get('c'), cols - 1)
        nr, nc = _index(area.get('rows', 1), rows - r, 1), _index(area.get('cols', 1), cols - c, 1)
        if nr * nc > 1:
            merges.append(dict(r=r, c=c, rows=nr, cols=nc))
    alignments = t.get('alignments', {})
    aligns = ('left', 'center', 'right')
    if not isinstance(alignments, dict) or len(alignments) > rows * cols:
        raise TableError('Проверьте выравнивание.', 'Check alignment.')
    alignments = {key: val for key, val in alignments.items()
                  if isinstance(key, str) and re.fullmatch(r'\d{1,4}:\d{1,2}', key) and val in aligns}
    nheaders = _index(t.get('header_rows', 1 if t.get('header_row', True) else 0), rows)
    # A multi-row merged header must never be split on repetition.
    for area in sorted(merges, key=lambda a: a['r']):
        if area['r'] < nheaders:
            nheaders = max(nheaders, area['r'] + area['rows'])
    offsets = t.get('continuation_y_mm', {})
    if (not isinstance(offsets, dict) or len(offsets) >= MAX_ROWS
            or any(not isinstance(key, str) or not re.fullmatch(r'[1-9][0-9]{0,2}', key) for key in offsets)):
        raise TableError('Проверьте положение продолжений таблицы.', 'Check the offsets of table continuations.')
    table = {
        'id': str(t.get('id', ''))[:128], 'page': _index(t.get('page', 0), 9999),
        'x': _number(t.get('x', 25), -2000), 'y': _number(t.get('y', 25), -2000),
        'rows': rows, 'cols': cols, 'col_widths_mm': widths, 'row_heights_mm': heights,
        'row_height_mm': row_h, 'width': sum(widths), 'height': sum(heights),
        'continuation_y_mm': {key: _number(y) for key, y in offsets.items()},
        'font_size_mm': _number(t.get('font_size_mm', min(row_h * .55, 6.5)), .1, 200),
        'cells_data': cells, 'merges': merges, 'alignments': alignments,
        'align': t.get('align') if t.get('align') in aligns else 'left',
        'valign': t.get('valign') if t.get('valign') in ('top', 'bottom') else 'center',
        'header_row': nheaders > 0, 'header_rows': nheaders, 'draw_grid': bool(t.get('draw_grid', True)),
        'double_header': bool(t.get('double_header', True)), 'repeat_header': bool(t.get('repeat_header', True)),
        'wrap': bool(t.get('wrap', True)), 'wrap_margin': _number(t.get('wrap_margin', 3), 0, 500),
    }
    if t.get('word_block') is True:
        table['word_block'] = True
    if t.get('clip_lines') is True:
        table['clip_lines'] = True
    _merge_owners(table)
    return table


@dataclass
class Segment:
    table: dict
    page: int
    y: float
    rows: list
    repeated: int
    glyphs: dict
    cap_height: float
    part: int = 0
    max_y: float = 0.
    stroke_start: int = 0
    stroke_count: int = 0

    def position(self):
        t = self.table
        return dict(id=t['id'], page=self.page, x=t['x'], y=self.y, width=t['width'],
                    part=self.part, max_y=self.max_y, stroke_start=self.stroke_start, stroke_count=self.stroke_count,
                    height=sum(t['row_heights_mm'][r] for r in self.rows),
                    first_row=self.rows[self.repeated], last_row=self.rows[-1], repeated=self.repeated)


def _paginate(t, glyphs, cap, page):
    """Fill sequential pages, keeping every connected group of row spans together."""
    first = t['page']
    y = t['y']
    if page is None:
        yield Segment(t, first, y, list(range(t['rows'])), 0, glyphs, cap)
        return
    page_h = _number(page.get('height', 297), .1)
    top = max(0., _number(page.get('margin_top', 0), -2000))
    bottom = page_h - max(0., _number(page.get('margin_bottom', 0), -2000))
    # A detected form may intentionally extend inside print margins.
    if not t['draw_grid'] and y + t['height'] <= page_h + .001:
        bottom = page_h
    blocked = set()
    for area in t['merges']:
        blocked.update(range(area['r'] + 1, area['r'] + area['rows']))
    header = t['header_rows']
    if header:
        blocked.update(range(1, header + 1))  # never leave a header alone
    heights = t['row_heights_mm']
    page_id, start, part = first, 0, 0
    while start < t['rows']:
        if page_id >= 10000:
            raise TableError('Слишком много страниц.', 'Too many pages.')
        repeat = header if start and t['repeat_header'] else 0
        # A continuation keeps its own top edge. After structural edits clamp
        # it high enough for the header and first unsplittable group of rows.
        first_end = start + 1
        while first_end < t['rows'] and first_end in blocked:
            first_end += 1
        min_height = sum(heights[:repeat]) + sum(heights[start:first_end])
        max_y = max(0., bottom - min_height)
        if part and str(part) in t['continuation_y_mm']:
            y = min(t['continuation_y_mm'][str(part)], max_y)
        used = y + sum(heights[:repeat])
        end, last = start, start
        while end < t['rows'] and used + heights[end] <= bottom + .001:
            used += heights[end]
            end += 1
            if end not in blocked or end == t['rows']:
                last = end
        if last == start:
            if page_id == first and y > top + .001:
                page_id, y = page_id + 1, top
                continue
            raise TableError(f'Строка {start + 1} с шапкой или объединением не помещается на лист. Уменьшите высоту.',
                             f'Row {start + 1} with its header or merge does not fit on the page. Reduce row height.')
        if not part and last == t['rows']:
            max_y = max(0., bottom - t['height'])
        yield Segment(t, page_id, y, list(range(repeat)) + list(range(start, last)), repeat, glyphs, cap, part, max_y)
        part += 1
        start, page_id, y = last, page_id + 1, top


def _grid(segment, xs, ys, owners):
    """Use one continuous stroke per visible line, skipping internal merge borders."""
    rows, t = segment.rows, segment.table
    strokes = [[[xs[0], ys[0]], [xs[-1], ys[0]], [xs[-1], ys[-1]], [xs[0], ys[-1]], [xs[0], ys[0]]]]

    def runs(values):
        start = None
        for i, visible in enumerate([*values, False]):
            if visible and start is None:
                start = i
            elif not visible and start is not None:
                yield start, i
                start = None

    for j in range(1, len(rows)):
        r0, r1 = rows[j - 1], rows[j]
        for c0, c1 in runs((r0, c) not in owners or owners[r0, c] != owners.get((r1, c)) for c in range(t['cols'])):
            strokes.append([[xs[c0], ys[j]], [xs[c1], ys[j]]])
            if (t['double_header'] and j == t['header_rows'] and rows[0] == 0
                    and min(ys[j + 1] - ys[j], ys[j] - ys[j - 1]) >= 8.):
                strokes.append([[xs[c0], ys[j] + .8], [xs[c1], ys[j] + .8]])
    for c in range(1, t['cols']):
        for j0, j1 in runs((r, c) not in owners or owners[r, c] != owners.get((r, c - 1)) for r in rows):
            strokes.append([[xs[c], ys[j0]], [xs[c], ys[j1]]])
    return strokes


class _Pen:
    def __init__(self, glyphs, cap_height, budget):
        from ink_studio import glyph_options
        self.glyphs = glyphs or {}
        self.cap = _number(cap_height, .1, 100000)
        self.missing = {}
        self.budget = budget
        self.smallest = None
        self.reduced = 0
        self.clipped = 0

        @lru_cache(maxsize=1024)
        def choices(ch):
            options = glyph_options(self.glyphs, ch, self.cap)
            if not options.slots:
                self.missing[ch] = True
            return options

        @lru_cache(maxsize=4096)
        def metrics(ch, slot):
            # Visiting a single letter should not measure 511 unused siblings.
            glyph = choices(ch).slots[slot] if slot else self.glyphs.get('?') or {}
            return self._metrics(glyph)

        self.choices = choices
        self.metrics = metrics

    def _metrics(self, glyph):
        strokes = [s for s in glyph.get('strokes', []) if s]
        x0 = y0 = math.inf
        x1 = y1 = -math.inf
        count = 0
        for line in strokes:
            count += max(len(line), 2)
            for x, y, *_ in line:
                x, y = float(x), float(y)
                if not math.isfinite(x) or not math.isfinite(y):
                    raise TableError('Ошибка в координатах почерка.', 'Invalid handwriting coordinates.')
                x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
        if not count:
            x0 = x1 = y0 = y1 = 0.
        advance = max(.01, x1, float(glyph.get('width', self.cap * .55))) - min(x0, 0.) + .075 * self.cap
        return strokes, advance, x0, x1, y0, y1, count

    def shaper(self, text, seed):
        """Pick the same variants for sizing, wrapping and actual plotting."""
        words = []
        first, counts = seed, {}
        for match in re.finditer(r'\n|[^\S\n]+|[^\s]+', text):
            token = match.group()
            if token == '\n':
                words.append(None)
            elif token.isspace():
                words.append((len(token.expandtabs(4)) * self.cap * .36, []))
            else:
                letters = []
                for index, ch in enumerate(token, match.start()):
                    options = self.choices(ch)
                    pool, _ = options.allowed(ch, text, index)
                    # Preserve the old rhythm for plain three-slot fonts.
                    # Large banks cycle per character even in alternating text.
                    ordinal = seed
                    if len(options.order) > 3 or options.rules:
                        ordinal = counts.get(ch, first)
                        counts[ch] = ordinal + 1
                    g = self.metrics(ch, pool[ordinal % len(pool)] if pool else 0)
                    seed += 1
                    self.budget -= g[-1]
                    if self.budget < 0:
                        raise TableError('Слишком много точек почерка. Разделите таблицу.',
                                         'Too many handwriting points. Split the table.')
                    letters.append(g)
                words.append((sum(g[1] for g in letters), letters))

        def shape(scale, w):
            lines = [[]]
            pen = 0.
            for word in words:
                if word is None:
                    lines.append([])
                    pen = 0.
                    continue
                advance, letters = word
                if not letters:
                    pen += advance
                    continue
                if lines[-1] and (pen + advance) * scale > w:
                    pen = 0.
                    lines.append([])
                for g in letters:
                    if lines[-1] and (pen + g[1]) * scale > w:
                        lines.append([])
                        pen = 0.
                    lines[-1].append((pen - min(0., g[2]), g))
                    pen += g[1]
            box_height = box_width = 0.
            shaped = []
            for line in lines:
                if line:
                    left = min(dx + g[2] for dx, g in line)
                    right = max(dx + g[3] for dx, g in line)
                    high = max(g[5] for _, g in line)
                    low = min(g[4] for _, g in line)
                    box_width = max(box_width, right - left)
                    baseline = box_height + high
                    box_height += max(self.cap * .1, high - low)
                    shaped.append((line, left, right, baseline, box_height))
                else:
                    box_height += self.cap
                box_height += self.cap * .24
            return shaped, box_width, box_height - self.cap * .24

        return shape

    def write(self, text, x, y, w, h, size, align, valign, seed, clip_lines=False):
        """Wrap at word boundaries, then fit the actual ink, including descenders."""
        pad = min(1.1, w * .12, h * .12)
        x, y, w, h = x + pad, y + pad, w - 2 * pad, h - 2 * pad
        shape = self.shaper(text, seed)
        scale = size / self.cap
        shaped, width, height = shape(scale, w)
        if clip_lines and (width * scale > w or height * scale > h):
            # A clipped plot keeps leading complete lines only. Never trim
            # a stroke or modify the original editable cell contents.
            visible = []
            for entry in shaped:
                if (entry[2] - entry[1]) * scale > w or entry[4] * scale > h:
                    self.clipped += 1
                    break
                visible.append(entry)
            if not visible:
                return
            height, shaped = visible[-1][4], visible
        elif width * scale > w or height * scale > h:
            self.reduced += 1
            lo, hi = 0., scale
            for _ in range(10):
                mid = (lo + hi) / 2
                attempt = shape(mid, w)
                if attempt[1] * mid <= w and attempt[2] * mid <= h:
                    lo = mid
                    shaped, width, height = attempt
                else:
                    hi = mid
            scale = lo or min(w / max(.001, width), h / max(.001, height), scale)
        actual = self.cap * scale
        self.smallest = actual if self.smallest is None else min(self.smallest, actual)
        y += (h - height * scale) * {'top': 0, 'center': .5, 'bottom': 1}[valign]
        for line, left, right, baseline, _ in shaped:
            ox = x + (w - (right - left) * scale) * {'left': 0, 'center': .5, 'right': 1}[align]
            for dx, g in line:
                for stroke in g[0]:
                    points = [[round(ox + (dx + float(p[0]) - left) * scale, 3),
                               round(y + (baseline - float(p[1])) * scale, 3)] for p in stroke]
                    if len(points) == 1:
                        px, py = points[0]
                        points.append([round(px + min(pad * .5, .08), 3), py])
                    yield points


def _address(r, c):
    letters = ''
    while c >= 0:
        c, i = divmod(c, 26)
        letters = chr(65 + i) + letters
        c -= 1
    return letters + str(r + 1)


def fit_rows(source, glyphs, cap_height):
    """One explicit, non-destructive sizing pass, before pagination.

    Each visible cell constrains the sum of the heights in its row span.
    Solve for minimum cumulative heights in both directions. The mean is
    feasible too, so a merged heading need not grow just its bottom row.
    """
    t = normalize(source)
    if not t['draw_grid']:
        raise TableError('У готового бланка фиксированная высота строк.',
                         'Preprinted forms have fixed row heights.')
    if not glyphs:
        raise TableError('Для замера выберите почерк.', 'Choose handwriting to measure the text.')
    n = t['rows']
    heights = t['row_heights_mm']
    ends, starts = [[] for _ in range(n + 1)], [[] for _ in range(n + 1)]
    owners = _merge_owners(t)
    spans = {(m['r'], m['c']): m for m in t['merges']}
    xs = list(accumulate(t['col_widths_mm'], initial=t['x']))
    # Sizing visits metrics, never materializes the strokes for every page.
    # render_segment still enforces the normal per-sheet point budget.
    pen = _Pen(glyphs, cap_height, math.inf)
    scale = t['font_size_mm'] / pen.cap
    for r, row in enumerate(t['cells_data']):
        for c, text in enumerate(row):
            if owners.get((r, c), (r, c)) != (r, c) or not text.strip():
                continue
            area = spans.get((r, c), {})
            end = r + area.get('rows', 1)
            w = xs[c + area.get('cols', 1)] - xs[c]
            pad = min(1.1, w * .12)
            available = w - 2 * pad
            _, width, height = pen.shaper(text, r * 71 + c)(scale, available)
            if width * scale > available + 1e-8:
                cell = _address(r, c)
                raise TableError(f'В {cell} не помещается один знак. Расширьте столбец или уменьшите буквы.',
                                 f'A character in {cell} is too wide. Widen the column or reduce letter size.')
            # A larger adjacent row may increase the padding or activate
            # the second line under the header. Reserve that space up front.
            required = height * scale + 2 * pad
            header = t['header_rows']
            if header and t['double_header'] and (r == header or r > header and t['repeat_header']):
                required += .8
            if required > 2000:
                cell = _address(r, c)
                raise TableError(f'В {cell} слишком много строк для одного листа. Расширьте столбец или разделите текст.',
                                 f'{cell} has too many lines for one page. Widen the column or split the text.')
            ends[end].append((r, required))
            starts[r].append((end, required))
    front, back = [0.] * (n + 1), [0.] * (n + 1)
    for j in range(1, n + 1):
        front[j] = front[j-1] + heights[j-1]
        for i, size in ends[j]:
            front[j] = max(front[j], front[i] + size)
    for i in reversed(range(n)):
        back[i] = back[i+1] + heights[i]
        for j, size in starts[i]:
            back[i] = max(back[i], back[j] + size)
    for i in range(n):
        needed = (front[i+1] - front[i] + back[i] - back[i+1]) / 2
        if needed > heights[i] + 1e-8:
            heights[i] = math.ceil((needed + 1e-7) * 1000) / 1000
    t.update(row_height_mm=heights[0], height=sum(heights))
    return t


def render_segment(segment, budget=MAX_POINTS):
    t = segment.table
    xs = list(accumulate(t['col_widths_mm'], initial=t['x']))
    ys = list(accumulate((t['row_heights_mm'][r] for r in segment.rows), initial=segment.y))
    owners = _merge_owners(t)
    spans = {(m['r'], m['c']): m for m in t['merges']}
    grid = _grid(segment, xs, ys, owners)
    pen = _Pen(segment.glyphs, segment.cap_height, budget - sum(map(len, grid)))
    strokes = grid.copy() if t['draw_grid'] else []
    clipped, omitted = [], []
    for j, r in enumerate(segment.rows):
        for c, value in enumerate(t['cells_data'][r]):
            if owners.get((r, c), (r, c)) != (r, c) or not value.strip():
                continue
            area = spans.get((r, c), {})
            w = xs[c + area.get('cols', 1)] - xs[c]
            h = ys[j + area.get('rows', 1)] - ys[j]
            if j and j == t['header_rows'] and segment.rows[0] == 0 and t['double_header'] and t['draw_grid'] and h >= 8:
                h -= .8
                dy = .8
            else:
                dy = 0.
            align = t['alignments'].get(f'{r}:{c}', t['align'])
            count, prior = len(strokes), pen.clipped
            strokes.extend(pen.write(value, xs[c], ys[j] + dy, w, h, t['font_size_mm'],
                                     align, t['valign'], r * 71 + c, t.get('clip_lines', False)))
            if pen.clipped > prior:
                (omitted if len(strokes) == count else clipped).append(_address(r, c))
    return dict(success=True, strokes=strokes, guides=grid if not t['draw_grid'] else [],
                width_mm=xs[-1] - xs[0], height_mm=ys[-1] - ys[0], missing_glyphs=list(pen.missing),
                reduced_cells=pen.reduced, smallest_font_mm=pen.smallest,
                clipped_cells=clipped, omitted_cells=omitted)


class TableEngine:
    def render_table(self, cols=3, rows=3, col_widths_mm=None, row_height_mm=10.,
                     x_mm=25., y_mm=25., cells_data=None, font_glyphs=None,
                     cap_height=20., stroke_width_mm=.35, header_row=True, **options):
        """Compatibility entry point used by the original single-table endpoint."""
        t = normalize(dict(options, rows=rows, cols=cols, col_widths_mm=col_widths_mm,
                           row_height_mm=row_height_mm, x=x_mm, y=y_mm,
                           cells_data=[] if cells_data is None else cells_data, header_row=header_row))
        return render_segment(next(_paginate(t, font_glyphs, cap_height, None)))

    def layout_pages(self, tables, glyphs, cap_height, obstacles, page=None):
        pages = {}
        cells = 0
        for source in tables:
            t = normalize(source)
            cells += t['rows'] * t['cols']
            if cells > MAX_CELLS * 5:
                raise TableError('В документе слишком много ячеек.', 'Too many cells in one document.')
            for segment in _paginate(t, glyphs, cap_height, page):
                pages.setdefault(segment.page, []).append(segment)
                if t['wrap']:
                    pos = segment.position()
                    # In Word the next paragraph starts below a normal inline table.
                    # Keep its physical cell widths, reserve only text wrapping space.
                    if t.get('word_block') and page:
                        pos.update(x=0.,width=float(page.get('width',210.)))
                    obstacle = {k: pos[k] for k in ('page', 'x', 'y', 'width', 'height')}
                    obstacle['wrap_margin'] = t['wrap_margin']
                    # Preserve reading order only while the table remains at
                    # its imported position, as in the Word export.
                    hint = source.get('word_anchor')
                    if (t.get('word_block') and isinstance(hint, dict)
                            and type(hint.get('paragraph')) is int
                            and hint.get('placed_page') == t['page']
                            and hint.get('x') == t['x'] and hint.get('y') == t['y']):
                        obstacle['word_next'] = hint['paragraph']
                    obstacles.append(obstacle)
        return pages

    def positions(self, segments):
        return [s.position() for s in segments]

    def render_page(self, segments):
        strokes, missing, budget = [], {}, MAX_POINTS
        for segment in segments:
            result = render_segment(segment, budget)
            segment.stroke_start = len(strokes)
            segment.stroke_count = len(result['strokes'])
            budget -= sum(map(len, result['strokes']))
            strokes.extend(result['strokes'])
            missing.update(dict.fromkeys(result['missing_glyphs']))
        return strokes, list(missing)


table_engine = TableEngine()
