#Requires -Version 5.1
<#
.SYNOPSIS
    SkillLab Windows 教室環境一鍵安裝腳本（支援 D 槽抗還原、隨身碟離線包與 C 槽還原後 10 秒快速修復）。
.PARAMETER Root
    指定安裝根目錄（預設自動選擇剩餘空間足夠的本機固定 D:\SkillLab，否則 C:\SkillLab）。不可含空白或非 ASCII 字元。
.PARAMETER SkipArduino
    略過 Arduino IDE、arduino-cli 與 ESP32 核心安裝，僅快速安裝或修復 Python 3.13 與課程程式。
.PARAMETER MakeCache
    課前離線隨身碟打包模式：將下載檔、課程程式碼、Python 環境與 ESP32 核心打包至 offline_cache\ 與 course_code\。
.PARAMETER Quiet
    安靜模式（配合批次檔使用，不在結束時等待按鍵）。
#>
[CmdletBinding()]
param(
    [string]$Root = "",
    [switch]$SkipArduino,
    [switch]$MakeCache,
    [switch]$Quiet
)

$ErrorActionPreference = "Stop"

# ==============================================================================
# 遠端備援基底網址：若無本機 course_code\ 或 ..\python，自動從 GitHub Raw 下載課程程式碼
# ==============================================================================
$RepoRawBase = "https://raw.githubusercontent.com/Kenny0928/SkillLab/main/handout/code"

# 官方直連下載網址
$UrlUv           = "https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip"
$UrlArduinoCli   = "https://github.com/arduino/arduino-cli/releases/download/v1.6.0/arduino-cli_1.6.0_Windows_64bit.zip"
$UrlArduinoIde   = "https://github.com/arduino/arduino-ide/releases/download/2.3.11/arduino-ide_2.3.11_Windows_64bit.zip"
$UrlCh340Primary = "https://raw.githubusercontent.com/nodemcu/nodemcu-devkit/master/Drivers/CH341SER_WINDOWS.zip"
$UrlCh340Backup  = "https://sparks.gogo.co.nz/assets/_site_/downloads/CH34x_Install_Windows_v3_4.zip"

$ZipUv           = "uv-x86_64-pc-windows-msvc.zip"
$ZipArduinoCli   = "arduino-cli_1.6.0_Windows_64bit.zip"
$ZipArduinoIde   = "arduino-ide_2.3.11_Windows_64bit.zip"
$ZipCh340Primary = "CH341SER_WINDOWS.zip"
$ZipCh340Backup  = "CH34x_Install_Windows_v3_4.zip"

$TempBase = if (-not [string]::IsNullOrWhiteSpace($env:TEMP)) { $env:TEMP } else { [System.IO.Path]::GetTempPath() }
if ([string]::IsNullOrWhiteSpace($PSScriptRoot)) {
    $ScriptDir = Join-Path $TempBase "SkillLab_Bootstrap"
}
else {
    $ScriptDir = $PSScriptRoot
}
$OfflineCacheDir = Join-Path $ScriptDir "offline_cache"
$CourseCacheDir  = Join-Path $ScriptDir "course_code"

$PythonFiles = @(
    "color_numbers.py",
    "color_camera.py",
    "color_pick.py",
    "color_track.py",
    "color_slot.py",
    "workshop_menu.py",
    "slot.config.example.json"
)

$ArduinoSketches = @(
    "board_check\board_check.ino",
    "color_cam\color_cam.ino"
)

# ==============================================================================
# 共用輔助函式（嚴格相容 Windows PowerShell 5.1）
# ==============================================================================
function Write-Step {
    param([string]$Message)
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Write-Info {
    param([string]$Message)
    Write-Host "    $Message" -ForegroundColor Gray
}

function Write-Ok {
    param([string]$Message)
    Write-Host "    [OK] $Message" -ForegroundColor Green
}

function Write-Warn {
    param([string]$Message)
    Write-Host "    [WARN] $Message" -ForegroundColor Yellow
}

function Join-PathParts {
    param(
        [string]$Base,
        [string[]]$Parts
    )
    $current = $Base
    foreach ($part in $Parts) {
        $current = Join-Path $current $part
    }
    return $current
}

function Ensure-Directory {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
}

function Unblock-DirectoryFiles {
    param([string]$Path)
    if ([string]::IsNullOrWhiteSpace($Path) -or (-not (Test-Path -LiteralPath $Path))) {
        return
    }
    try {
        Get-ChildItem -LiteralPath $Path -Recurse -File -Force -ErrorAction SilentlyContinue |
            Unblock-File -ErrorAction SilentlyContinue
    }
    catch {
        # 忽略只讀媒體或不支援 Alternate Data Streams 的檔案系統（如 FAT32 隨身碟）
    }
}

function Write-AsciiFile {
    param(
        [string]$Path,
        [string]$Content
    )
    $parent = Split-Path -Path $Path -Parent
    Ensure-Directory $parent
    $normalized = $Content -replace "`r?`n", "`r`n"
    [System.IO.File]::WriteAllText($Path, $normalized, [System.Text.Encoding]::ASCII)
}

function Write-Utf8NoBomFile {
    param(
        [string]$Path,
        [string]$Content
    )
    $parent = Split-Path -Path $Path -Parent
    Ensure-Directory $parent
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Content, $utf8NoBom)
}

function Test-DirectoryWritable {
    param([string]$DirPath)
    try {
        if (-not (Test-Path -LiteralPath $DirPath)) {
            return $false
        }
        $testFile = Join-Path $DirPath (".skilllab_write_test_" + [Guid]::NewGuid().ToString("N"))
        [System.IO.File]::WriteAllText($testFile, "ok", [System.Text.Encoding]::ASCII)
        Remove-Item -LiteralPath $testFile -Force -ErrorAction SilentlyContinue
        return $true
    }
    catch {
        return $false
    }
}

function Assert-ValidRootPath {
    param([string]$PathToCheck)
    if ([string]::IsNullOrWhiteSpace($PathToCheck)) {
        throw "安裝路徑不可為空。"
    }
    if ($PathToCheck -notmatch '^[A-Za-z]:\\[A-Za-z0-9._\\-]+$') {
        throw "安裝路徑只允許英文字母、數字、底線、連字號與反斜線（不可含空白、中文或特殊符號）：$PathToCheck"
    }
}

