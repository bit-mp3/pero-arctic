"""Offline Arctic renderer for the standalone Python and packaged desktop entry points.

Rendering and motion planning always stay offline. Device delivery, ESP3D card
access and the loopback simulator each require a separate explicit invocation.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import copy
from dataclasses import dataclass
import io
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace
import zipfile


TEXT = {'txt','md','markdown'}
TABLE = {'csv','tsv','xlsx','ods'}
VECTOR = {'svg','dxf','pdf','gcode','nc','ngc','tap'}
PHOTO = {'png','jpg','jpeg','webp','bmp','tif','tiff'}
SUPPORTED = TEXT | TABLE | VECTOR | PHOTO | {'docx','kxplot'}
PROFILES = ('grbl_z','grbl_servo','grbl_valve','marlin_z','marlin_servo','ebb','marlin_e')
PHOTO_STYLES = ('auto','portrait','tone','lines','wave','drawing','details')
PAPERS = {'a3':(297.,420.),'a4':(210.,297.),'a5':(148.,210.),'letter':(215.9,279.4)}
MAX_PAGES = 250
MAX_INPUTS = 100
MAX_TOTAL_POINTS = 6_000_000


class Arguments(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def parser():
    p=Arguments(prog='Arctic --studio-cli',add_help=False,allow_abbrev=False,
                description='Render local documents offline. Delivery and ESP3D card operations require explicit flags.',
                epilog='Example: Arctic --studio-cli notes.md drawing.svg --format pdf,gcode '
                       '--pages 1 --out output --report result.json')
    p.add_argument('inputs',nargs='*',metavar='FILE',help='Files, local directories or filename patterns')
    p.add_argument('-h','--help',action='store_true',help='Show this help, optionally via --report')
    p.add_argument('--list-fonts',action='store_true')
    p.add_argument('--list-profiles',action='store_true')
    p.add_argument('-o','--out',default='arctic-output',metavar='DIR')
    p.add_argument('-f','--format','--to',action='append',metavar='pdf,gcode',
                   help='Output formats. PDF by default. EBB requires --format ebb.')
    p.add_argument('--report',metavar='FILE.json',help='Write a JSON report. Use - for stdout.')
    p.add_argument('--analyze','--analyse',action='store_true',help='Compute metrics without exporting pages')
    p.add_argument('--overwrite',action='store_true',help='Allow replacing output files, never inputs')
    p.add_argument('--pages','--page',default='all',metavar='1,3-5',help='One-based output pages')
    p.add_argument('--sheets',default='all',metavar='1,3',help='One-based source worksheets')
    p.add_argument('--word-layout',choices=('flow','separate'),default='flow',
                   help='Place DOCX objects in document order or on separate sheets')
    p.add_argument('--layers',metavar='NAME,NAME',help='Include these DXF or SVG layers')
    p.add_argument('--no-labels',action='store_true',help='Read vector outlines without text labels')
    p.add_argument('--gcode-mode',choices=('auto','arctic','z','standard'),default='auto',
                   help='Input only. Read an Arctic header, force Arctic, set Z contact levels, or use standard G-code')
    p.add_argument('--gcode-z-up',type=float,metavar='MM',help='Signed pen lift in the input file, in mm')
    p.add_argument('--gcode-z-down',type=float,metavar='MM',help='Signed pen contact in the input file, in mm')
    p.add_argument('--gcode-y',choices=('auto','up','down'),default='auto',
                   help='Direction of positive Y in the input file')
    p.add_argument('--font',metavar='ID|JSON',help='Bundled handwriting ID, name or local JSON file')
    p.add_argument('--size',type=float,metavar='MM',help='Capital height for text')
    p.add_argument('--line-spacing',type=float,metavar='MM')
    p.add_argument('--md-handwritten',action='store_true',
                   help='Markdown only. Underline **text** and add a wavy underline to *text*.')
    p.add_argument('--md-quote-line',action='store_true',
                   help='Markdown only. Draw one continuous margin rule per wrapped quote and column.')
    p.add_argument('--md-asset',action='append',default=[],metavar='FILE',
                   help='Allow a specific local Markdown attachment by basename. Repeat to add another file.')
    p.add_argument('--paper',metavar='A4|WIDTHxHEIGHT',help='A3, A4, A5, Letter or width x height in mm')
    p.add_argument('--margin',type=float,metavar='MM')
    p.add_argument('--fit',action='store_true',help='Fit vector pages to the selected paper with margins')
    p.add_argument('--background',choices=('none','lined','squared','double','project'),default='none',
                   help='PDF ruling or saved project ruling. Never changes machine paths.')
    p.add_argument('--grid-step',type=float,metavar='MM')
    p.add_argument('--pen',type=float,default=.32,metavar='MM',help='PDF ink width')
    p.add_argument('--color',default='#143f92',metavar='#RRGGBB',help='PDF ink color')
    p.add_argument('--photo-style',choices=PHOTO_STYLES,default='auto')
    p.add_argument('--quality',choices=('draft','balanced','fine'),default='balanced')
    p.add_argument('--profile',default='grbl_z',metavar='MODE|JSON')
    p.add_argument('--e-pen-raised',action='store_true',
                   help='File only. Confirm a raised pen on a dedicated Marlin E lift, never an extruder.')
    p.add_argument('--feed',type=int,metavar='MM_PER_MIN')
    p.add_argument('--travel',type=int,metavar='MM_PER_MIN')
    p.add_argument('--wait',type=int,metavar='MS')
    p.add_argument('--servo-up',type=int,metavar='VALUE')
    p.add_argument('--servo-down',type=int,metavar='VALUE')
    p.add_argument('--steps-x',type=float,metavar='STEPS_PER_MM')
    p.add_argument('--steps-y',type=float,metavar='STEPS_PER_MM')
    p.add_argument('--travel-only',action='store_true',help='Generate an explicit pen-up test program')
    from fake_grbl import add_arguments
    add_arguments(p)
    from studio_send import add_arguments as delivery_arguments
    delivery_arguments(p)
    from studio_tools import add_arguments as tool_arguments
    tool_arguments(p)
    from studio_diagnostics import add_arguments as offline_arguments
    offline_arguments(p)
    return p


def local(name):
    value=str(name)
    if not value.strip() or value.replace('\\','/').startswith('//') or '://' in value or '\0' in value:
        raise ValueError('Use a local file or directory.')
    path=Path(value).expanduser()
    if os.name=='nt' and (':' in value[len(path.drive):] or any(Path(part).is_reserved() for part in path.parts)):
        raise ValueError('Invalid local filename.')
    return path.absolute()


def read_bytes(path, limit=64*1024*1024):
    if not path.is_file() or path.stat().st_size>limit:
        raise ValueError(f'Expected a file of at most {limit//1048576} MB.')
    with path.open('rb') as f:
        data=f.read(limit+1)
    if len(data)>limit or not data:
        raise ValueError('Empty or oversized input file.')
    return data


def file_json(path, limit, *, unique=False):
    def checked(pairs):
        obj=dict(pairs)
        if len(obj)!=len(pairs):
            raise ValueError('A device profile cannot contain duplicate fields.')
        return obj
    value=json.loads(read_bytes(path,limit).decode('utf-8-sig'),object_pairs_hook=checked if unique else None)
    if not isinstance(value,dict):
        raise ValueError('Expected a JSON object.')
    return value


def enumerate_files(names):
    seen=set()
    found=[]
    for name in names:
        path=local(name)
        if path.is_dir() or any(ch in path.name for ch in '*?'):
            pattern=path.name if not path.is_dir() else '*'
            folder=path.parent if not path.is_dir() else path
            files=[]
            if '**' in pattern:
                raise ValueError('Recursive directory patterns are not supported.')
            for child in folder.glob(pattern):
                if not child.is_symlink() and child.is_file() and child.suffix.lower()[1:] in SUPPORTED:
                    files.append(child)
                if len(files)>MAX_INPUTS:
                    raise ValueError(f'Choose up to {MAX_INPUTS} source documents.')
            if not files:
                raise ValueError('No supported input files found.')
            files.sort(key=lambda f:f.name.casefold())
        else:
            files=[path]
        for file in files:
            actual=file.resolve()
            if actual not in seen:
                seen.add(actual);found.append(file)
        if len(found)>MAX_INPUTS:
            raise ValueError(f'Choose up to {MAX_INPUTS} source documents.')
    return found


def select(spec, total, limit=MAX_PAGES):
    if spec.lower()=='all':
        if total>limit:
            raise ValueError(f'Select at most {limit} pages or sheets per input.')
        return list(range(1,total+1))
    result=[]
    for item in spec.split(','):
        match=re.fullmatch(r'(\d{1,6})(?:-(\d{1,6}))?',item.strip())
        if not match:
            raise ValueError('Use one-based indices, for example 1,3-5.')
        start=int(match[1]); end=int(match[2] or start)
        if not 1<=start<=end<=total:
            raise ValueError(f'Range {item.strip()} does not fit 1..{total}.')
        if end-start+1>limit:
            raise ValueError(f'Select up to {limit} pages or sheets.')
        for i in range(start,end+1):
            if i not in result:
                result.append(i)
                if len(result)>limit:
                    raise ValueError(f'Select up to {limit} pages or sheets.')
    return result


def paper_size(raw):
    if not raw:
        return PAPERS['a4']
    raw=raw.lower()
    if raw in PAPERS:
        return PAPERS[raw]
    match=re.fullmatch(r'(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)',raw)
    if not match:
        raise ValueError('Use A4, A5, A3, Letter or width x height in mm.')
    pair=tuple(map(float,match.groups()))
    if min(pair)<5 or max(pair)>2000:
        raise ValueError('Paper dimensions must be in 5..2000 mm.')
    return pair


def profile_options(args):
    from device_profiles import program
    raw={'mode':args.profile} if args.profile in PROFILES else file_json(local(args.profile),1024*1024,unique=True)
    if raw.get('mode') not in PROFILES:
        raise ValueError('Unknown profile mode. See --list-profiles.')
    allowed={'mode','feed','travel','wait','xmin','ymin','xmax','ymax','up','down','vertical',
             'high','low','sx','sy','corexy','dry','return_home','flip_x','flip_y','swap_xy','first_point','e_drop'}
    if set(raw)-allowed:
        raise ValueError('Unknown profile setting. Only numeric motion parameters are accepted.')
    for k,v in raw.items():
        if k in ('corexy','dry','return_home','flip_x','flip_y','swap_xy','first_point'):
            if type(v) is not bool:
                raise ValueError(f'{k} must be a boolean.')
        elif k!='mode' and (type(v) not in (int,float) or not math.isfinite(v)):
            raise ValueError(f'{k} must be a finite number.')
    mode=raw['mode']
    if (args.send_plan or args.prepare_send) and mode=='grbl_z' and 'up' not in raw:
        raise ValueError('Specify the actual raised Z level in the profile up field.')
    data={'feed':900,'travel':1500,'wait':0 if mode.endswith('_z') else 100,
          'up':0.,'down':5.,'vertical':500,'return_home':False,'dry':False,**raw}
    for key,source in (('feed','feed'),('travel','travel'),('wait','wait'),('high','servo_up'),
                       ('low','servo_down'),('sx','steps_x'),('sy','steps_y')):
        value=getattr(args,source)
        if value is not None:
            data[key]=value
    if args.travel_only:
        data['dry']=True
    if mode=='marlin_e':
        if 'e_drop' not in raw or not args.e_pen_raised:
            raise ValueError('Marlin E file export requires a JSON e_drop value and --e-pen-raised on a dedicated pen drive.')
        data['e_pen_raised']=True
    elif args.e_pen_raised or 'e_drop' in raw:
        raise ValueError('E movement only applies to a dedicated Marlin E pen profile.')
    if mode.endswith('_servo') and ('high' not in data or 'low' not in data):
        raise ValueError('Servo profiles require --servo-up and --servo-down, or high/low in JSON.')
    if mode=='ebb' and ('sx' not in data or 'sy' not in data):
        raise ValueError('EBB requires --steps-x and --steps-y, or sx/sy in JSON.')
    # The validation pass emits no file and opens no device. Real pages get their
    # own travel envelope when custom limits were not specified.
    program([[[0.,0.],[0.,0.]]],page_profile(data,210.,297.))
    return data


def page_profile(profile,w,h):
    result=dict(profile)
    if result.get('swap_xy'):w,h=h,w
    for axis,span in [('x',w),('y',h)]:
        sign=-1 if result.get('flip_'+axis) else 1
        limit=min(2000.,max(.01,math.ceil(span*1000)/1000))
        result.setdefault(axis+'min',-limit if sign<0 else 0.)
        result.setdefault(axis+'max',limit if sign>0 else 0.)
    return result


def formats(args, profile):
    items={v.strip().lower() for f in (args.format or ['pdf']) for v in f.split(',')}
    if 'both' in items:
        items.remove('both');items.update(['pdf','gcode'])
    if items-{'pdf','gcode','ebb'}:
        raise ValueError('Choose pdf, gcode, ebb or a comma-separated combination.')
    if 'gcode' in items and profile['mode']=='ebb':
        raise ValueError('EBB is a separate protocol. Use --format ebb.')
    if 'ebb' in items and profile['mode']!='ebb':
        raise ValueError('Use --profile ebb when exporting EBB files.')
    if not .05<=args.pen<=3 or not re.fullmatch(r'#[a-fA-F0-9]{6}',args.color):
        raise ValueError('Check --pen and --color.')
    if args.grid_step is not None and not .5<=args.grid_step<=500:
        raise ValueError('--grid-step must be in 0.5..500 mm.')
    if args.margin is not None and not 0<=args.margin<=1000:
        raise ValueError('Invalid margin.')
    if args.size is not None and not .1<=args.size<=500:
        raise ValueError('Invalid handwriting size.')
    if args.line_spacing is not None and not .1<=args.line_spacing<=2000:
        raise ValueError('Invalid line spacing.')
    paper_size(args.paper)
    return set() if args.analyze else items


def backend_for(args):
    import app
    font_engine=copy.copy(app.font_engine)
    font_engine.fonts=app.font_engine.fonts.copy()
    font_engine.layout_owner=app.font_engine
    if getattr(sys,'frozen',False) and os.environ.get('LOCALAPPDATA'):
        # Match the launcher's profile without creating, changing or saving it.
        preview=Path(sys.executable).with_name('Precision.preview').is_file()
        folder='PeroArcticPrecision' if preview else 'PeroArctic'
        user=local(os.environ['LOCALAPPDATA'])/folder/'user_fonts'
        font_engine=app.FontEngine(app.FONTS_DIR,str(user))
    requested=args.font
    if requested and requested.lower().endswith(('.json','.plotfont')):
        local_font=font_engine.normalize_font(file_json(local(requested),16*1024*1024))
        requested='cli_local_font'
        font_engine.fonts[requested]={**local_font,'id':requested}
    if requested in ('default','handwriting_cyr'):
        requested='font_01'
    if requested and requested not in font_engine.fonts:
        ids=[key for key,entry in font_engine.fonts.items() if entry.get('name')==requested]
        if len(ids)!=1:
            raise ValueError('Unknown handwriting. Use --list-fonts or supply a font JSON.')
        requested=ids[0]
    return SimpleNamespace(font_engine=font_engine, _compile_document=app._compile_document,
                           extract_docx=app.extract_docx, image_engine=app.image_engine,
                           override_font=requested)


def utf16_len(value):
    return len(value.encode('utf-16-le'))//2


_MARKS=re.compile(r'!\[([^\]\n]{0,512})\]\([^\n)]{1,2048}\)|'
                  r'\[([^\]\n]{1,512})\]\([^\n)]{1,2048}\)|'
                  r'\*\*([^*\n]{1,2048})\*\*|~~([^~\n]{1,2048})~~|'
                  r'(?<!\*)\*([^*\n]{1,2048})\*(?!\*)|'
                  r'`([^`\n]{1,2048})`|__(?!\s)([^\n]{1,2048}?)(?<!\s)__|'
                  r'(\$\$[^\n]*?\$\$|\$[^$\n]+\$|\\\([^\n]*?\\\)|\\\[[^\n]*?\\\]|\[formula:[^\n]+?\])')


def markdown(source, *, handwritten=False, quote_line=False):
    from studio_markdown import markdown as parse
    return parse(source,_MARKS,handwritten=handwritten,quote_line=quote_line)


def text_source(raw,warnings=None):
    encoding='utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig'
    try:
        text=raw.decode(encoding)
    except UnicodeDecodeError as exc:
        if encoding!='utf-8-sig' or raw.startswith(b'\xef\xbb\xbf'):
            raise ValueError('Invalid Unicode text. Save the document in UTF-8.') from exc
        try:
            text=raw.decode('cp1251')
        except UnicodeDecodeError as invalid:
            raise ValueError('Save text in UTF-8, Windows-1251 or UTF-16 with BOM.') from invalid
        if warnings is not None:
            warnings.append('Text decoded as Windows-1251. Check the original encoding.')
    if '\0' in text or len(text)>500_000:
        raise ValueError('Use at most 500,000 text characters without null bytes.')
    return text.replace('\r\n','\n').replace('\r','\n')


def document(args,backend,project=None):
    """Allow only editor content and layout. Never inherit a project's device settings."""
    p=project or {}
    page=p.get('page',{})
    text=p.get('text','')
    saved=text if isinstance(text,dict) else {'content':text}
    width,height=paper_size(args.paper)
    if not args.paper:
        width=float(page.get('width',p.get('pageWidth',width)))
        height=float(page.get('height',p.get('pageHeight',height)))
    preset='CUSTOM' if args.paper else page.get('preset',p.get('pagePreset','A4'))
    pageopts=dict(width=width,height=height,preset=preset,
                  is_double_page=preset=='NOTEBOOK_DOUBLE' or (not args.paper and page.get('is_double_page') is True))
    for side in ('left','top','right','bottom'):
        default=page.get('margin_'+side,p.get('margin'+side.title(),10))
        pageopts['margin_'+side]=float(args.margin if args.margin is not None else default)
    content_box(pageopts)
    font_id=backend.override_font or saved.get('font_id',p.get('fontId','font_01'))
    if font_id in ('default','handwriting_cyr'):
        font_id='font_01'
    if font_id not in backend.font_engine.fonts:
        raise ValueError('Project font not installed. Use --font to choose another handwriting.')
    size=args.size or float(saved.get('size',p.get('fontSize',5.5)))
    spacing=args.line_spacing or float(saved.get('line_spacing',p.get('lineSpacing',max(8.,size*1.45))))
    content=saved.get('content','')
    if not isinstance(content,str) or len(content)>500_000:
        raise ValueError('Invalid project text or more than 500,000 characters.')
    body={'page':pageopts,
          'text':dict(content=content,font_id=font_id,size=size,line_spacing=spacing,
                      humanize=saved.get('humanize',p.get('humanize',{}))),
          'realism':dict(p.get('realism') or {}),
          'problem_layout':p.get('problem_layout',p.get('problemLayout'))}
    grid=p.get('gridSettings') or {}
    if args.line_spacing is not None:
        body['realism'].update(compact_lines=False,_guide_step=0,_guide_origin=0)
    elif grid.get('writeOnLines') and p.get('gridType') in ('squared','lined'):
        guides=saved_grid(p,pageopts)
        squared=p.get('gridType')=='squared'
        stride = grid.get('rowStride') if squared else (1 if grid.get('copybook') else grid.get('lineStride'))
        step=guides['step']*(2 if stride==2 else 1)
        body['text']['line_spacing']=step
        pageopts.update(squared=squared,first_rule=grid.get('firstRule',0))
        body['realism'].update(compact_lines=False,_guide_step=step,_guide_pitch=guides['step'],
                               _guide_origin=guides['step'] if squared else pageopts['margin_top'])
    for key in ('images','formulas','tables','sketches','graphs','code_blocks'):
        values=p.get(key,p.get('codeBlocks',[]) if key=='code_blocks' else [])
        if not isinstance(values,list) or len(values)>5000 or not all(isinstance(item,dict) for item in values):
            raise ValueError('Invalid project object list.')
        body[key]=[dict(item) for item in values]
    for number,img in enumerate(body['images'],1):
        ocr=img.get('ocrLayer') or {}
        if ocr.get('base64'):
            img['base64']=ocr['base64']
        if 'strokes' in ocr:
            img['label_strokes']=ocr['strokes']
        if img.get('cutout') or (not img.get('base64') and img.get('label_strokes')):
            continue
        from PIL import Image
        try:
            data=base64.b64decode(img['base64'].split(',')[-1],validate=True)
            with Image.open(io.BytesIO(data)) as original:
                if original.width*original.height>32_000_000 or min(original.size)<2:
                    raise ValueError('Image pixel budget exceeded.')
                original.verify()
        except (OSError,ValueError,TypeError,AttributeError,KeyError,Image.DecompressionBombError) as exc:
            raise ValueError(f'Project image {number} is missing, corrupt or larger than 32 megapixels.') from exc
    return body


