"""Generate the lightweight character sample on the download page."""
import json
from pathlib import Path
import string

ROOT = Path(__file__).resolve().parents[1]
alphabet = 'абвгдеёжзийклмнопрстуфхцчшщъыьэюя' + string.ascii_lowercase
symbols = alphabet + alphabet.upper() + '0123456789.,!?()+-='
fonts = []
for number in range(1,11):
    path = ROOT/'source/fonts'/f'font_{number:02d}.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    assert data['name'] == str(number)
    sample = {}
    for letter in symbols:
        glyph = data['glyphs'].get(letter) or {}
        strokes = [s for s in glyph.get('strokes', []) if s]
        if not strokes:
            continue
        coords = [[round(n*10) for x,y in line for n in (x,-y)] for line in strokes]
        sample[letter] = [round(glyph['width']*10), coords]
    assert all(c in sample for c in 'первыйснег')
    fonts.append(sample)
raw = json.dumps(fonts, ensure_ascii=False, separators=(',',':'), allow_nan=False)
(ROOT/'docs/glyphs.js').write_text('window.peroGlyphs='+raw+';\n', encoding='utf-8')
print(len(fonts), 'handwriting samples,',len(raw.encode('utf-8')), 'bytes')
