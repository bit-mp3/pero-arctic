"""Import by drag and drop, paste and keyboard on both document panes."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright


def exercise(browser,lang,width,height,shots):
    page=browser.new_page(viewport=dict(width=width,height=height))
    page.set_default_timeout(6200)
    errors=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.on('dialog',lambda d: (errors.append(d.message),d.dismiss()))
    page.route('**/api/project/autosave*',lambda r:r.fulfill(json={'success':False}) if r.request.method=='GET' else r.continue_())
    wait=page.wait_for_function
    def paste(text,child=False):
        return page.evaluate("""({text,child})=>{
        const w=child?document.getElementById('split-writer-frame').contentWindow:window;
        const dt=new w.DataTransfer();dt.setData('text/plain',text);
        const ev=new w.ClipboardEvent('paste',{cancelable:true,bubbles:true,clipboardData:dt});
        const el=w.editor.directInput;el.setSelectionRange(1,4);
        el.dispatchEvent(ev);return ev.defaultPrevented;
        }""",dict(text=text,child=child))
    def drop(name,text,child=False,target='input'):
        return page.evaluate("""({name,text,child,target})=>{
          const w=child?document.getElementById('split-writer-frame').contentWindow:window;
          const dt=new w.DataTransfer();
          dt.items.add(new w.File([text],name,{type:'text/plain'}));
          const ev=new w.DragEvent('drop',{cancelable:true,bubbles:true,dataTransfer:dt});
          (target==='input'?w.editor.textInput:w.document.getElementById('main-nav')).dispatchEvent(ev);
          return ev.defaultPrevented;
        }""",dict(name=name,text=text,child=child,target=target))
    def capture(name):
        obj=page.locator('#incoming-source')
        obj.wait_for()
        check=obj.evaluate("""d=>[d.scrollWidth-d.clientWidth,d.querySelector('.tools-body').scrollWidth-d.querySelector('.tools-body').clientWidth,
            d.querySelector('footer').scrollWidth-d.clientWidth,Math.round(d.getBoundingClientRect().height-d.querySelector('footer').offsetTop-d.querySelector('footer').offsetHeight)]""")
        assert max(check)<4,check
        if shots:
            shots.mkdir(parents=True,exist_ok=True)
            obj.screenshot(path=str(shots/(name+'-'+lang+'.png')),animations='disabled')
    try:
        assert page.goto('http://127.0.0.1:8894/').headers.get('x-pero-isolated-test')=='1'
        wait('window.documentTools && window.editor?.fontId && window.writingTools && window.arcticImport && window.splitWriter')
        page.evaluate("""async lang=>{
          await app.sessionReady;window.PeroI18n.select(lang);
          const p=editor.exportProjectState();Object.assign(p,{text:'North',tables:[],images:[],graphs:[],formulas:[],sketches:[],problemLayout:null,codeBlocks:[],fontId:'font_01'});
          p.realism.paragraph_styles=[];p.realism.ink_studio={};editor.importProjectState(p,false);
          await editor.flushCompilation();
          await splitWriter.open('split');splitWriter.flush();
        }""",lang)
        wait('window.splitWriter?.child?.editor?.text==="North"')
        assert not paste('Plain words\nMore')
        assert not paste('\tfor x in values:\n\t\tprint(x)')
        assert not page.locator('#incoming-source').count()
        data='Материал\tРасход\tСтоимость\r\nБумага\t5 л.\t23,50\r\nЧернила\t4 мл\t30,00'
        assert paste(data)
        capture('paste')
        assert page.locator('#incoming-source table td').count()==9
        page.click('#inc-cells')
        wait("document.querySelector('.ts-status')?.textContent.includes('3 × 3')")
        page.click('#table-studio .ts-primary')
        wait('editor.tables.length===1')
        assert page.evaluate('editor.text==="North" && editor.tables[0].cells_data[2][1]==="4 мл"')
        assert paste('A\tB\n10\t20',True)
        page.click('#inc-text')
        wait(r"""editor.text==='NA\tB\n10\t20h' && splitWriter.child.editor.text===editor.text""")
        page.evaluate('editor.history.undo()')
        wait('editor.text==="North" && splitWriter.child.editor.text===editor.text')
        assert drop('units.tsv','a\tb\nc\td',True)
        wait("document.querySelector('.ts-status')?.textContent.includes('2 × 2')")
        page.keyboard.press('Escape')
        wait('!document.querySelector("dialog[open]")')
        assert drop('Notes.pdf','Not read in preview',False,'header')
        capture('pdf-menu')
        assert page.locator('#incoming-source .inc-choices button').count()==4
        page.uncheck('#inc-pics')
        page.click('#inc-dismiss')
        assert drop('Doc.md','# Title\nFirst **word**',True)
        page.click('#inc-markdown')
        page.locator('#writing-convert').wait_for()
        assert page.evaluate('editor.text.startsWith("# Title")')
        page.keyboard.press('Escape')
        wait('!document.querySelector("dialog[open]")')
        page.evaluate('editor.history.undo()')
        wait('editor.text==="North"')
        assert drop('hello.unknown','sample')
        page.locator('#incoming-source .tools-error').wait_for()
        page.keyboard.press('Escape')
        assert not errors,errors[:3]
        print('PASS',width,lang,'clipboard cells or plain text, split drop TSV/Markdown, undo, PDF options, unknown file')
    except Exception:
        print(errors[:3],page.evaluate("""[document.querySelector('dialog[open]')?.id,window.editor?.text?.slice(0,40),
          window.splitWriter?.child?.editor?.text?.slice(0,40),document.querySelector('dialog[open] footer')?.innerText]"""))
        raise
    finally:
        page.close()


if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--shots',type=Path)
    opt=args.parse_args()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            exercise(browser,'ru',1410,940,opt.shots)
            exercise(browser,'en',390,790,opt.shots)
        finally:
            browser.close()
