# -*- coding: utf-8 -*-
"""深色阅读主题的可读性回归：高亮行/标签页/分段控件对比度 + 低亮度下限。

背景：目录「当前章节」曾用固定品牌靛蓝 PRIMARY 压在深色选中底上，
对比度只有 ~1.4:1（深蓝字压深蓝底），肉眼几乎看不清；低亮度 0.55 时
正文被等比压暗也逼近 WCAG AA 下限。本测试锁死这些修复不被回退。
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.getcwd())

from desktop import theme
from desktop import ui as ui_mod
from desktop.ui import DesktopApp

PASS = FAIL = 0


def chk(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [OK] {msg}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg}")


def lum(color: str) -> float:
    h = str(color).lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def ratio(a: str, b: str) -> float:
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return round((hi + 0.05) / (lo + 0.05), 2)


def main() -> int:
    global PASS, FAIL
    print("=" * 62)
    print("深色阅读主题可读性（对比度 / 低亮度）")
    print("=" * 62)

    # ---- 1. readable_fg 辅助函数 ----
    print("\n[1] readable_fg 按背景亮度切换强调前景")
    for mode in ("dark", "black"):
        pal = theme.READER_THEMES[mode]
        sel_fg = theme.readable_fg(pal["sel"])
        r = ratio(sel_fg, pal["sel"])
        chk(r >= 4.5, f"{mode} 选中底高亮字对比度 {r}:1 (>=4.5)")
        chk(sel_fg != theme.PRIMARY, f"{mode} 不再用暗靛蓝 PRIMARY")
    for mode in ("light", "sepia", "gray", "green"):
        pal = theme.READER_THEMES[mode]
        chk(theme.readable_fg(pal["sel"]) == theme.PRIMARY,
            f"{mode} 浅底仍用品牌 PRIMARY")

    # ---- 2. 真实控件：目录高亮行 / 标签页 / 分段控件 ----
    print("\n[2] 真实控件在夜间模式下的高亮对比度")
    td = tempfile.mkdtemp()
    old = ui_mod.PREFS_PATH
    p = os.path.join(td, "p.json")
    open(p, "w", encoding="utf8").write('{"reader_theme":"dark"}')
    ui_mod.PREFS_PATH = p
    app = DesktopApp()
    app.tasks.path = os.path.join(td, "tasks.json")
    app.update()
    time.sleep(0.2)
    app.update()
    r = app.sections["reader"]
    app.show("reader")
    app.update()

    pal = r._tree_palette()
    cur_fg = r.toc_tree.tag_configure("current", "foreground")
    cur_bg = r.toc_tree.tag_configure("current", "background")
    rr = ratio(cur_fg, cur_bg)
    print(f"  目录高亮行 fg={cur_fg} bg={cur_bg} = {rr}:1")
    chk(rr >= 4.5, f"目录「当前章节」高亮行对比度 {rr}:1 (>=4.5)")

    tab_fg = app.kb_style.lookup("Reader.TNotebook.Tab", "foreground",
                                 state=["selected"])
    tab_bg = app.kb_style.lookup("Reader.TNotebook.Tab", "background",
                                 state=["selected"])
    rt = ratio(tab_fg, tab_bg)
    print(f"  标签页选中 fg={tab_fg} bg={tab_bg} = {rt}:1")
    chk(rt >= 4.5, f"标签页选中态对比度 {rt}:1 (>=4.5)")

    # ---- 3. 低亮度文字保护 ----
    print("\n[3] 最低亮度(0.55)正文对比度")
    r.brightness = 0.55
    r.apply_theme()
    app.update()
    fg = str(r.reader_text.cget("fg"))
    bg = str(r.reader_text.cget("bg"))
    rdim = ratio(fg, bg)
    print(f"  正文 fg={fg} bg={bg} = {rdim}:1")
    chk(rdim >= 4.5, f"最低亮度正文对比度 {rdim}:1 (>=4.5)")
    chk(r._text_brightness() == 0.68, "文字亮度下限锁定为 0.68")

    # 默认亮度不受影响
    r.brightness = 1.0
    r.apply_theme()
    app.update()
    chk(r.reader_text.cget("bg") == theme.READER_THEMES["dark"]["bg"],
        "默认亮度背景未变（视觉基线稳定）")

    print(f"\n结果：{PASS} 通过 / {FAIL} 失败")
    app.destroy()
    ui_mod.PREFS_PATH = old
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
