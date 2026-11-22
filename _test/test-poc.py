# -*- coding: utf-8 -*-
"""排版引擎 PoC 回归：基准脚本本身要能跑、能出数、结论字段齐全。"""
from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
POC = os.path.join(ROOT, "_poc")
if POC not in sys.path:
    sys.path.insert(0, POC)

import reader_bench as bench        # noqa: E402
from desktop.epubdoc import EpubDocument  # noqa: E402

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


def main() -> int:
    print("=" * 62)
    print("阅读器引擎 PoC（基准脚本）")
    print("=" * 62)
    td = tempfile.mkdtemp(prefix="kb-poc-test-")
    book = bench.synthetic_epub(os.path.join(td, "bench.epub"), paragraphs=40)
    doc = EpubDocument(book)
    chk(len(doc.chapters) == 3, "合成书按 spine 抽出 3 章")
    chk(doc.chapters[0].blocks, "章节正文非空")

    result = bench.run(book, engines=("tk",))
    tk = result.get("tk") or {}
    chk(tk.get("available") is True, "Tk 引擎给出可用结果")
    chk(tk.get("pages", 0) >= 1, f"分页数有效（{tk.get('pages')}）")
    chk(tk.get("lines", 0) > 0 and tk.get("capacity", 0) > 0,
        "显示行数与每页容量都量到了")
    chk(0 < float(tk.get("last_fill") or 0) <= 1, "末页填充率在 (0,1] 内")
    chk(float(tk.get("layout_ms") or 0) > 0, "排版耗时有数值")
    chk(float(tk.get("startup_ms") or 0) > 0, "启动耗时有数值")

    verdict = result.get("verdict") or {}
    chk(verdict.get("decision") in ("pending", "stay", "switch"),
        f"结论取值合法（{verdict.get('decision')}）")
    chk("reason" in verdict, "结论带理由")

    sizes = result.get("sizes_mb") or {}
    chk("current" in sizes and "qt" in sizes, "记录依赖体积")
    chk(float(result.get("parse_ms") or 0) > 0, "解析耗时有数值")

    # Qt 缺席时必须如实标注，而不是编造数据
    qt = bench.bench_qt(doc)
    if qt.get("available"):
        chk(qt.get("pages", 0) >= 1, "Qt 引擎给出分页数")
        chk(qt.get("qt_version"), "记录 Qt 版本")
    else:
        chk("skipped" in qt, "Qt 不可用时带 skipped 说明")

    print(f"结果：{PASS} 通过 / {FAIL} 失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
