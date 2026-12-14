# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

# Este spec se ejecuta exclusivamente en Windows mediante GitHub Actions.
# No incluye bases de datos, Excel de pruebas ni logs dentro de la distribución.
project_root = Path(SPECPATH).resolve().parents[1]
entry_point = project_root / "hemos_comido.py"
cover_asset = project_root / "assets" / "Portada.png"
interior_asset = project_root / "assets" / "FondoInterior.png"
app_icon_png = project_root / "assets" / "AppIcon.png"
app_icon_ico = project_root / "assets" / "AppIcon.ico"
font_asset = project_root / "assets" / "fonts" / "NunitoSans-Variable.ttf"
font_license = project_root / "assets" / "fonts" / "OFL-NunitoSans.txt"
font_readme = project_root / "assets" / "fonts" / "README.txt"

# Bundle PDFium native library and notices, and the standalone OCR runtime.
pdf_datas, pdf_bins, pdf_hidden = collect_all('pypdfium2')
raw_datas, raw_bins, raw_hidden = collect_all('pypdfium2_raw')
ocr_dir = project_root / 'ocr'
if not (ocr_dir / 'tesseract.exe').is_file():
    raise RuntimeError('Falta el OCR portable preparado por GitHub Actions')
block_cipher = None

a = Analysis(
    [str(entry_point)],
    pathex=[str(project_root)],
    binaries=pdf_bins + raw_bins,
    datas=[
        (str(cover_asset), "assets"),
        (str(project_root / "assets" / "culinary_catalog.json"), "assets"),
        (str(project_root / "assets" / "mobile_snapshot_demo.json"), "assets"),
        (str(project_root / "assets" / "icons"), "assets/icons"),
        (str(interior_asset), "assets"),
        (str(app_icon_png), "assets"),
        (str(app_icon_ico), "assets"),
        (str(font_asset), "assets/fonts"),
        (str(font_license), "assets/fonts"),
        (str(font_readme), "assets/fonts"),
        (str(ocr_dir), "ocr"),
    ] + pdf_datas + raw_datas,
    hiddenimports=pdf_hidden + raw_hidden,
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
    icon=str(app_icon_ico),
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
