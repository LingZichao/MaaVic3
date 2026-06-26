#!/usr/bin/env python3
"""决定性测试 SetCursorPos-前台假设：
前台化窗口后 SetCursorPos 才生效（AGENTS.md），物理光标才能 park 进面板，
post_scroll 才会命中面板 scrollarea 而非背后地图。

步骤：进入地区面板建筑列表 → SetForegroundWindow → park 内容区
→ post_scroll → 全屏 OCR 确认面板是否真滚动（且未弹地图 tooltip）。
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


def park_checked(x, y):
    """SetCursorPos 并报告是否成功 + 实际落点。"""
    scale = get_coord_scale(win.hwnd)
    pt = wintypes.POINT(int(x*scale), int(y*scale))
    ctypes.windll.user32.ClientToScreen(win.hwnd, ctypes.byref(pt))
    ok = ctypes.windll.user32.SetCursorPos(pt.x, pt.y)
    err = ctypes.windll.kernel32.GetLastError()
    cur = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(cur))
    print(f"    park({x},{y})→屏幕({pt.x},{pt.y}) ok={ok} err={err} 实际光标=({cur.x},{cur.y})")


def ocr_region(roi, label):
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
    print(f"  [{label}] {[t for t,_ in out][:8]}")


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

print("初始（不前台）park 内容区：")
park_checked(200, 400)
ocr_region((40, 152, 360, 80), "init-top")

print("\n[前台化] SetForegroundWindow：")
ctypes.windll.user32.SetForegroundWindow(win.hwnd)
time.sleep(0.6)
park_checked(200, 400)
time.sleep(0.3)
print("  post_scroll(0,-3)：")
ctrl.post_scroll(0, -3).wait()
time.sleep(1.0)
ocr_region((40, 152, 360, 80), "fg-top")
print("  全屏看是否弹地图 tooltip / 面板是否还在：")
ocr_region((0, 100, 700, 600), "fg-full")

panel.close()
print("\n完成。")
