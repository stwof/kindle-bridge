# -*- coding: utf-8 -*-
"""书库页面。"""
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
from desktop import services as svc
from desktop import theme
from desktop.epubdoc import Chapter
from desktop.ui.addbook import AddBookDialog
from desktop.ui.base import Section
from desktop.ui.components import (Dialog, clear_tree, fit_columns, form_row,
                                   heading, log, make_text, make_tree, set_tree,
                                   toggle_empty)
from desktop.ui.media import play_wav
from desktop.ui.utils import _fmt_size


class LibrarySection(Section):
    key, title, subtitle = "library", "书库", "DEVICE LIBRARY"

    def open_add_book(self) -> None:
        """从书库页也能用同一表单录入书籍。"""
        AddBookDialog(self.app)

    def build(self) -> None:
        ttk.Button(self.actions, text=i18n.t("reader.add"), style="Primary.TButton",
                   command=self.open_add_book).pack(side="right", padx=4)
        ttk.Button(self.actions, text=i18n.t("btn.refresh_library"), style="Ghost.TButton",
                   command=self.refresh).pack(side="right", padx=4)
        ttk.Button(self.actions, text=i18n.t("btn.open_export"), style="TButton",
                   command=lambda: svc.open_path(svc.OUT_DIR)).pack(side="right", padx=4)
        ttk.Button(self.actions, text=i18n.t("btn.batch_convert"), style="Primary.TButton",
                   command=self.convert_selected).pack(side="right", padx=4)

        body = tk.Frame(self.frame, bg=theme.BG)
        body.pack(fill="both", expand=True, padx=26, pady=(0, 22))
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)
        card = theme.card(body)
        card.grid(row=0, column=0, sticky="nsew")
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(1, weight=1)
        bar = tk.Frame(card, bg=theme.CARD)
        bar.grid(row=0, column=0, sticky="ew", padx=14, pady=12)
        self.count = tk.Label(bar, text="等待读取设备…", bg=theme.CARD,
                              fg=theme.MUTED, font=theme.font(10))
        self.count.pack(side="left")
        self.search = ttk.Entry(bar, width=24)
        self.search.pack(side="right")
        self.search.bind("<KeyRelease>", lambda e: self.filter_rows())
        box, self.tree = make_tree(card, ["书名", "作者", "格式", "DRM", "大小"],
                                   [300, 180, 80, 110, 90], height=18)
        box.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.detail = tk.Label(card, text="选中一本书查看详情", bg=theme.CARD,
                               fg=theme.MUTED, font=theme.font(9), anchor="w")
        self.detail.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 12))
        self.empty_hint = theme.empty(
            card, i18n.t("empty.library.title"), i18n.t("empty.library.hint"),
            i18n.t("empty.library.action"), lambda: self.app.show("deliver"), glyph="▤")
        self.empty_hint.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.82)
        self.rows = []

    def on_show(self) -> None:
        self.refresh()

    def on_shelf_changed(self) -> None:
        """书库变更即从 store 订阅收到通知，即时重扫（不必切页等 TTL）。"""
        self.refresh()

    def refresh(self) -> None:
        self.run_async(lambda: svc.collect(force=True), self._render)

    def _render(self, data: dict) -> None:
        books = data["library"]["books"]
        self.rows = books
        self.count.configure(text=f"共 {len(books)} 本书  ·  支持按书名筛选")
        self.filter_rows()

    def filter_rows(self) -> None:
        q = self.search.get().strip().lower()
        rows = []
        for b in self.rows:
            if q and q not in (b.get("title") or "").lower() and q not in (b.get("author") or "").lower():
                continue
            rows.append((b.get("title", ""), b.get("author", ""), b.get("ext", "").lstrip(".").upper(),
                         b.get("drm") or "无", _fmt_size(b.get("size", 0))))
        set_tree(self.tree, rows)
        toggle_empty(self.empty_hint, bool(rows))

    def on_select(self, _event) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        idx = self.tree.index(sel[0])
        if idx >= len(self.rows):
            return
        b = self.rows[idx]
        self.detail.configure(
            text=f"{b.get('title', '')}  ·  {b.get('author') or '未知作者'}  ·  "
                 f"{b.get('path', '')}")

    def convert_selected(self) -> None:
        sel = self.tree.selection()
        if not sel:
            self.app.notify("请先选中至少一本书", True)
            return
        wanted = [self.rows[self.tree.index(i)].get("file", "") for i in sel]
        target = tk.StringVar(value="azw3")
        win = Dialog(self.app, "批量转换选中书籍", 420, 220,
                     min_width=380, min_height=200)
        heading(win, f"已选 {len(wanted)} 本书", bg=theme.BG, size=13).pack(
            anchor="w", padx=22, pady=(20, 10))
        _row, combo = form_row(
            win, "目标格式",
            lambda parent: ttk.Combobox(
                parent, textvariable=target, values=["azw3", "mobi", "epub"],
                state="readonly", width=12), width=76)
        _row.pack(fill="x", padx=22)

        def go():
            win.destroy()
            self.app.notify("正在转换，请稍候…")
            self.app.run_async(
                lambda: svc.books_export(wanted, "convert", target.get()),
                lambda r: (log(self.app.sections["dashboard"].log_text,
                               f"转换完成，输出目录：{r['out_dir']}"),
                           self.app.notify(f"转换完成：{len(r['results'])} 本")))

        ttk.Button(win, text="开始转换", style="Primary.TButton", command=go).pack(pady=24)


# ---------------------------------------------------------------------------
# 投递
# ---------------------------------------------------------------------------
