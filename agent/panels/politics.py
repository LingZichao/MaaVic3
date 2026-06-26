"""政治面板（F1）读取。

按 F1 打开政治面板 → OCR 读取概览页 → ESC 关闭。
游戏需处于暂停状态，由调用方保证。

用法::

    from agent.panels.politics import PoliticsPanel
    panel = PoliticsPanel(ctrl, tasker, hwnd)
    result = panel.read_overview()
    print(result.government_type)
    print(result.legitimacy)
    print(result.ruler_name)
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Optional

from agent.core.panel_base import PanelBase


@dataclass
class IGClout:
    """利益集团势力信息。"""
    name: str
    clout: Optional[str] = None
    approval: Optional[str] = None


@dataclass
class PoliticsOverviewResult:
    """政治面板概览页读取结果。"""
    tabs: list[str] = field(default_factory=list)
    government_type: Optional[str] = None
    legitimacy_text: Optional[str] = None
    ruler_title: Optional[str] = None
    ruler_name: Optional[str] = None
    loyalists: Optional[str] = None
    radicals: Optional[str] = None
    ig_list: list[IGClout] = field(default_factory=list)
    ocr_text: list[str] = field(default_factory=list)
    ocr_raw: list[dict] = field(default_factory=list)


@dataclass
class GovernmentTabResult:
    """政府标签页读取结果。"""
    government_igs: list[IGClout] = field(default_factory=list)
    opposition_igs: list[IGClout] = field(default_factory=list)
    ocr_text: list[str] = field(default_factory=list)


@dataclass
class LawItem:
    """单条法律。"""
    group: str    # 法律组名（如「治理原则」）
    law: str      # 当前实行的法律名（如「君主制」）


@dataclass
class LawsTabResult:
    """法律标签页读取结果。"""
    laws: list[LawItem] = field(default_factory=list)
    ocr_text: list[str] = field(default_factory=list)


@dataclass
class InstitutionItem:
    """单个机构。"""
    name: str
    level: Optional[str] = None


@dataclass
class InstitutionsTabResult:
    """机构标签页读取结果。"""
    institutions: list[InstitutionItem] = field(default_factory=list)
    ocr_text: list[str] = field(default_factory=list)


class PoliticsPanel(PanelBase):
    """政治面板读取器。

    前提：游戏已暂停。

    政治面板为 ``fullscreen_block_window``（全宽，4 个标签页均分），
    坐标基于 1280×720 截图，由 ``politics_panel*.gui`` 推算并截图校验。
    """

    # Windows 虚拟键码
    VK_F1 = 112

    # 标签页按钮点击位置（截图坐标 1280×720，y=120 为按钮中心）
    TAB_POSITIONS: dict[int, tuple[int, int]] = {
        1: (177, 120),   # 概览
        2: (478, 120),   # 政府
        3: (780, 120),   # 法律
        4: (1083, 120),  # 机构
    }

    # 侧边栏图标按钮点击位置（截图坐标 1280×720）
    # 从 information_panel_bar.gui 推算：
    #   information_panel_bar position {0, 200} (原生) + flowcontainer margin_top 5
    #   = 按钮 y 起始 205 (原生) → 137 (截图)
    #   大按钮 sidebar_button_size {48,50}，中心 x=24(原生)→16(截图)
    #   小按钮 sidebar_button_size_small {42,40}，中心 x=21(原生)→14(截图)
    #   各按钮 y = 137 + position/1.5
    SIDEBAR_POSITIONS: dict[str, tuple[int, int]] = {
        "politics":      (16, 153),   # @politics_position=0
        "budget":        (16, 187),   # @budget_position=50
        "buildings":     (16, 220),   # @buildings_position=100
        "trade":         (16, 253),   # @trade_position=150
        "military":      (16, 287),   # @military_position=200
        "power_bloc":    (16, 320),   # @power_bloc_position=250
        "diplomatic":    (14, 363),   # @diplomatic_position=320
        "technology":    (14, 390),   # @technology_position=360
        "society":       (14, 417),   # @society_position=400
        "population":    (14, 443),   # @population_position=440
        "journal":       (14, 470),   # @journal_position=480
        "companies":     (14, 497),   # @companies_position=520
    }

    # ------------------------------------------------------------------
    # 公开方法
    # ------------------------------------------------------------------

    def open(self, *, method: str = "key") -> None:
        """打开政治面板，再点击「概览」标签确保在概览页。

        先点击屏幕中部关闭可能打开的游戏内菜单（「返回游戏」按钮位置），
        再打开面板。若游戏在地图视图，点击无害。

        Args:
            method: ``"key"`` 用 F1 快捷键，``"sidebar"`` 用侧边栏图标。
        """
        # 关闭可能打开的游戏内菜单（点击「返回游戏」按钮位置）
        self.ctrl.post_click(283, 205).wait()
        time.sleep(1.0)
        if method == "sidebar":
            x, y = self.SIDEBAR_POSITIONS["politics"]
            self.ctrl.post_click(x, y).wait()
        else:
            self.ctrl.post_press_key(self.VK_F1).wait()
        time.sleep(2.0)
        self.switch_to_tab(1)

    def read_overview(self, *, close_after: bool = True, method: str = "key") -> Optional[PoliticsOverviewResult]:
        """读取概览页信息。

        IG 列表在滚动区域内，会自动滚动读取全部内容。
        使用大 ROI + 正则解析，避免固定 ROI 因 UI 缩放/布局变化失效。

        Args:
            close_after: 读取完成后是否自动关闭面板。
            method: ``"key"`` 用 F1，``"sidebar"`` 用侧边栏图标。

        Returns:
            PoliticsOverviewResult 或 None。
        """
        try:
            self.open(method=method)

            # 截图并对整个面板内容做 OCR
            self.ctrl.post_screencap().wait()
            img = self.ctrl.cached_image.copy()
            panel_texts = self._ocr_image(img, (55, 100, 1190, 620))

            # 解析关键字段
            gov_type = self._find_gov_type(panel_texts)
            legitimacy = self._find_legitimacy(panel_texts)
            ruler_title, ruler_name = self._find_ruler(panel_texts)
            loyalists = self._find_nearby_number(panel_texts, "效忠")
            radicals = self._find_nearby_number(panel_texts, "激进")

            # 注：概览页的 IG 列表只显示图标不显示文字，无法用 OCR 读取 IG 名。
            # 如需 IG 名+势力，需切换到政府标签页（Shift+2 / 点击「政府」标签）。
            # 滚动读取适用于法律页等有文字标签的列表。
            ig_texts: list[str] = []
            ig_raw: list[dict] = []

            result = PoliticsOverviewResult(
                tabs=[t for t in panel_texts if t in ("概览", "政府", "法律", "机构")],
                government_type=gov_type,
                legitimacy_text=legitimacy,
                ruler_title=ruler_title,
                ruler_name=ruler_name,
                loyalists=loyalists,
                radicals=radicals,
                ig_list=self._parse_ig_list(ig_texts),
                ocr_text=panel_texts,
                ocr_raw=ig_raw,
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

    def read_government(self, *, close_after: bool = True, method: str = "key") -> Optional[GovernmentTabResult]:
        """读取政府标签页：执政/在野利益集团。

        Args:
            close_after: 读取完成后是否自动关闭面板。
            method: ``"key"`` 用 F1，``"sidebar"`` 用侧边栏图标。
        """
        try:
            self.open(method=method)
            self.switch_to_tab(2)  # 政府标签
            self.ctrl.post_screencap().wait()
            img = self.ctrl.cached_image.copy()
            texts = self._ocr_image(img, (55, 100, 1190, 620))
            gov_igs, opp_igs = self._parse_government_igs(texts)
            result = GovernmentTabResult(
                government_igs=gov_igs,
                opposition_igs=opp_igs,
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

    def read_laws(self, *, close_after: bool = True, method: str = "key") -> Optional[LawsTabResult]:
        """读取法律标签页：所有现行法律（自动滚动）。

        Args:
            close_after: 读取完成后是否自动关闭面板。
            method: ``"key"`` 用 F1，``"sidebar"`` 用侧边栏图标。
        """
        try:
            self.open(method=method)
            self.switch_to_tab(3)  # 法律标签
            time.sleep(1.0)
            # 法律列表在滚动区域内
            texts, raw = self.scroll_reader.read_with_scroll(
                roi=(55, 150, 1190, 550),
                scroll_pos=(640, 400),
                max_scrolls=8,
            )
            laws = self._parse_laws(raw)
            result = LawsTabResult(laws=laws, ocr_text=texts)
            if close_after:
                self.close()
            return result
        except Exception:
            import traceback
            traceback.print_exc()
            if close_after:
                self.close()
            return None

    def read_institutions(self, *, close_after: bool = True, method: str = "key") -> Optional[InstitutionsTabResult]:
        """读取机构标签页：已激活机构类型和等级。

        Args:
            close_after: 读取完成后是否自动关闭面板。
            method: ``"key"`` 用 F1，``"sidebar"`` 用侧边栏图标。
        """
        try:
            self.open(method=method)
            self.switch_to_tab(4)  # 机构标签
            time.sleep(1.0)
            texts, raw = self.scroll_reader.read_with_scroll(
                roi=(55, 150, 1190, 550),
                scroll_pos=(640, 400),
                max_scrolls=3,
            )
            institutions = self._parse_institutions(texts)
            result = InstitutionsTabResult(
                institutions=institutions, ocr_text=texts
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

    # ── 正则解析器 ──────────────────────────────────────────────────
    # `_park_mouse` / `_ocr_image` / `switch_to_tab` / `close` /
    # `scroll_reader` 均继承自 ``PanelBase``。

    # 已知政体名前缀（OCR 可能乱码末尾字符，用前缀匹配）
    _GOV_TYPE_PREFIXES = [
        "立宪君主", "绝对君主", "选举君主", "君主",
        "总统共和", "议会共和", "共和",
        "总统制", "议会制", "独裁制", "神权制", "委员会制",
    ]

    @classmethod
    def _find_gov_type(cls, texts: list[str]) -> Optional[str]:
        """从文本列表中匹配政体名（前缀匹配，容忍末尾乱码）。"""
        for t in texts:
            for gt in cls._GOV_TYPE_PREFIXES:
                if gt in t:
                    return gt
        return None

    @staticmethod
    def _find_legitimacy(texts: list[str]) -> Optional[str]:
        """匹配合法性文本（如「动荡政府36」）。"""
        for t in texts:
            if any(k in t for k in ("政府", "合法", "正统")):
                m = re.search(r"(\d+)", t)
                if m:
                    return t
        return None

    @staticmethod
    def _find_ruler(texts: list[str]) -> tuple[Optional[str], Optional[str]]:
        """匹配统治者标题和名字。

        标题词：国王、女王、皇帝、总统…
        名字：标题之后的第一个「长文本」（含汉字/字母，长度≥3，
              且不含「政治/运动/法律/利益/鼓动」等非名字关键词）。
        """
        titles = {"国王", "女王", "皇帝", "女皇", "总统", "主席", "总理", "首相",
                  "摄政", "大维齐尔", "教皇"}
        non_name = {"政治", "运动", "法律", "利益", "鼓动", "集团", "选",
                    "效忠", "激进", "中立", "不满", "较低", "消极", "正统",
                    "派", "制度", "政府", "概览", "机构", "槽位", "流亡"}
        for i, t in enumerate(texts):
            for title in titles:
                if title in t and len(t) <= 6:
                    for j in range(i + 1, min(i + 10, len(texts))):
                        candidate = texts[j]
                        if len(candidate) >= 3 and re.search(r"[\u4e00-\u9fff a-zA-Z]", candidate):
                            if not any(k in candidate for k in non_name):
                                if not candidate[0].isdigit():  # 跳过以数字开头的（如 30.8K）
                                    return title, candidate
                    return title, None
        return None, None

    @staticmethod
    def _find_nearby_number(texts: list[str], keyword: str, window: int = 5) -> Optional[str]:
        """从包含 keyword 的文本行附近 window 行内提取数字。

        优先匹配带 K/M 后缀的数字（如 7.82K、2.07M），
        跳过含 % 的百分比文本。
        """
        for i, t in enumerate(texts):
            if keyword in t:
                # 先看同行
                m = re.search(r"[\d.]+[KM]", t)
                if m:
                    return m.group()
                # 向后搜索 window 行，优先 K/M 后缀
                for j in range(i + 1, min(i + 1 + window, len(texts))):
                    if "%" in texts[j]:
                        continue
                    m = re.search(r"[\d.]+[KM]", texts[j])
                    if m:
                        return m.group()
                # 兜底：无 K/M 后缀的纯数字（跳过百分比）
                for j in range(i + 1, min(i + 1 + window, len(texts))):
                    if "%" in texts[j]:
                        continue
                    m = re.search(r"[\d.]+", texts[j])
                    if m and len(m.group()) >= 2:  # 至少 2 位，避免匹配到噪声
                        return m.group()
        return None

    @staticmethod
    def _parse_ig_list(texts: list[str]) -> list[IGClout]:
        """解析利益集团列表。

        OCR 结果中 IG 名和势力百分比可能在不同行，按顺序配对。
        """
        ig_names = {
            "地主", "实业家", "知识分子", "军队", "小市民",
            "乡村民众", "天主教会", "教会", "工会",
        }
        result: list[IGClout] = []
        current_ig: Optional[IGClout] = None

        for t in texts:
            for name in ig_names:
                if name in t:
                    if current_ig:
                        result.append(current_ig)
                    current_ig = IGClout(name=name)
                    break
            else:
                m = re.search(r"(\d+\.?\d*)\s*%", t)
                if m and current_ig:
                    current_ig.clout = m.group(1) + "%"
                m2 = re.search(r"不满\((-?\d+)\)", t)
                if m2 and current_ig:
                    current_ig.approval = m2.group(1)

        if current_ig:
            result.append(current_ig)

        return result

    # ── 政府标签页解析 ──────────────────────────────────────────────

    _IG_NAMES_FULL = {
        "地主", "实业家", "知识分子", "军队", "小市民",
        "乡村民众", "天主教会", "教会", "工会", "抵抗派",
    }

    @classmethod
    def _parse_government_igs(
        cls, texts: list[str]
    ) -> tuple[list[IGClout], list[IGClout]]:
        """从政府标签页 OCR 文本解析执政/在野 IG。

        通过「政府」「在野」关键词区分两个区域，在每个区域内
        匹配 IG 名 + clout% + approval。
        """
        gov_igs: list[IGClout] = []
        opp_igs: list[IGClout] = []
        current_section = None
        current_ig: Optional[IGClout] = None

        def flush():
            nonlocal current_ig
            if current_ig:
                if current_section == "政府":
                    gov_igs.append(current_ig)
                elif current_section == "在野":
                    opp_igs.append(current_ig)
                current_ig = None

        # 跳过前 4 条标签页文本（概览/政府/法律/机构）
        tab_labels = {"概览", "政府", "法律", "机构"}
        skipped_tabs = 0
        for t in texts:
            # 跳过开头的标签页文本
            if skipped_tabs < 4 and t.strip() in tab_labels:
                skipped_tabs += 1
                continue
            # 检测区域切换
            if t.strip() == "政府" and current_section is None:
                current_section = "政府"
                continue
            if "在野" in t:
                flush()
                current_section = "在野"
                continue
            if "改革政府" in t:
                flush()
                break

            # 匹配 IG 名
            for name in cls._IG_NAMES_FULL:
                if name in t and len(t) <= 6:
                    flush()
                    current_ig = IGClout(name=name)
                    break
            else:
                if current_ig:
                    # clout 百分比
                    m = re.search(r"(\d+\.?\d*)\s*%", t)
                    if m and not current_ig.clout:
                        current_ig.clout = m.group(1) + "%"
                    # 好感度：不满(-N) 或 中立(N)
                    m2 = re.search(r"(-?\d+)", t)
                    if m2 and any(k in t for k in ("中立", "不满", "效忠", "敌视")):
                        if not current_ig.approval:
                            current_ig.approval = m2.group(1)

        flush()
        return gov_igs, opp_igs

    # ── 法律标签页解析 ──────────────────────────────────────────────

    # 3 个法律分类标题
    _LAW_SECTION_HEADERS = {"权力结构", "经济", "人权", "其他"}

    # 24 个法律组名（从 common/law_groups + 本地化文件提取）
    _LAW_GROUP_NAMES = {
        # 权力结构
        "治理原则", "权力分配", "公民权", "教会与国家",
        "官僚体制", "军队类型", "海军模式", "国内安全",
        # 经济
        "经济体制", "贸易政策", "赋税", "土地改革",
        "殖民机构", "警察机构", "教育体制", "卫生系统",
        # 人权
        "言论自由", "劳动者权益", "儿童权利", "女性权利",
        "社会福利", "移民制度", "奴隶制", "劳工组织",
    }

    @classmethod
    def _match_law_group(cls, text: str) -> Optional[str]:
        """模糊匹配法律组名，容忍 OCR 单字错误。

        规则：长度差 ≤1，字符重合度 ≥ 75%。
        """
        text = text.strip()
        if text in cls._LAW_GROUP_NAMES:
            return text
        for name in cls._LAW_GROUP_NAMES:
            if abs(len(text) - len(name)) > 1:
                continue
            matches = sum(1 for a, b in zip(text, name) if a == b)
            # 允许 1 字误差：匹配数 ≥ 长度-1
            if matches >= max(len(name), len(text)) - 1:
                return name
        return None

    @classmethod
    def _parse_laws(cls, raw: list[dict]) -> list[LawItem]:
        """从法律标签页 OCR 原始数据解析法律列表。

        利用 box 坐标：法律组名和法律名在同一 item 内，
        x 相近、y 相差 20-40px。按 (scroll, y, x) 排序后配对。
        组名用模糊匹配容忍 OCR 单字错误。
        """
        sorted_raw = sorted(raw, key=lambda item: (
            item.get("_scroll", 0),
            item["box"][1] if item.get("box") else 0,
            item["box"][0] if item.get("box") else 0,
        ))

        result: list[LawItem] = []
        used = set()  # 已配对的文本索引
        for i, item in enumerate(sorted_raw):
            text = (item.get("text") or "").strip()
            box = item.get("box")
            if i in used or not box:
                continue
            group_name = cls._match_law_group(text)
            if not group_name:
                continue
            gx, gy = box[0], box[1]
            # 找 y 在 gy+5 到 gy+80 之间、x 相近（差 < 200）的文本作为法律名
            best = None
            for j, cand in enumerate(sorted_raw):
                if j <= i or j in used:
                    continue
                cbox = cand.get("box")
                if not cbox:
                    continue
                ctext = (cand.get("text") or "").strip()
                if len(ctext) < 2 or cls._match_law_group(ctext):
                    continue
                if ctext in cls._LAW_SECTION_HEADERS or ctext[0].isdigit():
                    continue
                # 同一 scroll 轮次或相邻轮次（处理边界跨帧）
                scroll_diff = abs(cand.get("_scroll", 0) - item.get("_scroll", 0))
                if scroll_diff > 1:
                    continue
                dy = cbox[1] - gy
                dx = abs(cbox[0] - gx)
                # 同轮次：y 差 5-80px；相邻轮次：只在边界跨帧时配对
                if scroll_diff == 0:
                    if not (5 <= dy <= 80 and dx < 200):
                        continue
                else:
                    if not (dy < 0 and abs(dy) < 200 and dx < 200):
                        continue
                best = j
                break
            if best is not None:
                law_text = (sorted_raw[best].get("text") or "").strip()
                result.append(LawItem(group=group_name, law=law_text))
                used.add(i)
                used.add(best)
            else:
                # 找不到配对，只记录组名
                result.append(LawItem(group=group_name, law=""))
                used.add(i)

        return result

    # ── 机构标签页解析 ──────────────────────────────────────────────

    @staticmethod
    def _parse_institutions(texts: list[str]) -> list[InstitutionItem]:
        """从机构标签页 OCR 文本解析机构列表。

        机构名后面通常跟着等级数字。
        """
        # 机构名关键词（部分，可扩展）
        inst_keywords = {
            "学校", "警察", "卫生", "福利", "殖民",
            "军队", "银行", "贸易", "工业", "农业",
        }
        result: list[InstitutionItem] = []
        current_inst: Optional[InstitutionItem] = None

        for i, t in enumerate(texts):
            t = t.strip()
            # 匹配机构名
            for kw in inst_keywords:
                if kw in t and len(t) <= 10:
                    if current_inst:
                        result.append(current_inst)
                    current_inst = InstitutionItem(name=t)
                    break
            else:
                if current_inst:
                    # 等级数字
                    m = re.search(r"(\d+)", t)
                    if m and not current_inst.level:
                        current_inst.level = m.group(1)

        if current_inst:
            result.append(current_inst)

        return result
