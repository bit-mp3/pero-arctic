"""Verify one layout per edit and matching page geometry in the two document panes."""

import argparse
from collections import Counter
import os
from pathlib import Path
from statistics import median
import subprocess
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright


def exercise(url, baseline):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            page.add_init_script("if (window === top) localStorage.setItem('pero-split-writer', 'off');")
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(url)
            page.wait_for_function('window.splitWriterReady && window.sheetToolsReady')
            page.evaluate(r"""async () => {
              editor.setPageSize(210, 297, 'A4');
              Object.assign(editor, {marginTop:14, marginBottom:14, marginLeft:12, marginRight:12,
                fontId:'font_01', fontSize:5, lineSpacing:8, activePageIdx:0, problemLayout:null});
              editor.gridSettings.writeOnLines=false;
              editor.setGridType('none');
              editor.realism.compact_lines=false;
              editor.realism.natural_typos=false;
              const sentence='Десять листов. Числа 12 и 34.';
              editor.textInput.value=editor.directInput.value=editor.text=Array(312).fill(sentence).join('\n');
              if (!await editor.compileDocument()) throw Error('Initial document did not compile');
            }""")
            assert page.evaluate('editor.totalPages') == 10
            requests = Counter()

            def count_request(request):
                if request.url.endswith('/api/compile-document'):
                    requests['writer' if request.frame.parent_frame else 'host'] += 1

            page.on('request', count_request)
            start = time.perf_counter()
            if baseline:
                page.locator('#open-text-editor').click()
            else:
                page.locator('#document-view-mode').select_option('writer')
            page.wait_for_function("document.querySelector('#split-writer-frame')?.contentWindow.embeddedWriterReady")
            opening = (time.perf_counter() - start) * 1000
            startup_requests = requests.copy()
            requests.clear()
            samples = []
            for index in range(5):
                samples.append(page.evaluate("""async index => {
                  const left=splitWriter.child.editor, input=left.directInput, start=performance.now();
                  input.focus();
                  input.setSelectionRange(index,index);
                  input.ownerDocument.execCommand('insertText',false,'я');
                  const target=left.text;
                  while(editor._displayText!==target || left._displayText!==target) {
                    if(performance.now()-start>20000) throw Error('The panes are out of sync');
                    await new Promise(resolve=>setTimeout(resolve,10));
                  }
                  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
                  return performance.now()-start;
                }""", index))
            print(f'Open {opening:.0f} ms {dict(startup_requests)}; '
                  f'five edits {median(samples):.0f} ms median {dict(requests)}', flush=True)
            if not baseline:
                assert startup_requests['writer'] == requests['writer'] == 0
                assert requests['host'] == len(samples), requests

            page.evaluate('editor.setPage(1)')
            page.wait_for_function("""splitWriter.child.editor.activePageIdx===1 &&
              splitWriter.child.editor.documentLines.length>0 &&
              splitWriter.child.editor.documentLines.every(line=>line.page===1)""")
            assert page.evaluate('editor.flushCompilation()')
            assert page.evaluate('visualizer.gcode.length > 0')

            if not baseline:
                page.evaluate("""() => {
                  const input=splitWriter.child.editor.directInput;
                  const line=splitWriter.child.editor.documentLines[0];
                  input.focus();
                  input.setSelectionRange(line.char_start,line.char_start+4);
                }""")
                page.wait_for_function('editor.selectionEnd - editor.selectionStart === 4')
                page.keyboard.press('Control+e')
                page.wait_for_function("""editor.documentLines.some(line=>line.alignment==='center') &&
                  splitWriter.child.editor.documentLines.some(line=>line.alignment==='center')""")
                assert page.evaluate('editor.flushCompilation()')
                page.locator('#document-view-mode').select_option('ink')
                page.evaluate("""() => {
                  editor.text+='\\nПроверка повторного открытия';
                  editor.triggerRecompile();
                }""")
                page.locator('#document-view-mode').select_option('writer')
                page.wait_for_function('splitWriter.child.editor._displayText===editor.text')
                assert requests['writer'] == 0, requests

            assert not errors, errors
        finally:
            browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--python', required=True, help='Python interpreter with the application dependencies')
    parser.add_argument('--baseline', type=Path, help='Compare a previous release by supplying its static directory')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    if args.baseline:
        if not (args.baseline / 'index.html').is_file():
            parser.error('The baseline must contain index.html')
        environment['PERO_PAGE_TEST_STATIC'] = str(args.baseline.resolve())
    with subprocess.Popen([args.python, str(root / 'tests' / 'serve_page_test.py')], cwd=root, env=environment,
                          stdout=subprocess.DEVNULL) as server:
        try:
            url = 'http://127.0.0.1:8894/'
            for attempt in range(120):
                try:
                    with urlopen(url, timeout=.4):
                        break
                except OSError:
                    if server.poll() is not None:
                        raise RuntimeError('Isolated server exited')
                    time.sleep(.25)
            else:
                raise RuntimeError('Isolated server not ready')
            exercise(url, bool(args.baseline))
        finally:
            server.terminate()
