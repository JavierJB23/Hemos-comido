HEMOS COMIDO — PIPELINE WINDOWS (GitHub Actions)
================================================

El pipeline existente se reutiliza para BLOCK 08 FIX01. No requiere instalar Python,
PySide6, SQLite ni PyInstaller en el PC del usuario final.

Versiones fijadas:
- Runner: windows-2025 x64
- Python: 3.12.10
- pip: 26.2.1
- PySide6: 6.9.2
- PyInstaller: 6.22.2
- pyinstaller-hooks-contrib: 2026.7

BUILD ACTUAL DE TESTING
-----------------------
Al lanzar manualmente Actions -> Build Windows portable -> Run workflow,
introducir exactamente:

HEMOS_COMIDO_BLOCK08_FIX01

Salida esperada en Artifacts:
HEMOS_COMIDO_BLOCK08_FIX01.zip
HEMOS_COMIDO_BLOCK08_FIX01.zip.sha256.txt

El ZIP contiene:
- Hemos Comido.exe
- runtime necesario de PyInstaller
- recurso visual assets/Portada.png empaquetado por PyInstaller

NO contiene:
- hemos_comido.sqlite3
- block01_latest.log
- Excel de pruebas

Los datos persistentes se crean/leen en:
%LOCALAPPDATA%\HemosComido

IMPORTANTE
----------
La existencia del artifact no valida BLOCK 08 FIX01. Solo queda validado tras ejecutar
Hemos Comido.exe en Windows y completar la prueba manual aprobada.
