"""Verify live translation with a temporary profile, including the offline editor."""
from pathlib import Path
from playwright.sync_api import sync_playwright


WEB = 'http://127.0.0.1:8894/'
FILE = (Path(__file__).resolve().parents[1] / 'source/static/handwriting_studio.html').resolve().as_uri()


def exercise(browser, desktop):
    context = browser.new_context(locale='en-US', offline=not desktop,
        viewport={'width': 1366 if desktop else 390, 'height': 820})
    page = context.new_page()
    page.set_default_timeout(12000)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('dialog', lambda d: (errors.append(d.message), d.dismiss()))
    page.on('request', lambda r: errors.append(r.url) if r.url.startswith('http') and (
        not r.url.startswith(WEB) or r.url.endswith(('/unlock', '/command', '/connect', '/start-print'))) else None)
    response = page.goto(WEB if desktop else FILE)
    if desktop and response.headers.get('x-pero-isolated-test') != '1':
        raise RuntimeError('Run serve_page_test.py in an isolated profile')
    page.wait_for_function('window.builderLanguageReady && window.workshopGuideReady')
    picker = page.locator('#interface-language')
    picker.wait_for()
    assert picker.input_value() == 'en'
    assert picker.get_attribute('aria-label') == 'Interface language'
    assert page.evaluate('document.documentElement.lang') == 'en'
    assert [o.get_attribute('value') for o in picker.locator('option').all()] == ['ru', 'en']
    assert 'Pero' in page.title(), page.title()
    assert page.evaluate("peroT('Подключено: COM4 (Idle)')") == 'Connected: COM4 (Idle)'
    assert page.evaluate("peroT('Увеличить «Печать»')") == 'Increase “Print”'
    assert page.evaluate("peroT('Дополнить «Печать»')") == 'Add to “Печать”'
    assert page.evaluate("peroT('текст'.repeat(1000))") == 'текст'*1000
    if desktop:
        assert page.locator('#btn-unlock-print').is_disabled()
        assert 'Clear alarm' in page.locator('#btn-unlock-print').text_content()
        assert 'Emergency stop' in page.locator('#btn-stop-print').text_content()
        page.evaluate("""() => {
            window.selected = [];
            window.pywebview = {api:{
              interface_language: async v => { if (v) selected.push(v); return v || 'en'; },
              app_updates: async () => ({current:'1.0', enabled:true, latest:{
                version:'2.0', setup:96000, package:58000000,
                notes:['Добавлен выбор языка.'], notes_en:['Choose your interface language.']
              },checked:1700000000})
            }};
            window.dispatchEvent(new Event('pywebviewready'));
        }""")
        page.wait_for_function('window.peroUpdatesReady')
        page.locator('#updates-open').click()
        assert page.locator('#updates-title').inner_text() == 'Updates'
        assert page.locator('#updates-notes').inner_text() == 'Choose your interface language.'
        page.locator('#updates-close').click()
        page.locator('#main-nav [data-tab="font-creator"]').click()
        original = page.evaluate('window.app.editor.text')
    select = page.locator('#builder-language')
    assert select.locator('option').count() == 52
    assert 'German' in select.locator('[value="de"]').text_content()
    assert 'quick brown fox' in page.locator('#specimen-test-text').input_value()
    page.locator('#specimen-test-text').evaluate("""el => {
        el.value = 'Свой текст';
        el.dispatchEvent(new Event('input'));
    }""")
    select.select_option('de')
    page.evaluate("""() => {
        document.querySelector('#custom-font-name').value = 'Печать';
        const span = document.createElement('span');
        span.id = 'preserve-test';
        span.setAttribute('translate','no');
        span.textContent = 'Печать';
        document.body.append(span);
    }""")
    for value in ('ru', 'en', 'ru'):
        picker.select_option(value)
        assert page.evaluate('document.documentElement.lang') == value
        assert picker.get_attribute('aria-label') == ('Язык интерфейса' if value == 'ru' else 'Interface language')
        assert ('Немецкий' if value == 'ru' else 'German') in select.locator('[value="de"]').text_content()
        assert select.input_value() == 'de' and select.locator('option').count() == 52
        assert page.locator('#custom-font-name').input_value() == 'Печать'
        assert page.locator('#preserve-test').text_content() == 'Печать'
        assert page.locator('#specimen-test-text').input_value() == 'Свой текст'
        if desktop:
            assert page.evaluate('window.app.editor.text') == original
            assert ('Добавлен выбор языка.' if value == 'ru' else
                    'Choose your interface language.') in page.locator('#updates-notes').text_content()
    if desktop:
        page.wait_for_function("window.selected.length===3")
        assert page.evaluate('window.selected') == ['ru', 'en', 'ru']
    page.reload()
    page.wait_for_function('window.builderLanguageReady && window.workshopGuideReady')
    picker.wait_for()
    assert picker.input_value() == 'ru'
    assert select.input_value() == 'de'
    picker.select_option('en')
    assert picker.evaluate("el=>el.getBoundingClientRect().right<=innerWidth")
    assert not errors, errors[:2]
    context.close()
    print('Interface and alphabet, user data, persistence and live changes passed',
          'in the desktop editor' if desktop else 'in the offline workshop')


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            exercise(browser, True)
            exercise(browser, False)
        finally:
            browser.close()
