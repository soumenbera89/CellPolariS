<#
.SYNOPSIS
  Clean rebuild of CellPolariS — uses the folder this script lives in
  as the project root, so dropping it into 4.0, 4.1, 4.2… just works.

.DESCRIPTION
  Run from the project folder:
      .\rebuild.ps1

  If PowerShell blocks the script with an execution policy error, run
  this once in the same window first (one-time per session):
      Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass

  v2 (2026-05-18): replaces '2>&1' redirection on native Python calls
  with temp-file redirection — the previous version tripped on
  TensorFlow's stderr banner under $ErrorActionPreference = "Stop".

  Build time:
    • Warm cache (you just built earlier today)  — 3–6 minutes
    • Cold cache (cleared pyinstaller cache)     — 25–40 minutes
#>

$ErrorActionPreference = "Stop"
$startTime = Get-Date

# ── Paths ─────────────────────────────────────────────────────────────
# The folder this script lives in IS the project folder.  No edits
# needed when you move the project between version folders.
$ProjectRoot = $PSScriptRoot
if (-not $ProjectRoot) {
    $ProjectRoot = (Get-Location).Path
}

# Edit $EnvPath below to point at your local conda env that holds the
# CellPolariS build dependencies (PyInstaller + everything in environment.yml).
$EnvPath        = "$env:USERPROFILE\anaconda3\envs\cellpolaris"
$PythonExe      = Join-Path $EnvPath "python.exe"
$PyInstallerExe = Join-Path $EnvPath "Scripts\pyinstaller.exe"
$SpecFile       = "cellpolaris.spec"
$AppName        = "CellPolariS"

# ── Helper: run a native command with both streams captured to temp ───
# files.  Returns a hashtable @{ ExitCode; StdOut; StdErr }.  This
# avoids the PowerShell 'NativeCommandError' that fires when stderr is
# merged into the pipeline via '2>&1' while $EAP is "Stop".
function Invoke-NativeCapture {
    param(
        [Parameter(Mandatory)] [string]   $FilePath,
        [Parameter()]          [string[]] $ArgumentList = @()
    )
    $outFile = [System.IO.Path]::GetTempFileName()
    $errFile = [System.IO.Path]::GetTempFileName()
    try {
        $proc = Start-Process -FilePath $FilePath `
                              -ArgumentList $ArgumentList `
                              -NoNewWindow -Wait -PassThru `
                              -RedirectStandardOutput $outFile `
                              -RedirectStandardError  $errFile
        return @{
            ExitCode = $proc.ExitCode
            StdOut   = (Get-Content $outFile -Raw -ErrorAction SilentlyContinue)
            StdErr   = (Get-Content $errFile -Raw -ErrorAction SilentlyContinue)
        }
    } finally {
        Remove-Item $outFile, $errFile -ErrorAction SilentlyContinue
    }
}

# ── Banner ────────────────────────────────────────────────────────────
Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host " CellPolariS - clean rebuild  (rebuild.ps1 v2)"               -ForegroundColor Cyan
Write-Host " Project: $ProjectRoot"                                       -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

# ─────────────────────────────────────────────────────────────────────
# Step 1 — Pre-flight: verify paths exist
# ─────────────────────────────────────────────────────────────────────
Write-Host "[1/6] Pre-flight checks..." -ForegroundColor Yellow

foreach ($p in @($EnvPath, $PythonExe, $PyInstallerExe, $ProjectRoot)) {
    if (-not (Test-Path $p)) {
        Write-Host "      X  Missing path: $p" -ForegroundColor Red
        Write-Host "      Edit the paths at the top of this script." -ForegroundColor Red
        exit 1
    }
}

Set-Location $ProjectRoot

if (-not (Test-Path $SpecFile)) {
    Write-Host "      X  Spec file not found in project root: $SpecFile" -ForegroundColor Red
    exit 1
}

foreach ($panel in @("morphology_panel.py", "density_panel.py", "clustering_panel.py", "cellpolaris_gui.py")) {
    if (-not (Test-Path $panel)) {
        Write-Host "      X  Missing source file: $panel" -ForegroundColor Red
        exit 1
    }
}

Write-Host "      OK  Env path : $EnvPath"  -ForegroundColor Green
Write-Host "      OK  Spec file: $SpecFile" -ForegroundColor Green
Write-Host "      OK  Source files present" -ForegroundColor Green
Write-Host ""

# ─────────────────────────────────────────────────────────────────────
# Step 2 — Kill any running CellPolariS.exe (file-lock prevention)
# ─────────────────────────────────────────────────────────────────────
Write-Host "[2/6] Closing any running $AppName.exe instances..." -ForegroundColor Yellow

$running = Get-Process -Name $AppName -ErrorAction SilentlyContinue
if ($running) {
    $running | Stop-Process -Force
    Write-Host "      OK  Stopped $($running.Count) instance(s) - waiting 3s" -ForegroundColor Green
    Start-Sleep -Seconds 3
} else {
    Write-Host "      OK  None running" -ForegroundColor Green
}
Write-Host ""

