HEMOS COMIDO v0.1 — BLOCK 01 — BUILD 01

Prueba prevista de validación Windows:
1. Ejecutar "Hemos Comido.exe" desde la carpeta portable.
2. Pulsar HEMOS PENSADO e importar TEST_DATA\recetas_aprobadas.xlsx.
3. Confirmar que la vista previa indica 21 nuevas, 0 sin cambios, 0 actualizadas y 0 errores. Confirmar.
4. Verificar COMIDA (11) y CENA (10), y revisar varios ingredientes en el panel derecho.
5. Cerrar y abrir: deben seguir las 21 recetas.
6. Reimportar el mismo Excel: debe indicar 0 nuevas, 21 sin cambios y 0 actualizadas.
7. Si algo falla, adjuntar %LOCALAPPDATA%\HemosComido\block01_latest.log.

La base de datos prevista es:
%LOCALAPPDATA%\HemosComido\hemos_comido.sqlite3
