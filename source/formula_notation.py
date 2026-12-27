"""A small bounded TeX reader for the plotter. Each command consumes its own arguments."""
import re

MAX_INPUT = 16384
MAX_DEPTH = 36
MAX_ROWS = 64
MAX_COLS = 32
MAX_CELLS = 512
MAX_POINTS = 250000
COMMAND = re.compile(r'\\([A-Za-z]+|[\s\S])')
LIMITS = re.compile(r'\s*\\limits(?![A-Za-z])')
GROUP_NAME = re.compile(r'\s*\{([^{}\\]{0,80})\}')
GRID_NAMES = frozenset('matrix pmatrix bmatrix Bmatrix vmatrix Vmatrix cases dcases aligned align split '
                       'gathered gather smallmatrix array'.split())
MARKS = frozenset('vec overrightarrow overleftarrow overleftrightarrow hat widehat tilde widetilde '
                  'dot ddot dddot check breve acute grave overbrace underbrace'.split())
WORD_OPS = frozenset('sin cos tan cot arcsin arccos arctan arccot tg ctg ln log lg lim exp max min '
                     'det gcd sup inf arg dim mod sec csc sinh cosh tanh coth Pr ker'.split())
WRAPPERS = frozenset('text operatorname textrm mathrm mathsf mathit mathtt mathbf mathnormal '
                     'textnormal boldsymbol'.split())
SPACES = {'quad': 8, 'qquad': 16, 'enspace': 2, 'thinspace': 2, ',': 2, ';': 3, ':': 3, ' ': 4, '!': 0}
FENCES = {'langle': '⟨', 'rangle': '⟩', 'lvert': '|', 'rvert': '|', 'vert': '|', 'lVert': '‖',
          'rVert': '‖', 'Vert': '‖', 'lbrace': '{', 'rbrace': '}', 'lbrack': '[', 'rbrack': ']',
          'lfloor': '⌊', 'rfloor': '⌋', 'lceil': '⌈', 'rceil': '⌉', '(': '(', ')': ')', '{': '{',
          '}': '}', '|': '‖', '.': ''}
GRID_FENCES = {'pmatrix': '()', 'bmatrix': '[]', 'Bmatrix': '{}', 'vmatrix': '||',
               'Vmatrix': '‖‖', 'cases': ('{', ''), 'dcases': ('{', '')}
ARROW_SYMBOLS = {
    'to': '→', 'gets': '←', 'rightarrow': '→', 'leftarrow': '←', 'leftrightarrow': '↔',
    'Rightarrow': '⇒', 'Leftarrow': '⇐', 'Leftrightarrow': '⇔', 'implies': '⇒', 'iff': '⇔',
    'longrightarrow': '⟶', 'longleftarrow': '⟵', 'longleftrightarrow': '⟷', 'mapsto': '↦',
    'Longrightarrow': '⟹', 'Longleftarrow': '⟸', 'Longleftrightarrow': '⟺',
    'uparrow': '↑', 'downarrow': '↓', 'updownarrow': '↕', 'nearrow': '↗', 'searrow': '↘',
    'swarrow': '↙', 'nwarrow': '↖', 'rightleftharpoons': '⇌',
    'Uparrow': '⇑', 'Downarrow': '⇓', 'Updownarrow': '⇕'
}


class FormulaLimit(ValueError):
    def __init__(self):
        super().__init__('Слишком сложная формула. Разделите её на несколько выражений.')


def _chars(value):
    return [{'type': 'char', 'char': c} for c in value]


