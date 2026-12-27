"""Headless Edge on an isolated local Arctic instance, no physical devices."""
import argparse
from pathlib import Path
from xml.etree import ElementTree as ET
import zipfile


def read_docx(path):
    with zipfile.ZipFile(path) as z:
        assert not z.testzip()
        xml=z.read('word/document.xml')
        ET.fromstring(xml)
        return xml.decode('utf8')


def run(url,screens):
    from playwright.sync_api import sync_playwright,expect
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            ctx=browser.new_context(viewport=dict(width=1450,height=910),locale='ru-RU',accept_downloads=True)
            ctx.route('**/api/project/autosave*',lambda r:r.fulfill(json={'success':False}) if r.request.method=='GET' else r.continue_())
            page=ctx.new_page()
            page.set_default_timeout(10000)
            errors=[]; requests=[]; unexpected=[]
            page.on('pageerror',lambda e: errors.append(str(e)))
            page.on('request',lambda r: requests.append(r.url.rsplit('/',1)[1]) if '/api/word-draft/' in r.url else None)
            page.on('request',lambda r: unexpected.append(r.url) if any(x in r.url for x in
                    ('start-print','/api/command','/api/pen/','/api/jog','/api/zero','/api/connect')) else None)
            response=page.goto(url)
            if response.headers.get('x-pero-isolated-test')!='1':
                raise RuntimeError('Use serve_page_test.py with hardware disabled.')
            page.wait_for_function('window.app?.editor && window.WordDraft && window.documentToolsReady')
            page.locator('#interface-language').select_option('ru')
            page.evaluate(r"""async() => {
                await window.app.sessionReady;
                const ed=window.editor;
                ed.text='Измерение скорости\nРавномерное движение\nПуть разделим на время.\nСкорость составила 4 м/с.';
                ed.realism.paragraph_styles=[{align:'center',inline_runs:[{start:0,end:18,bold:true}]}];
                ed.realism.paragraph_indent=0;
                ed.activePageIdx=0;
                ed.images=[]; ed.sketches=[]; ed.codeBlocks=[]; ed.graphs=[];
                ed.formulas=[{id:'entry1',latex:'v = s / t',x:20,y:150,page:0,width:30,height:9}];
                ed.tables=[window.TableStudio.tableModel(ed,{
                  rows:4, cols:3, x:24, y:83, row_height_mm:10, col_widths_mm:[30,44,28], header_rows:1,
                  cells_data:[['Результаты','','Скорость'],['Путь','Время','м/с'],['24 м','6 с','4'],['36 м','9 с','4']],
                  merges:[{r:0,c:0,rows:1,cols:2}]
                })];
                await ed.compileDocument();
                await window.app.flushAutosave();
            }""")
            def open_copy():
                page.locator('#ast-open').click()
                page.locator('#ast-word').click()
                win=page.locator('#word-draft')
                expect(win).to_be_visible()
                expect(win.locator('#wd-download')).to_be_focused()
                assert win.evaluate("""d=>d.getBoundingClientRect().right<=innerWidth &&
                  d.getBoundingClientRect().bottom<=innerHeight+1 && d.scrollWidth<=d.clientWidth+1 &&
                  d.querySelector('.tools-body').scrollWidth<=d.querySelector('.tools-body').clientWidth+1""")
                return win
            def snapshot(d,which):
                if screens:
                    assert not d.locator('#wd-path').is_visible()
                    screens.mkdir(parents=True,exist_ok=True)
                    d.screenshot(path=screens/('word-draft-'+which+'.png'))
            def download(d):
                with page.expect_download() as downloaded:
                    d.locator('#wd-download').click()
                result=downloaded.value
                assert result.suggested_filename=='Arctic.docx'
                xml=read_docx(result.path())
                assert '<w:tbl>' in xml and 'Измерение скорости' in xml and '<w:gridSpan' in xml
                return xml
            d=open_copy()
            expect(d.locator('#wd-toggle')).to_be_disabled()
            expect(d.locator('#wd-consent')).not_to_be_checked()
            assert not requests,requests
            xml=download(d)
            assert '<m:oMath>' in xml
            snapshot(d,'desktop')
            d.locator('#wd-native').uncheck()
            xml=download(d)
            assert '<m:oMath>' not in xml and '$$v = s / t$$' in xml
            assert requests==['export','export'],requests
            d.locator('#wd-consent').check()
            d.locator('#wd-toggle').click()
            expect(d.locator('#wd-path')).to_be_visible()
            file=Path(d.locator('#wd-path').input_value())
            assert file.name=='draft.docx' and file.parent.name.startswith('Word-')
            assert file.is_relative_to(Path(__file__).resolve().parents[1])
            assert '$$v = s / t$$' in read_docx(file)
            d.locator('header button').click()
            with page.expect_response('**/api/word-draft/update') as update:
                page.evaluate("""async()=>{ window.editor.text+='\\nПроверка обновления';await window.app.flushAutosave();}""")
            assert update.value.ok,update.value.status
            assert 'Проверка обновления' in read_docx(file)
            d=open_copy()
            expect(d.locator('#wd-path')).to_be_visible()
            d.locator('#wd-toggle').click()
            expect(d.locator('#wd-toggle')).to_be_disabled()
            d.locator('header button').click()
            page.evaluate("""async()=>{window.editor.text+='\\nИзменение после остановки';await window.app.flushAutosave();}""")
            page.wait_for_timeout(1600)
            assert 'Изменение после остановки' not in read_docx(file)
            assert requests[-1]=='stop',requests
            page.set_viewport_size(dict(width=390,height=844))
            page.locator('#interface-language').select_option('en')
            d=open_copy()
            expect(d.locator('#wd-download')).to_have_text('Download DOCX')
            expect(d.locator('.wd-auto output')).to_contain_text('Updates stopped')
            expect(d.locator('#wd-toggle')).to_be_disabled()
            snapshot(d,'mobile')
            d.locator('#wd-consent').check()
            d.locator('#wd-toggle').click()
            expect(d.locator('#wd-path')).to_be_visible()
            assert d.locator('#wd-path').input_value()!=str(file)
            page.reload()
            page.wait_for_function('window.app?.editor && window.WordDraft && window.documentToolsReady')
            d=open_copy()
            expect(d.locator('#wd-consent')).not_to_be_checked()
            expect(d.locator('#wd-toggle')).to_be_disabled()
            expect(d.locator('#wd-path')).not_to_be_visible()
            assert not errors,errors
            assert not unexpected,unexpected
            print('Edge 1450x910 + 390x844 OK. Real downloads, opt-in, update, stop, reload.',requests)
        finally:
            browser.close()


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--url',default='http://127.0.0.1:8896/')
    cli.add_argument('--screens',type=Path)
    opt=cli.parse_args()
    run(opt.url,opt.screens)

