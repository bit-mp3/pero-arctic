"""Visual transport regression. Requires serve_page_test.py on port 8894."""
from playwright.sync_api import sync_playwright


def exercise(browser, width, height, theme, locale):
    ctx = browser.new_context(viewport=dict(width=width, height=height), locale=locale)
    page = ctx.new_page()
    page.set_default_timeout(6500)
    errors, requests = [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('request', lambda req: requests.append(req.url) if req.method == 'POST' else None)
    response = page.goto("http://127.0.0.1:8894/")
    assert response.headers.get('x-pero-isolated-test') == '1'
    page.wait_for_function("window.app && window.arcticTools && document.querySelector('#print-origin-slot select')")
    page.evaluate("theme=>setStudioColors(null,null,theme)", theme)
    at = page.locator
    assert at('#pen-dock').is_hidden()
    at('#main-nav [data-tab=visualizer]').click()
    page.wait_for_function("visualizer?.strokes?.length && document.querySelector('#run-open')")
    assert at('#pen-dock').is_visible()

    def dock():
        boxes = []
        for name in ('start', 'pause', 'stop', 'unlock'):
            button = at(f'#btn-{name}-print')
            assert button.count() == 1
            assert button.evaluate("""e=>{
                const b=e.getBoundingClientRect();
                return b.top>=0 && b.left>=0 && b.bottom<=innerHeight+1 && b.right<=innerWidth+1 &&
                   e.clientWidth+1>=e.scrollWidth && e.clientHeight+1>=e.scrollHeight &&
                   e.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2));
            }"""), (width, name, button.bounding_box())
            boxes.append(button.bounding_box())
        return boxes

    first = dock()
    assert at('#btn-ink-ride').is_hidden()
    assert at('#print-more-button').inner_text().strip() == ('Ещё' if locale == 'ru-RU' else 'More')
    for section, target in (('pen-details','set-start-point'), ('job-settings','run-open'), ('stats','stat-draw-dist')):
        at(f'#print-{section} > summary').click()
        at('#'+target).scroll_into_view_if_needed()
        assert at('#'+target).is_visible() and first == dock()
    assert at('.print-scroll').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
    at('#print-more-button').click()
    at('#print-page-label').click()
    assert at('#btn-ink-ride').is_hidden()
    at('#print-more-button').click()
    at('#btn-ink-ride').click()
    assert at('#ink-ride').is_visible() and at('#sim-canvas').is_hidden()
    assert at('#ink-ride-mode option').count() == 3
    for mode in ('checkpoint','race','guess'):
        at('#ink-ride-mode').select_option(mode)
        at('#ink-ride-start').click()
        assert at('#ink-ride-hit').is_enabled()
        dock()
    at('#ink-ride-close').click()
    assert at('#print-more-button').evaluate('e=>e===document.activeElement')
    assert at('#sim-canvas').is_visible() and first == dock()
    assert not errors, errors[:2]
    assert not any(url.split('/')[-1] in ('start-print','stop-print','zero','jog','pen','pause-print','resume-print','unlock','command') for url in requests)
    print('PASS',width,theme,locale,'start y',first[0]['y'])
    ctx.close()


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            for w,h in ((1366,768), (1024,700), (390,790)):
                for theme, locale in (('material', 'ru-RU'), ('classic', 'en-US')):
                    exercise(browser, w, h, theme, locale)
        finally:
            browser.close()
