"""Local licensed handwriting specimens and explicit, additive gallery import.

Only fixed resources shipped with Arctic are opened. The browser does not pass
paths, font bytes, names, document IDs or replacement targets to this module.
"""
import asyncio
import hashlib
import json
from collections import OrderedDict
from pathlib import Path
import threading
import time
import uuid

from aiohttp import web

import studio_tools as converter


# SHA-256 of the canonical manifest. The commit and each TTF / license pair are
# pinned together, independent of JSON indentation and checkout line endings.
MANIFEST_SHA256='0c483cfaba7243f28578677a3bc1a7037bc6f71026f7c9fbe908087b2e6bfa6a'
MAX_SAMPLE=72
LIFETIME=1800
MESSAGES={
    'resources':('Файл почерка или лицензия повреждены. Проверьте установку Arctic.',
                 'A font or license file is missing or damaged. Check your Arctic installation.'),
    'choice':('Выберите почерк из каталога.','Choose a handwriting style from the catalog.'),
    'selection':('Выберите от 1 до 1024 разных печатных знаков.','Choose 1 to 1024 distinct printable characters.'),
    'sample':('Введите до 72 знаков в строке примера.','Enter up to 72 characters in the sample.'),
    'expired':('Обновите предпросмотр перед добавлением.','Refresh the preview before adding this style.'),
    'save':('Почерк не добавлен. Проверьте доступ к папке почерков.','Could not save this style. Check the handwriting folder.'),
    'convert':('Не удалось построить штрихи. Попробуйте меньший набор знаков.',
               'Could not trace this selection. Try fewer characters.'),
}


class Problem(ValueError):
    pass


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_bundled(path,limit):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size>limit:
            raise Problem('resources')
        return path.read_bytes()
    except OSError as exc:
        raise Problem('resources') from exc


def characters(value,example=False):
    if not isinstance(value,str) or len(value)>(MAX_SAMPLE if example else 8192):
        raise Problem('sample' if example else 'selection')
    result=''.join(dict.fromkeys(c for c in value if converter.visible(c)))
    if not 1<=len(result)<=converter.MAX_CHARS:
        raise Problem('sample' if example else 'selection')
    return result


