#!/usr/bin/env python3
"""MaaVic3 阶段0 · 环境验证

验证 MaaFramework 在 Victoria 3 上的截图 / 点击链路是否可用。

用法:
    python tools/verify_env.py                 # 截图测试 + 交互式点击测试
    python tools/verify_env.py --no-click      # 仅截图测试
    python tools/verify_env.py --click-x 960 --click-y 540

前置: Victoria 3 已启动（窗口存在即可做截图测试；点击测试需游戏在主菜单）。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from maa.controller import Win32Controller
from maa.define import MaaWin32InputMethodEnum as IM
from maa.define import MaaWin32ScreencapMethodEnum as SC
from maa.toolkit import Toolkit

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = PROJECT_ROOT / "debug" / "env_check"
OUT_DIR.mkdir(parents=True, exist_ok=True)

TITLE_KEYWORD = "victoria 3"


@dataclass
class ScreencapReport:
    method: str
    connected: bool
    conn_ms: float = 0.0
    cap_ms: float = 0.0
    resolution: list[int] = field(default_factory=list)
    image: dict[str, Any] = field(default_factory=dict)
    saved: str = ""


def analyze(img: np.ndarray | None) -> dict[str, Any]:
    """分析截图有效性：非空、非全黑、非全同色。"""
    if img is None or not isinstance(img, np.ndarray) or img.size == 0:
        return {"valid": False, "reason": "empty"}
    h, w = img.shape[:2]
    ch = img.shape[2] if img.ndim == 3 else 1
    mean = float(img.mean())
    std = float(img.std())
    return {
        "valid": mean > 5.0 and std > 5.0,
        "size": [w, h, ch],
        "mean": round(mean, 2),
        "std": round(std, 2),
    }


def find_vic3() -> tuple[list, list]:
    all_w = Toolkit.find_desktop_windows()
    cand = [w for w in all_w if TITLE_KEYWORD in (w.window_name or "").lower()]
    return all_w, cand


def test_screencap(hwnd, method_val: int, name: str) -> ScreencapReport:
    print(f"\n=== 截图测试: {name} (bit={method_val}) ===")
    rep = ScreencapReport(method=name, connected=False)
    # 截图测试阶段用 Seize 输入方式（最兼容，不干扰）
    ctrl = Win32Controller(
        hwnd,
        screencap_method=method_val,
        mouse_method=IM.Seize,
        keyboard_method=IM.Seize,
    )
    try:
        t0 = time.perf_counter()
        ctrl.post_connection().wait()
        rep.conn_ms = (time.perf_counter() - t0) * 1000
        rep.connected = ctrl.connected
        print(f"  连接: {'OK' if rep.connected else 'FAIL'} ({rep.conn_ms:.0f} ms)")
        if not rep.connected:
            return rep
        # 首帧（含初始化开销，丢弃）
        ctrl.post_screencap().wait().get()
        # 计时帧
        t0 = time.perf_counter()
        job = ctrl.post_screencap()
        job.wait()
        img = job.get()
        rep.cap_ms = (time.perf_counter() - t0) * 1000
        rep.resolution = list(ctrl.resolution)
        rep.image = analyze(img)
        if rep.image.get("valid"):
            fpath = OUT_DIR / f"screencap_{name}.png"
            cv2.imwrite(str(fpath), img)
            rep.saved = str(fpath)
        print(f"  耗时: {rep.cap_ms:.0f} ms | 原始分辨率: {rep.resolution}")
        print(f"  图像分析: {rep.image}")
        if rep.saved:
            print(f"  已保存: {rep.saved}")
    finally:
        del ctrl
        time.sleep(0.3)  # 等待控制器释放窗口资源
    return rep


def test_click(hwnd, x: int, y: int) -> dict[str, Any]:
    print(f"\n=== 点击测试: SendMessageWithCursorPos @ ({x},{y}) ===")
    out: dict[str, Any] = {"method": "SendMessageWithCursorPos", "x": x, "y": y}
    ctrl = Win32Controller(
        hwnd,
        screencap_method=SC.Background,
        mouse_method=IM.SendMessageWithCursorPos,
        keyboard_method=IM.PostMessage,
    )
    try:
        ctrl.post_connection().wait()
        out["connected"] = ctrl.connected
        if not ctrl.connected:
            print("  连接失败，跳过点击")
            return out
        # 点击前截图
        ctrl.post_screencap().wait()
        before = ctrl.cached_image
        cv2.imwrite(str(OUT_DIR / "click_before.png"), before)
        # 执行点击
        t0 = time.perf_counter()
        click_job = ctrl.post_click(x, y)
        click_job.wait()
        out["click_succeeded"] = click_job.succeeded
        out["click_ms"] = (time.perf_counter() - t0) * 1000
        print(f"  click job: {'OK' if click_job.succeeded else 'FAIL'} ({out['click_ms']:.0f} ms)")
        time.sleep(0.6)  # 等待 UI 响应
        ctrl.post_screencap().wait()
        after = ctrl.cached_image
        cv2.imwrite(str(OUT_DIR / "click_after.png"), after)
        # 前后差异
        if before.shape == after.shape:
            diff = cv2.absdiff(before, after)
            out["diff_mean"] = round(float(diff.mean()), 2)
            print(f"  前后差异 mean: {out['diff_mean']}（>0 说明画面有变化）")
        out["saved_before"] = str(OUT_DIR / "click_before.png")
        out["saved_after"] = str(OUT_DIR / "click_after.png")
    finally:
        del ctrl
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="MaaVic3 阶段0 环境验证")
    ap.add_argument("--no-click", action="store_true", help="跳过点击测试")
    ap.add_argument("--yes", action="store_true", help="跳过点击前交互确认（非交互模式）")
    ap.add_argument("--click-x", type=int, default=None)
    ap.add_argument("--click-y", type=int, default=None)
    args = ap.parse_args()

    print("MaaVic3 阶段0 · 环境验证")
    print(f"输出目录: {OUT_DIR}")

    # 初始化全局配置（日志输出到 {PROJECT_ROOT}/debug/）
    Toolkit.init_option(str(PROJECT_ROOT), {"logging": True})
    print("Toolkit 初始化完成")

    # 查找 Victoria 3 窗口
    all_w, cand = find_vic3()
    print(f"\n桌面窗口总数: {len(all_w)}")
    print(f"Victoria 3 候选窗口: {len(cand)}")
    if not cand:
        print("\n[警告] 未找到 Victoria 3 窗口！请确认游戏已启动。")
        print("当前所有可见窗口（前 30）：")
        for w in all_w[:30]:
            t = (w.window_name or "")[:45]
            c = (w.class_name or "")[:25]
            print(f"  hwnd={w.hwnd!r:<12} class={c:<25} title={t}")
        (OUT_DIR / "windows.json").write_text(
            json.dumps(
                [{"hwnd": str(w.hwnd), "class": w.class_name, "title": w.window_name} for w in all_w],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"\n完整窗口列表已保存: {OUT_DIR / 'windows.json'}")
        sys.exit(1)

    target = cand[0]
    print(f"选定窗口: hwnd={target.hwnd!r} class={target.class_name} title={target.window_name}")

    report: dict[str, Any] = {
        "window": {"hwnd": str(target.hwnd), "class": target.class_name, "title": target.window_name},
        "screencap": [],
    }

    # 截图测试：FramePool / PrintWindow / Background(组合)
    for val, name in [
        (SC.FramePool, "FramePool"),
        (SC.PrintWindow, "PrintWindow"),
        (SC.Background, "Background_FP_PW"),
    ]:
        try:
            report["screencap"].append(asdict(test_screencap(target.hwnd, val, name)))
        except Exception as e:
            print(f"  [异常] {name}: {e}")
            report["screencap"].append({"method": name, "error": str(e)})

    # 点击测试
    if not args.no_click:
        # 从截图结果推断分辨率以确定默认点击坐标（窗口中心）
        w, h = 1920, 1080
        for s in report["screencap"]:
            r = s.get("resolution")
            if r and len(r) >= 2 and r[0]:
                w, h = r[0], r[1]
                break
        cx = args.click_x if args.click_x is not None else w // 2
        cy = args.click_y if args.click_y is not None else h // 2
        print(f"\n即将点击 ({cx},{cy})。请确保游戏在主菜单，避免误操作。")
        if not args.yes:
            try:
                input("按回车执行点击测试，或 Ctrl+C 取消 ... ")
            except KeyboardInterrupt:
                print("\n已跳过点击测试")
                report["click"] = {"skipped": True}
            else:
                try:
                    report["click"] = test_click(target.hwnd, cx, cy)
                except Exception as e:
                    print(f"  [异常] 点击测试: {e}")
                    report["click"] = {"error": str(e)}
        else:
            try:
                report["click"] = test_click(target.hwnd, cx, cy)
            except Exception as e:
                print(f"  [异常] 点击测试: {e}")
                report["click"] = {"error": str(e)}
    else:
        print("\n已跳过点击测试 (--no-click)")

    # 写报告
    rpath = OUT_DIR / "report.json"
    rpath.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n报告已保存: {rpath}")

    # 汇总
    print("\n" + "=" * 60)
    print("阶段0 验证汇总")
    print("=" * 60)
    for s in report["screencap"]:
        if "error" in s:
            print(f"  截图[{s['method']}]: 异常 - {s['error']}")
            continue
        ok = s.get("image", {}).get("valid")
        print(
            f"  截图[{s['method']}]: {'可用' if ok else '不可用'} | "
            f"{s.get('cap_ms', 0):.0f} ms | 分辨率 {s.get('resolution')}"
        )
    if "click" in report:
        c = report["click"]
        if "error" in c:
            print(f"  点击: 异常 - {c['error']}")
        else:
            print(
                f"  点击[SendMessageWithCursorPos]: "
                f"{'job成功' if c.get('click_succeeded') else 'job失败'} | "
                f"前后差异 {c.get('diff_mean', 'N/A')}"
            )
    print("=" * 60)


if __name__ == "__main__":
    main()
