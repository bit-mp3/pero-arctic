"""Materialize only the requested sheets of a large text layout.

Pagination still visits every character, in order, and consumes the same RNG.
A placement occupies one slot per pen stroke, so ranges, carets and paragraph
checkpoints are valid before the first page is drawn. Nothing here stores
commands, machine positions or device state.
"""
from collections import OrderedDict
import marshal

from cursive_links import bridge
from handwriting_effects import placed_point, stroke
from rust_trajectory import GlyphStrokes, glyph_transform


class Placement:
    __slots__ = ('shift', 'bend')

    def transform(self, paths):
        # Apply alignment after rounding glyph coordinates, just like
        # advance_line. Rounding a shifted origin would change pen positions.
        dx = getattr(self, 'shift', None)
        bend = getattr(self, 'bend', None)
        if dx is not None:
            for path in paths:
                for p in path:
                    p[0] = round(p[0] + dx, 3)
        if bend is not None:
            for path in paths:
                for p in path:
                    p[1] = round(p[1] + bend(p[0]), 3)
        return paths


class Letter(Placement):
    __slots__ = ('template', 'geometry')

    def __init__(self, template, geometry):
        self.template = template
        self.geometry = geometry

    def draw(self, native):
        if isinstance(self.template, GlyphStrokes):
            return self.template.apply(native, self.geometry)
        g = self.geometry
        return [stroke(path, lambda p: placed_point(p, g), g.cap_height, bool(g.amplitude))
                for path in self.template if path]


class Connection(Placement):
    __slots__ = ('start', 'end')

    def __init__(self, start, end):
        self.start = start
        self.end = end

    @staticmethod
    def handles(anchor):
        points, geometry = anchor
        return placed_point(points[0], geometry), placed_point(points[1], geometry)

    def draw(self):
        return bridge(self.handles(self.start), self.handles(self.end))


def draw_paths(paths):
    """Expand a sheet or a whole row without changing its stroke indices."""
    native = glyph_transform()
    result = []
    previous = None
    for item in paths:
        if isinstance(item, Letter):
            if item is not previous:
                result.extend(item.transform(item.draw(native)))
        elif isinstance(item, Connection):
            result.extend(item.transform([item.draw()]))
        else:
            result.append(item)
        previous = item
    return result


class _Packed:
    """A fully drawn sheet (e.g. measured for compaction), exact floats.

    Keep only private, in-process numeric lists here. No file or request
    bytes ever enter the decoder. A partial checkpoint can still slice it.
    """
    __slots__ = ('data',)

    def __init__(self, paths):
        self.data = marshal.dumps(paths, 2)

    def __getitem__(self, index):
        return marshal.loads(self.data)[index]


class InkPages:
    """A single layout and a small, point-budgeted LRU of expanded pages."""
    MAX_HOT_POINTS = 245_000
    MAX_HOT_PAGES = 4
    MAX_BYTES = 112 * 1024 * 1024

    def __init__(self, pages):
        self.raw = pages
        self.hot = OrderedDict()
        self.hot_points = 0
        self.cost = 0
        for index, paths in enumerate(pages):
            if isinstance(paths, _Packed):
                self.cost += len(paths.data)
                continue
            # Justification, pen finishes and annotations can still require
            # actual coordinates before the page is requested.
            concrete = sum(len(path) for path in paths if not isinstance(path, Placement))
            # Mixed documents can contain a few simple letters in an otherwise
            # fully justified page. Bound the raw point count in that case too.
            if concrete > 2500 or len(paths) > 25000:
                packed = _Packed(draw_paths(paths))
                pages[index] = packed
                self.cost += len(packed.data)
            else:
                self.cost += len(paths) * 328 + concrete * 128

    def __len__(self):
        return len(self.raw)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self)))]
        if index < 0:
            index += len(self)
            if index < 0:
                raise IndexError(index)
        if index in self.hot:
            self.hot.move_to_end(index)
            return self.hot[index][0]
        paths = self.raw[index]
        if isinstance(paths, _Packed):
            result = marshal.loads(paths.data)
        else:
            result = draw_paths(paths)
        size = sum(map(len, result))
        if size <= self.MAX_HOT_POINTS:
            self.hot[index] = result, size
            self.hot_points += size
            while self.hot_points > self.MAX_HOT_POINTS or len(self.hot) > self.MAX_HOT_PAGES:
                _, (_, count) = self.hot.popitem(last=False)
                self.hot_points -= count
        return result
