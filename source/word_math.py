"""Read native Word equations without losing their fraction/script/root structure."""
import xml.etree.ElementTree as ET
from formula_engine import unicode_to_latex
from formula_notation import FormulaLimit, GRID_FENCES, MAX_CELLS, MAX_COLS, MAX_ROWS
M = 'http://schemas.openxmlformats.org/officeDocument/2006/math'
W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
NS = {'m': M, 'w': W}

ACCENTS = {'\u20d7':'vec', '→':'overrightarrow', '\u20d6':'overleftarrow', '←':'overleftarrow',
           '\u20e1':'overleftrightarrow', '↔':'overleftrightarrow', '\u0302':'hat', '^':'widehat',
           '\u0303':'tilde', '~':'widetilde', '\u0307':'dot', '\u0308':'ddot', '\u20db':'dddot',
           '\u030c':'check', '\u0306':'breve', '\u0301':'acute', '\u0300':'grave', '\u0305':'overline',
           '\u0304':'bar', '¯':'bar', '⏞':'overbrace', '⏟':'underbrace'}
DELIMS = {'':'.', '{':r'\{','}':r'\}', '⟨':r'\langle ', '⟩':r'\rangle ', '‖':r'\Vert ',
          '⌊':r'\lfloor ', '⌋':r'\rfloor ', '⌈':r'\lceil ', '⌉':r'\rceil '}


def _environment(kind, content):
    return r'\begin{' + kind + '}' + content + r'\end{' + kind + '}'


