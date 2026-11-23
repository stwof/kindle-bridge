# -*- coding: utf-8 -*-
"""“添加书籍”弹窗：在产品界面里直接录入书目，保存到本机书架。

只依赖本模块与 services，不打开任何外部网页，也不要求用户自己往目录拷书。
选了文件则由程序复制进 inbox 并建立可阅读关联；不选也能先建书目。
"""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog, ttk

from desktop import i18n
from desktop import services as svc
from desktop import theme
from desktop.ui.components import Dialog, form_row, heading, note

_FORMATS = [("EPUB", "epub"), ("TXT", "txt"), ("MOBI / AZW", "mobi")]
_FORMAT_LABELS = [x[0] for x in _FORMATS]


class AddBookDialog(Dialog):
    def __init__(self, master, on_saved=None) -> None:
        super().__init__(master, i18n.t("addbook.title"), 560, 410,
                         min_width=480, min_height=390, resizable=False)
        self.on_saved = on_saved
        self.title_var = tk.StringVar()
        self.author_var = tk.StringVar()
        self.format_var = tk.StringVar(value="EPUB")
        self.note_var = tk.StringVar()
        self.file_var = tk.StringVar(value=i18n.t("addbook.no_file"))
        self.err_var = tk.StringVar()
        self._picked = ""

        head = tk.Frame(self, bg=theme.BG)
        head.pack(fill="x", padx=22, pady=(20, 10))
        tk.Label(head, text="BOOK ENTRY", bg=theme.BG, fg=theme.PRIMARY,
                 font=theme.font(theme.SIZE["2xs"], True)).pack(anchor="w")
        heading(head, i18n.t("addbook.title"), size=theme.SIZE["xl"],
                bg=theme.BG).pack(anchor="w", pady=(3, 0))
        note(head, i18n.t("addbook.note"), wraplength=500,
             bg=theme.BG).pack(anchor="w", pady=(6, 0))

        body = tk.Frame(self, bg=theme.CARD, highlightbackground=theme.BORDER,
                        highlightthickness=1)
        body.pack(fill="both", expand=True, padx=22, pady=(0, 12))
        inner = tk.Frame(body, bg=theme.CARD)
        inner.pack(fill="both", expand=True, padx=18, pady=16)

        rows = [
            (i18n.t("addbook.field.title"), lambda p: ttk.Entry(
                p, textvariable=self.title_var, font=theme.font(theme.SIZE["sm"]))),
            (i18n.t("addbook.field.author"), lambda p: ttk.Entry(
                p, textvariable=self.author_var, font=theme.font(theme.SIZE["sm"]))),
            (i18n.t("addbook.field.format"), lambda p: ttk.Combobox(
                p, textvariable=self.format_var, values=_FORMAT_LABELS,
                state="readonly", font=theme.font(theme.SIZE["sm"]))),
            (i18n.t("addbook.field.note"), lambda p: ttk.Entry(
                p, textvariable=self.note_var, font=theme.font(theme.SIZE["sm"]))),
        ]
        for label, factory in rows:
            row, _ = form_row(inner, label, factory, width=88, bg=theme.CARD)
            row.pack(fill="x", pady=(0, 10))

        frow = tk.Frame(inner, bg=theme.CARD)
        frow.pack(fill="x")
        tk.Label(frow, text=i18n.t("addbook.field.file"), bg=theme.CARD,
                 fg=theme.TEXT, font=theme.font(theme.SIZE["sm"]),
                 width=11, anchor="w").pack(side="left")
        theme.button(frow, i18n.t("addbook.pick"), self._pick,
                     bootstyle="secondary outline").pack(side="left")
        tk.Label(frow, textvariable=self.file_var, bg=theme.CARD, fg=theme.MUTED,
                 font=theme.font(theme.SIZE["xs"]), anchor="w").pack(
            side="left", fill="x", expand=True, padx=(10, 0))

        err = tk.Label(inner, textvariable=self.err_var, bg=theme.CARD,
                       fg=theme.DANGER, font=theme.font(theme.SIZE["xs"]),
                       anchor="w", wraplength=460)
        err.pack(fill="x", pady=(12, 0))

        bar = self.actions(padx=22, pady=(0, 20))
        # side="right" 先放者靠右：主操作放最右，符合桌面习惯
        self._save_btn = theme.button(bar, i18n.t("addbook.save"), self._save,
                                      bootstyle="primary")
        self._save_btn.pack(side="right")
        theme.button(bar, i18n.t("addbook.cancel"), self.destroy,
                     bootstyle="secondary outline").pack(side="right", padx=(0, 8))
        self.bind("<Escape>", lambda _e: self.destroy())
        self.title_var.set("")
        self.after(80, lambda: self.focus_set())

    def _pick(self) -> None:
        p = filedialog.askopenfilename(
            parent=self, title=i18n.t("addbook.pick_title"),
            filetypes=[(i18n.t("addbook.pick_type"),
                        "*.epub *.mobi *.azw *.azw3 *.prc *.txt")])
        if p:
            self._picked = p
            self.file_var.set(os.path.basename(p))
            if not self.title_var.get().strip():
                self.title_var.set(os.path.splitext(os.path.basename(p))[0][:80])
            fmt = os.path.splitext(p)[1].lower().lstrip(".")
            if fmt == "txt":
                self.format_var.set("TXT")
            elif fmt in ("mobi", "azw", "azw3", "prc"):
                self.format_var.set("MOBI / AZW")
            self.err_var.set("")

    def _save(self) -> None:
        title = self.title_var.get().strip()
        if not title:
            self.err_var.set(i18n.t("addbook.err_title"))
            return
        fmt = dict((label, value) for label, value in _FORMATS).get(
            self.format_var.get(), "epub")
        payload = {
            "title": title,
            "author": self.author_var.get().strip(),
            "format": fmt,
            "note": self.note_var.get().strip(),
            "file_path": self._picked,
        }
        self.err_var.set("")
        self._save_btn.configure(state="disabled")

        def done(record) -> None:
            try:
                self.destroy()
            except tk.TclError:
                pass
            try:
                self.master.notify(i18n.t("addbook.saved", title=record["title"]))
            except Exception:  # noqa: BLE001 - 无通知组件时静默
                pass
            try:
                reader = self.master.sections.get("reader")
                if reader and reader.on_shelf_changed:
                    reader.on_shelf_changed()
            except Exception:  # noqa: BLE001
                pass
            if self.on_saved:
                self.on_saved(record)

        def failed(exc) -> None:
            self._save_btn.configure(state="normal")
            self.err_var.set(str(exc)[:120])

        run = getattr(self.master, "run_async", None)
        if callable(run):
            run(lambda: svc.add_manual_book(payload), done, failed)
        else:  # pragma: no cover - 独立弹窗测试用
            try:
                done(svc.add_manual_book(payload))
            except Exception as ex:  # noqa: BLE001
                failed(ex)
