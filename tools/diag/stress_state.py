#!/usr/bin/env python3
"""地区 tooltip 中等规模随机统计测试。

目的：用统计数据量化 ROI 检测成功率和字段提取稳定性。

流程：
  1. 打开预算面板地区 tab
  2. 滚动采样多个不同地区（含滚动后的地区，增加多样性）
  3. 随机抽取 N 个地区，每个重复 K 次捕获
  4. 统计：
     - ROI 检测成功率（capture 返回非 None 且 ocr_raw 非空）
     - 各字段提取成功率（name/type/incorporation/urbanization/gdp/tax/
       population/sol/jobseekers/qualifications）
     - 同一地区多次捕获的字段一致性（众数占比）
"""
import io
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import cv2
from maa.controller import Win32Controller
from maa.define import MaaWin32InputMethodEnum as IM
from maa.define import MaaWin32ScreencapMethodEnum as SC
from maa.pipeline import JOCR, JRecognitionType
from maa.resource import Resource
from maa.tasker import Tasker
from maa.toolkit import Toolkit

from agent.core.scroll import WHEEL_DELTA, ScrollReader, post_mouse_wheel
from agent.panels.budget import BudgetPanel
from agent.panels.state import StateTooltipReader

# ── 可调参数 ──
N_STATES = 8       # 抽样地区数
K_REPEAT = 3       # 每地区重复捕获次数
SEED = 42

random.seed(SEED)

Toolkit.init_option(str(PROJECT_ROOT), {"logging": False})
wins = Toolkit.find_desktop_windows()
win = [w for w in wins if "victoria 3" in (w.window_name or "").lower()][0]
ctrl = Win32Controller(win.hwnd, SC.Background, IM.SendMessageWithCursorPos, IM.PostMessage)
ctrl.post_connection().wait()
res = Resource()
res.post_bundle(str(PROJECT_ROOT / "assets" / "resource")).wait()
tasker = Tasker()
tasker.bind(res, ctrl)

panel = BudgetPanel(ctrl, tasker, hwnd=win.hwnd)
reader = StateTooltipReader(ctrl, tasker, hwnd=win.hwnd)
s = ScrollReader._OCR_SCALE


def ocr_state_names():
    """OCR 当前可见的地区名（左列 x<150）。返回 [(text, click_x, click_y), ...]"""
    ctrl.post_screencap().wait()
    img = ctrl.cached_image.copy()
    img_up = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    roi = (panel.PANEL_X, 240, panel.PANEL_W, 480)
    x, y, w, h = roi
    job = tasker.post_recognition(
        JRecognitionType.OCR,
        JOCR(roi=(int(x*s), int(y*s), int(w*s), int(h*s)), order_by="Vertical"),
        img_up,
    )
    job.wait()
    detail = job.get()
    raw = []
    if detail and detail.node_id_list:
        for nid in detail.node_id_list:
            node = tasker.get_node_detail(nid)
            if node and node.recognition:
                for r in node.recognition.all_results or []:
                    box = [int(v/s) for v in r.box] if r.box else None
                    raw.append({"text": r.text, "box": box})
    out = []
    for it in raw:
        b = it.get("box")
        if b and b[0] < 150 and b[1] > 245 and len(it["text"]) >= 2:
            cx = b[0] + 5
            cy = b[1] + b[3] // 2
            out.append((it["text"], cx, cy))
    return out


print("打开预算面板...")
panel.open(method="sidebar")
panel.switch_to_tab(2)
time.sleep(0.5)

# ── 采样不同地区：当前可见 + 滚动 2 次各采一批 ──
print("采样可见地区（含滚动）...")
panel._park_mouse(*panel.SCROLLBAR_POS)
samples = {}  # name -> (cx, cy)  去重
for it in ocr_state_names():
    samples.setdefault(it[0], (it[1], it[2]))

# 滚动一次再采（位置会变，重新 OCR）
for _ in range(3):
    post_mouse_wheel(win.hwnd, panel.SCROLLBAR_POS[0], panel.SCROLLBAR_POS[1], -WHEEL_DELTA)
    time.sleep(0.05)
time.sleep(0.8)
panel._park_mouse(*panel.SCROLLBAR_POS)
for it in ocr_state_names():
    samples.setdefault(it[0], (it[1], it[2]))

# 滚回顶部
for _ in range(6):
    post_mouse_wheel(win.hwnd, panel.SCROLLBAR_POS[0], panel.SCROLLBAR_POS[1], WHEEL_DELTA)
    time.sleep(0.03)
time.sleep(0.8)

print(f"采样到 {len(samples)} 个不同地区名")

