# -*- coding: utf-8 -*-
"""跨页面复用的界面组件：表格、文本、弹窗、表单行、按钮栏。

约定：这些组件只负责「统一的骨架与视觉」，不碰业务数据；页面仍用 declarative
的方式往里塞控件。新增组件时优先复用 theme 的语义色与字号 token，
避免页面里再出现散落的 ``tk.Label(..., bg=theme.BG, font=theme.font(9))``。
"""
from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from desktop import theme


class Dialog(tk.Toplevel):
    """标准模态弹窗骨架：标题、尺寸、居中、跟随主窗、统一底色。

    页面只需 ``body = dialog.body()`` 拿到内容区、``dialog.actions()`` 拿到底部
    按钮栏，不必每次重复 transient/configure/geometry 那几行。不会自动 grab_set
    （部分弹窗需要保持主窗可交互，如查词浮层），由调用方按需决定。
    """

    def __init__(self, master, title: str, width=560, height=420, *,
                 min_width=420, min_height=300, bg: str | None = None,
                 resizable: bool = True, **kw) -> None:
        super().__init__(master, **kw)
        self.title(title)
        self.configure(bg=bg or theme.BG)
        self.transient(master)
        self.resizable(resizable, resizable)
        # 设计稿尺寸是 100% 下的逻辑像素：150% 缩放下弹窗也要同比放大，
        # 否则「字号变大但输入框没变宽」，实测会截断标题与按钮。
        width, height = theme.px(width), theme.px(height)
        min_width, min_height = theme.px(min_width), theme.px(min_height)
        self.geometry(f"{width}x{height}")
        self.minsize(min_width, min_height)
        # 顶部一道主色细线：给弹窗明确的品牌层次，不靠加粗边框显得笨重
        tk.Frame(self, bg=theme.PRIMARY, height=theme.px(3)).pack(fill="x")
        self._center_on(master, width, height)

    def _center_on(self, master, width: int, height: int) -> None:
        """在主窗中央偏上一点出现，避免落在屏幕外（多屏/小屏常见）。"""
        try:
            master.update_idletasks()
            mx = master.winfo_x() + master.winfo_width() // 2
            my = master.winfo_y() + master.winfo_height() // 2
            x = max(0, mx - width // 2)
            y = max(0, my - height // 2)
            self.geometry(f"+{x}+{y}")
        except Exception:  # noqa: BLE001 - 无显示环境时保持默认位置
            pass

    def body(self, **kw) -> tk.Frame:
        """内容区：占满剩余空间。"""
        box = tk.Frame(self, bg=kw.pop("bg", theme.BG))
        box.pack(fill="both", expand=True, padx=kw.pop("padx", 16),
                 pady=kw.pop("pady", (12, 8)))
        return box

    def note(self, text: str, *, padx=16, pady=(12, 8)) -> tk.Label:
        """弹窗顶部的灰色说明文字（自动换行）。"""
        lbl = tk.Label(self, text=text, bg=theme.BG, fg=theme.MUTED,
                       font=theme.font(9), justify="left",
                       wraplength=theme.px(520))
        lbl.pack(fill="x", padx=padx, pady=pady)
        return lbl

    def actions(self, *, padx=16, pady=(0, 16)) -> tk.Frame:
        """底部按钮栏：左对齐主操作、右对齐关闭（调用方自行 pack 按钮）。"""
        bar = tk.Frame(self, bg=theme.BG)
        bar.pack(fill="x", padx=padx, pady=pady)
        return bar


def heading(parent, text: str, *, size: int | None = None, bold: bool = True,
            bg: str | None = None, fg: str | None = None, **kw) -> tk.Label:
    """统一标题标签，替代页面里重复的字号/颜色组合。"""
    return tk.Label(parent, text=text, bg=bg or theme.CARD, fg=fg or theme.TEXT,
                    font=theme.font(size or theme.SIZE["lg"], bold), **kw)


def note(parent, text: str, *, wraplength: int = 520,
         bg: str | None = None, **kw) -> tk.Label:
    """统一的次要说明文字。"""
    return tk.Label(parent, text=text, bg=bg or theme.BG, fg=theme.MUTED,
                    font=theme.font(9), justify="left", wraplength=wraplength, **kw)


def form_row(parent, label: str, control_factory, *, width: int = 96,
             bg: str | None = None) -> tuple[tk.Frame, tk.Widget]:
    """一行「标签 + 控件」：control_factory(parent) 返回要放进来的控件。"""
    bg = bg or theme.BG
    row = tk.Frame(parent, bg=bg)
    tk.Label(row, text=label, bg=bg, fg=theme.TEXT,
             font=theme.font(theme.SIZE["sm"]), width=width // 8,
             anchor="w").pack(side="left")
    control = control_factory(row)
    control.pack(side="left", fill="x", expand=True, padx=(6, 0))
    return row, control


def toolbar(parent, *, bg: str | None = None) -> tk.Frame:
    """统一工具栏容器：页面用 pack(side=left/right) 往里放按钮。"""
    return tk.Frame(parent, bg=bg or theme.BG)


def segmented(parent, options: list[tuple[str, str]], value: str, on_select,
              *, get_value=None, refresh=None, bg: str | None = None):
    """Sun Valley 风格的分段选择器：浅色轨道 + 白色选中片 + hover 反馈。

    ``options`` 为 ``(显示文字, 值)``；返回 ``(容器, {值: 标签})``，
    调用方可用 ``_apply_*`` 统一改选中态。只借用设计语言，不依赖 sv_ttk。
    """
    track = tk.Frame(parent, bg=bg or theme.SOFT_PRIMARY,
                     padx=theme.px(3), pady=theme.px(3))
    labels: dict[str, tk.Label] = {}
    for text, key in options:
        lb = tk.Label(track, text=text, bg=theme.SOFT_PRIMARY, fg=theme.MUTED,
                      font=theme.font(theme.SIZE["xs"], True),
                      padx=theme.px(10), pady=theme.px(4),
                      highlightthickness=1, highlightbackground=theme.SOFT_PRIMARY,
                      bd=0, cursor="hand2")
        lb.pack(side="left")

        def activate(_event, k=key):
            on_select(k)

        def enter(_event, lab=lb, k=key):
            if get_value is None or get_value() != k:
                lab.configure(bg=theme.WHITE, fg=theme.TEXT)

        def leave(_event):
            if refresh is not None:
                refresh()

        for seq, handler in (("<Button-1>", activate),
                             ("<Enter>", enter), ("<Leave>", leave)):
            lb.bind(seq, handler)
        labels[key] = lb
    return track, labels


def status_label(parent, textvariable, *, size: int | None = None,
                 bg: str | None = None, **kw) -> tk.Label:
    """统一状态文字（强调色、可绑定 StringVar 实时刷新）。"""
    return tk.Label(parent, textvariable=textvariable, bg=bg or theme.BG,
                    fg=theme.TEXT, font=theme.font(size or theme.SIZE["lg"], True),
                    justify="left", **kw)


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
