"""
八年級免寫程式互動啟動面板（Tkinter GUI 與終端機雙模式）
執行：uv run workshop_menu.py
選項：
  --cli  改用終端機文字選單（無圖形介面環境會自動退回）
啟動時若同資料夾還沒有 config.json，會自動從 slot.config.example.json 複製建立。
"""

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import requests

from color_camera import (
    CameraError,
    SerialCam,
    camera_base,
    camera_control,
    camera_status,
    find_usb_ports,
    is_esp32_source,
    is_serial_source,
)
from color_slot import GMAIL_PLACEHOLDERS, gmail_settings, send_gmail

try:
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, ttk

    TK_AVAILABLE = True
    TK_TCL_ERROR = tk.TclError
except Exception:
    tk = None
    ttk = None
    messagebox = None
    scrolledtext = None
    TK_AVAILABLE = False
    TK_TCL_ERROR = Exception

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
EXAMPLE_CONFIG_PATH = BASE_DIR / "slot.config.example.json"
COLOR_PATH = BASE_DIR / "color.json"

FILE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".mp4", ".avi", ".mov", ".mkv"}
NAME_PATTERN = re.compile(r"^[A-Za-z0-9_]+$")
DEFAULT_COLOR_CHOICES = ["yellow", "pink", "green", "blue", "orange"]
NO_PROXY = {"http": None, "https": None}

# SkillLab 配色與平台字型
BG_MAIN = "#F7F6F2"
BG_CARD = "#FFFFFF"
BORDER_CARD = "#DDD9D0"
TEXT_MAIN = "#1F1E1B"
TEXT_MUTED = "#5C5952"
ACCENT_PRIMARY = "#C84B31"
ACCENT_PRIMARY_HOVER = "#AE3E27"
ACCENT_GREEN = "#2E6F40"
ACCENT_GREEN_HOVER = "#245732"
ACCENT_STOP = "#991B1B"
ACCENT_STOP_HOVER = "#7F1D1D"
BTN_SEC_BG = "#EFECE6"
BTN_SEC_HOVER = "#E4E0D8"
BTN_SEC_BORDER = "#CFCAC0"
STATUS_OK = "#166534"
STATUS_ERR = "#B91C1C"


def get_ui_fonts():
    if sys.platform == "win32":
        family, size = "Microsoft JhengHei UI", 10
        mono = ("Consolas", 9)
    elif sys.platform == "darwin":
        family, size = "PingFang TC", 12
        mono = ("Menlo", 11)
    else:
        family, size = "Noto Sans CJK TC", 10
        mono = ("DejaVu Sans Mono", 9)
    return {
        "normal": (family, size),
        "bold": (family, size, "bold"),
        "title": (family, size + 1, "bold"),
        "small": (family, max(9, size - 1)),
        "mono": mono,
    }


def ensure_config():
    """若同資料夾還沒有 config.json，自動從 slot.config.example.json 複製一份。"""
    if CONFIG_PATH.exists():
        return
    if EXAMPLE_CONFIG_PATH.exists():
        shutil.copyfile(EXAMPLE_CONFIG_PATH, CONFIG_PATH)
        print(f"首次啟動：已從 {EXAMPLE_CONFIG_PATH.name} 建立 {CONFIG_PATH.name}。")
    else:
        default_data = {
            "slot": {
                "team": "Team 01",
                "source": "0",
                "min_area": 800,
                "denoise": 5,
                "confirm_frames": 3,
                "timeout_seconds": 10,
                "cooldown_seconds": 30,
                "sound": True,
                "siren": True,
                "slots": [
                    {"label": "Left", "color": "yellow", "box": [0.06, 0.22, 0.40, 0.58]},
                    {"label": "Right", "color": "pink", "box": [0.54, 0.22, 0.40, 0.58]},
                ],
            },
            "gmail": dict(GMAIL_PLACEHOLDERS),
        }
        CONFIG_PATH.write_text(json.dumps(default_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"首次啟動：已建立預設 {CONFIG_PATH.name}。")


def load_config() -> dict:
    ensure_config()
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise SystemExit(f"{CONFIG_PATH} 格式壞掉了，請檢查或刪除重來：{e}")


def save_config(cfg: dict):
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_sampled_colors() -> list[str]:
    if not COLOR_PATH.exists():
        return []
    try:
        data = json.loads(COLOR_PATH.read_text(encoding="utf-8"))
        return list(data.keys()) if isinstance(data, dict) else []
    except json.JSONDecodeError:
        return []


def normalize_source(raw: str) -> str:
    """防呆處理：把只輸入的 IP 或缺少 /capture 的網址自動補齊；USB 來源統一大小寫。"""
    s = raw.strip()
    if not s or s.isdigit():
        return s
    if is_serial_source(s):
        name, sep, baud = s.partition("@")
        if name.lower() in ("usb",) or name.lower().startswith("com"):
            name = name.lower() if name.lower() == "usb" else name.upper()
        return name + sep + baud
    if not s.startswith(("http://", "https://")):
        if Path(s).suffix.lower() in FILE_EXTS or Path(s).exists():
            return s
        s = f"http://{s}"

    parts = urlsplit(s)
    if parts.path in ("", "/"):
        return urlunsplit((parts.scheme, parts.netloc, "/capture", parts.query, parts.fragment))
    return s


def find_ino_path(sketch_name: str) -> tuple[Path | None, list[Path]]:
    """依序尋找 Windows 一鍵安裝結構與 Git 專案結構的 .ino 檔。"""
    candidates = [
        BASE_DIR / "arduino" / sketch_name / f"{sketch_name}.ino",
        BASE_DIR.parent / "esp32cam" / sketch_name / f"{sketch_name}.ino",
    ]
    for path in candidates:
        if path.is_file():
            return path, candidates
    return None, candidates


def find_arduino_ide() -> Path | None:
    """尋找本地 Arduino IDE 執行檔或 macOS App。"""
    tools_dir = BASE_DIR.parent / ".tools" / "arduino-ide"
    candidates: list[Path] = [
        tools_dir / "Arduino IDE.exe",
        tools_dir / "arduino-ide.exe",
    ]
    if tools_dir.is_dir():
        for exe in tools_dir.rglob("Arduino IDE.exe"):
            candidates.append(exe)
            break

    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA", "")
        prog_files = os.environ.get("PROGRAMFILES", "")
        prog_x86 = os.environ.get("PROGRAMFILES(X86)", "")
        if local_app:
            candidates.append(Path(local_app) / "Programs" / "Arduino IDE" / "Arduino IDE.exe")
        if prog_files:
            candidates.append(Path(prog_files) / "Arduino IDE" / "Arduino IDE.exe")
        if prog_x86:
            candidates.append(Path(prog_x86) / "Arduino IDE" / "Arduino IDE.exe")
        candidates.extend([
            Path(r"C:\Program Files\Arduino IDE\Arduino IDE.exe"),
            Path(r"C:\Program Files (x86)\Arduino IDE\Arduino IDE.exe"),
        ])
    elif sys.platform == "darwin":
        candidates.extend([
            Path("/Applications/Arduino IDE.app"),
            Path.home() / "Applications" / "Arduino IDE.app",
        ])
    else:
        for cmd in ("arduino-ide", "arduino"):
            found = shutil.which(cmd)
            if found:
                candidates.append(Path(found))

    for c in candidates:
        if c.exists():
            return c
    return None


def open_folder(folder: Path):
    if sys.platform == "win32":
        os.startfile(str(folder))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])


def probe_jpeg_size(data: bytes) -> tuple[int, int] | None:
    """從 JPEG 影像位元組取得 (width, height)，優先使用 cv2，失敗時解析 SOF 標記。"""
    try:
        import cv2
        import numpy as np

        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if img is not None:
            h, w = img.shape[:2]
            return w, h
    except Exception:
        pass

    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        while i < len(data) and data[i] == 0xFF:
            i += 1
        if i >= len(data):
            break
        marker = data[i]
        i += 1
        if marker in (0xD8, 0xD9, 0x00) or 0xD0 <= marker <= 0xD7:
            continue
        if i + 2 > len(data):
            break
        seg_len = struct.unpack(">H", data[i : i + 2])[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3) and i + 7 < len(data):
            h, w = struct.unpack(">HH", data[i + 3 : i + 7])
            return w, h
        i += seg_len
    return None


