#!/usr/bin/env python3
"""调试预算面板 OCR 原始数据。"""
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

Toolkit.init_option(str(PROJECT_ROOT), {"logging": False})
wins = Toolkit.find_desktop_windows()
win = [w for w in wins if "victoria 3" in (w.window_name or "").lower()][0]
ctrl = Win32Controller(win.hwnd, SC.Background, IM.SendMessageWithCursorPos, IM.PostMessage)
ctrl.post_connection().wait()
res = Resource()
res.post_bundle(str(PROJECT_ROOT / "assets" / "resource")).wait()
tasker = Tasker()
tasker.bind(res, ctrl)

from agent.panels.budget import BudgetPanel

panel = BudgetPanel(ctrl, tasker, hwnd=win.hwnd)

# ── 概览页调试 ──
panel.open(method="sidebar")
panel.switch_to_tab(1)

# 固定区域
ctrl.post_screencap().wait()
img = ctrl.cached_image.copy()
fixed = panel._ocr_image(img, (35, 130, 373, 100))
print("=== 固定区域 (周收支) ===")
for t in fixed:
    print(f"  {t}")

# 滚动区域
texts, raw = panel.scroll_reader.read_with_scroll(
    roi=(35, 220, 373, 500),
    scroll_pos=(220, 460),
    max_scrolls=4,
)
print(f"\n=== 概览滚动区 ({len(raw)} 条) ===")
for item in raw:
    box = item.get("box")
    scroll = item.get("_scroll", 0)
    print(f"  [scroll={scroll} {box[0]:3d},{box[1]:3d}] {item['text']}")
panel.close()

# ── 资产页调试 ──
panel.open(method="sidebar")
panel.switch_to_tab(3)
time.sleep(1.0)
ctrl.post_screencap().wait()
img = ctrl.cached_image.copy()
assets_texts = panel._ocr_image(img, (35, 220, 373, 500))
print(f"\n=== 资产页 ({len(assets_texts)} 条) ===")
for t in assets_texts:
    print(f"  {t}")
panel.close()

print("\n完成。")
