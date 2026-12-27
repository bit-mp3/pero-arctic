"""Playwright checks against the isolated, serial-disabled desktop test server."""
import argparse
import base64
from pathlib import Path

from playwright.sync_api import sync_playwright


def put(page,text,styles=None):
    page.evaluate('''async ([text,styles])=>{
      splitWriter.flush();
      const state=editor.exportProjectState();state.text=text;state.realism.paragraph_styles=styles;
      Object.assign(state,{graphs:[],images:[],sketches:[],tables:[],formulas:[],codeBlocks:[],problemLayout:null});
      state.realism.ink_studio={};state.realism.compact_lines=false;
      editor.activePageIdx=0;
      editor.importProjectState(state,false);
      editor.selectionStart=editor.selectionEnd=null;editor.caretIndex=0;
      await editor.flushCompilation();splitWriter.flush();
      editor.history.undoStack=[];editor.history.redoStack=[];
    }''',[text,styles or []])
    page.wait_for_function('editor.text===splitWriter.child.editor.text')


def select(page,a,b,*,left=True):
    page.evaluate('''([a,b,left])=>{
        const ed=left?splitWriter.child.editor:editor;
        const input=ed.directInput;
        input.focus();input.setSelectionRange(a,b);
        const w=input.ownerDocument.defaultView;
        input.dispatchEvent(new w.Event('select',{bubbles:true}));
        w.dispatchEvent(new w.MouseEvent('mouseup',{bubbles:true}));
    }''',[a,b,left])


def snap(page,selector,shots,name):
    el=page.locator(selector)
    assert el.is_visible(),selector
    bounds=el.bounding_box()
    assert bounds['x']>=-1 and bounds['x']+bounds['width']<=page.viewport_size['width']+1,(name,bounds)
    assert bounds['y']>=-1 and bounds['y']+bounds['height']<=page.viewport_size['height']+1,(name,bounds)
    assert el.evaluate('''e=>e.scrollWidth<=e.clientWidth+1&&[...e.querySelectorAll('button')]
        .every(b=>b.getAttribute('aria-label')||b.innerText.trim())'''),name
    if shots:el.screenshot(path=str(shots/(name+'.png')))