function Invoke-DownloadUrl {
    param(
        [string]$Url,
        [string]$OutFile
    )
    $parent = Split-Path -Path $OutFile -Parent
    Ensure-Directory $parent
    $partFile = $OutFile + ".part"
    if (Test-Path -LiteralPath $partFile) {
        Remove-Item -LiteralPath $partFile -Force -ErrorAction SilentlyContinue
    }

    $curlCmd = Get-Command "curl.exe" -ErrorAction SilentlyContinue
    $downloaded = $false

    if ($null -ne $curlCmd) {
        Write-Info "使用 curl.exe 下載：$Url"
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            & curl.exe -fL --retry 3 --retry-delay 2 -o $partFile $Url
            $curlExit = $LASTEXITCODE
        }
        finally {
            $ErrorActionPreference = $prevEap
        }

        if ($curlExit -eq 0 -and (Test-Path -LiteralPath $partFile)) {
            $item = Get-Item -LiteralPath $partFile
            if ($item.Length -gt 0) {
                $downloaded = $true
            }
        }
    }

    if (-not $downloaded) {
        Write-Warn "curl.exe 下載失敗或不可用，改用 Invoke-WebRequest (TLS 1.2)..."
        if (Test-Path -LiteralPath $partFile) {
            Remove-Item -LiteralPath $partFile -Force -ErrorAction SilentlyContinue
        }
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -Uri $Url -OutFile $partFile -UseBasicParsing
        if (Test-Path -LiteralPath $partFile) {
            $item = Get-Item -LiteralPath $partFile
            if ($item.Length -gt 0) {
                $downloaded = $true
            }
        }
    }

    if (-not $downloaded) {
        throw "檔案下載失敗：$Url"
    }

    if (Test-Path -LiteralPath $OutFile) {
        Remove-Item -LiteralPath $OutFile -Force
    }
    Move-Item -LiteralPath $partFile -Destination $OutFile -Force
}

function Get-CachedOrDownload {
    param(
        [string]$FileName,
        [string]$Url,
        [string]$DestPath,
        [string]$FallbackUrl = "",
        [string]$FallbackFileName = ""
    )
    $parent = Split-Path -Path $DestPath -Parent
    Ensure-Directory $parent

    $cacheCandidate = Join-Path $OfflineCacheDir $FileName
    if (Test-Path -LiteralPath $cacheCandidate) {
        $cacheItem = Get-Item -LiteralPath $cacheCandidate
        if ($cacheItem.Length -gt 0) {
            Write-Ok "使用隨身碟離線快取：$FileName"
            Copy-Item -LiteralPath $cacheCandidate -Destination $DestPath -Force
            return $DestPath
        }
    }

    if (-not [string]::IsNullOrWhiteSpace($FallbackFileName)) {
        $fallbackCache = Join-Path $OfflineCacheDir $FallbackFileName
        if (Test-Path -LiteralPath $fallbackCache) {
            $fbItem = Get-Item -LiteralPath $fallbackCache
            if ($fbItem.Length -gt 0) {
                Write-Ok "使用隨身碟離線快取：$FallbackFileName"
                $fbDest = Join-Path $parent $FallbackFileName
                Copy-Item -LiteralPath $fallbackCache -Destination $fbDest -Force
                return $fbDest
            }
        }
    }

    try {
        Invoke-DownloadUrl -Url $Url -OutFile $DestPath
        if ($MakeCache) {
            Ensure-Directory $OfflineCacheDir
            Copy-Item -LiteralPath $DestPath -Destination $cacheCandidate -Force
            Write-Info "已加入離線快取：$FileName"
        }
        return $DestPath
    }
    catch {
        if ([string]::IsNullOrWhiteSpace($FallbackUrl)) {
            throw
        }
        Write-Warn "主網址下載失敗，嘗試備援網址：$FallbackUrl"
        $fbName = $FileName
        if (-not [string]::IsNullOrWhiteSpace($FallbackFileName)) {
            $fbName = $FallbackFileName
        }
        $fbDestPath = Join-Path $parent $fbName
        Invoke-DownloadUrl -Url $FallbackUrl -OutFile $fbDestPath
        if ($MakeCache) {
            Ensure-Directory $OfflineCacheDir
            $fbCachePath = Join-Path $OfflineCacheDir $fbName
            Copy-Item -LiteralPath $fbDestPath -Destination $fbCachePath -Force
            Write-Info "已加入離線快取：$fbName"
        }
        return $fbDestPath
    }
}

function Expand-ZipFile {
    param(
        [string]$ZipPath,
        [string]$DestDir
    )
    Ensure-Directory $DestDir
    $tarCmd = Get-Command "tar.exe" -ErrorAction SilentlyContinue
    $extracted = $false

    if ($null -ne $tarCmd) {
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            & tar.exe -xf $ZipPath -C $DestDir
            if ($LASTEXITCODE -eq 0) {
                $extracted = $true
            }
        }
        finally {
            $ErrorActionPreference = $prevEap
        }
    }

    if (-not $extracted) {
        Write-Warn "tar.exe 解壓失敗或不可用，改用 Expand-Archive..."
        Expand-Archive -LiteralPath $ZipPath -DestinationPath $DestDir -Force
    }

    Unblock-DirectoryFiles $DestDir
}

