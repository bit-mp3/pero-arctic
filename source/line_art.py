"""Extract drawing centerlines from a lightly textured or scanned background."""

import io
import math

import cv2
import numpy as np
from PIL import Image, ImageOps


_NEIGHBOR_BITS = np.array([[128, 1, 2], [64, 0, 4], [32, 16, 8]], dtype=np.float32)
_ADJACENT = ((-1, 0), (0, -1), (1, 0), (0, 1), (-1, -1), (1, -1), (1, 1), (-1, 1))
_LOCAL_KERNEL = np.ones((3, 3), dtype=np.uint8)


def _thinning_tables():
    p2, p3, p4, p5, p6, p7, p8, p9 = (
        ((np.arange(256) >> bit) & 1).astype(bool) for bit in range(8)
    )
    # Guo–Hall thinning. Each subiteration removes only simple boundary pixels.
    transitions = sum(term.astype(np.uint8) for term in (
        ~p2 & (p3 | p4), ~p4 & (p5 | p6), ~p6 & (p7 | p8), ~p8 & (p9 | p2),
    ))
    pair_count = np.minimum(
        sum(term.astype(np.uint8) for term in (p9 | p2, p3 | p4, p5 | p6, p7 | p8)),
        sum(term.astype(np.uint8) for term in (p2 | p3, p4 | p5, p6 | p7, p8 | p9)),
    )
    removable = (transitions == 1) & (pair_count >= 2) & (pair_count <= 3)
    return (
        removable & ~((p6 | p7 | ~p9) & p8),
        removable & ~((p2 | p3 | ~p5) & p4),
    )


_THINNING_TABLES = _thinning_tables()


def _ink_density(gray):
    # Estimate nearby paper color without smoothing the actual ink pixels.
    window = min(81, max(9, (round(min(gray.shape) * .04) | 1)))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (window, window))
    paper = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel)
    # A broad solid fill may be wider than the local window.
    np.maximum(paper, int(np.quantile(gray, .8) * .72), out=paper)
    return cv2.subtract(paper, gray)


def _paper_mask(density):
    # Preserve faint isolated marks, while separating the halos of nearby dark strokes.
    peak = cv2.dilate(density, _LOCAL_KERNEL)
    return density >= 17 + peak * .32


def _thin(mask):
    skeleton = mask.astype(np.uint8)
    while True:
        changed = False
        for table in _THINNING_TABLES:
            bits = cv2.filter2D(skeleton, -1, _NEIGHBOR_BITS, borderType=cv2.BORDER_CONSTANT)
            drop = table[bits] & (skeleton != 0)
            if drop.any():
                skeleton[drop] = 0
                changed = True
        if not changed:
            return skeleton != 0


def _centerline_paths(mask):
    skeleton = _thin(mask)
    nodes = {(int(x), int(y)): [] for y, x in np.argwhere(skeleton)}
    for (x, y), neighbors in nodes.items():
        for dx, dy in _ADJACENT:
            other = (x + dx, y + dy)
            if other in nodes and not (dx and dy and ((x + dx, y) in nodes or (x, y + dy) in nodes)):
                neighbors.append(other)

    # Walk every edge exactly once. At a fork, continue in the straightest direction.
    intersections = {point for point, neighbors in nodes.items() if len(neighbors) > 2}
    starts = [point for point, neighbors in nodes.items() if len(neighbors) & 1]
    dots = [point for point, neighbors in nodes.items() if not neighbors]
    paths = []
    for start in (*starts, *nodes):
        while nodes[start]:
            path = [start]
            current = start
            while nodes[current]:
                neighbors = nodes[current]
                if len(neighbors) > 1 and len(path) > 1:
                    previous = path[-2]
                    dx, dy = current[0] - previous[0], current[1] - previous[1]
                    following = max(neighbors, key=lambda p: (
                        (dx * (p[0] - current[0]) + dy * (p[1] - current[1])) /
                        math.hypot(p[0] - current[0], p[1] - current[1])
                    ))
                else:
                    following = neighbors[0]
                neighbors.remove(following)
                nodes[following].remove(current)
                path.append(following)
                current = following
            paths.append(path)
    return paths, intersections, dots


