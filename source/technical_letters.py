"""Arctic Draft, an original single-line alphabet for dimensions and notes.

All paths below are centre lines drawn in a ten-unit cap-height grid, with a
seven-unit x-height. Positive y goes up. They are independent of system fonts,
the handwriting library and controller state. No drafting-standard compliance
is implied. Labels are exported as ordinary page-space sketches.
"""
import asyncio
import math
import unicodedata
from functools import lru_cache

from aiohttp import web


def _read(paths):
    """Space separated xy pairs. Q takes one control and one endpoint."""
    result = []
    for data in paths.split('|'):
        values = iter(data.split())
        line = []
        for token in values:
            if token == 'Q':
                x, y = line[-1]
                a, b, u, v = (float(next(values)) for _ in range(4))
                # Bound the chord error, independent of the screen resolution.
                bend = math.hypot(x - 2*a + u, y - 2*b + v)
                count = max(3, min(20, math.ceil(math.sqrt(bend / .065))))
                for i in range(1, count+1):
                    t = i/count
                    s = 1-t
                    line.append((s*s*x+2*s*t*a+t*t*u, s*s*y+2*s*t*b+t*t*v))
            else:
                line.append((float(token), float(next(values))))
        if line:
            result.append(tuple(line))
    return tuple(result)


def _shift(shape, x=0, y=0, sx=1, sy=1):
    return tuple(tuple((a*sx+x, b*sy+y) for a,b in stroke) for stroke in shape)


def _oval(x, y, rx, ry):
    count = max(16, 8*math.ceil(math.sqrt(max(rx,ry)*5)))
    ring = [(x+rx*math.cos(math.tau*i/count), y+ry*math.sin(math.tau*i/count)) for i in range(count)]
    return (tuple(ring+[ring[0]]),)


