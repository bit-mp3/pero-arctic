"""Document-only vector inputs. No machine commands or paths are accepted."""
import asyncio
import base64
import math
from copy import copy
from aiohttp import web
import cv2
import numpy as np
from sheet_export import finite


def qr(text,size,pen):
    if not isinstance(text,str) or not text.strip() or len(text.encode('utf-8'))>1200 or '\0' in text:
        raise ValueError('Укажите от 1 до 1200 байт текста QR.')
    size=finite(size,8,500)
    pen=finite(pen,.08,1.5)
    matrix=cv2.QRCodeEncoder_create().encode(text)
    if matrix is None or matrix.ndim!=2:
        raise ValueError('Не удалось создать QR-код.')
    # OpenCV includes a border. Replace it with a measured four-module quiet zone.
    black=np.where(matrix==0)
    if not len(black[0]):raise ValueError('Пустой QR-код.')
    data=matrix[min(black[0]):max(black[0])+1,min(black[1]):max(black[1])+1]==0
    n=len(data)
    if data.shape!=(n,n) or (n-21)%4:
        raise ValueError('Неверная сетка QR.')
    pitch=size/(n+8)
    if pitch < max(.38,pen*1.65):
        raise ValueError(f'Увеличьте сторону QR до {math.ceil((n+8)*max(.38,pen*1.65))} мм или выберите более тонкое перо.')
    rows=max(2,math.ceil(pitch/(pen*.83)))
    strokes=[]
    if n*rows*n>800000:raise ValueError('Уменьшите размер или выберите более широкую ручку.')
    for j,row in enumerate(data):
        # Join the hatching of adjacent black cells into one serpentine shape per run.
        padded=np.r_[False,row,False].astype(np.int8)
        runs=list(zip(np.flatnonzero(np.diff(padded)==1),np.flatnonzero(np.diff(padded)==-1)))
        if j%2:runs.reverse()
        for a,b in runs:
            x0,x1=(int(a)+4)*pitch+pen*.47,(int(b)+4)*pitch-pen*.47
            line=[]
            for k in range(rows):
                y=(j+4)*pitch+pen*.47+(pitch-.94*pen)*k/(rows-1)
                pair=[[round(x0,3),round(y,3)],[round(x1,3),round(y,3)]]
                line.extend(pair[::-1] if (k+j)%2 else pair)
            strokes.append(line)
    return dict(width=size,height=size,strokes=strokes,modules=n,pitch=round(pitch,3),warnings=[],pages=1)


def text_renderer(engine,font_id):
    font=engine.get_font(font_id)
    if not font:raise ValueError('Выберите почерк для подписей.')
    glyphs=font.get('glyphs',{})
    def render(text,height_mm):
        if not isinstance(text,str) or len(text)>1500:
            raise ValueError('Слишком длинная подпись на чертеже.')
        height=finite(height_mm,.01,5000)
        scale=height/max(.01,float(font.get('cap_height',20)))
        strokes=[]
        cursor=0.
        for ch in text:
            if ch.isspace():
                cursor+=height*.46
                continue
            gl=glyphs.get(ch)
            if not gl or not gl.get('strokes'):
                raise ValueError(f'В выбранном почерке нет символа {ch}.')
            for stroke in gl['strokes']:
                if len(stroke)>1:
                    strokes.append([[cursor+float(x)*scale,-float(y)*scale] for x,y in stroke])
            cursor+=(float(gl.get('width',12))+.5)*scale
        return strokes
    return render


def import_drawing(body,engine):
    from drawing_reader import read
    ext=body['ext']
    if ext not in ('dxf','svg','pdf','nc','gcode','tap','ngc'):
        raise ValueError('Поддерживаются DXF, SVG, PDF и геометрия G-code.')
    value=body.get('base64')
    if not isinstance(value,str) or len(value)>22_370_000:raise ValueError('Размер файла до 16 МБ.')
    raw=base64.b64decode(value.split(',',1)[-1],validate=True)
    number=body.get('page',1)
    if type(number) is not int or not 1<=number<=10000:raise ValueError('Проверьте номер страницы.')
    layers=body.get('layers')
    if layers is not None and (not isinstance(layers,list) or len(layers)>1000 or
            not all(isinstance(s,str) and len(s)<=512 for s in layers)):
        raise ValueError('Проверьте список слоёв.')
    labels=body.get('labels',True)
    render=None
    if ext in ('svg','dxf','pdf') and labels is not False:
        render=text_renderer(engine,body.get('font_id','font_01'))
    result=read(raw,ext,page=number,layers=layers,lang=body.get('lang'),labels=labels,
                y_down=body.get('y_down'),gcode_mode=body.get('gcode_mode','auto'),
                z_up=body.get('z_up'),z_down=body.get('z_down'),render_text=render)
    if not result.get('strokes') or sum(map(len,result['strokes']))>650000:
        raise ValueError('В файле нет поддерживаемых линий либо чертёж слишком большой.')
    for k in ('width','height'):finite(result[k],0,1e9)
    if not all(math.isfinite(x) and math.isfinite(y) and abs(x)<1e10 for line in result['strokes'] for x,y in line):
        raise ValueError('Некорректная геометрия.')
    return result


def install(app,backend):
    limit=asyncio.Semaphore(1)
    async def api(request):
        try:
            body=await request.json()
            if not isinstance(body,dict):raise ValueError('Проверьте параметры.')
            async with limit:
                if request.path.endswith('/qr'):
                    result=await asyncio.to_thread(qr,body['text'],body['size'],body['pen'])
                else:
                    engine=copy(backend.font_engine)
                    engine.fonts=backend.font_engine.fonts.copy()
                    result=await asyncio.to_thread(import_drawing,body,engine)
            return web.json_response(dict(success=True,**result))
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,OSError,cv2.error) as exc:
            return web.json_response(dict(success=False,error=str(exc)[:280]),status=400)
    app.router.add_post('/api/vector/qr',api)
    app.router.add_post('/api/vector/open',api)

