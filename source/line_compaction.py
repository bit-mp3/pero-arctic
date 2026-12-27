"""Choose line spacing from the actual pen paths, with a visible ink clearance."""
import math

try:
    from rust_trajectory import line_profile
except ImportError:
    line_profile = None

BIN = 0.5
PEN_WIDTH = 0.45

def profile(strokes,padding=0):
    if line_profile is not None:
        result = line_profile(strokes, padding, BIN)
        if result is not None:
            return result
    return _python_profile(strokes, padding)

def _python_profile(strokes,padding=0):
    result={}
    for stroke in strokes:
        if not stroke:continue
        pairs=zip(stroke,stroke[1:]) if len(stroke)>1 else [(stroke[0],stroke[0])]
        for p,q in pairs:
            x1,y1=p;x2,y2=q
            lo,hi=sorted((x1,x2))
            for key in range(math.floor(lo/BIN),math.floor(hi/BIN)+1):
                if abs(x2-x1)<1e-9:ys=(y1,y2)
                else:
                    a=max(lo,key*BIN);b=min(hi,(key+1)*BIN)
                    ys=(y1+(a-x1)*(y2-y1)/(x2-x1),y1+(b-x1)*(y2-y1)/(x2-x1))
                old=result.get(key,(float('inf'),-float('inf')))
                result[key]=(min(old[0],*ys),max(old[1],*ys))
    if padding:
        expanded={};radius=math.ceil(padding/BIN)
        for key,(lo,hi) in result.items():
            for x in range(key-radius,key+radius+1):
                old=expanded.get(x,(float('inf'),-float('inf')))
                expanded[x]=(min(old[0],lo),max(old[1],hi))
        result=expanded
    return result

def inspect_spacing(pages,lines,clearance,resolve=None):
    groups={};top=0.;bottom=0.
    for line in lines:
        page=line['page']
        start,end=line.get('stroke_start',0),line.get('stroke_end',0)
        # A continuous quote rail spans all wrapped rows in its own reserved
        # margin. Keep every other path, including vertical ink and drawings.
        if line.get('quote_line') is True and (line.get('fixed_rules') or [None])[-1]==end-1:
            end-=1
        strokes=pages[page][start:end] if page<len(pages) else []
        ink=profile(resolve(strokes) if resolve else strokes,clearance/2)
        if ink:
            top=min(top,min(v[0]-line['y'] for v in ink.values()))
            bottom=max(bottom,max(v[1]-line['y'] for v in ink.values()))
        groups.setdefault((page,line['col']),[]).append((line,ink))
    correction=-float('inf');minimum=float('inf')
    reach=bottom-top+clearance
    for group in groups.values():
        for i,(first,upper) in enumerate(group):
            if not upper:continue
            for j in range(i+1,len(group)):
                second,lower=group[j]
                if second['y']-first['y']>reach+2:break
                shared=upper.keys()&lower.keys()
                if not shared:continue
                gap=min(lower[k][0]-upper[k][1] for k in shared)
                minimum=min(minimum,gap)
                correction=max(correction,(clearance-gap)/(j-i))
    return correction,minimum,max(0.5,reach)

def compact(layout,initial,font_size,gap,*,resolve=None,info=None):
    clearance=max(.2,min(3,float(gap)))+PEN_WIDTH+.05
    step=max(.5,float(initial));floor=max(.5,font_size*.12)
    best=None
    for attempt in range(7):
        pages,lines=layout(step)
        adjustment,minimum,fallback=inspect_spacing(pages,lines,clearance,resolve)
        if minimum>=clearance-.01:
            best=(pages,lines,step)
        if adjustment==-float('inf'):
            target=floor
        else:
            target=max(floor,math.ceil((step+adjustment+.015)*10)/10)
        if abs(target-step)<.11 and minimum>=clearance-.01:
            # Starting at this exact step will stop on the very first pass.
            # Do not alias a rounded or a fallback step from the retry limit.
            if info is not None and step == round(step, 2):
                info['converged_spacing'] = step
            break
        if attempt==6:
            if best is None:
                step=max(step+max(0,adjustment)+.1,fallback)
                pages,lines=layout(step)
                _,minimum,_=inspect_spacing(pages,lines,clearance,resolve)
                if minimum<clearance-.01:
                    raise ValueError('Не удалось подобрать безопасный интервал. Уменьшите размер почерка.')
                best=(pages,lines,step)
            pages,lines,step=best
            break
        step=target
    else:
        pages,lines,step=best
    for line in lines:
        line['effective_line_spacing']=round(step,2)
        line['compact_gap_mm']=gap
    return pages,lines