def _refine(path, intersections):
    """Reduce pixel stair-steps while retaining corners and exact junctions."""
    points = np.asarray(path, dtype=np.float32)
    if len(path) > 2:
        before = points[1:-1] - points[:-2]
        after = points[2:] - points[1:-1]
        # Use a wider view to tell stair-steps apart from deliberate right angles.
        turn = (before * after).sum(axis=1) > 0
        if len(path) > 4:
            wide_before = points[2:-2] - points[:-4]
            wide_after = points[4:] - points[2:-2]
            turn[1:-1] |= (wide_before * wide_after).sum(axis=1) >= 2
        if intersections:
            turn &= np.fromiter((point not in intersections for point in path[1:-1]), dtype=bool)
        points[1:-1] += (after - before) * (turn * .23)[:, None]
    return points


def _simplify_segment(points, epsilon):
    if np.array_equal(points[0], points[-1]):
        # Splitting a loop preserves the start/end, even when it meets another stroke.
        middle = len(points) // 2
        first = _simplify_segment(points[:middle + 1], epsilon)
        last = _simplify_segment(points[middle:], epsilon)
        return np.concatenate((first, last[1:]))
    return cv2.approxPolyDP(points, epsilon, False).reshape(-1, 2)


def _plot_paths(mask, x, y, width, height):
    paths, intersections, dots = _centerline_paths(mask)
    scale_x, scale_y = width / mask.shape[1], height / mask.shape[0]
    epsilon = min(.3, .075 / max(scale_x, scale_y))
    strokes = []
    for path in paths:
        refined = _refine(path, intersections)
        # Retain each interior junction as a shared endpoint, even after simplification.
        stops = [0, *(i for i, p in enumerate(path[1:-1], 1) if p in intersections), len(path) - 1]
        pieces = [_simplify_segment(refined[first:last + 1], epsilon)
                  for first, last in zip(stops, stops[1:])]
        points = np.concatenate([pieces[0], *(piece[1:] for piece in pieces[1:])])
        strokes.append([[round(x + (px + .5) * scale_x, 3), round(y + (py + .5) * scale_y, 3)]
                        for px, py in points.tolist()])

    # A tiny mark is represented as a short centered line, so the plotter puts ink down.
    for px, py in dots:
        center_x, center_y = x + (px + .5) * scale_x, y + (py + .5) * scale_y
        radius = min(.065, scale_x * .4)
        strokes.append([[round(center_x - radius, 3), round(center_y, 3)],
                        [round(center_x + radius, 3), round(center_y, 3)]])
    return strokes


def _fill_dark_patches(density, x, y, width, height):
    """Keep the weight of solid accents such as pupils and bold letters."""
    scale_x, scale_y = width / density.shape[1], height / density.shape[0]
    dark = (density >= 120).astype(np.uint8)
    depth = cv2.distanceTransform(dark, cv2.DIST_L2, 5)
    radius = max(2.2, .6 / min(scale_x, scale_y))
    interior = cv2.dilate((depth >= radius).astype(np.uint8), _LOCAL_KERNEL) & dark
    stride = max(1, round(.45 / scale_y))
    lines = []
    for py in (np.flatnonzero(interior[::stride].any(axis=1)) * stride).tolist():
        row = interior[py]
        boundaries = np.flatnonzero(np.diff(row, prepend=0, append=0)).tolist()
        center_y = round(y + (py + .5) * scale_y, 3)
        for left, right in zip(boundaries[::2], boundaries[1::2]):
            if right - left > 1:
                lines.append([[round(x + (left + .5) * scale_x, 3), center_y],
                              [round(x + (right - .5) * scale_x, 3), center_y]])
    return lines


def trace_line_art(image_bytes, x, y, width, height, invert=False):
    try:
        with Image.open(io.BytesIO(image_bytes)) as source:
            image = ImageOps.exif_transpose(source).convert('RGBA')
            paper = Image.new('RGBA', image.size, 'white' if not invert else 'black')
            gray = Image.alpha_composite(paper, image).convert('L')
    except (OSError, ValueError, Image.DecompressionBombError):
        return []

    if height <= 0:
        height = width * gray.height / gray.width
    if not all(math.isfinite(value) for value in (x, y, width, height)) or width <= 0 or height <= 0:
        return []
    gray.thumbnail((2000, 2000), Image.Resampling.LANCZOS)
    if invert:
        gray = ImageOps.invert(gray)
    density = _ink_density(np.asarray(gray))
    strokes = _plot_paths(_paper_mask(density), x, y, width, height)
    strokes.extend(_fill_dark_patches(density, x, y, width, height))
    # A spatial starting order also keeps travel local on very busy drawings.
    strokes.sort(key=lambda stroke: (min(stroke[0][1], stroke[-1][1]), stroke[0][0]))
    return strokes
