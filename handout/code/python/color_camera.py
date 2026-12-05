"""
色彩辨識的畫面來源：color_pick.py、color_track.py 都用這支（四支 py 放在同一個資料夾）
直接執行會印出相機回報的參數，比較看看「每台相機看得到、調得到的東西不一樣」：
  uv run color_camera.py --source 0 [--size 1280x720] [--backend auto]
  --source   0：電腦內建或 USB 網路攝影機（預設）；1：第二支鏡頭
             usb：用 USB 線連著的 ESP32-CAM（color_cam 的程式，自動找序列埠）
             COM3（Windows）或 /dev/cu.usbserial-xxx（macOS）：指定序列埠；
               後面可加 @速率，例如 usb@2000000（要和韌體的 SERIAL_BAUD 一樣）
             http://ESP32-CAM的IP/capture 或 http://IP:81/stream：Wi-Fi 模式的 ESP32-CAM
             圖片或影片檔的路徑
  --size     網路攝影機的解析度，例如 1280x720；不設就用相機預設
  --backend  網路攝影機用哪一種驅動介面：auto（預設）、dshow、msmf（Windows）、
             v4l2（Linux）、avfoundation（macOS）
需要套件：opencv-python、numpy、requests、pyserial。
"""

import argparse
import json
import re
import struct
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

import cv2
import numpy as np
import requests

try:
    import serial
    from serial.tools import list_ports
except ImportError:  # 沒裝 pyserial 時，只有 USB 來源不能用
    serial = None
    list_ports = None

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
BACKENDS = {
    "auto": cv2.CAP_ANY,
    "dshow": cv2.CAP_DSHOW,
    "msmf": cv2.CAP_MSMF,
    "v4l2": cv2.CAP_V4L2,
    "avfoundation": cv2.CAP_AVFOUNDATION,
}

# 網路攝影機要問的參數。OpenCV 讀不到時回傳 -1；有些 backend 不支援時回 0
PROPS = [
    ("自動白平衡 AUTO_WB", cv2.CAP_PROP_AUTO_WB),
    ("白平衡色溫 WB_TEMPERATURE", cv2.CAP_PROP_WB_TEMPERATURE),
    ("自動曝光 AUTO_EXPOSURE", cv2.CAP_PROP_AUTO_EXPOSURE),
    ("曝光 EXPOSURE", cv2.CAP_PROP_EXPOSURE),
    ("增益 GAIN", cv2.CAP_PROP_GAIN),
    ("亮度 BRIGHTNESS", cv2.CAP_PROP_BRIGHTNESS),
    ("飽和度 SATURATION", cv2.CAP_PROP_SATURATION),
]


def show_value(v):
    if v == -1:
        return "不支援或不回報"
    if v == 0:
        return "0（不支援或不回報，也可能真的是 0）"
    return f"{v:g}"


def camera_base(source):
    """http://IP/capture → http://IP。:81/stream 的設定網址在 80 埠，所以去掉 :81。"""
    parts = urlsplit(source)
    host = parts.hostname
    if parts.port and parts.port != 81:
        host += f":{parts.port}"
    return f"{parts.scheme}://{host}"


# ---------- USB 序列埠（color_cam 韌體的 USB 模式） ----------

DEFAULT_BAUD = 921600
PACKET_MAGIC = b"\xa5SLB"
MAX_PACKET = 512 * 1024
SERIAL_PATTERN = re.compile(r"^(usb|com\d+|/dev/\S+)(@\d+)?$", re.IGNORECASE)
# ESP32-CAM 燒錄底板常見的 USB 轉序列晶片：CH340（1A86）、CP210x（10C4）、FTDI（0403）
USB_SERIAL_VIDS = {0x1A86, 0x10C4, 0x0403}


def is_serial_source(source: str) -> bool:
    return bool(SERIAL_PATTERN.match(str(source).strip()))


def is_esp32_source(source: str) -> bool:
    """ESP32-CAM 來源（Wi-Fi 網址或 USB）才有白平衡、紅燈這些設定。"""
    s = str(source).strip()
    return s.startswith(("http://", "https://")) or is_serial_source(s)


def find_usb_ports():
    """列出像 ESP32-CAM 燒錄底板的序列埠，回傳 [(埠名, 說明), ...]。"""
    if list_ports is None:
        return []
    found = []
    for p in list_ports.comports():
        if p.vid in USB_SERIAL_VIDS:
            found.append((p.device, p.description or ""))
    return sorted(found)


class CameraError(Exception):
    """和 ESP32-CAM 溝通失敗；訊息直接給學生看。"""


