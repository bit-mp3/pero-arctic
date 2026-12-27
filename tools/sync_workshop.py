"""Embed the shared workshop modules, including the offline re-sharing template."""
import argparse
import base64
from pathlib import Path
import re

STATIC = Path(__file__).resolve().parents[1] / 'source/static'
BOOT = re.compile(r'<script>window\.PERO_STUDIO_TEMPLATE="([A-Za-z0-9+/=]+)";</script>')
SCRIPT = re.compile(r'<script>(.*?)</script>', re.S)
COMMON = {
    '/* Shared gallery sizing:': 'glyph_height',
    '/* Shared missing-letter chooser,': 'font_fill',
    "(()=>{'use strict';\nfunction parse(value)": 'custom_symbols',
    '/* Bounded simplification in font units:': 'builder_extensions',
    "(()=>{'use strict';const enc=new TextEncoder();": 'builder_share',
    '/* Arrange the existing constructor controls;': 'creator_sidebar',
    '/* Save a complete immutable font snapshot': 'builder_autosave',
}


def module(name):
    code = (STATIC / 'js' / (name + '.js')).read_text(encoding='utf-8').strip()
    if '</script' in code.lower():
        raise ValueError(f'Cannot safely inline {name}')
    # Preserve drawable code points inside strings, use short separators for captions.
    return '<script>' + code.replace('\u2013', '-').replace('\u2014', '-') + '\n</script>'


def sync(page):
    page = BOOT.sub('', page)
    page = re.sub(r'<!-- alphabet-(head|body) -->.*?<!-- /alphabet-\1 -->\n?', '', page, flags=re.S)
    count = {name: 0 for name in COMMON.values()}

    def update(match):
        source = match[1].lstrip()
        for prefix, name in COMMON.items():
            if source.startswith(prefix):
                count[name] += 1
                return module(name)
        return match[0]

    page = SCRIPT.sub(update, page)
    if set(count.values()) != {1}:
        raise ValueError(f'Expected one copy of each shared module, found {count}')
    style = (STATIC / 'css/workshop_languages.css').read_text(encoding='utf-8').strip()
    style += '\n' + (STATIC / 'css/i18n.css').read_text(encoding='utf-8').strip()
    for module_name in ('font_capture', 'glyph_nodes', 'ink_studio'):
        style += '\n' + (STATIC / 'css' / (module_name + '.css')).read_text(encoding='utf-8').strip()
    head = ('<!-- alphabet-head --><link rel="icon" href="data:,">' + module('alphabets')
            + module('glyph_families') + module('i18n_en') + module('i18n')
            + '<style>' + style + '</style><!-- /alphabet-head -->\n')
    end = '<!-- alphabet-body -->' + ''.join(module(name) for name in (
        'glyph_size_control', 'builder_language', 'font_capture', 'glyph_nodes', 'workshop_help', 'ink_studio')) + '<!-- /alphabet-body -->\n'
    if page.count('</body>') != 1 or len(re.findall(r'</head>\s*<body\b', page)) != 1:
        raise ValueError('Malformed workshop page')
    page = page.replace('</head>', head + '</head>', 1).replace('</body>', end + '</body>')
    encoded = base64.b64encode(page.encode('utf-8')).decode('ascii')
    template = '<script>window.PERO_STUDIO_TEMPLATE="' + encoded + '";</script>'
    result = page.replace('</head>', template + '</head>', 1)
    if base64.b64decode(BOOT.search(result)[1], validate=True) != BOOT.sub('', result).encode('utf-8'):
        raise ValueError('Shared workshop and outer page differ')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Fail if the offline page needs rebuilding')
    args = parser.parse_args()
    file = STATIC / 'handwriting_studio.html'
    old = file.read_text(encoding='utf-8')
    new = sync(old)
    if new != old:
        if args.check:
            raise SystemExit('Run python tools/sync_workshop.py to update the offline page')
        file.write_text(new, encoding='utf-8', newline='\n')
    print('Workshop and embedded sharing template are in sync.')
