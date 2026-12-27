"""Verify the onboarding flow against serve_page_test.py. No serial hardware."""
import argparse
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright


def verify_step(page, number, selector):
    card = page.locator('#studio-tour-card[data-step="' + str(number) + '"]')
    card.wait_for()
    page.wait_for_function('''selector => {
      const box = document.querySelector(selector)?.getBoundingClientRect();
      const ring = document.querySelector('#studio-tour-ring')?.getBoundingClientRect();
      return box && ring && Math.abs(box.x - ring.x - 3)<1.5 && Math.abs(box.y - ring.y - 3)<1.5;
    }''', arg=selector)
    sample = card.evaluate('''(card,selector) => {
      const t=document.querySelector(selector).getBoundingClientRect();
      const b=card.getBoundingClientRect();
      const onScreen=r=>r.left>=-1&&r.top>=-1&&r.bottom<=innerHeight+1&&r.right<=innerWidth+1;
      const distinct=t.right<=b.left || t.left>=b.right || t.bottom<=b.top || t.top>=b.bottom;
      const next=document.querySelector('#studio-tour-next').getBoundingClientRect();
      const usable=document.elementFromPoint(next.left+5,next.top+5)?.id==='studio-tour-next';
      return {pass:onScreen(t)&&onScreen(b)&&distinct&&usable&&card.scrollWidth<=card.clientWidth+1,
        target:t.toJSON(),card:b.toJSON(),usable,distinct};
    }''', selector)
    assert sample['pass'], (number, sample)
    assert card.get_by_role('button', name='×', exact=True).count() == 0
    assert card.get_by_role('button', name='Close' if page.locator('html').get_attribute('lang') == 'en' else 'Закрыть').count() == 1


def run(page, port, shots):
    requests = []

    def gate(route):
        path = urlparse(route.request.url).path
        if path == '/api/project/autosave':
            return route.fulfill(json={'success': False})
        if any(s in path for s in ('/connect', '/start-print', '/send', '/jog', '/stop-print', '/simulate-print',
                                    '/pause-print', '/resume-print', '/unlock', '/pen/', '/control/', '/calibrate')):
            requests.append(path)
            return route.abort()
        return route.continue_()

    page.route('**/api/**', gate)
    response = page.goto('http://127.0.0.1:' + str(port) + '/')
    assert response.headers.get('x-pero-isolated-test') == '1'
    page.wait_for_function('window.studioTour && window.editorRibbonReady && window.splitWriter?.child?.editor')
    page.evaluate('window.PeroI18n.select("ru")')
    assert not page.locator('#studio-tour-invite, #studio-tour-card, dialog[open]').count()
    print('PASS tour is only available on request')
    page.locator('#ribbon-tab-view').click()
    previous = page.evaluate('editor.text')
    page.locator('#ast-open').click()
    page.locator('#ast-tour').click()
    targets = ['#main-nav [data-tab="editor"]', '#text-font-toolbar', '#ribbon-tab-insert',
               '#ribbon-tab-layout', '#ast-open', '#main-nav [data-tab="visualizer"]', '#ast-calibration']
    for locale, width, height in [('ru',1366,900), ('en',390,750)]:
        if locale == 'en':
            page.set_viewport_size(dict(width=width, height=height))
            page.evaluate('window.PeroI18n.select("en")')
            page.keyboard.press('Control+Shift+k')
            page.locator('#ast-tour').click()
        for i, target in enumerate(targets, 1):
            verify_step(page, i, target)
            if shots and i in (2,7):
                page.screenshot(path=str(shots / ('tour-' + str(i) + '-' + locale + '.png')))
            if i == 7:
                page.locator('#studio-tour-back').click()
                verify_step(page, 6, targets[5])
                page.locator('#studio-tour-next').click()
                verify_step(page, 7, targets[6])
            page.locator('#studio-tour-next').click()
        assert not page.locator('#studio-tour-card, #studio-tour-ring, dialog[open]').count()
        assert page.locator('#ribbon-tab-view').get_attribute('aria-selected') == 'true'
        assert page.evaluate('editor.text') == previous
        print('PASS real targets, placement, accessible buttons, previous tab and text', locale)
    page.evaluate('studioTour.start()')
    page.keyboard.press('ArrowRight')
    verify_step(page, 2, targets[1])
    page.keyboard.press('Escape')
    assert not page.locator('#studio-tour-card').count()
    assert not requests, requests
    print('PASS keyboard navigation and zero machine requests')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8898)
    parser.add_argument('--shots', type=Path)
    options = parser.parse_args()
    if options.shots:
        options.shots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(locale='ru-RU', viewport=dict(width=1366, height=900))
            page.set_default_timeout(10000)
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            try:
                run(page, options.port, options.shots)
            finally:
                if errors:
                    print('Browser errors:', errors)
            assert not errors
        finally:
            browser.close()
