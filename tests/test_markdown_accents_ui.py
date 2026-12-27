"""Use the isolated test server and a disposable Edge profile. No device I/O."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_writing_tools_ui import put, select, snap


def accents(page,port,shots):
    response=page.goto(f'http://127.0.0.1:{port}/')
    assert response.headers.get('x-pero-isolated-test')=='1'
    page.wait_for_function('window.writingTools && window.splitWriter?.child?.editor && window.compactReviewReady')
    page.evaluate('window.PeroI18n.select("ru")')
    source='# Круговорот воды\n> Вода *испаряется* и возвращается на землю в виде осадков.\n**Этапы** и ~~старые~~ подписи\nВода  $x^2+2$'
    put(page,source)
    page.locator('#ast-open').click()
    page.locator('#ast-markdown').click()
    ink=page.locator('#writing-md-handwritten')
    quote=page.locator('#writing-md-quote-line')
    accept=page.locator('#writing-accept')
    assert not ink.is_checked() and not quote.is_checked()
    assert page.locator('#writing-rendered .writing-quote').count()==1
    ink.check()
    quote.check()
    assert page.locator('#writing-rendered .writing-quote-line').count()==1
    assert page.locator('#writing-rendered span').evaluate_all('nodes=>nodes.some(n=>n.style.textDecorationStyle==="wavy")')
    assert page.evaluate('editor.text')==source
    snap(page,'#writing-convert',shots,'markdown-accents-ru')
    accept.click()
    page.wait_for_function('''!editor.text.startsWith("#")&&editor.text===splitWriter.child.editor.text&&
        editor.documentLines.some(row=>row.quote_line)&&
        splitWriter.child.editor.regularTextBoxes.some(r=>r.face?.wavy && r.face?.italic)''')
    assert page.evaluate('editor.documentLines.some(row=>row.formula_regions?.length)')
    assert page.evaluate('editor.realism.paragraph_styles[2].inline_runs[0].underline')
    proof=page.evaluate('''async ()=>{
        await editor.flushCompilation();
        const payload=editor.buildCompilePayload();
        const preview=await documentTools.api('/api/compile-document',{...payload,view_only:true});
        const plot=await documentTools.api('/api/compile-document',payload);
        const styles=payload.realism.paragraph_styles;
        const altered=structuredClone(payload);
        for(const row of altered.realism.paragraph_styles){
          if(!row)continue;
          for(const run of row.inline_runs||[])delete run.wavy;
        }
        const without=await documentTools.api('/api/compile-document',altered);
        return {ok:plot.gcode_full.length>0,match:JSON.stringify(preview.editor_strokes)===JSON.stringify(plot.editor_strokes),
          more:plot.editor_strokes.length>without.editor_strokes.length,rail:styles.some(row=>row?.quote_line),
          affected:JSON.stringify(plot.gcode_full)!==JSON.stringify(without.gcode_full)};
    }''')
    assert all(proof.values()),proof
    new_text=page.evaluate('editor.text')
    assert '$x^2+2$' in new_text
    page.keyboard.press('Control+z')
    page.wait_for_function('s=>editor.text===s&&splitWriter.child.editor.text===s',arg=source)
    assert page.evaluate('!editor.realism.paragraph_styles[1]?.quote_line')
    page.keyboard.press('Control+y')
    page.wait_for_function('s=>editor.text===s&&splitWriter.child.editor.text===s&&editor.documentLines.some(r=>r.quote_line)',arg=new_text)
    page.locator('#ast-open').click()
    page.locator('#ast-word').click()
    assert page.locator('#word-draft .wd-paper span').evaluate_all('nodes=>nodes.some(n=>n.style.textDecorationStyle==="wavy")')
    assert page.locator('#word-draft .wd-paper>div').evaluate_all('nodes=>nodes.some(n=>n.style.borderInlineStart)')
    page.keyboard.press('Escape')
    print('PASS RU options, preview, handwritten and typed views, formula, undo, redo and Word excerpt')

    put(page,'Alpha Beta\nArctic')
    select(page,0,5)
    page.locator('#writing-wavy').click()
    page.wait_for_function('editor.realism.paragraph_styles[0]?.inline_runs[0]?.wavy')
    page.locator('#writing-quote-line').click()
    page.wait_for_function('editor.documentLines.some(line=>line.quote_line)')
    page.wait_for_function('document.getElementById("writing-quote-line").getAttribute("aria-pressed")==="true"')
    assert not page.evaluate('editor.realism.paragraph_styles[1]?.quote_line')
    assert page.locator('#writing-wavy').get_attribute('aria-pressed')=='true'
    select(page,0,5,left=False)
    page.keyboard.press('Control+i')
    page.wait_for_function('editor.realism.paragraph_styles[0].inline_runs[0].italic')
    assert page.evaluate('editor.realism.paragraph_styles[0].inline_runs[0].wavy')
    select(page,0,5)
    page.keyboard.press('Control+u')
    page.wait_for_function('editor.realism.paragraph_styles[0].inline_runs[0].underline')
    assert not page.evaluate('editor.realism.paragraph_styles[0].inline_runs[0].wavy')
    select(page,0,5,left=False)
    page.locator('#writing-quote-line').click()
    page.wait_for_function('editor.documentLines.every(r=>!r.quote_line&&!r.fixed_rules?.length)')
    print('PASS selection toolbar on both panes, direct italic, straight underline and quote off')

    put(page,'> A *word*\n```qr\nArctic\n```')
    page.evaluate('writingTools.transform("markdown")')
    page.locator('#writing-block-0').click()
    page.wait_for_selector('#writing-include-0:checked')
    quote.check()
    ink.check()
    page.wait_for_function('!document.getElementById("writing-accept").disabled')
    assert page.locator('#writing-include-0').is_checked()
    accept.click()
    page.wait_for_function('editor.sketches.length===1 && editor.realism.paragraph_styles[0]?.quote_line')
    page.keyboard.press('Control+z')
    page.wait_for_function('editor.sketches.length===0 && editor.text.startsWith(">")')
    print('PASS figure kept when switching accents and undone with the text')

    page.set_viewport_size({'width':390,'height':760})
    page.emulate_media(color_scheme='dark')
    page.evaluate("window.PeroI18n.select('en')")
    put(page,'> The *water cycle*\n**Rain** falls from clouds.')
    page.evaluate('writingTools.transform("markdown")')
    page.get_by_role('checkbox',name='Handwritten emphasis').check()
    page.get_by_role('checkbox',name='Continuous quote line').check()
    assert page.locator('#writing-convert').evaluate('d=>getComputedStyle(d).colorScheme')=='dark'
    snap(page,'#writing-convert',shots,'markdown-accents-en-small')
    page.keyboard.press('Escape')
    assert page.evaluate('editor.text.startsWith(">")')
    print('PASS narrow English dialog, accessible names and cancel')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8898)
    parser.add_argument('--shots',type=Path)
    options=parser.parse_args()
    if options.shots:options.shots.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            page=browser.new_page(locale='ru-RU',viewport={'width':1366,'height':900})
            page.set_default_timeout(10000)
            errors=[]
            page.on('pageerror',lambda error: errors.append(str(error)))
            page.on('console',lambda message: errors.append(message.text[:240]) if message.type=='error' else None)
            try:accents(page,options.port,options.shots)
            finally:
                if errors:print('Browser errors:',errors)
            assert not errors
        finally:
            browser.close()
