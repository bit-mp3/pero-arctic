"""Verify that unresolved text glyphs keep their preview but block print output."""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from test_native_print import SOURCE, configure_backend, load_backend, request


async def main(data):
    backend = load_backend()
    configure_backend(backend, data, SOURCE, self_test=True)
    app = backend.make_app()
    stroke = [[[0, 0], [3, 10]]]
    drawing = {"width": 10, "strokes": stroke}
    empty = {"width": 10, "strokes": [[]]}
    font = {
        "id": "test_glyph_coverage",
        "name": "Проверка символов",
        "glyphs": {"A": drawing, "?": drawing, "Z": empty, "X_v2": drawing,
                   "Y": {**empty, "variants": [drawing]}},
    }

    async def save_font():
        return (await request(app, '/api/fonts/save', font))['font_id']

    font_id = await save_font()

    async def compile_text(content, **settings):
        return await request(app, '/api/compile-document', {
            'text': {'content': content, 'font_id': font_id, 'size': 5, 'line_spacing': 8},
            **settings,
        })

    preview = await compile_text('A ⌘ZZ⌘\t🙂 А')
    assert preview['stats']['missing_glyphs'] == {
        'font_id': font_id, 'font_name': font['name'], 'characters': ['⌘', 'Z', '🙂', 'А'],
    }, preview['stats']
    assert preview['editor_strokes']
    assert not preview['gcode_full'] and 'prepared_compile_id' not in preview

    ready = await compile_text('A X\u200bY\uFE0F?\n')
    assert 'missing_glyphs' not in ready['stats']
    assert len(ready['lines'][0]['glyph_ranges']) == 4
    assert len(ready['editor_strokes']) == 4
    assert ready['gcode_full'] and ready['prepared_compile_id']

    pages = {'page': {'height': 16, 'margin_top': 2, 'margin_bottom': 2}}
    first = await compile_text('A\n⌘', **pages)
    second = await compile_text('A\n⌘', active_page_idx=1, **pages)
    assert first['total_pages'] == 2
    assert 'missing_glyphs' not in first['stats'] and first['gcode_full']
    assert second['stats']['missing_glyphs']['characters'] == ['⌘']
    assert not second['gcode_full']

    formula = await compile_text('A $x+2$')
    assert 'missing_glyphs' not in formula['stats']
    assert formula['gcode_full']

    font['glyphs']['⌘'] = drawing
    assert await save_font() == font_id
    fixed = await compile_text('A\n⌘', active_page_idx=1, **pages)
    assert 'missing_glyphs' not in fixed['stats'] and fixed['gcode_full']
    print('PASS: missing and empty glyphs, drawn variants, Unicode, page isolation, formulas and saved corrections')


if __name__ == '__main__':
    with TemporaryDirectory(prefix='arctic-glyphs-') as tmp:
        asyncio.run(main(Path(tmp)))
