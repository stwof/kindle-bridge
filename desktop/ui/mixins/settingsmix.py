# -*- coding: utf-8 -*-
"""阅读器 · 阅读设置面板与主题预览的 mixin。

从 pages/reader.py 平移（逻辑未改），边界 open_settings ~ _dim。
只依赖 theme/tk/ttk，设置面板的临时状态都挂在 self 上。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from desktop import theme


class SettingsMixin:
    # ---------------- 阅读设置（Koodo 式） ----------------
    def open_settings(self) -> None:
        """浮动设置面板：字体、行距、段距、页边距、主题色、亮度与翻页模式。"""
        if self._settings_win is not None and self._settings_win.winfo_exists():
            self._settings_win.lift()
            return
        win = tk.Toplevel(self.app)
        self._settings_win = win
        win.title("阅读设置")
        win.transient(self.app)
        win.resizable(False, False)
        win.configure(bg=theme.CARD)
        win.protocol("WM_DELETE_WINDOW", self._close_settings)

        head = tk.Frame(win, bg=theme.CARD)
        head.pack(fill="x", padx=18, pady=(16, 6))
        tk.Label(head, text="阅读设置", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(theme.SIZE["lg"], True)).pack(side="left")
        theme.button(head, "恢复默认", self._reset_reading_prefs,
                     bootstyle="secondary link").pack(side="right")

        # 实时预览：字体 / 字号 / 行距 / 段距 / 缩进 / 对齐 / 主题色都在这块小样里体现
        preview = tk.Frame(win, bg=theme.CARD, highlightbackground=theme.BORDER,
                           highlightthickness=1)
        preview.pack(fill="x", padx=18, pady=(0, 8))
        self.preview_text = tk.Text(preview, height=5, wrap="word", bd=0,
                                    highlightthickness=0, state="disabled")
        self.preview_text.pack(fill="x", padx=2, pady=2)
        self._paint_preview()

        body = tk.Frame(win, bg=theme.CARD)
        body.pack(fill="both", expand=True, padx=18, pady=6)
        family_keys = list(theme.FONT_STACKS)
        self.family_var = tk.StringVar(
            value=theme.FONT_STACKS.get(self.font_family, "自动（按正文语言）"))
        self.size_var = tk.IntVar(value=self.font_size)
        self.weight_var = tk.StringVar(
            value="加粗" if self.font_weight == "bold" else "常规")
        self.line_var = tk.DoubleVar(value=self.line_space)
        self.para_var = tk.IntVar(value=self.para_space)
        self.margin_var = tk.IntVar(value=self.page_margin)
        self.indent_var = tk.IntVar(value=self.first_indent)
        self.align_var = tk.StringVar(value="居中" if self.align == "center" else "左对齐")
        self.bright_var = tk.DoubleVar(value=self.brightness)
        self.mode_var = tk.StringVar(value={"scroll": "滚动模式", "page": "单页模式",
                                            "dual": "双页模式"}.get(self.layout, "滚动模式"))
        self.preset_var = tk.StringVar(value=self.theme_name)

        def row(label: str):
            r = tk.Frame(body, bg=theme.CARD)
            r.pack(fill="x", pady=3)
            tk.Label(r, text=label, bg=theme.CARD, fg=theme.MUTED,
                     font=theme.font(theme.SIZE["xs"]), width=9,
                     anchor="w").pack(side="left")
            return r

        def apply(*_args):
            self._apply_reading_prefs()

        r = row("字体")
        ttk.Combobox(r, textvariable=self.family_var, state="readonly", width=19,
                     values=[theme.FONT_STACKS[k] for k in family_keys]).pack(side="left")
        self.family_var.trace_add("write", apply)

        r = row("字号")
        ttk.Scale(r, from_=9, to=28, orient="horizontal", length=theme.px(170),
                  variable=self.size_var, command=apply).pack(side="left")
        tk.Label(r, textvariable=self.size_var, bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(theme.SIZE["xs"]), width=3).pack(side="left")
        # 拖动走 Scale 的 command；程序化改值（工具栏 A+/A- 同步、脚本设值）
        # 不会触发 command，必须补 trace，否则字号「明明改了却没重排」。
        # _apply_reading_prefs 自身会取消旧 job，重复触发只会提交一次。
        self.size_var.trace_add("write", apply)

        r = row("字重")
        ttk.Combobox(r, textvariable=self.weight_var, state="readonly", width=19,
                     values=["常规", "加粗"]).pack(side="left")
        self.weight_var.trace_add("write", apply)

        r = row("行距")
        ttk.Scale(r, from_=1.0, to=2.6, orient="horizontal", length=theme.px(170),
                  variable=self.line_var, command=apply).pack(side="left")
        tk.Label(r, textvariable=self.line_var, bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(theme.SIZE["xs"]), width=4).pack(side="left")

        r = row("段距")
        ttk.Scale(r, from_=0, to=32, orient="horizontal", length=theme.px(170),
                  variable=self.para_var, command=apply).pack(side="left")
        tk.Label(r, textvariable=self.para_var, bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(theme.SIZE["xs"]), width=3).pack(side="left")

        r = row("页边距")
        ttk.Scale(r, from_=16, to=96, orient="horizontal", length=theme.px(170),
                  variable=self.margin_var, command=apply).pack(side="left")
        tk.Label(r, textvariable=self.margin_var, bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(theme.SIZE["xs"]), width=3).pack(side="left")

        r = row("首行缩进")
        ttk.Scale(r, from_=0, to=4, orient="horizontal", length=theme.px(170),
                  variable=self.indent_var, command=apply).pack(side="left")
        tk.Label(r, textvariable=self.indent_var, bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(theme.SIZE["xs"]), width=3).pack(side="left")

        r = row("对齐")
        ttk.Combobox(r, textvariable=self.align_var, state="readonly", width=19,
                     values=["左对齐", "居中"]).pack(side="left")
        self.align_var.trace_add("write", apply)

        r = row("亮度")
        ttk.Scale(r, from_=0.55, to=1.0, orient="horizontal", length=theme.px(170),
                  variable=self.bright_var, command=apply).pack(side="left")
        tk.Label(r, textvariable=self.bright_var, bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(theme.SIZE["xs"]), width=4).pack(side="left")

        r = row("翻页")
        ttk.Combobox(r, textvariable=self.mode_var, state="readonly", width=19,
                     values=["滚动模式", "单页模式", "双页模式"]).pack(side="left")
        self.mode_var.trace_add("write", apply)

        theme.divider(body).pack(fill="x", pady=(10, 8))
        r = row("主题色")
        chips = tk.Frame(r, bg=theme.CARD)
        chips.pack(side="left", fill="x", expand=True)
        for i, (key, (label, bg, fg)) in enumerate(theme.THEME_PRESETS.items()):
            b = tk.Button(chips, text=label, bg=bg, fg=fg,
                          font=theme.font(theme.SIZE["xs"], True),
                          activebackground=bg, relief="flat", bd=0,
                          padx=theme.px(8), pady=theme.px(5),
                          command=lambda k=key: self._pick_theme(k))
            b.grid(row=i // 3, column=i % 3, padx=3, pady=3, sticky="ew")
            chips.grid_columnconfigure(i % 3, weight=1)

        tip_row = tk.Frame(win, bg=theme.CARD)
        tip_row.pack(fill="x", padx=18, pady=(2, 14))
        tk.Label(tip_row, text="← / → 翻页  ·  Ctrl+F 搜索  ·  Ctrl+D 书签  ·  双击取词",
                 bg=theme.CARD, fg=theme.MUTED,
                 font=theme.font(theme.SIZE["2xs"]),
                 wraplength=theme.px(420)).pack(side="left")
        theme.button(tip_row, "全部快捷键", self._show_shortcuts,
                     bootstyle="secondary link").pack(side="right")
        win.update_idletasks()
        x = self.app.winfo_x() + max(0, (self.app.winfo_width() - win.winfo_width()) // 2)
        y = self.app.winfo_y() + max(0, (self.app.winfo_height() - win.winfo_height()) // 2)
        win.geometry(f"+{x}+{y}")

    def _close_settings(self) -> None:
        if self._settings_win is not None:
            try:
                self._settings_win.destroy()
            except tk.TclError:
                pass
        self._settings_win = None
        self.preview_text = None

    def _pick_theme(self, key: str) -> None:
        self.preset_var.set(key)
        self.theme_var.set(key)
        self._apply_reading_prefs()

    def _apply_reading_prefs(self, _=None) -> None:
        """设置面板统一回写：读控件 → 存偏好 → 重排正文。"""
        if not hasattr(self, "family_var"):
            return
        if self._page_job:
            self.app.after_cancel(self._page_job)
        self._page_job = self.app.after(90, self._commit_reading_prefs)

    def _read_pref(self, name: str, attr: str, default, cast=None):
        """读一个排版控件的值；控件不存在（设置面板未打开过）时回退到实例状态。

        阅读器工具栏的 ＋/− 字号按钮会在用户从未打开设置面板时被调用，
        此时 family_var / size_var 等还没有创建。此前这里无条件访问它们，
        导致点击按钮抛 AttributeError、字号看似「没反应」。
        """
        var = getattr(self, name, None)
        if var is not None:
            try:
                value = var.get()
                return cast(value) if cast is not None else value
            except (tk.TclError, ValueError, TypeError):  # noqa: BLE001
                pass
        return getattr(self, attr, default)

    def _commit_reading_prefs(self) -> None:
        reverse = {v: k for k, v in theme.FONT_STACKS.items()}
        fam = self._read_pref("family_var", "font_family", "auto")
        self.font_family = reverse.get(fam, self.font_family)
        self.font_size = max(9, min(28,
            int(self._read_pref("size_var", "font_size", 12, int))))
        weight = self._read_pref("weight_var", "__missing__", None)
        if weight is not None:
            self.font_weight = "bold" if weight == "加粗" else "normal"
        self.line_space = round(float(self._read_pref(
            "line_var", "line_space", 1.5, float)), 2)
        self.para_space = int(self._read_pref("para_var", "para_space", 10, int))
        self.page_margin = int(self._read_pref("margin_var", "page_margin", 44, int))
        self.first_indent = int(self._read_pref("indent_var", "first_indent", 0, int))
        align = self._read_pref("align_var", "__missing__", None)
        if align is not None:
            self.align = "center" if align == "居中" else "left"
        self.brightness = round(float(self._read_pref(
            "bright_var", "brightness", 1.0, float)), 2)
        mode = self._read_pref("mode_var", "__missing__", None)
        layout = {"滚动模式": "scroll", "单页模式": "page",
                  "双页模式": "dual"}.get(mode, self.layout)
        layout_changed = layout != self.layout
        self.layout = layout
        self.layout_var.set(layout)
        preset = self._read_pref("preset_var", "__missing__", None)
        self.theme_name = preset if preset is not None else self.theme_name
        self.theme_var.set(self.theme_name)
        for key, val in (("reader_font_family", self.font_family),
                         ("reader_font_size", self.font_size),
                         ("reader_font_weight", self.font_weight),
                         ("reader_line_space", self.line_space),
                         ("reader_para_space", self.para_space),
                         ("reader_margin", self.page_margin),
                         ("reader_indent", self.first_indent),
                         ("reader_align", self.align),
                         ("reader_brightness", self.brightness),
                         ("reader_layout", self.layout),
                         ("reader_theme", self.theme_name)):
            self.app.save_pref(key, val)
        # 自动字体按正文语言决策，避免英文书被中文字体挤窄
        if self.font_family == "auto" and self.doc:
            sample = self.doc.chapters[self.chapter].text[:400]
            self._active_family = theme.resolve_family("auto", sample)
        else:
            self._active_family = theme.resolve_family(self.font_family)
        if layout_changed:
            self.page = 0
            self._apply_columns()
            self.app.update_idletasks()  # 双页宽度要先落稳，分页测量才准确
        self.apply_theme()
        if self.doc:
            self.render()
        self._paint_preview()

    def _reset_reading_prefs(self) -> None:
        defaults = {"reader_font_family": "auto", "reader_font_size": 12,
                    "reader_font_weight": "normal", "reader_line_space": 1.5,
                    "reader_para_space": 10, "reader_margin": 44,
                    "reader_indent": 0, "reader_align": "left",
                    "reader_brightness": 1.0, "reader_layout": "scroll",
                    "reader_theme": "light"}
        for k, v in defaults.items():
            self.app.save_pref(k, v)
        self.font_family = "auto"
        self.family_var.set(theme.FONT_STACKS["auto"])
        self.size_var.set(12)
        self.weight_var.set("常规")
        self.line_var.set(1.5)
        self.para_var.set(10)
        self.margin_var.set(44)
        self.indent_var.set(0)
        self.align_var.set("左对齐")
        self.bright_var.set(1.0)
        self.mode_var.set("滚动模式")
        self.preset_var.set("light")
        self._commit_reading_prefs()
        self.app.notify("已恢复默认阅读设置")

    def _paint_preview(self) -> None:
        """把当前排版设置画进设置面板的小样（实时预览）。"""
        w = getattr(self, "preview_text", None)
        if w is None:
            return
        try:
            if not w.winfo_exists():
                return
            pal = self._tree_palette()
            extra = max(0, int((self.line_space - 1.0) * self.font_size * 0.8))
            indent = self.first_indent * self.font_size
            w.configure(bg=pal["panel"], fg=pal["fg"],
                        font=(self._active_family, self.font_size, self.font_weight),
                        spacing1=extra, spacing3=self.para_space,
                        padx=10, pady=8)
            w.tag_configure("body", foreground=pal["fg"],
                            justify=self.align, lmargin1=indent)
            w.configure(state="normal")
            w.delete("1.0", "end")
            w.insert("end", "春江潮水连海平，海上明月共潮生。\n\n"
                            "滟滟随波千万里，何处春江无月明。\n\n"
                            "江流宛转绕芳甸，月照花林皆似霰。", "body")
            w.configure(state="disabled")
        except tk.TclError:
            pass

    def _show_shortcuts(self) -> None:
        """快捷键说明弹窗：阅读器全部键位一屏可查。"""
        if getattr(self, "_shortcuts_win", None) is not None:
            try:
                if self._shortcuts_win.winfo_exists():
                    self._shortcuts_win.lift()
                    return
            except tk.TclError:
                pass
        win = tk.Toplevel(self.app)
        self._shortcuts_win = win
        win.title("阅读器快捷键")
        win.transient(self.app)
        win.resizable(False, False)
        win.configure(bg=theme.CARD)
        tk.Label(win, text="阅读器快捷键", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(theme.SIZE["lg"], True)).pack(
            anchor="w", padx=18, pady=(16, 8))
        grid = tk.Frame(win, bg=theme.CARD)
        grid.pack(fill="both", padx=18, pady=(0, 8))
        rows = [
            ("← / →", "上一页 / 下一页"),
            ("空格 / Enter", "下一页"),
            ("PgUp / PgDn", "上一页 / 下一页"),
            ("滚轮", "单页 / 双页翻页"),
            ("F11", "进入 / 退出专注模式"),
            ("Esc", "退出专注模式"),
            ("Ctrl+F", "书内搜索"),
            ("Ctrl+D", "添加书签"),
            ("Ctrl+T", "切换阅读主题"),
            ("Ctrl + = / -", "放大 / 缩小字号"),
            ("双击正文", "取词查词"),
            ("拖选正文", "自动查词"),
        ]
        for i, (key, desc) in enumerate(rows):
            tk.Label(grid, text=key, bg=theme.CARD, fg=theme.PRIMARY,
                     font=theme.font(theme.SIZE["xs"], True), anchor="w",
                     width=14).grid(row=i, column=0, sticky="w", pady=2)
            tk.Label(grid, text=desc, bg=theme.CARD, fg=theme.MUTED,
                     font=theme.font(theme.SIZE["xs"]), anchor="w").grid(
                row=i, column=1, sticky="w", pady=2, padx=(6, 0))
        theme.button(win, "知道了", win.destroy,
                     bootstyle="primary").pack(pady=(4, 14))
        win.update_idletasks()
        x = self.app.winfo_x() + max(0, (self.app.winfo_width() - win.winfo_width()) // 2)
        y = self.app.winfo_y() + max(0, (self.app.winfo_height() - win.winfo_height()) // 2)
        win.geometry(f"+{x}+{y}")

    @staticmethod
    def _dim(color: str, factor: float) -> str:
        """把颜色按亮度系数向黑色混合，模拟夜间调光。"""
        if factor >= 0.999:
            return color
        try:
            r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
            return "#%02X%02X%02X" % tuple(int(c * factor) for c in (r, g, b))
        except Exception:
            return color

