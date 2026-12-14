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

def bridge(previous,current):
    a,b=previous;c,d=current[1],current[0]
    # The two handle points specify tangent direction and curvature.
    return [[round((1-t)**3*a[j]+3*(1-t)**2*t*b[j]+3*(1-t)*t*t*c[j]+t**3*d[j],3) for j in (0,1)] for t in [i/16 for i in range(17)]]
