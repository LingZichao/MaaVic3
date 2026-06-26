#!/usr/bin/env python3
"""测试政治面板读取：F1 打开 → OCR 概览页 → ESC 关闭。"""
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

from agent.panels.politics import PoliticsPanel

Toolkit.init_option(str(PROJECT_ROOT), {"logging": False})

wins = Toolkit.find_desktop_windows()
win = [w for w in wins if "victoria 3" in (w.window_name or "").lower()][0]
print(f"窗口: {win.window_name}")

ctrl = Win32Controller(win.hwnd, SC.Background, IM.SendMessageWithCursorPos, IM.PostMessage)
ctrl.post_connection().wait()
print(f"连接: {ctrl.connected}")

res = Resource()
res.post_bundle(str(PROJECT_ROOT / "assets" / "resource")).wait()
tasker = Tasker()
tasker.bind(res, ctrl)
print("Tasker ready\n")

panel = PoliticsPanel(ctrl, tasker, hwnd=win.hwnd)

print("=== 读取政治面板概览页 ===")
result = panel.read_overview()
if result is None:
    print("  [读取失败]")
else:
    print(f"  标签页: {' '.join(result.tabs)}")
    print(f"  政体: {result.government_type}")
    print(f"  合法性: {result.legitimacy_text}")
    print(f"  统治者: {result.ruler_title} {result.ruler_name}")
    print(f"  效忠派: {result.loyalists}")
    print(f"  激进派: {result.radicals}")
    print(f"  利益集团 ({len(result.ig_list)}):")
    for ig in result.ig_list:
        parts = [f"势力={ig.clout}"]
        if ig.approval:
            parts.append(f"好感={ig.approval}")
        print(f"    {ig.name}  {'  '.join(parts)}")

# ── 政府标签页 ──
print("\n=== 政府标签页 ===")
gov = panel.read_government()
if gov:
    print(f"  执政 IG ({len(gov.government_igs)}):")
    for ig in gov.government_igs:
        print(f"    {ig.name}  势力={ig.clout}  好感={ig.approval}")
    print(f"  在野 IG ({len(gov.opposition_igs)}):")
    for ig in gov.opposition_igs:
        print(f"    {ig.name}  势力={ig.clout}  好感={ig.approval}")

# ── 法律标签页 ──
print("\n=== 法律标签页 ===")
laws = panel.read_laws()
if laws:
    print(f"  法律 ({len(laws.laws)}):")
    for law in laws.laws:
        print(f"    {law.group} → {law.law}")

# ── 机构标签页 ──
print("\n=== 机构标签页 ===")
insts = panel.read_institutions()
if insts:
    print(f"  机构 ({len(insts.institutions)}):")
    for inst in insts.institutions:
        print(f"    {inst.name}  等级={inst.level}")

print("\n完成。")
