"""Non-sequential sheets, offline presets, firmware-free range review and stale guards."""
from pathlib import Path
import argparse
import json
from playwright.sync_api import sync_playwright


def run(browser, w, h, lang, shots):
    errors=[]
    sent=[]
    page=browser.new_page(viewport={'width':w,'height':h})
    page.set_default_timeout(5800)
    page.on('pageerror',lambda e:errors.append(str(e)))
    def dialog(d):
        if d.type=='confirm' and any(s in d.message for s in ('Применить?', 'Apply?', 'Заменить набор','Replace preset','Add without','Добавить наборы')):
            d.accept()
        else:
            errors.append(d.message)
            d.dismiss()
    page.on('dialog',dialog)
    def visit(r):
        if r.url.endswith('/api/start-print'):
            sent.append(r.post_data_json['page'])
    page.on('request',visit)
    wait=page.wait_for_function
    click=lambda s:page.locator(s).click()
    def hub(key):
        page.keyboard.press('Control+Shift+K')
        click('#ast-'+key)
    def open_run():
        hub('run')
        page.locator('#run-pages').wait_for()
    def capture(selector,name):
        node=page.locator(selector)
        node.wait_for()
        check=node.evaluate("""d=>[d.scrollWidth-d.clientWidth,
          d.querySelector('.tools-body').scrollWidth-d.querySelector('.tools-body').clientWidth,
          [...d.querySelectorAll('input,button,select')].filter(n=>n.getClientRects().length&&
            !(n.labels?.length||n.ariaLabel||n.getAttribute('aria-labelledby')||n.textContent.trim())).length]""")
        assert max(check)<2 and check[2]==0,(selector,check)
        if shots:
            shots.mkdir(parents=True,exist_ok=True)
            node.screenshot(path=str(shots/(name+'-'+lang+'.png')),animations='disabled')
    try:
        req=page.goto('http://127.0.0.1:8894/')
        assert req.headers.get('x-pero-isolated-test')=='1'
        wait('window.documentTools && window.editor?.fontId && window.arcticRun')
        page.evaluate(r"""async lang=>{
          await app.sessionReady;window.PeroI18n.select(lang);
          const p=editor.exportProjectState();Object.assign(p,{text:'Arctic\nWorld\nHi',pagePreset:'A4',pageWidth:210,pageHeight:297,
            gridType:'none',fontSize:6,fontId:'font_01',marginLeft:12,marginRight:12,marginTop:10,marginBottom:10,
            images:[],tables:[],graphs:[],formulas:[],code_blocks:[],problemLayout:null,sketches:[]});
          p.gridSettings.writeOnLines=false;p.gridSettings.zeroOnBaseline=false;p.gridSettings.zeroAtFirstLineX=false;
          p.realism.paragraph_styles=[{},{page_break_before:true},{page_break_before:true}];
          p.realism.natural_typos=false;p.realism.ink_studio={};
          editor.importProjectState(p,false);editor.setPage(0);await editor.flushCompilation();
        }""",lang)
        wait('editor.totalPages===3 && visualizer.strokes.length>5')
        assert page.evaluate('arcticRun.parse("3-2,1",3)')==[2,1,0]
        open_run()
        page.locator('#run-pages').fill('3,3')
        assert page.locator('#run-prepare').is_disabled()
        page.locator('#run-pages').fill('3,1')
        page.locator('#run-speed').select_option('9000,11000')
        if page.locator('#run-ack').is_visible():
            assert not page.locator('#run-ack').is_checked()
        page.locator('#run-speed').select_option('3500,5500')
        page.locator('#run-sound').uncheck()
        page.locator('#run-flash').check()
        capture('#sheet-run','run')
        click('#run-save')
        wait("document.getElementById('cfg-feed').value==='3500'")
        page.locator('#sheet-run .ast-tabs button').nth(1).click()
        name='Динамика' if lang=='ru' else 'Dynamics'
        page.locator('#run-name').fill(name)
        click('#run-store')
        wait("v=>document.getElementById('run-subject').selectedOptions[0]?.textContent===v",arg=name)
        capture('#sheet-run','subject')
        with page.expect_download() as save:
            click('#run-download')
        data=json.loads(Path(save.value.path()).read_text('utf-8'))
        assert data['subjects'][0]['fontSize']==6
        assert 'Arctic\nWorld' not in str(data) and 'penDown' not in str(data) and 'text' not in data['subjects'][0]
        click('#run-close')
        page.evaluate("editor.fontSize=9;editor.triggerRecompile()")
        open_run()
        assert page.locator('#run-flash').is_checked() and not page.locator('#run-sound').is_checked()
        page.locator('#sheet-run .ast-tabs button').nth(1).click()
        click('#run-apply')
        wait("editor.fontSize===6 && !document.getElementById('sheet-run')")
        assert page.evaluate('editor.text')=='Arctic\nWorld\nHi'
        assert page.evaluate("visualizer.setPrintGroups([[0,0],[3,4]])")
        hub('controller')
        assert page.locator('#ds-selected').is_checked()
        with page.expect_request(lambda r:r.url.endswith('/api/device-profile') and r.method=='POST') as plan:
            click('#ds-build')
        assert len(plan.value.post_data_json['strokes'])==3
        wait("!document.getElementById('ds-build').disabled")
        assert not sent
        page.keyboard.press('Escape')
        stale=page.evaluate("""()=>{
          const v=visualizer;v.resetPrintRange();v.setEndStrokeIndex(4);
          v.setSimulationData(v.strokes.slice(0,2),v.gcode,v.stats,v.simulationPageKey);
          const stale=v.rangeStale;v.resetPrintRange();editor.triggerRecompile();return stale;
        }""")
        assert stale
        assert not page.evaluate('app.isConnected||app.isVirtual')
        hub('virtual')
        page.locator('#vp-speed').select_option('25')
        click('#vp-connect')
        wait('app.isVirtual===true')
        open_run()
        page.locator('#run-pages').fill('3,1')
        click('#run-prepare')
        wait('arcticRun.current()===2 && editor.activePageIdx===2')
        assert not sent and page.evaluate('app.isVirtual')
        click('#btn-start-print')
        wait('!visualizer.isStreaming && app.nextPrintPage?.page===0',timeout=20000)
        assert sent==[2],sent
        click('#btn-modal-continue')
        wait("!visualizer.isStreaming && !arcticRun.active() && !document.getElementById('flip-page-modal').classList.contains('hidden')",timeout=20000)
        assert sent==[2,0],sent
        assert not page.locator('#btn-modal-continue').is_visible()
        click('#btn-modal-close')
        assert not errors,errors[:4]
        print('PASS',w,lang,'settings, presets, exact 3-stroke subset, range invalidation, manual run 3 to 1',flush=True)
    except Exception:
        print(errors[:3],sent,page.evaluate("""[document.querySelector('dialog[open]')?.id,document.querySelector('dialog[open] footer')?.innerText,editor.activePageIdx,
                window.visualizer?.isStreaming,document.getElementById('modal-text')?.innerText]"""))
        raise
    finally:
        if page.evaluate('!!window.app?.isVirtual'):
            page.evaluate("""async()=>{if(visualizer.isStreaming)await visualizer.stopPrint();
              if(app.isVirtual)await fetch('/api/disconnect',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})}""")
        page.close()

if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--shots',type=Path)
    opt=args.parse_args()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            run(browser,1410,940,'ru',opt.shots)
            run(browser,390,790,'en',opt.shots)
        finally:
            browser.close()
