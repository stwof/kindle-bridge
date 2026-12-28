# -*- coding: utf-8 -*-
"""Python sidecar：Tauri 前端调用的本地核心。

协议：stdin/stdout 上每行一个 JSON（JSON Lines）。

    请求  {"id": 1, "method": "shelf.list", "params": {}}
    成功  {"id": 1, "ok": true, "result": ...}
    失败  {"id": 1, "ok": false, "error": {"code": "...", "message": "..."}}

stdout 只允许出现协议行：所有日志走 stderr 或文件，否则 Rust 侧解析会崩。
每个方法的入参都是 dict，返回值必须可 JSON 序列化。

D2 只暴露书架 / 元数据 / 进度 / 词典；转换、TTS 等留到后续。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import sys
import time
import traceback

# ---- 方法注册：@method("xxx.yyy") 代替手动维护的映射表 ----
# 新增方法只需在函数上方加一行装饰器；Rust 侧 METHODS 表仍需同步加一行。
METHODS: dict = {}


def method(name: str):
    """把函数注册为 sidecar 方法；重名直接报错，避免静默覆盖。"""

    def deco(fn):
        if name in METHODS:
            raise RuntimeError(f"duplicate sidecar method: {name}")
        METHODS[name] = fn
        return fn

    return deco

if getattr(sys, "frozen", False):
    # PyInstaller 单文件：__file__ 在临时解压目录，数据目录应跟 exe 走
    ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    ROOT = os.path.dirname(os.path.abspath(__file__))
# Tauri 的 Command 会带 Windows 扩展长度前缀（\\?\D:\...）。如果不剥掉，
# 同一个文件会被 key_for() 算出不同的 key，旧进度就全部对不上号。
if ROOT.startswith("\\\\?\\"):
    ROOT = ROOT[4:]
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
# Tk 版从仓库根启动，sidecar 被 Tauri 从 app/src-tauri 启动；统一回仓库根
os.chdir(ROOT)

# 安装版由 Tauri 指到 %APPDATA%，避免往 Program Files 里写书库
_data_dir_env = os.environ.get("KB_DATA_DIR")
if _data_dir_env:
    import kindle.paths as _paths  # noqa: E402

    _paths.data_dir = lambda: _data_dir_env

# Windows 下默认 GBK，中文 JSON 会乱码；Rust 侧按 UTF-8 收发。
# frozen exe 不一定继承 PYTHONIOENCODING，stdin 也要显式指定。
sys.stdin.reconfigure(encoding="utf-8", errors="replace")
sys.stdout.reconfigure(encoding="utf-8", newline="\n")
sys.stderr.reconfigure(encoding="utf-8", newline="\n")

from desktop import services as svc  # noqa: E402
from desktop.epubdoc import Chapter, locator_format  # noqa: E402

# 测试用：把进度/书签/笔记写到临时文件，避免验收脚本改到真实数据
_progress_override = os.environ.get("KB_PROGRESS_FILE")
if _progress_override:
    svc.reader_mod.PROGRESS_PATH = _progress_override
_bookmark_override = os.environ.get("KB_BOOKMARK_FILE")
if _bookmark_override:
    svc.reader_mod.BOOKMARK_PATH = _bookmark_override
_annot_override = os.environ.get("KB_ANNOT_FILE")
if _annot_override:
    svc.reader_mod.ANNOT_PATH = _annot_override
_stats_override = os.environ.get("KB_STATS_FILE")
if _stats_override:
    svc.reader_mod.STATS_PATH = _stats_override
_plugin_dir_override = os.environ.get("KB_PLUGIN_DIR")
if _plugin_dir_override:
    from desktop import plugins as _plugins  # noqa: E402

    _plugins.set_plugin_dir(_plugin_dir_override)

VERSION = "0.2.0"

# 可打开的书目格式。TXT/PDF 会由 sidecar 转成 EPUB 再渲染。
DIRECT_EXTS = {".epub", ".mobi", ".azw", ".azw3", ".fbz", ".fb2",
               ".cbz", ".txt", ".text", ".md", ".pdf"}


def _clean_book(b: dict) -> dict:
    last = b.get("last") or {}
    return {
        "key": b.get("key") or "",
        "title": b.get("title") or "",
        "author": b.get("author") or "",
        "ext": (b.get("ext") or "").lower(),
        "size": int(b.get("size") or 0),
        "modified": b.get("modified") or "",
        "drm": bool(b.get("drm")),
        "needs_convert": bool(b.get("needs_convert")),
        "openable": (b.get("ext") or "").lower() in DIRECT_EXTS,
        "progress": {
            "percent": float(last.get("percent") or 0),
            "chapter": last.get("chapter") or "",
            "at": last.get("at") or 0,
        },
    }


@method("ping")
def m_ping(params: dict) -> dict:
    return {"ok": True, "version": VERSION, "python": sys.version.split()[0]}


@method("shelf.list")
def m_shelf_list(params: dict) -> list[dict]:
    books = svc.shelf(force=bool(params.get("force")))
    return [_clean_book(b) for b in books]


@method("book.meta")
def m_book_meta(params: dict) -> dict:
    """含 path：仅供 Rust 内部使用，core_call 转发前必须剥掉。"""
    key = str(params.get("key") or "")
    m = svc.book_meta(key)
    return {
        "key": key,
        "path": m.get("path") or "",
        "title": m.get("title") or "",
        "author": m.get("author") or "",
        "ext": (m.get("ext") or "").lower(),
        "drm": bool(m.get("drm")),
        "needs_convert": bool(m.get("needs_convert")),
        "last": m.get("last") or {},
        "bookmarks": m.get("bookmarks") or [],
        "annotations": m.get("annotations") or [],
    }


@method("book.paths")
def m_book_paths(params: dict) -> dict:
    """内部方法：key → 绝对路径。只给 Rust 的 kb:// 用。"""
    out: dict[str, str] = {}
    for b in svc.shelf():
        key = b.get("key")
        ext = (b.get("ext") or "").lower()
        if not key or ext not in DIRECT_EXTS:
            continue
        try:
            path = svc.reader_mod.resolve_path(key)
        except Exception:
            path = None
        if path and os.path.isfile(path):
            out[key] = svc.reader_mod.reflowed_path(path)
    return out


