"""Opt-in Word text, style and object anchors. Read only the open archive in memory."""
from collections import Counter
import math
from xml.etree import ElementTree as ET

from word_math import W, M, omml_to_latex

W, M = '{'+W+'}', '{'+M+'}'
MAX_ROWS = 20_000
MAX_TEXT = 400_000
MAX_RUNS = 100_000
MAX_STYLES = 4096
MAX_STYLE_BYTES = 8*1024*1024
WAVE = {'wave', 'wavyHeavy', 'wavyDouble', 'wavy', 'waveDouble', 'waveHeavy'}
BAD = {'none', 'nil', '0', 'off', 'false'}
SKIP = {W+x for x in ('pPr','rPr','del','moveFrom','delText','instrText','delInstrText',
                      'drawing','object','pict','altChunk','customXmlPr','tblPr','trPr','tcPr','sectPr')}


def _units(text):
    return len(text.encode('utf-16-le')) // 2


def _prop(props, name):
    return props.find(W+name) if props is not None else None


def _val(n, default=''):
    return n.get(W+'val', default) if n is not None else default


def _number(value):
    try:
        n = float(value)
        if math.isfinite(n):
            return n
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def _boolean(n):
    return _val(n,'1').lower() not in BAD


def _rprops(props):
    if props is None:
        return {}
    out = {}
    for prop,key in (('b','bold'),('i','italic'),('strike','strike'),('dstrike','strike'),
                     ('vanish','hide'),('webHidden','hide')):
        mark = _prop(props,prop)
        if mark is not None:
            out[key] = _boolean(mark)
    mark = _prop(props,'u')
    if mark is not None:
        out['wavy'] = _val(mark) in WAVE
        out['underline'] = _boolean(mark) and not out['wavy']
    size = _number(_val(_prop(props,'sz')))
    if size is not None and 1 <= size <= 1000:
        out['size'] = size
    return out


def _pinfo(props):
    if props is None:
        return {}
    attrs = {}
    jc = _val(_prop(props,'jc'))
    if jc:
        attrs['align'] = {'right':'right','end':'right','center':'center',
                          'both':'justify','distribute':'justify'}.get(jc,'left')
    ind = _prop(props,'ind')
    if ind is not None:
        twips = _number(ind.get(W+'firstLine'))
        if twips is not None:
            attrs['first_line_indent'] = round(min(60.,max(0.,twips*25.4/1440)),3)
        elif W+'hanging' in ind:
            attrs['first_line_indent'] = 0
    before = _prop(props,'pageBreakBefore')
    if before is not None:
        attrs['page_break_before'] = _boolean(before)
    borders = _prop(props,'pBdr')
    if borders is not None:
        for prop,key in (('left','quote_line'),('bottom','horizontal_rule')):
            edge = _prop(borders,prop)
            if edge is not None:
                attrs[key] = _boolean(edge)
    return attrs