class SerialCam:
    """透過 USB 序列埠和 color_cam 韌體溝通：拍照、讀設定、改設定。"""

    def __init__(self, source: str):
        if serial is None:
            raise CameraError("沒有安裝 pyserial，不能用 USB 來源：請重新執行一鍵安裝")
        name, _, baud = str(source).strip().partition("@")
        self.baud = int(baud) if baud else DEFAULT_BAUD
        if name.lower() == "usb":
            ports = find_usb_ports()
            if not ports:
                raise CameraError("找不到 USB 板子：確認燒錄底板有插好、USB 線能傳資料、CH340 驅動已安裝")
            name = ports[0][0]
        elif name.lower().startswith("com"):
            name = name.upper()
        self.port = name
        self.lock = threading.Lock()
        self.buf = bytearray()
        self.ser = serial.Serial()
        self.ser.port = self.port
        self.ser.baudrate = self.baud
        self.ser.timeout = 0.2
        # 打開序列埠前先放掉 DTR、RTS：燒錄底板用這兩條線讓板子重開或進入燒錄模式
        self.ser.dtr = False
        self.ser.rts = False
        try:
            self.ser.open()
        except (serial.SerialException, OSError) as e:
            raise CameraError(
                f"打不開 {self.port}：可能被別的程式占用（Arduino 序列埠監控視窗、或另一個正在跑的步驟），"
                f"先關掉再試一次。（{e}）"
            ) from None
        self._wait_ready()

    def _wait_ready(self, seconds=6.0):
        """板子可能剛開機（相機初始化約 2 秒），一直 PING 到有回應為止。"""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.ser.reset_input_buffer()
            self.buf.clear()
            try:
                kind, data = self._request(b"PING", timeout=0.8)
            except CameraError:
                continue
            if kind == "T" and data.startswith(b"PONG"):
                return
        self.close()
        raise CameraError(
            f"{self.port} 沒有回應：確認板子燒的是新版 color_cam、速率是 {self.baud}；"
            "仍不行就按一下底板的 RST 鍵再試"
        )

    def _read_packet(self, timeout):
        deadline = time.monotonic() + timeout
        while True:
            i = self.buf.find(PACKET_MAGIC)
            if i < 0:
                # 開機訊息或雜訊：只留最後幾個位元組，以免標頭被切成兩半
                del self.buf[: max(0, len(self.buf) - len(PACKET_MAGIC) + 1)]
            else:
                del self.buf[:i]
                if len(self.buf) >= 9:
                    kind = chr(self.buf[4])
                    (length,) = struct.unpack_from("<I", self.buf, 5)
                    if kind not in "JT" or length > MAX_PACKET:
                        del self.buf[:1]  # 假標頭，往後找
                        continue
                    if len(self.buf) >= 9 + length:
                        data = bytes(self.buf[9 : 9 + length])
                        del self.buf[: 9 + length]
                        return kind, data
            if time.monotonic() > deadline:
                raise CameraError(f"{self.port} 等不到回應（超過 {timeout:g} 秒）")
            try:
                chunk = self.ser.read(max(1, self.ser.in_waiting))
            except (serial.SerialException, OSError) as e:
                raise CameraError(f"{self.port} 斷線了：USB 線是不是鬆了？（{e}）") from None
            self.buf += chunk

    def _request(self, command: bytes, timeout=3.0):
        try:
            self.ser.write(command + b"\n")
        except (serial.SerialException, OSError) as e:
            raise CameraError(f"{self.port} 斷線了：USB 線是不是鬆了？（{e}）") from None
        return self._read_packet(timeout)

    def request(self, command: str, timeout=3.0):
        with self.lock:
            return self._request(command.encode("ascii"), timeout)

    def capture(self):
        """拍一張，回傳 JPEG 位元組。"""
        kind, data = self.request("CAP", timeout=4.0)
        if kind != "J":
            raise CameraError(data.decode("utf-8", "replace"))
        return data

    def status(self) -> dict:
        kind, data = self.request("STATUS")
        try:
            return json.loads(data.decode("utf-8"))
        except ValueError:
            raise CameraError(f"STATUS 回應看不懂：{data[:80]!r}") from None

    def control(self, var: str, val: int):
        kind, data = self.request(f"SET {var} {int(val)}")
        text = data.decode("utf-8", "replace")
        if text != "OK":
            raise CameraError(text.removeprefix("ERR ").strip())

    def close(self):
        try:
            self.ser.close()
        except Exception:
            pass


def camera_status(source: str) -> dict:
    """讀一次 ESP32-CAM 目前的設定（Wi-Fi 或 USB 都可以）。"""
    if is_serial_source(source):
        cam = SerialCam(source)
        try:
            return cam.status()
        finally:
            cam.close()
    try:
        r = requests.get(f"{camera_base(source)}/status", timeout=3, proxies={"http": None, "https": None})
        r.raise_for_status()
        return r.json()
    except (requests.RequestException, ValueError) as e:
        raise CameraError(f"讀不到 /status：{e}") from None


def camera_control(source: str, var: str, val: int):
    """改一項 ESP32-CAM 設定，例如 camera_control("usb", "awb", 0)。"""
    if is_serial_source(source):
        cam = SerialCam(source)
        try:
            cam.control(var, val)
        finally:
            cam.close()
        return
    try:
        r = requests.get(
            f"{camera_base(source)}/control",
            params={"var": var, "val": str(int(val))},
            timeout=3,
            proxies={"http": None, "https": None},
        )
        r.raise_for_status()
    except requests.RequestException as e:
        raise CameraError(str(e)) from None


