# -*- coding: utf-8 -*-
"""跨页面复用的界面组件：表格、文本、列宽自适应。"""
from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from desktop import theme


def make_tree(parent, columns: list[str], widths: list[int], selectmode="extended",
              height=12, style: str | None = None, stretch_all: bool = False):
    box = tk.Frame(parent, bg=theme.BG)
    kw = {"style": style} if style else {}
    tv = ttk.Treeview(box, columns=columns, show="headings",
                      selectmode=selectmode, height=height, **kw)
    # 同 theme.card：ttkbootstrap 构造时会把 style 覆盖回 "Treeview"，
    # 显式改回后 Reader.Treeview 的 fieldbackground 才会生效（否则少行时露白底）。
    if style:
        try:
            tv.configure(style=style)
        except Exception:  # noqa: BLE001
            pass
    for col, width in zip(columns, widths):
        tv.heading(col, text=col)
        # 窄侧栏里让所有列按权重伸展，避免「总列宽 > 面板宽」把末列裁掉
        tv.column(col, width=width, minwidth=32, anchor="w",
                  stretch=stretch_all or col == columns[0])
    sb = ttk.Scrollbar(box, orient="vertical", command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    tv.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return box, tv


def clear_tree(tv: ttk.Treeview) -> None:
    for i in tv.get_children():
        tv.delete(i)


def set_tree(tv: ttk.Treeview, rows: list[tuple], tags: dict[int, str] | None = None,
             palette: dict | None = None) -> None:
    """填充表格；palette 指定斑马纹/文字色，供深色主题复用。"""
    clear_tree(tv)
    for i, row in enumerate(rows):
        tag = "even" if i % 2 == 0 else "odd"
        if tags and i in tags:
            tag = tags[i]
        tv.insert("", "end", values=row, tags=(tag,))
    pal = palette or {}
    even = pal.get("even", "#FFFFFF")
    odd = pal.get("odd", "#F8FAFC")
    fg = pal.get("fg")
    for tag, bg in (("even", even), ("odd", odd)):
        opts = {"background": bg}
        if fg:
            opts["foreground"] = fg
        tv.tag_configure(tag, **opts)
    if "ok" in pal:
        tv.tag_configure("ok", foreground=pal["ok"])


def fit_columns(tv: ttk.Treeview, columns: list[str], ratios: list[float]) -> None:
    """按可见容器宽度重算列宽：侧栏变窄时也不会把「进度」列挤出去。

    坑：Treeview 自身宽度包含滚动条/边框，可能大于左侧面板；若按 100%
    比例分配，三列总和会超出面板几像素，最右列被裁。这里以父容器为基准
    并留出内边距余量，同时把 ratios 归一化，保证总和恒定小于可用宽度。
    """
    try:
        width = tv.winfo_width()
        parent = tv.master.winfo_width()
        if parent > 120:
            width = min(width, parent)
    except Exception:  # noqa: BLE001
        return
    if width < 120:
        return
    avail = max(120, width - 16)
    total = sum(ratios) or 1.0
    for col, ratio in zip(columns, ratios):
        tv.column(col, width=max(28, int(avail * ratio / total)))


def make_text(parent, height=8, wrap="word", readonly=False):
    box = tk.Frame(parent, bg=theme.BG)
    txt = tk.Text(box, height=height, wrap=wrap, bd=0, relief="flat",
                  bg=theme.CARD, fg=theme.TEXT, font=theme.font(10),
                  padx=12, pady=10, undo=not readonly)
    sb = ttk.Scrollbar(box, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=sb.set)
    txt.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    if readonly:
        txt.configure(state="disabled")
    return box, txt


def log(txt: tk.Text, message: str) -> None:
    try:
        txt.configure(state="normal")
        txt.insert("end", f"• {message}\n")
        txt.see("end")
        txt.configure(state="disabled")
    except tk.TclError:
        pass


def toggle_empty(box, has_data: bool) -> None:
    """统一空状态显隐：有数据隐藏，无数据居中覆盖在列表区域。"""
    if box is None:
        return
    try:
        if has_data:
            box.place_forget()
        else:
            box.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.82)
            box.lift()
    except tk.TclError:
        pass
