HEMOS COMIDO — BLOCK 13 FIX02
1. Aplicar REPLACEMENT_FILES Windows sobre la raíz exacta de FIX01, incluida .github. FULL_SOURCE es equivalente. No mezclar con BUILD01.
2. Actions > Build Windows portable > Run workflow > main, nombre HEMOS_COMIDO_BLOCK13_FIX02. Revisar todas las pruebas; extraer el artifact en carpeta nueva con EXE e _internal juntos.
3. Sincronizar ambos PC con FIX01 si es posible, cerrar ambos y copiar por separado %LOCALAPPDATA%\HemosComido a respaldo privado. No subir bases ni secretos a GitHub.
4. Actualizar ambos PC antes de abrir. Abrir primero uno, validar migración v10 → v11 (copia automática pre-v11), después el otro. HC7SYNC8 incompatible con HC7SYNC7. Se conserva vínculo; no copiar bases entre ordenadores.
5. Validar casos A–H, especialmente guardar sin tocar el desplegable, cero manual, gasto, compra y sincronización. La PWA FIX01 permanece compatible con HCM1 v4: no cambiar repositorio móvil, no borrar IndexedDB.
6. Si falla cerrar ambos, respaldar los datos nuevos de cada uno y conservar cualquier cambio posterior. Solo tras evaluar qué se perdería restaurar cada respaldo anterior junto a su portable FIX01; no abrir una base v11 con FIX01.
No publicar automáticamente. No declarar STABLE sin aprobación de Javier.
HISTORIAL FIX01:

HEMOS COMIDO — BLOCK 13 FIX01
1. Aplicar REPLACEMENT_FILES Windows sobre la raíz exacta de BUILD01, incluido .github. Conservar base y archivos existentes. FULL_SOURCE es equivalente.
2. Actions > Build Windows portable > Run workflow > main, nombre HEMOS_COMIDO_BLOCK13_FIX01. No relanzar el commit antiguo. Revisar todas las pruebas antes de instalar. Descarga y descompresión del portable en carpeta nueva.
3. Sincronizar ambos PC con BUILD01 si posible; cerrar ambos y copiar por separado %LOCALAPPDATA%\HemosComido a respaldo privado. No subir bases a GitHub.
4. Actualizar ambos PC antes de abrir. Abrir primero uno, validar migración v9→v10, después segundo. HC7SYNC7 incompatible con HC7SYNC6; se conserva vínculo. No copiar bases entre ordenadores.
5. Validar inventario, guardado de berenjenas real, selección deliberada 2 migrada, 0..10 y compra; compromisos en ambos PC. Actualizar PWA antes del HCM1 v4 y comprobar iPhone.
6. Si falla cerrar ambos, respaldar los datos nuevos (si hay cambios) y restaurar copias previas de cada PC junto con su portable BUILD01; no abrir una base v10 en BUILD01. No borrar datos móviles.
No publicar automáticamente. No declarar STABLE sin aprobación de Javier.
HISTORIAL BUILD01:

HEMOS COMIDO — BLOCK 13 BUILD01 — Windows portable
1. Conservar respaldo del código BLOCK 12 BUILD01. Descomprimir el ZIP REPLACEMENT_FILES Windows y copiar sobre la raíz del repositorio Windows (incluidas las rutas .github, app, scripts y tests); no eliminar archivos. FULL_SOURCE es la copia completa equivalente.
2. Actions > Build Windows portable > Run workflow > main, nombre HEMOS_COMIDO_BLOCK13_BUILD01. No relanzar el commit antiguo. Revisar todas las pruebas, descargar el artifact esperado y descomprimir en carpeta nueva; mantener EXE junto a _internal.
3. Si es posible sincronizar primero ambos PC con BLOCK 12. Cerrar ambos y respaldar por separado %LOCALAPPDATA%\HemosComido. Nunca subir bases ni secretos. Conservar ambos portables anteriores. Instalar los nuevos en ambos antes de abrir cualquier programa; protocolo HC7SYNC6 incompatible con HC7SYNC5.
4. Abrir primero un PC, validar migración v8 → v9, biblioteca, plan y compra; abrir el segundo y validar identidad/vinculación y sincronización. No copiar datos de un PC al otro.
5. Validar HEMOS CONGELADO, raciones, proporcionalidad, idempotencia, reemplazo de plan, sincronización y QR en los dos iPhone, con PWA actualizada. No declarar STABLE hasta la aceptación manual.
6. Si falla, cerrar ambos, respaldar por separado datos actuales, conservar cualquier cambio posterior y restaurar el respaldo anterior junto con ambos portables BLOCK 12 únicamente tras verificar qué se perdería. No abrir una base v9 con ejecutable anterior.
La PWA se actualiza en su repositorio independiente, validando primero con publish desactivado; no borres IndexedDB ni reinstales. Los pasos de bloques anteriores a continuación son históricos.

HEMOS COMIDO — BLOCK 10 FIX02 — Windows portable

1. Descarga y descomprime el ZIP de reemplazo acumulativo desde FIX01. Sube únicamente los archivos del ZIP respetando sus rutas completas, incluida .github/workflows/build-windows.yml. Conserva .gitattributes, el catálogo v2, los recursos y los scripts del parche Windows. No elimines ningún archivo.
2. Actions > Build Windows portable > Run workflow > main. Nombre HEMOS_COMIDO_BLOCK10_FIX02. No uses Re-run jobs de un commit anterior. Si falla alguna prueba, no instales una versión parcial.
3. Sincronizad ambos PC si es posible. Cerrad Hemos Comido y copiad PRIVADAMENTE la carpeta completa %LOCALAPPDATA%\HemosComido de cada equipo a una ubicación segura. No copiéis SQLite abierto ni subáis respaldos a GitHub.
4. Descarga HEMOS_COMIDO_BLOCK10_FIX02.zip desde Artifacts y descomprime en una carpeta nueva. Mantén Hemos Comido.exe junto a _internal. No mezcles recursos de diferentes versiones.
5. Abre primero un PC actualizado, comprueba biblioteca, plan, bloqueos y existencias; abre después el otro PC actualizado. No se necesita migración SQLite ni volver a vincular. La coexistencia FIX01/FIX02 se ha comprobado con TCP real entre los dos códigos fuente, pero es preferible actualizar ambos para disfrutar del mismo editor y minimizar diferencias al editar.
6. Si una cantidad histórica exige revisión, confirma la cantidad física real; no sumes automáticamente valores antiguos. Mantener la unidad original de la receta; la vista previa no la modifica.
7. Completa los 40 puntos de CHECKLIST_BLOCK10_FIX02.txt y comprueba el QR en el iPhone. No es necesario reinstalar la PWA ni cambiar GitHub Pages.
8. Si hay una incidencia grave, cierra ambos programas y respalda por separado sus datos actuales antes de considerar restaurar los respaldos previos junto con los portables FIX01. No sobrescribas datos posteriores ni sustituyas la base de un ordenador por la del otro.
No se necesita instalar Python, usar terminal ni descargar catálogos.
