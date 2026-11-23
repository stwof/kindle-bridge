# -*- coding: utf-8 -*-
"""响应式缩放回归：系统 DPI 捕获、像素几何、即时重排与窄屏断点。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import tkinter as tk
from tkinter import font as tkfont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import i18n  # noqa: E402
from desktop import theme  # noqa: E402
from desktop import ui as ui_mod  # noqa: E402
from desktop.ui import DesktopApp  # noqa: E402
from desktop.ui.components import Dialog  # noqa: E402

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


def pump(app, seconds: float = 0.08) -> None:
    app.update()
    time.sleep(seconds)
    app.update()


def main() -> int:
    print("=" * 62)
    print("响应式缩放与界面适配")
    print("=" * 62)

    # 1. auto 必须读「窗口创建时」的系统 DPI，而不是被上一次 apply_scale 改过的值。
    root = tk.Tk()
    root.withdraw()
    root.tk.call("tk", "scaling", 1.0)
    root.kb_system_scale = 1.25
    got = theme.apply_scale(root, "auto")
    chk(abs(got - 1.25) < 0.01, f"auto 使用捕获的系统 DPI（{got}）")
    chk(abs(float(root.tk.call("tk", "scaling")) - 1.25) < 0.01,
        "auto 把系统 DPI 写回 tk scaling")

    # 2. 像素几何 token 往返缩放不累积。
    chk(theme.apply_scale(root, 1.0) == 1.0 and theme.px(100) == 100,
        "100% 下 px(100)=100")
    chk(theme.apply_scale(root, 1.5) == 1.5 and theme.px(100) == 150,
        "150% 下 px(100)=150")
    chk(theme.SPACE["lg"] == 18, "间距 token 随缩放重算")
    chk(theme.apply_scale(root, 1.0) == 1.0 and theme.px(100) == 100,
        "缩回 100% 后几何完全还原")
    chk(theme.SPACE["lg"] == 12, "间距 token 回到基准值")
    root.destroy()

    # 3. 真实窗口：字号、窗口、侧栏、表格行高与弹窗一起缩放。
    td = tempfile.mkdtemp()
    old_prefs = ui_mod.PREFS_PATH
    prefs_path = os.path.join(td, "prefs.json")
    open(prefs_path, "w", encoding="utf-8").write("{}")
    ui_mod.PREFS_PATH = prefs_path
    app = DesktopApp()
    pump(app)
    app.show("reader")
    pump(app)
    reader = app.sections["reader"]

    def font_px():
        f = tkfont.Font(root=app, font=reader.reader_text.cget("font"))
        return f.metrics()["ascent"] + f.metrics()["descent"]

    before_font = font_px()
    before_sidebar = app.sidebar.winfo_width()
    before_row = int(app.kb_style.lookup("Treeview", "rowheight"))
    chk(app.ui_scale == 1.0, "默认缩放为 100%（视觉基线不变）")

    app.apply_ui_scale(1.5)
    pump(app, 0.15)
    chk(app.ui_scale == 1.5, "应用 150% 后实例缩放更新")
    chk(abs(float(app.tk.call("tk", "scaling")) - 1.5) < 0.01,
        "tk scaling 实际写入 1.5")
    chk(font_px() > before_font, "已建控件的字体即时变大")
    chk(app.sidebar.winfo_width() >= before_sidebar * 1.4,
        "侧栏宽度随缩放放大")
    chk(int(app.kb_style.lookup("Treeview", "rowheight")) >= before_row * 1.4,
        "表格行高随缩放放大")
    chk(reader.left_panel.winfo_width() >= 330,
        "阅读器左栏按缩放重排")
    chk(json.load(open(prefs_path, encoding="utf-8")).get("ui_scale") == 1.5,
        "缩放偏好已持久化")

    dlg = Dialog(app, "scale test", 300, 200, resizable=False)
    dlg.update_idletasks()
    chk(dlg.winfo_width() >= 440, "弹窗尺寸按缩放放大")
    dlg.destroy()

    # 4. 窄屏按逻辑宽度触发断点，侧栏收窄且阅读器两侧栏自动隐藏。
    wide_sidebar = app.sidebar.winfo_width()
    app.geometry("1400x900")  # 150% 下逻辑宽度约 933px
    pump(app, 0.15)
    chk(app._layout_mode == "compact", "窄屏按逻辑宽度进入 compact 断点")
    chk(app.sidebar.winfo_width() < wide_sidebar, "窄屏侧栏收窄")
    chk(not reader.left_panel.winfo_ismapped(), "窄屏自动收起阅读器左栏")

    # 5. 缩回 100% 后，宽窗口能恢复三栏与原尺寸。
    app.apply_ui_scale(1.0)
    app.geometry("1360x860")
    pump(app, 0.15)
    chk(app._layout_mode == "normal", "恢复宽窗口后回到 normal 断点")
    chk(reader.left_panel.winfo_ismapped(), "阅读器左栏重新显示")
    chk(abs(reader.left_panel.winfo_width() - 230) <= 4,
        "阅读器左栏宽度回到基准值")
    chk(int(app.kb_style.lookup("Treeview", "rowheight")) == 34,
        "表格行高回到基准值")
    chk(abs(font_px() - before_font) <= 1, "字体回到基准大小")
    chk("重启" not in i18n.CATALOG["zh"]["guide.scale.saved"],
        "缩放提示不再要求重启")

    app.destroy()
    ui_mod.PREFS_PATH = old_prefs
    print(f"结果：{PASS} 通过 / {FAIL} 失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
