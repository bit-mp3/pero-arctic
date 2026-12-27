"""Offline measurements only. No path, network or serial operations."""
from array import array
import io
import json
import math
import re


def number(x, low=.001, high=10000):
    if type(x) not in (int,float) or not low<=x<=high:
        raise ValueError('Check the measurement range.')
    return float(x)


def rounded(x):
    return round(x,7) if x is not None else None


def calibrate(body):
    """Report observed scale, its reciprocal, and optional per-row drift."""
    if not isinstance(body,dict):
        raise ValueError('Expected an object with pairs of measurements.')
    warnings=[]
    result=dict(warnings=warnings)
    allowed={'rows','font_size'}
    for key in ('x','y','height'):
        a,b='expected_'+key,'measured_'+key
        allowed.update((a,b))
        if a not in body and b not in body:
            continue
        target,actual=number(body.get(a)),number(body.get(b))
        ratio=actual/target
        result[key]=dict(expected=target,measured=actual,error_mm=rounded(actual-target),
                         scale=rounded(ratio),correction=rounded(1/ratio),percent=rounded(100/ratio))
        if abs(ratio-1)>.15+1e-8:
            warnings.append('Large difference. Verify units and repeat the measurement.')
        if key=='y' and 'rows' in body:
            rows=body['rows']
            if type(rows) is not int or not 1<=rows<=100000:
                raise ValueError('Count the intervals between lines.')
            result[key].update(pitch_mm=rounded(actual/rows),drift_mm=rounded((actual-target)/rows))
        if key=='height' and 'font_size' in body:
            result[key]['suggested_size']=rounded(number(body['font_size'])/ratio)
    if (set(body)-allowed or len(result)==1 or ('rows' in body and 'y' not in result)
            or ('font_size' in body and 'height' not in result)):
        raise ValueError('Check pairs of expected and measured lengths.')
    if 'y' in result and 'height' in result and abs(result['y']['scale']-1)>.001:
        warnings.append('If you correct the Y scale, remeasure the letter before resizing it.')
    result['warnings']=list(dict.fromkeys(warnings))
    return result


_WORD=re.compile(r'([A-Z])\s*([-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+))')
_COMMENT=re.compile(r'\([^()]*\)')
_LEVELS=re.compile(r'Up\s+([+\-0-9.]+)\s*\|\s*Down\s+([+\-0-9.]+)',re.I)
_EPS=.000001


def _lines(raw, info, warnings):
    if not isinstance(raw,(str,bytes)) or len(raw)>64*1024*1024:
        raise ValueError('Expected a file of at most 64 MiB.')
    if isinstance(raw,str):
        raw=raw.encode('utf-8')
    if raw.startswith(b'\xef\xbb\xbf'):
        raw=raw[3:]
    if raw.lstrip().startswith(b'{'):
        try:
            if raw.count(b',')>2500000:
                raise ValueError
            record=json.loads(raw)
        except (ValueError,RecursionError) as exc:
            raise ValueError('Invalid simulator capture.') from exc
        commands=record.get('commands')
        if record.get('format')!='arctic.fake-grbl.1' or not isinstance(commands,list):
            raise ValueError('Choose the final capture with inline commands, not the status report.')
        info['capture']=True
        stop=len(commands)
        if (record.get('phase','closed')!='closed' or record.get('errors') or record.get('problem')
                or record.get('resets') or record.get('fault_triggered') or not record.get('motion_complete',True)
                or record.get('received',stop)!=stop or record.get('acknowledged',stop)!=stop):
            info['incomplete']=True
            warnings.append('Interrupted capture. Received commands do not prove completed motion.')
        if record.get('fault_triggered') and record.get('fault')!='hold':
            fault=record.get('fault_at')
            if type(fault) is int and 1<=fault<=stop:
                stop=fault-1
        for i in range(stop):
            line=commands[i]
            if not isinstance(line,str) or '\n' in line or '\r' in line:
                raise ValueError('Invalid simulator command.')
            yield line
    else:
        for line in io.BytesIO(raw.replace(b'\r',b'\n') if b'\n' not in raw else raw):
            yield line.decode('utf-8',errors='replace')


class Path:
    def __init__(self):
        self.x=array('d')
        self.y=array('d')
        self.s=array('d')
        self.starts=array('I')
        self.ink=0.

    def start(self,x,y):
        self.starts.append(len(self.x))
        self.x.append(x)
        self.y.append(y)
        self.s.append(0.)

    def add(self,x,y,d):
        self.x.append(x)
        self.y.append(y)
        self.ink+=d
        self.s.append(self.s[-1]+d)

    def xy(self,index):
        return self.x[index],self.y[index]

    def count(self):
        return len(self.starts)-1

    def summary(self):
        if not self.x:
            return dict(width_mm=0.,height_mm=0.,bounds_mm=None)
        a,b,c,d=min(self.x),min(self.y),max(self.x),max(self.y)
        return dict(width_mm=rounded(c-a),height_mm=rounded(d-b),bounds_mm=list(map(rounded,(a,b,c,d))))


