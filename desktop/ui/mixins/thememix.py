# -*- coding: utf-8 -*-
"""阅读器 · 主题染色职责的 mixin。

从 pages/reader.py 平移（逻辑未改），边界 _theme_changed ~ apply_theme。
只依赖 theme/tk；涉及独立 Reader.* 样式与页面控件的语义色刷新。
"""
from __future__ import annotations

import tkinter as tk

from desktop import theme


class ThemeMixin:
    def _theme_changed(self) -> None:
        self.theme_name = self.theme_var.get()
        self.app.save_pref("reader_theme", self.theme_name)
        if hasattr(self, "preset_var"):
            self.preset_var.set(self.theme_name)
        self.apply_theme()
        if self.doc:
            self.render()

    def _text_brightness(self) -> float:
        """文字调光下限：背景可压到 0.55 护眼，文字不再同比变暗。

        等比压暗时最低亮度正文对比度会跌到 ~4.1:1（低于 WCAG AA 4.5:1）。
        文字止于 0.68 可把对比度拉回 ~6:1，同时背景照样压暗、不影响默认
        亮度（1.0）下的视觉基线。
        """
        return max(getattr(self, "brightness", 1.0), 0.68)

    def _tree_palette(self) -> dict:
        """表格/标签页配色跟随当前阅读主题，避免夜间模式下残留白行。"""
        name = self.theme_var.get() if hasattr(self, "theme_var") else self.theme_name
        t = theme.resolve(name)
        panel = self._dim(t["surface"], self.brightness)
        line = self._dim(t["border"], self.brightness)
        return {
            "even": panel,
            "odd": theme.mix(panel, line, 0.55),
            "fg": self._dim(t["text"], self._text_brightness()),
            "ok": theme.SUCCESS if name not in ("dark", "black") else "#86EFAC",
            "panel": panel,
            "line": line,
            "muted": self._dim(t["muted"], self._text_brightness()),
            "bg": self._dim(t["app"], self.brightness),
            "selected": t["selected"],
        }

    def _apply_chrome_theme(self, pal: dict) -> None:
        """让阅读器自己的卡片、表格、标签页跟随主题（不动其他页面）。"""
        style = getattr(self.app, "kb_style", None)
        if style is None:
            return
        theme.ensure_reader_styles(style)
        try:
            style.configure("Reader.Treeview", background=pal["panel"],
                            fieldbackground=pal["panel"], foreground=pal["fg"],
                            bordercolor=pal["line"], lightcolor=pal["panel"],
                            darkcolor=pal["panel"])
            style.map("Reader.Treeview",
                      background=[("selected", pal["selected"])],
                      foreground=[("selected", "#FFFFFF")])
            style.configure("Reader.Treeview.Heading", background=pal["line"],
                            foreground=pal["muted"], bordercolor=pal["line"],
                            relief="flat")
            style.configure("Reader.Card.TFrame", background=pal["panel"],
                            relief="solid", borderwidth=1, bordercolor=pal["line"],
                            borderradius=theme.RADIUS["lg"])
            style.configure("Reader.TNotebook", background=pal["panel"],
                            bordercolor=pal["line"])
            style.configure("Reader.TNotebook.Tab", background=pal["line"],
                            foreground=pal["muted"], borderwidth=0,
                            borderradius=theme.RADIUS["sm"])
            style.map("Reader.TNotebook.Tab",
                      background=[("selected", pal["panel"])],
                      foreground=[("selected", theme.readable_fg(pal["panel"]))])
        except Exception:  # noqa: BLE001 - 主题元素缺失时保持全局样式
            pass
        # 阅读器内所有表格统一重刷斑马纹
        for tv in (self.shelf_tree, self.toc_tree, self.bookmark_tree,
                   self.find_tree, self.dict_hist_tree):
            try:
                tv.tag_configure("even", background=pal["even"], foreground=pal["fg"])
                tv.tag_configure("odd", background=pal["odd"], foreground=pal["fg"])
                tv.tag_configure("current",
                                 foreground=theme.readable_fg(pal["selected"]),
                                 background=pal["selected"])
                tv.tag_configure("needs", foreground=theme.WARNING,
                                 background=pal["even"])
            except tk.TclError:
                pass
        # 卡片里的原生 Frame/Label 按登记表显式刷新（不再每次递归遍历控件树）
        self._paint_theme(pal)

    def _collect_theme_widgets(self) -> None:
        """一次性登记「要跟随阅读主题」的原生控件，切换时只刷列表。

        旧实现 `_recolor` 每次切换都递归整棵控件树、逐个判断颜色，既慢又容易
        漏（深色白块反复出现）。现在只在 build 完成时遍历一次，把控件分成
        三类：浅色容器（改底色）、正文色文字、次要色文字。
        """
        if getattr(self, "_theme_surfaces", None) is not None:
            return
        surfaces: list[tk.Widget] = []
        texts: list[tk.Widget] = []
        muteds: list[tk.Widget] = []
        skip = (getattr(self, "reader_text", None),
                getattr(self, "reader_text2", None),
                getattr(self, "dict_body", None))
        light_bg = (theme.CARD.lower(), theme.BG.lower(), theme.BORDER.lower(),
                    "#ffffff", "#f8fafc")

        def walk(w) -> None:
            for c in w.winfo_children():
                if c in skip:
                    continue
                try:
                    keys = c.keys()
                    if "bg" in keys and str(c.cget("bg")).lower() in light_bg:
                        surfaces.append(c)
                    if "fg" in keys and "text" in keys:
                        cur = str(c.cget("fg")).lower()
                        if cur in (theme.TEXT.lower(), "#0f172a"):
                            texts.append(c)
                        elif cur == theme.MUTED.lower():
                            muteds.append(c)
                except (tk.TclError, KeyError, ValueError):
                    pass
                walk(c)

        for root in (getattr(self, "left_panel", None),
                     getattr(self, "center_card", None),
                     getattr(self, "right_panel", None)):
            if root is not None:
                walk(root)
        self._theme_surfaces = surfaces
        self._theme_texts = texts
        self._theme_muteds = muteds

    def _paint_theme(self, pal: dict) -> None:
        """把登记过的原生控件刷成当前主题（O(n) 列表刷新，不遍历控件树）。"""
        surfaces = getattr(self, "_theme_surfaces", None)
        if surfaces is None:
            return
        for w in surfaces:
            try:
                w.configure(bg=pal["panel"])
            except tk.TclError:
                pass
        for w in getattr(self, "_theme_texts", ()):
            try:
                w.configure(fg=pal["fg"])
            except tk.TclError:
                pass
        for w in getattr(self, "_theme_muteds", ()):
            try:
                w.configure(fg=pal["muted"])
            except tk.TclError:
                pass
        self._paint_covers(pal)

    def apply_theme(self) -> None:
        """把主题、字体、行距、段距、页边距、对齐统一应用到两页正文。"""
        name = self.theme_var.get() if hasattr(self, "theme_var") else self.theme_name
        t = theme.READER_THEMES.get(name, theme.READER_THEMES["light"])
        bg = self._dim(t["bg"], self.brightness)
        tbg = self._text_brightness()
        fg = self._dim(t["fg"], tbg)
        heading = self._dim(t["heading"], tbg)
        muted = self._dim(t["muted"], tbg)
        family = self._active_family
        weight = self.font_weight
        # 面板/表格/标签页与正文同步（仅阅读器，其他页面保持浅色）
        self._apply_chrome_theme(self._tree_palette())
        extra = max(0, int((self.line_space - 1.0) * self.font_size * 0.8))
        indent = theme.px(self.first_indent * self.font_size)
        head_size = self.font_size + (2 if self.layout_var.get() == "dual" else 4)
        for w in (self.reader_text, self.reader_text2):
            w.configure(bg=bg, fg=fg, font=(family, self.font_size, weight),
                        padx=theme.px(self.page_margin), pady=theme.px(28),
                        spacing1=extra, spacing3=theme.px(self.para_space),
                        selectbackground=t["sel"], insertbackground=fg)
            w.tag_configure("heading", foreground=heading,
                            font=(family, head_size, "bold"),
                            spacing1=extra + 10,
                            spacing3=theme.px(self.para_space + 6),
                            justify=self.align, lmargin1=0)
            w.tag_configure("body", foreground=fg, justify=self.align,
                            lmargin1=indent)
            w.tag_configure("list", foreground=fg, justify=self.align,
                            lmargin1=indent + theme.px(18), lmargin2=theme.px(30))
            w.tag_configure("sel", background=t["sel"])
        # 词典正文本体、联想列表、空状态与状态条也跟随主题
        pal = self._tree_palette()
        try:
            self.dict_body.configure(bg=pal["panel"], fg=pal["fg"])
            self.dict_suggest_box.configure(bg=pal["panel"], fg=pal["fg"])
        except tk.TclError:
            pass
        self.status_label.configure(fg=muted)
        self.progress_label.configure(fg=muted)
        # 章节标题在固定浅色工具栏里，文字色必须保持全局中灰，不能跟主题变浅
        self.chapter_label.configure(fg=theme.MUTED)
        self._draw_mini_map()
