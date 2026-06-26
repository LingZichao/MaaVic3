#!/usr/bin/env python3
"""诊断生产视图镜头栏（lens_toolbar）。

流程：
1. 连接游戏，截当前屏 → 保存，确认底部镜头栏位置
2. 宽 OCR 底部区域（y 600-720），dump 文本 box，定位 4 个镜头按钮
   （生产/政治/外交/军事）的大致位置
3. 点击生产镜头按钮（或 alt+1）→ 截图，确认弹出的 4 个 tab
   （发展/农业/资源/城镇）位置
4. 点其中一个 tab → 截图，确认建筑选项按钮
5. 点一个建筑选项 → 截图，确认左侧弹出的面板（地区列表/建造交互）

所有截图保留到 debug_roi/production_lens/。不删除任何调试图。

可通过命令行参数控制执行到哪一步：
    python tools/diag_production_lens.py [step]
    step: bar(默认,只截底栏) / open / tab / select / all
"""
import io
import sys
import time
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)

import cv2
import numpy as np
from maa.controller import Win32Controller
from maa.define import MaaWin32InputMethodEnum as IM
from maa.define import MaaWin32ScreencapMethodEnum as SC
from maa.pipeline import JOCR, JRecognitionType
from maa.resource import Resource
from maa.tasker import Tasker
from maa.toolkit import Toolkit

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from agent.core.scroll import get_coord_scale

DEBUG_DIR = PROJECT_ROOT / "debug_roi" / "production_lens"
DEBUG_DIR.mkdir(parents=True, exist_ok=True)


def _imwrite(path: Path, img) -> None:
    ok, buf = cv2.imencode(path.suffix, img)
    if ok:
        buf.tofile(str(path))


def ocr_dump(tasker, img, roi, scale=2):
    s = scale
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
    out = []
    if detail and detail.node_id_list:
        for nid in detail.node_id_list:
            node = tasker.get_node_detail(nid)
            if node and node.recognition:
                for r in node.recognition.all_results or []:
                    box = [int(v / s) for v in r.box] if r.box else None
                    out.append((r.text, box))
    out.sort(key=lambda t: (t[1][1] if t[1] else 0, t[1][0] if t[1] else 0))
    return out


def draw_boxes(img, items, color=(0, 0, 255)):
    vis = img.copy()
    for text, box in items:
        if not box:
            continue
        x, y, w, h = box
        cv2.rectangle(vis, (x, y), (x + w, y + h), color, 1)
        cv2.putText(vis, str(box[0]) + "," + str(box[1]),
                    (x, max(0, y - 2)), cv2.FONT_HERSHEY_SIMPLEX, 0.3,
                    (0, 255, 0), 1)
    return vis


