"""Two isolated native WebView2 launches. No COM port, API key or printer required."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.request import build_opener, ProxyHandler, Request


def read_report(path, child, seconds=65):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except (FileNotFoundError, json.JSONDecodeError):
            if child.poll() is not None:
                raise RuntimeError(f'{path.name} missing, exit={child.returncode}')
            time.sleep(.15)
    raise TimeoutError(path.name)


def exercise(url, repeated):
    assert url.startswith('http://127.0.0.1:')
    opener = build_opener(ProxyHandler({}))

    def api(name, payload=None):
        data = None if payload is None else json.dumps(payload).encode('utf-8')
        request = Request(url.rstrip('/') + '/api/' + name, data,
                          {'Content-Type': 'application/json', 'Origin': url.rstrip('/')})
        with opener.open(request, timeout=6) as result:
            return json.load(result)

    samples = api('fonts')
    assert [f['name'] for f in samples if not f['is_user']] == [str(i) for i in range(1, 11)]
    assert [f['id'] for f in samples if f['is_user']] == (['user_font_fixture'] if repeated else [])
    if repeated:
        assert api('fonts/user_font_fixture')['glyphs']['A']['strokes']
    assert not api('ai/settings')['configured']
    fonts=api('font-catalog',{'action':'samples','sample':'Az10'})['fonts']
    assert len(fonts)==10 and all(f.get('license_text') and f.get('glyphs') for f in fonts)
    assert len(api('graph-presets')) >= 9
    for name, body in (
        ('render-formula', {'latex':r'\frac{a^2}{\sqrt{b}}', 'height':12}),
        ('render-graph', {'expr':'sin(x)', 'show_ticks':True}),
        ('render-code', {'code_text':'x = 2\nprint(x)'}),
        ('render-table', {'rows':2, 'cols':2, 'cells_data':[['a', 'b'], ['1', '2']]}),
    ):
        result = api(name, dict(body, font_id='font_01'))
        assert result.get('success') and result.get('strokes'), (name, list(result))
    machine = dict(feed_rate=2500, travel_speed=4500, pen_up_z=0, pen_down_z=5)
    result = api('compile-document', {
        'text': {'content': 'Перо 123\nДва слова', 'font_id':'font_01', 'size':7},
        'machine':machine, 'page':{'width':170, 'height':205}
    })
    assert result['success'] and result['print_strokes'] and result['gcode_full'], result['stats']
    assert result['current_page'] == 1
    part = api('compile-print-range', {'strokes':result['print_strokes'][:3], 'machine':machine})
    assert part['success'] and 0 < len(part['gcode']) < len(result['gcode_full'])
    print(f"Preview, objects and print range passed ({len(result['print_strokes'])} strokes)")


def launch(command, profile, repeated):
    env = os.environ.copy()
    env['PERO_ARCTIC_TEST_DATA'] = str(profile)
    env['MPLCONFIGDIR'] = str(profile/'mpl')
    names = ('runtime.json', 'ui-test.json', 'close-save-test.json')
    for name in names:
        if (profile/name).is_file():
            (profile/name).rename(profile/(name+'.previous'))
    with subprocess.Popen([*command, '--self-test'], env=env, cwd=profile) as child:
        try:
            runtime = read_report(profile/names[0], child)
            assert runtime['pid'] == child.pid
            window = read_report(profile/names[1], child)
            print('Native UI', window)
            assert window['restored'] is repeated
            assert window['paper'] == 'NOTEBOOK_SINGLE'
            assert ('Pero' if repeated else 'Перо') in window['title']
            assert window['ports'] == ['', 'Arctic SIM'], window['ports']
            assert window['uiLanguage'] == ('en' if repeated else 'ru')
            assert window['alarmLabel'] == ('Clear alarm' if repeated else 'Снять аварию')
            assert window['pairedReady'] and window['strokes'] and window['autosave']
            assert window['alphabetCount'] >= 52 and window['guideReady']
            expected=set('axes board calibration capture catalog cells cleanup controller copybook cut esp-storage '
                         'exchange format-painter gcode import ink lettering markdown measure motion network nodes '
                         'notes origin paths pdf photo playback preflight qr read run search sheet-link spell '
                         'table tour transfer vector virtual word'.split())
            actual=window['toolIds']
            assert expected.issubset(actual) and len(actual)==len(set(actual)),sorted(expected.difference(actual))
            assert window['updates'] == window['fileVersion']
            if repeated:
                assert window['alphabetLanguage'] == 'tr', window['alphabetLanguage']
            if repeated:
                assert window['indent'] == 9.5
            exercise(runtime['url'], repeated)
            closed = read_report(profile/names[2], child)
            assert closed['success'] and closed['ui_settings'], closed
            assert child.wait(timeout=20) == 0
            assert not (profile/'runtime.json').exists()
            assert (profile/'user_fonts'/'user_font_fixture.json').is_file()
            print('Saved last glyph and document, closed normally.')
        except Exception:
            if child.poll() is None:
                try:
                    child.wait(timeout=22)
                except subprocess.TimeoutExpired:
                    child.terminate()
                    child.wait(timeout=10)
            log = profile/'application.log'
            if log.is_file():
                print(log.read_text(encoding='utf-8', errors='replace')[-1300:])
            raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path, help='Path to Pero-Rust.exe')
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    with TemporaryDirectory(prefix='arctic-test-') as tmp:
        folder = Path(tmp)/'Проверка профиля'
        folder.mkdir()
        for repeated in (False, True):
            launch([str(exe)], folder, repeated)
    print('Both native launches passed')
