"""Copy only reviewed, inert user assets. No archive member becomes an OS path."""
import asyncio
import hashlib
import io
import json
from pathlib import Path
import re
import secrets
import time
import uuid
import zipfile

from aiohttp import web
import paper_profiles
import work_templates
from pen_trials import validate as validate_pen
from device_profiles import preset as validate_device
from studio_settings import load_settings, normalized, name
from user_backup import build_backup, PORTABLE_BUDGET, PORTABLE_FONT, PORTABLE_SETTINGS, PORTABLE_ZIP

MAX_FILE=PORTABLE_ZIP
FILES={'paper_profiles.json':'paper', 'work_templates.json':'templates','device-presets.json':'devices',
       'document-history/studio-settings.json':'subjects', 'pen_profiles.json':'pens'}
CATEGORIES=('fonts',*FILES.values())
FONT_FILE=re.compile(r'user_fonts/[\w-]{1,140}\.json')
WIN_DEVICE=re.compile(r'(?i)CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]')


def clean_font(data):
    from font_engine import FontEngine
    from studio_tools import Handwriting
    data=FontEngine.normalize_font(data)
    if not isinstance(data.get('id'),str) or not re.fullmatch(r'[\w-]{1,128}',data['id']) or WIN_DEVICE.fullmatch(data['id']):
        raise ValueError('Недопустимый идентификатор почерка.')
    hand=Handwriting(None)
    hand.native(data)
    if hand.cap<=0 or hand.default_width<=0 or not hand.mapping or hand.extra:
        raise ValueError('Не все варианты почерка удалось прочитать.')
    result=hand.json()
    result['id']=data['id']
    result['name']=name(data.get('name') or result['id'],160)
    # Handwriting.native already applies the same credit allowlist as SVG.
    # Keep all notices, including long copyright and license strings.
    if any(c in result['name'] for c in '<>'):
        raise ValueError('Недопустимое название почерка.')
    for ch,g in result['glyphs'].items():
        original=data['glyphs'].get(ch)
        roles=original.get('word_positions',{}) if isinstance(original,dict) else {}
        if isinstance(roles,dict) and roles:
            g['word_positions']={k:i for k,i in roles.items() if k in ('single','start','middle','end') and type(i) is int and 0<=i<=512}
    for item in result['custom_symbol_groups']:
        item['name']=name(item['name'],120)
        if any(c in item['name'] for c in '<>'):raise ValueError()
    return result


def decode(raw):
    if not raw or len(raw)>MAX_FILE:
        raise ValueError('Выберите ZIP до 60 МБ.')
    groups={k:[] for k in CATEGORIES}
    rejected=0
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        info=z.infolist()
        if len(info)>12000 or len({i.filename.casefold() for i in info})!=len(info):
            raise ValueError('Неверное число файлов или повторяющиеся имена.')
        def read(key,limit):
            i=z.getinfo(key)
            if (i.file_size>limit or i.flag_bits & 1 or i.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED)):
                raise ValueError('Проверьте размер и формат архива.')
            with z.open(i) as f:
                data=f.read(limit+1)
            if len(data)!=i.file_size:
                raise ValueError('Размер файла не совпал.')
            return data
        header=json.loads(read('manifest.json',3*1024*1024))
        if not isinstance(header,dict) or header.get('format')!='pero-user-backup' or header.get('version')!=1:
            raise ValueError('Нужна резервная копия Arctic.')
        seen=set()
        budget=PORTABLE_BUDGET
        for row in header['files']:
            path=row['path']
            is_font=FONT_FILE.fullmatch(path) and not path.endswith('font-library.json')
            if not is_font and path not in FILES:
                continue
            if path in seen:
                raise ValueError('Файл повторяется в описании.')
            seen.add(path)
            body=read(path,min(PORTABLE_FONT if is_font else PORTABLE_SETTINGS,budget))
            budget-=len(body)
            if row.get('bytes')!=len(body) or row.get('sha256')!=hashlib.sha256(body).hexdigest():
                raise ValueError('Контрольная сумма файла не совпадает. Изменения не внесены.')
            value=json.loads(body)
            if is_font:
                try:groups['fonts'].append(clean_font(value))
                except (KeyError,AttributeError,TypeError,ValueError,IndexError,OverflowError):
                    rejected+=1
                continue
            kind=FILES[path]
            if kind=='subjects':
                groups[kind]=normalized(value)['subjects']
            elif kind=='devices':
                if not isinstance(value,dict) or len(value)>50:raise ValueError()
                groups[kind]=[dict(name=name(n),machine=validate_device(row)) for n,row in value.items()]
            elif kind=='pens':
                if not isinstance(value,dict) or len(value)>100:raise ValueError()
                groups[kind]=[dict(name=name(n,60),machine=validate_pen(row)) for n,row in value.items()]
            else:
                if not isinstance(value,list) or len(value)>100:raise ValueError()
                key,check=('paper',paper_profiles.validate_paper) if kind=='paper' else ('format',work_templates.validate_format)
                groups[kind]=[{'name':name(r['name'],80),key:check(r[key])} for r in value if isinstance(r,dict) and not r.get('builtin')]
    return groups,rejected


