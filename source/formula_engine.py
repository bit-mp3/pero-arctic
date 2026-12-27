"""
Formula Engine for Pero Arctic
Converts mathematical expressions and LaTeX notation into high-precision
vector stroke paths suitable for pen plotters and generates SVG previews.
Supports:
1. Handwritten Formula Rendering:
   - Uses user's authentic handwritten font glyphs (letters, numbers, Greek letters, powers, indices).
   - Draws fractions with straight handwritten horizontal pen strokes.
   - Draws radicals/roots with natural radical strokes and overbars.
   - Supports superscripts (^2, ^{n}) and subscripts (_1, _{min}).
2. Classic Vector LaTeX Rendering:
   - High-precision contour extraction via Matplotlib TextPath for complex formulas.
"""

import io
import hashlib
import math
import re
from typing import List, Dict, Any, Optional, Tuple
import matplotlib
matplotlib.use('Agg')
from matplotlib.textpath import TextPath
import matplotlib.pyplot as plt
import numpy as np
import cv2
from functools import lru_cache
from formula_notation import ARROW_SYMBOLS, FormulaLimit, MARKS, MAX_INPUT, MAX_POINTS, Reader, readable
from formula_blocks import block, symbol_paths

GREEK_MAP = {
    'alpha': 'α', 'beta': 'β', 'gamma': 'γ', 'delta': 'δ', 'epsilon': 'ε',
    'theta': 'θ', 'lambda': 'λ', 'mu': 'μ', 'pi': 'π', 'rho': 'ρ',
    'sigma': 'σ', 'tau': 'τ', 'phi': 'φ', 'psi': 'ψ', 'omega': 'ω',
    'Sigma': 'Σ', 'Gamma': 'Γ', 'Delta': 'Δ', 'Theta': 'Θ', 'Lambda': 'Λ',
    'Pi': 'Π', 'Phi': 'Φ', 'Omega': 'Ω'
}

SYMBOL_MAP = {
    'pm': '±', 'times': '×', 'div': '÷', 'cdot': '·',
    'le': '≤', 'leq': '≤', 'ge': '≥', 'geq': '≥',
    'neq': '≠', 'ne': '≠', 'approx': '≈', 'infty': '∞',
    'partial': '∂', 'int': '∫', 'sum': '∑', 'prod': '∏', 'circ': '°', 'degree': '°'
}
GREEK_MAP.update(zip('zeta eta iota kappa nu xi omicron upsilon chi'.split(), 'ζηικνξουχ'))
GREEK_MAP.update({name.capitalize(): ch.upper() for name, ch in list(GREEK_MAP.items())})
GREEK_MAP.update(varepsilon='ϵ', vartheta='ϑ', varphi='ϕ', varrho='ϱ', varpi='ϖ', varsigma='ς')
SYMBOL_MAP.update(ARROW_SYMBOLS)
SYMBOL_MAP.update({'mp': '∓', 'equiv': '≡', 'nabla': '∇', 'propto': '∝', 'sim': '∼',
                   'simeq': '≃', 'cong': '≅', 'll': '≪', 'gg': '≫', 'prime': '′',
                   'angle': '∠', 'perp': '⊥', 'parallel': '∥', 'neg': '¬', 'land': '∧',
                   'lor': '∨', 'forall': '∀', 'exists': '∃', 'emptyset': '∅', 'in': '∈',
                   'notin': '∉', 'subset': '⊂', 'supset': '⊃', 'subseteq': '⊆', 'supseteq': '⊇',
                   'cup': '∪', 'cap': '∩', 'oplus': '⊕', 'otimes': '⊗', 'setminus': '∖',
                   'dots': '…', 'ldots': '…', 'cdots': '⋯', 'vdots': '⋮', 'ddots': '⋱',
                   'iint': '∬', 'iiint': '∭', 'oint': '∮', 'bullet': '•', 'ast': '*'})
_SYMBOLS = {**GREEK_MAP, **SYMBOL_MAP}
_MATH_GLYPHS = frozenset(_SYMBOLS.values()) | set('‖⟨⟩⌊⌋⌈⌉{}')
_COMPLEX = re.compile(r'\\(?:' + '|'.join(sorted(MARKS)) +
                       r'|begin|end|left|right|limits|binom|dbinom|tbinom|overset|underset|stackrel|boxed)(?![a-zA-Z])')

SCRIPT_SUPER_MAP = {'0':'⁰', '1':'¹', '2':'²', '3':'³', '4':'⁴', '5':'⁵', '6':'⁶', '7':'⁷', '8':'⁸', '9':'⁹'}
SCRIPT_SUB_MAP   = {'0':'₀', '1':'₁', '2':'₂', '3':'₃', '4':'₄', '5':'₅', '6':'₆', '7':'₇', '8':'₈', '9':'₉'}

SUPER_FROM_ASCII = {
    '0':'⁰', '1':'¹', '2':'²', '3':'³', '4':'⁴', '5':'⁵', '6':'⁶', '7':'⁷', '8':'⁸', '9':'⁹',
    'n':'ⁿ', 'i':'ⁱ', 'x':'ˣ', 'y':'ʸ', '+': '⁺', '-': '⁻', '=': '⁼', '(': '⁽', ')': '⁾'
}
SUB_FROM_ASCII = {
    '0':'₀', '1':'₁', '2':'₂', '3':'₃', '4':'₄', '5':'₅', '6':'₆', '7':'₇', '8':'₈', '9':'₉',
    'a':'ₐ', 'e':'ₑ', 'i':'ᵢ', 'o':'ₒ', 'r':'ᵣ', 'u':'ᵤ', 'v':'ᵥ', 'x':'ₓ', '+': '₊', '-': '₋', '=': '₌', '(': '₍', ')': '₎'
}
UNICODE_SUPER_MAP = {v: k for k, v in SUPER_FROM_ASCII.items()}
UNICODE_SUB_MAP   = {v: k for k, v in SUB_FROM_ASCII.items()}

UNICODE_SYMBOL_TO_LATEX = {
    '±': r'\pm', '×': r'\times', '·': r'\cdot', '÷': r'\div',
    '≤': r'\le', '≥': r'\ge', '≠': r'\neq', '≈': r'\approx',
    '∞': r'\infty', '∂': r'\partial', '∫': r'\int', '∑': r'\sum', '∏': r'\prod',
    'α': r'\alpha', 'β': r'\beta', 'γ': r'\gamma', 'δ': r'\delta', 'ε': r'\epsilon',
    'θ': r'\theta', 'λ': r'\lambda', 'μ': r'\mu', 'π': r'\pi', 'ρ': r'\rho',
    'σ': r'\sigma', 'τ': r'\tau', 'φ': r'\phi', 'ψ': r'\psi', 'ω': r'\omega',
    'Σ': r'\Sigma', 'Γ': r'\Gamma', 'Δ': r'\Delta', 'Θ': r'\Theta', 'Λ': r'\Lambda',
    'П': r'\Pi', 'Φ': r'\Phi', 'Ω': r'\Omega'
}