class Reader:
    def __init__(self, value, symbols):
        if len(value) > MAX_INPUT:
            raise FormulaLimit()
        self.s = value
        self.symbols = symbols
        self.i = 0
        self.warnings = []
        self.cells = 0

    def warn(self, value='syntax'):
        if len(self.warnings) < 12 and value not in self.warnings:
            self.warnings.append(value)

    def spaces(self):
        while self.i < len(self.s) and self.s[self.i].isspace():
            self.i += 1

    def command(self):
        match = COMMAND.match(self.s, self.i)
        if not match:
            self.warn()
            self.i += 1
            return ''
        self.i = match.end()
        return match[1]

    def name(self):
        m = GROUP_NAME.match(self.s, self.i)
        if not m:
            self.warn()
            return ''
        self.i = m.end()
        return m[1].strip()

    def fence(self):
        self.spaces()
        if self.i < len(self.s):
            if self.s[self.i] == '\\':
                command = self.command()
                if command in FENCES:
                    return FENCES[command]
                self.warn('\\' + command[:60])
            elif self.s[self.i] in '()[]|.⟨⟩‖⌊⌋⌈⌉':
                self.i += 1
                return self.s[self.i - 1].replace('.', '')
        self.warn()
        return ''

    def argument(self, depth, text=False):
        self.spaces()
        if self.i >= len(self.s) or self.s[self.i] == '}':
            self.warn()
            return []
        if self.s[self.i] == '{':
            self.i += 1
            return self.sequence(depth + 1, '}', text=text)
        return self.atom(depth + 1, text)

    def grid(self, depth, name):
        kind = name.rstrip('*')
        spec = ''
        if kind == 'array':
            spec = self.name().replace(' ', '')
            if not spec or not re.fullmatch('[clr|]+', spec):
                self.warn()
                spec = ''
        if kind not in GRID_NAMES:
            self.warn('\\begin{' + name + '}')
            kind = 'matrix'
        rows, row = [], []
        while True:
            if len(rows) >= MAX_ROWS or len(row) >= MAX_COLS or self.cells >= MAX_CELLS:
                raise FormulaLimit()
            self.cells += 1
            cell = self.sequence(depth + 1, 'grid')
            self.spaces()
            at_end = self.i == len(self.s) or self.s.startswith(r'\end', self.i)
            if not at_end or cell or row or not rows:
                row.append(cell)
            if at_end:
                if row:
                    rows.append(row)
                if self.i == len(self.s):
                    self.warn()
                else:
                    self.command()
                    close = self.name()
                    if close != name:
                        self.warn('\\end{' + close + '}')
                break
            if self.s[self.i] == '&':
                self.i += 1
            else:
                self.command()
                rows.append(row)
                row = []
                self.spaces()
                if self.i < len(self.s) and self.s[self.i] == '[':
                    # Explicit row spacing is advisory. Never let it overlap real ink.
                    space = re.match(r'\[\s*[-+]?[.\d]+\s*(?:pt|mm|cm|em|ex)\s*\]', self.s[self.i:])
                    if space:
                        self.i += space.end()
        if len(rows) * max(map(len, rows)) > MAX_CELLS:
            raise FormulaLimit()
        if not any(cell for row in rows for cell in row):
            self.warn()
        return {'type': 'grid', 'kind': kind, 'rows': rows, 'spec': spec}

    def sequence(self, depth=0, stop='', text=False):
        if depth > MAX_DEPTH:
            raise FormulaLimit()
        tokens = []
        while self.i < len(self.s):
            c = self.s[self.i]
            if c.isspace():
                self.spaces()
                if text:
                    tokens.append({'type': 'space', 'width': 5})
                continue
            if stop == 'grid' and c == '&':
                break
            if stop in ('}', ']') and c == stop:
                self.i += 1
                return tokens
            if c == '\\' and stop in ('right', 'grid'):
                m = COMMAND.match(self.s, self.i)
                if m and stop == 'right' and m[1] == 'right':
                    return tokens
                if m and stop == 'grid' and m[1] in ('\\', 'cr', 'end', 'newline'):
                    break
            tokens.extend(self.atom(depth, text))
        if stop and stop != 'grid':
            self.warn()
        return tokens

    def atom(self, depth, text):
        if depth > MAX_DEPTH:
            raise FormulaLimit()
        c = self.s[self.i]
        if c != '\\':
            self.i += 1
            if c in '^_' and not text:
                return [{'type': 'sup' if c == '^' else 'sub', 'inner': self.argument(depth)}]
            if c == '{':
                return [{'type': 'group', 'inner': self.sequence(depth + 1, '}', text=text)}]
            if c == '}':
                self.warn()
            return _chars(c)
        cmd = self.command()
        if cmd in SPACES:
            return [{'type': 'space', 'width': SPACES[cmd]}]
        if cmd in ('boxed', 'overline', 'bar', 'underline'):
            return [{'type': 'overline' if cmd == 'bar' else cmd, 'inner': self.argument(depth)}]
        if cmd in MARKS:
            inner = self.argument(depth)
            if not inner:
                self.warn()
            return [{'type': 'accent', 'name': cmd, 'inner': inner}]
        if cmd in ('frac', 'dfrac', 'tfrac'):
            num, den = self.argument(depth), self.argument(depth)
            if not num or not den:
                self.warn()
            return [{'type': 'frac', 'num': num, 'den': den}]
        if cmd in ('binom', 'dbinom', 'tbinom'):
            return [{'type': 'grid', 'kind': 'pmatrix', 'rows': [[self.argument(depth)], [self.argument(depth)]], 'spec': ''}]
        if cmd in ('overset', 'underset', 'stackrel'):
            return [{'type': 'label', 'under': cmd == 'underset', 'note': self.argument(depth),
                     'inner': self.argument(depth)}]
        if cmd == 'sqrt':
            self.spaces()
            degree = []
            if self.i < len(self.s) and self.s[self.i] == '[':
                self.i += 1
                degree = self.sequence(depth + 1, ']')
            return [{'type': 'sqrt', 'degree': degree, 'inner': self.argument(depth)}]
        if cmd == 'begin':
            return [self.grid(depth, self.name())]
        if cmd == 'left':
            left = self.fence()
            inner = self.sequence(depth + 1, 'right')
            right = ''
            if self.i < len(self.s):
                self.command()
                right = self.fence()
            return [{'type': 'delimited', 'left': left, 'right': right, 'inner': inner}]
        if cmd in FENCES:
            return _chars(FENCES[cmd])
        if cmd in ('sum', 'prod', 'int', 'iint', 'iiint', 'oint', 'lim', 'min', 'max', 'sup', 'inf'):
            labels = LIMITS.match(self.s, self.i)
            if labels:
                self.i = labels.end()
                base = _chars(self.symbols.get(cmd, cmd))
                seen = set()
                self.spaces()
                while self.i < len(self.s) and self.s[self.i] in '^_' and self.s[self.i] not in seen:
                    marker = self.s[self.i]
                    self.i += 1
                    seen.add(marker)
                    base = [{'type': 'label', 'under': marker == '_', 'note': self.argument(depth),
                             'inner': base}]
                    self.spaces()
                if not seen:
                    self.warn()
                return base
        if cmd in self.symbols:
            return _chars(self.symbols[cmd])
        if cmd in WORD_OPS:
            return _chars(cmd)
        if cmd in WRAPPERS:
            return [{'type': 'group', 'inner': self.argument(depth, text=cmd.startswith('text'))}]
        if cmd in ('%', '#', '$', '&', '_', '^'):
            return _chars(cmd)
        if cmd in ('displaystyle', 'textstyle', 'scriptstyle', 'nolimits'):
            return []
        self.warn('\\' + cmd[:60])
        # Preserve the legacy literal rendering. The interface can now flag it
        # without destroying the expression in existing documents.
        return _chars(cmd)


