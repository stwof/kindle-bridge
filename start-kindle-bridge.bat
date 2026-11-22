@echo off
chcp 65001 >nul 2>&1
setlocal enabledelayedexpansion
title Kindle Bridge

cd /d "%~dp0"
set "HERE=%CD%"
rem 某些环境 %CD% 末尾不带反斜杠，统一补上，否则后面的 .venv 检测与
rem requirements.txt 路径会退化成 "kindle-bridge.venv"/"kindle-bridgerequirements.txt"
if not "%HERE:~-1%"=="\" set "HERE=%HERE%\"

echo.
echo   ==========================================
echo     Kindle Bridge - local book and note tool
echo   ==========================================
echo.

rem ---------- 1. find a usable Python ----------
set "PYEXE="
if exist "%HERE%.venv\Scripts\python.exe" (
  set "PYEXE=%HERE%.venv\Scripts\python.exe"
  echo [1/3] using project venv .venv
  goto :deps
)
if exist "%USERPROFILE%\.workbuddy\binaries\python\versions\3.13.12\python.exe" (
  set "PYEXE=%USERPROFILE%\.workbuddy\binaries\python\versions\3.13.12\python.exe"
  echo [1/3] using WorkBuddy managed Python
  goto :deps
)
where python >nul 2>nul && ( set "PYEXE=python" & echo [1/3] using system Python & goto :deps )
where py >nul 2>nul && ( set "PYEXE=py -3" & echo [1/3] using Python Launcher & goto :deps )

echo.
echo   [ERROR] Python not found.
echo          Install Python 3.8+ and tick "Add Python to PATH":
echo          https://www.python.org/downloads/
echo.
pause
exit /b 1

:deps
rem ---------- 2. check dependencies ----------
"%PYEXE%" -c "import opencc" >nul 2>nul
if errorlevel 1 (
  echo [2/3] installing opencc-python-reimplemented ...
  "%PYEXE%" -m pip install -r "%HERE%requirements.txt" --disable-pip-version-check
  if errorlevel 1 (
    echo.
    echo   [NOTE] Auto-install failed, maybe no network access.
    echo          The app still runs, but Simplified/Traditional conversion
    echo          falls back to the small built-in table.
    echo          Manual install:
    echo              %PYEXE% -m pip install opencc-python-reimplemented
    echo.
  ) else (
    echo [2/3] dependencies ready
  )
) else (
  echo [2/3] dependencies ready
)

rem ---------- 3. start native desktop UI ----------
echo [3/3] starting Kindle Bridge desktop window
echo.
echo   No browser, no local server, no open port.
echo   Drop ebooks into the inbox folder; results land in export/.
echo.
"%PYEXE%" desktop_app.py
if errorlevel 1 (
  echo.
  echo   [NOTE] Desktop window exited with an error.
  echo          Make sure this Python has Tkinter installed.
  echo.
  pause
)