@method("progress.get")
def m_progress_get(params: dict) -> dict:
    key = str(params.get("key") or "")
    return svc.book_meta(key).get("last") or {}


@method("progress.set")
def m_progress_set(params: dict) -> dict:
    key = str(params.get("key") or "")
    cfi = str(params.get("cfi") or "")
    percent = float(params.get("percent") or 0)
    chapter = str(params.get("chapter") or "")
    if not key or not cfi:
        raise ValueError("缺少 key 或 cfi")
    svc.save_progress(key, percent, cfi, chapter)
    return {"ok": True}


def _book_titles() -> dict[str, str]:
    return {b.get("key"): b.get("title") or "" for b in svc.shelf()}


@method("progress.historyGet")
def m_progress_history_get(params: dict) -> dict:
    """F-08：取某书最近位置列表与固定页。"""
    key = str(params.get("key") or "")
    return svc.reader_mod.load_history(key)


@method("progress.historyAdd")
def m_progress_history_add(params: dict) -> dict:
    """F-08：记一条阅读位置（按 cfi 去重，时间倒序，最多 20 条）。"""
    key = str(params.get("key") or "")
    cfi = str(params.get("cfi") or "")
    percent = float(params.get("percent") or 0)
    chapter = str(params.get("chapter") or "")
    return svc.reader_mod.add_history(key, cfi, percent, chapter)


@method("progress.pinSet")
def m_progress_pin_set(params: dict) -> dict:
    """F-08：固定当前页；pin 存在 progress.json 对应书下，切书后仍可跳转。"""
    key = str(params.get("key") or "")
    cfi = str(params.get("cfi") or "")
    percent = float(params.get("percent") or 0)
    chapter = str(params.get("chapter") or "")
    label = str(params.get("label") or "")
    return svc.reader_mod.set_pin(key, cfi, percent, chapter, label)


@method("progress.pinClear")
def m_progress_pin_clear(params: dict) -> dict:
    key = str(params.get("key") or "")
    return svc.reader_mod.clear_pin(key)


@method("progress.pins")
def m_progress_pins(params: dict) -> list[dict]:
    """F-08：跨书固定页列表，补书名供「最近位置」面板展示。"""
    titles = _book_titles()
    out = []
    for pin in svc.reader_mod.pins_overview():
        item = dict(pin)
        item["title"] = titles.get(item.get("key"), "")
        out.append(item)
    return out


@method("stats.add")
def m_stats_add(params: dict) -> dict:
    """F-12：累加阅读时长/页数；心跳与结算共用，会话判定见 kindle/reader.py。"""
    key = str(params.get("key") or "")
    seconds = float(params.get("seconds") or 0)
    pages = int(params.get("pages") or 0)
    count_session = bool(params.get("countSession", True))
    session_seconds = params.get("sessionSeconds")
    return svc.reader_mod.add_reading_time(
        key, seconds, pages,
        count_session=count_session,
        session_seconds=None if session_seconds is None else float(session_seconds),
    )


@method("stats.get")
def m_stats_get(params: dict) -> dict:
    return svc.reader_mod.stats_of(str(params.get("key") or ""))


@method("stats.overview")
def m_stats_overview(params: dict) -> dict:
    """F-12：总时长/页数/会话 + 每日趋势 + 按本统计。"""
    titles = _book_titles()
    return svc.reader_mod.stats_overview(
        days=int(params.get("days") or 14),
        title_of=lambda k: titles.get(k, ""),
    )


@method("stats.pageDwell")
def m_stats_page_dwell(params: dict) -> dict:
    """F-11：累加单页停留时长，供 Book Map 热力着色。"""
    return svc.reader_mod.add_page_dwell(
        str(params.get("key") or ""),
        params.get("page", -1),
        float(params.get("seconds") or 0),
    )


@method("stats.pageDwellGet")
def m_stats_page_dwell_get(params: dict) -> dict:
    """F-11：取某本书每页停留时长（页序字符串 -> 秒）。"""
    return svc.reader_mod.page_dwell_of(str(params.get("key") or ""))