@lru_cache(maxsize=1)
def alphabet():
    chars = {}

    def put(keys, spec, *others):
        data = _read(spec) if isinstance(spec,str) else spec
        for part in others:
            data += _read(part) if isinstance(part,str) else part
        for key in keys:
            chars[key] = data

    # Latin and Cyrillic capitals. Shared geometry only for true lookalikes.
    put('AАΑ', '0 0 3.2 10 6.4 0|1.1 3.45 5.3 3.45')
    put('BВΒ', '0 0 0 10 3.2 10 Q 5.8 10 5.8 7.6 Q 5.8 5.2 3.2 5.2 0 5.2|3.2 5.2 Q 6.3 5.2 6.3 2.6 Q 6.3 0 3.2 0 0 0')
    put('CС', '6.3 7.6 Q 5.8 10 3.3 10 Q 0 10 0 5 Q 0 0 3.3 0 Q 5.8 0 6.3 2.4')
    put('D', '0 0 0 10 2.6 10 Q 6.6 10 6.6 5 Q 6.6 0 2.6 0 0 0')
    put('EЕΕ', '5.8 10 0 10 0 0 5.8 0|0 5.2 4.7 5.2')
    put('F', '0 0 0 10 5.8 10|0 5.2 4.7 5.2')
    put('G', '6.4 7.6 Q 5.8 10 3.3 10 Q 0 10 0 5 Q 0 0 3.3 0 Q 5.4 0 6.4 1.4 6.4 4.6 3.5 4.6')
    put('HНΗ', '0 0 0 10|0 5 6.2 5|6.2 10 6.2 0')
    put('IІΙ', '0 10 3.6 10|1.8 10 1.8 0|0 0 3.6 0')
    put('J', '0 2.6 Q 0 0 2.5 0 Q 5.1 0 5.1 2.8 5.1 10')
    put('KКΚ', '0 0 0 10|6.2 10 0 4|2.1 6 6.4 0')
    put('L', '0 10 0 0 5.6 0')
    put('MМΜ', '0 0 0 10 4 2.6 8 10 8 0')
    put('NΝ', '0 0 0 10 6.4 0 6.4 10')
    put('OОΟ', '0 6.5 Q 0 10 3.4 10 Q 6.8 10 6.8 6.5 6.8 3.5 Q 6.8 0 3.4 0 Q 0 0 0 3.5 0 6.5')
    put('PРΡ', '0 0 0 10 3.3 10 Q 6.2 10 6.2 7.3 Q 6.2 4.6 3.3 4.6 0 4.6')
    put('Q', chars['O'], '3.9 2.3 7 -.7')
    put('R', chars['P'], '3.1 4.6 6.6 0')
    put('SЅ', '6 7.9 Q 5.6 10 3 10 Q .2 10 .2 7.7 Q .2 6 3.2 5 Q 6.2 4 6.2 2.45 Q 6.2 0 3.1 0 Q .45 0 0 2.4')
    put('TТΤ', '0 10 6.6 10|3.3 10 3.3 0')
    put('U', '0 10 0 3.3 Q 0 0 3.2 0 Q 6.4 0 6.4 3.3 6.4 10')
    put('V', '0 10 3.2 0 6.4 10')
    put('W', '0 10 2 0 4.5 7.9 7 0 9 10')
    put('XХΧ', '0 10 6.4 0|0 0 6.4 10')
    put('YҮΥ', '0 10 3.3 5 6.6 10|3.3 5 3.3 0')
    put('ZΖ', '0 10 6.1 10 0 0 6.1 0')
    put('Б', '5.5 10 0 10 0 0 3.2 0 Q 6.2 0 6.2 2.7 Q 6.2 5.4 3.2 5.4 0 5.4')
    put('ГΓ', '0 0 0 10 5.8 10')
    put('Д', '1 0 Q 2.5 1.9 2.5 7 2.5 10 7.2 10 7.2 0|0 -2 0 0 8.5 0 8.5 -2')
    put('Ё', chars['Е'], '1.35 11.6 1.35 12.25|4.4 11.6 4.4 12.25')
    put('Ж', '0 10 4.6 4.7 9.2 10|0 0 3.5 6|5.7 6 9.2 0|4.6 0 4.6 10')
    put('З', '0 7.7 Q .4 10 3 10 Q 5.8 10 5.8 7.6 Q 5.8 5.2 3.2 5.2 2 5.2|3.2 5.2 Q 6.2 5.2 6.2 2.6 Q 6.2 0 3 0 Q .4 0 0 2.3')
    put('И', '0 10 0 0 6.4 10 6.4 0')
    put('Й', chars['И'], '1.2 12.4 Q 3.2 10.1 5.2 12.4')
    put('Л', '0 0 Q 1.7 0 1.9 3.4 2.4 10 6.9 10 6.9 0')
    put('ПΠ', '0 0 0 10 6.2 10 6.2 0')
    put('У', '0 10 3.4 3.8|6.2 10 2.3 1.2 Q 1.8 0 .1 0')
    put('ФΦ', _oval(4.35,5,4.35,3.55), '4.35 10 4.35 0')
    put('Ц', '0 10 0 0 7.4 0 7.4 -2|6.1 0 6.1 10')
    put('Ч', '0 10 0 7 Q 0 4.5 2.3 4.5 Q 4.5 4.5 6 5.7|6 10 6 0')
    put('Ш', '0 10 0 0 8 0 8 10|4 10 4 0')
    put('Щ', chars['Ш'], '8 0 9.2 0 9.2 -2')
    put('Ъ', '0 10 2.3 10 2.3 0 5.5 0 Q 8.5 0 8.5 2.7 Q 8.5 5.4 5.5 5.4 2.3 5.4')
    put('Ь', '0 10 0 0 3.2 0 Q 6.2 0 6.2 2.7 Q 6.2 5.4 3.2 5.4 0 5.4')
    put('Ы', chars['Ь'], '8.5 0 8.5 10')
    put('Э', _shift(chars['С'], x=6.3, sx=-1), '6.3 5 2.2 5')
    put('Ю', '0 0 0 10|0 5 3 5', _shift(chars['О'], x=3))
    put('Я', _shift(chars['R'], x=6.6, sx=-1))

    # Lowercase Latin, including open bowls, ascenders and descenders.
    put('aа', '5.3 5.2 Q 4.6 7 2.7 7 Q 0 7 0 3.5 Q 0 0 2.7 0 Q 4.6 0 5.3 1.8|5.3 7 5.3 0')
    put('b', '0 10 0 0|0 1.8 Q .7 0 2.6 0 Q 5.3 0 5.3 3.5 Q 5.3 7 2.6 7 Q .7 7 0 5.2')
    put('cс', '5.2 5.3 Q 4.7 7 2.8 7 Q 0 7 0 3.5 Q 0 0 2.8 0 Q 4.7 0 5.2 1.7')
    put('d', _shift(chars['b'], x=5.3, sx=-1))
    put('eе', '0 3.7 5.4 3.7 Q 5.4 7 2.7 7 Q 0 7 0 3.5 Q 0 0 2.8 0 Q 4.6 0 5.2 1.55')
    put('f', '4 10 3.2 10 Q 1.35 10 1.35 8.05 1.35 0|0 7 3.8 7')
    put('g', chars['a'], '5.3 0 Q 5.3 -3 2.7 -3 Q .7 -3 .3 -1.6')
    put('hһ', '0 0 0 10|0 5 Q .7 7 2.8 7 Q 5.1 7 5.1 4.5 5.1 0')
    put('iі', '0 0 0 7|0 9 0 9.9')
    put('j', '2 7 2 -1 Q 2 -3 0 -3|2 9 2 9.9')
    put('k', '0 0 0 10|5.3 7 0 2.5|2.1 4.3 5.45 0')
    put('l', '0 10 0 1.2 Q 0 0 1 0')
    put('m', '0 0 0 7|0 5 Q .6 7 2.2 7 Q 4.2 7 4.2 4.6 4.2 0|4.2 5 Q 4.8 7 6.4 7 Q 8.4 7 8.4 4.6 8.4 0')
    put('n', '0 0 0 7|0 5 Q .7 7 2.8 7 Q 5.1 7 5.1 4.5 5.1 0')
    put('oоο', _oval(2.8,3.5,2.8,3.5))
    put('pр', _shift(chars['b'], y=7, sy=-1))
    put('q', _shift(chars['d'], y=7, sy=-1))
    put('r', '0 0 0 7|0 4.5 Q .8 7 3.5 7')
    put('sѕ', _shift(chars['S'], sx=.84, sy=.7))
    put('t', '1.4 9.25 1.4 1.7 Q 1.4 0 3.2 0 3.7 0|0 7 3.7 7')
    put('u', _shift(chars['n'], x=5.1, y=7, sx=-1, sy=-1))
    put('v', '0 7 2.8 0 5.6 7')
    put('w', '0 7 1.9 0 4 5.9 6.1 0 8 7')
    put('xх', '0 7 5.3 0|0 0 5.3 7')
    put('yу', '0 7 2.85 0|5.5 7 2.3 -1.3 Q 1.65 -3 0 -3')
    put('z', '0 7 5.2 7 0 0 5.2 0')
    for ch in 'ВГДЖЗИКЛМНПТЦЧШЩЪЫЬЭЮЯ':
        put(ch.lower(), _shift(chars[ch], sx=.84, sy=.7))
    put('б', chars['о'], '0 3.5 Q 0 9 2.8 9 Q 4.9 9 5.3 10')
    put('ё', chars['е'], '1.15 8.7 1.15 9.5|4.1 8.7 4.1 9.5')
    put('й', chars['и'], '1 9.45 Q 2.7 7.45 4.4 9.45')
    put('фφ', _oval(3.55,3.5,3.55,3.5), '3.55 10 3.55 -3')

    # Kazakh, Ukrainian and Belarusian extensions.
    put('Ә', _shift(chars['e'], x=6.8, y=10, sx=-6.8/5.4, sy=-10/7))
    put('ә', _shift(chars['e'], x=5.4, y=7, sx=-1, sy=-1))
    put('Ғ', chars['Г'], '-1.1 5 2.4 5')
    put('Қ', chars['К'], '6.4 0 7.3 0 7.3 -2')
    put('Ң', chars['Н'], '6.2 0 7.5 0 7.5 -2')
    put('ӨΘ', chars['О'], '0 5 6.8 5')
    put('Ұ', chars['Ү'], '.8 4 5.8 4')
    put('Һ', _shift(chars['h'], sx=1.2))
    for ch in 'ҒҚҢӨ':
        put(ch.lower(), _shift(chars[ch], sx=.84, sy=.7))
    put('ү', '0 7 2.8 2.7 5.6 7|2.8 2.7 2.8 -3')
    put('ұ', chars['ү'], '.7 1.6 4.9 1.6')
    put('Ґ', chars['Г'], '5.8 10 5.8 11.8')
    put('ґ', _shift(chars['Ґ'], sx=.84, sy=.7))
    put('Є', chars['С'], '0 5 4.1 5')
    put('є', chars['с'], '0 3.5 3.4 3.5')
    put('Ї', chars['І'], '.3 11.6 .3 12.3|3.3 11.6 3.3 12.3')
    put('ї', '1.35 0 1.35 7|0 8.7 0 9.55|2.7 8.7 2.7 9.55')
    put('Ў', chars['У'], '1.15 12.4 Q 3.1 10.1 5 12.4')
    put('ў', chars['у'], '1 9.45 Q 2.7 7.45 4.4 9.45')
    _numbers_and_signs(chars, put)
    return chars


