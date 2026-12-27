"""New glyphs retain accent geometry. Existing imported fonts keep their old sizing."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'source'))

from font_engine import FontEngine


def check(directory):
    fonts, user = str(directory / 'templates'), str(directory / 'fonts')
    engine = FontEngine(fonts, user)
    glyph = {'width': 12, 'strokes': [[[0,0],[6,10]]], 'connections_enabled': True,
             'join_in':{'point':[0,0],'handle':[-2,0]}, 'join_out':{'point':[6,10],'handle':[8,10]}}
    accent = {**glyph, 'strokes': glyph['strokes'] + [[[3,17],[6,19]]]}
    letters = 'éüíñğßİїўґҡӕқάέևաԱბᲐệ'
    data = {'name':'Test', 'id':'demo', 'cap_height':20, 'is_user':True,
            'glyphs':{ch:dict(accent,native_lowercase=True) for ch in letters}}
    data['glyphs'].update(e=glyph, z=accent, q={**glyph, 'connections_disabled':True}, **{'1':glyph})
    engine.save_user_font(data)
    other = FontEngine(fonts, user)

    def layout(text):
        return other.layout_text_pages(text, 'demo', 5, 9, 210, 297, 5, 5, 5, 5, False, [], {}, {})[0]

    base = layout('e')[0]
    for ch in letters:
        strokes = layout(ch)
        assert len(strokes) == 2 and strokes[0] == base, (ch, strokes)
    assert layout('z')[0] != base, 'Legacy correction lost for imported uppercase-sized strokes'
    assert len(layout('éü')) == 5
    assert len(layout('їґ')) == 5
    assert len(layout('é ü')) == 4
    assert len(layout('e1e')) == 3
    assert len(layout('eqe')) == 3
    print('Saved alphabet, diacritics, mixed scripts, legacy scaling and connections passed')


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        check(Path(tmp))
