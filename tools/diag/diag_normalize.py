#!/usr/bin/env python3
"""测试建筑名规范化对开发类建筑名的输出。"""
import io
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from agent.panels.state_panel import StatePanel

tests = [
    "征兵中心", "港口", "发电", "大学", "政府行政机构", "建造部门",
    "摩天大楼", "海军部门", "海防要塞", "铁路", "留汉网", "贸易中心",
    "兵营", "自给牧场", "加啡种植园", "渔业码头", "伐木营地",
    "城镇中心", "庄园宅邸", "水稻农场", "畜牧场", "咖啡种植园",
    "糖料作物种植园", "香蕉种植园",
]
for t in tests:
    norm = StatePanel._normalize_building_name(t)
    flag = "" if norm == t else "  <== 改"
    print(f"{t!r:16} -> {norm!r}{flag}")
