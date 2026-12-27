"""UI test using the isolated server. No serial command may leave this browser."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright


def exercise(browser, width, height, theme, folder, language):
    ctx = browser.new_context(viewport=dict(width=width, height=height), locale=language)
    page = ctx.new_page()
    page.set_default_timeout(10000)
    errors, dialogs = [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('dialog', lambda d: (dialogs.append(d.message), d.accept()))
    response = page.goto("http://127.0.0.1:8894/")
    assert response.headers.get("x-pero-isolated-test") == "1"
    page.wait_for_function("window.printSafetyReady && window.app && window.controller && window.visualizer")
    page.evaluate("theme=>setStudioColors(null,null,theme)", theme)
    page.locator('#main-nav [data-tab="visualizer"]').click()
    english = language == 'en-US'
    assert page.locator('#interface-language').input_value() == language[:2]
    clear = page.locator('#btn-unlock-print')
    stop = page.locator('#btn-stop-print')
    clear.wait_for()
    assert clear.count() == 1 and clear.is_disabled()
    page.evaluate(r"""() => {
      const original = window.fetch;
      window.calls = [];
      window.statusUpdate = app.handleStatusUpdate.bind(app);
      app.handleStatusUpdate = () => {};
      window.setDevice = (connected, state='Alarm') => statusUpdate({connected, port:'TEST', state});
      if (app.ws) app.ws.onmessage = null;
      window.fetch = async (input, options) => {
        let path = new URL(input, location.href).pathname;
        if (options?.method === 'POST' && /^\/api\/(unlock|stop-print|resume-print|pause-print|start-print|command|connect|zero|jog|pen|reset|return-zero)$/.test(path)) {
          calls.push(path);
          await new Promise(resolve => window.finishMock = success =>
            resolve({success}) );
          return new Response(JSON.stringify({success:!window.rejectUnlock,released:true,error:'Контроллер не подтвердил команду.'}),
            {status:window.rejectUnlock?409:200,headers:{'Content-Type':'application/json'}});
        }
        return original(input,options);
      };
      setDevice(true);
      visualizer.updateProgress({streaming:true,paused:false,total:6,completed:0,percent:0});
    }""")
    assert clear.is_disabled() and stop.is_enabled()
    page.evaluate("visualizer.updateProgress({streaming:true,paused:true,total:6,completed:0,percent:0})")
    assert clear.is_disabled()
    stop.click()
    assert clear.is_disabled() and stop.is_disabled()
    assert page.evaluate('calls') == ['/api/stop-print']
    page.evaluate("visualizer.updateProgress({streaming:true,paused:true})")
    page.evaluate("finishMock(true)")
    page.wait_for_function("!visualizer._stoppingPrint")
    page.evaluate("visualizer.updateProgress({streaming:true,paused:true})")
    assert page.evaluate("!visualizer.isStreaming && !visualizer.isPaused")
    assert clear.is_disabled() and 'Sleep' in clear.get_attribute('title')
    page.evaluate("document.getElementById('btn-unlock-print').click()")
    assert page.evaluate('calls') == ['/api/stop-print']
    page.evaluate("setDevice(true, 'Alarm')")
    assert clear.is_enabled()
    assert clear.inner_text().strip() == ('Clear alarm' if english else 'Снять аварию')
    for at_game in [False, True, False]:
        if at_game:
            assert not page.locator('#btn-ink-ride').is_visible()
            page.locator('#print-more-button').click()
            page.locator('#btn-ink-ride').click()
            assert not page.locator('#print-more').evaluate('el=>el.open')
            assert page.locator('.print-dock #btn-stop-print').is_visible()
        elif page.locator('#ink-ride').is_visible():
            page.locator('#ink-ride-close').click()
        clear.scroll_into_view_if_needed()
        a, b = stop.bounding_box(), clear.bounding_box()
        assert a and b and 0 <= b['y']-a['y']-a['height'] <= 12, (a, b)
        assert abs(b['x']-a['x']) <= 1 and abs(b['width']-a['width']) <= 1, (a, b)
        assert clear.evaluate("el=>el.scrollWidth <= el.clientWidth+1")
        if folder and not at_game:
            folder.mkdir(parents=True, exist_ok=True)
            page.locator('.print-actions').screenshot(path=str(folder / f'control-{width}-{language}.png'))
    clear.click()
    assert clear.is_disabled() and page.locator('#btn-unlock').is_disabled()
    page.evaluate("document.getElementById('btn-unlock-print').click()")
    assert page.evaluate('calls') == ['/api/stop-print','/api/unlock']
    page.evaluate("finishMock(true)")
    page.wait_for_function("s=>document.getElementById('print-unlock-status').textContent.includes(s)",
                           arg='confirmed' if english else 'подтвердил')
    assert page.evaluate("visualizer.cancelledByUser && !visualizer.isStreaming")
    assert not dialogs
    page.evaluate("window.rejectUnlock=true")
    clear.click()
    page.evaluate("finishMock(false)")
    page.wait_for_function("s=>document.getElementById('print-unlock-status').textContent.includes(s)",
                           arg='did not confirm' if english else 'не подтверждено')
    assert dialogs == ['The controller did not acknowledge the command.' if english else 'Контроллер не подтвердил команду.'], dialogs
    assert page.evaluate("calls") == ['/api/stop-print','/api/unlock','/api/unlock']
    page.evaluate("setDevice(false)")
    assert clear.is_disabled()
    assert not errors, errors
    ctx.close()
    print('Stop, sleep, explicit unlock, disabled states, controller error and game passed', width, theme, language)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--shots', type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            for w,h,theme in [(1366,800,'material'), (1000,700,'classic')]:
                for language in ('ru-RU', 'en-US'):
                    exercise(browser,w,h,theme,args.shots,language)
        finally:
            browser.close()
