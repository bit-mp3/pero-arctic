"""Exercise alphabet switching, cursive points, drafts and two offline shares."""
from pathlib import Path
import argparse
import json
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import sync_playwright


def ready(page, url, desktop=False):
    page.set_default_timeout(10000)
    response = page.goto(url)
    if desktop and response.headers.get('x-pero-isolated-test') != '1':
        raise RuntimeError('Refusing to edit a non-test instance of the workshop')
    page.wait_for_function('window.builderLanguageReady && window.workshopGuideReady')
    if desktop:
        page.locator('[data-tab="font-creator"]').click()
    page.evaluate('window.b = window.fontBuilder || window.fontStudio')


def validate_catalogue(page):
    # Exercise the actual selector and both sets, including case exceptions.
    result = page.evaluate(r"""() => {
      const byId = id => document.getElementById(id);
      const picker = byId('builder-language');
      const grid = () => [...document.querySelectorAll('#glyph-grid .glyph-char')].map(e=>e.textContent).join('');
      const initial = b.fontData.id;
      const seen = new Set();
      const special = {ru:'Ё', uk:'ҐЄІЇ', kk:'ӘҒҚҢӨҰҮҺІ', be:'ЎІ', de:'ÄÖÜẞ', tr:'IİĞŞÇÖÜ',
        az:'ƏİI', pl:'ĄĆĘŁŃÓŚŹŻ', fr:'ÉÈÇŒ', es:'ÑÜÁ', vi:'ẤẦỢ', el:'ΆΈΉΊΌΎΏΣ',
        hy:'ԱԲԳ', ka:'ᲐᲑᲒ', eu:'Ç', nl:'Ä', sv:'À', nb:'À'};
      for (const opt of picker.options) {
        const id = opt.value;
        if (seen.has(id)) throw Error('Duplicate language ' + id);
        seen.add(id);
        picker.value = id;
        picker.dispatchEvent(new Event('change', {bubbles:true}));
        const a = b.alphabet;
        if (a.id !== id || !a.sample || !a.lower || !a.upper) throw Error(id);
        for (const [mode, pattern] of [['lower', /\p{Ll}/u], ['upper', /\p{Lu}/u]]) {
          byId('alphabet-' + mode).click();
          const chars = grid();
          if (a[mode] !== chars || !chars.includes(b.currentChar) || chars !== chars.normalize('NFC'))
            throw Error('Selection mismatch ' + id + ' ' + mode);
          if ([...chars].length !== new Set(chars).size || [...chars].some(ch => !pattern.test(ch)))
            throw Error('Unexpected case ' + id + ' ' + chars);
        }
        if ([...(special[id] || '')].some(ch => !a.upper.includes(ch))) throw Error('Missing uppercase ' + id);
        if ([...a.sample].some(ch => /\p{L}/u.test(ch) && !(a.lower+a.upper+a.punctuation).includes(ch))) throw Error('Sample ' + id);
        if (byId('builder-test-sentence').value !== a.sample) throw Error('Preview ' + id);
      }
      if (initial !== b.fontData.id) throw Error('Changing the alphabet created a font');
      return seen.size;
    }""")
    assert result >= 52
    print('Checked both cases and native examples for', result, 'languages')


def click_letter(page, char):
    page.locator('#glyph-grid .glyph-tile').filter(has=page.get_by_text(char, exact=True)).first.click()
    assert page.evaluate('b.currentChar') == char


def trace(page, coords):
    canvas = page.locator('#glyph-canvas')
    canvas.scroll_into_view_if_needed()
    box = canvas.bounding_box()
    for i, (x, y) in enumerate(coords):
        page.mouse.move(box['x'] + x * box['width'] / 460, box['y'] + y * box['height'] / 460, steps=4 if i else 1)
        if i == 0:
            page.mouse.down()
    page.mouse.up()