def merge(backend,groups,selection=None):
    """Prevalidate every category before saving. Existing names and IDs win."""
    folder=Path(backend.AUTOSAVE_FILE).parent
    paper=paper_profiles.Store(folder/'paper_profiles.json')
    templates=work_templates.Store(folder/'work_templates.json')
    pens=paper_profiles.Store(folder/'pen_profiles.json')
    devices=paper_profiles.Store(folder/'device-presets.json')
    style=paper_profiles.Store(Path(backend.document_store.root)/'studio-settings.json')
    settings=load_settings(style.path)
    current=json.loads(pens.path.read_text(encoding='utf-8')) if pens.path.exists() else {}
    models=json.loads(devices.path.read_bytes()) if devices.path.exists() else {}
    if not isinstance(models,dict) or len(models)>50:raise ValueError('Проверьте профили контроллеров.')
    if not isinstance(current,dict) or len(current)>100:raise ValueError('Проверьте файл профилей ручки.')
    existing=dict(paper=paper.read(),templates=templates.read(),subjects=settings['subjects'],
                  devices=[dict(name=name(n),machine=validate_device(v)) for n,v in models.items()],
                  pens=[dict(name=n,machine=validate_pen(v)) for n,v in current.items()],
                  fonts=backend.font_engine.list_fonts())
    added={k:[] for k in CATEGORIES}
    count=0
    taken={row['id'].casefold() for row in existing['fonts']}
    available={row['id'].casefold():row['id'] for row in existing['fonts']}
    for kind in CATEGORIES:
        names={r['name'].casefold() for r in existing[kind]}
        for row in groups[kind]:
            n=row['name'].casefold()
            if n in names:
                count+=1
                continue
            if kind=='fonts':
                fid=row['id'].casefold()
                path=Path(backend.USER_FONTS_DIR)/(row['id']+'.json')
                if fid in taken or path.exists() or path.is_symlink():
                    count+=1
                    continue
                taken.add(fid)
                if selection is None or 'fonts' in selection:
                    available[fid]=row['id']
            if kind=='subjects':
                fid=available.get(row['fontId'].casefold())
                if not fid:
                    count+=1
                    continue
                row=dict(row,fontId=fid)
            if kind=='paper':row=dict(row,id='paper-'+uuid.uuid4().hex,builtin=False)
            if kind=='templates':row=dict(row,id='format-'+uuid.uuid4().hex)
            if kind!='fonts' and len(added[kind])+len(existing[kind])>={'devices':50,'subjects':80}.get(kind,100):
                count+=1
                continue
            added[kind].append(row)
            names.add(n)
    if selection is not None:
        for kind in CATEGORIES:
            rows=added[kind] if kind in selection else []
            if not rows:
                added[kind]=[]
                continue
            if kind=='fonts':
                for row in rows:
                    backend.font_engine.save_user_font(row)
            elif kind=='paper':paper.save(existing[kind]+rows)
            elif kind=='templates':templates.save(existing[kind]+rows)
            elif kind=='pens':pens.save({r['name']:r['machine'] for r in existing[kind]+rows})
            elif kind=='devices':devices.save({r['name']:r['machine'] for r in existing[kind]+rows})
            elif kind=='subjects':style.save(dict(settings,subjects=settings['subjects']+rows))
    return {k:[row['name'] for row in rows] for k,rows in added.items()},count


def install(app,backend):
    state={}
    lock=asyncio.Lock()
    def idle():
        return not(backend.serial_engine.is_streaming or backend.serial_engine.releasing or
                   getattr(backend.job_session,'phase',None)=='running')
    async def api(request):
        try:
            async with lock:
                if request.method=='GET':
                    data=await asyncio.to_thread(build_backup,Path(backend.AUTOSAVE_FILE).parent,backend.USER_FONTS_DIR,preferences_only=True)
                    if len(data)>MAX_FILE:raise ValueError('Разделите большую коллекцию на несколько частей.')
                    return web.Response(body=data,content_type='application/zip',headers={
                      'Content-Disposition':'attachment; filename="Arctic-Settings.zip"','Cache-Control':'no-store'})
                if not idle():
                    return web.json_response(dict(success=False,error='Завершите печать перед переносом.'),status=409)
                if request.content_type=='application/zip':
                    if not request.content_length or request.content_length>MAX_FILE:raise ValueError()
                    state.clear()
                    groups,rejected=await asyncio.to_thread(decode,await request.read())
                    added,count=merge(backend,groups)
                    token=secrets.token_urlsafe(24)
                    state[token]=(groups,time.monotonic()+180)
                    return web.json_response(dict(success=True,groups=added,skipped=count,rejected=rejected,token=token))
                data=await request.json()
                if not isinstance(data,dict) or not isinstance(data.get('token'),str):raise ValueError()
                groups,deadline=state.pop(data['token'],(None,0))
                choices=data.get('selected')
                if (not groups or time.monotonic()>deadline or data.get('confirm') is not True
                        or not isinstance(choices,list) or not choices or any(k not in CATEGORIES for k in choices) or not idle()):
                    raise ValueError('Снова выберите архив и отметьте разделы.')
                added,count=merge(backend,groups,set(choices))
                return web.json_response(dict(success=True,groups=added,skipped=count))
        except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,RecursionError,RuntimeError,zipfile.BadZipFile):
            return web.json_response(dict(success=False,error='Проверьте ZIP из Arctic, целостность данных и выбранные разделы.'),status=400)
        except OSError:
            return web.json_response(dict(success=False,error='Ошибка записи. Проверьте уже добавленные наборы и повторите перенос.'),status=500)
    app.router.add_get('/api/settings-transfer',api)
    app.router.add_post('/api/settings-transfer',api)