def _numbers_and_signs(c, put):
    put('0', '0 6 Q 0 10 2.9 10 Q 5.8 10 5.8 6 5.8 4 Q 5.8 0 2.9 0 Q 0 0 0 4 0 6')
    put('1', '0 7.5 2.7 10 2.7 0|.5 0 4.9 0')
    put('2', '0 7.3 Q .2 10 3 10 Q 5.7 10 5.7 7.4 Q 5.7 6.2 4.2 4.6 0 0 5.9 0')
    put('3', '0 10 5.6 10 2 5.8 2.9 5.8 Q 5.9 5.8 5.9 2.9 Q 5.9 0 2.9 0 Q .6 0 0 2')
    put('4', '4.8 0 4.8 10 0 3.1 6.3 3.1')
    put('5', '5.6 10 .8 10 .35 5.4 Q 1.4 6.3 3 6.3 Q 5.9 6.3 5.9 3.1 Q 5.9 0 2.9 0 Q .65 0 0 2')
    put('6', '5.55 8.3 Q 4.9 10 3.1 10 Q 0 10 0 4.9 0 3 Q 0 0 3 0 Q 5.85 0 5.85 3 Q 5.85 6 3.05 6 Q .7 6 0 3.8')
    put('7', '0 10 5.9 10 1.65 0|1.5 5 5.6 5')
    put('8', '2.9 5.3 Q .3 5.3 .3 7.65 Q .3 10 2.9 10 Q 5.5 10 5.5 7.65 Q 5.5 5.3 2.9 5.3 Q 0 5.3 0 2.65 Q 0 0 2.9 0 Q 5.8 0 5.8 2.65 Q 5.8 5.3 2.9 5.3')
    put('9', _shift(c['6'],x=5.85,y=10,sx=-1,sy=-1))
    for i, sub, sup in zip('0123456789','₀₁₂₃₄₅₆₇₈₉','⁰¹²³⁴⁵⁶⁷⁸⁹'):
        put(sup, _shift(c[i],y=5,sx=.52,sy=.55))
        put(sub, _shift(c[i],y=-2,sx=.52,sy=.55))
    put('.', '0 0 0 .58')
    put(',', '.8 .4 0 -1.6')
    put(':', '0 0 0 .65|0 6.35 0 7')
    put(';', c[','], '.8 6.35 .8 7')
    put('·⋅', '0 4.1 0 4.7')
    put('!', '0 10 0 3|0 .7 0 0')
    put('?', '0 7.5 Q .1 10 2.65 10 Q 5.2 10 5.2 7.6 Q 5.2 6.1 3.6 5.3 Q 2.65 4.8 2.65 2.8|2.65 .7 2.65 0')
    put('"“”', '0 10 0 7.9|2 10 2 7.9')
    put("'’′", '1 10 0 7.7')
    put('″', c['′'], _shift(c['′'],x=2.1))
    put(chr(96), '0 10 1 7.7')
    put('/', '0 -.7 5.6 10.7')
    put('\\', '0 10.7 5.6 -.7')
    put('|', '0 -2 0 11')
    put('_', '0 -1 6 -1')
    put('-', '0 4.1 3.7 4.1')
    put('−', '0 4.1 6.4 4.1')
    put('+', c['−'], '3.2 .9 3.2 7.3')
    put('±', _shift(c['+'],y=1.4), '0 0 6.4 0')
    put('=', '0 2.5 6.4 2.5|0 5.7 6.4 5.7')
    put('≠', c['='], '1 .1 5.4 8.1')
    put('~', '0 4 Q 1.25 6 3.2 4 Q 5.15 2 6.4 4')
    put('≈', _shift(c['~'],y=-1.55), _shift(c['~'],y=1.55))
    put('×', '0 1.4 5.4 6.8|0 6.8 5.4 1.4')
    put('÷', c['−'], '3.2 .6 3.2 1.25|3.2 7 3.2 7.65')
    put('*', '0 8.6 4.4 6|0 6 4.4 8.6|2.2 4.75 2.2 9.85')
    put('^', '0 7 2.7 10 5.4 7')
    put('<', '5.7 .9 0 4.1 5.7 7.3')
    put('>', _shift(c['<'],x=5.7,sx=-1))
    put('≤', _shift(c['<'],y=1.1), '0 0 5.7 0')
    put('≥', _shift(c['>'],y=1.1), '0 0 5.7 0')
    put('(', '2.6 11 Q 0 8.7 0 4.5 Q 0 .3 2.6 -2')
    put(')', _shift(c['('],x=2.6,sx=-1))
    put('[', '2.6 11 0 11 0 -2 2.6 -2')
    put(']', _shift(c['['],x=2.6,sx=-1))
    put('{', '3.6 11 Q 1.6 11 1.6 9 1.6 6.4 Q 1.6 4.5 0 4.5 Q 1.6 4.5 1.6 2.6 1.6 0 Q 1.6 -2 3.6 -2')
    put('}', _shift(c['{'],x=3.6,sx=-1))
    put('«', '2.5 6.8 0 4 2.5 1.2|5.6 6.8 3.1 4 5.6 1.2')
    put('»', _shift(c['«'],x=5.6,sx=-1))
    put('#', '2.5 10 .9 0|6 10 4.4 0|.4 6.9 7 6.9|0 3.1 6.6 3.1')
    put('$', c['S'], '3.1 11.4 3.1 -1.4')
    put('₽', c['Р'], '-1 2.8 4 2.8')
    put('₸', '0 10 6.6 10|0 8 6.6 8|3.3 8 3.3 0')
    put('€', c['C'], '-1 4 4.5 4|-1 6 4.5 6')
    put('№', c['N'], _oval(10,8,2,2), '8 4.5 12 4.5')
    put('%', '0 0 7.25 10', _oval(1.7,8.05,1.7,1.95), _oval(5.55,1.95,1.7,1.95))
    put('‰', c['%'], _oval(10.3,1.95,1.7,1.95))
    put('&', '7.5 0 2.6 5.45 Q 1 7 1 8.2 Q 1 10 3 10 Q 5 10 5 8.2 Q 5 6.9 2.4 5 Q 0 3.45 0 2.4 Q 0 0 2.7 0 Q 6 0 7.2 4.6')
    put('@', _shift(c['a'],x=2.55,y=2.5,sx=.86,sy=.8),
        '7.1 2.5 Q 10 2.5 10 5.6 Q 10 10 5.1 10 Q 0 10 0 4.75 Q 0 -.5 5.3 -.5 Q 7.2 -.5 8.8 .4')
    put('°', _oval(1.45,8.55,1.45,1.45))
    put('⌀Ø∅', _oval(4,5,4,4), '0 -.3 8 10.3')
    put('ø', _shift(c['⌀'],sx=.72,sy=.7))
    put('□', '0 .5 0 8.5 8 8.5 8 .5 0 .5')
    put('∠', '7 8.5 0 .5 8.3 .5')
    put('⊥', '4 8.5 4 .5|0 .5 8 .5')
    put('∥', '0 0 3 10|3 0 6 10')
    put('⌖', _oval(5,5,3.8,3.8), '0 5 10 5|5 0 5 10')
    put('⌵', '0 7 4 3 8 7')
    put('√', '0 3 .9 4.1 3.2 0 6.2 10 9 10')
    put('→', '0 4.3 9 4.3|6.35 7 9 4.3 6.35 1.6')
    put('←', _shift(c['→'],x=9,sx=-1))
    put('↑', '3 0 3 10|0 7 3 10 6 7')
    put('↓', _shift(c['↑'],y=10,sy=-1))
    put('↔', c['→'], '2.65 7 0 4.3 2.65 1.6')
    put('Δ∆', '0 0 3.9 10 7.8 0 0 0')
    put('Λ', '0 0 3.5 10 7 0')
    put('Σ∑', '7 10 0 10 4.3 5 0 0 7 0')
    put('ΩΩ', '0 0 2.9 0 Q 0 2.7 0 5.8 Q 0 10 4 10 Q 8 10 8 5.8 Q 8 2.7 5.1 0 8 0')
    put('μµ', c['u'], '0 2 0 -3|5.1 1.3 Q 5.1 0 6 0')
    put('π', '0 6.2 Q .4 7 1.5 7 7 7|1.7 7 Q 1.7 1 .9 0|5.3 7 5.3 1.4 Q 5.3 0 6.8 0')
    put('α', '6.5 7 Q 5.6 0 2.6 0 Q 0 0 0 3.5 Q 0 7 2.6 7 Q 5 7 5.5 2 Q 5.7 0 6.8 0')
    put('β', '0 -3 0 7 Q 0 10 2.75 10 Q 5.3 10 5.3 7.65 Q 5.3 5.3 2.7 5.3 2 5.3|2.7 5.3 Q 5.85 5.3 5.85 2.65 Q 5.85 0 2.75 0 Q 1.25 0 0 1.5')
    put('γ', '0 7 Q 2 7 3 0 3 -3|3 0 6 7')
    put('δ', _shift(c['о'],sy=.9), '2.8 6.3 Q .9 8 .9 8.8 Q .9 10 2.6 10 4.8 10')
    put('θ', _shift(c['Θ'],sx=.81))
    put('λ', '0 0 3.1 6.5|1.4 10 6.1 0')
    put('ρ', _shift(c['о'],x=.3), '.3 3.5 0 -3')
    put('σ', c['о'], '2.8 7 6.7 7')
    put('τ', '0 7 5.5 7|2.8 7 2.8 1.55 Q 2.8 0 4.3 0')
    put('ω', '1.2 7 Q 0 5.3 0 3 Q 0 0 2 0 Q 4 0 4 3 4 4.5|4 3 Q 4 0 6 0 Q 8 0 8 3 Q 8 5.3 6.8 7')


