#!/usr/bin/env python3
"""诊断地区面板（states_panel）坐标。

流程：
1. 打开预算面板地区 tab
2. 左键点击第一个地区名 → 打开地区面板
3. 截图 + 宽 OCR，dump 所有文本 box，确认：
   - 5 个 tab 按钮位置（概览/建筑/人口/本地价格/信息）
   - header 高度、tab y 坐标
   - 建筑 tab 内的"城市部分"header + 列表切换按钮位置
4. 切到建筑 tab，再截图 dump 一次
5. 所有截图保留到 debug_roi/

不删除任何调试图。
"""
import io
import sys
import time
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

from agent.core.scroll import ScrollReader
from agent.panels.budget import BudgetPanel

DEBUG_DIR = PROJECT_ROOT / "debug_roi"
DEBUG_DIR.mkdir(exist_ok=True)


def _imwrite(path: Path, img) -> None:
    """支持中文路径的 imwrite。"""
    ext = path.suffix
    ok, buf = cv2.imencode(ext, img)
    if ok:
        buf.tofile(str(path))


def ocr_dump(tasker, img, roi, scale=2):
    """对 img 的 roi 做放大 OCR，返回 [(text, box)]，box 还原 1280×720。"""
    s = scale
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
    out = []
    if detail and detail.node_id_list:
        for nid in detail.node_id_list:
            node = tasker.get_node_detail(nid)
            if node and node.recognition:
                for r in node.recognition.all_results or []:
                    box = [int(v / s) for v in r.box] if r.box else None
                    out.append((r.text, box))
    out.sort(key=lambda t: (t[1][1] if t[1] else 0, t[1][0] if t[1] else 0))
    return out


def draw_boxes(img, items, color=(0, 0, 255)):
    vis = img.copy()
    for text, box in items:
        if not box:
            continue
        x, y, w, h = box
        cv2.rectangle(vis, (x, y), (x + w, y + h), color, 1)
    return vis


def main():
    Toolkit.init_option(str(PROJECT_ROOT), {"logging": False})
    wins = Toolkit.find_desktop_windows()
    win = [w for w in wins if "victoria 3" in (w.window_name or "").lower()][0]
    ctrl = Win32Controller(win.hwnd, SC.Background, IM.SendMessageWithCursorPos, IM.PostMessage)
    ctrl.post_connection().wait()
    res = Resource()
    res.post_bundle(str(PROJECT_ROOT / "assets" / "resource")).wait()
    tasker = Tasker()
    tasker.bind(res, ctrl)

    panel = BudgetPanel(ctrl, tasker, hwnd=win.hwnd)

    # 打开预算面板 → 地区 tab
    panel.open(method="sidebar")
    panel.switch_to_tab(2)
    time.sleep(0.5)

    # 找第一个地区名
    ctrl.post_screencap().wait()
    img = ctrl.cached_image.copy()
    items = ocr_dump(tasker, img, (panel.PANEL_X, 240, panel.PANEL_W, 480))
    state_items = [
        (t, b) for t, b in items
        if b and b[0] < 150 and b[1] > 245 and len(t) >= 2
        and t not in {"地区", "工资", "支出", "赋税"}
    ]
    if not state_items:
        print("未找到地区名，退出")
        return
    name, box = state_items[0]
    click_x = box[0] + 5
    click_y = box[1] + box[3] // 2
    print(f"点击地区 {name!r} @({click_x},{click_y}) 打开地区面板\n")

    # 左键点击地区名 → 打开地区面板
    ctrl.post_click(click_x, click_y).wait()
    time.sleep(2.5)

    # ── 截图 1：地区面板默认（概览 tab）──
    ctrl.post_screencap().wait()
    img1 = ctrl.cached_image.copy()
    _imwrite(DEBUG_DIR / "diag_state_panel_overview.png", img1)

    # 宽 OCR 整个左侧面板区（x 0-420, y 0-720）
    print("=== 地区面板（概览 tab）全 OCR ===")
    items1 = ocr_dump(tasker, img1, (0, 60, 420, 660))
    for t, b in items1:
        print(f"  box={b}  text={t!r}")
    _imwrite(DEBUG_DIR / "diag_state_panel_overview_boxes.png",
             draw_boxes(img1, items1))

    print("\n--- 疑似 tab 按钮（y 在 120-180 之间）---")
    for t, b in items1:
        if b and 115 < b[1] < 185:
            print(f"  box={b}  text={t!r}  中心x={b[0]+b[2]//2}")

    # ── 切建筑 tab（中心 x=150, y=139）──
    print("\n=== 切到建筑 tab (150,139) ===")
    ctrl.post_click(150, 139).wait()
    time.sleep(1.5)

    # ── 点列表切换按钮（389,167）→ 列表视图 ──
    print("=== 点列表切换按钮 (389,167) ===")
    ctrl.post_click(389, 167).wait()
    time.sleep(1.5)

    ctrl.post_screencap().wait()
    img2 = ctrl.cached_image.copy()
    _imwrite(DEBUG_DIR / "diag_state_buildings_list.png", img2)

    print("\n=== 建筑列表视图全 OCR (x 0-420, y 150-700) ===")
    items2 = ocr_dump(tasker, img2, (0, 150, 420, 550))
    for t, b in items2:
        print(f"  box={b}  text={t!r}")
    _imwrite(DEBUG_DIR / "diag_state_buildings_list_boxes.png",
             draw_boxes(img2, items2))

    # ── 滚动到底再 dump 一次，确认滚动有效 ──
    print("\n=== 向下滚动 3 格后再 OCR ===")
    from agent.core.scroll import post_mouse_wheel
    for _ in range(3):
        post_mouse_wheel(win.hwnd, 403, 400, -120)
        time.sleep(0.05)
    time.sleep(1.0)
    ctrl.post_screencap().wait()
    img3 = ctrl.cached_image.copy()
    _imwrite(DEBUG_DIR / "diag_state_buildings_list_scrolled.png", img3)
    items3 = ocr_dump(tasker, img3, (0, 150, 420, 550))
    for t, b in items3:
        print(f"  box={b}  text={t!r}")

    panel.close()
    print("\n完成。截图已保存到 debug_roi/")


if __name__ == "__main__":
    main()
