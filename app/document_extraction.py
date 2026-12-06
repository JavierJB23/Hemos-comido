"""Local, bounded document extraction. Never writes to the recipe database."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from .resources import resource_path

SUPPORTED = frozenset({'.xlsx', '.txt', '.docx', '.pdf', '.jpg', '.jpeg', '.png', '.webp'})
MAX_FILE = 25 * 1024 * 1024
MAX_TEXT = 250_000
MAX_PAGES = 20
MAX_PIXELS = 24_000_000


class ExtractionError(ValueError):
    pass


def _check(path: Path):
    if path.suffix.lower() not in SUPPORTED:
        raise ExtractionError('Formato no admitido.')
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_FILE:
        raise ExtractionError('Archivo vacío o superior a 25 MB.')
    if path.suffix.lower() in {'.xlsx', '.docx'}:
        with ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > 5000 or sum(i.file_size for i in entries) > 80 * 1024 * 1024:
                raise ExtractionError('Documento comprimido demasiado grande.')


def _decode_ocr_stdout(data: bytes) -> str:
    """Tesseract emits UTF-8. Never silently replace invalid output bytes."""
    try:
        return data.decode('utf-8-sig', errors='strict')
    except UnicodeDecodeError as exc:
        start = max(0, exc.start - 12)
        end = min(len(data), exc.end + 12)
        # ASCII-only diagnostics survive the Windows console/log encoding.
        raise ExtractionError(
            f'OCR devolvio UTF-8 invalido (offset={exc.start}, '
            f'bytes_hex={data[start:end].hex(" ")}); revisar la salida del motor.'
        ) from exc


def ocr_image(image, *, executable=None, tessdata=None):
    """Use bundled Tesseract on Windows; system executable only in source tests."""
    from PIL import ImageOps
    if image.width * image.height > MAX_PIXELS:
        raise ExtractionError('Imagen demasiado grande (máximo 24 megapíxeles).')
    image = ImageOps.exif_transpose(image).convert('RGB')
    # Upscale small screenshots, but cap the total work.
    if image.width < 1000 and image.height < 4000:
        factor = min(2, 1000 / image.width)
        image = image.resize((round(image.width * factor), round(image.height * factor)))
    bundled = resource_path('ocr/tesseract.exe')
    if executable is None:
        executable = str(bundled) if bundled.is_file() else (None if getattr(sys, 'frozen', False) or os.name == 'nt' else shutil.which('tesseract'))
    if not executable:
        raise ExtractionError('Motor OCR no disponible. Revisa la distribución portable.')
    if tessdata is None and bundled.is_file():
        tessdata = bundled.parent / 'tessdata'
    with tempfile.TemporaryDirectory(prefix='hc_ocr_') as tmp:
        path = Path(tmp) / 'image.png'
        image.save(path)
        args = [str(executable), str(path), 'stdout', '-l', 'spa+eng', '--oem', '1', '--psm', '6']
        if tessdata is not None:
            args += ['--tessdata-dir', str(tessdata)]
        try:
            # Clear PyInstaller's DLL search directory only while spawning the external engine.
            kwargs = dict(stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                          cwd=str(Path(executable).resolve().parent))
            if os.name == 'nt' and getattr(sys, 'frozen', False):
                import ctypes
                kernel = ctypes.windll.kernel32
                kernel.SetDllDirectoryW(None)
                try:
                    process = subprocess.Popen(args, **kwargs)
                finally:
                    kernel.SetDllDirectoryW(str(sys._MEIPASS))
            else:
                process = subprocess.Popen(args, **kwargs)
            with process:
                try:
                    stdout, stderr = process.communicate(timeout=60)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate()
                    raise
                result = subprocess.CompletedProcess(args, process.returncode, stdout, stderr)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ExtractionError(f'No se pudo ejecutar OCR: {exc}') from exc
        if result.returncode:
            raise ExtractionError('OCR no pudo leer el documento: ' + result.stderr.decode('utf-8', 'replace')[:350])
        return _decode_ocr_stdout(result.stdout)


def _docx_text(path):
    from defusedxml import ElementTree as ET
    ns = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    with ZipFile(path) as archive:
        data = archive.read('word/document.xml')
    root = ET.fromstring(data)
    return '\n'.join(''.join(n.text or '' for n in p.iter(ns + 't')) for p in root.iter(ns + 'p'))


def _pdf_text(path, cancelled):
    import pypdfium2 as pdfium
    pieces = []
    doc = pdfium.PdfDocument(str(path))
    try:
        if len(doc) > MAX_PAGES:
            raise ExtractionError('PDF superior a 20 páginas.')
        for i in range(len(doc)):
            if cancelled():
                raise ExtractionError('Lectura cancelada.')
            page = doc[i]
            try:
                textpage = page.get_textpage()
                try:
                    text = textpage.get_text_range()
                finally:
                    textpage.close()
                # Scanned page: render bounded bitmap, then use same OCR.
                if len(text.strip()) < 25:
                    w, h = page.get_size()
                    scale = min(2.5, (MAX_PIXELS / max(1, w*h)) ** .5)
                    bitmap = page.render(scale=scale)
                    try:
                        text = ocr_image(bitmap.to_pil().copy())
                    finally:
                        bitmap.close()
                pieces.append(text)
            finally:
                page.close()
    finally:
        doc.close()
    return '\n'.join(pieces)


def extract_text(path, cancelled=lambda: False):
    path = Path(path)
    _check(path)
    ext = path.suffix.lower()
    if cancelled():
        raise ExtractionError('Lectura cancelada.')
    if ext == '.txt':
        data = path.read_bytes()
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = data.decode('cp1252')
    elif ext == '.docx':
        text = _docx_text(path)
    elif ext == '.pdf':
        text = _pdf_text(path, cancelled)
    elif ext in {'.jpg', '.jpeg', '.png', '.webp'}:
        from PIL import Image
        with Image.open(path) as im:
            text = ocr_image(im)
    else:
        raise ExtractionError('Excel se procesa con su importador propio.')
    if not text.strip():
        raise ExtractionError('No se ha detectado texto legible.')
    if len(text) > MAX_TEXT:
        raise ExtractionError('Documento con demasiado texto.')
    return text
