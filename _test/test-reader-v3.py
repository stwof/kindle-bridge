# -*- coding: utf-8 -*-
"""阅读器 v3 回归：短章合并、字体/行距设置、三种翻页模式与主题切换。

全部用内存合成的 EPUB 与临时偏好文件，不污染真实书架。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import services as svc  # noqa: E402
from desktop import theme            # noqa: E402
from desktop import ui as ui_mod     # noqa: E402
from desktop.epubdoc import EpubDocument  # noqa: E402
from desktop.ui import DesktopApp    # noqa: E402
from kindle import reader as reader_mod  # noqa: E402

PASS = 0
FAIL = 0


def chk(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [OK] {msg}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg}")


CONTAINER = """<?xml version="1.0"?><container version="1.0"
 xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="OEBPS/content.opf"
 media-type="application/oebps-package+xml"/></rootfiles></container>"""


def make_book(path: str, chapters: int, paragraph: str) -> None:
    items = "\n".join(
        f'<item id="c{i}" href="text/ch{i}.xhtml" media-type="application/xhtml+xml"/>'
        for i in range(chapters))
    refs = "\n".join(f'<itemref idref="c{i}"/>' for i in range(chapters))
    opf = ("""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:title>阅读器测试</dc:title><dc:creator>测试</dc:creator><dc:language>zh</dc:language>
