param([string]$PythonCommand = "")

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

function Find-Python312 {
    param([string]$Requested)
    if ($Requested) {
        $RequestedCommand = Get-Command $Requested -ErrorAction SilentlyContinue
        if ($RequestedCommand) { return $RequestedCommand.Source }
        throw "Python command not found: $Requested"
    }
    $PyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($PyLauncher) {
        $Candidate = & $PyLauncher.Source -3.12 -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $Candidate) { return $Candidate.Trim() }
    }
    $Python = Get-Command python -ErrorAction SilentlyContinue
    if ($Python) {
        & $Python.Source -c "import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)"
        if ($LASTEXITCODE -eq 0) { return $Python.Source }
    }
    throw "Python 3.12 was not found. Install Python 3.12 and restart PowerShell."
}

function Find-Rscript {
    $Command = Get-Command Rscript -ErrorAction SilentlyContinue
    if ($Command) { return $Command.Source }
    $Patterns = @(
        "$env:LOCALAPPDATA\Programs\R\R-*\bin\Rscript.exe",
        "$env:ProgramFiles\R\R-*\bin\Rscript.exe",
        "${env:ProgramFiles(x86)}\R\R-*\bin\Rscript.exe"
    )
    $Candidates = Get-ChildItem -Path $Patterns -ErrorAction SilentlyContinue | Sort-Object FullName -Descending
    if ($Candidates) { return $Candidates[0].FullName }
    throw "Rscript.exe was not found. Install R and restart PowerShell."
}

$PythonExe = Find-Python312 -Requested $PythonCommand
$RscriptExe = Find-Rscript
$RExe = Join-Path (Split-Path $RscriptExe) "R.exe"
if (-not (Test-Path $RExe)) { throw "R.exe was not found next to Rscript.exe." }

Write-Host "Python: $PythonExe"
Write-Host "Rscript: $RscriptExe"
Write-Host "== Installing Python dependencies =="
& $PythonExe -m pip install --upgrade pip
& $PythonExe -m pip install -r requirements-gcxgc.txt -r requirements-build.txt

Write-Host "== Installing local R packages =="
& $RscriptExe scripts/setup_app.R

$DistRoot = Join-Path $Root "dist"
$BuildRoot = Join-Path $Root "build"
$ReleaseRoot = Join-Path $Root "release"
if (Test-Path $DistRoot) { Remove-Item $DistRoot -Recurse -Force }
if (Test-Path $BuildRoot) { Remove-Item $BuildRoot -Recurse -Force }
New-Item -ItemType Directory -Force -Path $ReleaseRoot | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $BuildRoot "spec") | Out-Null

Write-Host "== Building GUI application =="
& $PythonExe -m PyInstaller `
    --noconfirm --clean --windowed --onedir `
    --name GCxGC_Lab `
    --distpath $DistRoot `
    --workpath (Join-Path $BuildRoot "gui") `
    --specpath (Join-Path $BuildRoot "spec") `
    run_app.py

$AppDir = Join-Path $DistRoot "GCxGC_Lab"

Write-Host "== Building analysis worker =="
& $PythonExe -m PyInstaller `
    --noconfirm --clean --console --onefile `
    --name GCxGC_Worker `
    --distpath $AppDir `
    --workpath (Join-Path $BuildRoot "worker") `
    --specpath (Join-Path $BuildRoot "spec") `
    --paths (Join-Path $Root "scripts") `
    --collect-all rainbow `
    scripts/gcxgc_app_compare.py

Write-Host "== Adding R runtime and RGCxGC =="
New-Item -ItemType Directory -Force -Path (Join-Path $AppDir "scripts") | Out-Null
Copy-Item scripts/rgcxgc_app_backend.R (Join-Path $AppDir "scripts\rgcxgc_app_backend.R")
Copy-Item .r-library (Join-Path $AppDir "r-library") -Recurse

$RHome = (& $RExe RHOME).Trim()
if (-not (Test-Path $RHome)) { throw "Unable to determine R_HOME: $RHome" }
New-Item -ItemType Directory -Force -Path (Join-Path $AppDir "runtime\R") | Out-Null
Copy-Item (Join-Path $RHome "*") (Join-Path $AppDir "runtime\R") -Recurse -Force

New-Item -ItemType Directory -Force -Path (Join-Path $AppDir "inst\extdata") | Out-Null
Copy-Item inst/extdata/08GB.cdf (Join-Path $AppDir "inst\extdata\08GB.cdf")
Copy-Item README_APP_RU.md, LICENSE, inst/CITATION $AppDir

Write-Host "== Verifying application bundle =="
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
    if (-not (Test-Path $Target)) { throw "Missing bundle component: $Relative" }
}

Write-Host "== Testing embedded engines =="
& (Join-Path $AppDir "GCxGC_Worker.exe") --help | Out-Null
$OldRHome = $env:R_HOME
$OldRLibs = $env:R_LIBS_USER
$env:R_HOME = Join-Path $AppDir "runtime\R"
$env:R_LIBS_USER = Join-Path $AppDir "r-library"
$RCheck = "stopifnot(requireNamespace('RGCxGC', quietly=TRUE), requireNamespace('RNetCDF', quietly=TRUE), requireNamespace('ptw', quietly=TRUE)); cat('R runtime: OK\n')"
& (Join-Path $AppDir "runtime\R\bin\Rscript.exe") -e $RCheck
$env:R_HOME = $OldRHome
$env:R_LIBS_USER = $OldRLibs

$IsccCandidates = @(
    "${env:ProgramFiles}\Inno Setup 7\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe"
)
$Iscc = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) { throw "Inno Setup 6 or 7 was not found." }

Write-Host "== Creating Windows installer =="
& $Iscc packaging/GCxGC_Lab.iss
$Installer = Get-ChildItem $ReleaseRoot -Filter "GCxGC_Lab_Setup_*.exe" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $Installer) { throw "The installer was not created." }
Write-Host "DONE: $($Installer.FullName)"
