"""Read-only Windows spell checker for explicit proofreading requests.

The child process receives only words and a language tag through inherited pipes.
A provider failure cannot stop the main plotter process. No dictionary operations,
document filenames, logs or credentials are passed to the spell-checking worker.
"""
import asyncio
from contextlib import contextmanager
import ctypes as C
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
import uuid


LIMIT = 384 * 1024
MAX_WORDS = 1200
MAX_REPORTS = 180
TAG = re.compile(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8}){0,6}')


def valid_word(value):
    return (isinstance(value,str) and 1<=len(value)<=72 and value[0].isalpha() and
            all(c.isalpha() or unicodedata.category(c).startswith('M') or c in "'’-"
                for c in value))


def validate(body):
    if not isinstance(body,dict):
        raise ValueError()
    if not body:
        return {}
    if set(body)!={'language','words'}:
        raise ValueError()
    tag=body.get('language')
    words=body.get('words')
    if (not isinstance(tag,str) or not TAG.fullmatch(tag) or not isinstance(words,list)
            or not 1<=len(words)<=MAX_WORDS or not all(map(valid_word,words))
            or len(set(words))!=len(words)):
        raise ValueError()
    return body


class Unavailable(Exception):
    pass


# Vtable offsets match the Windows SDK headers spellcheck.h and objidl.h.
# IUnknown occupies slots 0..2. Only getters, Check and Suggest are called.
# https://learn.microsoft.com/windows/win32/api/spellcheck/nn-spellcheck-ispellcheckerfactory
# https://learn.microsoft.com/windows/win32/api/spellcheck/nn-spellcheck-ispellchecker
def windows_api(body):
    if sys.platform!='win32':
        raise Unavailable()
    ole=C.WinDLL('ole32')
    P=C.c_void_p
    OUT=C.POINTER(P)
    U=C.c_uint32
    W=C.c_wchar_p
    HR=C.c_int32
    ole.CoInitializeEx.argtypes=(P,U)
    ole.CoInitializeEx.restype=HR
    ole.CoUninitialize.argtypes=()
    ole.CoUninitialize.restype=None
    ole.CoCreateInstance.argtypes=(P,P,U,P,OUT)
    ole.CoCreateInstance.restype=HR
    ole.CoTaskMemFree.argtypes=(P,)
    ole.CoTaskMemFree.restype=None

    def checked(hr):
        if hr<0:
            raise Unavailable()
        return hr

    def call(ptr,slot,types=(),args=()):
        if not ptr:
            raise Unavailable()
        address=C.cast(ptr,C.POINTER(OUT)).contents[slot]
        if not address:
            raise Unavailable()
        method=C.WINFUNCTYPE(HR,P,*types)(address)
        return method(ptr,*args)

    @contextmanager
    def owned(ptr):
        if not ptr:
            raise Unavailable()
        try:
            yield ptr
        finally:
            call(ptr,2)  # IUnknown::Release

    def interface(ptr,slot,tag=None):
        value=P()
        if tag is None:
            checked(call(ptr,slot,(OUT,),(C.byref(value),)))
        else:
            checked(call(ptr,slot,(W,OUT),(tag,C.byref(value))))
        return owned(value)

    def number(ptr,slot):
        n=U()
        checked(call(ptr,slot,(C.POINTER(U),),(C.byref(n),)))
        return n.value

    def read_string(ptr):
        try:
            return C.wstring_at(ptr) if ptr else ''
        finally:
            ole.CoTaskMemFree(ptr)

    def strings(values,limit):
        # IEnumString::Next(1, &item, &count)
        for _ in range(limit):
            value=P()
            count=U()
            status=checked(call(values,3,(U,OUT,C.POINTER(U)),(1,C.byref(value),C.byref(count))))
            item=read_string(value)
            if status!=0 or count.value!=1:
                return
            yield item

    def inspect(checker,word):
        with interface(checker,4,word) as errors:
            error=P()
            status=checked(call(errors,3,(OUT,),(C.byref(error),)))
            if status!=0 or not error:
                return None
            with owned(error):
                start=number(error,3)
                length=number(error,4)
                action=number(error,5)
                if action not in (1,2) or not length:
                    return None
                # StartIndex and Length refer to UTF-16 code units, not Python code points.
                encoded=word.encode('utf-16-le')
                left=encoded[:2*start].decode('utf-16-le')
                piece=encoded[2*start:2*(start+length)].decode('utf-16-le')
                right=encoded[2*(start+length):].decode('utf-16-le')
                if not piece or start+length>len(encoded)//2:
                    return None
                variants=[]
                if action==2:
                    value=P()
                    checked(call(error,6,(OUT,),(C.byref(value),)))
                    variants=[read_string(value)]
                else:
                    try:
                        with interface(checker,5,piece) as result:
                            variants=list(strings(result,6))
                    except Unavailable:
                        pass
                options=[]
                for candidate in variants:
                    value=left+candidate+right
                    if valid_word(value) and value!=word and value not in options:
                        options.append(value)
                return options

    checked(ole.CoInitializeEx(None,0))
    try:
        # SpellCheckerFactory, ISpellCheckerFactory, CLSCTX_INPROC_SERVER
        clsid=C.create_string_buffer(uuid.UUID('7ab36653-1796-484b-bdfa-e74f1db7c1dc').bytes_le)
        iid=C.create_string_buffer(uuid.UUID('8e018a9d-2415-4677-bf08-794ea61f94bb').bytes_le)
        factory=P()
        checked(ole.CoCreateInstance(clsid,None,1,iid,C.byref(factory)))
        with owned(factory):
            with interface(factory,3) as values:
                tags=sorted(set(x for x in strings(values,256) if TAG.fullmatch(x)))
            if not body:
                return {'languages':tags}
            if body['language'] not in tags:
                return {'languages':tags,'reason':'language'}
            errors=[]
            with interface(factory,5,body['language']) as checker:
                for index,word in enumerate(body['words']):
                    options=inspect(checker,word)
                    if options is None:
                        continue
                    errors.append({'index':index,'suggestions':options})
                    if len(errors)>=MAX_REPORTS:
                        return {'issues':errors,'checked':index+1}
            return {'issues':errors,'checked':len(body['words'])}
    finally:
        ole.CoUninitialize()


