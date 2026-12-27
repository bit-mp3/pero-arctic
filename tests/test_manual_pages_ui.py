"""Check formula decoration and manual page transitions without any real hardware."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright


def exercise(browser, width, height, lang, shots):
    page=browser.new_page(viewport=dict(width=width,height=height))
    errors=[]
    page.set_default_timeout(6500)
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.on('dialog',lambda d:(errors.append(d.message),d.dismiss()))
    def load(text):
        page.evaluate(r"""async ([lang,text])=>{
            await app.sessionReady;window.PeroI18n.select(lang);
            const st=editor.exportProjectState();Object.assign(st,{text,pagePreset:'A4',pageWidth:210,pageHeight:297,
                activePageIdx:0,gridType:'squared',fontSize:6,marginLeft:10,marginRight:10,marginTop:8,
                marginBottom:8,graphs:[],images:[],sketches:[],problemLayout:null,tables:[],formulas:[],
                codeBlocks:[],fontId:'font_01'});
            st.realism.paragraph_styles=[{align:'right',inline_runs:[{start:0,end:2,underline:true}]},{align:'center'}];
            st.realism.ink_studio={};st.realism.compact_lines=true;st.gridSettings.cellMm=5;
            editor.importProjectState(st,false);
            editor.caretIndex=0;
            await editor.flushCompilation();writingTools.select(0,0)
        }""",[lang,text])
    def check_form(stem):
        page.wait_for_function("!document.querySelector('#formula-preview-box').hasAttribute('aria-busy') && document.querySelector('#formula-preview-box img,#formula-preview-box svg')")
        card=page.locator('.modal-photomath-card')
        state=card.evaluate("""node=>[...node.querySelectorAll('.modal-formula-header,.modal-formula-body,.modal-formula-footer,.pm-main-grid,.pm-templates-bar,.pm-functions-bar')].filter(n=>n.getClientRects().length&&n.scrollWidth>n.clientWidth+1).map(n=>[n.className,n.scrollWidth,n.clientWidth])""")
        assert not state,state
        assert page.locator('#btn-close-formula-modal').is_visible()
        assert page.locator('#btn-insert-formula-display').bounding_box()['y']<=height-32
        assert page.locator('#formula-modal [data-frame=boxed]').get_attribute('aria-pressed')=='true'
        assert '×' in page.locator('#formula-preview-dims').text_content()
        if shots:
            shots.mkdir(parents=True,exist_ok=True)
            page.mouse.move(0,0)
            card.screenshot(path=str(shots/(stem+'-'+lang+'.png')),animations='disabled')
    try:
        assert page.goto('http://127.0.0.1:8894/').headers.get('x-pero-isolated-test')=='1'
        page.wait_for_function('window.editor?.fontId&&window.manualPages&&window.writingTools')
        load('Line 1\nLine 2')
        page.evaluate("document.getElementById('btn-add-page-split').click()")
        page.wait_for_function("editor.activePageIdx===1&&editor.totalPages===2")
        assert page.evaluate('editor.text')=='Line 1\nLine 2\n'
        assert page.evaluate('editor.realism.paragraph_styles[2].page_break_before')
        assert page.evaluate('editor.realism.paragraph_styles[1].align')=='center'
        page.wait_for_function('document.activeElement===editor.directInput')
        page.keyboard.type('x')
        page.evaluate('editor.flushCompilation()')
        assert page.evaluate('editor.text')=='Line 1\nLine 2\nx'
        assert page.evaluate('editor.totalPages')==2
        load('abcdef')
        page.evaluate("writingTools.select(3,3);editor.directInput.focus();editor.directInput.setSelectionRange(3,3)")
        page.keyboard.press('Control+Enter')
        page.wait_for_function("editor.activePageIdx===1&&editor.totalPages===2")
        assert page.evaluate('editor.text')=='abc\ndef'
        assert page.evaluate('editor.realism.paragraph_styles[0].inline_runs[0].underline')
        assert page.evaluate('editor.realism.paragraph_styles[1].page_break_before')
        page.evaluate('editor.history.undo()')
        page.wait_for_function("editor.text==='abcdef'")
        page.evaluate('editor.flushCompilation()')
        assert page.evaluate('editor.totalPages')==1
        load('')
        page.evaluate("document.getElementById('btn-toolbar-add-formula').click()")
        page.locator('#formula-unicode-input').fill("x = 2")
        page.locator('#formula-modal [data-frame=boxed]').click()
        check_form('formula')
        assert page.locator('#formula-latex-input').input_value()==r'\boxed{x = 2}'
        page.locator('#tab-btn-latex').click()
        formula=r'\boxed{x = \frac{3}{2}}'
        page.locator('#formula-latex-input').fill(formula)
        check_form('fraction')
        page.locator('#btn-insert-formula-display').click()
        page.evaluate('editor.flushCompilation()')
        assert page.evaluate('editor.text')=='$$'+formula+'$$\n'
        assert page.evaluate('editor.documentLines[0].formula_regions.length')==1
        page.evaluate("document.getElementById('btn-toolbar-add-formula').click()")
        page.locator('#formula-modal [data-frame=boxed]').click()
        assert page.locator('#formula-latex-input').input_value()==r'x = \frac{3}{2}'
        page.locator('#formula-modal [data-frame=overline]').click()
        assert page.locator('#formula-latex-input').input_value()==r'\overline{x = \frac{3}{2}}'
        page.keyboard.press('Escape')
        assert page.locator('#formula-modal').is_hidden()
        assert not errors,errors
        print('PASS',width,lang,'append, type, Ctrl+Enter, undo, box, fraction, insert, toggle, Escape')
    except Exception:
        print('debug',page.evaluate('''()=>[editor.text.length,editor.activePageIdx,editor.totalPages,editor.caretIndex,document.activeElement.id,!!document.querySelector('dialog[open],.modal-backdrop:not(.hidden)')]'''),errors)
        raise
    finally:
        page.close()

if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--shots',type=Path)
    opt=args.parse_args()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            exercise(browser,1410,925,'ru',opt.shots)
            exercise(browser,390,805,'en',opt.shots)
        finally:
            browser.close()