class StyleIndex:
    """Resolve common paragraph and character properties, including inherited defaults."""
    def __init__(self, archive):
        self.items = {}
        self.default = {}
        self.cache = {}
        self.text = {}
        self.paragraph = {'align':'left','first_line_indent':0}
        if 'word/styles.xml' not in archive.namelist():
            return
        if archive.getinfo('word/styles.xml').file_size > MAX_STYLE_BYTES:
            raise ValueError('Слишком много стилей Word. Откройте как обычный документ.')
        raw = archive.read('word/styles.xml')
        if b'<!DOCTYPE' in raw.replace(b'\x00',b'').upper():
            raise ValueError('Объявления DTD в файле стилей не поддерживаются.')
        styles = ET.fromstring(raw)
        self.text = _rprops(styles.find(f'{W}docDefaults/{W}rPrDefault/{W}rPr'))
        self.paragraph.update(_pinfo(styles.find(f'{W}docDefaults/{W}pPrDefault/{W}pPr')))
        for style in styles.findall(W+'style'):
            key,kind = style.get(W+'styleId'),style.get(W+'type')
            if not key or kind not in ('paragraph','character'):
                continue
            if len(self.items) >= MAX_STYLES:
                raise ValueError('Слишком много стилей Word. Откройте как обычный документ.')
            if style.get(W+'default','0').lower() not in BAD:
                self.default[kind] = key
            self.items[key] = (_val(_prop(style,'basedOn')), _pinfo(_prop(style,'pPr')),
                               _rprops(_prop(style,'rPr')))

    def inherited(self,key):
        if not key or key not in self.items:
            return {},{}
        if key in self.cache:
            return self.cache[key]
        chain,seen=[],set()
        current=key
        while current in self.items and current not in seen and len(chain)<48:
            seen.add(current)
            parent,paragraph,face=self.items[current]
            chain.append((paragraph,face))
            current=parent
        p,r={},{}
        for paragraph,face in reversed(chain):
            p.update(paragraph)
            r.update(face)
        self.cache[key]=(p,r)
        return p,r

    def paragraph_props(self, p):
        props = _prop(p,'pPr')
        key = _val(_prop(props,'pStyle'),self.default.get('paragraph'))
        pstyle, face = self.inherited(key)
        para = {**self.paragraph, **pstyle, **_pinfo(props)}
        return para, {**self.text, **self.inherited(self.default.get('character'))[1], **face}

    def face(self, run, base):
        props = _prop(run,'rPr')
        if props is None:
            return base
        return {**base, **self.inherited(_val(_prop(props,'rStyle')))[1], **_rprops(props)}


def _inline(parent, styles, base, depth=0):
    if depth>96:
        raise ValueError('Слишком много уровней вложения в документе Word.')
    for node in parent:
        if node.tag in SKIP:
            continue
        if node.tag==W+'r':
            yield from _inline(node, styles, styles.face(node,base), depth+1)
        elif node.tag==W+'t':
            if not base.get('hide') and node.text:
                yield 'text', node.text.replace('\r\n','\n').replace('\r','\n'), base
        elif node.tag in (W+'br',W+'cr'):
            if not base.get('hide'):
                yield ('page' if node.get(W+'type')=='page' else 'line'), '', {}
        elif node.tag in (W+'tab', W+'noBreakHyphen'):
            if not base.get('hide'):
                yield 'text', ('\t' if node.tag==W+'tab' else '-'), base
        elif node.tag in (M+'oMathPara',M+'oMath'):
            display = node.tag==M+'oMathPara'
            for eq in node.findall(M+'oMath') if display else [node]:
                latex=omml_to_latex(eq)
                if latex.strip():
                    sep='$$' if display else '$'
                    yield 'display' if display else 'math', sep+latex+sep, {}
        elif node.tag.endswith('}AlternateContent'):
            choice=next((c for c in node if c.tag.endswith('}Choice')),None)
            if choice is None:
                choice=next((c for c in node if c.tag.endswith('}Fallback')),None)
            if choice is not None:
                yield from _inline(choice,styles,base,depth+1)
        elif node.tag not in (W+'p',W+'tbl'):
            yield from _inline(node,styles,base,depth+1)


