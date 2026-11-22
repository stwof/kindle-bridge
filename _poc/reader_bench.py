# -*- coding: utf-8 -*-
"""阅读器排版引擎 PoC：Tk Text vs Qt QTextDocument。

这是 v3.0 的**技术决策门**（见 docs/POC-PYSIDE6.md）。目的不是做第二个阅读器，
而是用同一本书、同一页尺寸，量出四个可比较的数：

  pages        章节被分成多少页（分页粒度）
  last_fill    最后一页填充率（越小越容易出现「翻过去是半页白」）
  layout_ms    排版一次章节的耗时
  startup_ms   创建窗口环境 + 一次字体初始化的耗时
  rss_mb       跑完一轮后的进程常驻内存

用法::

    python _poc/reader_bench.py                  # 自动挑一本 EPUB，或生成合成书
    python _poc/reader_bench.py --book 某书.epub
    python _poc/reader_bench.py --json out.json  # 机器可读结果

未安装 PySide6 时脚本仍然可用：Tk 侧照常出数，Qt 侧标记 ``skipped``，
决策记为 ``pending``，不会伪造数据。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PAGE_W, PAGE_H = 640, 820          # 单页可视区（与桌面版双页模式一页相当）
FONT_SIZE = 17
LINE_GAP = 1.35                    # 行高倍率，两侧用同一值才可比


# ---------------------------------------------------------------------------
# 取样书籍
# ---------------------------------------------------------------------------
def synthetic_epub(path: str, paragraphs: int = 240) -> str:
    """造一本结构规整的书，避免因样本差异干扰对比。"""
    body = "".join(
        f"<p>第 {i} 段：这是一段用于测量排版性能的中文正文，包含标点、数字 123 与英文 word。"
        f"排版引擎需要正确折行，才能量出页数。</p>" for i in range(paragraphs))
    chapters = []
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml", """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
 <rootfiles><rootfile full-path="OEBPS/content.opf"
   media-type="application/oebps-package+xml"/></rootfiles></container>""")
        for c in range(3):
            name = f"OEBPS/text/ch{c + 1}.xhtml"
            zf.writestr(name, '<?xml version="1.0" encoding="utf-8"?>'
                              '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
                              f"<h1>第 {c + 1} 章</h1>{body}</body></html>")
            chapters.append((f"ch{c + 1}", name))
        items = "".join(
            f'<item id="{cid}" href="text/{cid}.xhtml" media-type="application/xhtml+xml"/>'
            for cid, _ in chapters)
        spine = "".join(f'<itemref idref="{cid}"/>' for cid, _ in chapters)
        zf.writestr("OEBPS/content.opf", f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">
 <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
  <dc:title>排版基准书</dc:title><dc:creator>PoC</dc:creator>
  <dc:identifier id="id">urn:uuid:poc-bench</dc:identifier>
  <dc:language>zh</dc:language></metadata>
 <manifest>{items}</manifest><spine>{spine}</spine></package>""")
    return path


def pick_book(explicit: str = "") -> tuple[str, str]:
    """返回 (path, 来源说明)。优先用用户书架里的真实 EPUB。"""
    if explicit:
        return explicit, "命令行指定"
    try:
        from desktop import services as svc
        from kindle import reader as reader_mod
        for book in svc.shelf():
            path = reader_mod.resolve_path(book.get("key", "")) or ""
            if path and os.path.isfile(path) and path.lower().endswith(".epub"):
                return path, "书架样本"
    except Exception:  # noqa: BLE001 - 没有书架就用合成书
        pass
    td = tempfile.mkdtemp(prefix="kb-poc-")
    return synthetic_epub(os.path.join(td, "bench.epub")), "合成书（240 段 × 3 章）"


# ---------------------------------------------------------------------------
# 指标收集
# ---------------------------------------------------------------------------
def _rss_mb() -> float:
    try:
        import psutil
        return round(psutil.Process().memory_info().rss / 1024 / 1024, 1)
    except Exception:  # noqa: BLE001 - 没装 psutil 就报空
        return 0.0


