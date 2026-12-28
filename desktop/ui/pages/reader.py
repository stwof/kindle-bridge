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
    from ttkbootstrap.tooltip import ToolTip
except ImportError:
    ttkb = None
    ToastNotification = None
    ToolTip = None

from desktop import i18n
from desktop import logs
from desktop import services as svc
from desktop import theme
from desktop.epubdoc import Chapter, locator_format
from desktop.ui.addbook import AddBookDialog
from desktop.ui.base import Section
from desktop.ui.components import (clear_tree, fit_columns, log, make_text,
                                   make_tree, segmented, set_tree)
from desktop.ui.media import play_wav
from desktop.ui.mixins.dictmix import DictionaryMixin
from desktop.ui.mixins.settingsmix import SettingsMixin
from desktop.ui.mixins.shelfmix import ShelfMixin
from desktop.ui.mixins.thememix import ThemeMixin
from desktop.ui.mixins.viewmix import ViewFeaturesMixin
from desktop.ui.utils import _fmt_size


def _is_cfi_locator(loc: str) -> bool:
    """判断是不是 Tauri 版（foliate）写的 CFI 定位串（F-21：统一走格式判别）。"""
    return locator_format(loc) == "cfi"


def _normalize_percent(value) -> float:
    """把历史遗留的百分比口径统一成 0~100。

    Tauri 早期（2026-10）写的是 0~1 的分数（0.0238 = 2.38%），
    Tk 与现在的 Tauri 写 0~100。判据只看数值本身：

      0 < p < 1 → 遗留分数，×100
      p >= 1   → 已经是 0~100（恰好 1.0 也算，不放大）
      p <= 0   → 0

    这个归一化放在「读取别端进度」的入口，不放进 epubdoc ——
    epubdoc 不该知道数据的历史包袱。
    """
    try:
        p = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    if p <= 0:
        return 0.0
    if p < 1:
        return p * 100.0
    return p


