#!/usr/bin/env python3
"""测试地区面板建筑读取：打开预算面板地区 tab，点首个地区名进入地区面板，
切建筑 tab → 列表视图 → 滚动读取所有建筑数据。"""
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

# 打开预算面板 → 地区 tab，找首个地区名
budget.open(method="sidebar")
budget.switch_to_tab(2)
time.sleep(0.5)

ctrl.post_screencap().wait()
img = ctrl.cached_image.copy()
s = ScrollReader._OCR_SCALE
img_up = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
roi = (budget.PANEL_X, 240, budget.PANEL_W, 480)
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
raw.sort(key=lambda it: (it["box"][1] if it.get("box") else 0,
                          it["box"][0] if it.get("box") else 0))

state_items = [
    it for it in raw
    if it.get("box") and it["box"][0] < 150 and it["box"][1] > 245
    and len(it["text"]) >= 2 and it["text"] not in {"地区", "工资", "支出", "赋税"}
]
if not state_items:
    print("未找到地区名，退出")
    sys.exit(1)

box = state_items[0]["box"]
name = state_items[0]["text"]
click_x = box[0] + 5
click_y = box[1] + box[3] // 2
print(f"进入地区 {name!r} @({click_x},{click_y})\n")

result = panel.read_buildings_from_state(click_x, click_y, close_after=True,
                                         debug_dir=PROJECT_ROOT / "debug_roi" / "state_buildings")

if result is None:
    print("读取失败")
    sys.exit(1)

print(f"=== 地区建筑列表 ===")
print(f"建筑数: {len(result.buildings)}")
cur_cat = None
for b in result.buildings:
    if b.category != cur_cat:
        cur_cat = b.category
        print(f"\n  [{cur_cat or '?'}]")
    extra = f"  收益={b.earnings}" if b.earnings else ""
    print(f"    {b.name:　<10}  规模={b.size}{extra}")

print(f"\n=== 劳动力汇总 ===")
print(f"  求职者: {result.jobseekers}")
print(f"  自给农: {result.peasants}")
print(f"  失业: {result.unemployed}")
print(f"  资质充足: {result.has_qualifications}")

print("\n完成。")
