"""地区面板（states_panel）读取。

从预算面板地区 tab 左键点击地区名后，游戏切换到地区面板
（``states_panel`` = ``default_block_window_two_lines``）。该面板有 5 个标签页：

    概览 / 建筑 / 人口 / 本地价格 / 信息

本模块聚焦**建筑**标签页：切到建筑 tab → 切换到列表视图
（右上角 grid/list 切换按钮）→ 向下滚动读取本地区所有建筑数据
（名称 / 分类 / 规模等级 / 收益）。

用法::

    from agent.panels.state_panel import StatePanel
    panel = StatePanel(ctrl, tasker, hwnd)
    # 需先在预算面板地区 tab 找到地区名坐标 (x, y)
    result = panel.read_buildings_from_state(x, y)
    for b in result.buildings:
        print(b.category, b.name, b.size, b.earnings)

坐标体系：截图 1280×720（MaaFramework 默认长边缩放）。
所有位置经 ``tools/diag_state_panel.py`` 截图校验。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from agent.core.panel_base import PanelBase
from agent.core.scroll import post_mouse_wheel

try:
    from agent.data.building_names import CANONICAL_NAMES
except ImportError:  # 生成脚本未运行时降级
    CANONICAL_NAMES = []


@dataclass
class BuildingItem:
    """单个建筑行项。"""
    name: str
    category: Optional[str] = None  # 城镇建筑/资源/农业/开发
    size: Optional[str] = None      # 规模/等级，如 "0/3"（资源/农业封顶）或 "15"（城镇等级）
    earnings: Optional[str] = None  # 收益/生产率（若显示）


@dataclass
class StateBuildingsResult:
    """地区建筑标签页读取结果。"""
    state_name: Optional[str] = None
    buildings: list[BuildingItem] = field(default_factory=list)
    # fixed_bottom 劳动力汇总
    jobseekers: Optional[str] = None
    peasants: Optional[str] = None
    unemployed: Optional[str] = None
    has_qualifications: Optional[bool] = None
    ocr_text: list[str] = field(default_factory=list)


class StatePanel(PanelBase):
    """地区面板读取器。

    前提：游戏已暂停；调用 ``read_buildings_from_state`` 时
    预算面板地区 tab 已打开（用于左键点地区名进入地区面板）。

    坐标经 ``tools/diag_state_panel.py`` 校验。继承 ``PanelBase``：
    ``__init__`` / ``switch_to_tab`` / ``close`` / ``_park_mouse`` /
    ``_ocr_raw`` 由基类提供。
    """

    # 5 个 tab 按钮点击位置（截图坐标 1280×720）
    # 经 diag_state_panel.py 校验：tab 文字 y≈131，点击中心 y≈139
    #   概览76 / 建筑150 / 人口222 / 本地价格295 / 信息366
    # 注意：states_panel 的 fixed_top 只有 tab_buttons（无 budget 的 top_illu），
    # 故 tab 比 budget 面板更靠上（y139 vs y210）。
    TAB_POSITIONS: dict[int, tuple[int, int]] = {
        1: (76, 139),   # 概览 OVERVIEW
        2: (150, 139),  # 建筑 BUILDINGS
        3: (222, 139),  # 人口 POPULATION
        4: (295, 139),  # 本地价格 LOCAL_PRICES
        5: (366, 139),  # 信息 INFORMATION
    }

    # grid/list 视图切换按钮（"城镇建筑"header 右侧，parentanchor=right|vcenter）
    LIST_TOGGLE_POS = (389, 167)

    # 面板内容区 ROI（截图坐标）
    PANEL_X = 40
    PANEL_W = 360
    # 滚动区：tab 下方（y≈155）到 fixed_bottom（劳动力汇总 y≈650）之上
    SCROLLAREA_Y = 152
    SCROLLAREA_H = 492
    # default_block_window 的 scrollbar_vertical 在 scrollarea 右侧，
    # 与 budget 面板同一通用位置（block_windows.gui 共享模板）
    SCROLLBAR_POS = (403, 400)
    # fixed_bottom 劳动力汇总区（不随滚动移动）
    FIXED_BOTTOM_ROI = (40, 648, 373, 40)

    # 建筑分类 section header（列表视图中居中显示 x≈195-210）
    SECTION_HEADERS = ("城镇建筑", "资源", "农业", "开发")
    # fixed_bottom 关键词（需从滚动内容中排除）
    _FIXED_BOTTOM_KEYWORDS = ("求职者", "自给农", "资质", "失业", "自给农场")

    # ------------------------------------------------------------------
    # 公开方法
    # ------------------------------------------------------------------

    def open_from_state_name(self, x: int, y: int) -> None:
        """从预算面板地区 tab 左键点击地区名 (x, y) 进入地区面板。

        Args:
            x, y: 地区名在截图中的坐标（1280×720）。
        """
        self.ctrl.post_click(x, y).wait()
        time.sleep(2.5)

    def toggle_list_view(self) -> None:
        """点击右上角 grid/list 切换按钮。"""
        x, y = self.LIST_TOGGLE_POS
        self.ctrl.post_click(x, y).wait()
        time.sleep(1.0)
        self._park_mouse(*self.SCROLLBAR_POS)

    def ensure_list_view(self) -> None:
        """确保建筑 tab 处于列表视图（若当前为网格视图则切换）。"""
        if self._is_grid_view():
            self.toggle_list_view()

    def read_buildings_from_state(
        self,
        x: int,
        y: int,
        *,
        close_after: bool = True,
        max_scrolls: int = 8,
        debug_dir: Optional[Path] = None,
    ) -> Optional[StateBuildingsResult]:
        """完整流程：进入地区面板 → 建筑 tab → 列表视图 → 滚动读取所有建筑。

        Args:
            x, y: 预算面板地区 tab 中地区名的截图坐标。
            close_after: 读取完成后是否关闭面板。
            max_scrolls: 最大滚动次数。
            debug_dir: 若提供，每帧 OCR 截图保存到此目录（不删除）。
        """
        try:
            self.open_from_state_name(x, y)
            return self.read_buildings(
                close_after=close_after, max_scrolls=max_scrolls,
                debug_dir=debug_dir,
            )
        except Exception:
            import traceback
            traceback.print_exc()
            if close_after:
                self.close()
            return None

    def read_buildings(
        self, *, close_after: bool = True, max_scrolls: int = 8,
        debug_dir: Optional[Path] = None,
    ) -> Optional[StateBuildingsResult]:
        """读取建筑 tab（假定地区面板已打开）。

        切到建筑 tab → 确保列表视图 → 滚动逐帧 OCR + 配对解析。

        为什么不用 ``ScrollReader.read_with_scroll``：其去重键为
        ``(text, x//50)``，会把列表中大量重复的 ``0/5`` 等规模值误去重。
        这里改为逐帧把名称与同行数值配对，再按建筑名跨帧去重。

        Args:
            debug_dir: 若提供，每帧 OCR 截图保存到此目录（不删除）。
        """
        try:
            self.switch_to_tab(2)
            self.ensure_list_view()
            # 多次 park + 等待，清掉进入时 hover 第一个建筑产生的 tooltip
            self._park_mouse(*self.SCROLLBAR_POS)
            time.sleep(0.4)
            self._park_mouse(*self.SCROLLBAR_POS)
            time.sleep(0.6)

            result = StateBuildingsResult()
            buildings: dict[str, BuildingItem] = {}
            order: list[str] = []
            section = {"cur": None}  # 跨帧延续的当前分类

            roi = (self.PANEL_X, self.SCROLLAREA_Y, self.PANEL_W, self.SCROLLAREA_H)
            all_texts: list[str] = []

            for i in range(max_scrolls + 1):
                # 钉鼠标到滚动条，避免 hover 出建筑 tooltip 污染 OCR
                self._park_mouse(*self.SCROLLBAR_POS)
                self.ctrl.post_screencap().wait()
                img = self.ctrl.cached_image.copy()
                if debug_dir is not None:
                    self._save_debug_frame(debug_dir, img, roi, i)
                raw = self._ocr_raw(img, roi)
                all_texts.extend(item["text"] for item in raw)
                self._parse_frame(raw, buildings, order, section)

                if i >= max_scrolls:
                    break

                before = img
                # park 到滚动条（面板右边缘，hover 不会弹建筑 tooltip）后滚动，
                # 与 budget 面板同一 proven 路径
                self._park_mouse(*self.SCROLLBAR_POS)
                time.sleep(0.2)
                for _ in range(3):
                    post_mouse_wheel(self.hwnd, *self.SCROLLBAR_POS, -120)
                    time.sleep(0.05)
                time.sleep(0.8)

                self.ctrl.post_screencap().wait()
                after = self.ctrl.cached_image.copy()
                if self._diff_pixels(before, after) < 500:
                    break

            # 读取 fixed_bottom 劳动力汇总（不随滚动）
            self._park_mouse(*self.SCROLLBAR_POS)
            self.ctrl.post_screencap().wait()
            img = self.ctrl.cached_image.copy()
            bottom_raw = self._ocr_raw(img, self.FIXED_BOTTOM_ROI)
            self._parse_fixed_bottom(bottom_raw, result)

            # 滚回顶部
            self._scroll_to_top((max_scrolls + 1) * 3)

            result.buildings = [buildings[n] for n in order]
            result.ocr_text = all_texts
            if close_after:
                self.close()
            return result
        except Exception:
            import traceback
            traceback.print_exc()
            if close_after:
                self.close()
            return None

    # ------------------------------------------------------------------
    # 内部方法
    # ------------------------------------------------------------------

    def _scroll_to_top(self, notches: int) -> None:
        self._park_mouse(*self.SCROLLBAR_POS)
        time.sleep(0.2)
        for _ in range(notches):
            post_mouse_wheel(self.hwnd, *self.SCROLLBAR_POS, 120)
            time.sleep(0.02)
        time.sleep(0.4)

    @staticmethod
    def _diff_pixels(a: np.ndarray, b: np.ndarray) -> int:
        diff = cv2.absdiff(a, b)
        gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
        _, mask = cv2.threshold(gray, 15, 255, cv2.THRESH_BINARY)
        return int(mask.sum() / 255)

    @staticmethod
    def _imwrite(path: Path, img) -> None:
        """支持中文路径的 imwrite（cv2.imwrite 不支持非 ASCII 路径）。"""
        ok, buf = cv2.imencode(path.suffix, img)
        if ok:
            buf.tofile(str(path))

    def _save_debug_frame(self, debug_dir: Path, img, roi, frame_idx: int) -> None:
        """保存单帧调试图（画出 ROI 红框），不删除。"""
        debug_dir.mkdir(parents=True, exist_ok=True)
        vis = img.copy()
        x, y, w, h = roi
        cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 0, 255), 1)
        self._imwrite(debug_dir / f"buildings_frame{frame_idx}.png", vis)

    def _is_grid_view(self) -> bool:
        """判断建筑 tab 当前是否为网格视图。

        网格视图为 4 列布局，建筑名出现在多个 x 列（如第二列 x≈159）；
        列表视图为单列，名称在 x≈70、数值在 x≈215、分类标题在 x≈207。
        故检测滚动区内是否有文本落在 x∈[150,185]（网格第二列），有则为网格。
        """
        self._park_mouse(*self.SCROLLBAR_POS)
        self.ctrl.post_screencap().wait()
        img = self.ctrl.cached_image.copy()
        raw = self._ocr_raw(
            img,
            (self.PANEL_X, self.SCROLLAREA_Y, self.PANEL_W, self.SCROLLAREA_H),
        )
        for item in raw:
            b = item["box"]
            if b and 150 <= b[0] <= 185 and len(item["text"]) >= 2:
                return True
        return False

    # ── 解析器 ──────────────────────────────────────────────────────

    def _parse_frame(
        self,
        raw: list[dict],
        buildings: dict[str, BuildingItem],
        order: list[str],
        section: dict,
    ) -> None:
        """解析单帧 OCR：识别分类标题、建筑名，并配对同行数值。

        逐帧按 y 顺序处理；遇分类标题更新 ``section['cur']``，
        遇建筑名按当前分类登记，并在同 y（±12）右侧找规模/收益。
        建筑名作为去重键，重复出现只保留首次（补全缺失字段）。
        """
        items = sorted(
            raw, key=lambda it: (it["box"][1] if it["box"] else 0,
                                 it["box"][0] if it["box"] else 0)
        )

        for idx, item in enumerate(items):
            text = (item["text"] or "").strip()
            box = item["box"]
            if not box or not text:
                continue
            x0, y0 = box[0], box[1]

            # 排除 fixed_bottom 残影（y 已被 ROI 限制，但双保险）
            if any(kw in text for kw in self._FIXED_BOTTOM_KEYWORDS):
                continue

            # 分类标题（居中 x∈[185,235]）
            matched_header = None
            for h in self.SECTION_HEADERS:
                if h in text and 185 <= x0 <= 240:
                    matched_header = h
                    break
            if matched_header:
                section["cur"] = matched_header
                continue

            # 建筑名（左列 x∈[40,150]，长度≥2，非纯数字/符号）
            if 40 <= x0 <= 150 and len(text) >= 2 and self._looks_like_name(text):
                size, earnings = self._find_row_values(items, idx, y0)
                # 用游戏权威建筑名表规范化 OCR 错字（自给衣场→自给农场等）
                name = self._normalize_building_name(text)
                if name in buildings:
                    # 跨帧补全：之前帧名字配到了但数值缺失，本帧补上
                    existing = buildings[name]
                    if existing.size is None and size is not None:
                        existing.size = size
                    if existing.earnings is None and earnings is not None:
                        existing.earnings = earnings
                    if existing.category is None and section["cur"] is not None:
                        existing.category = section["cur"]
                    continue
                item_obj = BuildingItem(
                    name=name,
                    category=section["cur"],
                    size=size,
                    earnings=earnings,
                )
                buildings[name] = item_obj
                order.append(name)

    @staticmethod
    def _looks_like_name(text: str) -> bool:
        """判断是否像建筑名（含汉字，非纯数值/比率）。"""
        if any("\u4e00" <= c <= "\u9fff" for c in text):
            # 排除"规模：0建筑等级"等 tooltip 残影
            if "规模" in text or "建筑等级" in text or "锁定" in text:
                return False
            if text.endswith("的") or "的城镇" in text or "的伐木" in text:
                return False
            return True
        return False

    @staticmethod
    def _normalize_building_name(text: str) -> str:
        """用游戏权威建筑名表规范化 OCR 结果，修正单字错识。

        策略：
        1. 完全命中权威名 → 原样返回。
        2. 否则在等长权威名中找编辑距离最小者（≤2 且 ≤名长的 1/3）。
        3. 找不到 → 返回原 OCR 文本。

        修正示例：自给衣场→自给农场、加啡种植园→咖啡种植园、留汉网→电网。
        """
        if not CANONICAL_NAMES:
            return text
        if text in CANONICAL_NAMES:
            return text

        def edit_distance(a: str, b: str) -> int:
            m, n = len(a), len(b)
            dp = list(range(n + 1))
            for i in range(1, m + 1):
                prev = dp[0]
                dp[0] = i
                for j in range(1, n + 1):
                    cur = dp[j]
                    cost = 0 if a[i - 1] == b[j - 1] else 1
                    dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
                    prev = cur
            return dp[n]

        best, best_d = None, 99
        for cand in CANONICAL_NAMES:
            # 长度差太大直接跳过（编辑距离至少等于长度差）
            if abs(len(cand) - len(text)) > 2:
                continue
            d = edit_distance(text, cand)
            if d < best_d:
                best_d, best = d, cand
        # 阈值：错 ≤2 字，且不超过名长 1/3（短名更严格）
        if best is not None and best_d <= 2 and best_d <= max(1, len(text) // 3):
            return best
        return text

    @staticmethod
    def _find_row_values(
        items: list[dict], name_idx: int, name_y: int
    ) -> tuple[Optional[str], Optional[str]]:
        """在同一行（y±12）右侧找规模值和收益值。

        规模/等级 x∈[195,250]（如 "0/3"、"15"）；
        收益/生产率 x∈[250,345]（如 "8.4"、"-8.23"）。
        """
        size = None
        earnings = None
        for j, cand in enumerate(items):
            if j == name_idx:
                continue
            cbox = cand["box"]
            if not cbox:
                continue
            if abs(cbox[1] - name_y) > 12:
                continue
            ctext = (cand["text"] or "").strip()
            if not ctext or not any(ch.isdigit() for ch in ctext):
                continue
            cx = cbox[0]
            if 195 <= cx <= 250 and size is None:
                size = ctext
            elif 250 < cx <= 345 and earnings is None:
                earnings = ctext
        return size, earnings

    def _parse_fixed_bottom(
        self, raw: list[dict], result: StateBuildingsResult
    ) -> None:
        """解析 fixed_bottom 劳动力汇总：求职者/自给农/失业/资质。"""
        import re
        for item in raw:
            text = (item["text"] or "").strip()
            if "求职者" in text:
                m = re.search(r"([\d.]+[KMB]?)", text)
                if m:
                    result.jobseekers = m.group(1)
            elif "自给农" in text:
                m = re.search(r"([\d.]+[KMB]?)", text)
                if m:
                    result.peasants = m.group(1)
            elif "失业" in text:
                m = re.search(r"([\d.]+[KMB]?)", text)
                if m:
                    result.unemployed = m.group(1)
            elif "资质" in text:
                if "√" in text or "✓" in text:
                    result.has_qualifications = True
                elif "×" in text or "✗" in text or "x" in text.lower():
                    result.has_qualifications = False
