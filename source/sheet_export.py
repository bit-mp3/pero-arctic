"""Exact-size vector pages and a separate A4 sheet of pictures to cut out."""
import asyncio
import base64
from copy import copy
from io import BytesIO
import json
import math
import re
from aiohttp import web
from PIL import Image,ImageOps
from pypdf import PdfWriter
from pypdf.generic import (NameObject as Name,NumberObject as Int,DictionaryObject as Dict,FloatObject,
                           DecodedStreamObject as Stream)
from print_paths import prepare

PT=72/25.4
SEGMENTS=('abcdef','bc','abged','abgcd','fgbc','afgcd','afgecd','abc','abcdefg','abcdfg')
BARS={'a':((0,0),(1,0)),'b':((1,0),(1,1)),'c':((1,1),(1,2)),'d':((1,2),(0,2)),
      'e':((0,2),(0,1)),'f':((0,1),(0,0)),'g':((0,1),(1,1))}


def finite(n,low,high):
    if type(n) not in (int,float) or not math.isfinite(n) or not low<=n<=high:
        raise ValueError('Проверьте размеры и масштаб.')
    return n


def digits(x,y,number,unit=1.35):
    strokes=[]
    for i,digit in enumerate(str(number)):
        for edge in SEGMENTS[int(digit)]:
            strokes.append([[x+(i*1.6+u)*unit,y+v*unit] for u,v in BARS[edge]])
    return strokes


def cutout_label(x,y,w,h,number):
    mark=min(2.5,w*.18,h*.18)
    strokes=[[[x+mark,y],[x,y],[x,y+mark]],[[x+w-mark,y+h],[x+w,y+h],[x+w,y+h-mark]]]
    unit=min(1.4,w*.6/(len(str(number))*1.6),h*.3)
    return strokes+digits(x+w*.16,y+h*.16,number,unit)


def path_data(strokes):
    commands=[]
    for st in strokes:
        if not st:continue
        if not all(math.isfinite(x) and math.isfinite(y) and abs(x)<50000 and abs(y)<50000 for x,y in st):
            raise ValueError('Неверные координаты на листе.')
        commands.append(f'{st[0][0]:.4f} {st[0][1]:.4f} m')
        commands.extend(f'{x:.4f} {y:.4f} l' for x,y in st[1:] or st[:1])
        commands.append('S')
    return '\n'.join(commands)


def add_page(writer,w,h,ops,resources=None):
    page=writer.add_blank_page(width=w*PT,height=h*PT)
    page[Name('/Resources')]=resources or Dict()
    stream=Stream()
    stream.set_data((f'q {PT:.9f} 0 0 {-PT:.9f} 0 {h*PT:.7f} cm 1 J 1 j\n'+'\n'.join(ops)+'\nQ\n').encode('ascii'))
    page[Name('/Contents')]=writer._add_object(stream.flate_encode())


def guides(w,h,paper):
    if not isinstance(paper,dict):raise ValueError('Проверьте параметры разметки.')
    mode=paper.get('type','none')
    if mode=='none':return []
    step=finite(paper.get('step',5),.5,500)
    first=finite(paper.get('first',step),0,2000)
    last=finite(paper.get('last',h),0,h)
    lines=[[[0,first+i*step],[w,first+i*step]] for i in range(math.floor((last-first)/step+1e-8)+1)]
    if mode=='squared':
        lines.extend([[[i*step,0],[i*step,h]] for i in range(1,math.floor(w/step)+1)])
    elif mode=='double':
        gap=finite(paper.get('gap',step/2),.1,step)
        bases=list(lines)
        lines.extend([[[0,max(0,a-gap)],[w,max(0,a-gap)]] for (_,a),_ in bases if a>=gap-1e-8])
        # Keep the optional 15-degree practice strokes on the PDF background only.
        if paper.get('slant') is True and bases:
            top=max(0,first-gap)
            height=bases[-1][0][1]-top
            k=math.tan(math.pi/12)
            x=15
            while x<w+k*height-1e-8:
                a,b=max(0,(x-w)/k),min(height,x/k)
                if b>a:
                    lines.append([[min(w,x-k*a),top+a],[max(0,x-k*b),top+b]])
                x+=15
    return lines