# ==================== Tkinter 圖形啟動面板 ====================


class WorkshopApp:
    """SkillLab ESP32-CAM 色彩辨識與物件歸位系統 — Tkinter 圖形控制台。"""

    def __init__(self, root: "tk.Tk"):
        self.root = root
        self.fonts = get_ui_fonts()
        self.proc: subprocess.Popen | None = None
        self.proc_lock = threading.Lock()
        self._closing = False

        self.root.title("SkillLab｜ESP32-CAM 色彩辨識與物件歸位系統 — 課程控制台")
        self.root.geometry("860x720")
        self.root.minsize(780, 640)
        self.root.configure(bg=BG_MAIN)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self._setup_styles()
        self._build_ui()
        self.load_params_from_config()
        self.refresh_sampled_colors()
        self.log("控制台已就緒。請先設定相機來源，或直接依步驟操作。")

    def _setup_styles(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")

        style.configure(".", font=self.fonts["normal"], background=BG_CARD, foreground=TEXT_MAIN)
        style.configure("Main.TFrame", background=BG_MAIN)
        style.configure("Card.TFrame", background=BG_CARD)
        style.configure("CardTitle.TLabel", background=BG_CARD, foreground=TEXT_MAIN, font=self.fonts["title"])
        style.configure("Card.TLabel", background=BG_CARD, foreground=TEXT_MAIN, font=self.fonts["normal"])
        style.configure("Muted.TLabel", background=BG_CARD, foreground=TEXT_MUTED, font=self.fonts["small"])
        style.configure("Card.TCheckbutton", background=BG_CARD, foreground=TEXT_MAIN, font=self.fonts["normal"])
        style.map("Card.TCheckbutton", background=[("active", BG_CARD)])

        style.configure(
            "Secondary.TButton",
            font=self.fonts["normal"],
            background=BTN_SEC_BG,
            foreground=TEXT_MAIN,
            bordercolor=BTN_SEC_BORDER,
            lightcolor=BTN_SEC_BG,
            darkcolor=BTN_SEC_BG,
            focuscolor="",
            padding=(10, 5),
        )
        style.map(
            "Secondary.TButton",
            background=[("active", BTN_SEC_HOVER), ("disabled", "#F4F2ED")],
            foreground=[("disabled", "#A39E93")],
        )

        style.configure(
            "Compact.TButton",
            font=self.fonts["small"],
            background=BTN_SEC_BG,
            foreground=TEXT_MAIN,
            bordercolor=BTN_SEC_BORDER,
            lightcolor=BTN_SEC_BG,
            darkcolor=BTN_SEC_BG,
            focuscolor="",
            padding=(8, 4),
        )
        style.map(
            "Compact.TButton",
            background=[("active", BTN_SEC_HOVER), ("disabled", "#F4F2ED")],
            foreground=[("disabled", "#A39E93")],
        )

        style.configure(
            "Green.TButton",
            font=self.fonts["bold"],
            background=ACCENT_GREEN,
            foreground="#FFFFFF",
            bordercolor=ACCENT_GREEN_HOVER,
            lightcolor=ACCENT_GREEN,
            darkcolor=ACCENT_GREEN,
            focuscolor="",
            padding=(10, 5),
        )
        style.map(
            "Green.TButton",
            background=[("active", ACCENT_GREEN_HOVER), ("disabled", "#9CB8A3")],
            foreground=[("disabled", "#F4F4F4")],
        )

        style.configure(
            "Primary.TButton",
            font=self.fonts["bold"],
            background=ACCENT_PRIMARY,
            foreground="#FFFFFF",
            bordercolor=ACCENT_PRIMARY_HOVER,
            lightcolor=ACCENT_PRIMARY,
            darkcolor=ACCENT_PRIMARY,
            focuscolor="",
            padding=(12, 7),
        )
        style.map(
            "Primary.TButton",
            background=[("active", ACCENT_PRIMARY_HOVER), ("disabled", "#DFACA1")],
            foreground=[("disabled", "#FFFFFF")],
        )

        style.configure(
            "Stop.TButton",
            font=self.fonts["bold"],
            background=ACCENT_STOP,
            foreground="#FFFFFF",
            bordercolor=ACCENT_STOP_HOVER,
            lightcolor=ACCENT_STOP,
            darkcolor=ACCENT_STOP,
            focuscolor="",
            padding=(12, 5),
        )
        style.map(
            "Stop.TButton",
            background=[("active", ACCENT_STOP_HOVER)],
        )

        style.configure(
            "Step.TButton",
            font=self.fonts["normal"],
            background="#F5F3EE",
            foreground=TEXT_MAIN,
            bordercolor=BTN_SEC_BORDER,
            lightcolor="#F5F3EE",
            darkcolor="#F5F3EE",
            focuscolor="",
            padding=(10, 7),
        )
        style.map(
            "Step.TButton",
            background=[("active", "#EAE6DC"), ("disabled", "#F8F7F4")],
            foreground=[("disabled", "#A39E93")],
        )

    def _make_card(self, parent: tk.Widget, title: str, row: int, expand: bool = False) -> ttk.Frame:
        outer = tk.Frame(parent, bg=BG_CARD, highlightbackground=BORDER_CARD, highlightthickness=1, bd=0)
        outer.grid(row=row, column=0, sticky="nsew" if expand else "ew", pady=(0, 7))
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(1, weight=1 if expand else 0)

        header = ttk.Frame(outer, style="Card.TFrame")
        header.grid(row=0, column=0, sticky="ew", padx=10, pady=(7, 3))
        ttk.Label(header, text=title, style="CardTitle.TLabel").pack(side="left")

        body = ttk.Frame(outer, style="Card.TFrame")
        body.grid(row=1, column=0, sticky="nsew" if expand else "ew", padx=10, pady=(0, 8))
        return body, header

    def _build_ui(self):
        container = ttk.Frame(self.root, style="Main.TFrame", padding=(10, 8, 10, 8))
        container.pack(fill="both", expand=True)
        container.columnconfigure(0, weight=1)
        container.rowconfigure(4, weight=1)

        # ---------- 1. 硬體燒錄快捷區（Arduino IDE） ----------
        card1, _ = self._make_card(container, "1. 硬體燒錄快捷區（Arduino IDE）", 0)
        card1.columnconfigure(0, weight=1)
        card1.columnconfigure(1, weight=1)

        self.btn_board_check = ttk.Button(
            card1,
            text="開啟範例 1：檢查板子 (board_check.ino)",
            style="Secondary.TButton",
            command=lambda: self.open_arduino_sketch("board_check"),
        )
        self.btn_board_check.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.btn_color_cam = ttk.Button(
            card1,
            text="開啟範例 2：色彩相機 (color_cam.ino)",
            style="Secondary.TButton",
            command=lambda: self.open_arduino_sketch("color_cam"),
        )
        self.btn_color_cam.grid(row=0, column=1, sticky="ew", padx=(6, 0))

        # ---------- 2. 相機來源與 ESP32-CAM 控制區 ----------
        card2, _ = self._make_card(container, "2. 相機來源與 ESP32-CAM 控制區", 1)
        card2.columnconfigure(0, weight=1)

        row_src = ttk.Frame(card2, style="Card.TFrame")
        row_src.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        row_src.columnconfigure(4, weight=1)

        self.btn_usb = ttk.Button(row_src, text="ESP32-CAM（USB）", style="Compact.TButton", command=self.on_use_usb_camera)
        self.btn_usb.grid(row=0, column=0, padx=(0, 4))

        self.btn_cam0 = ttk.Button(row_src, text="電腦鏡頭 (0)", style="Compact.TButton", command=lambda: self.set_quick_source("0"))
        self.btn_cam0.grid(row=0, column=1, padx=(0, 4))

        self.btn_cam1 = ttk.Button(row_src, text="外接鏡頭 (1)", style="Compact.TButton", command=lambda: self.set_quick_source("1"))
        self.btn_cam1.grid(row=0, column=2, padx=(0, 8))

        ttk.Label(row_src, text="來源：", style="Card.TLabel").grid(row=0, column=3, padx=(0, 2))
        self.source_var = tk.StringVar(value="0")
        self.source_entry = ttk.Entry(row_src, textvariable=self.source_var, width=24)
        self.source_entry.grid(row=0, column=4, sticky="ew", padx=(0, 6))

        self.btn_test_source = ttk.Button(row_src, text="測試連線 & 儲存", style="Green.TButton", command=self.on_test_and_save_source)
        self.btn_test_source.grid(row=0, column=5, padx=(0, 8))

        self.source_status_var = tk.StringVar(value="尚未測試")
        self.source_status_label = tk.Label(
            row_src,
            textvariable=self.source_status_var,
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=self.fonts["small"],
            anchor="w",
        )
        self.source_status_label.grid(row=0, column=6, sticky="w")

        row_ctl = ttk.Frame(card2, style="Card.TFrame")
        row_ctl.grid(row=1, column=0, sticky="ew")

        ttk.Label(row_ctl, text="ESP32-CAM 控制：", style="Muted.TLabel").pack(side="left", padx=(0, 6))
        self.btn_awb_off = ttk.Button(row_ctl, text="鎖定白平衡 (AWB 關)", style="Compact.TButton", command=lambda: self.send_esp_control("awb", 0, "鎖定白平衡 (AWB 關)"))
        self.btn_awb_off.pack(side="left", padx=(0, 4))

        self.btn_awb_on = ttk.Button(row_ctl, text="自動白平衡 (AWB 開)", style="Compact.TButton", command=lambda: self.send_esp_control("awb", 1, "自動白平衡 (AWB 開)"))
        self.btn_awb_on.pack(side="left", padx=(0, 4))

        self.btn_led_on = ttk.Button(row_ctl, text="板子紅燈：亮", style="Compact.TButton", command=lambda: self.send_esp_control("red_led", 1, "板子紅燈：亮"))
        self.btn_led_on.pack(side="left", padx=(0, 4))

        self.btn_led_off = ttk.Button(row_ctl, text="板子紅燈：滅", style="Compact.TButton", command=lambda: self.send_esp_control("red_led", 0, "板子紅燈：滅"))
        self.btn_led_off.pack(side="left", padx=(0, 4))

        self.btn_open_browser = ttk.Button(row_ctl, text="瀏覽器開啟相機首頁", style="Compact.TButton", command=self.on_open_camera_homepage)
        self.btn_open_browser.pack(side="left")

        # ---------- 3. 色彩辨識與微專題主步驟（核心操作區） ----------
        card3, header3 = self._make_card(container, "3. 色彩辨識與微專題主步驟", 2)
        card3.columnconfigure(0, weight=1)
        card3.columnconfigure(1, weight=1)

        color_bar = ttk.Frame(header3, style="Card.TFrame")
        color_bar.pack(side="right")
        self.sampled_colors_var = tk.StringVar(value="已取樣顏色（color.json）：尚未取樣")
        ttk.Label(color_bar, textvariable=self.sampled_colors_var, style="Muted.TLabel").pack(side="left", padx=(0, 6))
        self.btn_refresh_colors = ttk.Button(color_bar, text="重新整理", style="Compact.TButton", command=self.refresh_sampled_colors)
        self.btn_refresh_colors.pack(side="left")

        self.btn_step1 = ttk.Button(
            card3,
            text="步驟 1｜顏色數字實驗 (color_numbers)",
            style="Step.TButton",
            command=self.on_run_step1,
        )
        self.btn_step1.grid(row=0, column=0, sticky="ew", padx=(0, 6), pady=(0, 6))

        step2_frame = ttk.Frame(card3, style="Card.TFrame")
        step2_frame.grid(row=0, column=1, sticky="ew", padx=(6, 0), pady=(0, 6))
        step2_frame.columnconfigure(0, weight=1)

        self.btn_step2 = ttk.Button(
            step2_frame,
            text="步驟 2｜取樣便利貼顏色 (color_pick)",
            style="Step.TButton",
            command=self.on_run_step2,
        )
        self.btn_step2.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.pick_color_var = tk.StringVar(value="yellow")
        self.pick_color_combo = ttk.Combobox(
            step2_frame,
            textvariable=self.pick_color_var,
            values=DEFAULT_COLOR_CHOICES,
            width=10,
            state="normal",
        )
        self.pick_color_combo.grid(row=0, column=1, sticky="e")

        self.btn_step3 = ttk.Button(
            card3,
            text="步驟 3｜多色追蹤與去雜訊 (color_track)",
            style="Step.TButton",
            command=self.on_run_step3,
        )
        self.btn_step3.grid(row=1, column=0, sticky="ew", padx=(0, 6))

        self.btn_step4 = ttk.Button(
            card3,
            text="步驟 4｜啟動微專題：簡易物件歸位系統 (color_slot)",
            style="Primary.TButton",
            command=self.on_run_step4,
        )
        self.btn_step4.grid(row=1, column=1, sticky="ew", padx=(6, 0))

        self.stop_bar = ttk.Frame(card3, style="Card.TFrame")
        self.stop_bar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.running_proc_var = tk.StringVar(value="")
        ttk.Label(self.stop_bar, textvariable=self.running_proc_var, style="Muted.TLabel").pack(side="left")
        self.btn_stop = ttk.Button(
            self.stop_bar,
            text="■ 停止目前執行中的視窗程式",
            style="Stop.TButton",
            command=self.stop_running_process,
        )
        self.btn_stop.pack(side="right")
        self.stop_bar.grid_remove()

        # ---------- 4. 微專題參數調整區（免手改 JSON） ----------
        card4, _ = self._make_card(container, "4. 微專題參數調整區（免手改 JSON）", 3)
        card4.columnconfigure(0, weight=1)

        p_row1 = ttk.Frame(card4, style="Card.TFrame")
        p_row1.grid(row=0, column=0, sticky="ew", pady=(0, 6))

        ttk.Label(p_row1, text="組別名稱：", style="Card.TLabel").pack(side="left")
        self.team_var = tk.StringVar(value="Team 01")
        self.team_entry = ttk.Entry(p_row1, textvariable=self.team_var, width=11)
        self.team_entry.pack(side="left", padx=(0, 10))

        ttk.Label(p_row1, text="逾時秒數：", style="Card.TLabel").pack(side="left")
        self.timeout_var = tk.IntVar(value=10)
        self.timeout_scale = tk.Scale(
            p_row1,
            from_=3,
            to=60,
            orient="horizontal",
            variable=self.timeout_var,
            resolution=1,
            showvalue=False,
            length=120,
            bg=BG_CARD,
            fg=TEXT_MAIN,
            troughcolor="#E5E1D8",
            activebackground=ACCENT_PRIMARY,
            highlightthickness=0,
            bd=0,
            sliderrelief="flat",
            command=self._on_timeout_scale,
        )
        self.timeout_scale.pack(side="left", padx=(0, 4))
        self.timeout_display_var = tk.StringVar(value="10 秒")
        ttk.Label(p_row1, textvariable=self.timeout_display_var, style="Card.TLabel", width=5).pack(side="left", padx=(0, 8))

        ttk.Label(p_row1, text="最小面積：", style="Card.TLabel").pack(side="left")
        self.min_area_var = tk.StringVar(value="800")
        self.min_area_spin = ttk.Spinbox(p_row1, from_=100, to=10000, increment=100, textvariable=self.min_area_var, width=6)
        self.min_area_spin.pack(side="left", padx=(0, 10))

        ttk.Label(p_row1, text="去雜訊：", style="Card.TLabel").pack(side="left")
        self.denoise_var = tk.StringVar(value="5")
        self.denoise_spin = ttk.Spinbox(p_row1, from_=0, to=15, increment=1, textvariable=self.denoise_var, width=4)
        self.denoise_spin.pack(side="left", padx=(0, 10))

        self.sound_var = tk.BooleanVar(value=True)
        self.sound_check = ttk.Checkbutton(p_row1, text="警報聲", variable=self.sound_var, style="Card.TCheckbutton")
        self.sound_check.pack(side="left", padx=(0, 6))

        self.siren_var = tk.BooleanVar(value=True)
        self.siren_check = ttk.Checkbutton(p_row1, text="一直響到歸位", variable=self.siren_var, style="Card.TCheckbutton")
        self.siren_check.pack(side="left")

        p_row2 = ttk.Frame(card4, style="Card.TFrame")
        p_row2.grid(row=1, column=0, sticky="ew", pady=(0, 6))

        ttk.Label(p_row2, text="第 1 格標籤：", style="Card.TLabel").pack(side="left")
        self.slot1_label_var = tk.StringVar(value="Left")
        self.slot1_label_entry = ttk.Entry(p_row2, textvariable=self.slot1_label_var, width=12)
        self.slot1_label_entry.pack(side="left", padx=(0, 6))

        ttk.Label(p_row2, text="應放顏色：", style="Card.TLabel").pack(side="left")
        self.slot1_color_var = tk.StringVar(value="yellow")
        self.slot1_color_combo = ttk.Combobox(p_row2, textvariable=self.slot1_color_var, values=DEFAULT_COLOR_CHOICES, width=11)
        self.slot1_color_combo.pack(side="left", padx=(0, 18))

        ttk.Label(p_row2, text="第 2 格標籤：", style="Card.TLabel").pack(side="left")
        self.slot2_label_var = tk.StringVar(value="Right")
        self.slot2_label_entry = ttk.Entry(p_row2, textvariable=self.slot2_label_var, width=12)
        self.slot2_label_entry.pack(side="left", padx=(0, 6))

        ttk.Label(p_row2, text="應放顏色：", style="Card.TLabel").pack(side="left")
        self.slot2_color_var = tk.StringVar(value="pink")
        self.slot2_color_combo = ttk.Combobox(p_row2, textvariable=self.slot2_color_var, values=DEFAULT_COLOR_CHOICES, width=11)
        self.slot2_color_combo.pack(side="left")

        p_row3 = ttk.Frame(card4, style="Card.TFrame")
        p_row3.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        p_row3.columnconfigure(1, weight=1)
        p_row3.columnconfigure(3, weight=1)

        ttk.Label(p_row3, text="寄件 Gmail：", style="Card.TLabel").grid(row=0, column=0, padx=(0, 4))
        self.gmail_sender_var = tk.StringVar(value=GMAIL_PLACEHOLDERS["sender"])
        self.gmail_sender_entry = ttk.Entry(p_row3, textvariable=self.gmail_sender_var)
        self.gmail_sender_entry.grid(row=0, column=1, sticky="ew", padx=(0, 10))

        ttk.Label(p_row3, text="應用程式密碼：", style="Card.TLabel").grid(row=0, column=2, padx=(0, 4))
        self.gmail_password_var = tk.StringVar(value=GMAIL_PLACEHOLDERS["app_password"])
        self.gmail_password_entry = ttk.Entry(p_row3, textvariable=self.gmail_password_var, show="•")
        self.gmail_password_entry.grid(row=0, column=3, sticky="ew")

        p_row4 = ttk.Frame(card4, style="Card.TFrame")
        p_row4.grid(row=3, column=0, sticky="ew")
        p_row4.columnconfigure(1, weight=1)

        ttk.Label(p_row4, text="收件信箱：", style="Card.TLabel").grid(row=0, column=0, padx=(0, 4))
        self.gmail_to_var = tk.StringVar(value=GMAIL_PLACEHOLDERS["to"])
        self.gmail_to_entry = ttk.Entry(p_row4, textvariable=self.gmail_to_var)
        self.gmail_to_entry.grid(row=0, column=1, sticky="ew", padx=(0, 6))

        self.btn_save_params = ttk.Button(p_row4, text="儲存參數", style="Green.TButton", command=self.on_save_params_clicked)
        self.btn_save_params.grid(row=0, column=2, padx=(0, 4))

        self.btn_test_gmail = ttk.Button(p_row4, text="寄測試信", style="Secondary.TButton", command=self.on_test_gmail)
        self.btn_test_gmail.grid(row=0, column=3)

        # ---------- 5. 即時執行紀錄區（底部 ScrolledText） ----------
        card5, header5 = self._make_card(container, "5. 即時執行紀錄", 4, expand=True)
        card5.columnconfigure(0, weight=1)
        card5.rowconfigure(0, weight=1)

        self.btn_clear_log = ttk.Button(header5, text="清除紀錄", style="Compact.TButton", command=self.clear_log)
        self.btn_clear_log.pack(side="right")

        self.log_text = scrolledtext.ScrolledText(
            card5,
            height=6,
            wrap="word",
            font=self.fonts["mono"],
            bg="#FAF9F6",
            fg=TEXT_MAIN,
            relief="flat",
            highlightbackground=BORDER_CARD,
            highlightthickness=1,
            state="disabled",
        )
        self.log_text.grid(row=0, column=0, sticky="nsew")

    # ---------- UI 輔助與設定讀寫 ----------

    def _ui_call(self, func, *args):
        if self._closing:
            return
        try:
            self.root.after(0, func, *args)
        except TK_TCL_ERROR:
            pass

    def log(self, message: str):
        text = message.rstrip("\r\n")
        if not text:
            return
        self.log_text.configure(state="normal")
        self.log_text.insert("end", text + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _on_timeout_scale(self, value: str):
        self.timeout_display_var.set(f"{int(float(value))} 秒")

    def _set_source_status(self, text: str, color: str = TEXT_MUTED):
        self.source_status_var.set(text)
        self.source_status_label.configure(fg=color)

    def refresh_sampled_colors(self):
        colors = load_sampled_colors()
        if colors:
            self.sampled_colors_var.set(f"已取樣顏色（color.json）：{'、'.join(colors)}")
        else:
            self.sampled_colors_var.set("已取樣顏色（color.json）：尚未取樣")

        merged = list(DEFAULT_COLOR_CHOICES)
        for c in colors:
            if c not in merged:
                merged.append(c)
        self.pick_color_combo["values"] = merged
        self.slot1_color_combo["values"] = merged
        self.slot2_color_combo["values"] = merged

    def load_params_from_config(self):
        cfg = load_config()
        slot = cfg.get("slot", {})
        gmail = cfg.get("gmail") if isinstance(cfg.get("gmail"), dict) else {}

        self.source_var.set(str(slot.get("source", "0")))
        self.team_var.set(str(slot.get("team", "Team 01")))

        try:
            timeout_val = int(round(float(slot.get("timeout_seconds", 10))))
        except (TypeError, ValueError):
            timeout_val = 10
        timeout_val = max(3, min(60, timeout_val))
        self.timeout_var.set(timeout_val)
        self.timeout_display_var.set(f"{timeout_val} 秒")

        try:
            min_area = int(slot.get("min_area", 800))
        except (TypeError, ValueError):
            min_area = 800
        self.min_area_var.set(str(max(100, min(10000, min_area))))

        try:
            denoise_val = int(slot.get("denoise", 5))
        except (TypeError, ValueError):
            denoise_val = 5
        self.denoise_var.set(str(max(0, min(15, denoise_val))))

        self.sound_var.set(bool(slot.get("sound", True)))
        self.siren_var.set(bool(slot.get("siren", True)))

        slots = slot.get("slots") or []
        if len(slots) >= 1:
            self.slot1_label_var.set(str(slots[0].get("label", "Left")))
            self.slot1_color_var.set(str(slots[0].get("color", "yellow")))
        if len(slots) >= 2:
            self.slot2_label_var.set(str(slots[1].get("label", "Right")))
            self.slot2_color_var.set(str(slots[1].get("color", "pink")))

        self.gmail_sender_var.set(str(gmail.get("sender") or GMAIL_PLACEHOLDERS["sender"]))
        self.gmail_password_var.set(str(gmail.get("app_password") or GMAIL_PLACEHOLDERS["app_password"]))
        self.gmail_to_var.set(str(gmail.get("to") or GMAIL_PLACEHOLDERS["to"]))

    def save_params_to_config(self) -> dict | None:
        """驗證並將目前畫面上的來源與微專題參數存回 config.json。"""
        raw_source = self.source_var.get()
        src = normalize_source(raw_source) or "0"
        self.source_var.set(src)

        team = self.team_var.get().strip() or "Team 01"
        self.team_var.set(team)

        try:
            min_area = int(float(self.min_area_var.get().strip()))
            if not (100 <= min_area <= 10000):
                raise ValueError
        except ValueError:
            messagebox.showwarning("參數格式錯誤", "「最小面積」請輸入 100 到 10000 之間的整數。")
            return None

        try:
            denoise_val = int(float(self.denoise_var.get().strip()))
            if not (0 <= denoise_val <= 15):
                raise ValueError
        except ValueError:
            messagebox.showwarning("參數格式錯誤", "「去雜訊」請輸入 0 到 15 之間的整數。")
            return None

        slot1_label = self.slot1_label_var.get().strip() or "Left"
        slot2_label = self.slot2_label_var.get().strip() or "Right"
        for idx, lbl in ((1, slot1_label), (2, slot2_label)):
            if not NAME_PATTERN.match(lbl.replace(" ", "_").replace("-", "_")):
                messagebox.showwarning(
                    "標籤格式錯誤",
                    f"第 {idx} 格標籤「{lbl}」只能用英文字母、數字或空格（畫面上才不會顯示問號）。",
                )
                return None

        slot1_color = self.slot1_color_var.get().strip()
        slot2_color = self.slot2_color_var.get().strip()
        for idx, cname in ((1, slot1_color), (2, slot2_color)):
            if not NAME_PATTERN.match(cname):
                messagebox.showwarning(
                    "顏色名稱格式錯誤",
                    f"第 {idx} 格應放顏色「{cname}」只能使用英文字母、數字與底線（例如 yellow）。",
                )
                return None

        cfg = load_config()
        slot = cfg.setdefault("slot", {})
        slot["source"] = src
        slot["team"] = team
        slot["timeout_seconds"] = int(self.timeout_var.get())
        slot["min_area"] = min_area
        slot["denoise"] = denoise_val
        slot["sound"] = bool(self.sound_var.get())
        slot["siren"] = bool(self.siren_var.get())

        slots = slot.get("slots")
        if not isinstance(slots, list) or len(slots) < 2:
            slots = [
                {"label": "Left", "color": "yellow", "box": [0.06, 0.22, 0.40, 0.58]},
                {"label": "Right", "color": "pink", "box": [0.54, 0.22, 0.40, 0.58]},
            ]
            slot["slots"] = slots
        slots[0]["label"] = slot1_label
        slots[0]["color"] = slot1_color
        slots[1]["label"] = slot2_label
        slots[1]["color"] = slot2_color

        cfg["gmail"] = {
            "sender": self.gmail_sender_var.get().strip(),
            "app_password": self.gmail_password_var.get().strip(),
            "to": self.gmail_to_var.get().strip(),
        }

        save_config(cfg)
        return cfg

    def on_save_params_clicked(self):
        cfg = self.save_params_to_config()
        if cfg is not None:
            self.log("已將微專題參數與來源儲存至 config.json。")

    # ---------- 區塊 1：Arduino IDE ----------

    def open_arduino_sketch(self, sketch_name: str):
        ino_path, checked = find_ino_path(sketch_name)
        if ino_path is None:
            checked_text = "\n".join(str(p) for p in checked)
            self.log(f"找不到 {sketch_name}.ino，已檢查路徑：\n{checked_text}")
            messagebox.showwarning("找不到程式檔", f"找不到 {sketch_name}.ino：\n{checked_text}")
            return

        if sys.platform == "win32":
            src_yaml = BASE_DIR.parent / ".tools" / "arduino-cli" / "arduino-cli.yaml"
            if src_yaml.is_file():
                try:
                    dst_dir = Path.home() / ".arduinoIDE"
                    dst_dir.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(src_yaml, dst_dir / "arduino-cli.yaml")
                except OSError:
                    pass

        ide_path = find_arduino_ide()
        if ide_path is not None:
            try:
                if sys.platform == "darwin" and ide_path.suffix == ".app":
                    subprocess.Popen(["open", "-a", str(ide_path), str(ino_path)])
                else:
                    subprocess.Popen([str(ide_path), str(ino_path)])
                self.log(f"已使用 Arduino IDE 開啟：{ino_path}")
                return
            except OSError as e:
                self.log(f"啟動 Arduino IDE 失敗（{e}），改為開啟資料夾。")

        try:
            open_folder(ino_path.parent)
            self.log(f"找不到 Arduino IDE，已開啟範例資料夾：{ino_path.parent}")
            self.log(f"請手動用 Arduino IDE 開啟檔案：{ino_path}")
        except Exception as e:
            self.log(f"開啟資料夾失敗（{e}），範例檔案位置：{ino_path}")

    # ---------- 區塊 2：相機來源與 ESP32-CAM ----------

    def _current_normalized_source(self) -> str:
        src = normalize_source(self.source_var.get()) or "0"
        self.source_var.set(src)
        return src

    def _save_source_only(self, src: str):
        cfg = load_config()
        cfg.setdefault("slot", {})["source"] = src
        save_config(cfg)

    def set_quick_source(self, src: str):
        self.source_var.set(src)
        self._save_source_only(src)
        self._set_source_status(f"已切換為來源 {src}", TEXT_MUTED)
        self.log(f"已儲存相機來源：{src}")

    def _script_running(self) -> bool:
        with self.proc_lock:
            return self.proc is not None and self.proc.poll() is None

    def on_use_usb_camera(self):
        """切換成 USB 連著的 ESP32-CAM，並馬上測試一次。"""
        ports = find_usb_ports()
        if ports:
            listed = "、".join(f"{dev}（{desc}）" for dev, desc in ports)
            self.log(f"找到 USB 序列埠：{listed}")
            if len(ports) > 1:
                self.log(f"有不只一個，先用 {ports[0][0]}；不對的話在來源欄直接打 COM 編號（例如 COM5）")
        else:
            self.log("還沒找到 USB 板子：確認燒錄底板有插好、USB 線能傳資料。")
        self.source_var.set("usb")
        self.on_test_and_save_source()

    def on_test_and_save_source(self):
        src = self._current_normalized_source()
        self._save_source_only(src)
        self._set_source_status("連線測試中…", TEXT_MUTED)
        self.log(f"已儲存相機來源：{src}，開始背景測試…")
        threading.Thread(target=self._test_source_worker, args=(src,), daemon=True).start()

    def _test_source_worker(self, src: str):
        if is_serial_source(src):
            if self._script_running():
                self._ui_call(self._set_source_status, "序列埠使用中", TEXT_MUTED)
                self._ui_call(self.log, "目前有步驟程式正在用 USB 板子，請先按「停止」再測試。")
                return
            try:
                cam = SerialCam(src)
            except CameraError as e:
                self._ui_call(self._set_source_status, "✗ 連不上", STATUS_ERR)
                self._ui_call(self.log, f"ESP32-CAM（USB）連不上：{e}")
                return
            try:
                st = cam.status()
                self._ui_call(self.log, f"ESP32-CAM（USB {cam.port}，{cam.baud}）設定：{json.dumps(st, ensure_ascii=False)}")
                t0 = time.monotonic()
                data = cam.capture()
                ms = (time.monotonic() - t0) * 1000
                dims = probe_jpeg_size(data)
                if dims:
                    self._ui_call(self._set_source_status, f"✓ USB {cam.port} {dims[0]}×{dims[1]}", STATUS_OK)
                    self._ui_call(self.log, f"連線成功：{cam.port}（{dims[0]}×{dims[1]}，一張 {len(data) // 1024} KB，傳輸約 {ms:.0f} ms）")
                else:
                    self._ui_call(self._set_source_status, "✗ 畫面格式錯誤", STATUS_ERR)
                    self._ui_call(self.log, "板子有回應，但傳回的不是有效 JPEG。")
            except CameraError as e:
                self._ui_call(self._set_source_status, "✗ 測試失敗", STATUS_ERR)
                self._ui_call(self.log, f"ESP32-CAM（USB）測試失敗：{e}")
            finally:
                cam.close()
            return

        if src.startswith(("http://", "https://")):
            base = camera_base(src)
            status_ok = False
            try:
                r_st = requests.get(f"{base}/status", timeout=3, proxies=NO_PROXY)
                r_st.raise_for_status()
                status_ok = True
                self._ui_call(self.log, f"ESP32-CAM /status 回應：{r_st.text}")
            except requests.RequestException as e:
                self._ui_call(self.log, f"ESP32-CAM /status 測試失敗：{e}")

            capture_url = src if src.rstrip("/").endswith("/capture") else f"{base}/capture"
            try:
                r_img = requests.get(capture_url, timeout=4, proxies=NO_PROXY)
                r_img.raise_for_status()
                dims = probe_jpeg_size(r_img.content)
                if dims:
                    w, h = dims
                    self._ui_call(self._set_source_status, f"✓ 已連上 {w}×{h}", STATUS_OK)
                    self._ui_call(self.log, f"連線成功：{capture_url}（{w}×{h}）")
                elif status_ok:
                    self._ui_call(self._set_source_status, "✓ 已連上", STATUS_OK)
                    self._ui_call(self.log, f"連線成功：{base}")
                else:
                    self._ui_call(self._set_source_status, "✗ 畫面格式錯誤", STATUS_ERR)
                    self._ui_call(self.log, f"連線異常：{capture_url} 回傳的不是有效 JPEG。")
            except requests.RequestException as e:
                if status_ok:
                    self._ui_call(self._set_source_status, "✓ /status 正常（拍照失敗）", STATUS_OK)
                    self._ui_call(self.log, f"/status 正常但 /capture 失敗：{e}")
                else:
                    self._ui_call(self._set_source_status, "✗ 連不上", STATUS_ERR)
                    self._ui_call(self.log, f"ESP32-CAM 連不上（{e}）：請確認電源、Wi-Fi 與 IP。")
            return

        if src.isdigit():
            with self.proc_lock:
                busy = self.proc is not None and self.proc.poll() is None
            if busy:
                self._ui_call(self._set_source_status, "鏡頭使用中", TEXT_MUTED)
                self._ui_call(self.log, "目前已有子程式使用鏡頭中，請先停止後再測試。")
                return
            try:
                import cv2

                cap = cv2.VideoCapture(int(src))
                ok = cap.isOpened()
                dims = None
                if ok:
                    ret, frame = cap.read()
                    if ret and frame is not None:
                        h, w = frame.shape[:2]
                        dims = (w, h)
                cap.release()
                if ok and dims:
                    self._ui_call(self._set_source_status, f"✓ 已連上 {dims[0]}×{dims[1]}", STATUS_OK)
                    self._ui_call(self.log, f"本機鏡頭 {src} 開啟成功（{dims[0]}×{dims[1]}）。")
                elif ok:
                    self._ui_call(self._set_source_status, "✓ 鏡頭已開啟", STATUS_OK)
                    self._ui_call(self.log, f"本機鏡頭 {src} 已開啟。")
                else:
                    self._ui_call(self._set_source_status, "✗ 連不上", STATUS_ERR)
                    self._ui_call(self.log, f"找不到或無法開啟鏡頭 {src}。")
            except Exception as e:
                self._ui_call(self._set_source_status, "✗ 測試失敗", STATUS_ERR)
                self._ui_call(self.log, f"鏡頭測試發生錯誤：{e}")
            return

        p = Path(src)
        if p.exists():
            self._ui_call(self._set_source_status, "✓ 檔案存在", STATUS_OK)
            self._ui_call(self.log, f"已確認檔案來源：{p}")
        else:
            self._ui_call(self._set_source_status, "✗ 找不到檔案", STATUS_ERR)
            self._ui_call(self.log, f"找不到檔案：{src}")

    def send_esp_control(self, var: str, val: int, label: str):
        src = self._current_normalized_source()
        if not is_esp32_source(src):
            self.log(f"目前來源是 {src}，只有 ESP32-CAM 支援「{label}」。")
            messagebox.showinfo("非 ESP32-CAM 來源", f"目前來源是「{src}」。\n此按鈕只支援 ESP32-CAM（USB 或 Wi-Fi）。")
            return
        if is_serial_source(src) and self._script_running():
            self.log(f"步驟程式正在用 USB 板子，請先按「停止」再按「{label}」。")
            return
        self.log(f"傳送指令：{label}（{var}={val}，來源 {src}）")
        threading.Thread(target=self._control_esp_worker, args=(src, var, val, label), daemon=True).start()

    def _control_esp_worker(self, src: str, var: str, val: int, label: str):
        try:
            camera_control(src, var, val)
            st = camera_status(src)
            self._ui_call(self.log, f"{label} 成功！目前設定：{json.dumps(st, ensure_ascii=False)}")
        except CameraError as e:
            self._ui_call(self.log, f"{label} 失敗：{e}")

    def on_open_camera_homepage(self):
        src = self._current_normalized_source()
        if is_serial_source(src):
            self.log("USB 模式沒有相機網頁：請用下面的步驟按鈕看畫面。")
            messagebox.showinfo("USB 模式", "USB 模式沒有相機網頁。\n要看即時畫面，請用下面的步驟按鈕（例如取樣顏色）。")
            return
        if not src.startswith(("http://", "https://")):
            self.log(f"目前來源是 {src}，無法在瀏覽器開啟 ESP32-CAM 首頁。")
            messagebox.showinfo("非 ESP32-CAM 來源", f"目前來源是「{src}」，請先輸入 ESP32-CAM 的 IP。")
            return
        url = camera_base(src) + "/"
        webbrowser.open(url)
        self.log(f"已在瀏覽器開啟相機首頁：{url}")

    # ---------- 區塊 3：四步驟子程式與單一程序防搶佔 ----------

    def _set_running_ui(self, running: bool, label: str = ""):
        state = "disabled" if running else "normal"
        for btn in (self.btn_step1, self.btn_step2, self.btn_step3, self.btn_step4):
            btn.configure(state=state)
        if running:
            self.running_proc_var.set(f"執行中：{label}")
            self.stop_bar.grid()
        else:
            self.running_proc_var.set("")
            self.stop_bar.grid_remove()

    def _launch_script(self, label: str, script_name: str, *extra_args: str):
        with self.proc_lock:
            if self.proc is not None and self.proc.poll() is None:
                messagebox.showwarning("程式執行中", "已有視窗程式正在執行，請先關閉或按「停止」按鈕再啟動下一個。")
                return

            script_path = BASE_DIR / script_name
            if not script_path.is_file():
                messagebox.showerror("找不到程式", f"找不到 {script_path}")
                return

            cmd = [sys.executable, str(script_path), *extra_args]
            env = dict(os.environ)
            env["PYTHONUNBUFFERED"] = "1"
            env["PYTHONUTF8"] = "1"

            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(BASE_DIR),
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                )
            except OSError as e:
                self.log(f"無法啟動 {script_name}：{e}")
                messagebox.showerror("啟動失敗", f"無法啟動 {script_name}：{e}")
                return

            self.proc = proc

        self.log(f"\n>>> 啟動 {label}（{script_name} {' '.join(extra_args)}）")
        self._set_running_ui(True, label)
        threading.Thread(target=self._read_process_output, args=(proc, label), daemon=True).start()

    def _read_process_output(self, proc: subprocess.Popen, label: str):
        try:
            if proc.stdout is not None:
                for line in proc.stdout:
                    self._ui_call(self.log, line.rstrip("\r\n"))
        except Exception as e:
            self._ui_call(self.log, f"[{label}] 讀取輸出錯誤：{e}")
        finally:
            code = proc.wait()
            with self.proc_lock:
                if self.proc is proc:
                    self.proc = None
            self._ui_call(self._on_process_finished, label, code)

    def _on_process_finished(self, label: str, code: int):
        self._set_running_ui(False)
        self.log(f"<<< {label} 已結束（結束代碼 {code}）。")
        self.refresh_sampled_colors()

    def stop_running_process(self):
        with self.proc_lock:
            proc = self.proc
        if proc is None or proc.poll() is not None:
            self._set_running_ui(False)
            return
        self.log("正在停止目前執行中的視窗程式…")
        try:
            proc.terminate()
        except OSError as e:
            self.log(f"停止程式時發生錯誤：{e}")

    def on_run_step1(self):
        self._launch_script("步驟 1｜顏色數字實驗", "color_numbers.py")

    def on_run_step2(self):
        color_name = self.pick_color_var.get().strip()
        if not NAME_PATTERN.match(color_name):
            messagebox.showwarning(
                "顏色名稱不正確",
                "請輸入英文顏色名稱（只能包含英文字母、數字與底線，例如 yellow 或 blue）。",
            )
            return
        src = self._current_normalized_source()
        self._save_source_only(src)
        self._launch_script(f"步驟 2｜取樣顏色 ({color_name})", "color_pick.py", "--source", src, "--name", color_name)

    def on_run_step3(self):
        src = self._current_normalized_source()
        self._save_source_only(src)
        self._launch_script("步驟 3｜多色追蹤與去雜訊", "color_track.py", "--source", src)

    def on_run_step4(self):
        cfg = self.save_params_to_config()
        if cfg is None:
            return
        sampled = set(load_sampled_colors())
        slots = cfg.get("slot", {}).get("slots") or []
        missing: list[str] = []
        for item in slots:
            cname = str(item.get("color", "")).strip()
            if cname and cname not in sampled and cname not in missing:
                missing.append(cname)

        if missing:
            missing_list = "、".join(missing)
            first = missing[0]
            msg = (
                f"還缺少 {missing_list} 顏色，請先在步驟 2 選 {first} "
                "點『取樣便利貼顏色』並按 S 存檔！"
            )
            self.log(f"[啟動前檢查] {msg}")
            messagebox.showwarning("尚未取樣指定顏色", msg)
            return

        src = cfg["slot"]["source"]
        self._launch_script("步驟 4｜簡易物件歸位系統", "color_slot.py", "--source", src)

    # ---------- 區塊 4：Gmail 測試信 ----------

    def on_test_gmail(self):
        cfg = self.save_params_to_config()
        if cfg is None:
            return
        gmail = gmail_settings(cfg)
        if gmail is None:
            messagebox.showwarning("Gmail 還沒填好", "請填好寄件 Gmail、應用程式密碼、收件信箱三個欄位。")
            return
        if "@" not in gmail["sender"] or "@" not in gmail["to"]:
            messagebox.showwarning("信箱格式不正確", "寄件和收件信箱都要有 @。")
            return
        team = cfg.get("slot", {}).get("team", "Team 01")
        self.log(f"正在寄測試信給 {gmail['to']}（約需 5～20 秒）…")
        threading.Thread(target=self._test_gmail_worker, args=(gmail, team), daemon=True).start()

    def _test_gmail_worker(self, gmail: dict, team: str):
        ok, message = send_gmail(
            gmail,
            f"【物件歸位系統測試｜{team}】Gmail 設定正確",
            "收到這封信，代表課程面板的 Gmail 設定正確，警報時會寄附截圖的通知到這個信箱。",
        )
        self._ui_call(self.log, ("Gmail 測試信寄送成功！" if ok else "Gmail 測試信失敗：") + ("" if ok else message))

    # ---------- 關閉清理 ----------

    def on_close(self):
        self._closing = True
        with self.proc_lock:
            proc = self.proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        self.root.destroy()


# ==================== 終端機文字選單（--cli 退回模式） ====================


def test_http_source(source: str):
    """對 ESP32-CAM（USB 或網址）試讀設定，印出連線是否成功。"""
    if is_serial_source(source):
        try:
            st = camera_status(source)
            print(f"連線成功！USB 板子回報設定：{json.dumps(st, ensure_ascii=False)}")
        except CameraError as e:
            print(f"連線測試失敗：{e}")
        return
    base = camera_base(source)
    try:
        r = requests.get(f"{base}/status", timeout=3, proxies=NO_PROXY)
        r.raise_for_status()
        print(f"連線成功！已連上 {base}（/status 回應正常）")
        return
    except requests.RequestException:
        pass

    try:
        r = requests.get(source, timeout=3, proxies=NO_PROXY)
        r.raise_for_status()
        print(f"連線成功！已收到來自 {source} 的回應")
    except requests.RequestException as e:
        print(f"連線測試失敗（{e}）：已先存下網址，請確認 ESP32-CAM 電源與 Wi-Fi。")


def run_script(script_name: str, *extra_args: str):
    script_path = BASE_DIR / script_name
    cmd = [sys.executable, str(script_path), *extra_args]
    print(f"\n>>> 執行：{script_name} {' '.join(extra_args)}\n")
    try:
        subprocess.run(cmd, cwd=str(BASE_DIR))
    except KeyboardInterrupt:
        print("\n已中斷執行。")
    input("\n按 Enter 回到選單…")


def action_set_source(cfg: dict):
    slot = cfg.setdefault("slot", {})
    cur = slot.get("source", "0")
    print(f"\n目前畫面來源：{cur}")
    raw = input("請輸入 usb（USB 連著的 ESP32-CAM）、ESP32-CAM 的 IP（例如 192.168.1.23），或 0 用電腦鏡頭（直接按 Enter 取消）：").strip()
    if not raw:
        print("維持原本設定。")
        return
    new_src = normalize_source(raw)
    slot["source"] = new_src
    save_config(cfg)
    print(f"已更新畫面來源為：{new_src}")
    if is_esp32_source(new_src):
        test_http_source(new_src)


def action_toggle_awb(source: str):
    if not is_esp32_source(source):
        print(f"\n目前畫面來源是 {source}，只有 ESP32-CAM（USB 或網址）支援切換 AWB。")
        input("\n按 Enter 回到選單…")
        return

    val = input("\n請選擇 ESP32-CAM 自動白平衡（0 關掉固定顏色 / 1 打開自動）：").strip()
    if val not in ("0", "1"):
        print("只能輸入 0 或 1，已取消。")
        input("\n按 Enter 回到選單…")
        return

    try:
        camera_control(source, "awb", int(val))
        st = camera_status(source)
        print(f"設定完成！目前設定：{json.dumps(st, ensure_ascii=False)}")
    except CameraError as e:
        print(f"無法切換 AWB（{e}），請確認 ESP32-CAM 連線。")
    input("\n按 Enter 回到選單…")


def action_pick_color(source: str):
    print("\n請選擇要取樣的便利貼顏色：")
    print("  [1] yellow（黃色）")
    print("  [2] pink（粉紅色）")
    print("  [3] green（綠色）")
    print("  [4] 自訂英文名稱")
    choice = input("請輸入選項（直接按 Enter 取消）：").strip()
    presets = {"1": "yellow", "2": "pink", "3": "green"}
    if not choice:
        return
    if choice in presets:
        name = presets[choice]
    elif choice == "4":
        name = input("請輸入英文顏色名稱（只能用英文字母、數字、底線，例如 blue）：").strip()
        if not NAME_PATTERN.match(name):
            print("名稱格式不正確：只能包含英文字母、數字與底線，不能有空白或中文。")
            input("\n按 Enter 回到選單…")
            return
    else:
        print("無效的選項。")
        input("\n按 Enter 回到選單…")
        return

    run_script("color_pick.py", "--source", str(source), "--name", name)


def action_edit_settings(cfg: dict):
    slot = cfg.setdefault("slot", {})
    gmail = cfg.setdefault("gmail", dict(GMAIL_PLACEHOLDERS))

    cur_team = str(slot.get("team", "Team 01"))
    cur_timeout = slot.get("timeout_seconds", 10)

    print("\n修改系統設定（直接按 Enter 代表維持原值）：")
    team = input(f"組別名稱（例如 Team 03）[{cur_team}]：").strip()
    if team:
        slot["team"] = team

    timeout_raw = input(f"逾時秒數（例如 10）[{cur_timeout}]：").strip()
    if timeout_raw:
        try:
            val = float(timeout_raw)
            if val < 0:
                raise ValueError
            slot["timeout_seconds"] = int(val) if val.is_integer() else val
        except ValueError:
            print("逾時秒數必須是大於或等於 0 的數字，維持原值。")

    for key, prompt in (("sender", "寄件 Gmail"), ("app_password", "Gmail 應用程式密碼"), ("to", "收件信箱")):
        shown = "（已填）" if key == "app_password" and gmail.get(key) not in (None, "", GMAIL_PLACEHOLDERS[key]) else gmail.get(key, "")
        value = input(f"{prompt} [{shown}]：").strip()
        if value:
            gmail[key] = value

    slots = slot.get("slots") or []
    sampled = load_sampled_colors()
    if sampled:
        print(f"\n目前已取樣的顏色：{'、'.join(sampled)}")
    for i, item in enumerate(slots):
        cur_label = item.get("label", f"Slot{i + 1}")
        cur_color = item.get("color", "yellow")
        new_label = input(f"第 {i + 1} 格英文標籤（顯示在畫面上）[{cur_label}]：").strip()
        if new_label and NAME_PATTERN.match(new_label.replace(" ", "_").replace("-", "_")):
            item["label"] = new_label
        elif new_label:
            print("  標籤請用英文、數字或空格（畫面上才不會亂碼），維持原值。")
        new_color = input(f"第 {i + 1} 格應放的顏色名稱 [{cur_color}]：").strip()
        if new_color and NAME_PATTERN.match(new_color):
            item["color"] = new_color
        elif new_color:
            print("  顏色名稱只能用英文字母、數字與底線，維持原值。")

    save_config(cfg)
    print("設定已儲存到 config.json。")
    input("\n按 Enter 回到選單…")


def print_menu(cfg: dict):
    slot = cfg.get("slot", {})
    team = slot.get("team", "Team 01")
    source = slot.get("source", "0")
    colors = load_sampled_colors()
    color_text = "、".join(colors) if colors else "尚未取樣"

    print("\n" + "=" * 52)
    print("  SkillLab 色彩辨識與物件歸位偵測 — 課堂選單")
    print("=" * 52)
    print(f"  組別名稱：{team}")
    print(f"  畫面來源：{source}")
    print(f"  已取樣顏色：{color_text}")
    print("-" * 52)
    print("  [0] 設定畫面來源（usb、ESP32-CAM IP 或電腦鏡頭 0）")
    print("  [1] 顏色數字實驗（color_numbers.py）")
    print("  [2] 檢查相機與參數（color_camera.py）")
    print("  [3] 切換 ESP32-CAM 自動白平衡 AWB")
    print("  [4] 取樣便利貼顏色（color_pick.py）")
    print("  [5] 測試即時追蹤與去雜訊（color_track.py）")
    print("  [6] 啟動微專題：簡易物件歸位偵測系統（color_slot.py）")
    print("  [7] 修改系統設定（組別、逾時秒數、Gmail 通知）")
    print("  [Q] 離開")
    print("=" * 52)


def cli_main():
    ensure_config()
    while True:
        cfg = load_config()
        source = str(cfg.get("slot", {}).get("source", "0"))
        print_menu(cfg)
        try:
            choice = input("請選擇功能：").strip().upper()
        except (EOFError, KeyboardInterrupt):
            print("\n再見！")
            break

        if choice == "0":
            action_set_source(cfg)
        elif choice == "1":
            run_script("color_numbers.py")
        elif choice == "2":
            run_script("color_camera.py", "--source", source)
        elif choice == "3":
            action_toggle_awb(source)
        elif choice == "4":
            action_pick_color(source)
        elif choice == "5":
            run_script("color_track.py", "--source", source)
        elif choice == "6":
            run_script("color_slot.py", "--source", source)
        elif choice == "7":
            action_edit_settings(cfg)
        elif choice == "Q":
            print("已離開選單。")
            break
        else:
            print("請輸入選單上的數字或 Q。")


# ==================== 自我測試與程式進入點 ====================


def run_self_test() -> int:
    """隱藏自我測試：驗證 normalize_source、config.json 讀寫與 GUI 元件初始化。"""
    assert normalize_source("0") == "0"
    assert normalize_source("1") == "1"
    assert normalize_source("192.168.1.23") == "http://192.168.1.23/capture"
    assert normalize_source("http://192.168.1.23") == "http://192.168.1.23/capture"
    assert normalize_source("http://192.168.1.23/") == "http://192.168.1.23/capture"
    assert normalize_source("http://192.168.1.23:81/stream") == "http://192.168.1.23:81/stream"
    assert normalize_source("USB") == "usb"
    assert normalize_source("usb@2000000") == "usb@2000000"
    assert normalize_source("com5") == "COM5"
    assert normalize_source("/dev/cu.usbserial-1410") == "/dev/cu.usbserial-1410"

    existed = CONFIG_PATH.exists()
    backup = CONFIG_PATH.read_text(encoding="utf-8") if existed else None
    try:
        cfg = load_config()
        orig_team = cfg.get("slot", {}).get("team", "Team 01")
        cfg.setdefault("slot", {})["team"] = "__SELF_TEST__"
        save_config(cfg)
        reloaded = load_config()
        assert reloaded["slot"]["team"] == "__SELF_TEST__"
        reloaded["slot"]["team"] = orig_team
        save_config(reloaded)

        if not TK_AVAILABLE:
            print("self-test: tkinter 未安裝，已完成非視窗邏輯測試。")
            return 0

        try:
            root = tk.Tk()
        except TK_TCL_ERROR as e:
            print(f"self-test: 無圖形顯示環境（{e}），已完成非視窗邏輯測試。")
            return 0

        try:
            root.withdraw()
            app = WorkshopApp(root)
            root.update_idletasks()

            required_widgets = (
                "btn_board_check",
                "btn_color_cam",
                "btn_usb",
                "btn_cam0",
                "btn_cam1",
                "source_entry",
                "btn_test_source",
                "btn_awb_off",
                "btn_awb_on",
                "btn_led_on",
                "btn_led_off",
                "btn_open_browser",
                "btn_refresh_colors",
                "btn_step1",
                "btn_step2",
                "pick_color_combo",
                "btn_step3",
                "btn_step4",
                "btn_stop",
                "team_entry",
                "timeout_scale",
                "min_area_spin",
                "denoise_spin",
                "sound_check",
                "siren_check",
                "slot1_label_entry",
                "slot1_color_combo",
                "slot2_label_entry",
                "slot2_color_combo",
                "gmail_sender_entry",
                "gmail_password_entry",
                "gmail_to_entry",
                "btn_save_params",
                "btn_test_gmail",
                "btn_clear_log",
                "log_text",
            )
            for name in required_widgets:
                assert hasattr(app, name), f"缺少元件：{name}"

            saved = app.save_params_to_config()
            assert saved is not None
            assert CONFIG_PATH.exists()
            print("self-test: 所有 GUI 元件與非視窗邏輯測試通過。")
        finally:
            try:
                root.destroy()
            except Exception:
                pass
    finally:
        if existed and backup is not None:
            CONFIG_PATH.write_text(backup, encoding="utf-8")
        elif not existed and CONFIG_PATH.exists():
            CONFIG_PATH.unlink()

    return 0


def parse_args(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description="SkillLab 色彩辨識與物件歸位系統 — 課程控制台")
    parser.add_argument("--cli", action="store_true", help="使用終端機文字選單模式")
    parser.add_argument("--self-test", action="store_true", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None):
    args = parse_args(argv)
    if args.self_test:
        raise SystemExit(run_self_test())

    if args.cli:
        cli_main()
        return

    if not TK_AVAILABLE:
        print("提示：目前的 Python 環境缺少 tkinter，自動改用終端機文字選單（--cli）。")
        cli_main()
        return

    try:
        root = tk.Tk()
    except TK_TCL_ERROR as e:
        print(f"提示：目前沒有圖形顯示環境（{e}），自動改用終端機文字選單（--cli）。")
        cli_main()
        return

    WorkshopApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
