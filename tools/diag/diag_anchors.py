#!/usr/bin/env python3
"""诊断：触发地区 tooltip 后，对左半屏做宽 OCR，dump 所有 text+box。

目的：确认两次 OCR 方案的锚点
  - 右下角固定 footer（"锁定"提示）的实际 OCR 文本与坐标
  - 左上角地区名 box 的坐标（用于推算国旗左偏移）
"""
import io
import sys
import time
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import ctypes
from ctypes import wintypes

import cv2
import numpy as np
from maa.controller import Win32Controller
from maa.define import MaaWin32InputMethodEnum as IM
from maa.define import MaaWin32ScreencapMethodEnum as SC
from maa.pipeline import JOCR, JRecognitionType
from maa.resource import Resource
from maa.tasker import Tasker
from maa.toolkit import Toolkit

from agent.core.scroll import ScrollReader, get_coord_scale
from agent.panels.budget import BudgetPanel

Toolkit.init_option(str(PROJECT_ROOT), {"logging": False})
wins = Toolkit.find_desktop_windows()
win = [w for w in wins if "victoria 3" in (w.window_name or "").lower()][0]
hwnd = win.hwnd
ctrl = Win32Controller(hwnd, SC.Background, IM.SendMessageWithCursorPos, IM.PostMessage)
ctrl.post_connection().wait()
res = Resource()
res.post_bundle(str(PROJECT_ROOT / "assets" / "resource")).wait()
tasker = Tasker()
tasker.bind(res, ctrl)


def park(x, y):
    scale = get_coord_scale(hwnd)
    pt = wintypes.POINT(int(x * scale), int(y * scale))
    ctypes.windll.user32.ClientToScreen(hwnd, ctypes.byref(pt))
    ctypes.windll.user32.SetCursorPos(pt.x, pt.y)


def wide_ocr(img, roi):
    s = ScrollReader._OCR_SCALE
    img_up = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    x, y, w, h = roi
    job = tasker.post_recognition(
        JRecognitionType.OCR,
        JOCR(roi=(int(x * s), int(y * s), int(w * s), int(h * s)), order_by="Vertical"),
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
    raw.sort(key=lambda i: (i["box"][1] if i.get("box") else 0,
                            i["box"][0] if i.get("box") else 0))
    return raw


panel = BudgetPanel(ctrl, tasker, hwnd=hwnd)
print("打开预算面板地区tab...")
panel.open(method="sidebar")
panel.switch_to_tab(2)
time.sleep(0.5)

# 找地区名
ctrl.post_screencap().wait()
img = ctrl.cached_image.copy()
raw = wide_ocr(img, (panel.PANEL_X, 240, panel.PANEL_W, 480))
items = [it for it in raw if it.get("box") and it["box"][0] < 150
         and it["box"][1] > 260 and len(it["text"]) >= 2]
item = None
for it in items:
    if it["text"] not in ("地区", "工资", "支出", "赋税"):
        item = it
        break
if not item:
    print("未找到地区名")
    panel.close()
    sys.exit(1)

b = item["box"]
click_x = b[0] + 5
click_y = b[1] + b[3] // 2
print(f'测试地区: {item["text"]!r}  name_box={b}  点击=({click_x},{click_y})')

# 触发 tooltip
park(640, 360)
ctrl.post_touch_move(640, 360, 0, 1).wait()
time.sleep(0.6)
ctrl.post_click(click_x, click_y, contact=2).wait()
park(click_x, click_y)
time.sleep(5.0)

ctrl.post_screencap().wait()
after = ctrl.cached_image.copy()

# 宽 OCR：整个左半屏，header 下方
WIDE_ROI = (90, 240, 560, 470)
raw = wide_ocr(after, WIDE_ROI)

out = PROJECT_ROOT / "debug_roi"
out.mkdir(parents=True, exist_ok=True)
# 保存全屏 + 宽 ROI 框
vis = after.copy()
x, y, w, h = WIDE_ROI
cv2.rectangle(vis, (x, y), (x + w, y + h), (255, 0, 0), 1)
for it in raw:
    bb = it.get("box")
    if not bb:
        continue
    cv2.rectangle(vis, (bb[0], bb[1]), (bb[0] + bb[2], bb[1] + bb[3]), (0, 200, 0), 1)
ok, buf = cv2.imencode(".png", vis)
buf.tofile(str(out / f"diag_anchors_{item['text']}.png"))

print(f"\n=== 宽 OCR 全部结果 (roi={WIDE_ROI}) ===")
for it in raw:
    print(f'  box={it["box"]}  text={it["text"]!r}')

# 解除 pin
ctrl.post_click(click_x, click_y, contact=2).wait()
park(640, 360)
panel.close()
print(f"\n完成。诊断图: {out / ('diag_anchors_' + item['text'] + '.png')}")