def readable(tokens, supers, subs):
    """Produce compact text when a platform cannot show the actual paths."""
    def inside(seq):
        return readable(seq, supers, subs)

    marks = {'vec': '\u20d7', 'overrightarrow': '\u20d7', 'overleftarrow': '\u20d6',
             'overleftrightarrow': '\u20e1', 'hat': '\u0302', 'widehat': '\u0302',
             'tilde': '\u0303', 'widetilde': '\u0303', 'dot': '\u0307', 'ddot': '\u0308',
             'dddot': '\u20db', 'check': '\u030c', 'breve': '\u0306', 'acute': '\u0301',
             'grave': '\u0300', 'overbrace': '⏞', 'underbrace': '⏟'}
    out = []
    for token in tokens:
        kind = token['type']
        inner = inside(token['inner']) if 'inner' in token else ''
        if kind == 'char':
            out.append(token['char'])
        elif kind == 'space':
            out.append(' ')
        elif kind == 'grid':
            left, right = GRID_FENCES.get(token['kind'], ('', ''))
            sep = ' ' if token['kind'] in ('cases', 'dcases', 'aligned', 'align', 'split') else ', '
            out.append(left + '; '.join(sep.join(inside(c) for c in row) for row in token['rows']) + right)
        elif kind == 'delimited':
            out.append(token['left'] + inner + token['right'])
        elif kind == 'label':
            out.append(inner + ('_' if token['under'] else '^') + '(' + inside(token['note']) + ')')
        elif kind == 'accent':
            out.append(inner + marks[token['name']])
        elif kind == 'boxed':
            out.append('⟦' + inner + '⟧')
        elif kind in ('overline', 'underline'):
            out.append(''.join(c + ('\u0305' if kind == 'overline' else '\u0332') for c in inner))
        elif kind in ('sup', 'sub'):
            table = supers if kind == 'sup' else subs
            out.append(''.join(table[c] for c in inner) if all(c in table for c in inner)
                       else ('^' if kind == 'sup' else '_') + '(' + inner + ')')
        elif kind == 'sqrt':
            out.append(''.join(supers.get(c, c) for c in inside(token['degree'])) + '√(' + inner + ')')
        elif kind == 'frac':
            out.append('(' + inside(token['num']) + ')/(' + inside(token['den']) + ')')
        else:
            out.append(inner)
    return ''.join(out)

