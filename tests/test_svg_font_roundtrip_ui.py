"""Verify the SVG font specimen and variant round trip in both Arctic workshops."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from playwright.sync_api import sync_playwright

from test_font_capture_ui import STATIC,workshop


def sample():
    original=json.loads((STATIC.parent/'fonts/font_01.json').read_text('utf-8-sig'))['glyphs']
    glyphs={ch+suffix:original[ch+suffix] for ch in 'абвгдеёж' for suffix in ('','_v2','_v3')}
    glyphs['&']={'width':18.0123456789,'strokes':[[[0.123456789,2.1],[12.234567890123,15]],[[4,4]]],
                 '_editorLeft':-.0019999000001,'connections_enabled':True,'connections_disabled':False,
                 'in_point':[1,.1],'join_in':{'point':[1,.1],'handle':[-1.987654321,.2]},
                 'out_point':[12,7],'join_out':{'point':[12,7],'handle':[14.0000000001,6.1]}}
    glyphs['𝄞_v3']={'width':12,'strokes':[[[1,2],[3,4]]],'_inheritsFirst':False}
    return glyphs


def exercise(browser,url,work,shots,width=1366,height=810,full=False):
    desktop=url.startswith('http://127.0.0.1:')
    if not desktop and not url.startswith('file:'):
        raise RuntimeError('Expected an isolated local workshop')
    context=browser.new_context(viewport=dict(width=width,height=height),offline=not desktop,
                                locale='ru-RU' if width>700 else 'en-US')
    page=context.new_page()
    page.set_default_timeout(12000)
    errors=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.on('request',lambda r: errors.append(r.url[:70]) if r.url.startswith('http') and
            not r.url.startswith('http://127.0.0.1:') else None)
    if width<=700:
        page.add_init_script("localStorage.setItem('pero-ui-language','en')")
    def fc(key):
        return page.locator('#fc-'+key)
    def snap(name):
        if shots:
            page.locator('#font-capture').screenshot(path=shots/('svg-'+name+'.png'))
    def check_layout():
        overflow=page.evaluate("""() => [...document.querySelectorAll(
            '#font-capture,#font-capture .fc-body,#font-capture .fc-work,#font-capture .fc-controls,#fc-stage,#fc-proof-grid'
            )].map(el=>el.scrollWidth-el.clientWidth)""")
        assert max(overflow)<=1,overflow
    def open_font(original):
        page.evaluate("""glyphs=>{
          b.pendingGlyphEdit=null;
          b.currentVariant=1;
          b.fontData.glyphs=glyphs;
        }""",original)
        page.locator('#font-capture-open').click()
        fc('svg').click()
        fc('proof-grid').locator('article').first.wait_for()
    def download(name):
        with page.expect_download(timeout=30000) as action:
            fc('export').click()
        path=work/name
        action.value.save_as(path)
        root=ET.parse(path).getroot()
        return path,[e for e in root.findall('.//{*}glyph') if 'd' in e.attrib]
    def incoming(path,n):
        fc('file').set_input_files(path)
        page.wait_for_function('n=>document.querySelectorAll("#fc-grid .fc-tile").length===Math.min(n,100)',arg=n,timeout=30000)
        total=fc('grid').locator('input:checked').count()
        if n>100:
            for offset in range(100,n,100):
                fc('next').click()
                count=min(100,n-offset)
                assert fc('grid').locator('input').count()==count
                total+=fc('grid').locator('input:checked').count()
            while fc('prev').is_enabled():
                fc('prev').click()
        return total
    def apply():
        fc('apply').click()
        page.wait_for_function("""()=>!document.querySelector('#fc-undo').hidden &&
                                      !document.querySelector('#fc-policy').disabled &&
                                      document.querySelector('#fc-policy').value==='new'""",timeout=30000)
        assert 'JSON' not in fc('status').inner_text(),fc('status').inner_text()
    def verify(expected):
        actual=page.evaluate('b.fontData.glyphs')
        for k,g in expected.items():
            assert k in actual,(k,'missing glyph')
            assert actual[k]==g,(k,actual[k].keys(),g.keys())
    def close():
        fc('close').click()
        page.locator('#font-capture').wait_for(state='detached')
    try:
        response=page.goto(url)
        if desktop and response.headers.get('x-pero-isolated-test')!='1':
            raise RuntimeError('No real projects or installed profiles may be edited in this test.')
        page.wait_for_function('window.builderAutosaveReady && window.PeroCapture')
        if desktop:
            page.locator('[data-tab="font-creator"]').click()
        page.evaluate('window.b=window.fontBuilder||window.fontStudio')
        original=sample()
        open_font(original)
        check_layout()
        assert fc('proof-grid').locator('canvas').count()==len(original)
        snap('desktop' if desktop else 'mobile' if width<700 else 'workshop')
        if width<700:
            assert fc('export').inner_text()=='Download SVG font'
            close()
            return
        path,entries=download('handwriting.svg')
        assert len(entries)==len(original)
        assert len(set(e.get('glyph-name') for e in entries))==len(original)
        assert sum(e.get('unicode')=='а' for e in entries)==3
        assert all(e.get('d','').startswith('M') for e in entries)
        assert not any(key in path.read_text('utf-8') for key in ('<script','href=','<image','<foreignObject'))
        preview=context.new_page()
        preview.goto(path.as_uri())
        preview.locator('svg > g > path').first.wait_for(state='attached')
        assert preview.locator('svg > g > path[stroke="#194d93"]').count()==24
        if shots:
            preview.locator('svg').first.screenshot(path=shots/'svg-specimen.png')
        preview.close()
        fc('svg-alts').uncheck()
        first,single=download('first.svg')
        assert len(single)==9 and all('.alt' not in e.get('glyph-name') for e in single)
        fc('svg-alts').check()
        fc('all-svg').uncheck()
        fc('chars').fill('ё&')
        page.wait_for_function('document.querySelectorAll("#fc-proof-grid canvas").length===4')
        _,subset=download('set.svg')
        assert [x.get('unicode') for x in subset]==['ё','ё','ё','&']
        fc('all-svg').check()
        page.evaluate('b.fontData.glyphs={}')
        assert incoming(path,len(original))==len(original)
        check_layout()
        snap('import')
        apply()
        verify(original)
        assert fc('grid').locator('input:checked').count()==0
        fc('undo').click()
        fc('undo').wait_for(state='hidden')
        assert page.evaluate('!b.fontData.glyphs["ё_v2"]?.strokes?.length')
        before={'ё':{'width':10,'strokes':[[[2,3],[8,8]]]},
                'ё_v2':{'width':10,'strokes':[[[2,3],[8,8]]],'_inheritsFirst':True},
                'ё_v3':{'width':8,'strokes':[[[2,3],[7,10]]]}}
        page.evaluate('g=>b.fontData.glyphs=g',before)
        fc('policy').select_option('extra')
        assert fc('grid').locator('input:checked').count()==len(original)
        fc('none').click()
        fc('grid').locator('.fc-tile').filter(has_text='ё · 2').locator('input').check()
        apply()
        verify({**before,'ё_v2':original['ё_v2']})
        fc('undo').click()
        fc('undo').wait_for(state='hidden')
        verify(before)
        fc('all').click()
        fc('policy').select_option('match')
        apply()
        verify(original)
        fc('undo').click()
        fc('undo').wait_for(state='hidden')
        verify(before)
        fc('current').click()
        assert fc('proof-grid').locator('canvas').count()==2
        close()
        # Both directions between the browser workshop and the real offline CLI.
        # Geometries are generated for this test. Use one bundled license as text.
        def glyph(i):
            return dict(width=16,strokes=[[[0,0],[4+(i%9),19],[12,0]],[[1,4]]],
                        position='medial',context=dict(before='&',after='"'),
                        leadIn=.5,lift=1,connections_enabled=True)
        large={}
        for ch,count in [('Ж',256),('A',5)]:
            large[ch]=glyph(1)
            large[ch].update(word_positions=dict(start=4,end=count,middle=1,single=0),
                             variants=[glyph(i) for i in range(4,count+1)])
            for slot in (2,3):
                large[ch+'_v'+str(slot)]=glyph(slot)
        meta={'license':'OFL-1.1','license_text':(STATIC/'ofl/caveat.txt').read_text('utf-8-sig'),
              'copyright':'Synthetic <test> & "credits"','author':'Arctic',
              'source':{'name':'Font <source> & metadata','repository':'example'}}
        page.evaluate('data=>Object.assign(b.fontData,data)',meta)
        open_font(large)
        sample_path,entries=download('family.svg')
        assert len(entries)==261
        def clear():
            page.evaluate("""keys=>{b.fontData.glyphs={};for(const k of keys) delete b.fontData[k]}""",list(meta))
        def verify_credits():
            assert page.evaluate('keys=>Object.fromEntries(keys.map(k=>[k,b.fontData[k]]))',list(meta))==meta
        clear()
        assert incoming(sample_path,261)==261
        apply()
        verify(large)
        verify_credits()
        fc('undo').click()
        fc('undo').wait_for(state='hidden')
        assert page.evaluate("!b.fontData.license_text&&!b.fontData.glyphs['Ж']?.variants")
        close()
        runtime=STATIC.parents[2]/'release-work/build-env/Scripts/python.exe'
        if not runtime.is_file():
            runtime=Path('python')
        def convert(src,dst):
            cmd=[str(runtime),'-B',str(STATIC.parent/'studio_cli.py'),str(src),'--convert-font',str(dst)]
            p=subprocess.run(cmd,capture_output=True,timeout=50)
            assert p.returncode==0,(p.returncode,p.stdout[-250:],p.stderr[-250:])
        from_svg=work/('from-edge-'+str(desktop)+'.json')
        convert(sample_path,from_svg)
        native=json.loads(from_svg.read_bytes())
        assert native['glyphs']==large
        assert all(native[k]==v for k,v in meta.items())
        from_cli=work/('from-cli-'+str(desktop)+'.svg')
        convert(from_svg,from_cli)
        open_font({'Q':glyph(1)})
        clear()
        assert incoming(from_cli,261)==261
        apply()
        verify(large)
        verify_credits()
        close()
        clear()
        print('CLI and browser SVG, 261 forms, positions, contexts, credits and undo',desktop)
        if full:
            for file in sorted((STATIC.parent/'fonts').glob('*.json')):
                data=json.loads(file.read_text('utf-8-sig'))['glyphs']
                original={k:v for k,v in data.items() if not v.get('_inheritsFirst') and any(v.get('strokes',[]))}
                open_font(data)
                path,entries=download(file.stem+'.svg')
                assert len(entries)==len(original),(file,len(entries),len(original))
                page.evaluate('b.fontData.glyphs={}')
                assert incoming(path,len(original))==len(original),file.name
                apply()
                verify(original)
                close()
                print('Exact SVG round trip',file.name,len(original))
        assert not errors,errors
    except Exception:
        print('SVG diagnostics',page.locator('#fc-status').all_text_contents(),errors)
        if page.locator('#font-capture').count():
            snap('failure')
        raise
    finally:
        context.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url')
    parser.add_argument('--source',action='store_true')
    parser.add_argument('--all-fonts',action='store_true')
    parser.add_argument('--shots',type=Path)
    args=parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            work=Path(tmp)
            url=workshop(work,args.source).as_uri()
            exercise(browser,url,work,args.shots,full=args.all_fonts)
            exercise(browser,url,work,args.shots,390,844)
            if args.url:
                exercise(browser,args.url,work,args.shots)
        finally:
            browser.close()
    print('SVG specimen, precise geometry, alternate slots, anchors and undo passed')

