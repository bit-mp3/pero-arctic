"""Local-only spelling proof using the isolated server. No serial or external calls."""
import argparse
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from test_writing_tools_ui import put,select,snap


def case(browser,args,lang,theme,width,height,native):
    page=browser.new_page(viewport={'width':width,'height':height},locale=lang,has_touch=width<600)
    page.set_default_timeout(10000)
    page.add_init_script('localStorage.setItem("arctic-tour-seen-v1","1")')
    errors=[]
    calls=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    def guard(route):
        req=route.request;u=urlsplit(req.url)
        if u.scheme not in ('http','https'):
            return route.continue_()
        if u.hostname!='127.0.0.1' or any(endpoint in u.path for endpoint in
             ('/connect','/start-print','/jog','/send','/stop-print','/resume-print',
              '/pause-print','/control/','/unlock','/calibrate','/pen/')):
            errors.append(u.path)
            return route.abort()
        if u.path=='/api/proofreading':
            calls.append(req.post_data_json if req.method=='POST' else None)
            if not native:
                return route.fulfill(json={'success':True,'languages':[],'reason':'unavailable'})
        return route.continue_()
    page.route('**/*',guard)
    el=page.locator
    async_wait=page.wait_for_function
    try:
        rsp=page.goto('http://127.0.0.1:'+str(args.port)+'/')
        assert rsp.headers.get('x-pero-isolated-test')=='1'
        async_wait('window.arcticSpelling && window.writingTools && window.splitWriter?.child?.editor && window.compactReviewReady')
        page.evaluate('v=>window.PeroI18n.select(v)',lang)
        page.evaluate('v=>window.setStudioColors(null,null,v)',theme)
        source='Приввет, мир. Приввет снова!\nI made a mistakke.\nФормула $a=\\alpha$ и \x60кодд\x60.\nhttps://prvvett.example'
        styles=[{'align':'center','inline_runs':[dict(start=0,end=7,bold=True)]},
                {'page_break_before':True,'align':'left'}, {}, {}]
        put(page,source,styles)
        select(page,8,8)
        assert not calls
        def open_check():
            el('#ast-open').click()
            el('#ast-find').fill('опечат' if lang=='ru' else 'spelling')
            el('#ast-spell').click()
            el('#proofreading').wait_for()
            async_wait('!document.querySelector("#pr-language").disabled')
            assert el('#proofreading').evaluate('e=>[...e.querySelectorAll("input,textarea,select")].every(i=>i.labels[0]?.innerText||i.getAttribute("aria-label"))')
        def verify(name):
            snap(page,'#proofreading',args.shots,name)
            assert el('#proofreading .tools-body').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
            assert not errors,errors
        open_check()
        assert calls==[None],calls
        assert el('#pr-scope').input_value()=='all'
        if native:
            if not el('#pr-language [value=mixed]').count():
                print('SKIP native bilingual dictionaries unavailable',lang)
                return
            assert el('#pr-language').input_value()=='mixed'
            el('#pr-check').click()
            el('#pr-issue-0').wait_for(state='attached')
            assert [v['language'] for v in calls if v]==['ru-RU','en-US']
            assert all(not ({'alpha','prvvett','кодд','example'}&set(v['words'])) for v in calls if v)
            assert el('#pr-list button').count()==3,el('#pr-list').inner_text()
            assert el('#pr-context mark').inner_text()=='Приввет'
            assert el('#pr-option-0').inner_text()=='Привет'
            verify('spelling-'+lang+'-'+str(width))
            el('#pr-option-0').click()
            assert el('#pr-option-0').get_attribute('aria-pressed')=='true'
            assert page.evaluate('editor.text')==source
            el('#pr-remove').click()
            assert el('#pr-apply').is_disabled()
            el('#pr-option-0').click()
            if width<660:
                el('#pr-jump').select_option('2')
            else:
                el('#pr-issue-2').click()
            assert el('#pr-context mark').inner_text()=='mistakke'
            el('#pr-value').fill('$injected$')
            assert el('#pr-choose').is_disabled()
            el('#pr-value').fill('mistake')
            el('#pr-value').press('Enter')
            assert not el('#pr-apply').is_disabled()
            assert el('#pr-language').is_disabled()
            assert len(page.evaluate('editor.history.undoStack'))==0
            verify('spelling-review-'+lang+'-'+str(width))
            el('#pr-apply').click()
            expected=source.replace('Приввет','Привет',1).replace('mistakke','mistake')
        else:
            assert el('#pr-language').input_value()=='browser'
            assert not el('#pr-browser-text').evaluate('e=>e.spellcheck')
            assert el('#pr-browser-text').input_value()=='Приввет мир Приввет снова I made a mistakke Формула и'
            verify('spelling-manual-'+lang+'-'+str(width))
            # Verify toggle wiring using a blank fragment, never send any document to a provider.
            original=el('#pr-browser-text').input_value()
            el('#pr-browser-text').fill('')
            el('#pr-browser-enable').check()
            assert el('#pr-browser-text').evaluate('e=>e.spellcheck')
            el('#pr-browser-enable').uncheck()
            assert not el('#pr-browser-text').evaluate('e=>e.spellcheck')
            assert el('#pr-apply').is_disabled()
            el('#pr-browser-text').fill(original.replace('Приввет','Привет',1))
            assert not el('#pr-apply').is_disabled()
            el('#pr-apply').click()
            expected=source.replace('Приввет','Привет',1)
        el('#proofreading').wait_for(state='hidden')
        async_wait('s=>editor.text===s&&splitWriter.child.editor.text===s',arg=expected)
        assert page.evaluate('editor.caretIndex')==7
        first=page.evaluate('editor.realism.paragraph_styles[0]')
        assert first['align']=='center' and first['inline_runs']==[dict(start=0,end=6,bold=True)],first
        assert page.evaluate('editor.realism.paragraph_styles[1].page_break_before')
        assert page.evaluate('editor.history.undoStack.length')==1
        page.evaluate('editor.history.undo()')
        async_wait('s=>editor.text===s&&splitWriter.child.editor.text===s',arg=source)
        assert page.evaluate('editor.caretIndex')==8
        assert page.evaluate('editor.realism.paragraph_styles[0].inline_runs[0].end')==7
        page.evaluate('editor.history.redo()')
        async_wait('s=>editor.text===s&&splitWriter.child.editor.text===s',arg=expected)
        select(page,13,20)
        open_check()
        assert el('#pr-scope').input_value()=='selection'
        if native:
            el('#pr-check').click()
            el('#pr-issue-0').wait_for(state='attached')
            assert el('#pr-list button').count()==1
            assert calls[-1]['words']==['Приввет'],calls[-1]
            el('#pr-option-0').click()
        else:
            el('#pr-browser-text').fill('Привет')
        # A stale dialog must never overwrite edits from a newly opened document.
        page.evaluate('editor.text+="!"')
        el('#pr-apply').click()
        assert el('#proofreading .tools-error').is_visible()
        assert page.evaluate('editor.text')==expected+'!'
        page.keyboard.press('Escape')
        el('#proofreading').wait_for(state='hidden')
        assert not errors,errors
        print('PASS',lang,theme,width,'Windows' if native else 'manual','selection, styles, undo, redo, stale data and protected text')
    finally:
        if not page.is_closed():
            page.evaluate("""async () => {
                const ws=window.app?.ws;
                if (!ws || ws.readyState===WebSocket.CLOSED) return;
                await new Promise(resolve=>{ws.onclose=resolve;ws.close();setTimeout(resolve,700);});
            }""")
        page.close()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8894)
    parser.add_argument('--shots',type=Path)
    args=parser.parse_args()
    if args.shots:args.shots.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            for opts in [('ru','classic',1400,850,True),('en','material',390,750,True),
                         ('ru','material',1000,620,False),('en','classic',390,750,False)]:
                case(browser,args,*opts)
        finally:
            browser.close()


if __name__=='__main__':
    main()
