"""Offline handwriting import tests using real files, PDF sheets and browser rasterization."""
import argparse
import base64
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zlib

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'source/static'


def workshop(directory, source=False):
    """Run against the shared page or a fresh in-memory build for development."""
    text = (STATIC / 'handwriting_studio.html').read_text('utf-8')
    script = (STATIC / 'js/font_capture.js').read_text('utf-8').strip()
    style = (STATIC / 'css/font_capture.css').read_text('utf-8').strip()
    if source:
        from tools.sync_workshop import sync
        text=sync(text)
    assert script in text and style in text, 'Rebuild handwriting_studio.html with tools/sync_workshop.py'
    path = directory / 'capture.html'
    path.write_text(text, 'utf-8')
    return path


def woff(ttf):
    """Pack the bundled test font in a real WOFF container with compressed cmap."""
    flavor, count = struct.unpack_from('>IH', ttf)
    out = bytearray(44 + 20*count)
    size_sfnt = 12 + count*16
    for i in range(count):
        tag, checksum, start, size = struct.unpack_from('>4sIII', ttf, 12 + 16*i)
        raw = ttf[start:start+size]
        data = min(raw, zlib.compress(raw), key=len)
        struct.pack_into('>4sIIII', out, 44 + 20*i, tag, len(out), len(data), size, checksum)
        out.extend(data)
        out.extend(bytes((-len(data)) % 4))
        size_sfnt += size + (-size) % 4
    struct.pack_into('>4sIIHHIHHIIIII', out, 0, b'wOFF', flavor, len(out), count, 0,
                     size_sfnt, 1, 0, 0, 0, 0, 0, 0)
    return bytes(out)


def image_file(page, body, args=None):
    raw = page.evaluate(body, args)
    return {'name':'photo.jpeg', 'mimeType':'image/jpeg', 'buffer':base64.b64decode(raw.split(',')[1])}


# Generate a filled page in the browser, then rotate it and project onto a
# trapezoid under uneven lighting. This is separate from Arctic's geometry.
SHEET_PHOTO = """async ([base64, fill, rotate, damage]) => {
    const source = new Image();
    source.src = base64 || document.querySelector('#fc-canvas').toDataURL();
    await source.decode();
    const sheet = document.createElement('canvas');
    const w=sheet.width=source.width, h=sheet.height=source.height;
    const ctx = sheet.getContext('2d');
    ctx.drawImage(source,0,0);
    ctx.scale(w/210,h/297);
    ctx.strokeStyle='#153662';
    ctx.lineWidth=.68; ctx.lineJoin='round'; ctx.lineCap='round';
    if (fill) {
        ctx.beginPath();
        ctx.moveTo(16,72);ctx.lineTo(21,62);ctx.lineTo(26,72);
        ctx.moveTo(18,68);ctx.lineTo(24,68);
        ctx.moveTo(40,66);ctx.quadraticCurveTo(39,73,47,70);ctx.lineTo(47,66);
        ctx.lineTo(47,73);ctx.quadraticCurveTo(47,76,41,75);
        ctx.moveTo(67,66);ctx.lineTo(67,72);
        ctx.moveTo(67,62);ctx.lineTo(67.4,62.2);
        ctx.moveTo(186,267);ctx.lineTo(190,270);
        ctx.stroke();
    }
    if (damage) {ctx.fillStyle='#fff';ctx.fillRect(18,20,20,16);}
    if (!rotate) return sheet.toDataURL('image/jpeg',.91);
    const dst = document.createElement('canvas');
    dst.width=1560;dst.height=1100;
    const dc=dst.getContext('2d');
    dc.fillStyle='#ddd'; dc.fillRect(0,0,1560,1100);
    dc.translate(1530,0);dc.rotate(Math.PI/2);
    for(let i=0;i<1440;i++){
        const v=i/1440, width=800+v*150;
        dc.drawImage(sheet,0,Math.floor(h*v*950/width),w,1,112-v*54,i,width,1);
    }
    const shade=dc.createLinearGradient(0,0,900,1440);
    shade.addColorStop(0,'rgba(0,0,0,.02)');shade.addColorStop(1,'rgba(0,0,0,.30)');
    dc.fillStyle=shade;dc.fillRect(0,0,1100,1500);
    return dst.toDataURL('image/jpeg',.87);
}"""

CROP_PHOTO = """() => {
    const c=document.createElement('canvas');c.width=640;c.height=340;
    const ctx=c.getContext('2d');
    ctx.fillStyle='white';ctx.fillRect(0,0,c.width,c.height);
    ctx.strokeStyle='#bbdbe5';ctx.lineWidth=1.5;
    for(let y=20;y<340;y+=25){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(640,y);ctx.stroke();}
    ctx.strokeStyle='#193b73';ctx.lineWidth=8;
    ctx.beginPath();ctx.moveTo(180,240);ctx.lineTo(180,88);ctx.lineTo(280,240);ctx.lineTo(280,88);
    ctx.moveTo(440,240);ctx.lineTo(475,180);ctx.lineTo(510,240);ctx.stroke();
    return c.toDataURL('image/jpeg',.9);
}"""


