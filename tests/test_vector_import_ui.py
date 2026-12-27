"""Headless Edge test for the isolated serve_page_test.py test app."""
import argparse
from pathlib import Path
from urllib.parse import urlsplit


NC=b"""G21
G90
G1 Z0
G1 X12 Y7
G1 Z5
G1 X46 Y25
G1 Z0
G1 X59 Y12
G1 Z5
G1 X65 Y21
G1 Z0
G1 X0 Y0
"""
REVERSED=NC.replace(b'Z0',b'Z-2').replace(b'Z5',b'Z-4')
DXF=('\r\n'.join(map(str,[
    0,'SECTION',2,'HEADER',9,'$INSUNITS',70,4,0,'ENDSEC',0,'SECTION',2,'ENTITIES',
    0,'LWPOLYLINE',70,1,10,0,20,0,10,80,20,0,10,80,20,30,10,0,20,30,
    0,'CIRCLE',10,10,20,15,40,5,0,'CIRCLE',10,70,20,15,40,5,
    0,'DIMENSION',70,32,1,'L = <> mm',10,0,20,39,13,0,23,30,14,80,24,30,
    0,'LEADER',71,1,10,65,20,15,10,53,20,21,10,45,20,21,
    0,'TEXT',40,3,1,'%%c10',10,45,20,22,11,53,21,22,72,5,
    0,'ENDSEC',0,'EOF']))+'\r\n').encode('ascii')
SVG=b'''<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="50mm" viewBox="0 0 100 50">
    <defs><marker id="arrow" refX="right" refY="center" viewBox="0 0 5 4"
        markerWidth="5" markerHeight="4" orient="auto-start-reverse"><path d="M0 0L5 2L0 4Z"/></marker></defs>
    <path d="M10 15V37M90 15V37M10 36H90" stroke="black" stroke-width=".25" fill="none"/>
    <path d="M10 20L90 20" fill="none" stroke="black" marker-start="url(#arrow)" marker-end="url(#arrow)"/>
    <text x="50" y="17" font-size="7" text-anchor="middle">D<tspan font-size="75%" baseline-shift="sub">1</tspan> = 80 mm</text>
    </svg>'''


def run(url,images):
    from playwright.sync_api import sync_playwright,expect
    if urlsplit(url).hostname!='127.0.0.1':
        raise ValueError('Use the isolated test server on loopback.')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            ctx=browser.new_context(viewport=dict(width=1480,height=960))
            errors=[]
            calls=[]
            def intercept(route):
                address=route.request.url
                if any(v in address for v in ('/api/command','/api/pen/','/api/jog','/api/connect','/api/zero','start-print')):
                    errors.append(address)
                    route.abort()
                elif address.startswith(url):
                    route.continue_()
                else:
                    route.abort()
            ctx.route('**/*',intercept)
            page=ctx.new_page()
            page.on('pageerror',lambda e: errors.append(str(e)))
            page.on('request',lambda r:calls.append(r.post_data_json) if r.url.endswith('/api/vector/open') else None)
            page.set_default_timeout(10000)
            res=page.goto(url)
            if res.headers.get('x-pero-isolated-test')!='1':
                raise RuntimeError('Hardware isolation marker required')
            page.wait_for_function('window.app?.editor && window.sheetStudio && window.documentToolsReady')
            def load(name,data):
                page.locator('#vec-file').set_input_files(dict(name=name,mimeType='application/octet-stream',buffer=data))
            def photo(name):
                if images:
                    images.mkdir(parents=True,exist_ok=True)
                    dialog.screenshot(path=str(images/(name+'.png')))
            dialog=page.locator('#ast-vectors')
            mode=page.locator('#vec-gcode-mode')
            add=page.locator('#vec-insert')
            for lang,w,h in (('ru',1480,960),('en',395,812)):
                page.set_viewport_size(dict(width=w,height=h))
                page.locator('#interface-language').select_option(lang)
                page.evaluate('() => window.sheetStudio.vectors()')
                expect(mode).to_be_hidden()
                page.locator('#vec-scale').select_option('1')
                load('card.NC',NC)
                expect(mode).to_be_visible()
                expect(dialog.locator('[role="alert"]')).to_contain_text('Arctic')
                expect(add).to_be_disabled()
                mode.select_option('arctic')
                for k,v in (('up','0'),('down','5')):
                    item=page.locator('#vec-z-'+k)
                    item.fill(v)
                    item.press('Tab')
                expect(add).to_be_enabled()
                expect(dialog.locator('.ast-summary')).to_contain_text('53 × 18')
                expect(dialog.locator('.ast-summary')).to_contain_text('Arctic · Y ↓')
                assert calls[-1]['gcode_mode']=='arctic' and calls[-1]['z_up']==0 and calls[-1]['z_down']==5
                assert dialog.evaluate('d=>d.scrollWidth<=d.clientWidth+1')
                photo('gcode-mode-'+lang)
                load('negative.nc',REVERSED)
                mode.select_option('z')
                page.locator('#vec-down').select_option('down')
                for k,v in (('up','-2'),('down','-4')):
                    item=page.locator('#vec-z-'+k)
                    item.fill(v)
                    item.press('Tab')
                expect(add).to_be_enabled()
                assert calls[-1]['y_down'] is True and calls[-1]['z_down']==-4 and calls[-1]['z_up']==-2
                page.locator('#vec-z-down').fill('-2')
                expect(add).to_be_disabled()
                page.locator('#vec-z-down').press('Tab')
                expect(dialog.locator('[role="alert"]')).to_contain_text('Z')
                load('example.svg',SVG)
                expect(mode).to_be_hidden()
                expect(add).to_be_enabled()
                assert 'gcode_mode' not in calls[-1] and 'z_up' not in calls[-1]
                dialog.locator('section').last.locator('input[type=checkbox]').first.check()
                if lang=='ru':
                    photo('vector-dimension')
                add.click()
                expect(dialog).to_be_hidden()
                assert page.evaluate('window.app.editor.sketches.at(-1).strokes.length')>7
                page.evaluate('() => window.sheetStudio.vectors()')
                page.locator('#vec-scale').select_option('1')
                load('dimensions.dxf',DXF)
                expect(dialog.locator('.ast-summary')).to_contain_text('80 ×')
                expect(add).to_be_enabled()
                dialog.locator('section').last.locator('input[type=checkbox]').first.check()
                if lang=='ru':
                    photo('vector-dxf')
                before=dialog.locator('.ast-summary').inner_text()
                page.locator('#vec-labels').uncheck()
                expect(add).to_be_disabled()
                page.locator('#vec-run').click()
                expect(add).to_be_enabled()
                assert calls[-1]['labels'] is False
                assert before!=dialog.locator('.ast-summary').inner_text()
                page.keyboard.press('Escape')
                expect(dialog).to_be_hidden()
            assert not errors,errors[:3]
            print('OK 2 languages, 2 viewports, signed levels, validation, SVG and DXF dimensions, labels, preview and insert')
        finally:
            browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--url',default='http://127.0.0.1:8894/')
    parser.add_argument('--images',type=Path)
    opt=parser.parse_args()
    run(opt.url,opt.images)
