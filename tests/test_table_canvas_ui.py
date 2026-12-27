"""Real canvas pointer and keyboard interaction on the local isolated build."""
import argparse
from pathlib import Path


def run(url, screens):
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge',headless=True)
        try:
            ctx = browser.new_context(viewport={'width':1450,'height':910},locale='ru-RU')
            ctx.route('**/api/project/autosave*',lambda r:r.fulfill(json={'success':False}) if r.request.method=='GET' else r.continue_())
            page = ctx.new_page()
            page.set_default_timeout(10000)
            errors, unexpected = [], []
            page.on('pageerror',lambda e: errors.append(str(e)))
            page.on('request',lambda r: unexpected.append(r.url) if any(x in r.url for x in
                    ('start-print','/api/command','/api/pen/','/api/jog','/api/zero','/api/connect')) else None)
            response = page.goto(url)
            if response.headers.get('x-pero-isolated-test') != '1':
                raise RuntimeError('Use serve_page_test.py with hardware disabled.')
            page.wait_for_function('window.app?.editor && window.TableStudio && window.documentToolsReady')
            page.locator('#interface-language').select_option('ru')
            page.evaluate("""async() => {
                const ed = window.app.editor;
                ed.text=''; ed.images=[]; ed.formulas=[]; ed.graphs=[]; ed.codeBlocks=[]; ed.sketches=[];
                ed.setPageSize(170,205,'NOTEBOOK_SINGLE');
                ed.activePageIdx=0;
                ed.marginLeft=ed.marginRight=ed.marginTop=ed.marginBottom=2;
                ed.tables=[window.TableStudio.tableModel(ed,{
                  rows:45, cols:3, x:24, y:23, row_height_mm:12, col_widths_mm:[30,44,28], header_rows:1,
                  cells_data:[['ABC','','N'],...Array.from({length:44},(_,i)=>[String(i+1),'Arctic',String(10+i)])],
                  merges:[{r:0,c:0,rows:1,cols:2},{r:3,c:0,rows:2,cols:1}]
                })];
                ed.selectedTableId=null;
                ed.history.undoStack=[];ed.history.redoStack=[];
                await ed.compileDocument();
            }""")
            page.wait_for_function('window.editor._tablePositions?.size===1 && window.editor.totalPages>=3')
            def state():
                return page.evaluate("""async () => {
                  const ed=window.editor; await ed.flushCompilation();
                  const t=ed.tables[0], s=ed.tableSection(t);
                  return {x:t?.x, y:t?.y, width:t?.width, cols:t?.col_widths_mm, merged:t?.merges, s,
                    count:ed.tables.length, page:ed.activePageIdx, selected:!!ed.selectedTableId,
                    undo:ed.history.undoStack.length, redo:ed.history.redoStack.length};
                }""")
            def point(x,y):
                return page.evaluate("""([x,y])=>{
                  const ed=window.editor, b=ed.canvas.getBoundingClientRect(), k=ed.scale*ed.zoomFactor,
                    ruler=ed.showRuler?ed.rulerSize:0;
                  return [b.left+ruler+x*k,b.top+ruler+y*k];
                }""",[x,y])
            def drag(x,y,dx,dy):
                page.mouse.move(*point(x,y))
                page.mouse.down()
                page.mouse.move(*point(x+dx,y+dy),steps=6)
                page.mouse.up()
                return state()
            def near(actual,expected,eps=.9):
                assert abs(actual-expected)<eps,(actual,expected)
            first=state()
            paper=page.locator('#document-canvas')
            expect(paper).to_have_attribute('tabindex','0')
            paper.focus()
            paper.press('Enter')
            assert state()['selected']
            paper.press('Escape')
            assert not state()['selected']
            page.mouse.click(*point(32,42))
            assert state()['selected'],first
            outside=drag(126,42,12,0)
            assert outside['width']>110 and outside['x']==first['x'], outside
            near(outside['width'],114)
            assert outside['undo']==1 and outside['s']['stroke_count']>0,outside
            tools = page.locator('#ts-sheet-controls')
            screen = page.locator('#canvas-viewport')
            expect(tools).to_be_visible()
            expect(page.locator('#document-canvas')).to_be_focused()
            expect(page.locator('#ts-sheet-target')).to_have_value('0')
            page.keyboard.press('Control+z')
            initial=state()
            assert initial['cols']==first['cols'] and initial['selected'],initial
            page.keyboard.press('Control+y')
            redo=state()
            assert redo['cols']==outside['cols'] and redo['selected'],redo
            page.keyboard.press('Control+z')
            assert state()['cols']==[30,44,28]
            inner=drag(54,42,8,2)
            near(inner['cols'][0],38)
            near(inner['cols'][1],36)
            assert inner['cols'][2]==28 and inner['width']==102 and inner['x']==24,inner
            expect(page.locator('#ts-sheet-target')).to_have_value('1')
            if screens: screen.screenshot(path=str(screens/'table-canvas-desktop.png'))
            page.keyboard.press('ArrowRight')
            changed=state()
            near(changed['cols'][0],inner['cols'][0]+1,.01)
            near(changed['cols'][1],inner['cols'][1]-1,.01)
            page.keyboard.press('Shift+ArrowLeft')
            near(state()['cols'][0],changed['cols'][0]-.1,.01)
            page.keyboard.press('Control+ArrowLeft')
            expect(page.locator('#ts-sheet-target')).to_have_value('0')
            page.keyboard.press('ArrowRight')
            near(state()['width'],103,.01)
            entry=page.locator('#ts-sheet-width')
            entry.fill('115')
            entry.press('Enter')
            near(state()['width'],115,.01)
            entry.focus()
            entry.press('ArrowUp')
            near(state()['width'],116,.01)
            entry.press('Escape')
            expect(page.locator('#document-canvas')).to_be_focused()
            before=state()
            border=before['x']+before['cols'][0]
            # A hidden divider in the merged heading must move the entire block.
            moved=drag(border,29,6,3)
            assert moved['cols']==before['cols'] and moved['merged']==before['merged']
            near(moved['x'],30)
            near(moved['y'],26)
            page.mouse.move(*point(moved['x']+5,moved['y']+7))
            page.mouse.down()
            page.mouse.move(*point(moved['x']+13,moved['y']+18),steps=3)
            assert page.evaluate('!!window.editor._tableGesture.ink')
            page.keyboard.press('Escape')
            page.mouse.up()
            assert state()==moved
            # Editing starts at the clicked logical cell, including merged cells.
            page.mouse.dblclick(*point(moved['x']+moved['cols'][0]+6,moved['y']+6))
            editor=page.locator('#table-studio')
            expect(editor).to_be_visible()
            expect(editor.locator('.ts-marker')).to_have_text('A1:B1')
            editor.get_by_role('button',name='Отмена',exact=True).click()
            expect(editor).to_have_count(0)
            page.evaluate('window.editor.setPage(1)')
            page.wait_for_function('window.editor._tablePageIndex===1')
            expect(tools).to_be_hidden()
            more=state()
            assert more['s']['part']==1 and more['s']['repeated']==1,more
            col=more['x']+more['cols'][0]
            second=drag(col,more['s']['y']+18,-5,0)
            near(second['cols'][0],more['cols'][0]-5)
            near(second['width'],more['width'],.01)
            changed=drag(second['x']+5,second['s']['y']+18,-3,10)
            near(changed['s']['y'],more['s']['y']+10)
            near(changed['x'],more['x']-3)
            near(changed['y'],more['y'],.01)
            page.mouse.dblclick(*point(changed['x']+changed['cols'][0]+6,changed['s']['y']+18))
            expect(editor).to_be_visible()
            target='B'+str(changed['s']['first_row']+1)
            expect(editor.locator('.ts-marker')).to_have_text(target)
            expect(editor.locator('.ts-primary')).to_be_enabled()
            editor.get_by_role('button',name='Применить',exact=True).click()
            expect(editor).to_have_count(0)
            reapplied=state()
            near(reapplied['s']['y'],changed['s']['y'],.01)
            page.locator('#ts-sheet-delete').click()
            empty=state()
            assert empty['count']==0 and not empty['selected'],empty
            expect(tools).to_be_hidden()
            page.keyboard.press('Control+z')
            back=state()
            assert back['count']==1 and back['page']==1 and back['selected'],back
            assert back['s']==reapplied['s'],(reapplied,back)
            expect(tools).to_be_visible()
            page.mouse.click(*point(back['x']+10,back['s']['y']+20))
            page.keyboard.press('Delete')
            assert state()['count']==0
            page.keyboard.press('Control+z')
            assert state()['count']==1
            page.evaluate('window.editor.setPage(0)')
            page.wait_for_function('window.editor._tablePageIndex===0')
            page.locator('#interface-language').select_option('en')
            page.set_viewport_size(dict(width=390,height=844))
            page.evaluate('window.editor.fitToScreen()')
            page.locator('#document-canvas').scroll_into_view_if_needed()
            narrow=state()
            page.mouse.click(*point(narrow['x']+10,narrow['y']+18))
            expect(tools).to_be_visible()
            expect(entry).to_have_accessible_name('Table width, mm')
            page.keyboard.press('ArrowLeft')
            near(state()['width'],narrow['width']-1,.01)
            narrow=state()
            right=narrow['x']+narrow['width']
            reduced=drag(right,narrow['y']+18,-10,0)
            near(reduced['width'],narrow['width']-10,1.3)
            layout=tools.evaluate("""el=>[el.scrollWidth-el.clientWidth,
              [...el.querySelectorAll('button,input,select')].filter(n=>!(n.ariaLabel||n.textContent.trim())).length]""")
            if screens:
                page.screenshot(path=str(screens/'table-canvas-mobile.png'))
            assert layout==[0,0],(layout,tools.bounding_box(),screen.bounding_box(),
                tools.evaluate("box=>[...box.children].map(c=>[c.tagName,c.offsetWidth,c.scrollWidth])"))
            free_point=point(9,55)
            assert page.evaluate("([x,y])=>document.elementFromPoint(x,y).id",free_point)=='document-canvas'
            page.mouse.click(*free_point)
            expect(tools).to_be_hidden()
            assert not state()['selected']
            assert not unexpected, unexpected
            assert not errors, errors[:4]
            print('PASS: canvas drag, edges, keyboard, history, merges, cell selection, continuations, 2 widths, RU/EN')
        finally:
            browser.close()


if __name__ == '__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--url',default='http://127.0.0.1:8896/')
    args.add_argument('--screens',type=Path)
    opt=args.parse_args()
    run(opt.url,opt.screens)

