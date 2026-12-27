"""Opt-in pen motion profiles. All pressure offsets move toward the known up position."""
import math
from collections import defaultdict, deque


def _amount(data, key, upper):
    value = data.get(key, 0)
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= upper:
        raise ValueError(f'Некорректный параметр движения пера ({key}).')
    return value


def options(raw, up, down, *, force=False):
    if not raw and not force:
        return {}
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError('Проверьте профиль пера.')
    opts = dict(direction=_amount(raw,'direction',1), jitter=_amount(raw,'jitter',1),
                lighter=_amount(raw,'lighter',1), low=_amount(raw,'low',5),
                retrace=_amount(raw,'retrace',5), approach=_amount(raw,'approach',2),
                glide=_amount(raw,'glide',.5),
                dwell=_amount(raw,'dwell',1000), lift_wait=_amount(raw,'lift_wait',1000))
    if 'stay' in raw and type(raw['stay']) is not bool:
        raise ValueError('Проверьте возврат каретки.')
    opts['stay']=raw.get('stay',False)
    tiers = raw.get('tiers', [])
    if not isinstance(tiers,list) or len(tiers)>5 or any(not isinstance(s,str) or len(s)>400 for s in tiers):
        raise ValueError('Проверьте группы нажима.')
    if tiers:
        opts['tiers'] = tiers
    depth = sum(opts[k] for k in ('direction','jitter','lighter','glide'))
    if depth > 1.00001 or (depth and depth > abs(up-down)-.09999):
        raise ValueError('Уменьшите суммарную поправку нажима. Допустимо до 1 мм с сохранением хода 0,1 мм.')
    clearance = depth
    if 'contact' in raw:
        contact = raw['contact']
        if (type(contact) not in (float,int) or not math.isfinite(contact)
                or not min(up,down) <= contact <= max(up,down)
                or abs(up-contact) < .09999):
            raise ValueError('Укажите проверенное касание между подъёмом и глубиной письма.')
        opts['contact'] = contact
        clearance = abs(down-contact)
    if opts['low'] and not (clearance + .09999 <= opts['low'] <= abs(up-down)):
        raise ValueError('Для короткого подъёма оставьте запас над поверхностью и проверьте предел Z.')
    if opts['approach'] and opts['approach'] > abs(up-down):
        raise ValueError('Плавный участок длиннее полного хода пера.')
    return opts if force or any(opts.values()) else {}


def ramp_points(stroke):
    """Split at 0.4 mm along the stroke, with no change to the XY path."""
    distance=sum(math.dist(a,b) for a,b in zip(stroke,stroke[1:]))
    if distance<1.2:return stroke
    result=[stroke[0]]
    travelled=0.
    for a,b in zip(stroke,stroke[1:]):
        d=math.dist(a,b)
        for target in (.4,distance-.4):
            step=target-travelled
            if .01<step<d-.01:
                result.append([round(x+(y-x)*step/d,6) for x,y in zip(a,b)])
        travelled+=d
        result.append(b)
    return result


def glyph_map(lines, text, prefix):
    """IDs in the source layout. Preserve exact letter boundaries through reordering."""
    labels = {}
    for row, line in enumerate(lines):
        for run in line.get('glyph_ranges', ()):
            i = run['source_start']
            token = (i, text[i:i+1], row)
            for k in range(run['stroke_start'], run['stroke_end']):
                labels[k+prefix] = token
    return labels


def reordered(old, new, tags):
    slots = defaultdict(deque)
    def key(st):
        a,b = id(st[0]),id(st[-1])
        return (min(a,b),max(a,b))
    for st,tag in zip(old,tags):
        slots[key(st)].append(tag)
    return [slots[key(st)].popleft() for st in new]