def parse(raw,up,down,warnings):
    path=Path()
    info=dict(capture=False,incomplete=False)
    x=y=0.
    z=None
    offset=[0.,0.,0.]
    feed=None
    motion=1
    absolute=True
    writing=False
    enabled=False
    native=False
    dry=Path()
    dry.start(0.,0.)
    units=1.
    seconds=travel=0.
    known=True
    lifts=0
    count=0
    servo=None
    marlin=False
    for n,line in enumerate(_lines(raw,info,warnings),1):
        if n>1500000 or len(line)>4096:
            raise ValueError('Too many commands or excessively long command.')
        if not count and line.strip() in ('; --- Generated by Pero Arctic ---','; Generated by Pero Arctic'):
            native=True
        if not count and native and up is None and line.lstrip().startswith(';'):
            levels=_LEVELS.search(line)
            if levels:
                up,down=(number(float(v),-10000) for v in levels.groups())
                if up==down:raise ValueError('Choose two different Z levels.')
        line=_COMMENT.sub('',line.partition(';')[0]).strip().upper()
        if not line or line in ('%','?','$$','$#','$G','$I','$N','$X','$SLP'):
            continue
        count+=1
        if _WORD.sub('',line).strip():
            raise ValueError(f'Unsupported command on line {n}.')
        values={}
        gs=[]
        ms=[]
        for key,value in _WORD.findall(line):
            val=number(float(value),-1e6,1e6)
            if key=='G':
                gs.append(val)
            elif key=='M':
                ms.append(val)
            elif key in 'XYZFSNPL' and key not in values:
                values[key]=val
            else:
                raise ValueError(f'Invalid axis or repeated value on line {n}.')
        for g in gs:
            if g in (0,1):motion=g
            elif g in (20,21):units=25.4 if g==20 else 1.
            elif g in (90,91):absolute=g==90
            elif g not in (4,17,54,92,94):
                raise ValueError(f'Unsupported G-code on line {n}. Use linear GRBL segments.')
        if 92 in gs:
            for j,axis in enumerate('XYZ'):
                if axis in values:
                    offset[j]=(x,y,z or 0.)[j]-values[axis]*units
            continue
        if 'F' in values:
            feed=number(values['F']*units,.00001,1e6)
        if 4 in gs:
            seconds+=number(values.get('P'),0,100000)/(1000 if marlin else 1)
            continue
        old=writing
        for m in ms:
            if m in (2,30):
                break
            if m==400:
                marlin=True
                continue
            if m in (3,280) and 'S' in values:
                if servo is None:
                    servo=values['S']
                    warnings.append('The first servo setting is treated as pen up.')
                writing=values['S']!=servo
            elif m in (3,4,8):writing=True
            elif m in (5,9):writing=False
            else:raise ValueError(f'Unsupported M-code on line {n}.')
            enabled=True
        if 2 in ms or 30 in ms:break
        xy='X' in values or 'Y' in values
        a,b,c=x,y,z
        if 'X' in values:a=(offset[0] if absolute else x)+values['X']*units
        if 'Y' in values:b=(offset[1] if absolute else y)+values['Y']*units
        if 'Z' in values:
            c=(offset[2] if absolute else z or 0.)+values['Z']*units
            level=c-offset[2]
            enabled=True
            if up is None:
                if xy:raise ValueError('Set both Z levels or begin with a separate Z lift.')
                up=level
                if not native:warnings.append('The first standalone Z is treated as pen up.')
            if native or down is None:
                if not xy:
                    writing=abs(level-up)>_EPS and not (old and (len(path.x)>path.starts[-1]+1
                                                   or abs(level-up)<abs((z or 0.)-offset[2]-up)-_EPS))
            else:
                writing=(1 if down>up else -1)*(level-down)>=-_EPS
        if max(abs(a),abs(b),abs(c or 0.))>1e6:
            raise ValueError('Coordinates out of range.')
        if not old and writing:path.start(x,y)
        if old and not writing:lifts+=1
        dist=math.hypot(a-x,b-y)
        dz=0. if c is None or z is None else c-z
        if dist or dz:
            if motion==0 or feed is None:known=False
            else:seconds+=math.hypot(dist,dz)*60/feed
        if xy and writing and dist:path.add(a,b,dist)
        else:
            travel+=dist
            if dist and not path.x:dry.add(a,b,dist)
        x,y,z=a,b,c
    if not enabled and not info['incomplete']:
        raise ValueError('No pen commands found. Use GRBL Z, servo or valve commands.')
    path.starts.append(len(path.x))
    if writing:
        info['incomplete']=True
        warnings.append('The program ends with the pen down.')
    info.update(path.summary(),strokes=path.count(),lifts=lifts,ink_mm=rounded(path.ink),
                travel_mm=rounded(travel),seconds=rounded(seconds) if known else None)
    if not known:warnings.append('Time unavailable for rapid moves or unknown feed.')
    dry.starts.append(len(dry.x))
    return path,info,dry if not path.x else None