_DOC_CACHE: dict[str, tuple[float, object]] = {}


def _doc_for(key: str):
    """按 mtime 缓存 EpubDocument；解析大书要 1s 左右，迁移会连续命中。"""
    path = svc.reader_mod.resolve_path(key)
    if not path:
        raise ValueError("没找到这本书（可能已移走）")
    ext = os.path.splitext(path)[1].lower()
    if ext != ".epub":
        raise ValueError(f"旧进度迁移暂只支持 EPUB（当前 {ext or '未知'}）")
    mtime = os.path.getmtime(path)
    hit = _DOC_CACHE.get(key)
    if hit and hit[0] == mtime:
        return hit[1]
    doc = svc.book_document(key)
    _DOC_CACHE[key] = (mtime, doc)
    if len(_DOC_CACHE) > 4:
        _DOC_CACHE.pop(next(iter(_DOC_CACHE)))
    return doc


@method("progress.kbList")
def m_progress_kb_list(params: dict) -> list[dict]:
    """列出仍在使用旧 kb: 定位串的书。"""
    prog = svc.reader_mod.load_progress()
    shelf = {b.get("key"): b for b in svc.shelf()}
    out = []
    for key, rec in prog.items():
        loc = str((rec or {}).get("cfi") or "")
        if not loc.startswith("kb:"):
            continue
        b = shelf.get(key) or {}
        title = b.get("title") or ""
        ext = (b.get("ext") or "").lower()
        if not title or not ext:
            # 同一本书可能同时存在 inbox 副本与设备缓存，key 不一定在当前快照里
            path = svc.reader_mod.resolve_path(key) or ""
            if path:
                ext = ext or os.path.splitext(path)[1].lower()
                title = title or os.path.splitext(os.path.basename(path))[0]
        out.append({
            "key": key,
            "loc": loc,
            "title": title,
            "ext": ext,
            "percent": float((rec or {}).get("percent") or 0),
            "chapter": (rec or {}).get("chapter") or "",
        })
    return out


def _resolve_kb_locator(key: str, loc: str) -> dict:
    """kb:href:para:char → 正文片段（P0-f 单处实现，locator.resolve 与 progress.resolve 共用）。

    不直接算 CFI：epubdoc 的块索引与渲染后的 DOM 不一定一一对应，
    用文本片段搜索更稳，找不到时前端可降级到章节开头。
    """
    parsed = Chapter.parse_locator(loc)
    if not parsed:
        return {"ok": False, "reason": "not-kb-locator"}
    href, para, char = parsed

    try:
        doc = _doc_for(key)
    except Exception as exc:  # TXT/格式不支持：返回可判定的结果，而不是抛错
        return {"ok": False, "reason": "unsupported", "message": str(exc)}
    ci = next((i for i, c in enumerate(doc.chapters) if c.href == href), None)
    chapter = doc.chapters[ci] if ci is not None else None
    if chapter is None:
        base = os.path.basename(href)
        ci = next(
            (i for i, c in enumerate(doc.chapters)
             if os.path.basename(c.href) == base), None)
        chapter = doc.chapters[ci] if ci is not None else None
    if chapter is None:
        return {"ok": False, "reason": "href-not-found", "href": href}
    if not chapter.blocks:
        return {"ok": False, "reason": "empty-chapter", "href": href}

    para = max(0, min(para, len(chapter.blocks) - 1))
    text = str(chapter.blocks[para].get("text") or "")
    char = max(0, min(char, len(text)))
    snippet = text[char:char + 24].strip()
    if len(snippet) < 6:
        snippet = text[:24].strip()
    return {
        "ok": True,
        "ci": ci,
        "href": chapter.href,
        "chapter": chapter.title,
        "para": para,
        "char": char,
        "snippet": snippet,
        "block": text[:80],
        "total_blocks": len(chapter.blocks),
    }


def _resolve_percent(key: str, percent) -> dict:
    """F-21：无可用定位串时按百分比兜底到章节（两端共用）。"""
    try:
        pct = float(percent or 0)
    except (TypeError, ValueError):
        pct = 0.0
    if pct <= 0:
        return {"ok": False, "reason": "none"}
    try:
        doc = _doc_for(key)
    except Exception as exc:
        return {"ok": False, "reason": "unsupported", "message": str(exc)}
    found = doc.locate_by_percent(pct)
    if not found:
        return {"ok": False, "reason": "none"}
    ci, para, char = found
    ch = doc.chapters[ci]
    text = str(ch.blocks[para].get("text") or "") if ch.blocks else ""
    return {
        "ok": True, "reason": "percent", "ci": ci, "href": ch.href,
        "chapter": ch.title, "para": para, "char": char,
        "snippet": text[:24].strip(), "block": text[:80],
        "total_blocks": len(ch.blocks),
    }


