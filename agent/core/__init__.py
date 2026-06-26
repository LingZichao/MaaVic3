"""agent 核心：基础设施层（非面板业务）。

- ``panel_base``: 面板读取器基类 ``PanelBase``
- ``scroll``: 滚动 + OCR 合并读取器 ``ScrollReader``、滚轮/坐标工具
- ``idle_checker``: 默认状态（主界面无面板）检测
"""
from agent.core.idle_checker import ensure_default, is_default_state, wait_for_default
from agent.core.panel_base import PanelBase
from agent.core.scroll import ScrollReader, get_coord_scale, post_mouse_wheel

__all__ = [
    "PanelBase",
    "ScrollReader", "post_mouse_wheel", "get_coord_scale",
    "is_default_state", "wait_for_default", "ensure_default",
]