"""Run with Playwright and serve_page_test.py on an isolated port, no hardware."""
import argparse
import io
from pathlib import Path
import zipfile


def workbook():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        archive.writestr('xl/workbook.xml', '<workbook xmlns:r="rel"><sheets><sheet r:id="r1" name="Data"/><sheet r:id="r2" name="Summary"/></sheets></workbook>')
        archive.writestr('xl/_rels/workbook.xml.rels', '<Relationships><Relationship Id="r1" Target="worksheets/one.xml"/><Relationship Id="r2" Target="worksheets/two.xml"/></Relationships>')
        for name, value in [('one', 42), ('two', 99)]:
            archive.writestr('xl/worksheets/' + name + '.xml', f'<worksheet><sheetData><row><c r="A1"><v>{value}</v></c></row></sheetData></worksheet>')
    return stream.getvalue()


def run(root, images):
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            ctx = browser.new_context(viewport=dict(width=1480, height=920), locale='ru-RU')
            # An earlier test on the same isolated server may leave a different active page.
            ctx.route('**/api/project/autosave*', lambda r: r.fulfill(json={'success':False})
                      if r.request.method=='GET' else r.continue_())
            page = ctx.new_page()
            page.set_default_timeout(6000)
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            response = page.goto(root)
            if response.headers.get('x-pero-isolated-test') != '1':
                raise RuntimeError('Needs the isolated page-test server with hardware disabled')
            page.wait_for_function('window.app?.editor && window.documentToolsReady && window.TableStudio')
            page.locator('#interface-language').select_option('ru')
            page.locator('#ribbon-tab-insert').click()
            page.locator('#btn-toolbar-add-table').click()
            d = page.locator('#table-studio')
            button = lambda name: d.get_by_role('button', name=name, exact=True)
            cell = lambda name: d.locator(f'textarea[aria-label="{name}"]')
            def preview():
                expect(d.locator('.ts-primary')).to_be_enabled()
                expect(d.locator('.ts-paper canvas')).to_be_visible()
                expect(d.locator('.tools-error')).to_be_hidden()
            def dimensions():
                return d.evaluate("""diag => {
                    const b = diag.querySelector('.tools-body');
                    return [diag.offsetWidth, b.scrollWidth, b.clientWidth,
                      [...diag.querySelectorAll('input:not([type=file]), textarea, select, button')].filter(e =>
                       !(e.labels?.length || e.ariaLabel || e.textContent.trim())).length];
                }""")
            def capture(name):
                if images:
                    d.screenshot(path=str(images / (name + '.png')))
            d.locator('select[aria-label="Шаблон"]').select_option('physics')
            preview()
            wide = dimensions()
            assert wide[1] == wide[2] and wide[-1] == 0, wide
            capture('tables-desktop')
            page.set_viewport_size(dict(width=390, height=844))
            narrow = dimensions()
            assert narrow[0] <= 390 and narrow[1] == narrow[2] and narrow[-1] == 0, narrow
            capture('tables-narrow')
            cell('A1').click()
            cell('B1').click(modifiers=['Shift'])
            expect(d.locator('.ts-marker')).to_have_text('A1:B1')
            button('Объединить').click()
            expect(cell('A1')).to_have_value('№ Параметр')
            expect(cell('B1')).to_have_count(0)
            button('Отменить').click()
            expect(cell('B1')).to_have_value('Параметр')
            cell('B2').click()
            d.locator('.ts-marker').click()
            cell('C3').click()
            expect(d.locator('.ts-marker')).to_have_text('B2:C3')
            d.get_by_label('Выравнивание', exact=True).select_option('center')
            button('+ Строка').click()
            button('+ Столбец').click()
            expect(cell('E6')).to_have_count(1)
            page.set_viewport_size(dict(width=1340, height=870))
            upload = d.locator('input[type=file]')
            upload.set_input_files(dict(name='sheets.xlsx', mimeType='application/octet-stream', buffer=workbook()))
            expect(cell('A1')).to_have_value('42')
            d.get_by_label('Лист или таблица').select_option('1')
            expect(cell('A1')).to_have_value('99')
            upload.set_input_files(dict(name='samples.tsv', mimeType='text/tab-separated-values', buffer='№\tКод\n1\tAlpha\n2\tBeta'.encode()))
            expect(cell('B3')).to_have_value('Beta')
            cell('A2').evaluate("""input => {
                const data = new DataTransfer();
                data.setData('text/plain', '55\\t"Multi\\nline"\\n56\\tZ');
                input.focus();
                input.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}));
            }""")
            expect(cell('B2')).to_have_value('Multi\nline')
            expect(cell('B3')).to_have_value('Z')
            d.locator('summary').click()
            nrows = d.get_by_role('spinbutton', name='Строки', exact=True)
            nrows.fill('65')
            nrows.press('Tab')
            button('Подогнать ширину по полям').click()
            preview()
            assert d.get_by_label('Часть таблицы').locator('option').count() >= 3
            d.get_by_label('Часть таблицы').select_option('1')
            preview()
            expect(d.locator('.ts-size')).to_contain_text('шапка')
            with page.expect_download() as downloading:
                d.locator('#ts-xlsx').click()
            with zipfile.ZipFile(downloading.value.path()) as z:
                saved_sheet=z.read('xl/worksheets/sheet1.xml')
                assert b'Multi\nline' in saved_sheet and b'B65' in saved_sheet
            button('Вставить').click()
            page.wait_for_function("window.app.editor._tablePositions?.size === 1 && window.app.editor.totalPages >= 3")
            page.evaluate("window.app.editor.setPage(1)")
            page.wait_for_function("window.app.editor._tablePageIndex === 1")
            data = page.evaluate("""() => {
              const ed = window.app.editor, table = ed.tables.at(-1), segment = ed.tableSection(table);
              const ruler = ed.showRuler ? ed.rulerSize : 0, k = ed.scale * ed.zoomFactor;
              return [table.rows, segment.repeated, segment.first_row,
                      ruler + (segment.x + 10)*k, ruler + (segment.y + 10)*k, ed.exportProjectState().tables.at(-1)];
            }""")
            assert data[0] == 65 and data[1] == 1 and data[2] > 1 and data[5]['cells_data'][1][1] == 'Multi\nline', data[:3]
            page.locator('#document-canvas').dblclick(position={'x': data[3], 'y': data[4]})
            expect(d).to_be_visible()
            preview()
            d.get_by_label('Готовый бланк, писать только текст').check()
            preview()
            expect(d.locator('.ts-preview .ts-muted')).to_contain_text('Пунктир не печатается')
            button('Применить').click()
            page.wait_for_function("window.app.editor.tables.length===1 && window.app.editor.tables[0].draw_grid===false")
            page.locator('#interface-language').select_option('en')
            page.locator('#btn-toolbar-add-table').click()
            expect(d).to_have_attribute('aria-label', 'Insert table')
            d.locator('select[aria-label="Template"]').select_option('compare')
            preview()
            expect(cell('A1')).to_have_value('Criterion')
            with page.expect_download() as downloading:
                d.locator('#ts-xlsx').select_option('project')
            with zipfile.ZipFile(downloading.value.path()) as z:
                saved_sheet=z.read('xl/worksheets/sheet1.xml')
                assert b'Multi\nline' in saved_sheet and b'Criterion' not in saved_sheet
                assert b'Table 1' in z.read('xl/workbook.xml')
            capture('tables-english')
            button('Cancel').click()
            assert not errors, errors[:5]
            print('PASS: responsive desktop + mobile, accessibility, ranges, merge, undo, dimensions, Excel, TSV, paste, pagination, re-edit, form, RU/EN')
            print('Layout and unlabelled controls:', wide, narrow)
        finally:
            browser.close()


if __name__ == '__main__':
    args = argparse.ArgumentParser()
    args.add_argument('--url', default='http://127.0.0.1:8896/')
    args.add_argument('--screens', type=Path)
    opt = args.parse_args()
    run(opt.url, opt.screens)