</metadata><manifest>""" + items + "</manifest><spine>" + refs + "</spine></package>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml", CONTAINER)
        zf.writestr("OEBPS/content.opf", opf)
        for i in range(chapters):
            zf.writestr(f"OEBPS/text/ch{i}.xhtml",
                        f'<?xml version="1.0" encoding="utf-8"?>'
                        f'<html xmlns="http://www.w3.org/1999/xhtml"><body>'
                        f'<h1>第 {i + 1} 首 春晓</h1><p>{paragraph}</p>'
                        f'</body></html>')


def main():
    print("=" * 62)
    print("阅读器 v3（Koodo 式体验）")
    print("=" * 62)
    td = tempfile.mkdtemp(prefix="kb-reader-v3-")
    book = os.path.join(td, "many.epub")
    para = ("春眠不觉晓处处闻啼鸟夜来风雨声花落知多少" * 4)
    make_book(book, 12, para)
    doc = EpubDocument(book)
    chk(len(doc.chapters) < 12, "短章节被合并，避免一页一句")
    chk(any("第 1 首 春晓" == b["text"] for b in doc.chapters[0].blocks),
        "合并后保留原标题空格")
    chk(doc.toc[0]["chapter"] == 0, "目录项映射到合并后的章节")

    small = os.path.join(td, "small.epub")
    make_book(small, 2, para)
    small_doc = EpubDocument(small)
    chk(len(small_doc.chapters) == 2, "小册子保持原章节结构")

    # 偏好文件重定向，避免改到用户真实设置
    prefs_path = os.path.join(td, "prefs.json")
    old_prefs = ui_mod.PREFS_PATH
    old_meta, old_save = svc.book_meta, svc.save_progress
    old_stats = reader_mod.STATS_PATH
    ui_mod.PREFS_PATH = prefs_path
    reader_mod.STATS_PATH = os.path.join(td, "reading-stats.json")
    svc.book_meta = lambda _key: {"last": {}, "bookmarks": []}
    svc.save_progress = lambda *_args, **_kw: None
    errors: list[str] = []
    app = None
    try:
        app = DesktopApp()
        # 任务历史也别写进真实数据目录，测试之间互不干扰
        app.tasks.path = os.path.join(td, "tasks.json")
        app.update()
        app.report_callback_exception = lambda exc, val, tb: errors.append(str(val))
        reader = app.sections["reader"]
        reader._opened("test-key", doc)
        for _ in range(30):
            app.update()
            if reader.doc:
                break
        chk(bool(reader.doc), "文档载入阅读器")
        chk(len(reader.toc_tree.get_children()) > 0, "目录树已填充")
        chk("current" in reader.toc_tree.item(
            reader.toc_tree.get_children()[0], "tags"), "当前章高亮")

        reader.layout_var.set("page")
        reader._layout_changed()
        app.update()
        chk(bool(reader.pages), "单页模式生成分页")
        first = reader.reader_text.get("1.0", "end").strip()
        chk(len(first) > 20, "单页正文可见")
        before = reader.page
        reader.next()
        app.update()
        chk(reader.page > before or reader.chapter > 0, "单页翻页推进")
        reader.prev()
        app.update()

        reader.layout_var.set("dual")
        reader._layout_changed()
        app.update()
        chk(reader.reader_text2.winfo_manager() == "grid", "双页模式显示第二页")
        chk(len(reader.reader_text2.get("1.0", "end").strip()) > 0,
            "双页右页有正文（无空白页）")
        before = reader.page
        reader.next()
        app.update()
        chk(reader.page >= before + 2 or reader.chapter > 0, "双页一次翻两页")

        reader.open_settings()
        app.update()
        chk(reader._settings_win is not None, "阅读设置面板可打开")
        reader.family_var.set(theme.FONT_STACKS["serif"])
        reader.size_var.set(16)
        reader.line_var.set(2.0)
        reader.para_var.set(18)
        reader.margin_var.set(60)
        reader.preset_var.set("green")
        reader._commit_reading_prefs()
        app.update()
        chk(reader.font_size == 16 and reader.page_margin == 60,
            "字号与页边距写入设置")
        chk(getattr(reader, "preview_text", None) is not None
            and reader.preview_text.winfo_exists() == 1, "设置面板有实时预览")
        chk("春江" in reader.preview_text.get("1.0", "end"), "预览小样已填充")
        reader._show_shortcuts()
        app.update()
        chk(reader._shortcuts_win is not None
            and reader._shortcuts_win.winfo_exists() == 1, "快捷键说明弹窗可打开")
        reader._shortcuts_win.destroy()
        reader._shortcuts_win = None
        chk(reader.theme_name == "green", "主题色切换")
        chk(reader._active_family == theme.resolve_family("serif"),
            "字体族按选择生效")
        chk(reader.reader_text.cget("bg").lower() == theme.READER_THEMES["green"]["bg"].lower(),
            "正文背景跟随主题")
        with open(prefs_path, encoding="utf-8") as f:
            p = json.load(f)
        chk(p.get("reader_theme") == "green" and p.get("reader_font_size") == 16,
            "设置持久化到偏好文件")

        reader.bright_var.set(0.7)
        reader._commit_reading_prefs()
        app.update()
        chk(reader.reader_text.cget("bg").lower() !=
            theme.READER_THEMES["green"]["bg"].lower(), "亮度调节生效")

        reader.layout_var.set("scroll")
        reader._layout_changed()
        app.update()
        chk(reader.reader_text2.winfo_manager() != "grid", "回到滚动模式隐藏第二页")

        # ---- 多书籍界面验收引出的修复（回归守卫）----
        # 1) 只有一页的短章，双页右页续显下一章开头，不再半屏空白
        reader._opened("small-key", small_doc)
        reader.layout_var.set("dual")
        reader._layout_changed()
        app.update()
        chk(len(reader.pages) == 1, "短章只排成一页")
        right = reader.reader_text2.get("1.0", "end").strip()
        chk(len(right) > 0, "单页章节双页右页有续读预览")
        chk("第 2 首" in right or "春晓" in right, "右页预览取自下一章")

        # 2) 深色主题 chrome 一致：页头文字清晰、工具栏无黑条、ttk 专用样式生效
        reader.theme_var.set("dark")
        reader._theme_changed()
        app.update()
        chk(str(reader.header_title.cget("fg")).lower() == theme.TEXT.lower(),
            "深色主题页头标题保持深色文字")
        chk(str(reader.chapter_label.cget("bg")).lower() == theme.CARD.lower(),
            "深色主题工具栏不出现黑条")
        chk(str(reader.toc_tree.cget("style")) == "Reader.Treeview",
            "ttk Treeview 使用阅读器专用样式")
        chk(str(reader.center_card.cget("style")) == "Reader.Card.TFrame",
            "正文卡片使用阅读器专用样式")
        chk(str(reader.right_panel.cget("style")) == "Reader.TNotebook",
            "右侧面板使用阅读器专用标签样式")
        st = getattr(app, "kb_style", None)
        if st:
            fb = str(st.lookup("Reader.Treeview", "fieldbackground")).lower()
            chk(fb not in ("", "#ffffff", "white", "#f8fafc"),
                "深色主题表格空白区不残留白底")
        reader.theme_var.set("light")
        reader._theme_changed()
        app.update()

        # 书架三列总宽不超出左侧栏（进度列不能被裁）。
        # 测试用 DesktopApp() 默认页，阅读器未映射时 winfo_width() 恒为 1，
        # 先切到阅读器页并驱动事件循环，让三栏完成真实布局。
        app.show("reader")
        for _ in range(12):
            app.update()
        app.update_idletasks()
        widths = [reader.shelf_tree.column(c, "width")
                  for c in ("书名", "作者", "进度")]
        panel = reader.left_panel.winfo_width()
        chk(panel > 100 and sum(widths) <= panel,
            f"书架三列总宽不超出侧栏（{widths} sum={sum(widths)} panel={panel}）")

        # 4) 过滤后映射表与选中行一一对应（旧 bug：搜 A 却打开 B）
        reader.shelf = [
            {"key": "k1", "title": "甲书", "author": "甲", "last": {}},
            {"key": "k2", "title": "乙书", "author": "乙", "last": {}},
        ]
        reader.shelf_q.delete(0, "end")
        reader.shelf_q.insert(0, "乙")
        reader._filter_shelf()
        kids = reader.shelf_tree.get_children()
        chk(len(reader.shelf_rows) == 1 and reader.shelf_rows[0]["key"] == "k2",
            "过滤后映射表与显示行一致")
        captured: list[str] = []
        orig_open = reader.open_book
        reader.open_book = lambda k: captured.append(k)
        try:
            reader.shelf_tree.selection_set(kids[0])
            reader._open_selected(None)
        finally:
            reader.open_book = orig_open
        chk(bool(captured) and all(k == "k2" for k in captured),
            "过滤后选书打开对应书目")

        # 5) 书签 para 越界不抛异常
        old_bm = svc.add_bookmark
        svc.add_bookmark = lambda *_a, **_k: {}
        reader.para = 99999
        try:
            reader.add_bookmark()
            guard = True
        except Exception:
            guard = False
        finally:
            reader.para = 0
            svc.add_bookmark = old_bm
        chk(guard, "书签 para 越界不抛异常")

        # 6) 书架双模式（封面默认）/ 排序 / 需转换徽章
        # 断言块内不 app.update()：后台 load_shelf 回调会用真实书架覆盖注入数据
        old_shelf_fn = svc.shelf
        svc.shelf = lambda: []
        reader.shelf = [
            {"key": "b1", "title": "丁书", "author": "张三", "kind": "epub",
             "ext": ".epub", "last": {"percent": 60, "at": 100}, "mtime": 100},
            {"key": "b2", "title": "甲书", "author": "李四", "kind": "mobi",
             "ext": ".mobi", "last": {}, "mtime": 200},
            {"key": "b3", "title": "丙书", "author": "王五", "kind": "txt",
             "ext": ".txt", "last": {"percent": 80, "at": 300}, "mtime": 300},
        ]
        reader.shelf_q.delete(0, "end")
        reader._set_shelf_view("cover")
        reader.shelf_sort_var.set("最近")
        reader._filter_shelf()
        chk(reader.shelf_view == "cover", "书架切到封面视图")
        chk(len(reader._cover_cards) == 3, "封面网格按书数生成卡片")

        def _labels(w):
            out = []
            for c in w.winfo_children():
                if c.winfo_class() == "Label":
                    out.append(c)
                out.extend(_labels(c))
            return out

        badges = [c for card in reader.cover_inner.winfo_children()
                  for c in _labels(card) if str(c.cget("text")) == "需转换"]
        chk(len(badges) == 1, "MOBI 卡片带「需转换」徽章")
        reader.shelf_sort_var.set("书名")
        reader._filter_shelf()
        chk([b["key"] for b in reader.shelf_rows] == ["b1", "b3", "b2"],
            "按书名排序")
        reader.shelf_sort_var.set("进度")
        reader._filter_shelf()
        chk([b["key"] for b in reader.shelf_rows] == ["b3", "b1", "b2"],
            "按进度排序")
        reader.shelf_sort_var.set("最近")
        reader._filter_shelf()
        chk([b["key"] for b in reader.shelf_rows] == ["b3", "b2", "b1"],
            "按最近阅读排序")
        reader._set_shelf_view("list")
        reader._filter_shelf()
        vals = [reader.shelf_tree.item(i, "values")
                for i in reader.shelf_tree.get_children()]
        chk(any("MOBI" in str(v[0]) for v in vals), "列表模式标注需转换格式")
        chk(reader.shelf_view == "list", "书架可切回列表视图")
        reader._set_shelf_view("cover")
        reader.shelf = []
        svc.shelf = old_shelf_fn

        # 7) 沉浸模式 / 双页自适应 / 章节迷你地图 / 阅读统计
        reader._opened("stat-key", small_doc)
        app.update()
        chk(getattr(reader, "_session_start", 0) > 0, "打开书开始统计阅读时长")
        reader._session_pages = 0
        reader.next()
        chk(reader._session_pages >= 1, "翻页计入本次页数")
        chk(reader.mini_map.winfo_exists() == 1, "章节迷你地图已创建")
        chk(len(reader._mini_spans) == len(small_doc.chapters),
            "迷你地图按章生成刻度")
        reader.toggle_immersive()
        app.update()
        chk(reader._immersive, "可进入沉浸模式")
        chk(not reader.left_panel.winfo_ismapped(), "沉浸模式隐藏左侧书架")
        chk(not reader.right_panel.winfo_ismapped(), "沉浸模式隐藏右侧面板")
        chk(not app.sidebar.winfo_ismapped(), "沉浸模式隐藏全局侧栏")
        # F-05 验收：沉浸态底部进度条（迷你地图）仍可见，不能连同正文工具一起被收走
        chk(reader.mini_map.winfo_ismapped() == 1, "沉浸模式底部进度条仍可见")
        # F-05 验收：Esc 在沉浸态退出（on_key 只读 keysym/state，用轻量对象模拟事件）
        class _Ev:
            keysym = "Escape"
            state = 0
        chk(reader.on_key(_Ev()) == "break", "沉浸态 Esc 被消费")
        app.update()
        chk(not reader._immersive, "Esc 退出沉浸模式")
        chk(reader.left_panel.winfo_ismapped(), "退出沉浸恢复左侧书架")
        chk(app.sidebar.winfo_ismapped(), "退出沉浸恢复全局侧栏")
        # F-05 验收：F11 进入沉浸
        class _F11:
            keysym = "F11"
            state = 0
        chk(reader.on_key(_F11()) == "break", "F11 被消费")
        app.update()
        chk(reader._immersive, "F11 进入沉浸模式")
        reader.toggle_immersive()  # 复位，避免影响后续用例
        app.update()

        reader.layout_var.set("dual")
        reader._layout_changed()
        app.update()
        app.geometry("1280x760")
        app.update()
        reader._apply_columns()
        chk(reader._auto_hidden_right, "双页窄窗自动收起右栏")
        app.geometry("1440x860")
        app.update()
        reader._apply_columns()
        chk(not reader._auto_hidden_right, "双页宽窗恢复右栏")

        reader._session_start = time.time() - 65
        reader._session_pages = 3
        reader._flush_reading_stats()
        st = svc.reading_stats("stat-key")
        chk(float(st.get("seconds") or 0) >= 60, "阅读时长写入统计文件")
        chk(int(st.get("pages") or 0) >= 3, "翻页数写入统计文件")

        # 8) 统一空状态 / 全局快捷键 / Esc 关闭浮层 / 焦点态
        lib = app.sections["library"]
        lib.rows = []
        lib.filter_rows()
        app.update()
        chk(lib.empty_hint.winfo_manager() == "place",
            "书库无数据时显示统一空状态")
        lib.rows = [{"title": "测试书", "author": "作者", "ext": ".epub",
                     "drm": "", "size": 1024}]
        lib.filter_rows()
        app.update()
        chk(lib.empty_hint.winfo_manager() != "place", "书库有数据时隐藏空状态")

        chk(bool(app.bind_all("<Escape>")), "全局 Esc 已绑定")
        app.show("dashboard")
        app.update()
        app.event_generate("<Control-Key-2>")
        app.update()
        chk(app.current_key == "reader", "Ctrl+2 切到阅读器")

        if reader._settings_win is not None:
            reader._close_settings()
        reader.open_settings()
        app.update()
        chk(reader._settings_win is not None, "设置面板已打开")
        chk(reader.close_overlays() is True, "close_overlays 报告已处理")
        chk(reader._settings_win is None, "关闭浮层后设置面板消失")

        kb_style = getattr(app, "kb_style", None)
        if kb_style is not None:
            mapping = kb_style.map("TEntry")
            focused = any(k == "bordercolor" and any(str(x[0]) == "focus" for x in v)
                          for k, v in mapping.items())
            chk(focused, "ttk 控件注册 focus 描边")

        # 9) i18n：双语取词、导航/页头热切换、偏好持久化
        from desktop import i18n as i18n_mod
        i18n_mod.set_lang("zh")
        chk(i18n_mod.t("nav.reader") == "阅读器", "中文导航文案")
        app.toggle_language()
        app.update()
        chk(i18n_mod.lang() == "en", "语言切到英文")
        chk("Reader" in str(app.nav_buttons["reader"]["label"].cget("text")),
            "导航文案随语言刷新")
        chk("Reader" in str(reader.header_title.cget("text")), "页头标题随语言刷新")
        chk("Prev" in str(reader._tb_widgets["prev"].cget("text")),
            "阅读器工具栏随语言刷新")
        app.toggle_language()
        app.update()
        chk(i18n_mod.lang() == "zh", "语言切回中文")
        chk(i18n_mod.t("nav.reader") == "阅读器", "中文文案恢复")
        with open(prefs_path, encoding="utf-8") as f:
            prefs = json.load(f)
        chk(prefs.get("ui_lang") == "zh", "语言偏好写入偏好文件")

        # 10) 任务中心：后台任务可见、可取消、面板可开合
        import threading
        gate = threading.Event()
        task = app.submit_task("test", "任务中心测试", lambda t: gate.wait(3))
        for _ in range(80):
            if task.status == "running":
                break
            app.update()
            time.sleep(0.02)
        chk(task.active, "长任务进入运行态")
        expect = app.tasks.counts().get("running", 0)
        app._task_seq = -1          # 强制刷新一次徽标，不用等 700ms 轮询
        app._poll_tasks()
        app.update()
        badge = str(app.task_btn.cget("text"))
        chk(expect >= 1 and str(expect) in badge,
            f"顶栏徽标显示运行中数量（{badge} / 实际 {expect}）")
        app.open_task_center()
        app.update()
        panel = app._task_panel
        chk(panel is not None and bool(panel.winfo_exists()), "任务中心面板可打开")
        chk(app.tasks.cancel(task.id), "可在任务中心取消任务")
        chk(task.status == "cancelled", "取消后状态立即变为已取消")
        gate.set()
        panel.close()
        app.update()
        chk(app._task_panel is None, "面板关闭后引用清空")

        chk(not errors, f"Tk 回调无异常（{errors}）")
    finally:
        if app is not None:
            try:
                app.destroy()
            except Exception:
                pass
        ui_mod.PREFS_PATH = old_prefs
        svc.book_meta, svc.save_progress = old_meta, old_save
        reader_mod.STATS_PATH = old_stats

    print(f"结果：{PASS} 通过 / {FAIL} 失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
