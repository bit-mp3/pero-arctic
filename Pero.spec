# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all
from pathlib import Path
release_dir = Path(SPECPATH).resolve()

datas = [(str(release_dir / 'source/static'), 'static'), (str(release_dir / 'source/fonts'), 'fonts'), (str(release_dir / 'source/pero.ico'), '.')]
binaries = [(str(release_dir / 'source/pero_trajectory.dll'), '.')]
datas.append((str(release_dir / 'version_info.txt'), '.'))
hiddenimports = ['pypdf', 'serial.tools.list_ports_windows']
tmp_ret = collect_all('webview')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    [str(release_dir / 'source/desktop_launcher.py')],
    pathex=[str(release_dir / 'source')],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'IPython', 'notebook', 'scipy', 'pandas', 'playwright'],
    noarchive=False,
    optimize=0,
)
# The Windows x64 editor uses static image processing, not video capture.
# Keep all Windows WebView2 loaders. pywebview resolves all three on import.
def windows_asset(entry):
    dest = '/' + entry[0].replace('\\', '/').lower()
    return not any(name in dest for name in (
        '/opencv_videoio_ffmpeg', '/pywebview-android.jar', '/webview/platforms/android/',
    ))

a.binaries = [item for item in a.binaries if windows_asset(item)]
a.datas = [item for item in a.datas if windows_asset(item)]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Pero-Rust',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=str(release_dir / 'version_info.txt'),
    icon=[str(release_dir / 'source/pero.ico')],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='Pero-Rust',
)



