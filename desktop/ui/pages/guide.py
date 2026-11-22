# -*- coding: utf-8 -*-
"""使用说明页面。"""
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

from desktop import updater
from desktop import services as svc
from desktop import theme
from desktop.epubdoc import Chapter
from desktop.ui.base import Section
from desktop.ui.components import (clear_tree, fit_columns, log, make_text,
                                   make_tree, set_tree)
from desktop.ui.media import play_wav
from desktop.ui.utils import _fmt_size


class GuideSection(Section):
    key, title, subtitle = "guide", "使用说明", "QUICK GUIDE"

    TEXT = """Kindle Bridge 桌面版完全在本机运行：不启动网页服务、不监听端口、不调用浏览器。

阅读器
  · 点左侧「阅读器」→ 从书架选书，TXT / MOBI 会自动转成可排版内容。
  · 支持滚动 / 翻页两种排版、字号与主题切换、目录跳转、全文搜索、书签。
  · 选中文字后右键可查词、朗读、加入标注；Ctrl+F 搜索，Ctrl+D 加书签，左右方向键翻页。

投递与转换
  · 在「投递到设备」里导入 EPUB / MOBI 文件，先体检，再选路线整理、转 AZW3 或直投。
  · 「简繁转换」离线处理 EPUB / TXT，可同时把结果放进收书目录。

朗读与有声书
  · 本机 TTS 使用 Coqui，首次使用会下载语音模型；「朗读与有声书」里可试听并保存 WAV。
  · 整本书有声书依赖可选的 ebook2audiobook，未安装时会给出安装提示。

数据位置
  · 收书：inbox/    导出：export/
  · 阅读进度 / 标注 / 书签：bookshelf/*.json
  · 桌面偏好：bookshelf/desktop-prefs.json

隐私
  · 除了公版书检索与可选的模型 / 工具安装，其余功能均离线完成。
"""

    def build(self) -> None:
        bar = tk.Frame(self.frame, bg=theme.BG)
        bar.pack(fill="x", padx=26, pady=(0, 10))
        tk.Label(bar, text=f"Kindle Bridge {updater.current_version()}",
                 bg=theme.BG, fg=theme.MUTED, font=theme.font(9)).pack(side="left")
        ttk.Button(bar, text="检查更新", style="Ghost.TButton",
                   command=lambda: self.app.check_updates(silent=False)).pack(side="right")
        ttk.Button(bar, text="打开数据目录", style="Ghost.TButton",
                   command=lambda: svc.open_path(svc.DATA_DIR)).pack(side="right", padx=8)

        card = theme.card(self.frame)
        card.pack(fill="both", expand=True, padx=26, pady=(0, 22))
        txt = tk.Text(card, bg=theme.CARD, fg=theme.TEXT, font=theme.font(11),
                      bd=0, relief="flat", wrap="word", padx=24, pady=20)
        sb = ttk.Scrollbar(card, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        txt.insert("1.0", self.TEXT)
        txt.configure(state="disabled")


# ---------------------------------------------------------------------------
# 阅读器（原生排版）
# ---------------------------------------------------------------------------
