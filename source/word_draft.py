"""Editable OOXML copy of Arctic documents. No Office, external files or links."""
from __future__ import annotations

import asyncio
import base64
import collections
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
import time
from xml.etree import ElementTree as ET
import zipfile

from aiohttp import web
from PIL import Image, ImageDraw, ImageOps

from table_engine import normalize
from writing_styles import PLAIN, WritingStyles


MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
OFFICE = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PACKAGE = 'http://schemas.openxmlformats.org/package/2006/relationships'
DRAW = 'http://schemas.openxmlformats.org/drawingml/2006/'
NS = {'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
      'm':'http://schemas.openxmlformats.org/officeDocument/2006/math',
      'r':OFFICE, 'wp':DRAW+'wordprocessingDrawing', 'a':DRAW+'main', 'pic':DRAW+'picture'}
MAX_MEDIA = 32 * 1024**2
MAX_XML = 32 * 1024**2
MAX_BODY = 64 * 1024**2
BAD_CHARS = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]')
INLINE = re.compile(r'(?<!\\)(\${1,2})([^$\n]{1,4096}?)\1|\[formula:([^\]\n]{1,4096})\]')
SYMBOLS = {
    'le':'≤','ge':'≥','leq':'≤','geq':'≥','approx':'≈','neq':'≠','ne':'≠','infty':'∞',
    'pm':'±','times':'×','div':'÷','cdot':'·','circ':'°','degree':'°','partial':'∂',
    'to':'→','rightarrow':'→','leftarrow':'←','sum':'∑','int':'∫','prod':'∏','nabla':'∇',
    'ldots':'…','dots':'…','%':'%','{':'{','}':'}','_':'_',',':' ',';':' ','!':'',
    'sin':'sin','cos':'cos','tan':'tan','ln':'ln','log':'log','exp':'exp','lim':'lim'
}
SYMBOLS.update(dict(zip('alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau upsilon phi chi psi omega'.split(),
                        'αβγδεζηθικλμνξοπρστυφχψω')))
SYMBOLS.update({k.capitalize():v.upper() for k,v in list(SYMBOLS.items()) if 'α' <= v <= 'ω'})
SYMBOLS.update({'&':'&','leftrightarrow':'↔','Rightarrow':'⇒','Leftarrow':'⇐','Leftrightarrow':'⇔',
                'uparrow':'↑','downarrow':'↓','mapsto':'↦','quad':'  ','qquad':'    ',' ':' '})
ACCENTS = {
    r'\vec':'\u20d7', r'\overrightarrow':'→', r'\overleftarrow':'←', r'\overleftrightarrow':'↔',
    r'\hat':'\u0302', r'\widehat':'^', r'\tilde':'\u0303', r'\widetilde':'~', r'\dot':'\u0307',
    r'\ddot':'\u0308', r'\dddot':'\u20db', r'\check':'\u030c', r'\breve':'\u0306',
    r'\acute':'\u0301', r'\grave':'\u0300'
}
MATRIX_FENCES = {'pmatrix':('(',')'), 'bmatrix':('[',']'), 'Bmatrix':('{','}'),
                 'vmatrix':('|','|'), 'Vmatrix':('‖','‖'), 'cases':('{','')}
DELIMITERS = {**{c:c for c in '()[]|‖⟨⟩'}, '.':'', r'\{':'{', r'\}':'}', r'\lbrace':'{', r'\rbrace':'}',
              r'\langle':'⟨',r'\rangle':'⟩',r'\Vert':'‖',r'\|':'‖',r'\vert':'|',r'\lvert':'|',r'\rvert':'|'}


def _n(v, default, low=.1, high=2000):
    if type(v) in (float, int) and low <= v <= high:
        return float(v)
    return default


def _twips(mm):
    return str(round(mm*1440/25.4))


def _text(value):
    if not isinstance(value, str):
        raise ValueError()
    return BAD_CHARS.sub('\ufffd', value)


def _node(parent, tag, **attrs):
    return ET.SubElement(parent,tag, {k:str(v) for k,v in attrs.items()})


def _w(parent, tag, **attrs):
    return _node(parent,'w:'+tag,**{'w:'+k:v for k,v in attrs.items()})


def _m(parent, tag, **attrs):
    return _node(parent,'m:'+tag,**{'m:'+k:v for k,v in attrs.items()})


def _xml(element):
    return ET.tostring(element, encoding='utf-8', xml_declaration=True)


def _math_run(text):
    item = ET.Element('m:r')
    _m(item,'t').text = text
    return item


