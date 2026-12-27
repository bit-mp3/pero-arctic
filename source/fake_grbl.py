"""A bounded, one-client GRBL simulator. No COM port, forwarding or serial imports.

Only ever accepts one connection on the IPv4 loopback interface. Input lines are
parsed as simulator data, never executed, forwarded or saved as a machine file.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import select
import socket
import tempfile
import time


HOST='127.0.0.1'
MAX_LINES=750_000
MAX_BYTES=64*1024*1024
PLANNER=16
FAULTS=('disconnect','alarm','reset','error','hold','silence')
STARTUP="Grbl 1.1h ['$' for help]"
NUMBER=r'[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)'
WORD=re.compile(r'([A-Z])('+NUMBER+r')')
REALTIME={ord('?'),ord('!'),ord('~'),24,0x85,0x84,*range(0x90,0xa2)}


def add_arguments(parser):
    group=parser.add_argument_group('Local GRBL simulator (one client, 127.0.0.1 only)')
    group.add_argument('--fake-grbl',action='store_true',help='Start a local simulator and capture the session')
    group.add_argument('--capture',metavar='TRACE.json',help='Simulator trace and ready marker')
    group.add_argument('--port',type=int,default=0,help='Loopback port, 0 to choose automatically')
    group.add_argument('--timeout',type=float,default=300,metavar='SEC',help='Total simulation time limit')
    group.add_argument('--realtime',action='store_true',help='Simulate wall-clock motion and dwell times')
    group.add_argument('--speed-factor',type=float,metavar='N',help='Simulate moves at N times nominal feed')
    group.add_argument('--ack-delay',type=float,default=0,metavar='MS')
    group.add_argument('--fault',choices=FAULTS)
    group.add_argument('--fault-at',type=int,metavar='LINE',help='Inject an interruption at a one-based command index')
    group.add_argument('--wco',default='12,-7,3',metavar='X,Y,Z')
    group.add_argument('--wpos',default='0,0,0',metavar='X,Y,Z')
    group.add_argument('--ov',default='100,100,100',metavar='FEED,RAPID,SPINDLE')
    group.add_argument('--position-report',choices=('mpos','wpos','no-wco'),default='mpos')
    group.add_argument('--initial-state',choices=('Idle','Alarm','Hold','Sleep','Door'),default='Idle')
    group.add_argument('--pins',default='',metavar='XYZD',help='Simulated active limit and door inputs')


def triple(value,override=False):
    if not isinstance(value,str) or len(value)>96:
        raise ValueError('Enter exactly three comma-separated numbers.')
    values=[float(v) for v in value.split(',')]
    if len(values)!=3 or not all(math.isfinite(v) and abs(v)<=100000 for v in values):
        raise ValueError('Enter exactly three finite coordinates.')
    if override:
        if not (10<=values[0]<=200 and values[1] in (25,50,100) and 10<=values[2]<=200
                and all(v==int(v) for v in values)):
            raise ValueError('Ov needs integer percentages of 10..200, 25/50/100, 10..200.')
        return list(map(int,values))
    return values


def config(args):
    if args.inputs or args.format or args.analyze or args.list_profiles or args.list_fonts:
        raise ValueError('Run the local GRBL simulator separately from rendering.')
    if not args.capture:
        raise ValueError('Specify --capture trace.json for the simulator.')
    if args.port!=0 and not 1024<=args.port<=65535:
        raise ValueError('Use port 0 or a local port in 1024..65535.')
    if not 1<=args.timeout<=3600 or not 0<=args.ack_delay<=5000:
        raise ValueError('Use a timeout of 1..3600 seconds and an ACK delay of 0..5000 ms.')
    if args.realtime and args.speed_factor is not None:
        raise ValueError('Use either --realtime or --speed-factor.')
    if args.speed_factor is not None and not .01<=args.speed_factor<=1000:
        raise ValueError('Use a speed factor of 0.01..1000.')
    if bool(args.fault)!=(args.fault_at is not None) or (
            args.fault and not 1<=args.fault_at<=MAX_LINES):
        raise ValueError('Specify both --fault and --fault-at with a positive command number.')
    if not re.fullmatch('[XYZD]{0,4}',args.pins) or len(set(args.pins))!=len(args.pins):
        raise ValueError('Use the active input letters X, Y, Z and D once each.')
    return dict(wco=triple(args.wco),wpos=triple(args.wpos),overrides=triple(args.ov,True),
                initial=args.initial_state,pins=args.pins,position=args.position_report,
                speed=args.speed_factor or (1. if args.realtime else 0.),
                latency=args.ack_delay/1000.,fault=args.fault,fault_at=args.fault_at)


def coords(values):
    return ','.join(f'{v:.3f}' for v in values)


@dataclass
class Motion:
    end: list
    feed: float
    seconds: float
    kind: str


class Simulator:
    """Small GRBL state machine with independent planner and acknowledgement queues."""
    def __init__(self,options,clock=time.monotonic):
        self.clock=clock
        self.start=self.now=clock()
        self.wco=options['wco'][:]
        self.g54=self.wco[:]
        self.g92=[0.,0.,0.]
        self.work=options['wpos'][:]
        self.intended=self.work[:]
        self.ov=options['overrides'][:]
        self.position=options['position']
        self.pins=options['pins']
        self.blocked=options['initial'] if options['initial']!='Idle' else ''
        self.speed=options['speed']
        self.latency=options['latency']
        self.fault=options['fault']
        self.fault_at=options['fault_at']
        self.triggered=False
        self.detached=False
        self.silent=False
        self.size=self.sent=self.errors=self.resets=self.status_count=0
        self.distance=0.
        self.pending=deque()
        self.moves=deque()
        self.responses=deque()
        self.byte_buffer=bytearray()
        self.commands=[]
        self.events=deque(maxlen=4096)
        self.last_status=''
        self.last_end=None
        self.defaults()

    def defaults(self):
        self.mm=1.
        self.absolute=True
        self.mode=1
        self.feed=1000.
        self.spindle=0
        self.coolant=9

    @property
    def state(self):
        if self.blocked:
            return {'Hold':'Hold:0','Door':'Door:0'}.get(self.blocked,self.blocked)
        if self.moves:
            return 'Jog' if self.moves[0].kind=='jog' else 'Run'
        return 'Idle'

    def factor(self,motion):
        return self.ov[0]/100 if motion.kind=='feed' else self.ov[1]/100 if motion.kind=='rapid' else 1.

    def note(self,kind,detail=None):
        self.events.append(dict(ms=round((self.now-self.start)*1000),line=len(self.commands),
                                type=kind,detail=detail))

    def status(self):
        work=self.work
        mpos=[a+b for a,b in zip(work,self.wco)]
        position=('WPos:'+coords(work) if self.position=='wpos' else 'MPos:'+coords(mpos))
        rate=round(self.moves[0].feed*self.factor(self.moves[0])) if self.moves and not self.blocked else 0
        fields=[self.state,position,f'Bf:{max(0,PLANNER-len(self.moves))},{max(0,127-len(self.byte_buffer))}',
                f'FS:{rate},{round(self.spindle*self.ov[2]/100)}']
        if self.pins:
            fields.append('Pn:'+self.pins)
        if self.position!='no-wco':
            fields.append('WCO:'+coords(self.wco))
        fields.append('Ov:'+','.join(map(str,self.ov)))
        return '<'+'|'.join(fields)+'>'

    def snapshot(self):
        return dict(state=self.state,work_mm=[round(v,5) for v in self.work],wco_mm=self.wco[:],
                    g54_mm=self.g54[:],g92_mm=self.g92[:],
                    machine_mm=[round(v+c,5) for v,c in zip(self.work,self.wco)],ov=self.ov[:],pins=self.pins,
                    received=len(self.commands),acknowledged=self.sent,errors=self.errors,
                    status_queries=self.status_count,resets=self.resets,motion_count=len(self.moves),
                    waiting_lines=len(self.pending),distance_mm=round(self.distance,4),
                    fault=self.fault,fault_at=self.fault_at,fault_triggered=self.triggered,
                    status=self.status(),last_status_sent=self.last_status,
                    motion_complete=not self.moves and not self.pending and not self.byte_buffer)

    def reply(self,line,delay=0.):
        if not self.silent:
            if len(self.responses)>4096:
                raise ValueError('Simulator response queue limit reached.')
            self.responses.append((self.now+delay,line))

    def flush(self):
        # Realtime status and feed hold remain available during simulated latency.
        ready=bytearray()
        for i in range(len(self.responses)):
            due,line=self.responses.popleft()
            if due>self.now:
                self.responses.append((due,line))
                continue
            if line=='ok':
                self.sent+=1
            ready.extend((line+'\r\n').encode('ascii'))
        return bytes(ready)

    def reset(self):
        interrupted=bool(self.moves or self.blocked)
        self.blocked='Alarm' if interrupted else ''
        self.moves.clear()
        self.pending.clear()
        self.byte_buffer.clear()
        self.responses.clear()
        self.clear_g92()
        self.intended=self.work[:]
        self.defaults()
        self.ov[:]=[100,100,100]
        self.silent=False
        self.resets+=1
        self.note('reset',self.state)
        self.reply(STARTUP)

    def clear_g92(self):
        # A transient G92 shift is independent from the persistent G54 offset.
        # Changing offsets must keep the actual machine coordinates unchanged.
        self.work=[a+b for a,b in zip(self.work,self.g92)]
        self.g92[:]=[0.,0.,0.]
        self.wco=self.g54[:]

    def realtime(self,b):
        if b==ord('?'):
            if not self.silent:
                self.status_count+=1
                self.last_status=self.status()
                self.note('status',self.last_status)
                self.reply(self.last_status)
            return
        if b==24:
            self.reset()
        elif b==ord('!'):
            if self.blocked not in ('Alarm','Sleep','Door'):
                self.blocked='Hold'
            self.note('hold')
        elif b==ord('~'):
            if self.blocked=='Hold':
                self.blocked=''
            self.note('resume')
        elif b==0x84:
            self.blocked='Door'
            self.note('door')
        elif b==0x85:
            if self.moves and self.moves[0].kind=='jog':
                self.moves.clear()
                self.intended=self.work[:]
            self.note('jog_cancel')
        elif 0x90<=b<=0x9d:
            if b in (0x95,0x96,0x97):
                self.ov[1]={0x95:100,0x96:50,0x97:25}[b]
            elif b!=0x98:
                i=0 if b<0x95 else 2
                off=b-(0x90 if i==0 else 0x99)
                self.ov[i]=100 if not off else max(10,min(200,self.ov[i]+[0,10,-10,1,-1][off]))
            self.note('override',self.ov[:])
        else:
            self.note('accessory',b)

    def interrupt(self):
        self.triggered=True
        self.note('fault',self.fault)
        if self.fault=='disconnect':
            self.detached=True
        elif self.fault=='reset':
            self.reset()
        elif self.fault=='alarm':
            self.moves.clear()
            self.intended=self.work[:]
            self.blocked='Alarm'
            self.reply('ALARM:1')
        elif self.fault=='error':
            self.errors+=1
            self.reply('error:20')
        elif self.fault=='hold':
            self.realtime(ord('!'))
        elif self.fault=='silence':
            self.silent=True
            self.responses.clear()

    def receive(self,data):
        self.size+=len(data)
        if self.size>MAX_BYTES:
            raise ValueError('Simulator input exceeded 64 MB.')
        for b in data:
            if self.detached:
                break
            if b in REALTIME:
                self.realtime(b)
                self.last_end=None
            elif b in (10,13):
                if not self.byte_buffer and self.last_end==13 and b==10:
                    self.last_end=None
                    continue
                self.last_end=b
                line=self.byte_buffer.decode('ascii',errors='replace').strip()
                self.byte_buffer.clear()
                if not line:
                    self.reply('ok',self.latency)
                    continue
                if len(self.commands)>=MAX_LINES or len(self.pending)>=256:
                    raise ValueError('Simulator command limit reached.')
                if line.upper().startswith('ARCTIC/'):
                    raise ValueError('Use a direct TCP connection without a bridge code.')
                self.commands.append(line)
                if len(self.commands)==self.fault_at and not self.triggered:
                    self.interrupt()
                    if self.fault!='hold':
                        continue
                if not self.silent:
                    self.pending.append(line)
                    self.plan()
            else:
                self.last_end=None
                if len(self.byte_buffer)>=127:
                    raise ValueError('Simulator expects lines of at most 127 bytes.')
                self.byte_buffer.append(b)

    def plan(self):
        while self.pending and len(self.moves)<PLANNER:
            row=self.pending.popleft()
            try:
                reply=self.parse(row)
            except (ValueError,KeyError,OverflowError):
                reply='error:20'
            if reply.startswith('error:'):
                self.errors+=1
                self.note('error',reply)
            self.reply(reply,self.latency)
            if not self.speed and not self.blocked:
                while self.moves:
                    self.advance(1.)

    def advance(self,fraction):
        move=self.moves[0]
        before=self.work
        if fraction>=1.:
            self.work=self.moves.popleft().end
        else:
            self.work=[a+(b-a)*fraction for a,b in zip(self.work,move.end)]
            move.seconds*=1.-fraction
        self.distance+=math.dist(before,self.work)

    def tick(self):
        now=self.clock()
        remaining=max(0.,now-self.now)*self.speed
        self.now=now
        if self.blocked:
            return
        while self.moves:
            move=self.moves[0]
            duration=move.seconds/self.factor(move)
            if not self.speed or duration<=remaining:
                self.advance(1.)
                remaining=max(0.,remaining-duration)
                self.plan()
            else:
                if remaining>0.:
                    self.advance(remaining/duration)
                break


    def parse(self,line):
        row=re.sub(r'\([^()]*\)','',line.split(';',1)[0].upper())
        row=''.join(row.split())
        if not row:
            return 'ok'
        if row=='$I':
            self.reply('[VER:1.1h.20200101:ARCTIC SIMULATOR]')
            self.reply('[OPT:V,15,128]')
            return 'ok'
        if row=='$$':
            for key,v in ((0,10),(10,1),(13,0),(20,0),(21,0),(22,0),(30,1000),(32,0),
                          (100,80),(101,80),(102,100),(110,6000),(111,6000),(112,1000),
                          (130,210),(131,297),(132,15)):
                self.reply(f'\x24{key}={v}')
            return 'ok'
        if row=='$G':
            self.reply(f'[GC:G{self.mode} G54 G17 G{21 if self.mm==1 else 20} G{90 if self.absolute else 91} '
                       f'G94 M{3 if self.spindle else 5} M{self.coolant} T0 F{self.feed:g} S{self.spindle:g}]')
            return 'ok'
        if row=='$#':
            self.reply('[G54:'+coords(self.g54)+']')
            self.reply('[G92:'+coords(self.g92)+']')
            return 'ok'
        if row=='$N':
            self.reply('$N0=')
            self.reply('$N1=')
            return 'ok'
        if row=='$X':
            if self.pins or self.blocked in ('Sleep','Door'):
                return 'error:9'
            if self.blocked=='Alarm':
                self.blocked=''
                self.note('unlock')
            return 'ok'
        if row=='$SLP':
            # GRBL 1.1 system.c accepts sleep in both Idle and Alarm.
            if self.blocked not in ('','Alarm') or self.moves or self.pins:
                return 'error:8'
            self.blocked='Sleep'
            self.reply('[MSG:Sleeping]')
            return 'ok'
        if self.blocked in ('Alarm','Sleep','Door') or self.pins:
            return 'error:9'
        jog=row.startswith('$J=')
        if jog:
            row=row[3:]
        if not row or row.startswith('$'):
            return 'error:3'
        # Accept a deliberately small plotter subset. No eval, file I/O or shell.
        matches=list(WORD.finditer(row))
        if ''.join(m[0] for m in matches)!=row:
            return 'error:1'
        flags={}
        gs=[]
        ms=[]
        for m in matches:
            key=m[1]
            val=float(m[2])
            if not math.isfinite(val) or abs(val)>1_000_000:
                return 'error:2'
            if key=='G':
                gs.append(val)
            elif key=='M':
                ms.append(val)
            elif key in flags:
                return 'error:25'
            elif key in 'XYZFSPLN':
                flags[key]=val
            else:
                return 'error:20'
        if any(g not in (0,1,4,10,17,20,21,54,90,91,92,92.1,94) for g in gs):
            return 'error:20'
        if any(m not in (2,3,4,5,7,8,9,30) for m in ms):
            return 'error:20'
        if any(sum(g in gs for g in group)>1 for group in ((0,1,4,10,92,92.1),(20,21),(90,91))):
            return 'error:21'
        absolute=True if 90 in gs else False if 91 in gs else self.absolute
        unit=25.4 if 20 in gs else 1. if 21 in gs else self.mm
        mode=0 if 0 in gs else 1 if 1 in gs else self.mode
        axes={i:flags[k]*unit for i,k in enumerate('XYZ') if k in flags}
        feed=flags['F']*unit if 'F' in flags else self.feed
        if not 0<feed<=100000 or not 0<=flags.get('S',0)<=100000:
            return 'error:22'
        if jog and (not axes or 'F' not in flags or ms or any(g not in (20,21,90,91) for g in gs)):
            return 'error:16'
        if 4 in gs:
            if axes or 'P' not in flags or not 0<=flags['P']<=120:
                return 'error:20'
            self.moves.append(Motion(self.intended[:],0.,flags['P'],'dwell'))
        elif 92 in gs or 10 in gs or 92.1 in gs:
            if self.moves:
                return 'error:8'
            if 10 in gs and (flags.get('L')!=20 or flags.get('P') not in (0,1)):
                return 'error:20'
            if 92.1 in gs:
                self.clear_g92()
                axes={}
            elif not axes:
                return 'error:26'
            for i,value in axes.items():
                offset=self.g54 if 10 in gs else self.g92
                offset[i]+=self.work[i]-value
                self.wco[i]=self.g54[i]+self.g92[i]
                self.work[i]=value
            self.intended=self.work[:]
            self.note('offset',self.wco[:])
        elif axes:
            target=self.intended[:]
            for i,value in axes.items():
                target[i]=value if absolute else target[i]+value
            if max(map(abs,target))>100000:
                return 'error:15'
            kind='jog' if jog else 'rapid' if mode==0 else 'feed'
            velocity=6000. if kind=='rapid' else feed
            duration=math.dist(self.intended,target)*60/velocity
            self.moves.append(Motion(target,velocity,duration,kind))
            self.intended=target
        if not jog:
            self.absolute=absolute
            self.mm=unit
            self.mode=mode
            self.feed=feed
            self.spindle=0 if 5 in ms else flags.get('S',self.spindle)
            for code in ms:
                if code in (7,8,9):
                    self.coolant=int(code)
        return 'ok'


class Trace:
    def __init__(self,path,allow_overwrite):
        self.path=path
        self.overwrite=allow_overwrite
        self.written=False

    def write(self,record):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        if self.path.is_symlink() or self.path.is_dir():
            raise ValueError('Choose a regular trace filename.')
        with tempfile.TemporaryDirectory(prefix='.arctic-sim-',dir=self.path.parent) as tmp:
            stage=Path(tmp)/'session.json'
            with stage.open('w',encoding='utf-8') as stream:
                json.dump(record,stream,ensure_ascii=False,allow_nan=False)
            if self.written or self.overwrite:
                for retry in range(8):
                    try:
                        os.replace(stage,self.path)
                        break
                    except PermissionError:
                        if retry==7:
                            raise
                        # A short-lived Windows reader can briefly block replacement.
                        time.sleep(.025)
            else:
                try:
                    os.link(stage,self.path)
                except FileExistsError:
                    raise ValueError('Trace exists. Choose a new path or use --overwrite.')
                except OSError:
                    import shutil
                    with stage.open('rb') as src,self.path.open('xb') as dest:
                        shutil.copyfileobj(src,dest)
            self.written=True


def serve(args,trace_path,on_ready=None):
    """Serve one TCP connection, then close the server and finalize the JSON file."""
    opts=config(args)
    trace=Trace(trace_path,args.overwrite)
    sim=Simulator(opts)
    start=time.monotonic()
    stop=start+args.timeout
    phase='waiting'
    problem=''
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
        if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):
            listener.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        listener.bind((HOST,args.port))
        listener.listen(1)
        port=listener.getsockname()[1]
        def record(final=False):
            entry=dict(format='arctic.fake-grbl.1',host=HOST,port=port,phase=phase,
                       elapsed_seconds=round(time.monotonic()-start,3),problem=problem,**sim.snapshot())
            if final:
                entry.update(commands=sim.commands,events=list(sim.events))
            return entry
        trace.write(record())
        if on_ready:
            on_ready(port)
        try:
            if not select.select([listener],[],[],max(0.,stop-time.monotonic()))[0]:
                raise TimeoutError('No simulator client connected within the time limit.')
            client,address=listener.accept()
            with client:
                listener.close()
                if address[0]!=HOST:
                    raise ValueError('Only the local IPv4 loopback interface is accepted.')
                client.settimeout(1.)
                client.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                phase='connected'
                trace.write(record())
                update=time.monotonic()+.5
                while not sim.detached:
                    if time.monotonic()>=stop:
                        raise TimeoutError('Simulator time limit reached.')
                    ready=select.select([client],[],[],.005 if sim.responses or sim.moves else .1)[0]
                    sim.tick()
                    if ready:
                        data=client.recv(4096)
                        if not data:
                            break
                        sim.receive(data)
                    if sim.detached:
                        break
                    packet=sim.flush()
                    if packet:
                        client.sendall(packet)
                    if time.monotonic()>update:
                        trace.write(record())
                        update=time.monotonic()+.5
            phase='interrupted' if sim.triggered else 'closed'
            if args.fault and not sim.triggered:
                problem='The client disconnected before the requested fault line.'
            elif not sim.status_count and not sim.commands:
                problem='The client closed an empty session.'
        except ConnectionError as exc:
            # A client reacting to a rejected command may send a soft reset and
            # close its socket without reading the startup banner.
            sim.note('client_reset_connection',type(exc).__name__)
            if sim.triggered or sim.resets:
                phase='interrupted'
            elif (sim.status_count and not sim.commands and
                  (sim.pins or sim.position=='no-wco' or sim.blocked or any(sim.work))):
                phase='closed'
            else:
                phase='failed'
                problem='Client closed the TCP connection unexpectedly.'
        except (OSError,ValueError,KeyboardInterrupt) as exc:
            phase='stopped' if isinstance(exc,KeyboardInterrupt) else 'failed'
            problem=str(exc) or 'Simulator stopped.'
        finally:
            trace.write(record(final=True))
    return dict(success=not problem,documents=[],simulator=dict(record(),capture=str(trace_path)))

