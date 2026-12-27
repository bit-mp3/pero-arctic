"""Run the offline regression suites on isolated profiles. No hardware needed."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
SUITES = [
    'backend/test_document_roundtrip.py',
    'backend/test_formula_spacing.py', 'backend/test_graph_safety.py',
    'backend/test_image_labels.py', 'backend/test_line_art.py',
    'backend/test_release_integrity.py', 'backend/test_public_release.py', 'backend/test_storage_tools.py',
    'backend/test_release_updates.py',
    'backend/test_word_math.py', 'test_missing_glyphs.py', 'test_alphabet_print.py', 'test_rust_glyphs.py',
    'test_centered_print.py', 'test_print_head.py', 'test_print_progress.py',
    'test_print_safety.py', 'test_print_page_isolation.py', 'test_print_start_history.py',
    'test_native_print.py',
    'test_page_turn.py', 'test_deferred_pages.py', 'test_editor_wire.py',
    'test_rust_preparation.py', 'test_rust_line_profile.py',
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('suites', nargs='*', help='Optional list of individual suites')
    params = parser.parse_args()
    # Accept both repository paths and the short names used before tests moved.
    targets = []
    for name in params.suites or SUITES:
        path = Path(name).as_posix().removeprefix('tests/')
        if path.startswith('source/'):
            path = 'backend/' + path.removeprefix('source/')
        targets.append(path)
    unknown = set(targets) - set(SUITES)
    if unknown:
        parser.error('Unknown test names: ' + ', '.join(unknown))
    failures = []
    for path in targets:
        start = time.monotonic()
        try:
            result = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT/'tests'/path)], cwd=ROOT, timeout=160,
                                    env={**os.environ, 'PYTHONIOENCODING':'utf-8'},
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding='utf-8', errors='replace')
            ok = result.returncode == 0
        except subprocess.TimeoutExpired:
            ok, result = False, None
        print(f'{"OK" if ok else "FAIL":4} {path:<42} {time.monotonic()-start:6.2f}s', flush=True)
        if not ok:
            failures.append(path)
            print(result.stdout[-1900:] if result else 'Time limit exceeded', flush=True)
    print(f'{len(targets)-len(failures)}/{len(targets)} passed', flush=True)
    return int(bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())
