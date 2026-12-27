"""Safe, local writing presets. Never import steps, pen levels, ports or executable jobs."""
from pathlib import Path
import json
import math
import time
from aiohttp import web
from document_tools import atomic
from paper_profiles import validate_paper


def setting(data, key, low, high, default):
    x=data.get(key,default)
    if type(x) not in (int,float) or not math.isfinite(x) or not low<=x<=high:
        raise ValueError(f'Проверьте значение {key}.')
    return x


def name(value, length=64):
    if (not isinstance(value,str) or not value.strip() or len(value)>length or
        any(ord(c)<32 or '\u202a'<=c<='\u202e' for c in value)):
        raise ValueError('Проверьте название набора и почерка.')
    return value.strip()


def subject(data):
    if not isinstance(data,dict):
        raise ValueError('Не удалось прочитать набор.')
    if any(type(data.get(k)) is not dict for k in ('paper','humanize','realism')):
        raise ValueError('Нужны параметры бумаги и письма.')
    realism=data['realism']
    result=dict(name=name(data.get('name')),paper=validate_paper(data['paper']),
                fontId=name(data.get('fontId'),160),fontSize=setting(data,'fontSize',.5,80,8),
                fontName=name(data.get('fontName',data.get('fontId')),160))
    result['humanize']={k:setting(data['humanize'],k,-500,500,0) for k in
                        ('jitter_x','jitter_y','jitter_rot','slant_degrees','jitter_size','waviness')}
    result['realism']={k:setting(realism,k,0,500,0) for k in
                       ('paragraph_indent','line_waviness','line_curve_up_mm','line_curve_down_mm',
                        'left_jitter','line_start_drift_mm','spacing_variation')}
    result['realism'].update(hyphenation=realism.get('hyphenation',True) is True,
                             natural_typos=realism.get('natural_typos') is True,
                             compact_lines=realism.get('compact_lines') is True and not result['paper']['gridSettings']['writeOnLines'],
                             error_rate=setting(realism,'error_rate',0,1,0))
    return result


def normalized(data):
    if not isinstance(data,dict) or not isinstance(data.get('subjects',[]),list) or len(data.get('subjects',[]))>80:
        raise ValueError('Допустимо до 80 наборов.')
    rows=[subject(row) for row in data.get('subjects',[])]
    if len(set(s['name'].casefold() for s in rows))!=len(rows):
        raise ValueError('Названия наборов повторяются.')
    return dict(sound=data.get('sound',True) is True,flash=data.get('flash') is True,subjects=rows)


def load_settings(path):
    """Only a genuinely new profile may start with empty presets."""
    try:
        content = Path(path).read_bytes()
    except FileNotFoundError:
        return normalized({})
    try:
        return normalized(json.loads(content))
    except (ValueError,TypeError,OverflowError,RecursionError) as error:
        raise ValueError('Не удалось прочитать наборы. Файл сохранён без изменений.') from error


def install(app,backend):
    store=backend.document_store
    file_name='studio-settings.json'
    path=Path(store.root)/file_name
    async def api(request):
        try:
            if request.method=='GET':
                return web.json_response(dict(success=True,**load_settings(path)))
            if request.content_length is None or request.content_length>256*1024:
                raise ValueError('Файл настроек слишком большой.')
            body=await request.json()
            if not isinstance(body,dict) or body.get('action') not in ('save','preview'):
                raise ValueError('Проверьте действие.')
            data=normalized(body.get('settings'))
            if body['action']=='save':
                load_settings(path)
                atomic(path,data)
            return web.json_response(dict(success=True,**data))
        except (ValueError,TypeError,OverflowError,OSError) as exc:
            return web.json_response(dict(success=False,error=str(exc)),status=400)
    app.router.add_get('/api/studio-settings',api)
    app.router.add_post('/api/studio-settings',api)


def install_taskbar(window, *, self_test=False):
    """Blink only this app's taskbar button when Windows has another foreground window."""
    last=0.
    def flash_sheet():
        nonlocal last
        if self_test or time.monotonic()-last<3:
            return False
        last=time.monotonic()
        try:
            import ctypes as c
            from ctypes import wintypes as w
            class FlashInfo(c.Structure):
                _fields_=[('cbSize',w.UINT),('hwnd',w.HWND),('dwFlags',w.DWORD),
                          ('uCount',w.UINT),('dwTimeout',w.DWORD)]
            hwnd=window.native.Handle.ToInt64()
            dll=c.WinDLL('user32',use_last_error=True)
            dll.GetForegroundWindow.restype=w.HWND
            if not hwnd or hwnd==dll.GetForegroundWindow():
                return False
            params=FlashInfo(c.sizeof(FlashInfo),hwnd,2,4,0)
            dll.FlashWindowEx.argtypes=(c.POINTER(FlashInfo),)
            dll.FlashWindowEx.restype=w.BOOL
            dll.FlashWindowEx(c.byref(params))
            return True
        except (OSError,ValueError,AttributeError,RuntimeError):
            return False
    window.expose(flash_sheet)
