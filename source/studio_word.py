"""Reflow DOCX for the CLI with native Arctic text, pictures and table segments.

Only consume validated document XML and the occurrence list produced by
extract_docx. Never load a hyperlink, external image or Office field.
"""
from __future__ import annotations

import base64
import io
import zipfile
from xml.etree import ElementTree as ET

from picture_spaces import _attr,_first,_picture,_relationships,_tag
from table_engine import table_engine
from word_math import W,M,paragraph_with_math

W='{'+W+'}'
M='{'+M+'}'


def warn(warnings,text):
    if text not in warnings:
        warnings.append(text)


def events(raw,tables,images,warnings):
    """Walk the body in document order, preserving inline picture splits and explicit breaks."""
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        root=ET.fromstring(archive.read('word/document.xml'))
        ids=_relationships(archive)
        has_relationships='word/_rels/document.xml.rels' in archive.NameToInfo
    body=root.find(W+'body')
    if body is None:
        raise ValueError('Missing Word document body.')
    models={item['name']:item for item in tables}
    table_map={node:models.get('Word '+str(i)) for i,node in enumerate(body.findall(W+'tbl'),1)}
    anchored=[image for image in images if image.get('word')]
    image_id=0

    def scan(node,align='left',inside=False,depth=0):
        nonlocal image_id
        if depth>160:
            raise ValueError('The Word document is nested too deeply.')
        tag=node.tag
        kind=_tag(node)
        if kind in ('del','moveFrom','delText'):
            return
        if kind=='AlternateContent':
            choices=[c for c in node if _tag(c) in ('Choice','Fallback')]
            if choices:
                choice=next((c for c in choices if any(_attr(r,'embed') in ids for r in c.iter()
                                                        if _tag(r)=='blip')),choices[-1])
                yield from scan(choice,align,inside,depth+1)
            return
        if kind in ('inline','anchor','shape'):
            picture=_picture(node,ids)
            if picture:
                if image_id>=len(anchored) or anchored[image_id]['name']!=picture[0]:
                    raise ValueError('Word drawing relationships changed while reading the layout.')
                img=anchored[image_id]
                image_id+=1
                meta=img['word']
                side=meta.get('x_align',align)
                wrapping=next((c for c in node if _tag(c) in ('wrapSquare','wrapTight','wrapThrough')),None)
                if wrapping is not None:
                    text_side=_attr(wrapping,'wrapText')
                    if text_side in ('left','right'):
                        side='right' if text_side=='left' else 'left'
                if inside:
                    warn(warnings,'Pictures in table cells are placed directly after their table.')
                yield 'image',(img,side,wrapping is not None and not inside)
                return
            if any(_tag(child) in ('blip','imagedata') for child in node.iter()):
                warn(warnings,'A linked or missing picture was skipped. Only embedded images can be drawn.')
        if tag==W+'tbl':
            model=table_map.get(node)
            if model and not inside:
                yield 'table',model
                inside=True
            elif not inside:
                warn(warnings,'An unsupported Word table was reflowed as text.')
        if tag==W+'p' and not inside:
            props=node.find(W+'pPr')
            align=_attr(_first(props,'jc'),'val')
            align={'center':'center','right':'right','end':'right','both':'justify','distribute':'justify'}.get(align,'left')
            before=_first(props,'pageBreakBefore')
            if before is not None and _attr(before,'val','true').lower() not in ('0','false','off'):
                yield 'break',None
            yield 'para',align
        if not inside:
            if tag in (M+'oMathPara',M+'oMath'):
                formula=paragraph_with_math(node)
                if formula:
                    yield 'text',('\n'+formula+'\n' if tag==M+'oMathPara' else formula)
                return
            if tag==W+'t':
                if node.text:
                    yield 'text',node.text
                return
            if tag==W+'tab':
                yield 'text','\t'
                return
            if tag==W+'br' and _attr(node,'type')=='page':
                yield 'break',None
                return
            if tag in (W+'br',W+'cr'):
                yield 'text','\n'
                return
        for child in node:
            yield from scan(child,align,inside,depth+1)

    yield from scan(body)
    if image_id!=len(anchored):
        raise ValueError('Unresolved Word image references. Try --word-layout separate.')
    for img in images:
        if not img.get('word'):
            if has_relationships:
                warn(warnings,'Unused Word media was skipped. Use --word-layout separate to export loose media.')
                continue
            warn(warnings,'Unanchored media found. Pictures without placement data are attached at the end.')
            yield 'image',(img,'center',False)