def content_box(page):
    x,y=page['margin_left'],page['margin_top']
    w=page['width']-x-page['margin_right']
    h=page['height']-y-page['margin_bottom']
    if not (0<w<=page['width']<=2000 and 0<h<=page['height']<=2000
            and min(x,y,page['margin_right'],page['margin_bottom'])>=0):
        raise ValueError('The selected paper and margins leave no usable page area.')
    return x,y,w,h


def saved_grid(p,page):
    settings=p.get('gridSettings') or {}
    mode=p.get('gridType','none')
    top=page['margin_top']
    bottom=page['height']-page['margin_bottom']
    squared=mode=='squared'
    if squared:
        step=settings.get('cellMm',5.)
    else:
        step=settings.get('ruleMm',8.)
        if settings.get('lineMode')=='count':
            step=(bottom-top)/max(1,int(settings.get('lineCount',30))-1)
    if not .5<=float(step)<=500:
        raise ValueError('Check the notebook grid spacing.')
    result=dict(type=mode,step=float(step),first=0 if squared else top,
                last=page['height'] if squared else bottom)
    if mode=='lined' and settings.get('copybook') is True:
        gap=float(settings.get('copybookHeight',4.))
        if not .1<=gap<=49.9 or gap>=float(step):
            gap=float(step)/2
        result.update(type='double',gap=gap,slant=settings.get('copybookSlant') is True)
    if p.get('showRedMargins'):
        result['margin']=page['margin_left']
    return result


