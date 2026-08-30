HEMOS COMIDO v0.1 — BLOCK 02 — BUILD 01

VALIDACIÓN WINDOWS PREVISTA
===========================
1. Ejecutar "Hemos Comido.exe" desde la carpeta portable.
2. Confirmar INICIO: SEMANAL activo, BISEMANAL/MENSUAL deshabilitados, HEMOS PENSADO y HEMOS ACABADO.
3. Si la base está vacía, usar HEMOS PENSADO e importar TEST_DATA\recetas_aprobadas.xlsx: 11 COMIDA + 10 CENA.
4. Entrar en SEMANAL, seleccionar 31/08/2026 y pulsar HEMOS DECIDIDO.
5. Verificar 7 tarjetas desde 31/08/2026 hasta 06/09/2026, con 7 COMIDAS distintas y 7 CENAS distintas.
6. Regenerar varias veces con HEMOS DECIDIDO y comprobar variedad razonable y separación absoluta de pools.
7. Dejar una semana generada, cerrar mediante HEMOS ACABADO, reabrir y entrar en SEMANAL: debe ser exactamente la misma.
8. Cambiar el selector a 03/09/2026 SIN pulsar HEMOS DECIDIDO: las tarjetas deben seguir intactas.
9. Volver a INICIO y entrar otra vez en SEMANAL: debe seguir el plan activo anterior.
10. Seleccionar 03/09/2026 y pulsar HEMOS DECIDIDO: debe generar 03/09/2026 -> 09/09/2026.
11. Comprobar que HEMOS PENSADO sigue funcionando sin regresiones.
12. Si algo falla, adjuntar %LOCALAPPDATA%\HemosComido\block01_latest.log.

Datos persistentes:
%LOCALAPPDATA%\HemosComido\hemos_comido.sqlite3

El ZIP portable NO contiene la SQLite del usuario ni el log.
BLOCK 02 no se declara STABLE hasta superar esta validación real en Windows.
