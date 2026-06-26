#!/usr/bin/env python3
"""测试预算面板读取：3 个标签页。"""
import io
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)

# 让脚本无论从哪个目录运行都能 import tools._harness 与 agent.*
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools._harness import make_tasker

ctrl, tasker, hwnd = make_tasker()

from agent.panels.budget import BudgetPanel

panel = BudgetPanel(ctrl, tasker, hwnd=hwnd)

# ── 概览 ──
print("=== 预算概览 ===")
overview = panel.read_overview(method="sidebar")
if overview:
    print(f"  周收支: {overview.weekly_balance}")
    print(f"  收入明细 ({len(overview.revenue_items)}):")
    for item in overview.revenue_items:
        print(f"    {item.name}  {item.amount}")
    print(f"  支出明细 ({len(overview.expense_items)}):")
    for item in overview.expense_items:
        print(f"    {item.name}  {item.amount}")

# ── 地区（按赋税排序）──
print("\n=== 地区标签页（按赋税排序）===")
states = panel.read_states(method="sidebar", sort_by="taxes")
if states:
    print(f"  地区 ({len(states.states)}):")
    for s in states.states:
        print(f"    {s.name}  工资={s.wages}  支出={s.expenses}  赋税={s.taxes}")

# ── 资产 ──
print("\n=== 资产标签页 ===")
assets = panel.read_assets(method="sidebar")
if assets:
    print(f"  黄金储备: {assets.gold_reserves}")
    print(f"  投资池: {assets.investment_pool} (变化: {assets.investment_pool_change})")
    print(f"  本金: {assets.principal}")
    print(f"  最大信贷: {assets.max_credit}")
    print(f"  剩余额度: {assets.remaining_credit}")
    print(f"  利率: {assets.interest_rate}")

print("\n完成。")