class _Equation:
    """Parse a deliberately small TeX subset. Fail as a unit and keep unknown input."""
    def __init__(self, value):
        if not value.strip() or len(value)>4096 or '\n' in value:
            raise ValueError()
        self.tokens = re.findall(r'\\[a-zA-Z]+|\\.|.',value)
        self.index = 0

    def peek(self):
        return self.tokens[self.index] if self.index<len(self.tokens) else ''

    def pop(self):
        result = self.peek()
        if not result:
            raise ValueError()
        self.index += 1
        return result

    def group(self, depth, closing='}'):
        if self.pop() != ('{' if closing=='}' else '['):
            raise ValueError()
        values = self.sequence(depth+1,closing)
        if self.pop()!=closing or not values:
            raise ValueError()
        return values

    @staticmethod
    def delimiter(parts, left, right):
        if not parts or (not left and not right):
            raise ValueError()
        node = ET.Element('m:d')
        props = _m(node,'dPr')
        _m(props,'begChr',val=left)
        _m(props,'endChr',val=right)
        _m(node,'e').extend(parts)
        return [node]

    def environment_name(self):
        if self.pop() != '{':
            raise ValueError()
        name = []
        while self.peek() != '}':
            if len(name)>24:
                raise ValueError()
            name.append(self.pop())
        self.pop()
        return ''.join(name)

    def environment(self, depth):
        name = self.environment_name()
        if name not in MATRIX_FENCES and name not in ('matrix','aligned','gathered'):
            raise ValueError()
        rows = [[]]
        ends = ('&',r'\\',r'\end')
        while True:
            cell = self.sequence(depth+1,ends)
            end = self.pop()
            if end==r'\end' and len(rows)>1 and not cell and not rows[-1]:
                rows.pop()
            else:
                rows[-1].append(cell)
            if len(rows)>100 or len(rows[-1])>64:
                raise ValueError()
            if end==r'\end':
                if self.environment_name()!=name:
                    raise ValueError()
                break
            if end==r'\\':
                rows.append([])
        count = max(map(len,rows))
        if count*len(rows)>1024 or not any(any(row) for row in rows):
            raise ValueError()
        if name in ('aligned','gathered') or (name=='cases' and count==1):
            node = ET.Element('m:eqArr')
            for row in rows:
                line = _m(node,'e')
                for pos,parts in enumerate(row):
                    if pos:
                        # The Word alignment point belongs to the first run after &.
                        if not parts or parts[0].tag!='m:r':
                            parts.insert(0,_math_run(''))
                        run=parts[0]
                        if run[0].tag!='m:rPr':
                            run.insert(0,ET.Element('m:rPr'))
                        _m(run[0],'aln')
                    line.extend(parts)
        else:
            node = ET.Element('m:m')
            props = _m(node,'mPr')
            _m(props,'plcHide',val='1')
            columns = _m(_m(_m(props,'mcs'),'mc'),'mcPr')
            _m(columns,'count',val=count)
            _m(columns,'mcJc',val='left' if name=='cases' else 'center')
            for row in rows:
                line = _m(node,'mr')
                for col in range(count):
                    _m(line,'e').extend(row[col] if col<len(row) else [])
        if name in MATRIX_FENCES:
            return self.delimiter([node],*MATRIX_FENCES[name])
        return [node]

    def literal_text(self):
        if self.pop()!='{':
            raise ValueError()
        chars=[]
        while self.peek()!='}':
            token=self.pop()
            if token in (r'\{',r'\}',r'\%',r'\&',r'\_'):
                token=token[1:]
            elif token.startswith('\\') or token=='{':
                raise ValueError()
            chars.append(token)
        self.pop()
        item = ET.Element('m:r')
        _m(_m(item,'rPr'),'nor')
        _m(item,'t').text = ''.join(chars)
        return [item]

    def atom(self, depth):
        if depth>40:
            raise ValueError()
        if self.peek()=='{':
            return self.group(depth)
        c = self.pop()
        if c in ('^','_','}','$','#','&','\\'):
            raise ValueError()
        if c==r'\begin':
            return self.environment(depth)
        if c==r'\text':
            return self.literal_text()
        if c==r'\left':
            left = DELIMITERS.get(self.pop())
            parts = self.sequence(depth+1,r'\right')
            if self.pop()!=r'\right':
                raise ValueError()
            right = DELIMITERS.get(self.pop())
            if left is None or right is None:
                raise ValueError()
            return self.delimiter(parts,left,right)
        if c in ACCENTS:
            node=ET.Element('m:acc')
            _m(_m(node,'accPr'),'chr',val=ACCENTS[c])
            _m(node,'e').extend(self.atom(depth+1))
            return [node]
        if c in (r'\overbrace',r'\underbrace'):
            top=c==r'\overbrace'
            node=ET.Element('m:groupChr')
            props=_m(node,'groupChrPr')
            _m(props,'chr',val='⏞' if top else '⏟')
            _m(props,'pos',val='top' if top else 'bot')
            _m(props,'vertJc',val='bot' if top else 'top')
            _m(node,'e').extend(self.group(depth))
            return [node]
        if c in (r'\frac',r'\dfrac',r'\tfrac'):
            node = ET.Element('m:f')
            _m(node,'num').extend(self.group(depth))
            _m(node,'den').extend(self.group(depth))
            return [node]
        if c in (r'\boxed',r'\overline',r'\bar',r'\underline'):
            node = ET.Element('m:borderBox' if c==r'\boxed' else 'm:bar')
            if c != r'\boxed':
                _m(_m(node,'barPr'),'pos',val='bot' if c==r'\underline' else 'top')
            _m(node,'e').extend(self.group(depth))
            return [node]
        if c==r'\sqrt':
            degree = self.group(depth,']') if self.peek()=='[' else []
            node = ET.Element('m:rad')
            _m(_m(node,'radPr'),'degHide',val='0' if degree else '1')
            _m(node,'deg').extend(degree)
            _m(node,'e').extend(self.group(depth))
            return [node]
        if c.startswith('\\'):
            if c[1:] not in SYMBOLS:
                raise ValueError()
            c = SYMBOLS[c[1:]]
        return [_math_run(c)]

    def sequence(self,depth=0,closing=''):
        items, pending = [], []
        def flush():
            if pending:
                items.append(_math_run(''.join(pending)))
                pending.clear()
        stops=closing if isinstance(closing,tuple) else (closing,)
        while self.peek() and self.peek() not in stops:
            base = self.atom(depth)
            scripts = {}
            while self.peek() in ('_','^'):
                marker = self.pop()
                if marker in scripts:
                    raise ValueError()
                scripts[marker] = self.atom(depth+1)
            if scripts:
                node = ET.Element('m:sSubSup' if len(scripts)==2 else 'm:sSub' if '_' in scripts else 'm:sSup')
                _m(node,'e').extend(base)
                for marker, tag in (('_','sub'),('^','sup')):
                    if marker in scripts:
                        _m(node,tag).extend(scripts[marker])
                base = [node]
            for item in base:
                if item.tag=='m:r' and len(item)==1:
                    pending.append(item[0].text or '')
                else:
                    flush()
                    items.append(item)
        flush()
        return items


