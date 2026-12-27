from pathlib import Path
import os
import sys
import tempfile
from aiohttp import web

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root/'source'))
from desktop_launcher import load_backend

backend = load_backend()
backend.disable_physical = True
backend.STATIC_DIR = os.environ.get('PERO_PAGE_TEST_STATIC', backend.STATIC_DIR)
backend.serial_engine.connect = lambda *a, **k: False
backend.SerialEngine.list_ports = staticmethod(lambda: [])

@web.middleware
async def disable_cache_for_comparison(request, handler):
    if request.path == '/api/compile-document' and request.headers.get('X-Pero-Page-Bench') == 'cold':
        backend.text_layout_cache.entry = None
    response = await handler(request)
    response.headers['X-Pero-Isolated-Test'] = '1'
    return response

with tempfile.TemporaryDirectory(dir=root) as tmp:
    data = Path(tmp)
    backend.AUTOSAVE_FILE = str(data/'autosave_project.json')
    backend.PREFERENCES_FILE = str(data/'appearance.json')
    backend.USER_FONTS_DIR = str(data/'user_fonts')
    backend.font_engine = backend.FontEngine(backend.FONTS_DIR, backend.USER_FONTS_DIR)
    sys.argv.append('--no-browser')
    app = backend.make_app()
    app.middlewares.insert(0,disable_cache_for_comparison)
    web.run_app(app,host='127.0.0.1',port=8894,access_log=None)
