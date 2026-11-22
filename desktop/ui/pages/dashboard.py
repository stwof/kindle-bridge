# -*- coding: utf-8 -*-
"""总览页面。"""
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


class DashboardSection(Section):
    key, title, subtitle = "dashboard", "总览", "WORKSPACE STATUS"

    def build(self) -> None:
        ttk.Button(self.actions, text="刷新状态", style="Ghost.TButton",
                   command=self.refresh).pack(side="right")
        self.stats = tk.Frame(self.frame, bg=theme.BG)
        self.stats.pack(fill="x", padx=26)
        body = tk.Frame(self.frame, bg=theme.BG)
        body.pack(fill="both", expand=True, padx=26, pady=16)
        body.grid_columnconfigure(0, weight=3, minsize=420)
        body.grid_columnconfigure(1, weight=2, minsize=320)
        body.grid_rowconfigure(0, weight=1)

        quick = theme.card(body)
        quick.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        tk.Label(quick, text="快速开始", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(13, True)).pack(anchor="w", padx=18, pady=(18, 12))
        grid = tk.Frame(quick, bg=theme.CARD)
        grid.pack(fill="both", expand=True, padx=18, pady=(0, 18))
        actions = [
            ("打开阅读器", "继续上次读到的小说与文章", "reader", "Primary.TButton"),
            ("导入电子书", "把书放进「收书」目录准备投递", "deliver", "TButton"),
            ("查找公版书", "从合法开放书库检索并下载", "freebooks", "TButton"),
            ("朗读文字", "用本机 Coqui TTS 生成语音", "voice", "TButton"),
        ]
        for i, (name, desc, target, style) in enumerate(actions):
            cell = tk.Frame(grid, bg=theme.CARD, highlightbackground=theme.BORDER,
                            highlightthickness=1)
            cell.grid(row=i // 2, column=i % 2, sticky="nsew", padx=5, pady=5)
            grid.grid_rowconfigure(i // 2, weight=1, uniform="q")
            grid.grid_columnconfigure(i % 2, weight=1, uniform="q")
            inner = tk.Frame(cell, bg=theme.CARD)
            inner.place(relx=0.5, rely=0.5, anchor="center")
            tk.Label(inner, text=name, bg=theme.CARD, fg=theme.TEXT,
                     font=theme.font(11, True), wraplength=170).pack(anchor="w")
            tk.Label(inner, text=desc, bg=theme.CARD, fg=theme.MUTED,
                     font=theme.font(9), wraplength=170,
                     justify="left").pack(anchor="w", pady=(4, 0))
            ttk.Button(inner, text="进入", style=style,
                       command=lambda t=target: self.app.show(t)).pack(anchor="w", pady=(12, 0))

        right = tk.Frame(body, bg=theme.BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        right.grid_rowconfigure(1, weight=1)
        env = theme.card(right)
        env.pack(fill="x")
        tk.Label(env, text="运行环境", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(12, True)).pack(anchor="w", padx=16, pady=(14, 8))
        self.env_text = tk.Label(env, text="检测中…", bg=theme.CARD, fg=theme.MUTED,
                                 font=theme.font(9), justify="left", anchor="w")
        self.env_text.pack(fill="x", padx=16, pady=(0, 14))
        log_box, self.log_text = make_text(right, height=8)
        log_box.pack(fill="both", expand=True, pady=(12, 0))
        log(self.log_text, "桌面界面已启动，不监听端口，也不打开浏览器。")

    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        def work():
            return svc.status(force=True)
        self.run_async(work, self._render)

    def _render(self, st: dict) -> None:
        for w in self.stats.winfo_children():
            w.destroy()
        dev = st.get("device")
        cards = [
            ("设备连接", "已连接" if dev else "未检测到", " Kindle USB" if dev else " 插入设备后自动识别",
             theme.SUCCESS if dev else theme.WARNING),
            ("Kindle 书库", str(st.get("books", 0)), " 本设备书籍", theme.PRIMARY),
            ("本机朗读", "可用" if st["tts"]["available"] else "未安装",
             " Coqui TTS", theme.SUCCESS if st["tts"]["available"] else theme.WARNING),
            ("有声书转换", "可用" if st["audiobook"].get("available") else "未安装",
             " ebook2audiobook", theme.SUCCESS if st["audiobook"].get("available") else theme.WARNING),
        ]
        for i, (label, value, note, color) in enumerate(cards):
            c = theme.card(self.stats)
            c.grid(row=0, column=i, sticky="nsew", padx=5 if i else 0, pady=(0, 4))
            self.stats.grid_columnconfigure(i, weight=1)
            tk.Label(c, text=label, bg=theme.CARD, fg=theme.MUTED,
                     font=theme.font(9)).pack(anchor="w", padx=16, pady=(14, 2))
            tk.Label(c, text=value, bg=theme.CARD, fg=color,
                     font=theme.font(19, True)).pack(anchor="w", padx=16)
            tk.Label(c, text=note, bg=theme.CARD, fg=theme.MUTED,
                     font=theme.font(9)).pack(anchor="w", padx=16, pady=(0, 14))
        calibre = "已安装" if st.get("calibre") else "未检测到"
        hl = st.get("highlights", {}).get("total", 0)
        words = st.get("vocab", {}).get("total", 0)
        self.env_text.configure(
            text=f"Calibre：{calibre}\n标注：{hl} 条    生词：{words} 个\n"
                 f"数据目录：{svc.DATA_DIR}")
        self.app.side_status.configure(
            text="设备已连接" if dev else "本地模式 · 未连接设备")
        log(self.log_text, f"状态已刷新：{time.strftime('%H:%M:%S')}")


# ---------------------------------------------------------------------------
# 书库
# ---------------------------------------------------------------------------
