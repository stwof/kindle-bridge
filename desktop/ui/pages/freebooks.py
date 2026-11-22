# -*- coding: utf-8 -*-
"""公版书库页面。"""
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


class FreeBooksSection(Section):
    key, title, subtitle = "freebooks", "公版书库", "OPEN BOOK SOURCES"

    def build(self) -> None:
        body = tk.Frame(self.frame, bg=theme.BG)
        body.pack(fill="both", expand=True, padx=26, pady=(0, 22))
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)
        left = theme.card(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left.grid_rowconfigure(1, weight=1)
        self.empty_hint = theme.empty(
            left, i18n.t("empty.freebooks.title"),
            i18n.t("empty.freebooks.hint"), glyph="⌕")
        self.empty_hint.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.8)
        search = tk.Frame(left, bg=theme.CARD)
        search.grid(row=0, column=0, sticky="ew", padx=14, pady=12)
        self.q = ttk.Entry(search, width=22)
        self.q.pack(side="left", padx=(0, 6))
        self.q.bind("<Return>", lambda e: self.do_search())
        self.source = tk.StringVar(value="all")
        ttk.Combobox(search, textvariable=self.source, state="readonly",
                     width=12, values=["all"]).pack(side="left", padx=3)
        self.lang = tk.StringVar(value="")
        ttk.Combobox(search, textvariable=self.lang, width=8,
                     values=["", "zh", "en", "fr", "de"]).pack(side="left", padx=3)
        ttk.Button(search, text=i18n.t("btn.search"), style="Primary.TButton",
                   command=self.do_search).pack(side="left", padx=6)
        ttk.Button(search, text=i18n.t("btn.next_page"), style="Ghost.TButton",
                   command=self.next_page).pack(side="left")
        box, self.results = make_tree(left, ["书名", "作者", "来源", "语言", "格式"],
                                      [280, 150, 120, 70, 80], height=15)
        box.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 8))
        ttk.Button(left, text=i18n.t("btn.enqueue"), style="Success.TButton",
                   command=self.enqueue).grid(row=2, column=0, sticky="w", padx=14, pady=(0, 14))

        right = tk.Frame(body, bg=theme.BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(1, weight=1)
        queue = theme.card(right)
        queue.grid(row=0, column=0, sticky="nsew")
        queue.grid_rowconfigure(1, weight=1)
        bar = tk.Frame(queue, bg=theme.CARD)
        bar.grid(row=0, column=0, sticky="ew", padx=12, pady=10)
        tk.Label(bar, text="下载队列", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(12, True)).pack(side="left")
        ttk.Button(bar, text="取消", style="Danger.TButton",
                   command=lambda: self.app.run_async(lambda: svc.free_cancel(self.job_id()))).pack(side="right", padx=2)
        ttk.Button(bar, text="重试", style="Ghost.TButton",
                   command=lambda: self.app.run_async(lambda: svc.free_retry(self.job_id()))).pack(side="right")
        ttk.Button(bar, text="清空", style="Ghost.TButton",
                   command=lambda: self.app.run_async(svc.free_clear, lambda r: self.poll())).pack(side="right")
        qbox, self.jobs = make_tree(queue, ["书名", "状态", "进度"], [220, 100, 70], height=9)
        qbox.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 10))
        ttk.Button(queue, text="打开收书目录", style="Ghost.TButton",
                   command=lambda: svc.open_path(svc.INBOX_DIR)).grid(row=2, column=0, sticky="w",
                                                                      padx=12, pady=(0, 12))

        classic = theme.card(right)
        classic.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        tk.Label(classic, text="中文经典语料", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(12, True)).pack(anchor="w", padx=14, pady=(12, 6))
        crow = tk.Frame(classic, bg=theme.CARD)
        crow.pack(fill="x", padx=14)
        self.cq = ttk.Entry(crow, width=18)
        self.cq.pack(side="left")
        ttk.Button(crow, text="查找", style="TButton",
                   command=self.classics_search).pack(side="left", padx=6)
        self.classic_ids: list[str] = []
        self.cbook = tk.StringVar()
        ttk.Combobox(classic, textvariable=self.cbook, state="readonly",
                     width=34).pack(fill="x", padx=14, pady=8)
        ttk.Button(classic, text="生成 EPUB / AZW3", style="Primary.TButton",
                   command=self.classics_build).pack(fill="x", padx=14, pady=(0, 14))

    def on_show(self) -> None:
        self.app.run_async(lambda: svc.free_search("", "all", "", 1),
                           lambda r: self._render_sources(r))
        self.poll()

    def _render_sources(self, data: dict) -> None:
        sources = data.get("sources") or []
        self.source.configure(values=[s.get("id", s) if isinstance(s, dict) else s for s in sources])
        self.do_search()

    @property
    def page(self) -> int:
        return int(getattr(self, "_page", 1))

    @page.setter
    def page(self, value: int) -> None:
        self._page = max(1, int(value))

    def do_search(self) -> None:
        self.page = 1
        self.app.run_async(
            lambda: svc.free_search(self.q.get().strip(), self.source.get(),
                                    self.lang.get().strip(), self.page),
            self._render_results,
            lambda e: self.app.notify(str(e), True))

    def next_page(self) -> None:
        self.page += 1
        self.app.run_async(
            lambda: svc.free_search(self.q.get().strip(), self.source.get(),
                                    self.lang.get().strip(), self.page),
            self._render_results)

    def _render_results(self, data: dict) -> None:
        self.books = data.get("books") or data.get("results") or []
        rows = []
        for b in self.books:
            rows.append((b.get("title", ""), b.get("author", ""), b.get("source", ""),
                         b.get("lang", ""), (b.get("format") or b.get("ext") or "").upper()))
        set_tree(self.results, rows)
        toggle_empty(self.empty_hint, bool(rows))

    def enqueue(self) -> None:
        sel = self.results.selection()
        if not sel:
            self.app.notify("请先选中书目", True)
            return
        items = [self.books[self.results.index(i)] for i in sel]
        self.app.run_async(lambda: svc.free_enqueue(items),
                           lambda r: (self.app.notify(f"已加入 {len(items)} 本"), self.poll()))

    def job_id(self) -> str:
        sel = self.jobs.selection()
        if not sel or not getattr(self, "job_rows", []):
            return ""
        row = self.job_rows[self.jobs.index(sel[0])]
        return str(row.get("id") or "")

    def poll(self) -> None:
        if self.app.current_key != self.key:
            return
        self.app.run_async(svc.free_state, self._render_jobs)
        self.app.after(1800, self.poll)

    def _render_jobs(self, st: dict) -> None:
        self.job_rows = st.get("jobs") or []
        set_tree(self.jobs, [(j.get("title") or j.get("name") or "", j.get("status", ""),
                              str(j.get("progress") or j.get("percent") or "")) for j in self.job_rows])
        self._sync_tasks(self.job_rows)

    # 任务中心：把下载队列镜像成可观察的任务（进度 / 取消）
    _JOB_DONE = {"完成": "done", "失败": "failed", "已取消": "cancelled"}

    def _sync_tasks(self, jobs: list[dict]) -> None:
        center = getattr(self.app, "tasks", None)
        if center is None:
            return
        seen = getattr(self, "_task_seen", None)
        if seen is None:
            seen = self._task_seen = set()
        live: set[str] = set()
        for job in jobs:
            jid = str(job.get("id") or "")
            if not jid:
                continue
            live.add(jid)
            seen.add(jid)
            key = f"free:{jid}"
            status = str(job.get("status") or "")
            name = job.get("title") or job.get("name") or "公版书"
            pct = float(job.get("percent") or job.get("progress") or 0)
            if pct > 1:
                pct /= 100.0
            task = center.find(key)
            if status in self._JOB_DONE:
                if task is not None:
                    center.finish(task.id, self._JOB_DONE[status],
                                  job.get("error") or status)
                    if status == "完成":
                        svc.invalidate_shelf()   # 新书落地，书架快照要重扫
                continue
            if task is None:
                task = center.track(
                    "download", f"下载《{name}》", dedupe=key, progress=pct,
                    message=status, cancel=lambda j=jid: svc.free_cancel(j))
            center.update(task.id, progress=pct,
                          message=f"{status} · {job.get('got', 0)}/{job.get('total', 0)}"
                          if job.get("total") else status)
        # 队列里被清空的历史任务：确认它确实消失后才收尾，避免首轮误判
        for jid in seen - live:
            task = center.find(f"free:{jid}")
            if task is not None:
                center.finish(task.id, "done", "已从下载队列移除")
            seen.discard(jid)

    def classics_search(self) -> None:
        self.app.run_async(lambda: svc.classics_search(self.cq.get().strip()), self._render_classics)

    def _render_classics(self, data: dict) -> None:
        items = data.get("books") or data.get("items") or []
        self.classic_ids = [i.get("id") or i.get("url") or i.get("book_id") or "" for i in items]
        self.cbook.configure(values=[i.get("title", "") for i in items])
        if items:
            self.cbook.current(0)

    def classics_build(self) -> None:
        idx = self.cbook.current()
        if idx < 0 or idx >= len(self.classic_ids):
            self.app.notify("请先查找并选择一本书", True)
            return
        self.app.run_async(lambda: svc.classics_build(self.classic_ids[idx]),
                           lambda r: self.app.notify(r.get("error") or r.get("note") or "已生成",
                                                     bool(r.get("error"))))


# ---------------------------------------------------------------------------
# 笔记与生词
# ---------------------------------------------------------------------------