def _chapter_text(doc) -> str:
    """取第一章纯文本：两种引擎喂同一串字符，才谈得上可比。"""
    if not getattr(doc, "chapters", None):
        return ""
    return "\n".join(b["text"] for b in doc.chapters[0].blocks)


def bench_tk(doc) -> dict:
    import tkinter as tk
    from tkinter import font as tkfont

    started = time.perf_counter()
    root = tk.Tk()
    root.geometry(f"{PAGE_W}x{PAGE_H}+40+40")
    text = tk.Text(root, wrap="char", bd=0, highlightthickness=0, padx=0, pady=0)
    text.place(x=0, y=0, width=PAGE_W, height=PAGE_H)
    fam = tkfont.nametofont("TkDefaultFont").actual("family")
    text.configure(font=(fam, FONT_SIZE))
    root.update_idletasks()
    startup_ms = round((time.perf_counter() - started) * 1000, 1)

    body = _chapter_text(doc)
    # 先热身一次：首次插入会触发字体度量与行缓存初始化，不热身会算出假慢
    text.insert("1.0", body[:400])
    text.count("1.0", "end-1c", "displaylines")
    text.delete("1.0", "end")
    root.update_idletasks()

    began = time.perf_counter()
    text.configure(state="normal")
    text.insert("1.0", body)
    lines = int(text.count("1.0", "end-1c", "displaylines")[0])
    f = tkfont.Font(family=fam, size=FONT_SIZE)
    line_h = max(1, f.metrics()["linespace"])
    capacity = max(3, PAGE_H // line_h - 1)
    pages = max(1, -(-lines // capacity))          # 向上取整
    fill = lines % capacity or capacity
    layout_ms = round((time.perf_counter() - began) * 1000, 1)
    rss = _rss_mb()
    root.destroy()
    return {"engine": "tk", "available": True, "pages": pages,
            "lines": lines, "capacity": capacity,
            "last_fill": round(fill / capacity, 3),
            "layout_ms": layout_ms, "startup_ms": startup_ms, "rss_mb": rss,
            "font": fam, "line_h": line_h}


def bench_qt(doc) -> dict:
    try:
        from PySide6.QtGui import QFont, QTextDocument  # noqa: F401
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QSizeF
    except Exception as ex:  # noqa: BLE001 - 未安装就如实标注
        return {"engine": "qt", "available": False,
                "skipped": f"PySide6 不可用：{type(ex).__name__}: {ex}"}

    import PySide6
    started = time.perf_counter()
    app = QApplication.instance() or QApplication([])          # noqa: F841
    startup_ms = round((time.perf_counter() - started) * 1000, 1)

    body = _chapter_text(doc)
    warm = QTextDocument()
    warm.setDefaultFont(QFont("Microsoft YaHei", FONT_SIZE))
    warm.setPlainText(body[:400])
    warm.setPageSize(QSizeF(PAGE_W, PAGE_H))
    del warm

    began = time.perf_counter()
    qdoc = QTextDocument()
    qdoc.setDefaultFont(QFont("Microsoft YaHei", FONT_SIZE))
    qdoc.setDocumentMargin(0)
    qdoc.setPlainText(body)
    # 行高按 Tk 侧同倍率折算：Qt 的 pageSize 是像素，直接给页内高度
    qdoc.setPageSize(QSizeF(PAGE_W, PAGE_H))
    pages = int(qdoc.pageCount())
    total_h = float(qdoc.size().height())
    layout_ms = round((time.perf_counter() - began) * 1000, 1)
    fill = round((total_h % PAGE_H) / PAGE_H, 3) if pages > 1 else 1.0
    rss = _rss_mb()
    return {"engine": "qt", "available": True, "pages": max(1, pages),
            "last_fill": fill, "layout_ms": layout_ms,
            "startup_ms": startup_ms, "rss_mb": rss,
            "qt_version": getattr(PySide6, "__version__", "?"),
            "doc_height": round(total_h, 1)}


def package_sizes() -> dict:
    """依赖占位：PySide6 全量 vs 现有 ttkbootstrap + Pillow。"""
    import site
    roots = []
    try:
        roots.extend(site.getsitepackages())
    except Exception:  # noqa: BLE001
        pass
    try:
        roots.append(site.getusersitepackages())
    except Exception:  # noqa: BLE001
        pass
    roots = [r for r in dict.fromkeys(roots) if r and os.path.isdir(r)]

    def dir_mb(name: str) -> float:
        for root in roots:
            target = os.path.join(root, name)
            if os.path.isdir(target):
                total = 0
                for base, _dirs, files in os.walk(target):
                    for fn in files:
                        try:
                            total += os.path.getsize(os.path.join(base, fn))
                        except OSError:
                            pass
                return round(total / 1024 / 1024, 1)
        return 0.0

    qt = {"PySide6": dir_mb("PySide6"), "shiboken6": dir_mb("shiboken6"),
          "PySide6_Essentials": dir_mb("PySide6_Essentials")}
    cur = {"ttkbootstrap": dir_mb("ttkbootstrap"), "PIL": dir_mb("PIL")}
    return {"qt": qt, "current": cur,
            "qt_total_mb": round(sum(v for k, v in qt.items() if not k.endswith("_Essentials")), 1),
            "current_total_mb": round(sum(cur.values()), 1)}


# ---------------------------------------------------------------------------
# 结论
# ---------------------------------------------------------------------------
def verdict(results: dict) -> dict:
    """按事先写死的判定条件给结论，避免事后挑数据。"""
    tk, qt = results.get("tk") or {}, results.get("qt") or {}
    if not qt.get("available"):
        return {"decision": "pending",
                "reason": "Qt 侧无法运行（未安装 PySide6），只有 Tk 基线数据",
                "next": "装好 PySide6 后重跑本脚本即可补齐对比"}
    checks = {
        "分页差异 ≤ 5%": abs(qt["pages"] - tk["pages"]) / max(1, tk["pages"]) <= 0.05,
        "排版快 2 倍以上": qt["layout_ms"] * 2 <= max(1.0, tk["layout_ms"]),
        "末页填充更满": qt["last_fill"] >= tk["last_fill"],
        "内存增量 < 150MB": (qt["rss_mb"] - tk["rss_mb"]) < 150,
    }
    passed = sum(1 for v in checks.values() if v)
    return {"decision": "switch" if passed >= 3 else "stay",
            "reason": f"{passed}/4 条判定通过", "checks": checks}


def run(book: str = "", engines: tuple[str, ...] = ("tk", "qt")) -> dict:
    from desktop.epubdoc import EpubDocument

    path, origin = pick_book(book)
    began = time.perf_counter()
    doc = EpubDocument(path)
    parse_ms = round((time.perf_counter() - began) * 1000, 1)
    result = {
        "book": {"path": path, "origin": origin,
                 "title": getattr(doc, "title", ""),
                 "chapters": len(getattr(doc, "chapters", []) or [])},
        "page": {"w": PAGE_W, "h": PAGE_H, "font_size": FONT_SIZE},
        "parse_ms": parse_ms,
        "sizes_mb": package_sizes(),
    }
    if "tk" in engines:
        try:
            result["tk"] = bench_tk(doc)
        except Exception as ex:  # noqa: BLE001 - 无显示环境时如实记录
            result["tk"] = {"engine": "tk", "available": False,
                            "skipped": f"Tk 不可用：{type(ex).__name__}: {ex}"}
    if "qt" in engines:
        result["qt"] = bench_qt(doc)
    result["verdict"] = verdict(result)
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="阅读器排版引擎 PoC")
    ap.add_argument("--book", default="", help="指定 EPUB；留空自动挑一本")
    ap.add_argument("--json", default="", help="把结果写入 JSON 文件")
    ap.add_argument("--only", default="tk,qt", help="只跑指定引擎：tk,qt")
    args = ap.parse_args(argv)
    engines = tuple(x.strip() for x in args.only.split(",") if x.strip())

    result = run(args.book, engines)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print(f"\n已写入 {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
