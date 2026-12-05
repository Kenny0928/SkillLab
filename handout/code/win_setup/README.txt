====================================================================
  SkillLab Windows 教室環境一鍵部署 — 老師課前與現場速查指南
====================================================================

一、檔案說明（win_setup 資料夾）
--------------------------------------------------------------------
  install_win.bat          學生／助教雙擊執行：完整一鍵安裝
                           （Python 3.13 + 課程套件 + CH340 + Arduino IDE 2.3.11 + ESP32 3.3.5）
  install_python_only.bat  30 秒極速版：略過 Arduino，僅裝／修復 Python 環境
  make_usb_cache.bat       老師課前製作隨身碟離線包（建立 offline_cache\ 與 course_code\）
  pack_student_zip.py      老師課前一鍵打包學生下載用 SkillLab_WinSetup.zip
  install_win.ps1          核心 PowerShell 安裝腳本（Windows PowerShell 5.1 相容）
  README.txt               本速查說明
  update_win.bat           已安裝過的電腦用：只更新課程程式，不重裝 Python／Arduino
                           （舊檔備份到 workspace\_backup\，config.json、color.json 不動）
  update_win.ps1           更新腳本本體（update_win.bat 會呼叫它）


二、一上課請學生怎麼跑最順？（三種發放方式比較）
--------------------------------------------------------------------
  【方式 A：隨身碟離線包（最穩、最快，25 台免搶網路，強烈推薦）】
    1. 課前找一台有穩定網路的 Windows 電腦，雙擊 make_usb_cache.bat。
    2. 腳本會自動完成安裝並把以下內容打包進 win_setup 資料夾內：
       - offline_cache\uv-x86_64-pc-windows-msvc.zip
       - offline_cache\arduino-cli_1.6.0_Windows_64bit.zip
       - offline_cache\arduino-ide_2.3.11_Windows_64bit.zip
       - offline_cache\CH341SER_WINDOWS.zip
       - offline_cache\python-tools.tar.gz（含 Python 3.13 與套件快取）
       - offline_cache\arduino-data.tar.gz（含 ESP32 3.3.5 核心，壓縮約 1.4GB 相容 FAT32）
       - course_code\（所有 Python 與 ESP32-CAM 課程程式碼）
    3. 準備 2~4 支隨身碟複製整個 win_setup 資料夾，教室分組同時插上，
       複製到桌面或直接雙擊 install_win.bat（1~2 分鐘內完工，免搶頻寬！）。
       ※ 若隨身碟某個 .zip 複製不完整導致解壓失敗，腳本會自動刪除損壞檔並改由網路重抓。

  【方式 B：下載單一 ZIP 包（無隨身碟時，透過教室網頁／雲端硬碟發放）】
    1. 老師課前執行 python3 pack_student_zip.py，產生 SkillLab_WinSetup.zip
       （內含 win_setup\ 與 course_code\）。
    2. 請學生下載後「右鍵 → 解壓縮全部」，再雙擊 install_win.bat。
    3. 【未解壓防呆】：若八年級生忘記解壓、直接在 ZIP 視窗裡雙擊 install_win.bat，
       腳本不會死掉，會自動從 GitHub 下載 install_win.ps1 並接續抓回全部課程檔案！
    4. 【第 1 分鐘即可開玩】：Step 2（約 35 秒）一完成，桌面就會搶先出現
       「1_啟動 SkillLab 課程面板」與「3_開啟 課程終端機」，學生在等待 Arduino
       下載安裝期間就能先打開圖形課程面板操作！

  【方式 C：一行 PowerShell 指令（免下載任何檔案，有網路即可）】
    請學生打開 PowerShell，貼上並執行以下這一行：
      irm https://raw.githubusercontent.com/Kenny0928/SkillLab/main/handout/code/win_setup/install_win.ps1 | iex
    腳本會自動從 GitHub Raw 下載 7 個 Python 檔與 2 個 .ino 檔並完成所有安裝。