function Expand-CachedOrDownloadZip {
    param(
        [string]$FileName,
        [string]$Url,
        [string]$DestZipPath,
        [string]$ExtractDir,
        [string]$FallbackUrl = "",
        [string]$FallbackFileName = ""
    )
    $actualZip = Get-CachedOrDownload `
        -FileName $FileName `
        -Url $Url `
        -DestPath $DestZipPath `
        -FallbackUrl $FallbackUrl `
        -FallbackFileName $FallbackFileName

    try {
        Expand-ZipFile -ZipPath $actualZip -DestDir $ExtractDir
    }
    catch {
        Write-Warn "解壓縮 $FileName 失敗（$($_.Exception.Message)），可能為隨身碟離線快取或暫存檔損壞。將刪除損壞暫存檔並改由官方網址重新下載..."
        if (Test-Path -LiteralPath $actualZip) {
            Remove-Item -LiteralPath $actualZip -Force -ErrorAction SilentlyContinue
        }
        if (($DestZipPath -ne $actualZip) -and (Test-Path -LiteralPath $DestZipPath)) {
            Remove-Item -LiteralPath $DestZipPath -Force -ErrorAction SilentlyContinue
        }
        if (Test-Path -LiteralPath $ExtractDir) {
            Remove-Item -LiteralPath $ExtractDir -Recurse -Force -ErrorAction SilentlyContinue
        }

        $redownloadedZip = $DestZipPath
        try {
            Invoke-DownloadUrl -Url $Url -OutFile $DestZipPath
        }
        catch {
            if ([string]::IsNullOrWhiteSpace($FallbackUrl)) {
                throw
            }
            Write-Warn "官方主網址下載失敗，嘗試備援網址：$FallbackUrl"
            $fbName = if (-not [string]::IsNullOrWhiteSpace($FallbackFileName)) { $FallbackFileName } else { $FileName }
            $redownloadedZip = Join-Path (Split-Path -Path $DestZipPath -Parent) $fbName
            Invoke-DownloadUrl -Url $FallbackUrl -OutFile $redownloadedZip
        }

        if ($MakeCache) {
            Ensure-Directory $OfflineCacheDir
            $cacheTarget = Join-Path $OfflineCacheDir (Split-Path -Path $redownloadedZip -Leaf)
            Copy-Item -LiteralPath $redownloadedZip -Destination $cacheTarget -Force
            Write-Info "已修復並更新離線快取：$(Split-Path -Path $redownloadedZip -Leaf)"
        }

        Expand-ZipFile -ZipPath $redownloadedZip -DestDir $ExtractDir
    }
}

function Expand-TarArchive {
    param(
        [string]$TarPath,
        [string]$DestDir
    )
    Ensure-Directory $DestDir
    $tarCmd = Get-Command "tar.exe" -ErrorAction SilentlyContinue
    if ($null -eq $tarCmd) {
        throw "找不到 Windows 內建 tar.exe，無法解壓 $TarPath"
    }
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & tar.exe -xf $TarPath -C $DestDir
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $prevEap
    }
    if ($exitCode -ne 0) {
        throw "tar.exe 解壓失敗（exit code: $exitCode）：$TarPath"
    }
    Unblock-DirectoryFiles $DestDir
}

function Invoke-RetryExternalCommand {
    param(
        [string]$Executable,
        [string[]]$Arguments,
        [string]$ActionLabel,
        [int]$MaxAttempts = 3,
        [int]$DelaySeconds = 3
    )
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $lastExit = 1
        for ($attempt = 1; $attempt -le $MaxAttempts; $attempt++) {
            if ($attempt -gt 1) {
                Write-Warn "$ActionLabel 第 $attempt/$MaxAttempts 次自動重試..."
            }
            & $Executable @Arguments
            $lastExit = $LASTEXITCODE
            if ($lastExit -eq 0) {
                return
            }
            if ($attempt -lt $MaxAttempts) {
                Write-Warn "$ActionLabel 失敗（exit code: $lastExit），${DelaySeconds} 秒後自動重試（已下載檔案將續傳）..."
                Start-Sleep -Seconds $DelaySeconds
            }
        }
        throw "$ActionLabel 在嘗試 $MaxAttempts 次後仍失敗（exit code: $lastExit）"
    }
    finally {
        $ErrorActionPreference = $prevEap
    }
}

function New-DesktopShortcut {
    param(
        [string]$ShortcutPath,
        [string]$TargetPath,
        [string]$WorkingDirectory,
        [string]$IconLocation = "",
        [string]$Description = ""
    )
    $wsh = New-Object -ComObject WScript.Shell
    $shortcut = $wsh.CreateShortcut($ShortcutPath)
    $shortcut.TargetPath = $TargetPath
    $shortcut.WorkingDirectory = $WorkingDirectory
    if (-not [string]::IsNullOrWhiteSpace($IconLocation)) {
        $shortcut.IconLocation = $IconLocation
    }
    if (-not [string]::IsNullOrWhiteSpace($Description)) {
        $shortcut.Description = $Description
    }
    $shortcut.Save()
}

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Remove-LegacyLaunchersAndShortcuts {
    param(
        [string]$RootDir,
        [string]$DesktopPath
    )
    $legacyBats = @("1_Arduino_IDE.bat", "2_Start_Menu.bat")
    foreach ($batName in $legacyBats) {
        $batPath = Join-Path $RootDir $batName
        if (Test-Path -LiteralPath $batPath) {
            Remove-Item -LiteralPath $batPath -Force -ErrorAction SilentlyContinue
        }
    }

    if (-not [string]::IsNullOrWhiteSpace($DesktopPath) -and (Test-Path -LiteralPath $DesktopPath)) {
        $legacyLnks = @("1_開啟 Arduino IDE.lnk", "2_啟動 色彩辨識選單.lnk")
        foreach ($lnkName in $legacyLnks) {
            $lnkPath = Join-Path $DesktopPath $lnkName
            if (Test-Path -LiteralPath $lnkPath) {
                Remove-Item -LiteralPath $lnkPath -Force -ErrorAction SilentlyContinue
            }
        }
    }
}

function Register-PythonLaunchersAndShortcuts {
    param(
        [string]$RootDir,
        [string]$WorkspacePath,
        [string]$UvExePath,
        [string]$UvDirPath,
        [string]$UvPythonDirPath,
        [string]$UvCacheDirPath,
        [string]$ArduinoCliDirPath,
        [string]$VenvPythonPath,
        [string]$DesktopPath
    )
    Remove-LegacyLaunchersAndShortcuts -RootDir $RootDir -DesktopPath $DesktopPath

    $launcherPanel    = Join-Path $RootDir "1_Course_Panel.bat"
    $launcherTerminal = Join-Path $RootDir "3_Terminal.bat"

    $batPanelContent = @"
@echo off
setlocal
title SkillLab Course Panel
set "UV_PYTHON_INSTALL_DIR=$UvPythonDirPath"
set "UV_CACHE_DIR=$UvCacheDirPath"
set "UV_MANAGED_PYTHON=1"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUNBUFFERED=1"
set "PATH=$UvDirPath;$ArduinoCliDirPath;%PATH%"
cd /d "$WorkspacePath"
"$UvExePath" run --managed-python workshop_menu.py
if errorlevel 1 (
    echo.
    echo [ERROR] workshop_menu.py exited with an error.
    pause
)
exit /b 0
"@
    Write-AsciiFile -Path $launcherPanel -Content $batPanelContent
    Write-Ok "已建立：$launcherPanel"

    $batTerminalContent = @"
@echo off
setlocal
title SkillLab Terminal
set "UV_PYTHON_INSTALL_DIR=$UvPythonDirPath"
set "UV_CACHE_DIR=$UvCacheDirPath"
set "UV_MANAGED_PYTHON=1"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUNBUFFERED=1"
set "PATH=$UvDirPath;$ArduinoCliDirPath;%PATH%"
cd /d "$WorkspacePath"
powershell.exe -NoExit -NoProfile -Command "Set-Location '$WorkspacePath'; Write-Host 'SkillLab Terminal Ready. Try: uv run workshop_menu.py' -ForegroundColor Green"
exit /b 0
"@
    Write-AsciiFile -Path $launcherTerminal -Content $batTerminalContent
    Write-Ok "已建立：$launcherTerminal"

    if (-not [string]::IsNullOrWhiteSpace($DesktopPath) -and (Test-Path -LiteralPath $DesktopPath)) {
        try {
            $lnk1 = Join-Path $DesktopPath "1_啟動 SkillLab 課程面板.lnk"
            New-DesktopShortcut `
                -ShortcutPath $lnk1 `
                -TargetPath $launcherPanel `
                -WorkingDirectory $WorkspacePath `
                -IconLocation "$VenvPythonPath,0" `
                -Description "啟動 SkillLab 圖形課程面板（workshop_menu.py）"
            Write-Ok "已建立桌面捷徑：$lnk1"

            $lnk3 = Join-Path $DesktopPath "3_開啟 課程終端機.lnk"
            New-DesktopShortcut `
                -ShortcutPath $lnk3 `
                -TargetPath $launcherTerminal `
                -WorkingDirectory $WorkspacePath `
                -IconLocation "powershell.exe,0" `
                -Description "開啟設定好 uv 環境的終端機"
            Write-Ok "已建立桌面捷徑：$lnk3"
        }
        catch {
            Write-Warn "教室電腦限制建立桌面 .lnk 捷徑（$($_.Exception.Message)），請直接開啟 $RootDir 雙擊 .bat 啟動器！"
        }
    }
    else {
        Write-Warn "找不到桌面資料夾，略過建立桌面捷徑（可直接雙擊 $RootDir 內的 .bat）。"
    }
}

function Register-ArduinoLauncherAndShortcut {
    param(
        [string]$RootDir,
        [string]$ArduinoIdeExePath,
        [string]$ArduinoCliYamlPath,
        [string]$ArduinoUserDirPath,
        [string]$DesktopPath
    )
    if ([string]::IsNullOrWhiteSpace($ArduinoIdeExePath)) {
        return
    }

    $launcherArduino = Join-Path $RootDir "2_Arduino_IDE.bat"
    $boardCheckDir   = Join-Path $ArduinoUserDirPath "board_check"
    $boardCheckIno   = Join-Path $boardCheckDir "board_check.ino"

    $batArduinoContent = @"
@echo off
setlocal
if not exist "%USERPROFILE%\.arduinoIDE" mkdir "%USERPROFILE%\.arduinoIDE"
if exist "$ArduinoCliYamlPath" copy /y "$ArduinoCliYamlPath" "%USERPROFILE%\.arduinoIDE\arduino-cli.yaml" >nul
start "" "$ArduinoIdeExePath" "$boardCheckIno"
exit /b 0
"@
    Write-AsciiFile -Path $launcherArduino -Content $batArduinoContent
    Write-Ok "已建立：$launcherArduino"

    if (-not [string]::IsNullOrWhiteSpace($DesktopPath) -and (Test-Path -LiteralPath $DesktopPath)) {
        try {
            $lnk2 = Join-Path $DesktopPath "2_開啟 Arduino IDE.lnk"
            New-DesktopShortcut `
                -ShortcutPath $lnk2 `
                -TargetPath $launcherArduino `
                -WorkingDirectory $boardCheckDir `
                -IconLocation "$ArduinoIdeExePath,0" `
                -Description "開啟 Arduino IDE 並載入 board_check.ino"
            Write-Ok "已建立桌面捷徑：$lnk2"
        }
        catch {
            Write-Warn "無法建立 Arduino IDE 桌面捷徑（$($_.Exception.Message)），可直接雙擊 $launcherArduino。"
        }
    }
}