@method("locator.resolve")
def m_locator_resolve(params: dict) -> dict:
    """F-21：跨端定位串统一解析入口。

    统一收口 kb:、epubcfi(...) 与百分比兜底三种来源，返回规范结构：
      format   —— kb / cfi / none
      native   —— 是否为本端格式（Tauri 侧 CFI 为 true，kb: 为 false）
      reason   —— native / spine / percent / none / 具体失败原因
      href/chapter/ci/para/char/snippet/block —— 供 DOM 定位与文案提示使用

    不直接迁移存量定位串：Tauri 侧拿 snippet 在渲染 DOM 里反推 CFI，
    Tk 侧拿 ci/para 定位块，双方各写各的格式。
    """
    key = str(params.get("key") or "")
    loc = str(params.get("loc") or "")
    fmt = locator_format(loc)
    if bool(params.get("legacy_kb_only")) or fmt == "kb":
        res = _resolve_kb_locator(key, loc)
        res.setdefault("reason", "native" if res.get("ok") else "failed")
        res.update({"format": fmt, "native": fmt == "kb"})
        return res

    if fmt == "cfi":
        try:
            doc = _doc_for(key)
        except Exception as exc:
            return {"ok": False, "format": "cfi", "native": True,
                    "reason": "unsupported", "message": str(exc)}
        found = doc.locate_by_cfi(loc)
        if found:
            ci, para, char = found
            ch = doc.chapters[ci]
            text = str(ch.blocks[para].get("text") or "") if ch.blocks else ""
            return {
                "ok": True, "format": "cfi", "native": True, "reason": "spine",
                "ci": ci, "href": ch.href, "chapter": ch.title,
                "para": para, "char": char, "snippet": text[:24].strip(),
                "block": text[:80], "total_blocks": len(ch.blocks), "cfi": loc,
            }
        # CFI 映射不到正文 → 有百分比就按百分比兜底，否则明确失败
        res = _resolve_percent(key, params.get("percent"))
        if not res.get("ok") and res.get("reason") != "unsupported":
            res["reason"] = "spine-miss"
        return {**res, "format": "cfi", "native": True}

    res = _resolve_percent(key, params.get("percent"))
    if not res.get("ok"):
        # 保留 P0-f 对非法串的 not-kb-locator 口径，避免静默变成空原因
        kb = _resolve_kb_locator(key, loc)
        res["reason"] = "none" if not loc else (kb.get("reason") or "none")
        res["message"] = kb.get("message") or res.get("message") or ""
    return {**res, "format": "none", "native": False}


@method("progress.resolve")
def m_progress_resolve(params: dict) -> dict:
    """兼容别名：P0-f 的 kb: 解析统一走 locator.resolve（保持原返回字段与 reason）。"""
    return m_locator_resolve({
        "key": str(params.get("key") or ""),
        "loc": str(params.get("loc") or ""),
        "legacy_kb_only": True,
    })


@method("book.ensure")
def m_book_ensure(params: dict) -> dict:
    """把 TXT/MOBI 变成 foliate 能读的 EPUB；path 只给 Rust 更新 kb:// 缓存。"""
    key = str(params.get("key") or "")
    path = svc.reader_mod.resolve_path(key)
    if not path:
        return {"ok": False, "error": "没找到这本书（可能已移走，请刷新书架）"}
    res = svc.reader_mod.ensure_readable(path)
    if not res.get("ok"):
        return {
            "ok": False,
            "error": res.get("error") or "转换失败",
            "need_calibre": bool(res.get("need_calibre")),
        }
    out = res["path"]
    return {
        "ok": True,
        "path": out,
        "converted": bool(res.get("converted")),
        "cached": bool(res.get("cached")),
        "reflowed": bool(res.get("reflowed")),
        "ext": os.path.splitext(out)[1].lower(),
    }


@method("bookmark.list")
def m_bookmark_list(params: dict) -> list[dict]:
    return svc.reader_mod.bookmarks_of(str(params.get("key") or ""))


@method("bookmark.add")
def m_bookmark_add(params: dict) -> dict:
    return svc.reader_mod.add_bookmark(
        str(params.get("key") or ""),
        cfi=str(params.get("cfi") or ""),
        href=str(params.get("href") or ""),
        chapter=str(params.get("chapter") or ""),
        excerpt=str(params.get("excerpt") or ""),
        note=str(params.get("note") or ""),
    )


@method("bookmark.remove")
def m_bookmark_remove(params: dict) -> dict:
    ok = svc.reader_mod.remove_bookmark(
        str(params.get("key") or ""), str(params.get("id") or ""))
    return {"ok": bool(ok)}


@method("annotation.list")
def m_annotation_list(params: dict) -> list[dict]:
    return svc.reader_mod.annots_of(str(params.get("key") or ""))


@method("annotation.add")
def m_annotation_add(params: dict) -> dict:
    return svc.reader_mod.add_annot(
        str(params.get("key") or ""),
        str(params.get("text") or ""),
        cfi=str(params.get("cfi") or ""),
        note=str(params.get("note") or ""),
        chapter=str(params.get("chapter") or ""),
        color=str(params.get("color") or ""),
        style=str(params.get("style") or "highlight"),
        pre=str(params.get("pre") or ""),
        post=str(params.get("post") or ""),
    )