def _number(data, key, initial, low, high):
    value = data.get(key, initial)
    if isinstance(value, bool) or not isinstance(value, (float,int)) or not low <= value <= high:
        raise ValueError(f'{key} [{low}, {high}]')
    return float(value)


def _options(data):
    if not isinstance(data, dict):
        raise ValueError('settings')
    opts = {
        'width_pct': _number(data, 'width_pct', 100, 50, 180),
        'height': _number(data, 'height', 5, 1, 100),
        'angle': _number(data, 'angle', 0, 0, 30),
        'spacing_pct': _number(data, 'spacing_pct', 16, 5, 75),
        'rotation': _number(data, 'rotation', 0, -180, 180),
        'border': data.get('border') is True,
        'align': data.get('align', 'left'),
    }
    if opts['align'] not in ('left','center','right'):
        raise ValueError('align')
    return opts


def _glyph(ch, opts):
    factor = opts['width_pct'] / 100
    slope = math.tan(math.radians(opts['angle']))
    gap = opts['spacing_pct'] / 10
    if ch == ' ':
        return {'width': 3.8*factor+gap, 'strokes': []}
    original = alphabet()[ch]
    xs = [x*factor + y*slope for line in original for x,y in line]
    left = min(xs)
    paths = [[(x*factor+y*slope-left, y) for x,y in line] for line in original]
    # Reserve some advance even for the i, dot and vertical punctuation.
    return {'width': max(.65, max(xs)-left) + gap, 'strokes':paths}


