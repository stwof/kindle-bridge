# -*- coding: utf-8 -*-
"""阅读器 · 查词与划词职责的 mixin。

从 pages/reader.py 平移而来（逻辑未改），通过多继承挂到 ReaderSection。
边界：_word_at ~ _dict_popup_close，共 22 个方法、约 257 行。
这些方法只依赖 self 上的控件/状态与下列模块级工具，不依赖 ReaderSection
其他方法的实现细节，可安全独立成一个 mixin。
"""
from __future__ import annotations

import tkinter as tk

from desktop import services as svc
from desktop import theme
from desktop.ui.components import set_tree
from desktop.ui.media import play_wav


class DictionaryMixin:
    def _word_at(self, event) -> str:
        """光标处的词：先取该行文本，再用词典做正向最大匹配。"""
        try:
            idx = self.reader_text.index(f"@{event.x},{event.y}")
            line = int(idx.split(".")[0])
            col = int(idx.split(".")[1])
            text = self.reader_text.get(f"{line}.0", f"{line}.end")
        except (ValueError, tk.TclError):
            return ""
        word = svc.dict_segment(text, col)
        if not word:
            return ""
        start = text.rfind(word, 0, col + 1)
        if start >= 0:
            self.reader_text.tag_remove("sel", "1.0", "end")
            self.reader_text.tag_add("sel", f"{line}.{start}", f"{line}.{start + len(word)}")
        return word

    def on_right_click(self, event) -> None:
        if not self.selected_text():
            self._word_at(event)
        self.context_menu.tk_popup(event.x_root, event.y_root)

    def on_double_click(self, event) -> None:
        word = self._word_at(event) or self.selected_text()
        if word:
            self.dict_query(word, popup=True, event=event)

    def on_selection_release(self, _event) -> None:
        """拖选后自动查词（短延时去重，不抢焦点）。"""
        if self._dict_job:
            self.app.after_cancel(self._dict_job)
        self._dict_job = self.app.after(320, self._lookup_selection_quiet)

    def _lookup_selection_quiet(self) -> None:
        word = self.selected_text()
        if word and len(word) <= 16:
            self.dict_query(word)

    def selected_text(self) -> str:
        try:
            return self.reader_text.get("sel.first", "sel.last").strip()
        except tk.TclError:
            return ""

    def copy_selection(self) -> None:
        s = self.selected_text()
        if s:
            self.app.clipboard_clear()
            self.app.clipboard_append(s)

    def lookup_selection(self) -> None:
        word = self.selected_text()
        if word:
            self.dict_query(word, popup=True)

    # ---------------- 词典面板 ----------------
    def focus_dictionary(self) -> None:
        self.side_tabs.select(self.dict_tab)
        self.dict_entry.focus_set()

    def _dict_placeholder(self) -> None:
        self.dict_word.configure(text="划词即查")
        self.dict_phonetic.configure(text="")
        self.dict_source.configure(text="双击正文中的字或词，也可以直接输入")
        self.dict_body.configure(state="normal")
        self.dict_body.delete("1.0", "end")
        self.dict_body.insert("1.0",
                              "支持中文单字、词与英文单词。\n\n"
                              "查询全程离线：内置词表 + CC-CEDICT + 自定义 StarDict。")
        self.dict_body.configure(state="disabled")
        self.dict_current = {}

    def dict_query(self, word: str, popup: bool = False, event=None,
                   from_history: bool = False) -> None:
        word = (word or "").strip()
        if not word:
            return
        if popup or not from_history:
            self.side_tabs.select(self.dict_tab)
        self.dict_entry.delete(0, "end")
        self.dict_entry.insert(0, word)
        self.dict_word.configure(text=word)
        self.dict_phonetic.configure(text="查询中…")
        self.dict_source.configure(text="")
        self.dict_body.configure(state="normal")
        self.dict_body.delete("1.0", "end")
        self.dict_body.configure(state="disabled")

        def done(res):
            self._dict_done(word, res, popup, event, from_history)

        self.app.run_async(lambda: svc.dict_lookup(word), done,
                           lambda e: self.app.notify(f"查词失败：{e}", True))

    def _dict_done(self, word: str, res: dict, popup: bool, event,
                   from_history: bool) -> None:
        self.dict_current = res or {}
        found = bool(res and res.get("found"))
        self.dict_word.configure(text=res.get("word", word) if found else word)
        self.dict_phonetic.configure(text=res.get("phonetic", "") if found else "")
        src = res.get("source", "") if found else ""
        if res and res.get("suggestions"):
            src += (" · " if src else "") + "试试：" + "、".join(res["suggestions"][:5])
        self.dict_source.configure(text=src or "未找到匹配词条")
        self.dict_body.configure(state="normal")
        self.dict_body.delete("1.0", "end")
        if found:
            for i, entry in enumerate(res.get("entries", []), 1):
                self.dict_body.insert("end", f"{i}.  {entry}\n\n")
        else:
            self.dict_body.insert("end",
                                  "词典里暂时没有这个词。\n\n"
                                  "可以检查拼写，或把 CC-CEDICT / StarDict 放到 dictionary 目录后重启程序。")
        self.dict_body.configure(state="disabled")
        faved = any(x.get("word") == word for x in svc.dict_favorites())
        try:
            self.dict_fav_btn.configure(bootstyle="success outline" if faved
                                        else "primary outline")
        except Exception:  # noqa: BLE001
            pass

        if not from_history and word != (self.dict_history[-1] if self.dict_history else ""):
            self.dict_history.append(word)
            self.dict_history = self.dict_history[-30:]
            self.dict_pos = len(self.dict_history) - 1
            self.app.save_pref("dict_history", self.dict_history)
            self._render_dict_history()
        if popup and event is not None:
            self._dict_popup_show(self.dict_current, event)

    def _dict_suggest(self, _event=None) -> None:
        q = self.dict_entry.get().strip()
        box = self.dict_suggest_box
        if len(q) < 1:
            box.place_forget()
            return
        try:
            items = svc.dict_suggest(q, 6)
        except Exception:  # noqa: BLE001
            items = []
        if not items:
            box.place_forget()
            return
        box.delete(0, "end")
        for item in items:
            box.insert("end", item)
        box.place(in_=self.dict_query_box,
                  x=self.dict_entry.winfo_x(),
                  y=self.dict_entry.winfo_y() + self.dict_entry.winfo_height() + 2,
                  width=max(160, self.dict_entry.winfo_width()))

        def pick(_e):
            sel = box.curselection()
            if not sel:
                return
            word = box.get(sel[0])
            box.place_forget()
            self.dict_query(word)

        box.bind("<ButtonRelease-1>", pick)


    def _render_dict_history(self) -> None:
        rows = [(w,) for w in reversed(self.dict_history)]
        set_tree(self.dict_hist_tree, rows, palette=self._tree_palette())

    def _dict_history_pick(self, _event) -> None:
        sel = self.dict_hist_tree.selection()
        if not sel:
            return
        idx = len(self.dict_history) - 1 - self.dict_hist_tree.index(sel[0])
        if 0 <= idx < len(self.dict_history):
            self.dict_pos = idx
            self.dict_query(self.dict_history[idx], from_history=True)

    def dict_back(self) -> None:
        if self.dict_pos > 0:
            self.dict_pos -= 1
            self.dict_query(self.dict_history[self.dict_pos], from_history=True)

    def dict_forward(self) -> None:
        if self.dict_pos < len(self.dict_history) - 1:
            self.dict_pos += 1
            self.dict_query(self.dict_history[self.dict_pos], from_history=True)

    def dict_speak(self) -> None:
        text = self.dict_current.get("word", "") if self.dict_current else self.dict_entry.get()
        if not text:
            return
        self.app.run_async(lambda: svc.tts_synth(text),
                           lambda info: play_wav(info["bytes"]),
                           lambda e: self.app.notify(str(e), True))

    def dict_copy(self) -> None:
        res = self.dict_current or {}
        text = "\n".join([res.get("word", ""), res.get("phonetic", ""),
                          *res.get("entries", [])]).strip()
        if text:
            self.app.clipboard_clear()
            self.app.clipboard_append(text)
            self.app.notify("释义已复制")

    def dict_favorite(self) -> None:
        res = self.dict_current or {}
        word = res.get("word") or self.dict_entry.get().strip()
        if not word:
            return
        items = svc.dict_favorite(word, res)
        faved = any(x.get("word") == word for x in items)
        self.dict_fav_btn.configure(bootstyle="success outline" if faved
                                    else "primary outline")
        self.app.notify("已收藏到生词本" if faved else "已取消收藏")

    def _dict_popup_show(self, res: dict, event) -> None:
        """双击取词时，在光标旁显示轻量释义卡，不打断阅读。"""
        if not res or not res.get("found"):
            return
        if self._dict_popup is not None:
            try:
                self._dict_popup.destroy()
            except tk.TclError:
                pass
        pop = tk.Toplevel(self.app)
        pop.overrideredirect(True)
        pop.attributes("-topmost", True)
        card = theme.card(pop)
        card.pack(padx=1, pady=1)
        head = tk.Frame(card, bg=theme.CARD)
        head.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(head, text=res.get("word", ""), bg=theme.CARD, fg=theme.TEXT,
                 font=theme.font(13, True)).pack(side="left")
        if res.get("phonetic"):
            tk.Label(head, text=res["phonetic"], bg=theme.CARD, fg=theme.PRIMARY,
                     font=theme.font(9)).pack(side="left", padx=8)
        body = tk.Frame(card, bg=theme.CARD)
        body.pack(fill="x", padx=12, pady=(0, 10))
        for entry in res.get("entries", [])[:2]:
            tk.Label(body, text="· " + entry[:70], bg=theme.CARD, fg=theme.TEXT,
                     font=theme.font(9), wraplength=300,
                     justify="left").pack(anchor="w")
        theme.button(body, "在词典中查看 →", self.focus_dictionary,
                     bootstyle="primary link").pack(anchor="w", pady=(6, 0))
        x = min(event.x_root + 14, self.app.winfo_screenwidth() - 340)
        y = min(event.y_root + 14, self.app.winfo_screenheight() - 180)
        pop.geometry(f"+{max(4, x)}+{max(4, y)}")
        self._dict_popup = pop
        pop.after(6000, lambda: self._dict_popup_close(pop))

    def _dict_popup_close(self, pop) -> None:
        try:
            pop.destroy()
        except tk.TclError:
            pass
        if self._dict_popup is pop:
            self._dict_popup = None