def bbox(lines):
    if not lines:
        return None
    left=top=float('inf')
    right=bottom=-float('inf')
    for line in lines:
        for x,y in line:
            left=min(left,x)
            top=min(top,y)
            right=max(right,x)
            bottom=max(bottom,y)
    return left,top,right-left,bottom-top


def touches(lines,rect,pad):
    """Conservative segment bounds include long fraction bars and diagonal strokes."""
    x,y,w,h=rect
    for line in lines:
        if not line:
            continue
        px,py=line[0]
        for u,v in line:
            if max(px,u)>=x-pad and min(px,u)<=x+w+pad and max(py,v)>=y-pad and min(py,v)<=y+h+pad:
                return True
            px,py=u,v
    return False


class Flow:
    def __init__(self,warnings,fonts,document,content_box,compile_part,fit_table,photo_settings,
                 max_pages,max_points):
        self.warnings=warnings
        self.fonts=fonts
        self.document=document
        self.compile_part=compile_part
        self.fit_table=fit_table
        self.photo_settings=photo_settings
        self.max_pages=max_pages
        self.max_points=max_points
        self.points=self.pixels=0
        self.pages=[]
        body=document()
        self.page=body['page']
        self.x,self.top,self.width,self.height=content_box(self.page)
        self.bottom=self.top+self.height
        self.letter=body['text']['size']
        self.gap=max(1.5,min(4.,self.letter*.5))
        self.start_page()

    def start_page(self):
        if len(self.pages)>=self.max_pages:
            raise ValueError('Too many Word pages. Split the document before exporting.')
        self.cursor=self.top
        self.floating=None
        self.layers=dict(width=self.page['width'],height=self.page['height'],templates=[],
                         missing=[],strokes=[],blocks=[])
        self.pages.append(self.layers)

    def settle(self):
        if self.floating:
            _,y,_,height=self.floating
            self.cursor=max(self.cursor,y+height+self.gap)
            self.floating=None

    def append(self,kind,layer,rect=None,**meta):
        lines=layer['strokes']
        self.layers['missing']=list(dict.fromkeys([*self.layers['missing'],*layer.get('missing',[])]))
        if not lines and rect is None:
            return
        self.points+=sum(map(len,lines))
        if self.points>self.max_points:
            raise ValueError('The Word document exceeds the stroke budget. Split it before exporting.')
        x,y,w,h=rect or bbox(lines)
        self.layers['blocks'].append(dict(kind=kind,x_mm=round(x,4),y_mm=round(y,4),
            width_mm=round(w,4),height_mm=round(h,4),first_stroke=len(self.layers['strokes']),
            strokes=len(lines),**meta))
        self.layers['strokes'].extend(lines)
        self.cursor=max(self.cursor,y+h+self.gap)

    def table(self,model):
        self.settle()
        if self.cursor>=self.bottom:
            self.start_page()
        table=self.fit_table(model,self.x,self.cursor,self.width)
        body=self.document()
        font=self.fonts.get_font(body['text']['font_id'])
        pages=table_engine.layout_pages([table],font.get('glyphs'),font.get('cap_height',20.),[],self.page)
        current=0
        for n,segments in pages.items():
            while n>current:
                self.start_page()
                current+=1
            strokes,missing=table_engine.render_page(segments)
            pos=segments[0].position()
            self.append('table',dict(strokes=strokes,missing=missing),
                        (pos['x'],pos['y'],pos['width'],pos['height']),
                        first_row=pos['first_row']+1,last_row=pos['last_row']+1,repeated_rows=pos['repeated'])

    def image(self,image,align,wrap):
        from PIL import Image
        self.settle()
        word=image.get('word',{})
        if word.get('unsupported_rotation') or word.get('unsupported_crop'):
            warn(self.warnings,'An image had an unsupported rotation or crop. Check the preview.')
        data=image['base64'].split(',')[-1]
        raw=base64.b64decode(data,validate=True)
        # Count original pixels before thumbnailing, including references to
        # the same compressed media at several different drawing sizes.
        with Image.open(io.BytesIO(raw)) as original:
            self.pixels+=original.width*original.height
        if self.pixels>160_000_000:
            raise ValueError('Too many image pixels. Split this Word document before exporting.')
        preset,opts,(rows,cols)=self.photo_settings(raw)
        w=word.get('width_mm',min(55.,self.width))
        h=word.get('height_mm',w*rows/cols)
        scale=min(1.,self.width/w,self.height/h,1000/max(w,h))
        if scale<.99999:
            warn(self.warnings,'At least one illustration was reduced to fit the printable area.')
        w,h=w*scale,h*scale
        if self.cursor+h>self.bottom+.0001:
            self.start_page()
        x=self.x+(self.width-w)*{'center':.5,'right':1}.get(align,0)
        if 'x_mm' in word:
            desired=word['x_mm']+(self.x if word.get('x_origin')=='margin' else 0)
            x=min(self.x+self.width-w,max(self.x,desired))
        wrap=wrap and max(x-self.x,self.x+self.width-(x+w))>=max(25.,self.letter*6)
        body=self.document()
        body['images']=[dict(opts,page=0,x=x,y=self.cursor,width=w,height=h,wrap=False,base64=data)]
        image_layer=self.compile_part(body).render(0)
        if not image_layer['strokes']:
            warn(self.warnings,'An embedded picture produced no ink. Check the photo preset.')
        rect=(x,self.cursor,w,h)
        self.append('image',image_layer,rect,wrap=wrap,photo_style=preset)
        if wrap:
            self.floating=rect
            self.cursor=rect[1]


    def text(self,content,styles):
        if not content.strip():
            return
        if self.cursor+self.letter>self.bottom and self.layers['blocks']:
            self.start_page()

        def compile_text():
            body=self.document()
            body['text']['content']=content
            body['realism']['paragraph_styles']=styles
            # Reserve only the first page's occupied area. Raising the global
            # margin here would waste the same space on every later page.
            def reserve(x,y,w,h,pad):
                while h>.0001:
                    width=w
                    while width>.0001:
                        body['images'].append(dict(x=x+w-width,y=y,width=min(width,1000),
                            height=min(h,1000),wrap=True,wrap_margin=pad,page=0))
                        width-=1000
                    h-=1000
                    y+=1000
            if self.cursor>self.top:
                reserve(0,0,self.page['width'],self.cursor-.0001,0)
            if self.floating:
                reserve(*self.floating,self.gap)
            return self.compile_part(body)

        part=compile_text()
        if self.floating and touches(part.render(0)['strokes'],self.floating,.6):
            # Recentring, display formulas and long unbreakable tokens can
            # change a line after the engine's first collision pass.
            self.layers['blocks'][-1]['wrap']=False
            warn(self.warnings,'Wide text was placed below an image to keep all marks clear.')
            self.settle()
            if self.cursor+self.letter>self.bottom:
                self.start_page()
            part=compile_text()
        first_bounds=bbox(part.render(0)['strokes'])
        if first_bounds and self.cursor>self.top and first_bounds[1]<self.cursor-self.gap*.6:
            # Oversized equations may start higher than a normal capital.
            self.start_page()
            part=compile_text()
        for i in range(part.count):
            if i:
                self.start_page()
            self.append('text',part.render(i))
        self.settle()


def render(raw,tables,images,warnings,*config):
    flow=Flow(warnings,*config)
    fragments=[]
    styles=[]
    align='left'
    text_length=0
    breaks=0

    def flush():
        content=''.join(fragments)
        if content.strip():
            flow.text(content,list(styles))
        fragments.clear()
        styles.clear()

    for kind,value in events(raw,tables,images,warnings):
        if kind=='para':
            align=value
            if fragments:
                fragments.append('\n')
                styles.append(dict(align=align))
        elif kind=='text':
            text_length+=len(value)
            if text_length>500_000:
                raise ValueError('Split this Word document into smaller parts.')
            if not styles:
                styles.append(dict(align=align))
            fragments.append(value)
            styles.extend(dict(align=align) for _ in range(value.count('\n')))
        else:
            flush()
            if kind=='break':
                breaks+=1
                if breaks>flow.max_pages:
                    raise ValueError('Too many explicit page breaks.')
                if flow.layers['blocks']:
                    flow.start_page()
            elif kind=='image':
                flow.image(*value)
            elif kind=='table':
                flow.table(value)
    flush()
    while flow.pages and not flow.pages[-1]['blocks'] and not flow.pages[-1]['missing']:
        flow.pages.pop()
    return flow.pages