# 注意：滚动后坐标失效，只用顶部可见地区的当前坐标做捕获
# 重新 OCR 顶部可见地区，用这批做测试（坐标有效）
panel._park_mouse(*panel.SCROLLBAR_POS)
visible = ocr_state_names()
print(f"顶部可见地区 {len(visible)} 个，将从中随机抽 {N_STATES} 个\n")

if len(visible) < N_STATES:
    chosen = visible
else:
    chosen = random.sample(visible, N_STATES)

# ── 字段提取检查表 ──
FIELDS = [
    ("name", lambda i: bool(i.name)),
    ("type", lambda i: bool(i.type)),
    ("incorporation", lambda i: bool(i.incorporation)),
    ("owner", lambda i: bool(i.owner)),
    ("urbanization", lambda i: bool(i.urbanization)),
    ("market_access", lambda i: bool(i.market_access)),
    ("gdp", lambda i: bool(i.gdp)),
    ("gdp_pct", lambda i: bool(i.gdp_percentage)),
    ("tax_revenue", lambda i: bool(i.tax_revenue)),
    ("population", lambda i: bool(i.population)),
    ("sol_value", lambda i: bool(i.sol_value)),
    ("jobseekers", lambda i: bool(i.jobseekers)),
    ("peasants", lambda i: bool(i.peasants)),
    ("unemployed", lambda i: bool(i.unemployed)),
    ("qualifications", lambda i: i.has_qualifications is not None),
    ("traits", lambda i: len(i.traits) > 0),
]

# 统计累加器
total_attempts = 0
roi_success = 0           # ocr_raw 非空
field_hits = Counter()    # 字段提取成功次数（仅在 roi_success 上统计）
# 一致性：同一地区多次捕获，记录关键字段值
consistency = defaultdict(lambda: defaultdict(Counter))  # state_idx -> field -> Counter(value)

KEY_FIELDS_FOR_CONSISTENCY = [
    "name", "type", "urbanization", "gdp", "tax_revenue",
    "population", "sol_value", "jobseekers",
]

print("=" * 64)
print(f"开始测试：{len(chosen)} 个地区 × {K_REPEAT} 次 = {len(chosen)*K_REPEAT} 次捕获")
print("=" * 64)

for sidx, (name, cx, cy) in enumerate(chosen):
    print(f"\n[地区 {sidx+1}/{len(chosen)}] {name!r} @({cx},{cy})")
    for k in range(K_REPEAT):
        total_attempts += 1
        info = reader.capture_at(cx, cy, name=name)
        ok = info is not None and len(info.ocr_raw) >= 10
        if ok:
            roi_success += 1
            for fname, check in FIELDS:
                if check(info):
                    field_hits[fname] += 1
            # 记录一致性
            for cf in KEY_FIELDS_FOR_CONSISTENCY:
                val = getattr(info, cf)
                consistency[sidx][cf][str(val)] += 1
            print(f"  [{k+1}] OK  名称={info.name!r} 城镇化={info.urbanization} "
                  f"GDP={info.gdp} 税={info.tax_revenue} 人口={info.population}")
        else:
            n = 0 if info is None else len(info.ocr_raw)
            print(f"  [{k+1}] FAIL (ocr_raw={n})")
        # 充分关闭
        reader._capturer._dismiss_tooltip()
        time.sleep(1.0)

panel.close()

# ── 统计报告 ──
print("\n" + "=" * 64)
print("统计报告")
print("=" * 64)
print(f"\n总捕获次数: {total_attempts}")
print(f"ROI 检测成功: {roi_success}/{total_attempts} "
      f"= {100*roi_success/total_attempts:.1f}%")

print(f"\n字段提取成功率（基于 {roi_success} 次成功捕获）:")
for fname, _ in FIELDS:
    hits = field_hits[fname]
    rate = 100 * hits / roi_success if roi_success else 0
    bar = "█" * int(rate / 5)
    print(f"  {fname:16s} {hits:3d}/{roi_success:<3d} {rate:5.1f}%  {bar}")

# 一致性：每个地区每个关键字段，众数占比
print(f"\n字段一致性（同地区多次捕获的众数占比，越接近 100% 越稳定）:")
field_consistency = defaultdict(list)
for sidx, fields in consistency.items():
    for cf, counter in fields.items():
        total = sum(counter.values())
        if total >= 2:  # 至少 2 次才有一致性意义
            mode_count = counter.most_common(1)[0][1]
            field_consistency[cf].append(mode_count / total)
for cf in KEY_FIELDS_FOR_CONSISTENCY:
    vals = field_consistency.get(cf, [])
    if vals:
        avg = 100 * statistics.mean(vals)
        print(f"  {cf:16s} 平均众数占比 {avg:5.1f}%  (基于 {len(vals)} 个地区)")
    else:
        print(f"  {cf:16s} 数据不足")

print("\n完成。")
