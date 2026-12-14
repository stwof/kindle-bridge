# -*- coding: utf-8 -*-
"""导出页面。"""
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


class ExportSection(Section):
    key, title, subtitle = "export", "导出", "EXPORT CENTER"

    # ⚠️ 两类数据源必须让用户一眼分清：
    #   「我的标注」= 阅读器里自己划的词（annotations.json，F-03）
    #   其余         = Kindle 设备上的 clippings 与生词库
    KINDS = [
        ("local-annotations-md", "我的标注 Markdown", "阅读器里划的词（不含设备标注）"),
        ("local-annotations-csv", "我的标注 CSV", "Excel 可直接打开"),
        ("local-annotations-json", "我的标注 JSON", "保留完整结构"),
        ("highlights-md", "标注 Markdown 合集", "按书分文件的 Markdown 包（设备）"),
        ("highlights-csv", "标注 CSV", "适合表格与进一步处理（设备）"),
        ("highlights-json", "标注 JSON", "保留完整结构（设备）"),
        ("weread-txt", "微信读书笔记", "可直接粘贴的纯文本"),
        ("vocab-md", "生词本 Markdown", "按查询次数整理"),
        ("vocab-csv", "生词本 CSV", "适合 Excel 打开"),
        ("vocab-anki", "Anki 导入文件", "制表符分隔"),
        ("all", "全部打包", "一次导出所有格式"),
    ]

    def build(self) -> None:
        ttk.Button(self.actions, text="刷新数据", style="Ghost.TButton",
                   command=lambda: self.app.run_async(lambda: svc.collect(True))).pack(side="right")
        card = theme.card(self.frame)
        card.pack(fill="both", expand=True, padx=26, pady=(0, 22))
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(1, weight=1)
        tk.Label(card, text="选择导出格式", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(13, True)).grid(row=0, column=0, sticky="w", padx=18, pady=(18, 10))
        box, self.kinds = make_tree(card, ["格式", "名称", "说明"], [180, 220, 460],
                                    selectmode="browse", height=12)
        box.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 10))
        set_tree(self.kinds, [(k, n, d) for k, n, d in self.KINDS])
        bar = tk.Frame(card, bg=theme.CARD)
        bar.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 18))
        self.info = tk.Label(bar, text="「我的标注」来自阅读器里划的词；其余格式导出 Kindle 设备里的标注与生词库",
                             bg=theme.CARD, fg=theme.MUTED, font=theme.font(9))
        self.info.pack(side="left")
        ttk.Button(bar, text="导出到文件", style="Primary.TButton",
                   command=self.do_export).pack(side="right")

    def do_export(self) -> None:
        sel = self.kinds.selection()
        if not sel:
            self.app.notify("请选择一种格式", True)
            return
        kind = self.KINDS[self.kinds.index(sel[0])][0]
        try:
            name, data, _mime = svc.export_data(kind)
        except Exception as ex:  # noqa: BLE001
            self.app.notify(str(ex), True)
            return
        # 空数据不许落盘：自产标注为空时 export_local_annotations 返回空 bytes，
        # 直接写会得到一个 0 字节文件，用户以为导出成功了（验收 5）。
        if not data:
            if kind.startswith("local-annotations-"):
                self.app.notify("还没有自产标注，请先在阅读器中划词", True)
            else:
                self.app.notify("没有可导出的内容", True)
            return
        path = filedialog.asksaveasfilename(title="保存导出文件", initialfile=name)
        if not path:
            return
        with open(path, "wb") as f:
            f.write(data)
        self.app.notify(f"已导出：{path}")


# ---------------------------------------------------------------------------
# 使用说明
# ---------------------------------------------------------------------------
