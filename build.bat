@echo off
REM ============================================================
REM CellPolariS bulletproof build script
REM Handles file locks, running processes, and Defender holds.
REM Just run: .\build.bat   inside your activated cellpose_env.
REM ============================================================

setlocal enabledelayedexpansion

echo.
echo ============================================================
echo  CellPolariS build
echo ============================================================
echo.

REM --- 1. Kill any running CellPolariS instances ----------------
echo [1/5] Closing any running CellPolariS.exe instances...
taskkill /F /IM CellPolariS.exe >nul 2>&1
if errorlevel 1 (
    echo       (none running - good)
) else (
    echo       Killed running instance. Waiting 3 sec for Windows to release file locks...
    timeout /t 3 /nobreak >nul
)

REM --- 2. Remove old artifacts with retries & rename fallback ---
echo.
echo [2/5] Removing old build folders...

call :SafeRemove build
call :SafeRemove dist

REM --- 3. Sanity check that the spec & main script are present --
echo.
echo [3/5] Verifying source files...
if not exist cellpolaris.spec (
    echo       ERROR: cellpolaris.spec not found in this folder.
    echo       Make sure you are running this from the folder containing cellpolaris.spec.
    pause
    exit /b 1
)
if not exist cellpolaris_gui.py (
    echo       ERROR: cellpolaris_gui.py not found in this folder.
    pause
    exit /b 1
)
echo       OK

REM --- 4. Run PyInstaller --------------------------------------
echo.
echo [4/5] Running PyInstaller (20-40 min on a fresh build)...
echo       Do NOT open File Explorer in the dist folder while this runs.
echo       Do NOT launch the previous CellPolariS.exe.
echo.

pyinstaller --clean --noconfirm cellpolaris.spec
if errorlevel 1 (
    echo.
    echo ============================================================
    echo  BUILD FAILED. See the PyInstaller output above.
    echo ============================================================
    pause
    exit /b 1
)

REM --- 5. Done --------------------------------------------------
echo.
echo ============================================================
echo  [5/5] BUILD SUCCEEDED
echo.
echo  Executable: %CD%\dist\CellPolariS\CellPolariS.exe
echo.
echo  Next steps:
echo    1. Double-click CellPolariS.exe to test.
echo    2. Click each panel: Segment, Morphology, Polarity,
echo       Visualize, Cluster - all should load without errors.
echo    3. If everything works, zip the dist\CellPolariS folder
echo       to share with your coauthors.
echo ============================================================
echo.
pause
exit /b 0

REM ============================================================
REM SafeRemove subroutine
REM Tries rmdir 3x with delays; if still locked, renames the
REM folder so PyInstaller can write fresh output anyway.
REM ============================================================
:SafeRemove
set "target=%~1"
if not exist "%target%" (
    echo       %target%\  not present - skipping.
    goto :eof
)

for /L %%i in (1,1,3) do (
    rmdir /s /q "%target%" >nul 2>&1
    if not exist "%target%" (
        echo       %target%\  removed.
        goto :eof
    )
    echo       %target%\  still locked - waiting 2 sec and retrying ^(attempt %%i/3^)...
    timeout /t 2 /nobreak >nul
)

REM Could not delete - rename it out of the way so PyInstaller can proceed.
set "ts=%date:~-4%%date:~3,2%%date:~0,2%_%time:~0,2%%time:~3,2%%time:~6,2%"
set "ts=%ts: =0%"
ren "%target%" "%target%_old_%ts%" >nul 2>&1
if exist "%target%" (
    echo       ERROR: cannot remove or rename %target%\.
    echo       Please close any File Explorer windows showing it
    echo       and any running CellPolariS.exe, then re-run.
    pause
    exit /b 1
)
echo       %target%\  was locked - renamed to %target%_old_%ts%\ and continuing.
echo       You can delete the *_old_* folder later to free disk.
goto :eof
