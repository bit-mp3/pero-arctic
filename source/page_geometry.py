"""Clockwise page rotation, shared by preview and machine coordinates."""

NOTEBOOK_FOLD_MARGIN_MM = 8.0


def text_reference_anchor(lines, margin_left, fallback_y, page_width, is_double_page):
    """Place the text origin without losing the alignment of the first line."""
    first = next((line for line in lines if line.get('stroke_end', 0) > line.get('stroke_start', 0)), None)
    if first is None:
        return {'x': margin_left, 'y': fallback_y}

    x = float(first['x_start'])
    if first.get('alignment') in ('center', 'right'):
        x = (page_width / 2 + NOTEBOOK_FOLD_MARGIN_MM
             if is_double_page and first.get('col') == 1 else margin_left)
    return {'x': x, 'y': float(first['y'])}


def rotate_page(strokes, width, height, angle):
    if angle not in (0, 90, 180, 270):
        raise ValueError("Поворот должен быть 0, 90, 180 или 270 градусов")
    if angle == 0:
        return strokes, width, height
    def point(x, y):
        if angle == 90: return [height-y, x]
        if angle == 180: return [width-x, height-y]
        return [y, width-x]
    result = [[point(x,y) for x,y in stroke] for stroke in strokes]
    return result, (height if angle in (90,270) else width), (width if angle in (90,270) else height)
