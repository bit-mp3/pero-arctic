"""Exercise the real dialog with a simulated future release, without leaving the test editor."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright


BRIDGE = """() => {
    window.eventsFromUpdates = [];
    const release = {version:'1.8.76.112',setup:80896,package:73850000,notes:[
      'В конструкторе появился выбор алфавита для 52 языков.',
      'Схема «ма» показывает, как соединить буквы через вход и выход.',
      'Сохранённые варианты букв остаются на месте при смене языка.'
    ]};
    let data = {current:'1.8.76.111', enabled:true, latest:null, checked:0, notify:false,
                suppressed:false, checking:false, error:'', personal:false};
    window.pywebview = {api:{
      workshop_language:async(code)=>code||'tr',
      app_updates:async(action, selected)=>{
        eventsFromUpdates.push([action,selected]);
        data.error=''; data.opened=false;
        if (action==='auto'||action==='manual') {
          if (window.holdResponse) await new Promise(resolve=>window.releaseResponse=resolve);
          if(window.failCheck) return {...data,error:'offline', notify:false};
          data.latest=window.noNewRelease?null:release;
          data.checked=Math.floor(Date.now()/1000);
        }
        if (action==='later'||action==='skip'||action==='download') data.suppressed=true;
        if (action==='download') data.opened=true;
        if (action==='disable'||action==='enable') data.enabled=action==='enable';
        data.notify=!!data.latest && !data.suppressed && data.enabled;
        return structuredClone(data);
      }
    }};
    window.dispatchEvent(new Event('pywebviewready'));
}"""


def exercise(browser, folder, wide=True):
    context = browser.new_context(locale='ru-RU', viewport={'width':1400 if wide else 1000, 'height':910 if wide else 700})
    page = context.new_page()
    page.set_default_timeout(12000)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('request', lambda r: errors.append('external request') if r.url.startswith('http')
            and not r.url.startswith('http://127.0.0.1:8894/') else None)
    response = page.goto('http://127.0.0.1:8894/')
    if response.headers.get('x-pero-isolated-test') != '1':
        raise RuntimeError('Run serve_page_test.py in an isolated profile')
    page.wait_for_function('window.builderLanguageReady && window.app?.sessionRestored !== undefined')
    assert not page.locator('#updates-open').count()
    page.evaluate('window.holdResponse=true')
    page.evaluate(BRIDGE)
    page.wait_for_function('window.peroUpdatesReady && window.peroAlphabetLinked')
    assert page.evaluate('fontBuilder.alphabet.id') == 'tr'
    page.wait_for_function("typeof window.releaseResponse==='function'")
    page.evaluate("""() => {
       window.visualizer.isPaused=true;
       window.holdResponse=false;
       releaseResponse();
    }""")
    page.wait_for_timeout(1700)
    assert not page.locator('#updates-notice').is_visible()
    assert not page.locator('#updates-dialog').is_visible()
    page.evaluate('window.visualizer.isPaused=false')
    page.locator('#updates-notice').wait_for()
    assert page.evaluate("eventsFromUpdates.map(v=>v[0])") == ['state','auto']
    page.evaluate("window.dispatchEvent(new Event('pywebviewready'))")
    assert page.locator('#updates-open').count() == 1
    assert page.evaluate("""() => {
       const b=document.querySelector('#updates-open').getBoundingClientRect();
       return b.width>=30&&b.height>=30&&b.left>0&&b.right<innerWidth &&
         document.getElementById('top-bar').scrollWidth <= innerWidth+1;
    }""")
    if folder:
        folder.mkdir(parents=True,exist_ok=True)
        page.screenshot(path=str(folder / ('notice-wide.png' if wide else 'notice-small.png')))
    page.locator('#updates-review').click()
    dialog = page.locator('#updates-dialog')
    assert dialog.is_visible() and not page.locator('#updates-notice').is_visible()
    assert '1.8.76.112' in page.locator('#updates-summary').inner_text()
    assert page.locator('#updates-notes li').count() == 3
    assert page.evaluate("""() => [...document.querySelectorAll('#updates-dialog,#updates-dialog .updates-actions,.updates-scroll')]
        .every(x=>x.scrollWidth<=x.clientWidth+1)""")
    if folder:
        dialog.screenshot(path=str(folder / ('updates.png' if wide else 'updates-small.png')))
    if wide:
        page.locator('#updates-details').click()
        page.locator('#updates-download').click()
        assert 'браузер' in page.locator('#updates-status').inner_text()
        assert page.evaluate('eventsFromUpdates.slice(-2)') == [['details','1.8.76.112'],['download','1.8.76.112']]
        page.keyboard.press('Escape')
        page.wait_for_function("document.activeElement?.id==='updates-open'")
    else:
        page.locator('#updates-skip').click()
        assert page.evaluate('eventsFromUpdates.at(-1)') == ['skip','1.8.76.112']
    assert not dialog.is_visible()
    page.locator('#updates-open').click()
    page.locator('#updates-enabled').uncheck()
    page.evaluate("window.failCheck=true")
    page.locator('#updates-check').click()
    page.wait_for_function("document.querySelector('#updates-status').textContent.includes('GitHub')")
    page.evaluate("window.failCheck=false;window.noNewRelease=true")
    page.locator('#updates-check').click()
    assert 'Новых версий нет' in page.locator('#updates-summary').inner_text()
    assert not page.locator('#updates-release').is_visible()
    assert not page.locator('#updates-enabled').is_checked()
    page.locator('#updates-close').click()
    assert not errors, errors
    context.close()
    print('Release notice, pause, keyboard, offline, settings, actions passed', 'wide' if wide else 'small')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--shots', type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            for wide in (True, False):
                exercise(browser, args.shots, wide)
        finally:
            browser.close()
