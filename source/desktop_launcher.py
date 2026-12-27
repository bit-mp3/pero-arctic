"""Desktop entry point for Arctic."""
import asyncio
import ctypes
import json
import os
from pathlib import Path
import sys
import threading
import traceback


def load_backend():
    import app
    return app


def configure_backend(backend, data, resources, *, self_test):
    backend.disable_physical = bool(self_test)
    if self_test:
        # Native packaging checks must never open a physical serial port.
        def test_connection(*args, **kwargs):
            backend.serial_engine.last_error = 'Проверка сборки: подключение к устройствам отключено.'
            return False
        backend.serial_engine.connect = test_connection
        backend.SerialEngine.list_ports = staticmethod(lambda: [])

    user_fonts = data / 'user_fonts'
    user_fonts.mkdir(exist_ok=True)
    autosave = data / 'autosave_project.json'
    backend.USER_FONTS_DIR = str(user_fonts)
    backend.font_engine = backend.FontEngine(backend.FONTS_DIR, str(user_fonts))
    backend.AUTOSAVE_FILE = str(autosave)
    backend.PREFERENCES_FILE = str(data / 'appearance.json')


def language(data=None, *, self_test=False):
    from release_updates import read_interface_language
    if data is None:
        data = Path(os.environ['LOCALAPPDATA']) / 'PeroArctic'
    return read_interface_language(data, 'ru' if self_test else None)


