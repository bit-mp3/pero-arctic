"""Persistent library names and removals without modifying bundled fonts."""
import json
from pathlib import Path
from aiohttp import web

def install(app, backend):
    path = Path(backend.USER_FONTS_DIR).parent / 'font-library.json'
    try:
        metadata = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        metadata = {}
    names = metadata.setdefault('names', {})
    removed = metadata.setdefault('removed', [])
    def persist():
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(metadata, ensure_ascii=False), encoding='utf-8')
        temporary.replace(path)
    for fid, name in names.items():
        if fid in backend.font_engine.fonts:
            backend.font_engine.fonts[fid]['name'] = name
    original_list = backend.api_fonts
    async def listing(request):
        response = await original_list(request)
        for fid, name in names.items():
            if fid in backend.font_engine.fonts:
                backend.font_engine.fonts[fid]['name'] = name
        fonts = json.loads(response.body)
        return web.json_response([{**font, 'name': names.get(font['id'], font['name'])}
                                  for font in fonts if font['id'] not in removed])
    backend.api_fonts = listing
    async def change(request):
        origin = request.headers.get('Origin')
        if origin and origin != f'{request.scheme}://{request.host}':
            raise web.HTTPForbidden()
        body = await request.json()
        fid = body.get('id')
        if not isinstance(fid, str) or fid not in backend.font_engine.fonts:
            return web.json_response({'error': 'Почерк не найден'}, status=404)
        action = body.get('action')
        if action == 'rename':
            name = str(body.get('name', '')).strip()
            if not name or len(name) > 100:
                return web.json_response({'error': 'Название должно содержать от 1 до 100 символов'}, status=400)
            names[fid] = name
            backend.font_engine.fonts[fid]['name'] = name
        elif action == 'delete':
            if fid not in removed:
                removed.append(fid)
        else:
            return web.json_response({'error': 'Неизвестное действие'}, status=400)
        persist()
        return web.json_response({'success': True})
    app.router.add_post('/api/font-library', change)
