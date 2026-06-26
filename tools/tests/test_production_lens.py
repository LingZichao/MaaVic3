#!/usr/bin/env python3
"""测试生产视图镜头：打开生产视图 → 选分类 tab → 选建筑类型 →
读取建造互动面板地区列表。可选下达建造。

用法::
    python tools/test_production_lens.py [tab] [building] [state]

默认: 发展 铁路 （只读，不建造）
若提供第三参数 state，则在该地区下达建造。

需游戏运行且暂停、在主界面（非全屏面板）。
"""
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

from agent.panels.production_lens import ProductionLens


def main():
    tab = sys.argv[1] if len(sys.argv) > 1 else "发展"
    building = sys.argv[2] if len(sys.argv) > 2 else "铁路"
    state = sys.argv[3] if len(sys.argv) > 3 else None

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

    lens = ProductionLens(ctrl, tasker, hwnd=win.hwnd)

    print(f"打开生产视图 → tab={tab!r} → 建筑={building!r}")
    lens.open()
    lens.switch_tab(tab)
    ok = lens.select_building(building)
    if not ok:
        print(f"未找到建筑选项 {building!r}，退出")
        lens.close()
        return

    print(f"已选中 {building!r}，读取建造互动面板地区列表...\n")
    states = lens.read_states()
    print(f"=== 可建造地区（{len(states)}）===")
    for s in states:
        print(f"  {s.name:　<10} 自给农={s.peasants}  基建={s.infra}  "
              f"GDP增速={s.gdp_rate}  毛利润={s.revenue}")

    if state:
        print(f"\n在地区 {state!r} 下达建造（含 OCR 验证队列数增加）...")
        built = lens.add_to_state(state)
        print("成功下达建造" if built else f"未找到地区 {state!r} 或验证失败")

    lens.close()
    print("\n完成。")


if __name__ == "__main__":
    main()
