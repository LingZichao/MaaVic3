#!/usr/bin/env python3
"""干净重置后验证滚动：多按 ESC 清空所有面板堆叠，重新打开预算面板地区列表，
确认滚轮是否恢复。若恢复 → 之前失败是面板堆叠（未 close）导致；
若仍失败 → 滚轮机制本身回归。
"""
import io
import sys
import time
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)

import cv2
from maa.controller import Win32Controller
from maa.define import MaaWin32InputMethodEnum as IM
from maa.define import MaaWin32ScreencapMethodEnum as SC
from maa.pipeline import JOCR, JRecognitionType
from maa.resource import Resource
from maa.tasker import Tasker
from maa.toolkit import Toolkit

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from agent.core.scroll import ScrollReader, post_mouse_wheel
from agent.panels.budget import BudgetPanel

Toolkit.init_option(str(PROJECT_ROOT), {"logging": False})
wins = Toolkit.find_desktop_windows()
win = [w for w in wins if "victoria 3" in (w.window_name or "").lower()][0]
ctrl = Win32Controller(win.hwnd, SC.Background, IM.SendMessageWithCursorPos, IM.PostMessage)
ctrl.post_connection().wait()
res = Resource()
res.post_bundle(str(PROJECT_ROOT / "assets" / "resource")).wait()
tasker = Tasker()
tasker.bind(res, ctrl)

budget = BudgetPanel(ctrl, tasker, hwnd=win.hwnd)
s = ScrollReader._OCR_SCALE

# 多按 ESC 清空所有面板堆叠
print("清空面板堆叠（按 6 次 ESC）...")
for _ in range(6):
    ctrl.post_press_key(27).wait()
    time.sleep(0.4)
time.sleep(1.0)


def ocr_top(roi, label):
    time.sleep(0.3)
    ctrl.post_screencap().wait()
    img = ctrl.cached_image.copy()
    img_up = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    x, y, w, h = roi
    job = tasker.post_recognition(
        JRecognitionType.OCR,
        JOCR(roi=(int(x*s), int(y*s), int(w*s), int(h*s)), order_by="Vertical"),
        img_up,
    )
    job.wait()
    d = job.get()
    out = []
    if d and d.node_id_list:
        for nid in d.node_id_list:
            node = tasker.get_node_detail(nid)
            if node and node.recognition:
                for r in node.recognition.all_results or []:
                    box = [int(v/s) for v in r.box] if r.box else None
                    out.append((r.text, box[1] if box else 0))
    out.sort(key=lambda t: t[1])
    print(f"  [{label}] 顶部: {[t for t,_ in out][:4]}")


print("\n=== 干净重开预算面板地区列表 ===")
budget.open(method="sidebar")
budget.switch_to_tab(2)
budget._park_mouse(*budget.SCROLLBAR_POS)
time.sleep(0.5)
roi_b = (budget.PANEL_X, budget.SCROLLAREA_Y, budget.PANEL_W, 200)
ocr_top(roi_b, "budget-init")
for _ in range(3):
    post_mouse_wheel(win.hwnd, *budget.SCROLLBAR_POS, -120)
    time.sleep(0.05)
time.sleep(1.0)
ocr_top(roi_b, "budget-after-scroll")
budget.close()
print("\n完成。")
