#!/usr/bin/env python3
"""针对单个地区 dump GDP 相关 OCR 行，排查解析失败。"""
import io
import sys
import time
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import cv2
from maa.controller import Win32Controller
from maa.define import MaaWin32InputMethodEnum as IM
from maa.define import MaaWin32ScreencapMethodEnum as SC
from maa.pipeline import JOCR, JRecognitionType
from maa.resource import Resource
from maa.tasker import Tasker
from maa.toolkit import Toolkit

from agent.core.scroll import ScrollReader
from agent.panels.budget import BudgetPanel
from agent.panels.state import StateTooltipReader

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
reader = StateTooltipReader(ctrl, tasker, hwnd=win.hwnd)
s = ScrollReader._OCR_SCALE

panel.open(method="sidebar")
panel.switch_to_tab(2)
time.sleep(0.5)

ctrl.post_screencap().wait()
img = ctrl.cached_image.copy()
img_up = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
roi = (panel.PANEL_X, 240, panel.PANEL_W, 480)
x, y, w, h = roi
job = tasker.post_recognition(
    JRecognitionType.OCR,
    JOCR(roi=(int(x*s), int(y*s), int(w*s), int(h*s)), order_by="Vertical"),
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
                box = [int(v/s) for v in r.box] if r.box else None
                raw.append({"text": r.text, "box": box})
raw.sort(key=lambda i: (i["box"][1] if i.get("box") else 0, i["box"][0] if i.get("box") else 0))

# 找"法属低地"
target = None
for it in raw:
    b = it.get("box")
    if b and b[0] < 150 and "低地" in it["text"]:
        target = it
        break
if not target:
    print("可见地区:", [it["text"] for it in raw if it.get("box") and it["box"][0] < 150])
    panel.close()
    sys.exit(1)

b = target["box"]
cx, cy = b[0] + 5, b[1] + b[3] // 2
print(f'目标: {target["text"]!r} @({cx},{cy})')

info = reader.capture_at(cx, cy, name=target["text"])
print(f"\n解析结果: GDP={info.gdp}  GDP%={info.gdp_percentage}")
print("\n=== 含 GDP/总量/K 的 OCR 行 ===")
for it in info.ocr_raw:
    t = it.get("text") or ""
    if "GDP" in t or "总量" in t or "G0P" in t or "60P" in t or ("K" in t and "（" in t):
        print(f'  box={it["box"]}  text={t!r}')
print("\n=== 全部 OCR (右列 x>340) ===")
for it in info.ocr_raw:
    b = it.get("box")
    if b and b[0] > 340:
        print(f'  box={b}  text={it["text"]!r}')

panel.close()
