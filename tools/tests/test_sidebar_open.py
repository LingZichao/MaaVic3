#!/usr/bin/env python3
"""测试侧边栏打开政治面板。"""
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

print("=== 用侧边栏打开政治面板 ===")
result = panel.read_overview(method="sidebar")
if result:
    print(f"  标签页: {' '.join(result.tabs)}")
    print(f"  政体: {result.government_type}")
    print(f"  合法性: {result.legitimacy_text}")
    print(f"  统治者: {result.ruler_title} {result.ruler_name}")
    print("  [侧边栏打开成功]")
else:
    print("  [侧边栏打开失败]")

print("\n完成。")