# 確保腳本工作目錄存在，並自動解除 Windows 下載封鎖（Mark-of-the-Web）
Ensure-Directory $ScriptDir
Unblock-DirectoryFiles $ScriptDir

$DesktopDir = [Environment]::GetFolderPath("Desktop")

# ==============================================================================
# Step 0｜智慧選擇抗還原磁碟與目錄檢查
# ==============================================================================
Write-Step "Step 0｜智慧選擇安裝磁碟與環境檢查"

if (-not [Environment]::Is64BitOperatingSystem) {
    Write-Warn "偵測到 32-bit Windows，部分官方工具（uv / Arduino IDE 2）僅支援 64-bit。"
}

if ([string]::IsNullOrWhiteSpace($Root)) {
    $minBytes = if ($SkipArduino) { 2GB } else { 8GB }
    $minGBLabel = if ($SkipArduino) { "2 GB" } else { "8 GB" }
    $useD = $false

    try {
        $dDrive = New-Object System.IO.DriveInfo("D")
        if ($dDrive.IsReady -and $dDrive.DriveType -eq [System.IO.DriveType]::Fixed) {
            $freeGB = [Math]::Round($dDrive.AvailableFreeSpace / 1GB, 2)
            $writable = (Test-DirectoryWritable "D:\") -or (Test-DirectoryWritable "D:\SkillLab")
            if ($writable -and $dDrive.AvailableFreeSpace -ge $minBytes) {
                $useD = $true
                Write-Ok "偵測到本機固定 D:\ 槽（剩餘 ${freeGB} GB >= ${minGBLabel} 且可寫入），優先選用抗還原路徑 D:\SkillLab"
            }
            else {
                Write-Info "D:\ 槽不符合條件（可寫入=$writable，剩餘=${freeGB} GB，需求=${minGBLabel}），改用 C:\SkillLab"
            }
        }
        else {
            Write-Info "未偵測到可用固定硬碟 D:\，改用 C:\SkillLab"
        }
    }
    catch {
        Write-Info "檢查 D:\ 槽時發生例外，改用 C:\SkillLab"
    }

    if ($useD) {
        $Root = "D:\SkillLab"
    }
    else {
        $Root = "C:\SkillLab"
    }
}

$Root = $Root.Trim().TrimEnd('\', '/')
Assert-ValidRootPath $Root

$ToolsDir            = Join-Path $Root ".tools"
$DownloadsDir        = Join-Path $ToolsDir "_downloads"
$TmpDir              = Join-Path $ToolsDir "_tmp"
$UvDir               = Join-Path $ToolsDir "uv"
$UvPythonDir         = Join-Path $ToolsDir "python"
$UvCacheDir          = Join-Path $ToolsDir "uv-cache"
$ArduinoCliDir       = Join-Path $ToolsDir "arduino-cli"
$ArduinoIdeDir       = Join-Path $ToolsDir "arduino-ide"
$ArduinoDataDir      = Join-Path $ToolsDir "arduino-data"
$ArduinoDownloadsDir = Join-Path $ToolsDir "arduino-downloads"
$WorkspaceDir        = Join-Path $Root "workspace"
$ArduinoUserDir      = Join-Path $WorkspaceDir "arduino"

$AlreadyHasRoot = Test-Path -LiteralPath $Root
if ($AlreadyHasRoot) {
    Write-Ok "偵測到既有目錄 $Root（若剛經歷 C 槽重開機還原，將跳過已存在工具並秒速修復捷徑與設定！）"
}
else {
    Write-Info "目標安裝路徑：$Root"
}

Ensure-Directory $Root
Ensure-Directory $ToolsDir
Ensure-Directory $DownloadsDir
Ensure-Directory $WorkspaceDir

# ==============================================================================
# Step 1｜安裝 uv + Python 3.13 + 課程套件（全集中於 <Root>\.tools）
# ==============================================================================
Write-Step "Step 1｜安裝 uv + Python 3.13 + OpenCV / Requests / PySerial"

$env:UV_INSTALL_DIR        = $UvDir
$env:UV_PYTHON_INSTALL_DIR = $UvPythonDir
$env:UV_CACHE_DIR          = $UvCacheDir
$env:UV_MANAGED_PYTHON     = "1"

$UvExe = Join-Path $UvDir "uv.exe"
if (-not (Test-Path -LiteralPath $UvExe)) {
    $uvZipDest = Join-Path $DownloadsDir $ZipUv
    Write-Info "取得並解壓縮 uv 到 $UvDir ..."
    Expand-CachedOrDownloadZip -FileName $ZipUv -Url $UrlUv -DestZipPath $uvZipDest -ExtractDir $UvDir

    if (-not (Test-Path -LiteralPath $UvExe)) {
        $foundUv = Get-ChildItem -LiteralPath $UvDir -Filter "uv.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($null -eq $foundUv) {
            throw "解壓縮後找不到 uv.exe：$UvDir"
        }
        Get-ChildItem -LiteralPath $foundUv.DirectoryName -Filter "*.exe" | ForEach-Object {
            Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $UvDir $_.Name) -Force
        }
    }
    Write-Ok "uv 已就緒：$UvExe"
}
else {
    Write-Ok "uv.exe 已存在，略過下載。"
}

$VenvPython = Join-PathParts $WorkspaceDir @(".venv", "Scripts", "python.exe")
$PythonReady = $false

