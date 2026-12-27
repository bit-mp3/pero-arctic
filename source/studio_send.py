"""Two-step GRBL CLI. The plan holds typed geometry, never executable commands.

Opening a port is possible only in execute(), after both explicit confirmations,
revalidation, an exclusive attempt marker, and a writable local report.
"""
from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import time

SCHEMA='arctic.grbl-plan/1'
TTL=300
MAX_PLAN_BYTES=48*1024*1024


def add_arguments(parser):
    group=parser.add_argument_group('Single-page GRBL delivery (opt-in, two separate calls)')
    group.add_argument('--prepare-send',metavar='PLAN.json',help='Save a single-use plan offline, without opening a port')
    group.add_argument('--send-plan',metavar='PLAN.json',help='Check the plan and run exactly one confirmed attempt')
    group.add_argument('--confirm-motion',metavar='SHA256',help='Approve this exact plan for one motion attempt')
    group.add_argument('--tcp',metavar='IP:PORT',help='Local GRBL IPv4 endpoint for both steps')
    group.add_argument('--device',metavar='COMn',help='GRBL serial port for both steps')
    group.add_argument('--baud',type=int,metavar='RATE')
    group.add_argument('--origin-wco',metavar='X,Y,Z',help='Expected GRBL work coordinate offset, in mm')
    group.add_argument('--pen-only',action='store_true',help='Confirm a dedicated pen servo or pen valve')
    group.add_argument('--draw',action='store_true',help='Confirm pen-down motion for servo or valve profiles')
    group.add_argument('--cancel-file',metavar='FILE',help='Creating this local file during delivery cancels the job')


def validate_args(args,argv):
    if not (args.prepare_send or args.send_plan):
        if any(v is not None for v in (args.prepare_send,args.send_plan,args.confirm_motion,args.tcp,args.device,
                                        args.baud,args.origin_wco,args.cancel_file)) or args.draw or args.pen_only:
            raise ValueError('Motion options require --prepare-send or --send-plan.')
        return
    if (args.prepare_send is not None)==(args.send_plan is not None):
        raise ValueError('Separate --prepare-send and --send-plan into two invocations.')
    if args.help or args.fake_grbl or args.capture or args.list_fonts or args.list_profiles or args.analyze:
        raise ValueError('Motion plans require a separate command without help, analysis or simulator options.')
    if args.overwrite:
        raise ValueError('Use fresh filenames for the plan, outputs and the report. Overwriting is disabled.')
    if args.draw==args.travel_only:
        raise ValueError('Choose exactly one of --travel-only or --draw for both steps.')
    consumed=set()
    allowed={'--send-plan','--confirm-motion','--tcp','--device','--baud','--origin-wco','--pen-only',
             '--draw','--cancel-file','--report','--profile','--travel-only','--out','-o'}
    simulator={'--capture','--port','--timeout','--realtime','--speed-factor','--ack-delay','--fault',
               '--fault-at','--wco','--wpos','--ov','--position-report','--initial-state','--pins'}
    for word in argv:
        if not (word.startswith('--') or word in ('-o','-f','-h')):
            continue
        key=word.split('=',1)[0]
        if key in simulator or (args.send_plan and key not in allowed):
            raise ValueError(f'Unsupported option for this motion step: {key}')
        if key in consumed:
            raise ValueError('Duplicate option for motion plan: '+key)
        consumed.add(key)
    if args.prepare_send:
        if args.confirm_motion is not None or args.cancel_file is not None or len(args.inputs)!=1:
            raise ValueError('Prepare one input. Only --send-plan accepts --confirm-motion and --cancel-file.')
        if any(v is not None for v in (args.feed,args.travel,args.wait,args.servo_up,args.servo_down,
                                        args.steps_x,args.steps_y)):
            raise ValueError('Specify all device parameters inside the same local --profile JSON file.')
    elif args.inputs or not re.fullmatch('[a-fA-F0-9]{64}',args.confirm_motion or ''):
        raise ValueError('Use --send-plan with --confirm-motion and the full plan SHA-256, without other inputs.')
    target(args)
    expected_offset(args.origin_wco)