@method("annotation.style")
def m_annotation_style(params: dict) -> dict:
    """只改高亮的颜色/样式（F-02），不动 id 与内容。"""
    return svc.reader_mod.update_annot_style(
        str(params.get("key") or ""),
        str(params.get("id") or ""),
        color=str(params.get("color") or ""),
        style=str(params.get("style") or "highlight"),
    )


@method("annotation.remove")
def m_annotation_remove(params: dict) -> dict:
    ok = svc.reader_mod.remove_annot(
        str(params.get("key") or ""), str(params.get("id") or ""))
    return {"ok": bool(ok)}


@method("overview")
def m_overview(params: dict) -> dict:
    data = svc.collect()
    st = svc.status()
    dev = data.get("device") or {}
    return {
        "device": {
            "connected": bool(data.get("device")),
            "label": dev.get("label") or dev.get("name") or dev.get("root") or "",
        },
        "shelf": len(svc.shelf()),
        "device_books": len(data["library"]["books"]),
        "highlights": data["highlights"]["stats"],
        "vocab": data["vocab"]["stats"],
        "calibre_ok": bool(data.get("calibre")),
        "tts": st.get("tts") or {},
    }


@method("highlights")
def m_highlights(params: dict) -> dict:
    data = svc.collect()
    h = data["highlights"]
    groups = []
    for g in (h.get("groups") or [])[:80]:
        items = g.get("items") or []
        groups.append({
            "title": g.get("title") or "",
            "author": g.get("author") or "",
            "count": len(items),
            "items": [
                {"text": (it.get("text") or "")[:400], "type": it.get("type") or "",
                 "chapter": it.get("chapter") or "", "at": it.get("at") or 0}
                for it in items[:20]
            ],
        })
    return {"stats": h.get("stats") or {}, "groups": groups}


@method("vocab")
def m_vocab(params: dict) -> dict:
    v = svc.collect()["vocab"]
    return {"stats": v.get("stats") or {}, "words": (v.get("words") or [])[:300]}


@method("inbox.list")
def m_inbox_list(params: dict) -> list[dict]:
    out = []
    for it in svc.inbox_list():
        name = it.get("name") or ""
        out.append({
            "name": name,
            "size": it.get("size") or 0,
            "modified": it.get("modified") or "",
            "ext": os.path.splitext(name)[1].lower(),
        })
    return out


@method("inbox.convert")
def m_inbox_convert(params: dict) -> dict:
    name = str(params.get("name") or "")
    path = svc.inbox_path(name)
    if not path:
        return {"ok": False, "error": "收件箱里没有这个文件"}
    try:
        res = svc.convert_file(path, str(params.get("direction") or "auto"))
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "out": os.path.basename(res.get("out") or ""),
        "bytes": res.get("bytes") or 0,
        "converted": res.get("converted") or 0,
        "note": res.get("note") or "",
    }


@method("inbox.import")
def m_inbox_import(params: dict) -> dict:
    """把用户选中的本地文件复制进 inbox（路径由 Rust 层给，前端拿不到绝对路径）。"""
    paths = params.get("paths") or []
    if not isinstance(paths, list):
        return {"ok": False, "error": "参数 paths 必须是列表"}
    try:
        made = svc.import_files([str(p) for p in paths])
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "added": len(made),
        "names": made,
        "note": "" if made else "没有可导入的文件（支持 EPUB/MOBI/AZW3/TXT/PDF/FB2/CBZ）",
    }


@method("calibre.state")
def m_calibre_state(params: dict) -> dict:
    st = svc.calibre_state()
    c = st.get("calibre") or {}
    return {
        "ok": bool(c.get("ok")),
        "version": c.get("version") or "",
        "installer_ready": bool((st.get("installer") or {}).get("ready")),
    }


@method("export.books")
def m_export_books(params: dict) -> dict:
    keys = [str(k) for k in (params.get("keys") or [])]
    data = svc.collect()
    by_key = {b.get("key"): b for b in data["library"]["books"]}
    files = [by_key[k].get("file") for k in keys
             if k in by_key and by_key[k].get("file")]
    if not files:
        return {"ok": False, "error": "没有可导出的书"}
    try:
        res = svc.books_export(
            files,
            mode=str(params.get("mode") or "copy"),
            target=str(params.get("target") or "azw3"),
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "count": len(res.get("results") or []),
        "out_dir": res.get("out_dir") or "",
    }


@method("export.annotations")
def m_export_annotations(params: dict) -> dict:
    """导出阅读器自产标注（annotations.json），base64 走 JSON Lines 协议。

    决策：超过 5MB 直接报错让用户分书导出，**不分片**——分片需要在前端
    拼字节，复杂度和出错面都远大于收益（单本几千条标注通常几百 KB）。
    """
    fmt = str(params.get("format") or "")
    if fmt not in ("md", "csv", "json"):
        return {"ok": False, "error": "不支持的导出格式"}
    try:
        name, data, mime = svc.export_local_annotations(fmt)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"导出标注失败：{exc}"}
    if not data:
        return {"ok": False, "error": "还没有自产标注，请先在阅读器中划词"}
    if len(data) > 5 * 1024 * 1024:
        return {"ok": False, "error": "标注过多，请分书导出"}
    return {
        "ok": True,
        "filename": name,
        "content_b64": base64.b64encode(data).decode("ascii"),
        "mime": mime,
    }


