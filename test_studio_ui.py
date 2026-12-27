"""Main-window Studio workflows. Requires only the isolated test server, no real device."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright


def exercise(browser, width, height, lang, shots):
    page = browser.new_page(viewport=dict(width=width,height=height))
    page.set_default_timeout(6200)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    def alert(d):
        errors.append(d.message)
        d.dismiss()
    page.on('dialog',alert)
    click=lambda s:page.locator(s).click()
    wait=page.wait_for_function
    def open_tool(name):
        page.keyboard.press('Control+Shift+K')
        click('#ast-'+name)

    def verify(selector, stem=None):
        obj=page.locator(selector)
        obj.wait_for()
        sizes=obj.evaluate("""x=>{const b=x.getBoundingClientRect();
          return [b.left,b.top,b.right,b.bottom,x.clientWidth,x.scrollWidth,
           [...x.querySelectorAll('input,textarea,select')].filter(n=>n.getClientRects().length&&
              !n.labels?.length&&!n.ariaLabel&&!n.getAttribute('aria-labelledby')).length]}""")
        assert sizes[0]>=-1 and sizes[1]>=-1 and sizes[2]<=width+1 and sizes[3]<=height+1,sizes
        assert sizes[4]>=sizes[5]-1 and sizes[6]==0,(selector,sizes)
        if shots and stem:
            shots.mkdir(parents=True,exist_ok=True)
            obj.screenshot(path=str(shots/(stem+'-'+lang+'.png')),animations='disabled')

    def check_machine():
        assert page.evaluate('app.isVirtual===true')
        return page.evaluate("fetch('/api/virtual-plotter').then(r=>r.json()).then(d=>d.trace)")

    try:
        res=page.goto('http://127.0.0.1:8894/')
        assert res.headers.get('x-pero-isolated-test')=='1'
        wait('window.documentTools && window.editor?.fontId && window.arcticAxes && window.arcticPreflight')
        page.evaluate(r"""async lang=>{
          await app.sessionReady;window.PeroI18n.select(lang);
          const p=editor.exportProjectState();Object.assign(p,{text:'Geometry 0123\nABCD 12345',pagePreset:'A4',
             pageWidth:210,pageHeight:297,activePageIdx:0,gridType:'squared',fontSize:6,
             marginLeft:10,marginRight:10,marginTop:8,marginBottom:8,graphs:[],images:[],sketches:[],
             problemLayout:null,tables:[],formulas:[],codeBlocks:[],fontId:'font_01'});
          p.realism.paragraph_styles=[];p.realism.ink_studio={};p.gridSettings.cellMm=5;
          editor.importProjectState(p,false);editor.caretIndex=0;
          await editor.flushCompilation();
        }""",lang)
        assert not page.evaluate('app.isConnected||app.isVirtual')
        page.keyboard.press("Control+Shift+K")
        verify('#ast-hub','toolbox')
        assert page.locator('#ast-hub .ast-choice').count()>=28
        page.locator('#ast-find').fill('QR')
        assert page.locator('#ast-qr').is_visible()
        page.locator('#ast-find').fill('')
        page.keyboard.press('Escape')
        wait("!document.querySelector('#ast-hub')")
        open_tool('axes')
        verify('#axis-check')
        assert page.locator('#ax-x-plus').is_disabled()
        page.keyboard.press('Escape')
        open_tool('preflight')
        verify('#pp-review','preflight-offline')
        click('#ac-proof-ink')
        wait('document.querySelector("#pp-review canvas").classList.contains("ap-pan")')
        verify('#pp-review','preflight-zoom')
        page.locator('#pp-review canvas').press('ArrowRight')
        page.locator('#pp-review canvas').press('0')
        wait('document.querySelector("#pp-review .ap-camera output").textContent==="100%"')
        assert not page.locator('#pp-frame').count()
        click('#pp-close')
        open_tool('virtual')
        page.locator('#vp-speed').select_option('25')
        verify('#vp-studio','virtual')
        click('#vp-connect')
        wait('window.app.isVirtual===true')
        assert check_machine()['touches']==0
        open_tool('axes')
        page.locator('#ax-arm').check()
        wait("!document.querySelector('#ax-x-plus').disabled")
        verify('#axis-check','axes')
        click('#ax-z-plus')
        wait("!document.querySelector('#ax-z-minus').disabled")
        assert page.locator('#ax-x-plus').is_disabled()
        held=check_machine()['position']
        page.keyboard.press('Escape')
        open_tool('calibration')
        page.locator('#precision-dialog .pc-nav button').nth(2).click()
        click('#pt-record')
        wait("document.getElementById('pt-edge')?.value==='0.1'")
        assert check_machine()['position']==held
        assert page.locator('#pt-press').input_value()=='0'
        page.locator('#precision-dialog .pt-contact summary').click()
        click('#pt-fit')
        click('#pt-preview')
        wait("document.querySelectorAll('.pt-results button').length===12")
        verify('#precision-dialog','contact')
        assert check_machine()['position']==held
        assert check_machine()['touches']==0
        page.keyboard.press('Escape')
        open_tool('axes')
        page.locator('#ax-arm').check()
        wait("!document.querySelector('#ax-z-minus').disabled")
        click('#ax-z-minus')
        wait("!document.querySelector('#ax-x-plus').disabled")
        for a in ('x','y'):
            for sign in ('plus','minus'):
                b='#ax-'+a+'-'+sign
                click(b)
                wait("!document.querySelector('#ax-x-plus').disabled")
        assert check_machine()['position']==[0,0,0]
        for a in 'XYZ':
            click('#ax-observe-'+a+'0')
        assert any(w in page.locator('.ax-answer[role=status]').inner_text() for w in ('совпадают','match'))
        page.locator('#axis-check .ast-tabs button').nth(2).click()
        verify('#axis-check','pen-help')
        page.keyboard.press('Escape')
        open_tool('calibration')
        page.locator('#precision-dialog .pc-nav button').nth(1).click()
        assert not page.locator('#pc-follow').is_checked()
        click('#pc-probe summary')
        wait('!document.getElementById("pc-probe-arm").disabled')
        assert page.locator('#pc-probe-Z-more').is_disabled()
        page.locator('#pc-probe-arm').check()
        click('#pc-probe-Z-more')
        wait('!document.getElementById("pc-probe-Z-less").disabled')
        assert page.locator('#pc-probe-X-more').is_disabled()
        click('#pc-probe-capture')
        wait('document.querySelector("#pc-probe .ap-msg").textContent.length>0')
        assert check_machine()['position']==[0,0,.1]
        verify('#precision-dialog','probe')
        # An invalid reading disarms motion. Record one accepted point using
        # the simulated pen at a height just above virtual contact.
        assert not page.locator('#pc-probe-arm').is_checked()
        page.locator('#pc-probe-arm').check()
        click('#pc-probe-Z-less')
        wait('!document.getElementById("pc-probe-X-more").disabled')
        assert check_machine()['contact']>4 and float(page.locator('.pc-map input').first.input_value())==5
        page.select_option('#pc-probe-step-Z','0.2')
        for direction in ('more','less'):
            for _ in range(20):
                click('#pc-probe-Z-'+direction)
                wait('!document.getElementById("pc-probe-read").disabled')
            if direction=='more':
                probe_position=check_machine()['position']
                assert [round(v,5) for v in probe_position]==[0,0,4],probe_position
                page.select_option('#pc-probe-point','4')
                click('#pc-probe-capture')
                wait('document.querySelectorAll(".pc-map input")[4].valueAsNumber===4')
                assert page.locator('#pc-probe-X-more').is_disabled()
                verify('#precision-dialog','probe-saved')
        click('#pc-probe summary')
        assert [round(v,5) for v in check_machine()['position']]==[0,0,0]
        vals=page.locator('.pc-map input')
        down=float(vals.first.input_value())
        vals.nth(2).fill(str(down-.6))
        vals.nth(3).fill(str(down-.35))
        vals.nth(5).fill(str(down-.12))
        page.locator('#pc-follow').check()
        verify('#precision-dialog','paper-curve')
        click('#pc-map-apply')
        page.locator('#pc-map-clear').wait_for()
        assert page.evaluate("fetch('/api/paper-skew').then(r=>r.json()).then(d=>d.surface.continuous)")
        assert check_machine()['touches']==0
        click('#pc-map-clear')
        page.locator('#pc-map-clear').wait_for(state='detached')
        assert not page.locator('#pc-follow').is_checked()
        page.keyboard.press('Escape')
        open_tool('motion')
        assert page.locator('#mp-contact').is_disabled()
        page.locator('#mp-contact-on').check()
        page.locator('#mp-contact').fill(str(down-.2))
        page.locator('#mp-direction').fill('0.5')
        verify('#motion-studio','pressure-limit')
        assert page.locator('#mp-save').bounding_box()['y']<height-32
        click('#mp-save')
        wait('window.motionStudio.profile()?.direction===.5')
        assert abs(page.evaluate('editor.buildCompilePayload().machine.motion.contact')-(down-.2))<.001
        assert check_machine()['touches']==0
        click('#mp-reset')
        wait('window.motionStudio.profile()===null')
        page.keyboard.press('Escape')
        open_tool('preflight')
        verify('#pp-review','preflight')
        assert page.locator('#pp-frame').is_disabled()
        page.locator('.pp-ack input').check()
        assert check_machine()['touches']==0
        click('#pp-frame')
        wait("!window.visualizer.printRangeLocked && document.querySelector('#print-progress-pct').textContent.startsWith('100%')",timeout=12000)
        assert check_machine()['touches']==0
        assert page.locator('#flip-page-modal').is_hidden()
        page.keyboard.press('Control+p')
        assert check_machine()['touches']==0
        click('#btn-start-print')
        wait("visualizer.isStreaming && visualizer._activePrintToken && document.querySelector('#cs-lift-pause:not([hidden]):enabled')")
        click('#cs-lift-pause')
        wait("window.visualizer.isPaused && document.querySelector('#cs-pause-info:not([hidden])')",timeout=12000)
        token=page.evaluate("visualizer._activePrintToken")
        click('#print-more-button')
        page.keyboard.press('Escape')
        assert page.locator('#btn-ink-ride').is_hidden()
        click('#print-more-button')
        click('#btn-ink-ride')
        page.locator('#ink-ride-start').wait_for()
        assert page.locator('.print-dock #btn-stop-print').is_enabled()
        page.keyboard.press('Escape')
        assert page.locator('#ink-ride').is_hidden()
        assert page.evaluate("visualizer.isPaused && visualizer._activePrintToken") == token
        trace=check_machine()
        assert trace['state']=='Idle' and trace['position'][2]==0,trace['position']
        page.evaluate("document.getElementById('page-settings-dialog').showModal()")
        page.locator('#page-settings-dialog .cs-quick-stop').wait_for()
        verify('#page-settings-dialog','modal-stop')
        page.keyboard.press('Escape')
        page.evaluate("""() => {
          window.originalWS=app.ws.onmessage;
          app.ws.onmessage=event=>{
            const m=JSON.parse(event.data);
            if(m.type==='job_completed'||(m.type==='progress'&&!m.data.streaming)){
              window.missed=(window.missed||0)+1;
              return;
            }
            originalWS(event);
          };
        }""")
        click('#btn-resume-print')
        wait("!window.visualizer.isStreaming && !document.getElementById('flip-page-modal').classList.contains('hidden')",timeout=20000)
        assert page.evaluate("window.missed>=1")
        page.evaluate("app.ws.onmessage=window.originalWS;void 0")
        assert check_machine()['touches']>0
        click('#btn-modal-close')
        click('#btn-start-print')
        wait("visualizer.isStreaming && visualizer._activePrintToken && document.querySelector('#cs-lift-pause:not([hidden]):enabled')")
        assert page.locator('#cs-finish-lift').is_hidden()
        click('#cs-lift-pause')
        page.locator('#cs-finish-lift').wait_for()
        paused=check_machine()
        assert paused['state']=='Idle' and paused['position'][2]==0
        click('#cs-finish-lift')
        wait("!visualizer.isStreaming && !visualizer._activePrintToken && !visualizer.isPaused")
        after=check_machine()
        assert after['position']==paused['position'] and after['touches']==paused['touches']
        assert page.locator('#flip-page-modal').is_hidden()
        assert page.locator('#cs-finish-lift').is_hidden()
        open_tool('virtual')
        page.locator('#vp-disconnect:enabled').wait_for()
        verify('#vp-studio','paper')
        click('#ac-sim-ink:enabled')
        wait('document.querySelector("#vp-studio canvas").classList.contains("ap-pan")')
        verify('#vp-studio','paper-zoom')
        click('#ac-sim-all')
        wait('document.querySelector("#vp-studio .ap-camera output").textContent==="100%"')
        click('#vp-disconnect')
        wait('window.app.isVirtual===false && !window.app.isConnected')
        assert not errors,errors[:4]
        print('PASS',width,lang,'dialogs, keyboard, jog interlock, raised frame, lifted pause, accessible stop, resume')
    except Exception:
        print('Errors',errors[:4],page.evaluate("""[document.querySelector('dialog[open]')?.id,window.app?.isVirtual,
          window.visualizer?.isStreaming,document.getElementById('cs-pause-info')?.textContent,
          document.querySelector('dialog[open] footer')?.innerText]"""))
        raise
    finally:
        if page.evaluate('!!window.app?.isVirtual'):
            page.evaluate("""async()=>{if(visualizer.isStreaming)await visualizer.stopPrint();
              if (app.isVirtual)await fetch('/api/disconnect',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})}""")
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
