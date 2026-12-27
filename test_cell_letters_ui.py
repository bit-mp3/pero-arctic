"""Use only a loopback, isolated serve_page_test.py instance with hardware off."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_technical_letters_ui import snap


def test(page, port, shots):
    response = page.goto('http://127.0.0.1:'+str(port)+'/')
    assert response.headers.get('x-pero-isolated-test') == '1'
    page.wait_for_function('window.ArcticCells && window.arcticOrigin && window.fontToolbarReady && window.splitWriter?.child?.editor')
    prior = page.evaluate('''async () => {
        PeroI18n.select('ru'); splitWriter.flush();
        const doc=editor.exportProjectState();doc.text='';doc.sketches=[];
        doc.pagePreset='A4';doc.pageWidth=210;doc.pageHeight=297;
        doc.fontId='font_01';doc.gridType='squared';
        Object.assign(doc.gridSettings,{writeOnLines:true,cellMm:5.5,rowStride:2,firstRule:3});
        editor.importProjectState(doc,false);await editor.flushCompilation();
        return [editor.fontId,editor.gridSettings.cellMm,editor.text];
    }''')
    assert prior == ['font_01', 5.5, ''], prior
    def ready():
        page.locator('#cl-apply:enabled').wait_for()

    def open_tool():
        page.locator('#ast-open').click()
        page.locator('#ast-cells').click()
        ready()

    def submit():
        ready()
        page.locator('#cl-apply').click()
        page.locator('#ast-cell-block').wait_for(state='detached')
        page.evaluate('editor.flushCompilation()')

    def close():
        page.locator('#ast-cell-block header button').click()
        page.locator('#ast-cell-block').wait_for(state='detached')

    def coords(fraction):
        return page.evaluate('''f=>{
            const s=editor.getSelectedSketch(),r=editor.canvas.getBoundingClientRect();
            const k=editor.zoomFactor*editor.scale,u=editor.showRuler?editor.rulerSize:0;
            return [r.left+u+(s.x+f*s.width)*k,r.top+u+(s.y+f*s.height)*k,k];
        }''', fraction)

    open_tool()
    assert 'Начертание' in page.locator('#ast-cell-block').aria_snapshot()
    assert page.locator('#cl-step').input_value() == '5.5'
    assert page.locator('#cl-stride').input_value() == '2'
    assert page.locator('#cl-y').input_value() == '3'
    page.locator('#cl-practice').click()
    page.locator('#cl-x').fill('4')
    ready()
    snap(page,'#ast-cell-block',shots,'cell-practice')
    page.locator('#cl-text').fill('А🙂Б')
    page.locator('#ast-cell-block .tools-error').wait_for()
    assert '🙂' in page.locator('#ast-cell-block .tools-error').inner_text()
    assert page.locator('#cl-apply').is_disabled()
    page.locator('#cl-practice').click()
    page.locator('#cl-step').fill('6')
    ready()
    assert 'отличается' in page.locator('#ast-cell-block .ast-note').inner_text()
    page.locator('#cl-page-step').click()
    ready()
    assert page.locator('#cl-step').input_value() == '5.5'
    page.locator('#cl-y').fill('52')
    assert page.locator('#cl-apply').is_disabled()
    page.locator('#cl-y').fill('3')
    submit()
    result = page.evaluate('''async () => {
        const doc=editor.exportProjectState();
        editor.importProjectState(JSON.parse(JSON.stringify(doc)),false);await editor.flushCompilation();
        editor.selectedSketchId=editor.sketches.at(-1).id;editor.render();
        return editor.getSelectedSketch();
    }''')
    assert result['x']==16.5 and result['y']==11
    assert result['width']==66 and result['height']==27.5, result['height']
    assert result['vector']['type']=='cell-letters' and not result['vector']['settings']['grid']
    assert [result['orig_width'], result['orig_height']]==[66,27.5]
    assert page.evaluate('[editor.fontId,editor.gridSettings.cellMm,editor.text]') == prior
    print('PASS Russian UI, page step and first rule, missing sign and bounds guards, project round-trip')

    x,y,scale=coords(.5)
    page.mouse.dblclick(x,y)
    ready()
    assert page.locator('#cl-text').input_value() == result['vector']['settings']['text']
    assert page.locator('#cl-copy').is_disabled()
    page.locator('#cl-codes').click()
    page.locator('#cl-grid').check()
    ready()
    assert page.locator('#cl-density').input_value()=='2'
    snap(page,'#ast-cell-block',shots,'cell-codes')
    page.locator('#cl-page').click()
    page.locator('#cl-proof').click()
    ready()
    assert page.locator('#cl-copy').is_enabled()
    page.locator('#cl-x').fill('4')
    page.locator('#cl-y').fill('6')
    submit()
    obj = page.evaluate('editor.sketches[0]')
    assert obj['y']==27.5 and obj['id']==result['id']
    assert obj['vector']['settings']['density']==2 and obj['vector']['settings']['grid']
    assert obj['vector']['settings']['kind']=='draft' and obj['width']==44
    assert obj['strokes'][-1]==[[0,16.5],[44,16.5]]
    page.evaluate('editor.history.undo()')
    assert page.evaluate('editor.sketches[0]') == result
    page.evaluate('''async () => {
        editor.history.redo();await editor.flushCompilation();
        editor.selectedSketchId=editor.sketches[0].id;editor.render();
    }''')
    assert page.evaluate('editor.sketches[0]') == obj
    print('PASS double-click to reopen, page placement, copy overlap protection, exact undo and redo')

    x,y,k=coords(.5)
    page.mouse.move(x,y)
    page.mouse.down()
    page.mouse.move(x+7*k,y+9*k,steps=4)
    page.mouse.up()
    assert page.evaluate('editor.sketches.map(s=>[s.x,s.y])') == [[22,38.5]]
    x,y,_=coords(1)
    page.mouse.click(x,y)
    ready()
    assert page.locator('#cl-y').input_value()=='8'
    page.locator('#cl-y').fill('14')
    page.locator('#cl-copy').click()
    page.locator('#ast-cell-block').wait_for(state='detached')
    assert page.evaluate('editor.sketches.map(s=>[s.x,s.y])') == [[22,38.5],[22,71.5]]
    print('PASS physical grid alignment while dragging, size handle, copy into a new row')

    page.evaluate("window.PeroI18n.select('en')")
    page.set_viewport_size(dict(width=390,height=750))
    open_tool()
    assert 'Characters per cell' in page.locator('#ast-cell-block').aria_snapshot()
    snap(page,'#ast-cell-block',shots,'cell-mobile')
    page.locator('#cl-text').fill('A 1\nX 2')
    page.locator('#cl-font').select_option(value='slant')
    page.locator('#cl-density').select_option(value='1')
    page.locator('#cl-step').fill('4.75')
    ready()
    page.locator('#cl-page').click()
    page.locator('#cl-proof').scroll_into_view_if_needed()
    snap(page,'#ast-cell-block',shots,'cell-placement-mobile')
    close()
    assert page.evaluate('editor.sketches.map(s=>[s.x,s.y])') == [[22,38.5],[22,71.5]]
    print('PASS narrow English UI, position controls, closing preview does not edit the document')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8898)
    parser.add_argument('--shots',type=Path)
    options=parser.parse_args()
    if options.shots:options.shots.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            page=browser.new_page(locale='ru-RU',viewport={'width':1366,'height':1000})
            page.set_default_timeout(7000)
            errors=[]
            page.on('pageerror',lambda error: errors.append(str(error)))
            try:test(page,options.port,options.shots)
            finally:
                if errors:print('Browser errors:',errors)
            assert not errors
        finally:
            browser.close()
