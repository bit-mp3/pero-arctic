"""Manual page transfer using a temporary browser-private directory instead of a native picker."""
import argparse
import io
import json
import zipfile
from pathlib import Path


def run(root, images):
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            ctx = browser.new_context(viewport=dict(width=1480,height=930),locale='ru-RU',accept_downloads=True)
            # An earlier test on the same isolated server may leave a different active page.
            ctx.route('**/api/project/autosave*', lambda r: r.fulfill(json={'success':False})
                      if r.request.method=='GET' else r.continue_())
            page = ctx.new_page()
            page.set_default_timeout(10000)
            errors, dangerous = [], []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('request', lambda r: dangerous.append(r.url) if any(x in r.url for x in
                    ('start-print','/api/command','/api/pen/','/api/jog','/api/zero','/api/connect')) else None)
            response = page.goto(root)
            if response.headers.get('x-pero-isolated-test') != '1':
                raise RuntimeError('Requires the isolated test server with hardware disabled')
            page.wait_for_function('window.app?.editor && window.SheetLink && window.sheetStudio && window.documentToolsReady')
            page.locator('#interface-language').select_option('ru')
            page.evaluate("""async () => {
                const ed = window.app.editor;
                ed.text = 'Arctic\\n\\nTable 1';
                ed.tables = [];ed.images=[];ed.sketches=[];
                const paths=[];
                for (let r=0;r<20;r++) {
                  const pts=[];
                  for (let i=0;i<220;i++) {
                    const x = i/219;
                    pts.push([120*x,5+r*3+Math.sin(x*11+r*.18)*Math.sin(Math.PI*x)*9 + .2*r]);
                  }
                  paths.push(pts);
                }
                ed.addSketch(paths,110,73,20,45,120,80,0,0,'#16417b',1.25,false);
                await ed.flushCompilation();
                const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="70mm" height="40mm" viewBox="0 0 70 40"><path d="M1 1L58 2L58 31L1 1"/></svg>';
                const root = await navigator.storage.getDirectory();
                const folder = await root.getDirectoryHandle('Templates', {create:true});
                const template = await folder.getFileHandle('triangle.svg',{create:true});
                const file = await template.createWritable();
                await file.write(svg);
                await file.close();
                await folder.getFileHandle('notes.txt',{create:true});
                await folder.getDirectoryHandle('other',{create:true});
                window.demoHandles = {folder, files:async() => {
                    const pages=[];
                    for await(const child of folder.values()) {
                        if(child.name.endsWith('.paths.json')) pages.push(await (await child.getFile()).text());
                    }
                    return pages;
                }};
                Object.defineProperty(window,'showDirectoryPicker',{configurable:true,value:async () => folder});
            }""")
            def launch():
                page.locator('#ast-open').click()
                page.locator('#ast-sheet-link').click()
            def capture(name):
                if images: d.screenshot(path=str(images / (name + '.png')))
            def dimensions():
                return d.evaluate("""diag => {
                    const b = diag.querySelector('.tools-body');
                    return [diag.offsetWidth, b.scrollWidth, b.clientWidth,
                      [...diag.querySelectorAll('input, select, button')].filter(e =>
                       !(e.labels?.length || e.ariaLabel || e.textContent.trim())).length];
                }""")
            launch()
            d = page.locator('#sheet-link')
            expect(d.locator('#sl-download')).to_be_enabled()
            wide = dimensions()
            assert wide[1] == wide[2] and wide[-1] == 0, wide
            capture('sheet-link-send')
            with page.expect_download() as downloading:
                d.locator('#sl-download').click()
            saved = downloading.value.path().read_bytes()
            unpacked = json.loads(saved)
            assert set(unpacked) == {'format','width_mm','height_mm','strokes'}
            assert unpacked['format'] == 'arctic.paths.v1' and b'Table 1' not in saved
            assert page.evaluate('window.demoHandles.files()') == []
            d.locator('#sl-save-folder').click()
            expect(d.locator('.ast-notice')).to_contain_text('Сохранено и проверено')
            assert page.evaluate('window.demoHandles.files()') == [saved.decode()]
            d.locator('.ast-tabs button').nth(1).click()
            take = d.locator('#sl-file')
            add = d.locator('#sl-add')
            expect(add).to_be_disabled()
            take.set_input_files(dict(name='invalid.paths.json',mimeType='application/json',buffer=b'G90'))
            expect(d.locator('.tools-error')).to_be_visible()
            expect(add).to_be_disabled()
            big = json.dumps({**unpacked,'width_mm':600.}).encode()
            take.set_input_files(dict(name='big.paths.json',mimeType='application/json',buffer=big))
            expect(d.locator('.tools-error')).to_contain_text('больше бумаги')
            expect(add).to_be_disabled()
            d.locator('.sl-info select').select_option('fit')
            expect(add).to_be_enabled()
            d.locator('#sl-open-folder').click()
            expect(d.locator('.sl-item:visible')).to_have_count(1)
            d.locator('.sl-item:visible').click()
            expect(d.locator('.sl-info select')).to_have_value('exact')
            expect(add).to_be_enabled()
            capture('sheet-link-receive')
            page.set_viewport_size(dict(width=390,height=844))
            narrow = dimensions()
            assert narrow[0] <= 390 and narrow[1] == narrow[2] and narrow[-1] == 0, narrow
            page.set_viewport_size(dict(width=1480,height=930))
            initial = page.evaluate('window.app.editor.totalPages')
            add.click()
            page.wait_for_function('n=>window.app.editor.totalPages===n+1 && window.app.editor.activePageIdx===n',arg=initial)
            loaded = page.evaluate("""() => {
                const ed=window.app.editor, part=ed.sketches.at(-1);
                return [ed.text,part.vector.type,part.page,part.strokes.length,ed.sketches.length];
            }""")
            assert loaded == ['Arctic\n\nTable 1','sheet-link',initial,len(unpacked['strokes']),2], loaded
            launch()
            d.locator('.ast-tabs button').nth(2).click()
            d.locator('#sl-svg-folder').click()
            expect(d.locator('.sl-item:visible')).to_have_count(1)
            expect(d.locator('.sl-item:visible')).to_have_text('triangle.svg')
            add_template="""async name=>{
              const {folder}=window.demoHandles;
              const target=await folder.getFileHandle(name,{create:true});
              const src=await (await folder.getFileHandle('triangle.svg')).getFile();
              const writer=await target.createWritable();
              await writer.write(src);await writer.close();
            }"""
            page.evaluate(add_template,'График.svg')
            d.get_by_role('button',name='Перечитать').click()
            expect(d.locator('.sl-item:visible')).to_have_count(2)
            watch=d.locator('#sl-auto')
            expect(watch).not_to_be_checked()
            page.evaluate(add_template,'Кривая.svg')
            expect(d.locator('.sl-item:visible')).to_have_count(2)
            watch.check()
            expect(d.locator('.sl-item:visible')).to_have_count(3,timeout=6000)
            page.evaluate("""async() => {
              const other=await (await navigator.storage.getDirectory()).getDirectoryHandle('Other',{create:true});
              await other.getFileHandle('extra.svg',{create:true});
              Object.defineProperty(window,'showDirectoryPicker',{configurable:true,value:async()=>other});
            }""")
            d.locator('#sl-svg-folder').click()
            expect(watch).not_to_be_checked()
            expect(d.locator('.sl-item:visible')).to_have_text('extra.svg')
            d.locator('#sl-svg-recent').select_option('0')
            expect(d.locator('.sl-item:visible')).to_have_count(3)
            watch.check()
            capture('sheet-library-desktop')
            page.set_viewport_size(dict(width=390,height=844))
            limited=dimensions()
            assert limited[0]<=390 and limited[1]==limited[2] and limited[3]==0,limited
            page.set_viewport_size(dict(width=1480,height=930))
            d.locator('.ast-tabs button').nth(2).press('ArrowLeft')
            expect(watch).not_to_be_checked()
            d.locator('.ast-tabs button').nth(1).press('ArrowRight')
            search=d.locator('#sheet-link-tab2 [type=search]')
            search.fill('Кривая')
            expect(d.locator('#sl-save-zip')).to_contain_text('(1)')
            with page.expect_download() as downloading:
                d.locator('#sl-save-zip').click()
            bundle=downloading.value.path().read_bytes()
            with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
                assert archive.namelist()==['Кривая.svg'],archive.namelist()
                assert b'<path' in archive.read('Кривая.svg')
            upload=d.locator('#sl-zip-file')
            upload.set_input_files(dict(name='broken.zip',mimeType='application/zip',buffer=b'broken'))
            expect(d.locator('.tools-error')).to_be_visible()
            upload.set_input_files(dict(name='templates.zip',mimeType='application/zip',buffer=bundle))
            expect(d.locator('.sl-item:visible')).to_have_text('Кривая.svg')
            expect(d.locator('.ast-notice')).to_contain_text('Шаблоны открыты')
            expect(watch).to_be_hidden()
            d.locator('#sl-svg-recent').select_option('0')
            expect(d.locator('.sl-item:visible')).to_have_count(3)
            d.locator('.sl-item:visible').filter(has_text='triangle.svg').click()
            expect(page.locator('#ast-vectors')).to_be_visible()
            expect(page.locator('#ast-vectors .ast-summary')).to_contain_text('мм')
            assert not dangerous, dangerous
            assert not errors, errors[:5]
            print('PASS: exported and validated geometry, exact/fitted, new page, private browser files + verified readback, SVG library, no machine commands')
            print('Layout and unlabelled controls:', wide, narrow)
        finally:
            browser.close()


if __name__ == '__main__':
    args = argparse.ArgumentParser()
    args.add_argument('--url', default='http://127.0.0.1:8896/')
    args.add_argument('--screens', type=Path)
    opt = args.parse_args()
    run(opt.url, opt.screens)
