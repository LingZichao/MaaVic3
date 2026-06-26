#!/usr/bin/env python3
"""打印法律标签页 OCR 原始文本，调试缺失的法律组。"""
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

from agent.panels.politics import PoliticsPanel

panel = PoliticsPanel(ctrl, tasker, hwnd=win.hwnd)
panel.open()
panel.switch_to_tab(3)
time.sleep(1.0)
texts, raw = panel.scroll_reader.read_with_scroll(
    roi=(55, 150, 1190, 550),
    scroll_pos=(640, 400),
    max_scrolls=8,
)
panel.close()

missing = ["官僚体制", "言论自由", "奴隶制"]
print(f"OCR 共 {len(texts)} 条文本\n")
print("=== 所有文本 ===")
for i, t in enumerate(texts):
    tag = ""
    for m in missing:
        if m[:2] in t or t in m:
            tag = f"  ← 可能是 {m}?"
    print(f"  {i:3d} {t}{tag}")

print("\n=== 缺失法律组检查 ===")
for m in missing:
    found = [t for t in texts if m[:2] in t]
    print(f"  {m}: 含前2字 '{m[:2]}' 的文本: {found if found else '无'}")
