"""
色彩辨識 1：在畫面上點便利貼取樣，算出這個顏色的 HSV 範圍，存到 color.json
執行：uv run color_pick.py --source 來源 --name 顏色名稱 [--config color.json]
  --source   0：電腦內建或 USB 網路攝影機（預設）；1：第二支鏡頭
             usb：USB 線連著的 ESP32-CAM（color_cam 的程式）
             http://ESP32-CAM的IP/capture 或 http://IP:81/stream：Wi-Fi 模式的 ESP32-CAM
             圖片或影片檔的路徑
  --size     網路攝影機的解析度，例如 1280x720；--backend 見 color_camera.py
  --name     顏色名稱，例如 yellow、pink（用英文，畫面上的字才顯示得出來）
  --config   存到哪個檔案，預設是這個程式同一個資料夾的 color.json
image 視窗（畫面）：在便利貼上按滑鼠左鍵取樣，亮的地方、暗的地方都點幾下。
mask 視窗（遮罩）：白色是範圍內的像素；滑桿可以手動微調範圍。
按鍵：S 存檔；R 或滑鼠右鍵清除樣本；空白鍵暫停／繼續畫面；Q 或 Esc 結束。
需要套件：opencv-python、numpy、requests、pyserial；同一個資料夾要有 color_camera.py。
"""

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np

from color_camera import add_source_args, open_source  # 同一個資料夾的 color_camera.py

# 視窗標題用英文：中文標題在 Windows 上可能變成亂碼
WIN = "image"
MASK_WIN = "mask"
PATCH = 5           # 每次點擊取周圍 5×5 個像素
H_PERCENT = (2, 98) # H 取樣本的 2%–98%，去掉少數離群的點
H_MARGIN = 4        # H 範圍兩邊再各放寬一點（OpenCV 的 H 是 0–179，1 格是 2 度）
SV_PERCENT = 2      # S、V 的下限取樣本最低的 2%
SV_MARGIN = 30      # 下限再往下放寬一點，比較暗、比較淡的地方也收進來

# 滑桿：名稱、最大值。還沒取樣時先用 START 的寬鬆範圍（H 整圈、S 和 V 去掉太淡太暗的）
SLIDERS = {"H min": 179, "H max": 179, "S min": 255, "S max": 255, "V min": 255, "V max": 255}
KEYS = {"H min": "h_min", "H max": "h_max", "S min": "s_min", "S max": "s_max", "V min": "v_min", "V max": "v_max"}
START = {"h_min": 0, "h_max": 179, "s_min": 80, "s_max": 255, "v_min": 80, "v_max": 255}

DEFAULT_CONFIG = Path(__file__).with_name("color.json")


# ---------- 取樣、算範圍 ----------

def sample_patch(hsv, x, y, size=PATCH):
    """取 (x, y) 周圍 size×size 個像素的 HSV，回傳 N×3 的陣列。靠近邊緣時只取畫面內的部分。"""
    r = size // 2
    h, w = hsv.shape[:2]
    patch = hsv[max(0, y - r):min(h, y + r + 1), max(0, x - r):min(w, x + r + 1)]
    return patch.reshape(-1, 3)


def hue_range(hues):
    """由樣本的 H 算出範圍。紅色、粉紅色會同時有接近 0 和接近 179 的值，
    所以試兩種切法：直接算，或先把色相環轉半圈（+90）再算，選比較窄的那個。
    回傳 (h_min, h_max)；h_min > h_max 代表範圍跨過 0。"""
    hues = hues.astype(int)
    best = None
    for shift in (0, 90):
        shifted = (hues + shift) % 180
        lo, hi = np.percentile(shifted, H_PERCENT)
        if best is None or hi - lo < best[1] - best[0]:
            best = (lo, hi, shift)
    lo, hi, shift = best
    lo, hi = int(np.floor(lo)) - H_MARGIN, int(np.ceil(hi)) + H_MARGIN
    if hi - lo >= 160:
        return 0, 179  # 幾乎整圈：樣本的顏色太雜（例如點到白、灰的地方），乾脆整圈都要
    return (lo - shift) % 180, (hi - shift) % 180


def range_from_samples(samples):
    """samples：N×3 的 HSV 陣列。回傳 {"h_min":..,"h_max":..,"s_min":..,"s_max":..,"v_min":..,"v_max":..}。
    S、V 只設下限：便利貼被照亮時會更鮮豔、更亮，上限放到 255。"""
    h_min, h_max = hue_range(samples[:, 0])
    s_min = max(0, int(np.percentile(samples[:, 1], SV_PERCENT)) - SV_MARGIN)
    v_min = max(0, int(np.percentile(samples[:, 2], SV_PERCENT)) - SV_MARGIN)
    return {"h_min": h_min, "h_max": h_max, "s_min": s_min, "s_max": 255, "v_min": v_min, "v_max": 255}


