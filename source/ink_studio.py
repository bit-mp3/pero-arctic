"""Position-aware handwriting choices and reusable, unplaced ink geometry.

No page coordinates, pen commands, jitter or user text are stored in the shared
cache. A layout owns all mutable output buffers and its variant schedule.
"""
import math
import threading
import unicodedata
from array import array
from collections import OrderedDict, namedtuple
from functools import lru_cache

from cursive_links import valid_point
from handwriting_breaks import script_base


def number(value, default, lo, hi):
    try:
        value = float(value)
        if math.isfinite(value):
            return min(hi, max(lo, value))
    except (TypeError, ValueError, OverflowError):
        pass
    return default


def settings(value):
    value = value if isinstance(value, dict) else {}
    sizes = value.get('sizes')
    sizes = sizes if isinstance(sizes, dict) else {}
    ratios = {key: number(sizes.get(key), 100, 25, 300) / 100
              for key in ('cyrillic', 'latin', 'digits', 'other')}
    mix, used, left = [], set(), 100
    members = value.get('mix')
    for member in members[:12] if isinstance(members, list) else ():
        if not isinstance(member, dict):
            continue
        name = member.get('font_id')
        weight = number(member.get('percent'), 0, 0, left)
        if weight and isinstance(name, str) and name and name not in used:
            mix.append((name, weight))
            left -= weight
            used.add(name)
    return ratios, mix, number(value.get('loops'), 0, 0, 100), number(value.get('tails'), 0, 0, 100)


def dependencies(engine, realism):
    """Keep actual secondary font references so replacements invalidate a hit."""
    opts = realism.get('ink_studio') if isinstance(realism, dict) else None
    if not opts:
        return ()
    fonts = getattr(engine, 'fonts', {})
    return tuple(fonts.get(name) for name, _ in settings(opts)[1])


def formula_options(font, fonts, realism, humanize):
    """Keep process-local font objects out of serialized document settings."""
    if font and isinstance(realism, dict):
        studio = InkStudio(font, fonts, '', realism)
        if studio.active:
            return {**humanize, '_ink_schedule': studio}
    return humanize


@lru_cache(maxsize=4096)
def group(ch):
    if ch.isdigit():
        return 'digits'
    name = unicodedata.name(ch, '')
    if 'CYRILLIC' in name and ch.isalpha():
        return 'cyrillic'
    if 'LATIN' in name and ch.isalpha():
        return 'latin'
    return 'other'


def _neighbours(text, i):
    if not 0 <= i < len(text):
        return '', ''
    left, right = i - 1, i + 1
    while left >= 0 and unicodedata.combining(text[left]):
        left -= 1
    while right < len(text) and unicodedata.combining(text[right]):
        right += 1
    return text[left] if left >= 0 else '', text[right] if right < len(text) else ''


def _position(ch, before, after):
    if not ch.isalnum():
        return 'single'
    if before.isalnum():
        return 'middle' if after.isalnum() else 'end'
    return 'start' if after.isalnum() else 'single'


def word_position(text, i):
    """Use the source text across discretionary hyphens and hard wraps."""
    return _position(text[i], *_neighbours(text, i)) if 0 <= i < len(text) else 'single'


def _drawn(g):
    return isinstance(g, dict) and any(g.get('strokes') or ())


def _slots(glyphs, ch):
    """Resolve physical slot numbers without moving erased placeholders.

    Explicit workshop slots reserve their number even after the eraser. Older
    fonts without these keys use inline entries as slot 2, 3, 4 and so on.
    """
    base = glyphs.get(ch)
    if not isinstance(base, dict):
        base = {}
    slots = {1: base} if _drawn(base) else {}
    inline = base.get('variants')
    inline = inline if isinstance(inline, list) else ()
    n = 0
    for slot in range(2, min(512,len(inline)+3)+1):
        if slot <= 3 and (key := f'{ch}_v{slot}') in glyphs:
            g = glyphs[key]
        elif n < len(inline):
            g = inline[n]
            n += 1
        else:
            continue
        if _drawn(g):
            slots[slot] = g
    return slots, base.get('word_positions') or {}


