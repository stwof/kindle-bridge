# -*- coding: utf-8 -*-
"""页面基类与页头文案。"""
from __future__ import annotations

import tkinter as tk

from desktop import i18n
from desktop import theme

SECTION_HINTS = {
    "dashboard": "本机数据、设备状态与常用入口，一屏掌握。",
    "reader": "离线阅读、目录跳转、全文检索与划词查询。",
    "library": "本机书目与 Kindle 设备里的书，统一整理。",
    "deliver": "把选好的书投送到已连接的 Kindle。",
    "convert": "简繁转换，生成 EPUB / AZW3。",
    "voice": "本地语音合成与整本有声书导出。",
    "freebooks": "检索合法公版书源并下载到收书架。",
    "notes": "Kindle 标注与生词汇总。",
    "export": "把标注和生词导出为常用格式。",
    "guide": "桌面版操作说明与常见问题。",
}


class Section:
    key = ""
    title = ""
    subtitle = ""

    def __init__(self, app: "DesktopApp") -> None:
        self.app = app
        self.frame = tk.Frame(app.content, bg=theme.BG)
        self.frame.grid(row=0, column=0, sticky="nsew")
        self._header(self.title, self.subtitle)
        self.build()

    def _header(self, title: str, subtitle: str) -> None:
        """统一页头：英文眉标 + 中文标题 + 一句话说明 + 右侧动作区。"""
        box = tk.Frame(self.frame, bg=theme.BG)
        self.header_box = box  # 页头是全局 chrome，不跟随阅读器夜间主题
        box.pack(fill="x", padx=28, pady=(22, 0))
        left = tk.Frame(box, bg=theme.BG)
        left.pack(side="left", fill="y")
        tk.Label(left, text=subtitle.upper(), bg=theme.BG, fg=theme.PRIMARY,
                 font=theme.font(8, True)).pack(anchor="w")
        self.header_title = tk.Label(left, text=self._tr_title(title), bg=theme.BG,
                                     fg=theme.TEXT, font=theme.font(21, True))
        self.header_title.pack(anchor="w", pady=(4, 0))
        self.header_hint_label = None
        hint = self._tr_hint()
        if hint:
            self.header_hint_label = tk.Label(left, text=hint, bg=theme.BG,
                                              fg=theme.MUTED, font=theme.font(9))
            self.header_hint_label.pack(anchor="w", pady=(5, 0))
        self.actions = tk.Frame(box, bg=theme.BG)
        self.actions.pack(side="right", pady=(18, 0))
        self.header_divider = theme.divider(self.frame)
        self.header_divider.pack(fill="x", padx=28, pady=(16, 0))

    def _tr_title(self, fallback: str) -> str:
        key = f"page.{self.key}.title"
        text = i18n.t(key)
        return fallback if text == key else text

    def _tr_hint(self) -> str:
        key = f"page.{self.key}.hint"
        text = i18n.t(key)
        return SECTION_HINTS.get(self.key, "") if text == key else text

    def retranslate(self) -> None:
        """语言切换后刷新页头（页面内按钮文案重启后生效）。"""
        try:
            self.header_title.configure(text=self._tr_title(self.title))
            if self.header_hint_label is not None:
                self.header_hint_label.configure(text=self._tr_hint())
        except Exception:  # noqa: BLE001 - 语言切换不应打断界面
            pass

    def build(self) -> None:
        raise NotImplementedError

    def run_async(self, fn, done=None, error=None) -> None:
        self.app.run_async(fn, done, error)

    def on_show(self) -> None:
        pass

    def on_hide(self) -> None:
        pass

    def on_shelf_changed(self) -> None:
        """书库变更（导入/删除/转换/下载）后的可选刷新钩子。

        默认空实现；需要即时同步的书架/阅读等页面覆写它。相比等 10s 的
        快照 TTL 过期，这条通知让当前可见页立刻看到新书，且不必切页才刷新。
        """
        pass

    def close_overlays(self) -> bool:
        """Esc 时由当前页面关闭浮动层；返回 True 表示已处理。"""
        return False
