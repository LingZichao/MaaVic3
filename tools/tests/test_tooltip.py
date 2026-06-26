#!/usr/bin/env python3
"""测试 tooltip 捕获：对全部主图标中键点击，OCR 读取详细信息。"""
import io
import sys
import time
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)

from maa.controller import Win32Controller
from maa.define import MaaWin32InputMethodEnum as IM
from maa.define import MaaWin32ScreencapMethodEnum as SC
from maa.resource import Resource
from maa.tasker import Tasker
from maa.toolkit import Toolkit

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from agent.panels.tooltip import ICON_POSITIONS, TooltipCapture

Toolkit.init_option(str(PROJECT_ROOT), {"logging": False})

wins = Toolkit.find_desktop_windows()
win = [w for w in wins if "victoria 3" in (w.window_name or "").lower()][0]
print(f"窗口: {win.window_name}")

ctrl = Win32Controller(win.hwnd, SC.Background, IM.SendMessageWithCursorPos, IM.PostMessage)
ctrl.post_connection().wait()
print(f"连接: {ctrl.connected}")

res = Resource()
res.post_bundle(str(PROJECT_ROOT / "assets" / "resource")).wait()
tasker = Tasker()
tasker.bind(res, ctrl)
print("Tasker ready\n")

cap = TooltipCapture(ctrl, tasker)
out_dir = PROJECT_ROOT / "debug" / "tooltip_test"

primary_icons = ["bureaucracy", "authority", "influence", "supply_ships", "money"]

for name in primary_icons:
    print(f"=== {name} ===")
    result = cap.capture(name, wait=1.5, out_dir=out_dir)
    if result is None:
        print("  [未检测到 tooltip]")
        print()
        continue

    print(f"  ROI: {result.roi}")
    print(f"  OCR ({len(result.ocr_text)} lines):")
    for t in result.ocr_text:
        print(f"    {t}")
    print()
    time.sleep(0.3)

ctrl.post_inactive().wait()
print("完成。")
