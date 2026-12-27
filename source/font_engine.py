"""
Font Engine for Plotter Application (Multi-Page & Double-Notebook Edition)
Provides single-stroke vector fonts, loads imported KX-02 gcodeFonts,
supports double notebook spread with fold/binding gap and red margins,
and splits text automatically across multiple pages.
"""

import os
import json
import math
import random
import re
import unicodedata
from bisect import bisect_right
from functools import lru_cache
from ink_studio import InkStudio, LineFlow, StrokeFinish, group as ink_group, _slots, ARROWS, arrow_glyph
from handwriting_breaks import hard_wrap_units, has_ideographs, protected_marks, text_tokens, word_lexicon
from ink_identity import decode_ids, ink_noise
from writing_styles import PLAIN, WritingStyles, append_rules, extend_rules
from page_geometry import NOTEBOOK_FOLD_MARGIN_MM
from typing import List, Dict, Any, Tuple, Optional, NamedTuple


class PaperGuides(NamedTuple):
    step: float
    start: float
    resume: Optional[float]


def paper_guides(page, realism, top, bottom):
    """Count physical rules before applying a writing stride, including at Y0."""
    row=page.get('first_rule',0)
    if type(row) is not int or not 0<=row<=2000:
        raise ValueError('Укажите номер линии на первом листе.')
    step=float(realism.get('_guide_step') or 0)
    if not step and not row:
        return None
    edge=float(realism.get('_guide_origin') or 0)
    # Older clients sent no pitch. For squared paper the origin is the cell size.
    pitch=float(realism.get('_guide_pitch',edge if page.get('squared') else step))
    if (not .001<=step<=500 or not .001<=pitch<=500 or not math.isfinite(edge)
            or min(abs(step-pitch),abs(step-2*pitch))>=.001
            or (page.get('squared') and abs(edge-pitch)>=.001)):
        raise ValueError('Шаг письма не совпадает с разметкой.')
    first=edge or pitch  # The top border at Y=0 is not a writing line.
    start=first+math.ceil((max(top,first)-first)/pitch-1e-8)*pitch
    resume=first+(row-1)*pitch if row else None
    if row and not top-.001<=resume<=bottom+.001:
        raise ValueError('Начальная строка выходит за поля или не совпадает с разметкой.')
    return PaperGuides(step,start,resume)


class _SpaceStop(NamedTuple):
    """Word boundary before the following ink and its first caret."""
    x: float
    stroke: int
    caret: int
    formula: int


def _spread_spaces(strokes, carets, regions, glyphs, rules, gaps, content_end, right):
    """Translate whole words after wrapping. Leave trailing spaces out of the measure."""
    gaps = [gap for gap in gaps if gap.x <= content_end and gap.stroke < len(strokes)]
    if not gaps:
        return None
    # Slanted letters and corrections can extend past the last advance width.
    ink_end = max((p[0] for i in range(gaps[0].stroke, len(strokes))
                   for p in strokes[i]), default=content_end)
    free = right-max(content_end, ink_end)
    if free < 0:
        # A selected variant can be slightly wider than the estimate used
        # by a soft hyphen. Recover that overhang from the spaces only.
        narrowest = min(gap.x-carets[gap.caret-1]['x'] for gap in gaps)
        if -free > len(gaps)*narrowest*.55:
            return None
    if abs(free) < .001:
        return 0.
    step = free/len(gaps)
    # The comparison view can share individual points with the finished glyph.
    # Make the translated copy before touching the physical paths.
    boundaries = None
    for glyph in glyphs:
        if 'original' in glyph:
            if boundaries is None:
                boundaries = [gap.stroke for gap in gaps]
            dx = step*bisect_right(boundaries,glyph['stroke_start'])
            glyph['original'] = [[[round(x+dx,3),y] for x,y in stroke] for stroke in glyph['original']]
    end = _SpaceStop(content_end,len(strokes),len(carets),len(regions))
    for i, gap in enumerate(gaps):
        stop = gaps[i+1] if i+1 < len(gaps) else end
        dx = step*(i+1)
        for index in range(gap.stroke,stop.stroke):
            for point in strokes[index]:
                point[0] = round(point[0]+dx,3)
        for pos in carets[gap.caret:stop.caret]:
            pos['x'] = round(min(right,pos['x']+dx),3)
        for region in regions[gap.formula:stop.formula]:
            region['x'] = round(region['x']+dx,3)
    # Rules are still spans here. Extend the actual underline or wave instead
    # of scaling its pitch, leaving holes or drawing extra strokes per word.
    ends = [gap.x for gap in gaps]
    for spans in rules.values():
        for span in spans:
            for i in (0,1):
                span[i] += step*bisect_right(ends,span[i])
    return free


def hyphenate_word_ru(word: str) -> List[str]:
    """
    Splits Russian words into natural syllables for notebook line wrapping.
    Leaves punctuation attached to start/end tokens.
    """
    vowels = set('аеёиоуыэюяАЕЁИОУЫЭЮЯ')
    
    # Strip trailing punctuation
    p_end = ""
    while word and word[-1] in ".,!?;:)\"\'%-":
        p_end = word[-1] + p_end
        word = word[:-1]
        
    p_start = ""
    while word and word[0] in "(\"\'«":
        p_start += word[0]
        word = word[1:]
        
    if len(word) < 4:
        return [p_start + word + p_end]
        
    v_idx = [i for i, c in enumerate(word) if c in vowels]
    if len(v_idx) < 2:
        return [p_start + word + p_end]
        
    splits = []
    for i in range(len(v_idx) - 1):
        v1 = v_idx[i]
        v2 = v_idx[i + 1]
        gap = v2 - v1 - 1
        if gap == 0:
            sp = v1 + 1
        elif gap == 1:
            sp = v1 + 1
        else:
            if word[v1 + 1] in 'ьъйЬЪЙ':
                sp = v1 + 2
            else:
                sp = v1 + 1 if (v2 - v1 == 2 and word[v1 + 1] in 'прстфхцчшщ') else (v1 + 2)
        if sp >= 2 and (len(word) - sp) >= 2:
            splits.append(sp)
            
    if not splits:
        return [p_start + word + p_end]
        
    result = []
    prev = 0
    for s in splits:
        if s > prev:
            result.append(word[prev:s])
            prev = s
    result.append(word[prev:])
    result[0] = p_start + result[0]
    result[-1] = result[-1] + p_end
    return result


def generate_strikethrough(x_start,x_end,baseline_y,font_size,style="wavy",rng=None,ink_bounds=None):
    rng=rng or random
    if x_end<=x_start:return []
    top,bottom=(ink_bounds[1],ink_bounds[3]) if ink_bounds else (baseline_y-font_size*.75,baseline_y)
    height=max(font_size*.4,bottom-top);mid=(top+bottom)/2
    left,right=x_start-.35,x_end+.35;width=right-left
    if style=='wavy':
        steps=max(8,int(width/.45));result=[]
        for level in (-.10,.10):
            result.append([[round(left+width*i/steps,3),round(mid+height*level+math.sin(i/steps*width*2.7)*height*.10+(rng.random()-.5)*.06,3)] for i in range(steps+1)])
        return result
    if style=='cross':
        cells=max(1,math.ceil(width/max(2,font_size*.65)));result=[]
        for i in range(cells):
            a=left+width*i/cells;b=left+width*(i+1)/cells
            result.extend([[[a,mid-height*.34],[b,mid+height*.34]],[[a,mid+height*.34],[b,mid-height*.34]]])
        return result
    if style=='double_slash':
        count=max(2,math.ceil(width/max(1.5,font_size*.45)))
        return [[[left+width*i/count,mid+height*.4],[left+width*(i+1)/count,mid-height*.4]] for i in range(count)]
    return [[[left,mid+height*.32],[right,mid-height*.32]],[[left,mid-height*.02],[right,mid-height*.02]]]


