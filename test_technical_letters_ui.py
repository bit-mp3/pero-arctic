"""Exercise only an isolated serve_page_test.py test instance."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright


def snap(page, selector, shots, name):
    node = page.locator(selector)
    assert node.is_visible()
    bounds = node.bounding_box()
    assert bounds['x']>=-1 and bounds['x']+bounds['width']<=page.viewport_size['width']+1
    assert bounds['y']>=-1 and bounds['y']+bounds['height']<=page.viewport_size['height']+1
    if shots:node.screenshot(path=str(shots / (name+'.png')))
    dimensions=node.evaluate('''d => {
        const body=d.querySelector('.tools-body');
        return [d.scrollWidth-d.clientWidth,body.scrollWidth-body.clientWidth,
          [...d.querySelectorAll('button')].filter(b=>!b.getAttribute('aria-label')&&!b.textContent.trim()).map(b=>b.id)]
    }''')
    assert dimensions[0]<=1 and dimensions[1]<=1 and not dimensions[2],dimensions


def test(page,port,shots):
    response=page.goto('http://127.0.0.1:'+str(port)+'/')
    assert response.headers.get('x-pero-isolated-test')=='1'
    page.wait_for_function('window.technicalLetters && window.documentTools && window.fontToolbarReady && window.splitWriter?.child?.editor')
    page.evaluate('''async () => {
        PeroI18n.select('ru'); splitWriter.flush();
        const doc=editor.exportProjectState();doc.text='';doc.sketches=[];
        editor.importProjectState(doc,false);await editor.flushCompilation();
    }''')
    before=page.evaluate('editor.fontId')
    def open_tool():
        page.locator('#ast-open').click()
        page.locator('#ast-lettering').click()
        page.locator('#tech-apply:enabled').wait_for()

    def ready():
        page.locator('#tech-apply:enabled').wait_for()
    open_tool()
    page.locator('#tech-text').fill('Сечение A-A\n2 отв. ⌀12 H7')
    page.locator('#tech-style-15').click()
    page.locator('#tech-border').check()
    page.locator('#tech-align').select_option(value='center')
    ready()
    assert page.locator('#tech-slant').input_value()=='15'
    assert 'Высота букв' in page.locator('#ast-technical').aria_snapshot()
    snap(page,'#ast-technical',shots,'technical-label')
    page.locator('#tech-sheet').click()
    page.wait_for_function("document.querySelector('#technical-sheet img')?.naturalWidth>0")
    snap(page,'#technical-sheet',shots,'technical-specimen')
    with page.expect_download() as save:
        page.locator('#technical-save-sheet').click()
    source=save.value.path().read_text(encoding='utf-8')
    assert '<path ' in source and '<text' not in source and 'mm"' in source
    if shots:(shots/'Arctic-Draft-sheet.svg').write_text(source,encoding='utf-8')
    page.locator('#technical-sheet header button').click()
    page.locator('#tech-center').click()
    assert page.locator('#tech-page').get_attribute('aria-pressed')=='true'
    page.locator('#tech-proof').click()
    page.locator('#tech-x').fill('20')
    page.locator('#tech-y').fill('30')
    page.locator('#tech-apply').click()
    page.locator('#ast-technical').wait_for(state='detached')
    first=page.evaluate('''async () => {
        await editor.flushCompilation();
        const saved=editor.exportProjectState();
        editor.importProjectState(saved,false);await editor.flushCompilation();
        editor.selectedSketchId=editor.sketches.at(-1).id;
        return editor.getSelectedSketch();
    }''')
    assert first['vector']['type']=='technical' and first['vector']['settings']['border']
    assert first['x']==20 and first['y']==30 and first['page']==0
    assert page.evaluate('editor.fontId')==before
    print('PASS Russian UI, specimen SVG, page positioning, project round-trip')
    open_tool()
    assert page.locator('#tech-text').input_value()=='Сечение A-A\n2 отв. ⌀12 H7'
    page.locator('#tech-text').fill('ABC 🙂')
    page.locator('#ast-technical .tools-error').wait_for()
    assert page.locator('#tech-apply').is_disabled()
    page.locator('#tech-text').fill('ӘҒҚҢӨҰҮҺІ')
    page.locator('#tech-height').fill('3.5')
    page.locator('#tech-x').fill('210')
    page.locator('#ast-technical .tools-error').wait_for()
    assert page.locator('#tech-apply').is_disabled()
    page.locator('#tech-x').fill('20')
    ready()
    page.locator('#tech-apply').click()
    page.locator('#ast-technical').wait_for(state='detached')
    assert page.evaluate('editor.sketches.length')==1
    assert page.evaluate('editor.sketches[0].vector.settings.text')=='ӘҒҚҢӨҰҮҺІ'
    page.evaluate('editor.history.undo()')
    assert page.evaluate('editor.sketches[0].vector.settings.text')==first['vector']['settings']['text']
    print('PASS missing symbol and page bounds guard, Kazakh edit and undo')
    page.evaluate("window.PeroI18n.select('en')")
    page.set_viewport_size(dict(width=390,height=750))
    open_tool()
    assert 'Cap height' in page.locator('#ast-technical').aria_snapshot()
    snap(page,'#ast-technical',shots,'technical-mobile')
    page.locator('#ast-technical summary').click()
    with page.expect_download() as export:
        page.locator('#tech-save-font').click()
    font=json.loads(export.value.path().read_text(encoding='utf-8'))
    assert len(font['glyphs'])>=285 and 'id' not in font
    prior=page.evaluate('Array.from(document.querySelector("#font-select").options,o=>o.value)')
    page.locator('#tech-add-font').click()
    page.wait_for_function("n=>document.querySelector('#font-select').options.length===n+1",arg=len(prior))
    assert page.evaluate('editor.fontId')==before
    current=page.evaluate('Array.from(document.querySelector("#font-select").options,o=>o.value)')
    assert set(prior)<set(current) and next(iter(set(current)-set(prior))).startswith('draft_')
    print('PASS narrow English UI, JSON and isolated gallery copy, original selection unchanged')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8898)
    parser.add_argument('--shots',type=Path)
    options=parser.parse_args()
    if options.shots:options.shots.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            page=browser.new_page(locale='ru-RU',viewport={'width':1366,'height':1000})
            page.set_default_timeout(10000)
            errors=[]
            page.on('pageerror',lambda error: errors.append(str(error)))
            try:test(page,options.port,options.shots)
            finally:
                if errors:print('Browser errors:',errors)
            assert not errors
        finally:
            browser.close()
