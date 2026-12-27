"""One view picker, contextual actions and the File menu on the isolated server."""
from playwright.sync_api import sync_playwright


def exercise(browser, width, height, theme, locale):
    ctx = browser.new_context(viewport=dict(width=width, height=height), locale=locale)
    page = ctx.new_page()
    page.set_default_timeout(8500)
    errors, prompts = [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('dialog', lambda d: (prompts.append(d.message), d.dismiss()))
    assert page.goto('http://127.0.0.1:8894/').headers.get('x-pero-isolated-test') == '1'
    page.wait_for_function('window.splitWriterReady && window.sheetToolsReady')
    page.evaluate('t=>setStudioColors(null,null,t)', theme)
    at = page.locator
    mode = at('#document-view-mode')
    assert mode.is_visible() and at('#document-view-mode option').count() == 3
    assert at('#open-text-editor,#open-split-writer,#writer-back,#btn-upload-doc-sidebar,#btn-clear-all-sidebar,#btn-sidebar-formula,#btn-sidebar-code,#btn-sidebar-table').count() == 0
    assert at('#document-view-mode option[value=ink]').inner_text() == ('Только почерк' if locale=='ru-RU' else 'Handwriting only')
    for value in ('writer', 'split', 'ink', 'split'):
        mode.select_option(value)
        page.wait_for_function('m=>splitWriter.mode===m && (m==="ink"||splitWriter.child?.editor)',arg=value)
        assert at('#split-writer-frame').is_visible() == (value != 'ink')
        assert at('#plotter-pane').is_visible() == (value != 'writer')
        assert mode.input_value() == value
        assert at('.ribbon-top').evaluate('e=>e.scrollWidth<=e.clientWidth+1'), (width,value)
    at('#ribbon-tab-insert').click()
    assert at('#ribbon-panel-insert #btn-upload-doc,#ribbon-panel-insert #btn-clear-all').count()==0
    assert at('#open-image-properties').is_hidden() and at('#image-snap-grid').is_hidden()
    for name in ('formula','image','code','graph','table'):
        at('#btn-toolbar-add-'+name).click(trial=True)
    at('#project-file-menu summary').click()
    at('#btn-upload-doc').click(trial=True)
    at('#file-notes').click(trial=True)
    at('#file-export').click()
    dialog = at('#file-export-dialog')
    assert dialog.is_visible()
    assert at('#file-format-pdf').is_enabled() and at('#file-format-word').is_enabled()
    assert not at('#file-format-gcode').is_visible()
    dialog.locator('summary').click()
    assert at('#file-format-gcode').is_enabled() and at('#file-format-gcode').is_visible()
    assert dialog.evaluate('d=>d.scrollWidth<=d.clientWidth+1 && d.getBoundingClientRect().right<=innerWidth')
    page.keyboard.press('Escape')
    page.wait_for_function("document.activeElement===document.querySelector('#project-file-menu summary')")
    at('#project-file-menu summary').click()
    before=page.evaluate('editor.text')
    at('#btn-clear-all').click()
    assert len(prompts)==1 and page.evaluate('editor.text') == before and before
    assert at('#btn-clear-all').is_hidden()
    mode.select_option('ink')
    if width>800:
        at('#sidebar-category-text').click()
        assert at('#document-text-input').is_hidden()
        at('#source-text-panel summary').click()
        at('#document-text-input').fill('Edited in the source field')
        page.wait_for_function('editor.text==="Edited in the source field"')
        mode.select_option('split')
        page.wait_for_function('splitWriter.child.editor.text===editor.text')
    page.reload()
    page.wait_for_function('window.splitWriterReady && window.sheetToolsReady')
    assert mode.input_value() == ('split' if width>800 else 'ink')
    assert not errors, errors[:2]
    print('PASS',width,theme,locale,flush=True)
    ctx.close()


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            for w,h in ((1366,768), (1024,700), (390,790)):
                for theme,locale in (('material','ru-RU'), ('classic','en-US')):
                    exercise(browser,w,h,theme,locale)
        finally:
            browser.close()
