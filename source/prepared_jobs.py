"""Server-owned, bounded immutable print snapshots and a minimal print journal."""
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import threading
import time
import uuid

from aiohttp import web

MAX_JOBS = 30
MAX_BYTES = 32 * 1024 * 1024
MAX_JOB_BYTES = 4 * 1024 * 1024
MAX_JOURNAL = 200


def encoded(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')


def snapshot(result, settings):
    lines = result.get('gcode_full')
    strokes = result.get('print_strokes')
    stats = result.get('stats', {})
    if not isinstance(lines, list) or not lines or len(lines) > 100000 or any(not isinstance(s, str) or len(s) > 1000 or '\n' in s or '\r' in s for s in lines):
        raise ValueError('Нет готового задания для сохранения')
    if not isinstance(strokes, list) or not strokes or not isinstance(stats, dict) or not isinstance(settings, dict):
        raise ValueError('Некорректное готовое задание')
    for stroke in strokes:
        if not isinstance(stroke, list):
            raise ValueError('Некорректная траектория')
        for point in stroke:
            if not isinstance(point, (list, tuple)) or len(point) != 2 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in point):
                raise ValueError('Некорректная траектория')
    if stats.get('paper_skew_degrees') or any('PERO_SKEW' in line for line in lines):
        raise ValueError('Перед сохранением сбросьте компенсацию перекоса и подготовьте документ заново')
    value = {'gcode_full': lines, 'print_strokes': strokes, 'stats': stats, 'settings': settings,
             'current_page': result.get('current_page', 1)}
    raw = encoded(value)
    if len(raw) > MAX_JOB_BYTES:
        raise ValueError('Задание слишком большое для библиотеки (максимум 4 МБ)')
    # JSON copy normalizes tuples without changing numeric values or G-code strings.
    return json.loads(raw)


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()

    def read(self):
        if not self.path.exists():
            return {'version': 1, 'jobs': [], 'journal': []}
        try:
            if self.path.stat().st_size > MAX_BYTES:
                raise ValueError()
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if data.get('version') != 1 or not isinstance(data.get('jobs'), list) or not isinstance(data.get('journal'), list) or len(data['jobs']) > MAX_JOBS or len(data['journal']) > MAX_JOURNAL:
                raise ValueError()
            seen = set()
            for row in data['jobs']:
                if not isinstance(row['id'], str) or row['id'] in seen or len(row['id']) != 32 or not isinstance(row['name'], str) or not 1 <= len(row['name']) <= 80:
                    raise ValueError()
                seen.add(row['id'])
                clean = snapshot(row['snapshot'], row['snapshot']['settings'])
                if hashlib.sha256(encoded(clean)).hexdigest() != row['digest']:
                    raise ValueError()
                if not isinstance(row['created'], (float, int)) or not math.isfinite(row['created']):
                    raise ValueError()
            for row in data['journal']:
                if row['state'] not in ('started', 'completed', 'cancelled', 'failed') or not isinstance(row['id'], str) or not isinstance(row['name'], str) or len(row['name']) > 80:
                    raise ValueError()
                if not isinstance(row['started'], (float, int)) or not math.isfinite(row['started']):
                    raise ValueError()
            return data
        except (ValueError, TypeError, KeyError, AttributeError):
            raise ValueError('Файл готовых заданий повреждён. Он оставлен без изменений.')

    def write(self, data):
        raw = encoded(data)
        if len(raw) > MAX_BYTES:
            raise ValueError('Библиотека заполнена. Удалите ненужные задания.')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(self.path.name + '.' + uuid.uuid4().hex + '.tmp')
        try:
            with temp.open('wb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.path)
        finally:
            if temp.exists():
                temp.unlink()


class PreparedJobs:
    def __init__(self, path):
        self.store = Store(path)
        self.cache = {}
        self.active = None
        # A restarted process cannot certify physical completion.
        with self.store.lock:
            try:
                data = self.store.read()
            except (ValueError, OSError):
                # Keep the app available; API reads report the damaged file.
                return
            changed = False
            for row in data['journal']:
                if row['state'] == 'started':
                    row.update(state='failed', ended=time.time(), reason='restart')
                    changed = True
            if changed:
                self.store.write(data)

    def remember(self, result, settings):
        try:
            value = snapshot(result, settings)
        except (ValueError, TypeError):
            return None
        with self.store.lock:
            now = time.monotonic()
            self.cache = {k: v for k, v in self.cache.items() if now-v[0] < 600}
            while len(self.cache) >= 4:
                self.cache.pop(next(iter(self.cache)))
            key = uuid.uuid4().hex
            self.cache[key] = (now, value)
            return key

    def list(self):
        with self.store.lock:
            data = self.store.read()
            return {'jobs': [{k: v for k, v in row.items() if k != 'snapshot'} for row in data['jobs']],
                    'journal': list(reversed(data['journal']))}

    def get(self, job_id):
        with self.store.lock:
            row = next((r for r in self.store.read()['jobs'] if r['id'] == job_id), None)
            if row is None:
                raise ValueError('Готовое задание не найдено')
            return copy.deepcopy(row)

    def save(self, name, compile_id):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80 or any(ord(c) < 32 for c in name):
            raise ValueError('Введите название от 1 до 80 символов')
        with self.store.lock:
            cached = self.cache.get(compile_id) if isinstance(compile_id, str) else None
            if not cached or time.monotonic()-cached[0] >= 600:
                raise ValueError('Подготовьте документ заново перед сохранением; компенсация перекоса должна быть отключена')
            data = self.store.read()
            if len(data['jobs']) >= MAX_JOBS:
                raise ValueError('Сохранено 30 заданий. Удалите ненужное.')
            row = {'id': uuid.uuid4().hex, 'name': name.strip(), 'created': time.time(),
                   'snapshot': copy.deepcopy(cached[1]), 'digest': hashlib.sha256(encoded(cached[1])).hexdigest()}
            data['jobs'].append(row)
            self.store.write(data)
            return row['id']

    def delete(self, job_id):
        with self.store.lock:
            data = self.store.read()
            if not any(r['id'] == job_id for r in data['jobs']):
                raise ValueError('Готовое задание не найдено')
            data['jobs'] = [r for r in data['jobs'] if r['id'] != job_id]
            self.store.write(data)

    def begin(self, name='Документ', job_id=None):
        with self.store.lock:
            if self.active is not None:
                raise ValueError('Предыдущее задание ещё выполняется')
            data = self.store.read()
            run_id = uuid.uuid4().hex
            data['journal'].append({'id': run_id, 'job_id': job_id, 'name': str(name)[:80], 'state': 'started', 'started': time.time()})
            data['journal'] = data['journal'][-MAX_JOURNAL:]
            self.store.write(data)
            self.active = run_id
            return run_id

    def finish(self, state, run_id=None):
        if state not in ('completed', 'cancelled', 'failed'):
            raise ValueError('Некорректное завершение задания')
        with self.store.lock:
            if self.active is None or (run_id is not None and run_id != self.active):
                return False
            data = self.store.read()
            row = next((r for r in data['journal'] if r['id'] == self.active), None)
            if row is None or row['state'] != 'started':
                return False
            row.update(state=state, ended=time.time())
            self.store.write(data)
            self.active = None
            return True


def install(app, backend):
    service = PreparedJobs(Path(backend.AUTOSAVE_FILE).with_name('prepared_jobs.json'))
    engine = backend.serial_engine
    previous_completed = engine.on_job_completed
    previous_cancelled = engine.on_job_cancelled
    previous_failed = getattr(engine, 'on_job_failed', None)

    def record(state):
        try:service.finish(state)
        except (OSError,ValueError):
            service.active=None
            if hasattr(engine,'log'):engine.log('Не удалось обновить журнал печати. Документ и управление плоттером доступны.','warning')

    def completed():
        try:
            if not engine._job_cancelled.is_set() and backend.job_session.phase == 'running':
                record('completed')
        finally:
            if previous_completed:
                previous_completed()

    def cancelled():
        try:
            record('cancelled')
        finally:
            if previous_cancelled:
                previous_cancelled()

    def failed():
        try:
            record('failed')
        finally:
            if previous_failed:
                previous_failed()

    engine.on_job_completed = completed
    engine.on_job_cancelled = cancelled
    engine.on_job_failed = failed

    async def endpoint(request):
        try:
            if request.method == 'POST':
                origin = request.headers.get('Origin')
                if origin and origin != f'{request.scheme}://{request.host}':
                    raise web.HTTPForbidden()
                body = await request.json()
                if not isinstance(body, dict):
                    raise ValueError('Некорректный запрос')
                if body.get('action') == 'save':
                    key = service.save(body.get('name'), body.get('compile_id'))
                    return web.json_response({'success': True, **service.list(), 'id': key})
                if body.get('action') == 'delete':
                    service.delete(body.get('id'))
                else:
                    raise ValueError('Неизвестное действие')
            if request.query.get('id'):
                return web.json_response({'success': True, **service.get(request.query['id'])})
            return web.json_response({'success': True, **service.list()})
        except (ValueError, TypeError, OSError) as exc:
            return web.json_response({'success': False, 'error': str(exc)}, status=400)

    app.router.add_get('/api/prepared-jobs', endpoint)
    app.router.add_post('/api/prepared-jobs', endpoint)
    return service