class RichText:
    def __init__(self,index):
        self.index=index
        self.entries=[]
        self.size=0
        self.sizes=Counter()
        self.pending=False
        self.page=0
        self.run_count=0

    def row(self,text,props,runs):
        if len(self.entries) >= MAX_ROWS:
            raise ValueError('Разделите документ на части до 20 000 строк.')
        self.size+=_units(text)+bool(self.entries)
        if self.size>MAX_TEXT:
            raise ValueError('Разделите документ на части до 400 000 символов.')
        props = {k:v for k,v in props.items() if v is not False}
        if self.pending and self.entries:
            props['page_break_before']=True
        self.pending=False
        if text.strip():
            props.pop('horizontal_rule',None)
        self.entries.append((text,props,runs))

    def advance(self):
        if self.pending or not self.entries:
            self.row('',{},[])
        self.pending=True
        self.page+=1

    def paragraph(self,node):
        props,base=self.index.paragraph_props(node)
        if props.pop('page_break_before',False) and self.entries and not self.pending:
            self.advance()
        parts,runs=[],[]
        length=0
        following_line=False
        seen=False

        def end_row(force=False):
            nonlocal parts,runs,length
            if parts or force:
                self.row(''.join(parts),props,runs)
            parts,runs,length=[],[],0

        for kind,body,face in _inline(node,self.index,base):
            seen=True
            if kind=='page':
                end_row()
                self.advance()
                following_line=False
                continue
            if kind=='line':
                end_row(True)
                following_line=True
                continue
            if kind=='display':
                end_row()
                self.row(body,props,[])
                following_line=False
                continue
            for i,text in enumerate(body.split('\n')):
                if i:
                    end_row(True)
                    following_line=True
                if not text:
                    continue
                following_line=False
                n=_units(text)
                if face:
                    self.sizes[face.get('size')]+=n
                    if runs and runs[-1][1]==length and runs[-1][2]==face:
                        runs[-1]=(runs[-1][0],length+n,face)
                    else:
                        self.run_count+=1
                        if self.run_count>MAX_RUNS:
                            raise ValueError('Слишком много изменений оформления. Откройте как обычный документ.')
                        runs.append((length,length+n,face))
                elif kind=='text':
                    self.sizes[None]+=n
                length+=n
                parts.append(text)
        if parts or following_line:
            end_row(True)
        elif not seen and not any(c.tag in (W+'drawing',W+'object',W+'pict',W+'del') for c in node.iter()):
            end_row(True)
        sect=node.find(f'{W}pPr/{W}sectPr')
        if sect is not None and _val(_prop(sect,'type'),'nextPage') in ('nextPage','oddPage','evenPage'):
            self.advance()

    def finish(self):
        if self.pending:
            self.row('',{},[])
        majority=self.sizes.most_common(1)
        baseline=(majority[0][0] if majority else None) or self.index.text.get('size',22)
        styles=[]
        for _,paragraph,runs in self.entries:
            faces=[]
            for a,b,raw in runs:
                attrs={key:True for key in ('bold','italic','strike','underline','wavy') if raw.get(key)}
                size=raw.get('size')
                if size and size!=baseline:
                    attrs['scale']=round(min(2.5,max(.5,size/baseline)),4)
                if attrs:
                    faces.append(dict(start=a,end=b,**attrs))
            if faces:
                paragraph['inline_runs']=faces
            styles.append(paragraph)
        return '\n'.join(row[0] for row in self.entries),styles


def read(archive,root,tables,images,skipped):
    """Match inline styles to text with UTF-16 offsets and keep table anchors separate."""
    rich=RichText(StyleIndex(archive))
    table_names={t['name']:t for t in tables}
    models={node:table_names.get('Word '+str(i)) for i,node in
            enumerate(root.findall(f'{W}body/{W}tbl'),1)}
    positions={}
    paragraph=-1
    order=0
    stack=[root]
    while stack:
        node=stack.pop()
        if node.tag in (W+'del',W+'moveFrom',W+'altChunk'):
            continue
        if node in models and models[node] is not None:
            models[node]['word_anchor']=dict(offset=rich.size,page=rich.page,order=order,
                                             paragraph=len(rich.entries))
            order+=1
        if node.tag==W+'p':
            paragraph+=1
            before=rich.size
            positions[paragraph]=(before+int(bool(rich.entries)),rich.page,order)
            order+=1
            if node not in skipped:
                rich.paragraph(node)
        stack.extend(reversed(list(node)))
    text,styles=rich.finish()
    total=_units(text)
    for item in images:
        meta=item.get('word')
        if meta is not None:
            start,page,place=positions.get(meta.get('paragraph'),(total,rich.page,order))
            meta['offset']=min(total,start+meta.pop('prefix',0))
            meta['order']=place
            meta['page']=max(page,meta.get('page',0))
    return text,styles
