"""Only use serve_page_test.py. The command search must not dispatch machine actions."""
from playwright.sync_api import sync_playwright
from urllib.parse import urlparse


def run(browser, width, locale, theme):
    ctx = browser.new_context(viewport=dict(width=width,height=768), locale=locale)
    page = ctx.new_page()
    page.set_default_timeout(10000)
    errors, unexpected = [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('dialog', lambda d: (errors.append(d.message), d.dismiss()))

    def guard(route):
        path = urlparse(route.request.url).path
        if any(segment in path for segment in ['/unlock', '/jog','/send','/control/', '/connect', '/start-print','/stop-print','/zero','/pen/']):
            unexpected.append(path)
            return route.abort()
        return route.continue_()
    page.route('**/api/**',guard)
    assert page.goto('http://127.0.0.1:8894/').headers.get('x-pero-isolated-test')=='1'
    page.wait_for_function('window.splitWriterReady && window.arcticTools?.list().length>=42 && document.getElementById("font-fit-open")')
    assert page.evaluate('arcticTools.list().some(item=>item.id==="file-export")')
    page.evaluate('t=>setStudioColors(null,null,t)',theme)
    page.evaluate('lang=>window.PeroI18n.select(lang)',locale[:2])
    page.wait_for_function('lang=>document.documentElement.lang===lang',arg=locale[:2])
    find = page.locator('#ast-find')
    key = page.keyboard.press
    def open_hub():
        key('Control+Shift+k')
        find.wait_for()
        assert find.evaluate("el=>el===document.activeElement")
    def lookup(query, target):
        find.fill(query)
        assert page.locator('.ast-choice').first.get_attribute('id')=='ast-'+target,query
        key('Enter')
        page.locator('#ast-hub').wait_for(state='detached')
    assert page.locator('#project-file-menu .file-versions button').count()==4
    assert not page.locator('#ribbon-panel-check .command-more, #studio-tour-invite').count()
    page.click('#ribbon-tab-check')
    assert set(page.locator('#ribbon-panel-check button:visible:not(#review-locate)').evaluate_all(
        'buttons=>buttons.map(b=>b.id)')) == {
        'refresh-letter-variants','font-diagnostics','handwriting-page-check',
        'document-preflight','document-print-changes'}
    assert page.locator('#sidebar-panel-hand #paper-sample-open').count()==1
    original=page.evaluate('editor.text')
    open_hub()
    assert page.locator('#ast-hub').evaluate("""d=>[d,d.querySelector('.ast-filter'),d.querySelector('.ast-links')].every(e=>e.scrollWidth<=e.clientWidth+1)""")
    # Check every title exposed by the categories, including ribbon destinations.
    issues=page.evaluate("""() => {
      const field=document.querySelector('#ast-find'),scope=document.querySelector('#ast-scope');
      const all=new Map(),bad=[];
      for(const option of scope.options){
        if(option.value==='recent')continue;
        scope.value=option.value;scope.dispatchEvent(new Event('change'));
        for(const b of document.querySelectorAll('.ast-choice'))all.set(b.id,b.querySelector('strong').innerText);
      }
      if(all.size<90)bad.push(all.size);
      for(const [id,title] of all){
        field.value=title;
        field.dispatchEvent(new Event('input'));
        if(document.querySelector('.ast-choice')?.id!==id)bad.push([id,title]);
      }
      return bad;
    }""")
    assert not issues,issues
    # Verify both sets of full names with each interface language.
    for lang in ['en','ru']:
        page.evaluate('l=>window.PeroI18n.select(l)',lang)
        issues=page.evaluate("""() => {
          const field=document.querySelector('#ast-find'),bad=[];
          for (const {title,id} of arcticTools.list()) {
            field.value=title;
            field.dispatchEvent(new Event('input'));
            if(document.querySelector('.ast-choice')?.id!=='ast-'+id)bad.push([id,title]);
          }
          return bad;
        }""")
        assert not issues,issues
    page.evaluate('l=>window.PeroI18n.select(l)',locale[:2])
    find.fill('bcnjhbz')
    assert page.locator('#ast-document-history').is_visible()
    find.fill('xyz_nothing_123')
    key('Enter')
    assert find.input_value()=='xyz_nothing_123'
    key('Escape')
    assert find.input_value()==''
    if page.is_visible('#ast-scope'):
        page.select_option('#ast-scope','1')
    else:
        page.click('.ast-scope-bar button[value="1"]')
    find.fill('история')
    assert page.locator('#ast-document-history').is_visible()
    key('ArrowDown')
    assert page.evaluate('document.activeElement.id')=='ast-document-history'
    key('ArrowUp')
    assert find.evaluate("el=>document.activeElement===el")
    for query,target in [('диагностика почерка','font-diagnostics'),('проверка почерка','handwriting-page-check'),
                         ('подробный отчёт','document-preflight'),
                         ('тестовый лист','font-test-sheet'),('размер и варианты','font-fit-open'),
                         ('точность времени','document-timing'),('история','document-history'),
                         ('проверить листы','document-preflight'),('что изменилось','document-print-changes'),
                         ('резервная копия','user-backup-open'),('готовые задания','prepared-jobs-open')]:
        lookup(query,target)
        page.wait_for_selector('dialog[open]:not(#ast-hub)')
        key('Escape')
        page.wait_for_selector('dialog[open]',state='detached')
        open_hub()
    lookup('левое поле','paper-margin-left')
    page.wait_for_function("document.activeElement.id==='paper-margin-left'")
    open_hub()
    lookup('красная строка','paragraph-first-indent')
    page.wait_for_function("document.activeElement.id==='paragraph-first-indent'")
    open_hub()
    lookup('снять аварию','btn-unlock-print')
    page.wait_for_selector('#btn-unlock-print.ast-located')
    open_hub()
    lookup('поднять перо','btn-pen-up')
    page.wait_for_selector('#btn-pen-up.ast-located')
    assert page.evaluate('editor.text')==original
    assert not unexpected,unexpected
    assert not errors,errors
    print('PASS registry, old names, commands, focus and safety',width,locale,theme,flush=True)
    ctx.close()


if __name__=='__main__':
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            for case in [(1366,'ru-RU','material'),(1024,'en-US','classic'),(390,'ru-RU','classic')]:
                run(browser,*case)
        finally:
            browser.close()