def _pipe_io():
    """PyInstaller --windowed can set sys.stdin and stdout to None."""
    kernel=C.WinDLL('kernel32',use_last_error=True)
    U=C.c_uint32
    P=C.c_void_p
    kernel.GetStdHandle.argtypes=(U,)
    kernel.GetStdHandle.restype=P
    kernel.GetFileType.argtypes=(P,)
    kernel.GetFileType.restype=U
    for func in (kernel.ReadFile,kernel.WriteFile):
        func.argtypes=(P,P,U,C.POINTER(U),P)
        func.restype=C.c_int
    source=kernel.GetStdHandle(-10)
    destination=kernel.GetStdHandle(-11)
    if not all(p and kernel.GetFileType(p)==3 for p in (source,destination)):
        raise Unavailable()

    def read():
        data=bytearray()
        buf=C.create_string_buffer(8192)
        n=U()
        while len(data)<=LIMIT:
            if not kernel.ReadFile(source,buf,len(buf),C.byref(n),None):
                if C.get_last_error()==109:  # Parent has closed stdin (ERROR_BROKEN_PIPE).
                    break
                raise Unavailable()
            if not n.value:
                break
            data.extend(buf.raw[:n.value])
        if len(data)>LIMIT:
            raise ValueError()
        return bytes(data)

    def write(data):
        if len(data)>LIMIT*2:
            raise ValueError()
        n=U()
        while data:
            buf=C.create_string_buffer(data[:8192])
            if not kernel.WriteFile(destination,buf,len(buf)-1,C.byref(n),None) or not n.value:
                raise Unavailable()
            data=data[n.value:]
    return read,write


def worker():
    try:
        if sys.platform!='win32':
            return 1
        read,write=_pipe_io()
        task=validate(json.loads(read().decode('utf-8')))
        result=windows_api(task)
        write(json.dumps(result,ensure_ascii=False,separators=(',',':')).encode('utf-8'))
        return 0
    except Exception:
        # Do not log any of the word list or provider messages.
        return 1


def run(body,timeout=12):
    payload=json.dumps(validate(body),ensure_ascii=False,separators=(',',':')).encode('utf-8')
    if len(payload)>LIMIT:
        raise ValueError()
    if sys.platform!='win32':
        return {'reason':'unavailable','languages':[]}
    args=[sys.executable]
    if not getattr(sys,'frozen',False):
        args.extend(('-I','-B',str(Path(__file__).resolve())))
    args.append('--proofread-worker')
    try:
        child=subprocess.run(args,input=payload,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                             timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW,check=False)
        if child.returncode or len(child.stdout)>LIMIT*2:
            raise Unavailable()
        result=json.loads(child.stdout.decode('utf-8'))
        if not isinstance(result,dict):
            raise Unavailable()
        return result
    except (OSError,ValueError,Unavailable,subprocess.SubprocessError):
        return {'reason':'unavailable','languages':[]}


def install(app):
    from aiohttp import web
    guard=asyncio.Lock()

    async def api(request):
        headers={'Cache-Control':'no-store'}
        try:
            if request.method=='GET':
                body={}
            else:
                if (request.content_type!='application/json' or request.content_length is None
                        or request.content_length>LIMIT):
                    raise ValueError()
                body=validate(await request.json())
                if not body:
                    raise ValueError()
            if guard.locked():
                return web.json_response({'success':False,'error':'Проверка уже запущена.'},status=409,headers=headers)
            async with guard:
                result=await asyncio.to_thread(run,body)
            return web.json_response({'success':True,**result},headers=headers)
        except (ValueError,TypeError,UnicodeError,RecursionError):
            return web.json_response({'success':False,'error':'Проверьте язык и фрагмент.'},status=400,headers=headers)
    app.router.add_get('/api/proofreading',api,allow_head=False)
    app.router.add_post('/api/proofreading',api)


if __name__=='__main__' and sys.argv[1:]==['--proofread-worker']:
    raise SystemExit(worker())