@method("free.state")
def m_free_state(params: dict) -> dict:
    st = svc.free_state()
    jobs = []
    for j in (st.get("jobs") or [])[:20]:
        jobs.append({
            "title": j.get("title") or j.get("name") or "",
            "status": j.get("status") or "",
            "percent": j.get("percent") or 0,
        })
    return {
        "active": st.get("active") or 0,
        "done": st.get("done") or 0,
        "failed": st.get("failed") or 0,
        "jobs": jobs,
    }


@method("deliver.state")
def m_deliver_state(params: dict) -> dict:
    """只返回投递能力，不下发设备/导出目录的绝对路径。"""
    dev = svc.dev_mod.find_kindle()
    st = svc.deliver_state()
    return {
        "device_ok": bool(dev),
        "calibre_ok": bool(st.get("calibre")),
        "calibre_version": st.get("calibre_version") or "",
        "inbox": len(svc.inbox_list()),
        "routes": ["native", "azw3", "koreader", "clean"],
    }


@method("deliver.inspect")
def m_deliver_inspect(params: dict) -> dict:
    names = [str(x) for x in (params.get("names") or [])]
    res = svc.inspect_inbox(names or None)
    reports = []
    for r in res.get("reports") or []:
        reports.append({
            "name": r.get("name") or "",
            "kind": r.get("kind") or "",
            "valid": bool(r.get("valid")),
            "issues": [i.get("msg") or "" for i in (r.get("issues") or [])][:5],
            "warnings": [
                (w.get("msg") if isinstance(w, dict) else str(w))
                for w in (r.get("warnings") or [])
            ][:5],
        })
    return {"reports": reports, "missing": res.get("missing") or []}


@method("deliver.run")
def m_deliver_run(params: dict) -> dict:
    names = [str(x) for x in (params.get("names") or [])]
    mode = str(params.get("mode") or "native")
    push = bool(params.get("push"))
    try:
        res = svc.deliver(names, mode, push)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    results = []
    for s in res.get("results") or []:
        results.append({
            "ok": bool(s.get("ok")),
            "name": os.path.basename(s.get("out") or s.get("path") or ""),
            "message": s.get("message") or "",
        })
    return {
        "ok": True,
        "mode": res.get("mode") or mode,
        "out_name": os.path.basename(res.get("out_dir") or ""),
        "results": results,
        "pushed": len(res.get("pushed") or []),
        "missing": res.get("missing") or [],
    }


@method("deliver.eml")
def m_deliver_eml(params: dict) -> dict:
    try:
        res = svc.make_eml(
            str(params.get("name") or ""),
            str(params.get("to") or ""),
            str(params.get("from") or ""),
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "name": res.get("name") or ""}


@method("deliver.smtp")
def m_deliver_smtp(params: dict) -> dict:
    """Send-to-Kindle 邮件投递。凭据可由前端传，也可由服务端环境变量兜底。"""
    try:
        res = svc.deliver_smtp(
            str(params.get("name") or ""),
            str(params.get("to") or ""),
            str(params.get("from") or ""),
            str(params.get("host") or ""),
            int(params.get("port") or 587),
            str(params.get("user") or ""),
            str(params.get("password") or ""),
            bool(params.get("use_tls", True)),
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "to": res.get("to") or "", "size": int(res.get("size") or 0)}


@method("tts.voices")
def m_tts_voices(params: dict) -> list[dict]:
    return svc.tts_voices()


@method("tts.synth")
def m_tts_synth(params: dict) -> dict:
    """合成 WAV 落到 tools/cache/tts/，返回文件名；Rust 的 tts:// 只读这个目录。"""
    text = str(params.get("text") or "")
    voice = params.get("voice") or None
    try:
        res = svc.tts_synth(text, voice)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    blob = res.get("bytes") or b""
    name = "tts-%d-%s.wav" % (
        int(time.time() * 1000),
        hashlib.sha1(blob[:4096]).hexdigest()[:8],
    )
    out_dir = os.path.join(ROOT, "tools", "cache", "tts")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, name), "wb") as f:
        f.write(blob)
    return {
        "ok": True,
        "name": name,
        "duration": res.get("duration") or 0,
        "sr": res.get("sr") or 0,
        "voice": res.get("voice") or "",
        "bytes": len(blob),
    }


