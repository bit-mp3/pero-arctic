"""Use the isolated serve_page_test.py backend on port 8898, not a live device."""
import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def check_dialog(page, selector, shots, name):
    dialog = page.locator(selector)
    assert dialog.is_visible()
    bounds = dialog.bounding_box()
    assert bounds['x'] >= -1 and bounds['x'] + bounds['width'] <= page.viewport_size['width'] + 1
    assert bounds['y'] >= -1 and bounds['y'] + bounds['height'] <= page.viewport_size['height'] + 1
    assert dialog.evaluate('''d => [d,...d.querySelectorAll('.ink-body,.ink-grid,.ink-mix-row,footer,.ink-roles')]
        .every(e=>e.scrollWidth<=e.clientWidth+1)'''), 'horizontal overflow'
    unnamed=dialog.evaluate('''d => [...d.querySelectorAll('input,select,textarea,button')].filter(e=>
        !(e.getAttribute('aria-label')||(e.tagName==='BUTTON'?e.textContent.trim():e.labels.length)))
        .map(e=>e.id||e.tagName)''')
    assert not unnamed,unnamed
    if shots:
        dialog.screenshot(path=str(shots / (name+'.png')))


def builder(page, offline, shots, lang):
    if not offline:
        page.locator('#main-nav [data-tab="font-creator"]').click()
    page.wait_for_function('window.builderAutosaveReady && window.inkStudio')
    sample=json.loads((Path(__file__).resolve().parents[1]/'source/fonts/font_01.json').read_text(encoding='utf-8'))['glyphs']
    page.evaluate('''shapes => {
        const b=window.fontStudio||window.fontBuilder;
        const ch=b.currentChar;
        b.fontData.glyphs[ch]={width:11,strokes:shapes[0]};
        b.fontData.glyphs[ch+'_v2']={width:14,strokes:shapes[1]};
        b.fontData.glyphs[ch+'_v3']={width:17,strokes:shapes[2]};
        b.renderTestPreview();
    }''',[sample[name]['strokes'] for name in ('а','а_v2','а_v3')])
    page.locator('#ink-positions-open').click()
    for role, value in [('start','3'),('middle','2'),('end','1'),('single','2')]:
        page.locator('#ink-role-'+role).select_option(value)
    check_dialog(page,'#ink-positions',shots,('offline' if offline else 'desktop')+'-variants-'+lang)
    page.locator('#ink-positions-apply').click()
    result=page.evaluate('''async () => {
        const b=window.fontStudio||window.fontBuilder;
        const ch=b.currentChar,chars=Array.from(ch+ch+ch+' '+ch);
        document.querySelector('#builder-test-sentence').value=chars.join('');
        b.renderTestPreview();
        await b.flushAutosave?.();
        return [chars.map((letter,i)=>window.inkStudio.previewGlyph(b,letter,chars,i,null)?.width||0),
            JSON.parse(localStorage.getItem('pero-builder-draft-v1')).font.glyphs[ch].word_positions];
    }''')
    assert result==[[17,14,11,0,14],dict(start=3,middle=2,end=1,single=2)],result
    page.locator('#ink-positions-open').click()
    page.locator('#ink-positions-reset').click()
    page.keyboard.press('Escape')
    page.locator('#ink-positions-open').click()
    assert page.locator('#ink-role-start').input_value()=='3'
    page.keyboard.press('Escape')