if (Test-Path -LiteralPath $VenvPython) {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $VenvPython -c "import cv2, requests, serial" 2>$null
        if ($LASTEXITCODE -eq 0) {
            $PythonReady = $true
        }
    }
    finally {
        $ErrorActionPreference = $prevEap
    }
}

if ($PythonReady) {
    Write-Ok "偵測到 Python 3.13 與課程套件（cv2 / requests / serial）已完整就緒，秒速略過！"
}
else {
    $pythonToolsTar = Join-Path $OfflineCacheDir "python-tools.tar.gz"
    $existingPy313 = if (Test-Path -LiteralPath $UvPythonDir) {
        Get-ChildItem -LiteralPath $UvPythonDir -Directory -Filter "cpython-3.13*" -ErrorAction SilentlyContinue | Select-Object -First 1
    } else { $null }

    if (($null -eq $existingPy313) -and (Test-Path -LiteralPath $pythonToolsTar)) {
        Write-Info "偵測到離線快取 python-tools.tar.gz，正在解壓 Python 3.13 與套件快取..."
        try {
            Expand-TarArchive -TarPath $pythonToolsTar -DestDir $ToolsDir
            $existingPy313 = if (Test-Path -LiteralPath $UvPythonDir) {
                Get-ChildItem -LiteralPath $UvPythonDir -Directory -Filter "cpython-3.13*" -ErrorAction SilentlyContinue | Select-Object -First 1
            } else { $null }
            if ($null -ne $existingPy313 -and -not (Test-Path -LiteralPath (Join-Path $existingPy313.FullName "python.exe"))) {
                Remove-Item -LiteralPath $UvPythonDir -Recurse -Force -ErrorAction SilentlyContinue
                $existingPy313 = $null
            }
        }
        catch {
            Write-Warn "離線快取 python-tools.tar.gz 解壓失敗（隨身碟複製可能未完成），改走網路下載安裝..."
            Remove-Item -LiteralPath $UvPythonDir -Recurse -Force -ErrorAction SilentlyContinue
            $existingPy313 = $null
        }
    }

    if ($null -eq $existingPy313) {
        Write-Info "安裝獨立版 Python 3.13 到 $UvPythonDir ..."
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            & $UvExe python install 3.13
            $pyExit = $LASTEXITCODE
        }
        finally {
            $ErrorActionPreference = $prevEap
        }
        if ($pyExit -ne 0) {
            throw "uv python install 3.13 失敗（exit code: $pyExit）"
        }
    }
    else {
        Write-Ok "Python 3.13 已存在：$($existingPy313.Name)"
    }

    $pyprojectPath = Join-Path $WorkspaceDir "pyproject.toml"
    Push-Location $WorkspaceDir
    try {
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            if (-not (Test-Path -LiteralPath $pyprojectPath)) {
                Write-Info "初始化專案 pyproject.toml..."
                & $UvExe init --bare --python 3.13
                if ($LASTEXITCODE -ne 0) {
                    throw "uv init 失敗（exit code: $LASTEXITCODE）"
                }
            }

            Write-Info "固定 Python 版本為 3.13..."
            & $UvExe python pin 3.13
            if ($LASTEXITCODE -ne 0) {
                throw "uv python pin 3.13 失敗（exit code: $LASTEXITCODE）"
            }

            $addedOffline = $false
            if (Test-Path -LiteralPath $pythonToolsTar) {
                Write-Info "嘗試使用離線快取安裝 opencv-python、requests、pyserial..."
                & $UvExe add --managed-python --offline opencv-python requests pyserial
                if ($LASTEXITCODE -eq 0) {
                    $addedOffline = $true
                }
                else {
                    Write-Warn "離線快取不完整，改為連線安裝套件..."
                }
            }

            if (-not $addedOffline) {
                Write-Info "安裝 opencv-python、requests、pyserial..."
                & $UvExe add --managed-python opencv-python requests pyserial
                if ($LASTEXITCODE -ne 0) {
                    throw "uv add 失敗（exit code: $LASTEXITCODE）"
                }
            }
        }
        finally {
            $ErrorActionPreference = $prevEap
        }
    }
    finally {
        Pop-Location
    }

    if (-not (Test-Path -LiteralPath $VenvPython)) {
        throw "找不到虛擬環境 Python：$VenvPython"
    }
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $VenvPython -c "import cv2, requests, serial"
        if ($LASTEXITCODE -ne 0) {
            throw "Python 套件驗證失敗（import cv2, requests, serial）。"
        }
    }
    finally {
        $ErrorActionPreference = $prevEap
    }
    Write-Ok "Python 3.13 與課程套件安裝並驗證完成！"
}

# ==============================================================================
# Step 2｜部署課程程式碼到 <Root>\workspace，並立刻建立課程面板捷徑
# ==============================================================================
Write-Step "Step 2｜部署課程程式碼並搶先建立圖形課程面板捷徑"

$ParentDir     = Split-Path -Path $ScriptDir -Parent
$RepoPythonDir = if (-not [string]::IsNullOrWhiteSpace($ParentDir)) { Join-Path $ParentDir "python" } else { "" }
$RepoEsp32Dir  = if (-not [string]::IsNullOrWhiteSpace($ParentDir)) { Join-Path $ParentDir "esp32cam" } else { "" }

$CoursePyDirA  = Join-Path $CourseCacheDir "python"
$CourseEspDirA = Join-Path $CourseCacheDir "esp32cam"

$SrcPyDir  = ""
$SrcEspDir = ""

if ((Test-Path -LiteralPath (Join-Path $CoursePyDirA "workshop_menu.py")) -and (Test-Path -LiteralPath (Join-Path $CourseEspDirA "color_cam\color_cam.ino"))) {
    $SrcPyDir  = $CoursePyDirA
    $SrcEspDir = $CourseEspDirA
    Write-Info "程式碼來源：同目錄離線包 course_code\"
}
elseif ((Test-Path -LiteralPath (Join-Path $CourseCacheDir "workshop_menu.py")) -and (Test-Path -LiteralPath (Join-Path $CourseCacheDir "color_cam\color_cam.ino"))) {
    $SrcPyDir  = $CourseCacheDir
    $SrcEspDir = $CourseCacheDir
    Write-Info "程式碼來源：同目錄離線包 course_code\"
}
elseif ((-not [string]::IsNullOrWhiteSpace($RepoPythonDir)) -and (Test-Path -LiteralPath (Join-Path $RepoPythonDir "workshop_menu.py")) -and (Test-Path -LiteralPath (Join-Path $RepoEsp32Dir "color_cam\color_cam.ino"))) {
    $SrcPyDir  = $RepoPythonDir
    $SrcEspDir = $RepoEsp32Dir
    Write-Info "程式碼來源：Git 專案目錄（..\python 與 ..\esp32cam）"
}

