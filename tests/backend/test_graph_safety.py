"""Regression tests for the mathematical expression language and plot limits."""
import _app_paths  # Make source modules available to standalone runs.

import json
import math
import unittest
from unittest.mock import patch

from graph_engine import graph_engine


class GraphSafetyTests(unittest.TestCase):
    def test_numeric_language(self):
        examples = {
            "2x + 3sin(pi/2)": 7,
            "2(x+1)(x-1)": 6,
            "2ln(e) + log(8, 2)": 5,
            "1e-3*x + 2E+2": 200.002,
            "exp(-x^2)": math.exp(-4),
            "2**3^2": 512,
            "sqrt(abs(-x))": math.sqrt(2),
            "ceil(1.2) + floor(1.2) + 7%3 + 5//2": 6,
            "asin(0) + acos(1) + atan(0) + tan(0)": 0,
            "sinh(0) + cosh(0) + tanh(0) + cos(pi)": 0,
        }
        for expression, expected in examples.items():
            with self.subTest(expression=expression):
                result = graph_engine._eval_func(graph_engine._prepare_expr(expression), 2)
                self.assertAlmostEqual(result, expected)

    def test_rejects_non_math_syntax(self):
        for expr in (None, {}, "", "True", "(x, 1)[0]", "x if x > 0 else -x",
                     "x.real", "x < 2", "sin", "log()", "sqrt(x, 2)",
                     "cos(x=x)", "sum([x])", "sin(x", "x +", "x # note"):
            with self.subTest(expression=expr):
                result = graph_engine.render_graph(expr)
                self.assertFalse(result["success"])
                self.assertTrue(result["error"])

    def test_limits_and_non_finite_numbers(self):
        for expr in ("x" * 10000, "sin(" * 65 + "x" + ")" * 65,
                     "+".join(["x"] * 150), "1e999", "1/(1e300 * 1e300)",
                     "10^10000000", "1/0", "sqrt(-1)", "(-2)^0.5"):
            with self.subTest(expression=expr[:32]):
                self.assertFalse(graph_engine.render_graph(expr)["success"])
        for params in ({"x_min": math.nan}, {"x_max": math.inf}, {"y_max": math.nan},
                       {"width_mm": math.inf}, {"height_mm": -1}, {"x_mm": 10**500},
                       {"samples": 1.5}, {"samples": 0}, {"samples": 10**9}):
            with self.subTest(params=params):
                self.assertFalse(graph_engine.render_graph("x", **params)["success"])

    def test_discontinuities_and_valid_segments(self):
        result = graph_engine.render_graph("1/x", x_min=-2, x_max=2, y_min=-4, y_max=4,
                                          show_axes=False, show_labels=False)
        self.assertTrue(result["success"])
        self.assertEqual(len(result["strokes"]), 2)
        self.assertLess(result["strokes"][0][-1][0], result["strokes"][1][0][0])
        json.dumps(result, allow_nan=False)
        result = graph_engine.render_graph("sqrt(x)", x_min=-2, x_max=2)
        self.assertTrue(result["success"])
        json.dumps(result, allow_nan=False)
        # A half-unit tick added to a large Y coordinate may round back to itself.
        result = graph_engine.render_graph("1e16 + x/2")
        self.assertTrue(result["success"])
        json.dumps(result, allow_nan=False)

    def test_parses_once_per_plot(self):
        import ast
        with patch("graph_engine.ast.parse", wraps=ast.parse) as parse:
            result = graph_engine.render_graph("cos(2x) + 3", samples=1200)
        self.assertTrue(result["success"])
        self.assertEqual(parse.call_count, 1)


if __name__ == "__main__":
    unittest.main()
