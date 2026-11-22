# -*- coding: utf-8 -*-
"""简繁转换页面。"""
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

from desktop import services as svc
from desktop import theme
from desktop.epubdoc import Chapter
from desktop.ui.base import Section
from desktop.ui.components import (clear_tree, fit_columns, log, make_text,
                                   make_tree, set_tree)
from desktop.ui.media import play_wav
from desktop.ui.utils import _fmt_size


class ConvertSection(Section):
    key, title, subtitle = "convert", "简繁转换", "TEXT CONVERSION"

    def build(self) -> None:
        body = tk.Frame(self.frame, bg=theme.BG)
        body.pack(fill="both", expand=True, padx=26, pady=(0, 22))
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)
        left = theme.card(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        tk.Label(left, text="选择文件", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(13, True)).pack(anchor="w", padx=18, pady=(18, 10))
        tk.Label(left, text="支持 EPUB / TXT，离线转换，不上传文件",
                 bg=theme.CARD, fg=theme.MUTED, font=theme.font(9)).pack(anchor="w", padx=18)
        self.paths: list[str] = []
        self.listbox = tk.Listbox(left, bg=theme.CARD, fg=theme.TEXT, bd=0,
                                  highlightthickness=1, highlightbackground=theme.BORDER,
                                  font=theme.font(10), selectmode="extended")
        self.listbox.pack(fill="both", expand=True, padx=18, pady=14)
        btns = tk.Frame(left, bg=theme.CARD)
        btns.pack(fill="x", padx=18, pady=(0, 16))
        ttk.Button(btns, text="添加文件", style="Primary.TButton",
                   command=self.add_files).pack(side="left")
        ttk.Button(btns, text="清空", style="Ghost.TButton",
                   command=lambda: (self.paths.clear(), self.listbox.delete(0, "end"))).pack(side="left")

        right = theme.card(body)
        right.grid(row=0, column=1, sticky="nsew")
        tk.Label(right, text="转换选项", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(13, True)).pack(anchor="w", padx=18, pady=(18, 14))
        self.direction = tk.StringVar(value="auto")
        row = tk.Frame(right, bg=theme.CARD)
        row.pack(fill="x", padx=18)
        tk.Label(row, text="转换方向", bg=theme.CARD, width=90, anchor="w").pack(side="left")
        ttk.Combobox(row, textvariable=self.direction, state="readonly", width=18,
                     values=["auto", "simplified", "traditional"]).pack(side="left")
        self.inbox = tk.BooleanVar(value=True)
        ttk.Checkbutton(right, text="转换后同时放入「收书」目录",
                        variable=self.inbox).pack(anchor="w", padx=18, pady=14)
        ttk.Button(right, text="开始转换", style="Primary.TButton",
                   command=self.convert).pack(fill="x", padx=18)
        logbox, self.log = make_text(right, height=9)
        logbox.pack(fill="both", expand=True, padx=18, pady=14)
        ttk.Button(right, text="打开输出目录", style="Ghost.TButton",
                   command=lambda: svc.open_path(os.path.join(svc.OUT_DIR, "traditional"))).pack(
                       anchor="w", padx=18, pady=(0, 16))

    def add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="选择要转换的书", filetypes=[("电子书", "*.epub *.txt *.md")])
        for p in paths:
            if p not in self.paths:
                self.paths.append(p)
                self.listbox.insert("end", os.path.basename(p))

    def convert(self) -> None:
        if not self.paths:
            self.app.notify("请先添加文件", True)
            return
        self.app.notify("正在转换…")
        self.run_all()

    def run_all(self) -> None:
        if not self.paths:
            return
        src = self.paths.pop(0)
        self.listbox.delete(0)
        self.app.run_async(
            lambda: svc.convert_file(src, self.direction.get(), self.inbox.get()),
            lambda r: (log(self.log, f"{os.path.basename(src)} → {os.path.basename(r['out'])}"),
                       self.app.notify("转换完成"),
                       self.run_all()))


# ---------------------------------------------------------------------------
# 朗读 / 有声书
# ---------------------------------------------------------------------------
