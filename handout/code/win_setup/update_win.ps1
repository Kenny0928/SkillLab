#Requires -Version 5.1
<#
.SYNOPSIS
    SkillLab 課程程式一鍵更新：只換課程程式碼（Python 與 Arduino 範例），不重裝 Python、Arduino 或驅動。
.DESCRIPTION
    1. 找到已經安裝好的 D:\SkillLab 或 C:\SkillLab（或用 -Root 指定）。
    2. 取得新版程式：同資料夾的 course_code\ → Git 專案目錄 → GitHub 下載（依序嘗試）。
    3. 全部下載成功才動手：舊檔先備份到 workspace\_backup\<時間>\，再換上新檔。
    4. config.json、color.json 這些學生自己的設定不會被覆蓋。
.PARAMETER Root
    指定安裝根目錄（預設自動尋找 D:\SkillLab、C:\SkillLab）。
.PARAMETER Quiet
    結束時不等待按鍵。
#>
[CmdletBinding()]
param(
    [string]$Root = "",
    [switch]$Quiet
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$RepoRawBase = "https://raw.githubusercontent.com/Kenny0928/SkillLab/main/handout/code"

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

function Write-Step([string]$Text) { Write-Host ""; Write-Host "== $Text ==" -ForegroundColor Cyan }
function Write-Info([string]$Text) { Write-Host "[INFO] $Text" }
function Write-Ok([string]$Text)   { Write-Host "[OK]   $Text" -ForegroundColor Green }
function Write-Warn([string]$Text) { Write-Host "[WARN] $Text" -ForegroundColor Yellow }

function Finish([int]$Code) {
    if (-not $Quiet) {
        Write-Host ""
        Read-Host "按 Enter 關閉視窗" | Out-Null
    }
    exit $Code
}

function Download-File([string]$Url, [string]$OutFile) {
    # 加上時間參數，避免拿到 GitHub 幾分鐘前的快取
    $sep = if ($Url.Contains("?")) { "&" } else { "?" }
    $full = "$Url${sep}t=$([DateTime]::UtcNow.Ticks)"
    for ($i = 1; $i -le 3; $i++) {
        try {
            Invoke-WebRequest -Uri $full -OutFile $OutFile -UseBasicParsing -TimeoutSec 60
            if ((Get-Item -LiteralPath $OutFile).Length -gt 0) { return }
        }
        catch {
            if ($i -eq 3) { throw "下載失敗：$Url（$($_.Exception.Message)）" }
            Start-Sleep -Seconds 2
        }
    }
    throw "下載到的檔案是空的：$Url"
}

try {
    Write-Host "============================================================"
    Write-Host "  SkillLab 課程程式一鍵更新（不用重新安裝）"
    Write-Host "============================================================"

    # ---------- 1. 找到已安裝的位置 ----------
    Write-Step "1. 尋找已安裝的 SkillLab"
    $candidates = @()
    if (-not [string]::IsNullOrWhiteSpace($Root)) {
        $candidates = @($Root)
    }
    else {
        $candidates = @("D:\SkillLab", "C:\SkillLab")
    }
    $found = @()
    foreach ($c in $candidates) {
        $menu = Join-Path $c "workspace\workshop_menu.py"
        if (Test-Path -LiteralPath $menu) {
            $found += [pscustomobject]@{ Root = $c; Time = (Get-Item -LiteralPath $menu).LastWriteTime }
        }
    }
    if ($found.Count -eq 0) {
        Write-Warn "找不到已安裝的 SkillLab（找過：$($candidates -join '、')）。"
        Write-Warn "這台電腦還沒安裝過：請改執行 install_win.bat 完整安裝。"
        Finish 2
    }
    $Root = ($found | Sort-Object Time -Descending | Select-Object -First 1).Root
    $WorkspaceDir   = Join-Path $Root "workspace"
    $ArduinoUserDir = Join-Path $WorkspaceDir "arduino"
    Write-Ok "安裝位置：$Root"

    # ---------- 2. 準備新版程式（先放暫存區，全部到齊才換） ----------
    Write-Step "2. 取得新版課程程式"
    $ScriptDir = $PSScriptRoot
    $SrcPyDir = ""
    $SrcEspDir = ""
    if (-not [string]::IsNullOrWhiteSpace($ScriptDir)) {
        $cc = Join-Path $ScriptDir "course_code"
        $parent = Split-Path -Path $ScriptDir -Parent
        if ((Test-Path -LiteralPath (Join-Path $cc "python\workshop_menu.py")) -and (Test-Path -LiteralPath (Join-Path $cc "esp32cam\color_cam\color_cam.ino"))) {
            $SrcPyDir = Join-Path $cc "python"
            $SrcEspDir = Join-Path $cc "esp32cam"
            Write-Info "來源：同資料夾的 course_code\"
        }
        elseif ((Test-Path -LiteralPath (Join-Path $parent "python\workshop_menu.py")) -and (Test-Path -LiteralPath (Join-Path $parent "esp32cam\color_cam\color_cam.ino"))) {
            $SrcPyDir = Join-Path $parent "python"
            $SrcEspDir = Join-Path $parent "esp32cam"
            Write-Info "來源：Git 專案目錄"
        }
    }

    $TempBase = if (-not [string]::IsNullOrWhiteSpace($env:TEMP)) { $env:TEMP } else { [System.IO.Path]::GetTempPath() }
    $Stage = Join-Path $TempBase ("SkillLab_Update_" + [DateTime]::Now.ToString("yyyyMMdd_HHmmss"))
    New-Item -ItemType Directory -Path (Join-Path $Stage "python") -Force | Out-Null

    $total = $PythonFiles.Count + $ArduinoSketches.Count
    $n = 0
    foreach ($file in $PythonFiles) {
        $n++
        $dst = Join-Path $Stage "python\$file"
        if ($SrcPyDir -ne "" -and (Test-Path -LiteralPath (Join-Path $SrcPyDir $file))) {
            Copy-Item -LiteralPath (Join-Path $SrcPyDir $file) -Destination $dst -Force
        }
        else {
            Write-Info "($n/$total) 下載 $file"
            Download-File "$RepoRawBase/python/$file" $dst
        }
    }
    foreach ($rel in $ArduinoSketches) {
        $n++
        $dst = Join-Path $Stage "arduino\$rel"
        New-Item -ItemType Directory -Path (Split-Path -Path $dst -Parent) -Force | Out-Null
        if ($SrcEspDir -ne "" -and (Test-Path -LiteralPath (Join-Path $SrcEspDir $rel))) {
            Copy-Item -LiteralPath (Join-Path $SrcEspDir $rel) -Destination $dst -Force
        }
        else {
            $urlRel = $rel -replace '\\', '/'
            Write-Info "($n/$total) 下載 $urlRel"
            Download-File "$RepoRawBase/esp32cam/$urlRel" $dst
        }
    }
    Write-Ok "新版程式已到齊（$total 個檔案）"

    # ---------- 3. 備份舊檔並換上新檔 ----------
    Write-Step "3. 備份舊檔並更新"
    $Backup = Join-Path $WorkspaceDir ("_backup\" + [DateTime]::Now.ToString("yyyyMMdd_HHmmss"))
    New-Item -ItemType Directory -Path $Backup -Force | Out-Null
    $changed = 0
    foreach ($file in $PythonFiles) {
        $new = Join-Path $Stage "python\$file"
        $old = Join-Path $WorkspaceDir $file
        if (Test-Path -LiteralPath $old) {
            if ((Get-FileHash -LiteralPath $old).Hash -eq (Get-FileHash -LiteralPath $new).Hash) { continue }
            Copy-Item -LiteralPath $old -Destination (Join-Path $Backup $file) -Force
        }
        Copy-Item -LiteralPath $new -Destination $old -Force
        Write-Info "已更新 $file"
        $changed++
    }
    foreach ($rel in $ArduinoSketches) {
        $new = Join-Path $Stage "arduino\$rel"
        $old = Join-Path $ArduinoUserDir $rel
        New-Item -ItemType Directory -Path (Split-Path -Path $old -Parent) -Force | Out-Null
        if (Test-Path -LiteralPath $old) {
            if ((Get-FileHash -LiteralPath $old).Hash -eq (Get-FileHash -LiteralPath $new).Hash) { continue }
            $bk = Join-Path $Backup ("arduino\" + $rel)
            New-Item -ItemType Directory -Path (Split-Path -Path $bk -Parent) -Force | Out-Null
            Copy-Item -LiteralPath $old -Destination $bk -Force
        }
        Copy-Item -LiteralPath $new -Destination $old -Force
        Write-Info "已更新 $rel"
        $changed++
    }
    Remove-Item -LiteralPath $Stage -Recurse -Force -ErrorAction SilentlyContinue
    if ($changed -eq 0) {
        Remove-Item -LiteralPath $Backup -Recurse -Force -ErrorAction SilentlyContinue
        Write-Ok "已經是最新版，沒有需要更新的檔案。"
    }
    else {
        Write-Ok "更新了 $changed 個檔案；舊檔備份在 $Backup"
    }
    Set-Content -LiteralPath (Join-Path $WorkspaceDir "UPDATED.txt") -Value ("updated " + [DateTime]::Now.ToString("yyyy-MM-dd HH:mm:ss")) -Encoding ASCII

    # ---------- 4. 確認 USB 模式要用的 pyserial ----------
    Write-Step "4. 檢查 Python 套件"
    $VenvPython = Join-Path $WorkspaceDir ".venv\Scripts\python.exe"
    $ErrorActionPreference = "Continue"  # 原生程式寫到 stderr 不算錯誤
    if (Test-Path -LiteralPath $VenvPython) {
        & $VenvPython -c "import serial, cv2, requests" 2>$null
        if ($LASTEXITCODE -eq 0) {
            Write-Ok "opencv、requests、pyserial 都在"
        }
        else {
            $UvExe = Join-Path $Root ".tools\uv\uv.exe"
            if (Test-Path -LiteralPath $UvExe) {
                Write-Info "補裝 pyserial..."
                $env:UV_PYTHON_INSTALL_DIR = Join-Path $Root ".tools\python"
                $env:UV_CACHE_DIR = Join-Path $Root ".tools\uv-cache"
                Push-Location $WorkspaceDir
                try { & $UvExe add --managed-python pyserial } finally { Pop-Location }
            }
            else {
                Write-Warn "缺少套件，也找不到 uv：請執行 install_python_only.bat 修復"
            }
        }
    }
    else {
        Write-Warn "找不到虛擬環境 $VenvPython：請執行 install_python_only.bat 修復"
    }

    $ErrorActionPreference = "Stop"
    Write-Host ""
    Write-Host "============================================================" -ForegroundColor Green
    Write-Host "  更新完成！接下來：" -ForegroundColor Green
    Write-Host "  1. 課程面板如果開著，先關掉再重新開啟。"
    Write-Host "  2. 用面板第 1 區「開啟範例 2：色彩相機」重新燒錄 color_cam。"
    Write-Host "  3. 燒完關掉 Arduino 的序列埠監控視窗，按面板的「ESP32-CAM（USB）」。"
    Write-Host "============================================================" -ForegroundColor Green
    Finish 0
}
catch {
    Write-Host ""
    Write-Host "[ERROR] $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "錯誤發生在第 3 步之前就不會改動已安裝的檔案；第 3 步之後的舊檔備份在 workspace\_backup\。請截圖給老師或助教。" -ForegroundColor Red
    Finish 1
}
