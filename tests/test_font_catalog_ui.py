"""Headless Edge on an isolated Arctic test server with real bundled fonts."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit


def run(url,images):
    from playwright.sync_api import sync_playwright,expect
    if urlsplit(url).hostname!='127.0.0.1':
        raise ValueError('Use the isolated test server on loopback.')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            ctx=browser.new_context(viewport=dict(width=1480,height=960),accept_downloads=True)
            errors=[];operations=[];foreign=[]
            def intercept(route):
                address=route.request.url
                if any(v in address for v in ('/api/command','/api/pen/','/api/jog','/api/connect','/api/zero','start-print')):
                    errors.append(address)
                    route.abort()
                elif address.startswith(url):
                    if address.endswith('/api/font-catalog'):
                        operations.append(route.request.post_data_json)
                    route.continue_()
                else:
                    foreign.append(address)
                    route.abort()
            ctx.route('**/*',intercept)
            page=ctx.new_page()
            page.on('pageerror',lambda e: errors.append(str(e)))
            page.set_default_timeout(12000)
            res=page.goto(url)
            if res.headers.get('x-pero-isolated-test')!='1':
                raise RuntimeError('Hardware isolation marker required')
            page.wait_for_function('window.app?.editor && window.ArcticFontCatalog && window.documentToolsReady && window.peroAlphabets')
            page.evaluate("""async () => {
                await Promise.all([window.app.fontsReady,window.app.sessionReady]);
                const ed=window.editor;ed.text='Ёж и Я 25°';ed.selectionStart=ed.selectionEnd=null;
                ed.tables=[];ed.codeBlocks=[];ed.formulas=[];ed.graphs=[];ed.sketches=[];
                ed.problemLayout=null;ed.images=[];
                ed.textInput.value=ed.directInput.value=ed.text;ed.triggerRecompile();await ed.flushCompilation();
            }""")
            def field(k):
                return page.locator('#afc-'+k)
            def capture(k):
                if images:
                    images.mkdir(parents=True,exist_ok=True)
                    dialog.screenshot(path=str(images/('catalog-'+k+'.png')))
            def layout():
                overflow=dialog.evaluate('''d => [d,d.querySelector('.tools-body'),d.querySelector('.afc-config'),
                    d.querySelector('.afc-list'),d.querySelector('.afc-cards')].filter(x=>x.scrollWidth>x.clientWidth+1)
                    .map(x=>[x.className,x.scrollWidth,x.clientWidth])''')
                assert not overflow,overflow
                missing=dialog.evaluate('''d=>Array.from(d.querySelectorAll('button,input,select,textarea,canvas'))
                   .filter(x=>!x.closest('[hidden]')&&!x.getAttribute('aria-label')&&!x.textContent.trim()&&!x.labels?.length
                         &&x.getAttribute('aria-hidden')!=='true')
                   .map(x=>x.id)''')
                assert not missing,missing
            def snapshot():
                return page.evaluate("""() => {
                  const ed=window.editor;
                  return {font:ed.fontId,text:ed.text,glyphs:JSON.stringify(window.fontBuilder?.fontData?.glyphs||{}),
                      history:ed.history.undoStack.length,images:ed.images.length};
                }""")
            def font_list():
                return page.evaluate("async () => await (await fetch('/api/fonts')).json()")
            originals={f['id']:f for f in font_list() if not f['is_user']}
            assert len(originals)>=10
            dialog=field('dialog')
            for lang,w,h in (('ru',1480,960),('en',395,812)):
                page.set_viewport_size(dict(width=w,height=h))
                page.locator('#interface-language').select_option(lang)
                original=snapshot();before=font_list()
                foreign.clear()
                page.evaluate('window.arcticTools.open()')
                page.locator('#ast-find').fill('Каталог' if lang=='ru' else 'catalog')
                page.locator('#ast-catalog').click()
                expect(dialog).to_be_visible()
                expect(field('add')).to_be_enabled(timeout=13000)
                expect(dialog.locator('input[type=radio]')).to_have_count(10)
                expect(field('language')).to_have_value('both')
                page.wait_for_function("""()=>Array.from(document.querySelectorAll('.afc-card canvas')).every(c=>{
                    const px=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
                    let count=0;for(let i=0;i<px.length;i+=4)if(px[i]<70&&px[i+3]>100)count++;
                    return count>50;
                })""")
                expect(dialog.locator('.afc-card canvas')).to_have_count(10)
                layout()
                capture(lang)
                field('sample').fill('0123456789 '*6)
                expect(dialog.locator('.afc-cards')).to_have_attribute('aria-busy','false')
                page.wait_for_function("""()=>document.querySelector('.afc-card canvas').height>=330""")
                layout()
                field('sample').fill('Ёжик 25 A')
                page.wait_for_function("""() => document.querySelector('.afc-cards').getAttribute('aria-busy')==='false'
                    &&document.querySelector('#afc-sample').value==='Ёжик 25 A'
                    &&document.querySelector('.afc-card canvas').height<160""")
                assert next(v['sample'] for v in reversed(operations) if v.get('action')=='samples')=='Ёжик 25 A'
                field('style-marckscript').check()
                expect(field('add')).to_be_enabled()
                field('license').click()
                expect(field('license-dialog')).to_be_visible()
                full=field('license-dialog').locator('pre').text_content()
                assert 'Reserved Font Name "Marck Script"' in full and 'WARRANTY' in full
                with page.expect_download() as downloaded:
                    field('ofl-download').click()
                assert downloaded.value.path().read_bytes()==full.encode('utf-8')
                field('ofl-close').click()
                field('language').select_option('uk')
                field('math').check()
                expect(field('count')).to_contain_text('из ' if lang=='ru' else ' of ')
                active=next(v for v in reversed(operations) if v.get('action')=='preview')
                assert 'І'in active['characters'] and 'ї' in active['characters'] and 'π' in active['characters']
                field('text-mode').click()
                field('text').fill('𐀀')
                expect(field('count')).to_contain_text('0 из 1' if lang=='ru' else '0 of 1')
                expect(field('add')).to_be_disabled()
                field('from-doc').click()
                expect(field('add')).to_be_enabled()
                assert set(field('text').input_value())==set('ЁжиЯ25°')
                page.evaluate("""() => {
                    window.editor.selectionStart=2;
                    window.editor.selectionEnd=5;
                }""")
                field('from-doc').click()
                expect(field('text')).to_have_value('и')
                page.evaluate("""() => {
                    const ed=window.editor;ed.selectionStart=ed.selectionEnd=null;
                    ed.tables.push({cells_data:[['ЖЖ',{text:'Ї'}]]});
                    ed.codeBlocks.push({code_text:'A + B'});
                }""")
                field('from-doc').click()
                assert set(field('text').input_value())==set('ЁжиЯ25°ЖЇA+B')
                page.evaluate('''() => {window.editor.tables.pop();window.editor.codeBlocks.pop();}''')
                field('text').fill('ЁжикЁжик 25° A𐀀')
                expect(field('missing')).to_be_visible()
                expect(field('add')).to_be_enabled()
                assert len(font_list())==len(before)
                assert snapshot()==original
                if lang=='ru':
                    capture('custom')
                field('add').click()
                expect(field('json')).to_be_visible()
                expect(field('add')).to_be_disabled()
                with page.expect_download() as downloaded:
                    field('json').click()
                data=json.loads(downloaded.value.path().read_bytes())
                assert data['name'].startswith('Arctic 19') and data['name']!='Marck Script'
                assert data['license']=='OFL-1.1' and data['license_text']==full
                assert data['source']['license_sha256']==hashlib.sha256(full.encode()).hexdigest()
                assert set(data['glyphs'])==set('Ёжик25°A')
                stored=page.evaluate("async id=>await (await fetch('/api/fonts/'+id)).json()",data['id'])
                assert stored==data
                assert snapshot()==original
                assert len(font_list())==len(before)+1
                assert {f['id']:f for f in font_list() if not f['is_user']}==originals
                field('close').click()
                expect(dialog).to_be_hidden()
                assert not foreign,foreign[:3]
                print('OK',lang,w,h,data['name'],len(data['glyphs']),'stored and downloaded')
            assert len([op for op in operations if op['action']=='add'])==2
            assert not errors,errors[:3]
        finally:
            browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--url',default='http://127.0.0.1:8894/')
    parser.add_argument('--images',type=Path)
    opt=parser.parse_args()
    run(opt.url,opt.images)
