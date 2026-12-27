"""Collect verified Windows artifacts and notices. Only the frozen directory is packaged."""
from pathlib import Path
import argparse
import hashlib
from importlib.metadata import distribution
import json
import re
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
GUIDES = ROOT / 'guides'
APP = "Pero-Arctic-Windows-x64.zip"
FONTS = "Pero-Fonts.zip"
WORKSHOP = "Pero-Workshop.zip"
SETUP = "Pero-Arctic-Setup.exe"
STATIC = ROOT / 'source/static'


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def notices():
    yield Path(sys.base_prefix)/'LICENSE.txt', 'Python.txt'
    for f in sorted((ROOT/'licenses').glob('*.txt')):
        yield f, f.name
    packages = (ROOT/'requirements-windows.txt').read_text(encoding='utf-8')
    for name, version in re.findall(r'^([\w.-]+)==([^\s]+)', packages, re.M) + [('setuptools', None)]:
        pkg = distribution(name)
        if version and pkg.version != version:
            raise ValueError(f'Build dependency mismatch: {name}')
        dist = Path(pkg._path)
        paths = [p for p in sorted(dist.rglob('*')) if p.is_file() and
                 re.search(r'LICENSE|COPYING|NOTICE', p.name, re.I)]
        if not paths and not (ROOT/'licenses'/f'{name}.txt').is_file():
            raise FileNotFoundError(f'License not found: {name}')
        for i, p in enumerate(paths):
            yield p, f'{name}-{pkg.version}/{i:02d}-{p.name}'
    extra = [
        ('cv2/LICENSE.txt','opencv-LICENSE.txt'),
        ('cv2/LICENSE-3RD-PARTY.txt','opencv-third-party.txt'),
        ('matplotlib/mpl-data/fonts/ttf/LICENSE_STIX','STIX.txt'),
        ('matplotlib/mpl-data/fonts/ttf/LICENSE_DEJAVU','DejaVu.txt'),
    ]
    for original, name in extra:
        yield Path(distribution('matplotlib').locate_file(original)), name


def verified_fonts():
    items = sorted((ROOT/'source/fonts').glob('*.json'))
    if len(items) != 10:
        raise ValueError('This edition expects exactly ten approved fonts')
    for i, path in enumerate(items, 1):
        obj = json.loads(path.read_text(encoding='utf-8'))
        if (obj.get('name') != str(i) or obj.get('id') != f'font_{i:02d}' or
                path.stem != obj['id'] or obj.get('is_user') or not obj.get('glyphs')):
            raise ValueError('Unexpected font')
        yield path, f'{i}.json'


def entries(appdir, *, precision_preview=False):
    for name in ('Pero-Rust.exe', '_internal/pero_trajectory.dll', '_internal/static/index.html'):
        if not (appdir/name).is_file():
            raise FileNotFoundError(name)
    for arch in ['win-arm64', 'win-x64', 'win-x86']:
        if not (appdir/'_internal/webview/lib/runtimes'/arch/'native/WebView2Loader.dll').is_file():
            raise FileNotFoundError(f'pywebview requires a loader path for {arch}')
    for font, _ in verified_fonts():
        if digest(font) != digest(appdir/'_internal/fonts'/font.name):
            raise ValueError('Stale frozen font')
    for tree in ['static', 'fonts']:
        source, bundled = ROOT/'source'/tree, appdir/'_internal'/tree
        files = lambda base: {p.relative_to(base).as_posix():digest(p)
                              for p in base.rglob('*') if p.is_file()}
        if files(source) != files(bundled):
            raise ValueError(f'{tree} folder changed since freezing')
    if digest(ROOT/'source/pero_trajectory.dll') != digest(appdir/'_internal/pero_trajectory.dll'):
        raise ValueError('Stale trajectory library')
    if digest(ROOT/'version_info.txt') != digest(appdir/'_internal/version_info.txt'):
        raise ValueError('Stale release version')
    for path in sorted(appdir.rglob('*')):
        if path.is_symlink() or not path.resolve().is_relative_to(appdir):
            raise ValueError('Unexpected dependency link')
        if not path.is_file():
            continue
        rel = path.relative_to(appdir).as_posix()
        if precision_preview and rel in ('Precision.preview','PRECISION.md'):
            if rel == 'Precision.preview' and path.read_bytes().strip() != b'Arctic Precision Preview':
                raise ValueError('Invalid preview profile marker')
            if rel == 'PRECISION.md' and digest(path) != digest(GUIDES/rel):
                raise ValueError('Stale preview guide')
            yield path, rel
            continue
        # Matplotlib bundles its own desktop toolbar icons as PDFs. Only offscreen
        # drawing is used here. Do not mix those icons with user-facing documents.
        if rel.startswith('_internal/matplotlib/mpl-data/images/') and rel.endswith('.pdf'):
            continue
        if not (rel.startswith('_internal/') or rel == 'Pero-Rust.exe'):
            raise ValueError(f'Unexpected file in build: {rel}')
        if re.search(r'(?i)user_fonts/|\.env$|(?:ai-settings|autosave_project|appearance|runtime|font-library|updates|alphabet|ui-language)\.json|'
                     r'\.(?:db|sqlite|pem|key|log|gcode|pdf|docx|kxplot|plotfont)$', rel):
            raise ValueError(f'Profile or document in build: {rel}')
        yield path, rel
    yield GUIDES/'START.txt', 'START.txt'
    yield GUIDES/'START.en.txt', 'START.en.txt'
    yield ROOT/'THIRD_PARTY.md', 'THIRD_PARTY.md'
    yield from workshop_help()
    for path, dest in notices():
        yield path, 'licenses/'+dest


