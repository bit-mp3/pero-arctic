"""Page coordinates and alternate driver presets on the isolated non-hardware server."""
import argparse
import uuid
from pathlib import Path
from playwright.sync_api import sync_playwright


def exercise(browser, width, height, lang, shots):
    page=browser.new_page(viewport=dict(width=width,height=height))
    page.set_default_timeout(6000)
    errors=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.on('dialog',lambda d: (errors.append(d.message),d.dismiss()))
    actions=[]
    page.on('request',lambda r: actions.append(r.post_data_json) if r.url.endswith('/api/zero') else None)
    wait=page.wait_for_function
    click=page.click
    def hub(key):
        page.keyboard.press('Control+Shift+K')
        click('#ast-'+key)
    def capture(selector, name):
        obj=page.locator(selector)
        widths=obj.evaluate("""d=>[d,d.querySelector('.tools-body'), d.querySelector('footer')].filter(Boolean).map(n=>n.scrollWidth-n.clientWidth)""")
        assert max(widths)<=1,(selector,widths)
        assert not obj.evaluate("""d=>[...d.querySelectorAll('input,select,button')].filter(n=>n.getClientRects().length&&
            !(n.labels?.length||n.ariaLabel||n.getAttribute('aria-labelledby')||n.textContent.trim())).map(n=>n.id||n.tagName)""")
        if shots:
            shots.mkdir(parents=True,exist_ok=True)
            obj.screenshot(path=str(shots/(name+'-'+lang+'.png')),animations='disabled')
    try:
        res=page.goto('http://127.0.0.1:8894/')
        assert res.headers.get('x-pero-isolated-test')=='1'
        wait('window.documentTools && window.editor?.fontId && window.startPointReady')
        page.evaluate(r"""async lang=>{
          await app.sessionReady;window.PeroI18n.select(lang);
          const p=editor.exportProjectState();Object.assign(p,{text:'Geometry 0123\nABCD 12345',pagePreset:'A4',
             pageWidth:210,pageHeight:297,activePageIdx:0,gridType:'squared',fontSize:6,
             marginLeft:10,marginRight:10,marginTop:8,marginBottom:8,graphs:[],images:[],sketches:[],
             problemLayout:null,tables:[],formulas:[],codeBlocks:[],fontId:'font_01'});
          p.realism.paragraph_styles=[];p.realism.ink_studio={};
          Object.assign(p.gridSettings,{gridOrigin:null,cellMm:5,writeOnLines:true,firstRule:0,zeroAtFirstStroke:false,zeroOnBaseline:false,zeroAtFirstLineX:false});
          editor.importProjectState(p,false);editor.caretIndex=0;
          await editor.flushCompilation();
        }""",lang)
        assert not page.evaluate('app.isConnected||app.isVirtual')
        page.keyboard.press('Control+Shift+K')
        page.fill('#ast-find','первая строка' if lang=='ru' else 'start row')
        page.keyboard.press('ArrowDown')
        assert page.evaluate('document.activeElement.id')=='ast-origin'
        page.keyboard.press('Enter')
        page.select_option('#mp-reference','ink')
        page.fill('#mp-rule','1')
        assert page.is_disabled('#mp-origin')
        page.fill('#mp-rule','4')
        click('#mp-origin')
        wait('!!visualizer.stats?.first_ink_origin && !document.getElementById("mp-origin").disabled')
        assert page.evaluate("visualizer.strokes[0][0]")==[0,0]
        assert page.evaluate('editor.gridSettings.firstRule')==4
        page.select_option('#mp-reference','grid')
        page.fill('#mp-col','2')
        page.fill('#mp-row','4')
        click('#mp-origin')
        wait('visualizer.stats?.print_origin_x===10 && visualizer.stats?.print_origin_y===20 && !document.getElementById("mp-origin").disabled')
        capture('#motion-studio','place')
        page.keyboard.press('Escape')
        grid=page.evaluate('editor.exportProjectState()')
        gs=grid['gridSettings']
        assert not gs['zeroAtFirstStroke'] and not gs['zeroOnBaseline']
        assert gs['gridOrigin']==dict(column=2,row=4,pitch=5,width=210,height=297),gs
        page.evaluate("editor.history.undo()")
        wait("arcticOrigin.current()==='ink' && !motionStudio.gridZero(editor)")
        page.evaluate("editor.history.redo()")
        wait("arcticOrigin.current()==='grid' && motionStudio.gridZero(editor)?.row===4")
        assert page.evaluate("""async p=>{
          delete p.gridSettings.gridOrigin;editor.importProjectState(p,false);
          await editor.flushCompilation();return !motionStudio.gridZero(editor)&&arcticOrigin.current()!=='grid';
        }""",grid)
        assert page.evaluate("""async p=>{
          editor.importProjectState(p,false);await editor.flushCompilation();
          return motionStudio.gridZero(editor).row===4;
        }""",grid)
        # A plain sheet temporarily suspends the numbered rule, while the
        # chosen physical point must stay where the user placed the pen.
        assert page.evaluate("""async()=>{
          const ed=editor;
          ed.setGridType('none');ed.triggerRecompile();
          if(!await ed.flushCompilation()||ed.buildCompilePayload().page.first_rule)return false;
          const hidden=ed.exportProjectState();ed.importProjectState(hidden,false);
          if(!await ed.flushCompilation()||visualizer.stats.print_origin_x!==10||visualizer.stats.print_origin_y!==20)return false;
          ed.setGridType('squared');ed.triggerRecompile();
          return await ed.flushCompilation()&&ed.buildCompilePayload().page.first_rule===4&&
            visualizer.stats.print_origin_x===10&&visualizer.stats.print_origin_y===20;
        }""")
        assert not page.evaluate("""async()=>{
          editor.gridSettings.cellMm=6;editor.triggerRecompile();return await editor.flushCompilation();
        }""")
        page.locator('#document-origin-error').wait_for()
        assert not page.evaluate("""async()=>{
          editor.gridSettings.cellMm=5;editor.marginTop=24;editor.triggerRecompile();return await editor.flushCompilation();
        }""")
        assert '4' in page.inner_text('#document-origin-error')
        assert page.evaluate('async p=>{editor.importProjectState(p,false);return await editor.flushCompilation()}',grid)
        assert page.locator('#document-origin-error').count()==0
        assert not actions
        hub('virtual')
        click('#vp-connect')
        wait('app.isVirtual===true && !document.querySelector("dialog[open]")')
        settings=page.evaluate("JSON.stringify([editor.gridSettings,editor.gridType,motionStudio.gridZero(editor)])")
        page.evaluate('document.getElementById("set-start-point").click()')
        wait('!document.getElementById("set-start-point").disabled')
        assert actions==[{'axes':'XY','link':page.evaluate('visualizer.link')}],actions
        assert settings==page.evaluate("JSON.stringify([editor.gridSettings,editor.gridType,motionStudio.gridZero(editor)])")
        trace=page.evaluate("fetch('/api/virtual-plotter').then(r=>r.json()).then(d=>d.trace)")
        assert trace['touches']==0 and trace['position']==[0,0,0],trace['position']
        await_origin="""async()=>{await arcticOrigin.change('page');await editor.flushCompilation();
          return arcticOrigin.needsReview(visualizer.link)}"""
        assert page.evaluate(await_origin)
        click('#btn-start-print')
        page.locator('#pp-confirm-origin').wait_for()
        assert page.locator('#pp-confirm-origin').is_disabled()
        assert page.locator('#pp-remember-xy').is_disabled()
        capture('#pp-review','origin-check')
        page.keyboard.press('Escape')
        wait('!visualizer.printRangeLocked')
        assert len(actions)==1
        assert page.evaluate('arcticOrigin.needsReview(visualizer.link)')
        click('#btn-start-print')
        page.locator('.pp-ack input').check()
        click('#pp-remember-xy')
        wait('!visualizer.printRangeLocked&&!arcticOrigin.needsReview(visualizer.link)')
        assert len(actions)==2 and actions[1]==actions[0],actions
        trace=page.evaluate("fetch('/api/virtual-plotter').then(r=>r.json()).then(d=>d.trace)")
        assert trace['touches']==0 and trace['position']==[0,0,0],trace['position']
        assert page.evaluate("async p=>{editor.importProjectState(p,false);return await editor.flushCompilation()}",grid)
        hub('virtual')
        click('#vp-disconnect')
        wait('!app.isVirtual && !app.isConnected')
        hub('controller')
        page.select_option('#ds-mode','marlin_z')
        page.fill('#ds-xmin','-300')
        page.fill('#ds-ymin','-300')
        page.fill('#ds-feed','820')
        page.check('#ds-swap')
        page.check('#ds-first')
        page.uncheck('#ds-dry')
        click('#ds-presets')
        key='Marlin XY '+uuid.uuid4().hex[:6]
        page.fill('#ds-name',key)
        click('#ds-save')
        wait('k=>document.querySelector("#ds-preset").value===k',arg=key)
        page.select_option('#ds-mode','grbl_z')
        page.uncheck('#ds-swap')
        page.fill('#ds-feed','620')
        click('#ds-load')
        assert page.is_checked('#ds-swap') and page.is_checked('#ds-dry')
        assert not page.is_checked('#ds-first') and not page.is_checked('#ds-confirm')
        assert page.input_value('#ds-mode')=='marlin_z' and page.input_value('#ds-feed')=='820'
        page.check('#ds-first')
        click('#ds-build')
        wait('!document.getElementById("ds-file").disabled')
        capture('#device-studio','drivers')
        with page.expect_download() as downloaded:
            click('#ds-file')
        code=downloaded.value.path().read_text(encoding='ascii')
        assert 'G21' in code and 'X0' in code and 'Y0' in code,code[:250]
        page.fill('#ds-feed','700')
        assert page.is_disabled('#ds-file') and page.is_disabled('#ds-start')
        page.select_option('#ds-mode','marlin_e')
        page.fill('#ds-e_drop','1.25')
        page.uncheck('#ds-dry')
        assert not page.is_checked('#ds-e-ready')
        page.check('#ds-e-ready')
        click('#ds-build')
        wait('!document.getElementById("ds-file").disabled')
        assert page.is_disabled('#ds-start')
        with page.expect_download() as efile:
            click('#ds-file')
        script=efile.value.path().read_text(encoding='ascii')
        assert 'G1 E1.250' in script and 'G1 E-1.250' in script and 'M302' not in script
        assert not errors,errors[:3]
        print('PASS',width,lang,'page origins, row 4, XY-only zero, swapped Marlin preset, dry file')
    except Exception:
        print(errors[:3],page.evaluate("""[document.querySelector('dialog[open]')?.id,document.activeElement.id,
            document.querySelector('dialog[open] footer')?.innerText,window.visualizer?.stats?.first_ink_origin,
            window.visualizer?.stats?.print_origin_x,window.visualizer?.stats?.print_origin_y]"""))
        raise
    finally:
        if page.evaluate('!!window.app?.isVirtual'):
            page.evaluate("fetch('/api/disconnect',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({virtual_only:true})})")
        page.close()


if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--shots',type=Path)
    opt=args.parse_args()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            exercise(browser,1410,940,'ru',opt.shots)
            exercise(browser,390,790,'en',opt.shots)
        finally:
            browser.close()