def edit(page, desktop):
    page.locator('#builder-language').select_option('de')
    page.locator('#alphabet-lower').click()
    click_letter(page, 'ü')
    assert page.evaluate('b.currentVariant') == 1
    trace(page, [(186,190), (177,252), (190,278), (217,269), (246,200), (243,264), (254,276), (277,247)])
    trace(page, [(197,91)])
    trace(page, [(235,96)])
    assert page.evaluate('b.getCurrentGlyph().native_lowercase')
    assert page.evaluate('b.getCurrentGlyph().strokes.length') == 3
    if not desktop:
        assert page.locator('#alphabet-progress').inner_text() == 'Готово 1 из 60'
        page.locator('#btn-glyph-clear').click()
        assert page.locator('#alphabet-progress').inner_text() == 'Готово 0 из 60'
        page.locator('#btn-glyph-undo').click()
        assert page.locator('#alphabet-progress').inner_text() == 'Готово 1 из 60'
    for tool, segment in [('entry', [(190,202),(169,232)]), ('exit', [(269,257),(300,236)])]:
        page.locator('.join-'+tool).click()
        assert page.locator('.join-'+tool).get_attribute('aria-pressed') == 'true'
        trace(page, segment)
        assert page.locator('.join-'+tool).get_attribute('aria-pressed') == 'false'
    assert page.evaluate('b.getCurrentGlyph().join_out.handle[0]>b.getCurrentGlyph().join_out.point[0]')
    page.locator('#join-auto' if desktop else '#btn-anchor-auto').click()
    assert page.evaluate("""() => {
        const g=b.getCurrentGlyph();
        return JSON.stringify([g.join_in.point,g.join_out.point]) === JSON.stringify([g.strokes[0][0],g.strokes.at(-1).at(-1)]);
    }""")
    page.locator('#join-enabled' if desktop else '#chk-cursive-connect').uncheck()
    assert page.evaluate('!!b.getCurrentGlyph().join_out && !b.connectionsOn(b.getCurrentGlyph())')
    page.locator('#join-enabled' if desktop else '#chk-cursive-connect').check()
    page.locator('#join-clear-out' if desktop else '#btn-anchor-clear-out').click()
    assert page.evaluate('!!b.getCurrentGlyph().join_in && !b.getCurrentGlyph().join_out')
    page.locator('#btn-glyph-undo').click()
    assert page.evaluate('!!b.getCurrentGlyph().join_out')
    page.locator('#builder-test-sentence').fill('Meine Grüße! 123')
    page.locator('.btn-glyph-variant[data-variant="3"]').click()
    trace(page, [(220,260),(225,255)])
    assert page.evaluate('b.getCurrentGlyph().strokes.length') == 4
    page.locator('#builder-language').select_option('uk')
    assert page.locator('#builder-test-sentence').input_value() == 'Meine Grüße! 123'
    assert page.evaluate('b.currentVariant') == 1
    page.evaluate('b.flushAutosave()')
    types = page.evaluate("""() => {
      const font=JSON.parse(localStorage.getItem('pero-builder-draft-v1')).font;
      return ['ü','ü_v2','ü_v3'].map(k=>font.glyphs[k]?.strokes?.length);
    }""")
    assert types == [3,3,4], types
    click_letter(page, 'ї')
    page.locator('#alphabet-next').click()
    assert page.evaluate('b.currentChar !== "ї"')
    page.locator('#alphabet-upper').click()
    click_letter(page, 'Ґ')
    assert page.evaluate('b.currentChar') == 'Ґ'
    page.locator('#alphabet-symbols').click()
    page.locator('.glyph-cat-btn[data-cat="digits"]').click()
    assert page.locator('#glyph-grid .glyph-char').all_text_contents() == list('0123456789')
    page.locator('#add-unicode-symbol').click()
    page.locator('#custom-symbol-input').fill('ü Ω U+2606')
    page.locator('#custom-symbol-apply').click()
    assert page.locator('#glyph-grid .glyph-char').all_text_contents() == ['ü','Ω','☆']
    page.locator('#builder-language').select_option('de')
    page.locator('#alphabet-lower').click()
    click_letter(page, 'ü')
    assert page.evaluate('b.getCurrentGlyph().strokes.length') == 3
    page.evaluate('b.checkpointAutosave()')
    print('Drawing, accents, variants, anchors, undo, drafts, custom symbols and mixed alphabets passed')


