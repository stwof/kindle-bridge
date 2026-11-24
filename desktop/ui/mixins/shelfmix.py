# -*- coding: utf-8 -*-
"""阅读器 · 书架数据加载与封面/列表视图的 mixin。

从 pages/reader.py 平移（逻辑未改），边界 load_shelf ~ _show_empty_error。
open_book/render 等「打开与排版」方法仍留在主文件，避免职责混杂。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import filedialog

from desktop import i18n
from desktop import services as svc
from desktop import store as store_mod
from desktop import theme
from desktop.ui.components import set_tree


class ShelfMixin:
    # ---------------- 数据 ----------------
    def on_show(self) -> None:
        # 切回阅读器时按 store 版本号判断：书库在别的页面变了（导入/转换/
        # 删除），这里必须重新拉一次，否则新加到 inbox 的书一直不显示。
        if (not getattr(self, "shelf", [])
                or getattr(self, "_shelf_ver", -1) != self._shelf_version()):
            self.load_shelf()

    def _shelf_version(self) -> int:
        try:
            return store_mod.store().version(store_mod.ShelfStore.KEY)
        except Exception:  # noqa: BLE001 - 版本号只用于优化，取不到就当变了
            return -1

    def on_shelf_changed(self) -> None:
        """书库变了就重拉快照。

        之前在「正在读书」时直接跳过，导致读书界面导入新书后左侧书架看不到。
        现在只更新左侧列表/封面数据（load_shelf 不触碰正文排版），因此正在
        读书时同样安全，书签/当前章/滚动位置都不受影响。
        """
        self.load_shelf()

    def open_add_book(self) -> None:
        """产品化的添加入口：在界面里录入书籍信息，由程序负责保存与展示。"""
        from desktop.ui.addbook import AddBookDialog
        if getattr(self, "_add_dialog", None) is not None:
            try:
                if self._add_dialog.winfo_exists():
                    self._add_dialog.lift()
                    return
            except Exception:  # noqa: BLE001
                pass
        self._add_dialog = AddBookDialog(self.app)

    def import_books(self) -> None:
        """兼容旧入口：选文件 → 复制进收书目录 → 刷新书架展示。

        产品界面默认走 open_add_book() 的表单；这里保留给脚本/旧测试调用。
        """
        paths = filedialog.askopenfilenames(
            title=i18n.t("reader.import.title"),
            filetypes=[(i18n.t("reader.import.type"),
                        "*.epub *.mobi *.azw *.azw3 *.prc")])
        if not paths:
            return

        def done(made: list[str]) -> None:
            # import_files 内部已 invalidate shelf。立即重拉（load_shelf 完成时
            # 会记录最新版本号），不依赖订阅回调的 120ms 去抖时序。
            self.load_shelf()
            self.app.notify(
                i18n.t("reader.import.ok", n=len(made)))

        self.app.run_async(
            lambda: svc.import_files(list(paths)), done,
            lambda exc: self.app.notify(str(exc), True))

    def load_shelf(self) -> None:
        def loaded(books: list[dict]) -> None:
            self._render_shelf(books)
            self._shelf_ver = self._shelf_version()

        self.app.run_async(svc.shelf, loaded)

    def refresh_shelf(self) -> None:
        """用户点「刷新」时绕过快照缓存，强制重扫一次。"""
        try:
            svc.invalidate_shelf()
        except Exception:  # noqa: BLE001 - 缓存失效失败也不该挡住刷新
            pass
        self.load_shelf()

    # ---------------- 书架：视图 / 排序 / 封面 ----------------
    def _set_shelf_view(self, mode: str) -> None:
        """切换封面 / 列表视图（方案 B：封面为默认视图）。"""
        if mode not in ("cover", "list") or mode == getattr(self, "shelf_view", ""):
            return
        self.shelf_view = mode
        self.app.save_pref("shelf_view", mode)
        self._apply_shelf_view()

    def _apply_shelf_view(self) -> None:
        cover = getattr(self, "shelf_view", "cover") == "cover"
        try:
            if cover:
                self.shelf_list_box.grid_remove()
                self.shelf_cover_box.grid()
            else:
                self.shelf_cover_box.grid_remove()
                self.shelf_list_box.grid()
        except (AttributeError, tk.TclError):
            return
        pal = self._tree_palette()
        light = pal.get("panel") == theme.CARD
        for mode, lb in getattr(self, "_view_chips", {}).items():
            on = mode == self.shelf_view
            try:
                # 分段控件：选中片抬高一层（浅色主题纯白），未选中与轨道同色。
                bg = (theme.WHITE if light else pal["selected"]) if on else (
                    theme.SOFT_PRIMARY if light else pal["panel"])
                lb.configure(bg=bg,
                             fg=theme.readable_fg(bg) if on else pal["muted"],
                             highlightbackground=theme.BORDER if on else bg)
            except tk.TclError:
                pass
        if cover:
            self._render_covers(getattr(self, "shelf_rows", []))

    def _on_sort_changed(self) -> None:
        self.app.save_pref("shelf_sort", self.shelf_sort_var.get())
        self._filter_shelf()

    def _sort_books(self, books: list[dict]) -> list[dict]:
        """按当前排序规则返回新列表（不修改原数据）。"""
        mode = self.shelf_sort_var.get() if hasattr(self, "shelf_sort_var") else "最近"
        if mode == "书名":
            return sorted(books, key=lambda b: (b.get("title") or "").lower())
        if mode == "作者":
            return sorted(books, key=lambda b: ((b.get("author") or "").lower(),
                                                (b.get("title") or "").lower()))
        if mode == "进度":
            return sorted(books, key=lambda b: -float(
                (b.get("last") or {}).get("percent") or 0))
        # 默认「最近」：读过按最后阅读时间，没读过按文件修改时间
        return sorted(books, key=lambda b: -float(
            (b.get("last") or {}).get("at") or b.get("mtime") or 0))

    def _render_covers(self, books: list[dict]) -> None:
        """渲染两列封面网格；先上首字占位，封面图异步补。"""
        if not hasattr(self, "cover_inner"):
            return
        pal = self._tree_palette()
        for w in self.cover_inner.winfo_children():
            w.destroy()
        self._cover_widgets = []
        self._cover_labels = []
        self._cover_muted = []
        self._cover_line = []
        self._cover_imgs = {}
        self._cover_cards = {}
        for i, book in enumerate(books):
            self._cover_card(book, i // 2, i % 2, pal)
        self.cover_inner.update_idletasks()
        self.shelf_canvas.configure(scrollregion=self.shelf_canvas.bbox("all"))
        self._load_covers_async(books)

    def _cover_card(self, book: dict, row: int, col: int, pal: dict) -> None:
        key = book.get("key") or ""
        cur = key == getattr(self, "key_current", "")
        card = tk.Frame(self.cover_inner, bg=pal["panel"],
                        highlightthickness=theme.px(2),
                        highlightbackground=theme.PRIMARY if cur else pal["line"])
        card.grid(row=row, column=col, padx=theme.px(3), pady=theme.px(3),
                  sticky="n")
        self._cover_cards[key] = card
        self._cover_widgets.append(card)

        # 固定 92×124 的封面位：真实封面与占位同尺寸，两列行高保持一致
        ph = tk.Frame(card, bg=pal["line"], width=theme.px(92),
                      height=theme.px(124))
        ph.pack(padx=theme.px(4), pady=(theme.px(4), theme.px(2)))
        ph.pack_propagate(False)
        img = tk.Label(ph, text=(book.get("title") or "?")[:1], bg=pal["line"],
                       fg=pal["muted"], font=theme.font(20, True))
        img.place(relx=0.5, rely=0.5, anchor="center")
        self._cover_imgs[key] = img
        self._cover_widgets.append(img)
        self._cover_muted.append(img)
        self._cover_line.append(ph)

        title = book.get("title") or "未命名"
        short = title if len(title) <= 9 else title[:8] + "…"
        tl = tk.Label(card, text=short, bg=pal["panel"], fg=pal["fg"],
                      font=theme.font(8), wraplength=theme.px(92),
                      justify="left", anchor="w")
        tl.pack(fill="x", padx=theme.px(6))
        self._cover_widgets.append(tl)
        self._cover_labels.append(tl)

        # meta 行：进度在左、需转换徽章在右（不用 place，避免几何未定跑位）
        mrow = tk.Frame(card, bg=pal["panel"])
        mrow.pack(fill="x", padx=6, pady=(0, 4))
        pct = float((book.get("last") or {}).get("percent") or 0)
        ext = (book.get("ext") or "").lstrip(".").upper()
        ml = tk.Label(mrow, text=f"{pct:.0f}% · {ext}", bg=pal["panel"],
                      fg=pal["muted"], font=theme.font(7), anchor="w")
        ml.pack(side="left")
        self._cover_widgets.append(mrow)
        self._cover_widgets.append(ml)
        self._cover_muted.append(ml)
        if (book.get("kind") or "") == "mobi":
            tk.Label(mrow, text="需转换", bg="#D97706", fg="#FFFFFF",
                     font=theme.font(7, True), padx=3).pack(side="right")

        for w in (card, img, tl, ml):
            w.bind("<Button-1>", lambda _e, k=key: self._select_cover(k))
            w.bind("<Double-Button-1>", lambda _e, k=key: self.open_book(k))
            w.bind("<MouseWheel>", self._on_cover_wheel)

    def _select_cover(self, key: str) -> None:
        pal = self._tree_palette()
        for k, card in getattr(self, "_cover_cards", {}).items():
            try:
                card.configure(highlightbackground=theme.PRIMARY if k == key
                               else pal["line"])
            except tk.TclError:
                pass

    def _load_covers_async(self, books: list[dict]) -> None:
        """后台批量取封面（仅 EPUB），完成后回主线程贴图，避免开书架卡顿。"""
        if not books:
            return
        need = [b for b in books
                if (b.get("kind") or "") == "epub" and b.get("key")
                and b["key"] not in self._cover_cache
                and b["key"] not in self._cover_pending]
        if not need:
            self._apply_cover_images()
            return
        keys = [b["key"] for b in need]
        self._cover_pending.update(keys)

        def work():
            out = []
            for k in keys:
                try:
                    got = svc.book_cover(k)
                except Exception:  # noqa: BLE001 - 单本封面失败不影响整墙
                    got = None
                if got:
                    out.append((k, got[0]))
            return out

        def done(pairs):
            self._cover_pending.difference_update(keys)
            for k, path in pairs:
                self._cover_cache[k] = path
            self._apply_cover_images()

        self.run_async(work, done)

    def _apply_cover_images(self) -> None:
        """把已缓存的封面文件贴到对应卡片（主线程执行）。"""
        try:
            from PIL import Image, ImageTk
        except Exception:  # noqa: BLE001 - 未装 Pillow 时保留首字占位
            return
        for key, path in list(getattr(self, "_cover_cache", {}).items()):
            lbl = getattr(self, "_cover_imgs", {}).get(key)
            if lbl is None or not path:
                continue
            try:
                if not lbl.winfo_exists() or getattr(lbl, "_kb_cover", False):
                    continue
                im = Image.open(path).convert("RGB")
                im.thumbnail((theme.px(92), theme.px(124)))
                ph_img = ImageTk.PhotoImage(im)
            except Exception:  # noqa: BLE001 - 坏图退回占位
                continue
            lbl.configure(image=ph_img, text="")
            lbl.image = ph_img  # 防止 PhotoImage 被回收
            lbl._kb_cover = True

    def _paint_covers(self, pal: dict) -> None:
        """主题切换时刷新封面卡片配色（动态控件不在 _theme_* 登记表里）。"""
        for w in getattr(self, "_cover_widgets", ()):
            try:
                w.configure(bg=pal["panel"])
            except tk.TclError:
                pass
        for w in getattr(self, "_cover_labels", ()):
            try:
                w.configure(fg=pal["fg"])
            except tk.TclError:
                pass
        for w in getattr(self, "_cover_muted", ()):
            try:
                w.configure(fg=pal["muted"])
            except tk.TclError:
                pass
        for w in getattr(self, "_cover_line", ()):
            try:
                w.configure(bg=pal["line"])
            except tk.TclError:
                pass
        cur = getattr(self, "key_current", "")
        for k, card in getattr(self, "_cover_cards", {}).items():
            try:
                card.configure(highlightbackground=theme.PRIMARY if k == cur
                               else pal["line"])
            except tk.TclError:
                pass

    def _on_cover_resize(self, event) -> None:
        try:
            self.shelf_canvas.itemconfigure(self._cover_win, width=event.width)
        except tk.TclError:
            pass

    def _on_cover_wheel(self, event) -> None:
        if getattr(event, "delta", 0):
            self.shelf_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _render_shelf(self, books: list[dict]) -> None:
        self.shelf = books
        self._filter_shelf()

    def _filter_shelf(self) -> None:
        # shelf_rows 必须与树上显示的行一一对应：过滤后若仍按全量列表索引，
        # 点搜索结果会打开另一本书（验收实测：搜 Sherlock 却打开了《紅樓夢》）。
        q = self.shelf_q.get().strip().lower()
        view: list[dict] = []
        for b in getattr(self, "shelf", []):
            if q and q not in (b.get("title", "") + b.get("author", "")).lower():
                continue
            view.append(b)
        view = self._sort_books(view)
        rows = []
        tags: dict[int, str] = {}
        for i, b in enumerate(view):
            pct = float((b.get("last") or {}).get("percent") or 0)
            title = b.get("title", "")
            if (b.get("kind") or "") == "mobi":
                # 需 Calibre 转换：书名带格式后缀 + 橙色 tag，列表里一眼可辨
                ext = (b.get("ext") or "").lstrip(".").upper()
                title = f"{title} · {ext}"
                tags[i] = "needs"
            elif pct >= 99:
                tags[i] = "ok"
            rows.append((title, b.get("author", ""), f"{pct:.0f}%"))
        self.shelf_rows = view
        set_tree(self.shelf_tree, rows, tags, palette=self._tree_palette())
        if getattr(self, "shelf_view", "cover") == "cover":
            self._render_covers(view)

    def _open_selected(self, _event) -> None:
        sel = self.shelf_tree.selection()
        view = getattr(self, "shelf_rows", [])
        if not sel:
            return
        idx = self.shelf_tree.index(sel[0])
        if idx >= len(view):
            return
        self.open_book(view[idx]["key"])

    def _show_empty_error(self, message: str) -> None:
        """打开失败时给出明确的错误空状态，不继续显示上一本书的正文。

        复现场景：先打开一本正常书，再点一本损坏/未转换的书，旧版只弹一个
        一闪而过的 toast，正文仍是上一本、状态栏永远停在「正在准备这本书…」。
        """
        msg = str(message)
        try:
            inner = self.empty_view.winfo_children()[0]
            labels = [c for c in inner.winfo_children() if isinstance(c, tk.Label)]
            if len(labels) >= 2:
                labels[1].configure(text="这本书暂时打不开")
            if len(labels) >= 3:
                labels[2].configure(text=msg[:90], wraplength=330)
        except (IndexError, tk.TclError):
            pass
        self.empty_view.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.8)
