"""Formula palette and warnings on a disposable COM-free instance."""
from pathlib import Path
import argparse
from playwright.sync_api import sync_playwright


def exercise(browser,lang,width,height,shots):
    page=browser.new_page(viewport=dict(width=width,height=height))
    page.set_default_timeout(6200)
    errors=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    dialogs=[]
    page.on('dialog',lambda d: (dialogs.append(d.message),d.dismiss()))
    wait=page.wait_for_function
    try:
        assert page.goto('http://127.0.0.1:8894/').headers.get('x-pero-isolated-test')=='1'
        wait('window.formulaPalette&&window.editor?.fontId&&window.startPointReady')
        page.evaluate(r"""async lang=>{
          await app.sessionReady;window.PeroI18n.select(lang);
          const p=editor.exportProjectState();Object.assign(p,{text:'',pagePreset:'A4',pageWidth:210,pageHeight:297,
           activePageIdx:0,gridType:'none',fontSize:6,marginLeft:10,marginRight:10,marginTop:8,
           marginBottom:8,graphs:[],images:[],sketches:[],problemLayout:null,tables:[],formulas:[],
           codeBlocks:[],fontId:'font_01'});
          p.realism.paragraph_styles=[];p.realism.ink_studio={};p.gridSettings={};
          editor.importProjectState(p,false);editor.caretIndex=0;
          await editor.flushCompilation();
          document.getElementById('btn-toolbar-add-formula').click();
        }""",lang)
        def screenshot(stem):
            wait('document.querySelector("#af-accept:enabled") && document.querySelector(".af-result img")?.naturalWidth')
            d=page.locator('#af-structure-dialog')
            assert d.evaluate("""d=>d.clientWidth===d.scrollWidth&&
              [...d.querySelectorAll('input,select')].every(x=>x.labels.length||x.ariaLabel)&&
              d.querySelector('footer').getBoundingClientRect().bottom<=innerHeight""")
            if shots:
                shots.mkdir(exist_ok=True,parents=True)
                d.screenshot(path=str(shots/(stem+'-'+lang+'.png')),animations='disabled')
        page.click('#formula-modal [data-structure=matrix]')
        page.select_option('#af-kind','bmatrix')
        page.locator('.af-input-grid input').first.evaluate(r"""f=>{
          let data=new DataTransfer;data.setData('text/plain','1\t2\t3\n4\t5\t6\n7\t8\t9');
          f.dispatchEvent(new ClipboardEvent('paste',{bubbles:true,clipboardData:data,cancelable:true}));
        }""")
        assert page.locator('.af-input-grid input').count()==9
        screenshot('grid-math')
        page.click('#af-accept')
        assert page.locator('#formula-unicode-input').input_value()==r'1 & 2 & 3 \\ 4 & 5 & 6 \\ 7 & 8 & 9'
        page.click('#formula-modal [data-structure=matrix]')
        assert page.locator('.af-input-grid input').last.input_value()=='9'
        page.locator('.af-input-grid input').last.fill('12')
        page.click('#af-accept:enabled')
        page.click('#btn-insert-formula-display')
        wait('editor.text.includes("12")')
        assert page.evaluate('editor.flushCompilation()')
        assert page.evaluate('!!visualizer.gcode.length&&!visualizer.stats.formula_warnings')
        assert page.evaluate('editor.documentLines.flatMap(l=>l.formula_regions||[]).length')==1
        page.evaluate("document.getElementById('btn-toolbar-add-formula').click()")
        for key in ('system','vector'):
            page.click(f'#formula-modal [data-structure={key}]')
            screenshot(key)
            page.click('#af-accept')
            page.wait_for_selector('#formula-preview-box:not([aria-busy]) img')
            assert not page.locator('#formula-warning').text_content()
        page.click('#tab-btn-latex')
        page.locator('#formula-latex-input').fill(r'\notARealCommand{3}')
        wait('document.querySelector("#formula-warning").textContent.includes("notARealCommand")')
        page.click('#btn-insert-formula-display')
        assert page.evaluate('editor.flushCompilation()')
        assert not page.evaluate('formulaPalette.guard(visualizer.stats)')
        assert len(dialogs)==1 and 'notARealCommand' in dialogs[0],dialogs
        assert not errors,errors
        print('PASS',width,lang,'matrix, paste, edit, system, vector, unsupported print confirmation')
    finally:
        page.close()


if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--shots',type=Path)
    opt=args.parse_args()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            exercise(browser,'ru',1410,940,opt.shots)
            exercise(browser,'en',390,790,opt.shots)
        finally:
            browser.close()
