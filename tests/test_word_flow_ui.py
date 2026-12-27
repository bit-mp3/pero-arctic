"""Styled Word import on serve_page_test.py in hidden Edge, no device access."""
import argparse
from base64 import b64decode
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from backend.test_word_flow import sample


def sample_with_figure(page):
    """Reserve enough vertical space for text to fit beside a drawing before the table."""
    drawing = """<w:r><w:drawing xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
        xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
        <wp:inline><wp:extent cx="1800000" cy="1440000"/>
        <a:graphic><a:graphicData><a:blip r:embed="fig"/></a:graphicData></a:graphic>
        </wp:inline></w:drawing></w:r>"""
    image = page.evaluate("""()=>{
        let c=document.createElement('canvas'),p=c.getContext('2d');
        p.fillRect(10,10,50,5);return c.toDataURL().split(',')[1];
    }""")
    out = BytesIO()
    with ZipFile(BytesIO(sample())) as src, ZipFile(out, 'w') as dst:
        xml = src.read('word/document.xml').decode()
        dst.writestr('word/document.xml',xml.replace('<w:tbl>',f'<w:p>{drawing}</w:p><w:tbl>'))
        dst.writestr('word/styles.xml',src.read('word/styles.xml'))
        dst.writestr('word/_rels/document.xml.rels',
                     '<Relationships><Relationship Id="fig" Target="media/fig.png"/></Relationships>')
        dst.writestr('word/media/fig.png',b64decode(image))
    return out.getvalue()


