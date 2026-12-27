"""Render display equations at a shared glyph size; break long equations at operators."""
import re

def standalone_math(text):
    m=re.fullmatch(r'\s*(?:(\d+(?:\.\d+)*[.)])\s*)?(\${1,2})([^$]+?)\2\s*([.,;:]?)\s*',text)
    if m:return {'prefix':m[1] or '', 'latex':m[3], 'suffix':m[4] or '', 'expr_start':m.start(3),'expr_end':m.end(3)}
    m=re.fullmatch(r'\s*\[formula:(.+)\]\s*',text)
    if m:return {'prefix':'','latex':m[1],'suffix':'','expr_start':m.start(1),'expr_end':m.end(1)}
    return None

def formula_key(latex,occurrence=0):return latex+'␟'+str(occurrence)

def split_math(latex):
    depth=0;cuts=[0];i=0
    # A matrix/case block is one indivisible atom even when its rows contain
    # operators. Ignore escaped braces and delimiters around a whole system.
    blocks=fences=0
    while i<len(latex):
        c=latex[i]
        if c=='\\':
            command=re.match(r'\\([A-Za-z]+|.)',latex[i:])
            if command:
                name=command[1]
                if name=='begin':blocks+=1
                elif name=='end':blocks=max(0,blocks-1)
                elif name=='left':fences+=1
                elif name=='right':fences=max(0,fences-1)
                elif not (depth or blocks or fences) and i and name in ('approx','pm','mp','le','leq','ge','geq','neq'):
                    cuts.append(i)
                i+=len(command[0])
                continue
        if c in '{([':depth+=1
        elif c in '})]':depth=max(0,depth-1)
        if not (depth or blocks or fences) and i>0 and c in '=+-':cuts.append(i)
        i+=1
    cuts.append(len(latex))
    cuts=sorted(set(cuts))
    return [(latex[a:b],a,b) for a,b in zip(cuts,cuts[1:]) if latex[a:b].strip()]

def render_display(latex,render,width):
    whole=render(latex)
    if not whole.get('success'):raise ValueError(whole.get('error','Не удалось отрисовать формулу'))
    if whole['width_mm']<=width:return [(latex,0,len(latex),whole)]
    parts=split_math(latex);rows=[];current='';start=0;end=0
    for text,a,b in parts:
        proposed=current+text;result=render(proposed)
        if current and result['width_mm']>width:
            rows.append((current,start,end,render(current)))
            current=text;start=a;end=b
        else:
            if not current:start=a
            current=proposed;end=b
    if current:rows.append((current,start,end,render(current)))
    # Only the horizontal scale of an unbreakable atom may change, never its height.
    for _,_,_,result in rows:
        if result['width_mm']>width:
            ratio=width/result['width_mm']
            result['strokes']=[[[round(x*ratio,3),y] for x,y in st] for st in result['strokes']]
            result['width_mm']=width
    return rows