# ─────────────────────────────────────────────────────────────────────
# Step 3 — Clean build/ and dist/ folders (retry on file locks)
# ─────────────────────────────────────────────────────────────────────
Write-Host "[3/6] Cleaning build/ and dist/ folders..." -ForegroundColor Yellow

function Remove-FolderWithRetry {
    param([string]$Path, [int]$MaxRetries = 3)

    if (-not (Test-Path $Path)) {
        Write-Host "      -   (no $Path/ folder to remove)" -ForegroundColor Gray
        return
    }
    for ($i = 1; $i -le $MaxRetries; $i++) {
        try {
            Remove-Item -Recurse -Force $Path -ErrorAction Stop
            Write-Host "      OK  Removed $Path/" -ForegroundColor Green
            return
        } catch {
            if ($i -eq $MaxRetries) {
                $stash = "$Path.LOCKED_$(Get-Date -Format 'HHmmss')"
                try {
                    Move-Item $Path $stash -Force -ErrorAction Stop
                    Write-Host "      !!  Couldn't delete $Path/ - renamed to $stash" -ForegroundColor Yellow
                    return
                } catch {
                    Write-Host "      X  Could not clean $Path/ - it's locked by another process." -ForegroundColor Red
                    Write-Host "         Close any File Explorer windows showing this folder, then retry." -ForegroundColor Red
                    exit 1
                }
            }
            Start-Sleep -Seconds 2
        }
    }
}

Remove-FolderWithRetry "build"
Remove-FolderWithRetry "dist"
Write-Host ""

# ─────────────────────────────────────────────────────────────────────
# Step 4 — Verify every critical package is importable
# ─────────────────────────────────────────────────────────────────────
Write-Host "[4/6] Verifying environment packages..." -ForegroundColor Yellow

$verifyScript = Join-Path $env:TEMP "cellpolaris_verify_env.py"
@'
import sys, importlib
mods = [
    ("PyQt6.QtCore", "PyQt6"), ("PyQt6.QtWidgets", "PyQt6"),
    ("PyQt6.QtGui", "PyQt6"),
    ("numpy", "numpy"), ("scipy", "scipy"),
    ("scipy.special._ufuncs", "scipy.special"),
    ("scipy.sparse.csgraph", "scipy.sparse"),
    ("pandas", "pandas"), ("matplotlib", "matplotlib"),
    ("matplotlib.backends.backend_qtagg", "matplotlib qt backend"),
    ("skimage", "scikit-image"), ("skimage.measure", "skimage.measure"),
    ("skimage.morphology", "skimage.morphology"),
    ("tifffile", "tifffile"),
    ("openpyxl", "openpyxl"), ("openpyxl.cell._writer", "openpyxl writer"),
    ("cv2", "opencv-python"), ("PIL", "Pillow"),
    ("PIL.ImageQt", "Pillow Qt bridge"),
    ("cellpose", "cellpose"),
    ("stardist", "stardist"), ("csbdeep", "csbdeep"),
    ("torch", "torch"), ("torchvision", "torchvision"),
    ("tensorflow", "tensorflow"), ("keras", "keras"),
    ("sklearn", "scikit-learn"),
]
fails, versions = [], {}
for m, label in mods:
    try:
        importlib.import_module(m)
        top = m.split(".")[0]
        if top not in versions:
            try:
                versions[top] = getattr(importlib.import_module(top), "__version__", "?")
            except Exception:
                versions[top] = "?"
    except Exception as e:
        fails.append(f"{label} ({m}): {type(e).__name__}: {e}")

print("VERSIONS:")
for k, v in sorted(versions.items()):
    print(f"  {k:18s} {v}")
if fails:
    print("MISSING:")
    for f in fails: print(f"  {f}")
    sys.exit(1)
print("ALL_OK")
'@ | Set-Content -Path $verifyScript -Encoding UTF8

$verifyResult = Invoke-NativeCapture -FilePath $PythonExe -ArgumentList @($verifyScript)
Remove-Item $verifyScript -ErrorAction SilentlyContinue

