"""Two isolated profiles, synthetic data and the bundled OFL catalog. No hardware."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit
import uuid


def run(url, second, images):
    from playwright.sync_api import sync_playwright, expect
    if url == second or any(urlsplit(x).hostname != '127.0.0.1' for x in (url, second)):
        raise ValueError('Provide two distinct isolated loopback test servers.')
    key = uuid.uuid4().hex[:8]
    label = 'Лекции по физике'
    errors, requests = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            def visit(origin, lang, width, height):
                ctx = browser.new_context(viewport=dict(width=width, height=height), accept_downloads=True)

                def intercept(route):
                    addr = route.request.url
                    if not addr.startswith(origin) or any(k in addr for k in (
                            '/api/command', '/api/pen/', '/api/jog', '/api/connect', '/api/zero',
                            '/api/reset', '/api/unlock', 'start-print', 'send-job')):
                        errors.append(addr)
                        route.abort()
                    else:
                        if '/api/portable-note' in addr:
                            requests.append(addr.split('=')[-1])
                        route.continue_()
                ctx.route('**/*', intercept)
                page = ctx.new_page()
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.set_default_timeout(12000)
                res = page.goto(origin)
                if res.headers.get('x-pero-isolated-test') != '1':
                    raise RuntimeError('Test server missing isolation marker')
                page.wait_for_function('window.app?.editor && window.ArcticPortableNote && window.documentToolsReady')
                page.evaluate('async () => await window.app.fontsReady')
                page.locator('#interface-language').select_option(lang)
                return page

            def show(page):
                page.evaluate('window.ArcticNotes.open()')
                expect(page.locator('#nl-save')).to_be_enabled()
                page.locator('#nl-portable').click()
                dialog = page.locator('#ast-portable-note')
                expect(dialog).to_be_visible()
                expect(dialog.locator('#pn-apply')).to_be_enabled()
                return dialog

            def layout(dialog, name):
                overflow = dialog.evaluate("""d=>[d,...d.querySelectorAll(
                    '.tools-body,.pn-layout,.pn-picker,.pn-info,.pn-nav,.pn-list,footer')].filter(
                     x=>x.scrollWidth>x.clientWidth+1).map(x=>[x.className,x.scrollWidth,x.clientWidth])""")
                assert not overflow, overflow
                missing = dialog.evaluate("""d=>Array.from(d.querySelectorAll('button,input,select,img'))
                    .filter(x=>!x.closest('[hidden]')&&!x.getAttribute('aria-label')&&!x.textContent.trim()
                             &&!x.labels?.length&&!x.alt&&x.getAttribute('aria-hidden')!=='true')
                    .map(x=>x.id)""")
                assert not missing, missing
                expect(dialog.locator('#pn-page')).to_be_visible()
                assert dialog.locator('#pn-page').evaluate('img=>img.complete && img.naturalWidth>0')
                if images:
                    images.mkdir(exist_ok=True, parents=True)
                    dialog.screenshot(path=str(images/('portable-note-'+name+'.png')))

            def state(page):
                return page.evaluate("""async () => {
                  const ed=window.editor, fonts=await (await fetch('/api/fonts')).json();
                  const library=await (await fetch('/api/document/notes',{method:'POST',
                    headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'list'})})).json();
                  return {font:ed.fontId,mix:ed.realism.ink_studio?.mix||[],fonts:fonts.map(f=>f.id).sort(),
                          text:ed.text,doc:ed.documentId,notes:library.count,history:ed.history.undoStack.length,
                          entries:library.entries.map(n=>n.title)};
                }""")

            def send(dialog, payload):
                dialog.locator('#pn-file').set_input_files(
                    dict(name='Example.arcticnote', mimeType='application/json', buffer=payload))
                expect(dialog.locator('#pn-consent')).to_be_visible()
                expect(dialog.locator('#pn-apply')).to_be_disabled()

            source = visit(url, 'ru', 1440, 960)
            target = visit(second, 'en', 395, 812)
            case = source.evaluate("""async key=>{
              async function api(url,data) {
                const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
                if(!r.ok)throw Error('fixture '+r.status);
                return r.json();
              }
              const sample='Постоянный ток\\nСила тока и напряжение\\nI = U / R\\nЗакон Ома\\n' +
                 'Сопротивление проводника зависит от его длины и материала.\\n' +
                 'Единица измерения силы тока в системе СИ: 1 А.\\n';
              const text=Array(8).fill(sample).join('\\n');
              const h=await api('/api/font-catalog',{action:'preview',id:'caveat',characters:[...new Set(text)].join('')});
              const f=await api('/api/font-catalog',{action:'add',ticket:h.ticket,confirm:true});
              const g=i=>({width:15,strokes:[[[0,0],[6+i*.001,16],[13,0]],[[2,6],[11,6]]]});
              const base=g(1);base.variants=Array.from({length:509},(_,i)=>g(i+4));
              base.word_positions={single:512,start:4};
              const id='personal_'+key;
              await api('/api/fonts/save',{id,name:'Дополнительный',cap_height:20,default_width:13,
                  glyphs:{'А':base,'А_v2':g(2),'А_v3':g(3)},secret:'excluded-personal'});
              await api('/api/fonts/save',{id:'unused_'+key,name:'excluded-unused',
                  glyphs:{'А':g(1)}});
              await window.app.refreshFontList();
              const ed=window.editor;
              ed.text=text;ed.textInput.value=text;ed.directInput.value=text;ed.fontId=f.font.id;
              ed.pageWidth=148;ed.pageHeight=210;ed.pagePreset='CUSTOM';ed.fontSize=5;
              ed.marginLeft=ed.marginRight=ed.marginTop=ed.marginBottom=9;ed.lineSpacing=8;
              ed.gridType='lined';ed.gridSettings={ruleMm:8,writeOnLines:true};
              ed.realism={ink_studio:{mix:[{font_id:id,percent:25}],tail_chance:30,tail_limit_mm:.7,stroke_gap_mm:.35},
                          layout_seed:1777,password:'excluded-project',paragraph_styles:[{align:'center',quote_line:true,
                             inline_runs:[{start:0,end:10,wavy:true}]}]};
              ed.selectionStart=ed.selectionEnd=null;ed.triggerRecompile();await ed.flushCompilation();
              return {id,title:f.font.name,main:f.font.id};
            }""", key)
            before = state(source)
            source.evaluate('window.ArcticNotes.open()')
            expect(source.locator('#nl-save')).to_be_enabled()
            source.locator('#nl-title').fill(label)
            source.locator('#nl-portable').click()
            dialog = source.locator('#ast-portable-note')
            expect(dialog.locator('#pn-apply')).to_be_enabled()
            expect(dialog.locator('#pn-title')).to_have_text(label)
            expect(dialog.locator('.pn-font')).to_have_count(2)
            expect(dialog.locator('.pn-list')).to_contain_text('512')
            layout(dialog, 'ru')
            dialog.locator('#pn-zoom').click()
            expect(dialog.locator('#pn-zoom')).to_have_attribute('aria-expanded', 'true')
            source.keyboard.press('Escape')
            expect(dialog).to_be_visible()
            expect(dialog.locator('#pn-zoom')).to_have_attribute('aria-expanded', 'false')
            dialog.locator('#pn-next').click()
            expect(dialog.locator('#pn-index')).to_contain_text('Лист 2')
            dialog.locator('#pn-prev').click()
            expect(dialog.locator('#pn-index')).to_contain_text('Лист 1')
            dialog.locator('.pn-font summary').first.click()
            expect(dialog.locator('.pn-credits').first).to_contain_text('SIL OPEN FONT LICENSE')
            with source.expect_download() as downloaded:
                dialog.locator('#pn-apply').click()
            assert downloaded.value.suggested_filename.endswith('.arcticnote')
            payload = downloaded.value.path().read_bytes()
            assert b'excluded-' not in payload and b'uiSettings' not in payload
            assert b'personal_' not in payload and case['main'].encode() not in payload
            assert state(source) == before
            package = json.loads(payload)
            assert len(package['fonts']) == 2
            assert package['project']['realism']['ink_studio']['tail_chance'] == 30
            assert package['project']['realism']['paragraph_styles'][0]['inline_runs'][0]['wavy']
            dialog.locator('#pn-cancel').click()
            source.locator('#ast-notes-library header button').click()

            # An unrelated installed font at the receiver deliberately collides
            # by both display name and source ID. Its content must remain intact.
            target.evaluate("""async f=>{
              await fetch('/api/fonts/save',{method:'POST',headers:{'Content-Type':'application/json'},
                body:JSON.stringify({id:f.main,name:f.title,glyphs:{Z:{width:10,strokes:[[[1,2],[3,4]]]}}})});
              await window.app.refreshFontList();
              const ed=window.editor;ed.text='Previous document';ed.textInput.value=ed.directInput.value=ed.text;
              ed.triggerRecompile();await ed.flushCompilation();
            }""", case)
            original = state(target)
            dialog = show(target)
            send(dialog, payload)
            expect(dialog.locator('.pn-font .pn-rename')).to_contain_text('Will be added')
            layout(dialog, 'en')
            expect(dialog.locator('#pn-consent')).to_be_in_viewport()
            dialog.locator('#pn-zoom').click()
            expect(dialog.locator('#pn-zoom')).to_have_attribute('aria-expanded', 'true')
            assert dialog.locator('#pn-paper').evaluate('el=>el.scrollWidth>el.clientWidth')
            dialog.locator('#pn-zoom').click()
            target.keyboard.press('Escape')
            expect(dialog).to_be_hidden()
            assert state(target) == original
            target.locator('#nl-portable').click()
            expect(dialog.locator('#pn-apply')).to_be_enabled()
            send(dialog, payload)
            dialog.locator('#pn-consent').check()
            dialog.locator('#pn-apply').click()
            expect(target.locator('#ast-notes-library')).to_be_hidden(timeout=20000)
            restored = state(target)
            assert restored['text'] == before['text']
            assert restored['doc'] not in (original['doc'], before['doc'])
            assert restored['font'].startswith('user_note_') and restored['font'] != case['main']
            assert restored['mix'][0]['font_id'].startswith('user_note_') and restored['mix'][0]['percent'] == 25
            assert len(restored['fonts']) == len(original['fonts'])+2
            assert restored['notes'] == original['notes']+1
            assert restored['entries'][0].startswith(label)
            imported = target.evaluate("""async ids=>Promise.all(ids.map(async id=> (await fetch('/api/fonts/'+id)).json()))""",
                [restored['font'], restored['mix'][0]['font_id'], case['main']])
            assert imported[0]['license_text'] == package['fonts']['embedded_1']['license_text']
            assert len(imported[1]['glyphs']['А']['variants']) == 509
            assert imported[1]['glyphs']['А']['word_positions']['single'] == 512
            assert list(imported[2]['glyphs']) == ['Z']
            target.evaluate('async ()=>{window.editor.history.undo();await window.editor.flushCompilation()}')
            undone = state(target)
            assert (undone['font'], undone['text'], undone['doc']) == (original['font'], original['text'], original['doc'])
            # The imported copy also remains exportable from a stored revision.
            dialog = show(target)
            expect(dialog.locator('#pn-source option[value=library]')).to_have_count(1)
            dialog.locator('#pn-source').select_option('library')
            expect(dialog.locator('.pn-font')).to_have_count(2)
            expect(dialog.locator('#pn-title')).to_contain_text(label)
            dialog.locator('#pn-cancel').click()
            assert requests.count('commit') == 1 and requests.count('download') == 1
            assert not errors, errors[:3]
            print('OK two profiles, RU 1440, EN 395, multi-page, OFL, 512 forms, cancel, add, undo, stored version')
        finally:
            browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', required=True)
    parser.add_argument('--second', required=True)
    parser.add_argument('--images', type=Path)
    args = parser.parse_args()
    run(args.url, args.second, args.images)
