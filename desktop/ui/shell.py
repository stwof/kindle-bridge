# -*- coding: utf-8 -*-
"""主窗口壳：侧栏导航、路由、通知与异步任务。"""
from __future__ import annotations

import queue
import sys
import threading
import time
import traceback
import tkinter as tk
from tkinter import ttk

try:
    import ttkbootstrap as ttkb
    from ttkbootstrap.toast import ToastNotification
except ImportError:
    ttkb = None
    ToastNotification = None

from desktop import i18n
from desktop import logs
from desktop import services as svc
from desktop import theme
from desktop.ui import _load_prefs, _save_prefs
from desktop.ui.pages import SECTION_CLASSES

NAV = [
    ("dashboard", "总览", "OVERVIEW"),
    ("reader", "阅读器", "READER"),
    ("library", "书库", "LIBRARY"),
    ("deliver", "投递到设备", "DELIVER"),
    ("convert", "简繁转换", "CONVERT"),
    ("voice", "朗读与有声书", "VOICE"),
    ("freebooks", "公版书库", "DISCOVER"),
    ("notes", "笔记与生词", "NOTES"),
    ("export", "导出", "EXPORT"),
    ("guide", "使用说明", "GUIDE"),
]

# 侧栏分组：降低 10 个入口的视觉噪音（group 用 i18n key，渲染时取当前语言）
NAV_GROUPS = [
    ("navgroup.workspace", ["dashboard", "reader", "library"]),
    ("navgroup.output", ["deliver", "convert", "voice", "export"]),
    ("navgroup.discover", ["freebooks", "notes", "guide"]),
]