if ($verifyResult.ExitCode -eq 0) {
    if ($verifyResult.StdOut) {
        $verifyResult.StdOut -split "`r?`n" | ForEach-Object {
            if ($_ -match "^VERSIONS:") {
                Write-Host "      Versions in cellpose_env:" -ForegroundColor Gray
            } elseif ($_ -match "^ALL_OK") {
                # skip
            } elseif ($_ -match "^\s+\S") {
                Write-Host "      $_" -ForegroundColor Gray
            }
        }
    }
    Write-Host "      OK  All critical packages importable" -ForegroundColor Green
} else {
    Write-Host "      X  Some packages failed to import:" -ForegroundColor Red
    if ($verifyResult.StdOut) {
        $verifyResult.StdOut -split "`r?`n" | ForEach-Object {
            if ($_) { Write-Host "         $_" -ForegroundColor Red }
        }
    }
    if ($verifyResult.StdErr) {
        Write-Host "      stderr:" -ForegroundColor Yellow
        $verifyResult.StdErr -split "`r?`n" | Select-Object -First 8 | ForEach-Object {
            if ($_) { Write-Host "         $_" -ForegroundColor DarkYellow }
        }
    }
    Write-Host ""
    Write-Host "      Install the missing one(s) into cellpose_env with:" -ForegroundColor Yellow
    Write-Host "        & `"$EnvPath\Scripts\pip.exe`" install <package-name>" -ForegroundColor Yellow
    exit 1
}
Write-Host ""

# ─────────────────────────────────────────────────────────────────────
# Step 5 — Sanity-check that each panel file parses as valid Python
# ─────────────────────────────────────────────────────────────────────
Write-Host "[5/6] Validating panel file syntax..." -ForegroundColor Yellow

foreach ($panel in @("morphology_panel.py", "density_panel.py", "clustering_panel.py", "cellpolaris_gui.py")) {
    $absPath  = (Resolve-Path $panel).Path
    $tmpCheck = Join-Path $env:TEMP "syntax_check.py"
    "import ast; ast.parse(open(r'$absPath', encoding='utf-8').read()); print('OK')" |
        Set-Content -Path $tmpCheck -Encoding UTF8

    $synResult = Invoke-NativeCapture -FilePath $PythonExe -ArgumentList @($tmpCheck)
    Remove-Item $tmpCheck -ErrorAction SilentlyContinue

    if ($synResult.ExitCode -eq 0 -and $synResult.StdOut -match "OK") {
        Write-Host "      OK  $panel" -ForegroundColor Green
    } else {
        Write-Host "      X  $panel - syntax error:" -ForegroundColor Red
        if ($synResult.StdErr) {
            $synResult.StdErr -split "`r?`n" | Select-Object -First 6 | ForEach-Object {
                if ($_) { Write-Host "         $_" -ForegroundColor DarkYellow }
            }
        }
        exit 1
    }
}
Write-Host ""

# ─────────────────────────────────────────────────────────────────────
# Step 6 — Run PyInstaller
# ─────────────────────────────────────────────────────────────────────
Write-Host "[6/6] Running PyInstaller (3-6 min on warm cache; 25-40 min cold)..." -ForegroundColor Yellow
Write-Host "      DO NOT open File Explorer in the dist\ folder while this runs." -ForegroundColor Gray
Write-Host "      DO NOT launch the previous CellPolariS.exe during the build."   -ForegroundColor Gray
Write-Host "      PyInstaller streams INFO + WARNING messages below — this is"    -ForegroundColor Gray
Write-Host "      normal; only the final 'BUILD' line matters."                   -ForegroundColor Gray
Write-Host ""

# Temporarily relax EAP so PyInstaller's heavy stderr chatter (TensorFlow
# INFO banners, deprecation warnings, etc.) doesn't trip the same
# NativeCommandError we fought above.  We re-enable Stop after the build.
$savedEAP = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    & $PyInstallerExe --clean --noconfirm $SpecFile
    $exitCode = $LASTEXITCODE
} finally {
    $ErrorActionPreference = $savedEAP
}

$elapsed = (Get-Date) - $startTime
$exePath = Join-Path $ProjectRoot "dist\$AppName\$AppName.exe"

Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
if ($exitCode -eq 0 -and (Test-Path $exePath)) {
    $size = (Get-Item $exePath).Length / 1MB
    $distSize = (Get-ChildItem "dist\$AppName" -Recurse | Measure-Object Length -Sum).Sum / 1MB
    Write-Host " OK  BUILD SUCCEEDED" -ForegroundColor Green
    Write-Host "     Elapsed:    $($elapsed.ToString('mm\:ss'))"
    Write-Host "     Executable: $exePath  ($([math]::Round($size, 1)) MB)"
    Write-Host "     Total dist: $([math]::Round($distSize, 0)) MB"
    Write-Host ""
    Write-Host " Next steps:"
    Write-Host "   1. Double-click $AppName.exe to test."
    Write-Host "   2. Walk through every panel:"
    Write-Host "      Setup -> Files -> Segment -> Morphology -> Polarity"
    Write-Host "      -> Visualize -> Cluster"
    Write-Host "   3. If everything works, zip dist\$AppName\ to share."
} else {
    Write-Host " X  BUILD FAILED - exit code: $exitCode" -ForegroundColor Red
    Write-Host ""
    Write-Host " Check the warnings file for clues:"
    Write-Host "   build\cellpolaris\warn-cellpolaris.txt"
    Write-Host ""
    Write-Host " Common causes:"
    Write-Host "   - A file is still locked (close all File Explorer windows showing"
    Write-Host "     dist\ or build\, close any open Python editor, then re-run)."
    Write-Host "   - A hidden import is missing - add it to cellpolaris.spec hiddenimports."
}
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

exit $exitCode