三、抗還原設計與高併發網路保護
--------------------------------------------------------------------
  - 智慧選碟：優先安裝至 D:\SkillLab（若 D:\ 為本機固定硬碟、可寫且剩餘 >= 8GB），
    避開 C 槽重開機還原卡，也避開中文使用者名稱與 OneDrive 桌面造成的 ESP32 編譯錯誤。
  - 自動解封鎖：啟動時與每次解壓後自動執行 Unblock-File，避免出現 Windows 安全性警告。
  - 教室搶頻寬保護：arduino-cli.yaml 預設套用 network.connection_timeout: 600s，
    且 core update-index / core install 皆內建最多 3 次自動重試與續傳。


四、學生電腦當機／重開機（C 槽被還原）後 10 秒救援法
--------------------------------------------------------------------
  【情況 A：電腦有 D 槽，原本裝在 D:\SkillLab】
    D 槽通常不會被還原卡清空！重開機後只需：
    - 方法 1（最快）：開檔案總管進 D:\SkillLab，雙擊 1_Course_Panel.bat
      或 2_Arduino_IDE.bat（2_Arduino_IDE.bat 會自動救回
      %USERPROFILE%\.arduinoIDE\arduino-cli.yaml 設定）。
    - 方法 2（完整補回桌面捷徑與 CH340 驅動）：雙擊 install_win.bat（或貼一行指令），
      腳本會偵測 D:\SkillLab 已存在，秒速跳過 Python 與 ESP32 大檔，只補裝驅動、
      arduino-cli.yaml 與桌面 3 個中文捷徑，約 10 秒滿血復活！

  【情況 B：電腦只有 C 槽，整個 C:\SkillLab 被還原洗掉】
    - 若只想先跑 Python 課程面板與影像辨識：雙擊 install_python_only.bat（約 30 秒完成）。
    - 若需要完整重裝：雙擊 install_win.bat（有 offline_cache 離線包約 1~2 分鐘）。


五、現場常見排錯（FAQ）
--------------------------------------------------------------------
  Q1. 桌面出現哪三個捷徑？
      - 1_啟動 SkillLab 課程面板：執行 workshop_menu.py 圖形控制台（含設定與一鍵開 .ino）
      - 2_開啟 Arduino IDE：自動同步 ESP32 設定並預設開啟 board_check.ino
      - 3_開啟 課程終端機：開啟已設好 uv 與 PATH 的 PowerShell 在 workspace\

  Q2. 出現「UAC 使用者帳戶控制」視窗時怎麼辦？
      那是 CH340 USB 序列埠驅動安裝程式（CH341SER.EXE /S），請點「是」。
      若教室帳號無權限或不小心按到取消，腳本仍會繼續完成其他安裝；請先插上
      ESP32-CAM 檢查「裝置管理員 > 連接埠 (COM 和 LPT)」是否已有 USB-SERIAL CH340
      （許多學校電腦原本已內建驅動）。

  Q3. 遇到路徑有空白或中文字導致錯誤？
      本腳本強制只安裝到全英文無空白路徑（預設 D:\SkillLab 或 C:\SkillLab）。
      若手動指定 -Root，請勿包含空白或中文（例如：install_win.bat -Root D:\Lab）。

  Q4. Windows 內建防毒 / SmartScreen 彈出「Windows 已保護您的電腦」？
      請點「其他資訊」→「仍要執行」。
====================================================================

六、已經裝好的電腦怎麼更新課程程式？
--------------------------------------------------------------------
  方式 1：下載 SkillLab_Update.zip → 右鍵「解壓縮全部」→ 雙擊 update_win.bat
  方式 2：開 PowerShell 貼上一行：
    irm https://raw.githubusercontent.com/Kenny0928/SkillLab/main/handout/code/win_setup/update_win.ps1 | iex
  方式 3：隨身碟 win_setup 資料夾（含 course_code\）裡直接雙擊 update_win.bat，免網路
  老師課前重新產生更新包：python3 pack_student_zip.py --update --output ../SkillLab_Update.zip