def ruling(args,project=None,page=None):
    if args.background=='project' and project and page:
        result=saved_grid(project,page)
        if args.grid_step:
            result['step']=args.grid_step
            if result.get('gap',0)>=args.grid_step:
                result['gap']=args.grid_step/2
        return result
    mode=args.background if args.background!='project' else 'none'
    return {'type':mode,'step':args.grid_step or (5. if mode=='squared' else 8.)}


@dataclass
class Part:
    title: str
    count: int
    render: object
    ruling: dict


def _check_logs(output):
    for line in output.getvalue().splitlines():
        if line.startswith(('Error rendering ','Error processing image:','[extract_docx] Image extraction error',
                            '[ImageEngine] Failed to open image:')):
            raise ValueError(line[:350])


def body_part(backend,body,title,background):
    from sheet_export import compile_layer
    def compile_page(index):
        with contextlib.redirect_stdout(io.StringIO()) as log:
            layer=compile_layer(backend,body,index)
        _check_logs(log)
        if layer['active']!=index:
            raise ValueError('The requested page is no longer available.')
        return layer
    first=compile_page(0)
    return Part(title,first['total_pages'],lambda i: first if i==0 else compile_page(i),background)


def table_model(args,model,x,y,w):
    widths=model.get('col_widths_mm') or [25.]*model['cols']
    ratio=w/sum(widths)
    table=dict(model,x=x,y=y,page=0,wrap=False,col_widths_mm=[v*ratio for v in widths])
    if args.size:
        table['font_size_mm']=args.size
    return table


