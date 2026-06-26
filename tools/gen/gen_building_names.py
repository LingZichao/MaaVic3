#!/usr/bin/env python3
"""从游戏 localization 提取建筑中文名 → 生成规范化映射表。

输出 agent/building_names.py，含 BUILDING_NAMES（key→中文名）和
CANONICAL_NAMES（所有中文名集合），供 state_panel OCR 模糊匹配用。
"""
import io
import re
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)

LOC_DIR = Path(r"E:\SteamLibrary\steamapps\common\Victoria 3\game\localization\simp_chinese")
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

names: dict[str, str] = {}
pat = re.compile(r'^\s*(building_[a-z0-9_]+):\d*\s*"([^"]+)"', re.M)

for fname in ("buildings_l_simp_chinese.yml", "american_buildings_l_simp_chinese.yml"):
    fpath = LOC_DIR / fname
    if not fpath.exists():
        continue
    text = fpath.read_text(encoding="utf-8-sig")
    for key, val in pat.findall(text):
        # 跳过含格式标记/变量的名称
        if "[" in val or "$" in val or "#" in val:
            continue
        names[key] = val

print(f"提取到 {len(names)} 个建筑名")
for k, v in list(names.items())[:20]:
    print(f"  {k} = {v}")

# 生成 agent/building_names.py
out = PROJECT_ROOT / "agent" / "building_names.py"
lines = [
    '"""建筑中文名表（从游戏 localization/simp_chinese 自动提取）。',
    "",
    "由 tools/gen_building_names.py 生成，请勿手改。",
    "用于 state_panel OCR 结果的模糊规范化。",
    '"""',
    "from __future__ import annotations",
    "",
    "BUILDING_NAMES: dict[str, str] = {",
]
for k, v in sorted(names.items()):
    lines.append(f'    {k!r}: {v!r},')
lines.append("}")
lines.append("")
lines.append("# 所有规范中文名（去重，按长度降序便于最长匹配）")
lines.append("CANONICAL_NAMES: list[str] = sorted(")
lines.append("    set(BUILDING_NAMES.values()), key=len, reverse=True")
lines.append(")")
lines.append("")

out.write_text("\n".join(lines), encoding="utf-8")
print(f"\n已写入 {out}")
