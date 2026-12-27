"""Time a real canvas draw, then the authoritative response in both panes.

Run against the isolated serve_page_test.py instance with hardware disabled.
"""
import argparse
import json
from pathlib import Path
from statistics import median
from playwright.sync_api import sync_playwright


START=r'''async ()=>{
  const state=editor.exportProjectState();
  Object.assign(state,{text:'',pagePreset:'A4',pageWidth:210,pageHeight:297,showRedMargins:false,
    marginLeft:12,marginRight:12,marginTop:14,marginBottom:14,gridType:'none',
    fontId:'font_01',fontSize:5,lineSpacing:8,images:[],formulas:[],graphs:[],sketches:[],
    tables:[],code_blocks:[],problemLayout:null});
  state.gridSettings.writeOnLines=false;
  state.humanize={jitter_x:.8,jitter_y:1,jitter_rot:.6,slant_degrees:0,jitter_size:.5,waviness:.8};
  state.realism={paragraph_indent:0,hyphenation:true,error_rate:.005,strikethrough_style:'wavy',
      line_waviness:.4,line_curve_up_mm:0,line_curve_down_mm:0,left_jitter:.3,line_start_drift_mm:1.5,
      spacing_variation:.3,natural_typos:false,compact_lines:false,paragraph_styles:[],ink_studio:{}};
  editor.importProjectState(state,false);
  editor.activePageIdx=0;
  const line='Десять листов. Числа 12 и 34.';
  editor.textInput.value=editor.directInput.value=editor.text=Array(312).fill(line).join('\n');
  if(!await editor.compileDocument())throw Error('Initial layout failed');
  return editor.totalPages;
}'''


INSTALL=r'''()=>{
  const left=splitWriter.child.editor;
  const fetchReal=window.fetch,draw=left.ctx.fillText;
  window.fetch=async function(url,...args){
    if(!String(url).endsWith('/api/compile-document')||!window.inkTiming)return fetchReal.call(this,url,...args);
    const data=window.inkTiming;
    data.requests++;
    data.sent=performance.now()-data.start;
    const response=await fetchReal.call(this,url,...args);
    data.headers=performance.now()-data.start;
    return response;
  };
  left.ctx.fillText=function(text,...args){
    const result=draw.call(this,text,...args);
    const data=window.inkTiming;
    if(data&&!data.firstText&&text.startsWith(data.expected)){
      data.firstText=performance.now()-data.start;
      requestAnimationFrame(()=>requestAnimationFrame(()=>{data.frame=performance.now()-data.start;}));
    }
    return result;
  };
  return editor.text===left.text && editor._displayText===left._displayText;
}'''


KEY=r'''async index=>{
  const left=splitWriter.child.editor,input=left.directInput;
  input.focus();input.setSelectionRange(index,index);
  const data=window.inkTiming={start:performance.now(),expected:'я'.repeat(index+1)+'Десять',requests:0};
  input.ownerDocument.execCommand('insertText',false,'я');
  const target=left.text;
  if(!target.startsWith(data.expected))throw Error('Keystroke lost');
  while(!data.frame||editor._displayText!==target||left._displayText!==target){
    if(performance.now()-data.start>15000)throw Error('Timeout '+JSON.stringify(data));
    await new Promise(resolve=>setTimeout(resolve,5));
  }
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
  data.both=performance.now()-data.start;
  if(!await editor.flushCompilation())throw Error('Compile failed');
  if(editor.text!==target||input.value!==target||editor.directInput.value!==target||
     JSON.stringify(editor.realism.ink_ids)!==JSON.stringify(left.realism.ink_ids))throw Error('Split mismatch');
  if(!visualizer.gcode.length)throw Error('No current commands');
  delete window.inkTiming;
  return data;
}'''


