"""Double ruling, baseline and PDF proof. Requires an isolated serve_page_test.py only."""
import argparse
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright


def run(browser, port, locale, theme, width, height, shots):
    page=browser.new_page(viewport={'width':width,'height':height},locale=locale,has_touch=width<600)
    page.set_default_timeout(8000)
    errors=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.add_init_script('localStorage.setItem("arctic-tour-seen-v1","1")')
    requests=[]
    def gate(route):
        u=urlsplit(route.request.url)
        if u.hostname!='127.0.0.1' or any(token in u.path for token in
                ['/connect','/start-print','/jog','/send','/stop-print','/resume-print',
                 '/pause-print','/control/','/unlock','/calibrate','/pen/']):
            requests.append(u.path)
            return route.abort()
        return route.continue_()
    page.route('**/*',lambda route: gate(route) if route.request.url.startswith(('http://','https://')) else route.continue_())
    try:
        rsp=page.goto('http://127.0.0.1:'+str(port)+'/')
        assert rsp.headers.get('x-pero-isolated-test')=='1'
        page.wait_for_function('window.ArcticCopybook && window.startPointReady && window.workTemplatesReady && window.editor?.fontId')
        lang=locale[:2]
        page.evaluate('lang=>window.PeroI18n.select(lang)',lang)
        page.evaluate('theme=>window.setStudioColors(null,null,theme)',theme)
        page.evaluate(r'''async () => {
          const s=editor.exportProjectState();
          Object.assign(s,{text:'Мама\nПапа\nГород',pageWidth:210,pageHeight:297,pagePreset:'A4',marginTop:10,
            marginBottom:10,marginLeft:12,marginRight:12,gridType:'lined',fontSize:5,gridSettings:{
            ruleMm:8,lineCount:30,rowStride:1,lineMode:'step',writeOnLines:true,zeroOnBaseline:true},
            images:[],tables:[],sketches:[],graphs:[],formulas:[],codeBlocks:[],problemLayout:null});
          editor.importProjectState(s,false);
          await editor.flushCompilation();
          window.copybookInitial=JSON.stringify(visualizer.gcode);
        }''')
        page.locator('#ribbon-tab-layout').click()
        def open_ruling():
            page.locator('#guide-open-count').click()
            page.locator('#grid-guide-dialog').wait_for()
        open_ruling()
        choose=page.locator('#guide-type')
        dialog=page.locator('#grid-guide-dialog')
        assert choose.input_value()=='lined'
        choose.select_option('copybook')
        field=page.locator('#guide-copybook-height')
        assert field.input_value()=='4'
        assert field.get_attribute('name')=='copybookHeight'
        assert field.evaluate('e=>e.labels[0].innerText').strip()
        assert page.locator('#guide-copybook-panel canvas').get_attribute('aria-label')
        field.fill('8')
        assert page.locator('#guide-copybook-error').is_visible()
        assert page.locator('#guide-apply').is_disabled()
        field.fill('3.5')
        assert page.locator('#guide-copybook-error').is_hidden()
        page.locator('#guide-copybook-slant').check()
        assert not page.locator('#guide-apply').is_disabled()
        dialog.locator('select').first.focus()
        page.keyboard.press('Tab')
        assert page.evaluate('document.activeElement.id')=='guide-line-mode'
        assert dialog.locator('.modal-content').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        assert page.locator('#guide-copybook-panel').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        if shots:
            shots.mkdir(exist_ok=True,parents=True)
            dialog.locator('.modal-content').screenshot(path=shots/('copybook-'+lang+'-'+str(width)+'.png'),animations='disabled')
        if lang=='en':
            assert not page.evaluate(r'''()=>/[а-яё]/i.test(document.querySelector('#grid-guide-dialog').innerText)'''),dialog.inner_text()
        page.locator('#guide-apply').click()
        dialog.wait_for(state='hidden')
        info=page.evaluate('''async () => {
            await editor.flushCompilation();
            const p=editor.buildCompilePayload();
            return [editor.gridType,p.realism._guide_step,p.realism._guide_origin,p.page.zero_on_baseline,
              editor.gridSettings.copybook,editor.gridSettings.copybookHeight,editor.gridSettings.copybookSlant,
              editor.gridSettings.writeOnLines,window.copybookInitial===JSON.stringify(visualizer.gcode),visualizer.gcode.length,
              editor.documentLines.slice(0,3).map(line=>line.y)];
        }''')
        assert info[:9]==['lined',8,10,True,True,3.5,True,True,True] and info[9]>12,info
        assert info[10]==[10,18,26],info
        assert page.evaluate('''() => {
          const state=editor.exportProjectState();
          editor.importProjectState(state,false);
          const g=window.paperProfiles.capture().gridSettings;
          return g.copybook && g.copybookSlant && g.copybookHeight===3.5;
        }''')
        open_ruling()
        assert choose.input_value()=='copybook'
        assert field.input_value()=='3.5'
        page.locator('#guide-line-mode').select_option('count')
        page.locator('#guide-line-count').fill('400')
        assert page.locator('#guide-copybook-error').is_visible()
        page.locator('#guide-line-count').fill('33')
        assert page.locator('#guide-copybook-error').is_hidden()
        page.keyboard.press('Escape')
        dialog.wait_for(state='hidden')
        assert page.evaluate('editor.gridSettings.lineMode')=='step'
        page.evaluate('''() => {
          editor.gridSettings.writeOnLines=false;
          editor.gridSettings.zeroOnBaseline=false;
          editor.lineSpacing=11;
          editor.render();
        }''')
        open_ruling()
        page.locator('#guide-line-mode').select_option('count')
        page.locator('#guide-line-count').fill('33')
        page.locator('#guide-apply').click()
        meta=page.evaluate('''async () => {
          await editor.flushCompilation();
          const gs=editor.gridSettings;
          return [gs.manualSpacing,gs.writeOnLines,gs.lineMode,gs.lineCount,gs.zeroOnBaseline,
            editor.documentLines.slice(0,3).map(line=>line.y)];
        }''')
        assert meta[:5]==[11,True,'count',33,False],meta
        # Editor line metadata is intentionally rounded to a hundredth of a mm.
        assert meta[5]==[round(10+i*277/32,2) for i in range(3)],meta
        page.locator('#paper-profiles-open').click()
        profiles=page.locator('#paper-profiles-dialog')
        profiles.locator('select').select_option('builtin-copybook')
        assert ('прописи' if lang=='ru' else 'double ruling') in profiles.inner_text().lower()
        page.locator('#paper-profile-apply').click()
        profiles.wait_for(state='hidden')
        assert page.evaluate('editor.gridSettings.copybookHeight')==4
        page.keyboard.press('Control+Shift+K')
        page.locator('#ast-hub #ast-pdf').click()
        pdf=page.locator('dialog#ast-pdf')
        pdf.wait_for()
        assert pdf.locator('#pdf-double').is_checked()
        pdf.locator('#pdf-paper').uncheck()
        assert pdf.locator('#pdf-double').is_disabled()
        pdf.locator('#pdf-paper').check()
        with page.expect_response('**/api/export/sheet') as response:
            pdf.locator('#pdf-save').click()
        assert response.value.ok,response.value.status
        paper=response.value.request.post_data_json['options']['paper']
        assert paper['type']=='double' and paper['gap']==4 and paper['slant'],paper
        page.keyboard.press('Escape')
        pdf.wait_for(state='hidden')
        open_ruling()
        choose.select_option('lined')
        assert page.locator('#guide-copybook-panel').is_hidden()
        page.locator('#guide-apply').click()
        assert page.evaluate('!editor.gridSettings.copybook')
        page.keyboard.press('Control+Shift+K')
        page.locator('#ast-find').fill('прописи' if lang=='ru' else 'copybook')
        page.locator('#ast-copybook').click()
        dialog.wait_for(state='visible')
        assert choose.input_value()=='copybook'
        page.keyboard.press('Escape')
        assert page.evaluate('!editor.gridSettings.copybook')
        assert not errors,errors
        assert not requests,requests
        print('PASS',locale,theme,width,'baseline, commands, profiles and PDF')
    finally:
        if not page.is_closed():
            page.evaluate("""async () => {
                const ws=window.app?.ws;
                if (!ws || ws.readyState===WebSocket.CLOSED) return;
                await new Promise(resolve=>{
                    ws.onclose=resolve;
                    ws.close();
                    setTimeout(resolve,700);
                });
            }""")
        page.close()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8894)
    parser.add_argument('--shots',type=Path)
    args=parser.parse_args()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            for opts in [('ru-RU','classic',1400,850),('en-US','material',390,750),
                         ('ru-RU','material',1000,620),('en-US','classic',810,680)]:
                run(browser,args.port,*opts,args.shots)
        finally:
            browser.close()


if __name__=='__main__':
    main()
