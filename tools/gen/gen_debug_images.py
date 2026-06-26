#!/usr/bin/env python3
"""单次地区 tooltip 捕获，生成完整调试图（保留输出）。"""
import io
import sys
import time
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import os

import cv2
import numpy as np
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

print("打开预算面板地区tab...")
panel.open(method="sidebar")
panel.switch_to_tab(2)
time.sleep(0.5)

ctrl.post_screencap().wait()
img = ctrl.cached_image.copy()
s = ScrollReader._OCR_SCALE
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
print(f'测试地区: {item["text"]!r}  坐标=({click_x},{click_y})')

out = PROJECT_ROOT / "debug_roi"
out.mkdir(parents=True, exist_ok=True)
print(f"调试输出目录: {out}\n")

info = reader.capture_at(click_x, click_y, out_dir=out, name=item["text"])
if info:
    print("捕获成功:")
    print(f"  名称={info.name!r}  类型={info.type}")
    print(f"  城镇化={info.urbanization}  GDP={info.gdp}  赋税={info.tax_revenue}")
    print(f"  人口={info.population}  特质={info.traits}")
else:
    print("捕获失败")

print("\n生成的调试图（已保留，不删除）:")
for f in sorted(os.listdir(out)):
    p = os.path.join(out, f)
    sz = os.path.getsize(p) // 1024
    print(f"  {os.path.abspath(p)}  ({sz} KB)")

panel.close()
print(f"\n完成。文件保留在: {os.path.abspath(out)}")
