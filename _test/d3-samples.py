# -*- coding: utf-8 -*-
"""D3 旧进度样本验证：kb:<href>:<para>:<char> → 正文片段。

真实旧进度只有 7 本（4 EPUB + 3 TXT），不足以抽 20 本；
这里对 4 本 EPUB 各构造 5 个不同位置的 locator（共 20 个样本点），
验证解析成功率与片段质量，并把 TXT 的降级结果单独记录。

运行：.venv\\Scripts\\python.exe _test/d3-samples.py
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import kb_core  # noqa: E402
from desktop import services as svc  # noqa: E402
from desktop.epubdoc import EpubDocument  # noqa: E402


def main() -> int:
    kb = kb_core.m_progress_kb_list({})
    report: dict = {"real": [], "samples": [], "totals": {}}

    for item in kb:
        res = kb_core.m_progress_resolve({"key": item["key"], "loc": item["loc"]})
        report["real"].append({
            "title": item["title"], "ext": item["ext"], "loc": item["loc"],
            "ok": bool(res.get("ok")), "reason": res.get("reason") or "",
            "snippet": res.get("snippet") or "",
        })

    epubs = [x for x in kb if x["ext"] == ".epub"]
    for item in epubs:
        path = svc.reader_mod.resolve_path(item["key"])
        if not path:
            continue
        doc = EpubDocument(path)
        chapters = [c for c in doc.chapters if c.blocks]
        # 从全部 (章节, 块) 里均匀抽 5 个位置；按章节抽会在短书上凑不满
        pairs = [(c, i) for c in chapters for i in range(len(c.blocks))]
        if not pairs:
            continue
        picks = [pairs[round(k * (len(pairs) - 1) / 4)] for k in range(5)]
        for c, para in picks:
            loc = c.locator(para, 0)
            res = kb_core.m_progress_resolve({"key": item["key"], "loc": loc})
            snippet = (res.get("snippet") or "").strip()
            # 标题类短块只有 2-3 字，≥2 即视为有效片段
            ok = bool(res.get("ok")) and len(snippet) >= 2
            report["samples"].append({
                "title": item["title"], "loc": loc, "ok": ok,
                "snippet": snippet, "blocks": res.get("total_blocks"),
                "reason": res.get("reason") or "",
            })

    samples = report["samples"]
    real_epub = [x for x in report["real"] if x["ext"] == ".epub"]
    report["totals"] = {
        "real_total": len(report["real"]),
        "real_epub_ok": sum(1 for x in real_epub if x["ok"]),
        "real_epub_total": len(real_epub),
        "real_txt_unsupported": sum(
            1 for x in report["real"]
            if x["ext"] == ".txt" and x["reason"] == "unsupported"),
        "samples_total": len(samples),
        "samples_ok": sum(1 for x in samples if x["ok"]),
    }

    out = os.path.join(ROOT, "_test", "d3-samples.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"真实旧进度 {len(report['real'])} 条：")
    for x in report["real"]:
        print(f"  {x['ext']:6} {x['title'][:12]:14} ok={x['ok']} "
              f"reason={x['reason']} snippet={x['snippet'][:16]!r}")
    t = report["totals"]
    print(f"\n20 个样本点：{t['samples_ok']}/{t['samples_total']}")
    for x in samples:
        if not x["ok"]:
            print("  FAIL", x)
    print(f"\nEPUB 真实进度可迁移：{t['real_epub_ok']}/{t['real_epub_total']}")
    print(f"TXT 按预期降级：{t['real_txt_unsupported']} 条")
    print("报告 →", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
