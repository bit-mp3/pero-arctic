"""Browser proof that a prepared page appears before the network reply."""
import asyncio
import json
from pathlib import Path
from statistics import median

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
SETUP = """async () => {
  await app.sessionReady;
  const e = editor;
  const defaults = [e.marginTop,e.marginRight,e.marginBottom,e.marginLeft,
    e.realism.paragraph_indent,e.showRedMargins];
  e.setPageSize(210, 297, 'A4');
  Object.assign(e, {marginTop:14,marginBottom:14,marginLeft:12,marginRight:12,
    fontId:'font_01',fontSize:5,lineSpacing:8,activePageIdx:0,images:[],problemLayout:null});
  e.gridSettings.writeOnLines = false;
  e.setGridType('none');
  e.realism.compact_lines = false;
  e.realism.natural_typos = false;
  e.realism.paragraph_indent = 15;
  e.text = Array(312).fill('Десять листов. Числа 12 и 34.').join('\n');
  e.invalidatePagePreviews();
  const start=performance.now();
  await e.compileDocument();
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
  return {defaults,total:e.totalPages,firstMs:performance.now()-start,cached:[...e._pagePreviews.keys()]};
}""".replace("join('\n')", "join('\\n')")

async def main():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel='msedge',headless=True)
        try:
            page = await browser.new_page(viewport={'width':1280,'height':800})
            errors = []
            page.on('pageerror',lambda error: errors.append(str(error)))
            await page.goto('http://127.0.0.1:8894/')
            await page.wait_for_function('window.app && window.editor && window.sheetToolsReady')
            setup = await page.evaluate(SETUP)
            assert setup['defaults']==[2,2,2,2,0,False], setup
            assert setup['total']==10 and 1 in setup['cached'], setup
            gate = asyncio.Event()
            delayed_page = {1}
            async def delay(route):
                payload = route.request.post_data_json
                if payload['active_page_idx'] in delayed_page:
                    await gate.wait()
                await route.continue_()
            await page.route('**/api/compile-document',delay)
            try:
                before = await page.evaluate("""() => {
                  const prior=visualizer.gcode;
                  document.querySelectorAll('.sheet-chip')[1].click();
                  return {displayed:editor.documentLines[0].page, pending:!!editor._compilePromise,
                          commandsUnchanged:prior===visualizer.gcode};
                }""")
                assert before == {'displayed':1,'pending':True,'commandsUnchanged':True}, before
            finally:
                gate.set()
            await page.evaluate('editor.flushCompilation()')
            await page.unroute('**/api/compile-document',delay)

            # Walk forward, then revisit. Await the refresh between turns to
            # model normal reading, but capture the first painted frame.
            timings = {'prefetched':[], 'revisit':[]}
            for label, indexes in [('prefetched',range(2,10)),('revisit',(2,4,6,8,3,5,7,9))]:
                for index in indexes:
                    timing=await page.evaluate("""async idx=>{
                      const start=performance.now();
                      document.querySelectorAll('.sheet-chip')[idx].click();
                      const immediate=editor.documentLines[0]?.page===idx;
                      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
                      const painted=performance.now()-start;
                      const success=await editor.flushCompilation();
                      return {immediate,painted,full:performance.now()-start,success,
                              page:editor.documentLines[0]?.page};
                    }""",index)
                    assert timing['success'] and timing['page']==index, timing
                    timings[label].append(timing)

            # An edit must invalidate every old preview before the next click.
            await page.evaluate("""()=>{editor.text='Изменение\n'+editor.text;editor.triggerRecompile();}""".replace("Изменение\n","Изменение\\n"))
            assert await page.evaluate('editor._pagePreviews.size')==0
            await page.evaluate('editor.flushCompilation()')
            assert await page.evaluate('editor._displayText.startsWith("Изменение")')
            assert not errors, errors
            report = {'setup':setup}
            for label,items in timings.items():
                assert all(item['immediate'] for item in items), (label,items)
                paint=median(item['painted'] for item in items)
                full=median(item['full'] for item in items)
                print(f'{label}: {paint:.1f} ms to frame, {full:.1f} ms until fresh commands')
                report[label]={'paint_ms':paint,'fresh_commands_ms':full,'samples':items}
            (ROOT/'page-preview-results.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
            print('PASS adjacent/repeat paints before compile, fresh commands separate, edit invalidation, 10 pages')
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
