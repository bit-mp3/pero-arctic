"""Headless Edge on an isolated local Arctic test instance. No plotter required."""
import argparse
import io
import json
from pathlib import Path
from urllib.parse import urlsplit
import zipfile


def run(url, images):
    from playwright.sync_api import sync_playwright, expect
    if urlsplit(url).hostname != '127.0.0.1':
        raise ValueError('This test requires a loopback UI server.')
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            ctx = browser.new_context(viewport=dict(width=1480,height=960),accept_downloads=True)
            errors, requests, foreign = [], [], []

            def intercept(route):
                address=route.request.url
                if any(k in address for k in ('/api/command','/api/pen/','/api/jog','/api/connect','/api/zero','start-print')):
                    errors.append(address)
                    route.abort()
                elif address.startswith(url):
                    if address.endswith('/api/font-exchange'):
                        requests.append(route.request.post_data_json['action'])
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
                raise RuntimeError('Test server missing isolation marker')
            page.wait_for_function('window.app?.editor && window.ArcticFontExchange && window.documentToolsReady')
            page.evaluate("""async () => {
                await window.app.fontsReady;
                const ed=window.editor;ed.text='Мой текст';ed.selectionStart=ed.selectionEnd=null;
                ed.textInput.value=ed.text;ed.triggerRecompile();await ed.flushCompilation();
            }""")

            def field(k):
                return page.locator('#afx-'+k)

            dialog=field('dialog')

            def capture(k):
                if images:
                    images.mkdir(parents=True,exist_ok=True)
                    dialog.screenshot(path=str(images/('exchange-'+k+'.png')))

            def layout():
                overflow=dialog.evaluate('''d => [d,d.querySelector('.tools-body'),d.querySelector('.afx-settings'),
                    d.querySelector('.afx-review'),d.querySelector('.afx-layout')].filter(x=>x.scrollWidth>x.clientWidth+1)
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
            for lang,w,h in (('ru',1480,960),('en',395,812)):
                page.set_viewport_size(dict(width=w,height=h))
                page.locator('#interface-language').select_option(lang)
                original=snapshot();before=font_list()
                foreign.clear()
                page.evaluate('window.arcticTools.open()')
                page.locator('#ast-find').fill('GFont')
                page.locator('#ast-exchange').click()
                expect(dialog).to_be_visible()
                expect(field('source')).to_be_enabled()
                field('source').select_option('font_01')
                expect(field('save')).to_be_enabled()
                expect(dialog.locator('canvas').first).to_be_visible()
                layout()
                capture(lang)
                assert dialog.locator('canvas').evaluate_all("""all=>all.length&&all.every(c=>{
                    const px=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
                    let count=0;for(let i=0;i<px.length;i+=4)if(px[i]<70&&px[i+3]>100)count++;
                    return count>2;
                })""")
                field('characters').fill('ЖаБ12A')
                expect(field('save')).to_be_enabled()
                with page.expect_download() as save:
                    field('save').click()
                first=save.value.path().read_bytes()
                assert save.value.suggested_filename.endswith('.gfont')
                with zipfile.ZipFile(io.BytesIO(first)) as z:
                    assert z.testzip() is None
                    assert '1046' in z.namelist()
                    assert 'openhand/1046.forms.json' in z.namelist()
                    expected=len(json.loads(z.read('openhand/1046.forms.json'))['forms'])
                field('format').select_option('strokefont')
                field('variant').select_option('2')
                expect(field('save')).to_be_enabled()
                layout()
                with page.expect_download() as save:
                    field('save').click()
                second=save.value.path().read_bytes()
                assert save.value.suggested_filename.endswith('.strokefont')
                assert json.loads(second)['glyphs']['Ж']
                assert json.loads(second)['format']=='strokefont'
                page.evaluate("""() => {
                  const b=window.fontBuilder;
                  window.savedTestDraft=b.fontData;
                  b.fontData={name:'Draft',glyphs:{'Z':{width:12,strokes:[[[0,18],[10,18],[0,0],[10,0]]]}}};
                  b.fontData.glyphs.Z.variants=Array.from({length:255},(_,i)=>({
                    width:12,strokes:[[[0,18],[4+(i+1)%16,0]]],position:'initial',context:{before:'',after:'e'}
                  }));
                  b.fontData.glyphs.Z.word_positions={start:256};
                }""")
                field('characters').fill('Z')
                field('source').select_option('@draft')
                field('variant').select_option('1')
                expect(field('save')).to_be_enabled()
                with page.expect_download() as save:
                    field('save').click()
                assert json.loads(save.value.path().read_bytes())['glyphs']=={'Z':[[0,-900,500,-900,0,0,500,0]]}
                field('variant').select_option('256')
                expect(field('save')).to_be_enabled()
                with page.expect_download() as save:
                    field('save').click()
                assert json.loads(save.value.path().read_bytes())['glyphs']['Z']==[[0,-900,950,0]]
                field('format').select_option('gfont')
                expect(field('save')).to_be_enabled()
                with page.expect_download() as save:
                    field('save').click()
                long_font=save.value.path().read_bytes()
                with zipfile.ZipFile(io.BytesIO(long_font)) as z:
                    records=json.loads(z.read('openhand/90.forms.json'))['forms']
                    assert len(records)==256
                    assert records[0]['arctic']['word_positions']=={'start':256}
                    assert records[-1]['context']=={'before':'','after':'e'}
                page.evaluate("window.fontBuilder.fontData=window.savedTestDraft;delete window.savedTestDraft")
                field('import').click()
                field('characters').fill('')
                field('file').set_input_files(dict(name='broken.gfont',mimeType='application/zip',buffer=b'No ZIP'))
                expect(field('retry')).to_be_visible()
                expect(field('save')).to_be_disabled()
                field('file').set_input_files(dict(name='Long.gfont',mimeType='application/zip',buffer=long_font))
                expect(field('summary')).to_contain_text('256')
                expect(field('save')).to_be_enabled()
                layout()
                assert len(font_list())==len(before)
                use=first if lang=='ru' else second
                suffix='gfont' if lang=='ru' else 'strokefont'
                field('file').set_input_files(dict(name='Specimen.'+suffix,mimeType='application/octet-stream',buffer=use))
                field('name').fill('Exchange test')
                expect(field('save')).to_be_enabled()
                field('shift').fill('1')
                expect(field('save')).to_be_enabled()
                layout()
                if lang=='ru':
                    capture('import')
                assert len(font_list())==len(before)
                assert snapshot()==original
                field('save').click()
                expect(dialog.locator('output.ast-notice')).to_contain_text('Exchange test')
                expect(field('save')).to_be_disabled()
                styles=font_list()
                assert len(styles)==len(before)+1
                new=next(f for f in styles if f['id'] not in {e['id'] for e in before})
                saved=page.evaluate("async id=>await (await fetch('/api/fonts/'+id)).json()",new['id'])
                assert saved['name'].startswith('Exchange test')
                assert saved['id'].startswith('user_exchange_')
                assert sum(k.startswith('Ж') for k in saved['glyphs'])==(expected if lang=='ru' else 1)
                assert snapshot()==original
                assert {f['id']:f for f in font_list() if not f['is_user']}==originals
                field('close').click()
                expect(dialog).to_be_hidden()
                assert not foreign,foreign[:3]
                print('OK',lang,w,h,suffix,len(saved['glyphs']),'glyphs',len(styles),'styles')
            assert requests.count('add')==2
            assert requests.count('download')==10
            assert not errors,errors[:3]
        finally:
            browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--url',required=True)
    parser.add_argument('--images',type=Path)
    args=parser.parse_args()
    run(args.url,args.images)
