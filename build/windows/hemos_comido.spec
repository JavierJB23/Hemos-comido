# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

# Este spec se ejecuta exclusivamente en Windows mediante GitHub Actions.
# No incluye bases de datos, Excel de pruebas ni logs dentro de la distribución.
project_root = Path(SPECPATH).resolve().parents[1]
entry_point = project_root / "hemos_comido.py"
cover_asset = project_root / "assets" / "Portada.png"
interior_asset = project_root / "assets" / "FondoInterior.png"

block_cipher = None

a = Analysis(
    [str(entry_point)],
    pathex=[str(project_root)],
    binaries=[],
    datas=[(str(cover_asset), "assets"), (str(interior_asset), "assets")],
    hiddenimports=[],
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
    [],
    exclude_binaries=True,
    name="Hemos Comido",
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
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Hemos Comido",
)