def target(args):
    from device_sender import SPEEDS,tcp_endpoint
    if (args.device is None)==(args.tcp is None):
        raise ValueError('Specify exactly one local --tcp IPv4:port or --device COMn.')
    if args.tcp is not None:
        match=re.fullmatch(r'([0-9.]+):([0-9]{1,5})',args.tcp)
        if not match or args.baud is not None:
            raise ValueError('Use a numeric --tcp IPv4:port without --baud.')
        host,port=match.group(1),int(match.group(2))
        tcp_endpoint(host,port)
        return dict(type='tcp',host=host,port=port)
    if not re.fullmatch(r'COM[1-9][0-9]{0,3}',args.device.upper()) or args.baud not in SPEEDS:
        raise ValueError('Choose an explicit --device COMn and supported --baud rate.')
    return dict(type='serial',device=args.device.upper(),baud=args.baud)


def expected_offset(value):
    if not value or not re.fullmatch(r'[+-]?\d{1,5}(?:\.\d{1,6})?(?:,[+-]?\d{1,5}(?:\.\d{1,6})?){2}',value):
        raise ValueError('Supply --origin-wco=X,Y,Z in mm from a verified GRBL status for both steps.')
    return [float(v) for v in value.split(',')]


def validate_profile(args,profile):
    if not args.profile.lower().endswith('.json') or not {'xmin','xmax','ymin','ymax'}<=profile.keys():
        raise ValueError('Provide a GRBL --profile JSON with explicit xmin, ymin, xmax and ymax in mm.')
    mode=profile['mode']
    if mode=='grbl_z':
        if not args.travel_only or args.pen_only:
            raise ValueError('Use --travel-only for GRBL Z. For Z printing use the main print panel.')
    elif mode in ('grbl_servo','grbl_valve'):
        if not args.pen_only:
            raise ValueError('Confirm a dedicated pen actuator with --pen-only. Never use a spindle or laser.')
    else:
        raise ValueError('This delivery mode only supports GRBL pen plotters.')
    if profile['dry'] is not args.travel_only:
        raise ValueError('Profile dry mode does not match the confirmed mode.')
    if profile.get('return_home'):
        raise ValueError('Set return_home to false for CLI delivery. No automatic return is allowed.')


