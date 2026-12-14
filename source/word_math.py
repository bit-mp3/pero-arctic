"""Read native Word equations without losing their fraction/script/root structure."""
import xml.etree.ElementTree as ET
from formula_engine import unicode_to_latex
M = 'http://schemas.openxmlformats.org/officeDocument/2006/math'
W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
NS = {'m': M, 'w': W}

def omml_to_latex(node):
    tag = node.tag.rsplit('}', 1)[-1]
    def part(name):
        child = node.find('m:' + name, NS)
        return omml_to_latex(child) if child is not None else ''
    if tag.endswith('Pr') or tag in ('ctrlPr', 'rPr'):
        return ''
    if tag == 't':
        value = (node.text or '').replace('−', '-').replace('⋅', '·').replace('∘', '°')
        return unicode_to_latex(value)
    if tag == 'f':
        return r'\frac{' + part('num') + '}{' + part('den') + '}'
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
        base = '{' + part('e') + '}'
        sub, sup = part('sub'), part('sup')
        script = ('_{' + sub + '}' if sub else '') + ('^{' + sup + '}' if sup else '')
        return ('{}' + script + base) if tag == 'sPre' else base + script
    if tag == 'rad':
        degree = part('deg')
        hidden = node.find('m:radPr/m:degHide', NS)
        if hidden is not None and hidden.get('{' + M + '}val', '1') not in ('0', 'false', 'off'):
            degree = ''
        return r'\sqrt' + ('[' + degree + ']' if degree else '') + '{' + part('e') + '}'
    if tag == 'd':
        props = node.find('m:dPr', NS)
        def prop(name, default):
            item = props.find('m:' + name, NS) if props is not None else None
            return item.get('{' + M + '}val', default) if item is not None else default
        return prop('begChr', '(') + prop('sepChr', '|').join(omml_to_latex(e) for e in node.findall('m:e', NS)) + prop('endChr', ')')
    if tag in ('oMath', 'oMathPara', 'r', 'e', 'num', 'den', 'sub', 'sup', 'deg', 'fName', 'func', 'box', 'borderBox'):
        # Separate runs so TeX command names cannot absorb a following letter.
        return ' '.join(filter(None, (omml_to_latex(c) for c in node)))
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
