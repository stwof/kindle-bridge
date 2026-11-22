# -*- coding: utf-8 -*-
"""阅读器页面（本轮仅原样迁移，后续单独重构）。"""
from __future__ import annotations

import json
import os
import queue
import re
import sys
import threading
import traceback
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import filedialog, messagebox, ttk

try:
    import ttkbootstrap as ttkb
    from ttkbootstrap.toast import ToastNotification
except ImportError:
    ttkb = None
    ToastNotification = None

from desktop import i18n
from desktop import logs
from desktop import services as svc
from desktop import theme
from desktop.epubdoc import Chapter
from desktop.ui.base import Section
from desktop.ui.components import (clear_tree, fit_columns, log, make_text,
                                   make_tree, set_tree)
from desktop.ui.media import play_wav
from desktop.ui.utils import _fmt_size


class ReaderSection(Section):
    key, title, subtitle = "reader", "阅读器", "NATIVE READER"

    def build(self) -> None:
        self.key_current = ""
        self.doc = None
        self.chapter = 0
        self.para = 0
        self.page = 0
        self.pages: list[list[tuple[int, dict]]] = []
        self.line_map: dict[int, int] = {}
        self.font_size = int(self.app.prefs.get("reader_font_size", 12))
        self.font_family = self.app.prefs.get("reader_font_family", "auto")
        self.font_weight = self.app.prefs.get("reader_font_weight", "normal")
        self.line_space = float(self.app.prefs.get("reader_line_space", 1.5))
        self.para_space = int(self.app.prefs.get("reader_para_space", 10))
        self.page_margin = int(self.app.prefs.get("reader_margin", 44))
        self.align = self.app.prefs.get("reader_align", "left")
        self.first_indent = int(self.app.prefs.get("reader_indent", 0))
        self.brightness = float(self.app.prefs.get("reader_brightness", 1.0))
        self.theme_name = self.app.prefs.get("reader_theme", "light")
        self.layout = self.app.prefs.get("reader_layout", "scroll")
        self.last_save = 0.0
        self._settings_win = None
        self._wheel_job = ""
        self._page_job = ""
        self._resize_job = ""
        self._active_family = theme.resolve_family(self.font_family)
        # 词典状态
        self.dict_history: list[str] = list(self.app.prefs.get("dict_history", []))[:30]
        self.dict_pos = -1
        self.dict_current: dict = {}
        self._dict_job = ""
        self._dict_popup = None
        self._sel_job = ""
        self._compact = False

        body = tk.Frame(self.frame, bg=theme.BG)
        self.reader_body = body  # 外层页面背景保持全局浅色，只让卡片内部跟随主题
        body.pack(fill="both", expand=True, padx=20, pady=(0, 18))
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(1, weight=1)

        # 工具栏固定为浅色 chrome：里面的 ttk 按钮用全局样式，若整条刷黑会
        # 出现「黑底章节条 + 浅色按钮」的割裂（深色主题截图实测）。
        toolbar = theme.card(body, style="Card.TFrame")
        toolbar.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 10))
        bar = tk.Frame(toolbar, bg=theme.CARD)
        self.toolbar_bar = bar
        bar.pack(fill="x", padx=12, pady=9)
        self._tb_widgets: dict[str, tk.Widget] = {}
        self._tb_widgets["shelf"] = theme.button(
            bar, i18n.t("reader.shelf"), self.toggle_side_panels,
            bootstyle="secondary link")
        self._tb_widgets["shelf"].pack(side="left")
        self._tb_widgets["prev"] = theme.button(
            bar, i18n.t("reader.prev"), self.prev,
            bootstyle="secondary outline")
        self._tb_widgets["prev"].pack(side="left", padx=4)
        self._tb_widgets["next"] = theme.button(
            bar, i18n.t("reader.next"), self.next,
            bootstyle="secondary outline")
        self._tb_widgets["next"].pack(side="left")
        self.chapter_label = tk.Label(bar, text="未打开书籍", bg=theme.CARD,
                                      fg=theme.MUTED, font=theme.font(10))
        self.chapter_label.pack(side="left", padx=14)
        # side="right" 按 pack 先后从右往左排；先放重要动作，避免窄窗口被挤成 0 宽
        self._tb_widgets["bookmark"] = theme.button(
            bar, i18n.t("reader.bookmark"), self.add_bookmark,
            bootstyle="primary")
        self._tb_widgets["bookmark"].pack(side="right", padx=(4, 0))
        self._tb_widgets["speak"] = theme.button(
            bar, i18n.t("reader.speak"), self.speak_page,
            bootstyle="secondary outline")
        self._tb_widgets["speak"].pack(side="right", padx=4)
        self._tb_widgets["dict"] = theme.button(
            bar, i18n.t("reader.dict"), self.focus_dictionary,
            bootstyle="info outline")
        self._tb_widgets["dict"].pack(side="right", padx=4)
        self._tb_widgets["settings"] = theme.button(
            bar, i18n.t("reader.settings"), self.open_settings,
            bootstyle="secondary outline")
        self._tb_widgets["settings"].pack(side="right", padx=4)
        theme.button(bar, "＋", self.font_up,
                     bootstyle="secondary outline", width=3).pack(side="right", padx=2)
        theme.button(bar, "−", self.font_down,
                     bootstyle="secondary outline", width=3).pack(side="right", padx=2)
        # 变量仍保留，供设置面板与既有渲染逻辑复用
        self.layout_var = tk.StringVar(value=self.layout)
        self.theme_var = tk.StringVar(value=self.theme_name)

        left = theme.card(body, style="Reader.Card.TFrame")
        self.left_panel = left
        left.configure(width=230)
        left.grid_propagate(False)  # 侧栏过宽会挤掉正文栏（Tk grid 不会压缩请求宽度）
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 10))
        left.grid_rowconfigure(2, weight=1)
        sf = tk.Frame(left, bg=theme.CARD)
        sf.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 4))
        self.shelf_q = ttk.Entry(sf, width=12)
        self.shelf_q.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.shelf_q.bind("<KeyRelease>", lambda e: self._filter_shelf())
        ttk.Button(sf, text="刷新", style="Ghost.TButton",
                   command=self.refresh_shelf).pack(side="right")

        # 视图切换 + 排序：封面为默认视图，列表作为次要视图
        vf = tk.Frame(left, bg=theme.CARD)
        vf.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 6))
        self.shelf_view = self.app.prefs.get("shelf_view", "cover")
        self.shelf_sort_var = tk.StringVar(
            value=self.app.prefs.get("shelf_sort", "最近"))
        self._view_chips: dict[str, tk.Label] = {}
        for mode, text in (("cover", "封面"), ("list", "列表")):
            lb = tk.Label(vf, text=text, font=theme.font(8, True), padx=7, pady=3,
                          cursor="hand2")
            lb.pack(side="left", padx=(0, 4))
            lb.bind("<Button-1>", lambda _e, m=mode: self._set_shelf_view(m))
            self._view_chips[mode] = lb
        self.sort_box = ttk.Combobox(vf, textvariable=self.shelf_sort_var,
                                     values=["最近", "书名", "作者", "进度"],
                                     state="readonly", width=4)
        self.sort_box.pack(side="right")
        self.sort_box.bind("<<ComboboxSelected>>", lambda _e: self._on_sort_changed())

        # 列表视图
        sbox, self.shelf_tree = make_tree(
            left, ["书名", "作者", "进度"], [110, 68, 42],
            selectmode="browse", height=16, style="Reader.Treeview", stretch_all=True)
        self.shelf_list_box = sbox
        sbox.grid(row=2, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self.shelf_tree.bind("<<TreeviewSelect>>", self._open_selected)
        self.shelf_tree.bind("<Configure>",
                             lambda e: fit_columns(self.shelf_tree,
                                                   ["书名", "作者", "进度"],
                                                   [0.5, 0.31, 0.19]))

        # 封面视图：Canvas 承载两列网格，支持滚轮滚动与异步补图
        cbox = tk.Frame(left, bg=theme.CARD)
        self.shelf_cover_box = cbox
        cbox.grid(row=2, column=0, sticky="nsew", padx=(4, 0), pady=(0, 10))
        cbox.grid_rowconfigure(0, weight=1)
        cbox.grid_columnconfigure(0, weight=1)
        self.shelf_canvas = tk.Canvas(cbox, bg=theme.CARD,
                                      highlightthickness=0, bd=0)
        self.shelf_canvas.grid(row=0, column=0, sticky="nsew")
        csb = ttk.Scrollbar(cbox, orient="vertical", command=self.shelf_canvas.yview)
        csb.grid(row=0, column=1, sticky="ns")
        self.shelf_canvas.configure(yscrollcommand=csb.set)
        self.cover_inner = tk.Frame(self.shelf_canvas, bg=theme.CARD)
        self._cover_win = self.shelf_canvas.create_window(
            (0, 0), window=self.cover_inner, anchor="nw")
        self.cover_inner.bind(
            "<Configure>", lambda _e: self.shelf_canvas.configure(
                scrollregion=self.shelf_canvas.bbox("all")))
        self.shelf_canvas.bind("<Configure>", self._on_cover_resize)
        self.shelf_canvas.bind("<MouseWheel>", self._on_cover_wheel)
        self._cover_cache: dict[str, str] = {}
        self._cover_widgets: list[tk.Widget] = []
        self._cover_labels: list[tk.Widget] = []
        self._cover_muted: list[tk.Widget] = []
        self._cover_line: list[tk.Widget] = []
        self._cover_imgs: dict[str, tk.Widget] = {}
        self._cover_cards: dict[str, tk.Widget] = {}
        self._cover_pending: set[str] = set()
        # 沉浸 / 双页自适应 / 阅读统计状态
        self._immersive = False
        self._auto_hidden_right = False
        self._session_start = 0.0
        self._session_seconds = 0.0
        self._session_pages = 0
        self._stats_job = ""
        self._stats_key = ""

        center = theme.card(body, style="Reader.Card.TFrame")
        center.grid(row=1, column=1, sticky="nsew")
        center.grid_rowconfigure(1, weight=1)
        center.grid_columnconfigure(0, weight=1, minsize=200)
        center.grid_columnconfigure(1, weight=0)
        center.grid_columnconfigure(2, weight=0, minsize=0)
        center.grid_columnconfigure(3, weight=0)
        self.center_card = center
        family = theme.resolve_family(self.font_family)
        self.reader_text = tk.Text(center, wrap="word", bd=0, relief="flat",
                                   width=10,  # 最小请求宽度，实际由 grid sticky 撑满
                                   font=(family, self.font_size, self.font_weight),
                                   padx=self.page_margin, pady=28,
                                   spacing1=4, spacing3=self.para_space,
                                   insertbackground=theme.PRIMARY)
        self.reader_text.grid(row=1, column=0, sticky="nsew")
        self.reader_scroll = ttk.Scrollbar(center, orient="vertical",
                                           command=self.reader_text.yview)
        self.reader_scroll.grid(row=1, column=1, sticky="ns")
        self.reader_text.configure(yscrollcommand=self._on_scroll)
        # 第二页：双页模式使用；非双页时 grid_remove，避免抢走正文宽度
        self.reader_text2 = tk.Text(center, wrap="word", bd=0, relief="flat",
                                    width=10, font=(family, self.font_size, self.font_weight),
                                    padx=self.page_margin, pady=28,
                                    spacing1=4, spacing3=self.para_space,
                                    insertbackground=theme.PRIMARY, state="disabled")
        self.reader_text2.grid(row=1, column=2, sticky="nsew")
        self.reader_scroll2 = ttk.Scrollbar(center, orient="vertical",
                                            command=self.reader_text2.yview)
        self.reader_scroll2.grid(row=1, column=3, sticky="ns")
        self.reader_text2.configure(yscrollcommand=self.reader_scroll2.set)
        self.reader_text2.grid_remove()
        self.reader_scroll2.grid_remove()
        for txt in (self.reader_text, self.reader_text2):
            txt.bind("<Button-3>", self.on_right_click)
            txt.bind("<Double-Button-1>", self.on_double_click)
            txt.bind("<ButtonRelease-1>", self.on_selection_release)
            txt.bind("<KeyPress>", self.on_key)
            txt.bind("<MouseWheel>", self.on_mouse_wheel)
        self.reader_text.focus_set()

        # 空状态与加载态：覆盖在正文区之上，按需 place/forget
        self.empty_view = theme.empty(
            center, "还没有打开的书", "从左侧书架双击一本，或先把 EPUB 放进 inbox 目录",
            "去导入书籍", lambda: self.app.show("deliver"), glyph="▤")
        self.empty_view.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.8)
        self.reader_busy = theme.Busy(center, "正在准备书籍…")

        # 章节迷你地图：按章节体量画整书密度条，点哪跳哪
        self.mini_map = tk.Canvas(center, height=9, bd=0, highlightthickness=0,
                                  bg=theme.CARD, cursor="hand2")
        self.mini_map.grid(row=2, column=0, columnspan=4, sticky="ew", padx=14,
                           pady=(0, 2))
        self.mini_map.bind("<Button-1>", self._on_mini_map_click)
        self.mini_map.bind("<Configure>", lambda _e: self._draw_mini_map())
        self._mini_spans: list[tuple[float, float]] = []

        status = tk.Frame(center, bg=theme.CARD)
        status.grid(row=3, column=0, columnspan=4, sticky="ew", padx=14, pady=8)
        self.progress_label = tk.Label(status, text="0%", bg=theme.CARD,
                                       fg=theme.MUTED, font=theme.font(theme.SIZE["xs"]))
        self.progress_label.pack(side="left")
        self.chapter_scale = ttk.Scale(status, from_=0, to=1, orient="horizontal",
                                       length=180, command=self._scrub_chapter)
        self.chapter_scale.pack(side="left", padx=12)
        self.chapter_scale.bind("<ButtonRelease-1>", self._commit_chapter)
        self.status_label = tk.Label(status, text="", bg=theme.CARD,
                                     fg=theme.MUTED, font=theme.font(theme.SIZE["xs"]))
        self.status_label.pack(side="right")
        self.stats_label = tk.Label(status, text="", bg=theme.CARD,
                                    fg=theme.MUTED, font=theme.font(theme.SIZE["xs"]))
        self.stats_label.pack(side="right", padx=(0, 10))

        right = ttk.Notebook(body, style="Reader.TNotebook")
        try:
            right.configure(style="Reader.TNotebook")
        except Exception:  # noqa: BLE001
            pass
        self.right_panel = right
        right.configure(width=280)
        right.grid_propagate(False)
        right.grid(row=1, column=2, sticky="nsew", padx=(10, 0))
        self.side_tabs = right
        self.toc_tab, self.toc_tree = self._side_tree(right, "目录")
        self.bm_tab, self.bookmark_tree = self._side_tree(right, "书签")
        self.toc_tree.bind("<<TreeviewSelect>>", self._goto_toc)
        self.bookmark_tree.bind("<<TreeviewSelect>>", self._goto_bookmark)
        self.bm_empty = theme.empty(self.bm_tab, "还没有书签",
                                    "读到喜欢的位置按 Ctrl+D，可随时回到这里",
                                    glyph="◈")
        self.bm_empty.place(relx=0.5, rely=0.45, anchor="center", relwidth=0.9)

        search_tab = tk.Frame(right, bg=theme.CARD)
        right.add(search_tab, text="搜索")
        sq = tk.Frame(search_tab, bg=theme.CARD)
        sq.pack(fill="x", padx=10, pady=10)
        self.find_entry = ttk.Entry(sq)
        self.find_entry.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.find_entry.bind("<Return>", lambda e: self.search_book())
        theme.button(sq, "查找", self.search_book,
                     bootstyle="primary outline").pack(side="right")
        fbox, self.find_tree = make_tree(search_tab, ["命中", "章节"], [190, 90],
                                         selectmode="browse", height=14,
                                         style="Reader.Treeview", stretch_all=True)
        fbox.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.find_tree.bind("<<TreeviewSelect>>", self._goto_hit)
        self.find_empty = theme.empty(search_tab, "搜索这本书",
                                      "输入关键词后回车，命中会显示章节与上下文",
                                      glyph="⌕")
        self.find_empty.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.9)

        # ---- 常驻词典面板 ----
        dict_tab = tk.Frame(right, bg=theme.CARD)
        self.dict_tab = dict_tab
        right.add(dict_tab, text="词典")
        dq = tk.Frame(dict_tab, bg=theme.CARD)
        dq.pack(fill="x", padx=10, pady=10)
        self.dict_query_box = dq
        theme.button(dq, "查词", lambda: self.dict_query(self.dict_entry.get()),
                     bootstyle="primary", width=5).pack(side="right")
        self.dict_entry = ttk.Entry(dq)
        self.dict_entry.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.dict_entry.bind("<Return>", lambda _e: self.dict_query(self.dict_entry.get()))
        self.dict_entry.bind("<KeyRelease>", self._dict_suggest)
        self.dict_suggest_box = tk.Listbox(dq, height=4, bd=0, relief="flat",
                                           bg=theme.CARD, fg=theme.TEXT,
                                           font=theme.font(9), highlightthickness=0)

        dcard = theme.card(dict_tab, style="Reader.Card.TFrame")
        dcard.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        self.dict_word = tk.Label(dcard, text="划词即查", bg=theme.CARD,
                                  fg=theme.TEXT, font=theme.font(14, True), anchor="w")
        self.dict_word.pack(fill="x", padx=12, pady=(12, 0))
        self.dict_phonetic = tk.Label(dcard, text="", bg=theme.CARD,
                                      fg=theme.PRIMARY, font=theme.font(10), anchor="w")
        self.dict_phonetic.pack(fill="x", padx=12, pady=(3, 0))
        self.dict_source = tk.Label(dcard, text="", bg=theme.CARD,
                                    fg=theme.MUTED, font=theme.font(8), anchor="w")
        self.dict_source.pack(fill="x", padx=12, pady=(2, 8))
        theme.divider(dcard).pack(fill="x", padx=12)
        dbx = tk.Frame(dcard, bg=theme.CARD)
        dbx.pack(fill="both", expand=True, padx=6, pady=8)
        self.dict_body = tk.Text(dbx, wrap="word", bd=0, relief="flat", bg=theme.CARD,
                                 fg=theme.TEXT, font=theme.font(10), width=10, spacing1=3,
                                 spacing3=5, state="disabled")
        self.dict_body.pack(side="left", fill="both", expand=True, padx=6)
        dsb = ttk.Scrollbar(dbx, orient="vertical", command=self.dict_body.yview)
        dsb.pack(side="right", fill="y")
        self.dict_body.configure(yscrollcommand=dsb.set)
        self._dict_placeholder()

        acts = tk.Frame(dict_tab, bg=theme.CARD)
        acts.pack(fill="x", padx=10, pady=(0, 6))
        theme.button(acts, "朗读", self.dict_speak,
                     bootstyle="secondary outline").pack(side="left", padx=(0, 4))
        self.dict_fav_btn = theme.button(acts, "收藏", self.dict_favorite,
                                         bootstyle="primary outline")
        self.dict_fav_btn.pack(side="left", padx=4)
        theme.button(acts, "复制", self.dict_copy,
                     bootstyle="secondary link").pack(side="left", padx=4)
        theme.button(acts, "◀", self.dict_back,
                     bootstyle="secondary link").pack(side="right", padx=2)
        theme.button(acts, "▶", self.dict_forward,
                     bootstyle="secondary link").pack(side="right", padx=2)
        hbox, self.dict_hist_tree = make_tree(dict_tab, ["最近查询"], [240],
                                              selectmode="browse", height=5,
                                              style="Reader.Treeview")
        hbox.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.dict_hist_tree.bind("<<TreeviewSelect>>", self._dict_history_pick)
        self._render_dict_history()

        menu = tk.Menu(self.app, tearoff=0)
        menu.add_command(label="查词", command=self.lookup_selection)
        menu.add_command(label="朗读选中文字", command=self.speak_selection)
        menu.add_command(label="加入标注", command=self.annotate_selection)
        menu.add_separator()
        menu.add_command(label="复制", command=self.copy_selection)
        # 页头右上角：专注模式入口（沉浸时页头隐藏，用 Esc 或悬浮按钮退出）
        self._tb_widgets["immersive"] = theme.button(
            self.actions, i18n.t("reader.immersive"), self.toggle_immersive,
            bootstyle="secondary outline")
        self._tb_widgets["immersive"].pack(side="right", padx=4)
        self._immersive_btn = tk.Button(
            center, text="退出专注  Esc", command=self.toggle_immersive,
            bg="#0F172A", fg="#FFFFFF", bd=0, relief="flat", padx=10, pady=4,
            font=theme.font(8), cursor="hand2", activebackground=theme.PRIMARY,
            activeforeground="#FFFFFF")
        self.context_menu = menu
        # 控件已全部创建：登记一次「跟随主题」的原生控件，之后切换只刷列表
        self._collect_theme_widgets()
        self._apply_shelf_view()
        self.apply_theme()
        self._apply_columns()

    def _side_tree(self, nb, label: str):
        frame = tk.Frame(nb, bg=theme.CARD)
        nb.add(frame, text=label)
        box, tv = make_tree(frame, [label], [240], selectmode="browse", height=16,
                            style="Reader.Treeview")
        box.pack(fill="both", expand=True, padx=10, pady=10)
        return frame, tv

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
        ttk.Scale(r, from_=9, to=28, orient="horizontal", length=170,
                  variable=self.size_var, command=apply).pack(side="left")
        tk.Label(r, textvariable=self.size_var, bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(theme.SIZE["xs"]), width=3).pack(side="left")

        r = row("字重")
        ttk.Combobox(r, textvariable=self.weight_var, state="readonly", width=19,
                     values=["常规", "加粗"]).pack(side="left")
        self.weight_var.trace_add("write", apply)

        r = row("行距")
        ttk.Scale(r, from_=1.0, to=2.6, orient="horizontal", length=170,
                  variable=self.line_var, command=apply).pack(side="left")
        tk.Label(r, textvariable=self.line_var, bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(theme.SIZE["xs"]), width=4).pack(side="left")

        r = row("段距")
        ttk.Scale(r, from_=0, to=32, orient="horizontal", length=170,
                  variable=self.para_var, command=apply).pack(side="left")
        tk.Label(r, textvariable=self.para_var, bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(theme.SIZE["xs"]), width=3).pack(side="left")

        r = row("页边距")
        ttk.Scale(r, from_=16, to=96, orient="horizontal", length=170,
                  variable=self.margin_var, command=apply).pack(side="left")
        tk.Label(r, textvariable=self.margin_var, bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(theme.SIZE["xs"]), width=3).pack(side="left")

        r = row("首行缩进")
        ttk.Scale(r, from_=0, to=4, orient="horizontal", length=170,
                  variable=self.indent_var, command=apply).pack(side="left")
        tk.Label(r, textvariable=self.indent_var, bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(theme.SIZE["xs"]), width=3).pack(side="left")

        r = row("对齐")
        ttk.Combobox(r, textvariable=self.align_var, state="readonly", width=19,
                     values=["左对齐", "居中"]).pack(side="left")
        self.align_var.trace_add("write", apply)

        r = row("亮度")
        ttk.Scale(r, from_=0.55, to=1.0, orient="horizontal", length=170,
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
                          padx=8, pady=5,
                          command=lambda k=key: self._pick_theme(k))
            b.grid(row=i // 3, column=i % 3, padx=3, pady=3, sticky="ew")
            chips.grid_columnconfigure(i % 3, weight=1)

        tip_row = tk.Frame(win, bg=theme.CARD)
        tip_row.pack(fill="x", padx=18, pady=(2, 14))
        tk.Label(tip_row, text="← / → 翻页  ·  Ctrl+F 搜索  ·  Ctrl+D 书签  ·  双击取词",
                 bg=theme.CARD, fg=theme.MUTED,
                 font=theme.font(theme.SIZE["2xs"])).pack(side="left")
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

    def _commit_reading_prefs(self) -> None:
        reverse = {v: k for k, v in theme.FONT_STACKS.items()}
        self.font_family = reverse.get(self.family_var.get(), "auto")
        self.font_size = int(self.size_var.get())
        self.font_weight = "bold" if self.weight_var.get() == "加粗" else "normal"
        self.line_space = round(float(self.line_var.get()), 2)
        self.para_space = int(self.para_var.get())
        self.page_margin = int(self.margin_var.get())
        self.first_indent = int(self.indent_var.get())
        self.align = "center" if self.align_var.get() == "居中" else "left"
        self.brightness = round(float(self.bright_var.get()), 2)
        layout = {"滚动模式": "scroll", "单页模式": "page",
                  "双页模式": "dual"}.get(self.mode_var.get(), "scroll")
        layout_changed = layout != self.layout
        self.layout = layout
        self.layout_var.set(layout)
        self.theme_name = self.preset_var.get() if hasattr(self, "preset_var") else self.theme_var.get()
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

    # ---------------- 数据 ----------------
    def on_show(self) -> None:
        if not getattr(self, "shelf", []):
            self.load_shelf()

    def load_shelf(self) -> None:
        self.app.run_async(svc.shelf, self._render_shelf)

    def refresh_shelf(self) -> None:
        """用户点「刷新」时绕过快照缓存，强制重扫一次。"""
        try:
            svc.invalidate_shelf()
        except Exception:  # noqa: BLE001 - 缓存失效失败也不该挡住刷新
            pass
        self.load_shelf()

    # ---------------- 书架：视图 / 排序 / 封面 ----------------
    def _set_shelf_view(self, mode: str) -> None:
        """切换封面 / 列表视图（方案 B：封面为默认视图）。"""
        if mode not in ("cover", "list") or mode == getattr(self, "shelf_view", ""):
            return
        self.shelf_view = mode
        self.app.save_pref("shelf_view", mode)
        self._apply_shelf_view()

    def _apply_shelf_view(self) -> None:
        cover = getattr(self, "shelf_view", "cover") == "cover"
        try:
            if cover:
                self.shelf_list_box.grid_remove()
                self.shelf_cover_box.grid()
            else:
                self.shelf_cover_box.grid_remove()
                self.shelf_list_box.grid()
        except (AttributeError, tk.TclError):
            return
        pal = self._tree_palette()
        for mode, lb in getattr(self, "_view_chips", {}).items():
            on = mode == self.shelf_view
            try:
                lb.configure(bg=pal["selected"] if on else pal["panel"],
                             fg=theme.PRIMARY if on else pal["muted"])
            except tk.TclError:
                pass
        if cover:
            self._render_covers(getattr(self, "shelf_rows", []))

    def _on_sort_changed(self) -> None:
        self.app.save_pref("shelf_sort", self.shelf_sort_var.get())
        self._filter_shelf()

    def _sort_books(self, books: list[dict]) -> list[dict]:
        """按当前排序规则返回新列表（不修改原数据）。"""
        mode = self.shelf_sort_var.get() if hasattr(self, "shelf_sort_var") else "最近"
        if mode == "书名":
            return sorted(books, key=lambda b: (b.get("title") or "").lower())
        if mode == "作者":
            return sorted(books, key=lambda b: ((b.get("author") or "").lower(),
                                                (b.get("title") or "").lower()))
        if mode == "进度":
            return sorted(books, key=lambda b: -float(
                (b.get("last") or {}).get("percent") or 0))
        # 默认「最近」：读过按最后阅读时间，没读过按文件修改时间
        return sorted(books, key=lambda b: -float(
            (b.get("last") or {}).get("at") or b.get("mtime") or 0))

    def _render_covers(self, books: list[dict]) -> None:
        """渲染两列封面网格；先上首字占位，封面图异步补。"""
        if not hasattr(self, "cover_inner"):
            return
        pal = self._tree_palette()
        for w in self.cover_inner.winfo_children():
            w.destroy()
        self._cover_widgets = []
        self._cover_labels = []
        self._cover_muted = []
        self._cover_line = []
        self._cover_imgs = {}
        self._cover_cards = {}
        for i, book in enumerate(books):
            self._cover_card(book, i // 2, i % 2, pal)
        self.cover_inner.update_idletasks()
        self.shelf_canvas.configure(scrollregion=self.shelf_canvas.bbox("all"))
        self._load_covers_async(books)

    def _cover_card(self, book: dict, row: int, col: int, pal: dict) -> None:
        key = book.get("key") or ""
        cur = key == getattr(self, "key_current", "")
        card = tk.Frame(self.cover_inner, bg=pal["panel"], highlightthickness=2,
                        highlightbackground=theme.PRIMARY if cur else pal["line"])
        card.grid(row=row, column=col, padx=3, pady=3, sticky="n")
        self._cover_cards[key] = card
        self._cover_widgets.append(card)

        # 固定 92×124 的封面位：真实封面与占位同尺寸，两列行高保持一致
        ph = tk.Frame(card, bg=pal["line"], width=92, height=124)
        ph.pack(padx=4, pady=(4, 2))
        ph.pack_propagate(False)
        img = tk.Label(ph, text=(book.get("title") or "?")[:1], bg=pal["line"],
                       fg=pal["muted"], font=theme.font(20, True))
        img.place(relx=0.5, rely=0.5, anchor="center")
        self._cover_imgs[key] = img
        self._cover_widgets.append(img)
        self._cover_muted.append(img)
        self._cover_line.append(ph)

        title = book.get("title") or "未命名"
        short = title if len(title) <= 9 else title[:8] + "…"
        tl = tk.Label(card, text=short, bg=pal["panel"], fg=pal["fg"],
                      font=theme.font(8), wraplength=92, justify="left", anchor="w")
        tl.pack(fill="x", padx=6)
        self._cover_widgets.append(tl)
        self._cover_labels.append(tl)

        # meta 行：进度在左、需转换徽章在右（不用 place，避免几何未定跑位）
        mrow = tk.Frame(card, bg=pal["panel"])
        mrow.pack(fill="x", padx=6, pady=(0, 4))
        pct = float((book.get("last") or {}).get("percent") or 0)
        ext = (book.get("ext") or "").lstrip(".").upper()
        ml = tk.Label(mrow, text=f"{pct:.0f}% · {ext}", bg=pal["panel"],
                      fg=pal["muted"], font=theme.font(7), anchor="w")
        ml.pack(side="left")
        self._cover_widgets.append(mrow)
        self._cover_widgets.append(ml)
        self._cover_muted.append(ml)
        if (book.get("kind") or "") == "mobi":
            tk.Label(mrow, text="需转换", bg="#D97706", fg="#FFFFFF",
                     font=theme.font(7, True), padx=3).pack(side="right")

        for w in (card, img, tl, ml):
            w.bind("<Button-1>", lambda _e, k=key: self._select_cover(k))
            w.bind("<Double-Button-1>", lambda _e, k=key: self.open_book(k))
            w.bind("<MouseWheel>", self._on_cover_wheel)

    def _select_cover(self, key: str) -> None:
        pal = self._tree_palette()
        for k, card in getattr(self, "_cover_cards", {}).items():
            try:
                card.configure(highlightbackground=theme.PRIMARY if k == key
                               else pal["line"])
            except tk.TclError:
                pass

    def _load_covers_async(self, books: list[dict]) -> None:
        """后台批量取封面（仅 EPUB），完成后回主线程贴图，避免开书架卡顿。"""
        if not books:
            return
        need = [b for b in books
                if (b.get("kind") or "") == "epub" and b.get("key")
                and b["key"] not in self._cover_cache
                and b["key"] not in self._cover_pending]
        if not need:
            self._apply_cover_images()
            return
        keys = [b["key"] for b in need]
        self._cover_pending.update(keys)

        def work():
            out = []
            for k in keys:
                try:
                    got = svc.book_cover(k)
                except Exception:  # noqa: BLE001 - 单本封面失败不影响整墙
                    got = None
                if got:
                    out.append((k, got[0]))
            return out

        def done(pairs):
            self._cover_pending.difference_update(keys)
            for k, path in pairs:
                self._cover_cache[k] = path
            self._apply_cover_images()

        self.run_async(work, done)

    def _apply_cover_images(self) -> None:
        """把已缓存的封面文件贴到对应卡片（主线程执行）。"""
        try:
            from PIL import Image, ImageTk
        except Exception:  # noqa: BLE001 - 未装 Pillow 时保留首字占位
            return
        for key, path in list(getattr(self, "_cover_cache", {}).items()):
            lbl = getattr(self, "_cover_imgs", {}).get(key)
            if lbl is None or not path:
                continue
            try:
                if not lbl.winfo_exists() or getattr(lbl, "_kb_cover", False):
                    continue
                im = Image.open(path).convert("RGB")
                im.thumbnail((92, 124))
                ph_img = ImageTk.PhotoImage(im)
            except Exception:  # noqa: BLE001 - 坏图退回占位
                continue
            lbl.configure(image=ph_img, text="")
            lbl.image = ph_img  # 防止 PhotoImage 被回收
            lbl._kb_cover = True

    def _paint_covers(self, pal: dict) -> None:
        """主题切换时刷新封面卡片配色（动态控件不在 _theme_* 登记表里）。"""
        for w in getattr(self, "_cover_widgets", ()):
            try:
                w.configure(bg=pal["panel"])
            except tk.TclError:
                pass
        for w in getattr(self, "_cover_labels", ()):
            try:
                w.configure(fg=pal["fg"])
            except tk.TclError:
                pass
        for w in getattr(self, "_cover_muted", ()):
            try:
                w.configure(fg=pal["muted"])
            except tk.TclError:
                pass
        for w in getattr(self, "_cover_line", ()):
            try:
                w.configure(bg=pal["line"])
            except tk.TclError:
                pass
        cur = getattr(self, "key_current", "")
        for k, card in getattr(self, "_cover_cards", {}).items():
            try:
                card.configure(highlightbackground=theme.PRIMARY if k == cur
                               else pal["line"])
            except tk.TclError:
                pass

    def _on_cover_resize(self, event) -> None:
        try:
            self.shelf_canvas.itemconfigure(self._cover_win, width=event.width)
        except tk.TclError:
            pass

    def _on_cover_wheel(self, event) -> None:
        if getattr(event, "delta", 0):
            self.shelf_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _render_shelf(self, books: list[dict]) -> None:
        self.shelf = books
        self._filter_shelf()

    def _filter_shelf(self) -> None:
        # shelf_rows 必须与树上显示的行一一对应：过滤后若仍按全量列表索引，
        # 点搜索结果会打开另一本书（验收实测：搜 Sherlock 却打开了《紅樓夢》）。
        q = self.shelf_q.get().strip().lower()
        view: list[dict] = []
        for b in getattr(self, "shelf", []):
            if q and q not in (b.get("title", "") + b.get("author", "")).lower():
                continue
            view.append(b)
        view = self._sort_books(view)
        rows = []
        tags: dict[int, str] = {}
        for i, b in enumerate(view):
            pct = float((b.get("last") or {}).get("percent") or 0)
            title = b.get("title", "")
            if (b.get("kind") or "") == "mobi":
                # 需 Calibre 转换：书名带格式后缀 + 橙色 tag，列表里一眼可辨
                ext = (b.get("ext") or "").lstrip(".").upper()
                title = f"{title} · {ext}"
                tags[i] = "needs"
            elif pct >= 99:
                tags[i] = "ok"
            rows.append((title, b.get("author", ""), f"{pct:.0f}%"))
        self.shelf_rows = view
        set_tree(self.shelf_tree, rows, tags, palette=self._tree_palette())
        if getattr(self, "shelf_view", "cover") == "cover":
            self._render_covers(view)

    def _open_selected(self, _event) -> None:
        sel = self.shelf_tree.selection()
        view = getattr(self, "shelf_rows", [])
        if not sel:
            return
        idx = self.shelf_tree.index(sel[0])
        if idx >= len(view):
            return
        self.open_book(view[idx]["key"])

    def _show_empty_error(self, message: str) -> None:
        """打开失败时给出明确的错误空状态，不继续显示上一本书的正文。

        复现场景：先打开一本正常书，再点一本损坏/未转换的书，旧版只弹一个
        一闪而过的 toast，正文仍是上一本、状态栏永远停在「正在准备这本书…」。
        """
        msg = str(message)
        try:
            inner = self.empty_view.winfo_children()[0]
            labels = [c for c in inner.winfo_children() if isinstance(c, tk.Label)]
            if len(labels) >= 2:
                labels[1].configure(text="这本书暂时打不开")
            if len(labels) >= 3:
                labels[2].configure(text=msg[:90], wraplength=330)
        except (IndexError, tk.TclError):
            pass
        self.empty_view.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.8)

    def open_book(self, key: str) -> None:
        self._flush_reading_stats()
        self.status_label.configure(text="正在准备这本书…")
        self.reader_busy.show("正在解析书籍…")
        self.empty_view.place_forget()

        def failed(e):
            self.reader_busy.hide()
            self.doc = None
            self.key_current = ""
            for w in (self.reader_text, self.reader_text2):
                w.configure(state="normal")
                w.delete("1.0", "end")
                w.configure(state="disabled")
            self.chapter_label.configure(text="未打开书籍")
            self.status_label.configure(text=f"打开失败：{str(e)[:60]}")
            self._show_empty_error(str(e))
            self.app.notify(f"打开失败：{e}", True)

        self.app.run_async(lambda: svc.book_document(key), lambda doc: self._opened(key, doc),
                           failed)

    def _opened(self, key: str, doc) -> None:
        self.reader_busy.hide()
        self.empty_view.place_forget()
        # 还原可能被错误态改写的空状态文案
        try:
            inner = self.empty_view.winfo_children()[0]
            labels = [c for c in inner.winfo_children() if isinstance(c, tk.Label)]
            if len(labels) >= 2:
                labels[1].configure(text="还没有打开的书")
            if len(labels) >= 3:
                labels[2].configure(
                    text="从左侧书架双击一本，或先把 EPUB 放进 inbox 目录")
        except (IndexError, tk.TclError):
            pass
        self.key_current = key
        self.doc = doc
        self.page = 0
        self.status_label.configure(text=f"{doc.word_count()} 字 · {len(doc.chapters)} 章")
        # 目录：优先用 EPUB 自带 nav/ncx（含层级），否则按 spine 章节生成
        items = doc.toc or [{"title": c.title, "chapter": i, "level": 0}
                            for i, c in enumerate(doc.chapters)]
        self.toc_chapters = [int(it.get("chapter", 0)) for it in items]
        self.toc_levels = [int(it.get("level", 0)) for it in items]
        set_tree(self.toc_tree,
                 [(("    " * min(2, lv)) + f"{it.get('title', '')}",)
                  for it, lv in zip(items, self.toc_levels)],
                 palette=self._tree_palette())
        pal = self._tree_palette()
        self.toc_tree.tag_configure("current", foreground=theme.PRIMARY,
                                    background=pal["selected"])
        self.toc_tree.tag_configure("sub", foreground=pal["muted"])
        # 自动字体按书的语言/正文决定，避免英文书被中文字体挤窄
        self._active_family = theme.resolve_family(
            self.font_family, doc.chapters[0].text[:400] if doc.chapters else "")
        self.refresh_bookmarks()
        meta = svc.book_meta(key)
        last = meta.get("last") or {}
        loc = last.get("cfi") or ""
        found = doc.locate(loc)
        if found:
            self.chapter, self.para, _ = found
        else:
            self.chapter, self.para = 0, 0
        self._select_cover(key)
        self._start_reading_session(key)
        self.render()

    # ---------------- 排版 ----------------
    def render(self) -> None:
        if not self.doc:
            return
        self.apply_theme()
        mode = self.layout_var.get()
        ch = self.doc.chapters[self.chapter]
        if mode in ("page", "dual"):
            self._build_pages()
            self.page = min(self.page, len(self.pages) - 1)
            if mode == "dual":
                self.page -= self.page % 2  # 双页始终从偶数页起，左右成对
            blocks = self.pages[self.page]
            self._fill_text(self.reader_text, blocks)
            if self.page + 1 < len(self.pages):
                other = self.pages[self.page + 1]
            elif mode == "dual":
                # 本章只剩一页（短章/单页章）时右栏不再空白，续显下一章开头，
                # 贴近 Koodo Reader 双页「整书连续」的观感。
                other = self._dual_preview()
            else:
                other = []
            self._fill_text(self.reader_text2, other, mapping=False)
            self.para = blocks[0][0] if blocks else 0
            total = len(self.pages)
            shown = (self.page // 2 + 1, (total + 1) // 2) if mode == "dual" \
                else (self.page + 1, total)
            self.progress_label.configure(
                text=f"{self.doc.progress(self.chapter, self.para):.1f}%"
                     f"  ·  第 {shown[0]}/{shown[1]} 页")
        else:
            self._fill_text(self.reader_text, list(enumerate(ch.blocks)))
            self.reader_text.yview_moveto(0)
            self.app.after(30, self._restore_para)
            self._update_percent()
        # 工具栏宽度有限，章节名过长时截断，避免把右侧按钮挤成 0 宽
        short = ch.title if len(ch.title) <= 22 else ch.title[:21] + "…"
        self.chapter_label.configure(
            text=f"{short}  ·  第 {self.chapter + 1}/{len(self.doc.chapters)} 章")
        self.chapter_scale.configure(to=max(0, len(self.doc.chapters) - 1))
        self.chapter_scale.set(self.chapter)
        self._highlight_toc()
        self._draw_mini_map()

    def _fill_text(self, widget: tk.Text, blocks: list[tuple[int, dict]],
                   mapping: bool = True) -> None:
        """把一组段落写进指定文本控件；主控件同时维护行→段映射。"""
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        if mapping:
            self.line_map.clear()
        for pi, block in blocks:
            if mapping:
                line = int(widget.index("end-1c").split(".")[0])
                self.line_map[line] = pi
            widget.insert("end", block["text"] + "\n\n", block["kind"])
        widget.tag_add("para_start", "1.0")
        widget.configure(state="disabled")
        widget.yview_moveto(0)

    def _dual_preview(self) -> list[tuple[int, dict]]:
        """双页模式下本章只剩一页时，右页续显下一章开头，避免半屏空白。

        Koodo Reader 的双页是整书连续排布，跨章时右页自然接下一章；本实现
        按章分页，故在章末补一段「续读预览」。它只写右页控件（mapping=False），
        不进 line_map、不参与进度/书签/CFI，翻页时也不会被当作本章内容。
        最后一章右侧留白是正常收尾，不强行造内容。
        """
        if not self.doc or self.chapter + 1 >= len(self.doc.chapters):
            return []
        nxt = self.doc.chapters[self.chapter + 1]
        if not nxt.blocks:
            return []
        w = self.reader_text2
        f = tkfont.Font(family=self._active_family, size=self.font_size,
                        weight=self.font_weight)
        line_h = max(1, f.metrics()["linespace"])
        capacity = max(3, max(180, w.winfo_height() - 56) // line_h - 1)
        # 双页每栏约为半宽，再给一个字符安全上限，防止超长段落撑爆右栏
        char_cap = max(160, capacity * 26)
        w.configure(state="normal")
        w.delete("1.0", "end")
        spans: list[int] = []
        for b in nxt.blocks:
            before = int(w.index("end-1c").split(".")[0])
            w.insert("end", b["text"] + "\n\n", b["kind"])
            spans.append(int(w.index("end-1c").split(".")[0]) - before)
        w.delete("1.0", "end")
        w.configure(state="disabled")
        out: list[tuple[int, dict]] = []
        used = chars = 0
        for i, b in enumerate(nxt.blocks):
            span = spans[i] if i < len(spans) else 1
            text = b["text"]
            if used + span <= capacity and chars + len(text) <= char_cap:
                out.append((i, b))
                used += span
                chars += len(text)
                continue
            room_lines, room_chars = capacity - used, char_cap - chars
            if room_lines >= 2 and room_chars >= 40:
                cpl = max(1.0, len(text) / max(1, span))
                budget = max(40, min(room_chars, int(room_lines * cpl * 0.8)))
                end = min(len(text), budget)
                if end < len(text):
                    end = self._nice_cut(text, 0, end)
                out.append((i, {"kind": b["kind"], "text": text[:end]}))
            break
        return out

    @staticmethod
    def _nice_cut(text: str, start: int, end: int) -> int:
        """在片段末尾附近优先按换行/句读断开，避免把词或句子劈成两半。"""
        lo = start + max(1, int((end - start) * 0.6))
        for sep in ("\n", "。", "！", "？", "；", ". ", "! ", "? ", "; ", "，", ", ", " "):
            pos = text.rfind(sep, lo, end)
            if pos > lo:
                return pos + len(sep)
        return end

    def _build_pages(self) -> None:
        """按真实显示行数分页；超长单段按可视行数切片，避免整块挤爆一页。

        部分古籍（如《紅樓夢》）把整回正文塞进一个 <p>，单段可达 4.8 万字、
        折合 450 个显示行。若按「整段」分页，这一页会有 16 倍内容溢出视野，
        而分页模式又隐藏滚动条 —— 用户永远读不到。这里把超长段落切成若干
        「虚拟块」，沿用原段落索引，因此进度、书签与 CFI 定位完全不受影响。
        """
        ch = self.doc.chapters[self.chapter]
        if not ch.blocks:
            self.pages = [[(0, {"kind": "body", "text": "（本章为空）"})]]
            self.page = 0
            return
        w = self.reader_text
        w.configure(state="normal")
        w.delete("1.0", "end")
        starts: list[int] = []
        for _pi, block in enumerate(ch.blocks):
            starts.append(int(w.index("end-1c").split(".")[0]))
            w.insert("end", block["text"] + "\n\n", block["kind"])
        total_lines = int(w.index("end-1c").split(".")[0])
        w.delete("1.0", "end")
        w.configure(state="disabled")
        spans = [(starts[i + 1] if i + 1 < len(starts) else total_lines) - starts[i]
                 for i in range(len(ch.blocks))]
        f = tkfont.Font(family=self._active_family, size=self.font_size,
                        weight=self.font_weight)
        line_h = max(1, f.metrics()["linespace"])
        height = max(180, w.winfo_height() - 56)
        capacity = max(3, height // line_h - 1)  # 留一行余量吸收段间距误差

        units: list[tuple[int, dict, int]] = []  # (原段索引, 片段, 估算行数)
        for i, block in enumerate(ch.blocks):
            span = spans[i]
            if span <= capacity:
                units.append((i, block, span))
                continue
            text = block["text"]
            cpl = max(1.0, len(text) / max(1, span))  # 实测每行字符数
            budget = max(120, int(capacity * cpl * 0.80))
            start, n = 0, len(text)
            while start < n:
                end = min(n, start + budget)
                if end < n:
                    end = self._nice_cut(text, start, end)
                piece = text[start:end]
                piece_lines = min(capacity, max(1, int(len(piece) / cpl) + 1))
                units.append((i, {"kind": block["kind"], "text": piece}, piece_lines))
                start = end

        pages: list[list[tuple[int, dict]]] = []
        cur: list[tuple[int, dict]] = []
        used = 0
        for pi, block, span in units:
            if cur and used + span > capacity:
                pages.append(cur)
                cur, used = [], 0
            cur.append((pi, block))
            used += span
        if cur:
            pages.append(cur)
        self.pages = pages or [[(0, {"kind": "body", "text": "（本章为空）"})]]
        self.page = min(self.page, len(self.pages) - 1)

    def _restore_para(self) -> None:
        if not self.doc or self.layout_var.get() in ("page", "dual"):
            return
        target = None
        for line, pi in sorted(self.line_map.items()):
            if pi >= self.para:
                target = f"{line}.0"
                break
        if target:
            self.reader_text.see(target)

    def _on_scroll(self, *args) -> None:
        self.reader_scroll.set(*args)
        if self.doc and self.layout_var.get() == "scroll":
            self._update_percent()
            now = time.time()
            if now - self.last_save > 2.5:
                self.last_save = now
                self.save_current()

    def _current_para(self) -> int:
        try:
            line = int(self.reader_text.index("@0,0").split(".")[0])
            keys = sorted(self.line_map)
            best = 0
            for k in keys:
                if k <= line:
                    best = self.line_map[k]
                else:
                    break
            return best
        except Exception:
            return self.para

    def _update_percent(self) -> None:
        if not self.doc:
            return
        self.para = self._current_para()
        pct = self.doc.progress(self.chapter, self.para)
        self.progress_label.configure(text=f"{pct:.1f}%  ·  第 {self.chapter + 1}/{len(self.doc.chapters)} 章")

    def current_loc(self) -> str:
        if not self.doc:
            return ""
        ch = self.doc.chapters[self.chapter]
        if self.layout_var.get() in ("page", "dual") and self.pages:
            pi = self.pages[self.page][0][0] if self.pages[self.page] else 0
        else:
            pi = self.para
        return ch.locator(pi, 0)

    def save_current(self) -> None:
        if not self.doc or not self.key_current:
            return
        pct = self.doc.progress(self.chapter, self.para)
        svc.save_progress(self.key_current, pct, self.current_loc(),
                          self.doc.chapters[self.chapter].title)

    # ---------------- 交互 ----------------
    def next(self) -> None:
        if not self.doc:
            return
        self._session_pages = getattr(self, "_session_pages", 0) + 1
        mode = self.layout_var.get()
        if mode in ("page", "dual"):
            step = 2 if mode == "dual" else 1
            if self.page + step < len(self.pages):
                self.page += step
                self.render()
            elif self.chapter < len(self.doc.chapters) - 1:
                self.chapter += 1
                self.page = 0
                self.render()
        else:
            top, bottom = self.reader_text.yview()
            if bottom < 0.98:
                self.reader_text.yview_moveto(min(1.0, top + 0.9))
            elif self.chapter < len(self.doc.chapters) - 1:
                self.chapter += 1
                self.para = 0
                self.render()
        self.save_current()

    def prev(self) -> None:
        if not self.doc:
            return
        self._session_pages = getattr(self, "_session_pages", 0) + 1
        mode = self.layout_var.get()
        if mode in ("page", "dual"):
            step = 2 if mode == "dual" else 1
            if self.page - step >= 0:
                self.page -= step
                self.render()
            elif self.chapter > 0:
                self.chapter -= 1
                self.page = 0
                self._build_pages()
                self.page = max(0, len(self.pages) - (2 if mode == "dual" else 1))
                self.page -= self.page % 2 if mode == "dual" else 0
                self.render()
        else:
            top, _bottom = self.reader_text.yview()
            if top > 0.02:
                self.reader_text.yview_moveto(max(0.0, top - 0.9))
            elif self.chapter > 0:
                self.chapter -= 1
                self.para = 0
                self.render()
        self.save_current()

    def on_mouse_wheel(self, event) -> None:
        """分页模式下滚轮翻页；滚动模式交给 Tk 原生滚动。"""
        if not self.doc or self.layout_var.get() not in ("page", "dual"):
            return
        if self._wheel_job:
            return
        delta = getattr(event, "delta", 0)
        if delta == 0:
            return
        if delta > 0:
            self.prev()
        else:
            self.next()
        self._wheel_job = self.app.after(220, self._clear_wheel)

    def _clear_wheel(self) -> None:
        self._wheel_job = ""

    def font_up(self) -> None:
        self.font_size = min(28, self.font_size + 1)
        self._font_changed()

    def font_down(self) -> None:
        self.font_size = max(9, self.font_size - 1)
        self._font_changed()

    def _font_changed(self) -> None:
        self.app.save_pref("reader_font_size", self.font_size)
        if hasattr(self, "size_var"):
            self.size_var.set(self.font_size)
        self._commit_reading_prefs()

    def _layout_changed(self) -> None:
        self.layout = self.layout_var.get()
        self.app.save_pref("reader_layout", self.layout)
        if hasattr(self, "mode_var"):
            self.mode_var.set({"scroll": "滚动模式", "page": "单页模式",
                               "dual": "双页模式"}.get(self.layout, "滚动模式"))
        self._apply_columns()
        self.app.update_idletasks()
        if self.doc:
            self.page = 0
            self.render()

    def _theme_changed(self) -> None:
        self.theme_name = self.theme_var.get()
        self.app.save_pref("reader_theme", self.theme_name)
        if hasattr(self, "preset_var"):
            self.preset_var.set(self.theme_name)
        self.apply_theme()
        if self.doc:
            self.render()

    def _tree_palette(self) -> dict:
        """表格/标签页配色跟随当前阅读主题，避免夜间模式下残留白行。"""
        name = self.theme_var.get() if hasattr(self, "theme_var") else self.theme_name
        t = theme.resolve(name)
        panel = self._dim(t["surface"], self.brightness)
        line = self._dim(t["border"], self.brightness)
        return {
            "even": panel,
            "odd": theme.mix(panel, line, 0.55),
            "fg": self._dim(t["text"], self.brightness),
            "ok": theme.SUCCESS if name not in ("dark", "black") else "#86EFAC",
            "panel": panel,
            "line": line,
            "muted": self._dim(t["muted"], self.brightness),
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
                      foreground=[("selected", theme.PRIMARY)])
        except Exception:  # noqa: BLE001 - 主题元素缺失时保持全局样式
            pass
        # 阅读器内所有表格统一重刷斑马纹
        for tv in (self.shelf_tree, self.toc_tree, self.bookmark_tree,
                   self.find_tree, self.dict_hist_tree):
            try:
                tv.tag_configure("even", background=pal["even"], foreground=pal["fg"])
                tv.tag_configure("odd", background=pal["odd"], foreground=pal["fg"])
                tv.tag_configure("current", foreground=theme.PRIMARY,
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
        fg = self._dim(t["fg"], self.brightness)
        heading = self._dim(t["heading"], self.brightness)
        muted = self._dim(t["muted"], self.brightness)
        family = self._active_family
        weight = self.font_weight
        # 面板/表格/标签页与正文同步（仅阅读器，其他页面保持浅色）
        self._apply_chrome_theme(self._tree_palette())
        extra = max(0, int((self.line_space - 1.0) * self.font_size * 0.8))
        indent = self.first_indent * self.font_size
        head_size = self.font_size + (2 if self.layout_var.get() == "dual" else 4)
        for w in (self.reader_text, self.reader_text2):
            w.configure(bg=bg, fg=fg, font=(family, self.font_size, weight),
                        padx=self.page_margin, pady=28,
                        spacing1=extra, spacing3=self.para_space,
                        selectbackground=t["sel"], insertbackground=fg)
            w.tag_configure("heading", foreground=heading,
                            font=(family, head_size, "bold"),
                            spacing1=extra + 10, spacing3=self.para_space + 6,
                            justify=self.align, lmargin1=0)
            w.tag_configure("body", foreground=fg, justify=self.align,
                            lmargin1=indent)
            w.tag_configure("list", foreground=fg, justify=self.align,
                            lmargin1=indent + 18, lmargin2=30)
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

    def _highlight_toc(self) -> None:
        """当前章在目录里加粗高亮，Koodo 式阅读位置反馈。"""
        items = self.toc_tree.get_children()
        if not items:
            return
        chapters = getattr(self, "toc_chapters", [])
        levels = getattr(self, "toc_levels", [])
        for i, iid in enumerate(items):
            cur = i < len(chapters) and chapters[i] == self.chapter
            sub = i < len(levels) and levels[i] > 0
            self.toc_tree.item(iid, tags=("current",) if cur else (("sub",) if sub else ()))

    def _scrub_chapter(self, _value) -> None:
        if not self.doc:
            return
        try:
            idx = int(round(float(self.chapter_scale.get())))
        except (ValueError, tk.TclError):
            return
        self.status_label.configure(text=f"跳转到：{self.doc.chapters[idx].title[:22]}")

    def _commit_chapter(self, _event) -> None:
        if not self.doc:
            return
        idx = int(round(float(self.chapter_scale.get())))
        if idx != self.chapter:
            self.chapter = idx
            self.page = 0
            self.para = 0
            self.render()
            self.save_current()

    def on_key(self, event) -> None:
        if event.keysym == "F11":
            self.toggle_immersive()
            return "break"
        if event.keysym == "Escape" and getattr(self, "_immersive", False):
            self.toggle_immersive()
            return "break"
        ctrl = bool(event.state & 0x0004)
        key = event.keysym.lower()
        if ctrl and key == "d":
            self.add_bookmark()
            return "break"
        if ctrl and key == "f":
            self.find_entry.focus_set()
            return "break"
        if ctrl and key == "t":
            names = list(theme.READER_THEMES)
            idx = (names.index(self.theme_var.get()) + 1) % len(names) \
                if self.theme_var.get() in names else 0
            self.theme_var.set(names[idx])
            self._theme_changed()
            return "break"
        if ctrl and key in ("equal", "plus"):
            self.font_up()
            return "break"
        if ctrl and key == "minus":
            self.font_down()
            return "break"
        if event.keysym in ("Right", "Next", "space", "Return"):
            self.next()
            return "break"
        if event.keysym in ("Left", "Prior", "BackSpace"):
            self.prev()
            return "break"

    # ---------------- 划词 / 双击取词 ----------------
    def _word_at(self, event) -> str:
        """光标处的词：先取该行文本，再用词典做正向最大匹配。"""
        try:
            idx = self.reader_text.index(f"@{event.x},{event.y}")
            line = int(idx.split(".")[0])
            col = int(idx.split(".")[1])
            text = self.reader_text.get(f"{line}.0", f"{line}.end")
        except (ValueError, tk.TclError):
            return ""
        word = svc.dict_segment(text, col)
        if not word:
            return ""
        start = text.rfind(word, 0, col + 1)
        if start >= 0:
            self.reader_text.tag_remove("sel", "1.0", "end")
            self.reader_text.tag_add("sel", f"{line}.{start}", f"{line}.{start + len(word)}")
        return word

    def on_right_click(self, event) -> None:
        if not self.selected_text():
            self._word_at(event)
        self.context_menu.tk_popup(event.x_root, event.y_root)

    def on_double_click(self, event) -> None:
        word = self._word_at(event) or self.selected_text()
        if word:
            self.dict_query(word, popup=True, event=event)

    def on_selection_release(self, _event) -> None:
        """拖选后自动查词（短延时去重，不抢焦点）。"""
        if self._dict_job:
            self.app.after_cancel(self._dict_job)
        self._dict_job = self.app.after(320, self._lookup_selection_quiet)

    def _lookup_selection_quiet(self) -> None:
        word = self.selected_text()
        if word and len(word) <= 16:
            self.dict_query(word)

    def selected_text(self) -> str:
        try:
            return self.reader_text.get("sel.first", "sel.last").strip()
        except tk.TclError:
            return ""

    def copy_selection(self) -> None:
        s = self.selected_text()
        if s:
            self.app.clipboard_clear()
            self.app.clipboard_append(s)

    def lookup_selection(self) -> None:
        word = self.selected_text()
        if word:
            self.dict_query(word, popup=True)

    # ---------------- 词典面板 ----------------
    def focus_dictionary(self) -> None:
        self.side_tabs.select(self.dict_tab)
        self.dict_entry.focus_set()

    def _dict_placeholder(self) -> None:
        self.dict_word.configure(text="划词即查")
        self.dict_phonetic.configure(text="")
        self.dict_source.configure(text="双击正文中的字或词，也可以直接输入")
        self.dict_body.configure(state="normal")
        self.dict_body.delete("1.0", "end")
        self.dict_body.insert("1.0",
                              "支持中文单字、词与英文单词。\n\n"
                              "查询全程离线：内置词表 + CC-CEDICT + 自定义 StarDict。")
        self.dict_body.configure(state="disabled")
        self.dict_current = {}

    def dict_query(self, word: str, popup: bool = False, event=None,
                   from_history: bool = False) -> None:
        word = (word or "").strip()
        if not word:
            return
        if popup or not from_history:
            self.side_tabs.select(self.dict_tab)
        self.dict_entry.delete(0, "end")
        self.dict_entry.insert(0, word)
        self.dict_word.configure(text=word)
        self.dict_phonetic.configure(text="查询中…")
        self.dict_source.configure(text="")
        self.dict_body.configure(state="normal")
        self.dict_body.delete("1.0", "end")
        self.dict_body.configure(state="disabled")

        def done(res):
            self._dict_done(word, res, popup, event, from_history)

        self.app.run_async(lambda: svc.dict_lookup(word), done,
                           lambda e: self.app.notify(f"查词失败：{e}", True))

    def _dict_done(self, word: str, res: dict, popup: bool, event,
                   from_history: bool) -> None:
        self.dict_current = res or {}
        found = bool(res and res.get("found"))
        self.dict_word.configure(text=res.get("word", word) if found else word)
        self.dict_phonetic.configure(text=res.get("phonetic", "") if found else "")
        src = res.get("source", "") if found else ""
        if res and res.get("suggestions"):
            src += (" · " if src else "") + "试试：" + "、".join(res["suggestions"][:5])
        self.dict_source.configure(text=src or "未找到匹配词条")
        self.dict_body.configure(state="normal")
        self.dict_body.delete("1.0", "end")
        if found:
            for i, entry in enumerate(res.get("entries", []), 1):
                self.dict_body.insert("end", f"{i}.  {entry}\n\n")
        else:
            self.dict_body.insert("end",
                                  "词典里暂时没有这个词。\n\n"
                                  "可以检查拼写，或把 CC-CEDICT / StarDict 放到 dictionary 目录后重启程序。")
        self.dict_body.configure(state="disabled")
        faved = any(x.get("word") == word for x in svc.dict_favorites())
        try:
            self.dict_fav_btn.configure(bootstyle="success outline" if faved
                                        else "primary outline")
        except Exception:  # noqa: BLE001
            pass

        if not from_history and word != (self.dict_history[-1] if self.dict_history else ""):
            self.dict_history.append(word)
            self.dict_history = self.dict_history[-30:]
            self.dict_pos = len(self.dict_history) - 1
            self.app.save_pref("dict_history", self.dict_history)
            self._render_dict_history()
        if popup and event is not None:
            self._dict_popup_show(self.dict_current, event)

    def _dict_suggest(self, _event=None) -> None:
        q = self.dict_entry.get().strip()
        box = self.dict_suggest_box
        if len(q) < 1:
            box.place_forget()
            return
        try:
            items = svc.dict_suggest(q, 6)
        except Exception:  # noqa: BLE001
            items = []
        if not items:
            box.place_forget()
            return
        box.delete(0, "end")
        for item in items:
            box.insert("end", item)
        box.place(in_=self.dict_query_box,
                  x=self.dict_entry.winfo_x(),
                  y=self.dict_entry.winfo_y() + self.dict_entry.winfo_height() + 2,
                  width=max(160, self.dict_entry.winfo_width()))

        def pick(_e):
            sel = box.curselection()
            if not sel:
                return
            word = box.get(sel[0])
            box.place_forget()
            self.dict_query(word)

        box.bind("<ButtonRelease-1>", pick)


    def _render_dict_history(self) -> None:
        rows = [(w,) for w in reversed(self.dict_history)]
        set_tree(self.dict_hist_tree, rows, palette=self._tree_palette())

    def _dict_history_pick(self, _event) -> None:
        sel = self.dict_hist_tree.selection()
        if not sel:
            return
        idx = len(self.dict_history) - 1 - self.dict_hist_tree.index(sel[0])
        if 0 <= idx < len(self.dict_history):
            self.dict_pos = idx
            self.dict_query(self.dict_history[idx], from_history=True)

    def dict_back(self) -> None:
        if self.dict_pos > 0:
            self.dict_pos -= 1
            self.dict_query(self.dict_history[self.dict_pos], from_history=True)

    def dict_forward(self) -> None:
        if self.dict_pos < len(self.dict_history) - 1:
            self.dict_pos += 1
            self.dict_query(self.dict_history[self.dict_pos], from_history=True)

    def dict_speak(self) -> None:
        text = self.dict_current.get("word", "") if self.dict_current else self.dict_entry.get()
        if not text:
            return
        self.app.run_async(lambda: svc.tts_synth(text),
                           lambda info: play_wav(info["bytes"]),
                           lambda e: self.app.notify(str(e), True))

    def dict_copy(self) -> None:
        res = self.dict_current or {}
        text = "\n".join([res.get("word", ""), res.get("phonetic", ""),
                          *res.get("entries", [])]).strip()
        if text:
            self.app.clipboard_clear()
            self.app.clipboard_append(text)
            self.app.notify("释义已复制")

    def dict_favorite(self) -> None:
        res = self.dict_current or {}
        word = res.get("word") or self.dict_entry.get().strip()
        if not word:
            return
        items = svc.dict_favorite(word, res)
        faved = any(x.get("word") == word for x in items)
        self.dict_fav_btn.configure(bootstyle="success outline" if faved
                                    else "primary outline")
        self.app.notify("已收藏到生词本" if faved else "已取消收藏")

    def _dict_popup_show(self, res: dict, event) -> None:
        """双击取词时，在光标旁显示轻量释义卡，不打断阅读。"""
        if not res or not res.get("found"):
            return
        if self._dict_popup is not None:
            try:
                self._dict_popup.destroy()
            except tk.TclError:
                pass
        pop = tk.Toplevel(self.app)
        pop.overrideredirect(True)
        pop.attributes("-topmost", True)
        card = theme.card(pop)
        card.pack(padx=1, pady=1)
        head = tk.Frame(card, bg=theme.CARD)
        head.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(head, text=res.get("word", ""), bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(13, True)).pack(side="left")
        if res.get("phonetic"):
            tk.Label(head, text=res["phonetic"], bg=theme.CARD, fg=theme.PRIMARY,
                     font=theme.font(9)).pack(side="left", padx=8)
        body = tk.Frame(card, bg=theme.CARD)
        body.pack(fill="x", padx=12, pady=(0, 10))
        for entry in res.get("entries", [])[:2]:
            tk.Label(body, text="· " + entry[:70], bg=theme.CARD, fg=theme.TEXT,
                     font=theme.font(9), wraplength=300,
                     justify="left").pack(anchor="w")
        theme.button(body, "在词典中查看 →", self.focus_dictionary,
                     bootstyle="primary link").pack(anchor="w", pady=(6, 0))
        x = min(event.x_root + 14, self.app.winfo_screenwidth() - 340)
        y = min(event.y_root + 14, self.app.winfo_screenheight() - 180)
        pop.geometry(f"+{max(4, x)}+{max(4, y)}")
        self._dict_popup = pop
        pop.after(6000, lambda: self._dict_popup_close(pop))

    def _dict_popup_close(self, pop) -> None:
        try:
            pop.destroy()
        except tk.TclError:
            pass
        if self._dict_popup is pop:
            self._dict_popup = None

    # ---------------- 响应式 / 沉浸 ----------------
    def toggle_side_panels(self) -> None:
        self._compact = not self._compact
        self._apply_columns()

    def toggle_immersive(self) -> None:
        """专注模式：隐藏页头、工具栏与两侧栏，正文独占窗口。"""
        self._immersive = not getattr(self, "_immersive", False)
        self._apply_immersive()

    def _apply_immersive(self) -> None:
        on = getattr(self, "_immersive", False)
        try:
            if on:
                self._pre_compact = self._compact
                self.header_box.pack_forget()
                self.header_divider.pack_forget()
                self.toolbar_bar.master.grid_remove()
                self.reader_body.pack_configure(padx=0, pady=0)
                # 连全局导航与顶栏一起收起，正文才真正独占窗口
                self.app.sidebar.grid_remove()
                self.app.top_bar.grid_remove()
                self._immersive_btn.place(relx=0.995, rely=0.012, anchor="ne")
            else:
                self.header_divider.pack(fill="x", padx=28, pady=(16, 0),
                                         before=self.reader_body)
                self.header_box.pack(fill="x", padx=28, pady=(22, 0),
                                     before=self.header_divider)
                self.toolbar_bar.master.grid()
                self.reader_body.pack_configure(padx=20, pady=(0, 18))
                if getattr(self.app, "_sidebar_visible", True):
                    self.app.sidebar.grid()
                self.app.top_bar.grid()
                self._immersive_btn.place_forget()
        except (AttributeError, tk.TclError):
            pass
        self._apply_columns()
        if self.doc:
            self.render()

    def _apply_columns(self) -> None:
        body = self.center_card.master
        mode = self.layout_var.get()
        dual = bool(self.doc) and mode == "dual"
        immersive = getattr(self, "_immersive", False)
        if self._compact or immersive:
            self.left_panel.grid_remove()
            self.right_panel.grid_remove()
            body.grid_columnconfigure(0, weight=0, minsize=0)
            body.grid_columnconfigure(2, weight=0, minsize=0)
            self._auto_hidden_right = False
        else:
            self.left_panel.grid()
            body.grid_columnconfigure(0, weight=0, minsize=230)
            # 双页 + 非宽屏：自动收起右栏，避免两页各被压到 200px 以下
            # （1160 以下会先走 compact，无需重复处理）
            auto_hide = dual and self.app.winfo_width() < 1360
            self._auto_hidden_right = auto_hide
            if auto_hide:
                self.right_panel.grid_remove()
                body.grid_columnconfigure(2, weight=0, minsize=0)
            else:
                self.right_panel.grid()
                body.grid_columnconfigure(2, weight=0, minsize=280)
        center = self.center_card
        if dual:
            center.grid_columnconfigure(0, weight=1, minsize=180)
            center.grid_columnconfigure(2, weight=1, minsize=180)
            self.reader_text2.grid()
        else:
            center.grid_columnconfigure(0, weight=1, minsize=200)
            center.grid_columnconfigure(2, weight=0, minsize=0)
            self.reader_text2.grid_remove()
        # 分页按可视行数估算，字体/宽度变化仍可能让某页多出一两行；
        # 保留细滚动条作为兜底，保证任何书籍都不会出现「内容在视野外读不到」。
        self.reader_scroll.grid()
        if mode == "dual":
            self.reader_scroll2.grid()
        else:
            self.reader_scroll2.grid_remove()

    # ---------------- 章节迷你地图 ----------------
    def _draw_mini_map(self) -> None:
        """按章节块数比例画整书密度条；当前章高亮，点击跳转。"""
        c = getattr(self, "mini_map", None)
        if c is None:
            return
        try:
            pal = self._tree_palette()
            c.configure(bg=pal["panel"])
            c.delete("all")
            w, h = max(1, c.winfo_width()), max(6, c.winfo_height())
            if not self.doc or not self.doc.chapters:
                self._mini_spans = []
                return
            total = sum(max(1, len(ch.blocks)) for ch in self.doc.chapters)
            x = 0.0
            spans = []
            for i, ch in enumerate(self.doc.chapters):
                span = max(1, len(ch.blocks)) / total * w
                color = theme.PRIMARY if i == self.chapter else pal["line"]
                c.create_rectangle(x, 2, x + max(1.0, span - 1), h - 2,
                                   fill=color, outline="")
                spans.append((x, x + span))
                x += span
            self._mini_spans = spans
        except (AttributeError, tk.TclError):
            pass

    def _on_mini_map_click(self, event) -> None:
        if not self.doc or not self.doc.chapters:
            return
        w = max(1, self.mini_map.winfo_width())
        ratio = min(1.0, max(0.0, float(event.x) / w))
        total = sum(max(1, len(ch.blocks)) for ch in self.doc.chapters)
        target, acc = ratio * total, 0
        for i, ch in enumerate(self.doc.chapters):
            acc += max(1, len(ch.blocks))
            if target <= acc:
                self._jump_chapter(i)
                return
        self._jump_chapter(len(self.doc.chapters) - 1)

    def _jump_chapter(self, idx: int) -> None:
        self.chapter = max(0, min(idx, len(self.doc.chapters) - 1))
        self.para = 0
        self.page = 0
        self.render()
        self.save_current()

    # ---------------- 阅读统计 ----------------
    def _start_reading_session(self, key: str) -> None:
        self._flush_reading_stats()
        self._stats_key = key
        self._session_start = time.time()
        self._session_seconds = 0.0
        self._session_pages = 0
        self._tick_stats()

    def _flush_reading_stats(self) -> None:
        """把本次阅读时长/页数累加到 reading-stats.json（切书或离开页面时）。"""
        key = getattr(self, "_stats_key", "")
        start = getattr(self, "_session_start", 0.0)
        if not key or not start:
            return
        total = getattr(self, "_session_seconds", 0.0) + max(0.0, time.time() - start)
        pages = getattr(self, "_session_pages", 0)
        if total >= 1 or pages:
            try:
                svc.add_reading_time(key, total, pages)
            except Exception as exc:  # noqa: BLE001 - 统计失败不影响阅读
                logs.log_exception("阅读统计写入失败", exc, "reader")
        self._session_seconds = 0.0
        self._session_pages = 0
        self._session_start = time.time() if key else 0.0

    def _tick_stats(self) -> None:
        if self._stats_job:
            try:
                self.app.after_cancel(self._stats_job)
            except Exception:  # noqa: BLE001
                pass
        self._stats_job = ""
        if not getattr(self, "_session_start", 0.0):
            return
        total = getattr(self, "_session_seconds", 0.0) + max(
            0.0, time.time() - self._session_start)
        mins = int(total // 60)
        text = f"本次 {mins} 分钟" if mins else "本次 <1 分钟"
        try:
            self.stats_label.configure(text=text)
        except tk.TclError:
            return
        self._stats_job = self.app.after(30000, self._tick_stats)

    def on_resize(self, width: int, _height: int) -> None:
        want = width < 1160
        changed = want != self._compact
        if changed:
            self._compact = want
        self._apply_columns()
        if self.doc and self.layout_var.get() in ("page", "dual"):
            if getattr(self, "_resize_job", ""):
                self.app.after_cancel(self._resize_job)
            self._resize_job = self.app.after(180, self._rerender_pages)

    def _rerender_pages(self) -> None:
        self._resize_job = ""
        if self.doc and self.layout_var.get() in ("page", "dual"):
            self.render()

    def annotate_selection(self) -> None:
        text = self.selected_text()
        if not text or not self.doc:
            return
        svc.add_annotation(self.key_current, text, self.current_loc(),
                           self.doc.chapters[self.chapter].title)
        self.app.notify("已加入标注")

    def speak_selection(self) -> None:
        text = self.selected_text()
        if not text:
            return
        self.app.run_async(lambda: svc.tts_synth(text[:4000]),
                           lambda info: play_wav(info["bytes"]),
                           lambda e: self.app.notify(str(e), True))

    def speak_page(self) -> None:
        if not self.doc:
            return
        text = self.selected_text() or self.doc.chapters[self.chapter].text[:3000]
        self.app.run_async(lambda: svc.tts_synth(text),
                           lambda info: play_wav(info["bytes"]),
                           lambda e: self.app.notify(str(e), True))

    def add_bookmark(self) -> None:
        if not self.doc:
            return
        ch = self.doc.chapters[self.chapter]
        # para 可能因搜索跳转/切换书籍而超出本章段落范围，必须夹紧，
        # 否则 Ctrl+D 会抛 IndexError（验收实测 para=9999）。
        pi = min(max(self.para, 0), max(0, len(ch.blocks) - 1))
        excerpt = self.selected_text() or (
            ch.blocks[pi]["text"][:60] if ch.blocks else "")
        svc.add_bookmark(self.key_current, self.current_loc(), ch.href, ch.title, excerpt)
        self.refresh_bookmarks()
        self.app.notify("书签已保存")

    def refresh_bookmarks(self) -> None:
        marks = []
        if self.key_current:
            marks = svc.book_meta(self.key_current)["bookmarks"]
        self.bookmarks = marks
        set_tree(self.bookmark_tree, [(m.get("chapter") or "书签",) for m in marks],
                 palette=self._tree_palette())
        if marks:
            self.bm_empty.place_forget()
        else:
            self.bm_empty.place(relx=0.5, rely=0.45, anchor="center", relwidth=0.9)

    def _goto_toc(self, _event) -> None:
        if not self.doc:
            return
        sel = self.toc_tree.selection()
        if not sel:
            return
        idx = self.toc_tree.index(sel[0])
        chapters = getattr(self, "toc_chapters", list(range(len(self.doc.chapters))))
        if idx >= len(chapters):
            return
        self.chapter = max(0, min(chapters[idx], len(self.doc.chapters) - 1))
        self.para = 0
        self.page = 0
        self.render()
        self.save_current()

    def _goto_bookmark(self, _event) -> None:
        if not self.doc:
            return
        sel = self.bookmark_tree.selection()
        if not sel or not getattr(self, "bookmarks", []):
            return
        m = self.bookmarks[self.bookmark_tree.index(sel[0])]
        found = self.doc.locate(m.get("cfi", ""))
        if not found:
            self.app.notify("这个书签的定位已失效", True)
            return
        self.chapter, self.para, _ = found
        self.page = 0
        self.render()

    def search_book(self) -> None:
        if not self.doc:
            return
        self.hits = self.doc.search(self.find_entry.get().strip())
        rows = []
        for h in self.hits:
            snip = h["text"].replace("\n", " ")
            rows.append((snip[:80], h["chapter_title"][:20]))
        set_tree(self.find_tree, rows, palette=self._tree_palette())
        if rows:
            self.find_empty.place_forget()
        else:
            self.find_empty.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.9)

    def _goto_hit(self, _event) -> None:
        if not self.doc or not getattr(self, "hits", []):
            return
        sel = self.find_tree.selection()
        if not sel:
            return
        hit = self.hits[self.find_tree.index(sel[0])]
        self.chapter = hit["chapter"]
        self.para = hit["para"]
        self.page = 0
        self.render()
        self.app.after(40, lambda: self.reader_text.see(
            f"{next((ln for ln, p in self.line_map.items() if p >= self.para), 1)}.0"))

    def retranslate(self) -> None:
        """语言切换时刷新页头与工具栏按钮（其余文案重启后生效）。"""
        super().retranslate()
        for key, widget in getattr(self, "_tb_widgets", {}).items():
            try:
                widget.configure(text=i18n.t(f"reader.{key}"))
            except tk.TclError:
                pass

    def close_overlays(self) -> bool:
        """Esc 时按优先级关闭：设置 → 快捷键 → 词典浮层 → 专注模式。"""
        handled = False
        if self._settings_win is not None:
            self._close_settings()
            handled = True
        if getattr(self, "_shortcuts_win", None) is not None:
            try:
                if self._shortcuts_win.winfo_exists():
                    self._shortcuts_win.destroy()
                    handled = True
            except tk.TclError:
                pass
            self._shortcuts_win = None
        if self._dict_popup is not None:
            self._dict_popup_close(self._dict_popup)
            handled = True
        if getattr(self, "_immersive", False):
            self.toggle_immersive()
            handled = True
        return handled

    def on_hide(self) -> None:
        self._flush_reading_stats()
        if self._stats_job:
            try:
                self.app.after_cancel(self._stats_job)
            except Exception:  # noqa: BLE001
                pass
            self._stats_job = ""
        self.save_current()
        if self._dict_popup is not None:
            self._dict_popup_close(self._dict_popup)
