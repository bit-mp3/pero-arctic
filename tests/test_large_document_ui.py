"""Time opening a project or Word file and changing pages through the real UI.
Run with serve_page_test.py. The app must return the isolated-test header.
"""
import argparse
from io import BytesIO
import json
from pathlib import Path
from statistics import median
from zipfile import ZipFile, ZIP_DEFLATED

from playwright.sync_api import sync_playwright
from test_split_latency_ui import START

WAIT = r"""async ({idx,expected})=>{
    const start=window.startAt;
    const matches=ed=>ed.activePageIdx===idx && ed.text.includes(expected) &&
        ed._displayText===ed.text && ed.renderedStrokes.length && ed.documentLines.length &&
        ed.documentLines.every(l=>l.page===idx);
    const frame=()=>new Promise(requestAnimationFrame);
    let visual=0;
    for(;;){
        const err = document.querySelector('#document-compile-error:not([hidden])');
        if(err)throw Error(err.textContent);
        if(performance.now()-start>45000) {
            const status=ed=>[ed.activePageIdx,ed._displayText?.length,ed.text.length,ed.documentLines[0]?.page,
                ed.documentLines.length,ed.renderedStrokes.length,!!ed._compilePromise,ed._compileDirty];
            throw Error('Both panes did not reach '+idx+' '+JSON.stringify([status(editor),status(splitWriter.child.editor)]));
        }
        if(matches(editor)&&matches(splitWriter.child.editor)){
            await frame();
            if(matches(editor)&&matches(splitWriter.child.editor)){visual=performance.now()-start;break;}
        }
        await frame();
    }
    const complete=await Promise.race([
        editor.flushCompilation(),
        new Promise(resolve=>setTimeout(()=>resolve('late'),20000))
    ]);
    if(complete==='late') throw Error('Compilation stuck at '+idx+' '+JSON.stringify(
        [editor._compileDirty,editor._compileQueued,editor._pagePreviewRevision,editor.activePageIdx,
         splitWriter.child.editor.activePageIdx,visualizer.simulationPageKey]));
    if(!complete)throw Error('Failed to compile');
    await frame();
    if(!matches(editor)||!matches(splitWriter.child.editor))throw Error('Pane changed after response');
    if(visualizer.simulationPageKey!==editor.documentId+':'+idx||!visualizer.gcode.length)
        throw Error('Stale or empty print data for page '+idx);
    const ready=performance.now()-start;
    const bytes=new TextEncoder().encode(JSON.stringify([editor.renderedStrokes,editor.documentLines,
        visualizer.strokes,visualizer.gcode]));
    const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))]
        .map(n=>n.toString(16).padStart(2,'0')).join('');
    return {visible:Math.round(visual),ready:Math.round(ready),page:idx,hash:digest,total:editor.totalPages};
}"""


def word(text):
    buf = BytesIO()
    with ZipFile(buf, 'w', ZIP_DEFLATED) as z:
        paragraphs = ''.join(f'<w:p><w:r><w:t>{row}</w:t></w:r></w:p>' for row in text.splitlines())
        z.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   '<w:body>'+paragraphs+'</w:body></w:document>')
    return buf.getvalue()


def rapid_turns(page, expected, before):
    # A running simulation must keep its own commands while the reader
    # jumps back and forth. This sets only the UI lock in an isolated test.
    page.evaluate("""() => {
        window.savedJob = {data:visualizer.gcode, key:visualizer.simulationPageKey};
        visualizer._dispatchingPrint = true;
        for (const idx of [1,3,2,4,0,3,1]) editor.setPage(idx);
    }""")
    page.wait_for_function("!editor._compilePromise && visualizer.pendingPageKey===editor.documentId+':1'",
                           timeout=15000)
    assert page.evaluate("""() => {
        const locked = visualizer.gcode === savedJob.data && visualizer.simulationPageKey === savedJob.key;
        visualizer._dispatchingPrint = false;
        visualizer.showPendingSimulation();
        window.startAt = performance.now();
        return locked && document.querySelectorAll('.sheet-chip[aria-current="page"]').length===1;
    }""")
    result = page.evaluate(WAIT,dict(idx=1,expected=expected))
    assert result['hash'] == before[1], 'Rapid turns replaced the requested page'
    page.evaluate("""async () => {
        const canvas=document.createElement('canvas'), ctx=canvas.getContext('2d');
        canvas.width=180; canvas.height=90;
        ctx.fillStyle='white';ctx.fillRect(0,0,180,90);
        ctx.fillStyle='black';ctx.fillRect(30,20,110,30);
        const bitmap=canvas.toDataURL(), img=new Image();
        img.src=bitmap; await img.decode();
        editor.addImage(img,bitmap,20,40,0);
        const item=editor.images.at(-1);
        item.cutout=false;
        if(!await editor.flushCompilation())throw Error('Image placement failed');
    }""")
    frames=[]
    def record(req):
        if req.url.endswith('/api/compile-document'):
            payload=req.post_data_json
            if payload.get('images'):
                frames.append((payload['active_page_idx'], bool(payload['images'][0].get('base64'))))
    page.on('request',record)
    results=[]
    for idx in (0,1,2,0):
        page.evaluate('idx=>{window.startAt=performance.now();editor.setPage(idx)}',idx)
        data = page.evaluate(WAIT,dict(idx=idx,expected=expected))
        results.append(data['hash'])
        assert page.evaluate('editor._imageStrokeRange[1]>editor._imageStrokeRange[0]') == (idx==0)
    assert results[0] == results[3]
    assert all(active==0 if included else active!=0 for active,included in frames), frames
    assert {active for active,included in frames} == {0,1,2},frames
    assert page.evaluate("""()=>{
        const a=editor.buildCompilePayload(),image=a.images[0];
        image.base64='X'.repeat(2500000);
        const key=editor.pagePreviewKey(a);
        image.base64='Y'.repeat(2500000);
        return !!key && key!==editor.pagePreviewKey(a);
    }""")
    print('PASS rapid turns, active job isolation and per-sheet image data',flush=True)


