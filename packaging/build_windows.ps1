param(
    [string]$PythonCommand = "python"
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

Write-Host "== GCxGC Lab: установка Python-зависимостей =="
& $PythonCommand -m pip install --upgrade pip
& $PythonCommand -m pip install -r requirements-gcxgc.txt -r requirements-build.txt

if (-not (Get-Command Rscript -ErrorAction SilentlyContinue)) {
    throw "Rscript не найден. Для сборки требуется установленный R."
}

Write-Host "== Установка локальных R-пакетов =="
& Rscript scripts/setup_app.R

$DistRoot = Join-Path $Root "dist"
$BuildRoot = Join-Path $Root "build"
$ReleaseRoot = Join-Path $Root "release"
if (Test-Path $DistRoot) { Remove-Item $DistRoot -Recurse -Force }
if (Test-Path $BuildRoot) { Remove-Item $BuildRoot -Recurse -Force }
New-Item -ItemType Directory -Force -Path $ReleaseRoot | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $BuildRoot "spec") | Out-Null

Write-Host "== Сборка графического приложения =="
& $PythonCommand -m PyInstaller `
    --noconfirm --clean --windowed --onedir `
    --name GCxGC_Lab `
    --distpath $DistRoot `
    --workpath (Join-Path $BuildRoot "gui") `
    --specpath (Join-Path $BuildRoot "spec") `
    run_app.py

$AppDir = Join-Path $DistRoot "GCxGC_Lab"

Write-Host "== Сборка внутреннего вычислительного модуля =="
& $PythonCommand -m PyInstaller `
    --noconfirm --clean --console --onefile `
    --name GCxGC_Worker `
    --distpath $AppDir `
    --workpath (Join-Path $BuildRoot "worker") `
    --specpath (Join-Path $BuildRoot "spec") `
    --paths (Join-Path $Root "scripts") `
    --collect-all rainbow `
    scripts/gcxgc_app_compare.py

Write-Host "== Добавление RGCxGC и локального R =="
New-Item -ItemType Directory -Force -Path (Join-Path $AppDir "scripts") | Out-Null
Copy-Item scripts/rgcxgc_app_backend.R (Join-Path $AppDir "scripts\rgcxgc_app_backend.R")
Copy-Item .r-library (Join-Path $AppDir "r-library") -Recurse

$RHome = (& R RHOME).Trim()
if (-not (Test-Path $RHome)) { throw "Не удалось определить R_HOME: $RHome" }
New-Item -ItemType Directory -Force -Path (Join-Path $AppDir "runtime\R") | Out-Null
Copy-Item (Join-Path $RHome "*") (Join-Path $AppDir "runtime\R") -Recurse -Force

New-Item -ItemType Directory -Force -Path (Join-Path $AppDir "inst\extdata") | Out-Null
Copy-Item inst/extdata/08GB.cdf (Join-Path $AppDir "inst\extdata\08GB.cdf")
Copy-Item README_APP_RU.md, LICENSE, inst/CITATION $AppDir

Write-Host "== Проверка комплекта =="
$Required = @(
    "GCxGC_Lab.exe",
    "GCxGC_Worker.exe",
    "scripts\rgcxgc_app_backend.R",
    "runtime\R\bin\Rscript.exe",
    "r-library\RGCxGC",
    "inst\extdata\08GB.cdf"
)
foreach ($Relative in $Required) {
    $Target = Join-Path $AppDir $Relative
    if (-not (Test-Path $Target)) { throw "В комплекте отсутствует: $Relative" }
}

Write-Host "== Дымовой тест встроенных движков =="
& (Join-Path $AppDir "GCxGC_Worker.exe") --help | Out-Null
$OldRHome = $env:R_HOME
$OldRLibs = $env:R_LIBS_USER
$env:R_HOME = Join-Path $AppDir "runtime\R"
$env:R_LIBS_USER = Join-Path $AppDir "r-library"
& (Join-Path $AppDir "runtime\R\bin\Rscript.exe") -e "stopifnot(requireNamespace('RGCxGC', quietly=TRUE), requireNamespace('RNetCDF', quietly=TRUE), requireNamespace('ptw', quietly=TRUE)); cat('R runtime: OK\n')"
$env:R_HOME = $OldRHome
$env:R_LIBS_USER = $OldRLibs

$IsccCandidates = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
)
$Iscc = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) { throw "Inno Setup 6 не найден. Установите его и повторите сборку." }

Write-Host "== Создание установщика =="
& $Iscc packaging/GCxGC_Lab.iss

$Installer = Get-ChildItem $ReleaseRoot -Filter "GCxGC_Lab_Setup_*.exe" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $Installer) { throw "Установщик не создан" }
Write-Host "ГОТОВО: $($Installer.FullName)"
