"""Edit imported single-line glyphs in the offline and isolated desktop workshops."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]


def exercise(browser, url, shots, width=1366, height=768, source=False):
    desktop=url.startswith('http://127.0.0.1:')
    if not desktop and not url.startswith('file:'):
        raise RuntimeError('Expected a local workshop')
    context=browser.new_context(viewport={'width':width,'height':height},
                                locale='ru-RU' if width>700 else 'en-US', offline=not desktop)
    page=context.new_page()
    errors=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.set_default_timeout(9000)
    def gn(id_):
        return page.locator('#gn-'+id_)
    def set_value(id_, value):
        gn(id_).fill(str(value))
        gn(id_).press('Enter')
    def snap(name):
        if shots:
            page.locator('#glyph-nodes').screenshot(path=shots/('nodes-'+name+'.png'))
    def check_layout():
        overflow=page.evaluate("""() => [...document.querySelectorAll('#glyph-nodes,#glyph-nodes .gn-body,#glyph-nodes .gn-work,#glyph-nodes .gn-inspector')].map(el=>el.scrollWidth-el.clientWidth)""")
        assert max(overflow)<=1, overflow
    try:
        response=page.goto(url)
        if desktop and response.headers.get('x-pero-isolated-test')!='1':
            raise RuntimeError('Refusing to edit a non-test workshop')
        page.wait_for_function('window.builderAutosaveReady && window.PeroCapture')
        if source and not page.evaluate('!!window.PeroGlyphNodes'):
            page.add_style_tag(path=ROOT/'source/static/css/glyph_nodes.css')
            page.add_script_tag(path=ROOT/'source/static/js/glyph_nodes.js')
        page.wait_for_function('!!window.PeroGlyphNodes')
        if desktop:
            page.locator('[data-tab="font-creator"]').click()
        page.evaluate('window.b = window.fontBuilder || window.fontStudio')
        page.locator('#alphabet-upper').click()
        page.locator('#glyph-grid .glyph-tile').first.click()
        ch=page.evaluate('b.currentChar')
        page.locator('#font-capture-open').click()
        page.locator('#fc-svg').click()
        sample=f'''<svg xmlns="http://www.w3.org/2000/svg"><defs><font horiz-adv-x="600">
           <font-face units-per-em="1500" cap-height="1000"/>
           <glyph unicode="{ch}" d="M0 0 L300 1000 L600 0 M120 400 L480 400"/>
           </font></defs></svg>'''
        page.locator('#fc-file').set_input_files({'name':'test.svg','mimeType':'image/svg+xml','buffer':sample.encode()})
        page.locator('#fc-grid .fc-tile').wait_for()
        page.locator('#fc-policy').select_option('replace')
        page.locator('#fc-apply').click()
        page.locator('#fc-undo').wait_for()
        assert 'JSON' not in page.locator('#fc-status').inner_text()
        page.locator('#fc-close').click()
        page.locator('#font-capture').wait_for(state='detached')
        before=page.evaluate('JSON.stringify(b.getCurrentGlyph())')
        page.locator('#glyph-nodes-open').click()
        check_layout()
        assert gn('split').is_disabled() and gn('apply').is_disabled()
        gn('next').click()
        assert not gn('split').is_disabled()
        gn('split').click()
        assert gn('stroke').locator('option').count()==3
        gn('other').select_option('1')
        gn('merge').click()
        assert gn('stroke').locator('option').count()==2
        assert gn('length').inner_text()=='/ 3'
        assert gn('apply').is_disabled()
        gn('add').click()
        assert gn('length').inner_text()=='/ 4'
        gn('remove').click()
        assert gn('length').inner_text()=='/ 3'
        gn('new').click()
        assert gn('stroke').locator('option').count()==3
        gn('delete').click()
        assert gn('stroke').locator('option').count()==2
        gn('undo').click()
        assert gn('stroke').locator('option').count()==3
        gn('redo').click()
        assert gn('stroke').locator('option').count()==2
        gn('entry').click()
        set_value('x',1.2)
        assert abs(float(gn('x').input_value())-1.2)<.01
        gn('handle').click()
        assert abs(float(gn('x').input_value())+.8)<.01
        gn('canvas').focus()
        gn('canvas').press('Shift+ArrowUp')
        assert float(gn('y').input_value())==1
        gn('exit').click()
        set_value('y',3.3)
        check_layout()
        assert before==page.evaluate('JSON.stringify(b.getCurrentGlyph())')
        gn('nodes').click()
        gn('stroke').select_option('0')
        gn('next').click()
        gn('in').click()
        assert gn('fit').inner_text()=='140%'
        gn('fit').click()
        assert gn('fit').inner_text()=='100%'
        if width>700:
            box=gn('canvas').bounding_box()
            scale=min(box['width']/19,box['height']/31)
            x=box['x']+box['width']/2
            y=box['y']+box['height']/2-12*scale
            page.mouse.move(x,y)
            page.mouse.down()
            page.mouse.move(x+18,y+28,steps=6)
            page.mouse.up()
            assert 4<float(gn('x').input_value())<9 and 14<float(gn('y').input_value())<20
            gn('undo').click()
            assert float(gn('x').input_value())==6
            assert float(gn('y').input_value())==20
            page.mouse.dblclick(x-3*scale,y+10*scale)
            assert gn('length').inner_text()=='/ 4'
            gn('undo').click()
        gn('snap').check()
        set_value('x',5.31)
        assert float(gn('x').input_value())==5.5
        snap(('desktop' if desktop else 'offline') if width>700 else 'mobile')
        gn('apply').click()
        page.locator('#glyph-nodes').wait_for(state='detached')
        result=page.evaluate('b.getCurrentGlyph()')
        assert result['strokes'][0][1][0]==5.5
        assert result['join_in']['point']==result['in_point']==[1.2,0]
        assert result['join_in']['handle']==[-.8,1]
        assert result['join_out']['point']==result['out_point']==[9.6,3.3]
        assert result['connections_enabled'] and not result['connections_disabled']
        page.locator('#glyph-nodes-open').click()
        gn('entry').click()
        gn('clear').click()
        gn('new').click()
        page.keyboard.press('Escape')
        page.locator('#glyph-nodes').wait_for(state='detached')
        assert page.evaluate('b.getCurrentGlyph()')==result
        page.locator('.btn-glyph-variant[data-variant="2"]').click()
        assert page.evaluate('b.currentVariant')==2
        # A desktop profile can already have an independent second variant.
        original_count=page.evaluate('b.getCurrentGlyph().strokes.length')
        page.locator('#glyph-nodes-open').click()
        gn('new').click()
        gn('apply').click()
        page.locator('#glyph-nodes').wait_for(state='detached')
        assert page.evaluate("b.fontData.glyphs[b.currentChar]")==result
        assert page.evaluate("b.getCurrentGlyph().strokes.length")==original_count+1
        page.locator('#btn-glyph-undo').click()
        assert page.evaluate("b.getCurrentGlyph().strokes.length")==original_count
        assert not errors,errors
    except Exception:
        print('Glyph editor diagnostics',desktop,width,page.locator('#gn-status').all_text_contents(),errors)
        if page.locator('#glyph-nodes').count():
            snap('failure')
        raise
    finally:
        context.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url')
    parser.add_argument('--source',action='store_true')
    parser.add_argument('--shots',type=Path)
    args=parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True,exist_ok=True)
    file=(ROOT/'source/static/handwriting_studio.html').as_uri()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            exercise(browser,file,args.shots,source=args.source)
            exercise(browser,file,args.shots,390,844,args.source)
            if args.url:
                exercise(browser,args.url,args.shots,source=args.source)
        finally:
            browser.close()
    print('Glyph editing, anchor handles, split, merge, undo and variant isolation passed')

