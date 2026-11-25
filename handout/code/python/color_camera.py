"""
色彩辨識的畫面來源：color_pick.py、color_track.py 都用這支（四支 py 放在同一個資料夾）
直接執行會印出相機回報的參數，比較看看「每台相機看得到、調得到的東西不一樣」：
  uv run color_camera.py --source 0 [--size 1280x720] [--backend auto]
  --source   0：電腦內建或 USB 網路攝影機（預設）；1：第二支鏡頭
             http://ESP32-CAM的IP/capture 或 http://IP:81/stream：ESP32-CAM（color_cam 的程式）
             圖片或影片檔的路徑
  --size     網路攝影機的解析度，例如 1280x720；不設就用相機預設
  --backend  網路攝影機用哪一種驅動介面：auto（預設）、dshow、msmf（Windows）、
             v4l2（Linux）、avfoundation（macOS）
需要套件：opencv-python、numpy、requests。
"""

import argparse
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

import cv2
import numpy as np
import requests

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
        if src.isdigit():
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

    def read(self):
        if self.image is not None:
            return self.image.copy()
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
        if self.kind == "ESP32-CAM":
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

    def close(self):
        if self.cap is not None:
            self.cap.release()


def add_source_args(parser):
    """color_pick.py、color_track.py 共用的參數。"""
    parser.add_argument("--source", default="0",
                        help="0、1（網路攝影機）、ESP32-CAM 的 /capture 或 :81/stream 網址、圖片或影片檔")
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