def canonical(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def summary(plan,digest):
    return dict(sha256=digest,program_sha256=plan['program_sha256'],page=plan['page'],target=plan['target'],
                origin_wco_mm=plan['origin_wco_mm'],profile=plan['profile'],expires_unix=plan['created_unix']+TTL,
                bounds_mm=plan['bounds_mm'],limits_mm=plan['limits_mm'],commands=plan['commands'],
                inspection=plan['inspection'],expected_end_mm=plan['expected_end_mm'])


def assemble(layer,job,args,page,created,nonce):
    profile=job.profile
    validate_profile(args,profile)
    # Check the copied values too, independent of the renderer or caller.
    if job.protocol!='grbl' or job.dry is not args.travel_only or not job.commands:
        raise ValueError('Unverified device mode.')
    w,h=layer['width'],layer['height']
    if any(type(n) not in (int,float) or not math.isfinite(n) or not 0<n<=2000 for n in (w,h)):
        raise ValueError('Invalid motion sheet dimensions.')
    if layer.get('missing') or any(x<0 or y<0 or x>w or y>h for line in layer['strokes'] for x,y in line):
        raise ValueError('The selected page must fit inside the sheet with no missing glyphs.')
    if type(page) is not int or page<1:
        raise ValueError('Invalid page number.')
    end=[round(v*(-1 if profile.get('flip_'+axis) else 1),3)
         for v,axis in zip(layer['strokes'][-1][-1],'xy')]
    if job.mode=='grbl_z':
        end.append(round(profile['up'],3))
    return dict(schema=SCHEMA,created_unix=created,nonce=nonce,page=page,target=target(args),
                plan_file=os.path.normcase(os.path.realpath(os.path.expanduser(args.send_plan or args.prepare_send))),
                inspection=['?','$$'],expected_end_mm=end,
                origin_wco_mm=expected_offset(args.origin_wco),profile=profile,width_mm=w,height_mm=h,
                strokes=layer['strokes'],bounds_mm=job.bounds,limits_mm=job.limits,
                commands=len(job.commands),program_sha256=sha(job.file().encode('ascii')))


def prepare(layer,job,args,page):
    if not job:
        raise ValueError('No valid motion program for this page.')
    plan=assemble(layer,job,args,page,int(time.time()),secrets.token_hex(16))
    raw=canonical(plan)+b'\n'
    if len(raw)>MAX_PLAN_BYTES:
        raise ValueError('Motion plans must fit in 48 MiB.')
    return raw,summary(plan,sha(raw))


def verify(raw,args,profile):
    from device_profiles import program
    validate_profile(args,profile)
    digest=sha(raw)
    if len(raw)>MAX_PLAN_BYTES or not hmac.compare_digest(digest,args.confirm_motion.lower()):
        raise ValueError('Plan SHA-256 mismatch. Prepare and review a new plan.')
    plan=json.loads(raw)
    if not isinstance(plan,dict) or plan.get('schema')!=SCHEMA or not re.fullmatch('[a-f0-9]{32}',str(plan.get('nonce',''))):
        raise ValueError('Invalid GRBL plan.')
    created=plan.get('created_unix')
    if type(created) is not int or not 0<=time.time()-created<TTL:
        raise ValueError('Plan expired or timestamp is invalid. Prepare and review a new plan.')
    job=program(plan.get('strokes'),profile)
    layer=dict(strokes=plan['strokes'],width=plan.get('width_mm'),height=plan.get('height_mm'))
    actual=assemble(layer,job,args,plan.get('page'),created,plan['nonce'])
    # Byte-for-byte canonical reconstruction also rejects duplicates, unknown
    # keys, alternate device profiles, command text and altered plan summaries.
    if canonical(actual)+b'\n'!=raw:
        raise ValueError('Plan, actual commands, target, WCO or profile changed. Prepare a new plan.')
    return actual,job,summary(actual,digest)


def checked_driver(plan,cancel_file):
    from device_sender import Driver,Cancelled

    class CheckedDriver(Driver):
        """Keep the standard handshake, acknowledgement loop, abort and final Idle."""
        offset_seen=False
        override_seen=False
        work_mm=None
        controller=None
        last_poll=0.

        def check(self):
            super().check()
            # This also runs immediately before the first physical command.
            if not self.ready and not 0<=time.time()-plan['created_unix']<TTL:
                raise ValueError('Motion plan expired before handshake completed.')
            if not self.ready and cancel_file.exists():
                raise Cancelled()

        def line(self,deadline):
            line=super().line(deadline)
            if not line.startswith('<'):
                return line
            keys=re.findall(r'\|([A-Za-z]+):',line)
            if len(keys)!=len(set(keys)):
                raise ValueError('Ambiguous GRBL status.')
            fields=dict(re.findall(r'\|([A-Za-z]+):([^|>]*)',line))
            if not line.startswith(('<Idle|','<Run|')) or any(c in fields.get('Pn','') for c in 'XYZD'):
                raise ValueError('GRBL is blocked, paused or reporting an active limit.')
            def vector(key):
                actual=[float(v) for v in fields[key].split(',')]
                if len(actual)!=3 or not all(map(math.isfinite,actual)):
                    raise ValueError('Invalid GRBL coordinates.')
                return actual
            if 'WCO' in fields:
                actual=vector('WCO')
                if any(abs(a-b)>.005 for a,b in zip(actual,plan['origin_wco_mm'])):
                    raise ValueError('GRBL WCO differs from the verified work origin.')
                self.offset_seen=True
            if 'MPos' in fields:
                work=[a-b for a,b in zip(vector('MPos'),plan['origin_wco_mm'])]
                if 'WPos' in fields and any(abs(a-b)>.005 for a,b in zip(work,vector('WPos'))):
                    raise ValueError('Conflicting GRBL positions.')
                self.work_mm=work
            else:
                self.work_mm=vector('WPos')
            if self.ready:
                xmin,ymin,xmax,ymax=self.job.limits
                x,y=self.work_mm[:2]
                if not xmin-.05<=x<=xmax+.05 or not ymin-.05<=y<=ymax+.05:
                    raise ValueError('Reported coordinates exceed the confirmed work area.')
            if 'Ov' in fields:
                if fields['Ov']!='100,100,100':
                    raise ValueError('GRBL overrides must be 100,100,100 for a verified plan.')
                self.override_seen=True
            allowed={'grbl_servo':'S','grbl_valve':'F'}.get(self.job.mode,'') if self.ready else ''
            if fields.get('A') and fields['A']!=allowed:
                raise ValueError('An unexpected GRBL accessory is active.')
            return line

        def inspect_settings(self):
            self.send(b'$$\n')
            deadline=time.monotonic()+4
            values={}
            for _ in range(256):
                line=self.line(deadline)
                if line=='ok':
                    break
                item=re.fullmatch(r'\$([0-9]+)=([-+]?[0-9]+(?:\.[0-9]+)?)(?:\s*\(.*\))?',line)
                if item:
                    key=int(item.group(1))
                    value=float(item.group(2))
                    if not math.isfinite(value) or key in values:
                        raise ValueError('Ambiguous GRBL setting.')
                    values[key]=value
                elif not line.startswith('<'):
                    raise ValueError('Unknown GRBL settings response.')
            else:
                raise ValueError('Unfinished GRBL settings response.')
            if not {13,32,130,131}<=values.keys() or values[13]!=0 or values[32]!=0:
                raise ValueError('A GRBL pen controller with millimetre reporting and laser mode off is required.')
            xmin,ymin,xmax,ymax=self.job.limits
            if xmax-xmin>values[130]+.0001 or ymax-ymin>values[131]+.0001:
                raise ValueError('Configured XY span exceeds GRBL maximum travel.')
            profile=self.job.profile
            if self.job.mode=='grbl_servo' and max(profile['high'],profile['low'])>values.get(30,-1):
                raise ValueError('Servo setting exceeds the controller limit.')
            if max(profile['feed'],profile['travel'])>min(values.get(110,0),values.get(111,0)):
                raise ValueError('Profile feed exceeds GRBL axis rates.')
            self.controller=dict(span_mm=[values[130],values[131]],axis_rates=[values[110],values[111]])

        def handshake(self):
            # Real GRBL alternates WCO and Ov across status reports. Poll only
            # while idle, without waking, resetting, homing or unlocking it.
            super().handshake()
            self.inspect_settings()
            self.offset_seen=self.override_seen=False
            end=time.monotonic()+3.8
            while True:
                super().handshake()
                if self.offset_seen and self.override_seen:
                    self.last_poll=time.monotonic()
                    return
                if time.monotonic()>end:
                    raise ValueError('Missing WCO or Ov in GRBL status. Verify the controller settings.')
                self.stop_event.wait(.085)

        def ack(self,command,timeout=40):
            if time.monotonic()-self.last_poll>.5:
                self.grbl_state()
                self.last_poll=time.monotonic()
            super().ack(command,timeout)

        def sync(self,timeout=65):
            self.offset_seen=self.override_seen=False
            super().sync(timeout)
            if self.phase!='finishing':
                return
            deadline=time.monotonic()+3.8
            while not (self.offset_seen and self.override_seen):
                if time.monotonic()>=deadline:
                    raise ValueError('Final work offset or overrides could not be verified.')
                self.stop_event.wait(.085)
                if not self.grbl_state():
                    raise ValueError('Unexpected movement after the final Idle status.')
            if not self.work_mm or any(abs(a-b)>.05 for a,b in zip(self.work_mm,plan['expected_end_mm'])):
                raise ValueError('Final GRBL position differs from the confirmed endpoint.')

    return CheckedDriver()


def _wait_tick():
    time.sleep(.025)


@contextlib.contextmanager
def exclusive_device(device):
    """Reserve both existing Arctic desktop instances for the duration of a real job."""
    if os.name!='nt':
        raise ValueError('CLI delivery requires Arctic for Windows. The offline simulator is available.')
    import ctypes
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_bool,ctypes.c_wchar_p]
    kernel.CreateMutexW.restype=ctypes.c_void_p
    kernel.CloseHandle.argtypes=[ctypes.c_void_p]
    base='Local\\PeroArctic-'+os.environ.get('USERNAME','user')
    handles=[]
    try:
        for suffix in ('','-precision'):
            handle=kernel.CreateMutexW(None,False,base+suffix)
            error=ctypes.get_last_error()
            if not handle:
                raise ctypes.WinError(error)
            handles.append(handle)
            if error==183:
                raise ValueError('Close the Arctic and Precision windows and any running delivery first.')
        yield
    finally:
        for handle in reversed(handles):
            kernel.CloseHandle(handle)