if (-not [string]::IsNullOrWhiteSpace($SrcPyDir)) {
    foreach ($file in $PythonFiles) {
        $srcFile = Join-Path $SrcPyDir $file
        $dstFile = Join-Path $WorkspaceDir $file
        if (Test-Path -LiteralPath $srcFile) {
            Copy-Item -LiteralPath $srcFile -Destination $dstFile -Force
        }
        elseif (-not [string]::IsNullOrWhiteSpace($RepoRawBase)) {
            $baseUrl = $RepoRawBase.TrimEnd('/')
            Write-Warn "本機缺少 $file，改從 RepoRawBase 補下載..."
            Invoke-DownloadUrl -Url "$baseUrl/python/$file" -OutFile $dstFile
        }
        else {
            Write-Warn "找不到課程檔案：$srcFile"
        }
    }

    foreach ($relSketch in $ArduinoSketches) {
        $srcSketch = Join-Path $SrcEspDir $relSketch
        $dstSketch = Join-Path $ArduinoUserDir $relSketch
        if (Test-Path -LiteralPath $srcSketch) {
            Ensure-Directory (Split-Path -Path $dstSketch -Parent)
            Copy-Item -LiteralPath $srcSketch -Destination $dstSketch -Force
        }
        elseif (-not [string]::IsNullOrWhiteSpace($RepoRawBase)) {
            $baseUrl = $RepoRawBase.TrimEnd('/')
            $urlRel = $relSketch -replace '\\', '/'
            Write-Warn "本機缺少 $relSketch，改從 RepoRawBase 補下載..."
            Ensure-Directory (Split-Path -Path $dstSketch -Parent)
            Invoke-DownloadUrl -Url "$baseUrl/esp32cam/$urlRel" -OutFile $dstSketch
        }
        else {
            Write-Warn "找不到 Arduino 範例：$srcSketch"
        }
    }
    Write-Ok "課程 Python 與 Arduino 程式碼已部署至 $WorkspaceDir"
}
elseif (-not [string]::IsNullOrWhiteSpace($RepoRawBase)) {
    $baseUrl = $RepoRawBase.TrimEnd('/')
    Write-Info "本機找不到 course_code\ 或 ..\python，自動從 GitHub Raw 下載課程程式碼：$baseUrl"
    try {
        foreach ($file in $PythonFiles) {
            Invoke-DownloadUrl -Url "$baseUrl/python/$file" -OutFile (Join-Path $WorkspaceDir $file)
        }
        foreach ($relSketch in $ArduinoSketches) {
            $urlRel = $relSketch -replace '\\', '/'
            $dstSketch = Join-Path $ArduinoUserDir $relSketch
            Ensure-Directory (Split-Path -Path $dstSketch -Parent)
            Invoke-DownloadUrl -Url "$baseUrl/esp32cam/$urlRel" -OutFile $dstSketch
        }
        Write-Ok "已從 GitHub Raw 下載並部署 7 個 Python 檔與 2 個 Arduino 範例。"
    }
    catch {
        $existingMenu = Join-Path $WorkspaceDir "workshop_menu.py"
        $existingIno  = Join-PathParts $ArduinoUserDir @("color_cam", "color_cam.ino")
        if ((Test-Path -LiteralPath $existingMenu) -and (Test-Path -LiteralPath $existingIno)) {
            Write-Warn "GitHub Raw 下載失敗（$($_.Exception.Message)），改沿用 $WorkspaceDir 內既有課程程式碼。"
        }
        else {
            throw
        }
    }
}
else {
    $existingMenu = Join-Path $WorkspaceDir "workshop_menu.py"
    $existingIno  = Join-PathParts $ArduinoUserDir @("color_cam", "color_cam.ino")
    if ((Test-Path -LiteralPath $existingMenu) -and (Test-Path -LiteralPath $existingIno)) {
        Write-Ok "沿用 $WorkspaceDir 內既有課程程式碼。"
    }
    else {
        throw "找不到課程程式碼（course_code\ 或 ..\python 與 ..\esp32cam 皆不存在）。請連同整個 win_setup 資料夾一起複製後再執行。"
    }
}

$ExampleConfigPath = Join-Path $WorkspaceDir "slot.config.example.json"
$ConfigPath        = Join-Path $WorkspaceDir "config.json"
if ((-not (Test-Path -LiteralPath $ConfigPath)) -and (Test-Path -LiteralPath $ExampleConfigPath)) {
    Copy-Item -LiteralPath $ExampleConfigPath -Destination $ConfigPath -Force
    Write-Ok "已自動建立初始設定檔：$ConfigPath"
}

