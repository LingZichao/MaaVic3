#!/usr/bin/env python3
"""决定性根因测试：WM_MOUSEWHEEL lparam 坐标系。

MSDN: WM_MOUSEWHEEL 的 lParam 是【屏幕坐标】，不是客户端坐标。
当前 agent/scroll.py 用的是客户端坐标，可能是滚动偶发失效的根因。

本测试在地区面板建筑列表上对比：
  A. 客户端坐标 lparam（现状）
  B. 屏幕坐标 lparam（ClientToScreen 转换后）
看哪个能真正移动列表。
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


def wheel_client(x, y, delta=-120):
    """客户端坐标 lparam（现状）。"""
    scale = get_coord_scale(win.hwnd)
    nx, ny = int(x*scale), int(y*scale)
    wparam = (delta & 0xFFFF) << 16
    lparam = (ny & 0xFFFF) << 16 | (nx & 0xFFFF)
    ctypes.windll.user32.PostMessageW(win.hwnd, WM_MOUSEWHEEL, wparam, lparam)


def wheel_screen(x, y, delta=-120):
    """屏幕坐标 lparam（MSDN 规范）。"""
    scale = get_coord_scale(win.hwnd)
    pt = wintypes.POINT(int(x*scale), int(y*scale))
    ctypes.windll.user32.ClientToScreen(win.hwnd, ctypes.byref(pt))
    wparam = (delta & 0xFFFF) << 16
    lparam = (pt.y & 0xFFFF) << 16 | (pt.x & 0xFFFF)
    ctypes.windll.user32.PostMessageW(win.hwnd, WM_MOUSEWHEEL, wparam, lparam)


def ocr_top(label):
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
ocr_top("init")

print("\n[A] 客户端坐标 lparam, (200,400) 滚 3 格：")
for _ in range(3):
    wheel_client(200, 400)
    time.sleep(0.05)
ocr_top("A-client")
# 滚回（屏幕坐标，确保能回）
for _ in range(6):
    wheel_screen(200, 400, 120)
    time.sleep(0.05)
time.sleep(1.0)

print("\n[B] 屏幕坐标 lparam, (200,400) 滚 3 格：")
for _ in range(3):
    wheel_screen(200, 400)
    time.sleep(0.05)
ocr_top("B-screen")
for _ in range(6):
    wheel_screen(200, 400, 120)
    time.sleep(0.05)
time.sleep(1.0)

print("\n[C] 屏幕坐标 lparam, 滚动条 (403,400) 滚 3 格：")
for _ in range(3):
    wheel_screen(403, 400)
    time.sleep(0.05)
ocr_top("C-screen-scrollbar")

panel.close()
print("\n完成。")
