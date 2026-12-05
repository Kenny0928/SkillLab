"""
微專題：簡易物件歸位偵測系統
依 color.json 的顏色範圍與 config.json 的格位設定，偵測物品是否歸位、借出倒數、逾時或放錯格位。
逾時或放錯時：持續響警報聲直到歸位（slot.siren）、點亮 ESP32-CAM 紅燈、寄附截圖的 Gmail（gmail.*）。
執行：uv run color_slot.py [--source 來源] [--config config.json] [--colors color.json] [--no-window]
  --source     0：電腦鏡頭；usb：USB 連著的 ESP32-CAM；http://ESP32-CAM的IP/capture 或 :81/stream；
               圖片或影片檔
               沒指定時會讀取 config.json 裡的 slot.source（預設 0）
  --config     系統設定檔，預設同資料夾的 config.json
  --colors     顏色範圍檔（由 color_pick.py 產生），預設同資料夾的 color.json
  --no-window  不開視窗，只在終端機印事件，按 Ctrl+C 結束
按鍵（有視窗時）：
  1～9：選取要重畫的格位（再用滑鼠左鍵拖曳框選）；S：儲存格位回 config.json；
  B：警報聲開／關（正在響也會馬上停）；Q 或 Esc：結束。
需要套件：opencv-python、numpy、requests、pyserial；同資料夾要有 color_camera.py、color_track.py。
"""

import argparse
import copy
import json
import math
import smtplib
import ssl
import sys
import threading
import time
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

import cv2

from color_camera import CameraError, Source, add_source_args
from color_track import box_color, detect, load_colors

# 視窗標題用英文：中文標題在 Windows 上可能變成亂碼
WIN = "slot"
DEFAULT_CONFIG = Path(__file__).with_name("config.json")
EXAMPLE_CONFIG = Path(__file__).with_name("slot.config.example.json")
DEFAULT_COLORS = Path(__file__).with_name("color.json")
# slot.config.example.json 裡的範例值，還沒改掉就代表「沒填」
GMAIL_PLACEHOLDERS = {
    "sender": "your.alarm@gmail.com",
    "app_password": "abcd efgh ijkl mnop",
    "to": "you@example.com",
}

SNAPSHOT_SIZE = 800  # 信件截圖長邊上限（像素）
FAIL_REMIND = 10     # 拿不到畫面時，每幾秒提醒一次，避免洗版

DEFAULTS = {
    "team": "Team 01",
    "source": "0",
    "min_area": 800,
    "denoise": 5,
    "confirm_frames": 3,
    "timeout_seconds": 10,
    "cooldown_seconds": 30,
    "sound": True,
    "siren": True,  # True：警報聲一直響到歸位；False：只嗶一聲
    "slots": [
        {"label": "Left", "color": "yellow", "box": [0.06, 0.22, 0.40, 0.58]},
        {"label": "Right", "color": "pink", "box": [0.54, 0.22, 0.40, 0.58]},
    ],
}

STATE_STYLE = {
    "OK": ((40, 200, 60), 2),
    "MISSING": ((0, 180, 255), 2),
    "OVERDUE": ((30, 30, 230), 4),
    "WRONG": ((180, 30, 230), 4),
}


def clock() -> str:
    return datetime.now().strftime("%H:%M:%S")


# ---------- 設定讀寫 ----------

