"""Deterministic glyph deformation in font coordinates (Y upwards)."""
import math,hashlib

def phase_for(value):
    return int.from_bytes(hashlib.sha256(str(value).encode()).digest()[:4],'big')/2**32*math.tau

def point(x,y,options,phase=0,cap=20):
    slant=math.radians(max(-45,min(45,float(options.get('slant_degrees',0)))))
    amplitude=max(0,float(options.get('waviness',0)))*cap*.012
    return _deform(x, y, math.tan(slant), amplitude, phase, cap)


def _deform(x, y, slant, amplitude, phase, cap):
    nx=x+y*slant
    if amplitude:
        nx+=amplitude*(math.sin(y/cap*17+phase)-math.sin(phase))
        y+=amplitude*.65*(math.sin(x/cap*21+phase*.7)-math.sin(phase*.7))
    return nx,y

def placed_point(pt, g):
    """Apply one frozen placement to a stroke point or cursive handle."""
    ex, ey = _deform(pt[0], pt[1], g.slant, g.amplitude, g.phase, g.cap_height)
    if g.on_baseline:
        # Keep the builder's green baseline at y=0, including on ruled paper.
        ey -= _deform(pt[0], 0, g.slant, g.amplitude, g.phase, g.cap_height)[1]
    px, py = ex*g.scale_x, -ey*g.scale_y
    if g.rotate:
        px, py = px*g.cosine-py*g.sine, px*g.sine+py*g.cosine
    return [round(g.pen_x+px+g.jitter_x, 3), round(g.pen_y+py+g.jitter_y, 3)]


def stroke(points,transform,cap=20,densify=False):
    if not points:return []
    result=[transform(points[0])]
    for a,b in zip(points,points[1:]):
        count=max(1,min(150,math.ceil(math.dist(a,b)/max(1,cap/8)))) if densify else 1
        for i in range(1,count+1):
            t=i/count;result.append(transform([a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t]))
    return result

def glyph(g,options,seed,cap=20):
    if not options or not any(options.get(k,0) for k in ('slant_degrees','waviness','jitter_rot')):return g
    phase=phase_for(seed);angle=math.sin(phase)*float(options.get('jitter_rot',0))*.09
    def transform(p):
        x,y=point(*p,options,phase,cap)
        return [x*math.cos(angle)-y*math.sin(angle),x*math.sin(angle)+y*math.cos(angle)]
    return {**g,'strokes':[stroke(st,transform,cap,bool(options.get('waviness'))) for st in g.get('strokes',[])]}
