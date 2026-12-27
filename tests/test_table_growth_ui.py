"""Headless Edge on an isolated local serve_page_test.py instance."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright, expect


def exercise(browser, url, lang, width, shots):
    page = browser.new_page(viewport=dict(width=width, height=920 if width > 900 else 830))
    page.set_default_timeout(6500)
    errors, requests, previews = [], [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('dialog', lambda d: (errors.append(d.message), d.dismiss()))
    page.on('request', lambda r: requests.append(r.url) if r.method == 'POST' and any(
        k in r.url for k in ('/api/jog', '/api/pen', '/api/command', '/api/connect', '/api/start-print')) else None)

    def saved(response):
        if '/api/table-studio/preview?' in response.url and response.ok:
            previews.append(response.json())

    page.on('response', saved)
    try:
        assert page.goto(url).headers['x-pero-isolated-test'] == '1'
        page.wait_for_function('window.TableStudio && window.app?.editor && window.documentToolsReady')
        page.evaluate("""async lang=>{
          await app.sessionReady;window.PeroI18n.select(lang);
          const ru=lang==='ru';
          const p=editor.exportProjectState();Object.assign(p,{text:'',pagePreset:'A4',
             pageWidth:210,pageHeight:297,activePageIdx:0,gridType:'none',fontSize:6,
             marginLeft:10,marginRight:10,marginTop:10,marginBottom:10,graphs:[],images:[],sketches:[],
             problemLayout:null,tables:[],formulas:[],codeBlocks:[],fontId:'font_01'});
          Object.assign(p.gridSettings,{writeOnLines:false,gridOrigin:null,firstRule:0});
          p.realism.paragraph_styles=[];p.realism.ink_studio={};
          editor.importProjectState(p,false);
          const sections=ru?['Опыт','Измеряемая величина','Результат','Описание']:['Test','Measurement','Result','Remarks'];
          const terms=ru?['Сопротивление цепи постоянного тока','Напряжение на участке цепи',
            'Сила тока на втором участке','Сопротивление второй ветви']:
            ['Direct current resistance','Voltage across the circuit','Current in section two','Resistance of branch two'];
          const values=ru?['12 Ом','24 В','2 А','8 Ом']:['12 ohm','24 V','2 A','8 ohm'];
          const rows=[sections,...Array.from({length:18},(_,i)=>[String(i+1),terms[i%4],values[i%4],
            ru?'Среднее значение после трёх измерений':'Mean after three readings'])];
          const t=TableStudio.tableModel(editor,{id:'growth_test',page:0,x:10,y:10,rows:rows.length,cols:4,
            header_rows:1,repeat_header:true,draw_grid:true,double_header:true,col_widths_mm:[20,20,27,73],
            row_height_mm:8,font_size_mm:5,cells_data:rows,merges:[{r:1,c:3,rows:2,cols:1}]});
          t.cells_data[2][3]='';editor.tables.push(t);
          editor.triggerRecompile();await editor.flushCompilation();TableStudio.open(editor,t);
        }""", lang)
        d = page.locator('#table-studio')
        label = 'По высоте текста' if lang == 'ru' else 'Fit rows to text'
        grow = d.get_by_role('button', name=label, exact=True)
        apply = d.locator('.ts-primary')
        part = d.locator('.ts-preview select').first
        form = d.locator('.ts-toggles input').first
        expect(apply).to_be_enabled()
        expect(d.locator('.ts-warning')).to_be_visible()
        assert previews[-1]['reduced_cells'] > 0
        assert len(previews[-1]['positions']) == 1
        # A failed request must not overwrite the editor buffer or disable
        # undo. The original measurements should still be applicable.
        text = d.locator('textarea[aria-label="B2"]')
        original = text.input_value()
        text.fill((original + ' ')*25)
        grow.click()
        expect(d.locator('.tools-error')).to_be_visible()
        expect(apply).to_be_enabled()
        expect(text).to_have_value((original + ' ')*25)
        page.keyboard.press('Control+z')
        expect(text).to_have_value(original)
        expect(d.locator('.tools-error')).to_be_hidden()
        form.check()
        expect(grow).to_be_disabled()
        clip = d.locator('#ts-clip-lines')
        expect(clip).not_to_be_checked()
        clip.check()
        expect(apply).to_be_enabled()
        expect(d.locator('.ts-warning')).to_contain_text('B2')
        assert any(not item['reduced_cells'] and 'B2' in item['clipped_cells'] + item['omitted_cells']
                   for item in previews)
        if shots:
            shots.mkdir(parents=True,exist_ok=True)
            if width < 900:
                d.locator('.ts-preview').evaluate("e=>e.scrollIntoView({block:'start'})")
            d.screenshot(path=str(shots/('table-clipping-'+lang+'.png')), animations='disabled')
        clip.uncheck()
        form.uncheck()
        expect(grow).to_be_enabled()
        grow.focus()
        page.keyboard.press('Enter')
        expect(d.locator('.ts-fit-summary')).to_be_visible()
        expect(apply).to_be_enabled()
        grown = next(item for item in reversed(previews) if item.get('row_heights_mm'))
        assert grown['reduced_cells'] == 0 and grown['smallest_font_mm'] == 5
        assert len(grown['positions']) >= 2
        dimensions = d.evaluate("""diag=>{
          const b=diag.querySelector('.tools-body');
          return [b.scrollWidth-b.clientWidth,diag.offsetWidth,
            [...diag.querySelectorAll('input:not([type=file]), textarea, select, button')].filter(e =>
               !(e.labels?.length || e.ariaLabel || e.textContent.trim())).length];
        }""")
        assert dimensions[0] <= 1 and dimensions[1] <= width and dimensions[2] == 0, dimensions
        if shots:
            shots.mkdir(parents=True,exist_ok=True)
            if width < 900:
                d.locator('.ts-preview').evaluate("e=>e.scrollIntoView({block:'start'})")
            focus = d.locator('.ts-preview') if width < 900 else d
            focus.screenshot(path=str(shots/('table-growth-'+lang+'.png')), animations='disabled')
        page.keyboard.press('Control+z')
        expect(d.locator('.ts-warning')).to_be_visible()
        expect(part).to_be_disabled()
        page.keyboard.press('Control+y')
        expect(part).to_be_enabled()
        expect(apply).to_be_enabled()
        part.select_option('1')
        expect(apply).to_be_enabled()
        replay = next(item for item in reversed(previews) if item['index']==1)
        assert not replay['reduced_cells'] and replay['positions'][1]['repeated'] == 1
        apply.click()
        page.wait_for_function('!document.querySelector("#table-studio[open]") && editor.tables[0].row_heights_mm[1]>8')
        page.evaluate("editor.flushCompilation()")
        actual = page.evaluate('({n:editor.totalPages, t:editor.tables[0]})')
        assert actual['t']['row_heights_mm'] == grown['row_heights_mm']
        assert actual['t']['font_size_mm']==5 and actual['n'] == len(grown['positions'])
        assert actual['t']['merges']==[dict(r=1,c=3,rows=2,cols=1)] and actual['t']['col_widths_mm']==[20,20,27,73]
        assert not requests and not errors, (requests, errors)
        print('PASS', width, lang, 'form, auto-fit, undo/redo, merged, repeated header, pages',actual['n'])
    finally:
        page.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', default='http://127.0.0.1:8897/')
    parser.add_argument('--shots', type=Path)
    opt = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            for language, size in (('ru', 1390), ('en',390)):
                exercise(browser, opt.url, language, size, opt.shots)
        finally:
            browser.close()
