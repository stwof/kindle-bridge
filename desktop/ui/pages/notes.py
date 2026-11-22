# -*- coding: utf-8 -*-
"""笔记与生词页面。"""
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
from desktop.ui.base import Section
from desktop.ui.components import (clear_tree, fit_columns, log, make_text,
                                   make_tree, set_tree, toggle_empty)
from desktop.ui.media import play_wav
from desktop.ui.utils import _fmt_size


class NotesSection(Section):
    key, title, subtitle = "notes", "笔记与生词", "CLIPPINGS & VOCABULARY"

    def build(self) -> None:
        ttk.Button(self.actions, text=i18n.t("btn.refresh"), style="Ghost.TButton",
                   command=self.refresh).pack(side="right")
        nb = ttk.Notebook(self.frame)
        nb.pack(fill="both", expand=True, padx=26, pady=(0, 22))
        hl = tk.Frame(nb, bg=theme.BG)
        vb = tk.Frame(nb, bg=theme.BG)
        nb.add(hl, text="标注")
        nb.add(vb, text="生词")
        self._build_highlights(hl)
        self._build_vocab(vb)

    def _build_highlights(self, parent) -> None:
        parent.grid_columnconfigure(0, weight=2)
        parent.grid_columnconfigure(1, weight=3)
        parent.grid_rowconfigure(0, weight=1)
        left = theme.card(parent)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.grid_rowconfigure(1, weight=1)
        self.empty_hint = theme.empty(
            left, i18n.t("empty.notes.title"), i18n.t("empty.notes.hint"),
            glyph="✎")
        self.empty_hint.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.8)
        self.hfilter = ttk.Entry(left)
        self.hfilter.grid(row=0, column=0, sticky="ew", padx=14, pady=12)
        self.hfilter.bind("<KeyRelease>", lambda e: self._filter_highlights())
        box, self.hgroups = make_tree(left, ["书名", "作者", "条数"], [220, 130, 70], height=16)
        box.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        self.hgroups.bind("<<TreeviewSelect>>", self._on_group)
        right = theme.card(parent)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(1, weight=1)
        tk.Label(right, text="标注内容", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(12, True)).pack(anchor="w", padx=16, pady=(14, 8))
        textbox, self.htext = make_text(right, height=12, readonly=True)
        textbox.pack(fill="both", expand=True, padx=16, pady=(0, 14))

    def _build_vocab(self, parent) -> None:
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(0, weight=1)
        card = theme.card(parent)
        card.grid(row=0, column=0, sticky="nsew")
        card.grid_rowconfigure(1, weight=1)
        bar = tk.Frame(card, bg=theme.CARD)
        bar.grid(row=0, column=0, sticky="ew", padx=14, pady=12)
        self.vfilter = ttk.Entry(bar, width=22)
        self.vfilter.pack(side="left")
        self.vfilter.bind("<KeyRelease>", lambda e: self._filter_vocab())
        self.vlang = tk.StringVar(value="all")
        ttk.Combobox(bar, textvariable=self.vlang, state="readonly", width=10,
                     values=["all", "zh", "en"]).pack(side="left", padx=8)
        box, self.vtable = make_tree(card, ["单词", "语言", "查询次数", "最近查询", "上下文"],
                                     [140, 70, 90, 150, 360], height=16)
        box.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))

    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        self.app.run_async(lambda: svc.collect(force=True), self._render)

    def _render(self, data: dict) -> None:
        self.hdata = data["highlights"]["groups"]
        self.vdata = data["vocab"]["words"]
        self._filter_highlights()
        self._filter_vocab()

    def _filter_highlights(self) -> None:
        q = self.hfilter.get().strip().lower()
        self.hrows = [g for g in getattr(self, "hdata", []) if not q or q in g.get("title", "").lower()]
        set_tree(self.hgroups, [(g.get("title", ""), g.get("author", ""),
                                 str(len(g.get("items") or []))) for g in self.hrows])
        toggle_empty(self.empty_hint, bool(self.hrows))

    def _on_group(self, _event) -> None:
        sel = self.hgroups.selection()
        if not sel or not getattr(self, "hrows", []):
            return
        g = self.hrows[self.hgroups.index(sel[0])]
        self.htext.configure(state="normal")
        self.htext.delete("1.0", "end")
        for item in g.get("items") or []:
            self.htext.insert("end", f"[{item.get('type')}] {item.get('location', '')}\n")
            self.htext.insert("end", f"{item.get('text', '')}\n\n")
        self.htext.configure(state="disabled")

    def _filter_vocab(self) -> None:
        q = self.vfilter.get().strip().lower()
        lang = self.vlang.get()
        rows = []
        for w in getattr(self, "vdata", []):
            if q and q not in (w.get("word") or "").lower():
                continue
            if lang != "all" and (w.get("lang") or "") != lang:
                continue
            rows.append((w.get("word", ""), w.get("lang", ""), str(w.get("lookups", 0)),
                         w.get("last_lookup", ""), (w.get("contexts") or [""])[0][:120]))
        set_tree(self.vtable, rows)


# ---------------------------------------------------------------------------
# 导出
# ---------------------------------------------------------------------------
