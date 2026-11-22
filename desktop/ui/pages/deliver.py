# -*- coding: utf-8 -*-
"""投递到设备页面。"""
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


class DeliverSection(Section):
    key, title, subtitle = "deliver", "投递到设备", "DELIVERY PIPELINE"

    def build(self) -> None:
        ttk.Button(self.actions, text=i18n.t("btn.refresh"), style="Ghost.TButton",
                   command=self.refresh).pack(side="right")
        body = tk.Frame(self.frame, bg=theme.BG)
        body.pack(fill="both", expand=True, padx=26, pady=(0, 22))
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)

        left = theme.card(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left.grid_rowconfigure(1, weight=1)
        self.empty_hint = theme.empty(
            left, i18n.t("empty.deliver.title"), i18n.t("empty.deliver.hint"),
            i18n.t("empty.deliver.action"), self.import_files, glyph="⇩")
        self.empty_hint.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.8)
        bar = tk.Frame(left, bg=theme.CARD)
        bar.grid(row=0, column=0, sticky="ew", padx=14, pady=12)
        tk.Label(bar, text="收书目录", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(12, True)).pack(side="left")
        ttk.Button(bar, text=i18n.t("btn.import"), style="Primary.TButton",
                   command=self.import_files).pack(side="right", padx=3)
        ttk.Button(bar, text=i18n.t("btn.remove"), style="Danger.TButton",
                   command=self.remove_selected).pack(side="right", padx=3)
        box, self.tree = make_tree(left, ["文件", "大小", "修改时间"], [320, 100, 150], height=15)
        box.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 10))
        sub = tk.Frame(left, bg=theme.CARD)
        sub.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 12))
        ttk.Button(sub, text=i18n.t("btn.inspect"), command=self.inspect).pack(side="left")

        right = tk.Frame(body, bg=theme.BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(2, weight=1)
        route = theme.card(right)
        route.pack(fill="x")
        tk.Label(route, text="投递路线", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(12, True)).pack(anchor="w", padx=16, pady=(14, 8))
        self.route_text = tk.Label(route, text="检测中…", bg=theme.CARD, fg=theme.MUTED,
                                   font=theme.font(9), justify="left", anchor="w", wraplength=420)
        self.route_text.pack(fill="x", padx=16, pady=(0, 14))
        actions = theme.card(right)
        actions.pack(fill="x", pady=(12, 0))
        self.mode = tk.StringVar(value="clean")
        self.push = tk.BooleanVar(value=False)
        modes = [("整理 EPUB", "clean"), ("转 AZW3", "azw3"),
                 ("KOReader 书库", "koreader"), ("MOBI 直投", "native")]
        grid = tk.Frame(actions, bg=theme.CARD)
        grid.pack(fill="x", padx=14, pady=12)
        for i, (label, value) in enumerate(modes):
            ttk.Radiobutton(grid, text=label, value=value, variable=self.mode).grid(
                row=i // 2, column=i % 2, sticky="w", padx=4, pady=5)
        ttk.Checkbutton(actions, text="转换后同步推送到 Kindle 设备",
                        variable=self.push).pack(anchor="w", padx=16, pady=(0, 6))
        ttk.Button(actions, text="执行投递", style="Primary.TButton",
                   command=self.deliver).pack(fill="x", padx=14, pady=(4, 14))
        logbox, self.log = make_text(right, height=9)
        logbox.pack(fill="both", expand=True, pady=(12, 0))

    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        self.app.run_async(svc.inbox_list, self._render)
        self.app.run_async(svc.deliver_state, self._render_state)

    def _render(self, items: list[dict]) -> None:
        self.items = items
        set_tree(self.tree, [(i["name"], _fmt_size(i["size"]), i["modified"]) for i in items])
        toggle_empty(self.empty_hint, bool(items))

    def _render_state(self, st: dict) -> None:
        self.state = st
        routes = st.get("routes") or st.get("device_documents") or ""
        self.route_text.configure(
            text=f"设备：{st.get('device') or st.get('device_documents') or '未连接'}\n"
                 f"Calibre：{st.get('calibre') or '未检测到'}\n"
                 f"收书目录：{st.get('inbox')}\n"
                 f"路线信息：{str(routes)[:180]}")

    def selected(self) -> list[str]:
        return [self.items[self.tree.index(i)]["name"] for i in self.tree.selection()
                if self.tree.index(i) < len(getattr(self, "items", []))]

    def import_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="选择电子书", filetypes=[("电子书", "*.epub *.mobi *.azw *.azw3 *.prc")])
        if not paths:
            return
        self.app.run_async(lambda: svc.import_files(list(paths)),
                           lambda made: (self.refresh(), self.app.notify(f"已导入 {len(made)} 本")),
                           lambda e: self.app.notify(str(e), True))

    def remove_selected(self) -> None:
        names = self.selected()
        if not names or not messagebox.askyesno("确认移除", f"从收书目录移除 {len(names)} 个文件？"):
            return
        self.app.run_async(lambda: svc.remove_inbox(names),
                           lambda n: (self.refresh(), self.app.notify(f"已移除 {n} 个文件")))

    def inspect(self) -> None:
        self.app.run_async(lambda: svc.inspect_inbox(self.selected() or None), self._show_inspect)

    def _show_inspect(self, result: dict) -> None:
        for r in result["reports"]:
            status = "通过" if r.get("valid") else "有问题"
            log(self.log, f"{r.get('name', r.get('path'))}：{status}")
            for issue in r.get("issues") or []:
                log(self.log, f"  ! {issue.get('msg', issue)}")
            for note in r.get("notes") or []:
                log(self.log, f"  · {note if isinstance(note, str) else note.get('msg', note)}")
        if result["missing"]:
            log(self.log, f"未找到：{', '.join(result['missing'])}")

    def deliver(self) -> None:
        names = self.selected() or [i["name"] for i in getattr(self, "items", [])]
        if not names:
            self.app.notify("收书目录里没有可投递的文件", True)
            return
        self.app.notify("正在处理，请稍候…")

        def work():
            return svc.deliver(names, self.mode.get(), self.push.get())

        self.app.run_async(work, self._show_result)

    def _show_result(self, result: dict) -> None:
        log(self.log, f"路线：{result['mode']}  输出：{result['out_dir']}")
        for step in result["results"]:
            log(self.log, f"{step.get('message', step.get('name', '完成'))}")
        self.app.notify("投递处理完成")


# ---------------------------------------------------------------------------
# 简繁转换
# ---------------------------------------------------------------------------
