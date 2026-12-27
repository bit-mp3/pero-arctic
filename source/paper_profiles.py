"""Named paper layouts. Deliberately excludes document, pen and machine state."""
import copy
import json
import math
import os
from pathlib import Path
import threading
import uuid

from aiohttp import web


def number(data, key, low, high, default):
    value = data.get(key, default)
    if isinstance(value, bool):
        raise ValueError('Некорректное числовое значение: ' + key)
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError('Некорректное числовое значение: ' + key)
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError('Значение вне допустимого диапазона: ' + key)
    return value


def validate_paper(data):
    if not isinstance(data, dict):
        raise ValueError('Не удалось прочитать параметры бумаги')
    preset = data.get('pagePreset', 'CUSTOM')
    if preset not in ('A4', 'A5', 'LETTER', 'NOTEBOOK_SINGLE', 'NOTEBOOK_DOUBLE', 'CUSTOM'):
        raise ValueError('Неизвестный формат бумаги')
    result = {'pagePreset': preset,
              'pageWidth': number(data, 'pageWidth', 50, 350, 210),
              'pageHeight': number(data, 'pageHeight', 50, 350, 297)}
    for key in ('marginLeft', 'marginRight', 'marginTop', 'marginBottom'):
        result[key] = number(data, key, 0, 350, 10)
    if result['marginLeft'] + result['marginRight'] >= result['pageWidth'] or result['marginTop'] + result['marginBottom'] >= result['pageHeight']:
        raise ValueError('Поля должны оставлять свободное место для текста')
    grid = data.get('gridType', 'none')
    if grid not in ('none', 'lined', 'squared'):
        raise ValueError('Неизвестная разметка бумаги')
    gs = data.get('gridSettings', {})
    if not isinstance(gs, dict):
        raise ValueError('Некорректная разметка бумаги')
    stride = number(gs, 'rowStride', 1, 2, 1)
    line_stride = number(gs, 'lineStride', 1, 2, 1)
    count = number(gs, 'lineCount', 2, 400, 30)
    if stride not in (1, 2) or line_stride not in (1, 2) or int(count) != count:
        raise ValueError('Выберите целое количество строк')
    mode = gs.get('lineMode', 'step')
    if mode not in ('step', 'count'):
        raise ValueError('Неизвестный режим линейки')
    result.update(gridType=grid, showRedMargins=data.get('showRedMargins', True) is True,
                  lineSpacing=number(data, 'lineSpacing', .5, 500, 10))
    result['gridSettings'] = {
        'cellMm': number(gs, 'cellMm', 1, 50, 5),
        'ruleMm': number(gs, 'ruleMm', 1, 50, 8),
        'copybook': gs.get('copybook') is True,
        'copybookHeight': number(gs,'copybookHeight',.1,49.9,4),
        'copybookSlant': gs.get('copybookSlant') is True,
        'lineMode': mode, 'lineCount': int(count), 'rowStride': int(stride), 'lineStride': int(line_stride),
        'writeOnLines': gs.get('writeOnLines', False) is True,
        'manualSpacing': number(gs, 'manualSpacing', .5, 80, 10),
    }
    return result


def builtin_profiles():
    result = []
    for suffix, name, grid, spacing in (
        ('grid5', 'А4 · клетка 5 мм', 'squared', 5),
        ('ruled8', 'А4 · линейка 8 мм', 'lined', 8),
        ('plain', 'А4 · чистый лист', 'none', 10),
    ):
        paper = validate_paper({'pagePreset': 'A4', 'gridType': grid,
                                'showRedMargins': grid != 'none', 'lineSpacing': spacing,
                                'gridSettings': {'writeOnLines': grid != 'none'}})
        result.append({'id': 'builtin-' + suffix, 'name': name, 'builtin': True, 'paper': paper})
    result.append({'id':'builtin-copybook','name':'А4 · прописи 4 / 8 мм','builtin':True,
                   'paper':validate_paper({'pagePreset':'A4','gridType':'lined','lineSpacing':8,
                        'gridSettings':{'writeOnLines':True,'copybook':True,'copybookSlant':True}})})
    return result


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()

    def read(self):
        if not self.path.exists():
            return []
        try:
            rows = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(rows, list) or len(rows) > 100:
                raise ValueError()
            clean = []
            for row in rows:
                if not isinstance(row, dict) or not str(row.get('id', '')).startswith('paper-') or not isinstance(row.get('name'), str) or not row['name'].strip() or len(row['name']) > 80:
                    raise ValueError()
                clean.append({'id': row['id'], 'name': row['name'], 'builtin': False,
                              'paper': validate_paper(row.get('paper'))})
            return clean
        except (ValueError, TypeError, KeyError):
            raise ValueError('Файл профилей повреждён. Он сохранён без изменений.')

    def save(self, rows):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(self.path.name + '.' + uuid.uuid4().hex + '.tmp')
        try:
            with temp.open('w', encoding='utf-8') as stream:
                json.dump(rows, stream, ensure_ascii=False, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.path)
        finally:
            if temp.exists():
                temp.unlink()

    def list(self):
        with self.lock:
            return builtin_profiles() + copy.deepcopy(self.read())

    def change(self, data):
        if not isinstance(data, dict):
            raise ValueError('Некорректный запрос')
        action, profile_id = data.get('action'), data.get('id')
        if profile_id and str(profile_id).startswith('builtin-'):
            raise ValueError('Базовый профиль нельзя изменить. Сохраните собственную копию.')
        with self.lock:
            rows = self.read()
            current = next((row for row in rows if row['id'] == profile_id), None)
            if profile_id and current is None:
                raise ValueError('Профиль не найден. Откройте список заново.')
            if action in ('save', 'rename'):
                name = str(data.get('name') or '').strip()
                if not name or len(name) > 80 or any(ord(c) < 32 for c in name):
                    raise ValueError('Введите название от 1 до 80 символов')
                if any(row['name'].casefold() == name.casefold() and row['id'] != profile_id for row in rows):
                    raise ValueError('Профиль с таким названием уже существует')
                if action == 'rename':
                    if current is None:
                        raise ValueError('Сначала выберите собственный профиль')
                    current['name'] = name
                else:
                    paper = validate_paper(data.get('paper'))
                    if current is None:
                        if len(rows) >= 100:
                            raise ValueError('Сохранено 100 профилей. Удалите ненужный профиль.')
                        current = {'id': 'paper-' + uuid.uuid4().hex, 'builtin': False}
                        rows.append(current)
                    current.update(name=name, paper=paper)
            elif action == 'delete':
                if current is None:
                    raise ValueError('Сначала выберите собственный профиль')
                rows.remove(current)
            else:
                raise ValueError('Неизвестное действие с профилем')
            self.save(rows)
            return {'profiles': builtin_profiles() + rows,
                    'id': current['id'] if action != 'delete' else None}


def install(app, backend):
    store = Store(Path(backend.AUTOSAVE_FILE).with_name('paper_profiles.json'))
    async def profiles(request):
        try:
            result = {'profiles': store.list()} if request.method == 'GET' else store.change(await request.json())
            return web.json_response({'success': True, **result})
        except (ValueError, TypeError) as exc:
            return web.json_response({'success': False, 'error': str(exc)}, status=400)
        except OSError:
            return web.json_response({'success': False, 'error': 'Не удалось сохранить профили бумаги. Проверьте доступ к папке данных.'}, status=500)
    app.router.add_get('/api/paper-profiles', profiles)
    app.router.add_post('/api/paper-profiles', profiles)
