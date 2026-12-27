"""Headless Edge on the isolated app. No ESP3D or other device traffic is allowed."""
import argparse
from pathlib import Path
from urllib.parse import urlsplit


def run(url, screens):
    from playwright.sync_api import sync_playwright, expect
    if urlsplit(url).hostname != '127.0.0.1':
        raise ValueError('Only the local isolated server may be used.')
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge',headless=True)
        try:
            ctx = browser.new_context(viewport={'width':1450,'height':920},locale='ru-RU',service_workers='block')
            calls, errors, unexpected, file_list = [], [], [], [
                {'name':'SKETCH.NC', 'alias':'SKETCH.NC','size':'285.62 KB'},
                {'name':'Notes', 'alias':'NOTES','size':'-1'},
                {'name':'PAGES.NC', 'alias':'PAGES.NC','size':'42.10 KB'},
                {'name':'CURVE.NC', 'alias':'CURVE.NC','size':'37.93 KB'}]
            action_error = [None]
            compiled = {}
            def card_data():
                return {'view':'test-view', 'card':{'total':'7.45 GB','used':'1.42 GB','occupation':19,'files':file_list}}
            def route(r):
                u = urlsplit(r.request.url)
                if u.hostname != '127.0.0.1' or any(a in u.path for a in ('start-print','/api/command','/api/pen/','/api/jog','/api/zero','/api/connect')):
                    unexpected.append(u.path)
                    return r.abort()
                if u.path == '/api/project/autosave' and r.request.method=='GET':
                    return r.fulfill(json={'success':False})
                if u.path == '/api/compile-document':
                    response = r.fetch(max_redirects=0)
                    if response.ok:
                        result = response.json()
                        if result.get('prepared_compile_id'):
                            compiled[result['prepared_compile_id']] = result
                    return r.fulfill(response=response)
                if not u.path.startswith('/api/esp-storage/'):
                    return r.continue_()
                method = u.path.rsplit('/',1)[1]
                raw = r.request.post_data_json
                calls.append((method,raw))
                assert r.request.method == 'POST'
                assert raw['host']=='192.168.1.25'
                if action_error[0] == method:
                    return r.fulfill(status=409,json={'success':False,'code':'exists','error':'Имя занято.', 'error_en':'Name in use.'})
                if method=='list':
                    assert set(raw)=={'host','idle'} and raw['idle'] is True
                    return r.fulfill(json={'success':True,**card_data()})
                if method=='prepare':
                    assert set(raw)=={'host','name','view','compile_id'}
                    assert len(raw['compile_id'])==32 and raw['view']=='test-view'
                    assert raw['name']=='PAGE12.NC'
                    actual = compiled[raw['compile_id']]
                    lines = [s.partition(';')[0].strip() for s in actual['gcode_full']]
                    payload = '\n'.join(s for s in lines if s)+'\n'
                    assert 'G1 X' in payload
                    return r.fulfill(json=dict(success=True,name=raw['name'],token='fake-once',
                        host=raw['host'],page=actual['current_page'],size=len(payload),expires=120,
                        lines=payload.count('\n'),strokes=len(actual['print_strokes'])))
                assert method=='upload'
                assert raw=={'token':'fake-once','name':'PAGE12.NC','host':'192.168.1.25','confirmed':True,'idle':True}
                file_list.append({'name':'PAGE12.NC','alias':'PAGE12.NC','size':'45.50 KB'})
                return r.fulfill(json={'success':True,'name':raw['name'],**card_data()})
            ctx.route('**/*',route)
            page = ctx.new_page()
            page.on('pageerror',lambda e: errors.append(str(e)))
            page.set_default_timeout(12000)
            response = page.goto(url)
            if response.headers.get('x-pero-isolated-test') != '1':
                raise RuntimeError('Use serve_page_test.py with hardware disabled.')
            page.wait_for_function('window.app?.editor && window.EspStorage && window.documentToolsReady')
            page.locator('#interface-language').select_option('ru')
            page.evaluate("""async () => {
                const ed = window.app.editor;
                ed.text='Arctic';
                ed.tables = [];ed.images=[];ed.sketches=[];
                const paths=[];
                for (let r=0;r<24;r++) {
                  const pts=[];
                  for (let i=0;i<120;i++) {
                    const x=i/119;
                    pts.push([120*x,6+r*3+Math.sin(x*12+r*.18)*Math.sin(Math.PI*x)*11+.2*r]);
                  }
                  paths.push(pts);
                }
                ed.addSketch(paths,110,73,20,45,120,80,0,0,'#16417b',1.25,false);
                await ed.flushCompilation();
            }""")
            page.locator('#ast-open').click()
            assert page.evaluate('visualizer.setPrintGroups([[0,0],[3,4]])')
            page.locator('#ast-esp-storage').click()
            d=page.locator('#esp-storage')
            expect(d).to_be_visible()
            assert not calls
            read, prepare, write = [d.locator('#esp-'+x) for x in ('read','prepare','upload')]
            expect(read).to_be_disabled()
            expect(prepare).to_be_disabled()
            expect(write).to_be_disabled()
            host,name = d.locator('#esp-host'),d.locator('#esp-name')
            host.fill('192.168.1.25')
            expect(read).to_be_disabled()
            d.locator('#esp-idle').check()
            read.click()
            expect(d.locator('tbody tr')).to_have_count(4)
            assert len(calls)==1
            name.fill('page12')
            expect(d.locator('#esp-selected')).to_be_checked()
            prepare.click()
            def prepared():
                d.locator('.esp-summary:visible,.tools-error:visible').first.wait_for()
                if d.locator('.tools-error').is_visible():
                    raise AssertionError(d.locator('.tools-error').inner_text())
            prepared()
            sample=compiled[calls[-1][1]['compile_id']]
            assert sample['stats']['selection'] and len(sample['print_strokes'])==3
            assert sample['print_strokes']==page.evaluate('visualizer.exportRange(true).strokes')
            expect(name).to_have_value('PAGE12')
            expect(write).to_be_disabled()
            assert [m for m,x in calls]==['list','prepare']
            confirm=d.locator('#esp-confirm')
            confirm.check()
            expect(write).to_be_enabled()
            def layout():
                return d.evaluate("""d=>({overflow:d.scrollWidth-d.clientWidth,
                  body:d.querySelector('.tools-body').scrollWidth-d.querySelector('.tools-body').clientWidth,
                  missing:[...d.querySelectorAll('input,button')].filter(e=>e.offsetWidth&&!(e.closest('label')?.innerText.trim()||e.ariaLabel||e.textContent.trim())).length})""")
            wide=layout()
            assert max(wide.values())<=0,wide
            if screens: d.screenshot(path=str(screens/'esp-storage-desktop.png'))
            d.locator('#esp-selected').uncheck()
            expect(write).to_be_disabled()
            name.fill('PAGE1')
            expect(write).to_be_disabled()
            expect(confirm).not_to_be_checked()
            name.fill('PAGE12')
            page.evaluate("""() => {
                const ed = window.editor, build = ed.buildCompilePayload.bind(ed);
                ed.buildCompilePayload = () => {
                    ed.buildCompilePayload = build;
                    const payload = build();
                    payload.page = {...payload.page, rotation:90, grid_zero:{pitch:10,column:1,row:2}};
                    return payload;
                };
            }""")
            prepare.click()
            prepared()
            sample=compiled[calls[-1][1]['compile_id']]
            assert len(sample['print_strokes'])>3 and sample['stats']['rotation']==90
            assert d.locator('#esp-preview').evaluate("""(canvas, {stats:s, print_strokes:paths}) => {
                const w=s.print_width, h=s.print_height;
                const k=Math.min((canvas.width-20)/w,(canvas.height-20)/h);
                const [x,y]=paths[0][0];
                const px=(canvas.width-w*k)/2+(x+s.print_origin_x)*k;
                const py=(canvas.height-h*k)/2+(y+s.print_origin_y)*k;
                const data=canvas.getContext('2d').getImageData(Math.floor(px)-1,Math.floor(py)-1,3,3).data;
                return s.print_origin_x>0 && s.print_origin_y>0 && data.some((v,i)=>i%4===0 && v<170);
            }""",sample)
            confirm.check()
            write.click()
            expect(d.locator('tbody tr')).to_have_count(5)
            expect(write).to_be_disabled()
            expect(d.locator('.ast-notice')).to_contain_text('PAGE12.NC')
            assert sum(m=='upload' for m,x in calls)==1
            host.fill('192.168.1.26')
            expect(name).to_be_disabled()
            expect(d.locator('tbody tr')).to_have_count(0)
            page.keyboard.press('Escape')
            expect(d).to_have_count(0)
            page.locator('#interface-language').select_option('en')
            page.set_viewport_size({'width':390,'height':844})
            page.evaluate('window.EspStorage.open()')
            expect(d).to_have_accessible_name('ESP3D SD card')
            expect(host).to_have_value('')
            host.fill('192.168.1.25')
            d.locator('#esp-idle').check()
            read.click()
            expect(d.locator('tbody tr')).to_have_count(5)
            action_error[0]='prepare'
            name.fill('PAGE12')
            prepare.click()
            expect(d.locator('.tools-error')).to_contain_text('Name in use.')
            expect(write).to_be_disabled()
            narrow=layout()
            assert max(narrow.values())<=0,narrow
            if screens: d.screenshot(path=str(screens/'esp-storage-mobile.png'))
            assert not unexpected, unexpected
            assert not errors, errors[:4]
            print('PASS: isolated RU/EN, disabled by default, real page snapshot, confirmation reset, mock write + duplicate refusal, no hardware')
            print('Layout',wide,narrow)
        finally:
            browser.close()


if __name__ == '__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--url',default='http://127.0.0.1:8896/')
    args.add_argument('--screens',type=Path)
    opt=args.parse_args()
    run(opt.url,opt.screens)

