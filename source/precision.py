"""Sheet-local corrections in mm. Never send serial commands from this module."""
import math


def number(value, lower, upper):
    if isinstance(value, bool):
        raise ValueError('Проверьте значения калибровки.')
    try:value = float(value)
    except (ValueError,TypeError,OverflowError) as exc:
        raise ValueError('Проверьте значения калибровки.') from exc
    if not math.isfinite(value) or not lower <= value <= upper:
        raise ValueError('Проверьте значения калибровки.')
    return value


def measure(points, cols, rows, pitch):
    pitch = number(pitch, 1, 50)
    cols, rows = (number(v, 2, 500) for v in (cols, rows))
    if not cols.is_integer() or not rows.is_integer() or min(cols, rows) * pitch < 20:
        raise ValueError('Выберите целое число клеток на участке от 20 мм по каждой оси.')
    if len(points) != 5:
        raise ValueError('Отметьте все пять точек.')
    a, b, c, d, e = [[number(x, -5000, 5000), number(y, -5000, 5000)] for x, y in points]
    u = [(b[i]-a[i]+d[i]-c[i]) / (2*cols*pitch) for i in range(2)]
    v = [(c[i]-a[i]+d[i]-b[i]) / (2*rows*pitch) for i in range(2)]
    sx, sy = math.hypot(*u), math.hypot(*v)
    if min(sx, sy) < .95 or max(sx, sy) > 1.05:
        raise ValueError('Шаг отличается более чем на 5%. Проверьте число клеток и повторите замер.')
    angle = math.degrees(math.atan2(u[1], u[0]))
    if abs(angle) > 10 or abs(math.degrees(math.atan2(-v[0], v[1]))-angle) > 1:
        raise ValueError('Проверьте направления X и Y, порядок углов и перекос бумаги.')
    center = [(a[i]+b[i]+c[i]+d[i])/4 for i in range(2)]
    error = math.dist(center, e)
    skew = math.dist([(a[i]+d[i])/2 for i in range(2)], [(b[i]+c[i])/2 for i in range(2)])
    if max(error, skew) > min(.6, pitch*.2):
        raise ValueError('Центр или углы не совпадают. Выровняйте бумагу и повторите замер.')
    return dict(matrix=u+v, angle=angle, pitch=pitch, dx=sx*pitch, dy=sy*pitch,
                error=error, corner_error=skew, rows=rows, cols=cols)


def transform(strokes, matrix):
    a,b,c,d = matrix
    return [[[round(a*x+c*y,6), round(b*x+d*y,6)] for x,y in st] for st in strokes]


def surface(body):
    up, down = [number(body[k], -100, 100) for k in ('up','down')]
    values = body['values']
    if not isinstance(values, list) or len(values) != 6 or abs(up-down) < .1:
        raise ValueError('Проверьте шесть значений Z и подъём пера.')
    values = [number(z,min(up,down),max(up,down)) for z in values]
    if any(abs(z-down)>1.00001 or abs(z-up)<.09999 for z in values):
        raise ValueError('Допустима поправка до 1 мм в сторону подъёма. Оставьте минимум 0,1 мм хода.')
    continuous = body.get('continuous', False)
    if not isinstance(continuous, bool):
        raise ValueError('Проверьте режим следования изгибу листа.')
    return dict(values=values, up=up, down=down, continuous=continuous,
                width=number(body['width'],20,1200), height=number(body['height'],20,1200))


def depth_function(profile, size, origin, up, down):
    if not profile:
        return None
    if any(abs(x-profile[k])>.0001 for x,k in zip((*size,up,down),('width','height','up','down'))):
        raise ValueError('Изменился формат листа или положение пера. Обновите карту высот.')
    vals = profile['values']
    def depth(x, y):
        u = max(0., min(2., 2*(x+origin[0])/size[0]))
        v = max(0., min(1., (y+origin[1])/size[1]))
        column = min(1, int(u))
        f = u-column
        left = vals[column*2]*(1-v)+vals[column*2+1]*v
        right = vals[column*2+2]*(1-v)+vals[column*2+3]*v
        return left*(1-f)+right*f
    return depth


def follow_surface(strokes, size, origin, depth):
    """Split at grid boundaries, then bound interpolation error to half a Z tick.

    On each half of the paper a bilinear height function restricted to a line
    is quadratic. Its greatest deviation from a chord is at the midpoint.
    """
    w, h = size
    ox, oy = origin
    planes = ((-ox, w*.5-ox, w-ox), (-oy, h-oy))
    result = []
    added = 0

    def refine(a, b, za, zb, level=0):
        nonlocal added
        m = [(a[0]+b[0])*.5, (a[1]+b[1])*.5]
        zm = depth(*m)
        if abs(zm-(za+zb)*.5) <= .005 or level >= 6:
            out.append(b)
            return
        added += 1
        refine(a, m, za, zm, level+1)
        refine(m, b, zm, zb, level+1)

    for path in strokes:
        out = path[:1]
        for a,b in zip(path,path[1:]):
            dx,dy = b[0]-a[0], b[1]-a[1]
            cuts = []
            for i, delta in enumerate((dx,dy)):
                if delta:
                    for bound in planes[i]:
                        t = (bound-a[i])/delta
                        if 1e-9 < t < 1-1e-9:
                            cuts.append(t)
            # The entire permitted depth interval is at most 1 mm.
            if not cuts and abs(dx*dy) <= .005*w*h:
                out.append(b)
                continue
            start = a
            prev = 0.
            for t in sorted(cuts):
                if t-prev < 1e-9:
                    continue
                end = [a[0]+dx*t, a[1]+dy*t]
                refine(start, end, depth(*start), depth(*end))
                added += 1
                prev, start = t, end
            refine(start, b, depth(*start), depth(*b))
            if added > 1_000_000:
                raise ValueError('Слишком много точек для карты высот. Разделите рисунок.')
        result.append(out)
    return result


def apply_calibration(strokes, calibration, size, origin, up, down, physical=False):
    grid = calibration.grid
    if grid:
        matrix = grid['matrix']
    else:
        r = math.radians(calibration.angle)
        matrix = [math.cos(r), math.sin(r), -math.sin(r), math.cos(r)]
    depth = depth_function(calibration.surface, size, origin, up, down)
    if physical:
        a,b,c,d = matrix
        det = a*d-b*c
        depths = [depth((x*d-y*c)/det,(y*a-x*b)/det) for st in strokes if st
                  for x,y in st[:1]] if depth else None
        return strokes, depths, matrix
    if depth and calibration.surface.get('continuous') and len(set(calibration.surface['values']))>1:
        strokes = follow_surface(strokes, size, origin, depth)
    depths = [depth(*st[0]) for st in strokes if st] if depth else None
    return transform(strokes, matrix), depths, matrix
