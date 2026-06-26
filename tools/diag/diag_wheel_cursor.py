#!/usr/bin/env python3
"""决定性测试：物理光标位置决定滚动。

post_mouse_wheel 不移动物理光标；引擎按物理光标命中测试 scrollarea。
对比：物理光标 park 在【内容区 (200,400)】vs【滚动条 (403,400)】，再滚。
"""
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

from agent.core.scroll import ScrollReader, get_coord_scale
from agent.panels.budget import BudgetPanel
from agent.panels.state_panel import StatePanel

WM_MOUSEWHEEL = 0x020A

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


def park(x, y):
    """SetCursorPos 物理光标到截图坐标 (x,y)。"""
    scale = get_coord_scale(win.hwnd)
    pt = wintypes.POINT(int(x*scale), int(y*scale))
    ctypes.windll.user32.ClientToScreen(win.hwnd, ctypes.byref(pt))
    ctypes.windll.user32.SetCursorPos(pt.x, pt.y)


def wheel(x, y, delta=-120):
    """屏幕坐标 lparam 发滚轮（物理光标须已 park 到目标区）。"""
    scale = get_coord_scale(win.hwnd)
    pt = wintypes.POINT(int(x*scale), int(y*scale))
    ctypes.windll.user32.ClientToScreen(win.hwnd, ctypes.byref(pt))
    wparam = (delta & 0xFFFF) << 16
    lparam = (pt.y & 0xFFFF) << 16 | (pt.x & 0xFFFF)
    ctypes.windll.user32.PostMessageW(win.hwnd, WM_MOUSEWHEEL, wparam, lparam)


def ocr_top(label):
    time.sleep(0.4)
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
ocr_top("init")

# === 物理光标 park 到内容区 (200,400)，再滚 ===
print("\n[A] 物理光标→内容区(200,400)，滚 3 格：")
park(200, 400)
time.sleep(0.3)
for _ in range(3):
    wheel(200, 400)
    time.sleep(0.08)
ocr_top("A-content")
# 滚回
park(200, 400); time.sleep(0.2)
for _ in range(6):
    wheel(200, 400, 120)
    time.sleep(0.05)
time.sleep(1.0)

# === 物理光标 park 到滚动条 (403,400)，再滚 ===
print("\n[B] 物理光标→滚动条(403,400)，滚 3 格：")
park(403, 400)
time.sleep(0.3)
for _ in range(3):
    wheel(403, 400)
    time.sleep(0.08)
ocr_top("B-scrollbar")
park(200, 400); time.sleep(0.2)
for _ in range(6):
    wheel(200, 400, 120)
    time.sleep(0.05)
time.sleep(1.0)

# === 物理光标 park 到内容区中部 (200,350)，滚 ===
print("\n[C] 物理光标→(200,350)，滚 3 格：")
park(200, 350)
time.sleep(0.3)
for _ in range(3):
    wheel(200, 350)
    time.sleep(0.08)
ocr_top("C-content350")

panel.close()
print("\n完成。")
