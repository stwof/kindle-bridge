# -*- coding: utf-8 -*-
"""朗读与有声书页面。"""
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


class VoiceSection(Section):
    key, title, subtitle = "voice", "朗读与有声书", "SPEECH STUDIO"

    def build(self) -> None:
        body = tk.Frame(self.frame, bg=theme.BG)
        body.pack(fill="both", expand=True, padx=26, pady=(0, 22))
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)
        left = theme.card(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left.grid_rowconfigure(2, weight=1)
        tk.Label(left, text="本机 TTS 朗读", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(13, True)).pack(anchor="w", padx=18, pady=(18, 8))
        self.tts_state = tk.Label(left, text="检测语音引擎…", bg=theme.CARD,
                                  fg=theme.MUTED, font=theme.font(9))
        self.tts_state.pack(anchor="w", padx=18)
        inputbox, self.text = make_text(left, height=10)
        inputbox.pack(fill="both", expand=True, padx=18, pady=12)
        bar = tk.Frame(left, bg=theme.CARD)
        bar.pack(fill="x", padx=18, pady=(0, 16))
        self.voice = tk.StringVar()
        ttk.Combobox(bar, textvariable=self.voice, state="readonly",
                     width=20).pack(side="left")
        self.voice_box = bar.winfo_children()[-1]
        ttk.Button(bar, text="朗读", style="Primary.TButton",
                   command=self.speak).pack(side="left", padx=8)
        ttk.Button(bar, text="保存 WAV", command=self.save_wav).pack(side="left")
        self.tts_log = tk.Label(left, text="", bg=theme.CARD, fg=theme.MUTED,
                                font=theme.font(9), anchor="w")
        self.tts_log.pack(fill="x", padx=18, pady=(0, 14))

        right = theme.card(body)
        right.grid(row=0, column=1, sticky="nsew")
        tk.Label(right, text="整本书有声书", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(13, True)).pack(anchor="w", padx=18, pady=(18, 8))
        self.audio_state = tk.Label(right, text="检测中…", bg=theme.CARD,
                                    fg=theme.MUTED, font=theme.font(9), wraplength=360,
                                    justify="left")
        self.audio_state.pack(anchor="w", padx=18)
        tk.Label(right, text="选择书架中的书", bg=theme.CARD, fg=theme.MUTED,
                 font=theme.font(9)).pack(anchor="w", padx=18, pady=(14, 4))
        self.books = ttk.Combobox(right, state="readonly", width=32)
        self.books.pack(fill="x", padx=18)
        opts = tk.Frame(right, bg=theme.CARD)
        opts.pack(fill="x", padx=18, pady=12)
        tk.Label(opts, text="语言", bg=theme.CARD).pack(side="left")
        self.lang = tk.StringVar(value="zh")
        ttk.Combobox(opts, textvariable=self.lang, state="readonly", width=8,
                     values=["zh", "en", "fr", "de", "es"]).pack(side="left", padx=8)
        ttk.Button(right, text="开始转换", style="Success.TButton",
                   command=self.start_audio).pack(fill="x", padx=18)
        ttk.Button(right, text="取消转换", style="Danger.TButton",
                   command=lambda: self.app.run_async(svc.audiobook_cancel)).pack(
                       fill="x", padx=18, pady=8)
        self.progress = ttk.Progressbar(right, mode="determinate", maximum=100)
        self.progress.pack(fill="x", padx=18, pady=8)
        self.progress_text = tk.Label(right, text="", bg=theme.CARD, fg=theme.MUTED,
                                      font=theme.font(9), anchor="w")
        self.progress_text.pack(fill="x", padx=18)
        ttk.Button(right, text="打开有声书目录", style="Ghost.TButton",
                   command=lambda: svc.open_path(os.path.join(svc.OUT_DIR, "audiobook"))).pack(
                       anchor="w", padx=18, pady=14)
        self.voices = []

    def on_show(self) -> None:
        self.app.run_async(svc.tts_voices, self._voices)
        self.app.run_async(lambda: svc.audiobook_state(force=True), self._audio)
        self.app.run_async(svc.shelf, self._books)
        self._poll()

    def _voices(self, voices: list[dict]) -> None:
        self.voices = voices
        keys = [v["id"] for v in voices]
        self.voice_box.configure(values=keys)
        if keys:
            default = next((v["id"] for v in voices if v.get("default")), keys[0])
            self.voice.set(default)
        st = svc.status().get("tts", {})
        self.tts_state.configure(
            text="本机 TTS 可用" if st.get("available") else (st.get("detail") or "未安装 Coqui TTS"),
            fg=theme.SUCCESS if st.get("available") else theme.WARNING)

    def _books(self, books: list[dict]) -> None:
        self.book_keys = [b["key"] for b in books]
        self.books.configure(values=[b["title"] for b in books])
        if books:
            self.books.current(0)

    def _audio(self, st: dict) -> None:
        self.audio_state.configure(
            text=("已检测到 ebook2audiobook" if st.get("available")
                  else (st.get("hint") or "未检测到 ebook2audiobook")))

    def _poll(self) -> None:
        if self.app.current_key != self.key:
            return
        try:
            p = svc.audiobook_state().get("progress") or {}
            pct = float(p.get("percent") or 0)
            self.progress["value"] = min(100, pct)
            self.progress_text.configure(text=str(p.get("message") or p.get("status") or ""))
            self._sync_audio_task(p)
        except Exception:
            pass
        self.app.after(1200, self._poll)

    def _sync_audio_task(self, prog: dict) -> None:
        """有声书导出是别的模块在跑，任务中心只做镜像 + 转发取消。"""
        center = getattr(self.app, "tasks", None)
        if center is None:
            return
        key = "audiobook"
        task = center.find(key)
        err = str(prog.get("error") or "")
        if prog.get("active"):
            msg = str(prog.get("phase") or "转换中")
            book = str(prog.get("book") or "")
            if book:
                msg = f"{msg} · {os.path.basename(book)}"
            if task is None:
                task = center.track("audiobook", "整本有声书导出", dedupe=key,
                                    message=msg, cancel=svc.audiobook_cancel)
            center.update(task.id, message=msg)
        elif task is not None:
            center.finish(task.id, "failed" if err else "done", err or "导出结束")

    def _payload(self) -> tuple[str, str | None]:
        text = self.text.get("1.0", "end").strip()
        return text, self.voice.get() or None

    def _synth(self, save: bool):
        text, voice = self._payload()
        info = svc.tts_synth(text, voice)
        if save:
            fname = filedialog.asksaveasfilename(
                title="保存语音", defaultextension=".wav",
                initialfile=f"kindle-bridge-{voice or 'voice'}.wav",
                filetypes=[("WAV 音频", "*.wav")])
            if fname:
                with open(fname, "wb") as f:
                    f.write(info["bytes"])
                return f"已保存到 {fname}"
        play_wav(info["bytes"])
        return f"已朗读 {len(text)} 字 · {voice}"

    def speak(self) -> None:
        self.app.run_async(lambda: self._synth(False),
                           lambda msg: self.tts_log.configure(text=msg),
                           lambda e: self.app.notify(str(e), True))

    def save_wav(self) -> None:
        self.app.run_async(lambda: self._synth(True),
                           lambda msg: self.tts_log.configure(text=msg),
                           lambda e: self.app.notify(str(e), True))

    def start_audio(self) -> None:
        if not getattr(self, "book_keys", []):
            self.app.notify("书架里还没有书", True)
            return
        idx = self.books.current()
        key = self.book_keys[idx] if idx >= 0 else self.book_keys[0]
        self.app.run_async(lambda: svc.audiobook_start(key, self.lang.get()),
                           lambda r: self.app.notify(r.get("error") or "有声书转换已启动",
                                                     bool(r.get("error"))))
