@echo off
setlocal
title SkillLab Offline USB Cache Builder

echo ============================================================
echo   SkillLab Offline USB Cache Builder (-MakeCache)
echo ============================================================
echo.

if not exist "%~dp0install_win.ps1" (
    echo [ERROR] install_win.ps1 was not found next to make_usb_cache.bat.
    echo Please extract the entire win_setup folder first before building USB cache.
    pause
    exit /b 1
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_win.ps1" -MakeCache %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [ERROR] Cache build failed with exit code %EXIT_CODE%.
    pause
    exit /b %EXIT_CODE%
)

echo.
pause
exit /b 0
