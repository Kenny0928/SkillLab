"""
色彩辨識 2：依 color.json 的範圍，在畫面裡找出每一種顏色的便利貼，一邊看一邊調範圍
執行：uv run color_track.py --source 來源 [--config color.json] [--min-area 800]
  --source    0：電腦內建或 USB 網路攝影機（預設）；1：第二支鏡頭
              usb：USB 線連著的 ESP32-CAM（color_cam 的程式）
              http://ESP32-CAM的IP/capture 或 http://IP:81/stream：Wi-Fi 模式的 ESP32-CAM
              圖片或影片檔的路徑
  --size      網路攝影機的解析度，例如 1280x720；--backend 見 color_camera.py
  --config    顏色範圍檔，由 color_pick.py 產生；預設是這個程式同一個資料夾的 color.json
  --min-area  面積（像素數）小於這個值的區域當作雜訊，不標；之後可以用滑桿改
tune 視窗（調整）：上面是滑桿，下面是目前選的顏色的遮罩。拉了馬上看得到效果。
  color       選要調哪一種顏色（編號照 color.json 的順序，名稱顯示在畫面左上角）
  H min～V max 這個顏色的範圍；H min 比 H max 大代表跨過 0
  denoise     去雜訊的方塊邊長（像素），0 是不去雜訊
  min area    最小面積
按鍵：A 切換「只標最大的一塊／標出全部」；M 切換畫面和目前選的顏色的遮罩；
      S 把所有顏色的範圍存回 color.json；Q 或 Esc 結束（沒按 S 就不會存）。
需要套件：opencv-python、numpy、requests、pyserial；同一個資料夾要有 color_camera.py、color_pick.py。
"""

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np

from color_camera import add_source_args, open_source  # 同一個資料夾的 color_camera.py
# 做遮罩、存檔和取樣用同一套寫法，所以直接拿 color_pick.py 的
from color_pick import KEYS, SLIDERS, color_mask, format_range, save_color

# 視窗標題用英文：中文標題在 Windows 上可能變成亂碼
WIN = "image"
TUNE_WIN = "tune"
DENOISE = 5        # 去雜訊方塊的初始邊長：5×5
DENOISE_MAX = 15
AREA_MAX = 20000
DEFAULT_CONFIG = Path(__file__).with_name("color.json")


# ---------- 找顏色 ----------

def load_colors(path):
    """讀 color.json，回傳 {名稱: 範圍}。"""
    path = Path(path)
    if not path.exists():
        raise SystemExit(f"找不到 {path}：先用 color_pick.py 取樣存檔")
    data = json.loads(path.read_text(encoding="utf-8"))
    for name, rng in data.items():
        missing = [k for k in KEYS.values() if k not in rng]
        if missing:
            raise SystemExit(f"{path} 裡的 {name} 少了 {'、'.join(missing)}")
    if not data:
        raise SystemExit(f"{path} 裡沒有任何顏色")
    return data


def denoise(mask, size):
    """用 size×size 的方塊去雜訊；size 是 0 或 1 就不做。
    開運算（先縮再脹）：比方塊小的白點會消失。閉運算（先脹再縮）：比方塊小的黑洞會補起來。
    方塊越大，去得越乾淨，但目標的尖角和細的部分也會被削掉。"""
    if size <= 1:
        return mask
    kernel = np.ones((size, size), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)