def table_part(args,backend,model,index):
    body=document(args,backend)
    x,y,w,h=content_box(body['page'])
    body['tables']=[table_model(args,model,x,y,w)]
    return body_part(backend,body,model.get('name') or f'Table {index}',ruling(args))


def photo_settings(args,raw):
    import photo_studio
    gray=photo_studio._gray(raw)
    recommendation=photo_studio.classify(gray)
    preset=recommendation['preset'] if args.photo_style=='auto' else args.photo_style
    opts=photo_studio._settings(preset,args.quality,recommendation)
    return preset,opts,gray.shape


def photo_part(args,backend,raw,title):
    preset,opts,(rows,cols)=photo_settings(args,raw)
    body=document(args,backend)
    x,y,w,h=content_box(body['page'])
    scale=min(w/cols,h/rows)
    width,height=cols*scale,rows*scale
    body['images']=[dict(opts,page=0,x=x+(w-width)/2,y=y+(h-height)/2,
                         width=width,height=height,wrap=False,base64=base64.b64encode(raw).decode('ascii'))]
    return body_part(backend,body,f'{title} ({preset})',ruling(args))


def vector_part(args,backend,raw,ext,warnings):
    from drawing_reader import read
    from vector_studio import text_renderer
    layers=None if not args.layers else [s.strip() for s in args.layers.split(',') if s.strip()]
    if layers is not None and (len(layers)>1000 or not layers or any(len(s)>512 for s in layers)):
        raise ValueError('Specify a comma-separated list of up to 1000 layer names.')
    render_text=text_renderer(backend.font_engine,backend.override_font or 'font_01')
    total=read(raw,'pdf',metadata=True,lang='en')['pages'] if ext=='pdf' else 1
    if not args.fit and (args.paper or args.margin is not None):
        warnings.append('Drawing dimensions preserved. Add --fit to apply paper and margins to vectors.')
    def render(index):
        page=read(raw,ext,page=index+1,layers=layers,labels=not args.no_labels,
                  gcode_mode=args.gcode_mode,z_up=args.gcode_z_up,z_down=args.gcode_z_down,
                  y_down={'up':False,'down':True}.get(args.gcode_y),
                  lang='en',render_text=render_text)
        for notice in page['warnings']:
            if notice not in warnings:
                warnings.append(notice)
        if args.fit:
            sheet=document(args,backend)['page']
            x,y,w,h=content_box(sheet)
            scale=min(w/page['width'],h/page['height'])
            dx=x+(w-scale*page['width'])/2
            dy=y+(h-scale*page['height'])/2
            page.update(strokes=[[[dx+scale*u,dy+scale*v] for u,v in line] for line in page['strokes']],
                        width=sheet['width'],height=sheet['height'],scale=scale)
        elif max(page['width'],page['height'])>2000:
            raise ValueError('Drawing is larger than 2000 mm. Choose --fit and a target sheet.')
        return dict(page,missing=[])
    return Part(ext.upper(),total,render,ruling(args))