def unicode_to_latex(s: str, _depth=0) -> str:
    """
    Преобразует дружелюбную для человека Юникод-математику в стандартный LaTeX.
    Примеры:
      'c = √(a² + b²)' -> 'c = \\sqrt{a^{2} + b^{2}}'
      '(-b ± √(b² - 4ac)) / (2a)' -> '\\frac{-b \\pm \\sqrt{b^{2} - 4ac}}{2a}'
      'y = x² + 2x - 1' -> 'y = x^{2} + 2x - 1'
      'H₂O' -> 'H_{2}O'
    """
    if not s:
        return ""
    if _depth > 36 or len(s) > MAX_INPUT:
        raise FormulaLimit()
    text = s.strip()
    
    while text.startswith("$") and text.endswith("$") and len(text) >= 2:
        text = text[1:-1].strip()

    # Вульгарные дроби
    vulgar = {'½': r'\frac{1}{2}', '⅓': r'\frac{1}{3}', '¼': r'\frac{1}{4}', '¾': r'\frac{3}{4}', '⅔': r'\frac{2}{3}'}
    for vf, ltx in vulgar.items():
        text = text.replace(vf, ltx)

    # Balanced groups keep nested fractions and parentheses inside the radical.
    def closing(value, start):
        pairs = {'(': ')', '{': '}', '[': ']'}
        stack = []
        for i in range(start, len(value)):
            c = value[i]
            if c in pairs:
                stack.append(pairs[c])
            elif stack and c == stack[-1]:
                stack.pop()
                if not stack:
                    return i
        return None

    root_pattern = r'(?<![⁰¹²³⁴⁵⁶⁷⁸⁹ⁿ])([⁰¹²³⁴⁵⁶⁷⁸⁹ⁿ]*)[√∛∜]'
    pos = 0
    while True:
        m = re.search(root_pattern, text[pos:])
        if not m:
            break
        start, end = pos + m.start(), pos + m.end()
        degree = ''.join(UNICODE_SUPER_MAP.get(c, c) for c in m.group(1))
        degree = degree or {'∛': '3', '∜': '4'}.get(text[end - 1], '')
        arg = end
        while arg < len(text) and text[arg].isspace():
            arg += 1
        if arg < len(text) and text[arg] in '({':
            finish = closing(text, arg)
            if finish is None:
                pos = end
                continue
            inner = text[arg + 1:finish]
            finish += 1
        else:
            atom = re.match(r'[\w]+(?:[⁰¹²³⁴⁵⁶⁷⁸⁹]+)?', text[arg:])
            if not atom:
                pos = end
                continue
            finish = arg + len(atom.group())
            inner = atom.group()
        replacement = r'\sqrt' + ('[' + degree + ']' if degree else '') + '{' + unicode_to_latex(inner, _depth+1) + '}'
        text = text[:start] + replacement + text[finish:]
        pos = start + len(replacement)

    # Parenthesized numerator/denominator may themselves contain groups.
    pos = 0
    if not re.search(r'\)\s*/\s*\(', text):
        pos = len(text)
    while pos < len(text):
        if text[pos] != '(':
            pos += 1
            continue
        end = closing(text, pos)
        if end is None:
            pos += 1
            continue
        tail = re.match(r'\s*/\s*\(', text[end + 1:])
        if not tail:
            pos += 1
            continue
        den_start = end + len(tail.group())
        den_end = closing(text, den_start)
        if den_end is None:
            pos += 1
            continue
        replacement = r'\frac{' + unicode_to_latex(text[pos + 1:end], _depth+1) + '}{' + unicode_to_latex(text[den_start + 1:den_end], _depth+1) + '}'
        text = text[:pos] + replacement + text[den_end + 1:]
        pos += len(replacement)

    # Верхние индексы (степени) Юникод: x² -> x^{2}
    def repl_super(m):
        chars = m.group(0)
        ascii_chars = "".join(UNICODE_SUPER_MAP.get(c, c) for c in chars)
        return r'^{' + ascii_chars + '}'
    text = re.sub(r'[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿⁱˣʸ]+', repl_super, text)

    # Нижние индексы Юникод: x₁ -> x_{1}
    def repl_sub(m):
        chars = m.group(0)
        ascii_chars = "".join(UNICODE_SUB_MAP.get(c, c) for c in chars)
        return r'_{' + ascii_chars + '}'
    text = re.sub(r'[₀₁₂₃₄₅₆₇₈₉₊₋ₐₑᵢₒᵣᵤᵥₓ]+', repl_sub, text)

    # Символы и греческий алфавит
    for u_sym, l_sym in UNICODE_SYMBOL_TO_LATEX.items():
        if u_sym == 'П':
            text = re.sub('(?<![А-Яа-яЁё])П(?![А-Яа-яЁё])', lambda _: l_sym + ' ', text)
        else:
            text = text.replace(u_sym, l_sym + ' ')

    return text.strip()


def latex_to_unicode(latex_str: str) -> str:
    """
    Преобразует сложный код LaTeX в аккуратный, понятный человеку Юникод.
    Примеры:
      '\\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}' -> '(-b ± √(b² - 4ac)) / (2a)'
      'c = \\sqrt{a^{2} + b^{2}}' -> 'c = √(a² + b²)'
      '\\sin^2 \\alpha + \\cos^2 \\alpha = 1' -> 'sin²(α) + cos²(α) = 1'
    """
    if not latex_str:
        return ""
    s = latex_str.strip()
    if len(s) > MAX_INPUT:
        raise FormulaLimit()
    if _COMPLEX.search(s) or s.count('{') > 36:
        return readable(parse_latex(s), SUPER_FROM_ASCII, SUB_FROM_ASCII)
    while s.startswith("$") and s.endswith("$") and len(s) >= 2:
        s = s[1:-1].strip()

    s = re.sub(r'\\(left|right)(?![A-Za-z])\s*', '', s)

    def extract_braced(text: str, idx: int) -> Tuple[str, int]:
        while idx < len(text) and text[idx].isspace():
            idx += 1
        if idx >= len(text) or text[idx] != '{':
            return "", idx
        depth = 1
        j = idx + 1
        out = []
        while j < len(text) and depth > 0:
            if text[j] == '{':
                depth += 1
            elif text[j] == '}':
                depth -= 1
                if depth == 0:
                    return "".join(out), j + 1
            if depth > 0:
                out.append(text[j])
            j += 1
        return "".join(out), j

    for command, left, right in (('boxed','⟦','⟧'), ('overline','','\u0305'),
                                  ('underline','','\u0332'), ('bar','','\u0305')):
        while (match:=re.search(r'\\'+command+r'\s*(?=\{)',s)):
            raw, after = extract_braced(s,match.end())
            text = latex_to_unicode(raw)
            if not left:
                text = ''.join(ch+right for ch in text)
            else:
                text = left+text+right
            s = s[:match.start()]+text+s[after:]

    # Обработка \frac с балансировкой фигурных скобок
    while r'\frac' in s:
        idx = s.find(r'\frac')
        p1 = s[:idx]
        after = idx + 5
        num_raw, after = extract_braced(s, after)
        den_raw, after = extract_braced(s, after)
        num_u = latex_to_unicode(num_raw)
        den_u = latex_to_unicode(den_raw)
        num_str = f"({num_u})" if any(c in num_u for c in ' +-/*') else num_u
        den_str = f"({den_u})" if any(c in den_u for c in ' +-/*') else den_u
        s = p1 + f"{num_str} / {den_str}" + s[after:]

    # Обработка \sqrt с балансировкой
    while r'\sqrt' in s:
        idx = s.find(r'\sqrt')
        p1 = s[:idx]
        after = idx + 5
        deg = ""
        while after < len(s) and s[after].isspace():
            after += 1
        if after < len(s) and s[after] == '[':
            cb = s.find(']', after)
            if cb != -1:
                deg = s[after+1:cb]
                after = cb + 1
        inner_raw, after = extract_braced(s, after)
        inner_u = latex_to_unicode(inner_raw)
        if deg:
            deg_u = "".join(SUPER_FROM_ASCII.get(c, c) for c in deg)
            s = p1 + f"{deg_u}√({inner_u})" + s[after:]
        else:
            s = p1 + f"√({inner_u})" + s[after:]

    # Степени: ^{2} или ^2 -> ²
    def repl_sup(m):
        val = m.group(1) or m.group(2)
        return "".join(SUPER_FROM_ASCII.get(c, c) for c in val)
    s = re.sub(r'\^\{([^{}]+)\}', repl_sup, s)
    s = re.sub(r'\^([0-9nixy+-])', repl_sup, s)

    # Индексы: _{1} или _1 -> ₁
    def repl_sub_m(m):
        val = m.group(1) or m.group(2)
        return "".join(SUB_FROM_ASCII.get(c, c) for c in val)
    s = re.sub(r'_\{([^{}]+)\}', repl_sub_m, s)
    s = re.sub(r'_([0-9aeioruvx+-])', repl_sub_m, s)

    # Греческие буквы
    for cmd, char in GREEK_MAP.items():
        s = re.sub(r'\\' + cmd + r'(?![a-zA-Z])', char, s)

    # Символы
    for cmd, char in SYMBOL_MAP.items():
        s = re.sub(r'\\' + cmd + r'(?![a-zA-Z])', char, s)

    # Функции
    s = re.sub(r'\\(sin|cos|tan|cot|ln|log|lim|exp)(?![a-zA-Z])', r'\1', s)

    # Очистка
    s = s.replace(r'\,', ' ').replace(r'\;', ' ').replace(r'\:', ' ').replace(r'\!', '')
    s = re.sub(r'\\text\{([^}]+)\}', r'\1', s)
    s = re.sub(r'\{([^{}]+)\}', r'\1', s)

    s = re.sub(r'\s+', ' ', s).strip()
    return s