@method("free.search")
def m_free_search(params: dict) -> dict:
    try:
        r = svc.free_search(
            str(params.get("q") or ""),
            str(params.get("source") or "all"),
            str(params.get("lang") or ""),
            int(params.get("page") or 1),
        )
    except Exception as exc:  # noqa: BLE001
        return {"items": [], "count": 0, "errors": [str(exc)], "hint": ""}
    items = []
    for it in (r.get("items") or [])[:40]:
        files = []
        for f in (it.get("files") or [])[:3]:
            files.append({
                "label": f.get("label") or "",
                "ext": f.get("ext") or "",
                "native": bool(f.get("native")),
                "url": f.get("url") or "",
                "classic": bool(f.get("classic")),
            })
        items.append({
            "id": it.get("id") or "",
            "title": it.get("title") or "",
            "author": it.get("author") or "",
            "source": it.get("source") or "",
            "source_name": it.get("source_name") or "",
            "downloads": it.get("downloads") or 0,
            "files": files,
        })
    return {
        "items": items,
        "count": r.get("count") or len(items),
        "errors": (r.get("errors") or [])[:6],
        "hint": r.get("hint") or "",
    }


@method("free.enqueue")
def m_free_enqueue(params: dict) -> dict:
    items = params.get("items") or []
    try:
        res = svc.free_enqueue(items)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "added": res.get("added") or 0,
        "skipped": res.get("skipped") or 0,
    }


@method("classics.build")
def m_classics_build(params: dict) -> dict:
    try:
        res = svc.classics_build(
            str(params.get("id") or ""),
            str(params.get("target") or "azw3"),
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    return {
        "ok": bool(res.get("ok")),
        "title": res.get("title") or "",
        "chapters": res.get("chapters") or 0,
        "note": res.get("note") or "",
        "name": os.path.basename(res.get("out") or ""),
    }


def _count_json(path: str) -> int:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return len(data) if isinstance(data, (dict, list)) else 0
    except Exception:  # noqa: BLE001
        return 0


def _migrate_stats(root: str) -> dict:
    inbox = os.path.join(root, "inbox")
    books = 0
    if os.path.isdir(inbox):
        books = sum(1 for n in os.listdir(inbox)
                    if os.path.isfile(os.path.join(inbox, n)))
    bs = os.path.join(root, "bookshelf")
    return {
        "path": root,
        "books": books,
        "progress": _count_json(os.path.join(bs, "progress.json")),
        "bookmarks": _count_json(os.path.join(bs, "bookmarks.json")),
        "annotations": _count_json(os.path.join(bs, "annotations.json")),
    }


def _candidate_roots():
    """旧版数据目录候选：环境变量优先，其余是常见安装/解压位置。"""
    raw = []
    env = os.environ.get("KB_OLD_DATA")
    if env:
        raw.append(env)
    home = os.path.expanduser("~")
    raw += [
        os.path.join(home, "kindle-bridge"),
        os.path.join(home, "Documents", "kindle-bridge"),
        "D:/WorkBuddy/kindle-bridge",
        "C:/kindle-bridge",
    ]
    seen = set()
    for p in raw:
        rp = os.path.realpath(p)
        if rp not in seen and os.path.isdir(rp):
            seen.add(rp)
            yield rp


@method("migrate.status")
def m_migrate_status(params: dict) -> dict:
    target_dir = os.path.realpath(svc.DATA_DIR)
    candidates = []
    seen = set()
    for root in _candidate_roots():
        rp = os.path.realpath(root)
        if rp == target_dir or rp in seen:
            continue
        seen.add(rp)
        st = _migrate_stats(root)
        if st["books"] or st["progress"]:
            candidates.append(st)
    marker = os.path.join(svc.DATA_DIR, ".migrated")
    return {
        "target": _migrate_stats(svc.DATA_DIR),
        "candidates": candidates,
        "migrated": os.path.isfile(marker),
    }


def _merge_dict(src: dict, dst: dict) -> dict:
    """目标优先，源补缺。"""
    out = dict(src or {})
    out.update(dst or {})
    return out


def _merge_lists(src: dict, dst: dict) -> dict:
    """书签/笔记按 id 去重，目标优先。"""
    out: dict = {}
    for key in set(src or {}) | set(dst or {}):
        a = (src or {}).get(key) or []
        b = (dst or {}).get(key) or []
        ids = {x.get("id") for x in b if isinstance(x, dict)}
        out[key] = list(b) + [
            x for x in a
            if not (isinstance(x, dict) and x.get("id") in ids)
        ]
    return out


def _copy_inbox(src_root: str, dst_root: str) -> int:
    s_inbox = os.path.join(src_root, "inbox")
    d_inbox = os.path.join(dst_root, "inbox")
    if not os.path.isdir(s_inbox):
        return 0
    os.makedirs(d_inbox, exist_ok=True)
    copied = 0
    for name in os.listdir(s_inbox):
        sp = os.path.join(s_inbox, name)
        if not os.path.isfile(sp):
            continue
        target = os.path.join(d_inbox, name)
        if os.path.exists(target):
            base, ext = os.path.splitext(name)
            n = 2
            while os.path.exists(target):
                target = os.path.join(d_inbox, f"{base} ({n}){ext}")
                n += 1
        shutil.copy2(sp, target)
        copied += 1
    return copied


@method("migrate.run")
def m_migrate_run(params: dict) -> dict:
    src = os.path.abspath(str(params.get("source") or ""))
    dst = os.path.abspath(svc.DATA_DIR)
    if not src or not os.path.isdir(src):
        return {"ok": False, "error": "源目录不存在"}
    if os.path.realpath(src) == os.path.realpath(dst):
        return {"ok": False, "error": "源目录和目标目录相同"}
    stats = _migrate_stats(src)
    if not stats["books"] and not stats["progress"]:
        return {"ok": False, "error": "源目录里没有可迁移的书或进度"}

    try:
        copied = _copy_inbox(src, dst)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"复制书籍失败：{exc}"}

    merged = {"progress": 0, "bookmarks": 0, "annotations": 0}
    s_bs = os.path.join(src, "bookshelf")
    d_bs = os.path.join(dst, "bookshelf")
    os.makedirs(d_bs, exist_ok=True)

    plans = [
        ("progress.json", "dict", "progress"),
        ("reading-stats.json", "dict", None),
        ("desktop-prefs.json", "dict", None),
        ("bookmarks.json", "lists", "bookmarks"),
        ("annotations.json", "lists", "annotations"),
    ]
    for name, mode, counter in plans:
        sp = os.path.join(s_bs, name)
        if not os.path.isfile(sp):
            continue
        try:
            with open(sp, encoding="utf-8") as f:
                src_data = json.load(f)
        except Exception:  # noqa: BLE001
            continue
        dp = os.path.join(d_bs, name)
        dst_data = {}
        if os.path.isfile(dp):
            try:
                with open(dp, encoding="utf-8") as f:
                    dst_data = json.load(f) or {}
            except Exception:  # noqa: BLE001
                dst_data = {}
        if not isinstance(src_data, dict):
            continue
        merged_data = (
            _merge_dict(src_data, dst_data if isinstance(dst_data, dict) else {})
            if mode == "dict"
            else _merge_lists(src_data, dst_data if isinstance(dst_data, dict) else {})
        )
        tmp = dp + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(merged_data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, dp)
        if counter:
            merged[counter] = sum(
                (len(v) if isinstance(v, list) else 1)
                for v in merged_data.values()
            )

    # 元信息缓存可直接搬（读不到会重建）
    s_meta = os.path.join(s_bs, "meta-cache.json")
    if os.path.isfile(s_meta):
        try:
            shutil.copy2(s_meta, os.path.join(d_bs, "meta-cache.json"))
        except Exception:  # noqa: BLE001
            pass

    marker = os.path.join(dst, ".migrated")
    with open(marker, "w", encoding="utf-8") as f:
        json.dump({"source": src, "at": int(time.time()), "copied": copied,
                   **merged}, f, ensure_ascii=False)

    return {"ok": True, "copied": copied, **merged, "source": src}


