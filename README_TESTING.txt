HEMOS COMIDO v0.1 — BLOCK 04D — FIX01 — QR ÚNICO
CHECKPOINT B — INTEGRACIÓN WINDOWS
CHECKPOINT A WEB STABLE (validado por el usuario). No reinstalar ni republicar la PWA.
Aplicar el ZIP acumulativo sobre BLOCK 04D BUILD01; no requiere FIX01 intermedio.
Compilar: Actions > Build Windows portable > Run workflow > main > HEMOS_COMIDO_BLOCK04D_FIX01.
1. Con el programa cerrado, respaldar %LOCALAPPDATA%\HemosComido. Descomprimir el ZIP Windows y abrir Hemos Comido.exe. No instalar nada.
2. Verificar biblioteca, notas, plan activo y almacenado. Generar plan, introducir existencias, guardar y abrir HEMOS COMPRADO.
3. Pulsar HEMOS ENVIADO AL MÓVIL. En el iPhone abrir HC > IMPORTAR LISTA; escanear el único QR estático. Comparar productos, cantidades, unidades, fechas y despensa. Guardar archivo es respaldo; una lista demasiado grande ofrece solo ese respaldo, sin truncar ni dividir.
4. Marcar productos, escanear la misma lista y verificar que conserva marcas. Modificar almacenado y verificar decisión de lista modificada. Escanear en el segundo iPhone: copia independiente.
5. Cerrar diálogo, apagar PC, activar modo avión y desactivar Wi-Fi, cerrar/reabrir PWA, continuar marcando. Probar también el envío de recetas por QR (sesión local de 15 min). La compra no inicia ni cancela esa sesión ni modifica SQLite.
6. Si la cámara falla, Guardar archivo e Importar archivo en la PWA. No se requiere URL o red. La huella comprueba integridad, no cifra; un QR fotografiado no caduca al cerrar el diálogo.
El script opcional scripts/test_shopping_pwa.py es diagnóstico histórico BUILD01 (HTTP/JSON), fuera del pipeline habitual. La web actual se mantiene intacta.
