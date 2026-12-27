"""Check that layout commands remain reachable when the window narrows."""
import asyncio
from pathlib import Path
import sys
import tempfile

from aiohttp import web
from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from desktop_launcher import load_backend


VIEWPORTS = [
    (width, height, touch, theme)
    for width, height, touch in [
        (1440, 900, False), (1366, 768, False), (1024, 768, False),
        (1024, 600, False), (850, 540, False),
        (600, 720, True), (390, 700, True),
    ]
    for theme in ("classic", "material")
]

MEASURE = """() => {
  const panel = document.getElementById('ribbon-panel-layout');
  const rect = panel.getBoundingClientRect();
  const controls = [...panel.querySelectorAll('input,select,button')]
    .filter(el => el.checkVisibility());
  const right = rect.left + panel.clientWidth + 1;
  const bottom = rect.top + panel.clientHeight + 1;
  return {width: panel.clientWidth, height: panel.clientHeight,
    scrollWidth: panel.scrollWidth, scrollHeight: panel.scrollHeight,
    wrap: getComputedStyle(panel).flexWrap,
    clippedX: controls.filter(el => el.getBoundingClientRect().right > right).length,
    clippedY: controls.filter(el => el.getBoundingClientRect().bottom > bottom).length};
}"""


async def test_viewport(browser, width, height, touch, theme, locale):
    page = await browser.new_page(viewport={"width": width, "height": height}, has_touch=touch, locale=locale)
    try:
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        await page.goto("http://127.0.0.1:8895/")
        await page.wait_for_function("window.gridSettingsReady && window.startPointReady && window.workTemplatesReady")
        await page.evaluate("theme => window.setStudioColors(null, null, theme)", theme)
        assert await page.locator("#material-you-theme").evaluate("el => el.disabled") == (theme == "classic")
        await page.wait_for_selector("#print-origin-slot #start-point-mode", state="attached")
        check_space = height == 768 and width in (1024, 1366)
        if check_space:
            await page.wait_for_function("window.splitWriterReady")
            await page.locator("#document-view-mode").select_option("split")
            frame = page.locator("#split-writer-frame")
            await frame.wait_for(state="visible", timeout=7000)
            home_height = (await frame.bounding_box())["height"]
        await page.locator("#ribbon-tab-layout").click()
        if check_space:
            layout_height = (await frame.bounding_box())["height"]
            print("Writer height", home_height, layout_height, flush=True)
            assert home_height - layout_height <= 48
        dimensions = await page.evaluate(MEASURE)
        print(width, height, theme, locale, dimensions, flush=True)
        if "--probe" in sys.argv:
            print(await page.locator("#ribbon-panel-layout").evaluate("""panel => {
              const rect = panel.getBoundingClientRect();
              return [...panel.children].filter(e => e.checkVisibility()).map(e => {
                const r = e.getBoundingClientRect();
                return (e.dataset.section || e.id || e.className) + ':' +
                  [r.x-rect.x, r.y-rect.y, r.width, r.height].map(Math.round).join(',');
              });
            }"""))
            return
        assert await page.locator("#paper-stride").evaluate("""e => {
          if (!e.checkVisibility()) return true;
          const s=e.getBoundingClientRect(), l=document.getElementById('write-on-lines').getBoundingClientRect();
          const b=document.getElementById('open-page-settings').getBoundingClientRect();
          return s.bottom <= b.top + 1 && l.right <= s.left + 1;
        }""")
        assert not dimensions["clippedX"], dimensions
        assert dimensions["scrollWidth"] <= dimensions["width"] + 1, dimensions
        assert dimensions["wrap"] == "wrap", dimensions
        if width >= 600:
            assert not dimensions["clippedY"], dimensions
        await page.locator("#guide-open-count").click()
        await page.locator("#grid-guide-dialog").wait_for(state="visible")
        await page.locator("#guide-close").click()
        await page.locator("#grid-guide-dialog").wait_for(state="hidden")
        await page.locator("#paper-margin-left").fill("12")
        await page.locator("#paper-margin-left").press("Tab")
        await page.wait_for_function("editor.marginLeft === 12")
        await page.locator("#compact-lines-button").scroll_into_view_if_needed()
        assert await page.locator("#compact-lines-button").is_visible()
        # Verify hit testing after scrolling without running any machine commands.
        assert await page.locator("#toolbar-remove-bottom-margin").is_hidden()
        for control in ("#compact-lines-button", "#remove-blank-lines", "#open-page-settings",
                        "#paper-profiles-open", "#work-templates-open", "#write-on-lines", "#paper-stride", "#paper-pitch"):
            await page.locator(control).click(trial=True, timeout=3000)
        if check_space:
            await page.locator('.nav-tab[data-tab="visualizer"]').click()
            await page.locator("#print-pen-details > summary").click()
            for control in ("#start-point-mode", "#zero-on-baseline", "#set-start-point"):
                await page.locator("#print-origin-slot " + control).click(trial=True, timeout=3000)
        assert not errors, errors
    finally:
        if not page.is_closed():
            await page.evaluate("""() => {
              const socket = window.app?.ws;
              if (!socket || socket.readyState === WebSocket.CLOSED) return;
              return new Promise(resolve => {
                socket.onclose = resolve;
                socket.close();
                setTimeout(resolve, 1000);
              });
            }""")
            await page.close()