def fewer_lifts(strokes, tags, limit):
    """Only revisit an exact portion of an inked edge, never cross empty paper."""
    out, labels = [], []
    saved = 0
    for st, tag in zip(strokes,tags):
        if (len(st) >= 2 and out and len(out[-1]) >= 2 and tag == labels[-1]):
            back = [out[-1][-1]]
            covered = 0.
            found = False
            for point in reversed(out[-1][:-1]):
                a = back[-1]
                for end, reverse in ((st[0],False),(st[-1],True)):
                    distance = math.dist(a,end)
                    if (covered + distance <= limit + 1e-8 and
                            abs(distance + math.dist(end,point)-math.dist(a,point)) <= 1e-10):
                        path = st[::-1] if reverse else st
                        out[-1].extend(back[1:])
                        if distance > 1e-7:
                            out[-1].append(path[0])
                        out[-1].extend(path[1:])
                        saved += 1
                        found = True
                        break
                if found:
                    break
                covered += math.dist(a,point)
                if covered > limit:
                    break
                back.append(point)
            if found:
                continue
        out.append(list(st))
        labels.append(tag)
    return out, labels, saved


def character_ranges(tags):
    # A globally optimized route can revisit one letter. Keep every interval.
    out = []
    for index,tag in enumerate(tags):
        if tag is None:
            continue
        i,ch,row = tag
        if out and out[-1][0] == i and out[-1][3] == index:
            out[-1][3] += 1
        else:
            out.append([i,ch,index,index+1,row])
    return out


def restore_tags(groups, count):
    if not isinstance(groups, list) or len(groups) > count:
        raise ValueError('Проверьте границы символов.')
    tags = [None] * count
    prev = 0
    for item in groups:
        if not isinstance(item,list) or len(item) != 5:
            raise ValueError('Проверьте границы символов.')
        i,ch,a,b,row = item
        if (not all(type(n) is int and 0 <= n < 10000000 for n in (i,a,b,row))
                or not isinstance(ch,str) or len(ch)>1 or not prev<=a<b<=count):
            raise ValueError('Проверьте границы символов.')
        tags[a:b] = [(i,ch,row)]*(b-a)
        prev = b
    return tags


class Pressure:
    def __init__(self, opts, tags, up, down, surface=None):
        self.opts = opts
        self.tags = tags
        self.up = up
        self.sign = 1 if down>up else -1
        self.down = down
        self.surface = surface
        self.weights = {ch:(4-i)/4 for i,group in enumerate(opts.get('tiers',())) for ch in group}

    def height(self, index, point, previous, base, edge=0.):
        opts = self.opts
        if self.surface:
            base = self.surface(*point)
        tag = self.tags[index] if self.tags else None
        # A stable seed keeps the same pen depth when reprinting only part of the sheet.
        ordinal = tag[0] if tag else 0
        variation = ((ordinal * 1664525 + 1013904223) >> 3) % 997 / 996 if tag else 0
        length = math.dist(point,previous)
        upward = max(0.,(previous[1]-point[1])/length) if length > .01 else 0
        offset = (opts.get('direction',0)*upward + opts.get('jitter',0)*variation + opts.get('glide',0)*edge
                  + opts.get('lighter',0)*self.weights.get(tag[1] if tag else '',0))
        if 'contact' in opts:
            # Keep at least 30% of the measured overtravel. If a shallower
            # point of the map is already above contact, never deepen it.
            safe = max(0., self.sign*(base-opts['contact']))
            offset = min(offset, math.floor(70*safe+1e-8)/100)
        return round(base-self.sign*min(offset,max(0.,abs(base-self.up)-.1)),2)

    def lift(self, index, st, following, contact):
        # A partial lift is only appropriate on short moves within one line, on a flat sheet.
        low = self.opts.get('low',0)
        if (not low or self.surface or not following or math.dist(st[-1],following[0]) > 5
                or not self.tags or not self.tags[index] or not self.tags[index+1]
                or self.tags[index][-1] != self.tags[index+1][-1]):
            return self.up
        return round(self.down-self.sign*low,2)



def lift_indices(queue, count):
    """1-based controller ACKs of lifts, including two-stage descents."""
    z = [i for i,line in enumerate(queue,1) if line.startswith('G1 Z')]
    if len(z) == 2*count+2:
        return z[2:-1:2]
    if not z:
        return []
    try:
        up = float(queue[z[0]-1].split()[1][1:])
        indices = []
        prior = 0.
        for i in z[1:-1]:
            delta = abs(float(queue[i-1].split()[1][1:])-up)
            if delta < prior:
                indices.append(i)
            prior = delta
    except (ValueError,IndexError):
        return []
    return indices if len(indices)==count else []

