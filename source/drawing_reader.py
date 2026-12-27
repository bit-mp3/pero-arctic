"""Read local vector geometry for plotting. No document code, links or device I/O.

The interface uses millimetres, top-left origin, positive Y down. PDF and SVG
retain the page, DXF and machine paths retain scale and use visible extents.
The optional render_text(text, height_mm) callback returns ascending letter
strokes in mm, relative to the left baseline, with the same downward Y axis.
"""

from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
import io
import math
import re
import xml.etree.ElementTree as ET


I = (1., 0., 0., 1., 0., 0.)
MAX_BYTES = 16 * 1024 * 1024
MAX_POINTS = 600_000
MAX_PATHS = 90_000
MAX_WORK = 2_500_000
MAX_SPAN = 10_000_000.
TOL = .045
NUMBER = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?'


class DrawingError(ValueError):
    """A safe, user-facing parse error."""


ERRORS_RU = {
    'Invalid drawing coordinate.':'Некорректная координата чертежа.',
    'Transform out of bounds.':'Преобразование выходит за допустимые пределы.',
    'Arc out of bounds.':'Размер дуги выходит за допустимые пределы.',
    'Arc too large to plot.':'Слишком крупная дуга для печати.',
    'A path must start with a point.':'У контура нет начальной точки.',
    'DXF group too long.':'Слишком длинная группа в DXF.',
    'Invalid SVG length.':'Некорректная длина в SVG.',
    'Unknown SVG unit.':'Неизвестная единица измерения в SVG.',
    'Too many SVG coordinates.':'Слишком много координат в SVG.',
    'Invalid SVG coordinate.':'Некорректная координата в SVG.',
    'SVG transform too long.':'Слишком сложное преобразование в SVG.',
    'Invalid SVG transform.':'Некорректное преобразование в SVG.',
    'Unknown SVG transform.':'Неизвестное преобразование в SVG.',
    'Invalid SVG viewBox.':'Некорректная область viewBox в SVG.',
    'SVG style too large.':'Слишком большой блок стилей в SVG.',
    'SVG path too long.':'Слишком длинный контур в SVG.',
    'Incomplete SVG point.':'Неполные координаты точки в SVG.',
    'PDF state nesting limit.':'Слишком много вложенных операций в PDF.',
    'Invalid arc radius.':'Некорректный радиус дуги.',
    'G-code line too long.':'Слишком длинная строка G-code.',
    'Invalid G-code arc.':'Некорректная дуга в G-code.',
}


def num(value):
    x = float(value)
    if not math.isfinite(x) or abs(x) > 1e12:
        raise DrawingError('Invalid drawing coordinate.')
    return x


def mul(m, n):
    """Composition of SVG/PDF-style affine matrices, right operand first."""
    a, b, c, d, x, y = m
    e, f, g, h, u, v = n
    result = a*e+c*f, b*e+d*f, a*g+c*h, b*g+d*h, a*u+c*v+x, b*u+d*v+y
    if max(map(abs, result)) > 1e12 or not all(map(math.isfinite, result)):
        raise DrawingError('Transform out of bounds.')
    return result


def tr(x, y):
    return 1., 0., 0., 1., x, y


def scale(x, y=None):
    return x, 0., 0., x if y is None else y, 0., 0.


def rot(degrees):
    r = math.radians(degrees)
    return math.cos(r), math.sin(r), -math.sin(r), math.cos(r), 0., 0.


def at(m, p):
    x, y = p
    a, b, c, d, e, f = m
    return a*x+c*y+e, b*x+d*y+f


def stretch(m):
    return max(math.hypot(*m[:2]), math.hypot(*m[2:4]))


def bounds(points):
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def intersection(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])


def cut(p, q, rect):
    """Liang-Barsky segment clipping. Do not join across an invisible section."""
    if rect is None:
        return p, q
    a, b, c, d = rect
    x, y = p
    dx, dy = q[0]-x, q[1]-y
    start, end = 0., 1.
    for den, value in ((-dx, x-a), (dx, c-x), (-dy, y-b), (dy, d-y)):
        if abs(den) < 1e-12:
            if value < 0:
                return None
        elif den > 0:
            end = min(end, value / den)
        else:
            start = max(start, value / den)
        if end < start:
            return None
    return (x + dx*start, y + dy*start), (x + dx*end, y + dy*end)


def arc_points(center, u, v, start, sweep, matrix=I):
    """Chord-error bounded arcs, with quadrant samples for exact circle bounds."""
    radius = max(math.hypot(*u), math.hypot(*v))*stretch(matrix)
    if abs(sweep) > math.tau + 1e-6 or radius > MAX_SPAN:
        raise DrawingError('Arc out of bounds.')
    delta = max(.0001, min(.25, math.sqrt(8*TOL/max(radius,TOL))))
    steps = max(1, math.ceil(abs(sweep)/delta))
    if steps > 16384:
        raise DrawingError('Arc too large to plot.')
    angles = [start + sweep*i/steps for i in range(steps+1)]
    lo, hi = sorted((start, start+sweep))
    for k in range(math.floor(lo*2/math.pi)+1, math.ceil(hi*2/math.pi)):
        angle = k*math.pi/2
        if lo < angle < hi:
            angles.append(angle)
    angles.sort(reverse=sweep < 0)
    return [(center[0]+u[0]*math.cos(a)+v[0]*math.sin(a),
             center[1]+u[1]*math.cos(a)+v[1]*math.sin(a)) for a in angles]


def circle(center, radius, start=0., sweep=math.tau, matrix=I):
    return arc_points(center, (radius, 0.), (0., radius), start, sweep, matrix)


def mid(a, b):
    return (a[0]+b[0])/2, (a[1]+b[1])/2


def cubic(out, a, b, c, d, depth=0):
    # Subdivide in final paper space, so enlarged curves remain smooth.
    u = max(abs(3*b[k]-2*a[k]-d[k]) for k in (0, 1))
    v = max(abs(3*c[k]-2*d[k]-a[k]) for k in (0, 1))
    if max(u,v) <= TOL*2 or depth >= 12:
        out.append(d)
        return
    ab, bc, cd = mid(a,b), mid(b,c), mid(c,d)
    u, v = mid(ab,bc), mid(bc,cd)
    center = mid(u,v)
    cubic(out, a,ab,u,center,depth+1)
    cubic(out, center,v,cd,d,depth+1)


class Paths:
    """Small pen used for SVG path and PDF cubic operators."""
    def __init__(self, doc, m=I, markers=False):
        self.doc, self.m, self.lines = doc, m, []
        self.markers = [] if markers else None

    def moveTo(self, p):
        self.doc.tick()
        self.lines.append([at(self.m, p)])
        if self.markers is not None:
            self.markers.append([0])

    def lineTo(self, p):
        self.doc.tick()
        if not self.lines:
            raise DrawingError('A path must start with a point.')
        self.lines[-1].append(at(self.m,p))
        if self.markers is not None:
            self.markers[-1].append(len(self.lines[-1])-1)

    def curveTo(self, b, c, end):
        line = self.lines[-1]
        n = len(line)
        cubic(line, line[-1], at(self.m,b), at(self.m,c), at(self.m,end))
        self.doc.tick(len(line)-n)
        if self.markers is not None:
            self.markers[-1].append(len(line)-1)

    def qCurveTo(self, control, end):
        line = self.lines[-1]
        b, d = at(self.m,control), at(self.m,end)
        u = tuple((x+2*y)/3 for x, y in zip(line[-1],b))
        v = tuple((x+2*y)/3 for x, y in zip(d,b))
        n = len(line)
        cubic(line,line[-1],u,v,d)
        self.doc.tick(len(line)-n)
        if self.markers is not None:
            self.markers[-1].append(len(line)-1)

    def closePath(self):
        if self.lines and self.lines[-1]:
            self.lines[-1].append(self.lines[-1][0])
            if self.markers is not None:
                self.markers[-1].append(len(self.lines[-1])-1)

    def endPath(self):
        pass


@lru_cache(maxsize=128)
def _short_outline(text):
    """A predictable local fallback with no TeX or embedded font execution."""
    from matplotlib.font_manager import FontProperties
    from matplotlib.path import Path
    from matplotlib.textpath import TextToPath
    renderer = TextToPath()
    vertices, codes = renderer.get_text_path(FontProperties(family='DejaVu Sans'), text, ismath=False)
    if not len(vertices):
        return ()
    # DejaVu Sans capital height is about 73% of the em.
    return tuple(tuple((float(x)/73.,-float(y)/73.) for x,y in contour)
                 for contour in Path(vertices,codes).to_polygons(closed_only=False))


def label_outline(text):
    # Keep large, one-off labels out of the application-wide cache.
    return (_short_outline if len(text)<=64 else _short_outline.__wrapped__)(text)


