#!/usr/bin/env python3
"""测试顶栏全部 OCR：主图标行5个 + 次级图标行7个。"""
import traceback
from pathlib import Path

try:
    from maa.controller import Win32Controller
    from maa.define import MaaWin32InputMethodEnum as IM
    from maa.define import MaaWin32ScreencapMethodEnum as SC
    from maa.resource import Resource
    from maa.tasker import Tasker
    from maa.toolkit import Toolkit
    import time

    Toolkit.init_option(str(Path(".")), {"logging": False})

    wins = Toolkit.find_desktop_windows()
    win = [w for w in wins if "victoria 3" in (w.window_name or "").lower()][0]
    print(f"窗口: {win.window_name}")

    ctrl = Win32Controller(win.hwnd, SC.Background, IM.SendMessageWithCursorPos, IM.PostMessage)
    ctrl.post_connection().wait()
    print(f"连接: {ctrl.connected}")

    # hover 顶栏触发次级图标显示（参数顺序: x, y, contact, pressure）
    print("Hover 顶栏触发次级图标...")
    ctrl.post_touch_down(200, 20, 0, 1).wait()
    time.sleep(0.2)
    ctrl.post_touch_move(300, 20, 0, 1).wait()
    time.sleep(0.2)
    ctrl.post_touch_up(0).wait()
    time.sleep(1.0)

    res = Resource()
    res.post_bundle("assets/resource").wait()

    tasker = Tasker()
    tasker.bind(res, ctrl)
    print("Tasker inited\n")

    # 定义全部 ROI（基于 1280x720 截图）
    # 主图标行 y=3~25
    # 原始坐标: 官僚力130/威望242/影响力354/商船466/金钱578 -> 截图 x87/161/236/311/385
    # 数值文本在按钮内 x+35, 宽约55
    primary = {
        "OCR_Bureaucracy": [82, 3, 75, 25],
        "OCR_Authority":   [156, 3, 75, 25],
        "OCR_Influence":   [231, 3, 75, 25],
        "OCR_SupplyShips": [306, 3, 75, 25],
        "OCR_Money":       [360, 3, 110, 25],
    }

    # 次级图标行 y=29~49（原始 y=44, 图标26px, 文本在右侧）
    # 原始 position={120 0}, 每个图标的 minimumsize 依次排列
    # GDP(88)/literacy(84)/SoL(68)/population(78)/radicals(76)/loyalists(76)/infamy(66)
    # 截图坐标(×0.6667): x=80/140/197/244/297/349/401
    # 数值文本在图标(26px=17截图px)右侧，约 x+20 开始
    secondary = {
        "OCR_GDP":          [95,  29, 50, 20],
        "OCR_Literacy":     [155, 29, 50, 20],
        "OCR_SoL":          [212, 29, 35, 20],
        "OCR_Population":   [260, 29, 40, 20],
        "OCR_Radicals":     [312, 29, 40, 20],
        "OCR_Loyalists":    [365, 29, 40, 20],
        "OCR_Infamy":       [415, 29, 35, 20],
    }

    print("=== 主图标行 ===")
    for name, roi in primary.items():
        job = tasker.post_task(name)
        job.wait()
        detail = job.get()
        if detail and detail.node_id_list:
            for nid in detail.node_id_list:
                node = tasker.get_node_detail(nid)
                if node and node.recognition and node.recognition.all_results:
                    texts = [f"{r.text!r}(s={r.score:.2f})" for r in node.recognition.all_results]
                    hit = "HIT" if node.recognition.hit else "MISS"
                    print(f"  [{hit}] {name}: {', '.join(texts)}")
                else:
                    print(f"  [NONE] {name}: no results")
        else:
            print(f"  [FAIL] {name}")

    print("\n=== 次级图标行 ===")
    for name, roi in secondary.items():
        job = tasker.post_task(name)
        job.wait()
        detail = job.get()
        if detail and detail.node_id_list:
            for nid in detail.node_id_list:
                node = tasker.get_node_detail(nid)
                if node and node.recognition and node.recognition.all_results:
                    texts = [f"{r.text!r}(s={r.score:.2f})" for r in node.recognition.all_results]
                    hit = "HIT" if node.recognition.hit else "MISS"
                    print(f"  [{hit}] {name}: {', '.join(texts)}")
                else:
                    print(f"  [NONE] {name}: no results")
        else:
            print(f"  [FAIL] {name}")

    ctrl.post_inactive().wait()

except Exception:
    traceback.print_exc()
