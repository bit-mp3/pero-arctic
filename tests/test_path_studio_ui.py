"""End-to-end Arctic path editing with the isolated serve_page_test.py backend."""
import argparse
from pathlib import Path
from urllib.parse import urlsplit

from test_vector_import_ui import DXF


GRAPH=b'''<svg xmlns="http://www.w3.org/2000/svg" width="120mm" height="72mm" viewBox="0 0 120 72">
<path d="M10 55L20 50L30 45L40 40L55 52L80 25L97 40L110 40"/>
<path d="M110 40L97 40L80 25L55 52L40 40L30 45L20 50L10 55"/>
<path d="M10 8V62H113 M8 10L10 8L12 10 M111 60L113 62L111 64"/>
<path d="M10 30C35 26 45 12 60 15S86 33 110 18"/>
<circle cx="60" cy="15" r="2"/><circle cx="110" cy="18" r="2"/>
<path d="M10 15H55M60 18V62M10 25H76M80 29V62" stroke="#111" stroke-dasharray="2 2"/>
<text x="64" y="13" font-size="5">B</text><text x="82" y="25" font-size="5">A</text>
<text x="113" y="68" font-size="5">x</text><text x="5" y="8" font-size="5">y</text>
</svg>'''


def run(url,images):
    from playwright.sync_api import sync_playwright,expect
    if urlsplit(url).hostname!='127.0.0.1':
        raise ValueError('Use the isolated test server on loopback.')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            ctx=browser.new_context(viewport=dict(width=1520,height=960))
            errors=[]
            def intercept(route):
                address=route.request.url
                if any(v in address for v in ('/api/command','/api/pen/','/api/jog','/api/connect','/api/zero','start-print')):
                    errors.append(address)
                    route.abort()
                elif address.startswith(url):
                    route.continue_()
                else:
                    route.abort()
            ctx.route('**/*',intercept)
            page=ctx.new_page()
            page.on('pageerror',lambda e: errors.append(str(e)))
            page.set_default_timeout(6500)
            res=page.goto(url)
            if res.headers.get('x-pero-isolated-test')!='1':
                raise RuntimeError('Hardware isolation marker required')
            page.wait_for_function('window.app?.editor && window.sheetStudio && window.ArcticPaths && window.documentToolsReady')
            page.locator('#interface-language').select_option('ru')
            page.evaluate("""() => {
              const ed=window.editor;ed.sketches=[]; ed.selectedSketchId=null;ed.text='';ed.render();
              window.ArcticPaths.open();
            }""")
            dialog=page.locator('#path-studio')
            editor=page.locator('#ps-board')
            def button(key):
                return page.locator('#ps-'+key)
            def capture(name):
                if images:
                    images.mkdir(parents=True,exist_ok=True)
                    dialog.screenshot(path=str(images/('path-studio-'+name+'.png')))
            def layout():
                overflow=dialog.evaluate('''d => [d,d.querySelector('.tools-body'),d.querySelector('.ps-inspector'),
                    d.querySelector('.ps-main'),d.querySelector('.ps-toolbar')].filter(x=>x.scrollWidth>x.clientWidth+1)
                    .map(x=>[x.className,x.scrollWidth,x.clientWidth])''')
                assert not overflow,overflow
                missing=dialog.evaluate('''d=>Array.from(d.querySelectorAll('button,input,select,canvas'))
                   .filter(x=>!x.closest('[hidden]')&&!x.getAttribute('aria-label')&&!x.textContent.trim()&&!x.labels?.length)
                   .map(x=>x.id)''')
                assert not missing,missing
            def load(name,data):
                page.locator('#vec-file').set_input_files(dict(name=name,mimeType='application/octet-stream',buffer=data))
                expect(page.locator('#vec-insert')).to_be_enabled()
                page.locator('#vec-insert').click()
                expect(page.locator('#ast-vectors')).to_be_hidden()
            def state():
                return page.evaluate('''() => ({strokes:window.editor.sketches[0].strokes,
                   undo:window.editor.history.undoStack.length,redo:window.editor.history.redoStack.length})''')
            def board_point(u,v):
                b=editor.bounding_box()
                s=min((b['width']-52)/120,(b['height']-52)/72)
                return b['x']+b['width']/2+(u-60)*s,b['y']+b['height']/2+(v-36)*s
            button('load').click()
            load('paths.svg',GRAPH)
            raw=state()
            page.evaluate('window.arcticTools.open()')
            page.locator('#ast-find').fill('траекторий')
            page.locator('#ast-paths').click()
            expect(editor).to_be_visible()
            expect(button('save')).to_be_disabled()
            layout()
            button('tab-1').click()
            button('preview-repeats').check()
            expect(dialog.locator('.ast-notice')).to_contain_text('1')
            expect(button('save')).to_be_disabled()
            button('dedup').click()
            expect(button('preview-repeats')).not_to_be_checked()
            expect(button('stat-lines')).to_contain_text('→')
            button('simplify').click()
            expect(button('stat-points')).to_contain_text('→')
            assert state()==raw
            capture('clean')
            button('undo').click()
            button('undo').click()
            expect(button('save')).to_be_disabled()
            button('tab-0').click()
            first=board_point(40,40)
            dest=board_point(44,34)
            page.mouse.move(*first);page.mouse.down();page.mouse.move(*dest,steps=6);page.mouse.up()
            expect(button('node')).to_have_value('4')
            x=page.evaluate('window.editor.sketches[0].x')
            assert abs(float(button('x').input_value())-x-44)<.35,button('x').input_value()
            capture('wide')
            page.keyboard.press('Control+z')
            expect(button('save')).to_be_disabled()
            page.keyboard.press('Control+y')
            expect(button('save')).to_be_enabled()
            assert state()==raw
            for key,val in (('x',48),('y',39)):
                button(key).fill(str(val));button(key).press('Enter')
            expect(button('x')).to_have_value('48')
            editor.focus()
            page.keyboard.press('Shift+ArrowRight')
            expect(button('x')).to_have_value('49')
            page.keyboard.press('ArrowDown')
            expect(button('y')).to_have_value('39.1')
            button('split').click()
            expect(button('line')).to_have_value('2')
            button('line-prev').click()
            button('join').click()
            button('add').click()
            page.mouse.click(*board_point(15,52.5))
            expect(button('node')).to_have_value('2')
            button('delete-node').click()
            button('later').click()
            expect(button('line')).to_have_value('2')
            button('position').fill('3')
            button('move').click()
            expect(button('line')).to_have_value('3')
            button('reverse').click()
            button('plus').click()
            expect(dialog.locator('.ps-zoom')).to_have_text('125%')
            button('fit').click()
            button('pan').click()
            page.mouse.move(*board_point(40,35));page.mouse.down()
            page.mouse.move(*board_point(50,40),steps=5);page.mouse.up()
            button('pointer').click()
            button('travel').check()
            button('line-prev').click()
            button('delete').click()
            assert state()==raw
            button('undo').click()
            page.keyboard.press('Escape')
            expect(page.locator('#path-discard')).to_be_visible()
            button('stay').click()
            expect(dialog).to_be_visible()
            button('save').click()
            expect(dialog).to_be_hidden()
            updated=state()
            assert updated['undo']==raw['undo']+1,(updated['undo'],raw['undo'])
            assert updated['strokes'][2][4]==[49-x,39.1-page.evaluate('window.editor.sketches[0].y')]
            page.evaluate('window.editor.history.undo()')
            assert state()['strokes']==raw['strokes']
            page.evaluate('window.editor.history.redo()')
            assert state()['strokes']==updated['strokes']
            print('OK SVG, selection, zoom, drag, exact mm, split, merge, delete, cleanup, local and sheet undo/redo')
            page.evaluate("""() => {
              const ed=window.editor;
              ed.addSketch([[[10,3],[30,3],[30,8],[10,8],[10,3]],[[25,5],[34,10]]],80,20,12,95,160,10,10,3);
              const r=ed.canvas.getBoundingClientRect(), k=ed.scale*ed.zoomFactor,b=ed.showRuler?ed.rulerSize:0;
              ed.canvas.dispatchEvent(new MouseEvent('dblclick',{bubbles:true,clientX:r.left+b+20*k,clientY:r.top+b+98*k}));
            }""")
            expect(editor).to_be_visible()
            expect(button('x')).to_have_value('12')
            expect(button('y')).to_have_value('95')
            button('x').fill('16');button('x').press('Enter')
            button('save').click()
            p=page.evaluate('window.editor.sketches[1]')
            assert p['strokes'][0][0]==p['strokes'][0][-1]==[18,3] and p['min_x']==10 and p['orig_width']==160
            print('OK freehand drawing, non-uniform scale, closed seam, double-click')
            page.locator('#interface-language').select_option('en')
            page.evaluate('window.sheetStudio.vectors()')
            load('detail.dxf',DXF)
            page.set_viewport_size(dict(width=395,height=812))
            page.evaluate('window.ArcticPaths.open()')
            expect(editor).to_be_visible()
            expect(dialog).to_have_accessible_name('Path workshop')
            layout()
            capture('narrow')
            button('reverse').click()
            button('drawing').select_option('0')
            button('discard').click()
            expect(button('drawing')).to_have_value('0')
            expect(button('save')).to_be_disabled()
            page.set_viewport_size(dict(width=960,height=650))
            layout()
            button('close' if button('close').count() else 'cancel').click()
            expect(dialog).to_be_hidden()
            assert not errors,errors[:3]
            print('OK DXF, discard on switch, RU/EN, wide/tablet/mobile, accessible controls, no device calls')
        finally:
            browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--url',default='http://127.0.0.1:8894/')
    parser.add_argument('--images',type=Path)
    opt=parser.parse_args()
    run(opt.url,opt.images)
