"""Compare click-to-painted-page for the isolated app with and without layout reuse."""
import asyncio
import json
from pathlib import Path
from statistics import median
from playwright.async_api import async_playwright

URL = 'http://127.0.0.1:8894/'
ROOT = Path(__file__).resolve().parents[1]
SEQUENCE = [1,3,5,7,9,0,2,4,6,8,9,1]

async def main():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel='msedge',headless=True)
        report = {}
        for mode in ('cold','cached'):
            context = await browser.new_context(
                viewport={'width':1280,'height':800},
                extra_http_headers={'X-Pero-Page-Bench':mode},
            )
            page = await context.new_page()
            errors = []
            page.on('pageerror',lambda error: errors.append(str(error)))
            await page.goto(URL)
            await page.wait_for_function('window.app && window.editor && window.sheetToolsReady')
            await page.evaluate("""async () => {
              await app.sessionReady;
              const e=editor;
              e.setPageSize(210,297,'A4');
              Object.assign(e,{marginTop:14,marginBottom:14,marginLeft:12,marginRight:12,
                fontId:'font_01',fontSize:5,lineSpacing:8,activePageIdx:0,images:[],problemLayout:null});
              e.gridSettings.writeOnLines=false;
              e.setGridType('none');
              e.realism.compact_lines=false;
              e.realism.natural_typos=false;
              e.text=Array(312).fill('Десять листов. Числа 12 и 34.').join('\n');
              await e.compileDocument();
            }""".replace("join('\n')", "join('\\n')"))
            total = await page.evaluate('editor.totalPages')
            assert total == 10, total
            samples = []
            for idx in SEQUENCE:
                elapsed = await page.evaluate("""async idx => {
                  const start=performance.now();
                  document.querySelectorAll('#sheet-carousel-items .sheet-chip')[idx].click();
                  if(!await editor.flushCompilation()) throw new Error('Compilation failed');
                  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
                  if(editor.activePageIdx!==idx||!editor.renderedStrokes.length||
                     !editor.documentLines.every(line=>line.page===idx))throw new Error('Wrong page painted');
                  return performance.now()-start;
                }""",idx)
                samples.append(elapsed)
            assert not errors,errors
            report[mode]={'median_ms':median(samples),'samples':samples}
            print(f"{mode}: {median(samples):.1f} ms, {total} pages, click to painted frame",flush=True)
            await context.close()
        await browser.close()
        (ROOT/'page-turn-browser-results.json').write_text(json.dumps(report,indent=2),encoding='utf-8')

if __name__ == "__main__":
    asyncio.run(main())