def execute(args,profile,dest,read_bytes):
    path=dest.plan
    raw=read_bytes(path,MAX_PLAN_BYTES)
    plan,job,details=verify(raw,args,profile)
    with exclusive_device(plan['target']):
        return deliver(plan,job,details,dest,read_bytes,raw)


def deliver(plan,job,details,dest,read_bytes,raw):
    path=dest.plan
    cancel=dest.cancel
    if cancel.exists() or cancel.is_symlink():
        raise ValueError('Cancellation marker is already present. No connection was opened.')
    driver=checked_driver(plan,cancel)
    result=dict(success=False,phase='preparing',plan=details,cancel_file=str(cancel),report=str(dest.report))
    dest.start_report(result)
    # A failed connection may still have sent commands. Never retry even if
    # the process is killed before reaching the final report.
    with dest.used.open('x',encoding='utf-8') as file:
        file.write(details['sha256']+'\n')
        file.flush()
        os.fsync(file.fileno())
    if read_bytes(path,MAX_PLAN_BYTES)!=raw:
        raise ValueError('The plan changed before connection. Prepare a new one.')
    interrupted=False
    cancelled=False
    try:
        driver.start(job,plan['target'])
        while driver.active or driver.worker.is_alive():
            if cancel.exists():
                cancelled=True
                driver.cancel()
                break
            _wait_tick()
    except KeyboardInterrupt:
        interrupted=True
        driver.cancel()
    except BaseException:
        driver.cancel()
        raise
    finally:
        end=time.monotonic()+4
        while driver.worker and driver.worker.is_alive() and time.monotonic()<end:
            try:
                time.sleep(.02)
            except KeyboardInterrupt:
                interrupted=True
                driver.cancel()
    status=driver.status()
    result.update(phase=status['phase'],acknowledged_commands=status['completed'],commands=status['count'],
                  controller=driver.controller,last_work_mm=driver.work_mm)
    if interrupted or cancelled or status['phase']=='cancelled':
        result.update(phase='cancelled',error=status['problem'] or
                      'Cancelled. Verify the actual pen position and controller state before any new job.')
        return 130,result
    if status['phase']!='done' or status['active'] or status['completed']!=status['count']:
        result.update(error=status['problem'] or 'Delivery stopped. Check controller state and pen position.')
        return 1,result
    result.update(success=True)
    return 0,result
