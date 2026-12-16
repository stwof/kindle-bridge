# -*- coding: utf-8 -*-
"""阅读器 · 沉浸模式、章节迷你地图与阅读统计的 mixin。

从 pages/reader.py 平移（逻辑未改），边界 toggle_side_panels ~ _tick_stats。
三段功能彼此独立但都是「阅读视图增强」，合并为一个 mixin 避免碎片化。
"""
from __future__ import annotations

import json
import time
import tkinter as tk

from desktop import logs
from desktop import services as svc
from desktop import theme


class ViewFeaturesMixin:
    # ---------------- 响应式 / 沉浸 ----------------
    def toggle_side_panels(self) -> None:
        self._compact = not self._compact
        self._apply_columns()

    def toggle_immersive(self) -> None:
        """专注模式：隐藏页头、工具栏与两侧栏，正文独占窗口。"""
        self._immersive = not getattr(self, "_immersive", False)
        self._apply_immersive()

    def _apply_immersive(self) -> None:
        on = getattr(self, "_immersive", False)
        try:
            if on:
                self._pre_compact = self._compact
                self.header_box.pack_forget()
                self.header_divider.pack_forget()
                self.toolbar_bar.master.grid_remove()
                self.reader_body.pack_configure(padx=0, pady=0)
                # 连全局导航与顶栏一起收起，正文才真正独占窗口
                self.app.sidebar.grid_remove()
                self.app.top_bar.grid_remove()
                self._immersive_btn.place(relx=0.995, rely=0.012, anchor="ne")
            else:
                self.header_divider.pack(fill="x", padx=theme.px(28),
                                         pady=(theme.px(16), 0),
                                         before=self.reader_body)
                self.header_box.pack(fill="x", padx=theme.px(28),
                                     pady=(theme.px(22), 0),
                                     before=self.header_divider)
                self.toolbar_bar.master.grid()
                self.reader_body.pack_configure(padx=theme.px(20),
                                                pady=(0, theme.px(18)))
                if getattr(self.app, "_sidebar_visible", True):
                    self.app.sidebar.grid()
                self.app.top_bar.grid()
                self._immersive_btn.place_forget()
        except (AttributeError, tk.TclError):
            pass
        self._apply_columns()
        if self.doc:
            self.render()

    def _apply_columns(self) -> None:
        body = self.center_card.master
        mode = self.layout_var.get()
        dual = bool(self.doc) and mode == "dual"
        immersive = getattr(self, "_immersive", False)
        if self._compact or immersive:
            self.left_panel.grid_remove()
            self.right_panel.grid_remove()
            body.grid_columnconfigure(0, weight=0, minsize=0)
            body.grid_columnconfigure(2, weight=0, minsize=0)
            self._auto_hidden_right = False
        else:
            self.left_panel.grid()
            body.grid_columnconfigure(0, weight=0, minsize=theme.px(230))
            # 双页 + 非宽屏：自动收起右栏，避免两页各被压到 200px 以下。
            # 断点按逻辑宽度算：150% 缩放下的 1280px 物理宽度等价于 853px。
            logical = self.app.winfo_width() / max(0.1, float(
                getattr(self.app, "ui_scale", 1.0) or 1.0))
            auto_hide = dual and logical < 1360
            self._auto_hidden_right = auto_hide
            if auto_hide:
                self.right_panel.grid_remove()
                body.grid_columnconfigure(2, weight=0, minsize=0)
            else:
                self.right_panel.grid()
                body.grid_columnconfigure(2, weight=0, minsize=theme.px(280))
        center = self.center_card
        if dual:
            center.grid_columnconfigure(0, weight=1, minsize=theme.px(180))
            center.grid_columnconfigure(2, weight=1, minsize=theme.px(180))
            self.reader_text2.grid()
        else:
            center.grid_columnconfigure(0, weight=1, minsize=theme.px(200))
            center.grid_columnconfigure(2, weight=0, minsize=0)
            self.reader_text2.grid_remove()
        # 分页按可视行数估算，字体/宽度变化仍可能让某页多出一两行；
        # 保留细滚动条作为兜底，保证任何书籍都不会出现「内容在视野外读不到」。
        self.reader_scroll.grid()
        if mode == "dual":
            self.reader_scroll2.grid()
        else:
            self.reader_scroll2.grid_remove()

    # ---------------- 章节迷你地图 ----------------
    def _draw_mini_map(self) -> None:
        """按章节块数比例画整书密度条；当前章高亮，点击跳转。"""
        c = getattr(self, "mini_map", None)
        if c is None:
            return
        try:
            pal = self._tree_palette()
            c.configure(bg=pal["panel"])
            c.delete("all")
            w, h = max(1, c.winfo_width()), max(6, c.winfo_height())
            if not self.doc or not self.doc.chapters:
                self._mini_spans = []
                return
            total = sum(max(1, len(ch.blocks)) for ch in self.doc.chapters)
            x = 0.0
            spans = []
            for i, ch in enumerate(self.doc.chapters):
                span = max(1, len(ch.blocks)) / total * w
                color = theme.PRIMARY if i == self.chapter else pal["line"]
                c.create_rectangle(x, 2, x + max(1.0, span - 1), h - 2,
                                   fill=color, outline="")
                spans.append((x, x + span))
                x += span
            self._mini_spans = spans
        except (AttributeError, tk.TclError):
            pass

    def _on_mini_map_click(self, event) -> None:
        if not self.doc or not self.doc.chapters:
            return
        w = max(1, self.mini_map.winfo_width())
        ratio = min(1.0, max(0.0, float(event.x) / w))
        total = sum(max(1, len(ch.blocks)) for ch in self.doc.chapters)
        target, acc = ratio * total, 0
        for i, ch in enumerate(self.doc.chapters):
            acc += max(1, len(ch.blocks))
            if target <= acc:
                self._jump_chapter(i)
                return
        self._jump_chapter(len(self.doc.chapters) - 1)

    def _jump_chapter(self, idx: int) -> None:
        self.chapter = max(0, min(idx, len(self.doc.chapters) - 1))
        self.para = 0
        self.page = 0
        self.render()
        self.save_current()

    # ---------------- 阅读统计 ----------------
    def _start_reading_session(self, key: str) -> None:
        self._flush_reading_stats()
        self._stats_key = key
        self._session_start = time.time()
        self._session_seconds = 0.0
        self._session_pages = 0
        self._tick_stats()

    def _flush_reading_stats(self) -> None:
        """把本次阅读时长/页数累加到 reading-stats.json（切书或离开页面时）。"""
        key = getattr(self, "_stats_key", "")
        start = getattr(self, "_session_start", 0.0)
        if not key or not start:
            return
        total = getattr(self, "_session_seconds", 0.0) + max(0.0, time.time() - start)
        pages = getattr(self, "_session_pages", 0)
        if total >= 1 or pages:
            try:
                svc.add_reading_time(key, total, pages)
            except Exception as exc:  # noqa: BLE001 - 统计失败不影响阅读
                logs.log_exception("阅读统计写入失败", exc, "reader")
        self._session_seconds = 0.0
        self._session_pages = 0
        self._session_start = time.time() if key else 0.0

    def _tick_stats(self) -> None:
        if self._stats_job:
            try:
                self.app.after_cancel(self._stats_job)
            except Exception:  # noqa: BLE001
                pass
        self._stats_job = ""
        if not getattr(self, "_session_start", 0.0):
            return
        total = getattr(self, "_session_seconds", 0.0) + max(
            0.0, time.time() - self._session_start)
        mins = int(total // 60)
        text = f"本次 {mins} 分钟" if mins else "本次 <1 分钟"
        try:
            self.stats_label.configure(text=text)
        except tk.TclError:
            return
        self._stats_job = self.app.after(30000, self._tick_stats)