def test_desktop(page, server, shots):
    resp=page.goto(server)
    assert resp.headers.get('x-pero-isolated-test')=='1', 'Use the isolated test server'
    page.wait_for_function('window.inkStudio && window.handwritingCheck && window.handwritingControlsReady && window.builderAutosaveReady')
    page.evaluate('window.PeroI18n.select("ru")')
    if page.locator('#split-settings').is_visible() and not page.locator('#sidebar-category-hand').is_visible():
        page.locator('#split-settings').click()
    page.locator('#sidebar-category-hand').click()
    page.evaluate('''async ()=>{
        const s=editor.exportProjectState();s.text='使用简体中文，進行繁體中文排版。 $数学$';
        s.realism.ink_studio={};editor.importProjectState(s,false);await editor.flushCompilation();
    }''')
    page.locator('#ink-studio-open').click()
    page.locator('#ink-mix-add').click()
    page.locator('#ink-mix-add').click()
    page.locator('#ink-mix-percent-1').fill('90')
    assert page.locator('#ink-apply').is_disabled()
    assert page.locator('#ink-studio .ink-warning:visible').is_visible()
    page.locator('#ink-mix-percent-1').fill('30')
    page.locator('#ink-mix-percent-2').fill('20')
    page.locator('#ink-loops').fill('45')
    page.locator('#ink-tails').fill('32')
    page.locator('#ink-flow').fill('68')
    assert page.locator('#ink-flow-range').input_value()=='68'
    page.locator('#ink-digits').fill('122')
    page.locator('#ink-latin').fill('110')
    page.wait_for_selector('#ink-studio .ink-preview[aria-busy=false]')
    assert page.locator('#ink-studio canvas').evaluate('c=>c.width>500')
    assert '30' in page.locator('#ink-studio').aria_snapshot()
    check_dialog(page,'#ink-studio',shots,'ink-studio-ru')
    page.locator('#ink-cjk summary').click()
    entry=page.locator('#ink-cjk-terms')
    entry.fill('wrong punctuation!')
    assert page.locator('#ink-apply').is_disabled()
    entry.fill('北京大学\n北京大學\n北京大学')
    assert page.locator('#ink-apply').is_enabled()
    page.locator('#ink-cjk-suggest').click()
    words=entry.input_value().splitlines()
    assert all(v in words for v in ['北京大学','北京大學','中文']) and '数学' not in words
    assert len(words)>2 and len(words)==len(set(words))
    page.wait_for_selector('#ink-studio .ink-preview[aria-busy=false]')
    page.locator('#ink-cjk-clear').scroll_into_view_if_needed()
    check_dialog(page,'#ink-studio',shots,'ink-cjk-ru')
    page.locator('#ink-apply').click()
    result=page.evaluate('''async () => {
        const saved=JSON.parse(JSON.stringify(editor.exportProjectState()));
        const original=JSON.stringify(saved.realism.ink_studio);
        const legacy=JSON.parse(JSON.stringify(saved));
        delete legacy.realism.ink_studio;
        editor.importProjectState(legacy,false);
        const clean=!Object.keys(editor.realism.ink_studio).length;
        saved.text="Arctic 123, 123, 123. Тетрадь 123.";
        editor.importProjectState(saved,false);
        await editor.flushCompilation();
        return [clean,original===JSON.stringify(editor.realism.ink_studio),
                editor.buildCompilePayload().realism.ink_studio];
    }''')
    assert result[0:2]==[True,True] and result[2]['sizes']['digits']==122,result
    assert len(result[2]['mix'])==2 and result[2]['flow']==68
    assert result[2]['cjk_terms']==words
    page.locator('#ribbon-tab-check').click()
    page.locator('#handwriting-page-check').click()
    page.locator('#handwriting-run-check').click()
    page.wait_for_selector('#handwriting-review .ink-metrics')
    check_dialog(page,'#handwriting-review',shots,'ink-check-ru')
    page.keyboard.press('Escape')
    page.evaluate('window.PeroI18n.select("en")')
    page.locator('#ink-studio-open').click()
    page.wait_for_selector('#ink-studio .ink-preview[aria-busy=false]')
    assert page.locator('#ink-apply').inner_text()=='Apply to text'
    page.set_viewport_size({'width':390,'height':750})
    check_dialog(page,'#ink-studio',shots,'ink-studio-en-small')
    page.locator('#ink-cjk summary').click()
    assert entry.input_value().splitlines()==words
    page.locator('#ink-cjk-clear').scroll_into_view_if_needed()
    check_dialog(page,'#ink-studio',shots,'ink-cjk-en-small')
    page.locator('#ink-cjk-clear').click()
    assert entry.input_value()==''
    page.locator('#ink-reset').click()
    assert page.locator('#ink-digits').input_value()=='100'
    assert page.locator('#ink-flow').input_value()=='0'
    assert page.locator('#ink-flow-range').input_value()=='0'
    page.keyboard.press('Escape')
    assert page.evaluate('editor.realism.ink_studio.sizes.digits')==122
    assert page.evaluate('editor.realism.ink_studio.flow')==68
    assert page.evaluate('editor.realism.ink_studio.cjk_terms')==words
    page.set_viewport_size({'width':1440,'height':960})
    builder(page,False,shots,'en')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8898)
    parser.add_argument('--shots',type=Path)
    options=parser.parse_args()
    if options.shots:
        options.shots.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            for offline in (False,True):
                ctx=browser.new_context(locale='ru-RU',viewport={'width':1366,'height':900},offline=offline)
                try:
                    page=ctx.new_page()
                    page.set_default_timeout(12000)
                    errors=[]
                    page.on('pageerror',lambda e: errors.append(str(e)))
                    if offline:
                        page.goto((Path(__file__).resolve().parents[1]/'source/static/handwriting_studio.html').as_uri())
                        builder(page,True,options.shots,'ru')
                    else:
                        test_desktop(page,'http://127.0.0.1:'+str(options.port)+'/',options.shots)
                    assert not errors,errors
                    print('PASS', 'offline' if offline else 'desktop', 'handwriting controls')
                finally:
                    ctx.close()
        finally:
            browser.close()