def read_word(raw,backend):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        info=z.getinfo('word/document.xml')
        if info.file_size>32*1024*1024 or info.flag_bits&1:
            raise ValueError('Unsupported Word XML size or encryption.')
        xml=z.read(info)
        if re.search(br'<!\s*(?:DOCTYPE|ENTITY)\b',xml.replace(b'\0',b''),re.I):
            raise ValueError('Word files containing XML declarations for entities are not supported.')
    tables=[]
    with contextlib.redirect_stdout(io.StringIO()) as log:
        text,images=backend.extract_docx(raw,tables=tables)
    _check_logs(log)
    if len(text)>500_000 or len(images)+len(tables)>MAX_PAGES:
        raise ValueError('Split this Word document into smaller parts.')
    for i,img in enumerate(images):
        if 'source_index' in img:
            ref=img['source_index']
            if type(ref) is not int or not 0<=ref<i or 'base64' not in images[ref]:
                raise ValueError('Word contains a broken repeated image.')
            img['base64']=images[ref]['base64']
    return text,tables,images


def parts_for(path,args,backend,warnings):
    ext=path.suffix.lower().lstrip('.')
    if ext not in SUPPORTED:
        raise ValueError('Unsupported extension. See CLI.md for accepted formats.')
    if ext=='kxplot':
        p=file_json(path,64*1024*1024)
        if not any(k in p for k in ('text','images','tables','sketches','graphs','formulas','code_blocks','codeBlocks')):
            raise ValueError('Invalid or empty Arctic project.')
        body=document(args,backend,p)
        yield body_part(backend,body,'Project',ruling(args,p,body['page']))
        return
    limit=16 if ext in TABLE|VECTOR else 24 if ext in PHOTO else 4 if ext in TEXT else 64
    raw=read_bytes(path,limit*1024*1024)
    if ext in VECTOR:
        yield vector_part(args,backend,raw,ext,warnings)
        return
    if ext in PHOTO:
        yield photo_part(args,backend,raw,'Photo')
        return
    if ext in TABLE:
        from table_studio import import_tables
        tables=import_tables(path.name,raw)['sheets']
        for index in select(args.sheets,len(tables)):
            yield table_part(args,backend,tables[index-1],index)
        return
    tables=[]
    images=[]
    if ext=='docx':
        text,tables,images=read_word(raw,backend)
        if args.word_layout=='flow':
            from studio_word import render
            background=ruling(args)
            layers=render(raw,tables,images,warnings,backend.font_engine,
                          lambda: document(args,backend),content_box,
                          lambda body: body_part(backend,body,'Word',background),
                          lambda table,x,y,w: table_model(args,table,x,y,w),
                          lambda raw: photo_settings(args,raw),MAX_PAGES,MAX_TOTAL_POINTS)
            if layers:
                yield Part('Word',len(layers),layers.__getitem__,background)
            return
        warnings.append('Word text and formulas are reflowed. Tables and images follow on dedicated sheets.')
    else:
        text=text_source(raw,warnings)
    if text.strip():
        sections=text.split('\f')
        if len(sections)>MAX_PAGES:
            raise ValueError('Too many explicit page breaks.')
        for i,section in enumerate(sections):
            if ext in ('md','markdown'):
                from studio_markdown import render
                yield render(section,_MARKS,sys.modules[__name__],args,backend,warnings,f'Text {i+1}')
                continue
            body=document(args,backend)
            body['text']['content']=section
            yield body_part(backend,body,f'Text {i+1}',ruling(args))
    for index,table in enumerate(tables,1):
        yield table_part(args,backend,table,index)
    for index,image in enumerate(images,1):
        data=base64.b64decode(image['base64'].split(',')[-1],validate=True)
        yield photo_part(args,backend,data,f'Image {index}')


