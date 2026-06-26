"""地区 tooltip 读取。

在预算面板地区标签页，中键点击地区名弹出 tooltip，
显示地区基本状态：类型/整合/城镇化/市场接入/GDP/赋税/
人口/生活水平/劳动力/特质。

用法::

    from agent.panels.state import StateTooltipReader
    reader = StateTooltipReader(ctrl, tasker, hwnd)
    info = reader.capture_at(54, 270)
    print(info.name, info.urbanization, info.gdp)

需要在预算面板地区 tab 已打开的情况下调用 ``capture_at``。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from maa.controller import Win32Controller
from maa.tasker import Tasker

from agent.panels.tooltip import TooltipCapture


@dataclass
class StateInfo:
    """地区 tooltip 结构化信息。"""
    name: Optional[str] = None
    type: Optional[str] = None  # "地区" 或 "分属地区"
    incorporation: Optional[str] = None  # "已整合"/"未整合"/"整合中"
    owner: Optional[str] = None
    urbanization: Optional[str] = None
    market_access: Optional[str] = None  # 市场名（如 "法兰西市场"）
    infrastructure: Optional[str] = None  # 基础设施修正
    gdp: Optional[str] = None
    gdp_percentage: Optional[str] = None
    tax_revenue: Optional[str] = None
    not_connected_to_world_market: bool = False
    world_market_access: Optional[str] = None
    trade_capacity_usage: Optional[str] = None
    trade_capacity_total: Optional[str] = None
    population: Optional[str] = None
    sol_label: Optional[str] = None  # "贫困"/"中等"/...
    sol_value: Optional[str] = None
    jobseekers: Optional[str] = None
    peasants: Optional[str] = None
    unemployed: Optional[str] = None
    has_qualifications: Optional[bool] = None  # True=✓, False=✗
    traits: list[str] = field(default_factory=list)
    ocr_text: list[str] = field(default_factory=list)
    ocr_raw: list[dict] = field(default_factory=list)


class StateTooltipReader:
    """中键点击地区名，捕获并解析 tooltip。

    前提：预算面板地区 tab 已打开，游戏已暂停。
    """

    def __init__(self, ctrl: Win32Controller, tasker: Tasker, hwnd: int = 0):
        self.ctrl = ctrl
        self.tasker = tasker
        self.hwnd = hwnd
        self._capturer = TooltipCapture(ctrl, tasker, hwnd=hwnd)

    def capture_at(
        self,
        x: int,
        y: int,
        *,
        wait: float = 5.0,
        out_dir: Optional[Path] = None,
        name: str = "",
    ) -> Optional[StateInfo]:
        """中键点击 (x, y) 捕获地区 tooltip 并解析。

        Args:
            x, y: 地区名在截图中的坐标（1280×720）。
            wait: 等待 tooltip 出现的时间（秒），地区 tooltip 较慢需 5 秒。
            out_dir: 调试输出目录。
            name: 调试用名称。

        Returns:
            StateInfo 或 None。
        """
        result = self._capturer.capture_at(
            x, y,
            wait=wait,
            out_dir=out_dir,
            name=name or "state",
            normalize_money=True,
            park_after_click=True,  # 地区 tooltip 需要维持 hover
            # before 截图前把鼠标停在预算面板标题区（静态、不可 hover），
            # 避免默认停靠点 (640,360) 的地图 hover 高亮干扰差异检测
            before_park_pos=(192, 110),
            # 地区 tab 专用约束：tooltip 只在表头下方（y>240）+ 侧边栏右侧（x>100）
            # + 屏幕左半（x<600），过滤侧边菜单/暂停标识/地图等噪声
            constrain_state_tooltip=True,
            # 两锚点法定位 ROI：footer "锁定" + header 地区名，比 diff 更精确；
            # 失败时自动回退 diff
            roi_mode="anchor",
        )
        if result is None:
            return None
        info = self._parse_tooltip(result.ocr_text, result.ocr_raw)
        info.ocr_text = result.ocr_text
        info.ocr_raw = result.ocr_raw
        return info

    # ------------------------------------------------------------------
    # 解析器
    # ------------------------------------------------------------------

    # tooltip 主体列几何（截图 1280×720 坐标）
    # - 左列起点 x ≈ 197，右列起点 x ≈ 365
    # - 列分界线 x = 340（两列中间）
    # - tooltip 主体 x 范围 [180, 520]，超出此范围的是地图噪声或预算面板
    _TT_X_MIN = 195   # 财政(x≈188)在预算面板标题区，实际 tooltip 左列从 x≈197 开始
    _TT_X_MAX = 520
    _COL_SPLIT = 340  # x < 此值 = 左列，x >= 此值 = 右列

    @classmethod
    def _parse_tooltip(
        cls, texts: list[str], raw: list[dict]
    ) -> StateInfo:
        """从 OCR 文本解析地区 tooltip。

        结构（custom_tooltip.gui → FancyTooltip_State，两列布局）：
          header: 地区名(左) | 类型标签(右)
          row1:   整合状态+所有者(左) | 城镇化(右)
          row2:   市场名(左) | GDP+赋税(右，两行)
          row3:   国际市场接入度/贸易容量(左，两行) | 海军出口(右)
                  或 "未在国际市场进行贸易"（单行）
          row4:   人口+平均生活水平(左) | 求职者/自给农/失业/资质(右)
          traits: 特质名网格（3列，在"特质："之后）
          end:    "右键点击打开快捷菜单"

        过滤策略：只取 x ∈ [_TT_X_MIN, _TT_X_MAX] 的 box（tooltip 主体），
        截止到 "右键点击打开快捷菜单"，消除地图噪声和预算面板行项干扰。
        """
        info = StateInfo()
        if not raw:
            return info

        # ── 步骤 1：过滤出 tooltip 主体 items，截止到结束标记 ──
        tt_items: list[dict] = []
        for item in raw:
            box = item.get("box")
            t = (item.get("text") or "").strip()
            if "右键" in t and "点击" in t:
                break
            if box and cls._TT_X_MIN <= box[0] <= cls._TT_X_MAX and t:
                tt_items.append(item)

        if not tt_items:
            # 兜底：如果几何过滤失败，退回原始全局搜索
            tt_items = [it for it in raw if (it.get("text") or "").strip()]

        # 便于关键字搜索的文本列表
        tt_texts = [it["text"] for it in tt_items]
        full = "\n".join(tt_texts)

        # ── 步骤 2：提取类型 + 地区名 ──
        # 锚点：整合状态行（"已整合进.../未整合进..."）总是存在，且紧跟在
        # header 行下方。header 行 = 整合行上方最近的一行，其左列文本即地区名。
        # 类型标签在 header 行右列："X的分属地区" 或 "地区"。

        # 找整合行 y（作为锚点）
        incorp_y: Optional[int] = None
        for it in tt_items:
            t = it.get("text") or ""
            if ("整合进" in t or "整合中" in t) and it.get("box"):
                incorp_y = it["box"][1]
                break

        # 类型判定（全局文本）
        if "分属地区" in full or "分用地区" in full:
            info.type = "分属地区"
        elif incorp_y is not None:
            info.type = "地区"

        # 地区名 = header 行（整合行上方 15~45px）的左列（x < _COL_SPLIT）item
        if incorp_y is not None:
            header_row = [
                it for it in tt_items if it.get("box")
                and incorp_y - 45 <= it["box"][1] < incorp_y - 8
                and it["box"][0] < cls._COL_SPLIT
            ]
            if header_row:
                header_row.sort(key=lambda x: x["box"][0])
                info.name = header_row[0]["text"].strip()
        # 兜底：从 "X的分属地区" 提取（OCR 完整时）
        if not info.name:
            for t in tt_texts:
                m = re.match(r"(.+?)的(?:分属地区|分用地区)", t)
                if m and len(m.group(1)) >= 2:
                    info.name = m.group(1).strip()
                    break

        # ── 步骤 3：关键字搜索（只在过滤后的 tt_texts 中运行）──

        # 整合状态 + 所有者
        for t in tt_texts:
            for kw, state in (("已整合", "已整合"), ("未整合", "未整合"), ("整合中", "整合中")):
                if kw in t:
                    info.incorporation = state
                    m = re.search(r"进(.+)", t)
                    if m:
                        info.owner = m.group(1).strip()
                    break
            if info.incorporation:
                break

        # 城镇化：OCR 的 normalize_money 会把 "：23.2%" → "：£232%"（小数点被吞）
        # 解析时：去掉 £，若整数值 > 100 则认为缺了小数点，÷10 恢复
        for t in tt_texts:
            if "城镇化" in t:
                clean = t.replace("£", "")
                m = re.search(r"(\d+(?:\.\d+)?)\s*%?", clean)
                if m:
                    val = float(m.group(1))
                    if val > 100 and "." not in m.group(1):
                        val /= 10
                    info.urbanization = f"{val:g}%"
                break

        # GDP + 百分比
        # OCR 可能把 "GDP:918K（总量的4.3%）" 拆成两个 box（数值大、行长时），
        # 故不依赖左括号定位数值，GDP 值与百分比分别提取。
        for t in tt_texts:
            if "GDP" in t:
                m = re.search(r"GDP[:：]?\s*([\d.]+[KMB]?)", t)
                if m:
                    info.gdp = m.group(1)
                m = re.search(r"总量的?\s*(\d+(?:\.\d+)?%)", t)
                if m:
                    info.gdp_percentage = m.group(1)
                break
        # 百分比可能落在独立 box（与 "GDP:xxx" 分离）
        if info.gdp and not info.gdp_percentage:
            for t in tt_texts:
                m = re.search(r"总量的?\s*(\d+(?:\.\d+)?%)", t)
                if m:
                    info.gdp_percentage = m.group(1)
                    break

        # 赋税（OCR 可能把 "赋税" 读成 "税"；normalize_money 把 +N → +£N）
        for t in tt_texts:
            if ("赋税" in t or re.match(r"^税[：:]", t.strip())) and re.search(r"\d", t):
                m = re.search(r"([+-]?)£?([\d.]+[KMB]?)", t)
                if m:
                    info.tax_revenue = (m.group(1) + m.group(2)).lstrip("+")
                break

        # 市场名 + 基础设施（左列，"市场" 且非国际/未在）
        for t in tt_texts:
            if "市场" in t and "国际" not in t and "未在" not in t and "贸易" not in t:
                info.market_access = t.strip()
                break
        for t in tt_texts:
            if "基础设施" in t:
                m = re.search(r"([+-]?\d+(?:\.\d+)?)", t)
                if m:
                    info.infrastructure = m.group(1)
                break

        # 国际市场
        if "未在国际市场" in full or "无贸易中心" in full:
            info.not_connected_to_world_market = True
        for t in tt_texts:
            if "国际市场接入度" in t:
                clean = t.replace("£", "")
                m = re.search(r"(\d+(?:\.\d+)?%)", clean)
                if m:
                    info.world_market_access = m.group(1)
                break
        for t in tt_texts:
            if "贸易容量" in t:
                m = re.search(r"使用(\d+)中的(\d+)", t)
                if m:
                    info.trade_capacity_total = m.group(1)
                    info.trade_capacity_usage = m.group(2)
                break

        # 人口（"人口："/"人："，normalize_money 会把数字前加 £）
        for t in tt_texts:
            if re.search(r"人[口群]?[：:]", t) or t.startswith("人口") or t.startswith("人群"):
                m = re.search(r"([\d.]+[KMB]?)", t)
                if m:
                    info.population = m.group(1)
                break

        # 平均生活水平（标签在一行，值在下一行或同行）
        for i, t in enumerate(tt_texts):
            if "平均" in t and "生活水平" in t:
                # 检查同行和后续行
                for candidate in tt_texts[i:min(i + 4, len(tt_texts))]:
                    m = re.search(r"[：:]?\s*(.+?)[（(](\d+(?:\.\d+)?)[）)]", candidate)
                    if m and "GDP" not in candidate:
                        info.sol_label = m.group(1).strip().lstrip("：:")
                        info.sol_value = m.group(2)
                        break
                break
        # 兜底：形如 "贫困（11.2）" 的独立行
        if not info.sol_value:
            for t in tt_texts:
                m = re.match(r"(.+)[（(](\d+(?:\.\d+)?)[）)]$", t.strip())
                if m and "GDP" not in t and "%" not in t and len(m.group(1)) <= 8:
                    info.sol_label = m.group(1).strip().lstrip("：:")
                    info.sol_value = m.group(2)
                    break

        # 求职者
        for t in tt_texts:
            if "求职" in t:
                m = re.search(r"([\d.]+[KMB]?)", t)
                if m:
                    info.jobseekers = m.group(1)
                break

        # 自给农
        for t in tt_texts:
            if "自给农" in t:
                m = re.search(r"([\d.]+[KMB]?)", t)
                if m:
                    info.peasants = m.group(1)
                break

        # 失业
        for t in tt_texts:
            if "失业" in t:
                m = re.search(r"([\d.]+[KMB]?)", t)
                if m:
                    info.unemployed = m.group(1)
                break

        # 资质
        for t in tt_texts:
            if "资质" in t:
                if any(c in t for c in ("×", "✗", "X", "红叉")):
                    info.has_qualifications = False
                elif any(c in t for c in ("✓", "√", "可以填补")):
                    info.has_qualifications = True
                break

        # ── 步骤 4：特质 ──
        # 在 tt_items 中找 "特质：" 之后的 items，直到 "右键点击"
        in_traits = False
        for it in tt_items:
            t = (it.get("text") or "").strip()
            if "特质" in t:
                in_traits = True
                continue
            if not in_traits:
                continue
            if len(t) < 2 or re.match(r"^[£+\-\d]", t):
                continue
            info.traits.append(t)

        return info
