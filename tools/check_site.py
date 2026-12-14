"""Exercise the static release page with Playwright, generate the repository artwork."""
from pathlib import Path
import argparse
from urllib.parse import urljoin
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT/'docs'
ASSETS = DOCS/'images'


def cover(page, english):
    page.set_viewport_size({"width":1280, "height":640})
    page.evaluate("""en => {
        document.querySelector('.intro').innerHTML = `
            <img class="brand" src="./mark.svg" width="82" height="82" alt="">
            <h1>${en?'Pero':'Перо'} <em>Arctic</em></h1>
            <p>${en?'Handwritten documents<br>for your pen plotter':'Рукописные документы<br>для перьевого плоттера'}</p>
            <span class="systems"><svg class="icon"><use href="#windows"/></svg>Windows ${en?'10 and 11':'10 и 11'} <b>·</b> x64</span>`;
        document.querySelector('input').value = en ? 'first snow' : 'первый снег';
        document.querySelector('input').dispatchEvent(new Event('input'));
        window.scrollTo(0,0);
    }""", english)
    page.add_style_tag(content="""
        .header, footer,.showcase, .downloads, .questions,.sample-controls, #missing {display:none}
        .hero {width:1125px; height:640px; padding:0; gap:0; grid-template-columns:47% 53%}
        .intro {position:relative; top:-3px}
        h1{font-size:85px;letter-spacing:-.055em;font-weight:690;margin-top:27px}
        .intro p{font-size:33px;line-height:1.26;letter-spacing:-.027em;color:#3e506c;margin-top:17px}
        .systems{display:flex;align-items:center;font-size:21px;gap:12px;margin-top:53px;color:#234497;font-weight:530}
        .systems b{font-weight:550;color:#667594}
        .systems .icon{width:24px;height:24px}
        .art{transform:translateY(17px) scale(1.05)}
        html,body {overflow:hidden; width:1280px; height:640px}
        body {background:radial-gradient(ellipse at 87% 45%,#d4e2ff 0,#eaf0ff 35%,transparent 68%), linear-gradient(135deg,#fcfdff,#edf3fe)}
        .carriage{transition:none}
    """)
    page.evaluate("document.fonts.ready")
    page.locator('.brand').evaluate("(img) => img.decode()")
    destination = ASSETS/'en' if english else ASSETS
    page.screenshot(path=str(destination/'cover.png'),animations='disabled')


def verify(page, url, english):
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console', lambda e: errors.append(e.text) if e.type == 'error' else None)
    page.goto(url, wait_until='networkidle')
    assert page.locator('html').get_attribute('lang') == ('en' if english else 'ru')
    assert page.locator('.site-language').get_attribute('hreflang') == ('ru' if english else 'en')
    page.wait_for_selector('#script>path')
    page.evaluate('document.fonts.ready')
    for w in [1440,1280,1024,901,860,720,640,414,390,360,320]:
        page.set_viewport_size({'width':w,'height':844})
        status=page.evaluate("""() => {
          const busy=[...document.querySelectorAll('h1,h2,.phrase,.small,.files>a,.switch,summary')];
          const clipped=busy.filter(el=>el.scrollWidth>el.clientWidth+1);
          return [document.documentElement.scrollWidth,clipped.map(el=>el.tagName+' '+el.className),
           document.querySelectorAll('a[href*="Pero-Arctic-Setup.exe"]').length,
           [...document.querySelectorAll('button,a,input')].filter(el=>el.offsetWidth &&
             !el.textContent.trim() && !el.getAttribute('aria-label')).length]
        }""")
        assert status == [w,[],2,0],(w,status)
    print("Layout and control names pass at 11 sizes")
    style = 'Style' if english else 'Почерк'
    if english:
        for _ in range(10):
            assert page.locator('#script path').count() and not page.locator('#missing').inner_text()
            page.locator('#next-font').click()
    page.locator('#phrase').fill('лето')
    for index in range(10):
        assert page.locator('#current').inner_text() == f'{style} {index+1} / 10'
        assert page.locator('#phrase').input_value() == 'лето'
        assert len(page.locator('#script path').get_attribute('d')) > 10
        assert not page.locator('#missing').inner_text()
        page.locator('#next-font').click()
    page.locator('#phrase').fill('☀')
    assert page.locator('#missing').inner_text()
    page.locator('#phrase').fill('первый снег')
    page.locator('#prev').focus()
    page.keyboard.press('Enter')
    assert page.locator('#current').inner_text() == f'{style} 10 / 10'
    page.locator('#next-font').click()
    for shot in ['handwriting','gallery','printing','editor']:
        page.locator(f'[data-shot="{shot}"]').click()
        page.locator('#enlarge').click()
        page.locator('#large-shot').evaluate('(img)=>img.decode()')
        assert page.locator('#zoom').is_visible()
        assert page.locator('#large-shot').get_attribute('src').endswith(shot+'.png')
        assert ('/en/' in page.locator('#large-shot').get_attribute('src')) == english
        page.keyboard.press('Escape')
        assert not page.locator('#zoom').is_visible()
    for summary in page.locator('summary').all():
        summary.click()
        assert summary.evaluate("el=>el.parentElement.open")
        summary.click()
    assert not errors, errors[:2]
    print('All fonts, missing glyph, zoom, keyboard, images, FAQ, console passed.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url',nargs='?',default='http://127.0.0.1:8896/')
    parser.add_argument('--cover',action='store_true')
    args=parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge',headless=True)
        try:
            for english in (False, True):
                page=browser.new_page(locale='en-US' if english else 'ru-RU',reduced_motion='reduce')
                verify(page, urljoin(args.url, 'en.html') if english else args.url, english)
                if args.cover:
                    cover(page, english)
                page.close()
        finally:
            browser.close()
