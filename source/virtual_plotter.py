"""An in-process GRBL peer. It never uses a COM device, a socket or a file."""
import asyncio
from collections import deque
import math
import time
from aiohttp import web
from fake_grbl import Simulator

NAME='Arctic SIM'


class Paper(Simulator):
    def __init__(self,up,contact,speed,clock=time.monotonic):
        super().__init__(dict(wco=[0.,0.,0.],wpos=[0.,0.,up],overrides=[100,100,100],
            position='mpos',initial='Idle',pins='',speed=speed,latency=0.,fault='',fault_at=0),clock)
        self.up=up
        self.contact=contact
        self.lines=deque(maxlen=150000)
        self.sequence=0
        self.touch_count=0
        self.revision=0
        self.paper=None
        self.transform=None
        self.full_depth=1.

    def clear(self):
        self.lines.clear()
        self.touch_count=self.sequence=0
        self.paper=self.transform=None
        self.revision+=1

    def set_paper(self,view,transform,page,down):
        # Snapshot the ruled sheet for this job. Never query the editor when
        # showing ink that an earlier job already left on the page.
        if not isinstance(view,dict):view={}
        def metric(name,default,low,high):
            v=view.get(name)
            return v if type(v) in (int,float) and math.isfinite(v) and low<=v<=high else default
        kind=view.get('kind')
        kind=kind if kind in ('squared','lined') else 'none'
        rot=view.get('rotation',0)
        if type(rot) not in (int,float) or rot not in (0,90,180,270):rot=0
        w,h=transform.size
        top=metric('top',0,0,2000)
        end=metric('bottom',0,0,2000)
        paper=dict(width=w,height=h,page=page,kind=kind,rotation=rot,
                   top=top,bottom=end,step=metric('step',5,1 if kind=='squared' else .001,2000),
                   copybook=view.get('copybook') is True,copybookSlant=view.get('copybookSlant') is True,
                   copybookHeight=metric('copybookHeight',4,.1,50))
        if self.paper and paper!=self.paper:
            self.clear()
        self.paper=paper
        self.transform=transform
        self.full_depth=max(.01,abs(down-self.contact))

    def project(self,x,y):
        return self.transform.sheet(x,y) if self.transform else (x,y)

    def advance(self,fraction):
        x,y,z=self.work
        super().advance(fraction)
        u,v,w=self.work
        side=1 if self.up<self.contact else -1
        a=(z-self.contact)*side
        b=(w-self.contact)*side
        if a<0 and b<0:return
        if a<0 or b<0:
            t=a/(a-b)
            px,py=x+t*(u-x),y+t*(v-y)
            if a<0:
                x,y=px,py
                self.touch_count+=1
            else:
                u,v=px,py
        if x==u and y==v and not (a<0<=b):return
        self.sequence+=1
        # Store depth in addition to the traditional XY tuple. A single dot
        # at first contact should still be visible on a light pen setting.
        depth=max(a,b) if x==u and y==v else (max(0.,a)+max(0.,b))*.5
        intensity=round(min(1.,max(0.,depth/self.full_depth)),3)
        self.lines.append((self.sequence,round(x,4),round(y,4),round(u,4),round(v,4),intensity,self.transform))

    def read_trace(self,after,projected=False):
        # A deque is slow to index across the middle. Scan once from the end.
        newest=self.sequence
        oldest=self.lines[0][0] if self.lines else newest+1
        start=max(oldest,after+1)
        if after>newest:start=oldest
        stop=min(start+7000,newest+1)
        rows=[]
        if newest-after<=7000 and after<=newest:
            for row in reversed(self.lines):
                if row[0]<start:break
                rows.append(row[1:])
            rows.reverse()
        else:
            from itertools import islice
            rows=[row[1:] for row in islice(self.lines,start-oldest,max(stop-oldest,0))]
        def to_sheet(row):
            x,y,u,v,level,m=row
            if m:
                x,y=m.sheet(x,y)
                u,v=m.sheet(u,v)
            return [round(x,4),round(y,4),round(u,4),round(v,4),level]
        points=[to_sheet(r) for r in rows] if projected else [r[:4] for r in rows]
        return dict(points=points,first=start,last=stop-1,latest=newest,oldest=oldest,
                    paper=self.paper,origin=self.project(0.,0.),marker=self.project(*self.work[:2]),revision=self.revision,
                    clipped=oldest>1,touches=self.touch_count,position=self.work[:],
                    state=self.state,contact=self.contact,speed=self.speed)


