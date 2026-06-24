#!/usr/bin/env python3
"""截图并裁剪顶栏区域，用于精确校准 ROI 坐标。

用法:
    python tools/crop_topbar.py          # 截图 + 裁剪顶栏 + 保存各数值区域
    python tools/crop_topbar.py --full   # 仅保存完整截图，不裁剪

输出: debug/topbar_calib/
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

from maa.controller import Win32Controller
from maa.define import MaaWin32InputMethodEnum as IM
from maa.define import MaaWin32ScreencapMethodEnum as SC
from maa.toolkit import Toolkit

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = PROJECT_ROOT / "debug" / "topbar_calib"
OUT_DIR.mkdir(parents=True, exist_ok=True)

TITLE_KEYWORD = "victoria 3"


def find_vic3_window():
    all_w = Toolkit.find_desktop_windows()
    cand = [w for w in all_w if TITLE_KEYWORD in (w.window_name or "").lower()]
    if not cand:
        print("[错误] 未找到 Victoria 3 窗口，请确认游戏已启动")
        sys.exit(1)
    return cand[0]


def capture(hwnd) -> np.ndarray:
    ctrl = Win32Controller(
        hwnd,
        screencap_method=SC.Background,
        mouse_method=IM.Seize,
        keyboard_method=IM.Seize,
    )
    ctrl.post_connection().wait()
    if not ctrl.connected:
        print("[错误] 控制器连接失败")
        sys.exit(1)
    # 首帧丢弃（初始化）
    ctrl.post_screencap().wait()
    # 取第二帧
    job = ctrl.post_screencap()
    job.wait()
    img = job.get()
    print(f"截图尺寸: {img.shape[1]}x{img.shape[0]} (WxH)")
    return img


# 顶栏裁剪区域（基于 1280x720 截图）
# topbar.gui: 顶栏 size={705 80} 原始坐标, position 从 (0,0) 开始
# 原始 1920x1080 -> 截图 1280x720, 缩放比 2/3
# 主图标区 position={130 -1}, 每个按钮 100x40, 间距 12
# 图标在按钮左侧 32px, 数值文本 position={35 -3} 即图标右侧
# 数值文本区域约 50x27

TOPBAR_FULL = (0, 0, 720, 55)  # 顶栏整体（略大留余量）

# 各数值文本 ROI（x, y, w, h）—— 初版估算，需根据实际截图调整
# 原始坐标 130/242/354/578 -> 截图坐标 约 87/161/236/385
# 数值文本在图标(32px)右侧偏移35, 即按钮内 x+35, 宽度约50
TOPBAR_ROIS = {
    "bureaucracy": (87, 13, 55, 27),    # 官僚力
    "authority":   (161, 13, 55, 27),   # 威望
    "influence":   (236, 13, 55, 27),   # 影响力
    "money":       (386, 13, 60, 27),   # 金钱（含负号/小数）
}


def main():
    ap = argparse.ArgumentParser(description="截图并裁剪顶栏区域，校准 ROI")
    ap.add_argument("--full", action="store_true", help="仅保存完整截图")
    args = ap.parse_args()

    Toolkit.init_option(str(PROJECT_ROOT), {"logging": False})

    win = find_vic3_window()
    print(f"窗口: {win.window_name} (hwnd={win.hwnd})")

    img = capture(win.hwnd)

    # 保存完整截图
    full_path = OUT_DIR / "full_screenshot.png"
    cv2.imwrite(str(full_path), img)
    print(f"完整截图已保存: {full_path}")

    if args.full:
        return

    # 裁剪顶栏整体
    x, y, w, h = TOPBAR_FULL
    topbar = img[y : y + h, x : x + w]
    topbar_path = OUT_DIR / "topbar_full.png"
    cv2.imwrite(str(topbar_path), topbar)
    print(f"顶栏整体已保存: {topbar_path} ({w}x{h})")

    # 裁剪各数值区域
    for name, (rx, ry, rw, rh) in TOPBAR_ROIS.items():
        crop = img[ry : ry + rh, rx : rx + rw]
        crop_path = OUT_DIR / f"roi_{name}.png"
        cv2.imwrite(str(crop_path), crop)
        print(f"  {name}: ROI=({rx},{ry},{rw},{rh}) -> {crop_path}")

    # 生成带 ROI 标注的顶栏图
    annotated = topbar.copy()
    for name, (rx, ry, rw, rh) in TOPBAR_ROIS.items():
        # 相对顶栏的坐标
        ax, ay = rx - TOPBAR_FULL[0], ry - TOPBAR_FULL[1]
        cv2.rectangle(annotated, (ax, ay), (ax + rw, ay + rh), (0, 255, 0), 1)
        cv2.putText(annotated, name, (ax, ay - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 255, 0), 1)
    ann_path = OUT_DIR / "topbar_annotated.png"
    cv2.imwrite(str(ann_path), annotated)
    print(f"带标注顶栏已保存: {ann_path}")

    print("\n请查看 debug/topbar_calib/ 下的图片，确认 ROI 是否准确覆盖各数值文本。")
    print("如需调整，修改 tools/crop_topbar.py 中的 TOPBAR_ROIS，以及 pipeline/topbar_state.json 中的 roi 字段。")


if __name__ == "__main__":
    main()