class Drawing:
    def __init__(self, options):
        self.options = options
        self.en = options.get('lang') == 'en'
        self.strokes, self.warnings = [], []
        self.layers = {}
        selected = options.get('layers')
        if selected is not None and (not isinstance(selected,(list,tuple,set)) or
                                     not all(isinstance(s,str) for s in selected)):
            raise ValueError('Invalid layer selection.')
        self.selected = set(selected) if selected else None
        self.work = self.points = self.text_count = 0
        self.box = self.page = None
        self.pages = 1
        self.gcode = None

    def msg(self, ru, en):
        return en if self.en else ru

    def warn(self, ru, en):
        text = self.msg(ru,en)
        if text not in self.warnings and len(self.warnings)<20:
            self.warnings.append(text)

    def fail(self, ru, en):
        raise DrawingError(self.msg(ru,en))

    def tick(self, n=1):
        self.work += n
        if self.work > MAX_WORK:
            self.fail('Слишком сложный чертёж. Выберите меньше слоёв.', 'Drawing too complex. Choose fewer layers.')

    def layer(self, name):
        if len(name)>240 or len(self.layers)>2048:
            self.fail('Слишком много слоёв или слишком длинное имя.', 'Too many layers or a layer name is too long.')
        self.layers[name] = None
        return self.selected is None or name in self.selected

    def viewport(self, width, height):
        if not 0 < width <= MAX_SPAN or not 0 < height <= MAX_SPAN:
            self.fail('Некорректный размер листа.', 'Invalid page dimensions.')
        self.page = 0.,0.,width,height

    def _save(self, stroke):
        if len(stroke)<2:
            return
        self.points += len(stroke)
        if self.points > MAX_POINTS or len(self.strokes) >= MAX_PATHS:
            self.fail('Слишком много точек. Выберите часть чертежа.', 'Too many points. Select a smaller drawing.')
        self.strokes.append(stroke)

    def path(self, points, matrix=I, pattern=(), offset=0., clip=None):
        self.tick(len(points))
        if len(points)>MAX_POINTS:
            self.fail('Слишком много точек на одном контуре.', 'Too many points in one path.')
        if len(points)<2:
            return
        pts = [at(matrix,p) for p in points] if matrix!=I else points
        for x,y in pts:
            if not (abs(x) <= 1e12 and abs(y) <= 1e12):
                self.fail('Координаты вне диапазона.', 'Coordinates out of range.')
        if self.page is None:
            b = bounds(pts)
            old = self.box or b
            self.box = min(old[0],b[0]),min(old[1],b[1]),max(old[2],b[2]),max(old[3],b[3])
        clip = intersection(self.page,clip)
        dash = [max(.02, abs(n)) for n in pattern]
        if len(dash)>256:
            self.fail('Слишком сложный пунктир.', 'Dash pattern too complex.')
        if len(dash)%2:
            dash *= 2
        index = 0
        if dash:
            offset %= sum(dash)
            while offset >= dash[index]:
                offset -= dash[index]
                index = (index+1)%len(dash)
            left = dash[index]-offset
        out = []
        for j in range(1,len(pts)):
            p, q = pts[j-1], pts[j]
            length = math.dist(p,q)
            if length < 1e-8:
                continue
            along = 0.
            while along < length-1e-9:
                self.tick()
                end = min(length,along+left) if dash else length
                if end<=along:
                    self.fail('Шаг пунктира слишком мал.', 'Dash step too small.')
                if not index%2:
                    a = p if not along else tuple(u+(v-u)*along/length for u,v in zip(p,q))
                    b = q if end==length else tuple(u+(v-u)*end/length for u,v in zip(p,q))
                    visible = cut(a,b,clip)
                    if visible and math.dist(*visible)>1e-8:
                        a,b = visible
                        if out and math.dist(a,out[-1])>1e-6:
                            self._save(out)
                            out=[]
                        if not out:
                            out.append(a)
                        out.append(b)
                if dash:
                    left -= end-along
                    if left < 1e-8:
                        if not index%2:
                            self._save(out)
                            out=[]
                        index=(index+1)%len(dash)
                        left=dash[index]
                along=end
        self._save(out)

    def prepare_text(self, value, height, matrix):
        """Measure once so a label made of several spans shares a single anchor."""
        if self.options.get('labels',True) is False or not value.strip() or height <= 0:
            return (),1.,0.
        self.text_count += len(value)
        if self.text_count > 30000 or len(value)>2048:
            self.fail('Слишком много подписей.', 'Too much label text.')
        # height is in user coordinates. The callback sees physical mm.
        factor = math.hypot(matrix[2],matrix[3])
        if factor < 1e-9:
            return (),1.,0.
        render = self.options.get('render_text')
        if callable(render):
            try:
                lines=render(value,height*factor)
            except ValueError:
                render=None
                self.warn('Не все знаки доступны в почерке. Часть подписей заменена контуром локального шрифта.',
                          'Some labels used local font outlines because handwriting glyphs were unavailable.')
            k=1/factor
        if not callable(render):
            lines=label_outline(value)
            k=height
        if not lines:
            return (),1.,0.
        width=max((p[0] for line in lines for p in line),default=0.)*k
        return lines,k,width

    def paint_text(self,prepared,matrix,align='start',clip=None,baseline=0.):
        lines,k,width=prepared
        dx = -width/2 if align=='middle' else -width if align=='end' else 0
        m=mul(matrix,mul(tr(dx,baseline),scale(k)))
        for line in lines:
            self.path(line,m,clip=clip)
        return width

    def text(self,value,height,matrix,align='start',clip=None,baseline=0.,fit=0.,proportional=False):
        prepared=self.prepare_text(value,height,matrix)
        if fit>0 and prepared[2]>1e-8:
            ratio=fit/prepared[2]
            matrix=mul(matrix,scale(ratio,ratio if proportional else 1.))
        return self.paint_text(prepared,matrix,align,clip,baseline)

    def finish(self):
        if not self.strokes:
            self.fail('Нет видимых векторных линий. Для скана используйте импорт изображения.',
                      'No visible vector lines. Use image import for scans.')
        x0,y0,x1,y1=self.page or self.box
        width,height=max(.01,x1-x0),max(.01,y1-y0)
        if max(width,height)>MAX_SPAN:
            self.fail('Слишком большой чертёж. Проверьте единицы.', 'Drawing is too large. Check the units.')
        strokes=[[[round(x-x0,5),round(y-y0,5)] for x,y in line] for line in self.strokes]
        page=dict(strokes=strokes,width=round(width,5),height=round(height,5),
                  pages=self.pages,warnings=self.warnings,layers=list(self.layers))
        if self.gcode:
            page['gcode']=self.gcode
        return page


# ASCII DXF model space. Retain the order of repeated group codes.
DXF_UNITS = {1:25.4,2:304.8,3:1609344,4:1.,5:10.,6:1000.,7:1e6,8:.0000254,9:.0254,
             10:914.4,11:1e-7,12:1e-6,13:.001,14:100.,15:10000.,16:100000.,
             21:1200/3937*1000,22:100/3937*1000,23:3600/3937*1000,24:6336000/3937*1000}


class Record:
    def __init__(self, kind, pairs):
        self.kind, self.pairs = kind, pairs
        self.values=defaultdict(list)
        for group, value in pairs:
            self.values[group].append(value)

    def get(self, group, default=''):
        return self.values[group][0] if group in self.values else default

    def n(self, group, default=0.):
        return num(self.get(group, default))

    def xy(self, group=10):
        return self.n(group), self.n(group+10)

    def repeat(self, group=10):
        return list(zip(map(num,self.values[group]),map(num,self.values[group+10])))


def dxf_records(data, doc):
    if b'\0' in data:
        doc.fail('Откройте текстовый DXF, сохранённый в ASCII.', 'Use DXF saved in ASCII format.')
    code = re.search(br'ANSI_(125[0-8])\b', data[:100000])
    try:
        text=data.decode('utf-8-sig')
    except UnicodeDecodeError:
        text=data.decode('cp'+(code[1].decode() if code else '1251'),errors='replace')
    if max(text.count('\n'),text.count('\r'))>900000:
        doc.fail('Слишком много объектов DXF.', 'Too many DXF objects.')
    rows=text.replace('\r\n','\n').replace('\r','\n').strip('\n').split('\n')
    if len(rows)%2:
        doc.fail('Повреждены пары кодов DXF.', 'Broken DXF group pairs.')
    kind=None
    pairs=[]
    for i in range(0,len(rows),2):
        group=int(rows[i].strip())
        value=rows[i+1] if group in (1,3) and kind in ('DIMENSION','TEXT','MTEXT') else rows[i+1].strip()
        if len(value)>65535:
            raise DrawingError('DXF group too long.')
        if group==0:
            if kind:
                yield Record(kind,pairs)
            kind=value.upper()
            pairs=[]
        elif group!=999:
            pairs.append((group,value))
    if kind:
        yield Record(kind,pairs)


def bulge_path(vertices, closed, matrix, doc):
    if not vertices:
        return []
    out=[vertices[0][0]]
    for i in range(len(vertices) if closed else len(vertices)-1):
        a,bend=vertices[i]
        b=vertices[(i+1)%len(vertices)][0]
        if abs(bend)<1e-8 or math.dist(a,b)<1e-10:
            out.append(b)
        else:
            dx,dy=b[0]-a[0],b[1]-a[1]
            f=(1-bend*bend)/(4*bend)
            center=(a[0]+b[0])/2-dy*f,(a[1]+b[1])/2+dx*f
            start=math.atan2(a[1]-center[1],a[0]-center[0])
            arc=circle(center,math.dist(a,center),start,4*math.atan(bend),matrix)
            doc.tick(len(arc))
            out.extend(arc[1:-1])
            out.append(b)
    return out


def dxf_spline(r, matrix, doc):
    points=r.repeat()
    if not points:
        return r.repeat(11)
    degree=int(r.n(71,3))
    knots=list(map(num,r.values[40]))
    weights=list(map(num,r.values[41])) or [1.]*len(points)
    if not 1<=degree<=8 or len(knots)!=len(points)+degree+1 or len(weights)!=len(points) or any(
            x>y for x,y in zip(knots,knots[1:])):
        doc.warn('Нестандартный сплайн показан ломаной.', 'A non-standard spline is shown as a polyline.')
        return points
    ctrl=[(x*w,y*w,w) for (x,y),w in zip(points,weights)]
    out=[]
    for s in range(degree,len(points)):
        low,high=knots[s:s+2]
        if low>=high:
            continue
        length=math.dist(points[s-1],points[s])*stretch(matrix)
        count=max(5,min(128,math.ceil(math.sqrt(length/TOL))))
        doc.tick(count*degree*degree)
        for i in range(1 if out else 0,count+1):
            t=low+(high-low)*i/count
            q=ctrl[s-degree:s+1]
            for k in range(1,degree+1):
                for j in range(degree,k-1,-1):
                    a,b=knots[s-degree+j],knots[s+1+j-k]
                    u=(t-a)/(b-a) if b>a else 0.
                    q[j]=tuple((1-u)*a0+u*b0 for a0,b0 in zip(q[j-1],q[j]))
            x,y,w=q[-1]
            if abs(w)>1e-12:
                out.append((x/w,y/w))
    return out


