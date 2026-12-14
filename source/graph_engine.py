"""
Mathematical Function Graph Plotter Engine for Pero Arctic
Plots 2D function curves y = f(x) and generates millimeter vector stroke paths
for pen plotters with coordinate axes, tick marks, arrows, and labels.
Handles discontinuities, asymptotes, and generates SVG previews.
"""

import ast
import math
import operator
import re
from typing import Callable, List, Dict, Any, Optional, Tuple


_FUNCTIONS = {name: getattr(math, name) for name in (
    "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh",
    "exp", "log", "sqrt", "floor", "ceil",
)}
_FUNCTIONS.update(ln=math.log, abs=abs)
_CONSTANTS = {"pi": math.pi, "e": math.e}
_OPERATIONS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv,
    ast.Pow: math.pow,
}
_MAX_EXPR_LENGTH = 512
_MAX_SAMPLES = 4096


def _finite(value: float) -> float:
    # Keep every operand, including integer literals and floor/ceil, in float
    # arithmetic. An overflowing intermediate value makes the sample undefined.
    result = float(value)
    if not math.isfinite(result):
        raise ValueError
    return result


def _parse_function(expression: str) -> Callable[[float], Optional[float]]:
    """Bind only the plotter's math grammar. Never execute project code."""
    if (not isinstance(expression, str) or len(expression) > 2 * _MAX_EXPR_LENGTH
            or not re.fullmatch(r"[a-zA-Z0-9 +*/%().,\t-]+", expression)):
        raise ValueError
    tree = ast.parse(expression, mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 256:
        raise ValueError

    def bind(node: ast.AST, depth: int = 0) -> Callable[[float], float]:
        if depth > 32:
            raise ValueError
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            number = _finite(node.value)
            return lambda x: number
        if isinstance(node, ast.Name):
            if node.id == "x":
                return lambda x: x
            if node.id in _CONSTANTS:
                number = _CONSTANTS[node.id]
                return lambda x: number
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            operand = bind(node.operand, depth + 1)
            return operand if isinstance(node.op, ast.UAdd) else lambda x: -operand(x)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPERATIONS:
            op = _OPERATIONS[type(node.op)]
            left = bind(node.left, depth + 1)
            right = bind(node.right, depth + 1)
            return lambda x: _finite(op(left(x), right(x)))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            func = _FUNCTIONS.get(node.func.id)
            if func is not None and len(node.args) == 1:
                arg = bind(node.args[0], depth + 1)
                return lambda x: _finite(func(arg(x)))
            if func is math.log and len(node.args) == 2:
                value = bind(node.args[0], depth + 1)
                base = bind(node.args[1], depth + 1)
                return lambda x: _finite(math.log(value(x), base(x)))
        raise ValueError

    function = bind(tree.body)

    def sample(x: float) -> Optional[float]:
        try:
            return function(_finite(x))
        except (ArithmeticError, ValueError):
            # A singularity splits this curve, it does not invalidate other points.
            return None

    return sample


class GraphEngine:
    def __init__(self):
        self.presets = {
            "sin": {
                "name": "Синусоида",
                "expr": "sin(x)",
                "x_min": -6.28, "x_max": 6.28,
                "y_min": -1.5, "y_max": 1.5
            },
            "parabola": {
                "name": "Парабола",
                "expr": "x^2 - 2",
                "x_min": -3.0, "x_max": 3.0,
                "y_min": -3.0, "y_max": 7.0
            },
            "cubic": {
                "name": "Кубическая парабола",
                "expr": "x^3 - 3*x",
                "x_min": -2.5, "x_max": 2.5,
                "y_min": -3.0, "y_max": 3.0
            },
            "hyperbola": {
                "name": "Гипербола (1/x)",
                "expr": "1/x",
                "x_min": -4.0, "x_max": 4.0,
                "y_min": -4.0, "y_max": 4.0
            },
            "gaussian": {
                "name": "Гауссиана (Нормальное распределение)",
                "expr": "exp(-x^2)",
                "x_min": -3.0, "x_max": 3.0,
                "y_min": -0.2, "y_max": 1.2
            },
            "damped": {
                "name": "Затухающие колебания",
                "expr": "exp(-0.3*x) * cos(3*x)",
                "x_min": 0.0, "x_max": 12.0,
                "y_min": -1.2, "y_max": 1.2
            },
            "abs_poly": {
                "name": "Модуль функции",
                "expr": "abs(x^2 - 4)",
                "x_min": -4.0, "x_max": 4.0,
                "y_min": -1.0, "y_max": 12.0
            },
            "tan": {
                "name": "Тангенсоида",
                "expr": "tan(x)",
                "x_min": -3.5, "x_max": 3.5,
                "y_min": -4.0, "y_max": 4.0
            },
            "log": {
                "name": "Натуральный логарифм",
                "expr": "ln(x)",
                "x_min": 0.1, "x_max": 6.0,
                "y_min": -3.0, "y_max": 2.5
            }
        }

    def _prepare_expr(self, expr_str: str) -> str:
        s = expr_str.strip().replace("^", "**")
        # Allow 2x, 3sin(x), (x+1)(x-1), preserving exponents such as 2e-3.
        s = re.sub(r'(\d)(?![eE][+-]?\d)([a-zA-Z(])', r'\1*\2', s)
        s = re.sub(r'(\))([a-zA-Z0-9(])', r'\1*\2', s)
        return s

    def _eval_func(self, expr_str: str, x: float) -> Optional[float]:
        try:
            return _parse_function(expr_str)(x)
        except (ValueError, SyntaxError, OverflowError, RecursionError):
            return None

    def render_graph(
        self,
        expr: str,
        x_min: float = -5.0,
        x_max: float = 5.0,
        y_min: Optional[float] = None,
        y_max: Optional[float] = None,
        width_mm: float = 60.0,
        height_mm: float = 45.0,
        show_axes: bool = True,
        show_grid: bool = True,
        show_arrows: bool = True,
        show_labels: bool = True,
        samples: int = 240,
        x_mm: float = 0.0,
        y_mm: float = 0.0,
        font_glyphs: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Evaluates mathematical function and compiles vector strokes (axes, ticks, curves).
        Returns coordinates in millimeter paper system (Y pointing downwards).
        """
        if not isinstance(expr, str) or len(expr) > _MAX_EXPR_LENGTH:
            return {"success": False, "error": f"Введите формулу длиной до {_MAX_EXPR_LENGTH} символов"}
        raw_expr = expr.strip()
        if not raw_expr:
            return {"success": False, "error": "Пустое математическое выражение"}

        if type(samples) is not int or not 1 <= samples <= _MAX_SAMPLES:
            return {"success": False, "error": f"Число шагов должно быть от 1 до {_MAX_SAMPLES}"}
        bounds = [x_min, x_max, width_mm, height_mm, x_mm, y_mm]
        bounds.extend(y for y in (y_min, y_max) if y is not None)
        if (not all(type(v) in (int, float) and abs(v) <= 1e12 for v in bounds)
                or width_mm <= 0 or height_mm <= 0):
            return {"success": False, "error": "Проверьте диапазон и размеры графика"}
        try:
            sample = _parse_function(self._prepare_expr(raw_expr))
        except (ValueError, SyntaxError, OverflowError, RecursionError):
            return {"success": False, "error": "Проверьте запись функции. Например, sin(x) или x^2 - 2"}
        if x_max <= x_min:
            x_max = x_min + 1.0

        # Sample points
        xs = []
        ys = []
        step = (x_max - x_min) / samples
        valid_ys = []

        for i in range(samples + 1):
            curr_x = x_min + i * step
            curr_y = sample(curr_x)
            xs.append(curr_x)
            ys.append(curr_y)
            if curr_y is not None:
                valid_ys.append(curr_y)

        if not valid_ys:
            return {"success": False, "error": "Не удалось вычислить значения функции в заданном диапазоне"}

        # Auto-compute Y bounds if not specified
        if y_min is None or y_max is None or y_max <= y_min:
            sorted_ys = sorted(valid_ys)
            # Trim extreme outliers (e.g. near asymptotes)
            p5 = sorted_ys[int(len(sorted_ys) * 0.05)]
            p95 = sorted_ys[int(len(sorted_ys) * 0.95)]
            y_range = max(1.0, p95 - p5)
            calc_ymin = p5 - y_range * 0.15
            calc_ymax = p95 + y_range * 0.15
            if y_min is None: y_min = calc_ymin
            if y_max is None: y_max = calc_ymax
            if y_max <= y_min:
                y_max = y_min + 2.0
        if not math.isfinite(y_max - y_min) or y_max <= y_min:
            return {"success": False, "error": "Укажите диапазон Y для построения графика"}

        # Margin padding for axis arrows and labels inside the allocated bounding box
        pad_l = 4.0 if show_axes else 1.0
        pad_r = 4.0 if show_axes else 1.0
        pad_t = 4.0 if show_axes else 1.0
        pad_b = 4.0 if show_axes else 1.0

        plot_w = max(10.0, width_mm - pad_l - pad_r)
        plot_h = max(10.0, height_mm - pad_t - pad_b)

        # Coordinate transformation from (x, y) to (mm_x, mm_y) where Y goes DOWN
        def to_mm(math_x: float, math_y: float) -> Tuple[float, float]:
            norm_x = (math_x - x_min) / (x_max - x_min)
            norm_y = (math_y - y_min) / (y_max - y_min)
            px = x_mm + pad_l + norm_x * plot_w
            py = y_mm + pad_t + (1.0 - norm_y) * plot_h
            return round(px, 3), round(py, 3)

        strokes: List[List[List[float]]] = []
        total_pts = 0

        # 1. Background Grid / Ticks (subtle hash marks)
        def get_nice_step(data_range: float) -> float:
            target_ticks = 6
            raw_step = data_range / target_ticks
            mag = 10 ** math.floor(math.log10(max(1e-5, raw_step)))
            res = raw_step / mag
            if res < 1.5: step_val = 1.0 * mag
            elif res < 3.5: step_val = 2.0 * mag
            elif res < 7.5: step_val = 5.0 * mag
            else: step_val = 10.0 * mag
            return max(0.01, step_val)

        x_step = get_nice_step(x_max - x_min)
        y_step = get_nice_step(y_max - y_min)

        def ticks(low: float, high: float, increment: float):
            position = math.ceil(low / increment) * increment
            while position <= high:
                if abs(position) > 1e-4:
                    yield position
                # Automatic Y limits may dwarf the increment in float precision.
                following = position + increment
                if following <= position:
                    break
                position = following

        # 2. Coordinate Axes
        axis_x_val = 0.0 if (x_min <= 0 <= x_max) else x_min
        axis_y_val = 0.0 if (y_min <= 0 <= y_max) else y_min

        # X-Axis line
        x_ax_p1 = to_mm(x_min, axis_y_val)
        x_ax_p2 = to_mm(x_max, axis_y_val)
        if show_axes:
            strokes.append([list(x_ax_p1), list(x_ax_p2)])
            # Arrow on X axis
            if show_arrows:
                arr_len = 2.2
                arr_w = 1.2
                strokes.append([
                    [round(x_ax_p2[0] - arr_len, 3), round(x_ax_p2[1] - arr_w, 3)],
                    list(x_ax_p2),
                    [round(x_ax_p2[0] - arr_len, 3), round(x_ax_p2[1] + arr_w, 3)]
                ])

        # Y-Axis line
        y_ax_p1 = to_mm(axis_x_val, y_min)
        y_ax_p2 = to_mm(axis_x_val, y_max)
        if show_axes:
            strokes.append([list(y_ax_p1), list(y_ax_p2)])
            # Arrow on Y axis
            if show_arrows:
                arr_len = 2.2
                arr_w = 1.2
                strokes.append([
                    [round(y_ax_p2[0] - arr_w, 3), round(y_ax_p2[1] + arr_len, 3)],
                    list(y_ax_p2),
                    [round(y_ax_p2[0] + arr_w, 3), round(y_ax_p2[1] + arr_len, 3)]
                ])

        # Tick marks along X
        if show_grid and show_axes:
            tick_sz = 1.2
            # X ticks
            for cur_tx in ticks(x_min, x_max, x_step):
                pt = to_mm(cur_tx, axis_y_val)
                strokes.append([[pt[0], round(pt[1] - tick_sz, 3)], [pt[0], round(pt[1] + tick_sz, 3)]])

            # Y ticks
            for cur_ty in ticks(y_min, y_max, y_step):
                pt = to_mm(axis_x_val, cur_ty)
                strokes.append([[round(pt[0] - tick_sz, 3), pt[1]], [round(pt[0] + tick_sz, 3), pt[1]]])

        # 3. Axis labels ('x', 'y')
        if show_labels:
            # Letter 'x' near end of X-axis
            lx = x_ax_p2[0] + 1.2
            ly = x_ax_p2[1] + 1.5
            strokes.append([[lx, ly - 2.0], [lx + 2.0, ly]])
            strokes.append([[lx + 2.0, ly - 2.0], [lx, ly]])

            # Letter 'y' near end of Y-axis
            rx = y_ax_p2[0] - 3.2
            ry = y_ax_p2[1] - 1.2
            strokes.append([[rx, ry - 2.5], [rx + 1.2, ry - 0.8], [rx + 2.4, ry - 2.5]])
            strokes.append([[rx + 1.2, ry - 0.8], [rx + 0.8, ry + 1.0]])

        # 4. Function curve with discontinuity splitting
        max_jump = (y_max - y_min) * 0.75
        curr_segment: List[List[float]] = []

        for i in range(len(xs)):
            cx = xs[i]
            cy = ys[i]

            if cy is None or cy < (y_min - (y_max - y_min) * 0.5) or cy > (y_max + (y_max - y_min) * 0.5):
                # Out of bounds or undefined -> end current segment
                if len(curr_segment) >= 2:
                    strokes.append(curr_segment)
                curr_segment = []
                continue

            # Check jump from previous point (asymptote detection)
            if curr_segment and i > 0 and ys[i-1] is not None:
                dy = abs(cy - ys[i-1])
                if dy > max_jump:
                    if len(curr_segment) >= 2:
                        strokes.append(curr_segment)
                    curr_segment = []

            # Clamp Y for rendering within viewable range
            clamped_y = max(y_min, min(y_max, cy))
            p = to_mm(cx, clamped_y)
            curr_segment.append(list(p))

        if len(curr_segment) >= 2:
            strokes.append(curr_segment)

        total_pts = sum(len(st) for st in strokes)

        # 5. Generate SVG representation for preview
        svg_w = width_mm + 6.0
        svg_h = height_mm + 6.0
        path_data = []
        for st in strokes:
            if not st: continue
            p0 = st[0]
            cmd = f"M {p0[0] - x_mm + 3.0:.2f} {p0[1] - y_mm + 3.0:.2f}"
            for pt in st[1:]:
                cmd += f" L {pt[0] - x_mm + 3.0:.2f} {pt[1] - y_mm + 3.0:.2f}"
            path_data.append(cmd)

        full_d = " ".join(path_data)
        svg_str = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.2f} {svg_h:.2f}" '
            f'width="{svg_w * 4.2:.1f}" height="{svg_h * 4.2:.1f}">\n'
            f'  <path d="{full_d}" fill="none" stroke="#2563eb" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/>\n'
            f'</svg>'
        )

        return {
            "success": True,
            "strokes": strokes,
            "x": x_mm,
            "y": y_mm,
            "width_mm": round(width_mm, 2),
            "height_mm": round(height_mm, 2),
            "stroke_count": len(strokes),
            "point_count": total_pts,
            "expr": raw_expr,
            "x_min": x_min,
            "x_max": x_max,
            "y_min": round(y_min, 2),
            "y_max": round(y_max, 2),
            "svg": svg_str
        }


graph_engine = GraphEngine()
