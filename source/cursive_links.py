import math

def valid_point(value):
    return (
        isinstance(value, (list, tuple)) and len(value) == 2
        and all(isinstance(n, (int, float)) and math.isfinite(n) and abs(n) <= 1000 for n in value)
    )


def anchor(glyph, key, convert):
    if glyph.get('connections_disabled'):
        return None
    value = glyph.get(key)
    if isinstance(value, dict):
        point = value.get('point')
        handle = value.get('handle', point)
        if valid_point(point) and valid_point(handle):
            return convert(point), convert(handle)
    point = glyph.get('in_point' if key == 'join_in' else 'out_point')
    if valid_point(point):
        handle = [point[0] + (-2 if key == 'join_in' else 2), point[1]]
        if valid_point(handle):
            return convert(point), convert(handle)
    return None

# The sampling grid never changes. Keep the original operation order when
# preparing Bernstein weights so each rounded pen coordinate remains exact.
_WEIGHTS=tuple(((1-t)**3,3*(1-t)**2*t,3*(1-t)*t*t,t**3) for t in (i/16 for i in range(17)))


def bridge(previous,current):
    (ax,ay),(bx,by)=previous
    (dx,dy),(cx,cy)=current
    return [[round(a*ax+b*bx+c*cx+d*dx,3),round(a*ay+b*by+c*cy+d*dy,3)]
            for a,b,c,d in _WEIGHTS]