def selected_pages(parts,spec):
    for number in select(spec,sum(part.count for part in parts)):
        index=number-1
        for part in parts:
            if index<part.count:
                yield number,part,index
                break
            index-=part.count


def survey(layer,profile):
    """Report sheet-space distances, profile travel limits and nominal run time."""
    from device_profiles import program
    lines=layer['strokes']
    w,h=layer['width'],layer['height']
    x0=y0=float('inf')
    x1=y1=-float('inf')
    ink=travel=0.
    first=lines[0][0] if lines and profile.get('first_point') else (0.,0.)
    cursor=first
    for line in lines:
        if not line:
            raise ValueError('Invalid empty stroke.')
        travel+=math.dist(cursor,line[0])
        cursor=line[0]
        for x,y in line:
            if not all(math.isfinite(v) and abs(v)<50000 for v in (x,y)):
                raise ValueError('Invalid drawing coordinate.')
            x0,y0=min(x0,x),min(y0,y)
            x1,y1=max(x1,x),max(y1,y)
            ink+=math.dist(cursor,(x,y))
            cursor=(x,y)
    if profile.get('return_home'):
        travel+=math.dist(cursor,first)
    dry=profile['dry']
    cycles=0 if dry else 2*len(lines)
    seconds=60*(travel/profile['travel']+ink/profile['feed'])
    if lines:
        seconds+=(1+cycles)*profile['wait']/1000
        if profile['mode'].endswith('_z'):
            seconds+=cycles*60*abs(profile['up']-profile['down'])/profile['vertical']
        elif profile['mode']=='marlin_e':
            seconds+=cycles*60*abs(profile['e_drop'])/profile['vertical']-profile['wait']/1000
    data={'width_mm':round(w,5),'height_mm':round(h,5),'points':sum(map(len,lines)),
          'strokes':len(lines),'ink_mm':round(0 if dry else ink,3),
          'travel_mm':round(travel+(ink if dry else 0),3),
          'bounds_mm':[round(float(t),4) for t in (x0,y0,x1,y1)] if lines else None,
          'outside_page':bool(lines and (x0<-.0005 or y0<-.0005 or x1>w+.0005 or y1>h+.0005)),
          'missing':list(layer.get('missing',[])),'commands':0}
    if 'scale' in layer:
        data['scale']=round(layer['scale'],8)
    if 'blocks' in layer:
        data['blocks']=layer['blocks']
    job=None
    if lines:
        try:
            job=program(lines,page_profile(profile,w,h))
        except ValueError as exc:
            data['profile_error']=str(exc)
        else:
            data['commands']=len(job.commands)
            data['machine_bounds_mm']=job.bounds
            data['travel_limits_mm']=job.limits
            if job.protocol=='ebb':
                seconds=sum(int(c.split(',')[1 if c.startswith('SM,') else 2]) for c in job.commands)/1000
    data['seconds_estimate']=round(seconds,3)
    data['can_export_program']=bool(job and not data['missing'] and not data['outside_page'])
    return data,job


