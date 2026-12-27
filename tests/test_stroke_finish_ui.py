"""Use only the isolated, physical-output-disabled backend on port 8898."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_ink_studio_ui import check_dialog


def test_finish(page,port,shots):
    response=page.goto(f'http://127.0.0.1:{port}/')
    assert response.headers.get('x-pero-isolated-test')=='1'
    page.wait_for_function('window.inkStudio && window.handwritingControlsReady && window.splitWriterReady')
    page.evaluate('''async ()=>{
      window.PeroI18n.select('ru');
      const state=editor.exportProjectState();
      Object.assign(state,{text:'Ищи щенка в роще. Ink 12345',fontId:'font_01',fontSize:5,
          images:[],formulas:[],graphs:[],sketches:[],tables:[],code_blocks:[],problemLayout:null});
      Object.assign(state.realism,{natural_typos:false,layout_seed:1777,variant_cycle:0,
          paragraph_styles:[],compact_lines:false,ink_studio:{}});
      for (const field of Object.keys(state.humanize)) if (typeof state.humanize[field]==='number') state.humanize[field]=0;
      delete state.realism.ink_ids;
      editor.importProjectState(state,false);
      editor.history.undoStack=[];editor.history.redoStack=[];
      await editor.flushCompilation();
    }''')
    if page.locator('#split-settings').is_visible() and not page.locator('#sidebar-category-hand').is_visible():
        page.locator('#split-settings').click()
    page.locator('#sidebar-category-hand').click()
    def open_dialog():
        if page.viewport_size['width']<800:
            page.locator('#ast-open').click()
            page.locator('#ast-ink').click()
        else:
            page.locator('#ink-studio-open').click()
        page.wait_for_selector('#ink-studio .ink-preview[aria-busy=false]')
    def ready():
        page.wait_for_selector('#ink-studio .ink-preview[aria-busy=false]')
    def image():
        return page.locator('#ink-studio canvas').evaluate('c=>c.toDataURL()')
    def doc_ink():
        return page.evaluate('''async ()=>{
            await editor.flushCompilation();
            const body=editor.buildCompilePayload();body.view_only=true;
            const reply=await fetch('/api/compile-document',{method:'POST',
                headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
            return (await reply.json()).editor_strokes;
        }''')
    base=doc_ink()
    assert base
    queries=[]
    page.on('request',lambda r:queries.append(r.url) if r.url.endswith('/api/document/ink-sample') else None)
    open_dialog()
    original=image()
    assert not page.locator('.ink-compare').is_visible()
    page.locator('#ink-finish summary').click()
    chance=page.locator('#ink-tail-chance')
    limit=page.locator('#ink-tail-limit-mm')
    gap=page.locator('#ink-stroke-gap-mm')
    assert (chance.input_value(),limit.input_value(),gap.input_value())==('0','0.7','0')
    chance.fill('100')
    gap.fill('1.01')
    assert page.locator('#ink-apply').is_disabled()
    assert page.locator('#ink-finish .ink-warning').is_visible()
    gap.fill('0.4')
    limit.fill('0.85')
    page.locator('#ink-stroke-gap-mm-range').press('ArrowRight')
    assert gap.input_value()=='0.41'
    ready()
    after=image()
    assert original!=after
    check_dialog(page,'#ink-studio',shots,'ink-finish-ru')
    changes=page.locator('#ink-studio .ink-changes').inner_text()
    assert 'Соединений' in changes,changes
    count=len(queries)
    page.locator('#ink-before').click()
    assert original==image()
    page.locator('#ink-zoom').click()
    enlarged=image()
    page.locator('#ink-after').click()
    assert enlarged!=image() and image()!=after
    page.locator('#ink-zoom').click()
    assert after==image()
    assert count==len(queries)
    page.locator('#ink-apply').click()
    changed=doc_ink()
    assert changed!=base
    settings=page.evaluate('editor.exportProjectState().realism.ink_studio')
    assert [settings[k] for k in ('tail_chance','tail_limit_mm','stroke_gap_mm')]==[100,.85,.41]
    page.evaluate('editor.history.undo()')
    assert doc_ink()==base
    page.evaluate('editor.history.redo()')
    assert doc_ink()==changed
    page.evaluate('''async ()=>{
        editor.importProjectState(JSON.parse(JSON.stringify(editor.exportProjectState())),false);
        await editor.flushCompilation();window.PeroI18n.select('en');
    }''')
    assert doc_ink()==changed
    page.emulate_media(color_scheme='dark')
    page.set_viewport_size(dict(width=390,height=750))
    open_dialog()
    assert page.locator('#ink-finish').evaluate('el=>el.open')
    assert page.locator('#ink-studio').evaluate("d=>getComputedStyle(d).colorScheme")=='dark'
    assert chance.input_value()=='100' and gap.input_value()=='0.41'
    assert page.get_by_role('slider',name='Remove tails, %').count()==1
    page.locator('#ink-sample').fill('Ищи щенка в роще. Ink 12345')
    ready()
    assert page.locator('#ink-before').is_enabled()
    check_dialog(page,'#ink-studio',shots,'ink-finish-en-small')
    page.locator('#ink-sample').fill('12345')
    ready()
    assert page.locator('#ink-before').is_disabled()
    assert 'No eligible' in page.locator('.ink-changes').inner_text()
    page.locator('#ink-reset').click()
    assert chance.input_value()=='0' and gap.input_value()=='0'
    page.keyboard.press('Escape')
    assert page.evaluate('editor.realism.ink_studio')==settings
    print('PASS RU/EN, wide/narrow, same-seed sample, zoom, invalid input, project, undo, redo')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8898)
    parser.add_argument('--shots',type=Path)
    args=parser.parse_args()
    if args.shots:args.shots.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            page=browser.new_page(locale='ru-RU',viewport={'width':1366,'height':912})
            page.set_default_timeout(10000)
            errors=[]
            page.on('pageerror',lambda e: errors.append(str(e)))
            test_finish(page,args.port,args.shots)
            assert not errors,errors
        finally:
            browser.close()
