"""Reusable formatting only; no document content or device configuration."""
import copy
import uuid
from pathlib import Path

from aiohttp import web
from paper_profiles import Store as PaperStore, validate_paper, number


def validate_format(data):
    if not isinstance(data, dict):
        raise ValueError('Некорректное оформление')
    result = validate_paper(data)
    result['fontSize'] = number(data, 'fontSize', 4, 22, 8)
    realism = data.get('realism', {})
    if not isinstance(realism, dict):
        raise ValueError('Некорректное оформление абзацев')
    result['realism'] = {
        'paragraph_indent': number(realism, 'paragraph_indent', 0, 100, 15),
        'line_start_drift_mm': number(realism, 'line_start_drift_mm', 0, float('inf'), 1.5),
        'hyphenation': realism.get('hyphenation', True) is True,
        'compact_lines': realism.get('compact_lines', False) is True,
    }
    return result


class Store(PaperStore):
    def read(self):
        import json
        if not self.path.exists():
            return []
        try:
            rows = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(rows, list) or len(rows) > 100:
                raise ValueError()
            clean = []
            for row in rows:
                if not isinstance(row, dict) or not str(row.get('id', '')).startswith('format-'):
                    raise ValueError()
                name = row.get('name')
                if not isinstance(name, str) or not name.strip() or len(name) > 80:
                    raise ValueError()
                clean.append({'id': row['id'], 'name': name, 'format': validate_format(row['format'])})
            return clean
        except (ValueError, TypeError, KeyError):
            raise ValueError('Файл шаблонов повреждён. Он сохранён без изменений.')

    def list(self):
        with self.lock:
            return copy.deepcopy(self.read())

    def change(self, data):
        if not isinstance(data, dict):
            raise ValueError('Некорректный запрос')
        if data.get('action') == 'delete':
            with self.lock:
                rows = self.read()
                remaining = [row for row in rows if row['id'] != data.get('id')]
                if len(remaining) == len(rows):
                    raise ValueError('Шаблон не найден')
                self.save(remaining)
                return {'templates': remaining, 'id': None}
        if data.get('action') != 'save':
            raise ValueError('Неизвестное действие с шаблоном')
        name = data.get('name')
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80 or any(ord(c) < 32 for c in name):
            raise ValueError('Введите название от 1 до 80 символов')
        name = name.strip()
        formatting = validate_format(data.get('format'))
        with self.lock:
            rows = self.read()
            if any(row['name'].casefold() == name.casefold() for row in rows):
                raise ValueError('Шаблон с таким названием уже существует. Выберите другое название.')
            if len(rows) >= 100:
                raise ValueError('Достигнут предел: 100 шаблонов')
            row = {'id': 'format-' + uuid.uuid4().hex, 'name': name, 'format': formatting}
            rows.append(row)
            self.save(rows)
            return {'templates': rows, 'id': row['id']}


def register_routes(app, data_dir):
    store = Store(Path(data_dir) / 'work_templates.json')

    async def templates(request):
        try:
            origin=request.headers.get('Origin')
            if request.method=='POST' and origin and origin != f'{request.scheme}://{request.host}':raise web.HTTPForbidden()
            result = {'templates': store.list()} if request.method == 'GET' else store.change(await request.json())
            return web.json_response({'success': True, **result})
        except (ValueError, TypeError) as exc:
            return web.json_response({'success': False, 'error': str(exc)}, status=400)
        except OSError:
            return web.json_response({'success': False, 'error': 'Не удалось прочитать или сохранить шаблоны.'}, status=500)

    app.router.add_get('/api/work-templates', templates)
    app.router.add_post('/api/work-templates', templates)
