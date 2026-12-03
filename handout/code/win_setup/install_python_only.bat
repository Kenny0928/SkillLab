@echo off
setlocal
title SkillLab Python-Only Express Installer

echo ============================================================
echo   SkillLab Python-Only Express Installer (-SkipArduino)
echo ============================================================
echo.

set "PS_SCRIPT=%~dp0install_win.ps1"
set "BOOTSTRAP_DIR=%TEMP%\SkillLab_Bootstrap"
set "BOOTSTRAP_PS=%BOOTSTRAP_DIR%\install_win.ps1"
set "BOOTSTRAP_URL=https://raw.githubusercontent.com/Kenny0928/SkillLab/main/handout/code/win_setup/install_win.ps1"

if exist "%PS_SCRIPT%" goto :run_ps

echo [WARN] install_win.ps1 was not found next to this .bat file.
echo [WARN] You may have launched this script directly inside a ZIP archive.
echo [TIP]  Next time, right-click the ZIP and choose "Extract All" first
echo        so offline_cache and course_code can be used.
echo.
echo [INFO] Downloading install_win.ps1 to "%BOOTSTRAP_PS%"...
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; New-Item -ItemType Directory -Path $env:BOOTSTRAP_DIR -Force | Out-Null; Invoke-WebRequest -Uri $env:BOOTSTRAP_URL -OutFile $env:BOOTSTRAP_PS -UseBasicParsing"
if errorlevel 1 (
    echo.
    echo [ERROR] Failed to download install_win.ps1 from GitHub.
    echo Please extract the entire ZIP archive first, or check your internet connection.
    pause
    exit /b 1
)
if not exist "%BOOTSTRAP_PS%" (
    echo.
    echo [ERROR] Downloaded install_win.ps1 was not found at "%BOOTSTRAP_PS%".
    pause
    exit /b 1
)
set "PS_SCRIPT=%BOOTSTRAP_PS%"

:run_ps
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PS_SCRIPT%" -SkipArduino %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [ERROR] Installation failed with exit code %EXIT_CODE%.
    echo Please take a screenshot and ask the instructor or TA for help.
    pause
    exit /b %EXIT_CODE%
)

set "IS_QUIET=0"
for %%A in (%*) do (
    if /i "%%~A"=="-Quiet" set "IS_QUIET=1"
    if /i "%%~A"=="/Quiet" set "IS_QUIET=1"
)

if "%IS_QUIET%"=="0" (
    echo.
    pause
)
exit /b 0
