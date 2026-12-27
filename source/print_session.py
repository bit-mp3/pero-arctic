"""Cancellation generations survive app restart; never store executable jobs."""
import json,os,threading,uuid
from pathlib import Path
from aiohttp import web

class PrintSession:
    def __init__(self, backend):
        self.backend=backend;self.path=Path(backend.AUTOSAVE_FILE).with_name('print_session.json')
        self._real=None
        self.last_result=None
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
            elif (isinstance(old.get('released_port'), str) and isinstance(old.get('released_id'), str)
                  and len(old['released_id']) == 64):
                engine.released_port = old['released_port']
                engine.released_id = old['released_id']
        self._save()
    def begin_simulation(self):
        with self.lock:
            if self.phase=='running' or self._real is not None:raise ValueError('Завершите текущую печать.')
            e=self.backend.serial_engine
            keys=('released_port','released_id','board_id','travel_limits','travel_stale','travel_next_zero','pen_up_z','pen_down_z',
                  'pen_speed','total_lines','sent_lines','completed_lines','checkpoint')
            self._real=(self.phase,e._job_cancelled.is_set(),{k:getattr(e,k,None) for k in keys})
            e._job_cancelled.clear()
            e.released_port=e.released_id=e.travel_limits=None
            e.travel_stale=e.travel_next_zero=False
            e.total_lines=e.sent_lines=e.completed_lines=0
            e.checkpoint=None
            self.epoch+=1
            self.phase='idle'
            self.last_result=None
    def end_simulation(self):
        with self.lock:
            if self._real is None:return
            e=self.backend.serial_engine
            self.phase,cancelled,values=self._real
            for name,value in values.items():setattr(e,name,value)
            if cancelled:e._job_cancelled.set()
            else:e._job_cancelled.clear()
            self._real=None
            self.last_result=None
            self.epoch+=1
    def _save(self):
        if self._real is not None:return
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp=self.path.with_suffix('.tmp')
        state = {'phase': self.phase}
        if self.phase == 'cancelled':
            engine = self.backend.serial_engine
            state['pending_stream'] = bool(engine._job_cancelled.is_set() and not engine.released_port)
            if engine.released_port and getattr(engine,'released_id',None):
                state['released_port'] = engine.released_port
                state['released_id'] = engine.released_id
        with tmp.open('w',encoding='utf-8') as f:
            json.dump(state,f);f.flush();os.fsync(f.fileno())
        os.replace(tmp,self.path)
    def token(self):
        with self.lock:
            token={'boot':self.boot,'epoch':self.epoch}
            # A request prepared on one device or origin cannot later start on
            # another. The active token stays stable through a deliberate wake.
            if self.phase!='running':
                token['frame']=getattr(self.backend.serial_engine,'coordinate_revision',0)
            return token
    def begin(self, token):
        with self.lock:
            if token!=self.token() or self.phase=='running' or self.backend.serial_engine.releasing:return False
            self.last_result=None
            self.epoch+=1;self.phase='running';self._save();return True
    def describe(self):
        with self.lock:
            engine=self.backend.serial_engine
            return dict(token=self.token(),phase=self.phase,last=self.last_result,
                        link=getattr(engine,'link_id',None) if engine.is_connected else None)
    def remember_release(self, generation):
        with self.lock:
            if self.phase == 'cancelled' and self.backend.serial_engine.stop_generation == generation:
                self._save()
    def valid(self, token):
        with self.lock:return self.phase=='running' and token==self.token()
    def cancel(self):
        with self.lock:
            if self.phase=='running':
                self.last_result=dict(token=self.token(),completed=False,kind=None)
            self.epoch+=1;self.phase='cancelled';self._save()
    def complete(self):
        with self.lock:
            if self.phase!='running' or self.backend.serial_engine._job_cancelled.is_set():return False
            self.last_result=dict(token=self.token(),completed=True,kind=getattr(self.backend.serial_engine,'relative_job',None))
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
    async def status(request):return web.json_response(session.describe())
    app.router.add_get('/api/print-session',status)
    return session