class DesktopApp(ttkb.Window if ttkb else tk.Tk):
    def __init__(self, selftest: bool = False, section: str = "", book: str = "") -> None:
        if ttkb:
            # ttkbootstrap 接管窗口尺寸缩放与主题；原生 tk 仅作缺依赖时的降级路径
            super().__init__(title="Kindle Bridge · 桌面版", themename="litera",
                             size=(1360, 860), minsize=(960, 620), hdpi=True)
        else:  # pragma: no cover
            super().__init__()
            self.title("Kindle Bridge · 桌面版")
            self.geometry("1360x860")
            self.minsize(960, 620)
        self.configure(bg=theme.BG)
        theme.setup(self)

        # 日志与全局异常兜底：越早装越好，界面构建期的异常也能落盘
        logs.setup()
        logs.install_hooks()
        self._selftest_errors: list[str] = []
        self.report_callback_exception = self._callback_error

        self.prefs = _load_prefs()
        i18n.set_lang(self.prefs.get("ui_lang", "zh"))
        self.sections: dict[str, Section] = {}
        self.current_key = ""
        self._toast_job = ""
        self._toast = None
        self._sidebar_visible = True

        self._build_shell()
        for key, *_ in NAV:
            cls = SECTION_CLASSES[key]
            self.sections[key] = cls(self)
            self.sections[key].frame.grid_remove()
        self.show(section if section in self.sections else "dashboard")
        if book and section == "reader":
            self.after(250, lambda: self.sections["reader"].open_book(book))
        svc.ensure_dirs()
        # 后台预热离线词库（CC-CEDICT 首次解析约需 1 秒），避免第一次划词卡顿
        self.after(500, lambda: self.run_async(svc.dict_warmup))

        self.protocol("WM_DELETE_WINDOW", self.destroy)
        if selftest:
            # 把每个模块的 on_show 都跑一遍，异步回调里的异常也会被 record 下来
            for sec in self.sections.values():
                try:
                    sec.on_show()
                except Exception as ex:  # noqa: BLE001
                    self._selftest_errors.append(f"{sec.key}: {ex}")
            self.after(1800, self.destroy)

    def _callback_error(self, exc, value, tb) -> None:
        """Tk 回调异常：写日志、记入自测错误表，再打印到 stderr。"""
        logs.log_exception("Tk 回调异常", value)
        self._selftest_errors.append(str(value))
        traceback.print_exception(exc, value, tb)

    # ------------------------------------------------------------------
    def _build_shell(self) -> None:
        """侧栏分组导航 + 顶栏面包屑 + 统一内容区。"""
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = tk.Frame(self, bg=theme.SIDEBAR, width=226)
        self.sidebar.grid(row=0, column=0, sticky="nsw")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_rowconfigure(2, weight=1)

        brand = tk.Frame(self.sidebar, bg=theme.SIDEBAR)
        brand.grid(row=0, column=0, sticky="ew", padx=18, pady=(22, 16))
        logo = tk.Frame(brand, bg=theme.PRIMARY, width=30, height=30)
        logo.pack(side="left")
        logo.pack_propagate(False)
        tk.Label(logo, text="KB", bg=theme.PRIMARY, fg=theme.WHITE,
                 font=theme.font(10, True)).pack(expand=True)
        labels = tk.Frame(brand, bg=theme.SIDEBAR)
        labels.pack(side="left", padx=(10, 0))
        tk.Label(labels, text="KINDLE BRIDGE", bg=theme.SIDEBAR, fg=theme.WHITE,
                 font=theme.font(12, True)).pack(anchor="w")
        tk.Label(labels, text="DESKTOP · LOCAL ONLY", bg=theme.SIDEBAR, fg="#64748B",
                 font=theme.font(7, True)).pack(anchor="w", pady=(2, 0))

        self.nav_buttons: dict[str, dict] = {}
        nav_box = tk.Frame(self.sidebar, bg=theme.SIDEBAR)
        nav_box.grid(row=1, column=0, sticky="ew", padx=10)
        nav_meta = {k: (label, en) for k, label, en in NAV}
        self._group_labels: list[tuple[tk.Widget, str]] = []
        row = 0
        for group_key, keys in NAV_GROUPS:
            gl = tk.Label(nav_box, text=i18n.t(group_key), bg=theme.SIDEBAR,
                          fg="#475569", font=theme.font(8, True))
            gl.grid(row=row, column=0, sticky="w", padx=14, pady=(12, 4))
            self._group_labels.append((gl, group_key))
            row += 1
            for key in keys:
                cn, en = nav_meta[key]
                cn = i18n.t(f"nav.{key}")
                item = tk.Frame(nav_box, bg=theme.SIDEBAR, cursor="hand2")
                item.grid(row=row, column=0, sticky="ew", pady=1)
                marker = tk.Frame(item, bg=theme.SIDEBAR, width=3)
                marker.pack(side="left", fill="y")
                txt = tk.Label(item, text=f"  {cn}\n  {en}", font=theme.font(10),
                               bg=theme.SIDEBAR, fg="#94A3B8", anchor="w",
                               justify="left", padx=9, pady=6)
                txt.pack(side="left", fill="x", expand=True)

                def activate(_event, k=key):
                    self.show(k)

                def enter(_event, it=item, lb=txt):
                    if self.current_key != key:
                        it.configure(bg=theme.SIDEBAR_HOVER)
                        lb.configure(bg=theme.SIDEBAR_HOVER, fg=theme.WHITE)

                def leave(_event, it=item, lb=txt):
                    if self.current_key != key:
                        it.configure(bg=theme.SIDEBAR)
                        lb.configure(bg=theme.SIDEBAR, fg="#94A3B8")

                for widget in (item, txt):
                    widget.bind("<Button-1>", activate)
                    widget.bind("<Enter>", enter)
                    widget.bind("<Leave>", leave)
                self.nav_buttons[key] = {"frame": item, "label": txt,
                                         "marker": marker, "en": en}
                row += 1

        foot = tk.Frame(self.sidebar, bg=theme.SIDEBAR)
        foot.grid(row=3, column=0, sticky="ew", padx=18, pady=18)
        theme.divider(foot, theme.SIDEBAR_LINE).pack(fill="x", pady=(0, 10))
        self.side_status = tk.Label(foot, text="●  本地运行 · 数据不出机", bg=theme.SIDEBAR,
                                    fg="#64748B", font=theme.font(9), anchor="w")
        self.side_status.pack(fill="x")

        self.main = tk.Frame(self, bg=theme.BG)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_columnconfigure(0, weight=1)
        self.main.grid_rowconfigure(1, weight=1)

        top = tk.Frame(self.main, bg=theme.BG, height=44)
        self.top_bar = top
        top.grid(row=0, column=0, sticky="ew", padx=22, pady=(18, 0))
        toggle = tk.Button(top, text="☰", font=theme.font(13), bg=theme.BG,
                           fg=theme.MUTED, bd=0, relief="flat", cursor="hand2",
                           activebackground=theme.BORDER, command=self.toggle_sidebar)
        toggle.pack(side="left", padx=(0, 14))
        self.crumb = tk.Label(top, text=f"{i18n.t('top.crumb')}  /  {i18n.t('nav.dashboard')}",
                              bg=theme.BG, fg=theme.MUTED, font=theme.font(10))
        self.crumb.pack(side="left")
        self.top_chip = ttk.Label(top, text=i18n.t("top.offline"), style="Ok.TLabel")
        self.top_chip.pack(side="right")
        self.lang_btn = ttk.Button(top, text=i18n.t("lang.switch"),
                                   style="Ghost.TButton", command=self.toggle_language)
        self.lang_btn.pack(side="right", padx=(0, 8))

        self.content = tk.Frame(self.main, bg=theme.BG)
        self.content.grid(row=1, column=0, sticky="nsew", padx=12, pady=(10, 10))
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        # 窗口尺寸变化交给当前模块自行适配（阅读器三栏需要收起侧栏）
        self.bind("<Configure>", self._on_app_resize)
        # 全局快捷键：Ctrl+1..9/0 切换页面；Esc 交给当前页面关闭浮层
        for i, (key, *_rest) in enumerate(NAV):
            if i >= 10:
                break
            num = "0" if i == 9 else str(i + 1)
            self.bind_all(f"<Control-Key-{num}>",
                          lambda _e, k=key: self.show(k))
        self.bind_all("<Escape>", self._on_escape)

    def _on_escape(self, _event=None):
        """Esc 优先关闭当前页面的浮动层（设置 / 快捷键 / 词典 / 专注模式）。"""
        sec = self.sections.get(self.current_key)
        if sec is not None and hasattr(sec, "close_overlays"):
            try:
                if sec.close_overlays():
                    return "break"
            except Exception as exc:  # noqa: BLE001
                logs.log_exception("关闭浮层失败", exc, "ui")
        return None

    def toggle_sidebar(self) -> None:
        self._sidebar_visible = not self._sidebar_visible
        if self._sidebar_visible:
            self.sidebar.grid()
            self.sidebar.grid_configure(width=226)
        else:
            self.sidebar.grid_remove()

    def toggle_language(self) -> None:
        """中 / 英切换：导航与页头立即刷新，页面内按钮文案重启后生效。"""
        code = i18n.next_lang()
        i18n.set_lang(code)
        self.save_pref("ui_lang", code)
        self.retranslate_shell()
        self.notify("Language switched to English (page widgets after restart)"
                    if code == "en" else "已切换为中文（部分页面文案重启后生效）")

    def retranslate_shell(self) -> None:
        try:
            for gl, key in getattr(self, "_group_labels", []):
                gl.configure(text=i18n.t(key))
            for key, item in self.nav_buttons.items():
                item["label"].configure(
                    text=f"  {i18n.t(f'nav.{key}')}\n  {item['en']}")
            sec = self.sections.get(self.current_key)
            if sec is not None:
                self.crumb.configure(
                    text=f"{i18n.t('top.crumb')}  /  {sec._tr_title(sec.title)}")
            self.top_chip.configure(text=i18n.t("top.offline"))
            self.lang_btn.configure(text=i18n.t("lang.switch"))
            for section in self.sections.values():
                section.retranslate()
        except Exception as exc:  # noqa: BLE001 - 切换语言不打断界面
            logs.log_exception("切换语言失败", exc, "ui")

    def _on_app_resize(self, _event=None) -> None:
        if _event is not None and _event.widget is not self:
            return
        sec = self.sections.get(self.current_key)
        if sec and hasattr(sec, "on_resize"):
            try:
                sec.on_resize(self.winfo_width(), self.winfo_height())
            except Exception:  # noqa: BLE001 - 缩放不能让界面崩掉
                pass

    def show(self, key: str) -> None:
        if key not in self.sections:
            return
        if self.current_key:
            self.sections[self.current_key].frame.grid_remove()
            self.sections[self.current_key].on_hide()
        self.current_key = key
        sec = self.sections[key]
        sec.frame.grid()
        sec.on_show()
        self.crumb.configure(text=f"{i18n.t('top.crumb')}  /  {sec._tr_title(sec.title)}")
        for k, item in self.nav_buttons.items():
            active = k == key
            bg = theme.SIDEBAR_ACTIVE if active else theme.SIDEBAR
            item["frame"].configure(bg=bg)
            item["label"].configure(bg=bg, fg=theme.WHITE if active else "#94A3B8")
            item["marker"].configure(bg=theme.ACCENT if active else theme.SIDEBAR)

    def notify(self, message: str, error: bool = False) -> None:
        """非阻塞反馈：优先用 ttkbootstrap 通知，缺依赖时退回底部提示条。"""
        message = str(message)
        try:
            if ToastNotification is not None:
                if self._toast is not None:
                    try:
                        self._toast.hide_toast()
                    except Exception:  # noqa: BLE001
                        pass
                self._toast = ToastNotification(
                    title="Kindle Bridge", message=message[:300],
                    bootstyle="danger" if error else "primary", duration=2800)
                self._toast.show_toast()
                return
        except Exception:  # noqa: BLE001 - 弹窗失败不应影响业务
            pass
        if not hasattr(self, "_fallback_toast"):
            self._fallback_toast = tk.Label(self, text="", bg="#0F172A",
                                            fg=theme.WHITE, font=theme.font(10),
                                            padx=16, pady=9)
        self._fallback_toast.configure(text=message,
                                       bg=theme.DANGER if error else "#0F172A")
        self._fallback_toast.place(relx=0.98, rely=0.96, anchor="se")
        if self._toast_job:
            self.after_cancel(self._toast_job)
        self._toast_job = self.after(2800, lambda: self._fallback_toast.place_forget())

    def run_async(self, fn, done=None, error=None) -> None:
        q: queue.Queue = queue.Queue()

        def worker():
            try:
                q.put(("ok", fn()))
            except Exception as ex:  # noqa: BLE001
                # 即使调用方没传 error 回调，异常也要留痕，便于用户回传日志
                logs.log_exception(
                    f"异步任务失败：{getattr(fn, '__name__', fn)}", ex, "task")
                q.put(("err", ex))

        threading.Thread(target=worker, daemon=True).start()

        def poll():
            try:
                kind, value = q.get_nowait()
            except queue.Empty:
                self.after(60, poll)
                return
            if kind == "ok":
                if done:
                    done(value)
            else:
                if error:
                    error(value)
                else:
                    self.notify(f"操作失败：{value}", True)

        self.after(60, poll)

    def save_pref(self, key: str, value) -> None:
        self.prefs[key] = value
        _save_prefs(self.prefs)


# ---------------------------------------------------------------------------
# 总览
# ---------------------------------------------------------------------------


def main(selftest: bool = False, section: str = "", book: str = "") -> int:
    # 窗口都起不来时也要有日志可查，所以在这里再兜一层（setup 幂等）
    logs.setup()
    logs.install_hooks()
    app = DesktopApp(selftest=selftest, section=section, book=book)
    app.mainloop()
    if selftest and app._selftest_errors:
        for err in app._selftest_errors:
            print(f"[SELFTEST FAIL] {err}", file=sys.stderr)
        return 1
    return 0
