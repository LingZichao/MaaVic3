#!/usr/bin/env python3
"""测试 idle_checker：验证默认状态、有面板、暂停菜单三种场景。

用法：
    python tools/test_idle_checker.py [default|panel|pause]

- default: 当前应为默认状态，预期 is_default_state() = True
- panel:   打开预算面板，预期 = False
- pause:   打开暂停菜单（ESC），预期 = False
"""
import io
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
sys.path.insert(0, ".")

from maa.controller import Win32Controller
from maa.define import MaaWin32InputMethodEnum as IM
from maa.define import MaaWin32ScreencapMethodEnum as SC
from maa.resource import Resource
from maa.tasker import Tasker
from maa.toolkit import Toolkit

PROJECT_ROOT = "."
Toolkit.init_option(PROJECT_ROOT, {"logging": False})
wins = Toolkit.find_desktop_windows()
win = [w for w in wins if "victoria 3" in (w.window_name or "").lower()][0]
ctrl = Win32Controller(win.hwnd, SC.Background, IM.SendMessageWithCursorPos, IM.PostMessage)
ctrl.post_connection().wait()
res = Resource(); res.post_bundle("assets/resource").wait()
tasker = Tasker(); tasker.bind(res, ctrl)

from agent.core.idle_checker import is_default_state, wait_for_default
from agent.panels.budget import BudgetPanel

mode = sys.argv[1] if len(sys.argv) > 1 else "default"
print(f"模式: {mode}")

if mode == "panel":
    budget = BudgetPanel(ctrl, tasker, hwnd=win.hwnd)
    budget.open(method="key")
    time.sleep(2)
elif mode == "pause":
    # 打开暂停菜单（按 ESC）
    ctrl.post_press_key(27).wait()
    time.sleep(1.5)

result = is_default_state(ctrl, tasker)
print(f"is_default_state() = {result}")

if mode == "default":
    print("预期: True  ", "PASS" if result else "FAIL")
elif mode == "panel":
    print("预期: False  ", "PASS" if not result else "FAIL")
elif mode == "pause":
    print("预期: False  ", "PASS" if not result else "FAIL")

# 收尾：回到默认状态
if mode in ("panel", "pause"):
    print("\n尝试 wait_for_default 回到默认状态...")
    ok = wait_for_default(ctrl, tasker, win.hwnd, timeout=8)
    print(f"wait_for_default() = {ok}")
