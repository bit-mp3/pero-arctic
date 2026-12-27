"""Exercise the windowless EXE on synthetic data. Never connect to any port or network."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'source'))
from backend.test_table_studio import sample_pdf


def verify(exe, folder, word=None):
    env = dict(os.environ, LOCALAPPDATA=str(folder), PERO_ARCTIC_TEST_DATA=str(folder),
               MPLCONFIGDIR=str(folder / 'mpl'), TEMP=str(folder), TMP=str(folder))

    def native(*args, raw=b''):
        return subprocess.run([str(exe), *map(str, args)], input=raw,
                              cwd=folder, env=env, capture_output=True, timeout=85,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    def command(name, *args, status=0):
        dest = folder / name
        dest.mkdir()
        report = dest / 'report.json'
        proc = native('--studio-cli', *args, '--out', dest, '--report', report)
        assert report.exists(), (name, proc.returncode, proc.stderr[:250])
        result = json.loads(report.read_bytes())
        assert proc.returncode == status and result.get('exit_code') == status and (
            result['success'] == (status == 0)), (name, proc.returncode, str(result)[:650])
        print(name, 'passed', proc.returncode, flush=True)
        return dest

    note = folder / 'Лист с формулой.md'
    note.write_text('# Основы\n\n**Опыт** 1. *Высота* 3 мм.\n\n> Проверка\n\n'
                    '$$\\boxed{\\frac{a}{b}}$$\n\n===\n\nРезультат 14\n', encoding='utf-8')
    pages = command('markdown', note, '--format', 'pdf,gcode', '--md-handwritten', '--md-quote-line')
    assert sum(len(PdfReader(p).pages) for p in pages.rglob('*.pdf')) == 2, list(pages.iterdir())
    codes = list(pages.rglob('*.gcode'))
    assert len(codes) == 2 and all('G1' in p.read_text(encoding='utf-8') for p in codes)
    check_offline(folder, command, codes[0])
    if word:
        doc = command('word', word, '--format', 'pdf')
        assert sum(len(PdfReader(p).pages) for p in doc.rglob('*.pdf')) >= 1
    glyphs = folder / 'Почерк.svg'
    command('font', '--font', 'font_01', '--characters', 'АБA12', '--convert-font', glyphs)
    assert '<svg' in glyphs.read_text(encoding='utf-8')
    project = folder / 'Почерк.plotfont'
    command('glyphs', glyphs, '--convert-font', project)
    assert project.stat().st_size > 100
    grid, table = folder / 'blank.pdf', folder / 'Бланк.xlsx'
    grid.write_bytes(sample_pdf())
    command('detect', grid, '--page', '2', '--detect-tables', table)
    with ZipFile(table) as z:
        assert 'xl/worksheets/sheet1.xml' in z.namelist() and z.testzip() is None
    command('xlsx', table, '--format', 'pdf')
    device = folder / 'profile.json'
    device.write_text('{"mode":"marlin_e","e_drop":-0.7,"first_point":true,"xmin":-210,"xmax":210,"ymin":-297,"ymax":297}', encoding='ascii')
    command('missing-ack', note, '--profile', device, '--format', 'gcode', status=2)
    result = command('dedicated', note, '--profile', device, '--e-pen-raised', '--format', 'gcode')
    files = list(result.rglob('*.gcode'))
    assert files and all('M83' in p.read_text(encoding='utf-8') for p in files)
    data = json.dumps({'language':'ru-RU', 'words':['Приввет', 'лист']}).encode()
    spelling = native('--proofread-worker', raw=data)
    assert spelling.returncode == 0, spelling.returncode
    result = json.loads(spelling.stdout)
    assert result.get('checked') == 2 and any(
        issue['index'] == 0 and 'Привет' in issue['suggestions'] for issue in result['issues']), result
    print('Windows spell check passed', flush=True)


def check_offline(folder, command, code):
    dest = command('compare', '--capture-diff', code, code, '--gcode-z-up', '0', '--gcode-z-down', '5')
    assert json.loads((dest/'report.json').read_bytes())['comparison']['match']
    raw = folder / 'distances.json'
    raw.write_text('{"expected_y":100,"measured_y":102,"rows":20}', encoding='ascii')
    dest = command('measure', '--calibrate', raw)
    assert abs(json.loads((dest/'report.json').read_bytes())['calibration']['y']['pitch_mm']-5.1)<1e-6
    toml, presets = folder/'style.toml', folder/'presets.json'
    command('template', '--style-template', toml)
    command('presets', '--import-style', toml, '--preset-file', presets)
    assert len(json.loads(presets.read_bytes())['subjects'])==1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('--word', type=Path)
    params = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='arctic-frozen-cli-') as name:
        verify(params.exe.resolve(strict=True), Path(name), params.word.resolve(strict=True) if params.word else None)
    print('Windowless tests passed')
