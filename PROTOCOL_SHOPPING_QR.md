# HCQ2 — QR único de compra (BLOCK 04D FIX01)

Windows genera exactamente un QR estático, sin conexión ni secuencia. Si no cabe, ofrece el JSON completo; no trunca ni divide datos. HCQ1 queda como lector/fixture de compatibilidad para códigos antiguos, nunca como salida normal del diálogo.

Formato: prefijo ASCII `HCQ2:` seguido de Base45 (alfabeto `0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:`). Se codifica SHA-256 binario de 32 bytes seguido de gzip UTF-8. El máximo total es 3391 caracteres alfanuméricos (QR versión 40, corrección M). La matriz lleva margen blanco de cuatro módulos. El hash detecta corrupción; no cifra ni autentica.

JSON compacto antes de gzip: `[plan_id,period_type,start_date,end_date,created_at,rows]`; cada fila es `[key,name,quantity,unit,detail]`. `key` es la clave existente de la fila de compra que genera item_id (SHA-256 de JSON canónico UTF-8 de key). Windows comprueba que cada clave corresponde exactamente al item_id exportado. No se envían hashes individuales ni nombres repetidos de campos. La PWA reconstruye el objeto completo schema_version=1 y list_id canónico original y ejecuta el validador ya existente. Mantiene identidades, marcas, cantidades, unidades, fechas y detalles. No cambia IndexedDB ni SQLite. Se rechazan códigos inválidos, duplicados internos, contenido que no cumpla el esquema y expansión superior a 2 MiB; límite de 2000 filas del modelo existente.

El lector jsQR 1.4.0 sigue en los recursos locales de la PWA. La cámara solicita resolución ideal 1920x1080 y no audio, y detiene pistas al cancelar/importar. El QR se dibuja a escala entera de píxeles físicos en Qt, aprovechando el tamaño de pantalla. No hay confirmación de recepción desde el PC. La información del QR es legible por quien lo fotografíe. Importación JSON y formato de respaldo intactos.

Fixtures antiguos HCQ1: tests/fixtures/qr_cases.json. Nuevos HCQ2: tests/fixtures/single_qr_cases.json y tres PNG estáticos. Node verifica igualdad exacta del payload con el anterior. La CI conserva pruebas de navegador y añade las tres lecturas reales jsQR con vídeo sintético. Cámara iPhone y Qt Windows requieren validación física/CI.
