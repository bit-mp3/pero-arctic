"""Export only server-owned user-data locations, never caller-supplied paths."""
import asyncio
import gzip
import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from aiohttp import web

FILES = ('autosave_project.json', 'appearance.json', 'editor_preferences.json',
         'text-editor-draft.json', 'timing.json',
         'paper_profiles.json', 'work_templates.json', 'font-library.json', 'prepared_jobs.json')
DIRECTORIES = ('projects', 'document-history', 'prepared-jobs')
SECRET = re.compile(r'(api.?key|secret|token|password|credential|private.?key|authorization)', re.I)
NON_DATA = re.compile(r'(^|[._-])(logs?|debug|cache|crash|telemetry)([._-]|$)', re.I)
MAX_BYTES = 256 * 1024 * 1024


def redact(value):
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items() if not SECRET.search(key)}
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def build_backup(data_dir, user_fonts_dir):
    root, fonts = Path(data_dir).resolve(), Path(user_fonts_dir).resolve()
    candidates = [(root / name, root, name) for name in FILES]
    if fonts.parent != root:
        candidates.append((fonts.parent / 'font-library.json', fonts.parent, 'user_fonts/font-library.json'))
    for name, folder in [(name, root / name) for name in DIRECTORIES] + [('user_fonts', fonts)]:
        if name != 'user_fonts' and not folder.resolve().is_relative_to(root):
            continue
        if folder.is_dir() and not folder.is_symlink():
            for path in sorted(folder.rglob('*')):
                if path.is_file():
                    candidates.append((path, folder, name + '/' + path.relative_to(folder).as_posix()))
    output, manifest, skipped, total, expanded = io.BytesIO(), [], [], 0, 0
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path, boundary, archive_name in candidates:
            if not path.exists():
                continue
            # Resolve junctions/symlinks too: nothing outside the selected data root.
            if path.is_symlink() or not path.resolve().is_relative_to(boundary.resolve()):
                skipped.append(archive_name)
                continue
            if SECRET.search(path.name) or any(NON_DATA.search(part) for part in Path(archive_name).parts) or not (path.name.endswith('.json') or path.name.endswith('.json.gz') or path.suffix == '.gcode'):
                skipped.append(archive_name)
                continue
            total += path.stat().st_size
            if total > MAX_BYTES:
                raise ValueError('Данные превышают предел резервной копии: 256 МБ')
            content = path.read_bytes()
            try:
                if path.name.endswith('.json.gz'):
                    with gzip.GzipFile(fileobj=io.BytesIO(content)) as compressed:
                        raw = compressed.read(MAX_BYTES - expanded + 1)
                    if len(raw) > MAX_BYTES - expanded:
                        raise ValueError('Слишком большой файл истории')
                    expanded += len(raw)
                    content = gzip.compress(json.dumps(redact(json.loads(raw)), ensure_ascii=False).encode('utf-8'))
                elif path.suffix == '.json':
                    expanded += len(content)
                    content = json.dumps(redact(json.loads(content)), ensure_ascii=False).encode('utf-8')
                else:
                    expanded += len(content)
            except (ValueError, OSError, UnicodeError):
                skipped.append(archive_name)
                continue
            if expanded > MAX_BYTES:
                raise ValueError('Распакованные данные превышают предел 256 МБ')
            archive.writestr(archive_name, content)
            manifest.append({'path': archive_name, 'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest()})
        archive.writestr('manifest.json', json.dumps({'format': 'pero-user-backup', 'version': 1,
            'created_at': datetime.now(timezone.utc).isoformat(), 'files': manifest,
            'skipped': skipped, 'restore_supported': False}, ensure_ascii=False, indent=2))
        archive.writestr('README.txt', 'Резервная копия данных Pero\n\n'
            'Автоматическое восстановление пока не поддерживается.\n'
            'Для ручного переноса закройте Pero, сохраните копию текущей папки данных, '
            'затем перенесите нужные файлы в соответствующие папки данных той же версии Pero. '
            'Папка user_fonts содержит пользовательские почерки.\n'
            'manifest.json содержит список, размеры и SHA-256 файлов; skipped перечисляет '
            'пропущенные файлы. Секретные поля исключены. Проекты вне папки приложения '
            'нужно копировать отдельно.\n')
    return output.getvalue()


def register_routes(app, data_dir, user_fonts_dir):
    async def export(request):
        if request.query:
            return web.json_response({'success': False, 'error': 'Путь резервной копии выбирается приложением.'}, status=400)
        try:
            content = await asyncio.to_thread(build_backup, data_dir, user_fonts_dir)
            filename = 'Pero-backup-' + datetime.now().strftime('%Y%m%d-%H%M%S') + '.zip'
            return web.Response(body=content, content_type='application/zip', headers={
                'Content-Disposition': 'attachment; filename="' + filename + '"', 'Cache-Control': 'no-store'})
        except (OSError, ValueError):
            return web.json_response({'success': False, 'error': 'Не удалось создать резервную копию. Проверьте доступ к данным и свободное место.'}, status=500)
    app.router.add_get('/api/user-backup', export)
