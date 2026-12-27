"""Check Arctic's Rust glyph rendering against the existing Python path."""

from pathlib import Path
from random import Random
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'source'))

from font_engine import FontEngine
from rust_trajectory import glyph_transform


def main():
    assert glyph_transform() is not None, 'Build the Rust library with the glyph entry point first'
    source = Path(__file__).resolve().parents[1] / 'source'
    engine = FontEngine(str(source / 'fonts'), str(source / 'fonts' / '__no_user_fonts__'))
    text = 'Подъём вязкости — 30° и x². $y=\\frac{2}{3}$\nАрифметика $\\sqrt{3x+1}$ 🙂\n'
    rng = Random(413)
    for index in range(24):
        font = next(iter(engine.fonts)) if index % 2 else 'font_01'
        humanize = {
            'waviness': (0, .8, 3.2)[index % 3],
            'slant_degrees': rng.uniform(-45, 45),
            'jitter_rot': rng.uniform(0, 3),
            'jitter_size': rng.random(),
            'jitter_x': rng.random(),
            'jitter_y': rng.random(),
        }
        realism = {
            'layout_seed': index,
            'variant_cycle': index,
            'natural_typos': False,
            'line_curve_up_mm': 1.2,
            'paragraph_styles': [{'align': 'center'}, {'align': 'right'}],
        }
        if index % 4 == 0:
            realism.update(_guide_step=7, _guide_origin=7)
        if index % 4 == 1:
            realism.update(compact_lines=True, compact_gap_mm=.8)
        inputs = (text * 2, font, 5, 8, 210, 297, 12, 14, 12, 14, index % 2 == 0,
                  [], humanize, realism)
        with patch('rust_trajectory.glyph_transform', return_value=None):
            expected = engine.layout_text_pages(*inputs, return_lines=True)
        actual = engine.layout_text_pages(*inputs, return_lines=True)
        assert actual == expected, (index, font, humanize, realism)
    print('PASS 24 exact Python/Rust comparisons with formulas, Unicode, jitter, alignment, grid and compact lines')


if __name__ == '__main__':
    main()
