#!/usr/bin/env python3
"""一鍵打包學生用 Windows 安裝包（SkillLab_WinSetup.zip）。

用法：
  python3 pack_student_zip.py
  python3 pack_student_zip.py --output ~/Desktop/SkillLab_WinSetup.zip
  python3 pack_student_zip.py --with-cache
  python3 pack_student_zip.py --update      # 已安裝的電腦用的更新包 SkillLab_Update.zip
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

WIN_SETUP_DIR = Path(__file__).resolve().parent
CODE_DIR = WIN_SETUP_DIR.parent

UPDATE_FILES = [
    "update_win.bat",
    "update_win.ps1",
]

SETUP_FILES = [
    "update_win.bat",
    "update_win.ps1",
    "install_win.bat",
    "install_python_only.bat",
    "make_usb_cache.bat",
    "install_win.ps1",
    "README.txt",
]

PYTHON_FILES = [
    "color_numbers.py",
    "color_camera.py",
    "color_pick.py",
    "color_track.py",
    "color_slot.py",
    "workshop_menu.py",
    "slot.config.example.json",
]

ARDUINO_SKETCHES = [
    "board_check/board_check.ino",
    "color_cam/color_cam.ino",
]


def resolve_course_file(rel_path: str, category: str) -> Path | None:
    """從 ../<category> 或 course_code/<category> 尋找課程檔案。"""
    candidates = [
        CODE_DIR / category / rel_path,
        WIN_SETUP_DIR / "course_code" / category / rel_path,
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


def build_student_zip(output_path: Path, root_folder: str, with_cache: bool,
                      setup_files: list[str] = SETUP_FILES) -> tuple[int, list[str]]:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    missing: list[str] = []
    added_count = 0

    with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for name in setup_files:
            src = WIN_SETUP_DIR / name
            if not src.is_file():
                missing.append(name)
                continue
            zf.write(src, f"{root_folder}/{name}")
            added_count += 1

        for rel in PYTHON_FILES:
            src = resolve_course_file(rel, "python")
            if src is None:
                missing.append(f"python/{rel}")
                continue
            zf.write(src, f"{root_folder}/course_code/python/{rel}")
            added_count += 1

        for rel in ARDUINO_SKETCHES:
            src = resolve_course_file(rel, "esp32cam")
            if src is None:
                missing.append(f"esp32cam/{rel}")
                continue
            zf.write(src, f"{root_folder}/course_code/esp32cam/{rel}")
            added_count += 1

        if with_cache:
            cache_dir = WIN_SETUP_DIR / "offline_cache"
            if cache_dir.is_dir():
                for item in sorted(cache_dir.rglob("*")):
                    if item.is_file() and not item.name.startswith("."):
                        rel_cache = item.relative_to(cache_dir).as_posix()
                        zf.write(item, f"{root_folder}/offline_cache/{rel_cache}")
                        added_count += 1
            else:
                print("[WARN] 找不到 offline_cache/，略過離線快取打包。", file=sys.stderr)

    tmp_path.replace(output_path)
    return added_count, missing


def main() -> int:
    parser = argparse.ArgumentParser(description="一鍵打包 SkillLab 學生用 Windows 安裝 ZIP")
    parser.add_argument(
        "--output",
        type=Path,
        default=WIN_SETUP_DIR / "SkillLab_WinSetup.zip",
        help="輸出 ZIP 路徑（預設：win_setup/SkillLab_WinSetup.zip）",
    )
    parser.add_argument(
        "--root-folder",
        default="SkillLab_WinSetup",
        help="ZIP 內的頂層資料夾名稱（預設：SkillLab_WinSetup）",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="改做更新包（只有 update_win.bat／.ps1 和課程程式，預設輸出 SkillLab_Update.zip）",
    )
    parser.add_argument(
        "--with-cache",
        action="store_true",
        help="若 win_setup/offline_cache/ 存在，一併打包進 ZIP（檔案會較大）",
    )
    args = parser.parse_args()

    if args.update:
        out_path = (args.output if args.output != WIN_SETUP_DIR / "SkillLab_WinSetup.zip"
                    else WIN_SETUP_DIR / "SkillLab_Update.zip").resolve()
        root_folder = "SkillLab_Update" if args.root_folder == "SkillLab_WinSetup" else args.root_folder
        count, missing = build_student_zip(out_path, root_folder, False, UPDATE_FILES)
    else:
        out_path = args.output.resolve()
        count, missing = build_student_zip(out_path, args.root_folder, args.with_cache)
    size_kb = out_path.stat().st_size / 1024

    print(f"[OK] 已建立學生安裝包：{out_path}")
    print(f"     檔案數量：{count} 個，壓縮大小：{size_kb:.1f} KB")
    if missing:
        print(f"[WARN] 以下檔案未找到而未打包（安裝時會改由 GitHub Raw 自動補抓）：{', '.join(missing)}")
    print("     請將此 ZIP 上傳至課堂雲端／教室網頁，學生解壓縮（或直接雙擊 install_win.bat）即可一鍵部署！")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
