HEMOS COMIDO — PIPELINE WINDOWS (GitHub Actions)
================================================

OBJETIVO
--------
Este repositorio genera una carpeta portable de Windows sin instalar Python,
PySide6 ni SQLite en el PC del usuario final.

Versiones fijadas:
- Runner: windows-2025 x64
- Python: 3.12.10
- pip: 26.2.1
- PySide6: 6.9.2
- PyInstaller: 6.22.2
- pyinstaller-hooks-contrib: 2026.7

El workflow ejecuta primero las pruebas automáticas. Si falla una prueba, NO
empaqueta ni publica una build.

BUILD ACTUAL
------------
Nombre por defecto:
HEMOS_COMIDO_BLOCK01_BUILD01

Salida:
HEMOS_COMIDO_BLOCK01_BUILD01.zip
HEMOS_COMIDO_BLOCK01_BUILD01.zip.sha256.txt

El ZIP contiene una carpeta portable con:
Hemos Comido.exe
+ únicamente los archivos runtime generados por PyInstaller.

NO incluye:
- hemos_comido.sqlite3
- block01_latest.log
- Excel de pruebas

La aplicación crea/abre sus datos persistentes en:
%LOCALAPPDATA%\HemosComido

PASOS EN GITHUB
---------------
1. Crear un repositorio en GitHub.
2. Subir TODO el contenido de esta carpeta a la raíz del repositorio,
   incluyendo la carpeta oculta .github.
3. Entrar en el repositorio y pulsar la pestaña Actions.
4. En la izquierda, pulsar "Build Windows portable".
5. Pulsar "Run workflow".
6. Dejar el valor HEMOS_COMIDO_BLOCK01_BUILD01 y pulsar el botón verde
   "Run workflow".
7. Esperar a que la ejecución aparezca con marca verde.
8. Abrir esa ejecución.
9. Al final de la página, en "Artifacts", aparecerán dos archivos:
   - HEMOS_COMIDO_BLOCK01_BUILD01.zip
   - HEMOS_COMIDO_BLOCK01_BUILD01.zip.sha256.txt
10. Pulsar HEMOS_COMIDO_BLOCK01_BUILD01.zip. GitHub lo descarga directamente:
    ese es el ZIP Windows final que debes descomprimir y probar.

Para futuras BUILD/FIX no hace falta cambiar el pipeline: al lanzar manualmente
el workflow basta con cambiar build_name, por ejemplo:
HEMOS_COMIDO_BLOCK01_FIX01

IMPORTANTE
----------
La existencia de un artifact correcto NO declara BUILD 01 como STABLE ni como
validada. BUILD 01 solo se considera probada después de ejecutar Hemos Comido.exe
en un Windows real y completar las pruebas manuales aprobadas.