def _parse(s):
    if len(s or '') > MAX_INPUT:
        raise FormulaLimit()
    s = (s or "").strip()
    while s.startswith("$") and s.endswith("$") and len(s) >= 2:
        s = s[1:-1].strip()
        
    # Если в строке есть Юникод-математика (степени ², корни √, индексы ₁, знаки ± и т.д.),
    # сначала нормализуем её через unicode_to_latex
    has_unicode_math = any(c in s for c in (
        '²', '³', '⁰', '¹', '⁴', '⁵', '⁶', '⁷', '⁸', '⁹', 'ⁿ', 'ⁱ', 'ˣ', 'ʸ',
        '₀', '₁', '₂', '₃', '₄', '₅', '₆', '₇', '₈', '₉', '√', '∛', '∜',
        '±', '×', '·', '÷', '≤', '≥', '≠', '≈', '∞', '∫', '∑', '∏', '∂',
        'α', 'β', 'γ', 'δ', 'ε', 'θ', 'λ', 'μ', 'π', 'ρ', 'σ', 'τ', 'φ', 'ψ', 'ω',
        'Σ', 'Γ', 'Δ', 'Θ', 'Λ', 'П', 'Φ', 'Ω', '½', '⅓', '¼', '¾'
    ))
    if has_unicode_math:
        s = unicode_to_latex(s)

    reader = Reader(s, _SYMBOLS)
    return reader.sequence(), reader.warnings


def parse_latex(s: str) -> List[Dict[str, Any]]:
    return _parse(s)[0]


def formula_warnings(latex_str: str) -> List[str]:
    """Unique unsupported commands or syntax/limit flags, in order of appearance."""
    if not isinstance(latex_str, str):
        return ['syntax']
    try:
        return _parse(latex_str)[1]
    except (FormulaLimit, RecursionError):
        return ['limit']


@lru_cache(maxsize=384)
def _outline(ch):
    """Vector fallback shared by printed drafts and rare mathematical symbols."""
    poly = TextPath((0, 0), ch, size=27.43, usetex=False).to_polygons()
    paths = []
    for shape in poly:
        if len(shape) < 2:
            continue
        approx = cv2.approxPolyDP(np.ascontiguousarray(shape, dtype=np.float32), .06, True).reshape((-1, 2))
        points = [[round(float(x), 3), round(float(y), 3)] for x, y in approx]
        if len(points) > 1:
            if points[-1] != points[0]:
                points.append(points[0][:])
            paths.append(points)
    width = max((x for stroke in paths for x, _ in stroke), default=8.) + 1.5
    return {'width': width, 'strokes': paths}


def _literal_chars(tokens):
    for token in tokens:
        if token['type'] == 'char':
            yield token['char']
        for key in ('inner', 'note', 'num', 'den', 'degree'):
            if key in token:
                yield from _literal_chars(token[key])
        for row in token.get('rows', ()):
            for cell in row:
                yield from _literal_chars(cell)


def ink_x_bounds(layout):
    xs = [p[0] for stroke in layout['strokes'] for p in stroke]
    return (min(xs), max(xs)) if xs else (0.0, layout['width'])


def handwritten_bar(x, y, width, scale):
    # Fixed, smooth sub-millimetre irregularity; no random regeneration on preview.
    steps = max(4, min(512, math.ceil(width / max(scale * 1.5, 0.01))))
    result = []
    for i in range(steps + 1):
        t = i / steps
        distance = width * t / max(scale, 0.01)
        wobble = 0.48 * scale * math.sin(math.pi * t) * (
            0.65 * math.sin(distance * 0.73) + 0.35 * math.sin(distance * 1.61))
        result.append([round(x + width * t, 3), round(y + wobble, 3)])
    return result


def personal_radical(glyph, x, bottom, top, inner_width, scale):
    """Keep the user's hook and existing bar; extend its terminal point only."""
    if not glyph or not glyph.get('strokes'):
        return None
    strokes = [[[float(p[0]), float(p[1])] for p in st] for st in glyph['strokes'] if st]
    if not strokes:
        return None
    points = [p for st in strokes for p in st]
    left = min(p[0] for p in points)
    low = min(p[1] for p in points)
    high = max(p[1] for p in points)
    # The upper right endpoint belongs to the overbar, even for a separate stroke.
    candidates = []
    for i, st in enumerate(strokes):
        if len(st) < 2:
            continue
        for reverse in (False, True):
            seq = st[::-1] if reverse else st
            if seq[-1][1] >= high - max(.1, (high-low)*.25):
                candidates.append((seq[-1][0], i, reverse))
    if not candidates or high-low < .01:
        return None
    _, index, reverse = max(candidates)
    if reverse:
        strokes[index].reverse()
    bar = strokes[index]
    join = len(bar)-1
    while join > 0 and bar[join-1][0] <= bar[join][0] and bar[join-1][1] >= high-(high-low)*.25:
        join -= 1
    # A hook without a drawn bar ends at its upper point.
    bar_floor = min(p[1] for p in bar[join:])
    sy = (top-bottom)/max(.01, bar_floor-low)
    result = [[[round(x+(px-left)*scale,3),round(bottom+(py-low)*sy,3)] for px,py in st] for st in strokes]
    head_width = max(2*scale, (bar[join][0]-left)*scale)
    endpoint = result[index][-1]
    right = max(endpoint[0], x+head_width+inner_width+2*scale)
    if right > endpoint[0]+.001:
        result[index].extend(handwritten_bar(endpoint[0],endpoint[1],right-endpoint[0],scale)[1:])
    return result, head_width, max(right,max(p[0] for st in result for p in st))