class Port:
    """Subset of pyserial consumed by the ordinary SerialEngine driver."""
    def __init__(self,up,contact,speed=6.):
        self.paper=Paper(up,contact,speed)
        self.data=bytearray()
        self.is_open=True

    def poll(self):
        if not self.is_open:raise OSError('Simulator closed')
        self.paper.tick()
        self.data.extend(self.paper.flush())

    @property
    def in_waiting(self):
        self.poll()
        return len(self.data)

    def write(self,cmd):
        self.poll()
        self.paper.receive(cmd)
        self.data.extend(self.paper.flush())
        return len(cmd)

    def read(self,n):
        self.poll()
        value=bytes(self.data[:n])
        del self.data[:n]
        return value

    def readline(self):
        i=self.data.find(b'\n')
        if i<0:
            self.poll()
            i=self.data.find(b'\n')
        return self.read(i+1) if i>=0 else b''

    def reset_input_buffer(self):
        self.poll()
        self.data.clear()

    def reset_output_buffer(self):pass
    def flush(self):pass
    def close(self):self.is_open=False


def attach(backend,contact,speed):
    engine=backend.serial_engine
    with engine._lock:
        if (engine.is_connected or engine.is_streaming or engine.releasing or engine.serial_port is not None
                or engine._stream_thread and engine._stream_thread.is_alive()):
            raise ValueError('Отключите текущий порт перед запуском симулятора.')
        up,down=engine.pen_up_z,engine.pen_down_z
        if contact is None:contact=round(up+(down-up)*.87,3)
        if (type(speed) not in (int,float) or not 1<=speed<=25
                or type(contact) not in (int,float) or not math.isfinite(contact)
                or not min(up,down)<=contact<=max(up,down) or abs(contact-up)<.001):
            raise ValueError('Проверьте касание и скорость виртуального плоттера.')
        port=Port(up,contact,speed)
        backend.job_session.begin_simulation()
        engine.virtual=True
        engine.simulation_only=True
        import uuid
        engine.link_id=uuid.uuid4().hex
        engine.serial_port=port
        engine.port_name=NAME
        engine.network_transport=engine.bridge_transport=False
        engine.board_id=None
        engine.feed_override=engine.override_pending=None
        engine.feed_touched=False
        engine.last_error=engine.manual_error=''
        engine.invalidate_coordinates()
        engine.is_connected=True
        engine._stop_event.clear()
        engine._parse_status_report(port.paper.status())
        import threading
        engine._poll_thread=threading.Thread(target=engine._poll_loop,daemon=True)
        engine._poll_thread.start()
        engine.log('Виртуальный плоттер. Подключение к оборудованию отключено.')


def detach(backend):
    engine=backend.serial_engine
    if not getattr(engine,'virtual',False):return
    if engine.is_streaming:raise ValueError('Завершите виртуальную печать.')
    engine.disconnect()
    with engine._lock:
        engine.virtual=engine.simulation_only=False
        engine.port_name=''
        engine.feed_override=engine.override_pending=None
        engine.feed_touched=False
        engine.last_error=engine.manual_error=''
        engine.is_pen_down=False
        engine.relative_job=None
        backend.job_session.end_simulation()


def install(app,backend):
    engine=backend.serial_engine

    async def api(request):
        try:
            if request.method=='GET':
                after=int(request.query.get('after','0'))
                if after<0:raise ValueError('Проверьте номер отсчёта.')
                def trace():
                    with engine._lock:
                        if engine.virtual and isinstance(engine.serial_port,Port):
                            engine.serial_port.poll()
                            sim=engine.serial_port.paper
                            start=after if request.query.get('revision',str(sim.revision))==str(sim.revision) else 0
                            return sim.read_trace(start,request.query.get('sheet')=='1')
                        return None
                return web.json_response(dict(success=True,trace=await asyncio.to_thread(trace)))
            data=await backend._machine_body(request)
            action=data.get('action')
            busy=backend._machine_busy()
            if busy is not None:return busy
            async with backend._connection_lock:
                if action=='connect':
                    if engine.is_connected or engine.virtual:raise ValueError('Сначала отключите текущий порт.')
                    backend.usb_recovery.stop()
                    await asyncio.to_thread(attach,backend,data.get('contact'),data.get('speed',6))
                elif action=='clear' and engine.virtual and isinstance(engine.serial_port,Port):
                    with engine._lock:
                        if engine.serial_port.paper.state not in ('Idle','Sleep'):
                            raise ValueError('Дождитесь остановки виртуального плоттера.')
                        engine.serial_port.paper.clear()
                else:raise ValueError('Подключите виртуальный плоттер.')
                return web.json_response(dict(success=True,status=engine.get_status(),phase=backend.job_session.phase))
        except (ValueError,TypeError,OverflowError,OSError) as exc:
            return backend._machine_error(str(exc),400)
    app.router.add_get('/api/virtual-plotter',api)
    app.router.add_post('/api/virtual-plotter',api)
