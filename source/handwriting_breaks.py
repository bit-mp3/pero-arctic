"""CJK breaks for handwritten text, with original source offsets.

Local tailoring of a subset of Unicode UAX #14 (LB13, LB14, LB21, LB23).
Explicit line breaks, formulas and the existing strikethrough notation remain
the responsibility of the document parser.
"""
import re
import unicodedata
from functools import lru_cache


_TOKEN = re.compile(r'\$[^$\n]+\$|\s+|[^\s$]+|\$')
_CJK = re.compile(r'[\u2e80-\u303f\u3040-\u30ff\u3100-\u31ff\u3400-\u9fff'
                  r'\uac00-\ud7af\uf900-\ufaff\uff01-\uff60\uff61-\uff9f'
                  r'\U00020000-\U000323af]')
_ALNUM = re.compile(r'[A-Za-z0-9Ａ-Ｚａ-ｚ０-９]')
_OPEN = frozenset('「『（【《〈［｛〔〖〘〚＜“‘«([{｢')
_CLOSE = frozenset('」』）】》〉］｝〕〗〙〛＞”’»)]}、。，．！？：；,.!?;:％%・…'
                   'ー々ゝゞヽヾぁぃぅぇぉっゃゅょゎゕゖァィゥェォッャュョヮヵヶ｡､｣︰︱～')
_INLINE_MATH = re.compile(r'\$[^$\n]+\$')
_IDEOGRAPHS = re.compile(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff\U00020000-\U000323af]')


def has_ideographs(text):
    return bool(_IDEOGRAPHS.search(text))


def word_lexicon(options,text=None):
    """Keep only a small, document-local prefix tree. No system dictionaries."""
    entries = options.get('cjk_terms') if isinstance(options,dict) else None
    root = {}
    if not isinstance(entries,list) or (text is not None and not has_ideographs(text)):
        return root
    for word in entries[:512]:
        if not isinstance(word,str) or not 2 <= len(word) <= 64 or not _IDEOGRAPHS.search(word):
            continue
        if not all(c.isalnum() or unicodedata.category(c).startswith('M') for c in word):
            continue
        node=root
        for ch in word:
            node=node.setdefault(ch,{})
        node[None]=True
    return root


def _word_end(token,start,lookup):
    """Longest complete matching term wins, including nested prefixes."""
    node,end=lookup,start
    for i in range(start,len(token)):
        node=node.get(token[i])
        if not node:
            break
        if None in node:
            end=i+1
    return end


@lru_cache(maxsize=2048)
def script_base(ch):
    """Only Unicode super/subscript equivalents of a *single* character."""
    parts = unicodedata.decomposition(ch).split()
    if len(parts) != 2 or parts[0] not in ('<super>', '<sub>'):
        return None
    return chr(int(parts[1],16)), parts[0] == '<super>'


def hard_wrap_units(token):
    """Keep 10⁻² and similar suffixes attached to the preceding character."""
    start = 0
    cjk = _CJK.search(token)
    for i in range(1,len(token)):
        if cjk and (token[i-1] in _OPEN or token[i] in _CLOSE or
                    unicodedata.category(token[i]).startswith('M')):
            continue
        if not script_base(token[i]):
            yield start,token[start:i]
            start=i
    if token:
        yield start,token[start:]


def protected_marks(unit):
    """Only keep punctuation attached on an impossibly narrow CJK line."""
    return len(unit)>1 and _CJK.search(unit) and (unit[0] in _OPEN or unit[-1] in _CLOSE)


def _chunks(token,lookup):
    start = 0
    word_end = _word_end(token,0,lookup) if lookup else 0
    for i in range(1, len(token)):
        if i<word_end:
            continue
        if lookup and token[i] in lookup:
            word_end = _word_end(token,i,lookup)
        before, after = token[i-1], token[i]
        if before in _OPEN or after in _CLOSE or script_base(after):
            continue
        if before == '\u200d' or after == '\u200d' or unicodedata.category(after) in {'Mn','Mc','Me'}:
            continue
        # ASCII, fullwidth and mixed alphanumeric runs like 24H stay together.
        if _ALNUM.fullmatch(before) and _ALNUM.fullmatch(after):
            continue
        if _CJK.fullmatch(before) or _CJK.fullmatch(after):
            yield token[start:i], start, i
            start = i
    yield token[start:], start, len(token)


def _tokens(paragraph,lookup,start,end):
    for match in _TOKEN.finditer(paragraph,start,end):
        raw = match.group()
        if raw[0] in '$~' or raw[-1] == '~' or not _CJK.search(raw):
            yield raw, match.start(), match.end()
            continue
        for token, left, right in _chunks(raw,lookup):
            yield token, match.start()+left, match.start()+right


def text_tokens(paragraph,lookup=None):
    start=0
    if '$' in paragraph and _CJK.search(paragraph):
        # A Chinese bracket and a closing comma belong to the same line
        # as the inline expression. Keep the formula's own source offsets.
        for match in _INLINE_MATH.finditer(paragraph):
            left,right=match.span()
            while left>start and paragraph[left-1] in _OPEN:
                left-=1
            while right<len(paragraph) and paragraph[right] in _CLOSE:
                right+=1
            if left==match.start() and right==match.end():
                continue
            yield from _tokens(paragraph,lookup,start,left)
            yield paragraph[left:right],left,right
            start=right
    yield from _tokens(paragraph,lookup,start,len(paragraph))


def document_index(lines_by_page):
    """Return UTF-16 locations without moving the editor or creating a print job."""
    pages, missing, anchors = [], [], []
    for page, lines in sorted(lines_by_page.items()):
        if not lines:
            continue
        starts = [line.get('char_start', 0) for line in lines]
        ends = [line.get('char_end', 0) for line in lines]
        pages.append([min(starts), max(ends), page])
        for line in lines:
            # A temporary invisible separator pins an explicit Markdown figure
            # preview to the actual paragraph. It is never saved or printed.
            if line.get('text') == '\u2063':
                anchors.append([line['char_start'],page,line['col'],line['y']])
            for run in line.get('glyph_ranges', ()):
                if run.get('missing'):
                    missing.append([run['source_start'], run['source_end'], page])
            for formula in line.get('formula_regions', ()):
                missing.extend([start,end,page] for start,end in formula.get('missing_ranges', ()))
    missing.sort()
    result=dict(success=True,pages=pages,missing=missing)
    if anchors:
        result['anchors']=anchors
    return result
