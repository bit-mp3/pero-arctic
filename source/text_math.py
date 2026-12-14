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
    while i<len(latex):
        c=latex[i]
        if c in '{([':depth+=1
        elif c in '})]':depth=max(0,depth-1)
        if not depth and i>0:
            if c in '=+-':cuts.append(i)
            elif c=='\\':
                command=re.match(r'\\(?:approx|pm|mp|leq?|geq?|neq)\b',latex[i:])
                if command:cuts.append(i)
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