def _run(p, value, size, face=PLAIN, code=False):
    if not value:
        return
    r = _w(p,'r')
    props = _w(r,'rPr')
    font = 'Consolas' if code else 'Times New Roman'
    _w(props,'rFonts', ascii=font, hAnsi=font, cs=font)
    if face.bold: _w(props,'b')
    if face.italic: _w(props,'i')
    if face.strike: _w(props,'strike')
    _w(props,'sz',val=max(2,min(400,round(size*face.scale*144/25.4))))
    if face.wavy: _w(props,'u',val='wave')
    elif face.underline: _w(props,'u',val='single')
    for s in re.split(r'([\n\t])',value):
        if s=='\n':
            _w(r,'br')
        elif s=='\t':
            _w(r,'tab')
        elif s:
            t = _w(r,'t')
            t.set('xml:space','preserve')
            t.text = s


def _paragraph(root, align='left', indent=0, line=0, rule=False, keep=False, area=None, quote_line=False):
    p = _w(root,'p')
    props = _w(p,'pPr')
    if keep:
        _w(props,'keepNext')
    if rule or quote_line:
        borders = _w(props,'pBdr')
        if quote_line: _w(borders,'left',val='single',sz=8,color='auto',space=8)
        if rule: _w(borders,'bottom',val='single',sz=6,color='auto',space=2)
    spacing = {'line':_twips(line),'lineRule':'atLeast'} if line else {}
    _w(props,'spacing',before=0,after=0,**spacing)
    if area is not None:
        _w(props,'ind',left=_twips(max(0,area[0])),right=_twips(max(0,area[1])))
    elif quote_line:
        _w(props,'ind',left=_twips(5),firstLine=_twips(indent))
    elif indent>0:
        _w(props,'ind',firstLine=_twips(indent))
    _w(props,'jc',val='both' if align=='justify' else align if align in ('center','right','both') else 'left')
    return p


def _display_space(p, before=2.2, after=2.2):
    # Word places a full-height formula right against the next table otherwise.
    spacing=next(p.iter('w:spacing'),None)
    if spacing is not None:
        spacing.set('w:before',_twips(before))
        spacing.set('w:after',_twips(after))


def _drawing(p,rid,index,width,height):
    cx,cy=round(width*36000),round(height*36000)
    inline = _node(_w(_w(p,'r'),'drawing'),'wp:inline',distT=0,distB=0,distL=0,distR=0)
    _node(inline,'wp:extent',cx=cx,cy=cy)
    _node(inline,'wp:docPr',id=index,name='Arctic '+str(index))
    _node(_node(inline,'wp:cNvGraphicFramePr'),'a:graphicFrameLocks',noChangeAspect=1)
    graphic = _node(_node(inline,'a:graphic'),'a:graphicData',uri=NS['pic'])
    pic=_node(graphic,'pic:pic')
    nv=_node(pic,'pic:nvPicPr')
    _node(nv,'pic:cNvPr',id=index,name='Picture '+str(index))
    _node(nv,'pic:cNvPicPr')
    fill=_node(pic,'pic:blipFill')
    _node(fill,'a:blip',**{'r:embed':rid})
    _node(_node(fill,'a:stretch'),'a:fillRect')
    sp=_node(pic,'pic:spPr')
    xfrm=_node(sp,'a:xfrm')
    _node(xfrm,'a:off',x=0,y=0)
    _node(xfrm,'a:ext',cx=cx,cy=cy)
    _node(_node(sp,'a:prstGeom',prst='rect'),'a:avLst')


def _raster(source):
    raw=source.get('base64')
    if not isinstance(raw,str) or len(raw)>45*1024**2:
        raise ValueError()
    header, _, b64 = raw.partition(',')
    if not re.fullmatch(r'data:image/(?:png|jpe?g|gif|bmp|webp);base64',header,re.I):
        raise ValueError()
    content=base64.b64decode(b64,validate=True)
    with Image.open(io.BytesIO(content),formats=('PNG','JPEG','BMP','GIF','WEBP')) as original:
        if original.width*original.height>24_000_000 or max(original.size)>18000:
            raise ValueError()
        image=ImageOps.exif_transpose(original)
        image.thumbnail((3600,3600))
        image=image.convert('RGB' if original.format=='JPEG' else 'RGBA')
        image.info.clear()
        output=io.BytesIO()
        if original.format=='JPEG':
            image.save(output,'JPEG',quality=95)
            return output.getvalue(),'jpg'
        image.save(output,'PNG',compress_level=3)
        return output.getvalue(),'png'


