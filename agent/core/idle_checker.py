"""游戏 UI 状态检查：判断当前是否为默认状态（无面板/无 tooltip/非暂停菜单）。

默认状态 = 地图主界面，无任何 panel 打开，无 tooltip 弹出，不在暂停菜单。

判别策略（截图 1280×720，**单次全屏 OCR** 后按 box 坐标分区匹配关键词）：
1. **无侧边面板**：左侧面板顶部区 (x 35-410, y 60-160) 不应出现
   面板标题特征词（财政/政治/建造/市场/军事/外交/科技/社会/人口/
   地区/概览/建筑/法律/机构/政府/资产/建造互动/InformationPanel 等）。
   该区域在默认状态下应为地图背景，几乎无文本或只有地图上的国家名。
2. **非暂停菜单**：屏幕中央 (x 440-840, y 230-520) 不应出现
   暂停菜单特征词（返回游戏/载入存档/保存游戏/退出/返回主菜单/
   切换国家/打开大厅/多人等）。
3. **无 tooltip**：检测 tooltip 常见特征（pinned tooltip 有边框，
   差异检测较重，这里用轻量 OCR 检测 tooltip 特征文本块如
   「£」「收入」「支出」「合法性」等出现在非常规位置）。
   实际项目中 tooltip 检测交给各 agent 的 capture 流程处理，
   本 checker 只做 panel/pause 两级判断。

用法::

    from agent.core.idle_checker import is_default_state, wait_for_default
    if is_default_state(ctrl, tasker):
        ...
    # 或阻塞等待回到默认状态（ESC 关闭可能的面板/菜单）
    wait_for_default(ctrl, tasker, hwnd, timeout=10)
"""
from __future__ import annotations

import time
from typing import Optional

import cv2
from maa.controller import Win32Controller
from maa.pipeline import JOCR, JRecognitionType
from maa.tasker import Tasker

from agent.core.scroll import ScrollReader

# ── 特征词 ──────────────────────────────────────────────────────────

# 侧边面板标题/标签页特征词（出现在 x 35-410, y 60-160）
_PANEL_KEYWORDS: tuple[str, ...] = (
    # 面板标题
    "财政", "政治", "建造", "市场", "军事", "外交", "科技",
    "社会", "人口", "强权", "预算", "建筑",
    # tab 名（概览/地区/资产/政府/法律/机构/建筑/人口/本地价格/信息 等）
    "概览", "资产", "法律", "机构", "本地价格",
    # 生产镜头的建造互动面板
    "建造互动", "选择在哪个地区",
    # 政治面板特有
    "合法性", "统治者", "政体",
    # 地区面板
    "求职者", "自给农",
    # 英文 fallback（部分 UI 未汉化时）
    "OVERVIEW", "BUDGET", "POLITICS", "CONSTRUCTION",
)

# 暂停菜单特征词（出现在 x 250-390, y 200-430）
_PAUSE_KEYWORDS: tuple[str, ...] = (
    "返回游戏", "载入存档", "保存游戏", "退出到主菜单", "退出游戏",
    "切换国家", "打开大厅", "返回主菜单", "多人",
    # 实测 OCR 变体
    "载入游戏", "打开多人游戏",
    # 英文 fallback
    "RETURN", "SAVE", "LOAD", "EXIT", "LOBBY",
)

# ── OCR 区域（box 坐标分区用）─────────────────────────────────────

# 侧边面板顶部区（panel header + tab 行）
_PANEL_ROI = (35, 60, 375, 110)
# 暂停菜单区（菜单偏左，x 250-380, y 200-430）
_PAUSE_ROI = (250, 200, 140, 230)
# 全屏 OCR 区域（覆盖以上两个子区域）
_FULL_ROI = (0, 0, 1280, 720)

_OCR_SCALE = ScrollReader._OCR_SCALE