class HandwrittenFormulaLayout:
    def __init__(self, font_glyphs: Dict[str, Any], cap_height: float = 20.0, variant_seed: str = "",humanize=None):
        self.glyphs = font_glyphs or {}
        self.humanize=humanize or {}
        self.effect_index=0
        self.variant_seed=variant_seed
        self.variant_counts={}
        self.variant_choices={}
        self.cap_height = max(5.0, float(cap_height))
        from ink_studio import InkStudio
        studio = self.humanize.get('_ink_schedule')
        self.ink = studio if isinstance(studio, InkStudio) else None
        self.ink_counts = {}
        self.source_points = 0

    def get_glyph(self,ch):
        from handwriting_effects import glyph
        self.effect_index+=1
        if self.ink and len(ch) == 1:
            occurrence = self.ink_counts.get(ch, 0)
            self.ink_counts[ch] = occurrence + 1
            shape = self.ink.formula(ch, occurrence, self._get_glyph, self.effect_index-1)
        else:
            shape = self._get_glyph(ch)
        return glyph(shape,self.humanize,self.variant_seed+ch+str(self.effect_index),self.cap_height)

    def _get_glyph(self, ch: str) -> Dict[str, Any]:
        if ch not in self.variant_choices:
            from ink_studio import glyph_options
            options = glyph_options(self.glyphs, ch, self.cap_height)
            slots, _ = options.allowed(ch, role='single')
            variants = tuple(options.slots[k] for k in slots)
            base = self.glyphs.get(ch) or {}
            offset = 0
            if self.variant_seed and len(variants) > 1:
                digest = hashlib.sha256((self.variant_seed+ch).encode('utf-8')).digest()
                offset = int.from_bytes(digest[:4], 'big')
            self.variant_choices[ch] = base, variants, offset
        base, variants, offset = self.variant_choices[ch]
        if variants:
            count = self.variant_counts.get(ch, 0)
            self.variant_counts[ch] = count + 1
            index = (offset + count + int(self.humanize.get('variant_cycle',0))) % len(variants)
            return {**base, **variants[index]}

        if ch in _MATH_GLYPHS:
            fallback = symbol_paths(ch, self.cap_height)
            if fallback:
                return fallback

        # Standard Single-Line Centerline Math Glyphs
        if ch == '-':
            return {'width': 12.0, 'strokes': [[[1.5, 7.5], [10.5, 7.5]]]}
        if ch == '+':
            return {'width': 13.0, 'strokes': [[[1.5, 7.5], [11.5, 7.5]], [[6.5, 2.5], [6.5, 12.5]]]}
        if ch == '=':
            return {'width': 13.0, 'strokes': [[[1.5, 9.5], [11.5, 9.5]], [[1.5, 5.5], [11.5, 5.5]]]}
        if ch == '±':
            return {'width': 13.0, 'strokes': [[[2.0, 9.5], [11.0, 9.5]], [[6.5, 5.0], [6.5, 14.0]], [[2.0, 2.0], [11.0, 2.0]]]}
        if ch in ('×', '*'):
            return {'width': 11.0, 'strokes': [[[2.5, 3.0], [8.5, 12.0]], [[2.5, 12.0], [8.5, 3.0]]]}
        if ch in ('·', '•'):
            return {'width': 8.0, 'strokes': [[[3.5, 7.5], [4.5, 7.5]]]}
        if ch == '÷':
            return {'width': 12.0, 'strokes': [[[2.0, 7.5], [10.0, 7.5]], [[6.0, 11.5], [6.0, 12.0]], [[6.0, 3.0], [6.0, 3.5]]]}
        if ch == '/':
            return {'width': 9.0, 'strokes': [[[1.5, 1.5], [7.5, 17.5]]]}
        if ch == '<':
            return {'width': 11.0, 'strokes': [[[9.0, 11.5], [2.0, 7.5], [9.0, 3.5]]]}
        if ch == '>':
            return {'width': 11.0, 'strokes': [[[2.0, 11.5], [9.0, 7.5], [2.0, 3.5]]]}
        if ch in ('≤', 'le'):
            return {'width': 11.0, 'strokes': [[[9.0, 12.5], [2.0, 8.5], [9.0, 4.5]], [[2.0, 2.0], [9.0, 2.0]]]}
        if ch in ('≥', 'ge'):
            return {'width': 11.0, 'strokes': [[[2.0, 12.5], [9.0, 8.5], [2.0, 4.5]], [[2.0, 2.0], [9.0, 2.0]]]}
        if ch in ('≠', 'neq'):
            return {'width': 13.0, 'strokes': [[[1.5, 9.5], [11.5, 9.5]], [[1.5, 5.5], [11.5, 5.5]], [[3.5, 2.0], [9.5, 13.0]]]}
        if ch in ('≈', 'approx'):
            return {'width': 13.0, 'strokes': [
                [[1.5, 9.0], [4.0, 10.5], [8.0, 8.0], [11.5, 9.5]],
                [[1.5, 5.0], [4.0, 6.5], [8.0, 4.0], [11.5, 5.5]]
            ]}
        if ch in ('(', '['):
            return {'width': 7.5, 'strokes': [[[5.5, 18.0], [2.5, 9.5], [5.5, 1.0]]]}
        if ch in (')', ']'):
            return {'width': 7.5, 'strokes': [[[2.0, 18.0], [5.0, 9.5], [2.0, 1.0]]]}
        if ch in ('|', '∣'):
            return {'width': 6.0, 'strokes': [[[3.0, 1.0], [3.0, 18.0]]]}
        if ch in ("'", '′'):
            return {'width': 5.0, 'strokes': [[[2.5, 18.0], [1.5, 13.0]]]}
        if ch == 'π':
            return {'width': 13.0, 'strokes': [
                [[1.5, 12.0], [11.5, 12.0]],
                [[4.0, 12.0], [3.5, 1.0]],
                [[8.5, 12.0], [8.5, 1.0], [10.5, 2.5]]
            ]}
        if ch == 'α':
            return {'width': 12.0, 'strokes': [
                [[10.0, 11.0], [3.0, 3.5], [2.0, 7.0], [3.5, 10.5], [8.0, 7.5], [10.5, 1.0]]
            ]}
        if ch == 'β':
            return {'width': 11.0, 'strokes': [
                [[2.5, -4.0], [2.5, 14.0], [7.0, 14.0], [7.0, 8.0], [2.5, 8.0], [8.0, 8.0], [8.0, 1.0], [2.5, 1.0]]
            ]}
        if ch == 'γ':
            return {'width': 11.0, 'strokes': [
                [[1.5, 11.0], [5.0, 4.0], [5.0, -4.0], [3.0, -5.0]],
                [[9.5, 11.0], [5.0, 4.0]]
            ]}
        if ch == 'θ':
            return {'width': 12.0, 'strokes': [
                [[6.0, 1.0], [2.5, 5.0], [2.5, 12.0], [6.0, 16.0], [9.5, 12.0], [9.5, 5.0], [6.0, 1.0]],
                [[3.0, 8.5], [9.0, 8.5]]
            ]}
        if ch == 'λ':
            return {'width': 12.0, 'strokes': [
                [[9.0, 16.0], [2.0, 1.0]],
                [[4.5, 9.5], [10.0, 1.0]]
            ]}
        if ch == 'μ':
            return {'width': 12.0, 'strokes': [
                [[2.5, 11.0], [2.5, -4.0]],
                [[2.5, 4.0], [4.5, 1.0], [7.5, 1.0], [8.5, 4.0], [8.5, 11.0]],
                [[8.5, 11.0], [8.5, 1.0]]
            ]}
        if ch == '∫':
            return {'width': 9.0, 'strokes': [
                [[7.5, 19.0], [5.5, 20.0], [3.5, 18.0], [3.5, 15.0], [4.5, 10.0], [5.5, 5.0], [5.5, 2.0], [3.5, 0.0], [1.5, 1.0]]
            ]}
        if ch == '∑':
            return {'width': 14.0, 'strokes': [
                [[12.0, 18.0], [2.5, 18.0], [7.5, 10.0], [2.5, 2.0], [12.0, 2.0]]
            ]}
        if ch == '∞':
            return {'width': 15.0, 'strokes': [
                [[7.5, 7.0], [4.0, 11.0], [1.5, 7.0], [4.0, 3.0], [7.5, 7.0], [11.0, 11.0], [13.5, 7.0], [11.0, 3.0], [7.5, 7.0]]
            ]}
        if ch == '%':
            def loop(cx,cy):
                return [[round(cx+2*math.cos(a*math.pi/10),3),round(cy+2*math.sin(a*math.pi/10),3)] for a in range(21)]
            return {'width':14,'strokes':[loop(3,14),[[2,1],[12,18]],loop(11,5)]}
        if ch == '°':
            return {'width': 6.0, 'strokes': [
                [[3.0, 17.0], [1.5, 15.5], [3.0, 14.0], [4.5, 15.5], [3.0, 17.0]]
            ]}
            
        if ch in _MATH_GLYPHS:
            outline = _outline(ch)
            k = self.cap_height / 20
            return {'width': outline['width'] * k, 'strokes': [
                [[x * k, y * k] for x, y in path] for path in outline['strokes']]}

        # If font has '?'
        if '?' in self.glyphs:
            return self.glyphs['?']
        return {'width': 10.0, 'strokes': []}

    def layout_tokens(self, tokens: List[Dict[str, Any]], scale: float = 1.0) -> Dict[str, Any]:
        cur_x = 0.0
        all_strokes: List[List[List[float]]] = []
        min_y = 0.0
        max_y = self.cap_height * scale

        last_base_bounds = None
        i = 0
        while i < len(tokens):
            t = tokens[i]
            tt = t['type']
            stroke_start = len(all_strokes)
            # A literal degree and ^{\circ} share one attachment rule.
            if tt == 'char' and t.get('char') == '°' and last_base_bounds:
                tt = 'sup'
                t = {'inner': [{'type': 'char', 'char': '°'}]}

            if tt == 'space':
                cur_x += t.get('width',2.0)*scale
            elif tt in ('grid', 'delimited', 'accent', 'label'):
                if tt == 'accent' and t['name'] in ('overbrace', 'underbrace') and i + 1 < len(tokens):
                    under = t['name'] == 'underbrace'
                    if tokens[i + 1]['type'] == ('sub' if under else 'sup'):
                        i += 1
                        t = {'type': 'label', 'under': under, 'note': tokens[i]['inner'], 'inner': [t]}
                width, strokes = block(self, t, scale)
                all_strokes.extend([[[round(x + cur_x, 3), y] for x, y in path] for path in strokes])
                cur_x += width
            elif tt == 'char':
                ch = t['char']
                g = self.get_glyph(ch)
                gw = g.get('width', 12.0) * scale
                if gw > max(35.0, self.cap_height*1.72) * scale: # clamp outlier
                    gw = 14.0 * scale
                
                strokes = g.get('strokes', [])
                self.source_points += sum(map(len, strokes))
                if self.source_points > MAX_POINTS:
                    raise FormulaLimit()
                for st in strokes:
                    t_st = [[round(cur_x + pt[0] * scale, 3), round(pt[1] * scale, 3)] for pt in st]
                    all_strokes.append(t_st)
                    for pt in t_st:
                        min_y = min(min_y, pt[1])
                        max_y = max(max_y, pt[1])
                        
                cur_x += gw + (1.2 * scale)
                
            elif tt == 'sup':
                inner = t['inner']
                degree_only = len(inner)==1 and inner[0].get('type')=='char' and inner[0].get('char')=='°'
                # Native script drawings are shapes, not already positioned boxes.
                native = None
                if len(inner)==1 and inner[0].get('type')=='char':
                    native = self.glyphs.get(SCRIPT_SUPER_MAP.get(inner[0].get('char')))
                if native and native.get('strokes'):
                    script_strokes = native['strokes']
                else:
                    script_strokes = self.layout_tokens(inner, scale=1.0)['strokes']
                points = [p for st in script_strokes for p in st]
                if points:
                    sx0=min(p[0] for p in points); sx1=max(p[0] for p in points)
                    sy0=min(p[1] for p in points); sy1=max(p[1] for p in points)
                    bx0,by0,bx1,by1 = last_base_bounds or (cur_x,0,cur_x,self.cap_height*scale)
                    base_height=min(self.cap_height*scale, max(self.cap_height*scale*.35, by1-by0))
                    target_height=base_height*(.24 if degree_only else .55)
                    factor=target_height/max(.01,sy1-sy0)
                    # Keep the lower part beside the top of its own base, not above
                    # the tallest unrelated symbol elsewhere in the equation.
                    bottom=by1-base_height*(.12 if degree_only else .25)
                    start_x=bx1+self.cap_height*scale*.035
                    for st in script_strokes:
                        all_strokes.append([[round(start_x+(px-sx0)*factor,3),round(bottom+(py-sy0)*factor,3)] for px,py in st])
                    cur_x=max(cur_x,start_x+(sx1-sx0)*factor+self.cap_height*scale*.04)

            elif tt == 'sub':
                inner = t['inner']
                native = self.glyphs.get(SCRIPT_SUB_MAP.get(inner[0].get('char'))) if len(inner) == 1 else None
                if native and native.get('strokes'):
                    sub_strokes = native['strokes']
                    sub_width = native.get('width', 8.0)
                    native_scale, y_shift = scale, 0.0
                    start_x = cur_x
                else:
                    sub_layout = self.layout_tokens(inner, scale=scale * .60)
                    sub_strokes, sub_width = sub_layout['strokes'], sub_layout['width']
                    native_scale, y_shift = 1.0, -self.cap_height * scale * .28
                    start_x = cur_x - scale

                # Enlarge upward from the ink's bottom so the index keeps its baseline.
                growth = 1.20
                point_scale = native_scale * growth
                points = [point for stroke in sub_strokes for point in stroke]
                if points:
                    bottom = min(y for _, y in points)
                    left = min(x for x, _ in points) * point_scale
                    sub_width = max(sub_width, max(x for x, _ in points))
                    if last_base_bounds:
                        start_x = max(start_x, last_base_bounds[2] + self.cap_height * scale * .035 - left)
                    for stroke in sub_strokes:
                        all_strokes.append([
                            [round(start_x + x * point_scale, 3),
                             round(y_shift + bottom * native_scale + (y - bottom) * point_scale, 3)]
                            for x, y in stroke
                        ])
                cur_x = max(cur_x, start_x + sub_width * point_scale + scale)

            elif tt == 'frac':
                n_res = self.layout_tokens(t['num'], scale=scale * 0.88)
                d_res = self.layout_tokens(t['den'], scale=scale * 0.88)
                
                n_left, n_right = ink_x_bounds(n_res)
                d_left, d_right = ink_x_bounds(d_res)
                n_width, d_width = n_right - n_left, d_right - d_left
                f_w = max(n_width, d_width) + (4.0 * scale)
                mid_y = (self.cap_height * scale) * 0.42
                
                bar = handwritten_bar(cur_x, mid_y, f_w, scale)
                all_strokes.append(bar)

                # Center numerator above bar
                nx_off = cur_x + (f_w - n_width) / 2.0 - n_left
                bar_gap = max(0.6, self.cap_height * 0.055) * scale
                ny_shift = mid_y + bar_gap - n_res['min_y']
                for st in n_res['strokes']:
                    t_st = [[round(nx_off + pt[0], 3), round(pt[1] + ny_shift, 3)] for pt in st]
                    all_strokes.append(t_st)
                    for pt in t_st:
                        min_y = min(min_y, pt[1])
                        max_y = max(max_y, pt[1])
                        
                # Center denominator below bar
                dx_off = cur_x + (f_w - d_width) / 2.0 - d_left
                bottom_of_bar = min(y for _, y in bar)
                denominator_gap = max(.9, self.cap_height * .10) * scale
                dy_shift = bottom_of_bar - denominator_gap - d_res['max_y']
                for st in d_res['strokes']:
                    t_st = [[round(dx_off + pt[0], 3), round(pt[1] + dy_shift, 3)] for pt in st]
                    all_strokes.append(t_st)
                    for pt in t_st:
                        min_y = min(min_y, pt[1])
                        max_y = max(max_y, pt[1])
                        
                cur_x += f_w + (2.0 * scale)
                
            elif tt in ('boxed','overline','underline'):
                content = self.layout_tokens(t['inner'], scale=scale)
                ink = [p for st in content['strokes'] for p in st]
                if ink:
                    left, right = ink_x_bounds(content)
                    low, high = min(p[1] for p in ink), max(p[1] for p in ink)
                    pad = max(1.5, self.cap_height*.15) * scale
                    x1 = cur_x + .5*scale
                    gap = pad if tt == 'boxed' else pad*.4
                    x2 = x1 + right-left + gap*2
                    dx = x1 + gap-left
                    for st in content['strokes']:
                        all_strokes.append([[round(x+dx,3),y] for x,y in st])
                    if tt == 'boxed':
                        # A single closed path avoids four unnecessary pen cycles.
                        shape = [[x1,high+pad],[x2,high+pad],[x2,low-pad],[x1,low-pad],[x1,high+pad]]
                        rule = [[round(x,3),round(y,3)] for x,y in shape]
                    else:
                        z = high+pad*.8 if tt == 'overline' else low-pad*.8
                        rule = handwritten_bar(x1,z,x2-x1,scale)
                    all_strokes.append(rule)
                    min_y = min(min_y,low,min(y for x,y in rule))
                    max_y = max(max_y,high,max(y for x,y in rule))
                    cur_x = x2 + scale*1.5

            elif tt == 'sqrt':
                inner_res = self.layout_tokens(t['inner'], scale=scale)
                inner_left, inner_right = ink_x_bounds(inner_res)
                iw = inner_right - inner_left
                iy_min = inner_res['min_y']
                iy_max = inner_res['max_y']
                
                bot_y = iy_min - (1.0 * scale)
                top_y = iy_max + max(0.8, self.cap_height * 0.06) * scale
                mid_y = (top_y + bot_y) * 0.45
                
                if t.get('degree'):
                    degree_res = self.layout_tokens(t['degree'], scale=scale * 0.45)
                    degree_left, degree_right = ink_x_bounds(degree_res)
                    degree_width = degree_right - degree_left
                    for st in degree_res['strokes']:
                        shifted = [[round(cur_x - degree_left + p[0], 3), round(top_y + p[1] - degree_res['max_y'], 3)] for p in st]
                        all_strokes.append(shifted)
                    cur_x += max(0, degree_width - 2.0 * scale)
                custom = personal_radical(self.get_glyph('√') if self.glyphs.get('√',{}).get('strokes') else None, cur_x, bot_y, top_y, iw, scale)
                if custom:
                    radical_strokes, rad_w, radical_right = custom
                    all_strokes.extend(radical_strokes)
                    rad_stroke = [p for st in radical_strokes for p in st]
                else:
                    rad_w = 6.0 * scale
                    rad_stroke = [
                        [round(cur_x, 3), round(mid_y - 1.5 * scale, 3)],
                        [round(cur_x + 1.5 * scale, 3), round(mid_y + 1.0 * scale, 3)],
                        [round(cur_x + 3.2 * scale, 3), round(bot_y, 3)],
                        [round(cur_x + rad_w, 3), round(top_y, 3)]
                    ]
                    rad_stroke.extend(handwritten_bar(cur_x + rad_w, top_y, iw + 2.0 * scale, scale)[1:])
                    all_strokes.append(rad_stroke)
                    radical_right = cur_x + rad_w + iw + 2.0 * scale
                min_y = min(min_y, bot_y)
                max_y = max(max_y, max(p[1] for p in rad_stroke))
                
                for st in inner_res['strokes']:
                    t_st = [[round(cur_x + rad_w + (1.0 * scale) - inner_left + pt[0], 3), round(pt[1], 3)] for pt in st]
                    all_strokes.append(t_st)
                    
                cur_x = max(radical_right, cur_x + rad_w + iw + 2.0 * scale) + 1.5 * scale
                
            elif tt == 'group':
                grp_res = self.layout_tokens(t['inner'], scale=scale)
                for st in grp_res['strokes']:
                    t_st = [[round(cur_x + pt[0], 3), round(pt[1], 3)] for pt in st]
                    all_strokes.append(t_st)
                    for pt in t_st:
                        min_y = min(min_y, pt[1])
                        max_y = max(max_y, pt[1])
                cur_x += grp_res['width']

            if tt not in ('sup','sub','space'):
                atom = [p for st in all_strokes[stroke_start:] for p in st]
                if atom:
                    last_base_bounds=(min(p[0] for p in atom),min(p[1] for p in atom),max(p[0] for p in atom),max(p[1] for p in atom))
            i += 1

        ink_y = [p[1] for stroke in all_strokes for p in stroke]
        if ink_y:
            min_y, max_y = min(ink_y), max(ink_y)

        return {
            'width': cur_x,
            'min_y': min_y,
            'max_y': max_y,
            'strokes': all_strokes
        }