def bench(browser, port, kind, n, turns, verify=False):
    with browser.new_context(viewport={'width':1366,'height':768},locale='ru-RU') as context:
        page=context.new_page()
        page.set_default_timeout(100000)
        errors=[]
        page.on('pageerror',lambda e: (errors.append(str(e)),print('PAGE ERROR',str(e)[:160],flush=True)))
        page.on('console',lambda msg: print('CONSOLE', msg.text[:190], flush=True) if msg.type == 'error' else None)
        page.on('dialog',lambda d: (errors.append(d.message) if 'успешно' not in d.message else None,d.dismiss()))
        def check(route):
            if route.request.method=='GET':
                route.fulfill(json={'success':False})
            else:
                route.continue_()
        context.route('**/api/project/autosave*',check)
        response=page.goto(f'http://127.0.0.1:{port}/')
        assert response.headers.get('x-pero-isolated-test')=='1'
        page.wait_for_function('window.splitWriterReady && window.sheetToolsReady && window.InkIdentity')
        page.evaluate('app.sessionReady')
        page.locator('#document-view-mode').select_option('split')
        page.wait_for_function('window.splitWriter.child')
        config=page.evaluate(START.split('  editor.importProjectState')[0]+
                "  state.realism.layout_seed=1777;state.documentId='speed-test';return state;}")
        config['realism']['compact_lines']=kind=='compact'
        text='\n'.join(f'{i+1}. Выберите почерк и проверьте, как работает печать. На листе размещается текст в несколько строк. Это пример из конспекта для проверки страниц.' for i in range(n))
        if kind in ('short','compact'):
            text='\n'.join('Десять листов. Числа 12 и 34.' for _ in range(n))
        expected=text[4:22]
        requests=[]
        page.on('requestfailed',lambda r:print('Request failed', r.url.split('/')[-1][:60], r.failure, flush=True))
        page.on('request',lambda r:requests.append(r.url) if r.url.endswith('/api/compile-document') else None)
        page.evaluate("""async config=>{ editor.importProjectState(config,false);await editor.flushCompilation(); }""",config)
        page.wait_for_timeout(250)
        if kind=='word':
            import base64
            data=base64.b64encode(word(text)).decode('ascii')
            page.evaluate("""(data)=>{window.sourceFile=new File([Uint8Array.from(atob(data),c=>c.charCodeAt(0))],
                        'speed.docx',{type:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'})}""",data)
            requests.clear()
            page.evaluate("""()=>{window.startAt=performance.now();window.importing=editor.uploadDocument(sourceFile,
                      {keepWordStyles:true,includeImages:true});}""")
            page.locator('#wfi-apply').click(timeout=15000)
            page.evaluate("window.importing")
        else:
            config['text']=text
            data=json.dumps(config,ensure_ascii=False).encode()
            page.locator('#project-file-menu summary').click()
            with page.expect_file_chooser() as picker:
                page.locator('#btn-load-project').click()
            requests.clear()
            page.evaluate('window.startAt=performance.now()')
            picker.value.set_files({'name':'test.kxplot','mimeType':'application/json','buffer':data})
        def sample(i):
            data=page.evaluate(WAIT,dict(idx=i,expected=expected))
            data['requested']=len(requests)
            requests.clear()
            return data
        opened=sample(0)
        total=opened['total']
        assert total>4,total
        print(kind,n,len(text),total,'pages open ms',opened['ready'],'requests',opened['requested'],flush=True)
        indexes=[1,2,3,min(7,total-2),0,1,2,0,min(7,total-2),total//2,total//2+1,0]
        samples=[]
        by_idx={0:opened['hash']}
        for idx in indexes[:turns]:
            page.evaluate("""idx=>{window.startAt=performance.now();
                        document.querySelectorAll('#sheet-carousel-items .sheet-chip')[idx].click()}""",idx)
            result=sample(idx)
            assert result['hash']==by_idx.setdefault(idx,result['hash']),idx
            samples.append(result)
            print(idx,result['visible'],result['ready'],result['requested'],flush=True)
        if verify and kind=='project':
            rapid_turns(page, expected, by_idx)
        assert not errors,errors[:2]
        print('median (visible,ready)',*(median(s[f] for s in samples) for f in ('visible','ready')),flush=True)
        return dict(open=opened,turns=samples)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8894)
    parser.add_argument('--turns',type=int,default=8)
    parser.add_argument('--save',type=Path)
    parser.add_argument('--verify',action='store_true')
    parser.add_argument('--cases',nargs='+',default=['short:312','project:260','word:260'])
    args=parser.parse_args()
    out={}
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            for case in args.cases:
                kind,lines=case.split(':')
                out[case]=bench(browser,args.port,kind,int(lines),args.turns,args.verify)
                if args.save:
                    args.save.write_text(json.dumps(out,indent=2),encoding='utf8')
        finally:
            browser.close()