class Catalog:
    def __init__(self,static_dir):
        self.root=Path(static_dir)/'ofl'
        self.cache=OrderedDict()
        self.cost=0
        self.tickets=OrderedDict()
        # A cancelled HTTP request can leave its worker alive. Keep the cache
        # and conversion queue protected even if the request task is cancelled.
        self.lock=threading.Lock()

    def entries(self):
        try:
            content=json.loads(read_bundled(self.root/'manifest.json',64000))
            canonical=json.dumps(content,sort_keys=True,separators=(',',':')).encode()
            if digest(canonical)!=MANIFEST_SHA256:
                raise Problem('resources')
        except (ValueError,TypeError,RecursionError) as exc:
            raise Problem('resources') from exc
        return [dict(item,revision=content['version'],name=f'Arctic {n}')
                for n,item in enumerate(content['fonts'],11)]

    def source(self,item):
        raw=read_bundled(self.root/(item['id']+'.ttf'),item['bytes'])
        license_data=read_bundled(self.root/(item['id']+'.txt'),80000)
        if digest(license_data)!=item['license']:
            license_data=license_data.replace(b'\r\n',b'\n')
        if digest(raw)!=item['sha256'] or digest(license_data)!=item['license']:
            raise Problem('resources')
        return raw,license_data.decode('utf-8-sig')

    def convert(self,item,requested):
        # Reuse actual plotter lines in all cards. The cache includes misses,
        # is tied to the pinned source hash and has a bounded geometry budget.
        raw,license_text=self.source(item)
        key=item['sha256']
        needed=[]
        glyphs={}
        for ch in requested:
            k=(key,ch)
            if k not in self.cache:
                needed.append(ch)
            else:
                self.cache.move_to_end(k)
                glyphs[ch]=self.cache[k][0]
        if needed:
            hand=converter.Handwriting(''.join(needed))
            converter.outline_import(raw,hand)
            for ch in needed:
                glyphs[ch]=g=hand.mapping.get((ch,1))
                n=sum(map(len,g['strokes'])) if g else 0
                self.cache[key,ch]=(g,n)
                self.cost+=n
                while self.cost>160000 or len(self.cache)>4000:
                    self.cost-=self.cache.popitem(last=False)[1][1]
        mapping={ch:glyphs[ch] for ch in requested if glyphs[ch]}
        if sum(len(line) for g in mapping.values() for line in g['strokes'])>converter.MAX_POINTS:
            raise Problem('convert')
        return mapping,license_text

    def samples(self,value):
        text=characters(value,True)
        rows=[]
        with self.lock:
            for item in self.entries():
                try:
                    glyphs,license_text=self.convert(item,text)
                    rows.append(dict(id=item['id'],name=item['name'],title=item['title'],
                                     revision=item['revision'],file=item['file'],sha256=item['sha256'],
                                     license_text=license_text,license_sha256=item['license'],glyphs=glyphs))
                except Problem as exc:
                    rows.append(dict(id=item['id'],name=item['name'],title=item['title'],error=str(exc)))
        return dict(fonts=rows)

    def prepare(self,identifier,value):
        item=next((x for x in self.entries() if x['id']==identifier),None)
        if not item:
            raise Problem('choice')
        chars=characters(value)
        with self.lock:
            glyphs,license_text=self.convert(item,chars)
        missing=''.join(c for c in chars if c not in glyphs)
        source=dict(repository='google/fonts',revision=item['revision'],directory='ofl/'+item['id'],
                    filename=item['file'],name=item['title'],sha256=item['sha256'],
                    license_sha256=item['license'],conversion='Arctic centerline')
        copyright_text=license_text.partition('This Font Software')[0].strip()
        font=dict(name=item['name'],is_user=True,author='Arctic',cap_height=20,
                  default_width=12,descender=-10,cursive_enabled=False,glyphs=glyphs,
                  license='OFL-1.1',license_text=license_text,copyright=copyright_text,source=source)
        return font,missing

    def preview(self,identifier,value):
        chars=characters(value)
        font,missing=self.prepare(identifier,chars)
        # Tickets contain only the selected characters. A receipt can never be
        # replayed to write over an existing handwriting or create duplicates.
        stamp=time.monotonic()
        token=''
        if font['glyphs']:
            token=uuid.uuid4().hex
            with self.lock:
                self.tickets[token]=(stamp,identifier,chars)
                while len(self.tickets)>20:
                    self.tickets.popitem(last=False)
        return dict(ticket=token,missing=missing,count=len(font['glyphs']),requested=len(chars),
                    name=font['name'],glyphs=font['glyphs'])

    def redeem(self,token):
        if not isinstance(token,str) or len(token)!=32:
            raise Problem('expired')
        with self.lock:
            record=self.tickets.pop(token,None)
        if not record or time.monotonic()-record[0]>LIFETIME:
            raise Problem('expired')
        return self.prepare(record[1],record[2])[0]


def save_new(engine,font):
    """Use the same atomic JSON writer as the gallery, under a fresh local ID."""
    try:
        engine.load_all_fonts()
        names={str(f.get('name','')).strip().casefold() for f in engine.fonts.values()}
        base=font['name']
        suffix=2
        while font['name'].casefold() in names:
            font['name']=f'{base} ({suffix})'
            suffix+=1
        for _ in range(8):
            fid='user_ofl_'+uuid.uuid4().hex
            dest=Path(engine.user_fonts_dir)/(fid+'.json')
            if fid not in engine.fonts and not dest.exists() and not dest.is_symlink():
                font['id']=fid
                engine.save_user_font(font)
                return dict(font=font)
        raise Problem('save')
    except (OSError,ValueError) as exc:
        raise Problem('save') from exc


def install(app,backend):
    store=Catalog(backend.STATIC_DIR)
    queue=asyncio.Semaphore(1)

    async def api(request):
        lang=0
        try:
            if request.content_length is not None and request.content_length>65536:
                raise Problem('selection')
            body=await request.json()
            if not isinstance(body,dict):
                raise Problem('choice')
            lang=int(body.get('lang')=='en')
            op=body.get('action')
            async with queue:
                if op=='samples':
                    result=await asyncio.to_thread(store.samples,body.get('sample'))
                elif op=='preview':
                    result=await asyncio.to_thread(store.preview,body.get('id'),body.get('characters'))
                elif op=='add':
                    if body.get('confirm') is not True:
                        raise Problem('expired')
                    font=await asyncio.to_thread(store.redeem,body.get('ticket'))
                    result=save_new(backend.font_engine,font)
                else:
                    raise Problem('choice')
            return web.json_response(dict(success=True,**result))
        except (ValueError,AttributeError,TypeError,OverflowError,IndexError,OSError) as exc:
            key=str(exc) if isinstance(exc,Problem) else 'convert'
            return web.json_response(dict(success=False,error=MESSAGES[key][lang]),status=400)
    app.router.add_post('/api/font-catalog',api)
