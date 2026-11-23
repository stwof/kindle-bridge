# -*- coding: utf-8 -*-
"""UI 组件库回归：Dialog 骨架、表单行、标题/说明等组件行为正确。"""
from __future__ import annotations

import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import theme                       # noqa: E402
from desktop.ui import components as c          # noqa: E402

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
    print("UI 组件库")
    print("=" * 62)
    root = tk.Tk()
    root.geometry("900x700+100+100")
    root.update_idletasks()

    # Dialog 骨架：标题/尺寸/模态关系/底色一致
    dlg = c.Dialog(root, "测试弹窗", 480, 320)
    chk(dlg.title() == "测试弹窗", "Dialog 标题正确")
    chk(str(dlg.transient()) == str(root), "Dialog transient 指向主窗")
    chk(dlg.cget("bg").lower() == theme.BG.lower(), "Dialog 底色用主题 token")
    chk(dlg.resizable(), "Dialog 默认可缩放")
    fixed = c.Dialog(root, "固定窗", 300, 200, resizable=False, bg=theme.CARD)
    chk(fixed.resizable() == (False, False), "Dialog 可关闭缩放")
    chk(fixed.cget("bg").lower() == theme.CARD.lower(), "Dialog 可覆盖底色")

    # note / body / actions：都是 Dialog 的直接子控件，布局管理器为 pack
    note = dlg.note("说明文字")
    chk(note.winfo_manager() == "pack", "Dialog.note 已 pack")
    chk(note.cget("fg").lower() == theme.MUTED.lower(), "说明文字用次要色")
    body = dlg.body()
    chk(body.winfo_manager() == "pack", "Dialog.body 已 pack")
    bar = dlg.actions()
    chk(bar.winfo_manager() == "pack", "Dialog.actions 已 pack")

    # heading / note / status_label
    h = c.heading(root, "标题", bg=theme.CARD)
    chk(h.cget("text") == "标题", "heading 文案正确")
    chk(h.cget("fg").lower() == theme.TEXT.lower(), "heading 用主文字色")
    n = c.note(root, "提示")
    chk(n.cget("wraplength") == 520, "note 默认换行宽度合理")

    var = tk.StringVar(value="运行中")
    s = c.status_label(root, var)
    chk(bool(s.cget("textvariable")), "status_label 绑定了文字变量")
    var.set("已停止")
    root.update_idletasks()
    chk(s.cget("text") == "已停止", "status_label 随变量刷新")

    # form_row：标签 + 控件工厂
    made = {}

    def factory(parent):
        made["parent"] = parent
        return tk.Entry(parent)

    row, control = c.form_row(root, "格式：", factory)
    chk(made["parent"] is row, "form_row 把父容器传给控件工厂")
    chk(isinstance(control, tk.Entry), "form_row 返回控件本身")
    chk(row.winfo_children()[0].cget("text") == "格式：", "form_row 标签正确")

    # toolbar：纯容器，调用方可继续 pack 按钮
    tb = c.toolbar(root)
    btn = tk.Button(tb, text="按钮")
    btn.pack(side="left")
    chk(btn.winfo_manager() == "pack", "toolbar 可作为按钮容器")

    # 既有组件未回归
    box, tv = c.make_tree(root, ["A", "B"], [100, 100])
    c.set_tree(tv, [(1, 2), (3, 4)])
    chk(len(tv.get_children()) == 2, "make_tree/set_tree 仍正常")
    c.clear_tree(tv)
    chk(len(tv.get_children()) == 0, "clear_tree 仍正常")

    fixed.destroy()
    dlg.destroy()
    root.destroy()
    print(f"结果：{PASS} 通过 / {FAIL} 失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
