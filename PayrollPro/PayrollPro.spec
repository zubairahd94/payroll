# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build specification for Payroll Pro (Windows 10/11 desktop EXE).

Build on Windows:
    pyinstaller PayrollPro.spec --clean --noconfirm

Output:
    dist/PayrollPro/PayrollPro.exe   (recommended onedir layout for fast startup & reliable Qt plugin discovery)
"""

from pathlib import Path

block_cipher = None
ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "assets"), "assets"),
    (str(ROOT / "docs"), "docs"),
    (str(ROOT / "packaging" / "external_config.example.json"), "packaging"),
]

hiddenimports = [
    "sqlite3",
    "hashlib",
    "openpyxl",
    "openpyxl.styles",
    "reportlab",
    "reportlab.platypus",
    "reportlab.lib.pagesizes",
    "reportlab.graphics.barcode",
    "packaging.version",
    "PySide6.QtPrintSupport",
]

excludes = [
    "pytest",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebChannel",
    "PySide6.QtMultimedia",
    "PySide6.QtQuick",
    "PySide6.QtQml",
    "tkinter",
]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PayrollPro",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # Avoid UPX false-positive antivirus flags on Windows
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "payroll_pro.ico"),
    version=str(ROOT / "installer" / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="PayrollPro",
)