_POSITIONS = {'initial':'start', 'medial':'middle', 'final':'end', 'isolated':'single'}


def _features(fonts):
    """Keep the original small-font layout unless external rules need a plan."""
    roles = extended = False
    for font in fonts:
        glyphs = font.get('glyphs', {})
        for ch, glyph in glyphs.items():
            if not isinstance(glyph, dict):
                continue
            roles |= bool(glyph.get('word_positions'))
            if not extended:
                inline = glyph.get('variants')
                extended = ('position' in glyph or 'context' in glyph or
                            bool(isinstance(inline, list) and inline and (
                                len(inline)>2 or f'{ch}_v2' in glyphs or f'{ch}_v3' in glyphs or
                                any(isinstance(g,dict) and ('position' in g or 'context' in g) for g in inline))))
            if roles and extended:
                return True, True
    return roles, extended


class _Options:
    """Build slot order and context buckets once per requested character.

    Up to seven indexed lookups replace a scan over hundreds of forms on each
    measure and render. Neighbours are literal characters, including spaces.
    """
    __slots__ = ('slots', 'positions', 'order', 'rules', 'cache', 'fallback')

    def __init__(self, slots, positions):
        self.slots = slots
        self.positions = positions if isinstance(positions,dict) else {}
        self.order = tuple(slots)
        patterns = {}
        plain = []
        for slot,g in slots.items():
            position = g.get('position')
            role = _POSITIONS.get(position,'') if isinstance(position,str) else ''
            ctx = g.get('context')
            before, after = '', ''
            if isinstance(ctx,dict):
                before, after = ctx.get('before'), ctx.get('after')
                before = before if isinstance(before,str) else ''
                after = after if isinstance(after,str) else ''
            if role or before or after:
                patterns.setdefault((role,before,after),[]).append(slot)
            else:
                plain.append(slot)
        self.rules = {key:tuple(ids) for key,ids in patterns.items()}
        self.fallback = tuple(plain) if plain else self.order
        self.cache = {}

    def allowed(self, ch, text='', index=-1, role=None):
        """Return the usable slots and whether the user pinned one of them."""
        if self.positions or self.rules:
            left, right = _neighbours(text, index)
            role = role or _position(ch, left, right)
            fixed = self.positions.get(role)
            if type(fixed) is int and fixed in self.slots:
                return (fixed,), True
            if self.rules:
                return self.matches(role, left, right), False
        return self.order, False

    def matches(self, role, left, right):
        key = role, left, right
        found = self.cache.get(key)
        if found is not None:
            return found
        # A missing neighbour is not a literal character. Empty rule fields
        # mean unconstrained and must not accidentally score as exact matches.
        lookup = self.rules.get
        exact = left and right and lookup(key)
        if exact:
            found = exact
        else:
            matches = [group for group in (
                left and lookup((role,left,'')), right and lookup((role,'',right)),
                left and right and lookup(('',left,right))) if group]
            if not matches:
                matches = [group for group in (
                    lookup((role,'','')), left and lookup(('',left,'')), right and lookup(('', '',right))) if group]
            if not matches:
                found = self.fallback
            elif len(matches)==1:
                found = matches[0]
            else:
                found = tuple(sorted(i for group in matches for i in group))
        if len(self.cache)<128:
            self.cache[key] = found
        return found


ARROWS=frozenset('→←↔⟶⟵⟷⇒⇐⇔⟹⟸⟺↦↑↓↕↗↘↙↖⇌⇑⇓⇕')