def _paths(obj, width, height, graph=False):
    if graph:
        from graph_engine import graph_engine
        props={key:obj[key] for key in ('x_min','x_max','y_min','y_max','show_axes','show_grid','show_labels','show_arrows')
               if key in obj}
        props['show_grid']=bool(obj.get('show_ticks',obj.get('show_grid',False)))
        result=graph_engine.render_graph(obj.get('expr'),width_mm=width,height_mm=height,**props)
        if not result.get('success'):
            raise ValueError()
        strokes=result.get('strokes')
        x0=y0=0.
        ow,oh=width,height
    else:
        strokes=obj.get('strokes')
        x0=_n(obj.get('min_x'),0,-1e6,1e6)
        y0=_n(obj.get('min_y'),0,-1e6,1e6)
        ow=_n(obj.get('orig_width'),width,.0001,1e6)
        oh=_n(obj.get('orig_height'),height,.0001,1e6)
    if not isinstance(strokes,list) or not strokes or len(strokes)>100000:
        raise ValueError()
    scale=min(12,3000/max(width,height))
    w,h=max(1,round(width*scale)),max(1,round(height*scale))
    image=Image.new('RGBA',(w+4,h+4),(255,255,255,0))
    draw=ImageDraw.Draw(image)
    ink=obj.get('color')
    if not isinstance(ink,str) or not re.fullmatch('#[0-9a-f]{6}',ink,re.I):
        ink='#163761'
    pen=max(1,min(32,round(_n(obj.get('line_width'),.25,.04,5)*scale)))
    total=0
    for stroke in strokes:
        if not isinstance(stroke,list):
            raise ValueError()
        total+=len(stroke)
        if total>800000:
            raise ValueError()
        points=[]
        for x,y in stroke:
            if type(x) not in (int,float) or type(y) not in (int,float) or not (abs(x)<=1e6 and abs(y)<=1e6):
                raise ValueError()
            pt=(round(2+(x-x0)/ow*w),round(2+(y-y0)/oh*h))
            if not (-w<=pt[0]<=2*w+4 and -h<=pt[1]<=2*h+4):
                raise ValueError()
            points.append(pt)
        if len(points)>1:
            draw.line(points,fill=ink,width=pen,joint='curve')
        elif points:
            draw.point(points[0],fill=ink)
    if not image.getbbox():
        raise ValueError()
    out=io.BytesIO()
    image.save(out,'PNG',compress_level=3)
    return out.getvalue(),'png'


