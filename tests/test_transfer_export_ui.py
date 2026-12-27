"""Portable profile and motion file checks on the explicitly isolated test server."""
from pathlib import Path
import argparse
import hashlib
import io
import json
import uuid
import zipfile
from playwright.sync_api import sync_playwright


def settings(lang):
    fid='user_'+uuid.uuid4().hex[:8]
    label='Письмо' if lang=='ru' else 'Writing'
    name=label+' '+fid[-4:]
    payload={
        'user_fonts/'+fid+'.json':dict(name=name,id=fid,cap_height=12,
          glyphs={'a':dict(width=8,strokes=[[[0,0],[2,5]]])}),
        'document-history/studio-settings.json':dict(subjects=[
            dict(name=label+' A4 '+fid[-4:],fontId=fid.upper(),paper={},humanize={},realism={},fontSize=6)]),
        'pen_profiles.json':{label+' XY '+fid[-4:]:dict(feed_rate=500,travel_speed=5000,pen_up_z=0,pen_down_z=4)},
        'autosave_project.json':dict(text='do not import'),
    }
    raw=io.BytesIO()
    entries=[]
    with zipfile.ZipFile(raw,'w') as archive:
        for path, obj in payload.items():
            body=json.dumps(obj).encode('utf-8')
            archive.writestr(path,body)
            entries.append(dict(path=path,bytes=len(body),sha256=hashlib.sha256(body).hexdigest()))
        archive.writestr('manifest.json',json.dumps(dict(format='pero-user-backup',version=1,files=entries)))
    return fid, dict(name='settings.zip', mimeType='application/zip', buffer=raw.getvalue())


