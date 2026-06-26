"""调试：中键点击地区名后立即拉回鼠标，等 5 秒让 tooltip 出现。

关键：post_click(SendMessageWithCursorPos) 点击后会恢复鼠标，
需立即 park_mouse 把鼠标拉回目标位置，然后等待足够长时间。
"""
import ctypes
import io
import sys
import time
from ctypes import wintypes
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)

import cv2
import numpy as np
from maa.controller import Win32Controller
from maa.define import MaaWin32InputMethodEnum as IM
from maa.define import MaaWin32ScreencapMethodEnum as SC
from maa.pipeline import JOCR, JRecognitionType
from maa.resource import Resource
from maa.tasker import Tasker
from maa.toolkit import Toolkit

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from agent.core.scroll import ScrollReader, get_coord_scale
from agent.panels.budget import BudgetPanel

OUT_DIR = Path("debug_state_tooltip_out")
OUT_DIR.mkdir(exist_ok=True)

user32 = ctypes.windll.user32


def park_mouse(hwnd, x, y):
    scale = get_coord_scale(hwnd)
    pt = wintypes.POINT(int(x * scale), int(y * scale))
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    user32.SetCursorPos(pt.x, pt.y)


def ocr_region(tasker, img, roi, label=""):
    s = ScrollReader._OCR_SCALE
    img_up = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    x, y, w, h = roi
    job = tasker.post_recognition(
        JRecognitionType.OCR,
        JOCR(roi=(int(x * s), int(y * s), int(w * s), int(h * s)),
              order_by="Vertical"),
        img_up,
    )
    job.wait()
    detail = job.get()
    raw = []
    if detail and detail.node_id_list:
        for nid in detail.node_id_list:
            node = tasker.get_node_detail(nid)
            if node and node.recognition:
                for r in node.recognition.all_results or []:
                    box = [int(v / s) for v in r.box] if r.box else None
                    raw.append({"text": r.text, "box": box})
    raw.sort(key=lambda item: (
        item["box"][1] if item.get("box") else 0,
        item["box"][0] if item.get("box") else 0,
    ))
    if label:
        print(f"\n── {label} ({len(raw)} 行) ──")
        for item in raw:
            box = item.get("box")
            bx = f"({box[0]:3d},{box[1]:3d})" if box else "(?)"
            print(f"  {bx}  {item['text']!r}")
    return raw


def main() -> None:
    Toolkit.init_option(str(PROJECT_ROOT), {"logging": False})
    wins = Toolkit.find_desktop_windows()
    win = [w for w in wins if "victoria 3" in (w.window_name or "").lower()][0]
    hwnd = win.hwnd
    print(f"窗口 hwnd = {hex(hwnd)}")

    ctrl = Win32Controller(hwnd, SC.Background, IM.SendMessageWithCursorPos, IM.PostMessage)
    ctrl.post_connection().wait()
    res = Resource()
    res.post_bundle(str(PROJECT_ROOT / "assets" / "resource")).wait()
    tasker = Tasker()
    tasker.bind(res, ctrl)
    print("已连接")

    panel = BudgetPanel(ctrl, tasker, hwnd)

    # 打开预算面板 → 地区 tab
    panel.open(method="sidebar")
    panel.switch_to_tab(2)
    time.sleep(0.5)

    # OCR 找第一个地区名
    ctrl.post_screencap().wait()
    img = ctrl.cached_image.copy()
    raw = ocr_region(tasker, img, (panel.PANEL_X, 240, panel.PANEL_W, 480), "地区列表")

    state_name = None
    for item in raw:
        box = item.get("box")
        if not box:
            continue
        if box[0] < 150 and box[1] > 245 and len(item["text"]) >= 2:
            state_name = item
            break

    if not state_name:
        print("未找到地区名！")
        panel.close()
        return

    box = state_name["box"]
    click_x = box[0] + 5
    click_y = box[1] + box[3] // 2
    print(f"\n将点击地区名: {state_name['text']!r}  位置=({click_x}, {click_y})")

    # 先移开鼠标 + 左键点击空地确保没有残留的 pinned tooltip
    # 注意：不能用 Escape，会关闭预算面板！
    park_mouse(hwnd, 640, 360)
    time.sleep(0.3)
    ctrl.post_click(640, 360).wait()  # 左键点击地图空地，关闭 pinned tooltip
    time.sleep(0.5)

    # before 截图
    ctrl.post_screencap().wait()
    before = ctrl.cached_image.copy()
    cv2.imwrite(str(OUT_DIR / "before.png"), before)

    # 1) 先把物理鼠标移到目标位置
    park_mouse(hwnd, click_x, click_y)
    time.sleep(0.2)
    # 2) post_click 中键点击（SendMessageWithCursorPos，点击后会恢复鼠标）
    ctrl.post_click(click_x, click_y, contact=2).wait()
    # 3) 立即把鼠标拉回目标位置（不让游戏检测到鼠标离开）
    park_mouse(hwnd, click_x, click_y)
    # 4) 等 5 秒，不移动鼠标，让 tooltip 出现
    print("等待 5 秒...")
    time.sleep(5.0)

    # after 截图
    ctrl.post_screencap().wait()
    after = ctrl.cached_image.copy()
    cv2.imwrite(str(OUT_DIR / "after.png"), after)

    # 差异检测
    diff = cv2.absdiff(before, after)
    gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
    _, mask = cv2.threshold(gray, 10, 255, cv2.THRESH_BINARY)
    cv2.imwrite(str(OUT_DIR / "diff_mask.png"), mask)

    # 找差异段
    col_sum = mask.sum(axis=0)
    segments = []
    in_seg = False
    for x in range(len(col_sum)):
        if col_sum[x] > 10:
            if not in_seg:
                seg_start = x
                in_seg = True
        else:
            if in_seg:
                segments.append((seg_start, x - 1))
                in_seg = False
    if in_seg:
        segments.append((seg_start, len(col_sum) - 1))
    segments = [(s, e) for s, e in segments if 20 <= e - s <= 1200]

    def seg_area(seg):
        s, e = seg
        return int(mask[:, s:e + 1].sum())

    print(f"\n差异段: {[(s, e, seg_area((s, e))) for s, e in segments]}")

    # OCR 全屏找 tooltip
    ocr_region(tasker, after, (0, 0, 1280, 720), "全屏 OCR")

    # 也试试 OCR 预算面板右侧区域（tooltip 可能出现在面板右侧）
    ocr_region(tasker, after, (400, 50, 500, 600), "面板右侧 (x=400-900)")

    # 移开鼠标
    park_mouse(hwnd, 640, 360)
    time.sleep(0.3)

    panel.close()
    print("\n完成。")


if __name__ == "__main__":
    main()
