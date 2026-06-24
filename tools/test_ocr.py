#!/usr/bin/env python3
"""快速测试 OCR pipeline 识别顶栏数值。

依次运行每个 OCR 节点，确保全部执行。
"""
import traceback
from pathlib import Path

try:
    from maa.controller import Win32Controller
    from maa.define import MaaWin32InputMethodEnum as IM
    from maa.define import MaaWin32ScreencapMethodEnum as SC
    from maa.resource import Resource
    from maa.tasker import Tasker
    from maa.toolkit import Toolkit

    Toolkit.init_option(str(Path(".")), {"logging": True})

    wins = Toolkit.find_desktop_windows()
    win = [w for w in wins if "victoria 3" in (w.window_name or "").lower()][0]
    print(f"窗口: {win.window_name}")

    ctrl = Win32Controller(win.hwnd, SC.Background, IM.Seize, IM.Seize)
    ctrl.post_connection().wait()
    print(f"连接: {ctrl.connected}")

    res = Resource()
    r = res.post_bundle("assets/resource")
    r.wait()
    print(f"资源加载: {r.succeeded}")

    tasker = Tasker()
    tasker.bind(res, ctrl)
    print("Tasker inited\n")

    # 依次运行每个 OCR 节点
    ocr_nodes = [
        "OCR_Bureaucracy",
        "OCR_Authority",
        "OCR_Influence",
        "OCR_Money",
    ]

    for node_name in ocr_nodes:
        job = tasker.post_task(node_name)
        job.wait()
        detail = job.get()
        if detail and detail.node_id_list:
            for nid in detail.node_id_list:
                node = tasker.get_node_detail(nid)
                if node and node.recognition:
                    status = "[OK]" if node.recognition.hit else "[NO]"
                    text = ""
                    if node.recognition.best_result:
                        text = f" text={node.recognition.best_result.text!r}"
                    elif node.recognition.all_results:
                        texts = [f"{r.text!r}(s={r.score:.2f})" for r in node.recognition.all_results]
                        text = f" all=[{', '.join(texts)}]"
                    print(f"  {status} {node.name}: hit={node.recognition.hit}{text}")
                else:
                    print(f"  ? {node_name}: (无识别详情)")
        else:
            print(f"  [NO] {node_name}: 任务失败")
        print()

except Exception:
    traceback.print_exc()
