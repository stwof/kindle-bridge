# -*- coding: utf-8 -*-
"""多类型/多篇幅书籍的界面验收脚手架（可复跑）。

用法：
    python _test/acceptance-books.py            # 采集指标 + 截图，输出结构化报告
    python _test/acceptance-books.py --no-shot  # 只跑指标，不出图

它做三件事：
  1) 逐本把真实 EPUB 注入桌面阅读器（不同篇幅 / 中英文 / 诗词 / 超长段落 /
     超多目录 / 极小样本 / 损坏样本），采集三模式下的几何、正文、溢出与目录指标；
  2) 走一遍真实「书架选书 → 打开 → 切换」链路，验证选书与切换的正确性；
  3) 把关键界面截图落到 _test/acceptance/ 供人工核验。

只读真实书籍，进度/偏好/书签全部重定向到临时目录，不污染用户数据。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import tempfile
import time
import tkinter.font as tkfont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import services as svc          # noqa: E402
from desktop import theme                     # noqa: E402
from desktop import ui as ui_mod              # noqa: E402
from desktop.epubdoc import EpubDocument      # noqa: E402
from desktop.ui import DesktopApp             # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SHOT_DIR = os.path.join(HERE, "acceptance")

# 覆盖：中文长篇(超长块) / 中文长篇(正常分段) / 古籍短章 / 诗词(超多目录)
#      / 诗词(中量目录) / 英文小说 / 英文诗集(超多章) / 社科 / 极小样本 / 损坏样本
SAMPLES = [
    ("中文长篇·超长段落", "inbox/紅樓夢 - Xueqin Cao.epub"),
    ("中文长篇·常规分段", "inbox/警世通言 - Menglong Feng.epub"),
    ("古籍·20短章", "inbox/孔子及其弟子 - 论语.epub"),
    ("诗词·1175目录", "inbox/杜甫 - 杜甫诗集.epub"),
    ("诗词·320目录", "inbox/蘅塘退士 - 唐诗三百首.epub"),
    ("英文小说·17章", "tools/cache/reader/books/1687e59fa5471942-The Adventures of Sherlock Holmes - Arth.epub"),
    ("英文诗集·379章", "tools/cache/reader/books/29e57fb741483644-Poetry - George MacDonald.epub"),
    ("中文社科·2大章", "tools/cache/reader/books/2c28800f558e1c6b-Kindle电子书-《乌合之众》.epub"),
    ("极小样本·1章", "tools/cache/reader/books/9fd7247c320aeefe-gaokong.epub"),
    ("损坏样本·空container", "_test/mobi-samples/08-real-epub.epub"),
]


def pump(app, n: int = 25, delay: float = 0.012):
    for _ in range(n):
        app.update()
        time.sleep(delay)
        app.update()


def geometry(reader, mode: str) -> dict:
    """采集某个翻页模式下正文的几何与内容指标。"""
    t = reader.reader_text
    f = tkfont.Font(family=reader._active_family, size=reader.font_size)
    lh = max(1, f.metrics()["linespace"])
    disp = int(t.index("end-1c").split(".")[0])
    vis = max(1, (t.winfo_height() - 56) // lh)
    right = 0
    if mode == "dual":
        right = len(reader.reader_text2.get("1.0", "end").strip())
    return {
        "text_width": t.winfo_width(),
        "text_height": t.winfo_height(),
        "mapped": bool(t.winfo_ismapped()),
        "chars": len(t.get("1.0", "end").strip()),
        "display_lines": disp,
        "visible_lines": vis,
        "overflow": bool(mode == "page" and disp > vis),
        "scrollbar": bool(reader.reader_scroll.winfo_ismapped()),
        "pages": len(getattr(reader, "pages", [])),
        "right_page_chars": right,
    }


def toolbar_widths(reader) -> dict:
    bar = reader.chapter_label.master
    out = {}
    for w in bar.winfo_children():
        if hasattr(w, "cget") and "text" in w.keys():
            try:
                label = str(w.cget("text"))
                out[label or w.winfo_class()] = w.winfo_width()
            except Exception:
                pass
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-shot", action="store_true", help="不生成截图")
    args = ap.parse_args()
    os.makedirs(SHOT_DIR, exist_ok=True)

    td = tempfile.mkdtemp(prefix="kb-acceptance-")
    ui_mod.PREFS_PATH = os.path.join(td, "prefs.json")
    svc.save_progress = lambda *a, **k: None
    svc.add_bookmark = lambda *a, **k: {}
    svc.add_annotation = lambda *a, **k: {}
    svc.book_meta = lambda k: {"last": {}, "bookmarks": []}
    # 阅读统计只验证采集，不写真实 bookshelf/reading-stats.json
    svc.add_reading_time = lambda *a, **k: {"ok": True}

    errors: list[str] = []
    report: dict = {
        "samples": [], "issues": [], "chain": {}, "screen": {},
        # 自证验收跑在完整依赖的真实运行态，而非缺 ttkbootstrap/Pillow 的降级环境
        "runtime": {
            "python": sys.version.split()[0],
            "ttkbootstrap": bool(importlib.util.find_spec("ttkbootstrap")),
            "pillow": bool(importlib.util.find_spec("PIL")),
            "opencc": bool(importlib.util.find_spec("opencc")),
        },
    }

    app = DesktopApp(section="reader")
    app.tasks.path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "_acc-tasks.json")
    app.geometry("1280x820+2180+140")
    app.update()
    app.report_callback_exception = lambda exc, val, tb: errors.append(str(val))
    reader = app.sections["reader"]

    try:
        from PIL import ImageGrab
        report["screen"] = {"size": list(ImageGrab.grab().size)}
    except Exception as e:
        report["screen"] = {"error": str(e)}

    # ---------- 一、逐本 × 三模式 ----------
    for label, rel in SAMPLES:
        path = os.path.join(ROOT, rel)
        row: dict = {"label": label, "path": rel, "parse": {}, "modes": {}, "themes": {}}
        try:
            doc = EpubDocument(path)
            lens = [len(b["text"]) for c in doc.chapters for b in c.blocks]
            row["parse"] = {
                "ok": True, "kb": os.path.getsize(path) // 1024,
                "title": doc.title, "language": doc.language,
                "chapters": len(doc.chapters), "blocks": len(lens),
                "toc": len(doc.toc), "longest_block": max(lens or [0]),
                "tiny_blocks": round(sum(1 for x in lens if x <= 4) / max(1, len(lens)), 3),
                "words": doc.word_count(),
            }
        except Exception as e:
            row["parse"] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
            report["samples"].append(row)
            continue

        reader._opened("accept-" + label, doc)
        pump(app)
        row["opened"] = {
            "title": reader.doc.title if reader.doc else None,
            "toc_items": len(reader.toc_tree.get_children()),
            "chapter_label": reader.chapter_label.cget("text"),
            "status": reader.status_label.cget("text"),
        }
        # 书架列宽是否超出左面板
        widths = [reader.shelf_tree.column(c, "width") for c in ("书名", "作者", "进度")]
        row["shelf"] = {"columns": widths, "sum": sum(widths),
                        "panel": reader.left_panel.winfo_width(),
                        "overflow": sum(widths) > reader.left_panel.winfo_width()}
        if row["shelf"]["overflow"]:
            report["issues"].append({"kind": "书架列宽超出侧栏", "book": label,
                                     "columns": widths,
                                     "panel": row["shelf"]["panel"]})

        for mode in ("scroll", "page", "dual"):
            reader.layout_var.set(mode)
            reader._layout_changed()
            pump(app)
            g = geometry(reader, mode)
            row["modes"][mode] = g
            if g["overflow"]:
                report["issues"].append(
                    {"kind": "分页溢出且无滚动条", "book": label, "mode": mode,
                     "display_lines": g["display_lines"], "visible_lines": g["visible_lines"]})
            if mode == "dual" and g["right_page_chars"] == 0 and g["chars"] > 0:
                report["issues"].append(
                    {"kind": "双页右页空白", "book": label, "mode": mode,
                     "pages": g["pages"]})
            if not g["mapped"] or g["text_width"] < 50 or g["chars"] == 0:
                report["issues"].append(
                    {"kind": "正文不可见", "book": label, "mode": mode, "geometry": g})

        row["toolbar"] = toolbar_widths(reader)
        squeezed = [k for k, v in row["toolbar"].items() if v < 24]
        if squeezed:
            report["issues"].append({"kind": "工具栏按钮被挤压", "book": label,
                                     "buttons": squeezed})

        # 主题一致性：正文背景、Treeview 行底色、侧栏是否协调
        for name in ("light", "sepia", "dark"):
            reader.theme_var.set(name)
            reader._theme_changed()
            pump(app, 8)
            try:
                panel_bg = reader.left_panel.cget("bg")
            except Exception:
                panel_bg = "ttk-frame(no bg option)"
            row["themes"][name] = {
                "text_bg": reader.reader_text.cget("bg"),
                "tree_even": reader.toc_tree.tag_configure("even", "background"),
                "shelf_panel": panel_bg,
            }
            if name == "dark":
                tree_bg = str(row["themes"][name]["tree_even"])
                if tree_bg.lower() in ("#ffffff", "white", "#f8fafc"):
                    report["issues"].append(
                        {"kind": "深色主题下表格行仍为白色", "book": label,
                         "tree_even": tree_bg})
                # chrome 一致性（截图实测的三类残留）：页头标题不能变成
                # 「浅字浅底」、工具栏不能出现黑条、右侧 Notebook 不能留白块。
                chrome: dict = {}
                try:
                    chrome = {
                        "header_fg": str(reader.header_title.cget("fg")).lower(),
                        "header_bg": str(reader.header_title.cget("bg")).lower(),
                        "chapter_bg": str(reader.chapter_label.cget("bg")).lower(),
                    }
                except Exception:
                    pass
                # ttk 样式：ttkbootstrap 构造时曾把 style 覆盖回全局默认，
                # 导致 Reader.* 的 fieldbackground 不生效、少行目录露出白底。
                try:
                    st = getattr(reader.app, "kb_style", None)
                    chrome["tree_style"] = str(reader.toc_tree.cget("style"))
                    chrome["tree_field"] = str(
                        st.lookup(chrome["tree_style"], "fieldbackground")) if st else ""
                    chrome["card_style"] = str(reader.center_card.cget("style"))
                    chrome["nb_style"] = str(reader.right_panel.cget("style"))
                except Exception:
                    pass
                leftovers: list[str] = []

                def scan_light(w):
                    for c in w.winfo_children():
                        try:
                            if "bg" in c.keys() and str(c.cget("bg")).lower() in (
                                    theme.BG.lower(), theme.CARD.lower(),
                                    "#ffffff", "#f8fafc"):
                                leftovers.append(str(c))
                        except Exception:
                            pass
                        scan_light(c)

                for tab in (getattr(reader, "toc_tab", None),
                            getattr(reader, "bm_tab", None),
                            getattr(reader, "dict_tab", None)):
                    if tab is not None:
                        scan_light(tab)
                chrome["notebook_light_leftovers"] = len(leftovers)
                row["themes"][name]["chrome"] = chrome
                bad_ttk = (chrome.get("tree_style") != "Reader.Treeview" or
                           chrome.get("card_style") != "Reader.Card.TFrame" or
                           chrome.get("nb_style") != "Reader.TNotebook" or
                           chrome.get("tree_field", "").lower() in
                           ("", "#ffffff", "white", "#f8fafc"))
                if chrome.get("header_fg") != theme.TEXT.lower() or \
                        chrome.get("chapter_bg") != theme.CARD.lower() or \
                        leftovers or bad_ttk:
                    report["issues"].append(
                        {"kind": "深色主题 chrome 残留浅色或黑条", "book": label,
                         "chrome": chrome, "leftovers": leftovers[:4]})
        reader.theme_var.set("light")
        reader._theme_changed()
        pump(app, 5)

        # 窄窗口：960×620 触发 compact
        app.geometry("960x620")
        pump(app, 12)
        row["narrow"] = {
            "compact": reader._compact,
            "left_mapped": bool(reader.left_panel.winfo_ismapped()),
            "right_mapped": bool(reader.right_panel.winfo_ismapped()),
            "text_width": reader.reader_text.winfo_width(),
        }
        app.geometry("1280x820")
        pump(app, 10)

        report["samples"].append(row)

    # ---------- 二、真实选书 / 打开 / 切换链路 ----------
    reader.layout_var.set("scroll")
    reader._layout_changed()
    reader.shelf_q.delete(0, "end")
    reader._render_shelf(svc.shelf())
    pump(app)
    # 封面是后台串行解压的（首次 36 本），等它贴完图再断言/截图
    for _ in range(200):
        if not getattr(reader, "_cover_pending", set()):
            break
        app.update()
        time.sleep(0.05)
    pump(app, 10)
    full = list(reader.shelf_rows)
    chain: dict = {"total": len(full)}
    # 书架封面视图（默认）：卡片数应与过滤后的书数一致
    view_state = {
        "view": getattr(reader, "shelf_view", ""),
        "cover_cards": len(getattr(reader, "_cover_cards", {})),
        "books": len(full),
    }
    chain["shelf_view"] = view_state
    if view_state["view"] != "cover" or view_state["cover_cards"] != len(full):
        report["issues"].append({"kind": "书架封面视图未按默认渲染",
                                 "detail": view_state})

    # 过滤后选书：用一本 EPUB 验证「过滤 → 选中 → 打开」链路。
    # 坑：书架里同名书可能同时存在 MOBI 与 EPUB 缓存版，若按书名盲搜第一项，
    # 会选中需 Calibre 转换的 MOBI（本机未装 Calibre 属环境限制，不是选书缺陷）。
    target = next((b for b in full if b.get("ext") == ".epub"), None)
    query = (target.get("title") or "")[:8] if target else "epub"
    reader.shelf_q.delete(0, "end")
    reader.shelf_q.insert(0, query)
    reader._filter_shelf()
    pump(app, 8)
    kids = reader.shelf_tree.get_children()
    # 精确选中目标书所在行，不假定它一定是过滤结果的第一行
    pick = next((k for k, b in zip(kids, reader.shelf_rows)
                 if target and b.get("key") == target.get("key")), None) \
        or (kids[0] if kids else None)
    shown = reader.shelf_tree.item(pick, "values") if pick else None
    if pick:
        reader.shelf_tree.selection_set(pick)
    reader._open_selected(None)
    pump(app, 60)
    opened = reader.doc.title if reader.doc else None
    expected = target.get("title") if target else None
    chain["filter"] = {"query": query, "rows": len(kids),
                       "shown": shown, "opened": opened,
                       "expected": expected}
    if not opened or (expected and opened != expected):
        report["issues"].append({"kind": "过滤后选书打开错误书目",
                                 "shown": shown, "opened": opened,
                                 "expected": expected})

    # 清空过滤后连续切换三本 EPUB
    reader.shelf_q.delete(0, "end")
    reader._filter_shelf()
    pump(app, 5)
    epub_books = [b for b in full if b.get("ext") == ".epub"][:3]
    seq = []
    for b in epub_books:
        reader.open_book(b["key"])
        pump(app, 70)
        seq.append({"key": b["key"][:12], "want": b.get("title"),
                    "got": reader.doc.title if reader.doc else None,
                    "chapter": reader.chapter,
                    "chapters": len(reader.doc.chapters) if reader.doc else 0,
                    "label": reader.chapter_label.cget("text")})
    chain["switch"] = seq
    for s in seq:
        if s["chapter"] >= s["chapters"]:
            report["issues"].append({"kind": "切换后章节索引越界", "detail": s})

    # 损坏样本：先打开一本正常书，再点损坏样本，检查是否残留 / 空状态
    reader.open_book(epub_books[0]["key"])
    pump(app, 50)
    real_doc_fn = svc.book_document
    svc.book_document = lambda k: EpubDocument(
        os.path.join(ROOT, "_test/mobi-samples/08-real-epub.epub"))
    reader.open_book("broken")
    pump(app, 60)
    chain["broken"] = {
        "doc_after_fail": reader.doc.title if reader.doc else None,
        "empty_mapped": bool(reader.empty_view.winfo_ismapped()),
        "busy_mapped": bool(reader.reader_busy._shown),
        "status": reader.status_label.cget("text"),
    }
    if not chain["broken"]["empty_mapped"] and chain["broken"]["doc_after_fail"]:
        report["issues"].append({"kind": "打开失败后残留上一本书且无错误空状态",
                                 "detail": chain["broken"]})
    svc.book_document = real_doc_fn

    # 书签越界健壮性
    reader.open_book(epub_books[0]["key"])
    pump(app, 50)
    reader.para = 9999
    try:
        reader.add_bookmark()
        chain["bookmark_guard"] = "no-exception"
    except Exception as e:
        chain["bookmark_guard"] = f"{type(e).__name__}: {e}"
        report["issues"].append({"kind": "书签在 para 越界时抛异常",
                                 "detail": chain["bookmark_guard"]})
    reader.para = 0

    # 环境限制：MOBI/AZW3 需 Calibre(ebook-convert)。本机未装时确认失败态
    # 提示明确、不残留上一本书，但明确归类为环境限制，不计入代码缺陷。
    try:
        has_calibre = bool(svc.conv_mod.find_ebook_convert())
    except Exception:
        has_calibre = False
    # 只有 MOBI/AZW/AZW3/PRC 依赖外部 Calibre；TXT/MD 走内置转换，能直接打开。
    needs_convert = [b for b in full
                     if b.get("ext") in svc.reader_mod.MOBI_EXT]
    env = {"calibre_installed": has_calibre,
           "needs_convert_in_shelf": len(needs_convert),
           "note": "MOBI/AZW/AZW3/PRC 需本机 Calibre(ebook-convert) 转换；"
                   "TXT/MD 走内置转换无需外部工具。未装 Calibre 时打不开 MOBI "
                   "属环境限制，验收仅以 EPUB 验证选书/打开/切换链路。"}
    if needs_convert and not has_calibre:
        reader.open_book(needs_convert[0]["key"])
        pump(app, 60)
        env["mobi_open"] = {
            "book": needs_convert[0].get("title"), "ext": needs_convert[0].get("ext"),
            "doc_after_fail": reader.doc.title if reader.doc else None,
            "empty_mapped": bool(reader.empty_view.winfo_ismapped()),
            "status": reader.status_label.cget("text"),
        }
    report["environment"] = env

    # 阅读器新增能力：迷你地图刻度数与章节数一致、打开书即开始统计会话
    reader.open_book(epub_books[0]["key"])
    pump(app, 60)
    feats = {
        "mini_map_spans": len(getattr(reader, "_mini_spans", [])),
        "chapters": len(reader.doc.chapters) if reader.doc else 0,
        "stats_session": bool(getattr(reader, "_session_start", 0)),
    }
    chain["reader_features"] = feats
    if reader.doc and feats["mini_map_spans"] != feats["chapters"]:
        report["issues"].append({"kind": "章节迷你地图未按章生成",
                                 "detail": feats})
    if not feats["stats_session"]:
        report["issues"].append({"kind": "打开书未开始阅读统计", "detail": feats})

    report["chain"] = chain
    report["tk_errors"] = errors

    # ---------- 三、截图取证 ----------
    if not args.no_shot:
        try:
            from PIL import ImageGrab
            app.geometry("1280x820+2180+140")
            reader.layout_var.set("scroll")
            reader._layout_changed()
            reader.theme_var.set("light")
            reader._theme_changed()
            reader.open_book(epub_books[0]["key"])
            pump(app, 70)
            def grab(name):
                # 用窗口真实位置裁剪：硬编码坐标在 hdpi 下会偏移，把桌面内容截进来。
                # 先置顶再截，避免被其他常驻窗口（预览面板等）遮挡，截成别人的画面。
                app.attributes("-topmost", True)
                app.lift()
                app.focus_force()
                pump(app, 6)
                app.update_idletasks()
                x, y = app.winfo_rootx(), app.winfo_rooty()
                w, h = app.winfo_width(), app.winfo_height()
                ImageGrab.grab(all_screens=True).crop(
                    (x, y, x + w, y + h)).save(os.path.join(SHOT_DIR, name))
            # 书架封面视图（默认）+ 列表视图各取一张
            reader._set_shelf_view("cover")
            reader._filter_shelf()
            pump(app, 25)
            grab("01b-cover.png")
            reader._set_shelf_view("list")
            reader._filter_shelf()
            pump(app, 10)
            grab("01-scroll.png")
            reader.layout_var.set("page")
            reader._layout_changed()
            pump(app, 15)
            grab("02-page.png")
            reader.layout_var.set("dual")
            reader._layout_changed()
            pump(app, 15)
            grab("03-dual.png")
            if not reader._auto_hidden_right:
                report["issues"].append({"kind": "双页未自动收起右栏给正文让宽",
                                         "width": app.winfo_width()})
            reader.theme_var.set("dark")
            reader._theme_changed()
            pump(app, 15)
            grab("04-dark.png")
            # 深色下的封面视图：验证动态卡片也能跟随主题（不在静态登记表里）
            reader._set_shelf_view("cover")
            reader._filter_shelf()
            pump(app, 15)
            grab("04b-cover-dark.png")
            reader._set_shelf_view("list")
            pump(app, 8)
            reader.theme_var.set("light")
            reader._theme_changed()
            reader.layout_var.set("scroll")
            reader._layout_changed()
            pump(app, 10)
            reader.open_settings()
            pump(app, 10)
            grab("05-settings.png")
            if reader._settings_win is not None:
                reader._settings_win.destroy()
                reader._settings_win = None
            # 专注模式：隐藏页头 / 工具栏 / 两侧栏，只留正文
            reader.layout_var.set("scroll")
            reader._layout_changed()
            pump(app, 10)
            reader.toggle_immersive()
            pump(app, 20)
            if not reader._immersive or reader.left_panel.winfo_ismapped():
                report["issues"].append({"kind": "沉浸模式未生效", "book": "screenshot"})
            grab("07-immersive.png")
            reader.toggle_immersive()
            pump(app, 10)
            # 英文界面：导航 / 页头 / 工具栏文案切换
            app.toggle_language()
            pump(app, 15)
            if getattr(app, "_toast", None) is not None:
                try:
                    app._toast.hide_toast()
                except Exception:
                    pass
            grab("09-english.png")
            app.toggle_language()
            pump(app, 10)
            # 任务中心：登记一个进行中的任务并截图，验证面板与徽标
            demo = app.tasks.track("download", "下载《示例公版书》", dedupe="demo",
                                   progress=0.45, message="下载中 · 45%")
            app._task_seq = -1
            app._poll_tasks()
            pump(app, 8)
            app.open_task_center()
            pump(app, 14)
            panel_ok = (app._task_panel is not None
                        and bool(app._task_panel.winfo_exists()))
            if not panel_ok:
                report["issues"].append({"kind": "任务中心面板未打开"})
            grab("10-tasks.png")
            chain["tasks"] = {"panel": panel_ok,
                              "badge": str(app.task_btn.cget("text")),
                              "demo_progress": demo.progress}
            app.tasks.finish(demo.id, "done", "完成")
            if app._task_panel is not None:
                app._task_panel.close()
            pump(app, 8)
            app.geometry("960x620")
            pump(app, 15)
            grab("06-narrow.png")
            report["shots"] = sorted(os.listdir(SHOT_DIR))
        except Exception as e:
            report["shot_error"] = str(e)

    app.destroy()
    try:  # 任务历史是测试产物，别留在仓库里
        os.remove(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "_acc-tasks.json"))
    except OSError:
        pass

    # ---------- 输出 ----------
    print("=" * 78)
    print("多书籍界面验收报告（结构化）")
    print("=" * 78)
    print("REPORT_JSON_BEGIN")
    print(json.dumps(report, ensure_ascii=False, indent=1, default=str))
    print("REPORT_JSON_END")
    print(f"\n样本 {len(report['samples'])} 本，发现 {len(report['issues'])} 类问题，"
          f"Tk 回调异常 {len(errors)} 条。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
