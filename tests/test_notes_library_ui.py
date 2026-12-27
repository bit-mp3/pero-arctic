"""Use a fresh isolated serve_page_test.py server. Never open a serial port."""
import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright
from test_technical_letters_ui import snap


def test(page, port, shots):
    base = 'http://127.0.0.1:'+str(port)
    response = page.goto(base+'/')
    assert response.headers.get('x-pero-isolated-test')=='1'
    page.wait_for_function('window.ArcticNotes && window.documentTools && window.splitWriter?.child?.editor && window.arcticOrigin')
    opening = page.evaluate('''async () => {
        PeroI18n.select('ru'); splitWriter.flush();
        const doc=editor.exportProjectState();doc.documentId=crypto.randomUUID();
        doc.pagePreset='A4';doc.pageWidth=210;doc.pageHeight=297;doc.gridType='squared';doc.fontId='font_01';
        doc.text='Физика. Законы движения\\n\\n' +
          'Для тела, движущегося по прямой, скорость равна изменению пути за единицу времени.\\n'+
          'Сила тяжести зависит от массы тела и ускорения свободного падения.\\n'+
          'Пример 1. Два груза соединены нитью. Определим ускорение каждого груза.';
        doc.images=[];doc.graphs=[];doc.tables=[];doc.formulas=[];doc.code_blocks=[];
        doc.sketches=[{id:'sample',page:0,x:35,y:105,width:65,height:26,orig_width:65,orig_height:26,
          min_x:0,min_y:0,color:'#163e70',line_width:1.25,wrap:true,wrap_margin:1,
          strokes:[[[0,24],[65,24]],[[3,23],[16,8],[42,8],[50,23],[3,23]],[[42,8],[58,8]],
            [[53,5],[58,8],[53,11]],[[15,8],[24,0]],[[26,22],[26,1]],[[22,4],[26,1],[30,4]]]}];
        Object.assign(doc.gridSettings,{writeOnLines:true,cellMm:5.5,rowStride:1,firstRule:3,
          gridOrigin:{column:2,row:5,pitch:5.5,width:210,height:297}});
        editor.importProjectState(doc,false);await editor.flushCompilation();
        return {id:editor.documentId,text:editor.text,origin:editor.gridSettings.gridOrigin};
    }''')
    original=opening['text']
    first_title='Механика. Вариант 2'
    second_title='Механика. Практика'

    def open_tool():
        page.locator('#ast-open').click()
        page.locator('#ast-notes').click()
        page.locator('#nl-save:enabled').wait_for()
        page.wait_for_function("document.querySelector('#nl-list')?.getAttribute('aria-busy')==null")

    def ready():
        page.locator('#nl-open:visible').wait_for()
        page.wait_for_function("!document.querySelector('#ast-notes-library .tools-body')?.inert")
        page.wait_for_function("document.querySelector('#nl-page')?.naturalWidth>0")

    def close():
        page.locator('#ast-notes-library header button').click()
        page.locator('#ast-notes-library').wait_for(state='detached')

    def search(value):
        page.locator('#nl-find').fill(value)
        page.locator('#nl-find').press('Enter')

    def rename_or_copy(command,name):
        ready()
        page.locator('#nl-'+command).click()
        page.locator('#nl-edit-title').fill(name)
        page.locator('#nl-confirm').click()
        page.wait_for_function("s=>document.querySelector('#nl-selected-title')?.textContent===s",arg=name)
        ready()

    open_tool()
    assert 'Поиск по названию' in page.locator('#ast-notes-library').aria_snapshot()
    assert page.locator('#nl-list button').count()==0, 'Use a fresh isolated server for this test.'
    page.locator('#nl-title').fill(first_title)
    page.locator('#nl-save').click()
    ready()
    assert page.locator('#nl-versions').input_value()=='1'
    assert page.locator('#nl-selected-title').inner_text()==first_title
    assert page.locator('#nl-list button').count()==1
    page.locator('#nl-save').click()
    page.locator('#ast-notes-library .ast-notice').get_by_text('Изменений нет.').wait_for()
    close()
    new_text=original+'\n\nВторой пример. Модуль ускорения равен отношению силы к массе.'
    page.evaluate('''async value=>{
        const child=splitWriter.child.editor;
        const field=child.directInput||child.textInput;
        field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));
        splitWriter.flush();await editor.flushCompilation();
    }''',new_text)
    assert page.evaluate('editor.text')==new_text
    open_tool()
    ready()
    page.locator('#nl-save').click()
    page.wait_for_function("document.querySelector('#nl-versions')?.value==='2'")
    ready()
    assert 'Модуль ускорения' in page.locator('#nl-excerpt').inner_text()
    rename_or_copy('copy','Самостоятельная работа')
    rename_or_copy('copy','Проект отчёта')
    assert page.locator('#nl-list button').count()==3
    page.locator('#nl-list button').filter(has_text=first_title).click()
    ready()
    rename_or_copy('rename',second_title)
    assert page.locator('#nl-versions').input_value()=='3'
    assert page.locator('#nl-list button').count()==3
    assert page.evaluate('editor.documentId')==opening['id']
    snap(page,'#ast-notes-library',shots,'notes-library')
    print('PASS Russian UI, empty library, full split-editor save, deduplication, versions, copy and rename')

    search('ПРАКТИКА')
    page.wait_for_function("document.querySelectorAll('#nl-list button').length===1")
    ready()
    search('УСКОРЕНИЯ')
    page.wait_for_function("document.querySelectorAll('#nl-list button').length===3")
    ready()
    search('Лабораторная №1562')
    page.get_by_text('Ничего не найдено',exact=True).wait_for()
    assert not page.locator('#nl-open').is_visible()
    search(second_title)
    ready()
    page.locator('#nl-versions').select_option(value='1')
    page.wait_for_function("document.querySelector('#nl-selected-title')?.textContent==='Механика. Вариант 2'")
    ready()
    assert 'Модуль ускорения' not in page.locator('#nl-excerpt').inner_text()
    assert page.locator('#nl-rename').is_hidden()
    with page.expect_download() as save:
        page.locator('#nl-export').click()
    exported=json.loads(save.value.path().read_text(encoding='utf-8'))
    assert exported['text']==original and exported['gridSettings']['gridOrigin']==opening['origin']
    assert 'uiSettings' not in exported and exported['sketches'][0]['id']=='sample'
    page.locator('#nl-open').click()
    assert 'Ctrl+Z' in page.locator('.nl-confirm').inner_text()
    page.locator('#nl-cancel').click()
    assert page.evaluate('editor.text')==new_text
    close()
    print('PASS title and full-text search, no match state, previous revision, project export and cancel')

    unsaved=page.evaluate('''async ()=>{
        const state=editor.exportProjectState();state.documentId=crypto.randomUUID();state.text='Мои несохранённые правки';
        state.sketches=[];state.gridType='none';state.gridSettings={};
        editor.importProjectState(state,false);await editor.flushCompilation();
        document.querySelector('#cfg-feed').value='1500';
        return {id:editor.documentId,text:editor.text};
    }''')
    open_tool()
    search(second_title)
    ready()
    page.locator('#nl-versions').select_option(value='1')
    ready()
    def fail_snapshot(route):
        if route.request.method=='POST' and route.request.post_data_json.get('label')=='Перед открытием записи':
            route.fulfill(status=503,json={'success':False})
        else:
            route.continue_()
    page.route('**/api/document/history',fail_snapshot)
    page.locator('#nl-open').click()
    page.locator('#nl-confirm').click()
    page.locator('#ast-notes-library .tools-error').wait_for()
    assert page.evaluate('editor.documentId')==unsaved['id'] and page.evaluate('editor.text')==unsaved['text']
    page.unroute('**/api/document/history',fail_snapshot)
    page.locator('#nl-confirm').click()
    page.locator('#ast-notes-library').wait_for(state='detached')
    page.wait_for_function('s=>editor.text===s && splitWriter.child.editor.text===s',arg=original)
    assert page.evaluate('editor.documentId')==opening['id']
    assert page.evaluate('editor.gridSettings.gridOrigin')==opening['origin']
    assert page.evaluate("editor.buildCompilePayload().page.grid_zero")==dict(pitch=5.5,column=2,row=5)
    assert page.locator('#cfg-feed').input_value()=='1500'
    assert page.evaluate('editor.sketches.length')==1
    page.evaluate('editor.history.undo()')
    page.wait_for_function("s=>editor.documentId===s.id&&editor.text===s.text&&splitWriter.child.editor.text===s.text",arg=unsaved)
    assert page.evaluate('editor.sketches.length')==0
    page.evaluate('editor.history.redo()')
    page.wait_for_function('s=>editor.text===s&&splitWriter.child.editor.text===s',arg=original)
    print('PASS failed snapshot guards current state, successful open, grid zero and device setting isolation, undo/redo')

    page.emulate_media(color_scheme='dark')
    page.evaluate("window.PeroI18n.select('en')")
    open_tool()
    ready()
    assert 'Current document title' in page.locator('#ast-notes-library').aria_snapshot()
    assert '1 of 3' in page.locator('#nl-active').inner_text()
    colors=page.evaluate('''() => ['#nl-title','#nl-excerpt','#nl-versions','.nl-entry strong'].map(s=>
      getComputedStyle(document.querySelector(s)).color)''')
    assert all(c=='rgb(238, 244, 250)' for c in colors),colors
    snap(page,'#ast-notes-library',shots,'notes-library-dark')
    page.set_viewport_size(dict(width=390,height=750))
    snap(page,'#ast-notes-library',shots,'notes-library-mobile')
    page.locator('#nl-open').click()
    page.locator('#nl-confirm').scroll_into_view_if_needed()
    snap(page,'#ast-notes-library',shots,'notes-confirm-mobile')
    page.locator('#nl-cancel').click()
    page.locator('#nl-title').fill('Optics')
    page.locator('#nl-new').click()
    page.wait_for_function("document.querySelector('#nl-selected-title')?.textContent==='Optics'")
    ready()
    assert page.locator('#nl-list button').count()==4
    assert page.locator('#nl-versions').input_value()=='1'
    assert page.evaluate('editor.documentId')==opening['id']
    assert page.locator('#nl-title').input_value()==second_title
    with page.expect_download() as save:
        page.locator('#nl-export').click()
    copy=json.loads(save.value.path().read_text(encoding='utf-8'))
    assert copy['documentId']!=opening['id'] and copy['text']==original
    close()
    print('PASS English dark and narrow UI, keyboard-labelled controls, earlier version as independent named entry')

    page.evaluate('''async ()=>{await window.app.flushAutosave();localStorage.removeItem('arctic.note.current');}''')
    page.reload()
    page.wait_for_function('window.ArcticNotes && window.documentTools && window.splitWriter?.child?.editor && window.arcticOrigin')
    page.evaluate("window.PeroI18n.select('en')")
    assert page.evaluate('editor.documentId')==opening['id']
    open_tool()
    ready()
    assert page.locator('#nl-title').input_value()==second_title
    head=page.request.post(base+'/api/document/notes',data={'action':'list','documentId':opening['id']}).json()['entries'][0]
    request={'action':'rename','title':'Изменено в другом окне',**{k:head[k] for k in ('id','version','key')}}
    other=page.request.post(base+'/api/document/notes',data=request).json()
    assert other['success'] and other['note']['version']==4
    page.locator('#nl-save').click()
    page.get_by_text('A different version exists.',exact=False).wait_for()
    assert page.evaluate('editor.text')==original
    assert page.request.post(base+'/api/document/notes',data={'action':'versions','id':head['id']}).json()['count']==4
    close()
    print('PASS library link after storage loss and concurrent revision guard')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8898)
    parser.add_argument('--shots',type=Path)
    options=parser.parse_args()
    if options.shots:options.shots.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            page=browser.new_page(locale='ru-RU',viewport={'width':1366,'height':1000},color_scheme='light')
            page.set_default_timeout(6000)
            errors=[]
            page.on('pageerror',lambda error: errors.append(str(error)))
            try:test(page,options.port,options.shots)
            finally:
                if errors:print('Browser errors:',errors)
            assert not errors
        finally:
            browser.close()
