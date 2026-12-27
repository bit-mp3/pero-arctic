"""Variable-height handwriting blocks. Coordinates use the plotter font baseline, Y up."""
import math
from formula_notation import GRID_FENCES


def _shift(strokes, dx=0., dy=0.):
    return [[[round(x + dx, 3), round(y + dy, 3)] for x, y in path] for path in strokes if path]


def _bounds(content):
    points = [p for path in content['strokes'] for p in path]
    if not points:
        return 0., 0., content['width'], 0.
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def _brace(arm, length):
    """A continuous left brace from top to bottom. Scale the ends independently of the spine."""
    bend = min(length * .22, arm * .9)
    half = length / 2
    upper = [(arm, length)]
    for k in range(1, 8):
        t = k * math.pi / 14
        upper.append((arm * (1 - .5 * math.sin(t)), length - bend * (1 - math.cos(t))))
    upper.append((arm / 2, half + bend))
    for k in range(1, 8):
        t = k * math.pi / 14
        upper.append((arm * .5 * math.cos(t), half + bend * (1 - math.sin(t))))
    return upper + [(x, length - y) for x, y in reversed(upper[:-1])]


def _fence(ch, em, height):
    if not ch:
        return 0., []
    right = ch in ')]}⟩⌋⌉'
    item = '([{⟨⌊⌈'[')]}⟩⌋⌉'.index(ch)] if right else ch
    w = min(em * .49, height * .32, em * .19 + height * .06)
    if item in ('|', '‖'):
        w = em * .16 if item == '‖' else 0
        paths = [[(0, 0), (0, height)]]
        if w:
            paths.append([(w, 0), (w, height)])
    elif item == '{':
        paths = [_brace(w, height)]
    elif item == '(':
        paths = [[(w * (1 - math.sin(t)), height * .5 * (1 + math.cos(t)))
                  for t in (math.pi * k / 30 for k in range(31))]]
    elif item == '⟨':
        paths = [[(w, height), (0., height / 2), (w, 0.)]]
    else:
        paths = [[(w, height), (0., height), (0., 0.), (w, 0.)]]
        if item == '⌊':
            paths[0].pop(0)
        elif item == '⌈':
            paths[0].pop()
    if right:
        paths = [[(w - x, y) for x, y in path] for path in paths]
    return w, paths


def _surround(content, left, right, em, bounds=None):
    x0, y0, x1, y1 = bounds or _bounds(content)
    y0 = min(y0, 0.) - em * .09
    y1 = max(y1, .84 * em) + em * .09
    a, left_paths = _fence(left, em, y1 - y0)
    b, right_paths = _fence(right, em, y1 - y0)
    pad, gap = em * .05, em * .17
    start = pad + (a + gap if left else 0.)
    end = start + x1 - x0
    paths = _shift(left_paths, pad, y0)
    paths.extend(_shift(content['strokes'], start - x0))
    paths.extend(_shift(right_paths, end + gap, y0))
    return end + (b + gap if right else 0.) + pad, paths


def _matrix(layout, token, scale):
    kind = token['kind']
    if kind == 'smallmatrix':
        scale *= .78
    em = scale * layout.cap_height
    count = max(map(len, token['rows']))
    lines = []
    widths = [em * .18] * count
    for row in token['rows']:
        cells = []
        high, low = em * .56, 0.
        for j, cell in enumerate(row):
            content = layout.layout_tokens(cell, scale)
            x0, y0, x1, y1 = _bounds(content)
            widths[j] = max(widths[j], x1 - x0)
            low = min(low, y0)
            high = max(high, y1)
            cells.append((content['strokes'], x0, x1))
        lines.append((cells, high, low))
    aligned = kind in ('align', 'aligned', 'split')
    gap = em * .26
    # All rows share baselines per row and true ink extents per column.
    height = sum(high - low for _, high, low in lines) + gap * (len(lines) - 1)
    top = .42 * em + height / 2
    bottom = top - height
    spec = token.get('spec', '')
    slots = [c for c in spec if c in 'lcr']
    bars = []
    col = 0
    for c in spec:
        if c == '|':
            bars.append(col)
        else:
            col += 1
    starts = [0.]
    for j in range(1, count):
        gutter = em * (.20 if j % 2 else .82) if aligned else em * .5
        starts.append(starts[j-1] + widths[j-1] + gutter)
    width = starts[-1] + widths[-1]
    shapes = []
    y = top
    for cells, high, low in lines:
        y -= high
        for j, (strokes, left, right) in enumerate(cells):
            if aligned:
                mode = 'l' if j % 2 else 'r'
            elif kind in ('cases', 'dcases'):
                mode = 'l'
            else:
                mode = slots[j] if j < len(slots) else 'c'
            spare = widths[j] - right + left
            delta = {'r': 1., 'l': 0., 'c': .5}[mode] * spare
            shapes.extend(_shift(strokes, starts[j] + delta - left, y))
        y += low - gap
    x0, x1 = 0., width
    for j in sorted(set(bars)):
        if j > count:
            continue
        mid = starts[j] - em * .25 if j < count else width + em * .25
        for k in range(min(2, bars.count(j))):
            x = mid + (k - .5) * em * .12 if bars.count(j) > 1 else mid
            x0, x1 = min(x0, x), max(x1, x)
            shapes.append([[x, top], [x, bottom]])
    left, right = GRID_FENCES.get(kind, ('', ''))
    return _surround({'strokes': shapes}, left, right, em, (x0, bottom, x1, top))


