# -*- coding: utf-8 -*-
"""P0-f 改前基线快照：锁住「现有行为不得变化」的部分。

为什么要在**实现动手前**跑：改后就拿不到改前的行为了。F-03 那次我就是因为
基线文件带动态时间戳（`_now()`）而 5/8 项不可复现，白白返工。

跑法：
    .venv/Scripts/python.exe _test/p0f-baseline.py --out .f02baseline.json
    # 改完实现后再跑一次，diff 两个文件，差异必须为 0（或只有明确登记的变化）
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from desktop import epubdoc as E          # noqa: E402
from desktop import lansync               # noqa: E402
from kindle import reader as R            # noqa: E402

FIXTURES = os.path.join(ROOT, "_test", "f02", "fixtures")


def _kb_locs() -> list[str]:
    """生成一批 kb: 定位串，覆盖正常/越界/垃圾三类。"""
    locs = []
    for i in range(200):
        locs.append(f"kb:OEBPS/chap{i % 3 + 1}.xhtml:{i % 20}:{i % 7}")
    for bad in ("", "not-a-locator", "kb:", "kb:OEBPS/x.xhtml:abc:0",
                "kb:OEBPS/x.xhtml:0:abc", "epubcfi(/6/4!/4/2)"):
        locs.append(bad)
    return locs


def snapshot_locate() -> dict:
    """epubdoc.locate() 的行为快照 —— 3 元组契约不得变化。"""
    out: dict = {}
    sample = os.path.join(FIXTURES, "hl-book.epub")
    if not os.path.exists(sample):
        return {"_error": "缺少样本 hl-book.epub"}
    doc = E.EpubDocument(sample)
    for loc in _kb_locs():
        try:
            found = doc.locate(loc)
        except Exception as exc:  # noqa: BLE001 - 快照要记录异常本身
            found = f"EXC:{type(exc).__name__}"
        out[loc] = found
    # 章节索引与目录也不该变
    out["_chapters"] = [(c.href, c.title, len(c.blocks)) for c in doc.chapters]
    out["_by_href"] = sorted(doc._by_href.items())
    out["_toc"] = doc.toc
    return out


def snapshot_merge() -> dict:
    """lansync.merge_progress 的行为快照 —— 现有 LWW 语义不得变化。"""
    cases = {
        "lww_remote_newer": ({"a": {"percent": 0.1, "at": 100}},
                              {"a": {"percent": 0.9, "at": 101}}),
        "lww_same_at": ({"a": {"percent": 0.5, "at": 200}},
                        {"a": {"percent": 0.2, "at": 200}}),
        "only_local": ({"a": {"percent": 0.1, "at": 100}}, {}),
        "only_remote": ({}, {"a": {"percent": 0.9, "at": 101}}),
        "legacy_number": ({"a": 0.7}, {"a": 0.2}),
        "many": ({"a": {"percent": 0.1, "at": 100}, "b": {"percent": 0.5, "at": 200}},
                 {"a": {"percent": 0.9, "at": 101}, "b": {"percent": 0.2, "at": 200},
                  "c": {"percent": 0.3, "at": 10}}),
    }
    out = {}
    for name, (local, remote) in cases.items():
        merged, wins = lansync.merge_progress(local, remote)
        out[name] = {"merged": merged, "wins": wins}
    return out


def snapshot_spine_fingerprint() -> dict:
    """各样本 EPUB 的 spine 指纹 —— 用来确认章节构建口径没被改坏。"""
    out: dict = {}
    samples = [os.path.join(FIXTURES, "hl-book.epub"),
               os.path.join(FIXTURES, "hl-long.epub")]
    for path in samples:
        if not os.path.exists(path):
            continue
        doc = E.EpubDocument(path)
        out[os.path.basename(path)] = {
            "chapters": [(c.href, c.title, len(c.blocks)) for c in doc.chapters],
            "by_href": sorted(doc._by_href.items()),
            "toc": doc.toc,
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "_test", "f02", "p0f-baseline.json"))
    args = ap.parse_args()

    snap = {
        "locate": snapshot_locate(),
        "merge": snapshot_merge(),
        "spine": snapshot_spine_fingerprint(),
    }
    blob = json.dumps(snap, ensure_ascii=False, sort_keys=True, indent=2)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(blob)
    print(f"基线已写入 {args.out}")
    print(f"  locate 项: {len(snap['locate'])}")
    print(f"  merge 项 : {len(snap['merge'])}")
    print(f"  spine 项 : {len(snap['spine'])}")
    print(f"  内容 sha256: {hashlib.sha256(blob.encode()).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
