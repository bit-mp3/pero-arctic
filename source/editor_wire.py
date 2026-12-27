"""Optional local transport for large canvas responses, never print input.

The ordinary API, small sheets and error responses still use JSON. For many
thousands of points, skip per-coordinate decimal formatting and parsing. All
metadata and G-code are JSON; only the nested pairs travel as little-endian
IEEE 754 doubles, in editor, print, then adjacent preview order.
"""
from array import array
from itertools import chain
import json
import struct
import sys

from aiohttp import web


TYPE = 'application/vnd.arctic.sheet-v1'
MIN_POINTS = 12_000


def sheet_response(data):
    groups = [data['editor_strokes'], data['print_strokes']]
    neighbor = data.get('neighbor_preview')
    if neighbor:
        groups.append(neighbor['editor_strokes'])
    lengths = [list(map(len, paths)) for paths in groups]
    count = sum(map(sum, lengths))
    if count < MIN_POINTS:
        return web.json_response(data)
    # Only ordinary x/y pairs participate. Preserve any future point formats.
    if set(map(len, chain.from_iterable(chain.from_iterable(groups)))) != {2}:
        return web.json_response(data)
    meta = dict(data, editor_strokes=lengths[0], print_strokes=lengths[1])
    if neighbor:
        meta['neighbor_preview'] = dict(neighbor, editor_strokes=lengths[2])
    header = json.dumps(meta, separators=(',', ':')).encode('utf-8')
    body = bytearray(struct.pack('<I', len(header)))
    body.extend(header)
    for paths in groups:
        points = chain.from_iterable(paths)
        values = array('d', list(chain.from_iterable(points)))
        if sys.byteorder != 'little':
            values.byteswap()
        body.extend(values)
    return web.Response(body=body, content_type=TYPE)
