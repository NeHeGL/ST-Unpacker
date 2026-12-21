# -*- mode: python ; coding: utf-8 -*-
import sys
from PyInstaller.utils.hooks import collect_submodules

# the format plugins are found by scanning the formats package, so PyInstaller must be told about them
hidden = collect_submodules('formats') + ['core', 'ui']

a = Analysis(
    ['st_unpacker.py'],
    pathex=[],
    binaries=[],
    datas=[('icon.ico', '.'), ('icon.png', '.')],
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='st-unpack',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    # Windows: a windowed exe (no console flash on double-click) that attaches to the terminal when given
    # arguments; Linux/macOS: an ordinary console program that also opens the window when run bare.
    console=(sys.platform != 'win32'),
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=('icon.ico' if sys.platform == 'win32' else None),
)