def build_font(data):
    """Return a free-standing copy for the handwriting builder. No writes."""
    opts = _options(data)
    glyphs = {}
    for ch in [*alphabet(), ' ']:
        g = _glyph(ch,opts)
        # Pin the physical variant. Otherwise the engine deliberately tilts
        # repeated letters in handwriting fonts with only one drawn variant.
        glyphs[ch] = {'width':round(g['width']*2,4),
                      'word_positions':dict(start=1,middle=1,end=1,single=1),
                      'strokes':[[[round(2*x,4),round(2*y,4)] for x,y in line] for line in g['strokes']]}
    face = 'Oblique' if opts['angle'] else 'Upright'
    name = f"Arctic Draft {face} {opts['width_pct']:g}%"
    if opts['angle']:
        name += f" {opts['angle']:g}°"
    return {'name': name, 'author':'Arctic', 'cap_height':20, 'native_lowercase':True,
            'cursive_enabled':False, 'glyphs':glyphs}


def _box(paths):
    pairs = [p for line in paths for p in line]
    if not pairs:
        return 0.,0.,0.,0.
    xs,ys = zip(*pairs)
    return min(xs),min(ys),max(xs),max(ys)


def _round_paths(strokes):
    return [[[round(x,4),round(y,4)] for x,y in line] for line in strokes]


