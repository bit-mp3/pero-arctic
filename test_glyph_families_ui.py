"""Real pointer and keyboard checks for the desktop and offline glyph editors."""
import argparse
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect
from test_font_capture_ui import workshop


def exercise(browser, url, narrow, images):
    desktop=url.startswith('http://127.0.0.1:')
    assert desktop or url.startswith('file:'), 'Use only an isolated local workshop'
    locale='en-US' if narrow else 'ru-RU'
    context=browser.new_context(viewport=dict(width=1366,height=860),offline=not desktop,locale=locale)
    page=context.new_page()
    errors=[]
    page.set_default_timeout(10000)
    page.on('pageerror',lambda ex:errors.append(str(ex)))
    def route(r):
        addr=r.request.url
        if addr.startswith('http') and (not addr.startswith(url) or
                any(k in addr for k in ('/api/command','/api/jog','/api/pen/','/api/connect','/api/zero','start-print'))):
            errors.append(addr)
            r.abort()
        else:
            r.continue_()
    context.route('**/*',route)
    if narrow:
        page.add_init_script("localStorage.setItem('pero-ui-language','en')")
    def ink(name):
        return page.locator('#ink-'+name)
    dialog=ink('positions')
    output=('desktop' if desktop else 'offline')+('-narrow' if narrow else '-wide')
    def snap(tag):
        if images and dialog.is_visible():
            images.mkdir(parents=True,exist_ok=True)
            dialog.screenshot(path=images/('forms-'+output+'-'+tag+'.png'))
    def check_layout():
        overflow=dialog.evaluate('''d => [d,...d.querySelectorAll('.ink-form-bar,.ink-roles,.ink-context-grid,.ink-thumbs,footer')]
          .filter(x=>x.scrollWidth>x.clientWidth+1).map(x=>[x.className,x.scrollWidth,x.clientWidth])''')
        assert not overflow,overflow
        missing=dialog.evaluate('''d => Array.from(d.querySelectorAll('button,input,select'))
            .filter(x=>!x.textContent.trim()&&!x.labels?.length&&!x.getAttribute('aria-label'))
            .map(x=>x.id)''')
        assert not missing,missing
    def open_positions():
        ink('positions-open').click()
        expect(dialog).to_be_visible()
        expect(ink('forms-jump')).to_be_focused()
        check_layout()
    def apply():
        ink('positions-apply').click()
        expect(dialog).to_be_hidden()
    def state(ch):
        return page.evaluate('ch=>ArcticGlyphs.entries(b.fontData.glyphs,ch)',ch)
    def draw(n):
        canvas=page.locator('#glyph-canvas')
        canvas.scroll_into_view_if_needed()
        box=canvas.bounding_box()
        if not box or min(box['width'],box['height'])<90:
            if images:
                page.screenshot(path=images/('forms-'+output+'-missing-canvas.png'))
            raise AssertionError(('Cannot draw in the glyph canvas',box))
        pos=lambda x,y:(box['x']+box['width']*x,box['y']+box['height']*y)
        page.mouse.move(*pos(.44,.55))
        page.mouse.down()
        page.mouse.move(*pos(.50,.33 if n==4 else .43),steps=8)
        page.mouse.move(*pos(.56,.55),steps=8)
        page.mouse.up()
        page.wait_for_function('n=>b.currentVariant===n && b.getCurrentGlyph().strokes.some(s=>s.length>1)',arg=n)
    try:
        res=page.goto(url)
        if desktop and res.headers.get('x-pero-isolated-test')!='1':
            raise RuntimeError('Test server missing isolation marker')
        page.wait_for_function('window.builderAutosaveReady && window.ArcticGlyphs')
        if desktop:
            page.locator('[data-tab="font-creator"]').click()
        if narrow:
            page.set_viewport_size(dict(width=395,height=812))
        page.evaluate("""() => {
          window.b=window.fontBuilder||window.fontStudio;
          b.currentVariant=1;
          b.pendingGlyphEdit=null;
          b.fontData.glyphs={};
          for(const ch of ['Ж','A']) for(let i=1;i<=3;i++)
            b.fontData.glyphs[ArcticGlyphs.key(ch,i)]={width:12,strokes:[[[0,0],[4+i,18],[10,0]]]};
          b.selectChar('Ж',1);
        }""")
        for ch,other in [('Ж','A'),('A','Ж')]:
            page.evaluate("ch=>b.selectChar(ch,1)",ch)
            original=state(ch)
            for slot in (4,5):
                open_positions()
                ink('forms-add').click()
                expect(dialog).to_be_hidden()
                assert page.evaluate('b.currentVariant')==slot
                assert not state(ch)[slot-1]['strokes']
                draw(slot)
            forms=state(ch)
            assert len(forms)==5 and forms[3]['strokes']!=forms[4]['strokes']
            assert all(old['strokes']==new['strokes'] for old,new in zip(original,forms))
            assert all('variants' not in f for f in forms[1:])
            open_positions()
            expect(ink('forms-jump')).to_have_value('5')
            ink('forms-prev').click()
            expect(ink('forms-jump')).to_have_value('2')
            ink('forms-next').click()
            expect(ink('forms-jump')).to_have_value('5')
            ink('forms-jump').select_option('4')
            dialog.locator('.ink-conditions summary').click()
            ink('context-position').select_option('initial')
            ink('context-after').fill(other)
            ink('forms-jump').select_option('5')
            ink('context-position').select_option('final')
            ink('context-before').fill(ch)
            ink('role-start').select_option('4')
            ink('role-end').select_option('5')
            check_layout()
            if ch=='Ж':
                snap('positions')
            apply()
            edited=state(ch)
            assert edited[0]['word_positions']['start']==4
            assert edited[0]['word_positions']['end']==5
            assert edited[3]['context']['after']==other and edited[3]['position']=='initial'
            assert edited[4]['context']['before']==ch and edited[4]['position']=='final'
            page.evaluate('([a,b2])=>{b.selectChar(b2);b.selectChar(a,1);}',[ch,other])
            open_positions()
            ink('forms-jump').select_option('4')
            expect(ink('role-end')).to_have_value('5')
            expect(ink('role-start')).to_have_value('4')
            apply()
            assert page.evaluate('b.currentVariant')==4
            assert state(ch)==edited
            assert page.evaluate("""ch=>{const gs=b.fontData.glyphs;
              return ArcticGlyphs.candidates(gs,ch,'end','x','')[0]===ArcticGlyphs.lookup(gs,ch,5)
                &&ArcticGlyphs.candidates(gs,ch,'start','','x')[0]===ArcticGlyphs.lookup(gs,ch,4)}""",ch)
        assert not errors,errors[:3]
        print('OK',output,'Cyrillic and Latin, pointer draw 4 + 5, context, explicit slots, navigation')
    except Exception:
        snap('error')
        print('Diagnostics',output,errors[:3],page.evaluate("""()=>[window.b?.currentChar,window.b?.currentVariant,
          document.querySelector('#ink-forms-jump')?.value]"""))
        raise
    finally:
        context.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--url')
    parser.add_argument('--source',action='store_true')
    parser.add_argument('--images',type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as work,sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            sites=[workshop(Path(work),args.source).as_uri()]
            if args.url:
                assert urlsplit(args.url).hostname=='127.0.0.1'
                sites.append(args.url)
            for site in sites:
                for narrow in (False,True):
                    exercise(browser,site,narrow,args.images)
        finally:
            browser.close()