def workshop_help():
    for name in ('WORKSHOP.md', 'WORKSHOP.en.md'):
        yield GUIDES/name, name
    for name in ('docs/images/handwriting.png', 'docs/images/connections.png',
                 'docs/images/en/handwriting.png', 'docs/images/en/connections.png'):
        yield ROOT/name, name


def packaged_guide(src):
    """Keep local image links working when guides move next to the executable."""
    if src.parent != GUIDES or src.suffix != '.md':
        return None
    body = src.read_text(encoding='utf-8').replace('](../docs/images/', '](docs/images/')
    body = body.replace('](../README', '](https://github.com/bit-mp3/pero-arctic/blob/main/README')
    body = body.replace('](BUILD.md)', '](https://github.com/bit-mp3/pero-arctic/blob/main/guides/BUILD.md)')
    return body.encode('utf-8')


def package(file, items):
    names = set()
    with zipfile.ZipFile(file, 'x', zipfile.ZIP_DEFLATED, compresslevel=7) as z:
        for src, name in items:
            if name.lower() in names or '..' in name.split('/'):
                raise ValueError(f'Duplicate or unsafe entry: {name}')
            names.add(name.lower())
            content = packaged_guide(src)
            if content is not None:
                z.writestr(name, content)
            else:
                z.write(src, name)
    with zipfile.ZipFile(file) as z:
        damaged = z.testzip()
        if damaged:
            raise ValueError(damaged)
    print(file.name, len(names), 'files,', file.stat().st_size, 'bytes')


def release(appdir, output):
    output.mkdir(exist_ok=True, parents=True)
    records = list(entries(appdir))
    for src, _ in records:
        if not src.is_file():
            raise FileNotFoundError(src)
    package(output / APP, ((p, 'Pero-Arctic/'+n) for p,n in records))
    package(output / FONTS, [*verified_fonts(), (GUIDES/'FONTS.txt','START.txt'), (GUIDES/'FONTS.en.txt','START.en.txt')])
    package(output / WORKSHOP, [
        (STATIC/'handwriting_studio.html', 'Pero-Workshop.html'),
        *workshop_help(),
        (GUIDES/'WORKSHOP.txt', 'START.txt'), (GUIDES/'FONTS.txt','FONTS.txt'),
        (GUIDES/'WORKSHOP.en.txt', 'START.en.txt'), (GUIDES/'FONTS.en.txt','FONTS.en.txt'),
        (STATIC/'fonts/GolosText-OFL.txt', 'GolosText-OFL.txt'),
        (STATIC/'vendor/material-color-utilities/LICENSE', 'Material-Colors-LICENSE.txt'),
    ])


def checksums(output):
    content = ''.join(f'{digest(output/f)}  {f}\n' for f in (SETUP, APP, WORKSHOP, FONTS))
    (output/'SHA256SUMS.txt').write_text(content, encoding='utf-8', newline='\n')
    print(content)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-dir', type=Path)
    parser.add_argument('--output', type=Path, default=ROOT/'release')
    parser.add_argument('--checksums', action='store_true')
    args = parser.parse_args()
    if args.checksums:
        checksums(args.output)
    elif args.app_dir:
        release(args.app_dir.resolve(strict=True), args.output.resolve())
    else:
        parser.error('Choose --app-dir or --checksums')
