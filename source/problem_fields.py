"""Normalize pasted school-problem data while retaining mathematical structure."""
import re
from formula_engine import GREEK_MAP, SYMBOL_MAP, unicode_to_latex

def clean(value):
    text = str(value or '').replace('$$', '').replace('$', '')
    text = re.sub(r'\\(?:left|right)\b', '', text)
    text = re.sub(r'\\(?:mathrm|text|textrm|operatorname)\s*\{([^{}]*)\}', r'\1', text)
    symbols = {**GREEK_MAP, **SYMBOL_MAP, 'circ':'°', 'degree':'°'}
    text = re.sub(r'\\([A-Za-z]+)\b', lambda m:symbols.get(m.group(1),m.group()), text)
    text = text.replace(r'\%', '%').replace(r'\,', ' ').replace(r'\;', ' ')
    text = re.sub(r'\^\s*\{?\s*°\s*\}?', '°', text)
    text = re.sub(r'\{([A-Za-zΑ-ωА-Яа-яЁё0-9]+)\}(?=[_^°])', r'\1', text)
    return text

def entries(value, heading):
    text = re.sub(r'^\s*'+heading+r'\s*[:：]?\s*', '', clean(value), flags=re.I)
    parts=[];buffer=[];depth=0
    for i,ch in enumerate(text):
        if ch in '{([':depth+=1
        elif ch in '})]':depth=max(0,depth-1)
        decimal = ch==',' and i>0 and i+1<len(text) and text[i-1].isdigit() and text[i+1].isdigit()
        if depth==0 and (ch=='\n' or (ch in ',;' and not decimal)):
            parts.append(''.join(buffer));buffer=[]
        else:buffer.append(' ' if ch=='\n' else ch)
    parts.append(''.join(buffer))
    result=[]
    for part in parts:
        # Some Word equations contain several independent assignments on one line.
        subparts=re.split(r'\s+(?=(?:\\[A-Za-z]+|[A-Za-zΑ-ωА-Яа-яЁё](?:_\{[^{}]+\}|_[A-Za-z0-9]+)?)\s*=)',part)
        for item in subparts:
            item=item.strip().rstrip(' .;')
            if item:result.append(item)
    return result

def normalize_fields(given,find=''):
    given=clean(given)
    split=re.split(r'\bНайти\s*[:：]',given,maxsplit=1,flags=re.I)
    if len(split)>1:
        given=split[0]
        if not str(find).strip():find=split[1]
    return entries(given,'Дано'),entries(find,'Найти')

def math_row(entry):
    # A thin nonprinting TeX spacer separates a numeric value from its unit.
    value=unicode_to_latex(entry)
    value=re.sub(r'(?<=[0-9])\s+(?=[А-Яа-яЁёA-Za-z])',lambda m:r'\,',value)
    return '$'+value+'$'
