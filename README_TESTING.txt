HEMOS COMIDO v0.1 — BLOCK 03 — BUILD 01

VALIDACIÓN WINDOWS PREVISTA
===========================
1. Ejecutar "Hemos Comido.exe" desde la carpeta portable.
2. Entrar en SEMANAL y comprobar que el plan activo de BLOCK 02 sigue intacto.
3. Con plan activo deben aparecer HEMOS ALMACENADO y HEMOS COMPRADO.
4. Abrir HEMOS ALMACENADO y revisar que aparecen las necesidades derivadas de las recetas activas.
5. Para ingredientes normales introducir cantidades disponibles; para pantry usar ¿HEMOS TENIDO? Sí/No.
6. Pulsar GUARDAR.
7. Volver a SEMANAL y abrir HEMOS COMPRADO.
8. Verificar que solo aparece lo que falta: max(REQUIRED - AVAILABLE, 0).
9. Pantry con Sí no aparece; pantry con No aparece una vez y sin cantidad.
10. Cerrar, abrir y comprobar que HEMOS ALMACENADO persiste para el mismo plan.
11. Comprobar que HEMOS COMPRADO vuelve a producir exactamente el mismo resultado.
12. Cambiar solo HEMOS ELEGIDO SEMANA sin HEMOS DECIDIDO: ALMACENADO/COMPRADO no cambian.
13. Pulsar HEMOS DECIDIDO para crear otro plan: HEMOS ALMACENADO debe aparecer limpio (0/vacío y No).
14. Revisar HEMOS PENSADO y calendario para descartar regresiones de BLOCK 01/02.

Datos persistentes:
%LOCALAPPDATA%\HemosComido\hemos_comido.sqlite3

Log:
%LOCALAPPDATA%\HemosComido\block01_latest.log

El ZIP portable NO contiene la SQLite del usuario ni una lista de compra persistida.
BLOCK 03 no se declara STABLE hasta superar la validación real en Windows.
