"""Use the isolated serve_page_test.py backend only."""
import argparse
from playwright.sync_api import sync_playwright


def check(browser, port, language, width):
    with browser.new_context(locale=language, viewport={'width': width, 'height': 768}) as context:
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.set_default_timeout(9000)
        assert page.goto(f'http://127.0.0.1:{port}/').headers.get('x-pero-isolated-test') == '1'
        page.wait_for_function('window.splitWriterReady && window.handwritingCheck')
        page.evaluate('lang=>window.PeroI18n.select(lang)', language)
        page.select_option('#document-view-mode', 'split')
        page.wait_for_function('window.splitWriter.child')
        page.click('#ribbon-tab-check')
        page.wait_for_selector('#sidebar-panel-hand #paper-sample-open', state='attached')
        assert page.inner_text('#font-diagnostics') == ('Штрихи и дубли букв' if language == 'ru' else 'Strokes and duplicates')
        assert page.inner_text('#handwriting-page-check') == ('Высота и связки' if language == 'ru' else 'Height and joins')
        page.click('#split-settings')
        frame = page.frame_locator('#split-writer-frame')
        canvas = frame.locator('#document-canvas')
        narrow = width < 1200
        assert page.is_visible('#split-pin') == narrow
        if narrow:
            page.check('#split-pin')
            canvas.click(position={'x': 45, 'y': 45})
            assert page.is_visible('#split-pin')
            page.uncheck('#split-pin')
        canvas.click(position={'x': 45, 'y': 45})
        assert page.get_attribute('#split-settings', 'aria-expanded') == str(not narrow).lower()
        if not narrow:
            page.click('#split-settings')
            canvas.click(position={'x': 45, 'y': 45})
        page.wait_for_function('document.querySelector("#split-writer-frame").clientWidth > 420')
        previous_length = page.evaluate('editor.text.length')
        page.keyboard.type('Test')
        page.wait_for_function('n=>editor.text.length===n+4 && editor.text===splitWriter.child.editor.text', arg=previous_length)
        page.click('#handwriting-page-check')
        page.fill('#ink-minimum', '18')
        page.click('#handwriting-run-check')
        page.locator('.ink-finding button').first.click()
        page.wait_for_selector('#review-marker')
        assert page.locator('#handwriting-check-overlay > div').count() == 1
        page.evaluate("""() => {
            const ed = window.editor;
            ed.renderedStrokes = [[[1,2], [-3,2]], [[-4,2]], [[ed.pageWidth+1,ed.pageHeight-2]]];
            ed._textStrokeOffset=0;
            ed.documentLines=[{glyph_ranges:[{stroke_start:0,stroke_end:2}]}];
            ed.getBoundaryWarnings();
        }""")
        page.wait_for_selector('#review-locate')
        assert page.inner_text('#page-overflow-status') == ('За листом · 2' if language == 'ru' else 'Outside page · 2')
        assert page.locator('#ribbon-panel-check').evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        for n in (1, 2, 1):
            page.click('#review-locate')
            page.wait_for_function('n=>document.querySelector("#page-overflow-status").textContent.endsWith(n+" / 2")', arg=n)
        assert not errors, errors
        print('PASS review, locating issues, grouped overflow, inspector, editing', width, language)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8894)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            for locale, size in [('ru', 1024), ('en', 1024), ('en', 1366)]:
                check(browser, args.port, locale, size)
        finally:
            browser.close()