def run(browser, path, work, shots, width=1366, height=768, language='ru', otf=None):
    context = browser.new_context(viewport={'width':width, 'height':height}, locale=language, offline=True)
    errors = []
    page = context.new_page()
    page.set_default_timeout(6000)
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('request', lambda r: errors.append('network') if r.url.startswith('http') else None)
    if language=='en':
        page.add_init_script("localStorage.setItem('pero-ui-language','en')")
    page.goto(path.as_uri())
    page.wait_for_function('window.fontStudio && window.builderAutosaveReady && window.PeroCapture')
    def at(id_):
        return page.locator('#fc-'+id_)
    def wait_cards(n):
        page.wait_for_function("n=>document.querySelectorAll('#fc-grid .fc-tile').length===n",arg=n)
    def importable():
        return page.locator('#fc-grid input:checked').count()
    def photo(payload):
        at('file').set_input_files(payload)
    def shot(name):
        if shots:
            page.locator('#font-capture').screenshot(path=shots/('capture-'+name+'.png'))
    def check_layout():
        sizes=page.evaluate("""() => [...document.querySelectorAll('#font-capture,#font-capture .fc-body,#font-capture .fc-work,#font-capture .fc-controls,#fc-stage')].map(el=>el.scrollWidth-el.clientWidth)""")
        assert max(sizes)<=1, sizes
    try:
        page.locator('#font-capture-open').click()
        at('pdf').wait_for()
        assert 'A4' in at('sheet').inner_text()
        assert at('chars').input_value()==page.evaluate('fontStudio.categories[fontStudio.currentCategory]')
        assert at('canvas').evaluate('c=>c.width===1680 && c.height===2376')
        check_layout()
        shot('sheet' if width>800 else 'mobile')
        if width<=800:
            at('crop').click()
            photo(image_file(page, CROP_PHOTO))
            wait_cards(1)
            check_layout()
            at('crop-tools').locator('summary').click()
            for field,value in [('x','22'),('y','11'),('w','25'),('h','76')]:
                at('box-'+field).fill(value)
                at('box-'+field).press('Tab')
            page.wait_for_function("!document.getElementById('fc-apply').disabled")
            assert importable()==1
            shot('crop-mobile')
            page.keyboard.press('Escape')
            page.locator('#font-capture').wait_for(state='detached')
            assert not errors, errors
            return
        at('set').select_option('alphabet')
        assert len(at('chars').input_value())>=50
        letters='Aуi'+''.join(chr(0x410+i) for i in range(64))+'1234567890βΩ陸⚡𝄞!'
        letters=''.join(dict.fromkeys(letters))
        assert len(letters)>80
        at('chars').fill(letters)
        at('next').wait_for()
        at('next').click()
        assert at('page').inner_text()=='2 / 2'
        at('prev').click()
        with page.expect_download(timeout=30000) as downloaded:
            at('pdf').click()
        pdf=work/'sheet.pdf'
        downloaded.value.save_as(pdf)
        raw=pdf.read_bytes()
        assert raw.startswith(b'%PDF') and raw.count(b'/Type /Page ')==2
        raster=None
        if shutil.which('pdftoppm'):
            subprocess.run(['pdftoppm','-f','1','-singlefile','-scale-to','2050','-png',str(pdf),str(work/'rendered')],check=True)
            raster='data:image/png;base64,'+base64.b64encode((work/'rendered.png').read_bytes()).decode()
        source=image_file(page,SHEET_PHOTO,[raster,True,True,False])
        empty=image_file(page,SHEET_PHOTO,[raster,False,False,False])
        damaged=image_file(page,SHEET_PHOTO,[raster,False,False,True])
        photo(empty)
        wait_cards(80)
        assert not importable(), page.locator('#fc-grid .fc-tile:has(:checked) strong').all_text_contents()
        at('reset').click()
        photo(damaged)
        at('manual').wait_for()
        assert at('apply').is_disabled()
        at('reset').click()
        at('set').select_option('digits')
        photo(source)
        wait_cards(80)
        assert ''.join(page.locator('#fc-grid strong').all_text_contents())==letters[:80]
        assert importable()==4, page.locator('#fc-grid .fc-tile:has(:checked) strong').all_text_contents()
        check_layout()
        shot('sheet-preview')
        at('none').click()
        assert at('apply').is_disabled()
        at('all').click()
        at('original').check()
        at('original').uncheck()
        at('apply').click()
        at('undo').wait_for()
        glyphs=page.evaluate('fontStudio.fontData.glyphs')
        a=glyphs['A']
        assert 1<=len(a['strokes'])<=4 and len(glyphs['i']['strokes'])>=2, glyphs['i']
        y=[p[1] for line in a['strokes'] for p in line]
        assert -2<min(y)<2 and 17<max(y)<22, y
        assert importable()==0
        at('policy').select_option('extra')
        assert importable()==4
        at('apply').click()
        page.wait_for_function("window.fontStudio.fontData.glyphs.A_v2?.strokes?.length")
        at('undo').click()
        page.wait_for_function("!window.fontStudio.fontData.glyphs.A_v2")
        assert page.evaluate('fontStudio.fontData.glyphs.A')==a
        at('crop').click()
        at('char').fill('N')
        photo(image_file(page,CROP_PHOTO))
        wait_cards(1)
        box=at('canvas').bounding_box()
        def move(x,y):
            page.mouse.move(box['x']+box['width']*x/640,box['y']+box['height']*y/340)
        move(155,55)
        page.mouse.down()
        move(300,290)
        page.mouse.up()
        page.wait_for_function('!document.querySelector("#fc-apply").disabled')
        shot('crop')
        at('apply').click()
        page.wait_for_function("window.fontStudio.fontData.glyphs.N?.strokes?.length")
        letter=page.evaluate('fontStudio.fontData.glyphs.N')
        assert 11<letter['width']<18, letter['width']
        at('font').click()
        at('chars').fill('ARБi𝄞')
        font=(STATIC/'fonts/GolosText-Variable.ttf').read_bytes()
        for filename,content in [('test.ttf',font),('test.woff',woff(font))]:
            photo({'name':filename, 'mimeType':'application/octet-stream','buffer':content})
            wait_cards(5)
            page.wait_for_function("!document.querySelector('#fc-apply').disabled")
            # A and i were imported above. The music clef is absent from Golos.
            assert importable()==2, at('status').inner_text()
            assert page.locator('#fc-grid .fc-tile').last.locator('input').is_disabled()
            shot('font')
        at('set').select_option('alphabet')
        wait_cards(66)
        assert importable()>=60
        shot('alphabet')
        if otf:
            at('chars').fill('AB')
            photo(otf)
            wait_cards(2)
            assert importable()==1
        at('svg').click()
        assert page.evaluate("[...document.fonts].every(f=>!f.family.startsWith('ArcticCapture'))")
        with page.expect_download() as downloaded:
            at('export').click()
        vector=work/'font.svg'
        downloaded.value.save_as(vector)
        photo(vector)
        wait_cards(5)
        assert importable()==0
        at('policy').select_option('replace')
        assert importable()==5
        at('apply').click()
        page.wait_for_function("document.querySelector('#fc-policy').value==='new'")
        assert page.evaluate('fontStudio.fontData.glyphs.A')==a
        sample='''<svg xmlns="http://www.w3.org/2000/svg"><defs><font horiz-adv-x="550">
          <font-face units-per-em="1000" cap-height="700"/>
          <glyph unicode="B" d="M20 0 v700 h200 c300 0 300 -350 0 -350 s300 -350 0 -350 Z"/>
          <glyph unicode="D" d="M50 0 V700 Q400 700 400 350 T50 0 m0 12 a5 10 90 1 1 15 0"/>
          <glyph unicode="F" d="M0 0 L1 10 url(bad)"/>
          </font></defs></svg>'''
        def svg(text):
            photo({'name':'test.svg','mimeType':'image/svg+xml','buffer':text.encode()})
        svg(sample)
        wait_cards(3)
        assert importable()==2
        at('all-svg').uncheck()
        at('chars').fill('D')
        wait_cards(1)
        assert importable()==1
        svg(sample.replace('<defs>', '<script>window.captured=true</script><defs>'))
        wait_cards(0)
        assert not page.evaluate('window.captured') and at('apply').is_disabled()
        at('close').click()
        page.locator('#font-capture').wait_for(state='detached')
        page.reload()
        page.wait_for_function("window.builderAutosaveReady && window.fontStudio.fontData.glyphs.N?.strokes?.length")
        assert page.evaluate('fontStudio.fontData.glyphs.A')==a
        assert not errors,errors
    except Exception:
        print('Capture diagnostics:',page.locator('#fc-status').all_text_contents(),errors)
        shot('failure')
        raise
    finally:
        context.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--shots', type=Path)
    parser.add_argument('--otf', type=Path)
    parser.add_argument('--source', action='store_true')
    args=parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            work=Path(tmp)
            file=workshop(work,args.source)
            run(browser,file,work,args.shots,otf=args.otf)
            run(browser,file,work,args.shots,390,844,'en')
        finally:
            browser.close()
    print('Offline handwriting capture, A4 PDF, photo crop, type conversion and SVG passed')

