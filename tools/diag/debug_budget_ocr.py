#!/usr/bin/env python3
"""打开预算面板并 OCR 验证布局。"""
import io
import sys
import time
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)

from maa.controller import Win32Controller
from maa.define import MaaWin32InputMethodEnum as IM
from maa.define import MaaWin32ScreencapMethodEnum as SC
from maa.resource import Resource
from maa.tasker import Tasker
from maa.toolkit import Toolkit

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

Toolkit.init_option(str(PROJECT_ROOT), {"logging": False})
wins = Toolkit.find_desktop_windows()
win = [w for w in wins if "victoria 3" in (w.window_name or "").lower()][0]
ctrl = Win32Controller(win.hwnd, SC.Background, IM.SendMessageWithCursorPos, IM.PostMessage)
ctrl.post_connection().wait()
res = Resource()
res.post_bundle(str(PROJECT_ROOT / "assets" / "resource")).wait()
tasker = Tasker()
tasker.bind(res, ctrl)

from agent.core.scroll import ScrollReader

# 用侧边栏打开预算面板
ctrl.post_click(283, 205).wait()
time.sleep(1.0)
ctrl.post_click(16, 187).wait()  # budget sidebar button
time.sleep(2.5)

# 截图 + OCR 整个面板区域
ctrl.post_screencap().wait()
img = ctrl.cached_image.copy()

import cv2
from maa.pipeline import JOCR, JRecognitionType

s = ScrollReader._OCR_SCALE
img_up = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
roi = (35, 0, 373, 720)
job = tasker.post_recognition(
    JRecognitionType.OCR,
    JOCR(roi=(int(roi[0]*s), int(roi[1]*s), int(roi[2]*s), int(roi[3]*s)), order_by="Vertical"),
    img_up,
)
job.wait()
detail = job.get()

print("=== 预算面板 OCR ===")
if detail and detail.node_id_list:
    for nid in detail.node_id_list:
        node = tasker.get_node_detail(nid)
        if node and node.recognition:
            for r in node.recognition.all_results or []:
                box = [int(v/s) for v in r.box] if r.box else None
                print(f"  [{box[0]:3d},{box[1]:3d}] {r.text}")

# 关闭面板
ctrl.post_press_key(27).wait()
time.sleep(0.5)
