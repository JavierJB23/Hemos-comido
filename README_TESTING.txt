HEMOS COMIDO — BLOCK 09 BUILD01
Batería heredada del checkpoint exacto BLOCK 08 FIX01 + parche Qt: 567 pruebas (368 no gráficas + 199 Qt/branding).
Nuevas: 22 (18 no gráficas, 4 Qt). Total previsto 589: 386 no gráficas y 203 Qt/branding.
Ejecutar en CI: python -m unittest discover -s tests -p "test_*.py" -v.
El workflow no ignora fallos. Las pruebas Qt nuevas reutilizan el watchdog modal de BLOCK08 y no sustituyen los servicios reales.
TEST_DATA/block09/a.sql y b.sql: volcados de dos bases v6 sintéticas creadas con el código exacto del checkpoint anterior, enlazadas mediante TCP cifrado real. Los identificadores y credenciales de esos fixtures son ficticios, de prueba local, no son datos ni credenciales del usuario y no deben usarse en ningún hogar real. Las bases se recrean en carpetas temporales.
Se conservan los tests de regresión; adaptaciones limitadas a versión del esquema, título, tres pestañas frente a cuatro categorías y posición de DULCES en el selector.
Pruebas de BLOCK09: identidad compartida, conversiones, Unicode y control de nombres, duplicados, importaciones TXT/Excel/HTTP móvil, migración, planificación, bloqueos, refresco, compra/HCQ2, TCP, conflicto, rechazo de versión, Qt (pendientes de ejecución).
Validación Windows: utilizar el checklist independiente y comprobar los dos ordenadores, sin adelantar BLOCK10.