def samples(p,i,q,j):
    """Interpolate at the union of length-normalized vertices in linear time."""
    a,b=p.starts[i],q.starts[j]
    last,stop=p.starts[i+1]-1,q.starts[j+1]-1
    u,v=p.s[last],q.s[stop]
    yield p.xy(a),q.xy(b)
    while a<last or b<stop:
        left=p.s[a+1]/u if a<last else 2.
        right=q.s[b+1]/v if b<stop else 2.
        t=min(left,right)
        if left==t:a+=1
        if right==t:b+=1
        def at(path,k,total,end):
            if k>=end or path.s[k]==t*total:return path.xy(k)
            f=(t*total-path.s[k])/(path.s[k+1]-path.s[k])
            return (path.x[k]+f*(path.x[k+1]-path.x[k]),path.y[k]+f*(path.y[k+1]-path.y[k]))
        yield at(p,a,u,last),at(q,b,v,stop)


def compare(reference,observed,*,up=None,down=None,tolerance=.1):
    tolerance=number(tolerance,0,1000)
    if up is not None or down is not None:
        up,down=number(up,-10000),number(down,-10000)
        if abs(up-down)<.000001:raise ValueError('Choose two different Z levels.')
    warnings=[]
    p,r,pr=parse(reference,up,down,warnings)
    q,o,qr=parse(observed,up,down,warnings)
    i=j=n=0
    x0=y0=dx=dy=None
    peak=total=sx=sy=xx=yy=xu=yv=su=sv=0.
    first=None
    def issue(kind,a,b,d=None):
        return dict(kind=kind,reference_stroke=i+1 if a is not None else None,
                    observed_stroke=j+1 if b is not None else None,
                    reference_xy_mm=list(map(rounded,a)) if a is not None else None,
                    observed_xy_mm=list(map(rounded,b)) if b is not None else None,distance_mm=rounded(d))
    while i<p.count() or j<q.count():
        a=p.xy(p.starts[i]) if i<p.count() else None
        b=q.xy(q.starts[j]) if j<q.count() else None
        gap=(p.count()-i)-(q.count()-j)
        if gap:
            long,k,short,sign=(p,i,b,1) if gap>0 else (q,j,a,-1)
            def aligns(index):
                x,y=long.xy(long.starts[index])
                return math.hypot(x-short[0]+sign*(dx or 0),y-short[1]+sign*(dy or 0))<=tolerance+_EPS
            skip=abs(gap) if short is None else 0
            if short is not None and not aligns(k):
                for step in (*range(1,min(12,abs(gap))),abs(gap)):
                    if aligns(k+step):
                        skip=step
                        break
            if skip:
                if gap>0:
                    first=first or issue('missing',a,None)
                    i+=skip
                else:
                    first=first or issue('extra',None,b)
                    j+=skip
                continue
        for a,b in samples(p,i,q,j):
            x,y=a
            u,v=b
            if n==0:x0,y0=x,y;dx,dy=u-x,v-y
            error=math.hypot(x-u,y-v)
            if error>tolerance+1e-9 and not first:first=issue('xy',a,b,error)
            peak=max(peak,error)
            total+=error*error
            x-=x0;y-=y0;u-=x0+dx;v-=y0+dy
            sx+=x;sy+=y;su+=u;sv+=v
            xx+=x*x;yy+=y*y;xu+=x*u;yv+=y*v
            n+=1
        i+=1
        j+=1
    if not first and r['lifts']!=o['lifts']:first=issue('lift',None,None)
    if not first and (r['incomplete'] or o['incomplete']):first=issue('incomplete',None,None)
    if not first and not n:
        for a,b in samples(pr,0,qr,0):
            d=math.dist(a,b)
            if d>tolerance+1e-9:
                first=issue('travel',a,b,d)
                first['reference_stroke']=first['observed_stroke']=None
                break
    def fit(s,t,s2,st):
        denom=n*s2-s*s
        return rounded((n*st-s*t)/denom) if denom>1e-10 else None
    diff=q.count()-p.count()
    seconds=None if o['seconds'] is None or r['seconds'] is None else rounded(o['seconds']-r['seconds'])
    delta=dict(strokes=diff,lifts=o['lifts']-r['lifts'],missing_strokes=max(0,-diff),extra_strokes=max(0,diff),
               dx_mm=rounded(dx),dy_mm=rounded(dy),scale_x=fit(sx,su,xx,xu),scale_y=fit(sy,sv,yy,yv),
               max_error_mm=rounded(peak) if n else None,rms_error_mm=rounded(math.sqrt(total/n)) if n else None,
               seconds=seconds,first_difference=first)
    return dict(reference=r,observed=o,delta=delta,match=first is None,warnings=list(dict.fromkeys(warnings)))