def arrow_glyph(glyphs, ch, cap):
    """Keep arrowheads distinct while following the pen's own dash contour."""
    from formula_blocks import symbol_paths
    result=symbol_paths(ch,cap)
    if not result:
        return None
    result['connections_enabled']=False
    if ch not in '→←↔⟶⟵⟷⇒⇐⇔⟹⟸⟺↦':
        return result
    source=_slots(glyphs,'-')[0] or _slots(glyphs,'−')[0]
    lines=next(iter(source.values()),{}).get('strokes',())
    line=max((s for s in lines if 2<=len(s)<=256 and all(valid_point(v) for v in s)),
             key=lambda s:abs(s[-1][0]-s[0][0]),default=None)
    if not line:
        return result
    dx=line[-1][0]-line[0][0]
    if abs(dx)<cap*.06:
        return result
    guide=[]
    for x,y,*_ in line:
        t=(x-line[0][0])/dx
        h=y-line[0][1]-(line[-1][1]-line[0][1])*t
        if not (0<=t<=1) or abs(h)>cap*.1:
            return result
        guide.append((t,min(.035*cap,max(-.035*cap,h))))
    for i,stroke in enumerate(result['strokes']):
        if len(stroke)==2 and abs(stroke[0][1]-stroke[1][1])<.001 and abs(stroke[0][0]-stroke[1][0])>cap*.45:
            (x,y),(u,v)=stroke
            result['strokes'][i]=[[x+(u-x)*t,y+(v-y)*t+h] for t,h in guide]
    return result


def glyph_options(glyphs, ch, cap=None):
    """Local index shared by regular text, standalone math and table cells."""
    slots,positions=_slots(glyphs,ch)
    if not slots and cap and ch in ARROWS:
        sign=arrow_glyph(glyphs,ch,cap)
        if sign:slots[1]=sign
    return _Options(slots,positions)


def _script_glyph(base, ch, cap, above):
    """Reposition existing ink without touching the document's source text."""
    paths = [[p for p in line if valid_point(p)] for line in base.get('strokes', ()) if isinstance(line,(tuple,list))]
    points = [p for line in paths for p in line]
    if not points or not any(len(st)>=2 and any(p!=st[0] for p in st[1:]) for st in paths):
        return None
    x0 = min(p[0] for p in points)
    span = max(p[0] for p in points)-x0
    bottom = min(p[1] for p in points)
    height = max(p[1] for p in points)-bottom
    # A short minus sign must stay a minus, not be enlarged to cap height.
    scale = min(.82, .56*cap/max(height,cap*.68))
    center = (.745 if above else .055)*cap
    y = center-height*scale*.5
    width = max(span*scale + cap*.085, number(base.get('width'),cap*.5,0,cap*2)*scale)
    return {'native_lowercase':True,'connections_enabled':False,'script_source':ch,
            'width':width,
            'strokes':[[[(p[0]-x0)*scale+cap*.035,(p[1]-bottom)*scale+y]
                        for p in path] for path in paths if len(path)>=2]}


def _task_glyph(ch,cap):
    """Keep Markdown tasks as editable characters, even in a small font."""
    paths=[[(.04,0),(.04,.77),(.81,.77),(.81,0),(.04,0)]]
    if ch=='☑':
        paths.append([(.17,.37),(.36,.14),(.7,.61)])
    elif ch=='☒':
        paths.extend([[(.18,.15),(.66,.62)],[(.18,.62),(.66,.15)]])
    return {'width':.95*cap,'connections_enabled':False,
            'strokes':[[[x*cap,y*cap] for x,y in path] for path in paths]}


class ShapeCache:
    """Bound by both point count and number of glyphs, shared across compiles."""
    def __init__(self, max_entries=4096, max_points=120_000):
        self.lock = threading.Lock()
        self.max_entries = max_entries
        self.max_points = max_points
        self.clear()

    def clear(self):
        with self.lock:
            self.items = OrderedDict()
            self.points = self.hits = self.misses = 0

    def stats(self):
        with self.lock:
            return dict(entries=len(self.items), points=self.points,
                        hits=self.hits, misses=self.misses)

    def get(self, key, source, create):
        with self.lock:
            hit = self.items.get(key)
            if hit is not None and hit[0] is source:
                self.hits += 1
                self.items.move_to_end(key)
                return hit[1]
            self.misses += 1
        glyph = create()
        cost = sum(len(st) for st in glyph.get('strokes', ()))
        if 0 < cost <= self.max_points:
            with self.lock:
                # Another compiler can have populated the same slot meanwhile.
                old = self.items.pop(key, None)
                if old:
                    self.points -= old[2]
                self.items[key] = (source, glyph, cost)
                self.points += cost
                while len(self.items) > self.max_entries or self.points > self.max_points:
                    self.points -= self.items.popitem(last=False)[1][2]
        return glyph