def main():
    self_test = '--self-test' in sys.argv
    preview = getattr(sys, 'frozen', False) and Path(sys.executable).with_name('Precision.preview').is_file()
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Pero.Arctic.Precision' if preview else 'Pero.Arctic.Desktop')
    # The self-check must be able to run while the user's Arctic window is open.
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex_name = 'Local\\PeroArctic-' + os.environ.get('USERNAME', 'user')
    if preview:
        mutex_name += '-precision'
    if self_test:
        mutex_name += '-selftest'
    mutex = kernel.CreateMutexW(None, False, mutex_name)
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == 183:
        if language() == 'en':
            ctypes.windll.user32.MessageBoxW(0, 'Pero is already running. Open its window from the taskbar.', 'Pero', 64)
        else:
            ctypes.windll.user32.MessageBoxW(0, '«Перо» уже запущено. Откройте существующее окно на панели задач.', 'Перо', 64)
        return
    local_data = Path(os.environ['LOCALAPPDATA'])
    if self_test:
        data = Path(os.environ.get('PERO_ARCTIC_TEST_DATA') or local_data / 'PeroArctic-SelfTest')
    else:
        data = local_data / ('PeroArcticPrecision' if preview else 'PeroArctic')
    data.mkdir(parents=True, exist_ok=True)
    log = open(data / 'application.log', 'a', encoding='utf-8', buffering=1)
    sys.stdout = sys.stderr = log
    if '--no-browser' not in sys.argv:
        sys.argv.append('--no-browser')
    backend = load_backend()
    backend.desktop_language = lambda: language(data, self_test=self_test)

    def label(ru, en):
        return en if backend.desktop_language() == 'en' else ru
    resources = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))
    configure_backend(backend, data, resources, self_test=self_test)
    loop = asyncio.new_event_loop()
    ready = threading.Event()
    state = {}
    async def serve():
        from aiohttp import web
        runner = web.AppRunner(backend.make_app())
        await runner.setup()
        site = web.TCPSite(runner, '127.0.0.1', 0)
        await site.start()
        state['runner'] = runner
        state['url'] = 'http://127.0.0.1:' + str(site._server.sockets[0].getsockname()[1])
    def server_thread():
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(serve())
        except Exception:
            state['error'] = traceback.format_exc()
        finally:
            ready.set()
        if 'error' not in state:
            loop.run_forever()
    thread = threading.Thread(target=server_thread, daemon=True)
    thread.start()
    if not ready.wait(60) or 'error' in state:
        raise RuntimeError(state.get('error', 'Server startup timed out'))
    (data / 'runtime.json').write_text(json.dumps({'url': state['url'], 'pid': os.getpid()}), encoding='utf-8')
    import webview
    webview.settings['ALLOW_DOWNLOADS'] = True
    title = label('Перо • Arctic', 'Pero • Arctic') + (' Studio Preview' if preview else '')
    window = webview.create_window(title, state['url'], width=1440, height=960,
                                  min_size=(1000, 700), hidden=self_test)

    def save_workshop(font=None, language=None):
        """Explicit local save; no uploads, arbitrary paths or access to other data."""
        import zipfile
        try:
            chosen=window.create_file_dialog(webview.FileDialog.SAVE, save_filename=label('Перо - мастерская для друга.zip', 'Pero - workshop.zip'), file_types=('ZIP (*.zip)',))
            if not chosen:return {'cancelled':True}
            target=Path(chosen[0] if isinstance(chosen,(list,tuple)) else chosen)
            if target.suffix.lower()!='.zip':target=target.with_suffix('.zip')
            html=(resources/'static'/'handwriting_studio.html').read_text(encoding='utf-8')
            if isinstance(language, str) and len(language) == 2 and language.isascii() and language.islower() and language.isalpha():
                html=html.replace('</head>', '<script>window.PERO_SHARED_LANGUAGE=' + json.dumps(language) + ';</script></head>', 1)
            if font is not None:
                font=backend.FontEngine.normalize_font(font)
                payload=json.dumps(font,ensure_ascii=False).replace('<','\\u003c')
                html=html.replace('</head>','<script>window.PERO_SHARED_FONT='+payload+';</script></head>',1)
            # Use a sibling temporary file so an interrupted save leaves the old archive intact.
            import tempfile
            temporary=None
            try:
                with tempfile.NamedTemporaryFile(dir=target.parent,suffix='.tmp',delete=False) as f:temporary=Path(f.name)
                with zipfile.ZipFile(temporary,'w',zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr(label('Перо - мастерская.html', 'Pero - workshop.html'), html)
                    archive.writestr(label('Как открыть.txt', 'Getting started.txt'), label(
                        'Откройте HTML в браузере. Интернет не нужен. Скачивайте JSON для резервной копии и импорта в Перо.',
                        'Open the HTML file in a browser. No internet connection is needed. Download the JSON file for backups and import into Pero.'))
                    if font is not None:archive.writestr(label('Почерк.json', 'Handwriting.json'),json.dumps(font,ensure_ascii=False,indent=2))
                temporary.replace(target)
            finally:
                if temporary:temporary.unlink(missing_ok=True)
            return {'path':str(target)}
        except Exception as exc:return {'error':str(exc)}
    window.expose(save_workshop)
    import studio_settings
    studio_settings.install_taskbar(window, self_test=self_test)

    import release_updates
    release_updates.install(window, state['url'], backend, data, resources, self_test=self_test)

    import text_editor_service
    text_editor_service.configure_native(webview,state['url'],backend)
    close_state={'saving':False,'allowed':False}
    def save_and_close():
        try:
            # The last glyph may not have been followed by a character change.
            # Wait for the acknowledged save before tearing down the WebView.
            import time
            window.evaluate_js("""(() => {
                window.peroFontCloseResult = null;
                Promise.resolve(window.fontBuilder?.checkpointAutosave?.() ?? true)
                    .then(ok => {window.peroFontCloseResult = !!ok;})
                    .catch(() => {window.peroFontCloseResult = false;});
                return true;
            })()""")
            for _ in range(150):
                font_saved = window.evaluate_js("window.peroFontCloseResult")
                if font_saved is not None:
                    break
                time.sleep(.05)
            if not font_saved:
                raise RuntimeError('Не удалось сохранить последнюю букву.')
            raw=window.evaluate_js("JSON.stringify(window.fontToolbarReady && window.editor ? window.editor.exportProjectState() : null)")
            project=json.loads(raw) if isinstance(raw,str) else raw
            if isinstance(project,dict):
                backend.save_project_state(project)
                if hasattr(backend,'document_store'):
                    try:backend.document_store.snapshot(project,'При закрытии')
                    except Exception as exc:backend.serial_engine.log('Снимок истории не сохранён: '+str(exc),'warning')
            close_state['allowed']=True
            if not self_test:
                text_editor_service.close_children()
                window.destroy()
        except Exception:
            traceback.print_exc()
            close_state['saving']=False
            if not self_test:
                window.create_confirmation_dialog(label('Не удалось сохранить', 'Save failed'), label(
                    'Не удалось сохранить текущий проект и настройки. Окно останется открытым. Повторите сохранение.',
                    'Could not save your project and settings. The window will stay open. Try saving again.'))
    def closing():
        if close_state['allowed']:return
        if (backend.serial_engine.is_streaming or backend.job_session.phase == 'running'
                or backend.device_driver.active or backend.plot_bridge.active):
            window.create_confirmation_dialog(label('Печать продолжается', 'Printing in progress'), label(
                'Сначала остановите печать кнопкой «Стоп» в приложении. Окно останется открытым.',
                'Click “Stop” in the app to stop printing first. The window will stay open.'))
            return False
        if not close_state['saving']:
            close_state['saving']=True
            # Native closing runs on the UI thread. Save off-thread, then close
            # again; evaluating JavaScript synchronously here deadlocks WebView.
            threading.Thread(target=save_and_close,daemon=True).start()
        return False
    window.events.closing += closing
    def ui_test():
        if not self_test:
            return
        import time
        for _ in range(60):
            try:
                result = window.evaluate_js("""JSON.stringify({
                    title:document.title, ready:document.readyState,
                    uiLanguage:document.getElementById('interface-language')?.value,
                    alarmLabel:document.getElementById('btn-unlock-print')?.textContent,
                    buttons:document.querySelectorAll('button').length,
                    restored:window.app?.sessionRestored,
                    indent:window.editor?.realism?.paragraph_indent,
                    paper:window.editor?.pagePreset, strokes:window.editor?.renderedStrokes?.length,
                    toolsReady:!!window.imageToolsReady, compactReady:!!window.compactReviewReady,
                    materialReady:typeof window.materialPalette==='function',
                    splitReady:!!window.splitWriterReady,
                    splitEnabled:!!window.splitWriter?.enabled, pairedReady:!!window.splitWriter?.child,
                    autosave:!!window.fontBuilder?.checkpointAutosave,
                    alphabetCount:document.getElementById('builder-language')?.options.length,
                    alphabetLanguage:window.peroAlphabetLinked && window.fontBuilder?.alphabet?.id,
                    guideReady:!!window.workshopGuideReady,
                    toolIds:window.arcticTools?.list?.().map(t=>t.id),
                    updates:document.getElementById('updates-open')?.dataset.current,
                    ports:Array.from(document.querySelectorAll('#port-select option')).map(x=>x.value)
                })""")
                parsed = json.loads(result)
                if (parsed['ready'] == 'complete' and parsed['buttons'] > 5
                        and 'restored' in parsed and parsed.get('strokes') and parsed.get('autosave')
                        and parsed.get('toolsReady') and parsed.get('compactReady')
                        and parsed.get('materialReady') and parsed.get('splitReady')
                        and parsed.get('alphabetCount') and parsed.get('alphabetLanguage')
                        and parsed.get('guideReady') and parsed.get('updates')
                        and (not parsed.get('splitEnabled') or parsed.get('pairedReady'))):
                    parsed['fileVersion'] = release_updates.file_version(resources/'version_info.txt')
                    (data / 'ui-test.json').write_text(json.dumps(parsed, ensure_ascii=False), encoding='utf-8')
                    break
            except Exception:
                pass
            time.sleep(0.5)
        # Leave a short window for an independent API smoke test.
        time.sleep(15)
        try:
            window.evaluate_js("""(() => {
                window.editor.realism.paragraph_indent = 9.5;
                window.editor.marginTop = 2;
                const builder = window.fontBuilder;
                builder.setAlphabet('tr');
                window.PeroI18n.select('en');
                builder.fontData = {id:'user_font_fixture',is_user:true,name:'Test',cap_height:20,
                                    glyphs:{A:{width:10,strokes:[[[0,0],[4,12],[8,0]]]}}};
                document.getElementById('custom-font-name').value = 'Test';
                builder.pendingGlyphEdit = null;
                return true;
            })()""")
            closing()
            for _ in range(100):
                if close_state['allowed']:break
                time.sleep(.1)
            saved=json.loads((data/'autosave_project.json').read_text(encoding='utf-8'))
            report={'success':close_state['allowed'] and saved.get('realism',{}).get('paragraph_indent')==9.5 and saved.get('marginTop')==2,'ui_settings':bool(saved.get('uiSettings'))}
        except Exception as exc:
            report={'success':False,'error':str(exc)}
        (data/'close-save-test.json').write_text(json.dumps(report),encoding='utf-8')
        window.destroy()
    try:
        webview.start(ui_test, gui='edgechromium', private_mode=False, storage_path=str(data / 'webview'), icon=str(resources / 'pero.ico'))
    finally:
        if backend.serial_engine.is_connected:
            backend.serial_engine.disconnect()
        asyncio.run_coroutine_threadsafe(state['runner'].cleanup(), loop).result(10)
        loop.call_soon_threadsafe(loop.stop)
        thread.join(10)
        (data / 'runtime.json').unlink(missing_ok=True)


if __name__ == '__main__':
    if sys.argv[1:] == ['--proofread-worker']:
        from proofreading import worker
        raise SystemExit(worker())
    if sys.argv[1:2] == ['--studio-cli']:
        from studio_cli import main as cli_main
        raise SystemExit(cli_main(sys.argv[2:]))
    try:
        main()
    except Exception:
        error = traceback.format_exc()
        if sys.stderr:
            print(error, file=sys.stderr)
        if '--self-test' not in sys.argv:
            ctypes.windll.user32.MessageBoxW(0, error, 'Pero startup error' if language() == 'en' else 'Перо - ошибка запуска', 16)
        sys.exit(1)
