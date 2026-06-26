"""面板读取器基类。

抽取 Victoria 3 侧边面板（``default_block_window`` 模板）读取器的共性：
鼠标钉位、截图、OCR、滚动读取器懒加载、标签页切换、关闭等。

Victoria 3 绝大多数侧边面板（预算/政治/军事/市场/外交/科技/社会/人口/
地区）基于同一 ``block_windows.gui`` 模板，共享滚动条位置 ``SCROLLBAR_POS``
和内容区几何。子类只需覆盖类属性（``TAB_POSITIONS`` / ``VK_FX`` /
``SIDEBAR_*`` 等）和业务方法。

坐标均基于 1280×720 截图（MaaFramework 默认长边缩放）。

用法::

    from agent.core.panel_base import PanelBase

    class XxxPanel(PanelBase):
        VK_FX = 113          # F2
        TAB_POSITIONS = {1: (100, 210), 2: (221, 210), 3: (342, 210)}

        def read_xxx(self):
            self.open()
            self.switch_to_tab(1)
            self.park_scrollbar()
            texts, raw = self.scroll_reader.read_with_scroll(
                roi=(self.PANEL_X, self.SCROLLAREA_Y, self.PANEL_W, self.SCROLLAREA_H),
                scroll_pos=self.SCROLLBAR_POS,
            )
            ...
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import Optional

import cv2
from maa.controller import Win32Controller
from maa.pipeline import JOCR, JRecognitionType
from maa.tasker import Tasker

from agent.core.scroll import ScrollReader, get_coord_scale


class PanelBase:
    """所有侧边面板读取器的基类。

    子类约定：
        - 覆盖 ``VK_FX``（打开面板的快捷键 VK 码）、``TAB_POSITIONS``
        - 视情况覆盖 ``open()`` / 业务 ``read_*()`` 方法
        - 解析逻辑用 ``@staticmethod`` / ``@classmethod``
    """

    # ── 通用几何（default_block_window 模板，截图 1280×720）─────────
    # 侧边栏左 margin = 53 native ÷1.5
    PANEL_X = 35
    # 面板内容宽 @panel_width_plus_20 = 560 native ÷1.5
    PANEL_W = 373
    # 滚动区起始 y（header 68 + top_illu 67 + tab 高 ≈ ≈165 native ÷1.5）
    SCROLLAREA_Y = 220
    SCROLLAREA_H = 500
    # 滚动条中心（面板右边缘空白区，park 在此避免 hover tooltip）
    SCROLLBAR_POS: tuple[int, int] = (403, 400)

    # ── 子类覆盖 ────────────────────────────────────────────────────
    VK_FX = 0          # 打开快捷键 VK 码（F1=112 …）；0 表示无快捷键，需用 sidebar
    VK_ESCAPE = 27
    # 标签页按钮中心 {序号: (x, y)}；空表示无 tab（单页面板）
    TAB_POSITIONS: dict[int, tuple[int, int]] = {}
    # 排序按钮位置（可排序列表用）{字段: (x, y)}
    SORT_BUTTON_POSITIONS: dict[str, tuple[int, int]] = {}

    def __init__(self, ctrl: Win32Controller, tasker: Tasker, hwnd: int = 0):
        self.ctrl = ctrl
        self.tasker = tasker
        self.hwnd = hwnd
        self._scroll_reader: Optional[ScrollReader] = None

    # ------------------------------------------------------------------
    # 滚动读取器（懒加载）
    # ------------------------------------------------------------------

    @property
    def scroll_reader(self) -> ScrollReader:
        if self._scroll_reader is None:
            if not self.hwnd:
                raise ValueError("hwnd 未设置，无法构造 ScrollReader。")
            self._scroll_reader = ScrollReader(self.ctrl, self.tasker, self.hwnd)
        return self._scroll_reader

    # ------------------------------------------------------------------
    # 鼠标钉位
    # ------------------------------------------------------------------

    def _park_mouse(self, x: int, y: int) -> None:
        """将物理鼠标钉在截图坐标 ``(x, y)`` 对应的窗口位置。

        使用 ``SetCursorPos`` + ``ClientToScreen`` 移动物理鼠标。
        ``SendMessageWithCursorPos``（``post_click``）点击后会恢复鼠标到原位，
        故点击 hover 触发型 tooltip 后需立即 park 回目标位置以维持 hover 状态。

        滚动前必须 park 到滚动条上（``SCROLLBAR_POS``），否则物理光标停在
        列表项上会触发 ``FancyTooltip_*`` 卡住滚动。
        """
        if not self.hwnd:
            return
        scale = get_coord_scale(self.hwnd)
        pt = wintypes.POINT(int(x * scale), int(y * scale))
        ctypes.windll.user32.ClientToScreen(self.hwnd, ctypes.byref(pt))
        ctypes.windll.user32.SetCursorPos(pt.x, pt.y)

    def park_scrollbar(self) -> None:
        """将鼠标钉到本面板的滚动条上。滚动前调用。"""
        self._park_mouse(*self.SCROLLBAR_POS)

    # ------------------------------------------------------------------
    # 截图
    # ------------------------------------------------------------------

    def _screenshot(self):
        """触发一次截图并返回图像副本（np.ndarray，1280×720 BGR）。"""
        self.ctrl.post_screencap().wait()
        return self.ctrl.cached_image.copy()

    # ------------------------------------------------------------------
    # OCR（截图坐标，内部 2× 放大提升小字识别率）
    # ------------------------------------------------------------------

    # 放大倍数应与 ``ScrollReader._OCR_SCALE`` 一致
    _OCR_SCALE = ScrollReader._OCR_SCALE

    def _ocr_raw(
        self,
        img,
        roi: tuple[int, int, int, int],
        *,
        order_by: str = "Vertical",
    ) -> list[dict]:
        """对截图 ``img`` 的 ``roi`` 区域做 OCR，返回 ``[{text, score, box}, ...]``。

        内部将图像放大 ``_OCR_SCALE`` 倍，返回的 ``box`` 已还原为 1280×720 坐标系。
        结果按 ``(y, x)`` 排序。
        """
        s = self._OCR_SCALE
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
                        box = (
                            [int(v / s) for v in r.box] if r.box else None
                        )
                        raw.append({
                            "text": r.text,
                            "score": float(r.score),
                            "box": box,
                        })
        raw.sort(key=lambda item: (
            item["box"][1] if item["box"] else 0,
            item["box"][0] if item["box"] else 0,
        ))
        return raw

    def _ocr_image(self, img, roi, *, order_by: str = "Vertical") -> list[str]:
        """对截图 ``img`` 的 ``roi`` 区域做 OCR，返回 ``[text, ...]``。

        固定区域（非滚动）单次读取用此方法。
        """
        return [item["text"] for item in self._ocr_raw(img, roi, order_by=order_by)]

    def _ocr_task(self, task_name: str) -> list[str]:
        """跑一个 pipeline OCR 任务，返回按 ``order_by`` 的文本列表。

        用于固定 ROI 的命名 pipeline 任务（如顶栏各数值）。
        """
        detail = self.tasker.post_pipeline(task_name).wait().get()
        texts: list[str] = []
        if detail and detail.node_id_list:
            for nid in detail.node_id_list:
                node = self.tasker.get_node_detail(nid)
                if node and node.recognition:
                    for r in node.recognition.all_results or []:
                        if r.text:
                            texts.append(r.text)
        return texts

    # ------------------------------------------------------------------
    # 标签页切换 / 关闭（通用实现，子类可覆盖）
    # ------------------------------------------------------------------

    def switch_to_tab(self, tab: int) -> None:
        """切换标签页并将鼠标停在标签按钮上避免 hover tooltip。"""
        if not self.TAB_POSITIONS:
            return  # 无 tab 的单页面板
        if tab not in self.TAB_POSITIONS:
            raise ValueError(
                f"标签页序号应在 1-{len(self.TAB_POSITIONS)}，收到 {tab}"
            )
        x, y = self.TAB_POSITIONS[tab]
        self.ctrl.post_click(x, y).wait()
        time.sleep(1.0)
        self._park_mouse(x, y)

    def close(self) -> None:
        """按 ESC 关闭面板（通用）。子类可用更精确的关闭键。"""
        self.ctrl.post_press_key(self.VK_ESCAPE).wait()
        time.sleep(0.5)