shape_cache = ShapeCache()


def _warp(glyph, cap, loops, tails, slot):
    """Bend the bowl and the lower terminal with a smooth coordinate field.

    Applying the field to the joins as well keeps their anchors attached. No
    stroke is cut or reordered and the green drawing baseline stays at y = 0.
    """
    strokes = glyph.get('strokes', ())
    paths = [st for st in strokes if len(st) >= 3]
    if not paths:
        return glyph
    points = [p for st in paths for p in st]
    x0 = min(p[0] for p in points)
    x1 = max(p[0] for p in points)
    top = max(p[1] for p in points)
    bottom = min(p[1] for p in points)
    width = max(cap * .12, x1 - x0)
    body = max(cap * .22, top)
    center = (x0 + x1) / 2
    phase = (slot + .5) * math.tau / 37
    bulge = loops * .0016 * math.sin(phase)
    tilt = loops * .0006 * math.cos(phase * 3)
    curl = tails * .0018 * math.sin(phase * 5)
    depth = tails * .0014 * math.cos(phase * 7)
    low = max(cap * .16, -bottom)

    def move(p):
        x, y = p[:2]
        v = min(1., max(0., y / body))
        bowl = 16 * v * v * (1 - v) * (1 - v)
        descend = min(1., max(0., -y / low))
        descend *= descend * (3 - 2 * descend)
        # A low right edge is the terminal even in a letter without a descender.
        side = min(1., max(0., (x - center) * 2 / width))
        side *= side * (3 - 2 * side)
        terminal = max(descend, side * (1 - min(1., v * 2)) ** 2)
        return [x + bowl * ((x - center) * bulge + width * tilt) + width * curl * terminal,
                y * (1 + depth * terminal + bowl * tilt)]

    result = {**glyph, 'strokes': [[move(p) for p in st] for st in strokes]}
    for key in ('join_in', 'join_out'):
        anchor = glyph.get(key)
        if isinstance(anchor, dict):
            result[key] = {k: move(p) if k in ('point', 'handle') and valid_point(p) else p
                           for k, p in anchor.items()}
    for key in ('in_point', 'out_point'):
        if valid_point(glyph.get(key)):
            result[key] = move(glyph[key])
    return result


def _hash(value):
    value = ((value ^ (value >> 16)) * 0x7feb352d) & 0xffffffff
    value = ((value ^ (value >> 15)) * 0x846ca68b) & 0xffffffff
    return value ^ (value >> 16)


def _intersects(a, b, p, q):
    """Include touches, so a crossing near a loop is protected too."""
    for axis in (0, 1):
        if (max(a[axis], b[axis]) < min(p[axis], q[axis]) or
                max(p[axis], q[axis]) < min(a[axis], b[axis])):
            return False
    def side(x, y, z):
        return (y[0]-x[0])*(z[1]-x[1]) - (y[1]-x[1])*(z[0]-x[0])
    return side(a,b,p)*side(a,b,q) <= 0 and side(p,q,a)*side(p,q,b) <= 0


def _tail_start(paths, baseline, limit, left, right, bottom, height):
    """Trace the entire rising terminal back to its valley, never half a hook."""
    s = paths[-1]
    if len(s) < 6 or s[-1][0] < right - .06*(right-left):
        return None
    maximum = min(limit, .34*(right-left), .50*height)
    removed = 0.
    i = len(s)-1
    while i:
        p, q = s[i-1], s[i]
        if q[0] < p[0]-.003 or q[1] > p[1]+.003:
            break
        removed += math.dist(p, q)
        if removed > maximum:
            return None
        i -= 1
    if i < 4 or removed < .08:
        return None
    x, y = s[i]
    # In page coordinates a rightward exit goes up, away from the baseline.
    # Preserve the actual downstroke, descenders, tight curls and open bowls.
    if (bottom-y > .085*height or abs(baseline-y) > .27*height or
            x < left+.52*(right-left) or s[-1][0]-x < .50*removed or
            y-s[-1][1] < .035*height or y-s[-1][1] > .32*height or
            s[i-1][1] >= y or min(p[1] for p in s[:i]) > y-.48*height or
            removed > .20*sum(map(math.dist, s, s[1:]))):
        return None
    # This low-right arc must be a free exit, not the closure of a letter.
    # Bound intersection work on unusually dense fonts or extreme waviness.
    if (len(s)-i)*sum(map(len,paths)) > 24000:
        return None
    for path in paths:
        body = path[:i] if path is s else path
        for a,b in zip(body, body[1:]):
            if max(a[0],b[0]) < x-.01:
                continue
            if any(_intersects(a,b,p,q) for p,q in zip(s[i:],s[i+1:])):
                return None
    return i