def load_slot_config(path: Path):
    """讀取設定檔（找不到時退回 slot.config.example.json 或內建預設），回傳 (slot_cfg, gmail)。
    gmail 三個欄位都填好才回傳 dict，否則回傳 None。"""
    raw = {}
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise SystemExit(f"{path} 格式錯誤：{e}")
    elif EXAMPLE_CONFIG.exists():
        print(f"找不到 {path.name}，先用 {EXAMPLE_CONFIG.name} 的預設設定啟動。")
        try:
            raw = json.loads(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise SystemExit(f"{EXAMPLE_CONFIG} 格式錯誤：{e}")
    else:
        print(f"找不到 {path.name}，先用內建預設設定啟動。")

    slot_cfg = copy.deepcopy(DEFAULTS)
    user_slot = raw.get("slot")
    if isinstance(user_slot, dict):
        slot_cfg.update(user_slot)
    if not slot_cfg.get("slots"):
        slot_cfg["slots"] = copy.deepcopy(DEFAULTS["slots"])

    return slot_cfg, gmail_settings(raw)


def gmail_settings(cfg: dict):
    """取出 gmail 設定；有欄位沒填（空白或還是範例值）就回傳 None。"""
    gmail = cfg.get("gmail")
    if not isinstance(gmail, dict):
        return None
    out = {}
    for key, placeholder in GMAIL_PLACEHOLDERS.items():
        value = str(gmail.get(key) or "").strip()
        if value in ("", placeholder):
            return None
        out[key] = value
    return out


def save_slots_to_config(path: Path, slots):
    """把格位清單存回設定檔，保留檔案裡的其他欄位（team、gmail 等）。"""
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise SystemExit(f"{path} 格式錯誤，無法儲存：{e}")
    elif EXAMPLE_CONFIG.exists():
        data = json.loads(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
    else:
        data = {
            "slot": copy.deepcopy(DEFAULTS),
            "gmail": dict(GMAIL_PLACEHOLDERS),
        }
    data.setdefault("slot", {})["slots"] = copy.deepcopy(slots)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ---------- 格位幾何與偵測 ----------

def slot_rect(box, frame_w: int, frame_h: int):
    """將 [x, y, w, h] 轉為像素座標 (x, y, w, h)；小於等於 1 視為相對比例，大於 1 視為像素。"""
    bx, by, bw, bh = (float(v) for v in box)
    if max(bx, by, bw, bh) <= 1.0:
        x = round(bx * frame_w)
        y = round(by * frame_h)
        w = round(bw * frame_w)
        h = round(bh * frame_h)
    else:
        x, y, w, h = round(bx), round(by), round(bw), round(bh)
    return x, y, max(1, w), max(1, h)


def point_in_rect(point, rect) -> bool:
    cx, cy = point
    x, y, w, h = rect
    return x <= cx <= x + w and y <= cy <= y + h


def observe_slot(slot, rect, found):
    """判斷單張畫面中該格位的狀態：('ok', None)、('wrong', 顏色) 或 ('missing', None)。"""
    target = slot["color"]
    for blob in found.get(target, []):
        if point_in_rect(blob["center"], rect):
            return "ok", None

    best_wrong = None
    best_area = -1
    for cname, blobs in found.items():
        if cname == target:
            continue
        for blob in blobs:
            if point_in_rect(blob["center"], rect) and blob["area"] > best_area:
                best_wrong = cname
                best_area = blob["area"]
    if best_wrong is not None:
        return "wrong", best_wrong
    return "missing", None


class SlotTracker:
    """維護單一格位的狀態機、防彈跳計數與通知冷卻。"""

    def __init__(self, slot: dict):
        self.slot = slot
        self.state = "OK"
        self.missing_since = None
        self.wrong_color = None
        self.obs_kind = None
        self.obs_count = 0
        self.last_notify = None

    def update(self, kind: str, wcolor, now: float, confirm_frames: int, timeout_seconds: float):
        """更新一幀觀測結果；若有警報觸發，回傳 (事件類型, 中文說明)，否則回傳 None。"""
        if kind == self.obs_kind:
            self.obs_count += 1
        else:
            self.obs_kind = kind
            self.obs_count = 1

        label = self.slot["label"]
        color = self.slot["color"]
        alarm = None

        if self.obs_count >= confirm_frames:
            if kind == "missing":
                if self.state in ("OK", "WRONG"):
                    self.state = "MISSING"
                    self.missing_since = now
                    self.wrong_color = None
                    print(f"{clock()} [{label}] {color} 拿走了，開始倒數 {timeout_seconds:g} 秒")
            elif kind == "wrong":
                if self.state != "WRONG" or self.wrong_color != wcolor:
                    was_wrong = self.state == "WRONG"
                    self.state = "WRONG"
                    self.missing_since = None
                    self.wrong_color = wcolor
                    print(f"{clock()} [{label}] 放錯了！應放 {color}，卻放成 {wcolor}")
                    if not was_wrong:
                        alarm = ("WRONG", f"放錯顏色（應放 {color}，卻放成 {wcolor}）")
            elif kind == "ok":
                if self.state != "OK":
                    self.state = "OK"
                    self.missing_since = None
                    self.wrong_color = None
                    print(f"{clock()} [{label}] {color} 已歸位")

        if self.state == "MISSING" and self.missing_since is not None:
            if now - self.missing_since >= timeout_seconds:
                self.state = "OVERDUE"
                print(f"{clock()} [{label}] {color} 逾時未歸位！（超過 {timeout_seconds:g} 秒）")
                alarm = ("OVERDUE", f"逾時未歸位（應放 {color}，已超過 {timeout_seconds:g} 秒）")

        return alarm


# ---------- 系統輸出：聲音、紅燈、Gmail ----------

def _beep_worker():
    try:
        if sys.platform == "win32":
            import winsound
            winsound.Beep(1000, 250)
        else:
            print("\a", end="", flush=True)
    except Exception:
        pass


def trigger_beep():
    threading.Thread(target=_beep_worker, daemon=True).start()


class Siren:
    """持續警報聲：start() 開始高低音交替一直響，stop() 停下來。"""

    def __init__(self):
        self._stop = threading.Event()
        self._thread = None

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self.active:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
        self._thread = None

    def _run(self):
        while not self._stop.is_set():
            try:
                if sys.platform == "win32":
                    import winsound
                    winsound.Beep(1400, 300)  # 高音
                    if self._stop.is_set():
                        break
                    winsound.Beep(900, 300)   # 低音
                else:
                    print("\a", end="", flush=True)
                    self._stop.wait(0.6)
            except Exception:
                self._stop.wait(0.6)


def _led_worker(src: Source, on: bool):
    try:
        src.control("red_led", 1 if on else 0)
    except CameraError as e:
        print(f"板子紅燈切換失敗：{e}")


def set_red_led(src: Source, on: bool, background: bool = True):
    """ESP32-CAM 背面紅燈：Wi-Fi 走 /control 網址，USB 走序列指令。"""
    if background:
        t = threading.Thread(target=_led_worker, args=(src, on), daemon=True)
        t.start()
        return t
    _led_worker(src, on)
    return None


def snapshot_jpeg(image) -> bytes:
    """把標註好的畫面縮小成 JPEG，當作信件附件。"""
    h, w = image.shape[:2]
    scale = SNAPSHOT_SIZE / max(h, w)
    if scale < 1:
        image = cv2.resize(image, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()


def send_gmail(gmail: dict, subject: str, body: str, jpeg: bytes | None = None) -> tuple[bool, str]:
    """用 Gmail 寄信（可附一張 JPEG），回傳 (成功與否, 說明)。
    先試 465 埠（SSL），連不上再試 587 埠（STARTTLS）：有些學校網路只開其中一個。"""
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = gmail["sender"]
    msg["To"] = gmail["to"]  # 多個收件人用逗號隔開
    msg.set_content(body)
    if jpeg:
        msg.add_attachment(jpeg, maintype="image", subtype="jpeg",
                           filename=f"snapshot_{datetime.now():%H%M%S}.jpg")
    # Google 把應用程式密碼顯示成 4 組，中間有空格，登入時要去掉
    password = gmail["app_password"].replace(" ", "")
    context = ssl.create_default_context()
    last_error = None
    for port in (465, 587):
        try:
            if port == 465:
                server = smtplib.SMTP_SSL("smtp.gmail.com", port, context=context, timeout=20)
            else:
                server = smtplib.SMTP("smtp.gmail.com", port, timeout=20)
                server.starttls(context=context)
            with server:
                server.login(gmail["sender"], password)
                server.send_message(msg)
            return True, f"已寄出 Gmail 給 {gmail['to']}"
        except smtplib.SMTPAuthenticationError:
            return False, ("Gmail 登入失敗：要用「應用程式密碼」（16 個字母），不是平常登入的密碼；"
                           "帳號也要先開啟兩步驟驗證")
        except ssl.SSLCertVerificationError:
            return False, "憑證驗證失敗：請從課程面板或 uv run 執行，才會用到課程安裝的 Python"
        except (OSError, smtplib.SMTPException) as e:
            last_error = e  # 連不上這個埠，換下一個
    return False, f"連不上 Gmail 寄信伺服器（465、587 埠都失敗，可能被學校網路擋住）：{last_error}"


def _mail_worker(gmail: dict, subject: str, body: str, jpeg: bytes):
    ok, message = send_gmail(gmail, subject, body, jpeg)
    print(f"  {message}")


# ---------- 畫面繪製與滑鼠 ----------

def put_outlined_text(img, text: str, pos, scale: float, color, thick: int):
    """先畫黑色粗字當外框，再畫彩色字，讓字在任何背景上都清楚。"""
    for c, t in (((0, 0, 0), thick + 2), (color, thick)):
        cv2.putText(img, text, pos, cv2.FONT_HERSHEY_SIMPLEX, scale, c, t, cv2.LINE_AA)


def slot_label_text(tracker: SlotTracker, now: float, timeout_seconds: float) -> str:
    label = tracker.slot["label"]
    color = tracker.slot["color"]
    st = tracker.state
    if st == "OK":
        return f"{label} [{color}]: OK"
    if st == "MISSING":
        rem = max(0.0, timeout_seconds - (now - tracker.missing_since))
        return f"{label} [{color}]: MISSING {rem:.1f}s"
    if st == "OVERDUE":
        over = max(0.0, now - tracker.missing_since - timeout_seconds)
        return f"{label} [{color}]: TIME UP! (+{over:.0f}s)"
    return f"{label} [{color}]: WRONG ({tracker.wrong_color})!"


def draw_scene(frame, found, colors, trackers, rects, now, timeout_seconds, mouse_state, sound_enabled):
    out = frame.copy()
    h, w = out.shape[:2]

    # 先畫偵測到的色塊細框與中心點
    for cname, blobs in found.items():
        bgr = box_color(colors[cname])
        for b in blobs:
            bx, by, bw, bh = b["box"]
            cv2.rectangle(out, (bx, by), (bx + bw, by + bh), bgr, 1)
            cv2.circle(out, b["center"], 4, (0, 0, 255), -1)
            put_outlined_text(out, cname, (bx, max(16, by - 5)), 0.5, bgr, 1)

    # 畫每個格位外框與狀態標籤
    for tracker, (x, y, rw, rh) in zip(trackers, rects):
        bgr, thick = STATE_STYLE[tracker.state]
        cv2.rectangle(out, (x, y), (x + rw, y + rh), bgr, thick)
        text = slot_label_text(tracker, now, timeout_seconds)
        put_outlined_text(out, text, (max(4, x), max(22, y - 8)), 0.65, bgr, 2)

    # 正在拖曳框選時畫預覽框
    if mouse_state["dragging"] and mouse_state["start"] and mouse_state["cur"]:
        x1, y1 = mouse_state["start"]
        x2, y2 = mouse_state["cur"]
        cv2.rectangle(out, (x1, y1), (x2, y2), (255, 255, 0), 2)

    # 底部操作提示
    if mouse_state["editing"] is not None:
        hint = f"Drag mouse for Slot {mouse_state['editing'] + 1}..."
    else:
        keys = "1/2" if len(trackers) <= 2 else f"1-{len(trackers)}"
        snd = "ON" if sound_enabled else "OFF"
        hint = f"{keys}:Set Box  S:Save  B:Sound({snd})  Q:Quit"
    put_outlined_text(out, hint, (10, max(24, h - 12)), 0.55, (255, 255, 255), 1)
    return out


def make_mouse_callback(mouse_state, slots):
    def on_mouse(event, x, y, flags, param):
        idx = mouse_state["editing"]
        if idx is None:
            return
        fw, fh = mouse_state["frame_size"]
        if fw <= 0 or fh <= 0:
            return
        if event == cv2.EVENT_LBUTTONDOWN:
            mouse_state["dragging"] = True
            mouse_state["start"] = (x, y)
            mouse_state["cur"] = (x, y)
        elif event == cv2.EVENT_MOUSEMOVE and mouse_state["dragging"]:
            mouse_state["cur"] = (x, y)
        elif event == cv2.EVENT_LBUTTONUP and mouse_state["dragging"]:
            mouse_state["dragging"] = False
            x1, x2 = sorted((max(0, min(fw, mouse_state["start"][0])), max(0, min(fw, x))))
            y1, y2 = sorted((max(0, min(fh, mouse_state["start"][1])), max(0, min(fh, y))))
            if x2 - x1 >= 10 and y2 - y1 >= 10:
                slots[idx]["box"] = [
                    round(x1 / fw, 4),
                    round(y1 / fh, 4),
                    round((x2 - x1) / fw, 4),
                    round((y2 - y1) / fh, 4),
                ]
                print(f"已更新第 {idx + 1} 格（{slots[idx]['label']}）位置，按 S 可儲存到設定檔。")
                mouse_state["editing"] = None
            else:
                print("框選範圍太小，請再拖曳一次。")

    return on_mouse


def pressed_quit_key(show: bool, ms: int) -> int:
    if not show:
        time.sleep(ms / 1000)
        return -1
    return cv2.waitKey(ms) & 0xFF


# ---------- 主程式 ----------

def main():
    parser = argparse.ArgumentParser(description="簡易物件歸位偵測系統")
    add_source_args(parser)
    parser.set_defaults(source=None)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="設定檔路徑，預設 config.json")
    parser.add_argument("--colors", default=str(DEFAULT_COLORS), help="顏色範圍檔，預設 color.json")
    parser.add_argument("--no-window", action="store_true", help="不開視窗，按 Ctrl+C 結束")
    parser.add_argument("--max-frames", type=int, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()

    config_path = Path(args.config)
    slot_cfg, gmail = load_slot_config(config_path)
    slots = slot_cfg["slots"]

    colors = load_colors(args.colors)
    missing_colors = [c for c in dict.fromkeys(s["color"] for s in slots) if c not in colors]
    if missing_colors:
        names = "、".join(missing_colors)
        cmds = " / ".join(f"color_pick.py --name {c}" for c in missing_colors)
        raise SystemExit(
            f"{args.colors} 裡缺少格位需要的顏色：{names}。\n"
            f"請先執行 color_pick.py 取樣並存檔（例如：{cmds}）。"
        )

    source = args.source if args.source is not None else str(slot_cfg.get("source", "0"))
    team = str(slot_cfg.get("team", "Team 01"))
    min_area = int(slot_cfg["min_area"])
    denoise_size = int(slot_cfg["denoise"])
    confirm_frames = max(1, int(slot_cfg["confirm_frames"]))
    timeout_seconds = max(0.0, float(slot_cfg["timeout_seconds"]))
    cooldown_seconds = max(0.0, float(slot_cfg["cooldown_seconds"]))
    sound_enabled = bool(slot_cfg["sound"])
    siren_mode = bool(slot_cfg.get("siren", True))
    show = not args.no_window

    src = Source(str(source), args.size, args.backend)
    has_led = src.is_esp32

    if gmail is None:
        print("gmail 的寄件信箱、應用程式密碼、收件信箱還沒填齊：只在終端機印出事件，不寄信。")
    else:
        print(f"警報時寄 Gmail 給 {gmail['to']}")
    print(f"警報聲：{'關' if not sound_enabled else ('一直響到歸位' if siren_mode else '嗶一聲')}")
    slot_desc = "、".join(f"{i + 1}:{s['label']}({s['color']})" for i, s in enumerate(slots))
    print(f"[{team}] 開始監控 {source}｜格位：{slot_desc}")
    print(f"參數：min_area={min_area}、denoise={denoise_size}、連續確認 {confirm_frames} 張、"
          f"逾時 {timeout_seconds:g} 秒、冷卻 {cooldown_seconds:g} 秒")
    print("按鍵：1~9 重畫格位、S 存檔、B 切換提示音、Q 結束。" if show else "無視窗模式：按 Ctrl+C 結束。")

    trackers = [SlotTracker(s) for s in slots]
    mouse_state = {"editing": None, "dragging": False, "start": None, "cur": None, "frame_size": (0, 0)}
    if show:
        cv2.namedWindow(WIN)
        cv2.setMouseCallback(WIN, make_mouse_callback(mouse_state, slots))

    alarm_on = False
    siren = Siren()
    fail_since = None
    last_remind = 0.0
    frames = 0
    bg_threads = []

    try:
        while True:
            frame = src.read()
            now = time.monotonic()
            if frame is None:
                if fail_since is None:
                    fail_since = last_remind = now
                    print(f"{clock()} 拿不到畫面，狀態維持不變，持續重試中…")
                elif now - last_remind >= FAIL_REMIND:
                    last_remind = now
                    print(f"{clock()} 還是拿不到畫面（{now - fail_since:.0f} 秒了），請檢查連線或電源。")
                key = pressed_quit_key(show, 500)
                if key in (ord("q"), ord("Q"), 27):
                    break
                continue

            if fail_since is not None:
                print(f"{clock()} 畫面恢復了（中斷 {now - fail_since:.0f} 秒）")
                fail_since = None

            fh, fw = frame.shape[:2]
            mouse_state["frame_size"] = (fw, fh)
            rects = [slot_rect(s["box"], fw, fh) for s in slots]

            found, _ = detect(frame, colors, min_area, denoise_size)

            pending_alarms = []
            for tracker, rect in zip(trackers, rects):
                kind, wcolor = observe_slot(tracker.slot, rect, found)
                alarm = tracker.update(kind, wcolor, now, confirm_frames, timeout_seconds)
                if alarm is not None:
                    pending_alarms.append((tracker, alarm))

            annotated = draw_scene(
                frame, found, colors, trackers, rects, now, timeout_seconds, mouse_state, sound_enabled
            )

            # 非阻塞系統輸出：聲音與 Gmail（附帶最新標註截圖）
            alarm_active = any(tr.state in ("OVERDUE", "WRONG") for tr in trackers)
            if siren_mode:
                if sound_enabled and alarm_active:
                    siren.start()
                elif siren.active:
                    siren.stop()
            elif pending_alarms and sound_enabled:
                trigger_beep()

            bg_threads = [t for t in bg_threads if t.is_alive()]
            for tracker, (event_type, reason) in pending_alarms:
                if tracker.last_notify is not None and now - tracker.last_notify < cooldown_seconds:
                    left = math.ceil(cooldown_seconds - (now - tracker.last_notify))
                    print(f"  [{tracker.slot['label']}] 冷卻中，{left} 秒內不再發通知")
                    continue
                tracker.last_notify = now
                if gmail:
                    subject = f"【物件歸位偵測｜{team}】{tracker.slot['label']}：{reason}"
                    body = (
                        f"組別：{team}\n"
                        f"格位：{tracker.slot['label']}\n"
                        f"事件：{reason}\n"
                        f"時間：{datetime.now():%Y-%m-%d %H:%M:%S}\n\n"
                        "附件是警報當下的畫面。這是課堂練習用的簡易系統，請以現場狀況為準。"
                    )
                    t = threading.Thread(
                        target=_mail_worker, args=(gmail, subject, body, snapshot_jpeg(annotated)), daemon=True
                    )
                    t.start()
                    bg_threads.append(t)

            # ESP32-CAM 紅燈雙向回饋
            if has_led and alarm_active != alarm_on:
                alarm_on = alarm_active
                t = set_red_led(src, alarm_on, background=True)
                if t is not None:
                    bg_threads.append(t)

            if show:
                cv2.imshow(WIN, annotated)

            frames += 1
            if args.max_frames is not None and frames >= args.max_frames:
                break

            key = pressed_quit_key(show, 1)
            if key in (ord("q"), ord("Q"), 27):
                break
            if ord("1") <= key <= ord("9"):
                idx = key - ord("1")
                if idx < len(slots):
                    mouse_state["editing"] = idx
                    mouse_state["dragging"] = False
                    print(f"請在 {WIN} 視窗用滑鼠左鍵拖曳，框出第 {idx + 1} 格（{slots[idx]['label']}）的位置。")
            elif key in (ord("s"), ord("S")):
                save_slots_to_config(config_path, slots)
                print(f"已將格位設定存到 {config_path}")
            elif key in (ord("b"), ord("B")):
                sound_enabled = not sound_enabled
                if not sound_enabled:
                    siren.stop()
                print(f"警報聲已{'開啟' if sound_enabled else '關閉'}")
    except KeyboardInterrupt:
        pass
    finally:
        siren.stop()
        if has_led and alarm_on:
            set_red_led(src, False, background=False)
        for t in bg_threads:
            t.join(timeout=2)
        src.close()
        if show:
            cv2.destroyAllWindows()
        print("已結束。")


if __name__ == "__main__":
    main()
