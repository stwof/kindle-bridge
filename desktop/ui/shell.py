# -*- coding: utf-8 -*-
"""主窗口壳：侧栏导航、路由、通知与异步任务。"""
from __future__ import annotations

import sys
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
from desktop import store as store_mod
from desktop import theme
from desktop.tasks import TaskCenter
from desktop.ui import _load_prefs, _save_prefs
from desktop.ui.pages import SECTION_CLASSES
from desktop.ui.taskpanel import TaskPanel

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

        # P3-13：先建目录、再装插件 —— 阅读器构造时会读 THEME_PRESETS 生成主题按钮，
        # 必须在此之前注入，否则插件主题要到下次启动才出现。失败已隔离，不影响启动。
        svc.ensure_dirs()
        from desktop import plugins as plugins_mod
        self.plugin_report = plugins_mod.bootstrap()

        self.prefs = _load_prefs()
        # 界面缩放：默认 1.0（视觉基线），用户可在设置里选 auto 或 0.9~1.5。
        # 必须在控件构建前应用：tk scaling 管点字号，theme.px() 管像素几何。
        self.ui_scale = theme.apply_scale(self, self.prefs.get("ui_scale", 1.0))
        self._fit_initial_window()
        self.minsize(theme.px(960), theme.px(620))
        i18n.set_lang(self.prefs.get("ui_lang", "zh"))
        self.sections: dict[str, Section] = {}
        self.current_key = ""
        self._toast_job = ""
        self._toast = None
        self._shelf_refresh_job = False
        self._sidebar_visible = True
        self._layout_mode = "normal"
        # 后台任务中心：所有 run_async / 长任务都从这里走，可看进度与取消
        self.tasks = TaskCenter()
        self._task_seq = -1
        self._task_panel = None

        self._build_shell()
        for key, *_ in NAV:
            cls = SECTION_CLASSES[key]
            self.sections[key] = cls(self)
            self.sections[key].frame.grid_remove()
        self.show(section if section in self.sections else "dashboard")
        # 书库变更订阅：导入/删除/转换/下载会 invalidate shelf，失效广播到这里。
        # 回调可能在 worker 线程触发，必须用 after() 调度回主线程再碰 Tk。
        store_mod.store().subscribe(store_mod.ShelfStore.KEY,
                                    self._on_shelf_invalidated)
        if book and section == "reader":
            self.after(250, lambda: self.sections["reader"].open_book(book))
        # 后台预热离线词库（CC-CEDICT 首次解析约需 1 秒），避免第一次划词卡顿
        self.after(500, lambda: self.run_async(svc.dict_warmup))
        # 任务中心状态轮询：主线程读 seq，worker 只改数字，天然不碰 Tk
        self.after(400, self._poll_tasks)
        # 配置了更新源才静默检查一次，避免启动时打扰
        if str(self.prefs.get("update_manifest_url") or "").strip():
            self.after(4000, lambda: self.check_updates(silent=True))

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

        self.sidebar = tk.Frame(self, bg=theme.SIDEBAR, width=theme.px(226))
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
        self.brand_sub = tk.Label(labels, text="DESKTOP · LOCAL ONLY",
                                  bg=theme.SIDEBAR, fg="#64748B",
                                  font=theme.font(7, True))
        self.brand_sub.pack(anchor="w", pady=(2, 0))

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
        self.task_btn = ttk.Button(top, text=i18n.t("task.btn"),
                                   style="Ghost.TButton", command=self.open_task_center)
        self.task_btn.pack(side="right", padx=(0, 8))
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
        """Esc 优先关闭浮层：任务中心 → 当前页面的设置 / 快捷键 / 词典 / 专注。"""
        panel = getattr(self, "_task_panel", None)
        if panel is not None and panel.winfo_exists():
            panel.close()
            return "break"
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
            self._refresh_nav_texts()
            sec = self.sections.get(self.current_key)
            if sec is not None:
                self.crumb.configure(
                    text=f"{i18n.t('top.crumb')}  /  {sec._tr_title(sec.title)}")
            self.top_chip.configure(text=i18n.t("top.offline"))
            self.lang_btn.configure(text=i18n.t("lang.switch"))
            # 任务徽标文案随语言刷新，运行中的数量保持不变
            running = self.tasks.counts().get("running", 0)
            self.task_btn.configure(
                text=i18n.t("task.btn") + (f" · {running}" if running else ""))
            for section in self.sections.values():
                section.retranslate()
        except Exception as exc:  # noqa: BLE001 - 切换语言不打断界面
            logs.log_exception("切换语言失败", exc, "ui")

    def _on_app_resize(self, _event=None) -> None:
        if _event is not None and _event.widget is not self:
            return
        self._apply_responsive_layout()
        sec = self.sections.get(self.current_key)
        if sec and hasattr(sec, "on_resize"):
            try:
                sec.on_resize(self.winfo_width(), self.winfo_height())
            except Exception:  # noqa: BLE001 - 缩放不能让界面崩掉
                pass

    # ------------------------------------------------------------------
    # 缩放与响应式：字体靠 tk scaling，几何靠 px()/逻辑宽度断点
    # ------------------------------------------------------------------
    def _screen_workarea(self, margin_x: int = 32, margin_y: int = 80) -> tuple[int, int]:
        try:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        except tk.TclError:  # pragma: no cover - 无显示环境
            sw, sh = 1920, 1080
        return max(640, sw - margin_x), max(520, sh - margin_y)

    def _fit_initial_window(self) -> None:
        """按缩放调整初始尺寸，但不超出当前屏幕（4K 缩放到 150% 时尤其重要）。"""
        cap_w, cap_h = self._screen_workarea()
        width = max(min(theme.px(1360), cap_w), min(theme.px(960), cap_w))
        height = max(min(theme.px(860), cap_h), min(theme.px(620), cap_h))
        try:
            self.geometry(f"{width}x{height}")
        except tk.TclError:  # pragma: no cover
            pass

    def _logical_width(self) -> int:
        """把物理像素换算成 100% 下的逻辑宽度，缩放下断点才不会提前触发。"""
        scale = max(0.1, float(getattr(self, "ui_scale", 1.0) or 1.0))
        return max(1, int(self.winfo_width() / scale))

    def _apply_responsive_layout(self, force: bool = False) -> None:
        """窄屏收窄侧栏并改用单行导航；阅读器的三栏隐藏由它自己的 on_resize 负责。"""
        logical = self._logical_width()
        mode = "narrow" if logical < 920 else ("compact" if logical < 1120 else "normal")
        if not force and mode == getattr(self, "_layout_mode", ""):
            return
        self._layout_mode = mode
        width = 152 if mode == "narrow" else (176 if mode == "compact" else 226)
        self.sidebar.configure(width=theme.px(width))
        self._refresh_nav_texts()
        try:
            self.brand_sub.configure(text="" if mode == "narrow"
                                     else "DESKTOP · LOCAL ONLY")
        except tk.TclError:  # pragma: no cover
            pass
        self.update_idletasks()

    def _refresh_nav_texts(self) -> None:
        mode = getattr(self, "_layout_mode", "normal")
        zh = i18n.lang() == "zh"
        for key, item in self.nav_buttons.items():
            cn = i18n.t(f"nav.{key}")
            en = item.get("en", "")
            if mode == "narrow":
                text = f"  {cn if zh else en}"
            else:
                text = f"  {cn}\n  {en}"
            item["label"].configure(text=text)

    def apply_ui_scale(self, value, *, save: bool = True) -> float:
        """即时应用缩放：字体、像素 token、窗口尺寸、侧栏与当前页面同步更新。"""
        old = float(getattr(self, "ui_scale", 1.0) or 1.0)
        new = theme.apply_scale(self, value)
        self.ui_scale = new
        if save:
            self.save_pref("ui_scale", value)
        self.minsize(theme.px(960), theme.px(620))
        # 用户可能已手动调过窗口大小：按比例跟随，再夹到屏幕内。
        try:
            cur_w, cur_h = self.winfo_width(), self.winfo_height()
            if cur_w < 200 or cur_h < 120:
                self._fit_initial_window()
            else:
                cap_w, cap_h = self._screen_workarea()
                ratio = new / old if old > 0 else 1.0
                width = min(max(theme.px(960), int(cur_w * ratio)), cap_w)
                height = min(max(theme.px(620), int(cur_h * ratio)), cap_h)
                self.geometry(f"{width}x{height}")
        except tk.TclError:  # pragma: no cover
            pass
        # token 已按新比例重算；当前控件里写死的宽度需要显式刷新一次。
        self._apply_responsive_layout(force=True)
        sec = self.sections.get(self.current_key)
        if sec is not None and hasattr(sec, "on_scale_changed"):
            try:
                sec.on_scale_changed(old, new)
            except Exception as exc:  # noqa: BLE001 - 缩放失败不应中断业务
                logs.log_exception("页面缩放适配失败", exc, "ui")
        self.update_idletasks()
        return new

    def _on_shelf_invalidated(self, key: str, value) -> None:
        """书架快照失效：把刷新调度回主线程，只刷当前可见页。

        多个 invalidate 连续触发（批量下载）时合并成一次，避免重复扫描。

        Store.set() 也会广播（value 是刚写入的数据），但书架首次加载走的就是
        set —— 那不是「书库变了」，必须忽略，否则它占住 120ms 去抖窗口会把
        紧随其后的真实失效（导入/删除）吃掉，导致新书迟迟不显示。
        """
        if value is not None:
            return
        if self._shelf_refresh_job:
            return
        self._shelf_refresh_job = True

        def refresh() -> None:
            self._shelf_refresh_job = False
            sec = self.sections.get(self.current_key)
            if sec is None:
                return
            try:
                sec.on_shelf_changed()
            except Exception as ex:  # noqa: BLE001 - 刷新失败不该中断主流程
                logs.log_exception("书库刷新失败", ex)

        self.after(120, refresh)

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
            self._fallback_toast = tk.Label(self, text="", bg=theme.SIDEBAR,
                                            fg=theme.WHITE, font=theme.font(10),
                                            padx=16, pady=9)
        self._fallback_toast.configure(text=message,
                                       bg=theme.DANGER if error else theme.SIDEBAR)
        self._fallback_toast.place(relx=0.98, rely=0.96, anchor="se")
        if self._toast_job:
            self.after_cancel(self._toast_job)
        self._toast_job = self.after(2800, lambda: self._fallback_toast.place_forget())

    def run_async(self, fn, done=None, error=None) -> None:
        """短任务走这里：进任务中心队列（不写历史），完成后回调主线程。

        与旧实现的区别：线程由固定大小的守护池管理，不再每次 ``Thread``；
        任务中心能看到排队/运行数，异常仍然强制落盘。
        """
        title = getattr(fn, "__name__", "") or "后台操作"
        task = self.tasks.submit("ui", title, fn, history=False)

        def poll():
            if task.active:
                self.after(60, poll)
                return
            if task.status == "done":
                if done:
                    done(task.result)
                return
            err = task.error or task.status
            if error:
                error(err)
            else:
                self.notify(f"操作失败：{err}", True)

        self.after(60, poll)

    # ------------------------------------------------------------------ 任务中心
    def submit_task(self, kind: str, title: str, fn, *, done=None, error=None,
                    cancel=None, dedupe: str = ""):
        """长任务入口：进队列、写历史、可取消。``fn`` 可接受 task 参数报进度。"""
        return self.tasks.submit(kind, title, fn, on_done=done, on_error=error,
                                 cancel=cancel, history=True, dedupe=dedupe)

    def _poll_tasks(self) -> None:
        """统一驱动任务中心徽标与浮层刷新（主线程 700ms 一次）。"""
        try:
            center = self.tasks
            if center.seq != self._task_seq:
                self._task_seq = center.seq
                counts = center.counts()
                running = counts["running"]
                text = i18n.t("task.btn")
                if running:
                    text = f"{text} · {running}"
                self.task_btn.configure(text=text)
                panel = self._task_panel
                if panel is not None and panel.winfo_exists():
                    panel.refresh()
        except Exception as ex:  # noqa: BLE001 - 轮询不能打断界面
            logs.log_exception("任务中心轮询失败", ex, "ui")
        try:
            self.after(700, self._poll_tasks)
        except tk.TclError:
            pass  # 窗口已销毁

    def open_task_center(self) -> None:
        panel = self._task_panel
        if panel is not None and panel.winfo_exists():
            panel.lift()
            panel.refresh()
            return
        self._task_panel = TaskPanel(self)

    # ------------------------------------------------------------------ 更新
    def check_updates(self, silent: bool = True) -> None:
        """查更新：只在 prefs 配了 update_manifest_url 时才联网（默认不连）。"""
        from desktop import updater

        source = str(self.prefs.get("update_manifest_url") or "").strip()
        if not source:
            if not silent:
                self.notify("未配置更新源：在 desktop-prefs.json 设置 update_manifest_url", True)
            return

        def show(res: dict) -> None:
            if not res.get("ok"):
                if not silent:
                    self.notify(f"检查更新失败：{res.get('reason') or '未知错误'}", True)
                return
            if res.get("available"):
                ver = (res.get("manifest") or {}).get("version", "")
                self.notify(f"发现新版本 {ver}（当前 {res.get('current')}）")
            elif not silent:
                self.notify(f"已是最新版本 {res.get('current')}")

        self.run_async(lambda: updater.check(source), show,
                       lambda e: self.notify(f"检查更新失败：{e}", True) if not silent else None)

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
