param(
    [Parameter(Mandatory = $false)]
    [string]$BuildName = "HEMOS_COMIDO_BLOCK01_BUILD01"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

if ($BuildName -notmatch '^[A-Z0-9_-]+$') {
    throw "BuildName no válido. Usa solo A-Z, 0-9, guion y guion bajo."
}

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot

$PyInstallerRoot = Join-Path $ProjectRoot "build\pyinstaller"
$DistRoot = Join-Path $PyInstallerRoot "dist"
$WorkRoot = Join-Path $PyInstallerRoot "work"
$ReleaseRoot = Join-Path $ProjectRoot "release"
$ReleaseDir = Join-Path $ReleaseRoot $BuildName
$ZipPath = Join-Path $ReleaseRoot ($BuildName + ".zip")
$ShaPath = $ZipPath + ".sha256.txt"
$SpecPath = Join-Path $ProjectRoot "build\windows\hemos_comido.spec"

Write-Host "== Limpiando salidas anteriores =="
foreach ($Path in @($PyInstallerRoot, $ReleaseDir, $ZipPath, $ShaPath)) {
    if (Test-Path $Path) {
        Remove-Item $Path -Recurse -Force
    }
}
New-Item -ItemType Directory -Path $DistRoot -Force | Out-Null
New-Item -ItemType Directory -Path $WorkRoot -Force | Out-Null
New-Item -ItemType Directory -Path $ReleaseRoot -Force | Out-Null

Write-Host "== Empaquetando con PyInstaller =="
python -m PyInstaller `
    --noconfirm `
    --clean `
    --distpath $DistRoot `
    --workpath $WorkRoot `
    $SpecPath
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller terminó con código $LASTEXITCODE"
}

$BuiltDir = Join-Path $DistRoot "Hemos Comido"
$ExePath = Join-Path $BuiltDir "Hemos Comido.exe"
if (-not (Test-Path $ExePath)) {
    throw "No se generó el ejecutable esperado: $ExePath"
}

Write-Host "== Preparando carpeta portable =="
New-Item -ItemType Directory -Path $ReleaseDir -Force | Out-Null
Copy-Item (Join-Path $BuiltDir "*") $ReleaseDir -Recurse -Force

# La biblioteca persistente debe crearse en %LOCALAPPDATA%\HemosComido al ejecutar.
# Nada de datos de usuario o fixtures debe viajar dentro del ZIP.
$Forbidden = Get-ChildItem $ReleaseDir -Recurse -File | Where-Object {
    $_.Name -eq "hemos_comido.sqlite3" -or
    $_.Name -eq "block01_latest.log" -or
    $_.Extension -ieq ".xlsx"
}
if ($Forbidden) {
    $Names = ($Forbidden | ForEach-Object { $_.FullName }) -join "; "
    throw "La carpeta portable contiene archivos prohibidos: $Names"
}

if (-not (Test-Path (Join-Path $ReleaseDir "Hemos Comido.exe"))) {
    throw "La carpeta portable no contiene Hemos Comido.exe"
}

Write-Host "== Generando ZIP =="
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory(
    $ReleaseDir,
    $ZipPath,
    [System.IO.Compression.CompressionLevel]::Optimal,
    $true
)

Write-Host "== Generando SHA-256 =="
$Hash = (Get-FileHash $ZipPath -Algorithm SHA256).Hash.ToLowerInvariant()
$ZipName = [System.IO.Path]::GetFileName($ZipPath)
"$Hash  $ZipName" | Set-Content -Path $ShaPath -Encoding ascii

Write-Host ""
Write-Host "BUILD WINDOWS COMPLETADA"
Write-Host "ZIP: $ZipPath"
Write-Host "SHA-256: $ShaPath"
