@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
title Google One Tools Launcher

set "MENU_PY=%~dp0google-one-tools\quick_menu.py"
if not exist "%MENU_PY%" (
    echo [ERROR] Missing file: "%MENU_PY%"
    pause
    exit /b 1
)

set "PY_CMD="
python -c "import sys" >nul 2>nul
if %errorlevel%==0 (
    set "PY_CMD=python"
) else (
    py -3 -c "import sys" >nul 2>nul
    if %errorlevel%==0 set "PY_CMD=py -3"
)

if not defined PY_CMD (
    echo [ERROR] Python 3.9+ not found. Please install Python and add it to PATH.
    pause
    exit /b 1
)

%PY_CMD% "%MENU_PY%"
set "RC=%errorlevel%"
if not "%RC%"=="0" (
    echo.
    echo [EXIT] Process exited with code %RC%.
    pause
)
endlocal