def _small_bridge(a, b, paths, height, limit):
    """Join consecutive pen strokes without reversing or reordering them."""
    if len(a)<2 or len(b)<2:
        return None
    p, q = a[-1], b[0]
    gap = math.dist(p,q)
    if gap > min(limit, .4*height):
        return None
    for line in (a,b):
        # A dot, horizontal mark or tiny accent is not part of a downstroke.
        ys = [v[1] for v in line]
        if max(ys)-min(ys) < max(.16, .135*height, gap*.85):
            return None
        if math.dist(line[0],line[-1]) < .10*height:
            return None
    def tangent(src, points, sign):
        for point in points:
            d = math.dist(src,point)
            if d >= .016:
                return tuple((point[k]-src[k])*sign/d for k in (0,1))
        return None
    u = tangent(p,reversed(a[:-1]),-1)
    v = tangent(q,iter(b[1:]),1)
    if not u or not v:
        return None
    if not gap:
        return [] if u[0]*v[0]+u[1]*v[1] > .3 else None
    dot = lambda t: ((q[0]-p[0])*t[0] + (q[1]-p[1])*t[1])/gap
    # Larger gaps need aligned tangents. A tiny break may sit at a cusp.
    if gap > min(.12, height*.065) and min(dot(u),dot(v)) < .24:
        return None
    arm = gap*.30
    c = [p[k]+u[k]*arm for k in (0,1)]
    d = [q[k]-v[k]*arm for k in (0,1)]
    steps = max(3,math.ceil(gap/.10))
    curve = [p]
    for j in range(1,steps):
        t = j/steps
        s = 1-t
        pt = [round(s**3*p[k]+3*s*s*t*c[k]+3*s*t*t*d[k]+t**3*q[k],3) for k in (0,1)]
        if pt!=curve[-1] and pt!=q:
            curve.append(pt)
    curve.append(q)
    for path in paths:
        for start,end in zip(path,path[1:]):
            if (path is a and end is p) or (path is b and start is q):
                continue
            for r,s in zip(curve,curve[1:]):
                if not _intersects(start,end,r,s):
                    continue
                # The endpoint can already be on a stem, as in a cursive n.
                # Permit only that existing contact within rounding precision.
                contact = p if r is p else q if s is q else None
                if (contact is not None and math.dist(start,contact)+math.dist(end,contact)
                        <= math.dist(start,end)+.0001):
                    continue
                return None
    return curve[1:-1]


