#!/usr/bin/env python3
"""测试地区 tooltip 读取：打开预算面板地区 tab，中键点击前几个地区名。"""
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

# 打开预算面板 → 地区 tab
panel.open(method="sidebar")
panel.switch_to_tab(2)
time.sleep(0.5)

# OCR 找可见地区名
ctrl.post_screencap().wait()
img = ctrl.cached_image.copy()
s = ScrollReader._OCR_SCALE
img_up = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
roi = (panel.PANEL_X, 240, panel.PANEL_W, 480)
x, y, w, h = roi
job = tasker.post_recognition(
    JRecognitionType.OCR,
    JOCR(roi=(int(x * s), int(y * s), int(w * s), int(h * s)),
          order_by="Vertical"),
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
raw.sort(key=lambda item: (
    item["box"][1] if item.get("box") else 0,
    item["box"][0] if item.get("box") else 0,
))

# 筛选地区名（x < 150，y > 245，长度 >= 2，跳过表头）
state_items = []
for item in raw:
    box = item.get("box")
    if not box:
        continue
    if box[0] < 150 and box[1] > 245 and len(item["text"]) >= 2:
        state_items.append(item)

print(f"找到 {len(state_items)} 个可见地区")
print(f"将读取前 3 个地区的 tooltip\n")

# 读取前 3 个地区
for i, item in enumerate(state_items[:3]):
    box = item["box"]
    click_x = box[0] + 5
    click_y = box[1] + box[3] // 2
    print(f"=== 地区 {i+1}: {item['text']!r}  位置=({click_x}, {click_y}) ===")

    info = reader.capture_at(click_x, click_y, name=item["text"])
    if info is None:
        print("  未捕获到 tooltip")
    else:
        print(f"  [OCR raw] {info.ocr_text}")
        print(f"  名称: {info.name}")
        print(f"  类型: {info.type}")
        print(f"  整合: {info.incorporation}  所有者: {info.owner}")
        print(f"  城镇化: {info.urbanization}")
        print(f"  市场接入: {info.market_access}  基础设施: {info.infrastructure}")
        print(f"  GDP: {info.gdp}  占比: {info.gdp_percentage}")
        print(f"  赋税: {info.tax_revenue}")
        if info.not_connected_to_world_market:
            print(f"  国际市场: 未接入（无贸易中心）")
        else:
            print(f"  国际市场接入: {info.world_market_access}  "
                  f"贸易容量: {info.trade_capacity_usage}/{info.trade_capacity_total}")
        print(f"  人口: {info.population}")
        print(f"  生活水平: {info.sol_label}({info.sol_value})")
        print(f"  求职者: {info.jobseekers}  自给农: {info.peasants}  失业: {info.unemployed}")
        print(f"  资质充足: {info.has_qualifications}")
        print(f"  特质: {info.traits}")
    print()

panel.close()
print("完成。")