def render_label(data):
    """Make deterministic centre lines in millimetres. No handwriting jitter."""
    opts = _options(data)
    text = data.get('text','')
    if not isinstance(text,str) or len(text)>1024:
        raise ValueError('text')
    text = unicodedata.normalize('NFC',text.replace('\r\n','\n').replace('\r','\n'))
    if not text.strip() or text.count('\n')>=24:
        raise ValueError('text')
    rows, glyphs, missing = [], {}, {}
    scale = opts['height']/10
    for row in text.expandtabs(4).split('\n'):
        x = 0
        paths = []
        for ch in row:
            if ch.isspace():
                ch = ' '
            if ch != ' ' and ch not in alphabet():
                missing[ch] = None
                ch = '?'
            if ch not in glyphs:
                glyphs[ch] = _glyph(ch, opts)
            g = glyphs[ch]
            paths.extend(tuple((x+px, -py) for px,py in line) for line in g['strokes'])
            x += g['width']
        rows.append((paths,_box(paths)[2]))

    max_width = max(w for _,w in rows)
    align = {'left':0, 'center':.5, 'right':1}[opts['align']]
    strokes = []
    for i,(paths,width) in enumerate(rows):
        offset = (max_width-width)*align
        strokes.extend([[(scale*(x+offset), scale*(y+16.5*i)) for x,y in line] for line in paths])
    if opts['border']:
        x0,y0,x1,y1 = _box(strokes)
        pad = max(.6, opts['height']*.4)
        x0,y0,x1,y1 = x0-pad,y0-pad,x1+pad,y1+pad
        strokes.append([(x0,y0),(x1,y0),(x1,y1),(x0,y1),(x0,y0)])
    if opts['rotation']:
        angle = math.radians(opts['rotation'])
        c,s = math.cos(angle),math.sin(angle)
        strokes = [[(c*x-s*y,s*x+c*y) for x,y in line] for line in strokes]
    x0,y0,x1,y1 = _box(strokes)
    return {'strokes': _round_paths(_shift(strokes,x=-x0,y=-y0)),
            'width': max(.05,round(x1-x0,4)), 'height': max(.05,round(y1-y0,4)),
            'missing':list(missing), 'settings':{**opts,'text':text}}


