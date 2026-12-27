"""Headless offline fixture, actual visualizer. No server, hardware or external network."""
from pathlib import Path
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1] / "source" / "static"


def run(browser, w, h, lang):
    p = browser.new_page(viewport={"width": w, "height": h})
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("request", lambda r: errors.append(r.url))
    p.set_default_timeout(3000)
    p.set_content(f"""<html lang="{lang}"><body class="workspace-redesign">
        <div id="tab-visualizer" class="active">
          <canvas id="sim-canvas"></canvas>
          <button id="btn-pick-print-end"></button>
          <span id="stat-draw-dist"></span><span id="stat-travel-dist"></span>
          <span id="stat-total-cmds"></span><span id="stat-est-time"></span>
        </div></body></html>""")
    for css in ['style','studio_design','studio_workspace','material_you','desktop-polish','precision_sim']:
        p.add_style_tag(path=ROOT / 'css' / (css+'.css'))
    for js in ['visualizer', 'precision_sim']:
        p.add_script_tag(path=ROOT / 'js' / (js+'.js'))
    p.evaluate("""() => {
      window.visualizer = new Visualizer('sim-canvas');
      visualizer.setSimulationData([
          [[10,10],[100,10]], [[15,14],[18,15]], [[14,22],[26,22]],
          [[70,20],[75,30]], [[22,30],[28,30]]], [],
          {print_width:100, print_height:140, print_origin_x:5, print_origin_y:20,
           precision_matrix:[1.02,0.02,-0.02,1.02]}, 'a:1');
      window.fetch = () => {throw Error('Network access unexpected')};
    }""")
    btn = p.locator('#precision-sim-open')
    assert ('Playback' if lang == 'en' else 'Симуляция') in btn.inner_text()
    btn.click()
    assert p.evaluate("document.querySelector('.ps-settings').scrollWidth <= document.querySelector('.ps-settings').clientWidth")
    p.locator('#ps-speed').select_option('1')
    p.locator('#ps-play').click()
    p.wait_for_function("document.querySelector('#ps-seek').valueAsNumber>0")
    p.locator('#ps-play').click()
    p.locator('#ps-seek').press("End")
    assert p.locator('#ps-progress').inner_text() == '100%'
    def drag(x,y,a,b):
        bounds = p.locator('#ps-sheet').bounding_box()
        def move(u,v):
            p.mouse.move(bounds['x'] + u*bounds['width']/100, bounds['y'] + v*bounds['height']/140)
        move(x,y)
        p.mouse.down()
        move(a,b)
        p.mouse.up()
    drag(40,56,10,25)
    assert p.locator('#ps-groups option').all_text_contents()[0].endswith('2 - 3')
    assert p.locator('#ps-groups option').count() == 2
    assert p.locator('#ps-all').is_checked()
    p.locator('#ps-apply').click()
    assert p.evaluate('visualizer.subset.indices')==[1,2,4]
    assert p.evaluate('visualizer.subset.mask[3]')==0
    btn.click()
    p.locator('#ps-groups').select_option('1')
    p.locator('#ps-apply').click()
    assert p.evaluate('[visualizer.startStrokeIndex,visualizer.endStrokeIndex]') == [4,4]
    assert p.evaluate('visualizer.subset') is None
    btn.click()
    assert p.locator('#ps-groups').input_value() == '1'
    drag(10,25,40,45)
    p.locator('#ps-apply').click()
    assert p.evaluate('[visualizer.startStrokeIndex,visualizer.endStrokeIndex]') == [1,2]
    btn.click()
    drag(70,80,90,90)
    assert p.locator('#ps-apply').is_disabled()
    drag(10,25,40,45)
    p.evaluate('visualizer.strokes = visualizer.strokes.slice()')
    p.locator('#ps-apply').click()
    assert p.locator('#ps-apply').is_disabled()
    p.keyboard.press('Escape')
    p.wait_for_selector('#precision-sim',state='detached')
    p.evaluate('visualizer.isStreaming=true; visualizer.updateRestartLabel()')
    assert btn.is_disabled()
    assert not errors, errors
    p.close()
    print(w,h,lang,"passed")


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            run(browser, 1380, 800, "ru")
            run(browser, 410, 750, "en")
        finally:
            browser.close()
