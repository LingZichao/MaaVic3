#!/usr/bin/env python3
"""根因隔离：同一会话对比预算面板（已知可滚）vs 地区面板建筑列表。

用完全相同的 ScrollReader.read_with_scroll 路径。
- 若预算能滚、地区不能 → 地区面板特有问题（滚动条位置/命中区）
- 若两者都不能 → 滚轮机制本身回归（窗口焦点等）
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
from agent.panels.state_panel import StatePanel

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
panel = StatePanel(ctrl, tasker, hwnd=win.hwnd)
s = ScrollReader._OCR_SCALE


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


# ============ 预算面板地区列表（已知可滚）============
print("=== 预算面板地区列表 ===")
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
time.sleep(1.0)

# ============ 地区面板建筑列表 ============
print("\n=== 地区面板建筑列表 ===")
budget.open(method="sidebar")
budget.switch_to_tab(2)
time.sleep(0.5)
ctrl.post_screencap().wait()
img = ctrl.cached_image.copy()
raw = panel._ocr_raw(img, (budget.PANEL_X, 240, budget.PANEL_W, 480))
state_items = [it for it in raw if it["box"] and it["box"][0] < 150
               and it["box"][1] > 245 and len(it["text"]) >= 2
               and it["text"] not in {"地区","工资","支出","赋税"}]
b = state_items[0]["box"]
panel.open_from_state_name(b[0]+5, b[1]+b[3]//2)
panel.switch_to_tab(2)
panel.ensure_list_view()
panel._park_mouse(*panel.SCROLLBAR_POS)
time.sleep(0.5)
roi_s = (40, 152, 360, 200)
ocr_top(roi_s, "state-init")
for _ in range(3):
    post_mouse_wheel(win.hwnd, *panel.SCROLLBAR_POS, -120)
    time.sleep(0.05)
time.sleep(1.0)
ocr_top(roi_s, "state-after-scroll")
panel.close()
print("\n完成。")