class FontEngine:
    @staticmethod
    def normalize_font(data):
        # Older clients saved {font: {...}, id: ...}; preserve that outer ID
        # so existing documents continue referring to the same saved font.
        if isinstance(data, dict) and isinstance(data.get('font'), dict):
            data = {**data['font'], **{k: v for k, v in data.items() if k != 'font'}}
        if not isinstance(data, dict) or not isinstance(data.get('glyphs'), dict):
            raise ValueError('В почерке отсутствует таблица символов')
        return data

    def __init__(self, fonts_dir: str = "fonts", user_fonts_dir: str = "user_fonts"):
        self.fonts_dir = fonts_dir
        self.user_fonts_dir = user_fonts_dir
        self.fonts: Dict[str, Dict[str, Any]] = {}
        self._font_files = {}
        self.load_all_fonts()

    def load_all_fonts(self):
        """Loads all built-in, imported, and user font JSON files."""
        loaded = {}
        fonts = {}
        for folder, is_user in ((self.fonts_dir, False), (self.user_fonts_dir, True)):
            if not os.path.isdir(folder):
                continue
            for entry in os.scandir(folder):
                if not entry.name.endswith('.json'):
                    continue
                try:
                    signature = self._file_signature(entry.stat())
                    previous = self._font_files.get((entry.path, is_user))
                    if previous is not None and previous[0] == signature:
                        _, font_id, data = previous
                    else:
                        with open(entry.path, encoding='utf-8') as file:
                            data = self.normalize_font(json.load(file))
                        font_id = data.get('id', os.path.splitext(entry.name)[0])
                        if is_user:
                            data['is_user'] = True
                    loaded[entry.path, is_user] = (signature, font_id, data)
                    fonts[font_id] = data
                except Exception as error:
                    print(f"Error loading font {entry.name}: {error}")
        self.fonts = fonts
        self._font_files = loaded

    @staticmethod
    def _file_signature(info):
        return info.st_mtime_ns, info.st_ctime_ns, info.st_size

    def save_user_font(self, font_data: Dict[str, Any]) -> str:
        font_data = self.normalize_font(font_data)
        font_id = font_data.get("id") or "user_" + str(int(math.floor(random.random() * 100000)))
        if not isinstance(font_id, str) or not re.fullmatch(r'[\w-]+', font_id):
            raise ValueError('Недопустимое имя файла почерка')
        font_data["id"] = font_id
        font_data["is_user"] = True
        os.makedirs(self.user_fonts_dir, exist_ok=True)
        fpath = os.path.join(self.user_fonts_dir, f"{font_id}.json")
        import tempfile
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.user_fonts_dir, suffix='.tmp', delete=False) as f:
                temporary = f.name
                json.dump(font_data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary, fpath)
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)
        self.fonts[font_id] = font_data
        self._font_files[fpath, True] = (self._file_signature(os.stat(fpath)), font_id, font_data)
        return font_id

    def list_fonts(self) -> List[Dict[str, Any]]:
        name_map = {}
        res = []
        for fid, f in self.fonts.items():
            fname = name_map.get(fid) or f.get("name") or fid
            if "\ufffd" in str(fname):
                fname = name_map.get(fid, fid)
            res.append({
                "id": fid,
                "name": fname,
                "author": f.get("author", "KX-02"),
                "is_user": f.get("is_user", False),
                "glyph_count": len(f.get("glyphs", {}))
            })
        res.sort(key=lambda f: (not f["is_user"], f["name"].casefold() if f["is_user"] else f["id"]))
        return res

    def get_font(self, font_id: str) -> Optional[Dict[str, Any]]:
        if font_id in ("handwriting_cyr", "default"):
            if "font_01" in self.fonts:
                return self.fonts["font_01"]
        if font_id in self.fonts:
            return self.fonts[font_id]
        # Fallback to any font with Russian glyphs
        for f in self.fonts.values():
            if 'а' in f.get('glyphs', {}):
                return f
        return list(self.fonts.values())[0] if self.fonts else None

    def layout_text_pages(
        self,
        text: str,
        font_id: str,
        font_size_mm: float,
        line_spacing_mm: float,
        page_width_mm: float,
        page_height_mm: float,
        margin_left_mm: float,
        margin_top_mm: float,
        margin_right_mm: float,
        margin_bottom_mm: float,
        is_double_page: bool,
        obstacles: List[Dict[str, float]],
        humanize_params: Dict[str, float],
        realism_params: Optional[Dict[str, Any]] = None,
        return_lines: bool = False,
        *, reuse=None, defer_ink=False, layout_info=None
    ) -> Any:
        options = dict(realism_params or {}) if isinstance(realism_params,dict) else {}
        options['_ink_origins'] = decode_ids(text,options.get('ink_ids'))
        options.setdefault('_layout_seed',int(options.get('layout_seed',1777)))
        guide_step=float(options.get('_guide_step',0) or 0)
        if not math.isfinite(guide_step) or not .001<=guide_step<=500:guide_step=0
        if guide_step:
            options['compact_lines']=False
            line_spacing_mm=guide_step

        def layout(step):
            return self._layout_text_pages(text,font_id,font_size_mm,step,page_width_mm,page_height_mm,
                margin_left_mm,margin_top_mm,margin_right_mm,margin_bottom_mm,is_double_page,
                obstacles,humanize_params,options,return_lines=True,reuse=reuse,defer_ink=defer_ink)
        if options.get('compact_lines'):
            from line_compaction import compact
            options['_layout_seed']=int(options.get('compact_seed',1777))
            options['_formula_spacing']=float(options.get('compact_formula_spacing',line_spacing_mm))
            from page_ink import draw_paths
            pages,lines=compact(layout,line_spacing_mm,font_size_mm,options.get('compact_gap_mm',.8),
                                resolve=draw_paths if defer_ink else None, info=layout_info)
        else:
            pages,lines=layout(line_spacing_mm)
        if any(ord(ch)>0xffff for ch in text):
            offsets=[0]
            for ch in text:offsets.append(offsets[-1]+(2 if ord(ch)>0xffff else 1))
            def utf16(index):return offsets[max(0,min(len(text),int(index)))]
            for line in lines:
                for key in ('char_start','char_end'):line[key]=utf16(line[key])
                for caret in line.get('caret_positions',[]):caret['index']=utf16(caret['index'])
                for run in line.get('glyph_ranges',[]):
                    for key in ('source_start','source_end'):run[key]=utf16(run[key])
                for region in line.get('formula_regions',[]):
                    for key in ('source_start','source_end','expr_start','expr_end'):region[key]=utf16(region[key])
                    if 'missing_ranges' in region:
                        region['missing_ranges'] = [[utf16(a),utf16(b)] for a,b in region['missing_ranges']]
        return (pages,lines) if return_lines else pages

    def _layout_text_pages(
        self,
        text: str,
        font_id: str,
        font_size_mm: float,
        line_spacing_mm: float,
        page_width_mm: float,
        page_height_mm: float,
        margin_left_mm: float,
        margin_top_mm: float,
        margin_right_mm: float,
        margin_bottom_mm: float,
        is_double_page: bool,
        obstacles: List[Dict[str, float]],
        humanize_params: Dict[str, float],
        realism_params: Optional[Dict[str, Any]] = None,
        return_lines: bool = False,
        *, reuse=None, defer_ink=False
    ) -> Any:
        """
        Word-like Realistic Layout Engine with:
        - Alternating multi-variant glyphs (no identical duplicate characters in a row)
        - Russian syllable hyphenation with neat line-end hyphens
        - School/University paragraph indents (красная строка)
        - Hand-drawn strikethroughs (~struck word~) and human error simulation
        - Image obstacle avoidance & multi-page pagination
        """
        font = self.get_font(font_id)
        if not font:
            if return_lines:
                return [[]], []
            return [[]]
            
        glyphs = font.get("glyphs", {})
        cap_h = font.get("cap_height", 20.0)
        scale = font_size_mm / max(1.0, cap_h)
        from handwriting_effects import placed_point, stroke as effect_stroke
        from page_ink import Letter, Connection, Placement
        from cursive_links import anchor
        
        if isinstance(humanize_params, (int, float)):
            scale_h = float(humanize_params)
            humanize_params = {
                "jitter_x": scale_h,
                "jitter_y": scale_h,
                "jitter_rot": scale_h,
                "jitter_size": scale_h,
                "waviness": scale_h
            }
        elif not isinstance(humanize_params, dict):
            humanize_params = {}

        j_x = humanize_params.get("jitter_x", 0.0) * 0.4
        j_y = humanize_params.get("jitter_y", 0.0) * 0.4
        j_rot = humanize_params.get("jitter_rot", 0.0) * 0.18
        j_size = humanize_params.get("jitter_size", 0.0) * 0.12
        waviness = humanize_params.get("waviness", 0.0) * 0.35
        from rust_trajectory import GlyphStrokes, GlyphTransform, glyph_transform
        transform_glyph = glyph_transform()
        prepared_glyphs = {}
        raw_joins = {}

        def glyph_joins(glyph):
            # Validate unplaced connection handles once per actual variant.
            # Their final transform still belongs to the individual letter.
            key=id(glyph)
            if key not in raw_joins:
                raw_joins[key]=(anchor(glyph,'join_in',tuple),anchor(glyph,'join_out',tuple))
            return raw_joins[key]

        slant = math.tan(math.radians(max(-45, min(45, float(humanize_params.get('slant_degrees', 0))))))
        amplitude = max(0, float(humanize_params.get('waviness', 0))) * cap_h * .012
        
        # Realism parameters
        if not isinstance(realism_params, dict):
            realism_params = {}
        humanize_params={**humanize_params,'variant_cycle':int(realism_params.get('variant_cycle',0))}
        faces = WritingStyles(text, realism_params.get('paragraph_styles'))
        cjk = has_ideographs(text)
        lexicon = word_lexicon(realism_params.get('ink_studio')) if cjk else {}
        identities = realism_params.get('_ink_origins')
        studio = InkStudio(font, self.fonts, text, realism_params, bool(faces.faces or cjk),identities)
        flow = LineFlow.create(realism_params)
        finish = StrokeFinish.create(realism_params)
        if studio.active:
            humanize_params['_ink_schedule'] = studio
        paragraphs = text.split("\n")
        paragraph_styles = realism_params.get('paragraph_styles', [])
        compact_mode = bool(realism_params.get('compact_lines'))
        # A continuation after a page/column break needs the same headroom
        # as the first line. Reserve it once, also across consecutive headings.
        heights = {}
        if faces.heights or any(ratio > 1 for ratio in studio.sizes.values()):
            at = 0
            for idx, part in enumerate(paragraphs):
                factor = max((studio.sizes[ink_group(c)] * faces.at(at+j).scale
                              for j,c in enumerate(part) if not c.isspace()),default=1.)
                if factor > 1:
                    heights[idx] = font_size_mm * factor
                at += len(part)+1
            if compact_mode:
                # Skipped blank paragraphs consume no advance.
                for idx in range(len(paragraphs)-2,-1,-1):
                    if idx+1 not in heights or paragraphs[idx].strip():
                        continue
                    style = paragraph_styles[idx] if isinstance(paragraph_styles,list) and idx<len(paragraph_styles) else {}
                    if not isinstance(style,dict) or not style.get('horizontal_rule'):
                        heights[idx] = heights[idx+1]
        italic_angle = max(-45., min(45., float(humanize_params.get('slant_degrees', 0))+13.))
        italic_slant = math.tan(math.radians(italic_angle))
        line_rules = {'underline':[], 'strike':[], 'wavy':[]}
        fixed_rules = []
        row_size = font_size_mm
        rng = random.Random(realism_params['_layout_seed']) if '_layout_seed' in realism_params else random
        paragraph_indent = float(realism_params.get("paragraph_indent", 15.0))
        hyphenation_enabled = bool(realism_params.get("hyphenation", True))
        error_rate = float(realism_params.get("error_rate", 0.0)) if realism_params.get("natural_typos",True) else 0.0
        strikethrough_style = str(realism_params.get("strikethrough_style", "wavy"))
        left_jitter = float(realism_params.get("left_jitter", 0.0))
        start_drift=max(0.0,min(6.0,float(realism_params.get("line_start_drift_mm",0.0))))
        spacing_variation = max(0.0, float(realism_params.get("spacing_variation", 0.0)))
        line_waviness = float(realism_params.get("line_waviness", 0.0))
        curve_up = max(0.0, float(realism_params.get("line_curve_up_mm", 0.0)))
        curve_down = max(0.0, float(realism_params.get("line_curve_down_mm", 0.0)))
        
        guide_step=float(realism_params.get('_guide_step',0) or 0)
        if not math.isfinite(guide_step) or not .001<=guide_step<=500:guide_step=0
        guide_origin=float(realism_params.get('_guide_origin',0) or 0)
        if not math.isfinite(guide_origin):guide_origin=0
        first_rule=realism_params.get('_first_rule_mm')
        def guide_y(value):
            # A partly written notebook may start at an even cell even when
            # writing every other row. Resume the normal phase on the next leaf.
            origin=first_rule if first_rule and not pages and not cur_col_idx else guide_origin
            return origin+math.ceil((max(value,origin)-origin)/guide_step-1e-8)*guide_step if guide_step else value
        def first_baseline(size=font_size_mm):
            if not guide_step:return margin_top_mm+size
            y=guide_y(margin_top_mm)
            # At paper coordinate zero the border is not a usable writing rule.
            return guide_y(guide_step) if y<=0 else y
        if guide_step:
            j_y=0
            line_waviness=0
            curve_up = curve_down = 0.0

        # Columns definition
        if is_double_page:
            center_x = page_width_mm / 2.0
            fold_gap = NOTEBOOK_FOLD_MARGIN_MM
            columns = [
                {"min_x": margin_left_mm, "max_x": center_x - fold_gap},
                {"min_x": center_x + fold_gap, "max_x": page_width_mm - margin_right_mm}
            ]
        else:
            columns = [
                {"min_x": margin_left_mm, "max_x": page_width_mm - margin_right_mm}
            ]
        normal_columns = columns
        quote_columns = [dict(col,min_x=col['min_x']+min(5.,max(0.,col['max_x']-col['min_x'])*.22))
                         for col in columns]
        quote_path = None
            
        pages: List[List[List[List[float]]]] = []
        cur_page_strokes: List[List[List[float]]] = []
        
        cur_col_idx = 0
        cur_x = columns[cur_col_idx]["min_x"]
        cur_y = first_baseline(heights.get(0,font_size_mm))
        max_y = page_height_mm - margin_bottom_mm
        
        last_char = ""
        last_var_idx = 0

        lines_info: List[Dict[str, Any]] = []
        cur_line_start_x = cur_x
        cur_line_words: List[str] = []
        cur_line_char_start = 0
        cur_line_char_end = 0

        active_style = {}
        line_stroke_start = 0
        caret_positions = []
        line_align_enabled = True
        line_content_end = cur_x
        line_spaces = []
        line_glyph_ranges=[]
        line_formula_regions=[]
        line_missing_glyphs = {}
        line_font_height=font_size_mm

        def drift_start(base, col, indented=False):
            if not (start_drift or flow) or active_style.get('align','left')!='left':
                return base
            # Slow, repeatable drift across rows; never alter a glyph or its size.
            row=len(lines_info)
            wave=.5+.34*math.sin(row*.57+.9)+.16*math.sin(row*.19+1.7)
            shift=start_drift*(wave-(.5 if indented else 0))
            if flow:
                shift += flow.start(row,font_size_mm,indented)
            return max(col['min_x'],min(col['max_x']-1,base+shift))

        def mark_caret(index):
            nonlocal cur_line_char_start, cur_line_char_end
            if not caret_positions:
                cur_line_char_start = index
            caret_positions.append({'index': index, 'x': round(cur_x, 3)})
            cur_line_char_end = index

        def advance_line(min_step=0, rendered_alignment=None, *, paragraph_end=False, wrapped_hyphen=False):
            nonlocal cur_x, cur_y, cur_col_idx, cur_page_strokes
            nonlocal cur_line_start_x, cur_line_words, cur_line_char_start, cur_line_char_end
            nonlocal quote_path
            
            nonlocal line_stroke_start, caret_positions, line_align_enabled, line_content_end, line_formula_regions, line_font_height, line_glyph_ranges, line_missing_glyphs
            if cjk and line_formula_regions:
                # Math has synthetic operators but no fallback Han alphabet.
                # A font's '?' must never make a missing ideograph printable.
                for region in line_formula_regions:
                    first = max(region['expr_start'],cur_line_char_start)
                    last = min(region['expr_end'],cur_line_char_end)
                    for i in range(first,last):
                        ch=text[i]
                        if has_ideographs(ch) and not studio.choose(ch,i).drawn:
                            line_missing_glyphs[ch] = None
                            region.setdefault('missing_ranges',[]).append([i,i+1])
            alignment = active_style.get('align', 'left') if line_align_enabled else 'left'
            justified = False
            if (alignment=='justify' and line_spaces and not paragraph_end and
                    cur_line_char_end < visible_end):
                # Respect the printable part of the row. If ink is already
                # split around an object, keep both existing segments intact.
                edge = columns[cur_col_idx]['max_x']
                block = get_collision(cur_line_start_x,cur_y,edge-cur_line_start_x,row_size)
                if block:
                    edge = min(edge,block['x']-block.get('wrap_margin',3.)-.2)
                    block = get_collision(cur_line_start_x,cur_y,edge-cur_line_start_x,row_size)
                if not block and (edge==columns[cur_col_idx]['max_x'] or edge>=line_content_end):
                    extra = _spread_spaces(cur_page_strokes,caret_positions,line_formula_regions,
                                            line_glyph_ranges,line_rules,line_spaces,line_content_end,edge)
                    if extra is not None:
                        line_content_end += extra
                        cur_x = min(edge,cur_x+extra)
                        justified = True
            line_spaces.clear()
            if line_rules['underline'] or line_rules['strike'] or line_rules['wavy']:
                append_rules(cur_page_strokes, line_rules, cur_y, page_height_mm,
                             line_content_end if justified or alignment in ('center','right') else None)
            if active_style.get('quote') and columns is normal_columns and cur_line_words:
                rail = max(columns[cur_col_idx]['min_x'], cur_line_start_x-2)
                fixed_rules.append(len(cur_page_strokes))
                cur_page_strokes.append([[rail,cur_y-line_font_height*.87],[rail,cur_y+line_font_height*.1]])
            if alignment in ('center', 'right') and cur_line_words:
                col = columns[cur_col_idx]
                width = max(0, line_content_end - cur_line_start_x)
                desired = col['min_x'] + max(0, col['max_x']-col['min_x']-width) * (0.5 if alignment == 'center' else 1.0)
                shift = desired - cur_line_start_x
                if not get_collision(desired, cur_y, width, row_size):
                    for stroke in cur_page_strokes[line_stroke_start:]:
                        if isinstance(stroke, Placement):
                            stroke.shift = shift
                            continue
                        for point in stroke:
                            point[0] = round(point[0] + shift, 3)
                    for region in line_formula_regions:
                        region['x']=round(region['x']+shift,3)
                    for pos in caret_positions:
                        pos['x'] = round(pos['x'] + shift, 3)
                    cur_line_start_x += shift
                    cur_x += shift
            if line_align_enabled and cur_x > cur_line_start_x and (curve_up or curve_down):
                width = cur_x - cur_line_start_x

                def curve_offset(x, cur_line_start_x=cur_line_start_x, width=width):
                    fraction = max(0.0, min(1.0, (x - cur_line_start_x) / width))
                    wave = math.sin(2 * math.pi * fraction)
                    return wave * (curve_down if wave >= 0 else curve_up)

                formula_offsets = {}
                for region in line_formula_regions:
                    offset = curve_offset(region['x'] + region['width'] / 2)
                    region['y'] = round(region['y'] + offset, 3)
                    region['baseline'] = round(region['baseline'] + offset, 3)
                    for index in range(region['stroke_start'], region['stroke_end']):
                        formula_offsets[index] = offset
                for index in range(line_stroke_start, len(cur_page_strokes)):
                    offset = formula_offsets.get(index)
                    if isinstance(cur_page_strokes[index], Placement):
                        cur_page_strokes[index].bend = curve_offset
                        continue
                    for point in cur_page_strokes[index]:
                        point[1] = round(point[1] + (curve_offset(point[0]) if offset is None else offset), 3)
            line_txt = ''.join(cur_line_words)
            new_rail = False
            if columns is quote_columns and line_txt.strip():
                # The rail belongs to the margin. It must not move when ink
                # is centered, indented, slanted, or moved around an image.
                left = normal_columns[cur_col_idx]['min_x']
                x = round(left+min(.9,(columns[cur_col_idx]['min_x']-left)*.18),3)
                top = round(max(0.,cur_y-line_font_height*.87),3)
                bottom = round(min(page_height_mm,cur_y+line_font_height*.10),3)
                key = len(pages),cur_col_idx
                if bottom<=top or get_collision(x,bottom,0,bottom-top):
                    quote_path = None
                elif (quote_path and quote_path[0]==key and
                      not get_collision(x,bottom,0,max(0.,bottom-quote_path[1][-1][1]))):
                    quote_path[1][-1][1] = max(bottom,quote_path[1][-1][1])
                else:
                    fixed_rules.append(len(cur_page_strokes))
                    rail = [[x,top],[x,bottom]]
                    cur_page_strokes.append(rail)
                    quote_path = key,rail
                    new_rail = True
            lines_info.append({
                "page": len(pages),
                "col": cur_col_idx,
                "y": round(cur_y, 2),
                "font_size": line_font_height,
                "text_font_size": font_size_mm,
                "line_spacing": line_spacing_mm,
                "x_start": round(cur_line_start_x, 2),
                "x_end": round(max(cur_line_start_x, cur_x), 2),
                "char_start": cur_line_char_start,
                "char_end": max(cur_line_char_start, cur_line_char_end),
                "text": line_txt,
                "caret_positions": caret_positions,
                "formula_regions": line_formula_regions,
                "glyph_ranges": line_glyph_ranges,
                "stroke_start": line_stroke_start,
                "stroke_end": len(cur_page_strokes),
                "alignment": rendered_alignment or alignment
            })
            if justified:
                lines_info[-1]['justified'] = True
            if wrapped_hyphen and alignment=='justify':
                lines_info[-1]['wrap_hyphen'] = True
            if line_missing_glyphs:
                lines_info[-1]["missing_glyphs"] = list(line_missing_glyphs)
            if fixed_rules:
                lines_info[-1]["fixed_rules"] = list(fixed_rules)
                if new_rail:
                    lines_info[-1]["quote_line"] = True
                fixed_rules.clear()
            cur_line_words = []
            
            next_size = heights.get(para_index+1,font_size_mm) if paragraph_end else row_size
            if not guide_step and (row_size > font_size_mm or next_size > font_size_mm):
                min_step = max(min_step,next_size + row_size*.12)
            cur_y = guide_y(cur_y + max(line_spacing_mm,min_step))
            if cur_y > max_y:
                cur_col_idx += 1
                if cur_col_idx < len(columns):
                    cur_x = columns[cur_col_idx]["min_x"]
                    cur_y = first_baseline(next_size)
                else:
                    pages.append(cur_page_strokes)
                    cur_page_strokes = []
                    cur_col_idx = 0
                    cur_x = columns[0]["min_x"]
                    cur_y = first_baseline(next_size)
            else:
                base_x = columns[cur_col_idx]["min_x"]
                cur_x = base_x
                # Natural left margin jitter: 65% of the time apply slight variation, 35% leave crisp
                if start_drift or flow:
                    cur_x=drift_start(base_x,columns[cur_col_idx])
                if left_jitter > 0 and rng.random() < 0.65:
                    shift = (rng.random() - 0.5) * 2.0 * left_jitter
                    if active_style.get('align')!='justify':
                        cur_x = min(columns[cur_col_idx]['max_x'] - 1, max(base_x, cur_x + shift))
                
            cur_line_start_x = cur_x
            cur_line_char_start = cur_line_char_end
            line_stroke_start = len(cur_page_strokes)
            caret_positions = []
            line_content_end = cur_x
            line_align_enabled = True
            line_glyph_ranges=[]
            line_formula_regions=[]
            line_missing_glyphs = {}
            line_font_height=row_size

        def get_collision(tx, ty, tw, th):
            for obs in obstacles:
                if obs.get("page", len(pages)) != len(pages):
                    continue
                ox = obs["x"] - obs.get("wrap_margin", 3.0)
                oy = obs["y"] - obs.get("wrap_margin", 3.0)
                ow = obs["width"] + obs.get("wrap_margin", 3.0) * 2
                oh = obs["height"] + obs.get("wrap_margin", 3.0) * 2
                if not (tx + tw < ox or tx > ox + ow or ty < oy or ty - th > oy + oh):
                    return obs
            return None

        variant_bags={}
        previous_variants={}

        @lru_cache(maxsize=2048)
        def glyph_choices(ch: str):
            own = glyphs.get(ch)
            base = own or glyphs.get("?") or {"width": 10.0, "strokes": []}
            drawn = tuple(_slots(glyphs, ch)[0].values())
            if drawn:
                return drawn, True
            if ch in ARROWS:
                sign=arrow_glyph(glyphs,ch,cap_h)
                if sign:
                    return (sign,),True
            fallback = tuple(_slots(glyphs, '?')[0].values()) if not own else ()
            return (fallback or (base,), False)

        def pick_glyph(ch: str):
            nonlocal last_char, last_var_idx
            variants, drawn = glyph_choices(ch)
            if len(variants) > 1:
                bag=variant_bags.get(ch,[])
                if not bag:
                    bag=list(range(len(variants)));rng.shuffle(bag)
                    if len(bag)>1 and bag[-1]==previous_variants.get(ch):bag[0],bag[-1]=bag[-1],bag[0]
                    variant_bags[ch]=bag
                v_idx=bag.pop();previous_variants[ch]=v_idx
                v_idx=(v_idx+int(realism_params.get('variant_cycle',0)))%len(variants)
                chosen_glyph = variants[v_idx]
            else:
                chosen_glyph = variants[0]
                v_idx = 1 if (ch == last_char and last_var_idx == 0) else rng.choice([0, 1, 2])
                
            last_char = ch
            last_var_idx = v_idx
            return chosen_glyph, v_idx, drawn

        lowercase_scales = {}

        def letter_scale(ch: str, glyph: dict, source_font=font) -> float:
            # Some imported fonts store lowercase outlines at full capital height.
            # Match the handwriting preview without changing saved glyph geometry.
            if source_font.get('native_lowercase') or glyph.get('native_lowercase') or not ch.islower():
                return 1.0
            strokes = glyph.get("strokes")
            if not strokes:
                return 1.0
            key = id(glyph)
            if key in lowercase_scales:
                return lowercase_scales[key]
            top = max((pt[1] for stroke in strokes for pt in stroke
                       if isinstance(pt, (list, tuple)) and len(pt) >= 2), default=0.0)
            factor = 0.62 if top > source_font.get('cap_height', 20.) * 0.75 else 1.0
            lowercase_scales[key] = factor
            return factor

        @lru_cache(maxsize=2048)
        def is_format_character(ch: str) -> bool:
            code = ord(ch)
            return (unicodedata.category(ch) in {"Cc", "Cf", "Cs"}
                    or 0xFE00 <= code <= 0xFE0F or 0xE0100 <= code <= 0xE01EF)

        # A word is measured before it is drawn. Reuse its exact choices,
        # including mixed fonts and deformations, across the two passes.
        planned_glyph = lru_cache(maxsize=2048)(studio.choose)

        @lru_cache(maxsize=2048)
        def measure_string_width(s: str, source_start=None) -> float:
            w = 0.0
            for offset, c in enumerate(s):
                if is_format_character(c):
                    continue
                if studio.active and not c.isspace():
                    planned = planned_glyph(c, source_start + offset if source_start is not None else -1)
                    style = faces.at(source_start+offset) if source_start is not None else PLAIN
                    factor = planned.scale * letter_scale(c, planned.glyph, planned.font) * style.scale
                    width_mod = 1.03 if planned.variant == 1 else .97 if planned.variant == 2 else 1.
                    w += planned.glyph.get("width", 10.) * scale * factor * width_mod
                    continue
                g = glyph_choices(c)[0][0] if c in ARROWS else glyphs.get(c) or glyphs.get("?") or {"width": 10.0}
                w += g["width"] * scale * letter_scale(c, g)
            return w

        def render_letters(s: str, is_strikethrough: bool = False, source_start=None, cluster_scale=1.):
            nonlocal cur_x, cur_y, cur_page_strokes
            w_start_x = cur_x
            word_stroke_start=len(cur_page_strokes)
            previous_exit = None
            # Measuring justified rows and fitting strikes require actual
            # contours. Other rows can retain their placements until drawn.
            delayed = (defer_ink and not finish and not is_strikethrough
                       and active_style.get('align', 'left') != 'justify')
            stable = identities is not None and source_start is not None and 0<=source_start<=len(text)-len(s)
            if flow:
                col = columns[cur_col_idx]
                row_slant, row_height, lift, incline = flow.word(
                    len(lines_info), cur_x-col['min_x'], font_size_mm, guide_step)
                flow_group = None
                span = max(8,int((col['max_x']-col['min_x'])/max(.1,font_size_mm*.45)))
                room_below = max(0.,max_y-cur_y)
            for letter_index, ch in enumerate(s):
                if source_start is not None:
                    mark_caret(source_start + letter_index)
                if is_format_character(ch):
                    continue
                if flow:
                    # Preserve the slant and height of a short group of IDs
                    # across reflow, including an insertion inside a word.
                    # Its baseline still follows the physical line or guide.
                    group = identities[source_start+letter_index]//6 if stable else -1
                    if group != flow_group:
                        flow_group = group
                        angle_delta, live_height = row_slant, row_height
                        if stable:
                            row,position = divmod(group*6,span)
                            angle_delta,live_height,_,_ = flow.word(
                                row,position*font_size_mm*.45,font_size_mm,guide_step)
                        # Fade outward lean near the paper edge. The baseline
                        # does not rotate, so y=0 stays on a ruled guide.
                        excess = max(0.,col['max_x']-w_start_x-measure_string_width(s,source_start if studio.active else None)) \
                            if angle_delta>0 else max(0.,w_start_x-col['min_x'])
                        angle_delta *= min(1.,excess/max(.1,row_size*.15))
                        word_angle = max(-45.,min(45.,float(humanize_params.get('slant_degrees',0))+angle_delta))
                        word_slant = math.tan(math.radians(word_angle))
                        word_italic_slant = math.tan(math.radians(min(45., word_angle+13.)))
                        room_above = max(0.,cur_y-margin_top_mm-row_size)
                        live_height = min(live_height,1.+room_above/row_size)
                        room_above = max(0., room_above-row_size*max(0.,live_height-1))
                glyph_stroke_start=len(cur_page_strokes)
                style = faces.at(source_start+letter_index) if faces.faces and source_start is not None else PLAIN
                if studio.active:
                    planned = planned_glyph(ch, source_start + letter_index if source_start is not None else -1)
                    glyph, v_idx, drawn = planned.glyph, planned.variant, planned.drawn
                    source_font = planned.font
                    case_scale = planned.scale * letter_scale(ch, glyph, source_font) * style.scale
                else:
                    glyph, v_idx, drawn = pick_glyph(ch)
                    source_font = font
                    case_scale = letter_scale(ch, glyph)
                case_scale *= cluster_scale
                if not drawn:
                    line_missing_glyphs[ch] = None
                gw = glyph.get("width", 10.) * scale * case_scale
                
                # Procedural micro-variation if single-variant font
                var_scale_x = 1.0
                var_scale_y = 1.0
                var_slant = 0.0
                if v_idx == 1:
                    var_scale_x = 1.03
                    var_slant = 0.02
                elif v_idx == 2:
                    var_scale_x = 0.97
                    var_scale_y = 1.02
                    var_slant = -0.02
                    
                if stable:
                    identity = identities[source_start+letter_index]
                    noise = ink_noise(identity,studio.seed)
                    gx_jitter = ((noise & 4095)/4096 - .5) * j_x
                    gy_jitter = (((noise>>12) & 4095)/4096 - .5) * j_y
                    g_angle = (((noise>>24) & 4095)/4096 - .5) * j_rot + var_slant
                    g_scale_mod = 1. + (((noise>>36) & 4095)/4096 - .5) * j_size
                    advance_jitter = ((noise>>48)/65536 - .5) * (j_x * .4)
                    effect_phase = (noise & 65535) * (math.tau / 65536)
                else:
                    gx_jitter = (rng.random() - 0.5) * j_x
                    gy_jitter = (rng.random() - 0.5) * j_y
                    g_angle = (rng.random() - 0.5) * j_rot + var_slant
                    g_scale_mod = (1.0 + (rng.random() - 0.5) * j_size)
                    advance_jitter = (rng.random() - 0.5) * (j_x * 0.4)
                    effect_phase=(source_start or 0)+letter_index*.73
                # Natural line curvature: gentle continuous sine/cosine waves across the sheet
                wave_val = (math.sin(cur_x * 0.045+cur_y*.08) * 0.7 + math.cos(cur_x * 0.018+cur_y*.035) * 0.4) * .35 * line_waviness
                gy_jitter += wave_val
                if flow and not guide_step:
                    drift = lift + incline*min(cur_x-w_start_x,font_size_mm*4)
                    gy_jitter += max(-room_above,min(room_below,drift))
                if guide_step:g_angle=0
                actual_scale_x = scale * case_scale * g_scale_mod * var_scale_x
                actual_scale_y = scale * case_scale * g_scale_mod * var_scale_y
                if flow:
                    actual_scale_y *= live_height
                rotate = abs(g_angle) > 0.001
                cos_angle, sin_angle = (math.cos(g_angle), math.sin(g_angle)) if rotate else (1.0, 0.0)
                glyph_slant = italic_slant if style.italic else slant
                if flow:
                    glyph_slant = word_italic_slant if style.italic else word_slant
                geometry = GlyphTransform(cur_x, cur_y, gx_jitter, gy_jitter, actual_scale_x,
                    actual_scale_y, glyph_slant, amplitude, effect_phase, cap_h, cos_angle, sin_angle,
                    rotate, bool(guide_step))
                connected = ch.isalpha() and glyph.get('connections_enabled', source_font.get('cursive_enabled', False))
                if connected:
                    entry, exit_anchor = glyph_joins(glyph)
                    if previous_exit and entry:
                        link = Connection(previous_exit, (entry, geometry))
                        cur_page_strokes.append(link if delayed else link.draw())
                glyph_ink_start = len(cur_page_strokes)
                previous_exit = ((exit_anchor, geometry)
                                 if connected and exit_anchor and letter_index+1 < len(s) else None)

                strokes = glyph.get('strokes', ())
                if transform_glyph is not None and strokes:
                    key = id(glyph)
                    if key not in prepared_glyphs:
                        prepared_glyphs[key] = GlyphStrokes(strokes, cap_h, bool(waviness))
                    template = prepared_glyphs[key]
                    if delayed and not style.bold:
                        cur_page_strokes.extend([Letter(template, geometry)] * len(template.ends))
                    else:
                        cur_page_strokes.extend(template.apply(transform_glyph, geometry))
                elif delayed and not style.bold and strokes:
                    cur_page_strokes.extend([Letter(strokes, geometry)] * sum(bool(path) for path in strokes))
                else:
                    for stroke in strokes:
                        if stroke:
                            cur_page_strokes.append(effect_stroke(stroke, lambda p: placed_point(p, geometry),
                                                                  cap_h, bool(waviness)))
                changed = None
                if finish and drawn and source_start is not None and ch.isalpha():
                    index = source_start+letter_index
                    if (0 <= index < len(text) and text[index] == ch and
                            (index+1 == len(text) or not unicodedata.category(text[index+1]).startswith('M'))):
                        # The entry from a previous letter precedes this span.
                        # Keep the whole exit if another letter may need it.
                        original = cur_page_strokes[glyph_ink_start:]
                        links_forward = previous_exit is not None and s[letter_index+1].isalpha()
                        changed = finish.apply(ch, original, cur_y+gy_jitter,
                                               identity if stable else index, links_forward)
                        if changed:
                            cur_page_strokes[glyph_ink_start:] = changed[0]
                if style.bold:
                    # A second pen pass is visible on the real device as well.
                    offset = max(.08,min(.18,font_size_mm*style.scale*.02))
                    for path in reversed(cur_page_strokes[glyph_ink_start:]):
                        cur_page_strokes.append([[round(x+offset,3),y] for x,y in reversed(path)])
                        
                if source_start is not None:
                    line_glyph_ranges.append({'source_start':source_start+letter_index,'source_end':source_start+letter_index+1,
                        'stroke_start':glyph_stroke_start,'ink_start':glyph_ink_start,'stroke_end':len(cur_page_strokes)})
                    if not drawn:
                        line_glyph_ranges[-1]['missing'] = True
                    if glyph.get('script_source'):
                        line_glyph_ranges[-1]['script_source'] = glyph['script_source']
                    size_ratio = studio.sizes[ink_group(ch)] * cluster_scale if studio.active else cluster_scale
                    if style != PLAIN or size_ratio != 1:
                        line_glyph_ranges[-1]['face'] = {**style._asdict(), 'scale':style.scale*size_ratio}
                    if realism_params.get('_ink_sample'):
                        line_glyph_ranges[-1]['ink_font'] = source_font.get('id',font_id)
                        if changed:
                            line_glyph_ranges[-1]['finish'] = changed[1:]
                            if realism_params.get('_ink_compare'):
                                line_glyph_ranges[-1]['original'] = original
                        if studio.active:
                            line_glyph_ranges[-1]['ink_variant'] = planned.slot
                before_x=cur_x
                cur_x += gw * var_scale_x + advance_jitter
                if style.underline or style.strike or style.wavy:
                    extend_rules(line_rules,style,before_x,cur_x,font_size_mm*style.scale)
                
            if source_start is not None:
                mark_caret(source_start + len(s))
            if is_strikethrough and cur_x > w_start_x:
                ink=[p for st in cur_page_strokes[word_stroke_start:] for p in st]
                bounds=(min(p[0] for p in ink),min(p[1] for p in ink),max(p[0] for p in ink),max(p[1] for p in ink)) if ink else None
                cross_rng = random.Random(ink_noise(identities[source_start],studio.seed)) if stable else rng
                cross_strokes = generate_strikethrough(bounds[0] if bounds else w_start_x,bounds[2] if bounds else cur_x, cur_y, font_size_mm, strikethrough_style,cross_rng,bounds)
                cur_page_strokes.extend(cross_strokes)

        hyphen_w = measure_string_width("-")
        space_w = measure_string_width(" ") or (8.0 * scale)

        current_char_offset = 0
        begin=0
        if reuse is not None and identities is not None:
            checkpoint=reuse.prepare(paragraphs,identities)
            if checkpoint is not None:
                begin,mark,pages,cur_page_strokes,lines_info=checkpoint
                current_char_offset=cur_line_char_start=cur_line_char_end=mark.source
                cur_line_start_x=line_content_end=cur_x=mark.x
                cur_y,cur_col_idx,line_stroke_start=mark.y,mark.col,mark.stroke
                rng.setstate(mark.rng)
        else:
            reuse=None

        # A drawing can leave space for the next paragraph alongside it, but
        # that paragraph must still follow any intervening inline Word table.
        # Keep the last segment when multiple tables share a paragraph boundary.
        table_ends = {}
        for obs in obstacles:
            index = obs.get('word_next')
            if type(index) is int and 0 <= index < len(paragraphs):
                end = obs['y'] + obs['height'] + obs.get('wrap_margin', 3.)
                table_ends[index] = max(table_ends.get(index, (-1, 0.)), (obs['page'], end))
        for para_index in range(begin,len(paragraphs)):
            if reuse is not None and para_index%reuse.stride==0 and reuse.checkpoint(
                    para_index,current_char_offset,pages,cur_page_strokes,lines_info,cur_col_idx,cur_x,cur_y,rng):
                return (pages,lines_info) if return_lines else pages
            para=paragraphs[para_index]
            active_style = paragraph_styles[para_index] if isinstance(paragraph_styles, list) and para_index < len(paragraph_styles) and isinstance(paragraph_styles[para_index], dict) else {}
            columns = quote_columns if active_style.get('quote_line') is True else normal_columns
            # Never extend a stroke from a previous paragraph or a cached page.
            quote_path = None
            math_occurrences={}
            para_len = len(para)
            para_str = para.strip()
            visible_end = current_char_offset+len(para.rstrip()) if active_style.get('align')=='justify' else 0
            row_size = line_font_height = heights.get(para_index,font_size_mm)
            after_table = False
            if para_index in table_ends:
                sheet, bottom = table_ends[para_index]
                while len(pages) < sheet:
                    pages.append(cur_page_strokes)
                    cur_page_strokes=[];line_stroke_start=0;cur_col_idx=0
                    cur_y=first_baseline(row_size);cur_x=columns[0]['min_x']
                if len(pages) == sheet:
                    after_table = True
                    cur_y = max(cur_y, guide_y(bottom + row_size + .01))
            explicit_break = para_index > 0 and active_style.get('page_break_before') is True
            if (after_table and cur_y > max_y) or (explicit_break and (
                    after_table or cur_page_strokes or not pages or
                    (lines_info and lines_info[-1]['page'] == len(pages)))):
                pages.append(cur_page_strokes)
                cur_page_strokes=[];line_stroke_start=0;cur_col_idx=0
                cur_y=first_baseline(row_size);cur_x=columns[0]['min_x']
            if active_style.get('horizontal_rule') and not para.strip():
                col=columns[cur_col_idx]
                cur_x=cur_line_start_x=col['min_x']
                mark_caret(current_char_offset)
                y=round(cur_y-font_size_mm*.38,3)
                fixed_rules.append(len(cur_page_strokes))
                cur_page_strokes.append([[col['min_x'],y],[col['max_x'],y]])
                cur_x=line_content_end=col['max_x']
                mark_caret(current_char_offset+para_len)
                advance_line(paragraph_end=True)
                current_char_offset+=para_len+1
                continue
            before_break = (isinstance(paragraph_styles,list) and para_index+1<len(paragraph_styles)
                            and isinstance(paragraph_styles[para_index+1],dict)
                            and paragraph_styles[para_index+1].get('page_break_before') is True)
            if compact_mode and not para.strip() and para_index<len(paragraphs)-1 and not (explicit_break or before_break):
                current_char_offset+=para_len+1
                continue
            blank_step=font_size_mm*1.4 if not guide_step and para_index+1<len(paragraphs) and not paragraphs[para_index+1].strip() and (not compact_mode or not any(p.strip() for p in paragraphs[para_index+1:])) else 0
            if not para:
                col = columns[cur_col_idx]
                alignment = active_style.get('align', 'left')
                cur_x = ((col['min_x']+col['max_x'])/2 if alignment=='center' else col['max_x'] if alignment=='right' else min(col['max_x'], col['min_x']+max(0.0,float(active_style.get('first_line_indent',paragraph_indent)))))
                cur_line_start_x = cur_x
                mark_caret(current_char_offset)
                advance_line(0 if guide_step else font_size_mm*1.4,paragraph_end=True)
                current_char_offset += para_len + 1
                continue
                
            from text_math import standalone_math, formula_key, render_display
            equation=standalone_math(para)
            if equation:
                from formula_engine import formula_engine
                latex=equation['latex'];key=formula_key(latex)
                math_size=float(active_style.get('formula_sizes',{}).get(key,font_size_mm))
                math_size=max(2.0,min(30.0,math_size))
                def render_math(code):
                    return formula_engine.render_latex(code,font_glyphs=glyphs,cap_height=cap_h,glyph_size_mm=math_size,humanize=humanize_params)
                number=equation['prefix']
                reserve=(measure_string_width(number,current_char_offset if studio.active else None)+2) if number else 0
                col=columns[cur_col_idx]
                rows=render_display(latex+equation['suffix'],render_math,max(5,col['max_x']-col['min_x']-2*reserve))
                for row_index,(code,start,end,result) in enumerate(rows):
                    f_h=result['height_mm'];f_w=result['width_mm']
                    top=max(margin_top_mm,cur_y-font_size_mm)
                    if top+f_h>max_y:
                        cur_col_idx+=1
                        if cur_col_idx>=len(columns):
                            pages.append(cur_page_strokes);cur_page_strokes=[];cur_col_idx=0
                        col=columns[cur_col_idx]
                        cur_x=col['min_x'];cur_y=first_baseline();top=margin_top_mm
                        line_stroke_start=len(cur_page_strokes);caret_positions=[]
                    # Center within the writable area, avoiding a wrapped picture or Dano block.
                    col=columns[cur_col_idx];intervals=[(col['min_x'],col['max_x'])]
                    attempts=0
                    while attempts<2000:
                        intervals=[(col['min_x'],col['max_x'])]
                        for obs in obstacles:
                            if obs.get('page',len(pages))!=len(pages):continue
                            pad=obs.get('wrap_margin',3)
                            if top+f_h<obs['y']-pad or top>obs['y']+obs['height']+pad:continue
                            x1=obs['x']-pad;x2=obs['x']+obs['width']+pad
                            free=[]
                            for left,right in intervals:
                                if x2<=left or x1>=right:free.append((left,right))
                                else:
                                    if x1>left:free.append((left,min(right,x1)))
                                    if x2<right:free.append((max(left,x2),right))
                            intervals=free
                        intervals=[v for v in intervals if v[1]-v[0]>max(5,2*reserve)]
                        if intervals:break
                        advance_line();col=columns[cur_col_idx];top=max(margin_top_mm,cur_y-font_size_mm);attempts+=1
                    if not intervals:raise ValueError('Для формулы нет свободного места на листе')
                    left,right=max(intervals,key=lambda v:v[1]-v[0]);available=max(1,right-left-2*reserve)
                    fit_x=min(1.,available/max(.01,f_w));f_w*=fit_x
                    alignment=realism_params.get('standalone_math_alignment',active_style.get('align','left'))
                    fx=left+(right-left-f_w)/2 if alignment=='center' else right-reserve-f_w if alignment=='right' else left+reserve
                    if alignment=='left':fx=max(left,min(right-reserve-f_w,drift_start(fx,{'min_x':left,'max_x':right})))
                    if row_index==0 and number:
                        cur_x=left;cur_y=top+result.get('baseline_offset_mm',math_size)
                        render_letters(number,False,current_char_offset)
                    formula_stroke_start=len(cur_page_strokes)
                    for stroke in result['strokes']:
                        cur_page_strokes.append([[round(fx+x*fit_x,3),round(top+y,3)] for x,y in stroke])
                    cur_y=top+f_h;cur_x=fx+f_w;cur_line_start_x=fx
                    first=current_char_offset+(0 if row_index==0 else equation['expr_start']+start)
                    last=current_char_offset+(para_len if row_index==len(rows)-1 else equation['expr_start']+min(end,len(latex)))
                    mark_caret(first);caret_positions[-1]['x']=round(fx,3);mark_caret(last)
                    cur_line_words=[para];line_content_end=cur_x;line_align_enabled=False;line_font_height=f_h
                    line_formula_regions.append({'latex':latex,'render_latex':code,'prefix':number if row_index==0 else '',
                        'prefix_x':left,'baseline':round(top+result.get('baseline_offset_mm',math_size),3),'stroke_start':formula_stroke_start,'stroke_end':len(cur_page_strokes),'key':key,'paragraph_index':para_index,
                        'source_start':current_char_offset,'source_end':current_char_offset+para_len,
                        'expr_start':current_char_offset+equation['expr_start'],'expr_end':current_char_offset+equation['expr_end'],
                        'display':True,'glyph_size_mm':math_size,'x':round(fx,3),'y':round(top,3),
                        'width':round(f_w,3),'height':f_h})
                    advance_line(blank_step if row_index==len(rows)-1 else 0, rendered_alignment=alignment,
                                 paragraph_end=row_index==len(rows)-1)
                current_char_offset+=para_len+1
                continue

            col = columns[cur_col_idx]
            indent = max(0.0, min(60.0, float(active_style.get('first_line_indent', paragraph_indent))))
            if active_style.get('align', 'left') in ('center', 'right'):
                indent = 0.0
            cur_x = drift_start(min(col['min_x'] + indent, col['max_x'] - 1.0),col,indent>0)
            cur_line_start_x = cur_x
            line_content_end = cur_x
            cur_line_char_start = cur_line_char_end = current_char_offset
            mark_caret(current_char_offset)
            for raw, token_start, token_end in text_tokens(para,lexicon):
                source_start = current_char_offset + token_start
                if raw.isspace():
                    for offset, ch in enumerate(raw):
                        col = columns[cur_col_idx]
                        if ch == '\t':
                            step = 12.5 - ((cur_x - col['min_x']) % 12.5)
                        else:
                            step = space_w
                            if spacing_variation > 0:
                                roll = (ink_noise(identities[source_start+offset],studio.seed)/2**64
                                        if identities is not None else rng.random())
                                factor = 1.0 + (roll - 0.5) * spacing_variation * 0.6
                                step *= max(0.15, factor)
                        if cur_x + step > col['max_x']:
                            advance_line()
                            col = columns[cur_col_idx]
                            if ch==' ' and active_style.get('align')=='justify':
                                # This separator belongs to the wrap, not to the
                                # indent of the next word. Keep its source stops.
                                step = 0.
                        mark_caret(source_start + offset)
                        if active_style.get('align')=='justify':
                            if ch=='\t':
                                line_spaces.clear()
                            elif ch==' ' and step>0 and line_content_end>cur_line_start_x:
                                line_spaces.append(_SpaceStop(cur_x+step,len(cur_page_strokes),
                                                              len(caret_positions),len(line_formula_regions)))
                        if faces.faces:
                            face = faces.at(source_start+offset)
                            extend_rules(line_rules,face,cur_x,cur_x+step,font_size_mm*face.scale)
                        cur_x += step
                        mark_caret(source_start + offset + 1)
                        cur_line_words.append(ch)
                    continue
                word = raw
                struck = raw.startswith('~') or raw.endswith('~')
                if struck:
                    word = raw.strip('~')
                inline = None
                marks_width = 0.
                if '$' in raw and len(raw)>2 and raw.count('$')==2:
                    from formula_engine import formula_engine
                    opening,expression,closing=raw.split('$')
                    formula_start=source_start+len(opening)
                    formula_end=formula_start+len(expression)+2
                    if opening or closing:
                        marks_width=measure_string_width(opening,source_start)+measure_string_width(closing,formula_end)
                    occurrence=math_occurrences.get(expression,0);math_occurrences[expression]=occurrence+1
                    inline_key=formula_key(expression,occurrence)
                    inline_size=float(active_style.get('formula_sizes',{}).get(inline_key,font_size_mm))
                    inline = formula_engine.render_latex(expression,glyph_size_mm=max(2,min(30,inline_size)),
                        font_glyphs=glyphs, cap_height=cap_h,humanize=humanize_params)
                    if not inline.get('success') or not inline.get('strokes'):
                        raise ValueError('Не удалось нарисовать формулу: ' + expression)
                ink_start = source_start + (len(raw) - len(raw.lstrip('~')) if struck else 0)
                word_w = inline['width_mm'] if inline else measure_string_width(word, ink_start if studio.active else None)
                col = columns[cur_col_idx]
                if inline:
                    # Keep enclosing marks at the same scale as the formula.
                    # A very narrow column may be smaller than the marks alone.
                    word_w += marks_width * (1. if studio.active else 1.03)
                    shrink = min(1., (col['max_x']-col['min_x']) / max(.01,word_w))
                    word_w *= shrink
                if not inline and error_rate > 0 and len(word) >= 4 and (
                        ink_noise(identities[ink_start],studio.seed)/2**64 if identities is not None
                        else rng.random()) < error_rate:
                    typo = word[:2] + ('о' if 'а' in word else 'а')
                    if cur_x + measure_string_width(typo) + space_w + word_w < col['max_x']:
                        render_letters(typo, True)
                        cur_x += space_w
                # Use the actual typed spaces. A word never adds an implicit space.
                if cur_x + word_w > col['max_x']:
                    prefix = ''
                    if not inline and hyphenation_enabled and len(word) >= 5 and not struck:
                        syllables = hyphenate_word_ru(word)
                        for size in range(1, len(syllables)):
                            candidate = ''.join(syllables[:size])
                            width = (measure_string_width(candidate, ink_start) + hyphen_w
                                     if studio.active else measure_string_width(candidate + '-'))
                            if cur_x + width <= col['max_x']:
                                prefix = candidate
                    if prefix:
                        render_letters(prefix, False, source_start)
                        render_letters('-')
                        cur_line_words.append(prefix + '-')
                        line_content_end = cur_x
                        word = word[len(prefix):]
                        raw = word
                        source_start += len(prefix)
                        ink_start += len(prefix)
                        word_w = measure_string_width(word, ink_start if studio.active else None)
                    if cur_line_words:
                        advance_line(wrapped_hyphen=bool(prefix))
                    col = columns[cur_col_idx]
                if inline and marks_width and cur_x+word_w>col['max_x'] and not cur_line_words:
                    cur_x=cur_line_start_x=max(col['min_x'],col['max_x']-word_w)
                    for pos in caret_positions:
                        pos['x']=round(cur_x,3)
                # Move intact words around wrapped objects before drawing.
                attempts = 0
                while attempts < 2000:
                    obs = get_collision(cur_x, cur_y, min(word_w, col['max_x']-col['min_x']), row_size)
                    if not obs:
                        break
                    attempts += 1
                    right = obs['x'] + obs['width'] + obs.get('wrap_margin', 3.0) + .2
                    if right + word_w <= col['max_x']:
                        cur_x = right
                        if active_style.get('align')=='justify' and not cur_line_words:
                            cur_line_start_x = line_content_end = cur_x
                            for pos in caret_positions:
                                pos['x'] = round(cur_x,3)
                    else:
                        advance_line()
                        col = columns[cur_col_idx]
                if inline:
                    if opening:render_letters(opening,False,source_start,shrink)
                    word_w = inline['width_mm']*shrink
                    mark_caret(formula_start)
                    fy = cur_y - inline.get('baseline_offset_mm',font_size_mm*.8) * shrink
                    formula_stroke_start=len(cur_page_strokes)
                    for stroke in inline['strokes']:
                        cur_page_strokes.append([[round(cur_x+x*shrink,3),round(fy+y*shrink,3)] for x,y in stroke])
                    line_formula_regions.append({'latex':expression,'render_latex':expression,
                        'stroke_start':formula_stroke_start,'stroke_end':len(cur_page_strokes),'key':inline_key,'paragraph_index':para_index,
                        'source_start':formula_start,'source_end':formula_end,
                        'expr_start':formula_start+1,'expr_end':formula_end-1,'display':False,
                        'baseline':round(cur_y,3),'glyph_size_mm':inline_size,'x':round(cur_x,3),'y':round(fy,3),
                        'width':round(word_w,3),'height':inline['height_mm']*shrink})
                    cur_x += word_w
                    mark_caret(formula_end)
                    if closing:render_letters(closing,False,formula_end,shrink)
                    cur_line_words.append(raw)
                elif cur_x + word_w <= col['max_x']:
                    render_letters(word, struck, ink_start)
                    cur_line_words.append(raw)
                else:
                    # Very long tokens still remain inside the paper margins.
                    for offset,unit in hard_wrap_units(word):
                        unit_width = measure_string_width(unit,ink_start+offset if studio.active else None)
                        col=columns[cur_col_idx]
                        available = col['max_x']-col['min_x']
                        tight = unit_width>available and protected_marks(unit)
                        unit_scale = available/unit_width if tight else 1.
                        pieces = unit if unit_width>available and not tight else (unit,)
                        for k,part in enumerate(pieces):
                            start=ink_start+offset+k
                            width=unit_width*unit_scale if part==unit else measure_string_width(part,start if studio.active else None)
                            col=columns[cur_col_idx]
                            if cur_x+width>col['max_x'] and cur_line_words:
                                line_content_end=cur_x
                                advance_line()
                                col=columns[cur_col_idx]
                            if cur_x+width>col['max_x'] and cur_x>col['min_x']:
                                # An indent or drift must not force a blank line.
                                cur_x=cur_line_start_x=max(col['min_x'],col['max_x']-width)
                                for pos in caret_positions:
                                    pos['x']=round(cur_x,3)
                            render_letters(part,struck,start,unit_scale)
                            if struck:
                                begin=0 if start==ink_start else start-source_start
                                end=len(raw) if start+len(part)==ink_start+len(word) else start-source_start+len(part)
                                part=raw[begin:end]
                            cur_line_words.append(part)
                cur_line_char_end = current_char_offset + token_end
                line_content_end = cur_x

            advance_line(blank_step,paragraph_end=True)
            current_char_offset += para_len + 1
            
        # A requested empty sheet still has a caret, but no ink or print commands.
        blank_requested = (lines_info and lines_info[-1]['page'] == len(pages)
                           and isinstance(paragraph_styles,list)
                           and any(isinstance(row,dict) and row.get('page_break_before') is True
                                   for row in paragraph_styles))
        if cur_page_strokes or not pages or blank_requested:
            pages.append(cur_page_strokes)
            
        if not lines_info:
            lines_info.append({
                "page": 0,
                "col": 0,
                "y": first_baseline(),
                "font_size": font_size_mm,
                "line_spacing": line_spacing_mm,
                "x_start": columns[0]["min_x"],
                "x_end": columns[0]["min_x"],
                "char_start": 0,
                "char_end": 0,
                "text": ""
            })
            
        if return_lines:
            return pages, lines_info
        return pages

font_engine = FontEngine()
