"""Reuse complete pages and verified paragraph boundaries across text edits."""
import json
import marshal
from collections.abc import Mapping
from typing import NamedTuple
from ink_studio import dependencies
from page_ink import InkPages


def _raw_pages(entry):
    pages = entry.pages
    return pages.raw if isinstance(pages, InkPages) else pages


class _PageRows(Mapping):
    """Cold caret/selection records, grouped by sheet, never persisted."""

    def __init__(self, rows):
        # Only encode our own layout records. No file or client bytes are read.
        self._data = {page: marshal.dumps(group) for page, group in rows.items()}
        self.cost = sum(map(len, self._data.values()))

    def __getitem__(self, key):
        return marshal.loads(self._data[key])

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return len(self._data)


class _Entry(NamedTuple):
    owner: object
    font: object
    key: tuple
    pages: object
    rows: Mapping
    secondary: object
    paragraphs: object
    converged_key: object


class _Boundary(NamedTuple):
    source: int
    row: int
    page: int
    col: int
    stroke: int
    x: float
    y: float
    rng: tuple


def _move_line(line,delta,strokes):
    """Rebase indices, never change the previous page or any coordinates."""
    if not (delta or strokes):
        return line
    out={**line,'char_start':line['char_start']+delta,'char_end':line['char_end']+delta,
         'stroke_start':line['stroke_start']+strokes,'stroke_end':line['stroke_end']+strokes}
    if delta:
        out['caret_positions']=[{**p,'index':p['index']+delta} for p in line['caret_positions']]
    if strokes and line.get('fixed_rules'):
        out['fixed_rules']=[i+strokes for i in line['fixed_rules']]
    out['glyph_ranges']=[
        {**g,'source_start':g['source_start']+delta,'source_end':g['source_end']+delta,
         'stroke_start':g['stroke_start']+strokes,'ink_start':g['ink_start']+strokes,
         'stroke_end':g['stroke_end']+strokes}
        for g in line['glyph_ranges']]
    return out


