"""
色彩辨識 0：同一張黃色便利貼，換個光線，RGB 和 HSV 各變成多少
執行：uv run color_numbers.py（不用相機）
用乘法模擬光線：陰影是三個顏色都變暗；黃色檯燈的光藍色少、綠色稍少，所以 B、G 乘得比 R 小。
HSV 用 OpenCV 的 cv2.cvtColor 計算：H 是 0–179（角度除以 2），S、V 是 0–255。
需要套件：opencv-python、numpy。
"""

import unicodedata

import cv2
import numpy as np

NOTE = (250, 225, 70)    # 黃色便利貼在一般光線下的 RGB
PAPER = (240, 240, 235)  # 白紙在一般光線下的 RGB
SHADOW = (0.5, 0.5, 0.5)       # 陰影：R、G、B 都剩一半
WARM_LAMP = (1.0, 0.85, 0.55)  # 黃色檯燈：R 不變、G 少一點、B 少很多

CASES = [
    ("一般光線", NOTE, (1, 1, 1)),
    ("在陰影裡", NOTE, SHADOW),
    ("黃色檯燈下", NOTE, WARM_LAMP),
    ("白紙，黃色檯燈下", PAPER, WARM_LAMP),
]


def apply_light(rgb, light):
    """每個顏色乘上光線的比例，四捨五入，限制在 0–255。"""
    return tuple(int(np.clip(round(c * k), 0, 255)) for c, k in zip(rgb, light))


def rgb_to_hsv(rgb):
    """一個 RGB 顏色轉成 OpenCV 的 HSV。OpenCV 的順序是 BGR，所以先反過來。"""
    bgr = np.uint8([[rgb[::-1]]])
    return tuple(int(v) for v in cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)[0, 0])


def width(text):
    """終端機裡中文字佔兩格。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def pad(text, n):
    return text + " " * (n - width(text))


def main():
    rows = [("情況", "RGB", "HSV（OpenCV）")]
    for name, color, light in CASES:
        rgb = apply_light(color, light)
        rows.append((name, str(list(rgb)), str(list(rgb_to_hsv(rgb)))))
    cols = [max(width(r[i]) for r in rows) + 2 for i in range(3)]
    for i, row in enumerate(rows):
        print("".join(pad(cell, n) for cell, n in zip(row, cols)).rstrip())
        if i == 0:
            print("-" * sum(cols))


if __name__ == "__main__":
    main()