def run(browser, w, h, lang, shots):
    errors=[]
    page=browser.new_page(viewport=dict(width=w,height=h))
    page.set_default_timeout(7000)
    page.on('pageerror',lambda e:errors.append(str(e)))
    def dialog(d):
        errors.append(d.message)
        d.dismiss()
    page.on('dialog',dialog)
    wait=page.wait_for_function
    def click(s):
        page.locator(s).click()
    def hub(key):
        page.keyboard.press('Control+Shift+K')
        click('#ast-'+key)
    def capture(selector,name):
        node=page.locator(selector)
        node.wait_for()
        check=node.evaluate("""d=>[d.scrollWidth-d.clientWidth,
          d.querySelector('.tools-body').scrollWidth-d.querySelector('.tools-body').clientWidth,
          [...d.querySelectorAll('input,button,select')].filter(n=>n.getClientRects().length&&
            !(n.labels?.length||n.ariaLabel||n.getAttribute('aria-labelledby')||n.textContent.trim())).length]""")
        assert max(check)<2 and check[2]==0,(selector,check)
        if shots:
            shots.mkdir(parents=True,exist_ok=True)
            node.screenshot(path=str(shots/(name+'-'+lang+'.png')),animations='disabled')
    def file(key):
        with page.expect_download() as download:
            click(key)
        info=download.value
        return info.suggested_filename,info.path().read_bytes()
    try:
        req=page.goto('http://127.0.0.1:8894/')
        assert req.headers.get('x-pero-isolated-test')=='1'
        wait('window.documentTools && window.editor?.fontId && window.arcticRun')
        page.evaluate(r"""async lang=>{
          await app.sessionReady;window.PeroI18n.select(lang);
          const p=editor.exportProjectState();Object.assign(p,{text:'Arctic\nWorld\nHi',pagePreset:'A4',pageWidth:210,pageHeight:297,
            gridType:'none',fontSize:6,fontId:'font_01',marginLeft:12,marginRight:12,marginTop:10,marginBottom:10,
            images:[],tables:[],graphs:[],formulas:[],codeBlocks:[],problemLayout:null,sketches:[]});
          p.gridSettings.writeOnLines=false;p.gridSettings.zeroOnBaseline=false;p.gridSettings.zeroAtFirstLineX=false;
          p.realism.paragraph_styles=[{},{page_break_before:true},{page_break_before:true}];
          p.realism.natural_typos=false;p.realism.ink_studio={};
          editor.importProjectState(p,false);editor.setPage(0);await editor.flushCompilation();
        }""",lang)
        wait('editor.totalPages===3 && visualizer.strokes.length>5')
        hub('gcode')
        page.select_option('#gc-scope','list')
        page.fill('#gc-pages','3,3')
        assert page.locator('#gc-save').is_disabled()
        page.fill('#gc-pages','3, 1')
        capture('#grbl-export','gcode')
        name,raw=file('#gc-save')
        assert name.endswith('.zip')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            assert [r['page'] for r in json.loads(z.read('manifest.json'))['pages']]==[3,1]
        click('#gc-close')
        page.evaluate('visualizer.setPrintGroups([[0,0],[2,3]])')
        hub('gcode')
        assert page.locator('#gc-scope').input_value()=='part'
        with page.expect_response('**/api/export/grbl') as result:
            name,raw=file('#gc-save')
        assert name.endswith('.gcode') and result.value.headers['x-strokes']=='3'
        page.select_option('#gc-mode','travel')
        name,raw=file('#gc-save')
        assert b'Raised pen only' in raw and raw.count(b'G1 Z')==1
        click('#gc-close')
        page.evaluate('visualizer.resetPrintRange()')
        fid,payload=settings(lang)
        hub('transfer')
        page.locator('#settings-transfer .ast-tabs button').nth(1).click()
        page.set_input_files('#tr-zip',payload)
        page.locator('#tr-fonts').wait_for()
        assert page.is_checked('#tr-fonts') and page.is_checked('#tr-subjects') and not page.is_checked('#tr-pens')
        capture('#settings-transfer','transfer')
        click('#tr-add')
        wait("document.getElementById('tr-add').hidden")
        assert page.evaluate('editor.text')=='Arctic\nWorld\nHi'
        page.locator('#settings-transfer .ast-tabs button').nth(0).click()
        name,raw=file('#tr-save')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            items=z.namelist()
            assert 'user_fonts/'+fid+'.json' in items
            assert 'autosave_project.json' not in items
            presets=json.loads(z.read('document-history/studio-settings.json'))['subjects']
            assert any(q['fontId']==fid for q in presets)
            if 'pen_profiles.json' in items:
                assert fid[-4:] not in str(z.read('pen_profiles.json'))
        click('#tr-close')
        assert not page.evaluate('app.isConnected||app.isVirtual')
        baseline=page.evaluate("editor.exportProjectState().uiSettings.controls")
        hub('virtual')
        click('#vp-connect')
        wait('app.isVirtual===true')
        hub('motion')
        page.fill('#mp-direction','0.23')
        click('#mp-save')
        wait('window.motionStudio.profile()?.direction===.23')
        page.keyboard.press('Escape')
        page.evaluate("document.getElementById('cfg-feed').value=900")
        assert page.evaluate('editor.exportProjectState().uiSettings.controls')==baseline
        hub('virtual')
        click('#vp-disconnect')
        wait('!app.isConnected&&!app.isVirtual')
        assert page.evaluate('motionStudio.profile()===null')
        current=page.evaluate('editor.exportProjectState().uiSettings.controls')
        assert current==baseline,(current,baseline)
        assert not errors,errors[:5]
        print('PASS',w,lang,'G-code pages and ranges, dry path, safe preset transfer, SIM isolation',flush=True)
    except Exception:
        print(errors[:3],page.evaluate("""[document.querySelector('dialog[open]')?.id,document.querySelector('dialog[open] footer')?.innerText,editor.activePageIdx,
                window.visualizer?.isStreaming]"""))
        raise
    finally:
        if page.evaluate('!!window.app?.isVirtual'):
            page.evaluate("""async()=>{if(app.isVirtual)await fetch('/api/disconnect',{method:'POST',
              headers:{'Content-Type':'application/json'},body:'{"virtual_only":true}'})}""")
        page.close()


if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--shots',type=Path)
    opt=args.parse_args()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            run(browser,1410,940,'ru',opt.shots)
            run(browser,390,790,'en',opt.shots)
        finally:
            browser.close()