def parse_size(text):
    """'1280x720' → (1280, 720)。"""
    try:
        w, h = text.lower().replace("×", "x").split("x")
        return int(w), int(h)
    except ValueError:
        raise argparse.ArgumentTypeError("解析度要寫成 寬x高，例如 1280x720") from None


class Source:
    """網路攝影機、ESP32-CAM 網址、圖片、影片，都用 read() 拿一張畫面。"""

    def __init__(self, src: str, size=None, backend="auto"):
        self.src = src
        self.cap = None
        self.url = None
        self.image = None
        self.serial = None
        if is_serial_source(src):
            self.kind = "ESP32-CAM（USB）"
            try:
                self.serial = SerialCam(src)
            except CameraError as e:
                raise SystemExit(str(e)) from None
        elif src.isdigit():
            self.kind = "網路攝影機"
            self.cap = cv2.VideoCapture(int(src), BACKENDS[backend])
            if self.cap.isOpened() and size:
                self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
                self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])
        elif src.startswith("http"):
            self.kind = "ESP32-CAM"
            if src.rstrip("/").endswith("/capture"):
                self.url = src  # 每次要一張最新的
            else:
                self.cap = cv2.VideoCapture(src)  # :81/stream 連續畫面
        elif Path(src).suffix.lower() in IMAGE_EXT:
            self.kind = "圖片"
            self.image = cv2.imread(src)
            if self.image is None:
                raise SystemExit(f"讀不到圖片：{src}")
        else:
            self.kind = "影片"
            self.cap = cv2.VideoCapture(src)
        if self.cap is not None and not self.cap.isOpened():
            raise SystemExit(f"打不開 {src}：鏡頭被別的程式用著、編號不對、backend 不支援、檔案不存在，或網址打錯")

    @property
    def is_esp32(self):
        return self.kind.startswith("ESP32-CAM")

    def read(self):
        if self.image is not None:
            return self.image.copy()
        if self.serial is not None:
            try:
                data = self.serial.capture()
            except CameraError as e:
                print(f"拿不到畫面：{e}")
                return None
            return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if self.url:
            try:
                r = requests.get(self.url, timeout=5)
                r.raise_for_status()
            except requests.RequestException as e:
                print(f"拿不到畫面：{e}")
                return None
            return cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
        ok, frame = self.cap.read()
        return frame if ok else None

    def info(self):
        """回傳 [(名稱, 值), ...]：相機回報的參數。"""
        rows = [("類型", self.kind)]
        if self.serial is not None:
            rows.append(("序列埠", f"{self.serial.port}（{self.serial.baud}）"))
            try:
                rows += list(self.serial.status().items())
            except CameraError as e:
                rows.append(("STATUS", f"讀不到（{e}）"))
        elif self.kind == "ESP32-CAM":
            base = camera_base(self.src)
            try:
                r = requests.get(f"{base}/status", timeout=3)
                r.raise_for_status()
                rows += list(r.json().items())  # color_cam 的 /status
            except (requests.RequestException, ValueError) as e:
                rows.append(("/status", f"讀不到（{e}）：板子上不是 color_cam 的程式？"))
        if self.cap is not None:
            rows.append(("FPS", show_value(self.cap.get(cv2.CAP_PROP_FPS))))
        if self.kind == "網路攝影機":
            rows.append(("backend", self.cap.getBackendName()))
            rows += [(name, show_value(self.cap.get(prop))) for name, prop in PROPS]
        return rows

    def control(self, var: str, val: int):
        """改 ESP32-CAM 的設定（USB 共用已開著的序列埠）。失敗時丟 CameraError。"""
        if self.serial is not None:
            self.serial.control(var, val)
        elif self.kind == "ESP32-CAM":
            camera_control(self.src, var, val)
        else:
            raise CameraError(f"{self.kind} 沒有這項設定")

    def close(self):
        if self.cap is not None:
            self.cap.release()
        if self.serial is not None:
            self.serial.close()


def add_source_args(parser):
    """color_pick.py、color_track.py 共用的參數。"""
    parser.add_argument("--source", default="0",
                        help="0、1（網路攝影機）、usb 或 COM3（USB 連著的 ESP32-CAM）、"
                             "ESP32-CAM 的 /capture 或 :81/stream 網址、圖片或影片檔")
    parser.add_argument("--size", type=parse_size, help="網路攝影機的解析度，例如 1280x720")
    parser.add_argument("--backend", default="auto", choices=list(BACKENDS), help="網路攝影機的驅動介面")


def open_source(args):
    return Source(args.source, args.size, args.backend)


def text_width(text):
    """終端機裡中文字佔兩格。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in str(text))


def main():
    parser = argparse.ArgumentParser(description="印出相機回報的參數")
    add_source_args(parser)
    args = parser.parse_args()

    src = open_source(args)
    frame = src.read()  # 有些相機要拿到第一張畫面，解析度才會正確
    rows = src.info()
    rows.insert(1, ("實際解析度", f"{frame.shape[1]}×{frame.shape[0]}" if frame is not None else "拿不到畫面"))
    width = max(text_width(name) for name, _ in rows)
    for name, value in rows:
        print(f"{name}{' ' * (width - text_width(name))}  {value}")
    src.close()


if __name__ == "__main__":
    main()
