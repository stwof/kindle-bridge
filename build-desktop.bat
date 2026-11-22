@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================
echo   Kindle Bridge - Build Desktop EXE
echo ============================================
echo.

where py >nul 2>nul
if errorlevel 1 (
  where python >nul 2>nul
  if errorlevel 1 (
    echo [ERROR] Python not found. Install Python 3.10+ from https://www.python.org/
    pause
    exit /b 1
  )
  set "PY=python"
) else (
  set "PY=py -3"
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/4] Creating virtual environment...
  %PY% -m venv .venv
  if errorlevel 1 goto fail
) else (
  echo [1/4] Reusing .venv
)

echo [2/4] Installing runtime dependencies and PyInstaller...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto fail

echo [3/4] Building single-file exe...
if exist "build" rmdir /s /q "build"
if exist "dist\kindle-bridge.exe" del /q "dist\kindle-bridge.exe"
".venv\Scripts\python.exe" -m PyInstaller kindle-bridge.spec --noconfirm
if errorlevel 1 goto fail

echo [4/4] Done.
echo.
echo   EXE: %CD%\dist\kindle-bridge.exe
echo   Copy the exe anywhere, put EPUBs into the inbox folder beside it.
echo.
pause
exit /b 0

:fail
echo.
echo [BUILD FAILED] See the error above.
pause
exit /b 1
