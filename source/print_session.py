"""Cancellation generations survive app restart; never store executable jobs."""
import json,os,threading,uuid
from pathlib import Path
from aiohttp import web

class PrintSession:
    def __init__(self, backend):
        self.backend=backend;self.path=Path(backend.AUTOSAVE_FILE).with_name('print_session.json')
        self.lock=threading.RLock();self.boot=str(uuid.uuid4());self.epoch=0
        try:old=json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:old={}
        except Exception:old={'phase':'cancelled'}
        if not isinstance(old, dict):
            old = {'phase': 'interrupted'}
        self.phase='cancelled' if old.get('phase') in ('cancelled','running','interrupted') else 'idle'
        engine = backend.serial_engine
        if self.phase == 'cancelled':
            # A completed relative job only needs a new origin. There is no
            # stale controller queue to interrupt on the next connection.
            if old.get('phase') != 'cancelled' or old.get('pending_stream', True):
                engine._job_cancelled.set()
            elif isinstance(old.get('released_port'), str):
                engine.released_port = old['released_port']
        self._save()
    def _save(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp=self.path.with_suffix('.tmp')
        state = {'phase': self.phase}
        if self.phase == 'cancelled':
            engine = self.backend.serial_engine
            state['pending_stream'] = bool(engine._job_cancelled.is_set() and not engine.released_port)
            if engine.released_port:
                state['released_port'] = engine.released_port
        with tmp.open('w',encoding='utf-8') as f:
            json.dump(state,f);f.flush();os.fsync(f.fileno())
        os.replace(tmp,self.path)
    def token(self):
        with self.lock:return {'boot':self.boot,'epoch':self.epoch}
    def begin(self, token):
        with self.lock:
            if token!=self.token() or self.phase=='running' or self.backend.serial_engine.releasing:return False
            self.epoch+=1;self.phase='running';self._save();return True
    def remember_release(self, generation):
        with self.lock:
            if self.phase == 'cancelled' and self.backend.serial_engine.stop_generation == generation:
                self._save()
    def valid(self, token):
        with self.lock:return self.phase=='running' and token==self.token()
    def cancel(self):
        with self.lock:self.epoch+=1;self.phase='cancelled';self._save()
    def complete(self):
        with self.lock:
            if self.phase!='running' or self.backend.serial_engine._job_cancelled.is_set():return False
            self.epoch+=1
            self.phase='cancelled' if getattr(self.backend.serial_engine,'relative_job',None) else 'complete'
            self._save()
            return True

def install(app,backend):
    session=PrintSession(backend)
    backend.serial_engine.on_job_cancelled=session.cancel
    previous=backend.serial_engine.on_job_completed
    def completed():
        if session.complete() and previous:previous()
    backend.serial_engine.on_job_completed=completed
    async def status(request):return web.json_response({'token':session.token(),'phase':session.phase})
    app.router.add_get('/api/print-session',status)
    return session