def guide(page):
    page.locator('#join-help').click()
    assert page.evaluate("document.activeElement.id") == 'workshop-guide-close'
    page.get_by_role('button', name='Закрыть справку').click()
    assert not page.locator('#workshop-guide').is_visible()
    page.locator('#join-help').click()
    assert page.locator('#guide-joins').is_visible()
    for el in ['#demo-in', '#demo-out']:
        page.locator(el).uncheck()
        assert not page.locator('#join-demo-curve').is_visible()
        page.locator(el).check()
        assert page.locator('#join-demo-curve').is_visible()
    for button in page.locator('#workshop-guide nav button').all():
        button.click()
        assert page.locator('#' + button.get_attribute('aria-controls')).is_visible()
    assert page.evaluate("""() => ['#workshop-guide','.guide-copy','#workshop-guide nav'].every(s=>{
      const el=document.querySelector(s);return el.scrollWidth <= el.clientWidth+1;
    })""")
    page.keyboard.press('Escape')
    assert not page.locator('#workshop-guide').is_visible()
    assert page.evaluate("document.activeElement.id") == 'join-help'
    print('Keyboard, guide and interactive diagram passed')


def reshare(page, folder, include):
    page.locator('#builder-share').click()
    page.locator('#share-include-font').set_checked(include)
    with page.expect_download() as save:
        page.locator('#share-download').click()
    with ZipFile(save.value.path()) as archive:
        items = archive.namelist()
        html = archive.read(next(name for name in items if name.endswith('.html')))
        assert (b'<script>window.PERO_SHARED_FONT={' in html) == include
        assert html.count(b'<script>window.PERO_SHARED_LANGUAGE="de";') == 1
        assert html.count(b'<script>window.PERO_STUDIO_TEMPLATE="') == 1
        if include:
            data = json.loads(archive.read(next(n for n in items if n.endswith('.json'))))
            assert data['glyphs']['ü']['native_lowercase']
            assert data['glyphs']['ü_v3']['join_in']
    out = folder/('with-ink.html' if include else 'empty.html')
    out.write_bytes(html)
    return out.as_uri()


def gallery(page, desktop):
    """Use only the temporary library. Check a full category, not just its label."""
    if desktop:
        page.locator('[data-tab="font-creator"]').click()
    else:
        page.keyboard.press('Escape')
    page.evaluate('window.b = window.fontBuilder || window.fontStudio')
    donor = page.evaluate("""async () => {
        const make = w => ({width:w, strokes:[[[0,0],[4,9]]], native_lowercase:true,
          connections_enabled:true, join_out:{point:[4,9],handle:[7,10]}});
        const font = {id:'user_alphabet_test', is_user:true, name:'Alphabet Test', cap_height:20,
          glyphs:{'ß':make(8),'ß_v3':make(11),'Ä':make(9),'ü':make(20),'я':make(18),'1':make(12)}};
        if (window.fontStudio) {
            b.offlineLibrary[font.id]=font;
            localStorage.setItem('pero-custom-fonts-v2',JSON.stringify(b.offlineLibrary));
            b.embeddedFonts[font.id]=font;
            b.updateFontManagerLists();
            return font.id;
        }
        const reply=await fetch('/api/fonts/save',{method:'POST',
          headers:{'Content-Type':'application/json'},body:JSON.stringify(font)});
        const data=await reply.json();
        if (!data.success) throw Error(data.error);
        return data.font_id;
    }""")
    page.locator('#builder-font-fill-open').click()
    picker = page.locator('#font-fill-source')
    page.wait_for_function("id=>[...document.querySelector('#font-fill-source').options].some(o=>o.value===id)",arg=donor)
    picker.select_option(donor)
    tab = page.locator('#font-fill-categories [data-category=alphabet]')
    page.locator('#font-fill-grid input[value="ß"]').wait_for()
    assert tab.inner_text() == 'Немецкий' and tab.get_attribute('aria-selected') == 'true'
    assert sorted(page.locator('#font-fill-grid input').evaluate_all('els=>els.map(e=>e.value)')) == ['Ä','ß']
    page.locator('#font-fill-take-category').click()
    page.wait_for_function("b.fontData.glyphs['ß_v3']?.width===11")
    assert page.evaluate("""() => {
        const g=b.fontData.glyphs;
        return g['ß_v3'].join_out.handle[0]===7 && g['Ä'].native_lowercase &&
               g['ü'].strokes.length===3 && !g['я']?.strokes?.length && !g['1']?.strokes?.length;
    }""")
    page.locator('#font-fill-close').click()
    page.locator('.specimen-cat-btn[data-sec=alphabet]').click()
    labels = page.locator('.card-char-label').all_text_contents()
    assert 'ß' in labels and 'Ä' in labels and 'я' not in labels and '1' not in labels, labels
    page.locator('#btn-close-font-manager').click()
    page.reload()
    page.wait_for_function('window.builderLanguageReady')
    page.evaluate('window.b = window.fontBuilder || window.fontStudio')
    assert page.evaluate("b.fontData.glyphs['ß_v3']?.width===11"), 'Category missing from restored draft'
    if desktop:
        page.locator('[data-tab="font-creator"]').click()
    page.locator('[data-lang=ru]').click()
    page.locator('.creator-library-button').click()
    page.locator('.font-list-item[data-fid="'+donor+'"]').first.click()
    page.locator('.specimen-cat-btn[data-sec=all]').click()
    assert not page.locator('.specimen-cat-btn[data-sec=alphabet]').is_visible()
    cards = page.locator('.specimen-card').filter(has=page.get_by_text('ß', exact=True))
    cards.filter(has=page.locator('.var3')).locator('.card-svg-wrap').first.click()
    page.wait_for_function("b.currentChar==='ß' && b.currentVariant===3")
    assert page.evaluate("b.alphabet.id==='de' && b.getCurrentGlyph().width===11")
    print('Alphabet gallery, missing-only category transfer, persistence and variant editing passed')