class FormulaEngine:
    def __init__(self):
        # Common presets for quick user selection
        self.presets = {
            "quadratic": {
                "name": "Квадратное уравнение",
                "latex": r"x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}",
                "unicode": "x = (-b ± √(b² - 4ac)) / (2a)"
            },
            "pythagoras": {
                "name": "Теорема Пифагора",
                "latex": r"c = \sqrt{a^2 + b^2}",
                "unicode": "c = √(a² + b²)"
            },
            "discriminant": {
                "name": "Дискриминант",
                "latex": r"D = b^2 - 4ac",
                "unicode": "D = b² - 4ac"
            },
            "integral_gauss": {
                "name": "Интеграл Гаусса",
                "latex": r"\int_{-\infty}^{\infty} e^{-x^2} dx = \sqrt{\pi}",
                "unicode": "∫_{-∞}^{∞} e^(-x²) dx = √π"
            },
            "sum_series": {
                "name": "Сумма ряда",
                "latex": r"\sum_{k=1}^{\infty} \frac{1}{k^2} = \frac{\pi^2}{6}",
                "unicode": "∑_{k=1}^{∞} 1/k² = π²/6"
            },
            "euler": {
                "name": "Тождество Эйлера",
                "latex": r"e^{i\pi} + 1 = 0",
                "unicode": "e^(iπ) + 1 = 0"
            },
            "ohm": {
                "name": "Закон Ома",
                "latex": r"I = \frac{U}{R}",
                "unicode": "I = U / R"
            },
            "gravity": {
                "name": "Закон тяготения Ньютона",
                "latex": r"F = G \frac{m_1 m_2}{r^2}",
                "unicode": "F = G · (m₁ · m₂) / r²"
            },
            "derivative_frac": {
                "name": "Производная частного",
                "latex": r"\left(\frac{u}{v}\right)' = \frac{u'v - uv'}{v^2}",
                "unicode": "(u / v)' = (u'v - uv') / v²"
            },
            "trig_identity": {
                "name": "Основное тригонометрическое тождество",
                "latex": r"\sin^2 \alpha + \cos^2 \alpha = 1",
                "unicode": "sin²(α) + cos²(α) = 1"
            },
            "limit": {
                "name": "Первый замечательный предел",
                "latex": r"\lim_{x \to 0} \frac{\sin x}{x} = 1",
                "unicode": "lim(x→0) (sin x) / x = 1"
            }
        }

    def render_handwritten(
        self,
        latex_str: str,
        font_glyphs: Dict[str, Any],
        cap_height: float = 20.0,
        target_height_mm: Optional[float] = None,
        target_width_mm: Optional[float] = None,
        x_mm: float = 0.0,
        y_mm: float = 0.0,
        stroke_width_mm: float = 0.35,
        glyph_size_mm: Optional[float] = None,
        humanize=None
    ) -> Dict[str, Any]:
        """
        Renders mathematical formula using user's handwritten font glyphs.
        """
        raw_code = (latex_str or "").strip()
        if not raw_code:
            return {"success": False, "error": "Пустая формула"}

        try:
            tokens, warnings = _parse(raw_code)
            if not tokens:
                return {"success": False, "error": "Не удалось разобрать формулу"}

            layout_engine = HandwrittenFormulaLayout(font_glyphs, cap_height=cap_height,variant_seed=raw_code,humanize=humanize)
            layout = layout_engine.layout_tokens(tokens, scale=1.0)
            if sum(map(len, layout['strokes'])) > MAX_POINTS:
                raise FormulaLimit()
            
            ink_x=[p[0] for st in layout['strokes'] for p in st]
            origin_x=min(ink_x) if glyph_size_mm and ink_x else 0.0
            raw_w=(max(ink_x)-origin_x) if glyph_size_mm and ink_x else layout['width']
            raw_h = layout['max_y'] - layout['min_y']
            if raw_w <= 0: raw_w = 1.0
            if raw_h <= 0: raw_h = 1.0
            
            if glyph_size_mm and glyph_size_mm > 0:
                scale=glyph_size_mm / max(1.0,cap_height)
            elif target_height_mm and target_height_mm > 0:
                scale = target_height_mm / raw_h
            elif target_width_mm and target_width_mm > 0:
                scale = target_width_mm / raw_w
            else:
                scale = 12.0 / raw_h
                
            w_mm = round(raw_w * scale, 2)
            h_mm = round(raw_h * scale, 2)
            
            final_strokes: List[List[List[float]]] = []
            total_pts = 0
            max_y = layout['max_y']
            
            for st in layout['strokes']:
                if len(st) < 2:
                    continue
                new_st = []
                for pt in st:
                    px = round(x_mm + (pt[0]-origin_x) * scale, 3)
                    py = round(y_mm + (max_y - pt[1]) * scale, 3)
                    new_st.append([px, py])
                final_strokes.append(new_st)
                total_pts += len(new_st)

            # Generate SVG preview with selected stroke width (delicate 0.35mm default)
            pad = 4.0
            svg_w = w_mm + pad * 2
            svg_h = h_mm + pad * 2
            path_data = []
            for st in final_strokes:
                p0 = st[0]
                cmd = f"M {p0[0] - x_mm + pad:.2f} {p0[1] - y_mm + pad:.2f}"
                for pt in st[1:]:
                    cmd += f" L {pt[0] - x_mm + pad:.2f} {pt[1] - y_mm + pad:.2f}"
                path_data.append(cmd)
                
            full_d = " ".join(path_data)
            svg_str = (
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.2f} {svg_h:.2f}" '
                f'width="{svg_w * 4.5:.1f}" height="{svg_h * 4.5:.1f}">\n'
                f'  <path d="{full_d}" fill="none" stroke="#1e3a8a" stroke-width="{stroke_width_mm:.2f}" stroke-linecap="round" stroke-linejoin="round"/>\n'
                f'</svg>'
            )

            plotter_strokes: List[List[List[float]]] = list(final_strokes)
            if stroke_width_mm > 0.45:
                # Add offset passes so real pen plotters draw bold formulas naturally
                offsets = []
                if stroke_width_mm <= 0.75:
                    offsets = [(0.09, 0.09)]
                else:
                    offsets = [(0.10, 0.10), (-0.10, -0.10)]
                for dx, dy in offsets:
                    for st in final_strokes:
                        off_st = [[round(p[0] + dx, 3), round(p[1] + dy, 3)] for p in st]
                        plotter_strokes.append(off_st)

            return {
                "success": True,
                "strokes": plotter_strokes,
                "x": x_mm,
                "y": y_mm,
                "width_mm": w_mm,
                "height_mm": h_mm,
                "stroke_width_mm": stroke_width_mm,
                "latex": raw_code,
                "unicode_math": latex_to_unicode(raw_code),
                "stroke_count": len(plotter_strokes),
                "point_count": total_pts * (len(plotter_strokes) // max(1, len(final_strokes))),
                "svg": svg_str,
                "baseline_offset_mm": round(layout["max_y"]*scale,3),
                "glyph_size_mm": glyph_size_mm,
                "is_handwritten": True,
                "warnings": warnings
            }
        except FormulaLimit as e:
            return {"success": False, "error": str(e), "warnings": ["limit"]}
        except Exception as e:
            return {"success": False, "error": f"Ошибка рукописной формулы: {e}"}

    def render_classic_latex(
        self,
        latex_str: str,
        font_size: float = 14.0,
        target_height_mm: Optional[float] = None,
        target_width_mm: Optional[float] = None,
        x_mm: float = 0.0,
        y_mm: float = 0.0,
        stroke_width_mm: float = 0.35
    ) -> Dict[str, Any]:
        """
        Parses LaTeX math formula via Matplotlib TextPath into pen strokes in millimeter coordinates.
        """
        raw_code = (latex_str or "").strip()
        if not raw_code:
            return {"success": False, "error": "Пустая формула"}

        while raw_code.startswith("$") and raw_code.endswith("$") and len(raw_code) >= 2:
            raw_code = raw_code[1:-1].strip()

        if len(raw_code) > MAX_INPUT:
            return {"success": False, "error": str(FormulaLimit()), "warnings": ["limit"]}
        if _COMPLEX.search(raw_code):
            # The plain-text editor needs the same multi-line geometry. Use
            # outlines for the glyphs and keep all row/column rules identical.
            try:
                tokens = parse_latex(raw_code)
                chars = set(_literal_chars(tokens))
                if len(chars) > 512:
                    raise FormulaLimit()
                outlines = {ch: _outline(ch) for ch in chars}
                size = None if target_height_mm or target_width_mm else font_size * .35 * 20 / 27.43
                result = self.render_handwritten(
                    raw_code, outlines, 20., target_height_mm, target_width_mm,
                    x_mm, y_mm, stroke_width_mm, size)
                if result.get("success"):
                    result.update(is_handwritten=False, em_mm=font_size * .35)
                return result
            except FormulaLimit as exc:
                return {"success": False, "error": str(exc), "warnings": ["limit"]}

        formula_expr = f"${raw_code}$"

        try:
            tp = TextPath((0, 0), formula_expr, size=font_size)
            polys = tp.to_polygons()
            if not polys:
                return {"success": False, "error": "Символы не сгенерированы"}
        except Exception as e:
            return {"success": False, "error": f"Ошибка синтаксиса формулы: {e}"}

        try:
            all_pts = np.vstack(polys)
            min_x, min_y = all_pts.min(axis=0)
            max_x, max_y = all_pts.max(axis=0)
            raw_w = float(max_x - min_x)
            raw_h = float(max_y - min_y)
            if raw_h <= 0: raw_h = 1.0
            if raw_w <= 0: raw_w = 1.0
        except Exception as e:
            return {"success": False, "error": f"Ошибка геометрии: {e}"}

        scale = 0.35
        if target_height_mm is not None and target_height_mm > 0:
            scale = target_height_mm / raw_h
        elif target_width_mm is not None and target_width_mm > 0:
            scale = target_width_mm / raw_w

        width_mm = round(raw_w * scale, 2)
        height_mm = round(raw_h * scale, 2)

        final_strokes: List[List[List[float]]] = []
        total_pts = 0

        for poly in polys:
            if len(poly) < 2:
                continue
            poly_f32 = np.ascontiguousarray(poly, dtype=np.float32).reshape((-1, 1, 2))
            approx = cv2.approxPolyDP(poly_f32, 0.06, True).reshape((-1, 2))

            st: List[List[float]] = []
            for pt in approx:
                px = round(x_mm + (float(pt[0]) - min_x) * scale, 3)
                py = round(y_mm + (max_y - float(pt[1])) * scale, 3)
                st.append([px, py])

            if len(st) >= 3 and (st[0] != st[-1]):
                st.append(list(st[0]))

            if len(st) >= 2:
                final_strokes.append(st)
                total_pts += len(st)

        pad = 4.0
        svg_w = width_mm + pad * 2
        svg_h = height_mm + pad * 2
        path_data = []
        for st in final_strokes:
            if not st:
                continue
            p0 = st[0]
            cmd = f"M {p0[0] - x_mm + pad:.2f} {p0[1] - y_mm + pad:.2f}"
            for pt in st[1:]:
                cmd += f" L {pt[0] - x_mm + pad:.2f} {pt[1] - y_mm + pad:.2f}"
            path_data.append(cmd)

        full_d = " ".join(path_data)
        svg_str = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.2f} {svg_h:.2f}" '
            f'width="{svg_w * 4.5:.1f}" height="{svg_h * 4.5:.1f}">\n'
            f'  <path d="{full_d}" fill="none" stroke="#1e3a8a" stroke-width="{stroke_width_mm:.2f}" stroke-linecap="round" stroke-linejoin="round"/>\n'
            f'</svg>'
        )

        return {
            "success": True,
            "strokes": final_strokes,
            "x": x_mm,
            "y": y_mm,
            "width_mm": width_mm,
            "height_mm": height_mm,
            "stroke_width_mm": stroke_width_mm,
            "latex": raw_code,
            "unicode_math": latex_to_unicode(raw_code),
            "stroke_count": len(final_strokes),
            "point_count": total_pts,
            "svg": svg_str,
            "is_handwritten": False,
            "baseline_offset_mm": round(max_y*scale,3),
            "em_mm": font_size*scale
        }

    def render_latex(
        self,
        latex_str: str,
        font_size: float = 14.0,
        target_height_mm: Optional[float] = None,
        target_width_mm: Optional[float] = None,
        x_mm: float = 0.0,
        y_mm: float = 0.0,
        font_glyphs: Optional[Dict[str, Any]] = None,
        cap_height: float = 20.0,
        stroke_width_mm: float = 0.35,
        glyph_size_mm: Optional[float] = None,
        humanize=None
    ) -> Dict[str, Any]:
        """
        Primary entry point:
        If font_glyphs is provided, renders using authentic handwritten font strokes!
        Gracefully falls back to classic Matplotlib vector paths if needed.
        """
        if font_glyphs:
            hw_res = self.render_handwritten(
                latex_str,
                font_glyphs,
                cap_height=cap_height,
                target_height_mm=target_height_mm,
                target_width_mm=target_width_mm,
                x_mm=x_mm,
                y_mm=y_mm,
                stroke_width_mm=stroke_width_mm,
                glyph_size_mm=glyph_size_mm,humanize=humanize
            )
            if hw_res.get('warnings') == ['limit'] or hw_res.get("success") and hw_res.get("stroke_count", 0) > 0:
                return hw_res

        # Fallback to classic Matplotlib TextPath
        return self.render_classic_latex(
            latex_str,
            font_size=font_size,
            target_height_mm=target_height_mm,
            target_width_mm=target_width_mm,
            x_mm=x_mm,
            y_mm=y_mm,
            stroke_width_mm=stroke_width_mm
        )

    def render_svg(self, latex_str: str, font_size_pt: int = 16) -> Dict[str, Any]:
        """
        Renders an SVG representation of the formula for browser preview.
        """
        raw_code = (latex_str or "").strip()
        while raw_code.startswith("$") and raw_code.endswith("$") and len(raw_code) >= 2:
            raw_code = raw_code[1:-1].strip()

        if not raw_code:
            return {"success": False, "svg": "", "error": "Пустая формула"}
        if _COMPLEX.search(raw_code):
            return self.render_classic_latex(raw_code, font_size=font_size_pt)

        formula_expr = f"${raw_code}$"

        try:
            fig = plt.figure(figsize=(5, 1.2), dpi=120)
            plt.text(
                0.5, 0.5, formula_expr,
                fontsize=font_size_pt,
                ha='center', va='center',
                color='#0f172a'
            )
            plt.axis('off')
            buf = io.BytesIO()
            plt.savefig(buf, format='svg', bbox_inches='tight', pad_inches=0.08, transparent=True)
            plt.close(fig)
            svg_str = buf.getvalue().decode('utf-8')
            return {"success": True, "svg": svg_str, "latex": raw_code}
        except Exception as e:
            try:
                plt.close('all')
            except Exception:
                pass
            return {"success": False, "svg": "", "error": str(e)}


formula_engine = FormulaEngine()
