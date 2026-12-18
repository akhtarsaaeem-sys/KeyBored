# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller one-file build for KeyBored."""

from pathlib import Path

ROOT = Path(SPECPATH).resolve()
ASSETS = ROOT / "keybored" / "assets"

a = Analysis(
    [str(ROOT / "run_keybored.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[(str(ASSETS), "keybored/assets")],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "PIL", "pytest", "unittest", "pydoc", "doctest"],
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
    name="KeyBored",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ASSETS / "keybored.ico"),
    version=str(ASSETS / "version_info.txt"),
)
