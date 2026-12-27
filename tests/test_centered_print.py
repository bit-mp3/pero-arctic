"""Compare the editor's placement with the machine's XY commands."""
import asyncio
from copy import deepcopy
from math import isclose
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from test_native_print import SOURCE, configure_backend, load_backend, request


async def main(data):
    backend = load_backend()
    configure_backend(backend, data, SOURCE, self_test=True)
    app = backend.make_app()
    job = {
        'page': {'width': 202, 'height': 297, 'margin_left': 2, 'margin_right': 2,
                 'margin_top': 2, 'margin_bottom': 2, 'zero_on_baseline': True,
                 'zero_at_first_line_x': True},
        'text': {'content': 'Экология\nТекст слева.', 'font_id': 'font_01',
                 'size': 5, 'line_spacing': 8},
        'realism': {'paragraph_indent': 0, 'paragraph_styles': [{'align': 'center'}, {}],
                    '_guide_step': 8, '_guide_origin': 2},
        'view_only': True,
    }

    async def compile_job(options):
        reply = await request(app, '/api/compile-document', options)
        assert reply['success']
        return reply

    for alignment in ('center', 'right', 'left'):
        case = deepcopy(job)
        case['realism']['paragraph_styles'][0] = {'align': alignment, 'first_line_indent': 5}
        reply = await compile_job(case)
        origin = reply['stats']['print_origin_x']
        expected = 7 if alignment == 'left' else 2
        assert isclose(origin, expected, abs_tol=.01), (alignment, origin, expected)
        assert reply['stats']['reference_anchor']['x'] == origin
        ink = reply['editor_strokes'][0][0]
        xy = reply['print_strokes'][0][0]
        assert isclose(xy[0] + origin, ink[0], abs_tol=.003)
        command = next(line for line in reply['gcode_full'] if re.search(r'^G1 X[-\d.]+ Y', line))
        assert isclose(float(command.split()[1][1:]), xy[0], abs_tol=.002)
        if alignment in ('center', 'right'):
            assert xy[0] > 50, xy
            assert abs(reply['lines'][1]['x_start'] - origin) < .01

    rotating = deepcopy(job)
    rotating['page']['rotation'] = 180
    rotated = await compile_job(rotating)
    assert rotated['stats']['print_origin_x'] == 200
    assert rotated['print_strokes'][0][0][0] < -50

    edge = deepcopy(job)
    edge['page']['zero_at_first_line_x'] = False
    from_edge = await compile_job(edge)
    assert from_edge['stats']['print_origin_x'] == 0
    assert isclose(from_edge['print_strokes'][0][0][0], from_edge['editor_strokes'][0][0][0], abs_tol=.003)

    pages = deepcopy(job)
    pages['page']['height'] = 16
    pages['text']['content'] = 'Экология\nТекст слева.\nВторой заголовок'
    pages['realism']['paragraph_styles'].append({'align': 'center'})
    first = await compile_job({**pages, 'editor_response': True, 'preview_neighbor': 1})
    second = await compile_job({**pages, 'editor_response': True, 'active_page_idx': 1})
    assert first['neighbor_preview']['stats']['reference_anchor'] == second['stats']['reference_anchor']
    assert second['stats']['reference_anchor']['x'] == 2
    print('PASS: centered, right, indented left, rotated, edge and prefetched page positions')


if __name__ == '__main__':
    with TemporaryDirectory(prefix='arctic-origin-') as temp:
        asyncio.run(main(Path(temp)))