@method("dict.lookup")
def m_dict_lookup(params: dict) -> dict:
    word = str(params.get("word") or "").strip()
    if not word:
        return {"word": "", "entries": []}
    return svc.dict_lookup(word)


@method("plugins.list")
def m_plugins_list(params: dict) -> dict:
    """F-14：面板数据（对外扩展点注册表 + 总开关 + 用户插件 + 内置能力）。"""
    from desktop import plugins as plugins_mod

    return plugins_mod.public_view()


@method("plugins.gateSet")
def m_plugins_gate_set(params: dict) -> dict:
    """F-14：显式开启/关闭用户插件总开关（默认关闭）。"""
    from desktop import plugins as plugins_mod

    return plugins_mod.set_gate(bool(params.get("enabled")))


@method("plugins.setEnabled")
def m_plugins_set_enabled(params: dict) -> dict:
    """F-14：启停单个用户插件；受总开关与公开扩展点约束。"""
    from desktop import plugins as plugins_mod

    return plugins_mod.public_set_enabled(
        str(params.get("id") or ""), bool(params.get("enabled")))


def _respond(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    svc.ensure_dirs()
    # 装用户插件（声明式 JSON manifest，不执行插件代码）。
    # F-14 零云底线：总开关默认关闭，用户显式开启后才 bootstrap；
    # 必须在此之前完成：dictdata 扩展点会替换查词词表，freebooks 扩展点会注入
    # 书源，theme/convert 扩展点在首个业务调用时读取——漏调会让插件静默不生效。
    # 失败已隔离，不影响 sidecar 启动。
    try:
        from desktop import plugins as plugins_mod
        if plugins_mod.gate_state():
            plugins_mod.bootstrap()
    except Exception:  # noqa: BLE001 - 插件失败不能拖垮 sidecar
        traceback.print_exc(file=sys.stderr)
    # 启动即告诉 Rust 就绪；前端不必等第一次业务调用
    _respond({"event": "ready", "data": {"version": VERSION}})
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        rid = None
        try:
            req = json.loads(line)
            rid = req.get("id")
            method = str(req.get("method") or "")
            params = req.get("params") or {}
            fn = METHODS.get(method)
            if fn is None:
                raise KeyError(f"unknown method: {method}")
            result = fn(params)
            _respond({"id": rid, "ok": True, "result": result})
        except Exception as exc:  # noqa: BLE001 - 单个请求失败不能拖垮 sidecar
            traceback.print_exc(file=sys.stderr)
            _respond({
                "id": rid,
                "ok": False,
                "error": {"code": type(exc).__name__, "message": str(exc)},
            })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
