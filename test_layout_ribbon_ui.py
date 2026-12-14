"""Check that layout commands remain reachable when the window narrows."""
import asyncio
from pathlib import Path
import sys
import tempfile

from aiohttp import web
from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent / "source"))
from desktop_launcher import load_backend


VIEWPORTS = [
    (width, height, touch, theme)
    for width, height, touch in [
        (1440, 900, False), (1024, 600, False), (850, 540, False),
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
        await page.locator("#ribbon-tab-layout").click()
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
        for control in ("#compact-lines-button", "#remove-blank-lines", "#start-point-mode", "#set-start-point"):
            await page.locator(control).click(trial=True, timeout=3000)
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


async def main():
    backend = load_backend()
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
                    for locale in ("ru-RU", "en-US"):
                        for viewport in VIEWPORTS:
                            await test_viewport(browser, *viewport, locale)
                finally:
                    await browser.close()
        finally:
            await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
