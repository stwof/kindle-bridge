# -*- coding: utf-8 -*-
"""桌面版业务适配层。

把原来 app.py 里散落在 HTTP 路由中的业务调用收拢成普通 Python 函数。
这里没有任何 HTTP、CSRF、静态文件、浏览器跳转概念；数据落盘仍沿用
kindle/ 原有模块，保证旧书库、进度、标注、书签完全兼容。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time

from kindle import (audiobook as audio_mod, calibre as cal_mod, classics as cls_mod,
                    clippings as clip_mod, convert as conv_mod, deliver as deliv_mod,
                    device as dev_mod, dictdata as dictdata_mod, epub as epub_mod,
                    exporter as exp_mod, freebooks as free_mod, library as lib_mod,
                    paths as paths_mod, reader as reader_mod, tts as tts_mod,
                    vocab as vocab_mod, zhconv_file as zcf_mod)

from . import manual_books as manual_mod
from . import store as store_mod
from .epubdoc import EpubDocument

DATA_DIR = paths_mod.data_dir()
OUT_DIR = os.path.join(DATA_DIR, "export")
INBOX_DIR = os.path.join(DATA_DIR, "inbox")
INBOX_EXTS = (".epub", ".mobi", ".azw", ".azw3", ".prc",
              ".txt", ".text", ".md", ".pdf", ".fb2", ".fbz", ".cbz")

_CACHE: dict = {"at": 0.0, "data": None, "device": None}
_LOCK = threading.Lock()
_TTL = 20


def ensure_dirs() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(INBOX_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# 汇总数据（与旧版 collect() 完全一致的口径）
# ---------------------------------------------------------------------------
def _enrich_library_authors(books: list[dict], vocab_books: list[dict]) -> None:
    for b in books:
        if b.get("author"):
            continue
        t = (b.get("title") or "").strip()
        for vb in vocab_books:
            vt = (vb.get("title") or "").strip()
            if vt and (vt.startswith(t[:10]) or t.startswith(vt[:10])) and vb.get("authors"):
                b["author"] = vb["authors"]
                break


def _enrich_authors(groups: list[dict], device, vocab_books: list[dict]) -> list[dict]:
    meta = lib_mod.load_calibre_metadata(device.root)
    lookup = {}
    for stem, info in meta.items():
        t = info.get("title", "")
        if t:
            lookup[t] = info.get("author", "")
    for b in vocab_books or []:
        t = (b.get("title") or "").strip()
        if t and b.get("authors"):
            lookup.setdefault(t, b["authors"])
    for g in groups:
        if g.get("author"):
            continue
        title = g["title"].strip()
        if title in lookup and lookup[title]:
            g["author"] = lookup[title]
            continue
        for t, a in lookup.items():
            if not a:
                continue
            if t.startswith(title[:12]) or title.startswith(t[:12]):
                g["author"] = a
                break
    return groups


def collect(force: bool = False) -> dict:
    with _LOCK:
        if not force and _CACHE["data"] and time.time() - _CACHE["at"] < _TTL:
            return _CACHE["data"]
        device = dev_mod.find_kindle()
        result: dict = {
            "device": device.to_dict() if device else None,
            "calibre": conv_mod.find_ebook_convert() or "",
            "library": {"books": [], "orphans": []},
            "highlights": {"groups": [], "stats": {"total": 0, "books": 0, "types": {}}},
            "vocab": {"words": [], "stats": {"total": 0, "zh": 0, "en": 0, "lookups": 0}},
        }
        if device:
            result["library"] = lib_mod.scan_library(device)
            vocab_raw = (vocab_mod.read_vocab(device.vocab_db)
                         if os.path.isfile(device.vocab_db)
                         else {"words": [], "books": [], "stats": {"total": 0, "zh": 0, "en": 0, "lookups": 0}})
            _enrich_library_authors(result["library"]["books"], vocab_raw["books"])
            if os.path.isfile(device.clippings):
                clips = clip_mod.parse_clippings(device.clippings)
                groups = clip_mod.group_by_book(clips)
                groups = _enrich_authors(groups, device, vocab_raw["books"])
                types: dict[str, int] = {}
                for c in clips:
                    types[c.type] = types.get(c.type, 0) + 1
                result["highlights"] = {
                    "groups": groups,
                    "stats": {"total": len(clips), "books": len(groups), "types": types},
                }
            result["vocab"] = {"words": vocab_raw["words"], "stats": vocab_raw["stats"]}
        _CACHE.update({"at": time.time(), "data": result, "device": device})
        return result


def invalidate_cache() -> None:
    with _LOCK:
        _CACHE["at"] = 0.0


def status(force: bool = False) -> dict:
    data = collect(force)
    try:
        tts_ok = tts_mod.available()
        tts_detail = tts_mod.availability_detail()
    except Exception:
        tts_ok, tts_detail = False, "检测语音引擎时出错"
    return {
        "device": data["device"],
        "calibre": data["calibre"],
        "highlights": data["highlights"]["stats"],
        "vocab": data["vocab"]["stats"],
        "books": len(data["library"]["books"]),
        "tts": {"available": tts_ok, "detail": tts_detail},
        "audiobook": audio_mod.state(force=force) if force else audio_mod.state(),
    }


# ---------------------------------------------------------------------------
# 阅读器
# ---------------------------------------------------------------------------
def shelf(force: bool = False) -> list[dict]:
    """书架列表走快照缓存；再并入从界面录入的书目。

    界面录入的书不会写进扫描目录约定之外的地方 —— 有文件的复制进 inbox，
    没文件的只留书目记录。两者都在这里合并，页面拿到的是同一份视图。
    """
    scanned = store_mod.shelf_store().get(force=force)
    return manual_mod.merge(scanned)


def invalidate_shelf() -> None:
    store_mod.shelf_store().invalidate()


def add_manual_book(info: dict) -> dict:
    """从产品界面直接录入一本书，立即落盘并让书架可见。

    ``info`` 可含：title（必填）、author、format、note、file_path（可选）。
    传了 file_path 就复制进 inbox 并建立可阅读的关联；没传则先建书目。
    """
    title = str(info.get("title") or "").strip()[:120]
    if not title:
        raise ValueError("请填写书名")
    author = str(info.get("author") or "").strip()[:120]
    fmt = str(info.get("format") or "epub").lower().lstrip(".")
    if fmt not in ("epub", "txt", "mobi", "azw", "azw3", "prc"):
        fmt = "epub"
    note = str(info.get("note") or "").strip()[:300]
    src = str(info.get("file_path") or "").strip()

    file_key = ""
    if src:
        if not os.path.isfile(src):
            raise ValueError("所选文件不存在，请重新选择")
        ensure_dirs()
        from kindle.epub import safe_filename
        suffix = os.path.splitext(src)[1].lower() or ("." + fmt)
        target = os.path.join(
            INBOX_DIR, f"{safe_filename(title, 48)}-{int(time.time() * 1000) % 100000}{suffix}")
        shutil.copy2(src, target)
        file_key = reader_mod.key_for(target)

    key = file_key or manual_mod.new_key(title, author)
    record = {
        "key": key,
        "file_key": file_key,
        "title": title,
        "author": author,
        "format": fmt,
        "note": note,
        "source": "界面录入",
        "created": time.time(),
    }
    manual_mod.add(record)
    invalidate_shelf()
    return record


def remove_manual_book(key: str) -> None:
    """删除界面录入的书目记录（不动已复制进 inbox 的文件）。"""
    records = [r for r in manual_mod.load() if r.get("key") != key]
    manual_mod.save(records)
    invalidate_shelf()


def book_meta(key: str) -> dict:
    path = reader_mod.resolve_path(key)
    if not path:
        if manual_mod.find(key):
            raise ValueError("这本书只有书目信息，请先补充正文文件")
        raise ValueError("没找到这本书（可能已移走，请先刷新书架）")
    m = reader_mod.meta(path)
    ext = os.path.splitext(path)[1].lower()
    out = {
        "key": key, "path": path, "title": m["title"], "author": m["author"],
        "drm": m["drm"], "ext": ext, "needs_convert": ext != ".epub",
        "last": reader_mod.load_progress().get(key) or {},
        "annotations": reader_mod.annots_of(key),
        "bookmarks": reader_mod.bookmarks_of(key),
    }
    if ext not in (".epub", ".txt", ".text", ".md"):
        out["converter"] = bool(conv_mod.find_ebook_convert())
    if m["drm"]:
        out["warning"] = "这本书带 DRM，本工具不做任何破解，可能无法读出正文。"
    return out


def book_document(key: str) -> EpubDocument:
    """打开书并解析成桌面排版用的文档；TXT/MOBI 自动走原有转换链。"""
    path = reader_mod.resolve_path(key)
    if not path:
        rec = manual_mod.find(key)
        if rec:
            raise ValueError("这本书只录入了书目信息，还没有正文文件。请点「添加书籍」补充 EPUB/TXT 文件。")
        raise ValueError("没找到这本书（可能已移走，请先刷新书架）")
    ready = reader_mod.ensure_readable(path)
    if not ready.get("ok"):
        raise ValueError(ready.get("error") or "无法准备这本书")
    return EpubDocument(ready["path"])


def book_cover(key: str):
    path = reader_mod.resolve_path(key)
    if not path:
        return None
    return reader_mod.cover_cached(path, key)


def save_progress(key: str, percent: float, loc: str, chapter: str) -> dict:
    return reader_mod.save_progress(key, percent=percent, cfi=loc, chapter=chapter)


def reading_stats(key: str) -> dict:
    return reader_mod.stats_of(key)


def add_reading_time(key: str, seconds: float, pages: int = 0) -> dict:
    return reader_mod.add_reading_time(key, seconds, pages)


def add_bookmark(key: str, loc: str, href: str, chapter: str, excerpt: str) -> dict:
    return reader_mod.add_bookmark(key, cfi=loc, href=href, chapter=chapter, excerpt=excerpt)


def remove_bookmark(key: str, bid: str) -> bool:
    return reader_mod.remove_bookmark(key, bid)


def add_annotation(key: str, text: str, loc: str, chapter: str,
                   color: str = "", style: str = "highlight") -> dict:
    return reader_mod.add_annot(key, text, cfi=loc, chapter=chapter,
                                color=color, style=style)


def update_annotation_style(key: str, annot_id: str, color: str = "",
                            style: str = "highlight") -> dict:
    """只改高亮的颜色/样式，不动 id 与内容。"""
    return reader_mod.update_annot_style(key, annot_id, color=color, style=style)


def dict_lookup(word: str) -> dict:
    return dictdata_mod.lookup(word)


def dict_suggest(word: str, limit: int = 8) -> list[str]:
    return dictdata_mod.suggest(word, limit)


def dict_segment(text: str, index: int = 0) -> str:
    return dictdata_mod.segment(text, index)


def dict_stats() -> dict:
    return dictdata_mod.stats()


def dict_warmup() -> dict:
    """后台预热词库索引，避免第一次划词时卡一下。"""
    return dictdata_mod.warmup()


DICT_FAV_PATH = os.path.join(DATA_DIR, "bookshelf", "dict-favorites.json")


def dict_favorites() -> list[dict]:
    try:
        with open(DICT_FAV_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def dict_favorite(word: str, entry: dict | None = None) -> list[dict]:
    """收藏/取消收藏一个词，返回最新列表。幂等，按词去重。"""
    w = (word or "").strip()
    if not w:
        return dict_favorites()
    items = dict_favorites()
    found = next((x for x in items if x.get("word") == w), None)
    if found:
        items = [x for x in items if x.get("word") != w]
    else:
        item = {"word": w}
        for key in ("phonetic", "definition", "source"):
            if entry and entry.get(key):
                item[key] = entry[key]
        item["ts"] = time.strftime("%Y-%m-%d %H:%M:%S")
        items.insert(0, item)
    os.makedirs(os.path.dirname(DICT_FAV_PATH), exist_ok=True)
    tmp = DICT_FAV_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items[:500], f, ensure_ascii=False, indent=2)
    os.replace(tmp, DICT_FAV_PATH)
    return items[:500]


# ---------------------------------------------------------------------------
# 朗读 / 有声书
# ---------------------------------------------------------------------------
def tts_voices() -> list[dict]:
    return tts_mod.list_voices()


def tts_synth(text: str, voice: str | None = None) -> dict:
    text = (text or "").strip()
    if not text:
        raise ValueError("没有可朗读的文字")
    if len(text) > 20000:
        raise ValueError("单次文字过长（上限 20000 字），请分段")
    if not tts_mod.available():
        raise ValueError(tts_mod.availability_detail() or "未安装 Coqui TTS")
    try:
        return tts_mod.synth(text, voice=voice)
    except tts_mod.TTSSError as ex:
        raise ValueError(str(ex)) from ex


def audiobook_state(force: bool = False) -> dict:
    return audio_mod.state(force=force)


def audiobook_start(key: str, lang: str = "zh", engine: str = "") -> dict:
    path = reader_mod.resolve_path(key)
    if not path:
        return {"ok": False, "error": "没找到这本书，请先刷新书架"}
    if not audio_mod.exe_path():
        return {"ok": False, "error": audio_mod.install_hint().get("hint") or "未检测到 ebook2audiobook"}
    meta = reader_mod.meta(path)
    return audio_mod.start_convert(path, lang=lang, engine=engine,
                                   shown=meta.get("title") or os.path.basename(path))


def audiobook_cancel() -> dict:
    return audio_mod.cancel_convert()


# ---------------------------------------------------------------------------
# 收书 / 投递 / 转换 / Calibre
# ---------------------------------------------------------------------------
def inbox_list() -> list[dict]:
    ensure_dirs()
    items = []
    for name in sorted(os.listdir(INBOX_DIR)):
        if not name.lower().endswith(INBOX_EXTS):
            continue
        full = os.path.join(INBOX_DIR, name)
        if not os.path.isfile(full):
            continue
        st = os.stat(full)
        items.append({"name": name, "path": full, "size": st.st_size,
                      "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))})
    return items


def inbox_path(name: str) -> str | None:
    if not name or os.path.basename(name) != name or ":" in name or "/" in name or "\\" in name:
        return None
    full = os.path.realpath(os.path.join(INBOX_DIR, name))
    root = os.path.realpath(INBOX_DIR)
    if os.path.commonpath([full, root]) != root:
        return None
    return full


def import_files(paths: list[str]) -> list[str]:
    ensure_dirs()
    made = []
    for src in paths:
        name = epub_mod.safe_filename(os.path.basename(src), 120)
        if not name.lower().endswith(INBOX_EXTS):
            continue
        target = os.path.join(INBOX_DIR, name)
        base, ext = os.path.splitext(name)
        n = 2
        while os.path.exists(target):
            target = os.path.join(INBOX_DIR, f"{base} ({n}){ext}")
            n += 1
        shutil.copy2(src, target)
        made.append(os.path.basename(target))
    if made:
        invalidate_shelf()          # 新书进来了，书架快照立刻失效
    return made


def deliver_state() -> dict:
    ensure_dirs()
    dev = dev_mod.find_kindle()
    info = deliv_mod.route_info(dev.documents if dev else "")
    info["device_documents"] = dev.documents if dev else ""
    info["inbox"] = INBOX_DIR
    info["out"] = {
        "kindle": os.path.join(OUT_DIR, "kindle-books"),
        "send": os.path.join(OUT_DIR, "SendToKindle"),
        "koreader": os.path.join(OUT_DIR, "KOReader书库"),
    }
    return info


def inspect_inbox(names: list[str] | None = None) -> dict:
    items = inbox_list()
    selected = names or [i["name"] for i in items]
    reports, missing = [], []
    for name in selected:
        p = inbox_path(name)
        if not p or not os.path.isfile(p):
            missing.append(name)
            continue
        try:
            reports.append(deliv_mod.inspect_any(p))
        except Exception as ex:
            reports.append({"path": p, "name": name, "kind": "unknown", "valid": False,
                            "issues": [{"msg": f"解析异常：{ex}", "fix": ""}],
                            "warnings": [], "notes": []})
    return {"reports": reports, "missing": missing}


def deliver(names: list[str], mode: str, push: bool = False) -> dict:
    state = deliver_state()
    paths, missing = [], []
    for name in names:
        p = inbox_path(name)
        (paths if p and os.path.isfile(p) else missing).append(p or name)
    if not paths:
        raise ValueError("「收书」文件夹里还没有选中的书")
    documents = state.get("device_documents") or ""
    if mode == "azw3":
        out_dir = state["out"]["kindle"]
        steps = deliv_mod.to_azw3(paths, out_dir, state.get("calibre") or "")
    elif mode == "koreader":
        out_dir = state["out"]["koreader"]
        steps = deliv_mod.stage_koreader(paths, out_dir)
    elif mode == "native":
        out_dir = state["out"]["kindle"]
        steps = deliv_mod.push_native(paths, documents, out_dir)
        push = False
        if documents and os.path.isdir(documents):
            out_dir = documents
    elif mode == "clean":
        out_dir = state["out"]["send"]
        steps = deliv_mod.clean_epubs(paths, out_dir)
    else:
        raise ValueError("未知的投递路线")
    pushed = []
    if push:
        made = [s.out for s in steps if s.ok and s.out]
        pushed = [s.to_dict() for s in deliv_mod.push_to_device(made, documents)]
    return {"mode": mode, "out_dir": out_dir,
            "results": [s.to_dict() for s in steps], "pushed": pushed, "missing": missing}


def make_eml(name: str, to_addr: str = "", from_addr: str = "") -> dict:
    p = inbox_path(name)
    if not p or not os.path.isfile(p):
        raise ValueError("文件不在「收书」文件夹里")
    if not p.lower().endswith(".epub"):
        raise ValueError("Send to Kindle 只收 EPUB；MOBI 家族直接拷进设备即可")
    out_dir = os.path.join(OUT_DIR, "SendToKindle")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, os.path.splitext(os.path.basename(p))[0] + ".eml")
    with open(out, "wb") as f:
        f.write(epub_mod.make_eml(p, to_addr, from_addr))
    return {"out": out, "name": os.path.basename(out)}


def deliver_smtp(name: str, to_addr: str, from_addr: str = "",
                 smtp_host: str = "", smtp_port: int = 587,
                 username: str = "", password: str = "",
                 use_tls: bool = True) -> dict:
    """Send-to-Kindle 邮件投递。凭据可省略——由环境变量兜底。

    环境变量：KB_SMTP_HOST / KB_SMTP_PORT / KB_SMTP_USER / KB_SMTP_PASSWORD /
    KB_SMTP_FROM。前端只在首次配置时填，之后留空即可复用本机设置。
    """
    from kindle import mailer

    host = smtp_host or os.environ.get("KB_SMTP_HOST", "")
    port = int(smtp_port or os.environ.get("KB_SMTP_PORT", "587") or 587)
    user = username or os.environ.get("KB_SMTP_USER", "")
    pwd = password or os.environ.get("KB_SMTP_PASSWORD", "")
    sender = from_addr or os.environ.get("KB_SMTP_FROM", "")
    p = inbox_path(name)
    if not p or not os.path.isfile(p):
        raise ValueError("文件不在「收书」文件夹里")
    if not p.lower().endswith(".epub"):
        raise ValueError("Send to Kindle 只收 EPUB；MOBI 家族直接拷进设备即可")
    return mailer.send(
        p, to_addr, sender or user, host, port, user, pwd, use_tls=use_tls,
    )


def remove_inbox(names: list[str]) -> int:
    removed = 0
    for name in names:
        p = inbox_path(name)
        if p and os.path.isfile(p):
            try:
                os.remove(p)
                removed += 1
            except OSError:
                pass
    if removed:
        invalidate_shelf()
    return removed


def convert_file(src: str, direction: str = "auto", also_inbox: bool = False) -> dict:
    d = (direction or "auto").strip().lower()
    if d not in ("auto", "simplified", "traditional", "简体", "繁体", "simp", "trad"):
        d = "auto"
    tmp = os.path.join(OUT_DIR, "traditional")
    os.makedirs(tmp, exist_ok=True)
    base, ext = os.path.splitext(epub_mod.safe_filename(os.path.basename(src), 110))
    out = os.path.join(tmp, f"{base}.conv{ext}")
    res = zcf_mod.zhconv_file(src, out, d)
    if not res.get("ok"):
        raise ValueError(res.get("error") or "转换失败")
    inbox_name = None
    if also_inbox:
        ensure_dirs()
        target = os.path.join(INBOX_DIR, f"{base}{ext}")
        n = 2
        while os.path.exists(target):
            target = os.path.join(INBOX_DIR, f"{base} ({n}){ext}")
            n += 1
        shutil.copy2(out, target)
        inbox_name = os.path.basename(target)
    meta = {k: v for k, v in res.items() if k != "out"}
    meta.update({"out": out, "inbox_name": inbox_name})
    if inbox_name:
        invalidate_shelf()
    return meta


def calibre_state(force: bool = False) -> dict:
    return cal_mod.state(force=force)


def calibre_download(force: bool = False) -> dict:
    return cal_mod.start_download(force=force)


def calibre_cancel() -> dict:
    return cal_mod.cancel_download()


def calibre_reveal() -> dict:
    return cal_mod.reveal_installer()


def calibre_run() -> dict:
    return cal_mod.run_installer()


def books_export(files: list[str], mode: str = "copy", target: str = "azw3") -> dict:
    data = collect()
    wanted = set(files)
    books = [b for b in data["library"]["books"] if not wanted or b["file"] in wanted]
    if not books:
        raise ValueError("没有选中任何书籍")
    out_dir = os.path.join(OUT_DIR, "wechat-read")
    results = (conv_mod.convert_books(books, target, out_dir) if mode == "convert"
               else conv_mod.export_for_wechat(books, out_dir))
    return {"out_dir": out_dir, "results": [r.to_dict() for r in results]}


def export_local_annotations(fmt: str) -> tuple[str, bytes, str]:
    """导出 Tauri 阅读器自产标注（annotations.json），与设备 clippings 完全隔离。

    Tk 版和 sidecar 的 export.annotations 都走这里 → 两端字节一致。
    """
    groups: list[dict] = []
    for key in reader_mod.load_annots():
        items = reader_mod.annots_of(key)
        path = reader_mod.resolve_path(key)
        info = reader_mod.meta(path) if path else {}
        groups.append({
            "title": info.get("title") or key,
            "author": info.get("author") or "",
            "items": items,
        })
    # 一条都没有时返回空 bytes：sidecar 靠它给出「先去划词」提示，而不是
    # 导出一个只有标题的空文件（验收 5）。
    if not any(g.get("items") for g in groups):
        return ("", b"", "")
    return exp_mod.build_export(f"local-annotations-{fmt}", groups, [], {})


def export_data(kind: str, data: dict | None = None) -> tuple[str, bytes, str]:
    # F-03：自产标注来自 annotations.json，不经过 collect()（后者只有设备 clippings）
    if kind.startswith("local-annotations-"):
        return export_local_annotations(kind.rsplit("-", 1)[-1])
    data = data or collect()
    return exp_mod.build_export(
        kind, data["highlights"]["groups"], data["vocab"]["words"], data["device"])


# ---------------------------------------------------------------------------
# 公版书 / 中文经典
# ---------------------------------------------------------------------------
def free_search(q: str = "", source: str = "all", lang: str = "", page: int = 1) -> dict:
    data = free_mod.search(q, source, lang, max(1, int(page or 1)))
    data["sources"] = free_mod.SOURCES
    data["langs"] = free_mod.LANGS
    data["inbox"] = free_mod.INBOX_DIR
    return data


def free_enqueue(items: list[dict]) -> dict:
    return free_mod.enqueue(items or [])


def free_cancel(job_id: str = "") -> dict:
    return free_mod.cancel(job_id)


def free_retry(job_id: str = "") -> dict:
    return free_mod.retry(job_id)


def free_clear() -> dict:
    return free_mod.clear_finished()


def free_state() -> dict:
    return free_mod.state()


def classics_status() -> dict:
    return cls_mod.status()


def classics_search(q: str = "", page: int = 1) -> dict:
    return cls_mod.search(q, page)


def classics_build(book_id: str, target: str = "azw3", push: bool = False,
                   simplified: bool = True) -> dict:
    book_id = (book_id or "").strip()
    if book_id.startswith("classic:"):
        book_id = book_id[len("classic:"):]
    if not book_id:
        raise ValueError("没指定哪本书")
    if not cls_mod.available():
        raise ValueError("本地中文语料还没下载，请先运行 _tools/fetch-chinese-poetry.py")
    made = cls_mod.build_epub(book_id, INBOX_DIR, simplified=bool(simplified))
    if not made.get("ok"):
        raise ValueError(made.get("error") or "成书失败")
    out = {"ok": True, "book_id": book_id, "title": made.get("title", ""),
           "author": made.get("author", ""), "chapters": made.get("chapters", 0),
           "paras": made.get("paras", 0), "epub": made.get("out", ""),
           "out": made.get("out", ""), "note": "已生成 EPUB，放在「收书」里"}
    if target != "azw3":
        return out
    converter = conv_mod.find_ebook_convert()
    if not converter:
        out["note"] = "没找到 Calibre，先给了 EPUB；装上 Calibre 后可转 AZW3"
        return out
    steps = deliv_mod.to_azw3([out["epub"]], OUT_DIR, converter)
    if not steps or not steps[0].ok:
        raise ValueError(steps[0].message if steps else "转换失败")
    out.update({"azw3": steps[0].out, "out": steps[0].out, "note": steps[0].message})
    if push:
        dev = dev_mod.find_kindle()
        pushed = deliv_mod.push_native([steps[0].out],
                                       dev.documents if dev else "", OUT_DIR)
        ps = pushed[0] if pushed else None
        out["push"] = {"ok": bool(ps and ps.ok), "message": ps.message if ps else "推送失败"}
    return out


# ---------------------------------------------------------------------------
# 系统交互
# ---------------------------------------------------------------------------
def open_path(path: str) -> bool:
    """在文件管理器里打开；路径限定在项目数据目录内。"""
    root = os.path.realpath(DATA_DIR)
    target = os.path.realpath(path or DATA_DIR)
    if os.path.commonpath([target, root]) != root:
        return False
    if not os.path.exists(target):
        target = root
    try:
        if sys.platform == "win32":
            os.startfile(target)  # noqa: S606
        elif sys.platform == "darwin":
            os.system(f'open "{target}"')
        else:
            os.system(f'xdg-open "{target}"')
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------
# 插件系统（P3-13）：界面只经这一层访问，避免页面直接依赖插件模块
# ---------------------------------------------------------------------------
def plugins_dir() -> str:
    from . import plugins
    return plugins.plugin_dir()


def plugins_list() -> list[dict]:
    from . import plugins
    return [p.to_dict() for p in plugins.all_plugins()]


def plugin_set_enabled(plugin_id: str, enabled: bool) -> bool:
    from . import plugins
    return plugins.set_enabled(plugin_id, enabled)


def plugins_reload() -> dict:
    from . import plugins
    return plugins.bootstrap()


# ---------------------------------------------------------------------------
# 局域网进度同步（P3-15）：实例保存在这层，弹窗开关都走这里；默认不启动
# ---------------------------------------------------------------------------
_LANSYNC = None


def lansync_state() -> dict:
    from . import lansync
    if _LANSYNC is None:
        return {"running": False, "port": 0, "addresses": lansync.local_ips(),
                "pin_protected": False}
    return _LANSYNC.info()


def lansync_start(pin: str = "") -> dict:
    global _LANSYNC
    from . import lansync
    if _LANSYNC is None:
        _LANSYNC = lansync.SyncServer(pin=pin)
    else:
        _LANSYNC.pin = pin or ""
    return _LANSYNC.start()


def lansync_stop() -> dict:
    global _LANSYNC
    if _LANSYNC is not None:
        _LANSYNC.stop()
        _LANSYNC = None
    return lansync_state()


def lansync_probe(url: str, pin: str = "") -> dict:
    from . import lansync
    return lansync.probe(url, pin)


def lansync_sync(url: str, pin: str = "") -> dict:
    from . import lansync
    return lansync.sync_once(url, pin=pin)


def lansync_discover() -> list[dict]:
    from . import lansync
    return lansync.discover()

