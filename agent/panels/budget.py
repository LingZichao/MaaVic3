"""预算面板（F2 / 侧边栏）读取。

预算面板是 ``default_block_window``（侧边窄面板，宽约 373px 截图），
有 3 个标签页：概览 / 地区 / 资产。概览页含国家收入和支出明细，
可滚动；地区页列出各州收支；资产页显示黄金储备、投资池和信贷。

用法::

    from agent.panels.budget import BudgetPanel
    panel = BudgetPanel(ctrl, tasker, hwnd)
    overview = panel.read_overview(method="sidebar")
    for item in overview.revenue_items:
        print(f"{item.name}  {item.amount}")
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Optional

from agent.core.panel_base import PanelBase


@dataclass
class BudgetLineItem:
    """预算收支行项。"""
    name: str
    amount: Optional[str] = None


@dataclass
class BudgetOverviewResult:
    """概览页读取结果。"""
    weekly_balance: Optional[str] = None
    revenue_items: list[BudgetLineItem] = field(default_factory=list)
    expense_items: list[BudgetLineItem] = field(default_factory=list)
    ocr_text: list[str] = field(default_factory=list)


@dataclass
class StateBudgetItem:
    """单个地区预算行。"""
    name: str
    wages: Optional[str] = None
    expenses: Optional[str] = None
    taxes: Optional[str] = None


@dataclass
class StatesTabResult:
    """地区标签页读取结果。"""
    states: list[StateBudgetItem] = field(default_factory=list)
    ocr_text: list[str] = field(default_factory=list)


@dataclass
class AssetsTabResult:
    """资产标签页读取结果。"""
    gold_reserves: Optional[str] = None
    investment_pool: Optional[str] = None
    investment_pool_change: Optional[str] = None
    principal: Optional[str] = None
    max_credit: Optional[str] = None
    remaining_credit: Optional[str] = None
    interest_rate: Optional[str] = None
    ocr_text: list[str] = field(default_factory=list)


class BudgetPanel(PanelBase):
    """预算面板读取器。

    前提：游戏已暂停。

    坐标均基于 1280×720 截图。几何与标签页位置由 ``budget_panel.gui`` +
    ``block_windows.gui`` + ``tab_bars.gui`` 推算并经截图校验（见 ``AGENTS.md``）。
    """

    VK_F2 = 113

    # 标签页按钮点击位置（截图坐标 1280×720）
    # panel 内容 x 起始 ≈ 35（LENS_TOOLBAR_MARGIN_LEFT=53 native ÷1.5）
    # panel 宽度 ≈ 373（@panel_width_plus_20=560 native ÷1.5）
    # tab_buttons hbox margin {3,0} + 5px divider × 2 → 3 等分
    # tab y ≈ 210（header 68 + top_illu 67 + 半个 tab 高度）
    TAB_POSITIONS: dict[int, tuple[int, int]] = {
        1: (100, 210),   # 概览
        2: (221, 210),   # 地区
        3: (342, 210),   # 资产
    }

    # 面板内容 ROI（截图坐标）
    PANEL_X = 35
    PANEL_W = 373
    SCROLLAREA_Y = 220
    SCROLLAREA_H = 500

    # 滚动条位置（内容区 x≈395 以右，面板右边缘 x≈408）
    # default_block_window 的 scrollbar_vertical 在 scrollarea 右侧
    SCROLLBAR_POS = (403, 400)

    # 地区标签页排序按钮位置（截图坐标）
    # budget_panel.gui: sort_buttons hbox, layoutstretchfactor 2.5:1:1:1
    # 按钮在滚动区顶部 y≈230，宽度按 2.5:1:1:1 分配 @panel_width=360(截图)
    SORT_BUTTON_POSITIONS: dict[str, tuple[int, int]] = {
        "name":     (120, 230),   # 地区（2.5/5.5 = 164px 宽）
        "wages":    (240, 230),   # 工资（1/5.5 = 65px 宽）
        "expenses": (305, 230),   # 支出
        "taxes":    (370, 230),   # 赋税
    }

    # ------------------------------------------------------------------
    # 公开方法
    # ------------------------------------------------------------------

    def open(self, *, method: str = "key") -> None:
        """打开预算面板。

        Args:
            method: ``"key"`` 用 F2，``"sidebar"`` 用侧边栏图标 (16, 187)。
        """
        self.ctrl.post_click(283, 205).wait()  # 关闭可能的游戏内菜单
        time.sleep(1.0)
        if method == "sidebar":
            self.ctrl.post_click(16, 187).wait()
        else:
            self.ctrl.post_press_key(self.VK_F2).wait()
        time.sleep(2.5)
        self.switch_to_tab(1)

    def read_overview(
        self, *, close_after: bool = True, method: str = "key"
    ) -> Optional[BudgetOverviewResult]:
        """读取概览页：周收支、收入明细、支出明细（自动滚动）。"""
        try:
            self.open(method=method)
            self.switch_to_tab(1)

            # 周收支在固定区域（top_illu），先单次 OCR 捕获
            self.ctrl.post_screencap().wait()
            img = self.ctrl.cached_image.copy()
            fixed_texts = self._ocr_image(img, (self.PANEL_X, 130, self.PANEL_W, 100))
            weekly_balance = self._find_weekly_balance(fixed_texts)

            # 滚动读取收支明细 — 鼠标停在滚动条上避免 hover tooltip
            self._park_mouse(*self.SCROLLBAR_POS)
            texts, raw = self.scroll_reader.read_with_scroll(
                roi=(self.PANEL_X, self.SCROLLAREA_Y, self.PANEL_W, self.SCROLLAREA_H),
                scroll_pos=self.SCROLLBAR_POS,
                max_scrolls=4,
            )
            revenue, expenses = self._parse_overview(raw)

            result = BudgetOverviewResult(
                weekly_balance=weekly_balance,
                revenue_items=revenue,
                expense_items=expenses,
                ocr_text=texts,
            )
            if close_after:
                self.close()
            return result
        except Exception:
            import traceback
            traceback.print_exc()
            if close_after:
                self.close()
            return None

    def sort_states_by(self, field: str) -> None:
        """点击排序按钮按指定字段排序地区列表。

        应在 ``read_states(sort_by=...)`` 之前调用，或直接用 ``sort_by`` 参数。

        Args:
            field: ``"name"`` / ``"wages"`` / ``"expenses"`` / ``"taxes"``。
        """
        if field not in self.SORT_BUTTON_POSITIONS:
            raise ValueError(f"排序字段应为 name/wages/expenses/taxes，收到 {field}")
        x, y = self.SORT_BUTTON_POSITIONS[field]
        self.ctrl.post_click(x, y).wait()
        time.sleep(0.5)
        # 排序后鼠标回到滚动条，避免 hover tooltip
        self._park_mouse(*self.SCROLLBAR_POS)

    def read_states(
        self, *, close_after: bool = True, method: str = "key",
        sort_by: Optional[str] = None,
    ) -> Optional[StatesTabResult]:
        """读取地区标签页：各州工资/支出/赋税（自动滚动）。

        Args:
            close_after: 读取完成后是否自动关闭面板。
            method: ``"key"`` 用 F2，``"sidebar"`` 用侧边栏图标。
            sort_by: 排序字段 ``"name"`` / ``"wages"`` / ``"expenses"`` / ``"taxes"``，
                     ``None`` 表示不排序（用游戏默认顺序）。
        """
        try:
            self.open(method=method)
            self.switch_to_tab(2)

            if sort_by:
                self.sort_states_by(sort_by)

            # 鼠标停在滚动条上避免 state item hover tooltip 卡住滚动
            self._park_mouse(*self.SCROLLBAR_POS)
            texts, raw = self.scroll_reader.read_with_scroll(
                roi=(self.PANEL_X, self.SCROLLAREA_Y, self.PANEL_W, self.SCROLLAREA_H),
                scroll_pos=self.SCROLLBAR_POS,
                max_scrolls=8,
            )
            states = self._parse_states(raw)
            result = StatesTabResult(states=states, ocr_text=texts)
            if close_after:
                self.close()
            return result
        except Exception:
            import traceback
            traceback.print_exc()
            if close_after:
                self.close()
            return None

    def read_assets(
        self, *, close_after: bool = True, method: str = "key"
    ) -> Optional[AssetsTabResult]:
        """读取资产标签页：黄金储备/投资池/信贷（通常无需滚动）。"""
        try:
            self.open(method=method)
            self.switch_to_tab(3)

            self.ctrl.post_screencap().wait()
            img = self.ctrl.cached_image.copy()
            texts = self._ocr_image(
                img,
                (self.PANEL_X, self.SCROLLAREA_Y, self.PANEL_W, self.SCROLLAREA_H),
            )
            result = self._parse_assets(texts)
            result.ocr_text = texts
            if close_after:
                self.close()
            return result
        except Exception:
            import traceback
            traceback.print_exc()
            if close_after:
                self.close()
            return None

    # ── 解析器 ──────────────────────────────────────────────────────
    # `_park_mouse` / `_ocr_image` / `_screenshot` / `scroll_reader`
    # / `switch_to_tab` / `close` 均继承自 ``PanelBase``。

    @staticmethod
    def _find_weekly_balance(texts: list[str]) -> Optional[str]:
        """从固定区域文本中提取周收支（如 -1.91K）。

        OCR 可能读到 "f -1.91K" 或 "f-1.91K" 等带前缀的文本。
        """
        for t in texts:
            # 优先找带 K/M/B 后缀的数值（可能带 +/- 前缀和 f 等噪声前缀）
            m = re.search(r"([+-]?[\d.]+[KMB])", t)
            if m:
                return m.group(1)
        # 兜底：纯数字（至少 2 位）
        for t in texts:
            m = re.search(r"([+-]?[\d.]{2,})", t)
            if m and "概览" not in t and "地区" not in t and "资产" not in t:
                return m.group(1)
        return None

    # 概览页已知关键词
    _REVENUE_KEYWORDS = {
        "关税", "铸币", "政府分红", "投资池划转", "外交条约",
        "条约", "额外收入", "所得税", "人头税", "消费税",
        "股息税", "政府股份", "投资收入",
    }
    _EXPENSE_KEYWORDS = {
        "建造商品", "政府工资", "政府建筑", "军队工资",
        "军事维护", "军用奴隶", "补给船", "军事船舰",
        "福利", "补贴", "补助金", "转移支付", "利息",
        "额外支出", "政府奴隶", "港口", "船运线路",
        "国有建筑亏损", "补给船线路", "军事船舰维护",
    }
    _SECTION_HEADERS = {"国家收入", "国家支出", "未实现"}

    @classmethod
    def _parse_overview(
        cls, raw: list[dict]
    ) -> tuple[list[BudgetLineItem], list[BudgetLineItem]]:
        """从概览页 OCR raw 数据解析收入/支出明细。

        每行项目：左侧文本（名称）+ 右侧文本（金额），
        在同一 y 附近、x 分别在 ~40 和 ~350。
        """
        revenue: list[BudgetLineItem] = []
        expenses: list[BudgetLineItem] = []
        current_section: Optional[str] = None

        # 按 (scroll, y, x) 排序
        sorted_raw = sorted(raw, key=lambda item: (
            item.get("_scroll", 0),
            item["box"][1] if item.get("box") else 0,
            item["box"][0] if item.get("box") else 0,
        ))

        i = 0
        while i < len(sorted_raw):
            item = sorted_raw[i]
            text = (item.get("text") or "").strip()
            box = item.get("box")

            # 检测区域切换
            if "国家收入" in text:
                current_section = "revenue"
                i += 1
                continue
            if "国家支出" in text:
                current_section = "expense"
                i += 1
                continue

            # 匹配行项名称（左侧文本，x < 200）
            if box and box[0] < 200 and len(text) >= 2:
                matched = False
                for kw in cls._REVENUE_KEYWORDS | cls._EXPENSE_KEYWORDS:
                    if kw in text:
                        matched = True
                        break
                if matched:
                    # 找同 y 最近的金额（右侧，x > 250）
                    # 金额 y 可能略高或略低于名称，双向搜索取最近
                    gy = box[1]
                    best_amount = None
                    best_dy = 999
                    for j in range(len(sorted_raw)):
                        if j == i:
                            continue
                        cand = sorted_raw[j]
                        cbox = cand.get("box")
                        if not cbox:
                            continue
                        if cand.get("_scroll", 0) != item.get("_scroll", 0):
                            continue
                        dy = abs(cbox[1] - gy)
                        if dy > 25:
                            continue
                        if cbox[0] > 250:
                            ctext = (cand.get("text") or "").strip()
                            if ctext and ctext[0] in "+-0123456789":
                                if dy < best_dy:
                                    best_dy = dy
                                    best_amount = ctext
                    amount = best_amount
                    line_item = BudgetLineItem(name=text, amount=amount)
                    if current_section == "expense" or (
                        current_section is None and any(
                            kw in text for kw in cls._EXPENSE_KEYWORDS
                        )
                    ):
                        expenses.append(line_item)
                    else:
                        revenue.append(line_item)
            i += 1

        return revenue, expenses

    @classmethod
    def _parse_states(cls, raw: list[dict]) -> list[StateBudgetItem]:
        """从地区标签页 OCR raw 数据解析各州收支。

        每个州行：名称（左）+ 工资 + 支出 + 赋税（三列右对齐）。
        """
        sorted_raw = sorted(raw, key=lambda item: (
            item.get("_scroll", 0),
            item["box"][1] if item.get("box") else 0,
            item["box"][0] if item.get("box") else 0,
        ))

        # 跳过表头（地区/工资/支出/赋税）
        header_keywords = {"地区", "工资", "支出", "赋税"}
        started = False
        states: list[StateBudgetItem] = []

        i = 0
        while i < len(sorted_raw):
            item = sorted_raw[i]
            text = (item.get("text") or "").strip()
            box = item.get("box")

            if not started:
                if any(kw in text for kw in header_keywords):
                    i += 1
                    continue
                # 第一个非表头文本开始解析
                if box and box[0] < 150 and len(text) >= 2:
                    started = True
                else:
                    i += 1
                    continue

            # 州名：左侧文本 x < 150
            if box and box[0] < 150 and len(text) >= 2:
                # 跳过排序按钮文本
                if text in header_keywords:
                    i += 1
                    continue
                # 收集同行右侧的数值
                gy = box[1]
                values: list[str] = []
                for j in range(i + 1, min(i + 6, len(sorted_raw))):
                    cand = sorted_raw[j]
                    cbox = cand.get("box")
                    if not cbox:
                        continue
                    if abs(cbox[1] - gy) > 20:
                        break
                    ctext = (cand.get("text") or "").strip()
                    if cbox[0] > 150 and ctext:
                        values.append(ctext)
                state = StateBudgetItem(name=text)
                if len(values) >= 1:
                    state.wages = values[0]
                if len(values) >= 2:
                    state.expenses = values[1]
                if len(values) >= 3:
                    state.taxes = values[2]
                states.append(state)
            i += 1

        return states

    @classmethod
    def _parse_assets(cls, texts: list[str]) -> AssetsTabResult:
        """从资产标签页 OCR 文本解析黄金储备/投资池/信贷信息。

        标签和数值可能在不同文本行。先从标签文本本身提取数值，
        找不到再向后看 1-2 行。不向前看以避免拿到上一个项目的值。
        """
        result = AssetsTabResult()
        used: set[int] = set()  # 已消费的 texts 索引

        def extract_num(t: str) -> Optional[str]:
            """从文本中提取数值（如 160K、-1.91K、7.7%、33.34M）。"""
            m = re.search(r"([+-]?[\d.]+[KMB%]?)", t)
            if m and re.search(r"\d", m.group(1)):
                return m.group(1)
            return None

        def find_value(label_idx: int) -> Optional[str]:
            """先从标签文本本身找数值，找不到向后看 1-2 行。"""
            # 标签文本本身可能含数值（如 "利率：7.7%"）
            val = extract_num(texts[label_idx])
            if val:
                used.add(label_idx)
                return val
            # 向后看 1-2 行
            for j in range(label_idx + 1, min(label_idx + 3, len(texts))):
                if j in used:
                    continue
                val = extract_num(texts[j])
                if val:
                    used.add(j)
                    return val
            return None

        for i, t in enumerate(texts):
            if i in used:
                continue
            # 黄金储备（匹配 "黄金储备" 或 "储备：" 但不匹配 "信贷" ）
            if "储备" in t and "信贷" not in t and not result.gold_reserves:
                result.gold_reserves = find_value(i)
            # 投资池
            elif "投资池" in t and not result.investment_pool:
                result.investment_pool = find_value(i)
                # 变化值在括号内
                for j in range(i, min(i + 3, len(texts))):
                    m = re.search(r"\(([+-]?[\d.]+[KMB]?)\)", texts[j])
                    if m:
                        result.investment_pool_change = m.group(1)
                        break
            # 利率（含数值在标签行内）
            elif "利率" in t and not result.interest_rate:
                result.interest_rate = find_value(i)
            # 信用额度 / 最大信贷（匹配 "信贷额" 不匹配 "剩余"）
            elif "信贷额" in t and "剩余" not in t and not result.max_credit:
                result.max_credit = find_value(i)
            # 本金
            elif "本金" in t and not result.principal:
                result.principal = find_value(i)
            # 剩余额度
            elif "剩余" in t and not result.remaining_credit:
                result.remaining_credit = find_value(i)

        return result