class ReaderSection(DictionaryMixin, SettingsMixin, ShelfMixin, ThemeMixin,
                    ViewFeaturesMixin, Section):
    """阅读器页面。

    基类 Section 必须放最后：它提供的是页面骨架与空钩子（on_show 等），
    mixin 提供的才是要生效的重写。放前面会遮蔽 ShelfMixin 的 on_show /
    on_shelf_changed —— 后果是书架永远不在切页时刷新，读书界面导入新书后
    看不到它。其余方法各 mixin 与 Section 无重名，顺序调整不影响解析。
    """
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
        # 跨端进度提示的去重表：按「书的 key」记，同一本书同一次进程只弹一次。
        # 只放内存，不写 desktop-prefs.json（那是 UI 偏好），更不写 progress.json
        # （那是同步数据，见 _opened 里的说明）。
        self._notified_fallback: set[str] = set()

        body = tk.Frame(self.frame, bg=theme.BG)
        self.reader_body = body  # 外层页面背景保持全局浅色，只让卡片内部跟随主题
        body.pack(fill="both", expand=True, padx=theme.px(20),
                  pady=(0, theme.px(18)))
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(1, weight=1)

        # 工具栏固定为浅色 chrome：里面的 ttk 按钮用全局样式，若整条刷黑会
        # 出现「黑底章节条 + 浅色按钮」的割裂（深色主题截图实测）。
        toolbar = theme.card(body, style="Card.TFrame")
        toolbar.grid(row=0, column=0, columnspan=3, sticky="ew",
                     pady=(0, theme.px(10)))
        bar = tk.Frame(toolbar, bg=theme.CARD)
        self.toolbar_bar = bar
        bar.pack(fill="x", padx=theme.px(12), pady=theme.px(9))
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
                                      fg=theme.MUTED,
                                      font=theme.font(theme.SIZE["sm"]))
        self.chapter_label.pack(side="left", padx=theme.SPACE["lg"])
        # 工具栏统一为 secondary outline 风格 + 统一间距：此前加书签是实心
        # primary、查词是 info 蓝，和其余描边按钮割裂。现在整条栏一种样式，
        # 只有「加书签」保留 primary outline 作为主要动作的轻微强调。
        # side="right" 按 pack 先后从右往左排；先放重要动作，避免窄窗口被挤成 0 宽
        gap = theme.SPACE["sm"]
        self._tb_widgets["bookmark"] = theme.button(
            bar, i18n.t("reader.bookmark"), self.add_bookmark,
            bootstyle="primary outline")
        self._tb_widgets["bookmark"].pack(side="right", padx=(gap, 0))
        self._tb_widgets["speak"] = theme.button(
            bar, i18n.t("reader.speak"), self.speak_page,
            bootstyle="secondary outline")
        self._tb_widgets["speak"].pack(side="right", padx=gap)
        self._tb_widgets["dict"] = theme.button(
            bar, i18n.t("reader.dict"), self.focus_dictionary,
            bootstyle="secondary outline")
        self._tb_widgets["dict"].pack(side="right", padx=gap)
        self._tb_widgets["settings"] = theme.button(
            bar, i18n.t("reader.settings"), self.open_settings,
            bootstyle="secondary outline")
        self._tb_widgets["settings"].pack(side="right", padx=gap)
        # 字号按钮：− 在左、＋ 在右（符合从左到右的阅读顺序），统一 bootstyle
        # 与间距；用 A-/A+ 而非全角符号，避免部分字体把 "＋" 渲染成方块。
        # pack(side="right") 是「先放者靠右」，所以要先 pack A+ 再 pack A-，
        # 屏幕上才会呈现 A-、A+ 的顺序（此前正好相反，被当成布局异常）。
        self._tb_widgets["font_up"] = theme.button(
            bar, "A+", self.font_up,
            bootstyle="secondary outline", width=3)
        self._tb_widgets["font_up"].pack(side="right", padx=gap)
        self._tb_widgets["font_down"] = theme.button(
            bar, "A-", self.font_down,
            bootstyle="secondary outline", width=3)
        self._tb_widgets["font_down"].pack(side="right", padx=gap)
        if ToolTip is not None:
            ToolTip(self._tb_widgets["font_down"],
                    text=i18n.t("reader.font_down_tip"))
            ToolTip(self._tb_widgets["font_up"],
                    text=i18n.t("reader.font_up_tip"))
        # 变量仍保留，供设置面板与既有渲染逻辑复用
        self.layout_var = tk.StringVar(value=self.layout)
        self.theme_var = tk.StringVar(value=self.theme_name)

        left = theme.card(body, style="Reader.Card.TFrame")
        self.left_panel = left
        left.configure(width=theme.px(230))
        left.grid_propagate(False)  # 侧栏过宽会挤掉正文栏（Tk grid 不会压缩请求宽度）
        left.grid(row=1, column=0, sticky="nsew", padx=(0, theme.px(10)))
        left.grid_rowconfigure(2, weight=1)
        sf = tk.Frame(left, bg=theme.CARD)
        sf.grid(row=0, column=0, sticky="ew", padx=theme.px(10),
                pady=(theme.px(10), theme.px(4)))
        # 添加入口：读书界面可直接录入书籍信息，无需跳到别的页面或目录。
        # 风格与工具栏统一为 secondary outline；先 pack 右侧按钮再 pack 会
        # expand 的搜索框，否则搜索框先把空间吃光，把 "+" 挤到可视区外。
        self._add_btn = theme.button(
            sf, "+", self.open_add_book,
            bootstyle="secondary outline", width=3)
        self._add_btn.pack(side="right", padx=(theme.SPACE["xs"], 0))
        if ToolTip is not None:
            ToolTip(self._add_btn, text=i18n.t("reader.add_tip"))
        self._refresh_btn = theme.button(
            sf, "↻", self.refresh_shelf,
            bootstyle="secondary outline", width=3)
        self._refresh_btn.pack(side="right", padx=theme.SPACE["sm"])
        if ToolTip is not None:
            ToolTip(self._refresh_btn, text=i18n.t("reader.refresh_tip"))
        self.shelf_q = ttk.Entry(sf, width=12)
        self.shelf_q.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.shelf_q.bind("<KeyRelease>", lambda e: self._filter_shelf())

        # 视图切换 + 排序：封面为默认视图，列表作为次要视图
        vf = tk.Frame(left, bg=theme.CARD)
        vf.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 6))
        self.shelf_view = self.app.prefs.get("shelf_view", "cover")
        self.shelf_sort_var = tk.StringVar(
            value=self.app.prefs.get("shelf_sort", "最近"))
        # Sun Valley 式分段控件：浅色轨道 + 白色选中片，明确 hover 反馈。
        # 保留 _view_chips 的接口，既有测试与 _apply_shelf_view 无需改动。
        seg, self._view_chips = segmented(
            vf, [("封面", "cover"), ("列表", "list")], self.shelf_view,
            self._set_shelf_view,
            get_value=lambda: self.shelf_view,
            refresh=self._apply_shelf_view)
        seg.pack(side="left")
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
                                   padx=theme.px(self.page_margin), pady=theme.px(28),
                                   spacing1=4, spacing3=theme.px(self.para_space),
                                   insertbackground=theme.PRIMARY)
        self.reader_text.grid(row=1, column=0, sticky="nsew")
        self.reader_scroll = ttk.Scrollbar(center, orient="vertical",
                                           command=self.reader_text.yview)
        self.reader_scroll.grid(row=1, column=1, sticky="ns")
        self.reader_text.configure(yscrollcommand=self._on_scroll)
        # 第二页：双页模式使用；非双页时 grid_remove，避免抢走正文宽度
        self.reader_text2 = tk.Text(center, wrap="word", bd=0, relief="flat",
                                    width=10, font=(family, self.font_size, self.font_weight),
                                    padx=theme.px(self.page_margin), pady=theme.px(28),
                                    spacing1=4, spacing3=theme.px(self.para_space),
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
        self.mini_map = tk.Canvas(center, height=theme.px(9), bd=0,
                                  highlightthickness=0,
                                  bg=theme.CARD, cursor="hand2")
        self.mini_map.grid(row=2, column=0, columnspan=4, sticky="ew",
                           padx=theme.px(14), pady=(0, theme.px(2)))
        self.mini_map.bind("<Button-1>", self._on_mini_map_click)
        self.mini_map.bind("<Configure>", lambda _e: self._draw_mini_map())
        self._mini_spans: list[tuple[float, float]] = []

        status = tk.Frame(center, bg=theme.CARD)
        status.grid(row=3, column=0, columnspan=4, sticky="ew",
                    padx=theme.px(14), pady=theme.px(8))
        self.progress_label = tk.Label(status, text="0%", bg=theme.CARD,
                                       fg=theme.MUTED, font=theme.font(theme.SIZE["xs"]))
        self.progress_label.pack(side="left")
        self.chapter_scale = ttk.Scale(status, from_=0, to=1, orient="horizontal",
                                       length=theme.px(180),
                                       command=self._scrub_chapter)
        self.chapter_scale.pack(side="left", padx=theme.px(12))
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
        right.configure(width=theme.px(280))
        right.grid_propagate(False)
        right.grid(row=1, column=2, sticky="nsew", padx=(theme.px(10), 0))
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
        # 页头右上角：添加书籍（明确入口）+ 专注模式
        self._tb_widgets["add"] = theme.button(
            self.actions, i18n.t("reader.add"), self.open_add_book,
            bootstyle="primary")
        self._tb_widgets["add"].pack(side="right", padx=4)
        self._tb_widgets["immersive"] = theme.button(
            self.actions, i18n.t("reader.immersive"), self.toggle_immersive,
            bootstyle="secondary outline")
        self._tb_widgets["immersive"].pack(side="right", padx=4)
        self._immersive_btn = tk.Button(
            center, text="退出专注  Esc", command=self.toggle_immersive,
            bg=theme.SIDEBAR, fg=theme.WHITE, bd=0, relief="flat", padx=10, pady=4,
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

    # 阅读设置/主题预览方法见 SettingsMixin（desktop/ui/mixins/settingsmix.py）

    # 书架数据/封面视图方法见 ShelfMixin（desktop/ui/mixins/shelfmix.py）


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
        self.toc_tree.tag_configure("current",
                                    foreground=theme.readable_fg(pal["selected"]),
                                    background=pal["selected"])
        self.toc_tree.tag_configure("sub", foreground=pal["muted"])
        # 自动字体按书的语言/正文决定，避免英文书被中文字体挤窄
        self._active_family = theme.resolve_family(
            self.font_family, doc.chapters[0].text[:400] if doc.chapters else "")
        self.refresh_bookmarks()
        meta = svc.book_meta(key)
        last = meta.get("last") or {}
        loc = last.get("cfi") or ""
        # 跨形态定位串互通（P0-f）：Tauri 版写 CFI，本版写 kb: 串，互相读不懂。
        # 先按本端格式定位，再试 CFI→spine，最后按百分比兜底。
        #
        # ⚠️ 定位失败 **绝不回写** progress.json：
        #   回写会把 CFI 覆盖成 kb: 串，破坏「不迁移存量」的原则，
        #   也会污染局域网同步（两套串会互相覆盖）。
        #
        # ⚠️ locate_by_cfi 只对「两端读同一个 EPUB 文件」成立：
        #   TXT/MOBI/PDF 两端各自转换，产物不同 → spine 结构不同 → 映射不适用。
        is_txt = str(meta.get("ext") or "").lower() == ".txt"
        if is_txt and _is_cfi_locator(loc):
            # 纯文本书：Tauri 直读 TXT，本版把 TXT 转成 EPUB（spine 只有 1 项），
            # 两边 spine 结构不同，位置映射天然不成立
            # （与 Tauri 侧对纯文本书的提示对称）。
            res = {"ci": 0, "para": 0, "char": 0, "reason": "none"}
        else:
            res = doc.locate_with_reason(
                loc, percent=_normalize_percent(last.get("percent")))
        self.chapter, self.para = int(res.get("ci") or 0), int(res.get("para") or 0)
        if _is_cfi_locator(loc):
            self._notify_foreign_progress(key, res, is_txt=is_txt, loc=loc)
        self._select_cover(key)
        self._start_reading_session(key)
        self.render()

    def _notify_locator_issue(self, kind: str, res: dict, loc: str,
                              is_txt: bool = False, key: str = "") -> None:
        """F-21：Tk 侧定位串降级提示的唯一映射（进度 / 书签共用）。

        精度上限：CFI 只能换算到「章」，段落恒为 0（桌面版的块里没有字符偏移），
        所以文案只能说「已定位到第 N 章」，不能写「精确恢复位置」。
        进度提示同一本书同一次进程内只弹一次，翻页/切书反复触发会变成噪音。
        """
        if kind == "progress":
            if key in self._notified_fallback:
                return
            self._notified_fallback.add(key)
        reason = res.get("reason")
        foreign = locator_format(loc) == "cfi"
        chap = int(res.get("ci") or 0) + 1
        if kind == "progress":
            if is_txt and foreign:
                self.app.notify("此书的进度由 Tauri 版记录，"
                                "但该书是纯文本，无法按位置恢复")
            elif reason == "spine":
                self.app.notify(f"此书的进度由 Tauri 版记录，"
                                f"已定位到第 {chap} 章")
            elif reason == "percent":
                self.app.notify("此书的进度由 Tauri 版记录，已按大致位置恢复")
            elif reason == "none":
                # 定位不到、也没有百分比可兜底 → 只能落在开头。
                # 必须说清楚：这是「静默归零」的反面 —— 用户得知道进度没恢复上。
                self.app.notify("此书的进度由 Tauri 版记录，但无法定位到对应位置")
        elif foreign:
            if reason == "spine":
                self.app.notify(f"此书签由 Tauri 版创建，已定位到第 {chap} 章"
                                "（精确到段请在 Tauri 版打开）")
            else:
                self.app.notify("此书签由 Tauri 版创建，请在 Tauri 版打开")
        elif reason != "native":
            self.app.notify("这个书签的定位已失效", True)

    def _notify_foreign_progress(self, key: str, res: dict,
                                 is_txt: bool = False, loc: str = "") -> None:
        """别端（Tauri 版）记录的进度：转交统一定位提示映射。"""
        self._notify_locator_issue("progress", res, loc, is_txt=is_txt, key=key)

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

    # 主题染色方法见 ThemeMixin（desktop/ui/mixins/thememix.py）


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

    # 查词/划词方法见 DictionaryMixin（desktop/ui/mixins/dictmix.py）

    # 沉浸/迷你地图/阅读统计方法见 ViewFeaturesMixin（desktop/ui/mixins/viewmix.py）


    def on_scale_changed(self, _old: float, _new: float) -> None:
        """缩放后同步阅读器的像素几何：边距、侧栏宽、封面位与分页测量。"""
        for txt in (self.reader_text, self.reader_text2):
            try:
                txt.configure(padx=theme.px(self.page_margin), pady=theme.px(28),
                              spacing3=theme.px(self.para_space))
            except tk.TclError:  # pragma: no cover - 控件已销毁
                pass
        self.left_panel.configure(width=theme.px(230))
        self.right_panel.configure(width=theme.px(280))
        self.apply_theme()
        if hasattr(self, "_paint_covers"):
            self._paint_covers(getattr(self, "shelf_rows", []))
        self.on_resize(self.app.winfo_width(), self.app.winfo_height())

    def on_resize(self, width: int, _height: int) -> None:
        logical = width / max(0.1, float(getattr(self.app, "ui_scale", 1.0) or 1.0))
        want = logical < 1160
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
        loc = m.get("cfi", "")
        # F-21：进度与书签统一走 locate_with_reason（单处解析），
        # CFI 书签经 spine 落到对应章，并说明精确到段需回 Tauri 版。
        res = self.doc.locate_with_reason(loc)
        if res.get("reason") == "native":
            self.chapter, self.para = int(res["ci"]), int(res["para"])
            self.page = 0
            self.render()
            return
        if _is_cfi_locator(loc) and res.get("reason") == "spine":
            self.chapter, self.para = int(res["ci"]), int(res["para"])
            self.page = 0
            self.render()
        self._notify_locator_issue("bookmark", res, loc)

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
