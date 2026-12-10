@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
title Google AI Pro (5 TB) - 12个月 免费试用 (Android Play 强拉)

echo ============================================================
echo   [Android Google Play 强拉隐藏收银台]
echo   目标: Google AI Pro (5 TB) - 12个月 免费试用
echo   SKU : g1.2tb.ai.subs_variant (12months-eft) / g1.2tb.ai.12months_eft
echo ============================================================
echo.

where python >nul 2>nul
if %errorlevel%==0 (
    python ultra0.py --account "current@device" --no-add --force --plan pro12
    goto :end
)
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 ultra0.py --account "current@device" --no-add --force --plan pro12
    goto :end
)
echo [X] 未找到 Python，请先安装 Python 3.9+ 并勾选 Add to PATH。

:end
echo.
pause
