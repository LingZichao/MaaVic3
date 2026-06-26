"""Tooltip 捕获与 OCR。

中键点击顶栏图标打开 tooltip → OCR 读取 → 鼠标移开自动关闭。
游戏需处于暂停状态（消除画面动态干扰），由调用方保证。

用法::

    from agent.panels.tooltip import TooltipCapture
    cap = TooltipCapture(ctrl, tasker)
    result = cap.capture("money")
    print(result.ocr_text)
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from maa.controller import Win32Controller
from maa.pipeline import JOCR, JRecognitionType
from maa.tasker import Tasker

# 顶栏图标中心坐标（基于 1280×720 截图）
ICON_POSITIONS: dict[str, tuple[int, int]] = {
    "bureaucracy":  (103, 13),
    "authority":    (177, 13),
    "influence":    (252, 13),
    "supply_ships": (327, 13),
    "money":        (401, 13),
    "gdp":          (110, 39),
    "literacy":     (170, 39),
    "sol":          (225, 39),
    "population":   (275, 39),
    "radicals":     (325, 39),
    "loyalists":    (375, 39),
    "infamy":       (425, 39),
}

# 差异检测参数（通用）
_DIFF_Y_MIN = 45
_DIFF_Y_MAX = 720
_DIFF_THRESH = 15
_COL_MIN_DIFF = 20
_MIN_SEG_WIDTH = 20
_MAX_SEG_WIDTH = 900

# 地区 tooltip 专用约束（预算面板地区 tab，1280×720 截图坐标）
# - y_min: 表头 "地区/工资/支出/赋税" 下方，表头 y≈220-235，tooltip 只能在 y>240
# - x_min: 侧边栏宽度 + 预算面板左边距 ≈ 55px，tooltip 左边界至少从 x>100 开始
# - x_max: 不会超出屏幕中线左侧太多，tooltip 右边界 < 600（剔除右半屏的暂停标识等）
_STATE_TOOLTIP_Y_MIN = 240
_STATE_TOOLTIP_X_MIN = 100
_STATE_TOOLTIP_X_MAX = 600

# 地区 tooltip 锚点 ROI 方案（两次 OCR）
# 思路：先对左半屏宽 OCR 找两个稳定锚点，再据此精确框定 tooltip ROI：
#   - 右下角锚点：footer 固定文本 "锁定"（pin 状态下必现），定 ROI 下/右边界
#   - 左上角锚点：tooltip header 地区名 box，向左偏移 _ANCHOR_FLAG_OFFSET
#     补回国旗图标，定 ROI 上/左边界
# 第一次宽 OCR 的扫描范围（截图 1280×720 坐标）
_ANCHOR_SCAN_ROI = (90, 240, 560, 470)
# 地区名 box 左侧的国旗图标宽度（截图坐标），名字左边界减此值得 tooltip 左缘
_ANCHOR_FLAG_OFFSET = 45
# footer 锚点候选文本（OCR 可能漏字，做包含匹配）
_ANCHOR_FOOTER_KEYWORDS = ("锁定", "右键", "快捷菜单")
# ROI 四周留白
_ANCHOR_PAD = 6

# 鼠标移开后的安全位置（屏幕正中央）
_SAFE_POS = (640, 360)


@dataclass
class TooltipResult:
    icon: str
    position: tuple[int, int]
    roi: tuple[int, int, int, int]
    ocr_text: list[str] = field(default_factory=list)
    ocr_raw: list[dict] = field(default_factory=list)


class TooltipCapture:
    """中键点击 UI 元素，捕获并 OCR tooltip 详细信息。

    前提：游戏已暂停。

    支持两种用法：
    1. ``capture("money")`` —— 顶栏图标 tooltip（内置位置表）
    2. ``capture_at(x, y)`` —— 任意位置 tooltip（如预算面板地区名）

    对于需要长按 hover 才出现的 tooltip（如预算面板地区名），
    传入 ``hwnd`` 并在 ``capture_at`` 中设 ``park_after_click=True``，
    点击后用 ``SetCursorPos`` 把鼠标钉在目标位置，维持 hover 状态。
    """

    def __init__(self, ctrl: Win32Controller, tasker: Tasker, hwnd: int = 0):
        self.ctrl = ctrl
        self.tasker = tasker
        self.hwnd = hwnd

    def capture(
        self,
        icon: str,
        *,
        wait: float = 1.0,
        out_dir: Optional[Path] = None,
    ) -> Optional[TooltipResult]:
        """捕获指定顶栏图标的 tooltip。

        Args:
            icon: 图标名称，见 ``ICON_POSITIONS``。
            wait: 中键点击后等待 tooltip 出现的时间（秒）。
            out_dir: 调试输出目录。

        Returns:
            TooltipResult 或 None。
        """
        pos = ICON_POSITIONS.get(icon)
        if pos is None:
            raise ValueError(f"未知图标: {icon}")
        return self.capture_at(
            pos[0], pos[1],
            wait=wait, out_dir=out_dir, name=icon,
            normalize_money=(icon == "money"),
        )

    def capture_at(
        self,
        x: int,
        y: int,
        *,
        wait: float = 1.0,
        out_dir: Optional[Path] = None,
        name: str = "",
        normalize_money: bool = False,
        park_after_click: bool = False,
        before_park_pos: Optional[tuple[int, int]] = None,
        constrain_state_tooltip: bool = False,
        roi_mode: str = "diff",
    ) -> Optional[TooltipResult]:
        """中键点击 (x, y) 截图坐标，捕获该位置的 tooltip。

        Args:
            x, y: 截图坐标系下的点击位置（1280×720）。
            wait: 中键点击后等待 tooltip 出现的时间（秒）。
            out_dir: 调试输出目录。
            name: 调试用名称（影响输出文件名）。
            normalize_money: 是否对 OCR 文本做 ``£`` 符号补全。
            park_after_click: 点击后用 ``SetCursorPos`` 把鼠标钉在目标位置。
                用于需要维持 hover 状态才能显示的 tooltip（如预算面板地区名）。
                需要在构造时传入 ``hwnd``。顶栏图标不需要此选项。
            before_park_pos: before 截图前把鼠标停在此静态位置（截图坐标）。
                默认 ``_dismiss_tooltip`` 把鼠标停在屏幕中央 (640,360)，
                但那里是地图区域，地图 hover 高亮会在 before/after 间产生差异，
                与 tooltip 连成一片导致差异段过宽被误删。
                对面板内 tooltip（如预算面板地区名），传入面板内不可 hover 的
                静态位置（如标题区），可让差异检测干净地只圈出 tooltip。
                需要在构造时传入 ``hwnd``。
            constrain_state_tooltip: 是否启用地区 tooltip 专用约束（预算面板地区tab）。
                启用后，只在表头下方（y>240）+ 侧边栏右侧（x>100）+ 屏幕左半（x<600）
                范围内检测 ROI，可有效过滤侧边菜单/暂停标识等噪声。
            roi_mode: ROI 定位方式。
                ``"diff"``（默认）：before/after 差异检测。
                ``"anchor"``：两锚点法（footer "锁定" + header 地区名），
                    失败时自动回退到 diff。仅地区 tooltip 适用。

        Returns:
            TooltipResult 或 None。
        """
        pos = (x, y)
        # pinned tooltip（park_after_click）模式下，中键点击是 toggle，
        # 跨次/跨地区捕获时 pin 状态会累积污染 before 截图（表现为隔次/后段失败）。
        # 用重试循环兜底：失败时先用中键 toggle 清除残留 pin，再重试。
        attempts = 3 if (park_after_click and self.hwnd) else 1
        for attempt in range(attempts):
            result = self._capture_once(
                pos, wait=wait, out_dir=out_dir, name=name,
                normalize_money=normalize_money,
                park_after_click=park_after_click,
                before_park_pos=before_park_pos,
                constrain_state_tooltip=constrain_state_tooltip,
                roi_mode=roi_mode,
            )
            if result is not None and len(result.ocr_raw) >= 10:
                return result
            # 失败：清除可能残留的 pinned tooltip（toggle 一次 + 移开）
            if park_after_click and self.hwnd and attempt < attempts - 1:
                self.ctrl.post_click(pos[0], pos[1], contact=2).wait()
                self._dismiss_tooltip()
                time.sleep(0.5)
        return result

    def _capture_once(
        self,
        pos: tuple[int, int],
        *,
        wait: float,
        out_dir: Optional[Path],
        name: str,
        normalize_money: bool,
        park_after_click: bool,
        before_park_pos: Optional[tuple[int, int]],
        constrain_state_tooltip: bool,
        roi_mode: str = "diff",
    ) -> Optional[TooltipResult]:
        """单次捕获尝试（capture_at 的内部实现）。"""
        try:
            # 先移开鼠标，确保没有残留 tooltip
            self._dismiss_tooltip()

            # before 截图前，把鼠标停在指定静态位置（避免地图 hover 干扰差异检测）
            if before_park_pos and self.hwnd:
                self._park_mouse(before_park_pos[0], before_park_pos[1])
                self.ctrl.post_touch_move(
                    before_park_pos[0], before_park_pos[1], 0, 1
                ).wait()
                time.sleep(0.8)
            else:
                # 等待画面稳定后再截 before
                time.sleep(0.3)

            # before 截图
            before = self._screenshot()

            # 中键点击图标，打开 tooltip
            self.ctrl.post_click(pos[0], pos[1], contact=2).wait()
            if park_after_click and self.hwnd:
                # post_click (SendMessageWithCursorPos) 点击后会恢复鼠标，
                # 立即用 SetCursorPos 把鼠标拉回目标位置，维持 hover 状态
                self._park_mouse(pos[0], pos[1])
            else:
                # 顶栏图标：用 touch_move 停留在原位即可
                self.ctrl.post_touch_move(pos[0], pos[1], 0, 1).wait()
            time.sleep(wait)

            # after 截图
            after = self._screenshot()

            # 差异检测定位 tooltip
            roi = None
            if roi_mode == "anchor":
                # 两锚点法：先尝试，失败回退 diff
                roi = self._find_tooltip_by_anchors(
                    after,
                    debug_dir=Path(out_dir) if out_dir else None,
                    name=name,
                )
            if roi is None:
                roi = self._find_tooltip(
                    before, after, anchor_x=pos[0], icon_name=name,
                    debug_dir=Path(out_dir) if out_dir else None,
                    constrain_state_tooltip=constrain_state_tooltip,
                )
            if roi is None:
                if out_dir:
                    out_dir = Path(out_dir)
                    out_dir.mkdir(parents=True, exist_ok=True)
                    self._imwrite(out_dir / f"before_{name}.png", before)
                    self._imwrite(out_dir / f"after_{name}.png", after)
                    # ROI 检测失败也输出标注图（仅点击锚点），便于排查
                    self._save_roi_debug(
                        after, None, pos, [], out_dir, f"{name}_FAIL"
                    )
                self._dismiss_tooltip()
                # pin 状态由外层 capture_at 重试循环统一管理，此处不再 toggle
                return None

            # OCR
            texts, raw = self._ocr(roi)

            # money 图标的 £ 符号不在 OCR 字表中，需要后处理补全
            if normalize_money:
                texts = [self._normalize_money_text(t) for t in texts]
                for item in raw:
                    item["text_raw"] = item["text"]
                    item["text"] = self._normalize_money_text(item["text"])

            result = TooltipResult(
                icon=name,
                position=pos,
                roi=roi,
                ocr_text=texts,
                ocr_raw=raw,
            )

            # 调试输出
            if out_dir:
                out_dir = Path(out_dir)
                out_dir.mkdir(parents=True, exist_ok=True)
                rx, ry, rw, rh = roi
                crop = after[ry:ry + rh, rx:rx + rw]
                self._imwrite(out_dir / f"tooltip_{name}.png", crop)
                # 在 after 全屏图上用红框标注 ROI + 绿框标注各 OCR box
                self._save_roi_debug(after, roi, pos, raw, out_dir, name)

            # 移开鼠标，tooltip 自动关闭
            self._dismiss_tooltip()
            # pinned tooltip（park_after_click 模式）：中键点击会 toggle 钉住状态，
            # 本次点击钉住了 tooltip，需再点一次同位置解除，否则下次 before 截图
            # 仍含残留 tooltip 导致差异检测失败（表现为隔次捕获失败）。
            if park_after_click and self.hwnd:
                self.ctrl.post_click(pos[0], pos[1], contact=2).wait()
                self._dismiss_tooltip()
            return result

        except Exception:
            import traceback
            traceback.print_exc()
            self._dismiss_tooltip()
            return None

    # ------------------------------------------------------------------
    # 内部方法
    # ------------------------------------------------------------------

    def _screenshot(self) -> np.ndarray:
        self.ctrl.post_screencap().wait()
        return self.ctrl.cached_image.copy()

    def _dismiss_tooltip(self) -> None:
        """移开鼠标到屏幕中央，关闭当前 hover tooltip。

        注意：pinned tooltip（中键钉住的）不会被此方法关闭，
        但下一次中键点击会替换它。
        """
        if self.hwnd:
            self._park_mouse(_SAFE_POS[0], _SAFE_POS[1])
        self.ctrl.post_touch_move(_SAFE_POS[0], _SAFE_POS[1], 0, 1).wait()
        time.sleep(0.5)

    def _park_mouse(self, x: int, y: int) -> None:
        """将物理鼠标钉在 (x, y) 截图坐标对应的窗口位置。

        需要在构造时传入 ``hwnd``。用 ``SetCursorPos`` + ``ClientToScreen``
        移动物理鼠标，与 ``BudgetPanel._park_mouse`` 相同的实现。
        """
        if not self.hwnd:
            return
        import ctypes
        from ctypes import wintypes

        from agent.core.scroll import get_coord_scale
        scale = get_coord_scale(self.hwnd)
        pt = wintypes.POINT(int(x * scale), int(y * scale))
        ctypes.windll.user32.ClientToScreen(self.hwnd, ctypes.byref(pt))
        ctypes.windll.user32.SetCursorPos(pt.x, pt.y)

    def _find_tooltip(
        self,
        before: np.ndarray,
        after: np.ndarray,
        *,
        anchor_x: int,
        icon_name: str = "",
        debug_dir: Optional[Path] = None,
        constrain_state_tooltip: bool = False,
    ) -> Optional[tuple[int, int, int, int]]:
        """局部差异检测定位 tooltip。

        选差异像素最多的段（面积最大），而非离 anchor_x 最近的段。
        原因：中键点击位置本身会产生高亮（文字加粗/选中外框），
        其差异段离 anchor_x 最近但面积小；真正的 tooltip 面积大得多。
        对顶栏图标也适用——tooltip 总是最大的变化区域。

        ``debug_dir`` 非 None 时，输出差分中间图（diff 灰度 / 二值 mask /
        列投影段标注），便于排查 ROI 检测。

        ``constrain_state_tooltip=True`` 时，应用地区 tooltip 专用约束：
        只在表头下方（y>240）+ 侧边栏右侧（x>100）+ 屏幕左半（x<600）范围内
        检测 ROI，过滤侧边菜单/暂停标识/地图等噪声。
        """
        sub_before = before[_DIFF_Y_MIN:_DIFF_Y_MAX, :]
        sub_after = after[_DIFF_Y_MIN:_DIFF_Y_MAX, :]
        diff = cv2.absdiff(sub_before, sub_after)
        gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
        _, mask = cv2.threshold(gray, _DIFF_THRESH, 255, cv2.THRESH_BINARY)

        col_sum = mask.sum(axis=0)

        # 找差异段
        segments: list[tuple[int, int]] = []
        in_seg = False
        for x in range(len(col_sum)):
            if col_sum[x] > _COL_MIN_DIFF:
                if not in_seg:
                    seg_start = x
                    in_seg = True
            else:
                if in_seg:
                    segments.append((seg_start, x - 1))
                    in_seg = False
        if in_seg:
            segments.append((seg_start, len(col_sum) - 1))

        # 地区 tooltip 约束：x ∈ [100, 600]
        if constrain_state_tooltip:
            segments = [
                (max(s, _STATE_TOOLTIP_X_MIN), min(e, _STATE_TOOLTIP_X_MAX))
                for s, e in segments
                if e >= _STATE_TOOLTIP_X_MIN and s <= _STATE_TOOLTIP_X_MAX
            ]

        # 过滤宽度
        segments = [(s, e) for s, e in segments
                     if _MIN_SEG_WIDTH <= e - s <= _MAX_SEG_WIDTH]
        if not segments:
            if debug_dir is not None:
                self._save_diff_debug(gray, mask, segments, None, icon_name, debug_dir)
            return None

        # 选差异像素最多的段（面积最大）
        def seg_area(seg: tuple[int, int]) -> int:
            s, e = seg
            return int(mask[:, s:e + 1].sum())

        best_seg = max(segments, key=seg_area)
        # 面积太小则判定无 tooltip
        if seg_area(best_seg) < 2000:
            if debug_dir is not None:
                self._save_diff_debug(gray, mask, segments, best_seg, icon_name, debug_dir)
            return None

        tx_min, tx_max = best_seg

        # y 边界
        sub_mask = mask[:, tx_min:tx_max + 1]
        row_sum = sub_mask.sum(axis=1)
        rows = np.where(row_sum > 5)[0]
        if len(rows) == 0:
            if debug_dir is not None:
                self._save_diff_debug(gray, mask, segments, best_seg, icon_name, debug_dir)
            return None

        ty_min = int(rows[0]) + _DIFF_Y_MIN
        ty_max = int(rows[-1]) + _DIFF_Y_MIN

        # 地区 tooltip 约束：y > 240（表头下方）
        if constrain_state_tooltip:
            if ty_max < _STATE_TOOLTIP_Y_MIN:
                # tooltip 完全在表头上方，无效
                if debug_dir is not None:
                    self._save_diff_debug(gray, mask, segments, best_seg, icon_name, debug_dir)
                return None
            ty_min = max(ty_min, _STATE_TOOLTIP_Y_MIN)

        pad = 5
        x = max(0, tx_min - pad)
        y = max(0, ty_min - pad)
        w = min(before.shape[1] - x, tx_max - tx_min + 1 + 2 * pad)
        h = min(before.shape[0] - y, ty_max - ty_min + 1 + 2 * pad)

        if debug_dir is not None:
            self._save_diff_debug(gray, mask, segments, best_seg, icon_name, debug_dir)

        return (int(x), int(y), int(w), int(h))

    # ------------------------------------------------------------------
    # 锚点 ROI 方案（地区 tooltip 专用，两次 OCR）
    # ------------------------------------------------------------------

    # 锚点扫描 OCR 放大倍数（与 ScrollReader 一致）
    _OCR_SCALE = 2

    def _ocr_image(
        self,
        img: np.ndarray,
        roi: tuple[int, int, int, int],
        *,
        scale: Optional[int] = None,
        order_by: str = "Vertical",
    ) -> list[dict]:
        """对给定截图 ``img`` 的 ``roi`` 区域放大后 OCR，box 还原到 1280×720。

        与 ``ScrollReader._ocr`` 同源：放大可减少小字识别错误。
        ``scale`` 默认 ``_OCR_SCALE``；精确二次 OCR 可传更大值。
        """
        s = scale or self._OCR_SCALE
        img_up = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
        x, y, w, h = roi
        job = self.tasker.post_recognition(
            JRecognitionType.OCR,
            JOCR(
                roi=(int(x * s), int(y * s), int(w * s), int(h * s)),
                order_by=order_by,
            ),
            img_up,
        )
        job.wait()
        detail = job.get()
        raw: list[dict] = []
        if detail and detail.node_id_list:
            for nid in detail.node_id_list:
                node = self.tasker.get_node_detail(nid)
                if node and node.recognition:
                    for r in node.recognition.all_results or []:
                        box = [int(v / s) for v in r.box] if r.box else None
                        raw.append({
                            "text": r.text,
                            "score": float(r.score),
                            "box": box,
                        })
        raw.sort(key=lambda it: (
            it["box"][1] if it["box"] else 0,
            it["box"][0] if it["box"] else 0,
        ))
        return raw

    def _find_tooltip_by_anchors(
        self,
        after: np.ndarray,
        *,
        debug_dir: Optional[Path] = None,
        name: str = "",
    ) -> Optional[tuple[int, int, int, int]]:
        """两锚点法定位地区 tooltip ROI（先宽 OCR，再据锚点裁剪）。

        锚点：
          - 底部固定：footer 文本（"锁定"/"右键点击打开快捷菜单"），定 ROI 下缘。
            footer 仅在 pinned tooltip 出现，是最稳定的底边标记。
          - 顶部 header：地区名 box（左列最上一行），向左偏移
            ``_ANCHOR_FLAG_OFFSET`` 补回国旗，定 ROI 上/左缘。
        左缘 = 地区名 x - 国旗偏移；右缘 = 上下界内内容最大 x。

        定位失败（缺锚点）时返回 None，由调用方回退到 diff 方案。
        """
        raw = self._ocr_image(after, _ANCHOR_SCAN_ROI)
        if not raw:
            return None

        # ── 底部锚点：含 footer 关键词、y 最大的 item ──
        footer = None
        for it in raw:
            t = it.get("text") or ""
            if not it.get("box"):
                continue
            if any(k in t for k in _ANCHOR_FOOTER_KEYWORDS):
                if footer is None or it["box"][1] > footer["box"][1]:
                    footer = it
        if footer is None:
            return None
        footer_bottom = footer["box"][1] + footer["box"][3]

        # ── 顶部 header：左列（x∈[180,340]）footer 之上、y 最小的 item ──
        header = None
        for it in raw:
            b = it.get("box")
            if not b:
                continue
            if 180 <= b[0] <= 340 and b[1] < footer["box"][1] - 10:
                if header is None or b[1] < header["box"][1]:
                    header = it
        if header is None:
            return None
        name_x, name_y = header["box"][0], header["box"][1]

        # ── 右缘：上下界内、x<600 的内容最大右边界 ──
        content_right = name_x
        for it in raw:
            b = it.get("box")
            if not b:
                continue
            if name_y - 5 <= b[1] <= footer_bottom and b[0] < 600:
                content_right = max(content_right, b[0] + b[2])
        content_right = max(content_right, footer["box"][0] + footer["box"][2])

        # ── 组装 ROI ──
        pad = _ANCHOR_PAD
        x = max(0, name_x - _ANCHOR_FLAG_OFFSET - pad)
        y = max(0, name_y - pad)
        w = min(after.shape[1] - x, content_right - x + pad)
        h = min(after.shape[0] - y, footer_bottom - y + pad)

        roi = (int(x), int(y), int(w), int(h))
        if debug_dir is not None:
            self._save_anchor_debug(after, roi, header, footer, raw, name, debug_dir)
        return roi

    @staticmethod
    def _save_anchor_debug(
        img: np.ndarray,
        roi: tuple[int, int, int, int],
        header: dict,
        footer: dict,
        raw: list[dict],
        name: str,
        out_dir: Path,
    ) -> None:
        """输出锚点法调试图：红框=ROI，洋红=header 锚点，青色=footer 锚点。"""
        vis = img.copy()
        rx, ry, rw, rh = roi
        cv2.rectangle(vis, (rx, ry), (rx + rw, ry + rh), (0, 0, 255), 2)
        for it in raw:
            b = it.get("box")
            if b:
                cv2.rectangle(vis, (b[0], b[1]), (b[0] + b[2], b[1] + b[3]),
                              (0, 180, 0), 1)
        hb = header.get("box")
        if hb:
            cv2.rectangle(vis, (hb[0], hb[1]), (hb[0] + hb[2], hb[1] + hb[3]),
                          (255, 0, 255), 2)
            cv2.putText(vis, "HEADER", (hb[0], max(hb[1] - 3, 10)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 0, 255), 1, cv2.LINE_AA)
        fb = footer.get("box")
        if fb:
            cv2.rectangle(vis, (fb[0], fb[1]), (fb[0] + fb[2], fb[1] + fb[3]),
                          (255, 255, 0), 2)
            cv2.putText(vis, "FOOTER", (fb[0], max(fb[1] - 3, 10)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 0), 1, cv2.LINE_AA)
        TooltipCapture._imwrite(Path(out_dir) / f"anchor_debug_{name}.png", vis)

    @staticmethod
    def _save_diff_debug(
        gray: np.ndarray,
        mask: np.ndarray,
        segments: list[tuple[int, int]],
        best_seg: Optional[tuple[int, int]],
        name: str,
        out_dir: Path,
    ) -> None:
        """输出差分中间产物，便于排查 ROI 检测。

        生成一张拼接图（垂直堆叠）：
          1. diff 灰度图（before/after 绝对差）
          2. 二值 mask（阈值后）
          3. mask 上叠加列投影段：黄=候选段，红=选中段（best_seg）
        坐标系为差分子图（y 已减去 _DIFF_Y_MIN）。
        """
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        gray_bgr = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        mask_bgr = cv2.cvtColor(mask, cv2.COLOR_GRAY2BGR)

        # 段标注图
        seg_vis = mask_bgr.copy()
        h = seg_vis.shape[0]
        for s, e in segments:
            cv2.rectangle(seg_vis, (s, 0), (e, h - 1), (0, 220, 220), 1)  # 黄
        if best_seg is not None:
            s, e = best_seg
            cv2.rectangle(seg_vis, (s, 0), (e, h - 1), (0, 0, 255), 2)    # 红

        # 标注文字
        cv2.putText(gray_bgr, "diff gray", (5, 15),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1, cv2.LINE_AA)
        cv2.putText(mask_bgr, "binary mask", (5, 15),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1, cv2.LINE_AA)
        cv2.putText(seg_vis, f"segments={len(segments)} (yellow=cand red=best)",
                    (5, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1, cv2.LINE_AA)

        # 分隔条
        sep = np.full((4, gray_bgr.shape[1], 3), 80, dtype=np.uint8)
        stacked = np.vstack([gray_bgr, sep, mask_bgr, sep, seg_vis])

        TooltipCapture._imwrite(out_dir / f"diff_debug_{name}.png", stacked)

    def _ocr(
        self,
        roi: tuple[int, int, int, int],
    ) -> tuple[list[str], list[dict]]:
        """对指定 ROI 运行 MAA OCR，结果按从上到下、从左到右排序。"""
        x, y, w, h = roi
        job = self.tasker.post_task(
            "OCR_Tooltip",
            pipeline_override={
                "OCR_Tooltip": {
                    "recognition": "OCR",
                    "roi": [int(x), int(y), int(w), int(h)],
                    "order_by": "Vertical",
                    "action": "DoNothing",
                }
            },
        )
        job.wait()
        detail = job.get()

        raw: list[dict] = []
        if detail and detail.node_id_list:
            for nid in detail.node_id_list:
                node = self.tasker.get_node_detail(nid)
                if node and node.recognition:
                    for r in node.recognition.all_results or []:
                        raw.append({
                            "text": r.text,
                            "score": float(r.score),
                            "box": [int(v) for v in r.box] if r.box else None,
                        })

        # Python 端按 (y, x) 排序作为兜底，确保从上到下、从左到右
        raw.sort(key=lambda item: (
            item["box"][1] if item["box"] else 0,
            item["box"][0] if item["box"] else 0,
        ))
        texts = [item["text"] for item in raw]
        return texts, raw

    @staticmethod
    def _imwrite(path: Path, img: np.ndarray) -> None:
        """安全写图：规避 cv2.imwrite 不支持非 ASCII（中文）路径的问题。

        OpenCV 在 Windows 上用 ANSI/GBK 解释路径，中文文件名（如地区名）
        会被损坏成非法字节。改用 cv2.imencode + ndarray.tofile 按 UTF-8
        路径写入。
        """
        path = Path(path)
        ext = path.suffix or ".png"
        ok, buf = cv2.imencode(ext, img)
        if ok:
            buf.tofile(str(path))

    @staticmethod
    def _save_roi_debug(
        img: np.ndarray,
        roi: Optional[tuple[int, int, int, int]],
        click_pos: tuple[int, int],
        ocr_raw: list[dict],
        out_dir: Path,
        name: str,
    ) -> None:
        """在 after 全屏截图上标注 ROI 和 OCR box，输出 PNG。

        - 红框（粗）：diff 检测到的 tooltip ROI；ROI 为 None 时只画点击锚点
        - 绿框（细）：每个 OCR box（相对 ROI 偏移还原到全图坐标）
        - 蓝色叉：点击锚点位置
        - 每个 OCR box 旁注文字
        """
        vis = img.copy()
        cx, cy = click_pos

        # 蓝色叉：点击位置
        cv2.drawMarker(vis, (cx, cy), (255, 100, 0),
                       cv2.MARKER_CROSS, 20, 2)

        if roi is not None:
            rx, ry, rw, rh = roi
            # 红框：ROI
            cv2.rectangle(vis, (rx, ry), (rx + rw, ry + rh),
                          (0, 0, 255), 2)
            # 绿框 + 文字：OCR box（box 坐标是相对 ROI 的）
            for item in ocr_raw:
                b = item.get("box")
                if not b:
                    continue
                bx, by, bw, bh = b
                # tooltip._ocr 返回的 box 是相对 after 全图的（roi offset 内）
                x1, y1 = bx, by
                x2, y2 = bx + bw, by + bh
                cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 200, 0), 1)
                label = (item.get("text") or "")[:16]
                cv2.putText(vis, label, (x1, max(y1 - 2, 10)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.35,
                            (0, 200, 0), 1, cv2.LINE_AA)

        out_path = Path(out_dir) / f"roi_debug_{name}.png"
        TooltipCapture._imwrite(out_path, vis)

    @staticmethod
    def _normalize_money_text(text: str) -> str:
        """补全 OCR 无法识别的 £ 符号。

        OCR 字表中不含 £，游戏中的 £ 会被直接跳过或误读为字母 f。
        此方法根据上下文（+/-/：// 后接数字、行首 K/M 金额）重新插入 £。
        同时处理可能出现的 U+FFFD 乱码字符作为兜底。
        """
        # 以下两条处理可能出现的 U+FFFD 乱码（兜底）
        text = re.sub(r"\ufffd\?+(\d)", r"：£\1", text)
        text = re.sub(r"(：)\ufffd\?*(\d)", r"\1£\2", text)
        text = re.sub(r"\ufffd\?*", "", text)
        # f 在行首 +/- 前 = 误读的 £
        text = re.sub(r"^f([+\-])", r"\1", text)
        # +/- 后接数字 = 缺失 £
        text = re.sub(r"([+\-])(?!£)(\d)", r"\1£\2", text)
        # ：后接数字 = 缺失 £
        text = re.sub(r"(：)(?!£)(\d)", r"\1£\2", text)
        # / 后接数字 = 缺失 £（如 898K/34.2M）
        text = re.sub(r"(/)(?!£)(\d)", r"\1£\2", text)
        # 行首独立金额（带 K/M 后缀，排除年份）
        text = re.sub(r"^(\d+(?:\.\d+)?[KM])", r"£\1", text)
        return text