async def check_ruling(browser):
    page = await browser.new_page(viewport={"width":1024,"height":768}, locale="ru-RU")
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        await page.goto("http://127.0.0.1:8895/")
        await page.wait_for_function("!!(window.writeOnLinesReady && editor.syncPaperRibbon)")
        pick = page.locator
        await pick("#ribbon-tab-layout").click()
        await pick("[data-grid=squared]").click()
        await pick("#guide-dialog-cell").fill("5")
        await pick("#guide-row-stride").select_option("1")
        await pick("#guide-apply").click()
        await page.wait_for_function("editor.gridType==='squared' && editor.gridSettings.writeOnLines")
        original = await page.evaluate("editor.gridSettings.manualSpacing")
        assert await pick("#paper-pitch").input_value() == "5"
        assert await pick("#toolbar-line-spacing").is_disabled()
        assert await pick("#paper-stride").input_value() == "1"
        await pick("#paper-stride").select_option("2")
        assert await page.evaluate("editor.buildCompilePayload().realism._guide_step") == 10
        await pick("#paper-pitch").fill("5.5")
        await pick("#paper-pitch").press("Enter")
        assert await page.evaluate("editor.buildCompilePayload().realism._guide_step") == 11
        if "--shots" in sys.argv:
            folder = Path("../release-work/ruling-stage")
            folder.mkdir(exist_ok=True,parents=True)
            await page.screenshot(path=str(folder / "grid.png"))
            await page.set_viewport_size({"width":1280,"height":768})
            if await pick("#split-settings").is_visible() and not await pick("#sidebar-category-hand").is_visible():
                await pick("#split-settings").click()
            await page.locator("#ribbon-panel-layout").screenshot(path=str(folder/"grid-inspector.png"))
        await pick("[data-grid=lined]").click()
        assert await pick("#paper-stride").input_value() == "1"
        await pick("#paper-pitch").fill("7")
        await pick("#paper-pitch").press("Tab")
        assert await page.evaluate("editor.buildCompilePayload().realism._guide_step") == 7
        await pick("#paper-stride").select_option("2")
        assert await page.evaluate("editor.buildCompilePayload().realism._guide_step") == 14
        assert await page.evaluate("editor.gridSettings.rowStride===2 && editor.gridSettings.lineStride===2")
        # A numbered paper line uses the physical pitch. The doubled spacing
        # begins only after placing the first baseline.
        await page.wait_for_function("!!window.startPointReady")
        result = await page.evaluate(r"""async () => {
          const ed=editor, saved=ed.exportProjectState(), p=structuredClone(saved);
          Object.assign(p,{text:'A\nB\nC',fontId:'font_01',fontSize:4,marginTop:2,
              pagePreset:'A4',pageWidth:210,pageHeight:297,activePageIdx:0,problemLayout:null});
          Object.assign(p.gridSettings,{firstRule:3,zeroOnBaseline:true,zeroAtFirstLineX:false,
              zeroAtFirstStroke:false,gridOrigin:null});
          const results=[];
          try {
            for(const mode of ['lined','squared']){
              if(mode==='squared'){
                p.gridType=mode;p.marginTop=16;
                Object.assign(p.gridSettings,{cellMm:5,rowStride:2,firstRule:0});
              }
              ed.importProjectState(p,false);
              const payload=ed.buildCompilePayload();
              const res=await fetch('/api/compile-document',{method:'POST',
                headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
              const compiled=await res.json();
              results.push([payload.realism._guide_pitch,arcticOrigin.rule(p.gridSettings.firstRule),
                compiled.stats.print_origin_y,compiled.lines.map(l=>l.y)]);
            }
          }finally{ed.importProjectState(saved,false);}
          return results;
        }""")
        assert result == [[7,16,16,[16,30,44]],[5,None,20,[20,30,40]]], result
        await pick("#write-on-lines").uncheck()
        assert await page.evaluate("editor.lineSpacing") == original
        assert await pick("#toolbar-line-spacing").is_enabled()
        await pick("#toolbar-line-spacing").fill("9.5")
        await pick("#toolbar-line-spacing").press("Tab")
        await pick("#paper-stride").select_option("1")
        assert await page.evaluate("editor.buildCompilePayload().text.line_spacing") == 7
        await pick("#guide-open-count").click()
        await pick("#guide-line-mode").select_option("count")
        await pick("#guide-line-count").fill("21")
        await pick("#guide-apply").click()
        await pick("#paper-stride").select_option("2")
        assert await page.evaluate("Math.abs(editor.buildCompilePayload().realism._guide_step-(editor.pageHeight-editor.marginTop-editor.marginBottom)/10)<1e-6")
        await pick("[data-grid=none]").click()
        assert await pick("#paper-pitch").is_hidden()
        assert await pick("#paper-stride").is_hidden()
        assert await page.evaluate("editor.lineSpacing") == 9.5
        assert not errors, errors[:2]
        print("PASS grid, lined, stride, count mode, manual restore")
    except Exception:
        print("UI error", errors[:3], await page.evaluate("[!!window.writeOnLinesReady,!!window.editor?.syncPaperRibbon, document.querySelector('#ribbon-panel-layout')?.className]"), flush=True)
        raise
    finally:
        await page.close()


async def main():
    backend = load_backend()
    backend.disable_physical = True
    backend.serial_engine.connect = lambda *args, **kwargs: False
    backend.SerialEngine.list_ports = staticmethod(lambda: [])
    if "--no-browser" not in sys.argv:
        sys.argv.append("--no-browser")

    with tempfile.TemporaryDirectory(prefix="arctic-layout-") as profile:
        data = Path(profile)
        backend.AUTOSAVE_FILE = str(data / "autosave_project.json")
        backend.PREFERENCES_FILE = str(data / "appearance.json")
        backend.USER_FONTS_DIR = str(data / "user_fonts")
        backend.font_engine = backend.FontEngine(backend.FONTS_DIR, backend.USER_FONTS_DIR)
        runner = web.AppRunner(backend.make_app(), access_log=None)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", 8895).start()
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(channel="msedge", headless=True)
                try:
                    if "--ruling" in sys.argv:
                        await check_ruling(browser)
                        return
                    for locale in ("ru-RU", "en-US"):
                        for viewport in VIEWPORTS:
                            await test_viewport(browser, *viewport, locale)
                finally:
                    await browser.close()
        finally:
            await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