def exercise(page,port,shots):
    response=page.goto('http://127.0.0.1:'+str(port)+'/')
    assert response.headers.get('x-pero-isolated-test')=='1'
    page.wait_for_function('window.writingTools && window.splitWriter?.child?.editor && window.compactReviewReady')
    page.evaluate('window.PeroI18n.select("ru")')
    source='Арктика и арктика. 123.\nЭкология Арктики. Арктика, север.'
    put(page,source,[{},dict(page_break_before=True,align='right')])
    select(page,0,0)
    page.keyboard.press('Control+h')
    page.locator('#writing-find').fill('Арктика')
    page.wait_for_function('document.querySelectorAll(".writing-results button").length===3')
    page.locator('#writing-replace').fill('Полюс')
    snap(page,'#writing-search',shots,'writing-search-ru')
    page.locator('#writing-case').check()
    assert page.locator('.writing-results button').count()==2
    page.locator('.writing-results button').last.click()
    page.wait_for_function('editor.activePageIdx===1 && splitWriter.child.editor.activePageIdx===1 && editor.selectionStart>15')
    assert page.evaluate('editor.text.slice(editor.selectionStart,editor.selectionEnd)')=='Арктика'
    page.locator('#writing-replace-all').click()
    page.wait_for_function('editor.text.startsWith("Полюс") && splitWriter.child.editor.text===editor.text')
    assert page.evaluate('editor.text')==source.replace('Арктика','Полюс')
    assert page.evaluate('editor.realism.paragraph_styles[1].align')=='right'
    page.keyboard.press('Escape')
    page.keyboard.press('Control+z')
    page.wait_for_function('text=>editor.text===text&&splitWriter.child.editor.text===text',arg=source)
    print('PASS case, page navigation, replacement and undo')
    put(page,'Опыт, опыт. $x+2$ 🙂')
    page.keyboard.press('Control+f')
    page.locator('#writing-find').fill('')
    page.locator('#writing-missing').check()
    page.wait_for_function('document.querySelector(".writing-results")?.innerText.includes("🙂")')
    page.locator('.writing-results button').last.click()
    assert page.evaluate('editor.text.slice(editor.selectionStart,editor.selectionEnd)')=='🙂'
    page.keyboard.press('Escape')
    put(page,'Первая вторая третья четвёртая строка.')
    select(page,0,6)
    page.wait_for_selector('#writing-mini')
    page.locator('#writing-bold').click()
    page.locator('#writing-underline').click()
    page.locator('#writing-larger').click()
    page.wait_for_function('editor.documentLines[0].glyph_ranges[0]?.face?.scale===1.1')
    page.wait_for_function('splitWriter.child.editor.regularTextBoxes.some(r=>r.face?.bold&&r.face?.underline)')
    snap(page,'#writing-mini',shots,'writing-mini-ru')
    page.locator('#writing-copy-format').dblclick()
    assert page.locator('#writing-repeat').is_checked()
    select(page,7,13,left=False)
    select(page,14,20)
    latest=page.evaluate('editor.realism.paragraph_styles[0].inline_runs')
    assert len(latest)==3 and all(v['bold'] and v['underline'] and v['scale']==1.1 for v in latest),latest
    page.keyboard.press('Escape')
    assert page.locator('#writing-painter').count()==0
    page.keyboard.press('Control+z')
    page.wait_for_function('editor.realism.paragraph_styles[0].inline_runs.length===2')
    print('PASS missing characters, mini toolbar, sticky painter, both panes and undo')
    markup='# Север\n**Арктика** и *полюс*. $x^2+2$\n-> По центру <-\n===\n\\newpage\n> Новая строка'
    put(page,markup)
    page.locator('#ast-open').click()
    page.locator('#ast-markdown').click()
    page.wait_for_selector('#writing-convert')
    assert page.evaluate('editor.text')==markup
    assert page.locator('#writing-rendered .writing-para').first.evaluate('el=>el.style.textAlign')=='center'
    assert page.locator('#writing-rendered hr').count()==1
    assert page.locator('#writing-rendered .writing-break').count()==1
    snap(page,'#writing-convert',shots,'writing-markdown-ru')
    page.locator('#writing-accept').click()
    page.wait_for_function('!editor.text.startsWith("#")&&editor.totalPages===2')
    assert page.evaluate('editor.text')=='Север\nАрктика и полюс. $x^2+2$\nПо центру\n\nНовая строка'
    assert page.evaluate('editor.realism.paragraph_styles[2].align')=='center'
    assert page.evaluate('editor.realism.paragraph_styles[4].quote')
    assert page.evaluate('editor.documentLines.some(line=>line.formula_regions?.length)')
    page.keyboard.press('Control+z')
    page.wait_for_function('text=>editor.text===text',arg=markup)
    fenced='# Отчёт\n## Задачи\n- [ ] Черновик\n- [x] Готово\n```qr\nArctic Example\n```\n```graph\ny = sin(x)\nx: -6..6\n```'
    put(page,fenced)
    page.evaluate('writingTools.transform("markdown")')
    assert not page.locator('#writing-include-0').is_enabled()
    assert page.evaluate('!editor.graphs.length&&!editor.sketches.length')
    page.locator('#writing-block-0').click()
    page.wait_for_selector('#writing-include-0:checked')
    page.locator('#writing-block-1').click()
    page.wait_for_selector('#writing-include-1:checked')
    assert page.evaluate('!editor.graphs.length&&!editor.sketches.length')
    snap(page,'#writing-convert',shots,'writing-figures-ru')
    page.locator('#writing-include-0').uncheck()
    assert '```qr' in page.locator('#writing-rendered').inner_text()
    page.locator('#writing-include-0').check()
    page.locator('#writing-accept').click()
    page.wait_for_function('editor.sketches.length===1&&editor.graphs.length===1&&editor.text===splitWriter.child.editor.text')
    assert page.evaluate('editor.text')=='Отчёт\nЗадачи\n☐ Черновик\n☑ Готово\n\n'
    probe=page.evaluate('''async ()=>{
        await editor.flushCompilation();
        const [q,g]=[editor.sketches[0],editor.graphs[0]];
        const p=editor.buildCompilePayload();
        const v=await documentTools.api('/api/compile-document',{...p,view_only:true});
        const c=await documentTools.api('/api/compile-document',p);
        return {ok:c.gcode_full.length>0,match:JSON.stringify(v.editor_strokes)===JSON.stringify(c.editor_strokes),
          anchor:q.page===0&&g.page===0&&q.y+q.height<g.y,qr:q.vector.text,graph:g.expr,
          first:c.lines[0].alignment,second:c.lines[1].glyph_ranges[0]?.face?.underline,
          actual:c.object_previews[g.id]?.strokes?.length,missing:c.stats.missing_glyphs};
    }''')
    assert (all(probe.get(key) for key in ['ok','match','anchor','actual','second']) and
            probe['first']=='center' and probe['qr']=='Arctic Example' and probe['graph']=='sin(x)' and not probe.get('missing')),probe
    # A sketch drawn twice at different zoom levels corrupts the quiet zone.
    # Inspect the canvas itself in addition to the logical contribution to G-code.
    qr=page.evaluate('''()=>{
        const q=editor.sketches[0],s=editor.scale*editor.zoomFactor;
        const off=editor.showRuler?editor.rulerSize:0,p=q.vector.pitch*s;
        const x=off+q.x*s,y=off+q.y*s;
        function dark(dx,dy,n){
            const dim=Math.round(n*p);
            const pixels=editor.ctx.getImageData(Math.round(x+dx*p),Math.round(y+dy*p),dim,dim);
            let count=0;
            for(let i=0;i<pixels.data.length;i+=4)if(pixels.data[i]<135)count++;
            return count;
        }
        return {border:dark(.3,.3,2.9),finder:dark(4,4,7)};
    }''')
    assert qr['border']==0 and qr['finder']>10,qr
    if shots:page.locator('#canvas-viewport').screenshot(path=str(shots/'writing-page-ru.png'))
    page.keyboard.press('Control+z')
    page.wait_for_function('text=>editor.text===text&&!editor.graphs.length&&!editor.sketches.length',arg=fenced)
    split='Один лист\n\\newpage\n```qr\nhttps://arctic.invalid/example\n```\nТекст.'
    put(page,split)
    external=[]
    page.on('request',lambda r:external.append(r.url) if 'arctic.invalid' in r.url else None)
    page.evaluate('writingTools.transform("markdown")')
    page.locator('#writing-block-0').click()
    page.wait_for_selector('#writing-include-0:checked')
    page.locator('#writing-accept').click()
    page.wait_for_function('editor.sketches[0]?.page===1&&editor.totalPages===2')
    assert not external
    page.keyboard.press('Control+z')
    page.wait_for_function('text=>editor.text===text&&!editor.sketches.length',arg=split)
    print('PASS tasks, QR and graph preview, real plotter paths, editable objects and combined undo')
    media='| X | Y |\n|:---|---:|\n| 2 | 4 |\n| 3 | 9 |\n![Рис. 1](chart.png){width=60}'
    put(page,media)
    sample=page.evaluate('''()=>{
        const c=document.createElement('canvas');c.width=400;c.height=230;
        const ctx=c.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,c.width,c.height);
        ctx.strokeStyle='#000';ctx.lineWidth=4;ctx.strokeRect(45,28,315,168);
        ctx.beginPath();ctx.arc(198,112,65,0,Math.PI*2);ctx.stroke();ctx.beginPath();
        ctx.moveTo(20,112);ctx.lineTo(379,112);ctx.moveTo(198,8);ctx.lineTo(198,220);ctx.stroke();
        return c.toDataURL('image/png').split(',')[1];
    }''')
    upload={'name':'other.png','mimeType':'image/png','buffer':base64.b64decode(sample)}
    page.evaluate('writingTools.transform("markdown")')
    assert page.locator('#writing-block-1').is_disabled()
    page.locator('#writing-file-1').set_input_files(upload)
    assert page.locator('#writing-block-1').is_disabled()
    assert 'chart.png' in page.locator('.writing-figure output.invalid').inner_text()
    page.locator('#writing-file-1').set_input_files({**upload,'name':'chart.png'})
    assert page.locator('#writing-block-1').is_enabled()
    page.locator('#writing-block-0').click()
    page.wait_for_selector('#writing-include-0:checked')
    page.locator('#writing-block-1').click()
    page.wait_for_selector('#writing-include-1:checked')
    snap(page,'#writing-convert',shots,'writing-media-ru')
    page.locator('#writing-accept').click()
    page.wait_for_function('editor.images.length===1&&editor.tables.length===1')
    check=page.evaluate('''async ()=>{
        await editor.flushCompilation();
        const im=editor.images[0],t=editor.tables[0],p=editor.buildCompilePayload();
        const c=await documentTools.api('/api/compile-document',p);
        return {ok:c.gcode_full.length>0,parts:c.table_positions.length,cell:t.cells_data[2][1],
            align:t.alignments['1:1'],source:im.base64.startsWith('data:image/'),caption:im.photo_caption.text,
            w:im.width,h:im.height,clear:im.y>t.y+t.height,missing:c.stats.missing_glyphs};
    }''')
    assert (check['ok'] and check['cell']=='9' and check['parts']==1 and check['clear'] and
            check['source'] and check['caption']=='Рис. 1' and check['w']==60 and check['h']==34.5 and
            check['align']=='right' and not check.get('missing')),check
    if shots:page.locator('#canvas-viewport').screenshot(path=str(shots/'writing-media-page-ru.png'))
    page.keyboard.press('Control+z')
    page.wait_for_function('text=>editor.text===text&&!editor.tables.length&&!editor.images.length',arg=media)
    malicious='![Внешняя](https://arctic.invalid/path.png){width=40}\n![Диск](C:\\images\\source.png)'
    put(page,malicious)
    page.evaluate('writingTools.transform("markdown")')
    assert page.locator('.writing-figure').count()==0 and not external
    assert page.locator('#writing-accept').is_disabled()
    page.keyboard.press('Escape')
    print('PASS editable Markdown table, named local PNG, caption, no URL or path access and undo')
    long_table='| X | Y |\n|:---|---:|\n'+'\n'.join('| '+str(i)+' | '+str(i*i)+' |' for i in range(42))
    put(page,long_table)
    page.evaluate('writingTools.transform("markdown")')
    page.locator('#writing-block-0').click()
    page.wait_for_selector('#writing-include-0:checked')
    assert 'Листы' in page.locator('.writing-figure output').inner_text()
    page.locator('#writing-accept').click()
    page.wait_for_function('editor.tables.length===1&&editor.totalPages>1')
    sections=page.evaluate('''async ()=>{
        await editor.flushCompilation();
        const p=editor.buildCompilePayload(),segments=[];
        for(let i=0;i<editor.totalPages;i++){
          const c=await documentTools.api('/api/compile-document',{...p,active_page_idx:i});
          segments.push([c.table_positions[0]?.last_row,c.table_positions[0]?.repeated,c.gcode_full.length>0]);
        }
        return segments;
    }''')
    assert sections[-1][0]==42 and sections[1][1]==1 and all(r[2] for r in sections),sections
    page.keyboard.press('Control+z')
    page.wait_for_function('text=>editor.text===text&&!editor.tables.length',arg=long_table)
    print('PASS long Markdown table across',len(sections),'pages, repeated header and G-code')
    put(page,'  Текст  ,слово.  $x  +  2$  ->  тест.')
    page.evaluate('writingTools.transform("cleanup")')
    page.locator('#writing-convert input[name=arrows]').check()
    page.locator('#writing-accept').click()
    assert page.evaluate('editor.text')=='  Текст, слово. $x  +  2$ → тест.'
    print('PASS Markdown, real pages, preservation of formulas and cleanup')
    page.evaluate('window.PeroI18n.select("en")')
    page.set_viewport_size({'width':390,'height':750})
    page.keyboard.press('Control+h')
    page.locator('#writing-find').fill('тест')
    page.wait_for_selector('.writing-results button')
    assert 'Match width' in page.locator('#writing-search').aria_snapshot()
    snap(page,'#writing-search',shots,'writing-search-en-small')
    page.keyboard.press('Escape')
    put(page,'```graph\ny = sin(x)\nx: -6..6\n```')
    page.evaluate('writingTools.transform("markdown")')
    page.locator('#writing-block-0').click()
    page.wait_for_selector('#writing-include-0:checked')
    snap(page,'#writing-convert',shots,'writing-graph-en-small')
    page.locator('#writing-width-0').fill('40')
    assert page.locator('#writing-include-0').is_disabled()
    assert page.locator('#writing-accept').is_disabled()
    page.keyboard.press('Escape')
    print('PASS narrow English UI')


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
            try:exercise(page,options.port,options.shots)
            finally:
                if errors:print('Browser errors:',errors)
            assert not errors
        finally:
            browser.close()
