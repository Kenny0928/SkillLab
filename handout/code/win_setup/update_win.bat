@echo off
setlocal
title SkillLab Course Code Updater

echo ============================================================
echo   SkillLab Course Code Updater (no reinstall needed)
echo ============================================================
echo.

set "PS_SCRIPT=%~dp0update_win.ps1"
set "BOOTSTRAP_DIR=%TEMP%\SkillLab_Bootstrap"
set "BOOTSTRAP_PS=%BOOTSTRAP_DIR%\update_win.ps1"
set "BOOTSTRAP_URL=https://raw.githubusercontent.com/Kenny0928/SkillLab/main/handout/code/win_setup/update_win.ps1"

if exist "%PS_SCRIPT%" goto :run_ps

echo [INFO] Downloading update_win.ps1 from GitHub...
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; New-Item -ItemType Directory -Path $env:BOOTSTRAP_DIR -Force | Out-Null; Invoke-WebRequest -Uri ($env:BOOTSTRAP_URL + '?t=' + [DateTime]::UtcNow.Ticks) -OutFile $env:BOOTSTRAP_PS -UseBasicParsing"
if errorlevel 1 (
    echo.
    echo [ERROR] Failed to download update_win.ps1. Check the internet connection.
    pause
    exit /b 1
)
set "PS_SCRIPT=%BOOTSTRAP_PS%"

:run_ps
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PS_SCRIPT%" %*
exit /b %ERRORLEVEL%