def natural_paths(strokes,width):
    """Keep the original centreline and vary weight only on the handwriting layer."""
    for st in strokes:
        if not st:continue
        if not all(math.isfinite(x) and math.isfinite(y) and abs(x)<50000 and abs(y)<50000 for x,y in st):
            raise ValueError('Неверные координаты на листе.')
        lengths=[math.dist(a,b) for a,b in zip(st,st[1:])]
        total=sum(lengths)
        if total<.5:
            yield f'{width:.4f} w'
            yield path_data([st])
            continue
        offset=0
        edge=min(.7,total*.32)
        last=-1
        for i,length in enumerate(lengths):
            if not length:continue
            x,y=st[i]
            dx,dy=st[i+1][0]-x,st[i+1][1]-y
            stops=[0,*(t-offset for t in (edge*.5,edge,total-edge,total-edge*.5)
                       if offset<t<offset+length),length]
            for a,b in zip(stops,stops[1:]):
                pos=offset+(a+b)*.5
                v=min(pos,total-pos)
                level=.58 if v<edge*.5 else .77 if v<edge else 1.12 if dy/length>.25 else .88 if dy/length<-.25 else 1.
                if level!=last:
                    if last!=-1:yield 'S'
                    yield f'{width*level:.4f} w {x+dx*a/length:.4f} {y+dy*a/length:.4f} m'
                    last=level
                yield f'{x+dx*b/length:.4f} {y+dy*b/length:.4f} l'
            offset+=length
        if last!=-1:yield 'S'


def ink_page(writer,layer,options):
    w,h=layer['width'],layer['height']
    commands=[]
    resources=Dict()
    if options.get('background'):
        paper=options.get('paper',{})
        ruled=guides(w,h,paper)
        if paper.get('type')=='double' and 'gap' in paper:
            count=len(guides(w,h,{**paper,'type':'lined'}))
            commands.extend(['0.57 0.74 0.87 RG 0.14 w',path_data(ruled[:count]),
                             '0.76 0.85 0.92 RG 0.1 w',path_data(ruled[count:])])
        else:
            commands.extend(['0.69 0.81 0.91 RG 0.115 w',path_data(ruled)])
        commands.extend(['0.48 0.58 0.66 RG 0.18 w',path_data(layer.get('templates',[]))])
        margin=paper.get('margin')
        if margin is not None and 0<finite(margin,0,w)<w:
            commands.append(f'0.9 0.38 0.39 RG 0.18 w {margin:.3f} 0 m {margin:.3f} {h:.3f} l S')
    if options.get('ink',True):
        color=options.get('color','#143f92')
        if not re.fullmatch(r'#[a-fA-F0-9]{6}',color):
            raise ValueError('Проверьте цвет печати.')
        rgb=' '.join(f'{int(color[i:i+2],16)/255:.4f}' for i in (1,3,5))
        width=finite(options.get('pen',.32),.05,3)
        commands.append(f'{rgb} RG {width:.4f} w')
        ink=layer['strokes']
        if options.get('natural_ink') is True and layer.get('ink_count'):
            a=layer['ink_start']
            b=a+layer['ink_count']
            resources[Name('/ExtGState')]=Dict({Name('/Ink'):Dict({
                Name('/Type'):Name('/ExtGState'),Name('/CA'):FloatObject(.79)})})
            commands.extend([path_data(ink[:a]),'q /Ink gs'])
            commands.extend(natural_paths(ink[a:b],width))
            commands.extend(['Q',path_data(ink[b:])])
        else:
            commands.append(path_data(ink))
    add_page(writer,w,h,commands,resources)


def pack(images, *, selected_only=False):
    """First-fit decreasing-height shelves. Never change dimensions to fit."""
    if not isinstance(images,list) or not 1<=len(images)<=250:
        raise ValueError('Выберите от 1 до 250 иллюстраций.')
    # Keep the document index used by cutout_label even when other pictures are plotted as ink.
    indexed=[]
    for number,img in enumerate(images,1):
        if not isinstance(img,dict):raise ValueError('Проверьте изображение.')
        if not selected_only or img.get('cutout') is True:
            indexed.append((number,img))
    if not indexed:raise ValueError('Отметьте хотя бы одну картинку для вырезания.')
    pages=[]
    def dims(img):
        if not isinstance(img,dict):raise ValueError('Проверьте изображение.')
        return (finite(img.get('width'),1,1000),finite(img.get('height'),1,1000))
    for number,img in sorted(indexed,key=lambda p:-dims(p[1])[1]):
        width,height=dims(img)
        turned=False
        if width>194 or height>277:
            if height>194 or width>277:
                raise ValueError(f'Рисунок {number} не помещается на A4 в исходном размере.')
            width,height=height,width
            turned=True
        target=None
        for shelves,items in pages:
            match=next((s for s in shelves if s[1]>=height and s[2]+width<=202),None)
            if match is None:
                y=12 if not shelves else shelves[-1][0]+shelves[-1][1]+10
                if y+height<=289:
                    match=[y,height,8];shelves.append(match)
            if match:
                target=(match,items)
                break
        if target is None:
            row=[12,height,8]
            pages.append(([row],[]))
            target=(row,pages[-1][1])
        row,items=target
        items.append((number,img,row[2],row[0],width,height,turned))
        row[2]+=width+8
    return [items for _,items in pages]


