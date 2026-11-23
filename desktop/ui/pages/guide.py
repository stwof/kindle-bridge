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

from desktop import i18n
from desktop import updater
from desktop import services as svc
from desktop import theme
from desktop.epubdoc import Chapter
from desktop.ui.base import Section
from desktop.ui.components import (Dialog, clear_tree, fit_columns, log,
                                   make_text, make_tree, note, set_tree)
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

插件（可选）
  · 点右上「插件管理」可查看内置的书源 / 格式 / 主题 / 词典能力。
  · 自定义插件放在 bookshelf/plugins/<id>/manifest.json，重启后生效。
  · 插件只提供 JSON 声明，不会执行外部 Python 代码。

隐私
  · 除了公版书检索与可选的模型 / 工具安装，其余功能均离线完成。
  · 局域网进度同步默认关闭；开启后只在本地网络临时监听，不连任何云服务。
"""

    def build(self) -> None:
        bar = tk.Frame(self.frame, bg=theme.BG)
        bar.pack(fill="x", padx=26, pady=(0, 10))
        tk.Label(bar, text=f"Kindle Bridge {updater.current_version()}",
                 bg=theme.BG, fg=theme.MUTED, font=theme.font(9)).pack(side="left")
        self._bar_buttons = {}
        for key, command, side_pad in (
            ("guide.btn.check", lambda: self.app.check_updates(silent=False), 0),
            ("guide.btn.plugins", self._open_plugins, 8),
            ("guide.btn.lansync", self._open_lansync, 8),
            ("guide.btn.scale", self._open_scale, 8),
            ("guide.btn.data", lambda: svc.open_path(svc.DATA_DIR), 8),
        ):
            btn = ttk.Button(bar, text=i18n.t(key), style="Ghost.TButton",
                             command=command)
            btn.pack(side="right", padx=side_pad)
            self._bar_buttons[key] = btn

        card = theme.card(self.frame)
        card.pack(fill="both", expand=True, padx=26, pady=(0, 22))
        txt = tk.Text(card, bg=theme.CARD, fg=theme.TEXT, font=theme.font(11),
                      bd=0, relief="flat", wrap="word", padx=24, pady=20)
        sb = ttk.Scrollbar(card, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        txt.insert("1.0", i18n.t("guide.text"))
        txt.configure(state="disabled")
        self.guide_text = txt

    def retranslate(self) -> None:
        """语言切换后刷新页头、按钮与说明正文（弹窗下次打开生效）。"""
        super().retranslate()
        for key, btn in getattr(self, "_bar_buttons", {}).items():
            try:
                btn.configure(text=i18n.t(key))
            except Exception:  # noqa: BLE001
                pass
        txt = getattr(self, "guide_text", None)
        if txt is not None:
            try:
                txt.configure(state="normal")
                txt.delete("1.0", "end")
                txt.insert("1.0", i18n.t("guide.text"))
                txt.configure(state="disabled")
            except Exception:  # noqa: BLE001
                pass

    def _open_plugins(self) -> None:
        """插件管理弹窗：内置能力 + 用户插件；内置项只读。"""
        win = Dialog(self.app, i18n.t("guide.plugins.title"), 680, 440,
                     min_width=520, min_height=320)
        win.note(i18n.t("guide.plugins.note"), pady=(14, 6))
        box, tv = make_tree(
            win, [i18n.t("guide.plugins.col.name"), i18n.t("guide.plugins.col.kind"),
                  i18n.t("guide.plugins.col.version"), i18n.t("guide.plugins.col.state"),
                  i18n.t("guide.plugins.col.desc")],
            [170, 92, 56, 62, 250], selectmode="browse", height=12)
        box.pack(fill="both", expand=True, padx=16, pady=(0, 8))

        def refresh() -> None:
            for item in tv.get_children():
                tv.delete(item)
            for p in svc.plugins_list():
                state = p["error"] or (i18n.t("guide.plugins.on")
                                       if p["enabled"] else i18n.t("guide.plugins.off"))
                tv.insert("", "end", iid=p["id"],
                          values=(p["name"], p["kind"], p["version"], state,
                                  p["description"]))

        def toggle(enable: bool) -> None:
            sel = tv.selection()
            if not sel:
                return
            pid = str(sel[0])
            if pid.startswith("builtin."):
                messagebox.showinfo("内置能力", "内置项随程序提供，不能停用。", parent=win)
                return
            if svc.plugin_set_enabled(pid, enable):
                refresh()
            else:
                messagebox.showerror("保存失败", "无法写入插件状态文件。", parent=win)

        bar = win.actions()
        ttk.Button(bar, text=i18n.t("guide.plugins.on"),
                   command=lambda: toggle(True)).pack(side="left")
        ttk.Button(bar, text=i18n.t("guide.plugins.off"),
                   command=lambda: toggle(False)).pack(side="left", padx=8)
        ttk.Button(bar, text=i18n.t("guide.plugins.open"), style="Ghost.TButton",
                   command=lambda: svc.open_path(svc.plugins_dir())).pack(side="right")
        ttk.Button(bar, text=i18n.t("guide.btn.close"), style="Ghost.TButton",
                   command=win.destroy).pack(side="right", padx=8)
        refresh()

    def _open_lansync(self) -> None:
        """局域网同步弹窗：默认关闭，用户主动开启才监听端口。"""
        win = Dialog(self.app, i18n.t("guide.sync.title"), 560, 430,
                     min_width=460, min_height=360)
        win.note(i18n.t("guide.sync.note"))
        status = tk.StringVar(value=i18n.t("guide.sync.status_off"))
        tk.Label(win, textvariable=status, bg=theme.BG, fg=theme.TEXT,
                 font=theme.font(11, bold=True), justify="left").pack(
                     fill="x", padx=16)

        pin_row = tk.Frame(win, bg=theme.BG)
        pin_row.pack(fill="x", padx=16, pady=8)
        tk.Label(pin_row, text=i18n.t("guide.sync.pin"), bg=theme.BG,
                 fg=theme.TEXT).pack(side="left")
        pin_var = tk.StringVar()
        tk.Entry(pin_row, textvariable=pin_var, show="*", width=18).pack(
            side="left", padx=6)

        peer_row = tk.Frame(win, bg=theme.BG)
        peer_row.pack(fill="x", padx=16, pady=(0, 8))
        tk.Label(peer_row, text=i18n.t("guide.sync.peer"), bg=theme.BG,
                 fg=theme.TEXT).pack(side="left")
        peer_var = tk.StringVar(value="http://")
        tk.Entry(peer_row, textvariable=peer_var, width=34).pack(
            side="left", padx=6, fill="x", expand=True)

        out = tk.StringVar(value="")
        tk.Label(win, textvariable=out, bg=theme.BG, fg=theme.MUTED,
                 font=theme.font(9), wraplength=520, justify="left").pack(
                     fill="x", padx=16, pady=6)

        def refresh() -> None:
            state = svc.lansync_state()
            if state["running"]:
                addresses = "  ".join(
                    f"http://{ip}:{state['port']}" for ip in state["addresses"])
                status.set(f"{i18n.t('guide.sync.status_on')}\n{addresses}"
                           + (f"  · {i18n.t('guide.sync.pin_tag')}"
                              if state["pin_protected"] else ""))
            else:
                status.set(i18n.t("guide.sync.status_off"))

        def peer_url() -> str:
            url = peer_var.get().strip().rstrip("/")
            return url if url.startswith("http://") else ""

        def do_start() -> None:
            info = svc.lansync_start(pin_var.get().strip())
            refresh()
            out.set(f"已开启，端口 {info['port']}；把上面的地址告诉另一台设备。")

        def do_stop() -> None:
            svc.lansync_stop()
            refresh()
            out.set("服务已停止，端口已释放。")

        def do_discover() -> None:
            out.set("正在发现同一局域网的设备…")
            win.update_idletasks()
            peers = svc.lansync_discover()
            if not peers:
                out.set("没发现对端；确认对方已开启服务，或直接填写地址。")
                return
            peer_var.set(peers[0]["url"])
            out.set("发现：" + "、".join(p["device"] for p in peers[:3]))

        def do_probe() -> None:
            url = peer_url()
            if not url:
                out.set("地址需以 http:// 开头。")
                return
            try:
                info = svc.lansync_probe(url, pin_var.get().strip())
                out.set(f"已连接：{info.get('device', '未知设备')}")
            except Exception as ex:                        # noqa: BLE001
                out.set(f"连不上：{ex}")

        def do_sync() -> None:
            url = peer_url()
            if not url:
                out.set("地址需以 http:// 开头。")
                return
            try:
                result = svc.lansync_sync(url, pin_var.get().strip())
                out.set(f"同步完成：远端更新 {result['changed']} 本，共 {result['count']} 本。"
                        if result.get("ok") else f"同步失败：{result.get('error')}")
            except Exception as ex:                        # noqa: BLE001
                out.set(f"同步失败：{ex}")

        ops = win.actions(pady=6)
        ttk.Button(ops, text=i18n.t("guide.sync.start"),
                   command=do_start).pack(side="left")
        ttk.Button(ops, text=i18n.t("guide.sync.stop"),
                   command=do_stop).pack(side="left", padx=8)
        ttk.Button(ops, text=i18n.t("guide.sync.sync"),
                   command=do_sync).pack(side="left")

        ops2 = win.actions(pady=(0, 14))
        ttk.Button(ops2, text=i18n.t("guide.sync.discover"), style="Ghost.TButton",
                   command=do_discover).pack(side="left")
        ttk.Button(ops2, text=i18n.t("guide.sync.probe"), style="Ghost.TButton",
                   command=do_probe).pack(side="left", padx=8)
        ttk.Button(ops2, text=i18n.t("guide.btn.close"), style="Ghost.TButton",
                   command=win.destroy).pack(side="right")
        refresh()

    def _open_scale(self) -> None:
        """界面缩放弹窗：默认 100%，可选跟随系统 DPI 或 90%~150%。

        tk 字体以点为单位，缩放值改动后需重启程序才对全部已建控件生效，
        因此这里明确提示，不做半途重排（避免字体/几何不一致）。
        """
        from desktop import theme as theme_mod

        win = Dialog(self.app, i18n.t("guide.scale.title"), 460, 240,
                     min_width=400, min_height=210, resizable=False)
        current = self.app.prefs.get("ui_scale", 1.0)
        default_label = i18n.t("guide.scale.default")
        auto_label = i18n.t("guide.scale.auto")
        labels = [default_label, auto_label, "90%", "110%", "125%", "150%"]
        values = [1.0, "auto", 0.9, 1.1, 1.25, 1.5]
        selected = auto_label if current == "auto" else \
            (f"{int(float(current) * 100)}%" if current != 1.0 else default_label)
        if selected not in labels:
            selected = default_label
        choice = tk.StringVar(value=selected)

        win.note(i18n.t("guide.scale.note"), pady=(14, 10))
        row = win.body(pady=(0, 8))
        ttk.Combobox(row, textvariable=choice, values=labels,
                     state="readonly", width=18).pack(side="left", padx=(0, 10))
        tip = tk.StringVar(value=i18n.t("guide.scale.current", value=self.app.ui_scale))
        tk.Label(row, textvariable=tip, bg=theme.BG, fg=theme.MUTED,
                 font=theme.font(9)).pack(side="left")

        def save() -> None:
            idx = labels.index(choice.get())
            self.app.save_pref("ui_scale", values[idx])
            effect = theme_mod.apply_scale(self.app, values[idx])
            tip.set(i18n.t("guide.scale.saved", effect=effect))
            self.app.after(400, win.destroy)

        bar = win.actions()
        ttk.Button(bar, text=i18n.t("guide.scale.save"), style="Primary.TButton",
                   command=save).pack(side="right")
        ttk.Button(bar, text=i18n.t("guide.scale.cancel"), style="Ghost.TButton",
                   command=win.destroy).pack(side="right", padx=8)


# ---------------------------------------------------------------------------
# 阅读器（原生排版）
# ---------------------------------------------------------------------------
