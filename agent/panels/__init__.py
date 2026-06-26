"""agent 面板读取器层：每个 Victoria 3 面板一个模块。

模块约定：
    - 一个 ``@dataclass`` 结果类 + 一个面板类（继承 ``PanelBase``）+ 静态解析方法
    - 类属性声明该面板的几何（``TAB_POSITIONS`` / ``SORT_BUTTON_POSITIONS`` /
      ``SCROLLBAR_POS`` 等）
    - 面板类提供 ``open()`` / ``close()`` / ``read_*()``

对应 .gui 文件见 ``AGENTS.md``「已有模块」表。
"""
from agent.panels.budget import (
    AssetsTabResult,
    BudgetLineItem,
    BudgetOverviewResult,
    BudgetPanel,
    StateBudgetItem,
    StatesTabResult,
)
from agent.panels.politics import (
    GovernmentTabResult,
    IGClout,
    InstitutionItem,
    InstitutionsTabResult,
    LawItem,
    LawsTabResult,
    PoliticsOverviewResult,
    PoliticsPanel,
)
from agent.panels.production_lens import (
    ProductionLens,
    ProductionLensResult,
    StateRow,
)
from agent.panels.state import StateInfo, StateTooltipReader
from agent.panels.state_panel import BuildingItem, StateBuildingsResult, StatePanel
from agent.panels.tooltip import ICON_POSITIONS, TooltipCapture, TooltipResult

__all__ = [
    "TooltipCapture", "TooltipResult", "ICON_POSITIONS",
    "PoliticsPanel", "PoliticsOverviewResult", "IGClout",
    "GovernmentTabResult", "LawsTabResult", "LawItem",
    "InstitutionsTabResult", "InstitutionItem",
    "BudgetPanel", "BudgetOverviewResult", "BudgetLineItem",
    "StatesTabResult", "StateBudgetItem",
    "AssetsTabResult",
    "StateTooltipReader", "StateInfo",
    "StatePanel", "StateBuildingsResult", "BuildingItem",
    "ProductionLens", "ProductionLensResult", "StateRow",
]