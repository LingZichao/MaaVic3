"""生产视图镜头（production_lens）操作。

流程：
    1. 点底部「生产」镜头按钮（或 alt+1 / shift+1）→ 弹出建筑分类菜单
    2. 选分类 tab（发展/农业/资源/城镇）
    3. 选建筑类型选项（OCR 文字 → 点 icon）
    4. 左侧「建造互动」面板出现，列出可建造的地区及数据
    5. 找到目标地区行 → 点右侧「+」按钮下达建造

坐标均基于截图 1280×720。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

import cv2

from agent.core.panel_base import PanelBase
from agent.core.scroll import post_mouse_wheel


@dataclass
class StateRow:
    """建造互动面板中一行地区数据。"""
    name: str
    peasants: Optional[str] = None   # 自给农
    infra: Optional[str] = None      # 基础设施余量（如 +31）
    gdp_rate: Optional[str] = None   # GDP 增速
    revenue: Optional[str] = None    # 毛利润


@dataclass
class ProductionLensResult:
    """生产视图读取结果。"""
    tab: Optional[str] = None
    building: Optional[str] = None
    states: list[StateRow] = field(default_factory=list)


class ProductionLens(PanelBase):
    """生产视图镜头操作器。

    用法::

        lens = ProductionLens(ctrl, tasker, hwnd)
        lens.open()
        lens.switch_tab("发展")
        lens.select_building("铁路")   # OCR 找到并点击
        states = lens.read_states()    # 读地区列表
        lens.add_to_state("朗格多克")  # 点「+」下达建造
        lens.close()

    坐标基于 1280×720 截图，经 ``tools/diag_production_lens.py`` 校验。
    继承 ``PanelBase``：``__init__`` / ``close`` / ``_park_mouse`` /
    ``_ocr_raw`` 由基类提供。
    """

    # 底部镜头按钮（截图 1280×720）
    LENS_BTN = (563, 690)

    # 4 个分类 tab（y≈592，由诊断截图校验）
    TAB_POSITIONS: dict[str, tuple[int, int]] = {
        "发展":  (423, 592),
        "农业":  (571, 592),
        "资源":  (716, 592),
        "城镇":  (862, 592),
    }

    # 建筑选项区：图标 y≈620，文字 y≈651
    # 菜单从 x≈353 开始，每格约 66px（生产视图全宽约 600px / 9 选项）
    OPTION_ICON_Y = 620
    OPTION_TEXT_Y = 651
    # 菜单选项水平扫描范围（x 350-950）
    OPTION_SCAN_ROI = (350, 637, 600, 28)  # 文字行：(x, y, w, h)

    # 建造互动面板（左侧，0-409px）
    PANEL_X = 35
    PANEL_W = 373
    # 列标题行 y≈185；行数据从 y≈211 起，行高约 27px
    ROW_START_Y = 211
    ROW_H = 27
    # 各列 x（截图坐标，对应「地区名/自给农/基础设施/GDP增速/毛利润」）
    COL_NAME_X   = (35,  120)   # 地区名 x 范围
    COL_PEASANTS_X = 197
    COL_INFRA_X    = 245
    COL_GDP_X      = 291
    COL_REVENUE_X  = 339
    # 「+」扩展按钮 x（右边缘，需偏右对准 + 图标）
    EXPAND_BTN_X = 390
    # 滚动条（左侧面板右边缘，需偏右一点停在滚动条空白区）
    SCROLLBAR_POS = (403, 400)
    # OCR 扫描区域（state list）
    LIST_ROI = (35, 185, 373, 430)

    # ------------------------------------------------------------------
    # 公开方法（close / _park_mouse / _ocr_raw / __init__ 继承自 PanelBase）
    # ------------------------------------------------------------------

    # ── 公开方法 ─────────────────────────────────────────────────────

    def is_open(self) -> bool:
        """检查生产视图菜单是否已展开（4 个分类 tab 文字可见）。"""
        self.ctrl.post_screencap().wait()
        img = self.ctrl.cached_image.copy()
        raw = self._ocr_raw(img, (350, 585, 600, 22))  # tab 文字行
        found = 0
        for item in raw:
            t = (item["text"] or "").strip()
            if any(k in t for k in ("发展", "农业", "资源", "城镇")):
                found += 1
        return found >= 2

    def open(self) -> None:
        """打开生产视图（若已打开则不重复点击；点击后验证菜单展开）。"""
        if self.is_open():
            return
        x, y = self.LENS_BTN
        for attempt in range(3):
            self.ctrl.post_click(x, y).wait()
            time.sleep(2.0)
            if self.is_open():
                return
        # 3 次都没打开也不报错，后续 select_building 会自然失败


    def switch_tab(self, tab: str) -> None:
        """切换到分类 tab（发展/农业/资源/城镇）。"""
        if tab not in self.TAB_POSITIONS:
            raise ValueError(f"未知 tab {tab!r}，可用: {list(self.TAB_POSITIONS)}")
        x, y = self.TAB_POSITIONS[tab]
        self.ctrl.post_click(x, y).wait()
        time.sleep(1.0)

    def select_building(self, building_name: str) -> bool:
        """通过 OCR 找到建筑选项并点击，验证建造互动面板弹出。

        Args:
            building_name: 建筑名称的关键词（如「铁路」「政府行政机构」）。

        Returns:
            True 表示找到并点击且面板弹出；False 表示未找到或面板未弹出。
        """
        for attempt in range(3):
            self.ctrl.post_screencap().wait()
            img = self.ctrl.cached_image.copy()
            raw = self._ocr_raw(img, self.OPTION_SCAN_ROI)
            for item in raw:
                text = (item["text"] or "").strip()
                box = item["box"]
                if not box or not text:
                    continue
                if building_name in text:
                    cx = box[0] + box[2] // 2
                    self.ctrl.post_click(cx, self.OPTION_ICON_Y).wait()
                    time.sleep(2.0)
                    if self._interaction_panel_open():
                        return True
                    # 面板未弹出，可能是时序问题，重试
                    time.sleep(0.5)
                    break
        return False

    def _interaction_panel_open(self) -> bool:
        """检查建造互动面板是否已弹出（检测「建造互动」标题）。"""
        self.ctrl.post_screencap().wait()
        img = self.ctrl.cached_image.copy()
        raw = self._ocr_raw(img, (150, 70, 200, 30))
        return any("建造互动" in (item["text"] or "") for item in raw)

    def read_states(self, *, max_scrolls: int = 6) -> list[StateRow]:
        """读取建造互动面板的地区列表。

        自动滚动直到列表底部，返回所有地区行。
        """
        rows: dict[str, StateRow] = {}
        order: list[str] = []

        for i in range(max_scrolls + 1):
            self._park_mouse(*self.SCROLLBAR_POS)
            self.ctrl.post_screencap().wait()
            img = self.ctrl.cached_image.copy()
            raw = self._ocr_raw(img, self.LIST_ROI)
            self._parse_rows(raw, rows, order)

            if i >= max_scrolls:
                break

            before = img
            self._park_mouse(*self.SCROLLBAR_POS)
            time.sleep(0.15)
            for _ in range(5):
                post_mouse_wheel(self.hwnd, *self.SCROLLBAR_POS, -120)
                time.sleep(0.05)
            time.sleep(0.7)

            self.ctrl.post_screencap().wait()
            after = self.ctrl.cached_image.copy()
            if self._diff_pixels(before, after) < 500:
                break

        # 滚回顶部
        self._scroll_top(max_scrolls + 1)

        return [rows[n] for n in order]

    # 建筑等级列（A+X 格式：A=已建等级，X=队列中数量）x 范围
    COL_LEVEL_X = (115, 150)

    def add_to_state(
        self,
        state_name: str,
        *,
        max_scrolls: int = 6,
        verify: bool = True,
    ) -> bool:
        """在建造互动面板中找到指定地区并点「+」按钮下达建造。

        若面板已在正确建筑选项页，直接调用此方法。

        Args:
            state_name: 地区名（部分匹配，只要 OCR 结果包含即可）。
            verify: 是否在点击后 OCR 确认建筑等级列的队列数 X 增加。

        Returns:
            True 表示找到并点击（且验证通过）；False 表示未找到或验证失败。
        """
        for i in range(max_scrolls + 1):
            self._park_mouse(*self.SCROLLBAR_POS)
            self.ctrl.post_screencap().wait()
            img = self.ctrl.cached_image.copy()
            raw = self._ocr_raw(img, self.LIST_ROI)

            # 找地区名行
            for item in raw:
                text = (item["text"] or "").strip()
                box = item["box"]
                if not box:
                    continue
                if state_name in text and self.COL_NAME_X[0] <= box[0] <= self.COL_NAME_X[1]:
                    row_y = box[1] + box[3] // 2
                    # 记录点击前的建筑等级值（A 或 A+X）
                    before_level = self._read_row_level(raw, row_y)
                    # 点「+」
                    self.ctrl.post_click(self.EXPAND_BTN_X, row_y).wait()
                    time.sleep(0.8)

                    if verify:
                        # 重新 OCR 同一行，确认队列数增加
                        self.ctrl.post_screencap().wait()
                        img2 = self.ctrl.cached_image.copy()
                        raw2 = self._ocr_raw(img2, self.LIST_ROI)
                        after_level = self._read_row_level(raw2, row_y)
                        if not self._level_queue_increased(before_level, after_level):
                            # 滚回顶部后返回失败
                            self._scroll_top(i + 1)
                            return False

                    # 滚回顶部后返回
                    self._scroll_top(i + 1)
                    return True

            if i >= max_scrolls:
                break

            before = img
            self._park_mouse(*self.SCROLLBAR_POS)
            time.sleep(0.15)
            for _ in range(5):
                post_mouse_wheel(self.hwnd, *self.SCROLLBAR_POS, -120)
                time.sleep(0.05)
            time.sleep(0.7)

            self.ctrl.post_screencap().wait()
            after = self.ctrl.cached_image.copy()
            if self._diff_pixels(before, after) < 500:
                break

        # 未找到，滚回顶
        self._scroll_top(max_scrolls + 1)
        return False

    def _read_row_level(self, raw: list[dict], row_y: int) -> Optional[str]:
        """从 OCR 结果中读取指定行（y≈row_y）的建筑等级值（x∈LEVEL 列）。"""
        for item in raw:
            b = item["box"]
            if not b:
                continue
            if abs(b[1] + b[3] // 2 - row_y) > 12:
                continue
            x0 = b[0]
            if self.COL_LEVEL_X[0] <= x0 <= self.COL_LEVEL_X[1]:
                return (item["text"] or "").strip()
        return None

    @staticmethod
    def _level_queue_increased(before: Optional[str], after: Optional[str]) -> bool:
        """比较点击前后的建筑等级值，确认队列数 X 增加。

        格式：``A`` 或 ``A+X``（X=0 时不显示 +X）。
        """
        import re

        def parse(s: Optional[str]) -> tuple[int, int]:
            if not s:
                return (0, 0)
            m = re.match(r'^(\d+)(?:\+(\d+))?', s.strip())
            if not m:
                return (0, 0)
            a = int(m.group(1))
            x = int(m.group(2)) if m.group(2) else 0
            return (a, x)

        _, before_x = parse(before)
        _, after_x = parse(after)
        return after_x > before_x

    def _scroll_top(self, scrolls: int) -> None:
        """滚回顶部。"""
        self._park_mouse(*self.SCROLLBAR_POS)
        for _ in range(scrolls * 3):
            post_mouse_wheel(self.hwnd, *self.SCROLLBAR_POS, 120)
            time.sleep(0.02)
        time.sleep(0.4)

    def build(
        self,
        tab: str,
        building_name: str,
        state_name: str,
    ) -> bool:
        """完整流程：打开 → 选 tab → 选建筑 → 在地区下达建造。

        Returns:
            True 表示成功；False 表示中途失败（未找到建筑或地区）。
        """
        self.open()
        self.switch_tab(tab)
        if not self.select_building(building_name):
            return False
        return self.add_to_state(state_name)

    # ── 内部方法 ─────────────────────────────────────────────────────


    @staticmethod
    def _diff_pixels(a, b) -> int:
        import numpy as np
        diff = cv2.absdiff(a, b)
        gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
        _, mask = cv2.threshold(gray, 15, 255, cv2.THRESH_BINARY)
        return int(mask.sum() / 255)

    def _parse_rows(
        self,
        raw: list[dict],
        rows: dict[str, StateRow],
        order: list[str],
    ) -> None:
        """从 OCR 结果中解析地区行，跨帧合并。

        去重策略：
        1. 名称规范化（去尾标点 .,。，等）
        2. 与已收录名称编辑距离 ≤2 视为同一地区（修正 OCR 尾点/错字）
        3. 自给农列必须含数字（过滤 hover tooltip 垃圾行如「二西出」）
        """
        for item in raw:
            text = (item["text"] or "").strip()
            box = item["box"]
            if not box or not text:
                continue
            x0, y0 = box[0], box[1]

            # 地区名：左列 x∈[35,120]，含汉字，长度≥2
            if not (self.COL_NAME_X[0] <= x0 <= self.COL_NAME_X[1]):
                continue
            if len(text) < 2 or not any("\u4e00" <= c <= "\u9fff" for c in text):
                continue
            # 跳过列标题
            if text in ("地区", "过滤器", "国内和国外", "建造互动"):
                continue

            # 收集同行其他列
            peasants = infra = gdp = revenue = None
            for other in raw:
                ob = other["box"]
                if not ob or abs(ob[1] - y0) > 12:
                    continue
                ot = (other["text"] or "").strip()
                if not ot:
                    continue
                ox = ob[0]
                if 170 <= ox <= 220 and peasants is None:
                    peasants = ot
                elif 230 <= ox <= 265 and infra is None:
                    infra = ot
                elif 265 <= ox <= 310 and gdp is None:
                    gdp = ot
                elif 310 <= ox <= 365 and revenue is None:
                    revenue = ot

            # 行有效性：自给农列必须是数值格式（如 "415K√"、"5.68KX"）
            if not peasants or not self._is_numeric_value(peasants):
                continue

            # 名称规范化：去尾标点
            name = text.rstrip(".。，,·")

            # 模糊去重：编辑距离 ≤2 视为同一地区
            existing_key = self._find_similar(name, rows)
            if existing_key is not None:
                # 跨帧补全缺失字段
                ex = rows[existing_key]
                if ex.peasants is None and peasants:
                    ex.peasants = peasants
                if ex.infra is None and infra:
                    ex.infra = infra
                if ex.gdp_rate is None and gdp:
                    ex.gdp_rate = gdp
                if ex.revenue is None and revenue:
                    ex.revenue = revenue
                continue

            rows[name] = StateRow(
                name=name, peasants=peasants, infra=infra,
                gdp_rate=gdp, revenue=revenue,
            )
            order.append(name)

    @staticmethod
    def _is_numeric_value(text: str) -> bool:
        """判断是否为数值格式的列值（如 "415K√"、"5.68KX"、"+31"、"0.0"、"-0.19K"）。

        排除 hover tooltip 垃圾如 "420n"、"40ony"、"J.Uon"。
        """
        import re
        # 数字开头，可选小数，可选 K/M/B 单位，可选 √/X 标记，可选前缀 +/-
        return bool(re.match(r'^[+-]?[\d.]+[KMB]?[√X]?$', text.strip()))

    @staticmethod
    def _find_similar(name: str, rows: dict[str, StateRow]) -> Optional[str]:
        """在已收录名称中找编辑距离 ≤2 的（长度差 ≤2 时才比较）。"""
        def ed(a: str, b: str) -> int:
            m, n = len(a), len(b)
            dp = list(range(n + 1))
            for i in range(1, m + 1):
                prev = dp[0]; dp[0] = i
                for j in range(1, n + 1):
                    cur = dp[j]
                    dp[j] = min(dp[j] + 1, dp[j - 1] + 1,
                                prev + (0 if a[i-1] == b[j-1] else 1))
                    prev = cur
            return dp[n]

        for k in rows:
            if abs(len(k) - len(name)) > 2:
                continue
            if ed(name, k) <= 2:
                return k
        return None
