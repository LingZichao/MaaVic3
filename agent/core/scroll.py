"""滚动读取器：对带滚动条的面板区域自动滚动 + 多次 OCR 合并。

Victoria 3 的面板使用 ``fullscreen_scrollarea``，单次截图可能漏掉
滚动区域外的内容。本模块通过 ``WM_MOUSEWHEEL`` 滚动画面，逐帧 OCR
并按文本去重合并，最终返回完整内容。

用法::

    from agent.core.scroll import ScrollReader
    reader = ScrollReader(ctrl, tasker, hwnd)
    texts, raw = reader.read_with_scroll(
        roi=(470, 200, 780, 500),       # OCR 区域（截图坐标）
        scroll_pos=(800, 400),           # 滚轮发送位置（截图坐标）
    )
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import Optional

import cv2
import numpy as np
from maa.controller import Win32Controller
from maa.pipeline import JOCR, JRecognitionType
from maa.tasker import Tasker

# ── Windows 消息常量 ──────────────────────────────────────────────
WM_MOUSEWHEEL = 0x020A
WHEEL_DELTA = 120

# 滚动到底部的判定：差异像素 < 此值则认为已到底
_SCROLL_END_THRESHOLD = 500

# 截图宽度（MaaFramework 默认长边缩放到 1280）
_SCREENSHOT_WIDTH = 1280


def get_coord_scale(hwnd: int) -> float:
    """获取截图坐标 → 窗口原生坐标的缩放比例。

    MaaFramework 截图默认缩放到 1280×720，但游戏原生分辨率可能
   不是 1920×1080（如 1536×864），缩放比例需动态计算。
    """
    rect = wintypes.RECT()
    ctypes.windll.user32.GetClientRect(hwnd, ctypes.byref(rect))
    if rect.right > 0:
        return rect.right / _SCREENSHOT_WIDTH
    return 1.5  # 兜底


def post_mouse_wheel(
    hwnd: int,
    x: int,
    y: int,
    delta: int = -WHEEL_DELTA,
) -> None:
    """在截图坐标 ``(x, y)`` 处发送鼠标滚轮事件。

    Args:
        hwnd: 游戏窗口句柄。
        x, y: 截图坐标系下的位置（1280×720）。
        delta: 滚轮增量，正值=向上滚，负值=向下滚，±120=一格。
    """
    native_x = int(x * get_coord_scale(hwnd))
    native_y = int(y * get_coord_scale(hwnd))
    # wparam: 高 16 位 = delta（有符号转无符号），低 16 位 = 按键状态（0）
    wparam = (delta & 0xFFFF) << 16 | 0
    # lparam: 高 16 位 = y，低 16 位 = x（客户端坐标）
    lparam = (native_y & 0xFFFF) << 16 | (native_x & 0xFFFF)
    ctypes.windll.user32.PostMessageW(hwnd, WM_MOUSEWHEEL, wparam, lparam)


class ScrollReader:
    """滚动 + OCR 合并读取器。

    前提：面板已打开，游戏已暂停。
    """

    def __init__(self, ctrl: Win32Controller, tasker: Tasker, hwnd: int):
        self.ctrl = ctrl
        self.tasker = tasker
        self.hwnd = hwnd

    def read_with_scroll(
        self,
        roi: tuple[int, int, int, int],
        scroll_pos: tuple[int, int],
        *,
        max_scrolls: int = 5,
        notches: int = 3,
        wait: float = 0.8,
        order_by: str = "Vertical",
    ) -> tuple[list[str], list[dict]]:
        """读取可滚动区域，自动向下滚动并合并 OCR 结果。

        Args:
            roi: OCR 区域 ``(x, y, w, h)``，截图坐标。
            scroll_pos: 滚轮事件发送位置 ``(x, y)``，截图坐标。
            max_scrolls: 最大滚动次数。
            notches: 每次滚动滚轮格数（一格=120）。
            wait: 每次滚动后等待画面稳定的时间（秒）。
            order_by: OCR 结果排序方式。

        Returns:
            ``(texts, raw)`` 合并后的结果，按 ``(滚动轮次, y, x)`` 排序。
            ``raw`` 中每项额外含 ``_scroll`` 字段标记来自第几轮。
        """
        all_raw: list[dict] = []
        seen: set[tuple[str, int]] = set()

        for i in range(max_scrolls + 1):
            # 截图 + OCR
            img = self._screenshot()
            raw = self._ocr(img, roi, order_by)

            # 合并（按 text + x 桶去重，处理帧间重叠）
            for item in raw:
                bx = item["box"][0] if item["box"] else 0
                key = (item["text"], bx // 50)
                if key not in seen:
                    seen.add(key)
                    item["_scroll"] = i
                    all_raw.append(item)

            if i >= max_scrolls:
                break

            # 记录滚动前画面
            before = img

            # 向下滚动
            for _ in range(notches):
                post_mouse_wheel(self.hwnd, scroll_pos[0], scroll_pos[1], -WHEEL_DELTA)
                time.sleep(0.05)
            time.sleep(wait)

            # 检测是否到底
            after = self._screenshot()
            if self._diff_pixels(before, after) < _SCROLL_END_THRESHOLD:
                break

        # 滚回顶部
        self._scroll_to_top(scroll_pos, (max_scrolls + 1) * notches)

        # 排序：(轮次, y, x)
        all_raw.sort(key=lambda item: (
            item.get("_scroll", 0),
            item["box"][1] if item["box"] else 0,
            item["box"][0] if item["box"] else 0,
        ))

        texts = [item["text"] for item in all_raw]
        return texts, all_raw

    # ------------------------------------------------------------------
    # 内部方法
    # ------------------------------------------------------------------

    def _screenshot(self) -> np.ndarray:
        self.ctrl.post_screencap().wait()
        return self.ctrl.cached_image.copy()

    # OCR 放大倍数：1280×720 截图太小，放大 2 倍再识别可减少单字错误
    _OCR_SCALE = 2

    def _ocr(
        self,
        img: np.ndarray,
        roi: tuple[int, int, int, int],
        order_by: str = "Vertical",
    ) -> list[dict]:
        """对截图 ``img`` 的 ``roi`` 区域运行 OCR。

        内部将图像放大 ``_OCR_SCALE`` 倍以提高小字识别率，
        返回的 box 坐标已还原为原始 1280×720 坐标系。
        """
        s = self._OCR_SCALE
        img_up = cv2.resize(
            img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC
        )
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
        # 按位置排序
        raw.sort(key=lambda item: (
            item["box"][1] if item["box"] else 0,
            item["box"][0] if item["box"] else 0,
        ))
        return raw

    @staticmethod
    def _diff_pixels(a: np.ndarray, b: np.ndarray) -> int:
        diff = cv2.absdiff(a, b)
        gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
        _, mask = cv2.threshold(gray, 15, 255, cv2.THRESH_BINARY)
        return int(mask.sum() / 255)

    def _scroll_to_top(self, scroll_pos: tuple[int, int], notches: int) -> None:
        for _ in range(notches):
            post_mouse_wheel(self.hwnd, scroll_pos[0], scroll_pos[1], WHEEL_DELTA)
            time.sleep(0.02)
        time.sleep(0.5)
