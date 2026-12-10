HEMOS COMIDO — BLOCK 09 BUILD01 — Windows portable

1. Con ambos programas cerrados, copia PRIVADAMENTE la carpeta completa %LOCALAPPDATA%\HemosComido de cada PC a una ubicación segura distinta. No subas esos respaldos a GitHub.
2. Descarga el ZIP de reemplazo acumulativo y conserva las rutas, incluida .github/workflows/build-windows.yml. Sube solo los archivos de ese ZIP al repositorio, reemplazando los existentes. No borres otros archivos. El informe/listado exterior es para ti.
3. GitHub > Actions > Build Windows portable > Run workflow > main. Nombre HEMOS_COMIDO_BLOCK09_BUILD01. No uses Re-run jobs de un commit anterior.
4. La compilación exige que todas las pruebas pasen. El límite sigue siendo 30 minutos. Si falla, consulta el primer error del registro de pruebas y no instales una versión parcial.
5. Descarga HEMOS_COMIDO_BLOCK09_BUILD01.zip desde Artifacts, descomprime el portable en cada PC. No mezcles archivos de dos distribuciones. Conserva el portable BLOCK08 aparte, sin ejecutarlo sobre una base v7.
6. Con ambos PC ya actualizados, abre primero uno y verifica recetas, plan, bloqueos y existencias. Después abre el segundo. La migración crea una copia pre-v7 en cada PC. No recrees el hogar ni vuelvas a vincular.
7. Si algo falla, cierra ambos y guarda sus datos actuales aparte antes de considerar restaurar los respaldos previos junto con los portables anteriores. No mezcles una base v6 y otra v7 con programas antiguos, ni sustituyas automáticamente datos con cambios posteriores.
8. Completa el checklist manual de 50 puntos. El selector Windows+punto y la representación real de emojis requieren validación en Windows.
No se requiere instalar Python, usar terminal, actualizar GitHub Pages ni la PWA.
