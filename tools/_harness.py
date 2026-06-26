"""tools/_harness.py — 共享连接样板。

所有 ``tools/tests/`` 与 ``tools/diag/`` 脚本通过 ``make_tasker()``
拿到 (ctrl, tasker, hwnd) 三件套，避免每个脚本重复 25 行样板。

用法::

    import io, sys
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                                  line_buffering=True)
    from tools._harness import make_tasker
    ctrl, tasker, hwnd = make_tasker()

    from agent.panels import BudgetPanel
    panel = BudgetPanel(ctrl, tasker, hwnd)
    ...

前提：Victoria 3 已运行且窗口可见（不可最小化）。
"""
from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from maa.controller import Win32Controller
from maa.define import MaaWin32InputMethodEnum as IM
from maa.define import MaaWin32ScreencapMethodEnum as SC
from maa.resource import Resource
from maa.tasker import Tasker
from maa.toolkit import Toolkit

TITLE_KEYWORD = "victoria 3"


def find_window():
    """定位 Victoria 3 游戏窗口。

    Returns:
        ``Toolkit.find_desktop_windows()`` 找到的窗口对象。
        找不到时抛 ``RuntimeError``。
    """
    wins = Toolkit.find_desktop_windows()
    matches = [w for w in wins if TITLE_KEYWORD in (w.window_name or "").lower()]
    if not matches:
        raise RuntimeError(
            f"未找到包含 {TITLE_KEYWORD!r} 的窗口。请确认游戏已启动且窗口可见。"
        )
    return matches[0]


def make_tasker(*, logging: bool = False):
    """连接游戏窗口并构造 (ctrl, tasker, hwnd)。

    Args:
        logging: 是否开启 MaaFramework 日志。

    Returns:
        ``(Win32Controller, Tasker, hwnd:int)``。
    """
    Toolkit.init_option(str(PROJECT_ROOT), {"logging": logging})
    win = find_window()
    ctrl = Win32Controller(
        win.hwnd, SC.Background, IM.SendMessageWithCursorPos, IM.PostMessage
    )
    ctrl.post_connection().wait()
    res = Resource()
    res.post_bundle(str(PROJECT_ROOT / "assets" / "resource")).wait()
    tasker = Tasker()
    tasker.bind(res, ctrl)
    return ctrl, tasker, win.hwnd