class Destinations:
    """Reserve unique local outputs, including aliases of inputs and the report."""
    def __init__(self,args,inputs):
        self.base=local(args.out)
        self.overwrite=args.overwrite
        self.reserved={path.resolve() for path in inputs}
        self.reserved.update(local(p).resolve() for p in getattr(args,'md_asset',()))
        if getattr(args,'offline_action',None):
            self.reserved.update(p.resolve() for p in args.offline_sources)
            if args.offline_target:
                self.reserved.add(args.offline_target.resolve())
        if args.font and args.font.lower().endswith(('.json','.plotfont')):
            self.reserved.add(local(args.font).resolve())
        if args.profile not in PROFILES:
            self.reserved.add(local(args.profile).resolve())
        self.plan=None
        self.open_report=None
        if getattr(args,'utility',None):
            from studio_tools import reserve
            reserve(args,self,local)
        if args.send_plan or args.prepare_send:
            path=local(args.send_plan or args.prepare_send)
            self.used=path.with_name(path.name+'.used')
            if (path.suffix.lower()!='.json' or path.is_symlink() or path.resolve() in self.reserved
                    or (args.send_plan and not path.is_file()) or (args.prepare_send and path.exists())):
                raise ValueError('Use an existing plan for delivery or a new .json filename for preparation.')
            if self.used.exists() or self.used.is_symlink():
                raise ValueError('This plan has already been attempted. Prepare and review a new plan.')
            self.plan=path
            self.reserved.update((path.resolve(),self.used.resolve()))
        if args.capture:
            path=local(args.capture)
            if not args.fake_grbl or path.suffix.lower()!='.json':
                raise ValueError('Use --capture session.json with --fake-grbl.')
            if path.resolve() in self.reserved or path.is_symlink() or path.is_dir():
                raise ValueError('Choose a trace filename separate from all inputs.')
            if path.exists() and not args.overwrite:
                raise ValueError('Trace exists. Choose a new path or use --overwrite.')
            self.reserved.add(path.resolve())
        self.report=None
        if args.report and args.report!='-':
            target=local(args.report)
            if target.suffix.lower()!='.json':
                raise ValueError('Use a .json filename or - for --report.')
            if target.resolve() in self.reserved or target.is_symlink() or target.is_dir():
                raise ValueError('Choose a report filename separate from all inputs.')
            if target.exists() and not args.overwrite:
                raise ValueError('Report already exists. Choose a new path or use --overwrite.')
            self.report=target
            self.reserved.add(target.resolve())
        elif args.send_plan or sys.stdout is None or getattr(sys,'frozen',False):
            self.report=self.claim('arctic-report','.json')
        if args.send_plan:
            self.cancel=local(args.cancel_file) if args.cancel_file else self.report.with_name(self.report.name+'.cancel')
            if self.cancel.resolve() in self.reserved or not self.cancel.parent.is_dir() and args.cancel_file:
                raise ValueError('Choose a separate cancellation marker in an existing local directory.')
            self.reserved.add(self.cancel.resolve())

    def claim(self,stem,suffix):
        for i in range(1,10001):
            name=stem+('' if i==1 else f'-{i}')+suffix
            path=self.base/name
            if (path.is_symlink() or path.is_dir() or path.resolve() in self.reserved
                    or (path.exists() and not self.overwrite)):
                continue
            self.reserved.add(path.resolve())
            return path
        raise ValueError('No free output filename. Choose another directory.')

    def publish(self,staged,path):
        if self.overwrite:
            os.replace(staged,path)
        else:
            # Linking within the same directory fails atomically on a collision.
            # FAT volumes lack hard links, so fall back to exclusive creation.
            try:
                os.link(staged,path)
            except FileExistsError:
                raise
            except OSError:
                import shutil
                with staged.open('rb') as src,path.open('xb') as dest:
                    shutil.copyfileobj(src,dest)

    def save_report(self,payload):
        if self.report:
            self.report.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='.arctic-report-',dir=self.report.parent) as tmp:
                stage=Path(tmp)/'report.json'
                stage.write_bytes(payload.encode('utf-8'))
                if self.open_report is not None:
                    if self.report.is_symlink() or read_bytes(self.report,1024*1024)!=self.open_report:
                        raise ValueError('The running job report was changed externally.')
                    os.replace(stage,self.report)
                else:
                    self.publish(stage,self.report)

    def start_report(self,details):
        payload=json.dumps(details,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
        self.save_report(payload)
        self.open_report=payload.encode('utf-8')


def reason(exc):
    if isinstance(exc,zipfile.BadZipFile):
        return 'Invalid or incomplete Office document.'
    if isinstance(exc,json.JSONDecodeError):
        return f'Invalid JSON at line {exc.lineno}, column {exc.colno}.'
    return str(getattr(exc,'en',None) or str(exc) or type(exc).__name__)[:500]


def process(path,args,backend,profile,targets,dest,result):
    from sheet_export import PdfWriter,ink_page,finish
    warnings=result['warnings']
    parts=[]
    prepared_points=0
    for part in parts_for(path,args,backend,warnings):
        if len(parts)>=MAX_PAGES:
            raise ValueError('Too many sections. Please split this source.')
        if path.suffix.lower()[1:] not in VECTOR:
            prepared_points+=sum(map(len,part.render(0)['strokes']))
            if prepared_points>MAX_TOTAL_POINTS:
                raise ValueError('Too many points. Please split this source.')
        parts.append(part)
    if not parts:
        raise ValueError('No text, image, table or drawing was found.')
    result['page_count']=sum(part.count for part in parts)
    pages=list(selected_pages(parts,args.pages))
    if args.prepare_send and len(pages)!=1:
        raise ValueError('Choose exactly one sheet for a motion plan with --pages N.')
    writer=PdfWriter() if 'pdf' in targets else None
    language='ebb' if 'ebb' in targets else 'gcode' if 'gcode' in targets else None
    queue=[]
    problems=[]
    points=0
    if targets:
        dest.base.mkdir(parents=True,exist_ok=True)
    workspace=(tempfile.TemporaryDirectory(prefix='.arctic-',dir=dest.base) if targets
               else contextlib.nullcontext(None))
    with workspace as folder:
        def stage(suffix,data):
            target=dest.claim(path.stem,suffix)
            temporary=Path(folder)/str(len(queue))
            temporary.write_bytes(data)
            queue.append((temporary,target))
        for number,part,index in pages:
            layer=part.render(index)
            points+=sum(map(len,layer['strokes']))
            if points>MAX_TOTAL_POINTS:
                raise ValueError('Selected pages exceed 6 million points. Export smaller ranges.')
            metrics,job=survey(layer,profile)
            result['pages'].append(dict(metrics,page=number,section=part.title,section_page=index+1))
            if metrics['missing']:
                problems.append(f"Page {number} lacks glyphs: "+' '.join(metrics['missing'][:20]))
            if metrics['outside_page']:
                problems.append(f'Page {number} has marks outside the sheet. Adjust the layout.')
            if not metrics['strokes']:
                warnings.append(f'Page {number} has no ink. No machine file will be written for it.')
            if metrics.get('profile_error'):
                note=f"Page {number}. "+metrics['profile_error']
                (problems if language or args.analyze or args.prepare_send else warnings).append(note)
            if problems:
                continue
            if writer is not None:
                ink_page(writer,layer,dict(ink=True,background=args.background!='none',
                                            paper=part.ruling,color=args.color,pen=args.pen))
            if language and job:
                stage(f'-p{number:03d}.{language}',job.file().encode('ascii'))
            if args.prepare_send:
                from studio_send import prepare
                raw,details=prepare(layer,job,args,number)
        if problems:
            raise ValueError(' '.join(problems[:4]))
        if not any(row['strokes'] for row in result['pages']):
            raise ValueError('The selected pages contain no marks.')
        if writer is not None:
            stage('.pdf',finish(writer))
        for source,target in queue:
            dest.publish(source,target)
            result['outputs'].append(str(target))
        if args.prepare_send:
            dest.plan.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='.arctic-plan-',dir=dest.plan.parent) as tmp:
                stage=Path(tmp)/'plan.json'
                stage.write_bytes(raw)
                dest.publish(stage,dest.plan)
            result['motion_plan']=dict(details,path=str(dest.plan))
            result['outputs'].append(str(dest.plan))
    result['success']=True


