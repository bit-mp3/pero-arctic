"""Print-only path preparation. Font and editor data remain untouched."""
from itertools import compress

try:
    from rust_trajectory import preparation_mask
except ImportError:
    preparation_mask = None

TOLERANCE_MM=.02

def simplify(stroke,tolerance=TOLERANCE_MM):
    points=[]
    for p in stroke:
        point=list(p)
        if not points or point!=points[-1]:points.append(point)
    if len(points)<=2:return points
    keep={0,len(points)-1};stack=[(0,len(points)-1)];limit=tolerance*tolerance
    while stack:
        a,b=stack.pop();x,y=points[a];dx=points[b][0]-x;dy=points[b][1]-y;length=dx*dx+dy*dy
        best=limit;chosen=None
        for i in range(a+1,b):
            px,py=points[i];t=max(0,min(1,((px-x)*dx+(py-y)*dy)/length)) if length else 0
            distance=(px-x-t*dx)**2+(py-y-t*dy)**2
            if distance>best:best=distance;chosen=i
        if chosen is not None:
            keep.add(chosen);stack.extend(((a,chosen),(chosen,b)))
    return [points[i] for i in sorted(keep)]

def prepare(strokes):
    mask = preparation_mask(strokes) if preparation_mask is not None else None
    if mask is None:
        return [simplify(stroke) for stroke in strokes if stroke]
    result = []
    start = 0
    for stroke in strokes:
        if not stroke:
            continue
        end = start + len(stroke)
        if mask[start] == 2:
            # Duplicate points, close ties and tolerance boundaries.
            result.append(simplify(stroke))
        else:
            # Copy original coordinates, including integers and signed zeros.
            result.append(list(map(list, compress(stroke, mask[start:end]))))
        start = end
    return result

def serpentine(strokes,lines):
    result=[];cursor=0;row=0
    for line in lines:
        start=int(line.get('stroke_start',0));end=int(line.get('stroke_end',0))
        if end<=start:continue
        if start<cursor or end>len(strokes):raise ValueError('Некорректные границы строки для печати змейкой')
        result.extend(strokes[cursor:start]);group=strokes[start:end]
        if row%2:group=[list(reversed(stroke)) for stroke in reversed(group)]
        result.extend(group);cursor=end;row+=1
    result.extend(strokes[cursor:])
    return result
