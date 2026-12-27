"""Paper and handwriting regression checks. Run serve_page_test.py on an isolated port."""
import argparse
from playwright.sync_api import sync_playwright
from test_ink_studio_ui import check_dialog


def check(page, port):
    response = page.goto(f'http://127.0.0.1:{port}/')
    assert response.headers.get('x-pero-isolated-test') == '1'
    page.wait_for_function('window.handwritingControlsReady && window.splitWriterReady && window.commandRibbonReady')
    page.select_option('#document-view-mode', 'split')
    page.wait_for_function('window.splitWriter.child')
    page.evaluate('editor.flushCompilation?.()')
    snap = """() => [editor.text,editor.fontId,editor.fontSize,editor.humanize.slant_degrees,
                       editor.realism.spacing_variation,editor.history.undoStack.length]"""
    before = page.evaluate(snap)
    posts = []
    page.on('request', lambda req: posts.append(req.url.split('/')[-1]) if req.method=='POST' else None)
    ready = '#ink-trial .trial-sheets[aria-busy=false]'
    page.click('#toolbar-ink-trial')
    page.wait_for_selector(ready)
    check_dialog(page, '#ink-trial', None, 'trial')
    assert page.is_disabled('#trial-apply')
    page.fill('#trial-phrase', '')
    assert page.is_disabled('#trial-apply')
    page.fill('#trial-phrase', 'Ветер в поле')
    page.fill('#trial-size','11')
    page.fill('#trial-angle','13')
    page.fill('#trial-space','32')
    page.wait_for_selector('#trial-apply:enabled')
    assert page.evaluate("""() => document.querySelector('#trial-before').toDataURL()
            !== document.querySelector('#trial-after').toDataURL()""")
    page.click('#trial-reset')
    page.wait_for_selector(ready)
    assert page.is_disabled('#trial-apply')
    page.fill('#trial-size','14')
    page.keyboard.press('Escape')
    page.wait_for_selector('#ink-trial',state='detached')
    assert page.evaluate(snap) == before
    assert 'ink-sample' in posts and not any('compile' in p or 'print' in p for p in posts),posts
    page.click('#toolbar-ink-trial')
    page.fill('#trial-size','11')
    page.fill('#trial-angle','13')
    page.fill('#trial-space','32')
    page.click('#trial-apply')
    page.wait_for_selector('#ink-trial',state='detached')
    assert page.evaluate(snap) == [before[0],before[1],11,13,32/30,before[5]+1]
    page.evaluate('editor.history.undo()')
    assert page.evaluate(snap) == before
    page.fill('#paragraph-first-indent','4')
    page.press('#paragraph-first-indent','Enter')
    assert page.evaluate('editor.realism.paragraph_indent') == 4
    page.click('#ribbon-tab-view')
    red = page.locator('#show-red-margins')
    old = red.is_checked()
    red.locator('..').click()
    assert red.is_checked()!=old and page.evaluate('editor.realism.paragraph_indent') == 4
    page.click('#ribbon-tab-home')
    if not page.is_visible('#sidebar-category-hand'):
        page.click('#split-settings')
    page.click('#sidebar-category-hand')
    headers = page.locator('#sidebar-panel-hand .accordion-header')
    assert headers.count() == 3
    for i in [0,1,2]:
        button = headers.nth(i)
        prior = button.get_attribute('aria-expanded')
        button.click()
        assert button.get_attribute('aria-expanded') != prior
        assert page.is_visible('#'+button.get_attribute('aria-controls')) == (prior=='false')
    page.click('#ribbon-tab-layout')
    page.fill('#paper-pitch','5')
    page.press('#paper-pitch','Enter')
    page.select_option('#paper-stride','1')
    page.click('#ribbon-tab-home')
    assert page.is_visible('#handwriting-guide-hint')
    page.click('#toolbar-ink-trial')
    page.fill('#trial-phrase','Доброе утро')
    page.fill('#trial-size','12')
    page.wait_for_selector('#trial-apply:enabled')
    assert '5 мм' in page.inner_text('#ink-trial .ink-note')
    page.click('#trial-cancel')
    page.evaluate('window.PeroI18n.select("en")')
    page.set_viewport_size(dict(width=390,height=785))
    page.click('#toolbar-ink-trial')
    page.wait_for_selector(ready)
    check_dialog(page, '#ink-trial', None, 'trial-small')
    assert page.inner_text('#trial-apply') == 'Apply to document'
    page.click('#trial-cancel')
    print('PASS trial, cancel, undo, independent indent, visibility, accordion, narrow EN')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8894)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge',headless=True)
        try:
            page = browser.new_page(locale='ru-RU',viewport=dict(width=1366,height=800))
            page.set_default_timeout(6000)
            errors = []
            page.on('pageerror',lambda e: errors.append(str(e)))
            check(page, args.port)
            assert not errors,errors
        finally:
            browser.close()
