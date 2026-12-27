"""Exercise Word import, real-size pages and sparse cutout PDF downloads in a test editor."""
import argparse
import base64
import io
from pathlib import Path
import zipfile


def docx(page):
    def drawing(name,w,h,placement=''):
        kind='anchor' if placement else 'inline'
        return f"""<w:r><w:drawing><wp:{kind}><wp:extent cx="{int(w*36000)}" cy="{int(h*36000)}"/>
           {placement}<a:graphic><a:graphicData><a:blip r:embed="{name}"/></a:graphicData></a:graphic>
           </wp:{kind}></w:drawing></w:r>"""
    anchor="""<wp:positionH relativeFrom="page"><wp:posOffset>720000</wp:posOffset></wp:positionH>
       <wp:positionV relativeFrom="page"><wp:posOffset>1080000</wp:posOffset></wp:positionV>"""
    xml=f"""<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
        xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
        <w:body><w:p><w:r><w:t>Chapter 1</w:t></w:r></w:p>
        <w:p><w:pPr><w:jc w:val="center"/></w:pPr>
        {drawing("r1",53.5,35)}{drawing("r2",46,42)}</w:p>
        <w:p><w:r><w:br w:type="page"/></w:r>{drawing("r1",60,40,anchor)}</w:p>
        <w:p>{drawing("r3",76,52)}</w:p></w:body></w:document>"""
    rels='<Relationships>'+''.join(f'<Relationship Id="r{i}" Target="media/{i}.png"/>' for i in [3,2,1])+'</Relationships>'
    data=io.BytesIO()
    with zipfile.ZipFile(data,'w') as archive:
        archive.writestr('word/document.xml',xml)
        archive.writestr('word/_rels/document.xml.rels',rels)
        for i in (3,2,1):
            img=page.evaluate("""i=>{
                const c=document.createElement('canvas'),p=c.getContext('2d');
                c.width=460;c.height=340;
                p.fillStyle=['','#d9edef','#f3e7d2','#dde9fb'][i];p.fillRect(0,0,460,340);
                p.strokeStyle='#284359';p.lineWidth=4;
                p.beginPath();p.moveTo(40,26);p.lineTo(40,307);p.lineTo(422,307);p.stroke();
                const colors=['','#138380','#bd6628','#3365aa'];
                for(let j=0;j<4;j++){
                  p.fillStyle=colors[i];p.strokeStyle=colors[i];p.lineWidth=4;p.beginPath();
                  for(let k=0;k<320;k++){
                    const x=k+65,y=155+80*Math.sin(.023*k+i*2+j*.25)*Math.exp(-k/300);
                    if(i===2 && k%88===0) p.fillRect(x,88+Math.floor(k/88)*29,53,219-Math.floor(k/88)*29);
                    if(i===1)p.lineTo(x,y);
                    if(i===3)p.lineTo(x,278-210*(k/320)**((j+1)*.68));
                  }
                  p.stroke();
                }
                return c.toDataURL().split(',')[1];
            }""",i)
            archive.writestr(f'word/media/{i}.png',base64.b64decode(img))
    return data.getvalue()