def exercise(browser, url, desktop, folder):
    errors = []
    def load(link, width, height):
        ctx = browser.new_context(locale='ru-RU', offline=not desktop, viewport={'width':width, 'height':height})
        tab = ctx.new_page()
        tab.on('pageerror', lambda e: errors.append(str(e)))
        if not desktop:
            tab.on('request', lambda r: errors.append('network request') if r.url.startswith('http') else None)
        ready(tab,link,desktop)
        return tab

    page = load(url, 1366, 768)
    if desktop:
        page.on('dialog', lambda dialog: dialog.accept())
        page.locator('#creator-new').click()
    validate_catalogue(page)
    edit(page, desktop)
    guide(page)
    page.reload()
    page.wait_for_function('window.builderLanguageReady')
    restored = page.evaluate("""() => {const b=window.fontStudio||window.fontBuilder;
       return [b.alphabet.id,b.currentChar,b.getCurrentGlyph().strokes.length,
       b.currentCategory,JSON.parse(localStorage.getItem('pero-alphabet-v1')),
       JSON.parse(localStorage.getItem('pero-builder-draft-v1')).currentChar]}""")
    assert restored[:3] == ['de','ü',3], restored
    if not desktop:
        shared = reshare(page,folder,True)
        gallery(page, desktop)
        page.context.close()
        page = load(shared, 1024, 640)
        assert page.evaluate('b.alphabet.id==="de" && b.fontData.glyphs["ü"].strokes.length === 3')
        clean = reshare(page,folder,False)
        page.context.close()
        page = load(clean,390,844)
        assert page.evaluate('b.alphabet.id==="de" && !Object.values(b.fontData.glyphs).some(g=>g.strokes.length)')
        guide(page)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        print('Two generations of ZIP, with and without handwriting, passed')
    else:
        gallery(page, desktop)
    page.context.close()
    assert not errors, errors


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--desktop',action='store_true',help='Use ONLY an isolated serve_page_test.py test instance')
    parser.add_argument('--html', type=Path, default=Path(__file__).resolve().parents[1]/'source/static/handwriting_studio.html')
    args = parser.parse_args()
    url = 'http://127.0.0.1:8894/' if args.desktop else args.html.resolve().as_uri()
    with TemporaryDirectory() as temp, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge',headless=True)
        try:
            exercise(browser, url, args.desktop, Path(temp))
        finally:
            browser.close()
    print('All alphabet checks passed')
