"""Windows FFI for the isolated Rust build. No Python fallback is used."""
from array import array
import ctypes as c
from functools import lru_cache
from itertools import accumulate, chain
import math
from pathlib import Path
import sys

PREPARED, OPTIMIZE, Y_ORIGIN, FIRST_LETTER, SKEW = (1 << index for index in range(5))


class Settings(c.Structure):
    _fields_ = [
        (name, c.c_double)
        for name in ('feed_rate', 'travel_speed', 'pen_up_z', 'pen_down_z',
                     'pen_speed', 'tool_on_delay_ms', 'tool_off_delay_ms')
    ]


class Geometry(c.Structure):
    _fields_ = [('flags', c.c_uint32), ('rotation', c.c_uint32)] + [
        (name, c.c_double)
        for name in ('width', 'height', 'initial_y', 'origin_x', 'final_y', 'skew_cos', 'skew_sin')
    ]


class JobView(c.Structure):
    _fields_ = [
        ('points', c.c_void_p), ('point_count', c.c_size_t),
        ('ends', c.c_void_p), ('stroke_count', c.c_size_t),
        ('gcode', c.c_void_p), ('gcode_len', c.c_size_t),
        ('source_points', c.c_size_t), ('ink_strokes', c.c_size_t), ('total_lines', c.c_size_t),
        ('draw_length_mm', c.c_double), ('travel_length_mm', c.c_double),
        ('estimated_sec', c.c_double), ('minutes', c.c_uint64), ('seconds', c.c_uint64),
    ]


class GlyphTransform(c.Structure):
    _fields_ = [
        (name, c.c_double)
        for name in ('pen_x', 'pen_y', 'jitter_x', 'jitter_y', 'scale_x', 'scale_y',
                     'slant', 'amplitude', 'phase', 'cap_height', 'cosine', 'sine')
    ] + [('rotate', c.c_uint32), ('on_baseline', c.c_uint32)]


class GlyphStrokes:
    """Keep the input geometry and scratch buffer local to one text layout."""

    def __init__(self, strokes, cap_height, densify):
        from handwriting_effects import stroke

        dense = [stroke(points, lambda point: point, cap_height, densify)
                 for points in strokes if points]
        self.ends = tuple(accumulate(map(len, dense)))
        self.points = array('d', (coordinate for path in dense for point in path for coordinate in point[:2]))
        self.output = array('d', [0.0]) * len(self.points)

    def apply(self, transform, geometry):
        if not self.points:
            return []
        transform(self.points.buffer_info()[0], self.output.buffer_info()[0], len(self.output) // 2, c.byref(geometry))
        points = iter(self.output)
        pairs = list(map(list, zip(points, points)))
        return [pairs[start:end] for start, end in zip(chain((0,), self.ends), self.ends)]


@lru_cache(maxsize=1)
def glyph_transform():
    transform = getattr(native(), 'pero_transform_glyph', None)
    if transform is not None:
        transform.argtypes = [c.c_void_p, c.c_void_p, c.c_size_t, c.POINTER(GlyphTransform)]
        transform.restype = None
    return transform


@lru_cache(maxsize=1)
def native():
    dll = Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'pero_trajectory.dll'
    lib = c.CDLL(str(dll))
    lib.pero_calculate.argtypes = [
        c.c_void_p, c.c_size_t, c.c_void_p, c.c_size_t, c.c_void_p, c.c_size_t,
        c.POINTER(Settings), c.POINTER(Geometry),
    ]
    lib.pero_calculate.restype = c.c_void_p
    lib.pero_view.argtypes = [c.c_void_p, c.POINTER(JobView)]
    lib.pero_view.restype = None
    lib.pero_free.argtypes = [c.c_void_p]
    lib.pero_free.restype = None
    return lib


def calculate(strokes, engine, feed_rate, travel_speed, pen_up_z, pen_down_z, *,
              prepared=False, optimize=False, rotation=0, width=0, height=0,
              initial_y=None, first_letter=None, skew=0, line_ranges=()):
    speeds = (feed_rate, travel_speed, pen_up_z, pen_down_z, engine.pen_speed,
              engine.tool_on_delay_ms, engine.tool_off_delay_ms)
    if not all(math.isfinite(value) for value in speeds) or min(feed_rate, travel_speed) <= 0:
        raise ValueError('Проверьте скорости печати и параметры пера.')
    if rotation not in (0, 90, 180, 270):
        raise ValueError('Поворот должен быть 0, 90, 180 или 270 градусов')
    flags = (
        PREPARED * prepared | OPTIMIZE * optimize | Y_ORIGIN * (initial_y is not None)
        | FIRST_LETTER * (first_letter is not None) | SKEW * bool(skew)
    )
    origin_x, final_y = first_letter or (0., 0.)
    angle = math.radians(skew)
    geometry = Geometry(flags, rotation, width, height, initial_y or 0.,
                        origin_x, final_y, math.cos(angle), math.sin(angle))

    ends = array('Q', accumulate(map(len, strokes)))
    points = array('d', chain.from_iterable(chain.from_iterable(strokes)))
    ranges = array('Q', chain.from_iterable(line_ranges))
    point_count = ends[-1] if ends else 0
    if len(points) != point_count * 2:
        raise ValueError('Некорректные координаты штриха.')
    lib = native()
    # A zero-length array still needs an aligned, non-null pointer in Rust.
    empty = c.c_uint64(0)
    address = lambda data: data.buffer_info()[0] or c.addressof(empty)
    job = lib.pero_calculate(
        address(points), point_count, address(ends), len(ends),
        address(ranges), len(ranges) // 2, Settings(*speeds), geometry,
    )
    if not job:
        raise ValueError('Rust не смог рассчитать траекторию. Проверьте параметры листа.')
    try:
        view = JobView()
        lib.pero_view(job, c.byref(view))
        flat = array('d')
        flat.frombytes(c.string_at(view.points, view.point_count * 16))
        output_ends = array('Q')
        output_ends.frombytes(c.string_at(view.ends, view.stroke_count * 8))
        coords = iter(flat)
        pairs = list(map(list, zip(coords, coords)))
        result = [pairs[start:end] for start, end in zip(chain((0,), output_ends), output_ends)]
        gcode = c.string_at(view.gcode, view.gcode_len).decode('ascii').split('\n')
        stats = {
            'source_points': view.source_points,
            'prepared_points': view.point_count,
            'path_tolerance_mm': .02,
            'stroke_count': view.ink_strokes,
            'total_lines': view.total_lines,
            'draw_length_mm': view.draw_length_mm,
            'travel_length_mm': view.travel_length_mm,
            'estimated_sec': view.estimated_sec,
            'estimated_str': f'{view.minutes} мин {view.seconds:02d} сек',
        }
        return result, gcode, stats
    finally:
        lib.pero_free(job)