def is_default_state(
    ctrl: Win32Controller,
    tasker: Tasker,
    *,
    check_pause: bool = True,
    check_panel: bool = True,
) -> bool:
    """检查当前 UI 是否为默认状态。

    单次全屏 OCR，按 box 坐标分区匹配关键词，避免多次 OCR 开销。

    Args:
        ctrl: 控制器。
        tasker: 任务器。
        check_pause: 是否检查暂停菜单。
        check_panel: 是否检查侧边面板。

    Returns:
        True 表示默认状态（无 panel、非暂停菜单）。
    """
    ctrl.post_screencap().wait()
    img = ctrl.cached_image.copy()
    raw = _ocr(tasker, img, _FULL_ROI)

    for item in raw:
        t = (item["text"] or "").strip()
        if not t:
            continue
        b = item["box"]
        if not b:
            continue
        cx = b[0]
        cy = b[1]

        if check_panel and _in_roi(cx, cy, _PANEL_ROI):
            if _contains_any(t, _PANEL_KEYWORDS):
                return False
        if check_pause and _in_roi(cx, cy, _PAUSE_ROI):
            if _contains_any(t, _PAUSE_KEYWORDS):
                return False

    return True


def wait_for_default(
    ctrl: Win32Controller,
    tasker: Tasker,
    hwnd: int = 0,
    *,
    timeout: float = 10.0,
    esc_to_close: bool = True,
) -> bool:
    """阻塞等待 UI 回到默认状态。

    若 ``esc_to_close`` 为 True，会先发 ESC 尝试关闭可能打开的面板/菜单，
    然后循环检查直到超时。

    Args:
        ctrl: 控制器。
        tasker: 任务器。
        hwnd: 窗口句柄（未使用，保留兼容）。
        timeout: 超时秒数。
        esc_to_close: 是否先发 ESC 关闭面板。

    Returns:
        True 表示已回到默认状态；False 表示超时。
    """
    deadline = time.time() + timeout

    if esc_to_close:
        # 先发一次 ESC 关闭可能的面板/tooltip/菜单
        ctrl.post_press_key(27).wait()
        time.sleep(0.8)
        # 再发一次（有些面板需要两次 ESC：先关 tooltip 再关 panel）
        ctrl.post_press_key(27).wait()
        time.sleep(0.8)

    while time.time() < deadline:
        if is_default_state(ctrl, tasker):
            return True
        if esc_to_close:
            ctrl.post_press_key(27).wait()
            time.sleep(0.6)
        else:
            time.sleep(0.5)

    return is_default_state(ctrl, tasker)


def ensure_default(
    ctrl: Win32Controller,
    tasker: Tasker,
    hwnd: int = 0,
    *,
    timeout: float = 10.0,
) -> bool:
    """确保 UI 处于默认状态（发 ESC 关闭一切后验证）。

    与 ``wait_for_default`` 类似，但语义更明确：强制回到默认状态。

    Returns:
        True 表示成功回到默认状态；False 表示超时仍未干净。
    """
    return wait_for_default(ctrl, tasker, hwnd, timeout=timeout,
                            esc_to_close=True)


# ── 内部 ────────────────────────────────────────────────────────────


def _ocr(tasker: Tasker, img, roi) -> list[dict]:
    s = _OCR_SCALE
    img_up = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    x, y, w, h = roi
    job = tasker.post_recognition(
        JRecognitionType.OCR,
        JOCR(roi=(int(x * s), int(y * s), int(w * s), int(h * s)),
             order_by="Vertical"),
        img_up,
    )
    job.wait()
    detail = job.get()
    raw: list[dict] = []
    if detail and detail.node_id_list:
        for nid in detail.node_id_list:
            node = tasker.get_node_detail(nid)
            if node and node.recognition:
                for r in node.recognition.all_results or []:
                    box = [int(v / s) for v in r.box] if r.box else None
                    raw.append({"text": r.text, "box": box})
    return raw


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    for kw in keywords:
        if kw in text:
            return True
    return False


def _in_roi(x: int, y: int, roi: tuple[int, int, int, int]) -> bool:
    """判断点 (x, y) 是否在 roi (x0, y0, w, h) 内。"""
    rx, ry, rw, rh = roi
    return rx <= x < rx + rw and ry <= y < ry + rh