def run(url, shots=None):
    from playwright.sync_api import sync_playwright, expect
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            ctx = browser.new_context(viewport=dict(width=1420,height=900), locale='ru-RU')
            ctx.route('**/api/project/autosave*',lambda r:r.fulfill(json={'success':False}) if r.request.method=='GET' else r.continue_())
            page = ctx.new_page()
            page.set_default_timeout(10000)
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('dialog', lambda d: (errors.append(d.message), d.dismiss()))
            page.on('request',lambda r: errors.append(r.url) if any(x in r.url for x in
                    ('start-print','/api/command','/api/pen/','/api/jog','/api/zero','/api/connect')) else None)
            resp = page.goto(url)
            if resp.headers.get('x-pero-isolated-test') != '1':
                raise RuntimeError('Use serve_page_test.py with hardware disabled.')
            page.wait_for_function('window.editor?.fontId&&window.arcticImport&&window.writingTools&&window.WordDraft')
            page.evaluate(r"""async()=>{
              await app.sessionReady;window.PeroI18n.select('ru');
              const st=editor.exportProjectState();
              Object.assign(st,{text:'Документ до импорта',activePageIdx:0,pagePreset:'A4',pageWidth:210,pageHeight:297,
                gridType:'squared',fontSize:5,marginLeft:10,marginRight:10,marginTop:8,marginBottom:8,graphs:[],
                images:[],sketches:[],problemLayout:null,tables:[],formulas:[],codeBlocks:[],fontId:'font_01'});
              st.realism.paragraph_styles=[];st.realism.ink_studio={};
              editor.importProjectState(st,false);await editor.flushCompilation();
            }""")

            def inspect(key, name):
                win=page.locator('#'+key)
                expect(win).to_be_visible()
                assert win.evaluate("""d=>d.getBoundingClientRect().right<=innerWidth+1 &&
                  d.getBoundingClientRect().bottom<=innerHeight+1 && d.scrollWidth<=d.clientWidth+1 &&
                  d.querySelector('.tools-body').scrollWidth<=d.querySelector('.tools-body').clientWidth+1"""), key
                if shots:
                    win.screenshot(path=shots/('word-flow-'+name+'.png'))

            def choose(title, language):
                page.evaluate('lang=>window.PeroI18n.select(lang)', language)
                page.keyboard.press('Control+Shift+K')
                page.locator('#ast-word').click()
                inspect('word-draft', 'open-'+title)
                with page.expect_file_chooser() as picker:
                    page.locator('#wd-open').click()
                picker.value.set_files(dict(name='Experiment.docx',mimeType='application/vnd.openxmlformats-officedocument.wordprocessingml.document',buffer=sample()))
                inspect('incoming-source', 'choose-'+title)
                expect(page.locator('#inc-document')).to_be_visible()
                expect(page.locator('#inc-pics')).to_be_checked()
                page.locator('#inc-formatted').click()
                page.wait_for_selector('#wfi-apply, #word-import-review .tools-error:not([hidden])')
                assert page.locator('#wfi-apply').is_visible(), page.locator('#word-import-review').inner_text()
                inspect('word-import-review', 'review-'+title)
                expect(page.locator('#wfi-apply')).to_be_focused()
                assert page.locator('.wfi-view p').count()==5
                assert page.locator('.wfi-view table tr').count()==2
                assert '$' not in page.locator('.wfi-view').inner_text()
                assert page.locator('.wfi-break').count()==1
                assert page.evaluate('editor.text')=='Документ до импорта'
                assert page.evaluate('editor.tables.length')==0

            mixed = sample_with_figure(page)
            for entry,choice in [('search','formatted'),('menu','formatted'),('menu','document')]:
                if entry=='menu':
                    page.locator('#project-file-menu summary').click()
                    button='#btn-upload-doc'
                else:
                    page.keyboard.press('Control+Shift+K')
                    button='#ast-import'
                with page.expect_file_chooser() as picker:
                    page.locator(button).click()
                picker.value.set_files(dict(name='Mixed.docx',mimeType='application/vnd.openxmlformats-officedocument.wordprocessingml.document',buffer=mixed))
                page.locator('#inc-'+choice).click()
                page.locator('#wfi-apply').click()
                page.evaluate('editor.flushCompilation()')
                result=page.evaluate("""()=>({
                    pages:editor.totalPages,images:editor.images.length,tables:editor.tables.length,
                    top:editor.documentLines.find(l=>l.formula_regions?.length)?.formula_regions[0].y,
                    bottom:editor.tables[0].y+editor.tables[0].height,
                    styled:editor.realism.paragraph_styles[0]?.align==='center'
                })""")
                assert result['pages']==2 and result['images']==result['tables']==1,result
                assert result['top']>result['bottom'],result
                assert result['styled']==(choice=='formatted'),result
                page.evaluate('editor.history.undo()')
                page.wait_for_function("editor.text==='Документ до импорта'&&editor.tables.length===0&&editor.images.length===0")
                page.evaluate('editor.flushCompilation()')

            choose('wide','ru')
            page.locator('#wfi-cancel').click()
            assert page.evaluate('editor.text')=='Документ до импорта'
            page.set_viewport_size(dict(width=390,height=740))
            choose('narrow','en')
            page.locator('#wfi-apply').click()
            page.wait_for_function("editor.text.startsWith('Измерение')")
            page.set_viewport_size(dict(width=1420,height=900))
            page.evaluate('editor.flushCompilation()')
            page.wait_for_function('editor.totalPages===2')
            result = page.evaluate("""()=>({styles:editor.realism.paragraph_styles,
               lines:editor.documentLines.filter(l=>l.text).map(l=>[l.y,l.alignment,l.formula_regions?.length]),
               table:editor.tables[0]})""")
            assert result['styles'][3]['page_break_before']
            assert result['styles'][0]['align']=='center'
            assert result['styles'][1]['inline_runs'][0]['italic']
            table = result['table']
            assert table['word_block'] and table['word_anchor']['paragraph']==2
            heading,row,after = result['lines']
            assert heading[1]=='center' and after[2]==1
            assert row[0]<table['y'] and after[0]>table['y']+table['height']
            page.evaluate("""async()=>{
                const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
                canvas.width=80;canvas.height=40;ctx.fillStyle='white';ctx.fillRect(0,0,80,40);
                ctx.fillStyle='black';ctx.fillRect(8,24,64,3);
                const img=new Image();img.src=canvas.toDataURL();await img.decode();
                editor.images.push({base64:img.src,element:img,page:1,x:12,y:75,
                    width:40,height:20,cutout:true,id:'test-figure'});
            }""")
            page.keyboard.press('Control+Shift+K')
            page.locator('#ast-word').click()
            with page.expect_download() as downloaded:
                page.locator('#wd-download').click()
            data = downloaded.value.path().read_bytes()
            page.keyboard.press('Escape')
            page.evaluate('editor.history.undo()')
            page.wait_for_function("editor.text==='Документ до импорта'&&editor.tables.length===0")
            page.evaluate('editor.flushCompilation()')
            # Reopen an actual export after undo. Neither pictures nor tables should duplicate.
            page.keyboard.press('Control+Shift+K')
            page.locator('#ast-word').click()
            with page.expect_file_chooser() as picker:
                page.locator('#wd-open').click()
            picker.value.set_files(dict(name='Arctic.docx',mimeType='application/vnd.openxmlformats-officedocument.wordprocessingml.document',buffer=data))
            page.locator('#inc-formatted').click()
            page.wait_for_selector('#wfi-apply, #word-import-review .tools-error:not([hidden])')
            assert page.locator('#wfi-apply').is_visible(), page.locator('#word-import-review').inner_text()
            assert page.locator('.wfi-view img').count()==1
            page.locator('#wfi-apply').click()
            page.wait_for_function("editor.text.startsWith('Измерение')")
            page.evaluate('editor.flushCompilation()')
            verify = page.evaluate("""()=>[editor.tables.length,editor.tables[0].word_anchor?.paragraph,
                editor.images.length,editor.images[0]?.page,editor.realism.paragraph_styles[3]?.page_break_before,
                editor.totalPages,editor.documentLines.some(l=>l.formula_regions?.length>0)]""")
            assert verify==[1,2,1,1,True,2,True],verify
            page.evaluate('editor.history.undo()')
            page.wait_for_function("editor.text==='Документ до импорта'&&editor.tables.length===0&&editor.images.length===0")
            page.evaluate("value=>{editor.text=value;editor.realism.paragraph_styles=[]}",
                          r'$$A=\begin{bmatrix}1&2\\3&4\end{bmatrix}$$' + '\n' +
                          r'$$\begin{aligned}x&=5\\y&=\vec{a}\end{aligned}$$')
            page.keyboard.press('Control+Shift+K')
            page.locator('#ast-word').click()
            with page.expect_download() as downloaded:
                page.locator('#wd-download').click()
            with ZipFile(downloaded.value.path()) as archive:
                doc=ET.fromstring(archive.read('word/document.xml'))
                assert len(doc.findall('.//{*}mr'))==2 and len(doc.findall('.//{*}eqArr'))==1
                assert len(doc.findall('.//{*}aln'))==2 and len(doc.findall('.//{*}acc'))==1
            assert not errors, errors[:4]
            print('Styled Word UI checks passed')
        finally:
            browser.close()


if __name__ == '__main__':
    args = argparse.ArgumentParser()
    args.add_argument('--url', default='http://127.0.0.1:8894/')
    args.add_argument('--shots', type=Path)
    opts = args.parse_args()
    run(opts.url,opts.shots)