def main():
    step = sys.argv[1] if len(sys.argv) > 1 else "bar"

    Toolkit.init_option(str(PROJECT_ROOT), {"logging": False})
    wins = Toolkit.find_desktop_windows()
    win = [w for w in wins if "victoria 3" in (w.window_name or "").lower()][0]
    ctrl = Win32Controller(win.hwnd, SC.Background,
                           IM.SendMessageWithCursorPos, IM.PostMessage)
    ctrl.post_connection().wait()
    res = Resource()
    res.post_bundle(str(PROJECT_ROOT / "assets" / "resource")).wait()
    tasker = Tasker()
    tasker.bind(res, ctrl)

    scale = get_coord_scale(win.hwnd)
    print(f"窗口句柄={win.hwnd}  坐标缩放={scale:.4f}")

    # ── 截当前全屏 ──
    ctrl.post_screencap().wait()
    img0 = ctrl.cached_image.copy()
    h, w = img0.shape[:2]
    print(f"截图尺寸: {w}x{h}")
    _imwrite(DEBUG_DIR / "00_fullscreen.png", img0)

    # ── 底部镜头栏区域 OCR（y 600-720 全宽）──
    print("\n=== 底部区域 OCR (y 600-720) ===")
    bar_items = ocr_dump(tasker, img0, (0, 600, w, 120))
    for t, b in bar_items:
        cx = b[0] + b[2] // 2 if b else 0
        print(f"  box={b}  中心x={cx}  text={t!r}")
    _imwrite(DEBUG_DIR / "01_bottom_bar_boxes.png", draw_boxes(img0, bar_items))

    if step == "bar":
        print("\n[bar] 仅截底栏完成。下一步用 open 打开生产镜头。")
        return

    # 4 个镜头按钮中心（截图坐标，由 lens_toolbar.gui 推算 + tooltip 校验）
    # 工具栏居中，每按钮 74px(design)≈49px(截图)，spacing 3≈2，y≈690
    LENS_BUTTONS = {
        "production": (563, 690),
        "political": (614, 690),
        "diplomatic": (665, 690),
        "military": (716, 690),
    }

    # ── 点击生产镜头 ──
    px, py = LENS_BUTTONS["production"]
    print(f"\n=== 点击生产镜头 ({px},{py}) ===")
    ctrl.post_click(px, py).wait()
    time.sleep(1.5)
    ctrl.post_screencap().wait()
    img1 = ctrl.cached_image.copy()
    _imwrite(DEBUG_DIR / "02_production_open.png", img1)

    # 镜头打开后，tab 栏出现在镜头栏上方（lens_option_menu，size 0 200）
    # 即 y 约在 720-200=520 到 720 之间。宽 OCR 该区域找 4 个 tab
    print("=== 生产镜头打开后 OCR (y 460-720 全宽) ===")
    items1 = ocr_dump(tasker, img1, (0, 460, w, 260))
    for t, b in items1:
        cx = b[0] + b[2] // 2 if b else 0
        print(f"  box={b}  中心x={cx}  text={t!r}")
    _imwrite(DEBUG_DIR / "02_production_open_boxes.png",
             draw_boxes(img1, items1))

    print("\n--- 疑似 tab（发展/农业/资源/城镇）---")
    for t, b in items1:
        if any(k in t for k in ("发展", "农业", "资源", "城镇", "工业", "建筑")):
            cx = b[0] + b[2] // 2
            print(f"  box={b}  中心x={cx}  text={t!r}")

    # 高倍 OCR 菜单 tab 带（菜单居中，tab 在菜单顶部约 y520-555）
    print("\n=== 高倍(scale=3) OCR tab 带 (x 300-960, y 500-560) ===")
    tab_items = ocr_dump(tasker, img1, (300, 500, 660, 60), scale=3)
    for t, b in tab_items:
        cx = b[0] + b[2] // 2 if b else 0
        print(f"  box={b}  中心x={cx}  text={t!r}")

    print("\n=== 高倍(scale=3) OCR 选项带 (x 300-960, y 555-700) ===")
    opt_items = ocr_dump(tasker, img1, (300, 555, 660, 145), scale=3)
    for t, b in opt_items:
        cx = b[0] + b[2] // 2 if b else 0
        print(f"  box={b}  中心x={cx}  text={t!r}")

    if step == "open":
        print("\n[open] 完成。下一步用 select 点击一个建筑选项。")
        return

    # ── 点击建筑选项（铁路, development tab, icon 中心 y≈620, x≈910）──
    sel_x, sel_y = 910, 620
    print(f"\n=== 点击建筑选项(铁路) ({sel_x},{sel_y}) ===")
    ctrl.post_click(sel_x, sel_y).wait()
    time.sleep(2.0)
    ctrl.post_screencap().wait()
    img2 = ctrl.cached_image.copy()
    _imwrite(DEBUG_DIR / "03_after_select.png", img2)

    print("=== 选中建筑后 左侧面板 OCR (x 0-450, y 60-720) ===")
    items2 = ocr_dump(tasker, img2, (0, 60, 450, 660))
    for t, b in items2:
        cx = b[0] + b[2] // 2 if b else 0
        print(f"  box={b}  中心x={cx}  text={t!r}")
    _imwrite(DEBUG_DIR / "03_after_select_boxes.png",
             draw_boxes(img2, items2))

    if step == "select":
        print("\n[select] 完成。检查左侧面板结构。")
        return

    print("\n后续步骤待左侧面板结构确认后扩展。")


if __name__ == "__main__":
    main()