class StrokeFinish:
    """Optional geometry edits in final millimetres, restricted to text ink.

    Run after the ordinary transform so no font, line width, random sequence,
    formula or placement needs to change when this setting is toggled.
    """
    @classmethod
    def create(cls, realism):
        opts = realism.get('ink_studio')
        if not isinstance(opts,dict):
            return None
        chance = number(opts.get('tail_chance'), 0, 0, 100)
        limit = number(opts.get('tail_limit_mm'), .7, 0, 1.5)
        gap = number(opts.get('stroke_gap_mm'), 0, 0, 1.)
        if not (chance and limit or gap):
            return None
        seed = int(realism.get('_layout_seed',realism.get('layout_seed',1777)))
        return cls(seed ^ (int(realism.get('variant_cycle',0))*0x9e3779b9),chance,limit,gap)

    def __init__(self, seed, chance, limit, gap):
        self.seed = seed & 0xffffffff
        self.threshold = int(chance*2**32/100)
        self.limit = limit
        self.gap = gap

    def apply(self, ch, paths, baseline, identity, connected=False):
        if not paths or len(paths)>8 or sum(map(len,paths))>2048:
            return None
        # Restrict terminal removal to familiar, low-right lowercase exits.
        trim = (self.threshold and self.limit and not connected and ch in 'аиклмнптшяahkmnu'
                and _hash(self.seed ^ identity ^ (ord(ch)<<12)) < self.threshold)
        join = self.gap and len(paths)>1
        if not trim and not join:
            return None
        if (ch in 'ij' or group(ch) not in ('cyrillic','latin') or
                unicodedata.normalize('NFD',ch) != ch):
            return None
        pts = [p for line in paths for p in line]
        if not pts:
            return None
        bottom = max(p[1] for p in pts)
        height = bottom - min(p[1] for p in pts)
        if height < .65:
            return None
        cut = None
        if trim:
            cut = _tail_start(paths,baseline,self.limit,min(p[0] for p in pts),
                              max(p[0] for p in pts),bottom,height)
            if cut is not None:
                paths = [*paths[:-1], paths[-1][:cut+1]]
        joined = 0
        if join:
            result = [paths[0]]
            for a,b in zip(paths,paths[1:]):
                curve = _small_bridge(a,b,paths,height,self.gap)
                if curve is None:
                    result.append(b)
                else:
                    joined += 1
                    result[-1] = [*result[-1], *curve, *(b[1:] if a[-1]==b[0] else b)]
            paths = result
        return (paths,int(cut is not None),joined) if joined or cut is not None else None


class LineFlow:
    """Low-frequency, deterministic changes independent of per-letter jitter.

    Compute coefficients once per word. The regular Rust or Python transform
    consumes them without a second traversal of the points on the page.
    """
    @classmethod
    def create(cls, realism):
        opts = realism.get('ink_studio')
        strength = number(opts.get('flow'), 0, 0, 100) if isinstance(opts, dict) else 0
        if not strength:
            return None
        seed = int(realism.get('_layout_seed', realism.get('layout_seed', 1777)))
        return cls(seed ^ int(realism.get('variant_cycle',0)), strength/100)

    def __init__(self, seed, amount):
        self.seed = _hash(seed & 0xffffffff) * math.tau / 2**32
        self.amount = amount

    def start(self, row, size, indented):
        phase = self.seed + row*.55
        wave = .5 + .32*math.sin(phase) + .18*math.sin(phase*1.68+1.1)
        return self.amount*min(size*.56, 4.)*(wave - (.5 if indented else 0))

    def word(self, row, left, size, guided):
        phase = self.seed + row*.53
        # Local detail varies over several words, never at every control point.
        local = phase*1.4 + left/max(1.,size*3.1)
        angle = self.amount*(4.6*math.sin(phase)+1.2*math.cos(local*.82))
        height = 1.+self.amount*(.052*math.cos(phase*1.17+.6)+.018*math.sin(local))
        if guided:
            return angle,height,0.,0.
        lift = self.amount*min(.52,size*.085)*math.sin(local+1.2)
        incline = self.amount*.012*math.cos(local*.87)
        return angle,height,lift,incline


Letter = namedtuple('Letter', 'glyph font scale variant drawn slot')


