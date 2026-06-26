"""agent 数据层：由 ``tools/gen/`` 生成的查找表等数据模块。

当前包含：
    - ``building_names``: 从游戏 localization 提取的 114 个权威建筑中文名，
      供 OCR 错字模糊规范化（编辑距离匹配）。
"""
from agent.data.building_names import BUILDING_NAMES, CANONICAL_NAMES

__all__ = ["BUILDING_NAMES", "CANONICAL_NAMES"]