def check_delayed_edits(page):
    """Interleave real Backspace, undo and key repeats with a held response."""
    page.evaluate(r'''()=>{
      const old=window.fetch,left=splitWriter.child.editor;
      const gate=window.gate={waits:0,requests:0,old:editor._displayText,commands:visualizer.gcode};
      const halt=new Promise(resolve=>gate.release=resolve);
      window.fetch=async function(url,...args){
        if(!String(url).endsWith('/api/compile-document'))return old.call(this,url,...args);
        const number=++gate.requests;
        const response=await old.call(this,url,...args);
        if(number===1){gate.waits++;await halt;}
        return response;
      };
      left.directInput.focus();left.directInput.setSelectionRange(0,0);
    }''')
    page.keyboard.insert_text('а')
    page.wait_for_function('window.gate.waits===1')
    page.keyboard.insert_text('б')
    page.keyboard.insert_text('в')
    page.keyboard.insert_text('г')
    page.keyboard.press('Backspace')
    page.keyboard.press('Backspace')
    page.wait_for_function('editor.text==="аб"+gate.old')
    page.wait_for_function('splitWriter.child.editor.regularTextBoxes.some(item=>item.ch.startsWith("абяяяяя"))')
    assert page.evaluate('''editor._displayText===gate.old && splitWriter.child.editor._displayText===gate.old &&
                            visualizer.gcode===gate.commands''')
    # Typing is grouped for 700 ms. The latest burst can include the final
    # timing sample, so use the actual pre-burst history snapshot.
    assert page.evaluate('''()=>{gate.before=editor.history.undoStack.at(-1);
        return gate.before.kind==='text' && gate.before.text!==editor.text;}''')
    page.keyboard.press('Control+z')
    page.wait_for_function('editor.text===gate.before.text&&splitWriter.child.editor.text===gate.before.text')
    assert page.evaluate('JSON.stringify(editor.realism.ink_ids)===JSON.stringify(gate.before.inkIds)')
    page.keyboard.press('Control+y')
    page.wait_for_function('editor.text==="аб"+gate.old&&splitWriter.child.editor.text===editor.text')
    page.evaluate('gate.release()')
    page.wait_for_function('editor._displayText===editor.text&&splitWriter.child.editor._displayText===editor.text')
    assert page.evaluate('editor.flushCompilation()')
    assert page.evaluate('''gate.requests===2 && editor.text===editor.directInput.value&&
           splitWriter.child.editor.directInput.value===editor.text&&visualizer.gcode.length>0&&
           JSON.stringify(editor.realism.ink_ids)===JSON.stringify(splitWriter.child.editor.realism.ink_ids)''')
    print('PASS delayed stale response, rapid input, Backspace, undo, redo and one final compile')


def exercise(page,port,verify=False):
    response=page.goto(f'http://127.0.0.1:{port}/')
    assert response.headers.get('x-pero-isolated-test')=='1'
    page.wait_for_function('window.splitWriterReady && window.sheetToolsReady && window.InkIdentity')
    assert page.evaluate(START)==10
    page.locator('#document-view-mode').select_option('split')
    page.wait_for_function('splitWriter.child?.editor?._displayText===editor.text')
    assert page.evaluate(INSTALL)
    samples=[page.evaluate(KEY,i) for i in range(5)]
    assert all(item['requests']==1 for item in samples),samples
    metrics=('sent','headers','firstText','frame','both')
    timings={field:round(median([s[field] for s in samples]),1) for field in metrics}
    print('10 pages, 5 edits, ms',timings,flush=True)
    if verify:
        assert all(s['firstText']<s['headers'] for s in samples)
        check_delayed_edits(page)
        # Reopening menus must not write a second copy of the same project.
        saves=[]
        def record(req):
            if req.url.endswith('/api/project/autosave') and req.method=='POST':
                saves.append(req.post_data_json)
        page.on('request',record)
        page.evaluate('app.flushAutosave()')
        assert saves and saves[-1]['text']==page.evaluate('editor.text')
        saves.clear()
        page.locator('#project-file-menu summary').click()
        page.keyboard.press('Escape')
        page.wait_for_timeout(1050)
        assert not saves, 'Opening File should not resave the document'
        page.evaluate('()=>{editor.marginTop+=1;editor.triggerRecompile();}')
        page.wait_for_timeout(1200)
        assert saves and saves[-1]['marginTop']==page.evaluate('editor.marginTop')
        print('PASS unchanged menu clicks skip autosave and an edited margin is saved')
    return {'pages':10,'edits':5,'median_ms':timings,
            'samples':[{field:round(s[field],2) for field in (*metrics,'requests')} for s in samples]}


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8898)
    parser.add_argument('--save',type=Path)
    parser.add_argument('--verify',action='store_true')
    args=parser.parse_args()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            page=browser.new_page(locale='ru-RU',viewport={'width':1440,'height':900})
            page.add_init_script("if(window===top)localStorage.setItem('pero-split-writer','off');")
            page.set_default_timeout(12000)
            errors=[]
            page.on('pageerror',lambda error: errors.append(str(error)))
            result=exercise(page,args.port,args.verify)
            assert not errors,errors
            if args.save:args.save.write_text(json.dumps(result,indent=2),encoding='utf-8')
        finally:
            browser.close()