def find_blobs(mask, min_area):
    """找出遮罩裡面積大於 min_area 的白色區域，由大到小排好。
    每一塊是 {"area", "center", "box"}；box 是外框的 (x, y, 寬, 高)。"""
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    blobs = []
    for c in contours:
        area = cv2.contourArea(c)
        if area < min_area:
            continue  # 太小的當作雜訊
        x, y, w, h = cv2.boundingRect(c)
        blobs.append({"area": int(area), "center": (x + w // 2, y + h // 2), "box": (x, y, w, h)})
    return sorted(blobs, key=lambda b: b["area"], reverse=True)


def detect(frame, colors, min_area, denoise_size=DENOISE):
    """每一種顏色都找一次。回傳 ({名稱: 區域清單}, {名稱: 遮罩})。"""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    found, masks = {}, {}
    for name, rng in colors.items():
        masks[name] = denoise(color_mask(hsv, rng), denoise_size)
        found[name] = find_blobs(masks[name], min_area)
    return found, masks


def summarize(found, show_all):
    """整理成一行，例如「yellow：中心 (312, 188) 面積 5230｜pink：沒找到」。"""
    parts = []
    for name, blobs in found.items():
        if not blobs:
            parts.append(f"{name}：沒找到")
        elif not show_all or len(blobs) == 1:
            b = blobs[0]
            parts.append(f"{name}：中心 {b['center']} 面積 {b['area']}")
        else:
            each = "、".join(f"{b['center']} {b['area']}" for b in blobs)
            parts.append(f"{name}：{len(blobs)} 塊，中心和面積 {each}")
    return "｜".join(parts)


def box_color(rng):
    """外框用的顏色：範圍中間的 H，配上最鮮豔、最亮，轉回 BGR。"""
    h_min, h_max = rng["h_min"], rng["h_max"]
    if h_min > h_max:
        h_max += 180  # 跨過 0：先接起來再取中間
    hue = (h_min + h_max) // 2 % 180
    bgr = cv2.cvtColor(np.uint8([[[hue, 255, 255]]]), cv2.COLOR_HSV2BGR)[0, 0]
    return tuple(int(v) for v in bgr)


def draw(out, found, colors, show_all):
    for name, blobs in found.items():
        color = box_color(colors[name])
        for b in (blobs if show_all else blobs[:1]):
            x, y, w, h = b["box"]
            cv2.rectangle(out, (x, y), (x + w, y + h), color, 2)
            cv2.circle(out, b["center"], 5, (0, 0, 255), -1)
            text = f"{name} {b['area']}"
            for c, thick in (((0, 0, 0), 4), (color, 2)):  # 黑色外框讓字看得清楚
                cv2.putText(out, text, (x, max(20, y - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, c, thick, cv2.LINE_AA)


def label(img, text):
    """左上角寫字：先畫黑色粗字當外框，再畫白字。"""
    for color, thick in (((0, 0, 0), 5), ((255, 255, 255), 2)):
        cv2.putText(img, text, (12, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, thick, cv2.LINE_AA)


# ---------- 滑桿（只處理數字，不碰視窗，方便測試） ----------

def slider_values(colors, names, index):
    """要顯示在滑桿上的值：顏色編號，加上那個顏色的範圍。"""
    rng = colors[names[index]]
    return {"color": index, **{slider: rng[key] for slider, key in KEYS.items()}}


def apply_sliders(colors, names, index, values):
    """values 是滑桿目前的值。回傳 (現在選的顏色編號, 是否換了顏色)。
    換了顏色：不改任何範圍，呼叫的人要把滑桿跳到新顏色的值。
    沒換：把滑桿的值寫進目前這個顏色的範圍。"""
    new = min(values["color"], len(names) - 1)
    if new != index:
        return new, True
    colors[names[index]].update({key: int(values[slider]) for slider, key in KEYS.items()})
    return index, False


def save_all(path, colors):
    """把每個顏色的範圍寫回 color.json；檔案裡其他顏色保留（color_pick.py 的 save_color）。"""
    for name, rng in colors.items():
        save_color(path, name, rng)


# ---------- 視窗 ----------

def open_tune_window(count, min_area):
    cv2.namedWindow(TUNE_WIN)
    cv2.createTrackbar("color", TUNE_WIN, 0, max(count - 1, 1), lambda v: None)  # 至少要 0–1 才拉得動
    for slider, top in SLIDERS.items():
        cv2.createTrackbar(slider, TUNE_WIN, 0, top, lambda v: None)
    cv2.createTrackbar("denoise", TUNE_WIN, DENOISE, DENOISE_MAX, lambda v: None)
    cv2.createTrackbar("min area", TUNE_WIN, min(min_area, AREA_MAX), AREA_MAX, lambda v: None)


def read_trackbars():
    return {name: cv2.getTrackbarPos(name, TUNE_WIN) for name in ["color", *SLIDERS, "denoise", "min area"]}


def set_trackbars(values):
    for name, v in values.items():
        cv2.setTrackbarPos(name, TUNE_WIN, int(v))


# ---------- 主程式 ----------

def main():
    parser = argparse.ArgumentParser(description="依顏色找出便利貼，一邊看一邊調範圍")
    add_source_args(parser)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="顏色範圍檔，預設 color.json")
    parser.add_argument("--min-area", type=int, default=800, help="面積小於這個值的不標")
    args = parser.parse_args()

    colors = load_colors(args.config)
    names = list(colors)
    print(f"要找的顏色：{'、'.join(f'{i} {n}' for i, n in enumerate(names))}")
    src = open_source(args)
    open_tune_window(len(names), args.min_area)
    index = 0
    set_trackbars(slider_values(colors, names, index))
    print("A 全部／最大、M 遮罩、S 存檔、Q 結束。")

    show_all = False
    show_mask = False
    fails = 0
    last_print = 0.0
    while True:
        frame = src.read()
        if frame is None:
            fails += 1
            if fails >= 10:
                print("連續 10 次沒有畫面，結束")
                break
            time.sleep(0.5)
            continue
        fails = 0

        values = read_trackbars()
        index, switched = apply_sliders(colors, names, index, values)
        if switched or values["color"] != index:  # 換了顏色，或拉到超過最後一個
            set_trackbars(slider_values(colors, names, index))
            print(f"調整 {names[index]}：{format_range(colors[names[index]])}")

        found, masks = detect(frame, colors, values["min area"], values["denoise"])
        name = names[index]
        out = cv2.cvtColor(masks[name], cv2.COLOR_GRAY2BGR) if show_mask else frame.copy()
        draw(out, found, colors, show_all)
        # 畫面上的字只能用英文：mask 是「遮罩」，all 是「全部」，largest 是「最大的一塊」
        label(out, f"{'mask' if show_mask else 'image'}  {'all' if show_all else 'largest'}  edit: {name}")
        cv2.imshow(WIN, out)
        small = cv2.resize(masks[name], None, fx=0.5, fy=0.5, interpolation=cv2.INTER_NEAREST)
        cv2.imshow(TUNE_WIN, small)

        if time.time() - last_print >= 1:  # 每秒印一次結果
            print(summarize(found, show_all))
            last_print = time.time()

        key = cv2.waitKey(1) & 0xFF
        if key in (ord("q"), ord("Q"), 27):
            break
        if key in (ord("a"), ord("A")):
            show_all = not show_all
            print("標出所有超過門檻的區域" if show_all else "每種顏色只標最大的一塊")
        if key in (ord("m"), ord("M")):
            show_mask = not show_mask
        if key in (ord("s"), ord("S")):
            save_all(args.config, colors)
            print(f"存到 {args.config}：")
            for n, rng in colors.items():
                print(f"  {n} = {format_range(rng)}")

    src.close()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