class _Paragraphs:
    """Per-layout scratch object, never shared across concurrent requests.

    Checkpoints include the exact cursor and RNG state. A suffix starts at an
    explicit paragraph boundary only if every remaining character and stable
    ID matches and pagination, row phase and randomness all agree.
    """
    def __init__(self,signature,previous):
        self.signature=signature
        self.old=previous if previous and previous.paragraphs and previous.paragraphs[0]==signature else None
        self.marks={}
        self.ids=None
        self.prior_rows=[]
        self.last_change=0

    @classmethod
    def for_edit(cls,old,text,settings,obstacles,humanize,realism):
        # Compaction measures multiple candidate layouts. Non-BMP documents
        # have a separate UTF-16 post-pass. Leave both on the complete path.
        if (len(text)<600 or obstacles or realism.get('compact_lines') or
                not isinstance(realism.get('ink_ids'),dict) or '$' in text or
                text.count('\n')<12 or len(text.encode('utf-16-le','surrogatepass'))!=2*len(text)):
            return None
        options={k:v for k,v in realism.items() if k!='ink_ids'}
        if isinstance(options.get('paragraph_styles'),list) and not any(options['paragraph_styles']):
            options.pop('paragraph_styles')
        return cls((settings,json.dumps((humanize,options),separators=(',',':'))),old)

    def prepare(self,paragraphs,ids):
        self.ids=ids
        self.stride=max(12,(len(paragraphs)+127)//128)
        if self.old is None or ids is None:
            self.old=None
            return None
        old_text=self.old.key[0].split('\n')
        if len(old_text)!=len(paragraphs):
            self.old=None
            return None
        _,old_ids,marks=self.old.paragraphs
        before=after=0
        first=len(paragraphs)
        for i,(a,b) in enumerate(zip(old_text,paragraphs)):
            if a!=b or old_ids[before:before+len(a)]!=ids[after:after+len(b)]:
                first=min(first,i)
                self.last_change=i
            before+=len(a)+1
            after+=len(b)+1
        self.prior_rows=[line for group in self.old.rows.values() for line in group]
        # Include the paragraph before the edit for lookahead at the next
        # font height, grid position and intentional empty lines.
        resume=(first-1)//self.stride*self.stride
        if resume<=0 or resume not in marks:
            return None
        mark=marks[resume]
        if mark.page>=len(self.old.pages):
            return None
        self.marks.update((i,m) for i,m in marks.items() if i<resume)
        pages=_raw_pages(self.old)
        return (resume,mark,pages[:mark.page],pages[mark.page][:mark.stroke],self.prior_rows[:mark.row])

    def checkpoint(self,index,offset,pages,current,lines,col,x,y,rng):
        mark=_Boundary(offset,len(lines),len(pages),col,len(current),x,y,rng.getstate())
        self.marks[index]=mark
        if self.old is None or index<=self.last_change:
            return False
        old_marks=self.old.paragraphs[2]
        previous=old_marks.get(index)
        old_pages=_raw_pages(self.old)
        if previous is None or mark.page>=len(old_pages):
            return False
        # The edit may change the count of characters and pen strokes, but
        # not any other part of the state at this exact boundary.
        if previous._replace(source=mark.source,stroke=mark.stroke)!=mark:
            return False
        delta=mark.source-previous.source
        shift=mark.stroke-previous.stroke
        pages.append(current+old_pages[mark.page][previous.stroke:])
        pages.extend(old_pages[mark.page+1:])
        for row in self.prior_rows[mark.row:]:
            lines.append(_move_line(row,delta,shift if row['page']==mark.page else 0))
        for i,b in old_marks.items():
            if i>index:
                self.marks[i]=b._replace(source=b.source+delta,
                    stroke=b.stroke+(shift if b.page==mark.page else 0))
        return True

    def snapshot(self,lines):
        if self.ids is None or not self.marks or any(line.get('formula_regions') for line in lines):
            return None
        return self.signature,self.ids,self.marks


class TextLayoutCache:
    # Keep only the latest layout and limit the amount retained across requests.
    MAX_POINTS = 350_000
    MAX_LINES = 5_000

    def __init__(self):
        self.entry = None

    @staticmethod
    def defer_for(text):
        # Short notebook lines span many sheets even at low character counts.
        # Avoid the extra placement objects on single-page typing drafts.
        return len(text) >= 1800 or text.count('\n') >= 40

    def converged(self, pages):
        return bool(self.entry and self.entry.pages is pages and self.entry.converged_key)

    def layout(self, engine, font, text, settings, obstacles, humanize, realism, *, defer_ink=False):
        key = (
            text,
            settings,
            json.dumps((obstacles, humanize, realism), separators=(',', ':')),
            defer_ink,
        )
        owner = getattr(engine, 'layout_owner', engine)
        previous = self.entry
        secondary = dependencies(engine, realism)
        compatible=(previous and previous.owner is owner and previous.font is font
                and len(previous.secondary) == len(secondary)
                and all(a is b for a, b in zip(previous.secondary, secondary)))
        if compatible and (previous.key == key or previous.converged_key == key):
            return previous.pages, previous.rows
        self.entry = None
        same_mode = compatible and previous.key[-1] == defer_ink
        reuse=_Paragraphs.for_edit(previous if same_mode else None,text,settings,obstacles,humanize,realism)
        extra = {'reuse':reuse} if reuse else {}
        info = {}
        if defer_ink:
            extra['defer_ink'] = True
        if realism.get('compact_lines'):
            extra['layout_info'] = info
        pages, lines = engine.layout_text_pages(
            text, *settings, obstacles, humanize, realism, return_lines=True, **extra
        )
        indexed_lines = {}
        for line in lines:
            indexed_lines.setdefault(line.get('page', 0), []).append(line)
        if defer_ink:
            pages = InkPages(pages)
            # Include caret/glyph metadata and layout options, not just ink.
            metadata = len(text) * 640 + len(lines) * 1500
            overhead = len(key[2]) * 2 + len(text) * 6
            if pages.cost + metadata + overhead > pages.MAX_BYTES * .8:
                indexed_lines = _PageRows(indexed_lines)
                metadata = indexed_lines.cost
            fits = pages.cost + metadata + overhead <= pages.MAX_BYTES
        else:
            fits = (len(lines) <= self.MAX_LINES and
                    sum(len(stroke) for page in pages for stroke in page) <= self.MAX_POINTS)
        if fits:
            alias = None
            if 'converged_spacing' in info:
                # The UI replaces the requested spacing with the measured
                # spacing. Both inputs produce exactly this layout.
                effective = settings[:2] + (info['converged_spacing'],) + settings[3:]
                alias = (text, effective, key[2], defer_ink)
            self.entry = _Entry(owner, font, key, pages, indexed_lines, secondary,
                                reuse.snapshot(lines) if reuse else None, alias)
        return pages, indexed_lines