def color_mask(hsv, rng):
    """回傳黑白遮罩：顏色在範圍內的像素是白色（255）。h_min > h_max 代表跨過 0。"""
    lo_s, hi_s, lo_v, hi_v = rng["s_min"], rng["s_max"], rng["v_min"], rng["v_max"]
    if rng["h_min"] <= rng["h_max"]:
        return cv2.inRange(hsv, (rng["h_min"], lo_s, lo_v), (rng["h_max"], hi_s, hi_v))
    # 跨過 0：H ≥ h_min 或 H ≤ h_max 都算
    return (cv2.inRange(hsv, (rng["h_min"], lo_s, lo_v), (179, hi_s, hi_v))
            | cv2.inRange(hsv, (0, lo_s, lo_v), (rng["h_max"], hi_s, hi_v)))


def save_color(path, name, rng):
    """把一種顏色寫進 color.json：檔案裡其他顏色保留，同名的覆蓋。"""
    path = Path(path)
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise SystemExit(f"{path} 的格式壞了，先修好或刪掉再存：{e}")
    data[name] = {k: int(rng[k]) for k in START}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return data


def format_range(rng):
    h = f"H {rng['h_min']}–{rng['h_max']}"
    if rng["h_min"] > rng["h_max"]:
        h += "（跨過 0）"
    return f"{h}、S {rng['s_min']}–{rng['s_max']}、V {rng['v_min']}–{rng['v_max']}"


# ---------- 視窗 ----------

state = {"frame": None, "samples": [], "changed": False}


def on_click(event, x, y, flags, param):
    frame = state["frame"]
    if frame is None:
        return
    if event == cv2.EVENT_LBUTTONDOWN:
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        patch = sample_patch(hsv, x, y)
        state["samples"].append(patch)
        state["changed"] = True
        h, s, v = patch.mean(axis=0)
        print(f"第 {len(state['samples'])} 次取樣 ({x}, {y})：平均 H={h:.0f} S={s:.0f} V={v:.0f}")
    elif event == cv2.EVENT_RBUTTONDOWN:
        clear_samples()


def clear_samples():
    state["samples"].clear()
    print("樣本清除了")


def set_sliders(rng):
    for name, key in KEYS.items():
        cv2.setTrackbarPos(name, MASK_WIN, int(rng[key]))


def read_sliders():
    return {key: cv2.getTrackbarPos(name, MASK_WIN) for name, key in KEYS.items()}


def main():
    parser = argparse.ArgumentParser(description="取樣並調出顏色範圍")
    add_source_args(parser)
    parser.add_argument("--name", required=True, help="顏色名稱，例如 yellow")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="存檔位置，預設 color.json")
    args = parser.parse_args()

    src = open_source(args)
    cv2.namedWindow(WIN)
    cv2.setMouseCallback(WIN, on_click)
    cv2.namedWindow(MASK_WIN)
    for name, top in SLIDERS.items():
        cv2.createTrackbar(name, MASK_WIN, START[KEYS[name]], top, lambda v: None)
    print(f"在 {WIN} 視窗點便利貼取樣（{args.name}）。S 存檔、R 清除、空白鍵暫停、Q 結束。")

    paused = False
    fails = 0
    frame = None
    while True:
        if not paused or frame is None:
            new = src.read()
            if new is None:
                fails += 1
                if fails >= 10:
                    print("連續 10 次沒有畫面，結束")
                    break
                time.sleep(0.5)
                continue
            fails = 0
            frame = new
        state["frame"] = frame

        if state["changed"]:  # 有新樣本：重算範圍，滑桿跳過去
            rng = range_from_samples(np.concatenate(state["samples"]))
            set_sliders(rng)
            print(f"  目前範圍：{format_range(rng)}")
            state["changed"] = False

        mask = color_mask(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV), read_sliders())
        cv2.imshow(WIN, frame)
        cv2.imshow(MASK_WIN, mask)

        key = cv2.waitKey(30) & 0xFF
        if key in (ord("q"), ord("Q"), 27):
            break
        if key in (ord("r"), ord("R")):
            clear_samples()
        if key == ord(" "):
            paused = not paused
            print("畫面暫停" if paused else "畫面繼續")
        if key in (ord("s"), ord("S")):
            rng = read_sliders()  # 存滑桿上的值，手動微調過的也算
            data = save_color(args.config, args.name, rng)
            print(f"存到 {args.config}：{args.name} = {format_range(rng)}")
            print(f"  檔案裡現在有：{'、'.join(data)}")

    src.close()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