# 提早於 Step 2 立刻寫出 Python 圖形課程面板與終端機啟動器，並建立桌面捷徑
Register-PythonLaunchersAndShortcuts `
    -RootDir $Root `
    -WorkspacePath $WorkspaceDir `
    -UvExePath $UvExe `
    -UvDirPath $UvDir `
    -UvPythonDirPath $UvPythonDir `
    -UvCacheDirPath $UvCacheDir `
    -ArduinoCliDirPath $ArduinoCliDir `
    -VenvPythonPath $VenvPython `
    -DesktopPath $DesktopDir

Write-Ok "桌面已搶先出現「1_啟動 SkillLab 課程面板」與「3_開啟 課程終端機」，等待後續硬體工具期間即可先使用！"

# ==============================================================================
# Step 3｜CH340 USB 驅動免重開機安裝
# ==============================================================================
Write-Step "Step 3｜檢查與安裝 CH340 USB 驅動（免重開機）"

$ch340Installed = $false
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    $pnpOutput = & pnputil.exe /enum-drivers 2>&1 | Out-String
    if ($pnpOutput -match '(?i)ch341|ch34x') {
        $ch340Installed = $true
    }
}
catch {
    $ch340Installed = $false
}
finally {
    $ErrorActionPreference = $prevEap
}

if ($ch340Installed) {
    Write-Ok "CH340 驅動已存在，略過。"
}
else {
    $ch340ZipDest = Join-Path $DownloadsDir $ZipCh340Primary
    $ch340TmpDir  = Join-Path $TmpDir "ch340"
    if (Test-Path -LiteralPath $ch340TmpDir) {
        Remove-Item -LiteralPath $ch340TmpDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    try {
        Expand-CachedOrDownloadZip `
            -FileName $ZipCh340Primary `
            -Url $UrlCh340Primary `
            -DestZipPath $ch340ZipDest `
            -ExtractDir $ch340TmpDir `
            -FallbackUrl $UrlCh340Backup `
            -FallbackFileName $ZipCh340Backup

        $driverExe = Get-ChildItem -LiteralPath $ch340TmpDir -Filter "*.exe" -Recurse -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -match '(?i)CH341SER\.EXE|CH34x_Install.*\.EXE|SETUP\.EXE' } |
            Select-Object -First 1

        if ($null -eq $driverExe) {
            $driverExe = Get-ChildItem -LiteralPath $ch340TmpDir -Filter "*.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        }

        if ($null -eq $driverExe) {
            Write-Warn "驅動壓縮檔內找不到安裝程式，請插上板子確認裝置管理員是否有 COM 埠。"
        }
        else {
            Write-Info "執行靜默安裝（2 秒生效、免重開機）：$($driverExe.Name)"
            try {
                if (Test-IsAdministrator) {
                    $proc = Start-Process -FilePath $driverExe.FullName -ArgumentList "/S" -Wait -PassThru -ErrorAction Stop
                    Write-Ok "CH340 驅動靜默安裝完成（exit code: $($proc.ExitCode)）。"
                }
                else {
                    $proc = Start-Process -FilePath $driverExe.FullName -ArgumentList "/S" -Verb RunAs -Wait -PassThru -ErrorAction Stop
                    Write-Ok "CH340 驅動已透過系統管理員權限安裝完成（exit code: $($proc.ExitCode)）。"
                }
            }
            catch {
                Write-Warn "未安裝驅動（可能取消了 UAC 權限視窗或教室限制權限）。請插上板子確認「裝置管理員 > 連接埠 (COM 和 LPT)」是否有 COM 埠；若教室原本已有驅動可直接忽略。"
            }
        }
    }
    catch {
        Write-Warn "下載或解壓 CH340 驅動時發生狀況（$($_.Exception.Message)）。請插上板子確認裝置管理員是否有 COM 埠，腳本將繼續執行。"
    }
}

# ==============================================================================
# Step 4｜Arduino IDE 2.3.11 免安裝版 + arduino-cli + ESP32 3.3.5 核心
# ==============================================================================
$ArduinoCliExe  = Join-Path $ArduinoCliDir "arduino-cli.exe"
$ArduinoCliYaml = Join-Path $ArduinoCliDir "arduino-cli.yaml"
$UserArduinoDir = Join-Path $env:USERPROFILE ".arduinoIDE"
$UserCliYaml    = Join-Path $UserArduinoDir "arduino-cli.yaml"
$ArduinoIdeExe  = ""

if (-not $SkipArduino) {
    Write-Step "Step 4｜安裝 Arduino IDE 2.3.11 免安裝版 + arduino-cli + ESP32 3.3.5"

    if (-not (Test-Path -LiteralPath $ArduinoCliExe)) {
        $cliZipDest = Join-Path $DownloadsDir $ZipArduinoCli
        Write-Info "取得並解壓縮 arduino-cli 到 $ArduinoCliDir ..."
        Expand-CachedOrDownloadZip -FileName $ZipArduinoCli -Url $UrlArduinoCli -DestZipPath $cliZipDest -ExtractDir $ArduinoCliDir

        if (-not (Test-Path -LiteralPath $ArduinoCliExe)) {
            $foundCli = Get-ChildItem -LiteralPath $ArduinoCliDir -Filter "arduino-cli.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($null -eq $foundCli) {
                throw "解壓縮後找不到 arduino-cli.exe：$ArduinoCliDir"
            }
            Copy-Item -LiteralPath $foundCli.FullName -Destination $ArduinoCliExe -Force
        }
        Write-Ok "arduino-cli 已就緒：$ArduinoCliExe"
    }
    else {
        Write-Ok "arduino-cli.exe 已存在，略過下載。"
    }

    $dataYaml      = $ArduinoDataDir -replace '\\', '/'
    $downloadsYaml = $ArduinoDownloadsDir -replace '\\', '/'
    $userYaml      = $ArduinoUserDir -replace '\\', '/'

    $yamlContent = @"
board_manager:
  additional_urls:
    - https://espressif.github.io/arduino-esp32/package_esp32_index.json
directories:
  data: $dataYaml
  downloads: $downloadsYaml
  user: $userYaml
locale: zh-TW
network:
  connection_timeout: 600s
"@
    Write-Utf8NoBomFile -Path $ArduinoCliYaml -Content $yamlContent
    Write-Utf8NoBomFile -Path $UserCliYaml -Content $yamlContent
    Write-Ok "已寫入 arduino-cli.yaml（含 600s 網路逾時設定）並同步至 $UserCliYaml"

    $Esp32CoreDir   = Join-PathParts $ArduinoDataDir @("packages", "esp32", "hardware", "esp32", "3.3.5")
    $Esp32ReadyFlag = Join-Path $ArduinoDataDir ".esp32_3_3_5_ready"
    if ((Test-Path -LiteralPath $Esp32CoreDir) -and (Test-Path -LiteralPath $Esp32ReadyFlag)) {
        Write-Ok "ESP32 3.3.5 核心與工具鏈已完整就緒，秒速略過！"
    }
    else {
        $arduinoDataTar = Join-Path $OfflineCacheDir "arduino-data.tar.gz"
        if (Test-Path -LiteralPath $arduinoDataTar) {
            Write-Info "偵測到離線包 arduino-data.tar.gz，正在解壓 ESP32 核心到 $ArduinoDataDir ..."
            try {
                Expand-TarArchive -TarPath $arduinoDataTar -DestDir $ArduinoDataDir
            }
            catch {
                Write-Warn "離線包 arduino-data.tar.gz 解壓失敗（隨身碟檔案可能不完整），改走網路下載..."
            }
        }

        if (-not ((Test-Path -LiteralPath $Esp32CoreDir) -and (Test-Path -LiteralPath $Esp32ReadyFlag))) {
            Write-Info "連線下載並安裝 esp32:esp32@3.3.5 核心（含最多 3 次自動續傳重試，請勿關閉視窗）..."
            Invoke-RetryExternalCommand `
                -Executable $ArduinoCliExe `
                -Arguments @("--config-file", $ArduinoCliYaml, "core", "update-index") `
                -ActionLabel "arduino-cli core update-index" `
                -MaxAttempts 3 `
                -DelaySeconds 3

            Invoke-RetryExternalCommand `
                -Executable $ArduinoCliExe `
                -Arguments @("--config-file", $ArduinoCliYaml, "core", "install", "esp32:esp32@3.3.5") `
                -ActionLabel "arduino-cli core install esp32:esp32@3.3.5" `
                -MaxAttempts 3 `
                -DelaySeconds 3

            Write-AsciiFile -Path $Esp32ReadyFlag -Content "ok"
        }
        Write-Ok "ESP32 3.3.5 核心已就緒！"
    }

    $foundIde = if (Test-Path -LiteralPath $ArduinoIdeDir) {
        Get-ChildItem -LiteralPath $ArduinoIdeDir -Filter "Arduino IDE.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    } else { $null }
    if ($null -eq $foundIde) {
        $ideZipDest = Join-Path $DownloadsDir $ZipArduinoIde
        Write-Info "取得並解壓縮 Arduino IDE 2.3.11 免安裝版到 $ArduinoIdeDir ..."
        Expand-CachedOrDownloadZip -FileName $ZipArduinoIde -Url $UrlArduinoIde -DestZipPath $ideZipDest -ExtractDir $ArduinoIdeDir
        $foundIde = if (Test-Path -LiteralPath $ArduinoIdeDir) {
            Get-ChildItem -LiteralPath $ArduinoIdeDir -Filter "Arduino IDE.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        } else { $null }
    }
    else {
        Write-Ok "Arduino IDE 2.3.11 已存在，略過下載與解壓。"
    }

    if ($null -eq $foundIde) {
        throw "找不到 Arduino IDE.exe：$ArduinoIdeDir"
    }
    $ArduinoIdeExe = $foundIde.FullName
    Write-Ok "Arduino IDE 執行檔路徑：$ArduinoIdeExe"

    Register-ArduinoLauncherAndShortcut `
        -RootDir $Root `
        -ArduinoIdeExePath $ArduinoIdeExe `
        -ArduinoCliYamlPath $ArduinoCliYaml `
        -ArduinoUserDirPath $ArduinoUserDir `
        -DesktopPath $DesktopDir
}
else {
    Write-Step "Step 4｜已指定 -SkipArduino，略過 Arduino 安裝"
    if (Test-Path -LiteralPath $ArduinoCliYaml) {
        Ensure-Directory $UserArduinoDir
        Copy-Item -LiteralPath $ArduinoCliYaml -Destination $UserCliYaml -Force
        Write-Ok "已偵測到既有 arduino-cli.yaml，已順便補同步至 $UserCliYaml"
    }
    if (Test-Path -LiteralPath $ArduinoIdeDir) {
        $foundIde = Get-ChildItem -LiteralPath $ArduinoIdeDir -Filter "Arduino IDE.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($null -ne $foundIde) {
            $ArduinoIdeExe = $foundIde.FullName
            Register-ArduinoLauncherAndShortcut `
                -RootDir $Root `
                -ArduinoIdeExePath $ArduinoIdeExe `
                -ArduinoCliYamlPath $ArduinoCliYaml `
                -ArduinoUserDirPath $ArduinoUserDir `
                -DesktopPath $DesktopDir
        }
    }
}

# ==============================================================================
# Step 5｜-MakeCache 離線隨身碟打包模式
# ==============================================================================
if ($MakeCache) {
    Write-Step "Step 5｜打包離線隨身碟快取（offline_cache\ 與 course_code\）"
    Ensure-Directory $OfflineCacheDir
    Ensure-Directory $CourseCacheDir

    # 確保 4 個官方 ZIP 都完整存於 offline_cache\
    $null = Get-CachedOrDownload -FileName $ZipUv -Url $UrlUv -DestPath (Join-Path $DownloadsDir $ZipUv)
    $null = Get-CachedOrDownload -FileName $ZipCh340Primary -Url $UrlCh340Primary -DestPath (Join-Path $DownloadsDir $ZipCh340Primary) -FallbackUrl $UrlCh340Backup -FallbackFileName $ZipCh340Backup
    if (-not $SkipArduino) {
        $null = Get-CachedOrDownload -FileName $ZipArduinoCli -Url $UrlArduinoCli -DestPath (Join-Path $DownloadsDir $ZipArduinoCli)
        $null = Get-CachedOrDownload -FileName $ZipArduinoIde -Url $UrlArduinoIde -DestPath (Join-Path $DownloadsDir $ZipArduinoIde)
    }

    # 複製課程程式碼進 course_code\
    $cachePyOut  = Join-Path $CourseCacheDir "python"
    $cacheEspOut = Join-Path $CourseCacheDir "esp32cam"
    Ensure-Directory $cachePyOut
    Ensure-Directory $cacheEspOut

    foreach ($file in $PythonFiles) {
        $wsFile = Join-Path $WorkspaceDir $file
        if (Test-Path -LiteralPath $wsFile) {
            Copy-Item -LiteralPath $wsFile -Destination (Join-Path $cachePyOut $file) -Force
        }
    }
    foreach ($relSketch in $ArduinoSketches) {
        $wsSketch = Join-Path $ArduinoUserDir $relSketch
        if (Test-Path -LiteralPath $wsSketch) {
            $outSketch = Join-Path $cacheEspOut $relSketch
            Ensure-Directory (Split-Path -Path $outSketch -Parent)
            Copy-Item -LiteralPath $wsSketch -Destination $outSketch -Force
        }
    }
    Write-Ok "已將課程程式碼複製至 $CourseCacheDir"

    $tarCmd = Get-Command "tar.exe" -ErrorAction SilentlyContinue
    if ($null -eq $tarCmd) {
        throw "打包 .tar 需要 Windows 內建 tar.exe，但系統找不到。"
    }

    # 打包 Python 3.13 + uv-cache -> offline_cache\python-tools.tar.gz
    if ((Test-Path -LiteralPath $UvPythonDir) -and (Test-Path -LiteralPath $UvCacheDir)) {
        $pyTar    = Join-Path $OfflineCacheDir "python-tools.tar.gz"
        $pyTarTmp = $pyTar + ".tmp"
        if (Test-Path -LiteralPath $pyTarTmp) { Remove-Item -LiteralPath $pyTarTmp -Force }
        Write-Info "正在壓縮打包 Python 3.13 與套件快取為 python-tools.tar.gz..."
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            & tar.exe -czf $pyTarTmp -C $ToolsDir "python" "uv-cache"
            $pyTarExit = $LASTEXITCODE
        }
        finally {
            $ErrorActionPreference = $prevEap
        }
        if ($pyTarExit -ne 0) {
            throw "打包 python-tools.tar.gz 失敗（exit code: $pyTarExit）"
        }
        Move-Item -LiteralPath $pyTarTmp -Destination $pyTar -Force
        Write-Ok "已完成：$pyTar"
    }

    # 打包 .tools\arduino-data -> offline_cache\arduino-data.tar.gz（gzip 壓縮至 ~1.4GB，相容 FAT32 隨身碟 4GB 單檔上限）
    if ((-not $SkipArduino) -and (Test-Path -LiteralPath $ArduinoDataDir)) {
        $ardTar    = Join-Path $OfflineCacheDir "arduino-data.tar.gz"
        $ardTarTmp = $ardTar + ".tmp"
        if (Test-Path -LiteralPath $ardTarTmp) { Remove-Item -LiteralPath $ardTarTmp -Force }
        Write-Info "正在壓縮打包 ESP32 核心為單一 arduino-data.tar.gz（壓縮後約 1.4GB，相容 FAT32 隨身碟且免小檔卡頓）..."
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            & tar.exe -czf $ardTarTmp -C $ArduinoDataDir "."
            $ardTarExit = $LASTEXITCODE
        }
        finally {
            $ErrorActionPreference = $prevEap
        }
        if ($ardTarExit -ne 0) {
            throw "打包 arduino-data.tar.gz 失敗（exit code: $ardTarExit）"
        }
        Move-Item -LiteralPath $ardTarTmp -Destination $ardTar -Force
        Write-Ok "已完成：$ardTar"
    }
}

# ==============================================================================
# 完成摘要
# ==============================================================================
$shortcutSummary = if (-not [string]::IsNullOrWhiteSpace($ArduinoIdeExe)) {
    "1_啟動 SkillLab 課程面板 / 2_開啟 Arduino IDE / 3_開啟 課程終端機"
}
else {
    "1_啟動 SkillLab 課程面板 / 3_開啟 課程終端機"
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host "  SkillLab Windows 環境部署完成！" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
Write-Host "  安裝根目錄 : $Root" -ForegroundColor Green
Write-Host "  課程工作區 : $WorkspaceDir" -ForegroundColor Green
Write-Host "  桌面捷徑   : $shortcutSummary" -ForegroundColor Green
if ($MakeCache) {
    Write-Host "  離線隨身碟 : 請將整個 win_setup 資料夾複製到隨身碟帶去教室！" -ForegroundColor Green
}
Write-Host "============================================================" -ForegroundColor Green
