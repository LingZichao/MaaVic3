#!/usr/bin/env python3
"""测试 Maa 原生 post_scroll（走 Maa 输入通道）能否滚动地区面板建筑列表。

对比之前的裸 PostMessageW(WM_MOUSEWHEEL)——post_scroll 与点击同通道，
理论上在后台窗口可靠。post_scroll 不带位置参数，在当前物理光标处滚动，
故先 _park_mouse 到内容区。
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

from agent.core.scroll import ScrollReader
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


def ocr_top(label):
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

# A: park 内容区 + post_scroll(0,-3)
print("\n[A] park 内容区(200,400) + post_scroll(0,-3)：")
panel._park_mouse(200, 400)
time.sleep(0.3)
ctrl.post_scroll(0, -3).wait()
time.sleep(1.0)
ocr_top("A-postscroll-content")

# 滚回
panel._park_mouse(200, 400)
ctrl.post_scroll(0, 6).wait()
time.sleep(1.0)

# B: park 滚动条 + post_scroll(0,-3)
print("\n[B] park 滚动条(403,400) + post_scroll(0,-3)：")
panel._park_mouse(403, 400)
time.sleep(0.3)
ctrl.post_scroll(0, -3).wait()
time.sleep(1.0)
ocr_top("B-postscroll-scrollbar")

# C: 不 park + post_scroll(0,-360)（大幅度）
print("\n[C] post_scroll(0,-360) 大幅度（当前光标处）：")
ctrl.post_scroll(0, -360).wait()
time.sleep(1.0)
ocr_top("C-postscroll-big")

panel.close()
print("\n完成。")
