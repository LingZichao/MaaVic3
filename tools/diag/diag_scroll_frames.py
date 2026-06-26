#!/usr/bin/env python3
"""OCR 已保存的建筑列表调试帧，对比各帧顶部内容，判断滚动是否真生效。"""
import io
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)

import cv2
from maa.controller import Win32Controller
from maa.define import MaaWin32InputMethodEnum as IM
from maa.define import MaaWin32ScreencapMethodEnum as SC
from maa.pipeline import JOCR, JRecognitionType
from maa.resource import Resource
from maa.tasker import Tasker
from maa.toolkit import Toolkit

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
from agent.core.scroll import ScrollReader

Toolkit.init_option(str(PROJECT_ROOT), {"logging": False})
wins = Toolkit.find_desktop_windows()
win = [w for w in wins if "victoria 3" in (w.window_name or "").lower()][0]
ctrl = Win32Controller(win.hwnd, SC.Background, IM.SendMessageWithCursorPos, IM.PostMessage)
ctrl.post_connection().wait()
res = Resource()
res.post_bundle(str(PROJECT_ROOT / "assets" / "resource")).wait()
tasker = Tasker()
tasker.bind(res, ctrl)

DBG = PROJECT_ROOT / "debug_roi" / "state_buildings"
s = ScrollReader._OCR_SCALE


def ocr_top(img):
    img_up = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    roi = (40, 152, 360, 80)  # 只看滚动区顶部 80px
    x, y, w, h = roi
    job = tasker.post_recognition(
        JRecognitionType.OCR,
        JOCR(roi=(int(x*s), int(y*s), int(w*s), int(h*s)), order_by="Vertical"),
        img_up,
    )
    job.wait()
    d = job.get()
    out = []
    if d and d.node_id_list:
        for nid in d.node_id_list:
            node = tasker.get_node_detail(nid)
            if node and node.recognition:
                for r in node.recognition.all_results or []:
                    box = [int(v/s) for v in r.box] if r.box else None
                    out.append((r.text, box))
    out.sort(key=lambda t: (t[1][1] if t[1] else 0))
    return [t for t, _ in out]


for i in range(9):
    p = DBG / f"buildings_frame{i}.png"
    if not p.exists():
        continue
    img = cv2.imdecode(__import__("numpy").fromfile(str(p), dtype="uint8"), cv2.IMREAD_COLOR)
    print(f"frame{i} 顶部: {ocr_top(img)}")