class Draft:
    def __init__(self, state, native=True):
        if not isinstance(state,dict) or not isinstance(state.get('text'),str):
            raise ValueError()
        self.state=state
        self.native=native
        self.doc=ET.Element('w:document',{'xmlns:'+key:val for key,val in NS.items()})
        self.body=_w(self.doc,'body')
        self.rels=ET.Element('Relationships',{'xmlns':PACKAGE})
        _node(self.rels,'Relationship',Id='styles',Type=OFFICE+'/styles',Target='styles.xml')
        self.media=[]
        self.media_size=0
        self.stats=collections.Counter()
        self.flags=set()
        self.size=_n(state.get('fontSize'),4.5,.1,65)
        self.spacing=_n(state.get('lineSpacing'),8,.1,300)
        self.width=_n(state.get('pageWidth'),210,10,558.8)
        self.height=_n(state.get('pageHeight'),297,10,558.8)
        if self.width!=state.get('pageWidth',210) or self.height!=state.get('pageHeight',297):
            self.flags.add('paper')
        self.margins={k:_n(state.get('margin'+k.capitalize()),2,0,500) for k in ('left','right','top','bottom')}
        if self.width-self.margins['left']-self.margins['right']<5 or self.height-self.margins['top']-self.margins['bottom']<5:
            raise ValueError()
        self.inner=self.width-self.margins['left']-self.margins['right']
        self.available=self.height-self.margins['top']-self.margins['bottom']
        self.char_count=self.run_count=self.row_count=0

    def add_run(self,p,text,size,face=PLAIN,code=False):
        self.run_count+=1
        self.char_count+=len(text)
        if self.char_count>800000 or self.run_count>70000:
            raise ValueError()
        _run(p,text,size,face,code)

    def equation(self,p,latex,raw,size,display=False):
        if display:
            _display_space(p)
        if self.native:
            try:
                nodes=_Equation(latex).sequence()
                if not nodes:
                    raise ValueError()
                parent=_m(p,'oMathPara') if display else p
                _m(parent,'oMath').extend(nodes)
                self.stats['equations']+=1
                return
            except ValueError:
                self.flags.add('math')
        self.stats['source']+=1
        self.add_run(p,raw,size)

    def inline(self,p,value,size,styles=None,offset=0):
        self.row_count+=1
        self.char_count+=len(value)
        if self.char_count>800000 or self.row_count>60000:
            raise ValueError()
        def plain(start,end):
            if start>=end: return
            if not styles or not styles.faces:
                self.add_run(p,value[start:end],size)
                return
            pos=start
            face=styles.at(offset+start)
            for i in range(start+1,end):
                current=styles.at(offset+i)
                if current!=face:
                    self.add_run(p,value[pos:i],size,face)
                    pos,face=i,current
            self.add_run(p,value[pos:end],size,face)
        start=0
        for match in INLINE.finditer(value):
            plain(start,match.start())
            self.equation(p,match.group(2) or match.group(3),match.group(0),size,
                          match.group(1)=='$$' and match.span()==(0,len(value)))
            start=match.end()
        plain(start,len(value))

    def text_row(self,text,style,styles,offset,indent):
        p=_paragraph(self.body,style.get('align'),_n(style.get('first_line_indent'),indent,0,100),
                     self.spacing,style.get('horizontal_rule') is True,quote_line=style.get('quote_line') is True)
        self.inline(p,text,self.size,styles,offset)
        self.stats['paragraphs']+=1

    def table(self,source):
        t=normalize(source)
        self.stats['cells']+=t['rows']*t['cols']
        if self.stats['cells']>24000 or t['cols']>63:
            raise ValueError()
        self.stats['tables']+=1
        factor=min(1.,self.inner/t['width'])
        if factor<1:
            self.flags.add('fit')
        widths=[max(1,round(n*factor*1440/25.4)) for n in t['col_widths_mm']]
        # Word ignores spacing-after immediately before a table. A short
        # paragraph protects the denominator and keeps adjacent tables separate.
        if len(self.body) and (self.body[-1].tag=='w:tbl' or
                any(n.tag=='m:oMathPara' for n in self.body[-1])):
            spacer=_paragraph(self.body,keep=True)
            spacing=next(spacer.iter('w:spacing'))
            spacing.set('w:line',_twips(2.2))
            spacing.set('w:lineRule','exact')
        tbl=_w(self.body,'tbl')
        pr=_w(tbl,'tblPr')
        _w(pr,'tblW',w=sum(widths),type='dxa')
        _w(pr,'jc',val='left')
        dx=min(self.inner-t['width']*factor,max(0,t['x']-self.margins['left']))
        _w(pr,'tblInd',type='dxa',w=_twips(dx))
        edges=_w(pr,'tblBorders')
        for side in ('top','left','bottom','right','insideH','insideV'):
            _w(edges,side,val='single' if t['draw_grid'] else 'nil',sz=5,color='auto')
        _w(pr,'tblLayout',type='fixed')
        inset=_w(pr,'tblCellMar')
        for side in ('top','left','bottom','right'):
            _w(inset,side,w='50',type='dxa')
        grid=_w(tbl,'tblGrid')
        for n in widths:
            _w(grid,'gridCol',w=n)
        merged={}
        for m in t['merges']:
            for dr in range(m['rows']):
                merged[m['r']+dr,m['c']]=m
        for r in range(t['rows']):
            tr=_w(tbl,'tr')
            props=_w(tr,'trPr')
            _w(props,'trHeight',val=_twips(min(400,t['row_heights_mm'][r])),hRule='atLeast')
            if t['repeat_header'] and r<t['header_rows']:
                _w(props,'tblHeader')
            c=0
            while c<t['cols']:
                m=merged.get((r,c))
                span=m['cols'] if m else 1
                tc=_w(tr,'tc')
                cell=_w(tc,'tcPr')
                _w(cell,'tcW',w=sum(widths[c:c+span]),type='dxa')
                if span>1:
                    _w(cell,'gridSpan',val=span)
                if m and m['rows']>1:
                    _w(cell,'vMerge',val='restart' if r==m['r'] else 'continue')
                _w(cell,'vAlign',val=t['valign'])
                value='' if m and m['r']!=r else _text(t['cells_data'][r][c])
                align=t['alignments'].get(f'{r}:{c}',t['align'])
                for row in value.split('\n'):
                    self.inline(_paragraph(tc,align),row,t['font_size_mm'])
                c+=span

    def picture(self,kind,obj):
        w,h=_n(obj.get('width'),55),_n(obj.get('height'),45)
        raw,ext=_raster(obj) if kind=='images' else _paths(obj,w,h,kind=='graphs')
        self.media_size+=len(raw)
        if self.media_size>MAX_MEDIA:
            raise ValueError()
        index=len(self.media)+1
        rid=f'image{index}'
        path=f'media/image{index}.{ext}'
        self.media.append(('word/'+path,raw))
        _node(self.rels,'Relationship',Id=rid,Type=OFFICE+'/image',Target=path)
        available=max(1,self.available-4)
        scale=min(1.,self.inner/w,available/h)
        if scale<1: self.flags.add('fit')
        indent=min(self.inner-w*scale,max(0,_n(obj.get('x'),0,0)-self.margins['left']))
        cap=obj.get('photo_caption') or {}
        caption=bool(isinstance(cap,dict) and cap.get('text'))
        area=(indent,self.inner-indent-w*scale)
        p=_paragraph(self.body,area=area,keep=caption)
        _display_space(p,1.8,.6 if caption else 1.8)
        _drawing(p,rid,index,w*scale,h*scale)
        if caption:
            p=_paragraph(self.body,cap.get('align','center'),area=area)
            _display_space(p,0,1.8)
            self.add_run(p,_text(cap['text']),_n(cap.get('size_mm'),4))
        self.stats['pictures']+=1
        if obj.get('cutout'):
            self.flags.add('cutout')
        if obj.get('ocrLayer') or obj.get('ocr'):
            self.flags.add('original')

    def object(self,kind,obj):
        if kind=='tables':
            self.table(obj)
        elif kind=='formulas':
            latex=_text(obj.get('latex',''))
            self.equation(_paragraph(self.body),latex,'$$'+latex+'$$',self.size,True)
        elif kind=='code_blocks':
            data=_text(obj.get('code_text',''))
            if len(data)>400000 or data.count('\n')>20000:
                raise ValueError()
            for line in data.split('\n'):
                p=_paragraph(self.body,line=_n(obj.get('line_spacing_mm'),self.spacing))
                self.add_run(p,line,_n(obj.get('font_size_mm'),self.size),code=True)
            self.stats['code']+=1
        elif kind=='graphs':
            try:
                self.picture(kind,obj)
                self.flags.add('raster')
            except (TypeError,ValueError,ArithmeticError):
                if self.media_size>MAX_MEDIA: raise
                self.flags.add('graph')
            self.add_run(_paragraph(self.body),_text(obj.get('expr','')),self.size)
        else:
            if kind=='sketches' and isinstance(obj.get('vector'),dict) and obj['vector'].get('guide') is True:
                self.flags.add('guide')
                return
            self.picture(kind,obj)
            if kind=='sketches':
                self.flags.add('raster')

    def problem(self):
        layout=self.state.get('problemLayout')
        if not isinstance(layout,dict) or not layout.get('enabled'):
            return
        self.flags.add('task')
        for kind in ('intro','given','find'):
            value=_text(layout.get(kind,''))
            label=_text(layout.get(kind+'_label','')) if kind!='intro' else ''
            if len(value)+len(label)>400000 or value.count('\n')+label.count('\n')>20000:
                raise ValueError()
            if not value and not label:
                continue
            size=_n(layout.get('intro_size' if kind=='intro' else 'given_size'),self.size)
            for line in (label+' '+value if label else value).split('\n'):
                self.inline(_paragraph(self.body),line,size)

    def build(self):
        state=self.state
        objects=collections.defaultdict(list)
        count=0
        for kind in ('tables','images','sketches','graphs','formulas','code_blocks'):
            data=state.get(kind,[])
            if not isinstance(data,list) or len(data)>200:
                raise ValueError()
            for item in data:
                if not isinstance(item,dict):
                    raise ValueError()
                page=item.get('page',0)
                if type(page) is not int or not 0<=page<=9999:
                    raise ValueError()
                objects[page].append((kind,item))
                count+=1
        text=state['text'].replace('\r\n','\n').replace('\r','\n')
        if len(text)>400000 or text.count('\n')+text.count('\f')>20000 or count>300:
            raise ValueError()
        if not count and not text.strip() and not (state.get('problemLayout') or {}).get('enabled'):
            raise ValueError()
        if count: self.flags.add('reflow')
        self.problem()
        realism=state.get('realism') or {}
        rows=realism.get('paragraph_styles') or []
        if not isinstance(rows,list):
            raise ValueError()
        styles=WritingStyles(text,rows)
        indent=_n(realism.get('paragraph_indent'),0,0,100)
        offset=page=0
        groups=collections.defaultdict(list)
        if text:
            for i,line in enumerate(text.split('\n')):
                style=rows[i] if i<len(rows) and isinstance(rows[i],dict) else {}
                if style.get('page_break_before') and i:
                    page+=1
                for j,part in enumerate(line.split('\f')):
                    if j: page+=1
                    groups[page].append((_text(part),style,offset,i))
                    offset+=len(part)+1
        # A Word table may span a different physical page in handwriting.
        # Preserve its original paragraph boundary until the user moves it.
        inline_tables=collections.defaultdict(list)
        for physical, entries in list(objects.items()):
            other=[]
            for kind,item in entries:
                hint=item.get('word_anchor')
                if (kind=='tables' and item.get('word_block') is True and isinstance(hint,dict)
                        and type(hint.get('page')) is int and hint['page'] in groups
                        and type(hint.get('paragraph')) is int and hint.get('placed_page')==physical
                        and item.get('x')==hint.get('x') and item.get('y')==hint.get('y')):
                    source_rows=groups[hint['page']]
                    if source_rows[0][3]<=hint['paragraph']<=source_rows[-1][3]+1:
                        inline_tables[hint['page'],hint['paragraph']].append(item)
                        continue
                other.append((kind,item))
            if other: objects[physical]=other
            else: del objects[physical]
        for j,index in enumerate(sorted(set(groups)|set(objects))):
            if j:
                p=_w(self.body,'p')
                _w(_w(p,'r'),'br',type='page')
            for line,style,offset,paragraph in groups[index]:
                for item in inline_tables.pop((index,paragraph),()):
                    self.object('tables',item)
                self.text_row(line,style,styles,offset,indent)
            if groups[index]:
                for item in inline_tables.pop((index,groups[index][-1][3]+1),()):
                    self.object('tables',item)
            for kind,item in sorted(objects[index],key=lambda pair:(_n(pair[1].get('y'),0,0),_n(pair[1].get('x'),0,0))):
                self.object(kind,item)
        if not len(self.body):
            raise ValueError()
        if self.body[-1].tag=='w:tbl':
            _paragraph(self.body)
        section=_w(self.body,'sectPr')
        _w(section,'pgSz',w=_twips(self.width),h=_twips(self.height),orient='landscape' if self.width>self.height else 'portrait')
        _w(section,'pgMar',header=0,footer=0,gutter=0,**{k:_twips(v) for k,v in self.margins.items()})
        return self.package()

    def package(self):
        types=ET.Element('Types',{'xmlns':'http://schemas.openxmlformats.org/package/2006/content-types'})
        for extension,mime in (('rels','application/vnd.openxmlformats-package.relationships+xml'),
                               ('xml','application/xml'),('png','image/png'),('jpg','image/jpeg')):
            _node(types,'Default',Extension=extension,ContentType=mime)
        for part,kind in (('document','document.main'),('styles','styles')):
            _node(types,'Override',PartName='/word/'+part+'.xml',
                  ContentType='application/vnd.openxmlformats-officedocument.wordprocessingml.'+kind+'+xml')
        start=ET.Element('Relationships',{'xmlns':PACKAGE})
        _node(start,'Relationship',Id='main',Type=OFFICE+'/officeDocument',Target='word/document.xml')
        styles=ET.Element('w:styles',{'xmlns:w':NS['w']})
        normal=_w(styles,'style',type='paragraph',default=1,styleId='Normal')
        _w(normal,'name',val='Normal')
        _w(normal,'qFormat')
        run=_w(normal,'rPr')
        _w(run,'rFonts',ascii='Times New Roman',hAnsi='Times New Roman',cs='Times New Roman')
        _w(run,'sz',val=24)
        xml=_xml(self.doc)
        if len(xml)>MAX_XML:
            raise ValueError()
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
            z.writestr('[Content_Types].xml',_xml(types))
            z.writestr('_rels/.rels',_xml(start))
            z.writestr('word/document.xml',xml)
            z.writestr('word/styles.xml',_xml(styles))
            z.writestr('word/_rels/document.xml.rels',_xml(self.rels))
            for name,data in self.media:
                z.writestr(name,data,compress_type=zipfile.ZIP_STORED)
        payload=out.getvalue()
        return payload,dict(self.stats,flags=sorted(self.flags),bytes=len(payload))