def image_object(doc,payload,rotate):
    if not isinstance(payload,str) or len(payload)>34_000_000:
        raise ValueError('Слишком большое изображение.')
    raw=base64.b64decode(payload.split(',',1)[-1],validate=True)
    with Image.open(BytesIO(raw)) as im:
        if im.width*im.height>32_000_000:
            raise ValueError('Разрешение иллюстрации слишком велико.')
        layer=ImageOps.exif_transpose(im).convert('RGBA')
        img=Image.new('RGB',layer.size,'white')
        img.paste(layer,mask=layer.getchannel('A'))
    if rotate:img=img.transpose(Image.Transpose.ROTATE_90)
    stream=Stream()
    stream.set_data(img.tobytes())
    stream.update({Name('/Type'):Name('/XObject'),Name('/Subtype'):Name('/Image'),
                   Name('/Width'):Int(img.width),Name('/Height'):Int(img.height),
                   Name('/ColorSpace'):Name('/DeviceRGB'),Name('/BitsPerComponent'):Int(8)})
    return doc._add_object(stream.flate_encode())


def picture_pages(writer,images,selected_only=False):
    for items in pack(images,selected_only=selected_only):
        ops=['0.18 0.2 0.23 RG 0.15 w']
        refs=Dict()
        for number,img,x,y,w,h,rotate in items:
            key=f'/Pic{number}'
            refs[Name(key)]=image_object(writer,img.get('base64'),rotate)
            ops.append(f'q {w:.5f} 0 0 {-h:.5f} {x:.5f} {y+h:.5f} cm {key} Do Q')
            marks=digits(x,y-4,number,1.15)
            for dx in (0,1):
                for dy in (0,1):
                    a,b=x+dx*w,y+dy*h
                    marks.extend([[[a+(2*dx-1)*r,b] for r in (.6,2.7)],
                                  [[a,b+(2*dy-1)*r] for r in (.6,2.7)]])
            ops.append(path_data(marks))
        add_page(writer,210,297,ops,Dict({Name('/XObject'):refs}))


def finish(writer):
    out=BytesIO()
    writer.write(out)
    return out.getvalue()


def compile_layer(backend,body,index):
    fonts=copy(backend.font_engine)
    fonts.layout_owner=backend.font_engine
    fonts.fonts=backend.font_engine.fonts.copy()
    result=backend._compile_document(dict(body,active_page_idx=index,view_only=True),fonts,None,layers=True)
    if isinstance(result,web.Response):
        raise ValueError(json.loads(result.text).get('error','Ошибка в макете.'))
    return result


async def export_pdf(backend,body,options):
    writer=PdfWriter()
    if options.get('mode')=='pictures':
        await asyncio.to_thread(picture_pages,writer,body.get('images',[]),options.get('selected_only') is True)
    else:
        if not options.get('ink',True) and not options.get('background'):
            raise ValueError('Включите чернила или разметку.')
        requested=body.get('active_page_idx',0)
        if type(requested) is not int or requested<0:
            raise ValueError('Проверьте номер страницы.')
        i=0 if options.get('all') else requested
        points=0
        while True:
            layer=await asyncio.get_running_loop().run_in_executor(backend._layout_worker,compile_layer,backend,body,i)
            if i!=layer['active']:
                raise ValueError('Этой страницы больше нет.')
            if options.get('all') and layer['total_pages']>250:
                raise ValueError('Экспортируйте по частям, не более 250 страниц.')
            if layer['missing'] and options.get('ink',True):
                raise ValueError(f"Страница {i+1}. В почерке нет знаков: "+' '.join(layer['missing'][:20]))
            points+=sum(map(len,layer['strokes']))
            if points>6_000_000:
                raise ValueError('Слишком большой документ. Экспортируйте страницы отдельно.')
            await asyncio.to_thread(ink_page,writer,layer,options)
            i+=1
            if not options.get('all') or i>=layer['total_pages']:
                break
    return await asyncio.to_thread(finish,writer)


def install(app,backend):
    limit=asyncio.Semaphore(1)
    async def api(request):
        try:
            body=await request.json()
            if not isinstance(body,dict) or not isinstance(body.get('document'),dict) or not isinstance(body.get('options'),dict):
                raise ValueError('Проверьте параметры экспорта.')
            async with limit:
                data=await export_pdf(backend,body['document'],body['options'])
            return web.Response(body=data,content_type='application/pdf',headers={'Content-Disposition':'attachment; filename="Arctic.pdf"'})
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,OSError,Image.DecompressionBombError) as exc:
            return web.json_response(dict(success=False,error=str(exc)[:280]),status=400)
    app.router.add_post('/api/export/sheet',api)
    async def preview(request):
        try:
            body=await request.json()
            if not isinstance(body,dict):raise ValueError('Проверьте параметры листа.')
            index=body.get('active_page_idx',0)
            if type(index) is not int:raise ValueError('Проверьте номер страницы.')
            data=await asyncio.get_running_loop().run_in_executor(backend._layout_worker,compile_layer,backend,body,index)
            return web.json_response(dict(success=True,**data))
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,OSError) as exc:
            return web.json_response(dict(success=False,error=str(exc)[:280]),status=400)
    app.router.add_post('/api/export/layer',preview)

