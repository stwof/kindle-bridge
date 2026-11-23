# -*- coding: utf-8 -*-
"""界面缩放回归：apply_scale 的默认值、显式值、auto 与边界钳制。"""
from __future__ import annotations

import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import theme  # noqa: E402

PASS = 0
FAIL = 0


def chk(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [OK] {msg}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg}")


def main() -> int:
    print("=" * 62)
    print("界面缩放（DPI）")
    print("=" * 62)
    root = tk.Tk()

    # 默认 1.0：保证视觉回归基线不变
    chk(theme.apply_scale(root, 1.0) == 1.0, "默认 100% 缩放为 1.0")
    # tk 对 scaling 有微小内部精度偏差（实测 1.0001），用容差比较
    chk(abs(float(root.tk.call("tk", "scaling")) - 1.0) < 0.01,
        "tk scaling 实际写入约 1.0")

    # 显式值与钳制
    chk(theme.apply_scale(root, 1.25) == 1.25, "显式 125% 生效")
    chk(theme.apply_scale(root, 0.9) == 0.9, "下限 90% 生效")
    chk(theme.apply_scale(root, 1.5) == 1.5, "上限 150% 生效")
    chk(theme.apply_scale(root, 0.1) == theme.SCALE_MIN, "低于下限被钳制")
    chk(theme.apply_scale(root, 5.0) == theme.SCALE_MAX, "超过上限被钳制")

    # 非法输入回退默认
    chk(theme.apply_scale(root, "abc") == 1.0, "非法字符串回退默认")
    chk(theme.apply_scale(root, None) == 1.0, "None 回退默认")

    # auto：跟随系统 DPI，但钳制在区间内
    got = theme.apply_scale(root, "auto")
    chk(theme.SCALE_MIN <= got <= theme.SCALE_MAX, f"auto 结果落在区间内（{got}）")
    chk(abs(float(root.tk.call("tk", "scaling")) - got) < 0.01,
        "auto 把结果写回 tk scaling")

    # 注：theme.setup 依赖 ttkbootstrap Window，不在裸 Tk 单测里调用；
    # setup 固定默认 1.0、shell 读偏好后再 apply_scale 的顺序由代码保证，
    # 视觉回归 11/11 是这道顺序不被破坏的实际验证。

    root.destroy()
    print(f"结果：{PASS} 通过 / {FAIL} 失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