def sample_sheet():
    """A printable specimen including an annotated plate and dimension marks."""
    width,height = 172.,219.
    strokes = []

    def line(*points):
        strokes.append(points)

    def label(x,y,text,h,angle=0,stretch=100,rotation=0):
        obj = render_label(dict(text=text,height=h,angle=angle,width_pct=stretch,rotation=rotation))
        if obj['missing'] or x+obj['width']>width or y+obj['height']>height:
            raise ValueError('specimen')
        strokes.extend(_shift(obj['strokes'],x=x,y=y))

    def frame(x,y,w,h):
        line((x,y),(x+w,y),(x+w,y+h),(x,y+h),(x,y))

    frame(0,0,width,height)
    label(6,5,'ARCTIC DRAFT',7)
    label(115,6,'01 / 02',4,15)
    label(146,6,'1:1',4)
    line((0,17),(172,17))
    for i,angle in enumerate([0,15]):
        base = 23+53*i
        label(6,base,'01   UPRIGHT' if not angle else '02   OBLIQUE',4.5,angle)
        label(94,base,'H = 3.5 mm',3.5,angle)
        label(145,base,'0°' if not angle else '15°',3.5,angle)
        label(6,base+10,'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ',3.5,angle)
        label(6,base+17.5,'абвгдеёжзийклмнопрстуфхцчшщъыьэюя',3.5,angle)
        label(6,base+25,'ABCDEFGHIJKLMNOPQRSTUVWXYZ',3.5,angle)
        label(6,base+32.5,'abcdefghijklmnopqrstuvwxyz   0123456789',3.5,angle)
        label(6,base+40,'Ә Ғ Қ Ң Ө Ұ Ү Һ І   ә ғ қ ң ө ұ ү һ і',3.5,angle)
        line((0,base+48),(172,base+48))
    label(6,129,'⌀24 H7    45° ± 0.5°    120 × 80    R 2.5    2 мм²',3.5)
    line((0,139),(172,139))
    # Outline, holes, centrelines, dimensions and a short leader.
    frame(23,152,80,40)
    for x in (38,88):
        strokes.extend(_oval(x,172,6,6))
        line((x,163),(x,181))
    for x in range(19,110,12):
        line((x,172),(x+8,172))
        line((x+9.2,172),(x+10.8,172))
    for x,direction in ((23,1),(103,-1)):
        line((x,151),(x,145))
        line((x+direction*3,146.2),(x,147),(x+direction*3,147.8))
    line((23,147),(103,147))
    label(59.5,141.9,'80',3.5)
    for y,direction in ((152,1),(192,-1)):
        line((22,y),(13,y))
        line((14.2,y+direction*3),(15,y),(15.8,y+direction*3))
    line((15,152),(15,192))
    label(9.3,169,'40',3.5,rotation=-90)
    line((92.24,167.76),(111,149),(152,149))
    line((93.18,165.5),(92.24,167.76),(94.5,166.82))
    label(114,143,'2 × ⌀12',3.5,15)
    label(113,158,'A-A',5,15)
    label(113,169,'50%   100%',3.5)
    label(113,177,'ШАГ 25',3.5,stretch=70)
    label(113,185,'ШАГ 25',3.5,stretch=130)
    line((0,199),(172,199))
    line((104,199),(104,219))
    label(6,205,'ПЛИТА / PLATE',5,15)
    label(111,206,'М 1:1',4)
    label(144,206,'A4',4)
    return {'width':width,'height':height,'strokes':_round_paths(strokes),'missing':[]}


def install(app):
    async def endpoint(request):
        try:
            data = await request.json()
            if not isinstance(data,dict):
                raise ValueError('settings')
            action = data.get('action','label')
            if action == 'label':
                result = await asyncio.to_thread(render_label,data)
            elif action == 'sheet':
                result = await asyncio.to_thread(sample_sheet)
            elif action == 'font':
                result = {'font':await asyncio.to_thread(build_font,data)}
            else:
                raise ValueError('action')
            return web.json_response({'success':True,**result})
        except (ValueError,TypeError,OverflowError):
            return web.json_response({'success':False,
                'error':'Проверьте параметры надписи. До 1024 символов и 24 строк.',
                'error_en':'Check the lettering options. Up to 1024 characters and 24 lines.'}, status=400)
    app.router.add_post('/api/document/technical-letters',endpoint)
