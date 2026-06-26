#!/usr/bin/env python3
"""验证滚动失效根因：
A. 不 park，直接在 (403,400) 滚 —— 复刻 diag_state_panel 成功路径
B. 前台化窗口后再 park + 滚
对比哪种能真正移动列表。"""
import ctypes
import io
import sys
import time
from ctypes import wintypes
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


def ocr_top(label, park=True):
    if park:
        panel._park_mouse(*panel.SCROLLBAR_POS)
    time.sleep(0.3)
    ctrl.post_screencap().wait()
    img = ctrl.cached_image.copy()
    img_up = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    roi = (40, 152, 360, 80)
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
    print(f"  [{label}] 顶部: {[t for t,_ in out]}")


# 进入地区面板建筑列表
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
time.sleep(1.0)

print("初始：")
ocr_top("init", park=False)

# === 测试 A：完全不 park，直接滚（复刻 diag_state_panel 成功路径）===
print("\n[A] 不 park，直接在 (403,400) 滚 3 格：")
for _ in range(3):
    post_mouse_wheel(win.hwnd, 403, 400, -120)
    time.sleep(0.05)
time.sleep(1.0)
ocr_top("A-no-park", park=False)

# 滚回
for _ in range(6):
    post_mouse_wheel(win.hwnd, 403, 400, 120)
    time.sleep(0.05)
time.sleep(1.0)

# === 测试 B：前台化窗口 + park + 滚 ===
print("\n[B] SetForegroundWindow + park + 在 (403,400) 滚 3 格：")
ctypes.windll.user32.SetForegroundWindow(win.hwnd)
time.sleep(0.5)
err_before = ctypes.windll.kernel32.GetLastError()
# park 并检查 SetCursorPos 是否成功
scale = __import__("agent.scroll", fromlist=["get_coord_scale"]).get_coord_scale(win.hwnd)
pt = wintypes.POINT(int(403*scale), int(400*scale))
ctypes.windll.user32.ClientToScreen(win.hwnd, ctypes.byref(pt))
ok = ctypes.windll.user32.SetCursorPos(pt.x, pt.y)
err = ctypes.windll.kernel32.GetLastError()
print(f"  SetCursorPos 返回={ok} GetLastError={err}")
time.sleep(0.3)
for _ in range(3):
    post_mouse_wheel(win.hwnd, 403, 400, -120)
    time.sleep(0.05)
time.sleep(1.0)
ocr_top("B-foreground", park=False)

panel.close()
print("\n完成。")