def make_docx(state,native=True):
    return Draft(state,native).build()



class CopyError(Exception):
    pass


def _identity(path,folder=False):
    """Do not follow an externally replaced file, junction or symlink."""
    try:
        info=path.lstat()
    except FileNotFoundError as e:
        raise CopyError('changed') from e
    valid=stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode) and info.st_nlink==1
    if not valid or getattr(info,'st_file_attributes',0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise CopyError('changed')
    serial=(info.st_dev,info.st_ino)
    return serial if folder else (*serial,info.st_size,info.st_mtime_ns)


def _revision(state):
    """Arctic also saves on UI clicks. Rebuild only if exported content changed."""
    project={k:state.get(k) for k in ('text','pageWidth','pageHeight','marginLeft','marginTop','marginRight',
             'marginBottom','fontSize','lineSpacing','problemLayout','tables','formulas','sketches','graphs','code_blocks')}
    realism=state.get('realism') or {}
    project.update({k:realism.get(k) for k in ('paragraph_indent','paragraph_styles')})
    project['images']=[{k:img.get(k) for k in ('base64','width','height','page','x','y','photo_caption','cutout')}
                       for img in state.get('images',[])]
    return hashlib.sha256(json.dumps(project,sort_keys=True,ensure_ascii=False,
                          separators=(',',':')).encode('utf-8','surrogatepass')).digest()


class LocalCopy:
    """One user-enabled copy in an exclusive new directory for the current session."""
    def __init__(self, autosave):
        self.autosave=Path(autosave).absolute()
        self.profile=self.autosave.parent.resolve()
        self.token=None

    def _check(self,token):
        if not isinstance(token,str) or not self.token or token!=self.token:
            raise CopyError('expired')

    def _verify(self):
        if self.folder.parent!=self.profile or _identity(self.folder,True)!=self.dir_id:
            raise CopyError('changed')
        if _identity(self.file)!=self.file_id:
            raise CopyError('changed')
        if hashlib.sha256(self.file.read_bytes()).digest()!=self.digest:
            raise CopyError('changed')

    def start(self,state,native):
        document=state.get('documentId')
        if not isinstance(document,str) or not 1<=len(document)<=128:
            raise CopyError('request')
        raw,stats=make_docx(state,native)
        revision=_revision(state)
        self.profile.mkdir(parents=True,exist_ok=True)
        folder=Path(tempfile.mkdtemp(prefix=time.strftime('Word-%Y%m%d-%H%M%S-'),dir=self.profile))
        file=folder/'draft.docx'
        with file.open('xb') as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        self.folder,self.file=folder,file
        self.dir_id=_identity(folder,True)
        self.file_id=_identity(file)
        self.digest=hashlib.sha256(raw).digest()
        self.native=native
        self.document=document
        self.modified=_n(state.get('timestamp'),0,0,1e16)
        self.revision=revision
        self.token=secrets.token_urlsafe(24)
        return dict(token=self.token,path=str(file),stats=stats)

    def update(self,token):
        self._check(token)
        if self.autosave.parent.resolve()!=self.profile or _identity(self.autosave)[2]>MAX_BODY:
            raise CopyError('changed')
        state=json.loads(self.autosave.read_bytes())
        self._verify()
        if state.get('documentId')!=self.document:
            raise CopyError('document')
        timestamp=_n(state.get('timestamp'),0,0,1e16)
        if timestamp and timestamp<=self.modified:
            return dict(unchanged=True)
        revision=_revision(state)
        if revision==self.revision:
            self.modified=timestamp
            return dict(unchanged=True)
        raw,stats=make_docx(state,self.native)
        tmp=None
        try:
            # Write a complete new package first. Leave the old copy intact if
            # Word, another program or the user has edited or locked it.
            self._verify()
            with tempfile.NamedTemporaryFile(mode='wb',dir=self.folder,prefix='arctic-',suffix='.tmp',delete=False) as f:
                tmp=Path(f.name)
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            self._verify()
            os.replace(tmp,self.file)
            tmp=None
        finally:
            if tmp is not None and _identity(self.folder,True)==self.dir_id:
                tmp.unlink(missing_ok=True)
        self.file_id=_identity(self.file)
        self.digest=hashlib.sha256(raw).digest()
        self.modified=timestamp
        self.revision=revision
        return dict(stats=stats)

    def stop(self,token):
        self._check(token)
        self.token=None
        return dict(stopped=True)


MESSAGES={
    'request':('Проверьте параметры экспорта.', 'Check the export settings.'),
    'expired':('Сеанс автокопии завершён.', 'The automatic copy session has ended.'),
    'changed':('Файл или папка изменены. Включите новую копию, чтобы сохранить правки в прежней.',
               'The file or folder changed. Start a new copy to retain edits in the old one.'),
    'document':('Открыт другой проект. Для него нужна отдельная копия.',
                'Another project is open. Start a separate copy for it.'),
    'file':('Запись недоступна. Закройте файл в Word и проверьте доступ к профилю.',
            'Could not save. Close the file in Word and check access to the profile.'),
    'busy':('Автокопия отложена до окончания печати.', 'Automatic copy deferred until printing finishes.'),
    'empty':('Добавьте содержимое на лист.', 'Add content to the page.'),
    'limits':('Проверьте размеры таблиц и встроенные рисунки. Максимум 63 столбца, 24 000 ячеек и 32 МБ изображений.',
              'Check table dimensions and embedded pictures. Maximum 63 columns, 24,000 cells and 32 MB of images.'),
}


def install(app,backend):
    copy=LocalCopy(backend.AUTOSAVE_FILE)
    lock=asyncio.Lock()

    async def api(request):
        try:
            if request.content_type!='application/json' or request.query_string:
                raise CopyError('request')
            action=request.match_info['action']
            # No disk or CPU work for ordinary project saves. Auto-update accepts
            # only a session token and reads the application's own saved revision.
            async with lock:
                if action in ('start','update') and (getattr(getattr(backend,'serial_engine',None),'is_streaming',False)
                        or getattr(getattr(backend,'job_session',None),'phase','') in ('running','paused')):
                    raise CopyError('busy')
                raw=await request.read()
                if len(raw)>(2048 if action in ('update','stop') else MAX_BODY):
                    raise CopyError('limits')
                data=await asyncio.to_thread(json.loads,raw)
                if not isinstance(data,dict):
                    raise CopyError('request')
                if action in ('update','stop'):
                    if set(data)!={'token'}:
                        raise CopyError('request')
                    if action=='stop':
                        result=copy.stop(data['token'])
                    else:
                        result=await asyncio.to_thread(copy.update,data['token'])
                else:
                    fields={'project','native'}
                    if action=='start': fields.add('confirmed')
                    if (set(data)!=fields or not isinstance(data['project'],dict)
                            or type(data['native']) is not bool):
                        raise CopyError('request')
                    state=data['project']
                    if (not (state.get('text') or '').strip() and not (state.get('problemLayout') or {}).get('enabled')
                            and not any(state.get(k) for k in ('tables','formulas','images','code_blocks','graphs','sketches'))):
                        raise CopyError('empty')
                    if action=='start':
                        if data['confirmed'] is not True:
                            raise CopyError('request')
                        result=await asyncio.to_thread(copy.start,state,data['native'])
                    else:
                        contents,stats=await asyncio.to_thread(make_docx,state,data['native'])
                        return web.Response(body=contents,content_type=MIME,headers={
                            'Content-Disposition':'attachment; filename="Arctic.docx"',
                            'X-Arctic-Word':json.dumps(stats,separators=(',',':'))})
            return web.json_response(dict(success=True,**result))
        except CopyError as exc:
            code=exc.args[0]
        except (ValueError,TypeError,AttributeError,KeyError,OverflowError,RecursionError,Image.DecompressionBombError):
            code='limits'
        except OSError:
            code='file'
        ru,en=MESSAGES[code]
        return web.json_response(dict(success=False,code=code,error=ru,error_en=en),status=409 if code=='busy' else 400)

    app.router.add_post('/api/word-draft/{action:export|start|update|stop}',api)
    return copy