def run(root, images):
    from playwright.sync_api import sync_playwright,expect
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            page=browser.new_page(viewport=dict(width=1480,height=930),locale='ru-RU',accept_downloads=True)
            page.route('**/api/project/autosave*',lambda r:r.fulfill(json={'success':False})
                       if r.request.method=='GET' else r.continue_())
            page.set_default_timeout(10000)
            errors=[]; notices=[]; sent=[]; control=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('dialog',lambda a:(notices.append(a.message),a.dismiss()))
            page.on('request',lambda r:sent.append(r.post_data_json) if r.url.endswith('/api/export/sheet') else None)
            page.on('request',lambda r:control.append(r.url) if any(s in r.url for s in (
                  '/api/start-print','/api/command','/api/pen/','/api/jog','/api/zero','/api/connect')) else None)
            response=page.goto(root)
            if response.headers.get('x-pero-isolated-test')!='1':
                raise RuntimeError('This test requires the isolated test server with hardware disabled.')
            page.wait_for_function('window.app?.editor && window.PictureSpaces && window.documentToolsReady')
            # Only the very first load is isolated from previous tests. All subsequent requests,
            # including reload and recovery in a clean browser context, use Arctic directly.
            page.unroute('**/api/project/autosave*')
            page.locator('#interface-language').select_option('ru')
            def launch():
                page.locator('#ast-open').click()
                page.locator('#ast-cut').click()
                expect(d).to_be_visible()
            def close():
                d.locator('header button').click()
                expect(d).to_have_count(0)
            def capture(name):
                if images:d.screenshot(path=str(images/(name+'.png')))
            def dimensions():
                return d.evaluate("""diag=>{
                    const root=diag.querySelector('.tools-body');
                    return [diag.offsetWidth,root.clientWidth,root.scrollWidth,
                        [...diag.querySelectorAll('input,select,button')].filter(e=>
                            !(e.labels?.length||e.ariaLabel||e.textContent.trim())).length];
                }""")
            d=page.locator('#ast-pdf')
            launch()
            pref=d.locator('#ps-pref')
            pref.select_option('word')
            close()
            page.locator('#project-file-menu summary').click()
            with page.expect_file_chooser() as picker:
                page.locator('#btn-upload-doc').click()
            picker.value.set_files(dict(name='chart.docx',
                mimeType='application/vnd.openxmlformats-officedocument.wordprocessingml.document',buffer=docx(page)))
            page.locator('#inc-formatted').click()
            expect(page.locator('.wfi-counts div').filter(has_text='Рисунки').locator('dd')).to_have_text('4')
            page.locator('#wfi-apply').click()
            try:
                page.wait_for_function('window.app.editor.images.length===4 && window.app.editor.totalPages>=2',timeout=4500)
            except Exception:
                raise AssertionError((notices,errors[:5],
                    page.evaluate('[window.app.editor.images.length,window.app.editor.totalPages]'))) from None
            word=page.evaluate("""() => {
                const ed=window.app.editor;
                return ed.exportProjectState().images.map(i=>[i.width,i.height,i.x,i.y,i.page,i.cutout,i.word?.width_mm]);
            }""")
            assert [r[0] for r in word]==[53.5,46,60,76],word
            assert word[0][3]==word[1][3] and word[0][2]+53.5<word[1][2],word
            assert word[2][2:5]==[20,30,1],word
            assert all(row[5] and row[0]==row[6] for row in word),word
            assert page.evaluate('window.app.editor.images[0].base64===window.app.editor.images[2].base64')
            assert page.evaluate('!window.PictureSpaces.defaultEnabled() && window.PictureSpaces.defaultEnabled(true)')
            assert not notices,notices
            launch()
            expect(pref).to_have_value('word')
            expect(d.locator('#pdf-cut')).to_be_enabled()
            wide=dimensions()
            assert wide[1]==wide[2] and not wide[3],wide
            capture('picture-spaces-desktop')
            d.locator('#ps-none').click()
            expect(d.locator('#pdf-cut')).to_be_disabled()
            d.locator('#ps-word').click()
            expect(d.locator('input[id^=ps-item-]:checked')).to_have_count(4)
            d.locator('#ps-item-1').uncheck()
            d.locator('#ps-item-3').uncheck()
            d.locator('#ps-view').select_option('cut')
            expect(d.locator('#pdf-cut')).to_be_enabled()
            expect(d.locator('#ps-canvas')).to_have_attribute('aria-label','Лист A4 1, номера 4, 2')
            capture('picture-spaces-sheet')
            page.set_viewport_size(dict(width=390,height=844))
            narrow=dimensions()
            assert narrow[0]<=390 and narrow[1]==narrow[2] and not narrow[3],narrow
            capture('picture-spaces-narrow')
            page.set_viewport_size(dict(width=1480,height=930))
            with page.expect_download() as downloaded:
                d.locator('#pdf-cut').click()
            pdf=downloaded.value.path().read_bytes()
            assert pdf.startswith(b'%PDF-') and b'/Pic2' in pdf and b'/Pic4' in pdf
            assert b'/Pic1' not in pdf and b'/Pic3' not in pdf
            assert sent[-1]['options']['selected_only'] and sent[-1]['document']['images'][0]=={}
            assert page.evaluate('window.app.editor.images.map(i=>i.cutout)')==[False,True,False,True]
            # Three 60 KiB saves exceed Chromium's combined 64 KiB keepalive allowance.
            # A final edit must be recoverable on another load even without localStorage.
            saves=[]
            page.on('response',lambda r:saves.append(r.status) if r.request.method=='POST'
                    and r.url.endswith('/api/project/autosave') else None)
            status=page.evaluate("""async() => {
                const results = [];
                const observe=event=>results.push(event.detail);
                document.addEventListener('project-save-status',observe);
                const bytes=new Blob([JSON.stringify(window.app.editor.exportProjectState())]).size;
                const pending=[window.app.flushAutosave(),window.app.flushAutosave(),window.app.flushAutosave()];
                await new Promise(resolve=>requestAnimationFrame(resolve));
                const ed=window.app.editor;
                ed.text='Chapter 1 saved';
                ed.textInput.value=ed.text;
                if (ed.directInput) ed.directInput.value=ed.text;
                await Promise.all([...pending,window.app.flushAutosave()]);
                document.removeEventListener('project-save-status',observe);
                return {results,bytes};
            }""")
            # Only the newest sequence publishes status. Check all four HTTP responses directly.
            assert len(saves)>=4 and all(s==200 for s in saves),saves
            assert status['bytes']*3>65536 and status['results'] and all(s=='saved' for s in status['results']),status
            project=page.request.get(root.rstrip('/')+'/api/project/autosave').json()['project']
            assert project['text']=='Chapter 1 saved',project['text']
            restored=project['images']
            assert [i['cutout'] for i in restored]==[False,True,False,True]
            assert restored[2]['word']['width_mm']==60 and restored[2]['page']==1
            ready="""() => window.app?.editor?.text==='Chapter 1 saved' && window.app.editor.images.length===4 &&
                     window.app.editor.images[1].cutout && !window.app.editor.images[2].cutout &&
                     window.app.editor.images[2].page===1 && window.app.editor.images[2].word.width_mm===60"""
            clean=browser.new_page(locale='ru-RU')
            try:
                clean.goto(root)
                clean.wait_for_function(ready,timeout=6000)
            finally:
                clean.close()
            page.reload()
            page.wait_for_function(ready)
            page.locator('#interface-language').select_option('ru')
            launch()
            d.locator('#ps-all').click()
            d.locator('#ps-pack').click()
            d.locator('#pdf-slots').click()
            expect(d.locator('.ast-notice')).to_contain_text('применён')
            assert page.evaluate('window.app.editor.images.every(i=>i.cutout && i.wrap)')
            close()
            page.locator('#interface-language').select_option('en')
            launch()
            expect(d.locator('#ps-word')).to_have_text('Word only')
            pref.select_option('all')
            assert page.evaluate('window.PictureSpaces.defaultEnabled()')
            d.locator('#ps-none').click()
            d.locator('#pdf-slots').click()
            expect(d.locator('.ast-notice')).to_contain_text('applied')
            close()
            assert page.evaluate('window.app.editor.images.every(i=>!i.cutout)')
            assert not errors,errors[:5]
            assert not control,control
            print('PASS: DOCX sizes, repeated pictures, row and anchor placement, marked-only PDF, slots, RU/EN')
            print('Autosaves, disk state, reload and clean-context recovery:',status)
            print('Layout and unlabelled controls:',wide,narrow)
        finally:
            browser.close()


if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--url',default='http://127.0.0.1:8896/')
    args.add_argument('--screens',type=Path)
    opt=args.parse_args()
    run(opt.url,opt.screens)