def dxf_plain_text(raw):
    value=re.sub(r'\\U\+([0-9a-fA-F]{4})',lambda m:chr(int(m[1],16)),raw)
    value=re.sub(r'\\[ACcFfHhQqTtWw][^;\\]{0,256};','',value)
    value=re.sub(r'\\p[^;\\]{0,256};','',value)
    # Plot stacked fractions as a legible linear fraction. Never output the
    # formatting commands embedded in MTEXT or an overridden dimension label.
    value=re.sub(r'\\S([^;\\]{0,256});',lambda m:re.sub(r'\s*[#^/]\s*','/',m[1]).strip('/'),value)
    value=re.sub(r'\\[LlOoKk]','',value.replace(r'\P','\n').replace(r'\~',' '))
    value=re.sub(r'%%[uok]','',value,flags=re.I)
    for old,new in (('%%d','°'),('%%p','±'),('%%c','Ø')):
        value=re.sub(old,new,value,flags=re.I)
    return value.replace('{','').replace('}','')


def dxf_label(r, matrix, doc):
    multiline=r.kind=='MTEXT'
    # Code 3 continues long MTEXT, but in ATTDEF it is a dialog prompt.
    raw=''.join(v for group,v in r.pairs if group in (3,1)) if multiline else r.get(1)
    lines=dxf_plain_text(raw).splitlines()
    h=abs(r.n(40,2.5))
    spacing=h*1.35
    fit=0.
    proportional=False
    ysign=-1.
    if multiline:
        align=int(r.n(71,1))-1
        horizontal=('start','middle','end')[align%3]
        spacing*=max(.25,min(4,r.n(44,1)))
        y0=h-(h+max(0,len(lines)-1)*spacing)*(align//3)*.5
        angle=math.degrees(math.atan2(r.n(21),r.n(11))) if 11 in r.values else r.n(50)
        x,y=r.xy()
        stretch_x=1.
    else:
        a=int(r.n(72))
        valign=int(r.n(74 if r.kind in ('ATTRIB','ATTDEF') else 73))
        horizontal='middle' if a in (1,4) else 'end' if a==2 else 'start'
        x,y=r.xy(11 if (a or valign) and 11 in r.values else 10)
        y0=h*.5 if a==4 else {2:h*.5,3:h}.get(valign,0.)
        angle=r.n(50)
        stretch_x=r.n(41,1.)
        if a in (3,5) and 11 in r.values:
            x,y=r.xy()
            x2,y2=r.xy(11)
            fit=math.hypot(x2-x,y2-y)
            angle=math.degrees(math.atan2(y2-y,x2-x))
            stretch_x=1.
            proportional=a==3
        if int(r.n(71))&2:
            stretch_x=-stretch_x
        if int(r.n(71))&4:
            ysign=1.
    local=mul(matrix,mul(tr(x,y),mul(rot(angle),scale(stretch_x,ysign))))
    for i,line in enumerate(lines):
        doc.text(line,h,local,horizontal,baseline=y0+i*spacing,fit=fit,proportional=proportional)


def dxf_solid(doc, points, matrix):
    poly=[at(matrix,p) for p in points]
    doc.path(poly+[poly[0]])
    # Small arrowheads remain closed even on devices without a fill command.
    l,t,r,b=bounds(poly)
    if (r-l)*(b-t)>250 or b-t<.25:
        return
    step=max(.28,(b-t)/120)
    y=t+step/2
    while y<b:
        cuts=sorted(x0+(x1-x0)*(y-y0)/(y1-y0) for (x0,y0),(x1,y1) in zip(poly,poly[1:]+poly[:1])
                    if min(y0,y1)<=y<max(y0,y1))
        for a,z in zip(cuts[::2],cuts[1::2]):
            doc.path([(a,y),(z,y)])
        y+=step


def add_scaled(p,v,k):
    return p[0]+v[0]*k,p[1]+v[1]*k


def direction(a,b):
    d=math.dist(a,b)
    return ((b[0]-a[0])/d,(b[1]-a[1])/d) if d>1e-10 else (1.,0.)


def arrow(doc,m,tip,toward,size,tick=0.):
    if size<=0 or math.dist(tip,toward)<1e-8:
        return
    u=direction(tip,toward)
    if tick>0:
        v=(u[0]-u[1],u[1]+u[0])
        doc.path([add_scaled(tip,v,-tick*.5),add_scaled(tip,v,tick*.5)],m)
        return
    p=add_scaled(tip,u,size)
    normal=(-u[1],u[0])
    dxf_solid(doc,[tip,add_scaled(p,normal,size*.18),add_scaled(p,normal,-size*.18)],m)


def dxf_dimension(r,m,doc,style):
    """Reconstruct unrendered dimensions. Existing anonymous picture blocks win."""
    kind=int(r.n(70)) & 15
    a,b,p=r.xy(13),r.xy(14),r.xy()
    size=abs(style.n(40,1.)) or 1.
    h=abs(style.n(140,2.5))*size
    gap=abs(style.n(147,.625))*size
    head=abs(style.n(41,2.5))*size
    slash=abs(style.n(142))*size
    prefix=suffix=''
    explicit=11 in r.values and 21 in r.values
    line_angle=0.
    if kind in (0,1):
        rad=math.radians(r.n(50)) if kind==0 else math.atan2(b[1]-a[1],b[0]-a[0])
        axis=(math.cos(rad),math.sin(rad))
        norm=(-axis[1],axis[0])
        edges=[]
        for i,q in enumerate((a,b)):
            offset=(p[0]-q[0])*norm[0]+(p[1]-q[1])*norm[1]
            end=add_scaled(q,norm,offset)
            edges.append(end)
            if abs(offset)>1e-8 and not int(style.n(75+i)):
                sign=1 if offset>0 else -1
                begin=add_scaled(q,norm,style.n(42,.625)*size*sign)
                beyond=add_scaled(end,norm,style.n(44,1.25)*size*sign)
                doc.path([begin,beyond],m)
        a,b=edges
        value=math.dist(a,b)
        if value<1e-8:
            return
        doc.path([a,b],m)
        arrow(doc,m,a,b,min(head,value*.33),slash)
        arrow(doc,m,b,a,min(head,value*.33),slash)
        line_angle=math.degrees(rad)
        place=add_scaled(mid(a,b),norm,h*.5+gap)
    elif kind in (3,4):
        a,b=p,r.xy(15)
        value=math.dist(a,b)
        doc.path([a,b],m)
        arrow(doc,m,b,a,min(head,value*.4))
        if kind==3:
            arrow(doc,m,a,b,min(head,value*.4))
        prefix='Ø' if kind==3 else 'R'
        norm=direction(a,b)
        place=add_scaled(mid(a,b),(-norm[1],norm[0]),h*.5+gap)
        line_angle=math.degrees(math.atan2(norm[1],norm[0]))
    elif kind in (2,5):
        if kind==5:
            center=r.xy(15)
            ref=p
        else:
            c=r.xy(15)
            u,v=direction(a,b),direction(c,p)
            cross=u[0]*v[1]-u[1]*v[0]
            if abs(cross)<1e-9:
                return
            center=add_scaled(a,u,((c[0]-a[0])*v[1]-(c[1]-a[1])*v[0])/cross)
            ref=r.xy(16)
        radius=math.dist(center,ref)
        if radius<1e-8:
            return
        theta=math.atan2(ref[1]-center[1],ref[0]-center[0])
        if kind==5:
            angle=math.atan2(a[1]-center[1],a[0]-center[0])
            end=math.atan2(b[1]-center[1],b[0]-center[0])
            if (theta-angle)%math.tau > (end-angle)%math.tau:
                angle,end=end,angle
            sweep=(end-angle)%math.tau
        else:
            directions=[math.atan2(vector[1],vector[0]) for vector in (u,v)]
            rays=sorted((radians-theta)%math.tau for radians in directions+[v+math.pi for v in directions])
            angle=theta+rays[-1]-math.tau
            sweep=rays[0]+math.tau-rays[-1]
        curve=circle(center,radius,angle,sweep,m)
        doc.path(curve,m)
        arrow(doc,m,curve[0],curve[1],min(head,radius*.35))
        arrow(doc,m,curve[-1],curve[-2],min(head,radius*.35))
        half=angle+sweep/2
        place=add_scaled(center,(math.cos(half),math.sin(half)),radius+gap+h*.5)
        value=math.degrees(sweep)
        suffix='°'
    elif kind==6:
        is_x=bool(int(r.n(70)) & 64)
        value=abs(a[0]-p[0]) if is_x else abs(a[1]-p[1])
        edge=(a[0],b[1]) if is_x else (b[0],a[1])
        doc.path([a,edge,b],m)
        place=b
    else:
        doc.warn('Часть размеров DXF не поддерживается.', 'Some DXF dimensions are unsupported.')
        return
    if r.get(1)==' ' or not h:
        return
    if kind not in (2,5):
        value=r.n(42,value) if r.n(42,-1)>=0 else value
        value*=abs(style.n(144,1.))
    places=max(0,min(8,int(style.n(271,2))))
    label=f'{value:.{places}f}'
    if places and (int(style.n(78,8)) & 8):
        label=label.rstrip('0').rstrip('.')
    if style.n(278)==44:
        label=label.replace('.',',')
    label=(style.get(3) or '<>').replace('<>',prefix+label+suffix)
    label=(r.get(1) or '<>').replace('<>',label)
    label=dxf_plain_text(label.replace(r'\X','\n'))
    if explicit:
        place=r.xy(11)
    angle=r.n(53,line_angle)
    if 90 < angle%360 <=270:
        angle+=180
    matrix=mul(m,mul(tr(*place),mul(rot(angle),scale(1,-1))))
    for i,line in enumerate(label.splitlines()):
        doc.text(line,h,matrix,'middle',baseline=h/2+i*h*1.35)
    doc.warn('Размеры без готового блока восстановлены по опорным точкам.',
             'Dimensions without picture blocks were reconstructed from their references.')


def mesh(doc,vertices,flags,entity,m):
    points=[v.xy() for v in vertices if int(v.n(70))&64]
    if flags&64:
        # Face indices are one-based. A negative index hides its following edge.
        seen=set()
        for v in vertices:
            face=[int(v.n(g)) for g in (71,72,73,74) if v.n(g)]
            for a,b in zip(face,face[1:]+face[:1]):
                b=abs(b)
                edge=(min(a,b),max(a,b))
                if a<1 or a>len(points) or b>len(points) or edge in seen:
                    continue
                seen.add(edge)
                doc.path([points[a-1],points[b-1]],m)
    else:
        x,y=int(entity.n(71)),int(entity.n(72))
        if min(x,y)<=0 or x*y!=len(points):
            doc.warn('Неполная сетка DXF пропущена.', 'Incomplete DXF mesh omitted.')
            return
        for row in range(x):
            line=points[row*y:(row+1)*y]
            doc.path(line+line[:1] if flags&32 else line,m)
        for column in range(y):
            line=points[column::y]
            doc.path(line+line[:1] if flags&1 else line,m)


def wide_segment(doc,m,center,width0,width1):
    """Plot variable-width tips, rather than reducing a CAD arrow to its axis."""
    if len(center)<2:
        return
    left,right=[],[]
    for i,p in enumerate(center):
        u=direction(center[max(0,i-1)],center[min(len(center)-1,i+1)])
        norm=(-u[1],u[0])
        radius=(width0+(width1-width0)*i/(len(center)-1))/2
        left.append(add_scaled(p,norm,radius))
        right.append(add_scaled(p,norm,-radius))
    polygon=left+right[::-1]
    if len(center)==2:
        dxf_solid(doc,polygon,m)
    else:
        doc.path(polygon+[polygon[0]],m)


def hatch_loops(doc,r,m):
    """Decode polyline and line/arc/ellipse edge boundaries of a HATCH."""
    loops=[]
    for group,val in r.pairs:
        if group==92:
            loops.append([(group,val)])
        elif loops:
            loops[-1].append((group,val))
    for loop in loops:
        doc.tick(len(loop))
        if int(loop[0][1])&2:
            values=Record('HATCH',loop)
            count=int(values.n(93))
            vertices=[]
            for group,v in loop:
                if group==10 and len(vertices)<count:
                    vertices.append([[num(v),0.],0.])
                elif group==20 and vertices:
                    vertices[-1][0][1]=num(v)
                elif group==42 and vertices:
                    vertices[-1][1]=num(v)
                elif group==97:
                    break
            doc.path(bulge_path(vertices,int(values.n(73,1)),m,doc),m)
        else:
            edges=[]
            for group,val in loop:
                if group==72:
                    edges.append([(group,val)])
                elif group==97:
                    break
                elif edges:
                    edges[-1].append((group,val))
            for pairs in edges:
                edge=Record('HATCH',pairs)
                kind=edge.n(72)
                if kind==1:
                    doc.path([edge.xy(),edge.xy(11)],m)
                elif kind in (2,3):
                    a,b=(edge.n(40),0.) if kind==2 else edge.xy(11)
                    ratio=1 if kind==2 else edge.n(40)
                    first,last=math.radians(edge.n(50)),math.radians(edge.n(51))
                    if edge.n(73,1):
                        sweep=(last-first)%math.tau or math.tau
                    else:
                        sweep=-((first-last)%math.tau or math.tau)
                    doc.path(arc_points(edge.xy(),(a,b),(-b*ratio,a*ratio),first,sweep,m),m)
                elif kind==4:
                    doc.path(dxf_spline(edge,m,doc),m)
    doc.warn('Для штриховок DXF добавлены границы без заливки.', 'DXF hatches were imported as boundaries without fill.')



def read_dxf(data, doc):
    section=''
    header={}
    layers={}
    types={}
    styles={}
    default_style=Record('DIMSTYLE',[])
    blocks={}
    active=None
    model=[]
    for index,r in enumerate(dxf_records(data,doc)):
        if index>=150000:
            doc.fail('Слишком много объектов DXF.', 'Too many DXF objects.')
        doc.tick()
        if r.kind=='SECTION':
            section=r.get(2).upper()
            if section=='HEADER':
                name=None
                for group,v in r.pairs:
                    if group==9:
                        name=v
                    elif name:
                        header[name]=v
                        name=None
        elif r.kind=='ENDSEC':
            section=''
        elif section=='TABLES':
            if r.kind=='LAYER':
                layers[r.get(2)]=r
            elif r.kind=='DIMSTYLE':
                styles[r.get(2).upper()]=r
            elif r.kind=='LTYPE':
                types[r.get(2).upper()]=list(map(num,r.values[49]))
        elif section=='BLOCKS':
            if r.kind=='BLOCK':
                active=[]
                blocks[r.get(2).upper()]=(r.xy(),active)
            elif r.kind=='ENDBLK':
                active=None
            elif active is not None:
                active.append(r)
        elif section=='ENTITIES':
            model.append(r)

    units=int(header.get('$INSUNITS',0))
    k=DXF_UNITS.get(units,1.)
    if not units:
        doc.warn('В DXF не указаны единицы. Приняты миллиметры.', 'DXF units unspecified. Assuming millimetres.')
    elif units not in DXF_UNITS:
        doc.fail('Неизвестные единицы DXF.', 'Unsupported DXF units.')
    lt_scale=abs(num(header.get('$LTSCALE',1)))
    def render(records, transform, chain=(), parent='0', inherited='CONTINUOUS'):
        it=iter(records)
        for r in it:
            doc.tick()
            kind=r.kind
            vertices=[]
            vertex_records=[]
            if kind=='POLYLINE':
                for vertex in it:
                    doc.tick()
                    if vertex.kind!='VERTEX':
                        break
                    vertex_records.append(vertex)
            if kind in ('SEQEND','VERTEX','ENDBLK') or r.n(60) or r.n(67):
                continue
            name=r.get(8,'0')
            if name=='0':
                name=parent
            layer=layers.get(name)
            if name.upper()=='DEFPOINTS' or layer and (layer.n(62,1)<0 or int(layer.n(70)) & 1 or not layer.n(290,1)):
                continue
            enabled=doc.layer(name)
            if not enabled and kind not in ('INSERT','DIMENSION'):
                continue
            lt=r.get(6,'BYLAYER').upper()
            if lt=='BYLAYER':
                lt=layer.get(6,'CONTINUOUS').upper() if layer else 'CONTINUOUS'
            if lt=='BYBLOCK':
                lt=inherited
            m=transform
            if abs(r.n(210))>1e-8 or abs(r.n(220))>1e-8:
                doc.warn('Наклонные объекты DXF показаны в проекции XY.', 'Tilted DXF entities are shown in XY projection.')
            if r.n(230,1)<0 and kind not in ('LINE','ELLIPSE','3DFACE'):
                m=mul(m,scale(-1,1))
            lt_unit=max(.00001,stretch(m)*lt_scale*abs(r.n(48,1)))
            pattern=types.get(lt)
            if pattern is None:
                pattern=[3,-1.5] if any(word in lt for word in ('DASH','HIDDEN','ШТРИХ')) else []
            dash=[max(.1,abs(n)*lt_unit) for n in pattern]
            def path(points):
                doc.path(points,m,pattern=dash)

            if kind=='LINE':
                path([r.xy(),r.xy(11)])
            elif kind in ('ARC','CIRCLE'):
                start=math.radians(r.n(50)) if kind=='ARC' else 0.
                sweep=(math.radians(r.n(51))-start)%math.tau if kind=='ARC' else math.tau
                path(circle(r.xy(),abs(r.n(40)),start,sweep or math.tau,m))
            elif kind=='ELLIPSE':
                a,b=r.xy(11)
                ratio=r.n(40,1.)*(-1 if r.n(230,1)<0 else 1)
                start=r.n(41)
                delta=(r.n(42,math.tau)-start)%math.tau
                path(arc_points(r.xy(),(a,b),(-b*ratio,a*ratio),start,delta or math.tau,m))
            elif kind in ('LWPOLYLINE','POLYLINE'):
                flags=int(r.n(70))
                widths=[]
                if kind=='POLYLINE' and flags&(16|64):
                    mesh(doc,vertex_records,flags,r,m)
                    continue
                if kind=='LWPOLYLINE':
                    vertex=None
                    for group,v in r.pairs:
                        if group==10:
                            if vertex is not None:
                                vertices.append((tuple(vertex[:2]),vertex[2]))
                                widths.append(vertex[3:])
                            vertex=[num(v),0.,0.,0.,0.]
                        elif group in (20,40,41,42) and vertex is not None:
                            vertex[{20:1,42:2,40:3,41:4}[group]]=num(v)
                    if vertex is not None:
                        vertices.append((tuple(vertex[:2]),vertex[2]))
                        widths.append(vertex[3:])
                else:
                    if flags&4 and any(int(v.n(70))&8 for v in vertex_records):
                        vertex_records=[v for v in vertex_records if not int(v.n(70))&16]
                    vertices=[(v.xy(),v.n(42)) for v in vertex_records]
                    widths=[(v.n(40,r.n(40)),v.n(41,r.n(41))) for v in vertex_records]
                if not dash and any(abs(a-b)>1e-8 for a,b in widths):
                    for j in range(len(vertices) if flags&1 else len(vertices)-1):
                        center=bulge_path([vertices[j],vertices[(j+1)%len(vertices)]],False,m,doc)
                        a,b=widths[j]
                        if max(a,b)*stretch(m)>.3:
                            wide_segment(doc,m,center,a,b)
                        else:
                            path(center)
                else:
                    path(bulge_path(vertices,flags&1,m,doc))
            elif kind=='SPLINE':
                path(dxf_spline(r,m,doc))
            elif kind in ('SOLID','TRACE','3DFACE'):
                corners=[r.xy(),r.xy(11),r.xy(12)]
                if 13 in r.values:
                    if kind=='3DFACE':
                        corners.append(r.xy(13))
                    else:
                        corners.insert(2,r.xy(13))
                if kind=='3DFACE':
                    path(corners+[corners[0]])
                else:
                    dxf_solid(doc,corners,m)
            elif kind=='POINT':
                x,y=r.xy()
                path([(x,y),(x+.12/k,y)])
            elif kind=='LEADER':
                points=r.repeat()
                path(points)
                if len(points)>1 and r.n(71,1):
                    style=styles.get(r.get(3).upper(),default_style)
                    size=abs(style.n(41,2.5))*(abs(style.n(40,1.)) or 1.)
                    arrow(doc,m,points[0],points[1],size)
            elif kind=='HATCH':
                hatch_loops(doc,r,m)
            elif kind in ('TEXT','MTEXT','ATTRIB','ATTDEF'):
                if kind in ('TEXT','MTEXT') or not int(r.n(70))&1 and (
                        kind!='ATTDEF' or int(r.n(70))&2):
                    dxf_label(r,m,doc)
            elif kind in ('INSERT','DIMENSION'):
                key=r.get(2).upper()
                if kind=='DIMENSION' and (key not in blocks or not blocks[key][1]):
                    if enabled:
                        dxf_dimension(r,m,doc,styles.get(r.get(3).upper(),default_style))
                    continue
                if key not in blocks:
                    doc.warn('Не найдены отдельные блоки DXF.', 'Some DXF blocks were not found.')
                    continue
                if len(chain)>=16 or key in chain:
                    doc.fail('Обнаружена вложенная ссылка DXF.', 'Recursive DXF block.')
                base,members=blocks[key]
                if kind=='DIMENSION':
                    render(members,m,chain+(key,),name,lt)
                    continue
                x,y=r.xy()
                origin=mul(m,mul(tr(x,y),rot(r.n(50))))
                block=mul(scale(r.n(41,1),r.n(42,1)),tr(-base[0],-base[1]))
                rows=max(1,int(r.n(71,1)))
                cols=max(1,int(r.n(70,1)))
                if rows*cols>10000:
                    doc.fail('Слишком много копий блока DXF.', 'Too many DXF block copies.')
                for row in range(rows):
                    for col in range(cols):
                        doc.tick()
                        arr=mul(origin,tr(col*r.n(44),row*r.n(45)))
                        render(members,mul(arr,block),chain+(key,),name,lt)
            else:
                doc.warn('Некоторые объекты DXF пропущены.', 'Some DXF entities were skipped.')
    render(model,scale(k,-k))


PX = 25.4/96
SVG_FACTORS={'':1.,'px':1.,'pt':96/72,'pc':16.,'mm':1/PX,'cm':10/PX,'in':96.,'q':.25/PX}


def svg_length(value, basis=1., default=0.):
    if value is None:
        return default
    match=re.fullmatch(r'\s*('+NUMBER+r')\s*([a-zA-Z%]*)\s*',str(value))
    if not match:
        raise DrawingError('Invalid SVG length.')
    unit=match[2].lower()
    if unit=='%':
        return num(match[1])*basis/100
    if unit not in SVG_FACTORS:
        raise DrawingError('Unknown SVG unit.')
    return num(match[1])*SVG_FACTORS[unit]


def numbers(value):
    if not value:
        return []
    if len(value)>2_000_000:
        raise DrawingError('Too many SVG coordinates.')
    vals=[]
    i=0
    pattern=re.compile(r'[,\s]*('+NUMBER+r')')
    while i<len(value):
        m=pattern.match(value,i)
        if not m:
            if value[i:].strip(' ,\r\n\t'):
                raise DrawingError('Invalid SVG coordinate.')
            break
        vals.append(num(m[1]))
        i=m.end()
    return vals


def svg_transform(value):
    if not value:
        return I
    if len(value)>4096:
        raise DrawingError('SVG transform too long.')
    m=I
    i=0
    for part in re.finditer(r'([A-Za-z]+)\s*\(([^()]*)\)',value):
        if value[i:part.start()].strip(' ,\r\n\t'):
            raise DrawingError('Invalid SVG transform.')
        i=part.end()
        name=part[1]
        a=numbers(part[2])
        if name=='matrix' and len(a)==6:
            op=tuple(a)
        elif name=='translate' and len(a) in (1,2):
            op=tr(a[0],a[1] if len(a)>1 else 0.)
        elif name=='scale' and len(a) in (1,2):
            op=scale(*a)
        elif name=='rotate' and len(a) in (1,3):
            op=rot(a[0])
            if len(a)>1:
                op=mul(tr(a[1],a[2]),mul(op,tr(-a[1],-a[2])))
        elif name in ('skewX','skewY') and len(a)==1:
            val=math.tan(math.radians(a[0]))
            op=(1.,0.,val,1.,0.,0.) if name=='skewX' else (1.,val,0.,1.,0.,0.)
        else:
            raise DrawingError('Unknown SVG transform.')
        m=mul(m,op)
    if value[i:].strip(' ,\r\n\t'):
        raise DrawingError('Invalid SVG transform.')
    return m


def svg_box(box, width, height, aspect):
    if not box:
        return I
    if len(box)!=4 or min(box[2:])<=0:
        raise DrawingError('Invalid SVG viewBox.')
    x,y,w,h=box
    sx,sy=width/w,height/h
    if 'none' in aspect:
        return mul(scale(sx,sy),tr(-x,-y))
    k=max(sx,sy) if 'slice' in aspect else min(sx,sy)
    fx=0 if 'xMin' in aspect else 1 if 'xMax' in aspect else .5
    fy=0 if 'YMin' in aspect else 1 if 'YMax' in aspect else .5
    return mul(tr((width-k*w)*fx,(height-k*h)*fy),mul(scale(k),tr(-x,-y)))


def tag(element):
    return element.tag.rsplit('}',1)[-1]


def style_map(raw):
    return {k.strip():v.strip() for item in raw.split(';') if ':' in item for k,v in [item.split(':',1)]}


def svg_text_length(value,basis,em):
    """Font-relative units use the current span, not the physical page."""
    relative=re.fullmatch(r'\s*('+NUMBER+r')\s*(em|ex|rem)\s*',str(value),re.I)
    if relative:
        return num(relative[1])*{'em':em,'ex':.5*em,'rem':16.}[relative[2].lower()]
    return svg_length(value,basis)


def svg_text(doc,root,m,style,viewport,clip,child_style,visible):
    if doc.options.get('labels',True) is False:
        return
    runs=[]
    x=y=start=pending_space=0.
    anchor='start'
    size_limit=0
    space_key='{http://www.w3.org/XML/1998/namespace}space'

    def finish():
        nonlocal size_limit,pending_space
        width=x-start
        offset=width/2 if anchor=='middle' else width if anchor=='end' else 0.
        for data,px,py in runs:
            doc.paint_text(data,mul(m,tr(px-offset,py)),clip=clip)
        runs.clear()
        size_limit=0
        pending_space=0.

    def span(item,css,shift=0.,preserve=False,depth=0):
        nonlocal x,y,start,anchor,size_limit
        if depth>40:
            doc.fail('Слишком глубокая вложенность SVG.', 'SVG nesting too deep.')
        doc.tick(4)
        if css.get('display')=='none' or css.get('opacity') in ('0','0.0','0%'):
            return
        em=css.get('font-size',16.)
        if item.get(space_key):
            preserve=item.get(space_key)=='preserve'
        if item.get('x') or item.get('y'):
            finish()
        for key in ('x','y','dx','dy'):
            if not item.get(key):
                continue
            coords=re.split(r'[,\s]+',item.get(key).strip(),maxsplit=1)
            if len(coords)>1:
                doc.warn('Для посимвольных координат SVG используется первая точка строки.',
                         'Per-character SVG positioning uses the first position of a text run.')
            delta=svg_text_length(coords[0],viewport[0 if key.endswith('x') else 1],em)
            if key.endswith('x'):
                x=(x if key=='dx' else 0)+delta
            else:
                y=(y if key=='dy' else 0)+delta
        if not runs:
            start=x
            anchor=css.get('text-anchor','start')
        baseline=css.get('baseline-shift','baseline')
        if baseline in ('super','sub'):
            shift+=em*(.35 if baseline=='super' else -.25)
        elif baseline not in ('baseline','normal','inherit',''):
            shift+=svg_text_length(baseline,em,em)
        vertical=css.get('alignment-baseline',css.get('dominant-baseline'))
        dy={'central':.365,'middle':.25,'hanging':.65,'text-before-edge':.73,
            'text-top':.73,'text-after-edge':-.19,'text-bottom':-.19}.get(vertical,0.)*em

        def append(raw):
            nonlocal x,size_limit,pending_space
            if not raw or not visible(css) or css.get('visibility') in ('hidden','collapse'):
                return
            value=raw.replace('\n',' ').replace('\t',' ') if preserve else re.sub(r'\s+',' ',raw)
            if not preserve and not runs:
                value=value.lstrip()
            if not value:
                return
            core=value.strip(' ')
            left=(len(value)-len(value.lstrip(' ')))*em*.33
            right=(len(value)-len(value.rstrip(' ')))*em*.33
            if preserve:
                x+=left
            else:
                pending_space=max(pending_space,left)
            if not core:
                return
            x+=pending_space
            pending_space=0.
            prepared=doc.prepare_text(core,em*.73,m)
            size_limit+=sum(map(len,prepared[0]))
            if size_limit>MAX_POINTS:
                doc.fail('Слишком много точек в подписи.', 'Too many label points.')
            runs.append((prepared,x,y+dy-shift))
            x+=prepared[2]
            if preserve:
                x+=right
            else:
                pending_space=right
        append(item.text)
        for child in item:
            if tag(child) in ('tspan','a'):
                span(child,child_style(child,css),shift,preserve,depth+1)
            elif tag(child)=='textPath':
                doc.warn('Текст по кривой SVG пропущен.', 'Text following an SVG path was skipped.')
            append(child.tail)
    span(root,style)
    finish()


def svg_rect(x,y,w,h,rx,ry,m):
    if not rx and not ry:
        return [(x,y),(x+w,y),(x+w,y+h),(x,y+h),(x,y)]
    rx=min(rx or ry,w/2)
    ry=min(ry or rx,h/2)
    out=[]
    for i,center in enumerate(((x+w-rx,y+ry),(x+w-rx,y+h-ry),(x+rx,y+h-ry),(x+rx,y+ry))):
        out.extend(arc_points(center,(rx,0.),(0.,ry),(i-1)*math.pi/2,math.pi/2,m))
    return out+[out[0]]


def read_svg(data,doc):
    from fontTools.svgLib.path import parse_path

    if b'\0' in data or re.search(br'<!ENTITY|<!DOCTYPE[^>]*\[',data,re.I):
        doc.fail('SVG с внутренними сущностями не поддерживается.', 'SVG entities are not supported.')
    # Decode as UTF-8 before parsing, to avoid alternative encodings bypassing
    # the DTD checks. No external resources, CSS URLs or scripts are executed.
    text=data.decode('utf-8-sig')
    if text.count('<')>100000:
        doc.fail('Слишком много объектов SVG.', 'Too many SVG objects.')
    root=ET.fromstring(re.sub(r'<!DOCTYPE[^>]*>','',text,flags=re.I))
    if tag(root)!='svg':
        doc.fail('Выберите документ SVG.', 'Select an SVG document.')
    box=numbers(root.get('viewBox',''))
    if box and (len(box)!=4 or min(box[2:])<=0):
        raise DrawingError('Invalid SVG viewBox.')
    bw,bh=box[2:] if box else (300.,150.)
    size_style=style_map(root.get('style',''))
    width_raw=size_style.get('width',root.get('width'))
    height_raw=size_style.get('height',root.get('height'))
    width=svg_length(width_raw,bw,bw)
    height=svg_length(height_raw,bh,bh)
    if box and width_raw and not height_raw:
        height=width*bh/bw
    if box and height_raw and not width_raw:
        width=height*bw/bh
    doc.viewport(width*PX,height*PX)
    base=mul(scale(PX),svg_box(box,width,height,root.get('preserveAspectRatio','')))
    ids={}
    rules={}
    for el in root.iter():
        doc.tick()
        if el.get('id'):
            ids[el.get('id')]=el
        if tag(el)=='style' and el.text:
            if len(el.text)>100000:
                raise DrawingError('SVG style too large.')
            for selectors,raw in re.findall(r'([^{}]+)\{([^{}]*)\}',el.text):
                for selector in selectors.split(','):
                    key=selector.strip()
                    if re.fullmatch(r'[.#]?[\w-]+',key):
                        rules[key]=style_map(raw)
    inherited_keys={'stroke','fill','stroke-dasharray','stroke-dashoffset','visibility',
                    'font-size','text-anchor','stroke-width','fill-opacity','stroke-opacity','dominant-baseline',
                    'marker','marker-start','marker-mid','marker-end'}
    inkscape='{http://www.inkscape.org/namespaces/inkscape}'
    def element_style(el,parent):
        doc.tick(len(el.get('style',''))//8+len(el.get('transform',''))//8)
        style={k:v for k,v in parent.items() if k in inherited_keys}
        style.update((k,v) for k,v in el.attrib.items() if k in inherited_keys or
                     k in ('display','opacity','clip-path','baseline-shift','alignment-baseline'))
        style.update(rules.get(tag(el),{}))
        for name in el.get('class','').split():
            style.update(rules.get('.'+name,{}))
        if el.get('id'):
            style.update(rules.get('#'+el.get('id'),{}))
        style.update(style_map(el.get('style','')))
        em=parent.get('font-size',16.)
        size=style.get('font-size',em)
        if isinstance(size,str):
            try:
                size=svg_text_length(size,em,em)
            except DrawingError:
                size=em
                doc.warn('Для части текста SVG применён размер родительской строки.',
                         'Some SVG text used its parent font size.')
        style['font-size']=size
        return style

    # A white plot background must not become a black frame.
    ignore={'none','transparent','white','#fff','#ffffff','rgb(255,255,255)','rgb(100%,100%,100%)'}
    def has_stroke(css):
        return css.get('stroke','none').lower().replace(' ','') not in ignore and css.get('stroke-opacity')!='0'
    def visible(css):
        return has_stroke(css) or css.get('fill','black').lower().replace(' ','') not in ignore and css.get('fill-opacity')!='0'

    def walk(el,m,parent,layer,viewport,clip=None,depth=0,chain=(),reference=False):
        if depth>40 or len(chain)>15:
            doc.fail('Слишком глубокая вложенность SVG.', 'SVG nesting too deep.')
        doc.tick(4)
        kind=tag(el)
        if kind in ('defs','title','desc','style','metadata','clipPath','mask','pattern','marker',
                    'linearGradient','radialGradient','font','filter') or kind=='symbol' and not reference:
            return
        if kind in ('script','foreignObject','image','iframe','video','audio','object'):
            doc.warn('Пропущены встроенные изображения или активные элементы SVG.',
                     'Embedded images or active SVG content were skipped.')
            return
        style=element_style(el,parent)
        if style.get('display')=='none' or style.get('visibility') in ('hidden','collapse') or style.get('opacity') in ('0','0.0','0%'):
            return
        m=mul(m,svg_transform(el.get('transform')))
        dx,dy=viewport
        def length(name,basis=dx,default=0.):
            return svg_length(el.get(name),basis,default)
        def xy(suffix=''):
            return length('x'+suffix),length('y'+suffix,dy)

        if el.get(inkscape+'groupmode')=='layer' or el.get(inkscape+'label'):
            layer=el.get(inkscape+'label') or el.get('id') or layer
        elif kind=='g' and depth==1 and el.get('id') and not layer:
            layer=el.get('id')
        if layer:
            doc.layer(layer)
        clipping=style.get('clip-path','')
        match=re.fullmatch(r'url\(\s*#([^\s)]+)\s*\)',clipping)
        if match and match[1] in ids:
            shape=ids[match[1]]
            if len(shape)==1 and tag(shape[0])=='rect' and shape.get('clipPathUnits')!='objectBoundingBox':
                item=shape[0]
                x=svg_length(item.get('x'),dx)
                y=svg_length(item.get('y'),dy)
                w=svg_length(item.get('width'),dx)
                h=svg_length(item.get('height'),dy)
                local=mul(m,mul(svg_transform(shape.get('transform')),svg_transform(item.get('transform'))))
                clip=intersection(clip,bounds([at(local,p) for p in svg_rect(x,y,w,h,0,0,I)]))
            else:
                doc.warn('Сложные маски SVG не применены.', 'Complex SVG clipping masks were omitted.')
        if kind=='use':
            link=el.get('href') or el.get('{http://www.w3.org/1999/xlink}href','')
            if not link.startswith('#') or link[1:] not in ids:
                doc.warn('Внешняя ссылка SVG не загружена.', 'External SVG references were not loaded.')
                return
            if link in chain:
                doc.fail('Зацикленная ссылка SVG.', 'Cyclic SVG reference.')
            target=ids[link[1:]]
            matrix=mul(m,tr(*xy()))
            if tag(target)=='symbol':
                bounds_list=numbers(target.get('viewBox',''))
                w,h=length('width',dx,dx),length('height',dy,dy)
                matrix=mul(matrix,svg_box(bounds_list,w,h,target.get('preserveAspectRatio','')))
                if bounds_list:
                    viewport=tuple(bounds_list[2:])
            walk(target,matrix,style,layer,viewport,clip,depth+1,chain+(link,),True)
            return
        if kind in ('svg','g','a','symbol','switch'):
            if kind=='svg' and el is not root:
                w,h=length('width',dx,dx),length('height',dy,dy)
                rect=numbers(el.get('viewBox',''))
                m=mul(m,tr(*xy()))
                clip=intersection(clip,bounds([at(m,p) for p in svg_rect(0.,0.,w,h,0,0,I)]))
                m=mul(m,svg_box(rect,w,h,el.get('preserveAspectRatio','')))
                viewport=tuple(rect[2:]) if rect else (w,h)
            for child in el:
                walk(child,m,style,layer,viewport,clip,depth+1,chain)
            return
        if not doc.layer(layer or '0'):
            return
        if kind=='text':
            svg_text(doc,el,m,style,viewport,clip,element_style,visible)
            return
        stroke=has_stroke(style)
        paint=visible(style)
        has_markers=any(k.startswith('marker') and v!='none' for k,v in style.items())
        if not paint and not has_markers:
            return
        dash=[]
        offset=0.
        if stroke and style.get('stroke-dasharray','none')!='none':
            dash=[svg_length(v,dx)*stretch(m) for v in re.split(r'[\s,]+',style['stroke-dasharray']) if v]
            if not any(dash):
                dash=[]
            offset=svg_length(style.get('stroke-dashoffset'),dx)*stretch(m)
        def place_markers(line,indices):
            if not has_markers or len(line)<2:
                return
            for idx in indices:
                doc.tick()
                position='start' if idx==0 else 'end' if idx==len(line)-1 else 'mid'
                value=style.get('marker-'+position,style.get('marker',''))
                key=re.fullmatch(r'''url\(\s*['"]?#([^\s)'"]+)['"]?\s*\)''',value)
                if not key:
                    continue
                mark=ids.get(key[1])
                if mark is None or tag(mark)!='marker':
                    doc.warn('Не найдена стрелка SVG.', 'An SVG marker definition was missing.')
                    continue
                if value in chain:
                    doc.fail('Зацикленная стрелка SVG.', 'Cyclic SVG marker.')
                w=svg_length(mark.get('markerWidth'),dx,3.)
                h=svg_length(mark.get('markerHeight'),dy,3.)
                if min(w,h)<=0:
                    continue
                marker_view=numbers(mark.get('viewBox',''))
                fitted=svg_box(marker_view,w,h,mark.get('preserveAspectRatio',''))
                vw,vh=marker_view[2:] if marker_view else (w,h)
                rx,ry=mark.get('refX'),mark.get('refY')
                if rx in ('left','center','right'):
                    rx=(marker_view[0] if marker_view else 0)+vw*('left','center','right').index(rx)/2
                if ry in ('top','center','bottom'):
                    ry=(marker_view[1] if marker_view else 0)+vh*('top','center','bottom').index(ry)/2
                rx,ry=svg_length(rx,vw),svg_length(ry,vh)
                ref=at(fitted,(rx,ry))
                orient=mark.get('orient','0').strip()
                if orient in ('auto','auto-start-reverse'):
                    if position=='start':
                        vec=direction(line[0],line[1])
                    elif position=='end':
                        vec=direction(line[-2],line[-1])
                    else:
                        u=direction(line[idx-1],line[idx])
                        v=direction(line[idx],line[idx+1])
                        vec=(u[0]+v[0],u[1]+v[1])
                    angle=math.degrees(math.atan2(vec[1],vec[0]))
                    if position=='start' and orient=='auto-start-reverse':
                        angle+=180
                else:
                    angle=0.
                    for unit,factor in (('grad',.9),('rad',180/math.pi),('turn',360),('deg',1),('',1)):
                        if orient.endswith(unit):
                            angle=num(orient.removesuffix(unit))*factor
                            break
                size=svg_length(style.get('stroke-width'),dx,1.) if mark.get('markerUnits')!='userSpaceOnUse' else 1.
                pose=mul(tr(*line[idx]),mul(rot(angle),scale(size)))
                transform=mul(m,mul(pose,mul(tr(-ref[0],-ref[1]),fitted)))
                ms=element_style(mark,{})
                for child in mark:
                    walk(child,transform,ms,layer,(vw,vh),clip,depth+1,chain+(value,),True)
        if kind=='path':
            d=el.get('d','')
            if len(d)>2_000_000:
                raise DrawingError('SVG path too long.')
            doc.tick(len(d)//8)
            pen=Paths(doc,m,has_markers)
            parse_path(d,pen)
            for j,line in enumerate(pen.lines):
                if paint:
                    doc.path(line,pattern=dash,offset=offset,clip=clip)
                if has_markers:
                    # Tangents belong to the untransformed path. Undo the current
                    # affine map before placing markers on reflected or skewed paths.
                    a,b,c,d_,e,f=m
                    det=a*d_-b*c
                    if abs(det)>1e-12:
                        local=[((d_*(x-e)-c*(y-f))/det,(a*(y-f)-b*(x-e))/det) for x,y in line]
                        place_markers(local,pen.markers[j])
            return
        if kind=='line':
            points=[xy('1'),xy('2')]
        elif kind in ('polyline','polygon'):
            coords=numbers(el.get('points',''))
            if len(coords)%2:
                raise DrawingError('Incomplete SVG point.')
            points=list(zip(coords[::2],coords[1::2]))
            if points and kind=='polygon':
                points.append(points[0])
        elif kind in ('circle','ellipse'):
            r=length('r',math.hypot(dx,dy)/math.sqrt(2))
            a,b=length('rx',dx,r),length('ry',dy,r)
            if min(a,b)<=0:
                return
            points=arc_points((length('cx'),length('cy',dy)),(a,0.),(0.,b),0.,math.tau,m)
        elif kind=='rect':
            w,h=length('width'),length('height',dy)
            if min(w,h)<=0:
                return
            points=svg_rect(*xy(),w,h,length('rx'),length('ry',dy),m)
        else:
            doc.warn('Некоторые элементы SVG не поддерживаются.', 'Some SVG elements were skipped.')
            return
        if paint:
            doc.path(points,m,pattern=dash,offset=offset,clip=clip)
        if has_markers and kind in ('polyline','polygon','line'):
            place_markers(points,range(len(points)))
    walk(root,base,{},None,(bw,bh) if box else (width,height))


def read_pdf(data,doc,number):
    from pypdf import PdfReader, apply_configuration
    from pypdf.generic import ContentStream

    if not data.lstrip().startswith(b'%PDF-'):
        doc.fail('Неверный файл PDF.', 'Invalid PDF file.')
    with apply_configuration(
        maximum_declared_stream_length=MAX_BYTES,
        array_based_stream_maximum_output_length=MAX_BYTES,
        zlib_maximum_output_length=MAX_BYTES,
        lzw_maximum_output_length=MAX_BYTES,
        run_length_maximum_output_length=MAX_BYTES,
        xform_maximum_invocations_per_extraction=1000,
        page_tree_maximum_entries=2000, page_tree_maximum_depth=40,
        jbig2dec_binary=None,
    ):
        reader=PdfReader(io.BytesIO(data),strict=False,root_object_recovery_limit=1000)
        if reader.is_encrypted:
            doc.fail('Сохраните PDF без пароля.', 'Save the PDF without a password.')
        doc.pages=len(reader.pages)
        if not 1<=number<=doc.pages:
            doc.fail('Нет такой страницы PDF.', 'PDF page not found.')
        page=reader.pages[number-1]
        box=page.cropbox
        l,b,r,t=map(num,(box.left,box.bottom,box.right,box.top))
        unit=25.4/72*num(page.get('/UserUnit',1))
        angle=int(page.rotation)%360
        if angle not in (0,90,180,270):
            doc.fail('Неподдерживаемый поворот PDF.', 'Unsupported PDF page rotation.')
        view={0:(1,0,0,-1,-l,t),90:(0,1,1,0,-b,-l),
              180:(-1,0,0,1,r,-b),270:(0,-1,-1,0,t,r)}[angle]
        base=mul(scale(unit),view)
        width,height=(t-b,r-l) if angle%180 else (r-l,t-b)
        doc.viewport(width*unit,height*unit)
        if doc.options.get('metadata'):
            return
        consumed=0
        has_text=False
        def walk(stream,resources,matrix,clip=None,ancestors=(),inherited=None):
            nonlocal consumed,has_text
            if stream is None:
                return
            if len(ancestors)>16:
                doc.fail('Слишком много вложений PDF.', 'Too many nested PDF forms.')
            if not isinstance(stream,ContentStream):
                stream=ContentStream(stream,reader)
            raw=stream.get_data()
            consumed+=len(raw)
            if consumed>MAX_BYTES or sum(raw.count(c) for c in (b' ',b'\r',b'\n',b'\t',b'[',b']'))>1_300_000:
                doc.fail('Слишком сложная страница PDF.', 'PDF page too complex.')
            doc.tick(len(raw)//30)
            pen=Paths(doc,matrix)
            stack=[]
            dash,offset,white,stroke_white=inherited or ((),0.,False,False)
            clipping=False
            for values,op in stream.operations:
                doc.tick(4)
                if op==b'q':
                    stack.append((pen.m,dash,offset,clip,white,stroke_white))
                    if len(stack)>256:
                        raise DrawingError('PDF state nesting limit.')
                elif op==b'Q' and stack:
                    pen.m,dash,offset,clip,white,stroke_white=stack.pop()
                elif op==b'cm':
                    pen.m=mul(pen.m,tuple(map(num,values)))
                elif op==b'd':
                    dash=[abs(num(v)) for v in values[0]]
                    if not any(dash):
                        dash=[]
                    offset=num(values[1])
                elif op in (b'g', b'rg', b'k', b'G', b'RG', b'K'):
                    is_white=all(num(v)<=.001 for v in values) if op.lower()==b'k' else all(num(v)>=.999 for v in values)
                    if op.isupper():
                        stroke_white=is_white
                    else:
                        white=is_white
                elif op in (b'sc',b'scn'):
                    white=False
                elif op in (b'SC',b'SCN'):
                    stroke_white=False
                elif op==b'm':
                    pen.moveTo(tuple(map(num,values)))
                elif op==b'l':
                    pen.lineTo(tuple(map(num,values)))
                elif op==b'c':
                    x,y,u,v,a,z=map(num,values)
                    pen.curveTo((x,y),(u,v),(a,z))
                elif op==b'v':
                    x,y,a,z=map(num,values)
                    line=pen.lines[-1]
                    n=len(line)
                    cubic(line,line[-1],line[-1],at(pen.m,(x,y)),at(pen.m,(a,z)))
                    doc.tick(len(line)-n)
                elif op==b'y':
                    x,y,a,z=map(num,values)
                    pen.curveTo((x,y),(a,z),(a,z))
                elif op==b'h':
                    pen.closePath()
                elif op==b're':
                    x,y,w,h=map(num,values)
                    pen.moveTo((x,y))
                    for p in ((x+w,y),(x+w,y+h),(x,y+h)):
                        pen.lineTo(p)
                    pen.closePath()
                elif op in (b'W',b'W*'):
                    clipping=True
                elif op in (b'S',b's',b'f',b'f*',b'F',b'B',b'b',b'B*',b'b*',b'n'):
                    if op in (b's',b'b',b'b*'):
                        pen.closePath()
                    filled=op not in (b'S',b's',b'n')
                    stroked=op not in (b'f',b'F',b'f*',b'n')
                    if (filled and not white) or (stroked and not stroke_white):
                        factor=stretch(pen.m)
                        pattern=[v*factor for v in dash] if stroked else []
                        for line in pen.lines:
                            if filled and not stroked and len(line)>1 and line[0]!=line[-1]:
                                line.append(line[0])
                            doc.path(line,pattern=pattern,offset=offset*factor,clip=clip)
                    if clipping and pen.lines:
                        rect=bounds([p for line in pen.lines for p in line])
                        clip=intersection(clip,rect)
                        if len(pen.lines)!=1 or len(pen.lines[0])!=5:
                            doc.warn('Сложная обрезка PDF ограничена прямоугольником.',
                                     'A complex PDF clip was reduced to its bounding rectangle.')
                    pen.lines=[];clipping=False
                elif op==b'Do':
                    objects=resources.get('/XObject') if resources else None
                    if not objects or values[0] not in objects.get_object():
                        continue
                    obj=objects.get_object()[values[0]].get_object()
                    if obj.get('/Subtype')=='/Form':
                        if id(obj) in ancestors:
                            doc.fail('Зацикленный объект PDF.', 'Cyclic PDF form.')
                        form=mul(pen.m,tuple(map(num,obj.get('/Matrix',I))))
                        region=clip
                        if '/BBox' in obj:
                            x,y,a,z=map(num,obj['/BBox'])
                            region=intersection(region,bounds([at(form,p) for p in ((x,y),(x,z),(a,y),(a,z))]))
                        inner=obj['/Resources'] if '/Resources' in obj else resources
                        walk(obj,inner,form,region,ancestors+(id(obj),),(dash,offset,white,stroke_white))
                    elif obj.get('/Subtype')=='/Image':
                        doc.warn('Растровые изображения PDF пропущены.', 'Raster images in the PDF were skipped.')
                elif op==b'INLINE IMAGE':
                    doc.warn('Растровые изображения PDF пропущены.', 'Raster images in the PDF were skipped.')
                elif op in (b'Tj',b'TJ',b"'",b'"'):
                    has_text=True
        walk(page.get_contents(),page['/Resources'] if '/Resources' in page else {},base)
        if has_text and doc.options.get('labels',True):
            mode=[0]
            buffered=[]
            def before(op,values,cm,tm):
                if op==b'Tr':
                    mode[-1]=int(values[0])
                elif op==b'q':
                    mode.append(mode[-1])
                elif op==b'Q' and len(mode)>1:
                    mode.pop()

            def visitor(text,cm,tm,font,size):
                if mode[-1] in (3,7) or not text.strip():
                    return
                doc.tick(len(text)*4)
                m=mul(base,mul(tuple(map(num,cm)),tuple(map(num,tm))))
                size=abs(num(size))
                for i,label in enumerate(text.splitlines()):
                    if label.strip():
                        buffered.append((label,size*.73,mul(m,mul(tr(0,-i*size*1.2),scale(1,-1)))))
            try:
                page.extract_text(visitor_text=visitor,visitor_operand_before=before)
            except DrawingError:
                raise
            except Exception:
                doc.warn('Часть подписей PDF не прочитана.', 'Some PDF labels could not be decoded.')
            for label,h,m in buffered:
                doc.text(label,h,m)


def radius_center(start, end, radius, clockwise):
    x,y=start
    dx,dy=end[0]-x,end[1]-y
    length=math.hypot(dx,dy)
    if not length or length>abs(radius)*2+1e-6:
        raise DrawingError('Invalid arc radius.')
    k=math.sqrt(max(0.,radius*radius-length*length/4))/length
    if clockwise != (radius<0):
        k=-k
    return x+dx/2-dy*k,y+dy/2+dx*k


def gcode_convention(content,doc):
    """Resolve the file convention, independently of any connected machine."""
    style=doc.options.get('gcode_mode','auto')
    if style not in ('auto','arctic','z','standard'):
        doc.fail('Проверьте режим чтения G-code.', 'Check the G-code import mode.')
    # Only a complete leading comment identifies an Arctic job. A reference to
    # the generator later in a toolpath must not mirror it or reverse its Z.
    marker=False
    for line in content[:2048].splitlines():
        line=line.strip()
        if not line or line=='%':
            continue
        if line in ('; --- Generated by Pero Arctic ---','; Generated by Pero Arctic'):
            marker=True
            break
        if not line.startswith(';') and not (line.startswith('(') and line.endswith(')')):
            break
    arctic=style=='arctic' or (style=='auto' and marker)
    up,down=(doc.options.get(key) for key in ('z_up','z_down'))
    if style=='z' or up is not None or down is not None:
        if style not in ('arctic','z'):
            doc.fail('Для указания Z выберите режим Arctic или два уровня Z.',
                     'Use --gcode-mode arctic or z to specify both pen levels.')
        if not all(type(v) in (float,int) and -10000<=v<=10000 for v in (up,down)) or abs(down-up)<.001:
            doc.fail('Укажите два разных уровня Z в мм от -10000 до 10000. Минимальный ход 0,001 мм.',
                     'Set two distinct Z levels in mm from -10000 to 10000, at least 0.001 mm apart.')
    y_down=doc.options.get('y_down')
    if y_down is not None and type(y_down) is not bool:
        doc.fail('Проверьте направление оси Y.', 'Check the Y axis direction.')
    return arctic,up,down,arctic if y_down is None else y_down


def read_gcode(data,doc):
    """Geometry interpreter only. Never copy input words into an output program."""
    content=data.decode('utf-8-sig',errors='replace')
    arctic,z_up,z_down,y_down=gcode_convention(content,doc)
    manual=z_down is not None
    matrix=scale(1.,1. if y_down else -1.)
    factor=1.
    absolute=True
    center_absolute=False
    pos=[0.,0.,0.]
    zero=[0.,0.,0.]
    mode=0
    pen=False if manual or arctic else None
    current=[]
    def flush():
        doc.path(current,matrix)
        current.clear()
    doc.warn('Импортирована только геометрия G-code. Команды устройства не выполняются.',
             'Only G-code geometry is imported. No device commands are executed.')
    if arctic:
        doc.warn('Режим Arctic. Проверьте уровни пера и направление оси Y.',
                 'Arctic mode. Verify the pen levels and the Y axis direction.')
    elif doc.options.get('gcode_mode','auto')=='auto':
        doc.warn('Заголовок Arctic не найден. Для .NC из Arctic выберите режим Arctic и задайте оба уровня Z.',
                 'No Arctic header. For Arctic .NC files choose Arctic and set the Z levels.')
    doc.gcode=dict(mode='arctic' if arctic else 'z' if manual else 'standard',
                   y_down=y_down,advisories=len(doc.warnings))
    words=re.compile(r'([A-Z])\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))')
    for raw in content.splitlines():
        doc.tick()
        if len(raw)>10000:
            raise DrawingError('G-code line too long.')
        line=re.sub(r'\([^()]*\)','',raw.split(';',1)[0].upper()).strip()
        if not line or line=='%':
            continue
        if words.sub('',line).strip():
            continue
        pairs=[(letter,num(value)) for letter,value in words.findall(line)]
        values=dict(pairs)
        gs=[n for code,n in pairs if code=='G']
        ms=[n for code,n in pairs if code=='M']
        if any(g not in (0,1,2,3,4,17,20,21,90,91,90.1,91.1,92,94) for g in gs):
            flush()
            doc.warn('Неизвестные перемещения G-code пропущены.', 'Unsupported G-code movements were skipped.')
            continue
        if any(m in (2,30) for m in ms):
            break
        if any(m not in (3,4,5) for m in ms):
            continue
        for g in gs:
            if g in (0,1,2,3):
                mode=int(g)
            elif g in (20,21):
                factor=25.4 if g==20 else 1.
            elif g in (90,91):
                absolute=g==90
            elif g in (90.1,91.1):
                center_absolute=g==90.1
        if 92 in gs:
            flush()
            for j,axis in enumerate('XYZ'):
                if axis in values:
                    zero[j]=pos[j]-values[axis]*factor
            continue
        if 4 in gs:
            continue
        if ms and not (arctic or manual):
            pen=ms[-1]!=5
            if not pen:
                flush()
        target=pos.copy()
        for j,axis in enumerate('XYZ'):
            if axis in values:
                target[j]=(zero[j] if absolute else pos[j])+values[axis]*factor
        if 'Z' in values:
            z=target[2]-zero[2]  # user-supplied levels are work coordinates in mm
            z_only='X' not in values and 'Y' not in values
            if manual:
                # The sign of the contact direction comes from BOTH levels.
                # In native files a pressure ramp during a stroke can vary Z.
                # A standalone lift must still suppress the next travel move.
                if arctic and current and z_only:
                    pen=False
                elif not (arctic and pen and not z_only):
                    direction=1. if z_down>z_up else -1.
                    tolerance=min(.0005,abs(z_down-z_up)/4)
                    if arctic:
                        # The native motion profile can ease the first contact by
                        # up to 1 mm, always leaving at least 0.1 mm of travel.
                        tolerance+=max(0.,min(1.,abs(z_down-z_up)-.1))
                    pen=direction*(z-z_down)>=-tolerance
            elif arctic:
                # The engine may stop a short lift above the paper instead of
                # returning to Z-up. The first Z-only move after ink is a lift.
                if z_up is None:
                    z_up=z
                if z_only:
                    pen=not current and abs(z-z_up)>.0005
            else:
                if z_up is None:
                    z_up=max(z,0.)
                pen=z<z_up-.0005 and (not ms or ms[-1]!=5)
        start=tuple(pos[:2]);end=tuple(target[:2])
        if mode==0 or pen is False:
            flush()
        elif start!=end or (mode in (2,3) and ('I' in values or 'J' in values)):
            if not current:
                current.append(start)
            if mode==1:
                current.append(end)
            else:
                clockwise=mode==2
                if 'R' in values:
                    center=radius_center(start,end,values['R']*factor,clockwise)
                else:
                    center=tuple(values.get(code,0.)*factor+(zero[j] if center_absolute and code in values else start[j])
                                 for j,code in enumerate('IJ'))
                radius=math.dist(start,center)
                if not radius or abs(radius-math.dist(end,center))>max(.1,.005*radius):
                    raise DrawingError('Invalid G-code arc.')
                first=math.atan2(start[1]-center[1],start[0]-center[0])
                last=math.atan2(end[1]-center[1],end[0]-center[0])
                sweep=(last-first)%math.tau
                if clockwise:
                    sweep-=math.tau
                curve=circle(center,radius,first,sweep or math.tau)
                doc.tick(len(curve));current.extend(curve[1:-1]);current.append(end)
        pos=target
    flush()
    if not doc.strokes:
        doc.fail('Нет штрихов с опущенным пером. Проверьте режим чтения и уровни Z. Для .NC из Arctic выберите Arctic.',
                 'No pen-down strokes. Check the import mode and Z levels. For Arctic .NC files choose Arctic.')


def read(data: bytes, ext: str, page: int=1, **options) -> dict:
    """Parse one vector drawing. Never open a path supplied by a document."""
    doc=Drawing(options)
    if not isinstance(data,(bytes,bytearray)) or not data or len(data)>MAX_BYTES:
        doc.fail('Выберите непустой чертёж до 16 МБ.', 'Select a non-empty drawing up to 16 MB.')
    if type(page) is not int or page<1:
        doc.fail('Некорректная страница.', 'Invalid page number.')
    suffix=str(ext).strip().lower().lstrip('.')
    if suffix!='pdf' and page!=1:
        doc.fail('В этом чертеже одна страница.', 'This drawing contains only one page.')
    try:
        if suffix=='dxf':
            read_dxf(data,doc)
        elif suffix=='svg':
            read_svg(data,doc)
        elif suffix=='pdf':
            read_pdf(data,doc,page)
        elif suffix in ('gcode','nc','ngc','tap'):
            read_gcode(data,doc)
        else:
            doc.fail('Выберите DXF, SVG, PDF или G-code.', 'Choose DXF, SVG, PDF or G-code.')
        if options.get('metadata') and doc.page:
            return dict(width=doc.page[2],height=doc.page[3],pages=doc.pages,strokes=[],
                        layers=list(doc.layers),warnings=doc.warnings)
        return doc.finish()
    except DrawingError as exc:
        if not doc.en and str(exc) in ERRORS_RU:
            raise DrawingError(ERRORS_RU[str(exc)]) from exc
        raise
    except Exception as exc:
        raise DrawingError(doc.msg('Повреждённый или неподдерживаемый чертёж.',
                                   'Invalid or unsupported drawing.')) from exc