def _arrow(width, height, left, right, double=False):
    """One or two shafts, with the tips exactly on their respective ends."""
    wing = min(width / (4 if left and right else 2), height * 1.32)
    inset = .42 * wing if double else 0.
    paths = [[(inset if left else 0., y), (width - inset if right else width, y)]
             for y in ((height * .42, -height * .42) if double else (0.,))]
    for x, span in ((0., wing), (width, -wing)):
        if left and x == 0. or right and x == width:
            paths.append([(x + span, height), (x, 0.), (x + span, -height)])
    return paths


def symbol_paths(symbol, em):
    """Fallbacks for missing single-line signs. Existing custom glyphs take priority."""
    if symbol in '()[]{}⌈⌉⌊⌋⟨⟩‖':
        w, paths = _fence(symbol, em, em * .9)
        return {'width': w + em * .13, 'strokes': _shift(paths, em * .07, -em * .03)}
    if symbol in '→←↔⟶⟵⟷⇒⇐⇔⟹⟸⟺↦↑↓↕⇑⇓⇕↗↘↙↖⇌':
        left = symbol in '←↔⟵⟷⇐⇔⟸⟺↕⇕'
        right = symbol not in '←⟵⇐⟸'
        width = em * (1.39 if symbol in '⟶⟵⟷⟹⟸⟺' else .94)
        paths = _arrow(width, em * .15, left, right, symbol in '⇐⇒⇔⟹⟸⟺⇑⇓⇕')
        if symbol == '↦':
            paths.append([(0., em * .20), (0., -em * .20)])
        if symbol == '⇌':
            paths = [[(0., em*.11), (width, em*.11), (width - em*.19, em*.26)],
                     [(width, -em*.11), (0., -em*.11), (em*.19, -em*.26)]]
        angle = {'↑': 2, '↓': -2, '↕': 2, '⇑': 2, '⇓': -2, '⇕': 2,
                 '↗': 1, '↘': -1, '↙': -3, '↖': 3}.get(symbol, 0)
        if angle:
            cos, sin = math.cos(angle * math.pi / 4), math.sin(angle * math.pi / 4)
            paths = [[((x-width/2) * cos - y * sin, (x-width/2) * sin + y * cos) for x, y in path]
                     for path in paths]
            min_x = min(x for path in paths for x, _ in path)
            width = max(x for path in paths for x, _ in path) - min_x
            paths = _shift(paths, -min_x)
        return {'width': width + em*.18, 'strokes': _shift(paths, em * .09, em * .42)}
    return None



def _mark(name, w, em):
    if name in ('underbrace', 'overbrace'):
        sign = -1 if name == 'underbrace' else 1
        return [[(y, sign * (em * .25 - x)) for x, y in _brace(em * .25, w)]]
    if name in ('overrightarrow', 'overleftarrow', 'overleftrightarrow', 'vec'):
        return _arrow(w, em * .10, 'left' in name, 'right' in name or name == 'vec')
    if name in ('hat', 'widehat', 'check'):
        return [[(0., 0.), (w/2, em * (-.16 if name == 'check' else .16)), (w, 0.)]]
    if name in ('tilde', 'widetilde'):
        return [[(w * i/18, em * .061 * math.sin(i * math.pi / 9)) for i in range(19)]]
    if name == 'breve':
        return [[(w * i/12, em * .44 * (i/12 - .5)**2) for i in range(13)]]
    if name in ('acute', 'grave'):
        return [[(0., 0.), (w, em * (.17 if name == 'acute' else -.17))]]
    # Each dot is a short actual stroke, so it survives motion simplification.
    return [[(w * (i + .5)/count - em*.021, 0.), (w * (i + .5)/count + em*.021, em*.008)]
            for count in (name.count('d'),) for i in range(count)]


def block(layout, token, scale):
    em = scale * layout.cap_height
    if token['type'] == 'grid':
        return _matrix(layout, token, scale)
    content = layout.layout_tokens(token['inner'], scale)
    if token['type'] == 'delimited':
        return _surround(content, token['left'], token['right'], em)
    left, low, right, high = _bounds(content)
    ink_width = right - left
    if token['type'] == 'label':
        note = layout.layout_tokens(token['note'], scale * .72)
        underneath = token['under']
        extra = note['strokes']
    else:
        name = token['name']
        underneath = name == 'underbrace'
        fixed = {'dot': .1, 'ddot': .39, 'dddot': .58, 'acute': .18, 'grave': .18,
                 'hat': .48, 'check': .48, 'tilde': .48, 'breve': .48, 'vec': .59}
        w = fixed[name] * em if name in fixed else max(em * .5, ink_width)
        extra = _mark(name, w, em)
    x0, y0, x1, y1 = _bounds({'strokes': extra, 'width': 0.})
    width = max(ink_width, x1 - x0)
    center = width * .5 + em * .04
    gap = em * .114
    paths = _shift(content['strokes'], center - (left + right) * .5)
    dy = (low - gap - y1) if underneath else (high + gap - y0)
    paths.extend(_shift(extra, center - (x0 + x1) * .5, dy))
    return width + em * .126, paths

