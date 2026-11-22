# -*- coding: utf-8 -*-
"""任务中心浮层：运行中任务（进度 / 取消）+ 历史记录。

刻意做成非模态 Toplevel：用户点开看一眼就关，不打断阅读或转换。
面板不自己起定时器，由 ``DesktopApp._poll_tasks`` 统一驱动 ``refresh()``，
避免多个窗口各自 after 造成重复刷新。
"""
from __future__ import annotations

import time
import tkinter as tk
from tkinter import ttk

from desktop import i18n
from desktop import theme

STATUS_TEXT = {
    "queued": ("排队中", "task.queued", "#64748B"),
    "running": ("运行中", "task.running", "#2563EB"),
    "done": ("已完成", "task.done", "#16A34A"),
    "failed": ("失败", "task.failed", "#DC2626"),
    "cancelled": ("已取消", "task.cancelled", "#B45309"),
    "interrupted": ("已中断", "task.interrupted", "#B45309"),
}


def _fmt_time(ts: float) -> str:
    if not ts:
        return ""
    return time.strftime("%m-%d %H:%M", time.localtime(ts))


def _fmt_dur(seconds: float) -> str:
    seconds = int(max(0, seconds))
    if seconds < 60:
        return f"{seconds}s"
    return f"{seconds // 60}m{seconds % 60:02d}s"


class TaskPanel(tk.Toplevel):
    def __init__(self, app) -> None:
        super().__init__(app)
        self.app = app
        self.title(i18n.t("task.center"))
        self.configure(bg=theme.BG)
        self.transient(app)
        self.resizable(False, True)
        self._place_near(app)
        self._build()
        self.refresh()
        self.bind("<Escape>", lambda _e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)

    # ------------------------------------------------------------------ 构建
    def _place_near(self, app) -> None:
        try:
            app.update_idletasks()
            x = app.winfo_rootx() + app.winfo_width() - 470
            y = app.winfo_rooty() + 90
            self.geometry(f"450x520+{max(0, x)}+{max(0, y)}")
        except tk.TclError:
            self.geometry("450x520")

    def _build(self) -> None:
        head = tk.Frame(self, bg=theme.BG)
        head.pack(fill="x", padx=16, pady=(14, 6))
        tk.Label(head, text=i18n.t("task.center"), bg=theme.BG, fg=theme.TEXT,
                 font=theme.font(13, True)).pack(side="left")
        self.summary = tk.Label(head, text="", bg=theme.BG, fg=theme.MUTED,
                                font=theme.font(9))
        self.summary.pack(side="left", padx=10)
        theme.button(head, i18n.t("task.close"), self.close,
                     bootstyle="secondary link").pack(side="right")
        self.clear_btn = theme.button(head, i18n.t("task.clear"),
                                      self._clear_history,
                                      bootstyle="secondary link")
        self.clear_btn.pack(side="right", padx=(0, 8))

        theme.divider(self).pack(fill="x", padx=16)

        body = tk.Frame(self, bg=theme.BG)
        body.pack(fill="both", expand=True, padx=16, pady=(8, 14))
        self.body = body

    # ------------------------------------------------------------------ 刷新
    def refresh(self) -> None:
        for w in self.body.winfo_children():
            w.destroy()
        center = getattr(self.app, "tasks", None)
        if center is None:
            self.summary.configure(text="")
            return
        counts = center.counts()
        self.summary.configure(
            text=f"{i18n.t('task.running')} {counts['running']} · "
                 f"{i18n.t('task.history')} {counts['history']}")
        self.clear_btn.configure(state="normal" if counts["history"] else "disabled")

        active = center.active()
        if active:
            self._section(i18n.t("task.running"))
            for task in active[:6]:
                self._active_row(task)
        else:
            tk.Label(self.body, text=i18n.t("task.no_active"), bg=theme.BG,
                     fg=theme.MUTED, font=theme.font(9),
                     anchor="w").pack(fill="x", pady=(2, 8))

        recent = center.recent(8)
        if recent:
            self._section(i18n.t("task.history"))
            for task in recent:
                self._history_row(task)

    def _section(self, text: str) -> None:
        tk.Label(self.body, text=text, bg=theme.BG, fg=theme.MUTED,
                 font=theme.font(8, True), anchor="w").pack(fill="x", pady=(6, 4))

    def _active_row(self, task) -> None:
        card = tk.Frame(self.body, bg=theme.CARD, highlightthickness=1,
                        highlightbackground=theme.BORDER)
        card.pack(fill="x", pady=3)
        top = tk.Frame(card, bg=theme.CARD)
        top.pack(fill="x", padx=10, pady=(7, 2))
        tk.Label(top, text=task.title, bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(9, True), anchor="w").pack(side="left")
        theme.button(top, i18n.t("task.cancel"), lambda t=task: self._cancel(t),
                     bootstyle="danger link").pack(side="right")
        pct = int(round(max(0.0, min(1.0, task.progress)) * 100))
        bar = ttk.Progressbar(card, style="Stripe.Horizontal.TProgressbar",
                              maximum=100, value=pct, length=100)
        if pct <= 0:  # 无百分比的外部任务（如整本有声书）走不确定态
            bar.configure(mode="indeterminate")
            bar.pack(fill="x", padx=10, pady=(0, 4))
            try:
                bar.start(14)
            except tk.TclError:
                pass
        else:
            bar.pack(fill="x", padx=10, pady=(0, 4))
        detail = task.message or (i18n.t("task.queued") if task.status == "queued"
                                  else f"{pct}% · {_fmt_dur(task.duration())}")
        tk.Label(card, text=detail, bg=theme.CARD, fg=theme.MUTED,
                 font=theme.font(8), anchor="w").pack(fill="x", padx=10, pady=(0, 7))

    def _history_row(self, task) -> None:
        _default, key, color = STATUS_TEXT.get(task.status, STATUS_TEXT["done"])
        row = tk.Frame(self.body, bg=theme.BG)
        row.pack(fill="x", pady=2)
        tk.Label(row, text=i18n.t(key), bg=theme.BG, fg=color,
                 font=theme.font(8, True), width=6, anchor="w").pack(side="left")
        tk.Label(row, text=task.title, bg=theme.BG, fg=theme.TEXT,
                 font=theme.font(9), anchor="w").pack(side="left", fill="x",
                                                     expand=True)
        if task.status == "failed" and task.error:
            tk.Label(row, text=task.error[:28], bg=theme.BG, fg=theme.MUTED,
                     font=theme.font(8)).pack(side="right", padx=(6, 0))
        tk.Label(row, text=_fmt_time(task.ended), bg=theme.BG, fg=theme.MUTED,
                 font=theme.font(8)).pack(side="right")

    # ------------------------------------------------------------------ 动作
    def _cancel(self, task) -> None:
        ok = self.app.tasks.cancel(task.id)
        self.app.notify(i18n.t("task.cancel_ok") if ok else i18n.t("task.cancel_noop"),
                        not ok)
        self.refresh()

    def _clear_history(self) -> None:
        n = self.app.tasks.clear_history()
        self.app.notify(f"{i18n.t('task.clear')} · {n}")
        self.refresh()

    def close(self) -> None:
        if getattr(self.app, "_task_panel", None) is self:
            self.app._task_panel = None
        self.destroy()
