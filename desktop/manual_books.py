# -*- coding: utf-8 -*-
"""界面录入的书目：本地持久化 + 与扫描结果合并。

设计约束
--------
* 添加书籍**只走产品界面**，不依赖外部网页，也不要求用户自己往某个目录拷文件。
* 记录保存在程序自己的数据目录 ``bookshelf/manual-books.json``，可读可改、随程序走。
* 不改 ``kindle.reader.scan_shelf()`` 的既有语义；扫描结果在进入桌面服务层时
  再与本模块的记录合并，后端回归不受影响。
* 两种记录：
  - 关联文件：选了本地 EPUB/TXT/MOBI，程序复制进 inbox，key 与扫描 key 一致，
    阅读器可直接打开；录入的书名/作者覆盖文件元信息。
  - 纯书目：只录入信息，没有正文文件。仍展示在书架上，点开时给出明确提示，
    可再次用「添加书籍」补充文件。
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from typing import Any

from kindle import paths as paths_mod

_FILENAME = os.path.join(paths_mod.data_dir(), "bookshelf", "manual-books.json")
_KEY_PREFIX = "manual-"


def path() -> str:
    """书目记录文件路径（测试可 patch 本函数指向临时目录）。"""
    return _FILENAME


def load() -> list[dict]:
    try:
        with open(path(), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    return [dict(x) for x in data if isinstance(x, dict) and x.get("key")] if isinstance(data, list) else []


def save(records: list[dict]) -> None:
    target = path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(target), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def new_key(title: str, author: str = "") -> str:
    seed = f"{title.strip()}|{author.strip()}|{time.time_ns()}"
    return _KEY_PREFIX + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:12]


def add(record: dict) -> list[dict]:
    records = [r for r in load() if r.get("key") != record.get("key")]
    records.append(record)
    save(records)
    return records


def find(key: str) -> dict | None:
    return next((r for r in load() if r.get("key") == key), None)


def merge(scanned: list[dict]) -> list[dict]:
    """把录入书目并入扫描结果：文件型覆盖元信息，纯书目补一条占位记录。"""
    records = load()
    if not records:
        return list(scanned)

    by_key = {str(b.get("key") or ""): b for b in scanned}
    rec_by_key = {str(r.get("key") or ""): r for r in records}
    out: list[dict] = []
    for book in scanned:
        item = dict(book)
        rec = rec_by_key.get(str(item.get("key") or ""))
        if rec and rec.get("file_key") == item.get("key"):
            _apply_record(item, rec)
        out.append(item)

    for rec in records:
        key = rec.get("key") or ""
        if key in by_key:  # 关联文件已经在扫描结果里，上面已合并
            continue
        ext = "." + str(rec.get("format") or "epub").lower().lstrip(".")
        kind = "epub" if ext == ".epub" else ("txt" if ext == ".txt" else "mobi")
        created = float(rec.get("created") or time.time())
        out.append({
            "key": key,
            "title": rec.get("title") or "未命名",
            "author": rec.get("author") or "",
            "ext": ext,
            "kind": kind,
            "source": "界面录入",
            "size": 0,
            "mtime": created,
            "modified": time.strftime("%Y-%m-%d", time.localtime(created)),
            "drm": False,
            "needs_convert": kind != "epub",
            "last": {},
            "manual": True,
            "has_file": False,
            "note": rec.get("note") or "",
        })
    out.sort(key=lambda b: (b.get("last") or {}).get("at") or 0, reverse=True)
    return out


def _apply_record(item: dict, rec: dict) -> None:
    """用界面录入的信息覆盖文件元信息，并打上可识别标记。"""
    if rec.get("title"):
        item["title"] = rec["title"]
    if rec.get("author"):
        item["author"] = rec["author"]
    item["manual"] = True
    item["has_file"] = True
    item["note"] = rec.get("note") or ""
    if rec.get("source"):
        item["source"] = rec["source"]
