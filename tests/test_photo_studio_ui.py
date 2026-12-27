"""UI regression for photo rendering. Requires the isolated Arctic test server."""
import argparse
import base64
from pathlib import Path


def sample(page):
    # A deterministic test chart with light and dark regions, flat shapes and soft shading.
    data = page.evaluate("""() => {
      const c = document.createElement('canvas');
      c.width = 675; c.height = 470;
      const p = c.getContext('2d'), sky = p.createLinearGradient(0,0,0,470);
      sky.addColorStop(0,'#777'); sky.addColorStop(.51,'#fff'); sky.addColorStop(1,'#bbb');
      p.fillStyle = sky; p.fillRect(0,0,c.width,c.height);
      p.beginPath(); p.arc(433,142,76,0,2*Math.PI); p.fillStyle = '#fff'; p.fill();
      function mountain(color,pts) {
       p.beginPath(); p.moveTo(0,470);
       for(const [x,y] of pts) p.lineTo(x,y);
       p.lineTo(675,470); p.closePath(); p.fillStyle=color; p.fill();
      }
      mountain('#aaa',[[0,156],[178,208],[276,134],[345,177],[395,132],[502,221],[615,103],[675,140]]);
      mountain('#777',[[0,92],[110,177],[148,115],[270,242],[330,180],[450,266],[525,237],[675,183]]);
      mountain('#464646',[[0,262],[88,237],[167,304],[218,277],[362,350],[562,240],[675,259]]);
      p.fillStyle='#ccc';p.fillRect(0,353,675,117);
      for (let i=0;i<42;i++){
       p.fillStyle=i%2?'#aaa':'#fff'; p.fillRect((i*71)%675,354+i*2.7,30+(i*19)%120,2);
      }
      for(let i=0;i<18;i++){
        const x=i*38, h=30+((i*73)%80), y=369+15*Math.cos(i*.9);
        if (x>168 && x<478)continue;
        p.fillStyle='#1a1a1a'; p.fillRect(x-2,y-h,4,h);
        for(let j=1;j<=4;j++){
          const bottom=y-h+j*h/4.2;
          p.beginPath();p.moveTo(x,bottom-h*.45);
          p.lineTo(x-j*6,bottom);p.lineTo(x+j*6,bottom);p.closePath();p.fill();
        }
      }
      return c.toDataURL('image/png').split(',')[1];
    }""")
    return dict(name='Mountains.png', mimeType='image/png', buffer=base64.b64decode(data))


def run(root, images):
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport=dict(width=1480,height=930),locale='ru-RU')
            page.route('**/api/project/autosave*', lambda r: r.fulfill(json={'success':False})
                       if r.request.method=='GET' else r.continue_())
            page.set_default_timeout(10000)
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            response = page.goto(root)
            if response.headers.get('x-pero-isolated-test') != '1':
                raise RuntimeError('Requires the isolated test server with hardware disabled')
            page.wait_for_function('window.app?.editor && window.documentToolsReady && window.PhotoStudio')
            page.locator('#interface-language').select_option('ru')
            page.locator('#ast-open').click()
            page.locator('#ast-photo').click()
            d = page.locator('#photo-studio')
            def render():
                expect(d.locator('#photo-apply')).to_be_enabled()
                expect(d.locator('.ph-frame img').first).to_be_visible()
                expect(d.locator('.tools-error')).to_be_hidden()
            def dimensions():
                return d.evaluate("""diag => {
                    const b = diag.querySelector('.tools-body');
                    return [diag.offsetWidth, b.scrollWidth, b.clientWidth,
                      [...diag.querySelectorAll('input, select, button')].filter(e =>
                       !(e.labels?.length || e.ariaLabel || e.textContent.trim())).length];
                }""")
            def capture(name):
                if images:
                    d.screenshot(path=str(images / (name + '.png')))
            file = sample(page)
            d.locator('input[type=file]').set_input_files(file)
            render()
            expect(d.locator('.ph-kind')).to_have_text('Фотография')
            for style in ('tone', 'lines', 'wave', 'details', 'portrait'):
                d.locator('[data-style="'+style+'"]').click()
                render()
            d.locator('input[type=text]').fill('Горное озеро')
            render()
            wide = dimensions()
            assert wide[1] == wide[2] and wide[-1] == 0, wide
            capture('photo-studio-desktop')
            page.set_viewport_size(dict(width=390, height=844))
            narrow = dimensions()
            assert narrow[0] <= 390 and narrow[1] == narrow[2] and narrow[-1] == 0, narrow
            capture('photo-studio-narrow')
            page.set_viewport_size(dict(width=1480,height=930))
            d.locator('select').nth(1).select_option('cover')
            render()
            expect(d.locator('.ph-crop')).to_be_visible()
            d.locator('.ph-crop input').first.fill('84')
            render()
            d.locator('#photo-apply').click()
            page.wait_for_function("window.app.editor.images.length===1 && window.app.editor._imageStrokeRange?.[1]>0")
            state = page.evaluate("""() => {
              const ed=window.app.editor, img=ed.images[0];
              return [img.x,img.width,img.height,img.mode,img.photo_caption,ed.exportProjectState().images[0].photo_caption,
               ed.buildCompilePayload().images[0].photo_caption,!!img.original_base64,ed.pageHeight,ed.pageWidth,img.y];
            }""")
            assert state[3] == 'photo_portrait' and state[4] == state[5] == state[6], state
            assert state[7] and state[0]+state[1] <= state[9] and state[10]+state[2]+state[4]['height_mm'] <= state[8], state
            page.locator('#interface-language').select_option('en')
            page.locator('#ast-open').click()
            page.locator('#ast-photo').click()
            render()
            expect(d).to_have_attribute('aria-label','Photos and drawings')
            expect(d.locator('input[type=text]')).to_have_value('Горное озеро')
            d.locator('select').nth(1).select_option('stretch')
            d.locator('[data-style=lines]').click()
            render()
            capture('photo-studio-english')
            d.locator('#photo-apply').click()
            page.wait_for_function("window.app.editor.images.length===1 && window.app.editor.images[0].mode==='photo_lines'")
            page.evaluate("Object.assign(window.app.editor.images[0],{hatch_spacing:.9,hatch_angle:18,contrast:1.75})")
            page.locator('#ast-open').click()
            page.locator('#ast-photo').click()
            render()
            expect(d.locator('#ph-original-style')).to_have_attribute('aria-pressed','true')
            d.locator('input[type=text]').fill('Lake')
            render()
            d.locator('#photo-apply').click()
            page.wait_for_function("window.app.editor.images[0].photo_caption.text==='Lake'")
            assert page.evaluate("""() => {
                const {hatch_angle,hatch_spacing,contrast} = window.app.editor.images[0];
                return [hatch_angle,hatch_spacing,contrast];
            }""") == [18,.9,1.75]
            assert not errors, errors[:5]
            print('PASS: auto style, presets, fit, crop, stretch, caption, image update, source backup, RU/EN')
            print('Layout and unlabelled controls:', wide, narrow)
        finally:
            browser.close()


if __name__ == '__main__':
    args = argparse.ArgumentParser()
    args.add_argument('--url', default='http://127.0.0.1:8896/')
    args.add_argument('--screens', type=Path)
    opt = args.parse_args()
    run(opt.url, opt.screens)