class InkStudio:
    """Resolve the same glyph for measurement, rendering and print."""
    def __init__(self, font, fonts, text, realism, force_schedule=False, identities=None):
        self.cap = max(1., float(font.get('cap_height', 20)))
        self.sizes, members, self.loops, self.tails = settings(realism.get('ink_studio'))
        self.fonts = [font]
        self.bands = []
        limit = 0
        for name, percent in members:
            other = fonts.get(name)
            limit += percent
            if other and other is not font and other.get('glyphs') is not font.get('glyphs'):
                self.fonts.append(other)
                self.bands.append((limit, len(self.fonts)-1))
            else:
                self.bands.append((limit, 0))
        self.roles, extended = _features(self.fonts)
        self.active = bool(identities is not None or force_schedule or self.roles or extended or self.loops or self.tails or len(self.fonts) > 1
                           or any(r != 1 for r in self.sizes.values()) or
                           (not text.isascii() and any((ch in '☐☑☒' or script_base(ch)) and not _slots(font['glyphs'],ch)[0]
                                                       for ch in set(text))))
        if not self.active:
            return
        self.seed = int(realism.get('_layout_seed', realism.get('layout_seed', 1777))) & 0xffffffff
        self.cycle = int(realism.get('variant_cycle', 0))
        self.text = text
        self.identities = identities
        self.mix_seed = _hash(self.seed ^ (self.cycle & 0xffffffff))
        self._choices = {}
        self._missing = {}
        self._scripts = {}
        self._shapes = {}
        self._fingerprints = {}
        self._simple = ({} if identities is not None and
                        not (self.bands or self.roles or self.loops or self.tails) else None)
        if identities is not None:
            self.ordinals = self.mix_ranks = identities
            return
        self.ordinals = array('I')
        self.mix_ranks = array('I')
        rank = 0
        counts = {}
        for ch in text:
            i = counts.get(ch, 0)
            self.ordinals.append(i)
            if self.bands:
                self.mix_ranks.append(rank)
                if not ch.isspace() and unicodedata.category(ch) not in {'Cc','Cf','Cs'}:
                    rank += 1
            counts[ch] = i + 1

    def _options(self, source, ch):
        key = source, ch
        if key not in self._choices:
            self._choices[key] = glyph_options(self.fonts[source]['glyphs'], ch)
        return self._choices[key]

    def _script(self, source, ch):
        key = source, ch
        if key in self._scripts:
            return self._scripts[key]
        base, above = script_base(ch)
        candidates = [base, '-'] if base == '−' else [base]
        for idx in (source, *(i for i in range(len(self.fonts)) if i != source)):
            font = self.fonts[idx]
            cap = number(font.get('cap_height'), self.cap, 1, 10000)
            for candidate in candidates:
                options = self._options(idx,candidate)
                for slot,raw in options.slots.items():
                    glyph = _script_glyph(raw, candidate, cap, above)
                    if glyph:
                        result = Letter(glyph, font, self.sizes[group(candidate)]*self.cap/cap, 0, True, slot)
                        self._scripts[key] = result
                        return result
        self._scripts[key] = None
        return None

    def _deform(self, glyph, cap, slot):
        if not (self.loops or self.tails):
            return glyph
        k = id(glyph), cap, slot
        if k not in self._shapes:
            # A saved font normally replaces its objects. Also detect direct
            # in-place stroke or handle edits by older workshop clients.
            if id(glyph) not in self._fingerprints:
                # Inline siblings are indexed independently. A large bank
                # must not be reserialized when deforming only the first form.
                own = {k:v for k,v in glyph.items() if k!='variants'} if 'variants' in glyph else glyph
                self._fingerprints[id(glyph)] = hash(repr(own))
            key = k + (self._fingerprints[id(glyph)], self.loops, self.tails)
            self._shapes[k] = shape_cache.get(
                key, glyph, lambda: _warp(glyph, cap, self.loops, self.tails, slot))
        return self._shapes[k]

    def choose(self, ch, index, ordinal=None, role=None, rank=None):
        if ordinal is None:
            ordinal = self.ordinals[index] if 0 <= index < len(self.text) else 0
        if self._simple is not None and 0 <= index < len(self.text):
            # A normal page mostly repeats a few dozen characters. Keep
            # the immutable plans in their original font units.
            if ch not in self._simple:
                options = self._options(0,ch)
                plans = []
                ratio = 1. if ch.isspace() else self.sizes[group(ch)]
                if options.slots and not options.rules:
                    items=tuple(options.slots.items())
                    plans=tuple(Letter(g,self.fonts[0],ratio,i if len(items)<=3 else 0,True,slot)
                                for i,(slot,g) in enumerate(items*3 if len(items)==1 else items))
                self._simple[ch]=(_hash(ord(ch)^self.seed)+self.cycle,plans)
            first,plans=self._simple[ch]
            if plans:
                if len(plans)>3:
                    return plans[(first+ordinal)%len(plans)]
                shift = ordinal//7 if len(plans)==2 else (ordinal*27146)>>16
                return plans[(first+ordinal+shift)%len(plans)]
        h = _hash(ord(ch) ^ self.seed)
        source = 0
        if self.bands and not ch.isspace():
            # A low-discrepancy sequence gives short texts a balanced mix too.
            if rank is None:
                rank = self.mix_ranks[index] if 0 <= index < len(self.text) else ordinal
            roll = ((self.mix_seed + rank * 2654435769) & 0xffffffff) * 100 / 2**32
            for limit, selected in self.bands:
                if roll < limit:
                    source = selected
                    break
        options = self._options(source, ch)
        if not options.slots and not ch.isspace():
            for other in range(len(self.fonts)):
                if other == source:
                    continue
                options = self._options(other, ch)
                if options.slots:
                    source = other
                    break
        drawn = bool(options.slots)
        if not drawn:
            if ch in ARROWS:
                # Check all fonts in the mixture before synthesising a sign.
                key=('arrow',source,ch)
                if key not in self._scripts:
                    face=self.fonts[source]
                    units=number(face.get('cap_height'),self.cap,1,10000)
                    sign=arrow_glyph(face['glyphs'],ch,units)
                    self._scripts[key]=Letter(sign,face,self.sizes['other']*self.cap/units,0,True,1) if sign else None
                if self._scripts[key]:
                    return self._scripts[key]
            if ch in '☐☑☒':
                if ch not in self._scripts:
                    self._scripts[ch]=Letter(_task_glyph(ch,self.cap),self.fonts[0],self.sizes['other'],0,True,1)
                return self._scripts[ch]
            if script_base(ch):
                generated = self._script(source, ch)
                if generated is not None:
                    return generated
            source = 0
            if ch not in self._missing:
                base = self.fonts[0]['glyphs'].get(ch) or self.fonts[0]['glyphs'].get('?')
                self._missing[ch] = _Options({1: base or {'width': 10, 'strokes': []}}, {})
            options = self._missing[ch]
        pool, fixed = options.allowed(ch, self.text, index, role)
        if fixed:
            slot, variant = pool[0], 0
        else:
            choice = ordinal
            # Keep the original three-slot handwriting rhythm. Larger pools
            # complete every consecutive N IDs, even when the start ID is not 0.
            legacy = not options.rules and len(options.order)<=3
            if legacy and self.identities is not None and 0 <= index < len(self.text):
                choice += ordinal//7 if len(pool)==2 else (ordinal*27146)>>16
            pick = h + choice + self.cycle
            variant = pick % (len(pool) if len(pool) > 1 else 3) if legacy else 0
            slot = pool[pick % len(pool)]
        glyph = options.slots[slot]
        font = self.fonts[source]
        cap = number(font.get('cap_height'), self.cap, 1, 10000)
        ratio = 1. if ch.isspace() else self.sizes[group(ch)] * self.cap / cap
        if drawn and (self.loops or self.tails) and ch.isalnum():
            glyph = self._deform(glyph, cap, _hash(h + ordinal + self.cycle) % 37)
        return Letter(glyph, font, ratio, variant, drawn, slot)

    def formula(self, ch, ordinal, fallback, rank=None):
        """Return font coordinates in the primary font's units for math layout."""
        selected = self.choose(ch, -1, ordinal, 'single', rank)
        ratio = selected.scale if selected.drawn else self.sizes[group(ch)]
        # A supplied operator resolver is only needed for a missing shape.
        # Older callers may still pass an already resolved glyph dictionary.
        g = selected.glyph if selected.drawn else (fallback(ch) if callable(fallback) else fallback)
        if ratio == 1:
            return g
        return {**g, 'width': g.get('width', 12) * ratio,
                'strokes': [[[p[0] * ratio, p[1] * ratio] for p in st] for st in g.get('strokes', ())]}
