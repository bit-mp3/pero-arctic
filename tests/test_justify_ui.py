"""Verify paragraph justification in the handwriting and typeface panes in headless Edge."""
import argparse
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile


def run(url, shots=None):
    from playwright.sync_api import sync_playwright, expect
    if shots: shots.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge',headless=True)
        try:
            ctx = browser.new_context(viewport=dict(width=1480,height=920),locale='ru-RU')
            ctx.route('**/api/project/autosave*',lambda r:r.fulfill(json={'success':False}) if r.request.method=='GET' else r.continue_())
            page = ctx.new_page()
            page.set_default_timeout(10000)
            page.add_init_script("if(window===top)localStorage.setItem('pero-split-writer','off')")
            errors = []
            page.on('pageerror',lambda e: errors.append(str(e)))
            page.on('dialog',lambda d:(errors.append(d.message),d.dismiss()))
            page.on('request',lambda r: errors.append(r.url) if any(x in r.url for x in
                    ('start-print','/api/command','/api/pen/','/api/jog','/api/zero','/api/connect')) else None)
            resp=page.goto(url)
            if resp.headers.get('x-pero-isolated-test')!='1':
                raise RuntimeError('Use serve_page_test.py with hardware disabled.')
            page.wait_for_function('window.editor?.fontId&&window.splitWriterReady&&window.writingTools&&window.WordDraft')
            first='Наблюдения за движением'
            para=('Во время первого опыта тележка двигалась равномерно. Пройденное расстояние '
                  'отмечали через равные промежутки времени. Связь между величинами задаёт '
                  'формула $v=s/t$. В каждом опыте сверяли результаты измерений и '
                  'проверяли расчёты. Небольшие расхождения связаны с точностью наблюдения.')
            text='\n'.join([first,para,'Выводы','Постоянная скорость означает равномерное движение.'])
            start,end=len(first)+1,len(first)+1+len(para)
            page.evaluate(r"""async text=>{
              await app.sessionReady;window.PeroI18n.select('ru');
              const st=editor.exportProjectState();
              Object.assign(st,{text,activePageIdx:0,pagePreset:'A4',pageWidth:210,pageHeight:297,
                gridType:'none',fontSize:6,marginLeft:14,marginRight:14,marginTop:12,marginBottom:10,lineSpacing:11,
                graphs:[],images:[],sketches:[],problemLayout:null,tables:[],formulas:[],code_blocks:[],fontId:'font_01'});
              Object.assign(st.realism,{paragraph_indent:0,compact_lines:false,hyphenation:false,
                line_start_drift_mm:0,left_jitter:0,natural_typos:false,ink_studio:{},
                paragraph_styles:[{align:'center',inline_runs:[{start:0,end:text.indexOf('\n'),bold:true,scale:1.3}]},
                  {align:'left',first_line_indent:6},{align:'right'},{}]});
              st.gridSettings.writeOnLines=false;
              editor.importProjectState(st,false);await editor.flushCompilation();
            }""",text)
            page.locator('#document-view-mode').select_option('split')
            page.wait_for_function("splitWriter.mode==='split'")
            page.wait_for_function("document.querySelector('#split-writer-frame')?.contentWindow.embeddedWriterReady")
            page.wait_for_function('splitWriter.child.editor.documentLines.length>=5')
            def select():
                page.evaluate("""([a,b])=>{
                    const e=splitWriter.child.editor;
                    e.directInput.focus();e.directInput.setSelectionRange(a,b);
                    e.caretIndex=b;e.selectionStart=a;e.selectionEnd=b;
                    e.directInput.dispatchEvent(new Event('select'));
                }""",[start,end])
                page.wait_for_function("([a,b])=>editor.paragraphTools.range().start===a&&editor.paragraphTools.range().end===b",arg=[start,end])

            select()
            key=page.locator('#paragraph-align-justify')
            expect(key).to_have_accessible_name('Выровнять по ширине')
            key.click()
            page.wait_for_function("editor.realism.paragraph_styles[1].align==='justify'")
            page.wait_for_function("editor.documentLines.some(l=>l.justified)&&splitWriter.child.editor.getDisplayLines().some(l=>l.justified)")
            expect(key).to_have_attribute('aria-pressed','true')
            def verify():
                layout=page.evaluate("""()=>[editor,splitWriter.child.editor].map(e=>({
                  strokes:e.renderedStrokes.length,text:e.text,
                  rows:(e.getDisplayLines?.()||e.documentLines).map(l=>({a:l.char_start,b:l.char_end,mode:l.alignment,
                    j:!!l.justified,x:l.x_start,y:l.y,r:l.x_end,
                    stops:l.caret_positions.map(p=>[p.index,p.x]),
                    math:l.formula_regions.map(m=>[m.x,m.source_start,m.width,m.source_end])
                  }))}))""")
                assert layout[0]['text']==layout[1]['text']==text
                left,right=layout[0]['rows'],layout[1]['rows']
                assert len(left)==len(right)
                for a,b in zip(left,right):
                    assert [a[k] for k in ('a','b','mode','j','y')]==[b[k] for k in ('a','b','mode','j','y')]
                assert len([r for r in left if r['j']])>=3
                for pane in (left,right):
                    assert pane[0]['mode']=='center' and pane[-2]['mode']=='right' and pane[-1]['mode']=='left'
                    assert not pane[-3]['j']
                    assert pane[1]['x']==20
                    for row in pane:
                        if not row['j']: continue
                        assert 194<=row['r']<=196.1,row['r']
                        stops=dict(row['stops'])
                        assert max(stops.values())<196.3
                        assert all(a<=b+.07 for a,b in zip(stops.values(),list(stops.values())[1:])),row
                        for x,i,w,j in row['math']:
                            assert abs(stops[i]-x)<.1 and abs(stops[j]-(x+w))<.1
                assert sum(len(row['math']) for row in left)==1
            verify()
            page.evaluate('writingTools.select(33,33)')
            if shots:
                page.frame_locator('#split-writer-frame').locator('#writer-zoom-percent').fill('118')
                page.frame_locator('#split-writer-frame').locator('#writer-zoom-percent').press('Enter')
                page.screenshot(path=shots/'justify-split.png')
            page.keyboard.press('Control+Shift+K')
            page.locator('#ast-word').click()
            with page.expect_download() as downloaded:
                page.locator('#wd-download').click()
            docx=downloaded.value.path().read_bytes()
            if shots:(shots/'justify.docx').write_bytes(docx)
            with ZipFile(downloaded.value.path()) as archive:
                doc=ET.fromstring(archive.read('word/document.xml'))
                w='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
                assert [e.get(w+'val') for e in doc.findall('.//'+w+'jc')]==['center','both','right','left']
            page.keyboard.press('Escape')
            page.evaluate('editor.history.undo()')
            page.wait_for_function("!editor.documentLines.some(l=>l.justified)&&!splitWriter.child.editor.documentLines.some(l=>l.justified)")
            select()
            page.keyboard.press('Control+j')
            page.wait_for_function("editor.documentLines.some(l=>l.justified)&&splitWriter.child.editor.getDisplayLines().some(l=>l.justified)")
            verify()
            page.keyboard.press('Control+Shift+K')
            page.locator('#ast-word').click()
            with page.expect_file_chooser() as picker:
                page.locator('#wd-open').click()
            picker.value.set_files(dict(name='Example.docx',mimeType='application/vnd.openxmlformats-officedocument.wordprocessingml.document',buffer=docx))
            page.locator('#inc-formatted').click()
            expect(page.locator('.wfi-view p').nth(1)).to_have_css('text-align','justify')
            page.locator('#wfi-apply').click()
            page.evaluate('editor.flushCompilation()')
            page.wait_for_function("editor.documentLines.some(l=>l.justified)&&splitWriter.child.editor.getDisplayLines().some(l=>l.justified)")
            verify()
            # A generated hyphen is painted in both panes, never inserted into source text.
            prose='Высокая культура формируется различными сообществами по всему миру. '*17
            page.evaluate("""async text=>{
              Object.assign(editor.realism,{hyphenation:true,paragraph_styles:[
                 {align:'justify',inline_runs:[{start:0,end:23,underline:true}]}]});
              editor.text=editor.textInput.value=editor.directInput.value=editor._paragraphStyleText=text;
              editor.triggerRecompile();await editor.flushCompilation();
            }""",prose)
            page.wait_for_function("splitWriter.child.editor.getDisplayLines().some(l=>l.wrap_hyphen)")
            assert page.evaluate("""text=>{
               const e=splitWriter.child.editor;
               return editor.text===text&&e.text===text&&e._regularCache.boxes.some(b=>b.ruleWidth>b.width)&&
                 e.getDisplayLines().every((l,i)=>
                  !l.wrap_hyphen||e._regularCache.boxes.some(b=>b.row===i&&b.ch.endsWith('-')));
            }""",prose)
            page.evaluate("window.PeroI18n.select('en')")
            expect(key).to_have_accessible_name('Justify')
            page.set_viewport_size(dict(width=390,height=740))
            key.scroll_into_view_if_needed()
            expect(key).to_be_in_viewport()
            key.click()
            assert page.evaluate('editor.text')==prose
            assert not errors,errors[:4]
            print('Justification UI passed')
        finally:browser.close()


if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--url',default='http://127.0.0.1:8896/')
    args.add_argument('--shots',type=Path)
    opt=args.parse_args()
    run(opt.url,opt.shots)