def omml_to_latex(node, _depth=0):
    if _depth > 90:
        raise FormulaLimit()
    tag = node.tag.rsplit('}', 1)[-1]
    def convert(child):
        return omml_to_latex(child, _depth + 1)
    def part(name):
        child = node.find('m:' + name, NS)
        return convert(child) if child is not None else ''
    def property_of(name, default=''):
        item = node.find('m:' + tag + 'Pr/m:' + name, NS)
        return item.get('{' + M + '}val', default) if item is not None else default
    if tag.endswith('Pr') or tag in ('ctrlPr', 'rPr'):
        return ''
    if tag == 'r':
        aligned = property_of('aln', None)
        mark = node.find('m:rPr/m:aln', NS) is not None and aligned not in ('0', 'false', 'off')
        value = ' '.join(filter(None, (convert(c) for c in node)))
        if node.find('m:rPr/m:nor', NS) is not None and property_of('nor') not in ('0', 'false', 'off'):
            raw = ''.join(t.text or '' for t in node.findall('m:t', NS))
            value = r'\text{' + ''.join('\\'+c if c in '{}&#%_^' else c for c in raw) + '}'
        return ('&' if mark and not value.startswith('&') else '') + value
    if tag == 't':
        value = (node.text or '').replace('−', '-').replace('⋅', '·').replace('∘', '°')
        # A Unicode sign can inject a TeX separator. Keep the variant seed
        # stable after a second DOCX save. Normal prose runs use the raw text.
        return ' '.join(unicode_to_latex(value).split())
    if tag == 'f':
        return r'\frac{' + part('num') + '}{' + part('den') + '}'
    if tag in ('m', 'eqArr'):
        entries = node.findall('m:mr' if tag == 'm' else 'm:e', NS)
        if not entries or len(entries) > MAX_ROWS:
            raise FormulaLimit()
        if tag == 'm':
            rows = [r.findall('m:e', NS) for r in entries]
            widest = max(len(row) for row in rows)
            if widest > MAX_COLS or widest * len(rows) > MAX_CELLS:
                raise FormulaLimit()
            content = r'\\'.join('&'.join(convert(c) for c in row) for row in rows)
            return _environment('matrix', content)
        content = r'\\'.join(convert(e) for e in entries)
        return _environment('aligned' if '&' in content else 'gathered', content)
    if tag in ('acc', 'groupChr'):
        sign = property_of('chr', '\u0302' if tag == 'acc' else '⏟')
        inner = part('e')
        if sign in ACCENTS:
            return '\\' + ACCENTS[sign] + '{' + inner + '}'
        place = 'under' if property_of('pos', 'top') == 'bot' else 'over'
        return '\\' + place + 'set{' + sign + '}{' + inner + '}'
    if tag in ('limLow', 'limUpp'):
        op = 'underset' if tag == 'limLow' else 'overset'
        return '\\' + op + '{' + part('lim') + '}{' + part('e') + '}'
    if tag == 'nary':
        character = node.find('m:naryPr/m:chr', NS)
        operator = unicode_to_latex(character.get('{' + M + '}val', '') if character is not None else '∫')
        limits = []
        for name, marker in (('sub', '_'), ('sup', '^')):
            hidden = node.find('m:naryPr/m:' + name + 'Hide', NS)
            if hidden is not None and hidden.get('{' + M + '}val', '1') not in ('0', 'false', 'off'):
                continue
            value = part(name)
            if value:
                limits.append(marker + '{' + value + '}')
        operand = part('e')
        return ' '.join(filter(None, (operator + ''.join(limits), operand)))
    if tag in ('sSup', 'sSub', 'sSubSup', 'sPre'):
        value = part('e')
        base = value if value.startswith((r'\overbrace{', r'\underbrace{')) else '{' + value + '}'
        sub, sup = part('sub'), part('sup')
        script = ('_{' + sub + '}' if sub else '') + ('^{' + sup + '}' if sup else '')
        return ('{}' + script + base) if tag == 'sPre' else base + script
    if tag == 'borderBox':
        hidden = any(node.find('m:borderBoxPr/m:hide'+side, NS) is not None
                     for side in ('Top','Bot','Left','Right'))
        return part('e') if hidden else r'\boxed{' + part('e') + '}'
    if tag == 'bar':
        loc = node.find('m:barPr/m:pos', NS)
        above = loc is not None and loc.get('{'+M+'}val') == 'top'
        return (r'\overline{' if above else r'\underline{') + part('e') + '}'
    if tag == 'rad':
        degree = part('deg')
        hidden = node.find('m:radPr/m:degHide', NS)
        if hidden is not None and hidden.get('{' + M + '}val', '1') not in ('0', 'false', 'off'):
            degree = ''
        return r'\sqrt' + ('[' + degree + ']' if degree else '') + '{' + part('e') + '}'
    if tag == 'd':
        left, right = property_of('begChr', '('), property_of('endChr', ')')
        parts = node.findall('m:e', NS)
        content = property_of('sepChr', '|').join(convert(e) for e in parts)
        if len(parts) == 1:
            args = [c for c in parts[0] if not c.tag.endswith('Pr')]
            if len(args) == 1 and args[0].tag in ('{'+M+'}m', '{'+M+'}eqArr'):
                for kind, (a, b) in GRID_FENCES.items():
                    if (a, b) == (left, right) and (args[0].tag == '{'+M+'}m' or
                                                   kind == 'cases' and content.startswith(r'\begin{gathered}')):
                        return _environment(kind, content[content.find('}')+1:content.rfind(r'\end{')])
        if left in DELIMS or right in DELIMS or left in '([|' and right in ')]|':
            return r'\left' + DELIMS.get(left, left) + content + r'\right' + DELIMS.get(right, right)
        return left + content + right
    if tag in ('oMath', 'oMathPara', 'e', 'num', 'den', 'sub', 'sup', 'deg', 'lim', 'fName', 'func', 'box'):
        # Separate runs so TeX command names cannot absorb a following letter.
        return ' '.join(filter(None, (convert(c) for c in node)))
    if node.tag.startswith('{' + W + '}'):
        return ''
    raise ValueError('Пока не поддерживается элемент формулы Word: ' + tag)

def paragraph_with_math(paragraph):
    def walk(node):
        if node.tag == '{' + M + '}oMathPara':
            expressions = [omml_to_latex(eq) for eq in node.findall('m:oMath', NS)]
            return '\n' + '\n'.join('$$' + e + '$$' for e in expressions if e.strip()) + '\n'
        if node.tag == '{' + M + '}oMath':
            value = omml_to_latex(node)
            return '$' + value + '$' if value.strip() else ''
        if node.tag == '{' + W + '}t':
            return node.text or ''
        if node.tag == '{' + W + '}tab':
            return '\t'
        if node.tag in ('{' + W + '}br', '{' + W + '}cr'):
            return '\n'
        return ''.join(walk(child) for child in node)
    return walk(paragraph).strip('\n')
