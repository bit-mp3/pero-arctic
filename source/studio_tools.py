"""Independent, explicit CLI tools. Normal rendering never runs these operations."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import io
import json
import math
import os
from pathlib import Path
import re
import secrets
import string
import tempfile
import time
from types import SimpleNamespace
import unicodedata
import uuid
import xml.etree.ElementTree as ET


def add_arguments(parser):
    local=parser.add_argument_group('Local table and handwriting tools')
    local.add_argument('--detect-tables',metavar='OUT.xlsx|OUT.json|OUT.kxplot',
                       help='Recognize bordered grids from a full-page photo or PDF')
    local.add_argument('--ocr-lang',metavar='LANG',help='Optional local Windows OCR language, e.g. en-US')
    local.add_argument('--ocr-table',type=int,metavar='N',help='One-based table for OCR on each selected page')
    local.add_argument('--convert-font',metavar='OUT.svg|OUT.json|OUT.plotfont',
                       help='Convert Arctic JSON, a stroke SVG font, TTF, OTF or WOFF')
    local.add_argument('--characters',metavar='ABC',help='Only these Unicode characters')
    local.add_argument('--alphabet',metavar='ru,en,digits',help='Comma-separated handwriting alphabets')
    local.add_argument('--font-name',metavar='NAME',help='Name of the new handwriting')
    card=parser.add_argument_group('ESP3D SD card (root only, no execution or deletion)')
    card.add_argument('--esp-host',metavar='IPv4',help='Explicit private IPv4 address, HTTP port 80')
    card.add_argument('--card-idle',action='store_true',help='Confirm idle controller and exclusive SD access')
    card.add_argument('--esp-list',action='store_true',help='Inspect SD root and available space')
    card.add_argument('--esp-get',metavar='NAME.NC',help='Read a listed root NC file to a new local file')
    card.add_argument('--save-as',metavar='OUT.NC',help='Explicit new local destination for --esp-get')
    card.add_argument('--esp-prepare',metavar='PLAN.json',help='Check the card and prepare one page without writing it')
    card.add_argument('--esp-put',metavar='PLAN.json',help='Verify and upload a previously prepared Arctic page')
    card.add_argument('--esp-name',metavar='NAME.NC',help='New root name, explicit for both write steps')
    card.add_argument('--confirm-upload',metavar='SHA256',help='Confirm this exact single-use ESP3D plan')


def validate_args(args,argv):
    modes=('detect_tables','convert_font','esp_list','esp_get','esp_prepare','esp_put')
    chosen=[mode for mode in modes if (getattr(args,mode) is not None and getattr(args,mode) is not False)]
    args.utility=None
    if not chosen:
        extras=('ocr_lang','ocr_table','characters','alphabet','font_name','esp_host','save_as','esp_name','confirm_upload')
        if args.card_idle or any(getattr(args,x) is not None for x in extras):
            raise ValueError('Specify one matching --detect-tables, --convert-font or ESP3D operation.')
        return
    if len(chosen)!=1:
        raise ValueError('Choose exactly one utility per invocation.')
    if args.overwrite:
        raise ValueError('Utilities always require a new destination. Omit --overwrite.')
    mode=args.utility=chosen[0]
    if not getattr(args,mode):
        raise ValueError('An explicit target is required.')
    allowed={'--report','--out','-o','--'+mode.replace('_','-')}
    if mode=='detect_tables':
        allowed.update(('--ocr-lang','--ocr-table','--paper','--pages','--page','--sheets'))
        if args.ocr_lang is not None and not re.fullmatch(r'[A-Za-z]{2,3}(?:-[a-zA-Z0-9]{2,8}){0,3}',args.ocr_lang):
            raise ValueError('Use a Windows OCR language such as en-US or ru-RU.')
        if args.ocr_table is not None and (not args.ocr_lang or not 1<=args.ocr_table<=64):
            raise ValueError('Use --ocr-table 1..64 with --ocr-lang.')
    elif mode=='convert_font':
        allowed.update(('--characters','--alphabet','--font-name','--font'))
        if args.characters is not None and args.alphabet is not None:
            raise ValueError('Use either --characters or --alphabet.')
        if args.font is not None and (not args.font.strip() or args.inputs):
            raise ValueError('Choose one source file or one installed --font ID.')
    else:
        import esp_storage as esp
        allowed.update(('--esp-host','--card-idle'))
        if not args.card_idle:
            raise ValueError('Confirm an idle plotter and exclusive access to the SD card with --card-idle.')
        try:
            esp.address(args.esp_host)
            if mode=='esp_get':
                allowed.add('--save-as')
                esp.filename(args.esp_get)
                if not args.save_as:
                    raise ValueError('Specify a new local .NC file with --save-as.')
            elif mode in ('esp_prepare','esp_put'):
                allowed.update(('--esp-name','--profile','--travel-only'))
                esp.filename(args.esp_name)
                if not args.profile.lower().endswith('.json'):
                    raise ValueError('Specify an explicit GRBL Z .json profile with travel limits.')
                if mode=='esp_put':
                    allowed.add('--confirm-upload')
                    if not re.fullmatch('[a-fA-F0-9]{64}',args.confirm_upload or ''):
                        raise ValueError('Review the plan and repeat the complete --confirm-upload SHA-256.')
                else:
                    allowed.update(('--page','--pages','--font','--size','--line-spacing','--sheets','--paper',
                                    '--margin','--fit','--layers','--no-labels','--photo-style','--quality','--word-layout',
                                    '--gcode-mode','--gcode-z-up','--gcode-z-down','--gcode-y'))
        except esp.Problem as exc:
            raise ValueError(esp.ERRORS[exc.code][1]) from None
    seen=set()
    for i,arg in enumerate(argv):
        if arg=='--':
            break
        if not arg.startswith('-'):
            continue
        if (mode=='esp_prepare' and i and argv[i-1] in ('--gcode-z-up','--gcode-z-down')
                and re.fullmatch(r'-(?:\d+(?:\.\d*)?|\.\d+)',arg)):
            continue
        key=arg.partition('=')[0]
        if key not in allowed or key in seen:
            raise ValueError('Unexpected or duplicate option for this utility: '+key)
        if ((key in ('-o','--out') and {'-o','--out'}&seen)
                or (key in ('--page','--pages') and {'--page','--pages'}&seen)):
            raise ValueError('Specify each option only once.')
        seen.add(key)
    one=mode in ('detect_tables','esp_prepare') or mode=='convert_font' and not args.font
    if len(args.inputs)!=int(one):
        raise ValueError('Specify exactly one local input file.' if one else 'This command takes no input document.')
    if one:
        src=Path(args.inputs[0])
        if '*' in src.name or '?' in src.name:
            raise ValueError('Use an explicit local input path without patterns.')


def reserve(args,dest,local):
    mode=args.utility
    if args.inputs and not local(args.inputs[0]).is_file():
        raise ValueError('Use an explicit local input file, not a directory.')
    if mode=='esp_list':
        return
    ext={'detect_tables':('.xlsx','.json','.kxplot'),'convert_font':('.json','.plotfont','.svg'),
         'esp_get':('.nc',),'esp_prepare':('.json',),'esp_put':('.json',)}[mode]
    path=local(args.save_as if mode=='esp_get' else getattr(args,mode))
    if path.suffix.lower() not in ext or path.resolve() in dest.reserved or path.is_symlink():
        raise ValueError('Choose a separate file with one of these extensions: '+', '.join(ext))
    if mode=='esp_put':
        if not path.is_file():
            raise ValueError('Choose an existing ESP3D plan.')
    elif path.exists():
        raise ValueError('Destination already exists. Choose a new filename.')
    dest.tool_path=path
    dest.reserved.add(path.resolve())
    if mode in ('esp_prepare','esp_put'):
        dest.attempt=path.with_name(path.name+'.used')
        if dest.attempt.exists() or dest.attempt.is_symlink():
            raise ValueError('This ESP3D plan has already been attempted. Prepare a new plan.')
        dest.reserved.add(dest.attempt.resolve())


def save(dest,target,payload):
    """Exclusive publication, including on FAT volumes with no hard links."""
    if dest.overwrite or target.exists() or target.is_symlink():
        raise ValueError('Choose a fresh filename. Existing files are protected.')
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.arctic-tool-',dir=target.parent) as tmp:
        staged=Path(tmp)/'new'
        staged.write_bytes(payload)
        dest.publish(staged,target)


def encode(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(',',':')).encode('utf-8')+b'\n'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(args,dest,inputs,cli):
    result=dict(success=True,operation=args.utility)
    try:
        if args.utility=='detect_tables':
            result.update(detect(args,dest,inputs[0],cli))
        elif args.utility=='convert_font':
            result.update(convert(args,dest,inputs,cli))
        else:
            import esp_storage as esp
            from studio_send import exclusive_device
            try:
                with exclusive_device({'host':esp.address(args.esp_host)}):
                    result.update(asyncio.run(card_operation(args,dest,inputs,cli)))
            except esp.Problem as exc:
                result.update(success=False,error=esp.ERRORS.get(exc.code,esp.ERRORS['request'])[1],problem=exc.code)
    except Exception as exc:
        result.update(success=False,error=cli.reason(exc))
    return int(not result['success']),result


def detect(args,dest,path,cli):
    import table_studio as tables
    ext=path.suffix.lower()[1:]
    if ext not in cli.PHOTO and ext!='pdf':
        raise ValueError('Select a full-page photo or PDF with visible table borders.')
    if ext=='pdf' and args.paper:
        raise ValueError('PDF table detection uses the physical PDF page size. Omit --paper.')
    data=cli.read_bytes(path,tables.MAX_UPLOAD)
    count=1
    if ext=='pdf':
        from pypdf import PdfReader
        pdf=PdfReader(io.BytesIO(data),strict=False)
        if pdf.is_encrypted:
            raise ValueError('Choose an unencrypted PDF.')
        count=len(pdf.pages)
    pages=cli.select(args.pages,count,limit=64)
    models=[]
    details=[]
    warnings=[]
    ocr=None
    if args.ocr_lang:
        import app
        ocr=(Path(app.STATIC_DIR)/'tools'/'recognize_image.ps1',args.ocr_lang,(args.ocr_table or 1)-1)
    sizes=set()
    for number in pages:
        detected=tables.import_tables(path.name,data,number,cli.paper_size(args.paper),ocr=ocr)
        sheets=detected['sheets']
        if not sheets:
            warnings.append(f'Page {number} had no bordered table.')
            continue
        if ocr and not 0<=ocr[2]<len(sheets):
            raise ValueError(f'No table {ocr[2]+1} for OCR on page {number}.')
        selection=cli.select(args.sheets,len(sheets),limit=tables.MAX_SHEETS)
        if ocr and ocr[2]+1 not in selection:
            raise ValueError('Choose a table included in --sheets for OCR.')
        for no in selection:
            sheet=sheets[no-1]
            sizes.add(tuple(sheet['original_page']))
            sheet.update(page=number-1,wrap=False)
            models.append(sheet)
            tables._check_import(models)
            details.append(dict(source_page=number,table=no,rows=sheet['rows'],columns=sheet['cols'],
                                filled_cells=sum(bool(v.strip()) for row in sheet['cells_data'] for v in row),
                                merges=len(sheet['merges']),x_mm=sheet['x'],y_mm=sheet['y'],
                                width_mm=sheet['width'],height_mm=sheet['height']))
    if not models:
        raise ValueError('No bordered tables found on the selected pages.')
    ext=dest.tool_path.suffix.lower()
    if ext=='.xlsx':
        raw=tables.export_workbook(models,en=True)
    elif ext=='.kxplot':
        if len(sizes)!=1:
            raise ValueError('A single Arctic project requires equal page sizes. Choose JSON, XLSX or one page.')
        w,h=next(iter(sizes))
        page_ids={p:i for i,p in enumerate(dict.fromkeys(t['page'] for t in models))}
        for item in models:
            item['page']=page_ids[item['page']]
            item['id']='table_'+str(uuid.uuid4())
        raw=encode(dict(documentId=str(uuid.uuid4()),version='5.3',text='',pageWidth=w,pageHeight=h,
                        pagePreset='CUSTOM',tables=models,images=[],graphs=[],formulas=[],sketches=[],code_blocks=[],
                        gridType='none',showRedMargins=False,problemLayout=None,
                        marginTop=0,marginRight=0,marginBottom=0,marginLeft=0))
    else:
        raw=encode(dict(sheets=models,pages=count))
    if not any(t['filled_cells'] for t in details):
        warnings.append('Detected empty grids. Fill the cells manually or enable --ocr-lang for a scanned page.')
    save(dest,dest.tool_path,raw)
    return dict(output=str(dest.tool_path),source_pages=count,tables=details,warnings=warnings)


# ESP3D is deliberately isolated from the command sender. The UI storage class
# performs its own list, proposal, name, size, expiry and post-write checks.
ESP_PLAN='arctic.esp-card/1'
ESP_MAX=4*1024*1024


def isolated_storage(folder):
    import esp_storage
    from prepared_jobs import PreparedJobs
    from print_session import PrintSession
    from serial_engine import SerialEngine
    # The desktop and other CLI jobs are excluded by their existing Windows
    # mutex. This short-lived session never connects or loads saved calibration.
    engine=SerialEngine()
    ctx=SimpleNamespace(AUTOSAVE_FILE=folder/'session.json',serial_engine=engine,
                        _connection_lock=asyncio.Lock(),prepared_jobs=PreparedJobs(folder/'jobs.json'))
    ctx.job_session=PrintSession(ctx)
    ctx._machine_busy=lambda: 'connected' if engine.is_connected else None
    return esp_storage.Storage(ctx)


async def download(host,name,size):
    """Fixed ESP3D 3.x /sd/ reader. No redirects, cookies, credentials or command endpoint."""
    import aiohttp
    import esp_storage as esp
    host,name=esp.address(host),esp.filename(name)
    if size=='-1' or esp._size(size)[0]>ESP_MAX:
        raise ValueError('Choose a listed .NC file up to 4 MiB.')
    timeout=aiohttp.ClientTimeout(total=25,sock_connect=3,sock_read=8)
    try:
        async with aiohttp.ClientSession(timeout=timeout,trust_env=False,cookie_jar=aiohttp.DummyCookieJar(),
                auto_decompress=False,connector=aiohttp.TCPConnector(force_close=True)) as session:
            async with session.request('GET',f'http://{host}/sd/{name}',allow_redirects=False,
                    headers={'Accept-Encoding':'identity','Cache-Control':'no-store'}) as response:
                if response.status in (401,403):
                    raise esp.Problem('auth',403)
                mime=response.headers.get('Content-Type','').partition(';')[0].strip().lower()
                if (response.status!=200 or response.headers.get('Content-Encoding','identity').lower()!='identity'
                        or mime in ('text/html','application/json','application/xml','text/xml')):
                    raise esp.Problem('card',502)
                claimed=response.headers.get('Content-Length')
                if claimed is not None and (not re.fullmatch('[0-9]{1,10}',claimed) or int(claimed)>ESP_MAX):
                    raise ValueError('The SD file exceeds 4 MiB or its size could not be verified.')
                raw=bytearray()
                async for chunk in response.content.iter_chunked(8192):
                    if len(raw)+len(chunk)>ESP_MAX:
                        raise ValueError('The SD file exceeds 4 MiB.')
                    raw.extend(chunk)
                if (not raw or claimed is not None and len(raw)!=int(claimed)
                        or raw.removeprefix(b'\xef\xbb\xbf').lstrip()[:1] in (b'<',b'{',b'[')
                        or re.search(rb'[\x00-\x08\x0b\x0c\x0e-\x1f]',raw)):
                    raise ValueError('ESP3D returned an incomplete or non-text file.')
                return bytes(raw)
    except (aiohttp.ClientError,OSError,asyncio.TimeoutError):
        raise esp.Problem('offline',502) from None


def sd_profile(args,cli):
    options=cli.file_json(cli.local(args.profile),1024*1024,unique=True)
    if (options.get('mode')!='grbl_z' or not {'xmin','xmax','ymin','ymax','up','down'}<=options.keys()
            or options.get('return_home')):
        raise ValueError('SD storage needs a grbl_z profile with explicit XY limits, up, down and no return_home.')
    profile=cli.profile_options(args)
    if any(key not in profile or profile[key]!=val for key,val in options.items()
           if key!='dry' or not args.travel_only):
        raise ValueError('Profile changed during review.')
    return profile


def sd_page(args,dest,path,profile,cli):
    from sheet_export import PdfWriter,ink_page,finish
    if path.suffix.lower()=='.kxplot':
        project=cli.file_json(path,64*1024*1024)
        for key in ('paperSkew','paper_skew','skew','gridWarp','heightMap','surfaceMap','surface_map'):
            if project.get(key):
                raise ValueError('Remove sheet-specific calibration before preparing a portable SD job.')
    cli.formats(args,profile)
    backend=cli.backend_for(args)
    warnings=[]
    parts=[]
    for part in cli.parts_for(path,args,backend,warnings):
        parts.append(part)
        if len(parts)>cli.MAX_PAGES:
            raise ValueError('Split this document before preparing an SD job.')
    chosen=list(cli.selected_pages(parts,args.pages))
    if len(chosen)!=1:
        raise ValueError('Select exactly one page with --pages N.')
    number,part,index=chosen[0]
    layer=part.render(index)
    metrics,program=cli.survey(layer,profile)
    if not program or not metrics['can_export_program']:
        raise ValueError('Select a nonempty page without missing glyphs, cropped marks or excess travel.')
    writer=PdfWriter()
    ink_page(writer,layer,dict(ink=True,background=False,paper=part.ruling,color=args.color,pen=args.pen))
    drawing=dict(width=layer['width'],height=layer['height'],strokes=layer['strokes'],page=number)
    return drawing,finish(writer),metrics,warnings


def sd_snapshot(storage,drawing,profile,name):
    import esp_storage as esp
    from device_profiles import program
    if (not isinstance(drawing,dict) or set(drawing)!={'width','height','strokes','page'}
            or type(drawing['page']) is not int or not 1<=drawing['page']<10000
            or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<v<=2000
                   for v in (drawing['width'],drawing['height']))):
        raise ValueError('Invalid SD page.')
    strokes=drawing['strokes']
    commands=program(strokes,profile)
    if any(not (0<=x<=drawing['width'] and 0<=y<=drawing['height']) for line in strokes for x,y in line):
        raise ValueError('SD geometry does not fit the selected page.')
    storage.backend.serial_engine.travel_limits=commands.limits
    settings=dict(machine=dict(pen_up_z=profile['up'],pen_down_z=profile['down']))
    # Match device_profiles.program: choose the zero, then swap axes and flip signs.
    width,height=drawing['width'],drawing['height']
    ox,oy=strokes[0][0] if profile.get('first_point') else (0.,0.)
    if profile.get('swap_xy'):
        width,height=height,width
        ox,oy=oy,ox
    stats=dict(print_width=width,print_height=height,
               print_origin_x=width-ox if profile.get('flip_x') else ox,
               print_origin_y=height-oy if profile.get('flip_y') else oy)
    key=storage.backend.prepared_jobs.remember(dict(current_page=drawing['page'],print_strokes=strokes,
                gcode_full=list(commands.commands),stats=stats),settings)
    if not key:
        raise esp.Problem('snapshot')
    # Reuse the same bounded server-owned snapshot and XYZ guard as the desktop.
    job=esp._build(storage.backend,key,name)
    return key,job


def sd_plan(args,dest,drawing,profile,job,card_sha,created,nonce):
    return dict(schema=ESP_PLAN,created=created,nonce=nonce,file=os.path.normcase(str(dest.tool_path.resolve())),
                host=args.esp_host,name=args.esp_name,drawing=drawing,profile=profile,
                program_sha256=sha(job.payload),size=len(job.payload),card_sha256=card_sha)


def sd_check_time(plan):
    import esp_storage as esp
    if type(plan.get('created')) is not int or not 0<=time.time()-plan['created']<esp.TTL:
        raise esp.Problem('expired')


async def card_operation(args,dest,inputs,cli):
    import esp_storage as esp
    host=esp.address(args.esp_host)
    mode=args.utility
    with tempfile.TemporaryDirectory(prefix='.arctic-sd-') as tmp:
        storage=isolated_storage(Path(tmp))
        async def view():
            return await storage.run('list',dict(host=host,idle=args.card_idle))
        if mode=='esp_list':
            return dict(host=host,card=(await view())['card'])
        if mode=='esp_get':
            name=esp.filename(args.esp_get)
            first=(await view())['card']
            entry=next((it for it in first['files'] if it['name']==name and it['size']!='-1'),None)
            if not entry:
                raise ValueError('Choose an exact .NC filename from the root card listing.')
            data=await download(host,name,entry['size'])
            if first!=(await view())['card'] or not storage.view[3].verify(name,len(data)):
                raise esp.Problem('changed')
            save(dest,dest.tool_path,data)
            return dict(host=host,name=name,size=len(data),sha256=sha(data),output=str(dest.tool_path))
        profile=sd_profile(args,cli)
        name=esp.filename(args.esp_name)
        if mode=='esp_prepare':
            drawing,pdf,metrics,warnings=sd_page(args,dest,inputs[0],profile,cli)
            created=int(time.time())
            nonce=secrets.token_hex(16)
        else:
            raw=cli.read_bytes(dest.tool_path,ESP_MAX)
            if not hmac.compare_digest(sha(raw),args.confirm_upload.lower()):
                raise ValueError('The ESP3D plan SHA-256 does not match.')
            plan=json.loads(raw)
            if (not isinstance(plan,dict) or plan.get('schema')!=ESP_PLAN
                    or not re.fullmatch(r'[0-9a-f]{32}',str(plan.get('nonce','')))
                    or not re.fullmatch(r'[0-9a-f]{64}',str(plan.get('card_sha256','')))):
                raise ValueError('Invalid ESP3D plan.')
            sd_check_time(plan)
            drawing,created,nonce=plan.get('drawing'),plan['created'],plan['nonce']
        key,job=sd_snapshot(storage,drawing,profile,name)
        if mode=='esp_put':
            actual=sd_plan(args,dest,drawing,profile,job,plan['card_sha256'],created,nonce)
            if encode(actual)!=raw:
                raise ValueError('Plan, name, profile, geometry, target or commands changed. Prepare a new plan.')
        listing=await view()
        card_sha=sha(encode(listing['card']))
        if mode=='esp_put' and card_sha!=plan['card_sha256']:
            raise esp.Problem('changed')
        proposal=await storage.run('prepare',dict(host=host,view=listing['view'],name=name,compile_id=key))
        if mode=='esp_prepare':
            plan=sd_plan(args,dest,drawing,profile,job,card_sha,created,nonce)
            raw=encode(plan)
            if len(raw)>ESP_MAX:
                raise esp.Problem('snapshot')
            sd_check_time(plan)
            preview=dest.claim(inputs[0].stem+'-sd-preview','.pdf')
            save(dest,preview,pdf)
            save(dest,dest.tool_path,raw)
            return dict(path=str(dest.tool_path),preview=str(preview),host=host,name=name,page=drawing['page'],
                        sha256=sha(raw),program_sha256=plan['program_sha256'],expires_unix=created+esp.TTL,
                        metrics=metrics,profile=profile,size=proposal['size'],warnings=warnings)
        sd_check_time(plan)
        if cli.read_bytes(dest.tool_path,ESP_MAX)!=raw:
            raise ValueError('SD plan changed during preflight.')
        if dest.report:
            dest.start_report(dict(success=False,operation=mode,host=host,name=name,phase='upload-unconfirmed'))
        with dest.attempt.open('x',encoding='utf-8') as file:
            file.write(sha(raw)+'\n')
            file.flush()
            os.fsync(file.fileno())
        sd_check_time(plan)
        try:
            # One request at most. A cancelled or timed-out transfer stays consumed.
            uploaded=await asyncio.wait_for(storage.run('upload',dict(host=host,name=name,token=proposal['token'],
                                            confirmed=True,idle=args.card_idle)),timeout=created+esp.TTL-time.time())
        except (asyncio.TimeoutError,asyncio.CancelledError):
            raise esp.Problem('uncertain') from None
        return dict(host=host,name=name,size=uploaded['size'],sha256=sha(raw),program_sha256=plan['program_sha256'],
                    verified='directory-name-and-size',started_print=False)


# The two workshops and CLI share numbered forms and a private SVG namespace.
# Metadata is allow-listed data, never a path, URL to fetch or executable text.
NS='urn:pero-arctic:handwriting:1'
SVG='http://www.w3.org/2000/svg'
SCALE=64
MAX_CHARS=1024
MAX_VECTOR_CHARS=4096
MAX_FORMS=512
MAX_POINTS=500_000
FLAGS=('connections_enabled','connections_disabled','_inheritsFirst')


def visible(ch):
    return isinstance(ch,str) and len(ch)==1 and not ch.isspace() and unicodedata.category(ch) not in ('Cc','Cf','Cs','Cn')


def alphabet_map():
    """Read only the data literals in the shipped local alphabet catalogue, never execute JS."""
    import csv
    import app
    table={'digits':string.digits,'punct':string.punctuation,
           'math':'°±×÷≠≈≤≥∞Σ∑∫√∂∇∆ΔπθφµΩαβγλρσηω'}
    constants=dict(latin=string.ascii_lowercase,russian='абвгдеёжзийклмнопрстуфхцчшщъыьэюя')
    data=(Path(app.STATIC_DIR)/'js'/'alphabets.js').read_text(encoding='utf-8-sig')
    block=data.partition('const data = [')[2].partition('];')[0]
    for row in re.sub(r",\s*\n\s*'",", '",block).splitlines():
        row=row.strip().removesuffix(',')
        if not (row.startswith("['") and row.endswith(']')):
            continue
        row=re.sub(r", (latin|russian)(?: \+ '([^']*)')?,",lambda m:", '"+constants[m[1]]+(m[2] or '')+"',",row)
        cells=next(csv.reader([row[1:-1]],quotechar="'",skipinitialspace=True))
        if not 4<=len(cells)<=6 or not re.fullmatch('[a-z]{2,3}',cells[0]):
            continue
        code,_,lower,_=cells[:4]
        if len(cells)>4:
            lower+=cells[4]
        specials={'ß':'ẞ',**({'i':'İ','ı':'I'} if code in ('tr','az') else {})}
        upper=''.join(v for c in lower if len(v:=specials.get(c,c.upper()))==1)
        table[code]=''.join(dict.fromkeys(upper+lower+(cells[5] if len(cells)>5 else '')))
    return table


def selection(args,outline):
    given=args.characters
    options=args.alphabet
    if options is None and given is None and outline:
        options='en,ru,digits,punct'
    if options is not None:
        catalog=alphabet_map()
        keys=[name.strip().lower() for name in options.split(',')]
        if len(keys)>80 or any(name not in catalog for name in keys):
            raise ValueError('Choose comma-separated alphabets from '+', '.join(catalog))
        given=''.join(catalog[name] for name in keys)
    if given is None:
        return None
    requested=''.join(dict.fromkeys(c for c in given if visible(c)))
    limit=MAX_CHARS if outline else MAX_VECTOR_CHARS
    if not 1<=len(requested)<=limit:
        raise ValueError(f'Select 1 to {limit} visible Unicode characters.')
    return requested


def coord(value):
    if type(value) not in (int,float) or not math.isfinite(value) or abs(value)>160:
        raise ValueError('Invalid handwriting coordinate.')
    return value


def pair(point):
    if not isinstance(point,(list,tuple)) or len(point)!=2:
        raise ValueError('Each handwriting point must have two coordinates.')
    return [coord(v) for v in point]


def clean_glyph(data):
    lines=data['strokes']
    if (not isinstance(lines,list) or any(not isinstance(line,list) for line in lines)
            or sum(max(2,len(line)) for line in lines)>12000):
        raise ValueError('A handwriting variant can have at most 12,000 points.')
    width=coord(data.get('width',12))
    if width<=0:
        raise ValueError('Glyph width must be positive.')
    g=dict(width=width,strokes=[[pair(p) for p in line] for line in lines if line])
    for key in FLAGS:
        if type(data.get(key)) is bool:
            g[key]=data[key]
    if data.get('_editorLeft') is not None:
        g['_editorLeft']=coord(data['_editorLeft'])
    for side in ('in','out'):
        point=data.get(side+'_point')
        join=data.get('join_'+side)
        if point is not None:
            g[side+'_point']=pair(point)
        if isinstance(join,dict):
            if join.get('point') is not None:
                g['join_'+side]={k:pair(join[k]) for k in ('point','handle') if join.get(k) is not None}
        elif join is not None:
            g['join_'+side]=pair(join)
    return g


class Handwriting:
    def __init__(self,requested):
        self.requested=requested
        self.mapping={}
        self.chars=set()
        self.cap=20
        self.default_width=12
        self.descender=-10
        self.cursive=False
        self.points=self.extra=0
        self.name=''
        self.custom=[]
        self.groups=[]
        self.credits=[]

    def wants(self,ch):
        return visible(ch) and (self.requested is None or ch in self.requested)

    def put(self,ch,slot,data):
        if not self.wants(ch) or not isinstance(data,dict) or not data.get('strokes') or data.get('_inheritsFirst') is True:
            return
        if type(slot) is not int or not 1<=slot<=MAX_FORMS or (ch,slot) in self.mapping:
            self.extra+=1
            return
        from font_interchange import copy_hints
        glyph=clean_glyph(data)
        if not glyph['strokes']:
            return
        self.points+=sum(max(2,len(line)) for line in glyph['strokes'])
        self.chars.add(ch)
        if len(self.chars)>MAX_VECTOR_CHARS or self.points>MAX_POINTS:
            raise ValueError('Choose a smaller alphabet. A vector font can contain 4096 characters and 500,000 points.')
        self.mapping[ch,slot]=copy_hints(data,glyph,slot==1)

    def set_credits(self, records):
        from font_interchange import credit
        if not isinstance(records,list) or len(records)>16:
            raise ValueError('Expected up to 16 license records.')
        for item in records:
            if not isinstance(item,dict):
                raise ValueError('Expected an SVG license record.')
            clean=credit(item)
            if any(clean.get(k) for k in ('license','license_text','copyright')) and clean not in self.credits:
                self.credits.append(clean)
        if len(encode(self.credits))>1024*1024:
            raise ValueError('License metadata exceeds 1 MiB.')

    def native(self,font):
        from font_interchange import ordered
        self.cap=coord(font.get('cap_height',20))
        self.descender=coord(font.get('descender',-10))
        self.default_width=coord(font.get('default_width',12))
        self.cursive=font.get('cursive_enabled') is True
        self.name=font.get('name','')
        self.set_credits([font,*(font.get('additional_licenses') or [])])
        table=font['glyphs']
        chars=dict.fromkeys(k[0] for k in table if isinstance(k,str) and k and
                            (len(k)==1 or k[1:] in ('_v2','_v3')))
        for ch in chars:
            if self.wants(ch):
                for i,item in ordered(table,ch):
                    self.put(ch,i,item)
        self.custom=[c for c in font.get('custom_symbols',[]) if visible(c) and c in self.chars]
        for group in font.get('custom_symbol_groups',[]):
            if isinstance(group,dict) and isinstance(group.get('name'),str):
                symbols=[c for c in group.get('symbols',[]) if visible(c) and c in self.chars]
                if symbols:
                    self.groups.append(dict(name=group['name'][:120],symbols=symbols))

    def json(self):
        def blank():
            return dict(width=self.default_width,strokes=[])
        end={}
        for ch,i in self.mapping:
            end[ch]=max(i,end.get(ch,0))
        if sum(end.values())>MAX_POINTS:
            raise ValueError('Too many empty positions in the SVG variant table.')
        glyphs={ch+('_v'+str(i) if i>1 else ''):dict(g) for (ch,i),g in self.mapping.items() if i<=3}
        for (ch,i),g in self.mapping.items():
            if i<=3:
                continue
            for key in (ch,ch+'_v2',ch+'_v3'):
                glyphs.setdefault(key,blank())
            inline=glyphs[ch].setdefault('variants',[])
            while len(inline)<i-3:
                inline.append(blank())
            inline[i-4]=g
        result=dict(id='converted_'+sha(encode(glyphs))[:16],name=self.name,is_user=True,cap_height=self.cap,
                    default_width=self.default_width,descender=self.descender,cursive_enabled=self.cursive,
                    glyphs=glyphs,custom_symbols=self.custom,custom_symbol_groups=self.groups)
        if self.credits:
            result.update(self.credits[0])
            if len(self.credits)>1:
                result['additional_licenses']=self.credits[1:]
        return result


def safe_svg(data,hand):
    from drawing_reader import Paths
    from fontTools.svgLib.path import parse_path
    if len(data)>8*1024*1024 or b'\0' in data or re.search(br'<!ENTITY|<!DOCTYPE[^>]*\[|<\?xml-stylesheet',data,re.I):
        raise ValueError('Unsupported SVG declaration or oversized SVG.')
    root=ET.fromstring(re.sub(r'<!DOCTYPE[^>]*>','',data.decode('utf-8-sig'),flags=re.I))
    for node in root.iter():
        if (node.tag.split('}')[-1] in ('script','foreignObject','image','use')
                or any(k.lower().split('}')[-1].startswith('on') or k.split('}')[-1]=='href' for k in node.attrib)):
            raise ValueError('Use a standalone static SVG font.')
    fonts=root.findall('.//{*}font')
    if len(fonts)!=1:
        raise ValueError('Select a single-line SVG font containing one font element.')
    font=fonts[0]
    face=font.find('{*}font-face')
    precise=font.get('{'+NS+'}format')=='1'
    if precise:
        credits=root.findall('.//{'+NS+'}credits')
        if len(credits)>1:
            raise ValueError('Multiple SVG license blocks.')
        if credits:
            value=credits[0].text or ''
            if len(value)>1024*1024 or len(credits[0]):
                raise ValueError('Invalid SVG license block.')
            hand.set_credits(json.loads(value))
    def number(node,key,default):
        val=float(node.get(key,default)) if node is not None else float(default)
        if not math.isfinite(val):
            raise ValueError('Non-finite SVG metric.')
        return val
    cap=number(face,'cap-height',number(face,'ascent',number(face,'units-per-em',1000)*.75))
    if not 1<=cap<=1e7:
        raise ValueError('Invalid SVG cap height.')
    factor=1/SCALE if precise else 20/cap
    hand.cap=coord(cap*factor)
    hand.descender=-abs(coord(number(face,'descent',cap/2)*factor))
    advance=number(font,'horiz-adv-x',cap*.7)
    hand.default_width=coord(advance*factor)
    hand.cursive=font.get('{'+NS+'}cursive')=='1'
    hand.name=face.get('font-family','') if face is not None else ''

    class Budget:
        def __init__(self):
            self.n=0
        def tick(self,n=1):
            self.n+=n
            if self.n>12000:
                raise ValueError('Oversized SVG glyph.')

    next_slot={}
    for node in font.findall('.//{*}glyph'):
        ch=node.get('unicode')
        path=node.get('d','').strip()
        if not hand.wants(ch) or not path:
            continue
        if len(path)>160000 or re.search(r'[^MmZzLlHhVvCcSsQqTtAa0-9eE+,\s.-]',path):
            raise ValueError('Unsupported SVG glyph path.')
        def field(name):
            return node.get('{'+NS+'}'+name)
        if precise:
            slot=int(field('variant') or '1')
        else:
            slot=next_slot.get(ch,1)
            next_slot[ch]=slot+1
        if not 1<=slot<=MAX_FORMS or (ch,slot) in hand.mapping:
            hand.extra+=1
            continue
        pen=Paths(Budget(),(factor,0.,0.,factor,0.,0.))
        try:
            parse_path(path,pen)
        except (IndexError,TypeError,ArithmeticError,AssertionError,ValueError) as exc:
            raise ValueError('Malformed SVG glyph path.') from exc
        record=dict(width=number(node,'horiz-adv-x',advance)*factor,strokes=pen.lines)
        if not precise:
            record['connections_enabled']=False
        else:
            if field('hints') is not None:
                from font_interchange import copy_hints
                hints=field('hints')
                if len(hints)>2048:
                    raise ValueError('Oversized SVG placement hints.')
                hints=json.loads(hints)
                if not isinstance(hints,dict):
                    raise ValueError('Invalid SVG placement hints.')
                copy_hints(hints,record,slot==1)
            for name in FLAGS:
                if field(name) in ('0','1'):
                    record[name]=field(name)=='1'
            if field('left') is not None:
                record['_editorLeft']=float(field('left'))*factor
            for side in ('in','out'):
                def coords(name):
                    return pair([float(v)*factor for v in field(name).split()])
                if field(side+'-point'):
                    record[side+'_point']=coords(side+'-point')
                join='join-'+side
                if field(join):
                    record['join_'+side]=coords(join)
                elif field(join+'-point'):
                    record['join_'+side]={key:coords(join+'-'+key) for key in ('point','handle') if field(join+'-'+key)}
            for index in (field('dots') or '').split():
                if not re.fullmatch('[0-9]{1,5}',index) or int(index)>=len(pen.lines):
                    raise ValueError('Unknown SVG dot.')
                line=pen.lines[int(index)]
                if len(line)!=2 or line[0]!=line[1]:
                    raise ValueError('Invalid SVG dot.')
                line.pop()
        hand.put(ch,slot,record)



def svg_export(hand):
    """Portable SVG 1.1 font plus a script-free specimen for modern browsers."""
    from font_interchange import copy_hints
    def value(n):
        exact=coord(n)*SCALE
        return str(int(exact)) if int(exact)==exact else repr(exact)
    def xy(p):
        return ' '.join(value(n) for n in p)
    height=76+110*min(3,math.ceil(len(hand.mapping)/8))
    root=ET.Element('svg',{'xmlns':SVG,'xmlns:arctic':NS,'version':'1.1','width':'816',
                           'height':str(height),'viewBox':f'0 0 816 {height}'})
    ET.SubElement(root,'title').text='Arctic · '+hand.name
    if hand.credits:
        credits=ET.SubElement(ET.SubElement(root,'metadata'),'arctic:credits')
        credits.text=encode(hand.credits).decode('utf-8')
    font=ET.SubElement(ET.SubElement(root,'defs'),'font',{'id':'Arctic','arctic:format':'1',
           'horiz-adv-x':value(hand.default_width),'arctic:cursive':str(int(hand.cursive)),
           'fill':'none','stroke':'currentColor','stroke-width':'24','stroke-linecap':'round','stroke-linejoin':'round'})
    ET.SubElement(font,'font-face',{'font-family':hand.name,'units-per-em':str(round((hand.cap+abs(hand.descender))*SCALE)),
                  'ascent':value(hand.cap),'descent':value(abs(hand.descender)),
                  'cap-height':value(hand.cap),'x-height':value(hand.cap/2)})
    ET.SubElement(font,'missing-glyph',{'horiz-adv-x':value(hand.default_width)})
    ET.SubElement(font,'glyph',{'unicode':' ','glyph-name':'space','horiz-adv-x':value(hand.default_width*.66)})
    ET.SubElement(root,'rect',{'width':'100%','height':'100%','fill':'#f3f6fa'})
    ET.SubElement(root,'text',{'x':'22','y':'41','font-family':'sans-serif','font-size':'22',
        'fill':'#163a63'}).text='Arctic · '+hand.name[:35]
    ET.SubElement(root,'text',{'x':'791','y':'39','text-anchor':'end','font-family':'sans-serif',
        'font-size':'15','fill':'#3c5a79'}).text=f'{len(hand.chars)} characters · {len(hand.mapping)} variants'
    for i,((ch,slot),g) in enumerate(sorted(hand.mapping.items(),key=lambda pair:(ord(pair[0][0]),pair[0][1]))):
        name=('uni' if ord(ch)<65536 else 'u')+format(ord(ch),'04X')+('' if slot==1 else '.alt'+str(slot))
        attrs={'unicode':ch,'glyph-name':name,'arctic:variant':str(slot),'horiz-adv-x':value(g['width'])}
        hints=copy_hints(g,{},slot==1)
        if hints:
            attrs['arctic:hints']=encode(hints).decode('utf-8')
        paths=[]
        dots=[]
        for index,line in enumerate(g['strokes']):
            d='M'+'L'.join(xy(p) for p in line)
            if len(line)==1:
                dots.append(str(index))
                d+='l0 0'
            paths.append(d)
        attrs['d']=''.join(paths)
        if len(attrs['d'])>160000:
            raise ValueError('This glyph exceeds the workshop SVG limit.')
        if dots:
            attrs['arctic:dots']=' '.join(dots)
        for flag in FLAGS:
            if flag in g:
                attrs['arctic:'+flag]=str(int(g[flag]))
        if '_editorLeft' in g:
            attrs['arctic:left']=value(g['_editorLeft'])
        for side in ('in','out'):
            if side+'_point' in g:
                attrs['arctic:'+side+'-point']=xy(g[side+'_point'])
            join=g.get('join_'+side)
            if isinstance(join,dict):
                for key,p in join.items():
                    attrs['arctic:join-'+side+'-'+key]=xy(p)
            elif join is not None:
                attrs['arctic:join-'+side]=xy(join)
        ET.SubElement(font,'glyph',attrs)
        if i<24:
            xs,ys=zip(*(p for line in g['strokes'] for p in line))
            left,right=min(0,min(xs)),max(g['width'],max(xs))
            top,bottom=max(hand.cap,max(ys)),min(-.2*hand.cap,min(ys))
            radius=min(70/(right-left),62/(top-bottom))
            dx,dy=45-(left+right)*radius/2,60+(top+bottom)*radius/2
            group=ET.SubElement(root,'g',{'transform':f'translate({19+i%8*98} {63+i//8*110})'})
            ET.SubElement(group,'rect',dict(width='91',height='100',rx='8',fill='#ffffff',stroke='#d7e1eb'))
            ET.SubElement(group,'text',{'x':'9','y':'19','font-size':'13','font-family':'sans-serif',
                'fill':'#3c5a79'}).text=ch+' · '+str(slot)
            ET.SubElement(group,'path',dict(d=f'M7 {dy:.4f}h77',stroke='#aad0be',fill='none'))
            scale=radius/SCALE
            ET.SubElement(group,'path',{'d':attrs['d'],'fill':'none','stroke':'#194d93','stroke-width':'1.75',
                'stroke-linecap':'round','stroke-linejoin':'round','vector-effect':'non-scaling-stroke',
                'transform':f'translate({dx:.5f} {dy:.5f}) scale({scale:.9f} {-scale:.9f})'})
    raw=ET.tostring(root,encoding='utf-8',xml_declaration=True)
    if len(raw)>8*1024*1024:
        raise ValueError('SVG output exceeds 8 MiB. Choose a smaller alphabet.')
    return raw


def font_data(raw):
    """Bounded SFNT/WOFF1 reader. Decompress each table with a strict length cap."""
    import struct
    import zlib
    from fontTools.ttLib.sfnt import SFNTWriter
    woff=raw[:4]==b'wOFF'
    offset,stride=(44,20) if woff else (12,16)
    flavor=raw[4:8] if woff else raw[:4]
    if len(raw)<offset or flavor not in (b'\0\x01\0\0',b'true',b'OTTO'):
        raise ValueError('Use a TTF, OTF or WOFF 1 file.')
    count=struct.unpack_from('>H',raw,12 if woff else 4)[0]
    if not 1<=count<=256 or len(raw)<offset+count*stride:
        raise ValueError('Invalid font directory.')
    tables={}
    used=0
    for i in range(count):
        entry=offset+i*stride
        tag=raw[entry:entry+4]
        if woff:
            start,packed,length=struct.unpack_from('>III',raw,entry+4)
        else:
            start,length=struct.unpack_from('>II',raw,entry+8)
            packed=length
        used+=length
        if (tag in tables or start<offset+count*stride or packed>length or start+packed>len(raw)
                or used>48*1024*1024 or not re.fullmatch(rb'[ -~]{4}',tag)):
            raise ValueError('Damaged or oversized font table.')
        data=raw[start:start+packed]
        if packed<length:
            decoder=zlib.decompressobj()
            data=decoder.decompress(data,length+1)
            if len(data)!=length or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
                raise ValueError('Invalid WOFF compressed table.')
        tables[tag]=data
    cmap=tables.get(b'cmap',b'')
    if not 4<=len(cmap)<=8*1024*1024:
        raise ValueError('Missing or oversized font character map.')
    if woff:
        stream=io.BytesIO()
        writer=SFNTWriter(stream,len(tables),sfntVersion=flavor)
        for tag,value in tables.items():
            writer[tag.decode('ascii')]=value
        writer.close()
        raw=stream.getvalue()
    return raw,cmap


def coverage(cmap):
    """Query the Unicode cmap for selected characters without expanding ranges."""
    import struct
    def u16(i):
        return struct.unpack_from('>H',cmap,i)[0]
    def u32(i):
        return struct.unpack_from('>I',cmap,i)[0]
    groups=[]
    if u16(2)>128:
        raise ValueError('Too many font character maps.')
    for i in range(u16(2)):
        p=4+i*8
        if u16(p)!=0 and not (u16(p)==3 and u16(p+2) in (1,10)):
            continue
        addr=u32(p+4)
        kind=u16(addr)
        if kind in (0,4,6,12,13):
            groups.append((kind,addr))
    if not groups:
        raise ValueError('No supported Unicode character map in the selected font.')

    def present(n,kind,addr):
        if kind==0:
            return n<256 and cmap[addr+6+n]!=0
        if kind==6:
            i=n-u16(addr+6)
            return 0<=i<u16(addr+8) and u16(addr+10+i*2)!=0
        if kind==4:
            if n>=65535:
                return False
            count=u16(addr+6)//2
            ends=addr+14
            starts=ends+count*2+2
            deltas=starts+count*2
            ranges=deltas+count*2
            lo,hi=0,count
            while lo<hi:
                mid=(lo+hi)//2
                if u16(ends+2*mid)<n:
                    lo=mid+1
                else:
                    hi=mid
            if lo>=count or n<u16(starts+2*lo):
                return False
            where=ranges+2*lo
            offset=u16(where)
            delta=u16(deltas+2*lo)
            if not offset:
                return ((n+delta)&65535)!=0
            glyph=u16(where+offset+2*(n-u16(starts+2*lo)))
            return glyph!=0 and (glyph+delta)&65535!=0
        lo,hi=0,u32(addr+12)-1
        if addr+16+(hi+1)*12>len(cmap):
            raise ValueError('Damaged Unicode groups.')
        while lo<=hi:
            mid=(lo+hi)//2
            p=addr+16+mid*12
            a,b=u32(p),u32(p+4)
            if n<a:
                hi=mid-1
            elif n>b:
                lo=mid+1
            else:
                return u32(p+8)+(n-a if kind==12 else 0)>0
        return False

    return lambda c:any(present(ord(c),kind,addr) for kind,addr in groups)



def outline_import(raw,hand):
    """Rasterise one selected glyph at a time, then trace its centreline locally."""
    import cv2
    import numpy as np
    from PIL import Image,ImageDraw,ImageFont
    from line_art import _centerline_paths,_refine
    data,cmap=font_data(raw)
    present=coverage(cmap)
    font=ImageFont.truetype(io.BytesIO(data),144,layout_engine=ImageFont.Layout.BASIC)
    hand.name=font.getname()[0]
    def trace(ch):
        if not present(ch):
            return None
        left,top,right,bottom=font.getbbox(ch,anchor='ls')
        w,h=right-left+8,bottom-top+8
        if not 8<w<=1024 or not 8<h<=1024 or w*h>360000:
            return None
        mask=Image.new('L',(w,h),0)
        ImageDraw.Draw(mask).text((4-left,4-top),ch,fill=255,font=font,anchor='ls')
        paths,junctions,dots=_centerline_paths(np.asarray(mask)>95)
        strokes=[]
        def point(x,y):
            return (float(x)+left-3.5,3.5-float(y)-top)
        for path in paths:
            curve=_refine(path,junctions)
            split=[0,*(idx for idx,p in enumerate(path[1:-1],1) if p in junctions),len(path)-1]
            line=[]
            for a,b in zip(split,split[1:]):
                part=cv2.approxPolyDP(curve[a:b+1],.72,False).reshape(-1,2)
                line.extend(point(x,y) for x,y in part[1 if line else 0:])
            if line:
                strokes.append(line)
        strokes.extend([[point(x,y)] for x,y in dots])
        return (strokes,float(font.getlength(ch))) if strokes else None

    # Measure after thinning. The printed baseline should touch the bottoms
    # of capital stems, not the bottom of their thick source outlines.
    cap,base=102.,0.
    for ch in 'HНEПA':
        ref=trace(ch)
        if ref:
            coords=[y for stroke in ref[0] for _,y in stroke]
            if max(coords)-min(coords)>12:
                cap,base=max(coords),min(coords)
                break
    scale=20./(cap-base)
    for ch in hand.requested:
        glyph=trace(ch)
        if not glyph:
            continue
        lines,width=glyph
        strokes=[[[round(x*scale,3),round((y-base)*scale,3)] for x,y in path] for path in lines]
        hand.put(ch,1,dict(width=round(max(.25,width*scale),3),strokes=strokes,connections_enabled=False))


def convert(args,dest,inputs,cli):
    ext=inputs[0].suffix.lower() if inputs else '.json'
    outline=ext in ('.ttf','.otf','.woff')
    hand=Handwriting(selection(args,outline))
    if args.font:
        backend=cli.backend_for(args)
        hand.native(backend.font_engine.fonts[backend.override_font])
    elif ext in ('.json','.plotfont'):
        from font_engine import FontEngine
        hand.native(FontEngine.normalize_font(cli.file_json(inputs[0],16*1024*1024)))
    elif ext=='.svg':
        safe_svg(cli.read_bytes(inputs[0],8*1024*1024),hand)
    elif outline:
        import struct
        import zlib
        try:
            outline_import(cli.read_bytes(inputs[0],16*1024*1024),hand)
        except (IndexError,OverflowError,struct.error,zlib.error,OSError) as exc:
            raise ValueError('Could not decode this local font. Use a valid TTF, OTF or WOFF 1 file.') from exc
    else:
        raise ValueError('Choose an Arctic JSON, .plotfont, SVG font, TTF, OTF or WOFF 1.')
    if not hand.mapping or hand.cap<=0 or hand.default_width<=0:
        raise ValueError('No usable glyphs were found. Check the source, alphabet and font metrics.')
    hand.name=args.font_name if args.font_name is not None else (hand.name or 'Arctic')
    if (not isinstance(hand.name,str) or not 1<=len(hand.name.strip())<=100
            or any(unicodedata.category(c) in ('Cc','Cf','Cs','Cn') for c in hand.name)):
        raise ValueError('Choose a handwriting name of up to 100 printable characters.')
    hand.name=hand.name.strip()
    raw=svg_export(hand) if dest.tool_path.suffix.lower()=='.svg' else encode(hand.json())
    if len(raw)>16*1024*1024:
        raise ValueError('Select a smaller alphabet. The handwriting exceeds 16 MiB.')
    save(dest,dest.tool_path,raw)
    missing=[ch for ch in hand.requested or '' if ch not in hand.chars]
    return dict(output=str(dest.tool_path),name=hand.name,characters=len(hand.chars),variants=len(hand.mapping),
                points=hand.points,missing=missing,extra_variants=hand.extra,centerline_conversion=outline)