def run(args,dest,inputs):
    result={'success':True,'documents':[]}
    if getattr(args,'offline_action',None):
        from studio_diagnostics import run as run_offline
        return run_offline(args,dest,sys.modules[__name__])
    if getattr(args,'utility',None):
        from studio_tools import run as run_tool
        return run_tool(args,dest,inputs,sys.modules[__name__])
    if args.help:
        result['help']=parser().format_help()
        return 0,result
    if args.fake_grbl:
        from fake_grbl import serve
        if not args.capture:
            raise ValueError('Specify --capture trace.json for the simulator.')
        result=serve(args,local(args.capture))
        return int(not result['success']),result
    if args.list_profiles:
        result['profiles']=list(PROFILES)
    if args.list_fonts:
        engine=backend_for(args).font_engine
        result['fonts']=[dict(id=k,name=v.get('name',k),
                              characters=sum(bool(g.get('strokes')) for g in v.get('glyphs',{}).values()))
                         for k,v in engine.fonts.items()]
    if args.list_fonts or args.list_profiles:
        return 0,result
    if args.send_plan:
        from studio_send import execute
        return execute(args,profile_options(args),dest,read_bytes)
    if not inputs:
        raise ValueError('Supply at least one input file or use --help.')
    profile=profile_options(args)
    targets=formats(args,profile)
    if args.prepare_send:
        from studio_send import validate_profile
        if len(inputs)!=1:
            raise ValueError('Choose exactly one input file for preparation.')
        validate_profile(args,profile)
    backend=backend_for(args)
    result.update(profile=profile['mode'],travel_only=profile['dry'],formats=sorted(targets),
                  analyze=args.analyze)
    for path in inputs:
        item={'source':str(path),'success':False,'pages':[],'warnings':[],'outputs':[]}
        result['documents'].append(item)
        try:
            process(path,args,backend,profile,targets,dest,item)
        except Exception as exc:
            result['success']=False
            item['error']=reason(exc)
    rows=[page for item in result['documents'] if item['success'] for page in item['pages']]
    result['summary']=dict(inputs=len(inputs),succeeded=sum(doc['success'] for doc in result['documents']),
                           pages=len(rows),files=sum(len(doc['outputs']) for doc in result['documents']))
    for k in ('strokes','points','commands','ink_mm','travel_mm','seconds_estimate'):
        result['summary'][k]=round(sum(page[k] for page in rows),3)
    return int(not result['success']),result


def emit(payload):
    if sys.stdout is None:
        return
    try:
        sys.stdout.write(payload)
    except UnicodeEncodeError:
        sys.stdout.write(payload.encode('ascii','backslashreplace').decode('ascii'))


def parse_error_report(argv,payload):
    """Even bad switches should explain themselves in the windowless launcher.

    Only create a previously absent JSON file because inputs are not known yet.
    """
    def option(key):
        for i,v in enumerate(argv):
            if v==key and i+1<len(argv):
                return argv[i+1]
            if v.startswith(key+'='):
                return v[len(key)+1:]
        return None
    def write(path):
        try:
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('x',encoding='utf-8') as file:
                file.write(payload)
        except FileExistsError:
            return False
        return True
    report=option('--report')
    if report and report!='-':
        try:
            target=local(report)
            if target.suffix.lower()=='.json' and write(target):
                return
        except (OSError,ValueError):
            pass
    if sys.stdout is not None and not getattr(sys,'frozen',False):
        return
    choices=[option('--out') or option('-o') or 'arctic-output']
    if os.environ.get('LOCALAPPDATA'):
        choices.append(Path(os.environ['LOCALAPPDATA'])/'PeroArctic'/'cli-reports')
    for folder in choices:
        try:
            base=local(folder)
            for i in range(1,10001):
                if write(base/('arctic-report'+('' if i==1 else f'-{i}')+'.json')):
                    return
        except (OSError,ValueError):
            continue


def main(argv=None):
    """Call with the arguments after --studio-cli. Return a process status without exiting."""
    dest=None
    args=None
    argv=list(sys.argv[1:] if argv is None else argv)
    try:
        args=parser().parse_intermixed_args(argv)
        from studio_diagnostics import validate as validate_offline
        validate_offline(args,argv,sys.modules[__name__])
        from studio_tools import validate_args as validate_tools
        validate_tools(args,argv)
        from studio_send import validate_args
        validate_args(args,argv)
        inputs=enumerate_files(args.inputs)
        if args.md_asset and (len(args.md_asset)>64 or not inputs or any(
                path.suffix.lower() not in ('.md','.markdown') for path in inputs)
                or args.fake_grbl or args.send_plan or args.prepare_send):
            raise ValueError('Specify up to 64 attachments for local Markdown exports only.')
        dest=Destinations(args,inputs)
        with contextlib.redirect_stdout(io.StringIO()):
            status,result=run(args,dest,inputs)
    except KeyboardInterrupt:
        status,result=130,dict(success=False,error='Cancelled.',documents=[])
        if getattr(args,'utility',None)=='esp_put' and dest is not None and dest.attempt.exists():
            result.update(problem='uncertain',error='Write interrupted. Check for a partial SD file before retrying.')
    except Exception as exc:
        status,result=2,dict(success=False,error=reason(exc),documents=[])
    result['exit_code']=status
    payload=json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
    if dest is None:
        parse_error_report(argv,payload)
    elif dest.report:
        try:
            dest.save_report(payload)
        except (OSError,ValueError) as exc:
            result.update(exit_code=2,success=False,error='Could not write report. '+reason(exc))
            payload=json.dumps(result,ensure_ascii=False,indent=2)+'\n'
            parse_error_report(argv,payload)
            status=2
    if args and args.help and not args.report and 'help' in result:
        emit(result['help'])
    else:
        emit(payload)
    return status


if __name__=='__main__':
    raise SystemExit(main())

