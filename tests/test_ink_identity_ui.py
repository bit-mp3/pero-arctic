"""Verify real editing and autosave on the isolated, serial-disabled test app."""
import argparse
from playwright.sync_api import sync_playwright


def ids(book):
    return [i for start,n in zip(book['runs'][::2],book['runs'][1::2]) for i in range(start,start+n)]


def snapshot(page,split=False):
    page.wait_for_function('editor._displayText===editor.text')
    if split:
        page.wait_for_function('''splitWriter.child.editor._displayText===editor.text &&
          splitWriter.child.editor.text===editor.text &&
          JSON.stringify(editor.realism.ink_ids)===JSON.stringify(splitWriter.child.editor.realism.ink_ids)''')
    return page.evaluate('''async ()=>{
      await editor.flushCompilation();
      const state=editor.exportProjectState(),payload=editor.buildCompilePayload();
      if(JSON.stringify(payload.realism.ink_ids)!==JSON.stringify(state.realism.ink_ids))throw Error('map drift');
      payload.view_only=true;payload.editor_response=true;
      const result=await fetch('/api/compile-document',{method:'POST',
        headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}).then(r=>r.json());
      if(!result.success)throw Error(result.error||'compile');
      return {text:state.text,ids:state.realism.ink_ids,cycle:state.realism.variant_cycle||0,ink:result.editor_strokes};
    }''')


def position(page,at,left=False):
    page.evaluate('''([at,left])=>{
      const ed=left?splitWriter.child.editor:editor;
      ed.directInput.focus();ed.directInput.setSelectionRange(at,at);
    }''',[at,left])


def exercise(page,port):
    response=page.goto('http://127.0.0.1:'+str(port)+'/')
    assert response.headers.get('x-pero-isolated-test')=='1'
    page.wait_for_function('window.InkIdentity&&window.writingTools&&window.splitWriterReady&&window.compactReviewReady')
    text='аааа пара и пара\nбуква и пара'
    page.evaluate('''async text=>{
      const state=editor.exportProjectState();
      Object.assign(state,{text:'',fontId:'font_01',fontSize:5,pagePreset:'A4',pageWidth:210,pageHeight:297,
        images:[],formulas:[],graphs:[],sketches:[],tables:[],code_blocks:[],problemLayout:null});
      Object.assign(state.realism,{natural_typos:false,compact_lines:false,paragraph_styles:[],
        ink_studio:{loops:75,tails:50,mix:[{font_id:'font_02',percent:22}]}});
      delete state.realism.ink_ids;delete state.realism.variant_cycle;
      editor.importProjectState(state,false);
      editor.textInput.value=editor.directInput.value=editor.text=text;
      editor.history.undoStack=[];editor.history.redoStack=[];
      editor.triggerRecompile();await editor.flushCompilation();
    }''',text)
    first=snapshot(page)
    assert first['ink'] and ids(first['ids'])==list(range(len(text)))
    position(page,1)
    page.keyboard.insert_text('а')
    page.wait_for_function('editor.text.startsWith("ааааа")')
    typed=snapshot(page)
    assert ids(typed['ids'])==[0,len(text),*range(1,len(text))]
    page.keyboard.press('Backspace')
    page.wait_for_function('text=>editor.text===text',arg=text)
    removed=snapshot(page)
    assert removed['ink']==first['ink']
    page.evaluate('editor.history.undo()')
    assert snapshot(page)==typed
    page.evaluate('editor.history.redo()')
    assert snapshot(page)==removed
    print('PASS native repeated-character insertion, removal and both history directions')

    page.locator('#document-view-mode').select_option('split')
    page.wait_for_function('window.splitWriter?.child?.editor && window.splitWriter.enabled')
    assert snapshot(page,True)==removed
    position(page,2,True)
    page.keyboard.insert_text('а')
    page.wait_for_function('editor.text.startsWith("ааааа")')
    split=snapshot(page,True)
    assert ids(split['ids'])==[0,1,len(text)+1,*range(2,len(text))]
    assert page.evaluate('editor.history.undoStack.at(-1).kind')=='text'
    page.keyboard.press('Control+z')
    page.wait_for_function('text=>editor.text===text',arg=text)
    assert snapshot(page,True)==removed
    position(page,0,True)
    page.keyboard.press('Control+h')
    page.locator('#writing-find').fill('пара')
    page.wait_for_function('document.querySelectorAll(".writing-results button").length===3')
    page.locator('#writing-replace').fill('год')
    page.locator('#writing-replace-all').click()
    page.wait_for_function('editor.text.endsWith("год")')
    page.keyboard.press('Escape')
    replaced=snapshot(page,True)
    assert replaced['text']==text.replace('пара','год')
    for pos in [0,4,text.index('и'),text.index('буква'),text.rindex('и')]:
        target=len(text[:pos].replace('пара','год'))
        assert ids(replaced['ids'])[target]==pos
    page.evaluate('editor.history.undo()')
    assert snapshot(page,True)==removed
    page.evaluate('editor.history.redo()')
    assert snapshot(page,True)==replaced
    print('PASS split typing, undo, replace all, shared IDs and redo')

    page.locator('#ribbon-tab-check').click()
    page.locator('#refresh-letter-variants').click()
    page.wait_for_function('editor.realism.variant_cycle===1')
    refreshed=snapshot(page,True)
    assert refreshed['ids']==replaced['ids'] and refreshed['ink']!=replaced['ink']
    page.evaluate('editor.history.undo()')
    assert snapshot(page,True)==replaced
    page.evaluate('editor.history.redo()')
    assert snapshot(page,True)==refreshed
    page.evaluate('window.app.flushAutosave()')
    page.reload()
    page.wait_for_function('window.splitWriterReady&&window.editor?.text?.endsWith("год")')
    assert snapshot(page)==refreshed
    print('PASS refresh, full undo, autosave and backend roundtrip')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8898)
    options=parser.parse_args()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            page=browser.new_page(locale='ru-RU',viewport={'width':1366,'height':900})
            page.set_default_timeout(10000)
            page.add_init_script("if(window===top&&!sessionStorage.first){localStorage.setItem('pero-split-writer','off');sessionStorage.first='1';}")
            errors=[]
            page.on('pageerror',lambda error: errors.append(str(error)))
            try:exercise(page,options.port)
            finally:
                if errors:print('Browser errors:',errors)
            assert not errors
        finally:
            browser.close()
