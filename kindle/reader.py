# -*- coding: utf-8 -*-
"""本地阅读器后端：书架、让任何一本书都能被前端渲染、阅读进度与标注。

为什么单独一个模块：
  - 前端渲染只用 epub.js，它只认 EPUB。而本机上的书有 EPUB / TXT / MOBI 家族三种，
    这里负责「把书变成能读的状态」：
        EPUB       → 直接用；
        TXT        → 现场打包成 EPUB（epub.build_epub），不依赖 Calibre；
        MOBI 家族  → 交给 Calibre 的 ebook-convert 转成 EPUB（转一次就缓存）。
  - 阅读进度、划线标注落在 `书架/` 两个 JSON 里（用户随时能打开看、能自己改）。
  - 全程本地，不联网；Calibre 是外调的独立进程，不引入它的代码。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import threading
import time
import xml.etree.ElementTree as ET
import zipfile

from . import convert as conv_mod
from . import device as dev_mod
from . import epub as epub_mod
from . import library as lib_mod
from . import mobi as mobi_mod
from . import paths as paths_mod
from . import reflow as reflow_mod
from . import zhconv_file as zcf_mod

EPUB_EXT = ".epub"
TXT_EXT = (".txt", ".text", ".md")
MOBI_EXT = (".mobi", ".azw", ".azw3", ".prc")
PDF_EXT = (".pdf",)
READABLE_EXT = (EPUB_EXT,) + TXT_EXT + MOBI_EXT + PDF_EXT

_DATA = paths_mod.data_dir()
SHELF_DIR = os.path.join(_DATA, "bookshelf")
PROGRESS_PATH = os.path.join(SHELF_DIR, "progress.json")
STATS_PATH = os.path.join(SHELF_DIR, "reading-stats.json")
ANNOT_PATH = os.path.join(SHELF_DIR, "annotations.json")
BOOKMARK_PATH = os.path.join(SHELF_DIR, "bookmarks.json")
_BOOKS_CACHE = os.path.join(_DATA, "tools", "cache", "reader", "books")
_COVERS_CACHE = os.path.join(_DATA, "tools", "cache", "reader", "covers")

_MAX_TEXT_BYTES = 4 * 1024 * 1024        # TXT 单本上限
_CHUNK_PARAS = 260                        # TXT 每章多少段（切太碎目录会很长）
_KEY_RE = re.compile(r"^[0-9a-f]{16}$")
HISTORY_LIMIT = 20                        # F-08：单本最近位置最多保留条数
_DAILY_KEY = "_daily"                     # F-12：reading-stats.json 的全局每日趋势保留键
_PAGES_KEY = "_pages"                     # F-11：每页停留时长（reading-stats.json 保留键）

_lock = threading.Lock()
_INDEX: dict[str, str] = {}               # key -> 绝对路径（见 resolve_path）

# 元信息缓存：书架扫描里最贵的一步是逐本解 OPF（39 本约 1.5 秒）。
# 用「路径 + mtime + size」做键，文件没动就直接复用，重启后依然有效。
META_CACHE_PATH = os.path.join(SHELF_DIR, "meta-cache.json")
_META_CACHE: dict[str, dict] = {}
_META_LOCK = threading.Lock()
_META_LOADED = False
_META_DIRTY = False
META_STATS = {"hit": 0, "miss": 0}


def _meta_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _meta_ensure_loaded() -> None:
    """只在第一次用时读盘，失败就退回空表（缓存坏了不能影响读书）。"""
    global _META_LOADED
    if _META_LOADED:
        return
    _META_LOADED = True
    data = _read_json(META_CACHE_PATH)
    rows = data.get("books") if isinstance(data, dict) else None
    if isinstance(rows, dict):
        _META_CACHE.update({k: v for k, v in rows.items() if isinstance(v, dict)})


def _meta_lookup(path: str, st) -> dict | None:
    with _META_LOCK:
        _meta_ensure_loaded()
        row = _META_CACHE.get(_meta_key(path))
    if not row:
        return None
    try:
        if abs(float(row.get("mtime") or 0) - st.st_mtime) > 1e-6:
            return None
        if int(row.get("size") if row.get("size") is not None else -1) != st.st_size:
            return None
    except (TypeError, ValueError):
        return None
    return {"title": str(row.get("title") or ""),
            "author": str(row.get("author") or ""),
            "drm": bool(row.get("drm"))}


def _meta_store(path: str, st, info: dict) -> None:
    global _META_DIRTY
    with _META_LOCK:
        _meta_ensure_loaded()
        _META_CACHE[_meta_key(path)] = {
            "mtime": st.st_mtime, "size": st.st_size,
            "title": info.get("title") or "", "author": info.get("author") or "",
            "drm": bool(info.get("drm")), "at": time.time(),
        }
        _META_DIRTY = True


def save_meta_cache(keep: set[str] | None = None) -> bool:
    """落盘元信息缓存；``keep`` 给出当前仍存在的路径，顺手剪掉失效条目。"""
    global _META_DIRTY
    with _META_LOCK:
        if not _META_DIRTY and keep is not None:
            return False
        if keep is not None:
            alive = {_meta_key(p) for p in keep}
            for key in [k for k in _META_CACHE if k not in alive]:
                _META_CACHE.pop(key, None)
        rows = dict(_META_CACHE)
        _META_DIRTY = False
    ok = _write_json(META_CACHE_PATH, {"version": 1, "books": rows})
    if not ok:
        with _META_LOCK:
            _META_DIRTY = True
    return ok


def meta_cache_stats() -> dict:
    with _META_LOCK:
        return {"size": len(_META_CACHE), **META_STATS}


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def key_for(path: str) -> str:
    """用绝对路径派生一个稳定的 key（进度、标注都挂在这个 key 上）。"""
    norm = os.path.normcase(os.path.abspath(path))
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:16]


def _local(el) -> str:
    """XML 元素的本地名（去掉命名空间前缀），免去维护 NS 字典。"""
    return el.tag.split("}")[-1]


def _resolve_href(base_dir: str, href: str) -> str:
    href = href.split("#", 1)[0].split("?", 1)[0].replace("\\", "/")
    parts: list[str] = []
    for seg in (base_dir.split("/") if base_dir else []) + href.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if parts:
                parts.pop()
            continue
        parts.append(seg)
    return "/".join(parts)


def _fmt_time(ts) -> str:
    if not ts:
        return ""
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


# ---------------------------------------------------------------------------
# 元信息
# ---------------------------------------------------------------------------
def _sniff_prefix(blob: bytes) -> str:
    """只读了前若干字节时猜编码。

    坑：8 KB 头很可能把一个多字节汉字切成两半，整个头就「不是合法 UTF-8」，
    于是被误判成 GB18030（它几乎能吃下任何字节串），书名因此变乱码。
    所以先容忍尾部少 1~3 字节再判 UTF-8，判不出才退回完整嗅探。
    """
    if blob.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    for cut in (0, 1, 2, 3):
        head = blob[:len(blob) - cut] if cut else blob
        if not head:
            break
        try:
            head.decode("utf-8")
            return "utf-8"
        except UnicodeDecodeError:
            continue
    return zcf_mod._sniff_encoding(blob)


def _title_author_from_text(text: str, filename: str) -> tuple[str, str]:
    """书名/作者：文件名兜底；首行若很短就当书名，再往后扫几行找「作者：」。"""
    title = os.path.splitext(filename)[0]
    author = ""
    seen = 0
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if seen == 0 and len(s) <= 40:
            title = s
        m = re.search(r"作者[:：\s]*([^\s，,。;；]{1,30})", s)
        if m:
            author = m.group(1).strip("《》[]()")
            break
        seen += 1
        if seen >= 8:                       # 只看开头几行，别把正文里的人名当作者
            break
    return title, author


def _txt_meta(path: str) -> tuple[str, str]:
    try:
        with open(path, "rb") as f:
            blob = f.read(8192)
        text = blob.decode(_sniff_prefix(blob), errors="replace")
    except OSError:
        text = ""
    return _title_author_from_text(text, os.path.basename(path))


def meta(path: str) -> dict:
    """书名 / 作者 / 是否 DRM。任何异常都退化成「文件名当书名」，不抛。

    带元信息缓存：同一路径且 mtime/size 未变时直接命中，不再解 OPF。
    """
    ext = os.path.splitext(path)[1].lower()
    try:
        st = os.stat(path)
    except OSError:
        st = None
    if st is not None:
        cached = _meta_lookup(path, st)
        if cached is not None:
            META_STATS["hit"] += 1
            if not cached["title"]:
                cached["title"] = os.path.splitext(os.path.basename(path))[0]
            return cached
        META_STATS["miss"] += 1
    out = {"title": "", "author": "", "drm": False}
    try:
        if ext == EPUB_EXT:
            rep = epub_mod.inspect_epub(path)
            out["title"] = rep.get("title") or ""
            out["author"] = rep.get("author") or ""
            out["drm"] = bool(rep.get("drm"))
        elif ext in MOBI_EXT:
            rep = mobi_mod.inspect_mobi(path)
            out["title"] = rep.get("title") or ""
            out["author"] = rep.get("author") or ""
            drm = rep.get("drm")
            out["drm"] = bool(drm) and str(drm) not in ("无", "")
        elif ext in TXT_EXT:
            out["title"], out["author"] = _txt_meta(path)
    except Exception:                                   # noqa: BLE001
        pass
    if not out["title"]:
        out["title"] = os.path.splitext(os.path.basename(path))[0]
    if st is not None:
        _meta_store(path, st, out)
    return out


def cover_bytes(path: str) -> tuple[bytes, str] | None:
    """从 EPUB 里抽封面图，返回 (字节, 扩展名)；没有封面返回 None。

    优先 `properties=cover-image`，再退回 `<meta name="cover">` 指向的 id，
    最后退回 manifest 里第一张图。命名空间按本地名匹配，EPUB 2/3 通吃。
    """
    ext = os.path.splitext(path)[1].lower()
    if ext != EPUB_EXT:
        return None
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            name_set = set(names)

            opf = ""
            if "META-INF/container.xml" in name_set:
                for rf in ET.fromstring(zf.read("META-INF/container.xml")).iter():
                    if _local(rf) == "rootfile":
                        opf = (rf.get("full-path") or "").replace("\\", "/")
                        break
            base_dir = os.path.dirname(opf).replace("\\", "/")

            href = ""
            if opf and opf in name_set:
                root = ET.fromstring(zf.read(opf))
                cover_id = ""
                imgs: list[tuple[str, str, bool]] = []          # (id, href, is_cover)
                for el in root.iter():
                    if _local(el) == "meta":
                        if (el.get("name") or "").lower() == "cover":
                            cover_id = (el.get("content") or "").strip()
                    elif _local(el) == "item":
                        iid = el.get("id") or ""
                        h = (el.get("href") or "").replace("\\", "/")
                        props = (el.get("properties") or "").split()
                        is_cover = "cover-image" in props
                        imgs.append((iid, h, is_cover))
                        if is_cover and not href:
                            href = h
                if not href and cover_id:
                    for iid, h, _ in imgs:
                        if iid == cover_id:
                            href = h
                            break
                if not href:
                    for _, h, _ in imgs:
                        if h.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif")):
                            href = h
                            break

            if not href:
                return None
            entry = _resolve_href(base_dir, href)
            if entry not in name_set:
                return None
            data = zf.read(entry)
            if not data:
                return None
            ext2 = os.path.splitext(entry)[1].lower() or ".jpg"
            return data, ext2
    except Exception:                                       # noqa: BLE001
        return None


def cover_cached(path: str, key: str) -> tuple[str, str] | None:
    """封面落盘缓存，返回 (文件路径, content-type)。取不到返回 None。"""
    got = cover_bytes(path)
    if not got:
        return None
    data, ext = got
    os.makedirs(_COVERS_CACHE, exist_ok=True)
    out = os.path.join(_COVERS_CACHE, f"{key}{ext}")
    try:
        if (not os.path.isfile(out)) or os.path.getmtime(out) < os.path.getmtime(path):
            tmp = out + ".tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, out)
    except OSError:
        return None
    ctype = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
             ".webp": "image/webp", ".gif": "image/gif"}.get(ext, "image/jpeg")
    return out, ctype


# ---------------------------------------------------------------------------
# 书架
# ---------------------------------------------------------------------------
def _shelf_dirs() -> list[tuple[str, str]]:
    return [
        ("收书", os.path.join(_DATA, "inbox")),
        ("Kindle 书", os.path.join(_DATA, "export", "kindle-books")),
        ("微信读书", os.path.join(_DATA, "export", "wechat-read")),
    ]


def _scan_paths() -> dict[str, str]:
    """只走文件系统，建立 key -> 路径索引（不解析元信息，很快）。"""
    idx: dict[str, str] = {}
    for _, d in _shelf_dirs():
        if not os.path.isdir(d):
            continue
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            try:
                if not e.is_file() or not e.name.lower().endswith(READABLE_EXT):
                    continue
                idx[key_for(e.path)] = e.path
            except OSError:
                continue

    dev = dev_mod.find_kindle()
    if dev:
        try:
            for b in lib_mod.scan_library(dev).get("books", []):
                p = b.get("path") or ""
                if p and os.path.isfile(p) and p.lower().endswith(READABLE_EXT):
                    idx.setdefault(key_for(p), p)
        except Exception:                                   # noqa: BLE001
            pass
    return idx


def resolve_path(key: str) -> str | None:
    """把前端传进来的 key 解析成绝对路径。拒绝任何非法的 key。"""
    if not _KEY_RE.match(key or ""):
        return None
    global _INDEX
    if not _INDEX:
        _INDEX = _scan_paths()
    p = _INDEX.get(key)
    if p and os.path.isfile(p):
        return p
    _INDEX = _scan_paths()
    p = _INDEX.get(key)
    return p if p and os.path.isfile(p) else None


def refresh_index() -> None:
    global _INDEX
    _INDEX = _scan_paths()


def scan_shelf() -> list[dict]:
    """书架列表：元信息 + 阅读进度。没连 Kindle 也能正常出本机的书。"""
    paths = _scan_paths()
    _INDEX.update(paths)
    prog = load_progress()

    out: list[dict] = []
    for k, p in paths.items():
        try:
            st = os.stat(p)
        except OSError:
            continue
        m = meta(p)
        ext = os.path.splitext(p)[1].lower()
        if ext == EPUB_EXT:
            kind = "epub"
        elif ext in TXT_EXT:
            kind = "txt"
        else:
            kind = "mobi"
        # 书來源标注：按它落在哪个目录
        source = "收书"
        for label, d in _shelf_dirs():
            if os.path.dirname(p) == os.path.normpath(d):
                source = label
                break
        else:
            source = "Kindle"
        out.append({
            "key": k,
            "title": m["title"],
            "author": m["author"],
            "ext": ext,
            "kind": kind,
            "source": source,
            "size": st.st_size,
            "mtime": st.st_mtime,
            "modified": _fmt_time(st.st_mtime),
            "drm": m["drm"],
            "needs_convert": kind != "epub",
            "last": prog.get(k) or {},
        })

    # 元信息缓存落盘（只在本轮有新条目时才写），顺带剪掉已删除的书
    save_meta_cache(set(paths.values()))

    # 最近读过的排最前，其次按修改时间
    out.sort(key=lambda b: (b["last"].get("at") or 0, b.get("mtime") or 0), reverse=True)
    return out


# ---------------------------------------------------------------------------
# 让书变得能读
# ---------------------------------------------------------------------------
def _cache_out(path: str) -> str:
    os.makedirs(_BOOKS_CACHE, exist_ok=True)
    base = os.path.splitext(os.path.basename(path))[0]
    return os.path.join(_BOOKS_CACHE, f"{key_for(path)}-{epub_mod.safe_filename(base, 40)}.epub")


def _fresh(src: str, out: str) -> bool:
    try:
        return os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(src)
    except OSError:
        return False


def _txt_to_epub(path: str) -> dict:
    try:
        with open(path, "rb") as f:
            blob = f.read(_MAX_TEXT_BYTES + 1)
    except OSError as ex:
        return {"ok": False, "error": f"读不到文件：{ex}"}
    if len(blob) > _MAX_TEXT_BYTES:
        return {"ok": False, "error": "文本超过 4 MB，请改用 EPUB 版本"}
    if not blob:
        return {"ok": False, "error": "空文件"}

    enc = zcf_mod._sniff_encoding(blob)
    text = blob.decode(enc, errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    # 书名作者用「完整解码后的正文」取，别用 8 KB 头（截断会让编码嗅探翻车）
    title, author = _title_author_from_text(text, os.path.basename(path))

    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if not paras:
        paras = [ln.strip() for ln in text.splitlines() if ln.strip()]
    chapters: list[tuple[str, list[str]]] = []
    for i in range(0, len(paras), _CHUNK_PARAS):
        chapters.append((f"第 {i // _CHUNK_PARAS + 1} 部分", paras[i:i + _CHUNK_PARAS]))

    out = _cache_out(path)
    try:
        cached = _fresh(path, out)
        if not cached:
            made = epub_mod.build_epub(title, author, chapters, out)
            if not made.get("ok"):
                return {"ok": False, "error": made.get("error") or "打包 EPUB 失败"}
    except Exception as ex:                                # noqa: BLE001
        return {"ok": False, "error": f"打包 EPUB 失败：{ex}"}
    return {"ok": True, "path": out, "encoding": enc,
            "converted": True, "cached": cached}


def _mobi_to_epub(path: str) -> dict:
    conv = conv_mod.find_ebook_convert()
    if not conv:
        return {"ok": False, "error": "没找到 Calibre（ebook-convert），转不了 MOBI/AZW3；"
                                      "先装 Calibre，或改用 EPUB 版本。",
                "need_calibre": True}
    out = _cache_out(path)
    if _fresh(path, out):
        return {"ok": True, "path": out, "converted": True, "cached": True}
    try:
        proc = subprocess.run(
            [conv, path, out],
            capture_output=True, timeout=900,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except (OSError, subprocess.SubprocessError) as ex:
        return {"ok": False, "error": f"调用 Calibre 失败：{ex}"}
    if not (os.path.isfile(out) and os.path.getsize(out) > 0):
        detail = (proc.stderr or proc.stdout or b"").decode("utf-8", "replace").strip()
        return {"ok": False, "error": f"Calibre 转换失败：{detail[-400:]}"}
    return {"ok": True, "path": out, "converted": True}


def _epub_reflow(path: str) -> dict:
    """EPUB 若把诗词全塞进一个超长 <p>，重排成有层级目录的规范 EPUB。

    不是这种结构就原样返回（不碰普通小说/散文）；产物落缓存，不修改原文件。
    """
    out = _cache_out(path)  # 与 TXT/MOBI 产物同目录、同命名规则；重排产物是 epub，
                             # 但源也是 epub，需要区分文件名避免覆盖转换缓存。
    out = out.replace(".epub", ".reflow.epub")
    try:
        if _fresh(path, out):
            det = reflow_mod.detect(path)
            if det.get("is_dump"):
                return {"ok": True, "path": out, "converted": True,
                        "cached": True, "reflowed": True}
            return {"ok": True, "path": path, "converted": False}
        res = reflow_mod.reflow(path, out)
    except Exception as ex:                             # noqa: BLE001
        return {"ok": True, "path": path, "converted": False,
                "reflow_error": str(ex)}
    if res.get("ok") and res.get("need_reflow"):
        return {"ok": True, "path": out, "converted": True,
                "cached": False, "reflowed": True,
                "poems": res.get("poems"), "volumes": res.get("volumes")}
    # 不是塞单段结构 / 解析失败：原样打开，绝不让重排拖垮正常阅读
    return {"ok": True, "path": path, "converted": False}


def _pdf_to_epub(path: str) -> dict:
    """用 pypdf 抽取 PDF 文本，按页分章打包成 EPUB。

    PDF 是排版固定格式，这里抽的是纯文本流，图/表/复杂版式会丢失——
    但能保证在统一阅读器里可读、有目录、排版一致。扫描版（无文本层）
    会明确提示，不做 OCR（离线环境不引入 OCR 依赖）。
    """
    try:
        from pypdf import PdfReader
    except ImportError:
        return {"ok": False, "error": "缺 pypdf 组件，无法读取 PDF"}
    out = _cache_out(path)
    try:
        if _fresh(path, out):
            return {"ok": True, "path": out, "converted": True, "cached": True}
        reader = PdfReader(path)
        n = len(reader.pages)
        chapters: list[tuple[str, list[str]]] = []
        for i, page in enumerate(reader.pages, 1):
            try:
                raw = page.extract_text() or ""
            except Exception:                           # noqa: BLE001
                raw = ""
            text = raw.replace("\r\n", "\n").replace("\r", "\n")
            paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
            if not paras:
                paras = [ln.strip() for ln in text.splitlines() if ln.strip()]
            if paras:
                chapters.append((f"第 {i} 页", paras))
        if not chapters:
            return {"ok": False, "error": "PDF 没有可提取的文字（可能是扫描版，暂不支持 OCR）"}
    except Exception as ex:                             # noqa: BLE001
        return {"ok": False, "error": f"读取 PDF 失败：{ex}"}
    base = os.path.splitext(os.path.basename(path))[0]
    made = epub_mod.build_epub(base, "", chapters, out)
    if not made.get("ok"):
        return {"ok": False, "error": made.get("error") or "PDF 转 EPUB 失败"}
    return {"ok": True, "path": out, "converted": True, "pages": n,
            "chapters": len(chapters)}


def reflowed_path(path: str) -> str:
    """若这份 EPUB 已有有效的重排缓存，返回缓存路径，否则返回原路径。

    供 book.paths 使用：让 kb:// 白名单从源头就指向重排产物，
    避免 ensure 覆盖后被 refresh_paths 用原始路径改回去。
    """
    if os.path.splitext(path)[1].lower() != EPUB_EXT:
        return path
    out = _cache_out(path).replace(".epub", ".reflow.epub")
    if _fresh(path, out):
        return out
    return path


def ensure_readable(path: str) -> dict:
    """返回一份「foliate 能直接读」的 EPUB 路径。失败时带人话错误。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == EPUB_EXT:
        return _epub_reflow(path)
    if ext in TXT_EXT:
        return _txt_to_epub(path)
    if ext in MOBI_EXT:
        return _mobi_to_epub(path)
    if ext in PDF_EXT:
        return _pdf_to_epub(path)
    return {"ok": False, "error": f"暂不支持的格式：{ext}"}


# ---------------------------------------------------------------------------
# 阅读进度 / 标注（纯本地 JSON）
# ---------------------------------------------------------------------------
def _read_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:                                       # noqa: BLE001
        return {}


def _write_json(path: str, data: dict) -> bool:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def load_progress() -> dict:
    with _lock:
        return _read_json(PROGRESS_PATH)


def save_progress(key: str, percent: float = 0, cfi: str = "", chapter: str = "") -> dict:
    if not _KEY_RE.match(key or ""):
        return {"ok": False, "error": "无效的书目标识"}
    with _lock:
        data = _read_json(PROGRESS_PATH)
        cur = data.get(key) or {}
        cur.update({"percent": round(float(percent or 0), 4), "cfi": cfi,
                    "chapter": chapter, "at": int(time.time())})
        data[key] = cur
        if not _write_json(PROGRESS_PATH, data):
            return {"ok": False, "error": "写不进书架目录，检查磁盘权限"}
    return {"ok": True, "last": data[key]}


def load_history(key: str) -> dict:
    """F-08：取某本书的最近位置列表与固定页（均存在 progress.json 的该书记录下）。"""
    rec = load_progress().get(key) or {}
    hist = [dict(h) for h in (rec.get("history") or []) if isinstance(h, dict)]
    pin = dict(rec.get("pin") or {})
    return {"history": hist, "pin": pin or None}


def add_history(key: str, cfi: str, percent: float = 0, chapter: str = "") -> dict:
    """F-08：记一条阅读位置；按 cfi 去重、时间倒序、最多 HISTORY_LIMIT 条。

    与 save_progress 共用 progress.json 的同一条记录，不另开文件；
    save_progress 的 cur.update() 只改四个旧字段，不会抹掉 history/pin。
    """
    if not _KEY_RE.match(key or "") or not cfi:
        return {"ok": False, "error": "无效的书目标识或定位串"}
    with _lock:
        data = _read_json(PROGRESS_PATH)
        cur = data.get(key) or {}
        hist = [h for h in (cur.get("history") or [])
                if isinstance(h, dict) and h.get("cfi") != cfi]
        hist.insert(0, {
            "cfi": cfi,
            "percent": round(float(percent or 0), 4),
            "chapter": chapter or "",
            "at": int(time.time()),
        })
        cur["history"] = hist[:HISTORY_LIMIT]
        data[key] = cur
        if not _write_json(PROGRESS_PATH, data):
            return {"ok": False, "error": "写不进书架目录，检查磁盘权限"}
    return {"ok": True, "history": cur["history"]}


def set_pin(key: str, cfi: str, percent: float = 0, chapter: str = "",
            label: str = "") -> dict:
    """F-08：把当前页固定住；pin 跟着书走，切书后再回来仍在。"""
    if not _KEY_RE.match(key or "") or not cfi:
        return {"ok": False, "error": "无效的书目标识或定位串"}
    with _lock:
        data = _read_json(PROGRESS_PATH)
        cur = data.get(key) or {}
        pin = {
            "cfi": cfi,
            "percent": round(float(percent or 0), 4),
            "chapter": chapter or "",
            "label": label or "",
            "at": int(time.time()),
        }
        cur["pin"] = pin
        data[key] = cur
        if not _write_json(PROGRESS_PATH, data):
            return {"ok": False, "error": "写不进书架目录，检查磁盘权限"}
    return {"ok": True, "pin": pin}


def clear_pin(key: str) -> dict:
    if not _KEY_RE.match(key or ""):
        return {"ok": False, "error": "无效的书目标识"}
    with _lock:
        data = _read_json(PROGRESS_PATH)
        cur = data.get(key) or {}
        cur.pop("pin", None)
        data[key] = cur
        if not _write_json(PROGRESS_PATH, data):
            return {"ok": False, "error": "写不进书架目录，检查磁盘权限"}
    return {"ok": True}


def pins_overview() -> list[dict]:
    """F-08：跨书固定页列表（按固定时间倒序），供切书后仍可跳转。"""
    out = []
    for key, rec in load_progress().items():
        pin = (rec or {}).get("pin")
        if not isinstance(pin, dict) or not pin.get("cfi"):
            continue
        item = dict(pin)
        item["key"] = key
        out.append(item)
    return sorted(out, key=lambda x: float(x.get("at") or 0), reverse=True)


def stats_of(key: str) -> dict:
    """单本书的累计阅读统计（时长秒 / 翻页数 / 会话数）。"""
    if not (key or "").strip():
        return {}
    return dict(_read_json(STATS_PATH).get(key) or {})


def add_reading_time(key: str, seconds: float, pages: int = 0,
                     count_session: bool = True,
                     session_seconds: float = None) -> dict:
    """累加阅读时长与翻页数；纯本地 JSON，和进度文件同一目录。

    统计只写固定的 STATS_PATH，key 仅作字典键，不做路径拼接，
    因此不套用书目标识的严格校验（测试/外部调用可用任意非空 key）。

    F-12：同时往保留键 `_daily` 记全局每日趋势。Tauri 侧每 30s 心跳上报增量时
    传 count_session=False，切书结算时把本次会话总秒数放 session_seconds ——
    这样「≥30s 才计一次有效会话」的口径与 Tk 完全一致，且不会被心跳重复计数。
    """
    if not (key or "").strip():
        return {"ok": False, "error": "无效的书目标识"}
    seconds = max(0.0, float(seconds or 0))
    pages = max(0, int(pages or 0))
    if seconds < 1 and pages <= 0 and count_session:
        return {"ok": True, "skipped": True}
    eff_session = seconds if session_seconds is None else max(0.0, float(session_seconds))
    valid = bool(count_session and eff_session >= 30)  # 与 Tk 一致：≥30s 才算一次有效会话
    now = int(time.time())
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    with _lock:
        data = _read_json(STATS_PATH)
        cur = data.get(key) or {"seconds": 0.0, "pages": 0, "sessions": 0}
        cur["seconds"] = round(float(cur.get("seconds") or 0) + seconds, 1)
        cur["pages"] = int(cur.get("pages") or 0) + pages
        if valid:
            cur["sessions"] = int(cur.get("sessions") or 0) + 1
        cur["at"] = now
        data[key] = cur
        daily = data.get(_DAILY_KEY) or {}
        dcur = daily.get(today) or {"seconds": 0.0, "pages": 0, "sessions": 0}
        dcur["seconds"] = round(float(dcur.get("seconds") or 0) + seconds, 1)
        dcur["pages"] = int(dcur.get("pages") or 0) + pages
        if valid:
            dcur["sessions"] = int(dcur.get("sessions") or 0) + 1
        dcur["at"] = now
        daily[today] = dcur
        data[_DAILY_KEY] = daily
        if not _write_json(STATS_PATH, data):
            return {"ok": False, "error": "写不进书架目录，检查磁盘权限"}
    return {"ok": True, "stats": cur, "daily": dcur}


def stats_overview(days: int = 14, title_of=None) -> dict:
    """F-12：总时长/页数/会话 + 每日趋势 + 按本统计。"""
    data = _read_json(STATS_PATH)
    total = {"seconds": 0.0, "pages": 0, "sessions": 0}
    books = []
    for key, rec in data.items():
        if not isinstance(rec, dict) or key in (_DAILY_KEY, _PAGES_KEY):
            continue
        secs = round(float(rec.get("seconds") or 0), 1)
        pgs = int(rec.get("pages") or 0)
        sess = int(rec.get("sessions") or 0)
        total["seconds"] = round(total["seconds"] + secs, 1)
        total["pages"] += pgs
        total["sessions"] += sess
        item = {
            "key": key,
            "seconds": secs,
            "pages": pgs,
            "sessions": sess,
            "at": int(rec.get("at") or 0),
            "title": (title_of(key) if title_of else "") or "",
        }
        books.append(item)
    books.sort(key=lambda x: x["at"], reverse=True)

    n = max(1, min(90, int(days or 14)))
    today = time.localtime()
    date_keys = [time.strftime("%Y-%m-%d", time.localtime(
        time.mktime((today.tm_year, today.tm_mon, today.tm_mday,
                     0, 0, 0, 0, 0, -1)) - i * 86400)) for i in range(n - 1, -1, -1)]
    daily = data.get(_DAILY_KEY) or {}
    trend = []
    for day in date_keys:
        d = daily.get(day) or {}
        trend.append({
            "day": day,
            "seconds": round(float(d.get("seconds") or 0), 1),
            "pages": int(d.get("pages") or 0),
            "sessions": int(d.get("sessions") or 0),
        })
    return {"total": total, "daily": trend, "books": books}


def page_dwell_of(key: str) -> dict:
    """F-11：取某本书的每页停留时长（页序字符串 -> 秒）。"""
    if not (key or "").strip():
        return {}
    pages = _read_json(STATS_PATH).get(_PAGES_KEY) or {}
    rec = pages.get(key) if isinstance(pages, dict) else None
    return {str(k): round(float(v or 0), 1) for k, v in (rec or {}).items()
            if isinstance(v, (int, float))}


def add_page_dwell(key: str, page: int, seconds: float) -> dict:
    """F-11：累加某一页的停留时长，供 Book Map 热力着色。

    存在 reading-stats.json 的保留键 `_pages` 下，与 `_daily` 一样不会被
    stats_overview 当成一本书，也不影响 stats_of(key) 的旧口径。
    页序上限 20000、单次上报上限 3600s、单页累计上限 86400s，防止异常输入膨胀。
    """
    if not (key or "").strip():
        return {"ok": False, "error": "无效的书目标识"}
    try:
        page = int(page)
    except (TypeError, ValueError):
        return {"ok": False, "error": "无效的页码"}
    if page < 0 or page > 20000:
        return {"ok": False, "error": "页码越界"}
    secs = max(0.0, min(3600.0, float(seconds or 0)))
    if secs < 0.1:
        return {"ok": True, "skipped": True}
    with _lock:
        data = _read_json(STATS_PATH)
        pages = data.get(_PAGES_KEY) or {}
        if not isinstance(pages, dict):
            pages = {}
        rec = pages.get(key) or {}
        if not isinstance(rec, dict):
            rec = {}
        pk = str(page)
        cur = round(min(86400.0, float(rec.get(pk) or 0) + secs), 1)
        rec[pk] = cur
        pages[key] = rec
        data[_PAGES_KEY] = pages
        if not _write_json(STATS_PATH, data):
            return {"ok": False, "error": "写不进书架目录，检查磁盘权限"}
    return {"ok": True, "page": page, "seconds": cur}


def load_annots() -> dict:
    with _lock:
        return _read_json(ANNOT_PATH)


# 高亮样式与色板（前端 useHighlights / readerPrefs 共用同一套取值）。
# style 是 foliate Overlayer 的绘制器名。
# color 存**色板 id**（yellow/green/...），不是十六进制 ——
#   存 id 才能让切主题时自动换档（浅底用深色调、深底用亮色调），
#   不用回头改历史数据里的色值。
_HL_STYLES = ("highlight", "underline", "squiggly", "strikethrough", "outline")
_HL_COLORS = ("yellow", "green", "blue", "pink", "orange", "purple")


def _norm_style(style: str) -> str:
    """未知样式退回默认的填充高亮，避免前端拿到脏值画不出来。"""
    s = (style or "").strip().lower()
    return s if s in _HL_STYLES else "highlight"


def _norm_color(color: str) -> str:
    """色值归一化：接受色板 id 与 #rgb / #rrggbb，其余一律当默认色（空串）。

    ⚠️ 必须认色板 id：前端落库存的是 id（"yellow"），不是十六进制。
    早先这里只收 #hex，把 "yellow" 一律归成空串 —— 结果不管用户选什么颜色，
    存进去的都是空串，渲染时全变成默认黄，色板形同虚设。
    """
    c = (color or "").strip().lower()
    if c in _HL_COLORS:
        return c
    if c and all(ch in "0123456789abcdef" for ch in c[1:]) and c[0] == "#" \
            and len(c) in (4, 7):
        return c
    return ""


def annots_of(key: str) -> list[dict]:
    """取某本书的标注。旧记录没有 color/style 字段，这里补默认值返回，
    **不重写历史文件**（写盘只在新增/删除时发生，那次会带上默认值）。"""
    out = []
    for a in load_annots().get(key) or []:
        item = dict(a)
        item["color"] = _norm_color(item.get("color", ""))
        item["style"] = _norm_style(item.get("style", ""))
        out.append(item)
    return out


def add_annot(key: str, text: str, cfi: str = "", note: str = "",
              chapter: str = "", color: str = "", style: str = "highlight",
              pre: str = "", post: str = "") -> dict:
    if not _KEY_RE.match(key or ""):
        return {"ok": False, "error": "无效的书目标识"}
    text = (text or "").strip()
    if not text:
        return {"ok": False, "error": "标注内容为空"}
    item = {
        # id 只由 key|cfi|text 决定：改颜色/样式不该换 id（否则「改样式」
        # 会变成「删一条旧的、加一条新的」）。
        "id": hashlib.sha1(f"{key}|{cfi}|{text}".encode("utf-8")).hexdigest()[:12],
        "text": text[:2000],
        "cfi": cfi,
        "note": (note or "").strip()[:2000],
        "chapter": chapter,
        "color": _norm_color(color),
        "style": _norm_style(style),
        # F-03 前后文：划词时所在段落 pre/post 各取 30 字，落库截断到 120 字。
        # ⚠️ id 仍只由 key|cfi|text 决定，前后文不参与去重。
        "pre": (pre or "")[:120],
        "post": (post or "")[:120],
        "at": int(time.time()),
    }
    with _lock:
        data = _read_json(ANNOT_PATH)
        lst = data.get(key) or []
        # 同一条（id 相同 = 同一本书同一段文字）只存一份。
        # 已存在时返回**文件里实际那条**，而不是本次新构造的 —— 返回值应该是事实，
        # 否则前端会把「已有黄色高亮」误当成「新建的默认色条目」而显示错。
        existing = next((a for a in lst if a.get("id") == item["id"]), None)
        if existing is None:
            lst.insert(0, item)
            saved = item
        else:
            saved = existing
        data[key] = lst
        if not _write_json(ANNOT_PATH, data):
            return {"ok": False, "error": "写不进书架目录，检查磁盘权限"}
    return {"ok": True, "item": saved}


def update_annot_style(key: str, annot_id: str, color: str = "",
                        style: str = "highlight") -> dict:
    """只改样式（颜色/绘制器），不动 id、不动文本与 CFI。"""
    if not _KEY_RE.match(key or ""):
        return {"ok": False, "error": "无效的书目标识"}
    with _lock:
        data = _read_json(ANNOT_PATH)
        lst = data.get(key) or []
        hit = next((a for a in lst if a.get("id") == annot_id), None)
        if hit is None:
            return {"ok": False, "error": "标注不存在"}
        hit["color"] = _norm_color(color)
        hit["style"] = _norm_style(style)
        hit["updated_at"] = int(time.time())
        data[key] = lst
        if not _write_json(ANNOT_PATH, data):
            return {"ok": False, "error": "写不进书架目录，检查磁盘权限"}
    return {"ok": True, "item": hit}


def remove_annot(key: str, annot_id: str) -> bool:
    with _lock:
        data = _read_json(ANNOT_PATH)
        lst = data.get(key) or []
        left = [a for a in lst if a.get("id") != annot_id]
        if len(left) == len(lst):
            return False
        if left:
            data[key] = left
        else:
            data.pop(key, None)
        return _write_json(ANNOT_PATH, data)


# ---------------------------------------------------------------------------
# 书签（与标注隔离的独立 JSON：软删除、幂等 id，结构可向后兼容）
# ---------------------------------------------------------------------------
def load_bookmarks() -> dict:
    with _lock:
        return _read_json(BOOKMARK_PATH)


def bookmarks_of(key: str) -> list[dict]:
    """只返回未删除的书签，按创建时间倒序（与界面「最近在上」一致）。"""
    lst = load_bookmarks().get(key) or []
    alive = [b for b in lst if not b.get("deleted_at")]
    return sorted(alive, key=lambda b: b.get("created_at") or 0, reverse=True)


def add_bookmark(key: str, cfi: str = "", href: str = "", chapter: str = "",
                 excerpt: str = "", note: str = "") -> dict:
    if not _KEY_RE.match(key or ""):
        return {"ok": False, "error": "无效的书目标识"}
    excerpt = (excerpt or "").strip()[:80]
    cfi = (cfi or "").strip()
    if not cfi and not href:
        return {"ok": False, "error": "这个位置还不能被标记（缺少定位信息）"}
    # href 兜底进 id：同一段但不同 cfi 的手工书签也能共存
    bid = hashlib.sha1(f"{key}|{cfi or href}|{excerpt}".encode("utf-8")).hexdigest()[:12]
    now = int(time.time())
    item = {"id": bid, "cfi": cfi, "href": (href or "").strip(),
            "chapter": (chapter or "").strip(), "excerpt": excerpt,
            "note": (note or "").strip()[:2000],
            "created_at": now, "updated_at": now, "deleted_at": 0, "at": now}
    with _lock:
        data = _read_json(BOOKMARK_PATH)
        lst = data.get(key) or []
        old = next((b for b in lst if b.get("id") == bid), None)
        if old:
            # 已删除的同位置书签 -> 恢复；否则只更新时间，不产生重复项
            old["deleted_at"] = 0
            old["updated_at"] = now
            if note:
                old["note"] = item["note"]
            item = old
        else:
            lst.insert(0, item)
        data[key] = lst
        if not _write_json(BOOKMARK_PATH, data):
            return {"ok": False, "error": "写不进书架目录，检查磁盘权限"}
    return {"ok": True, "item": item}


def remove_bookmark(key: str, bid: str) -> bool:
    """软删除：只置 deleted_at，数据还在文件里，将来可做「最近删除」。"""
    with _lock:
        data = _read_json(BOOKMARK_PATH)
        lst = data.get(key) or []
        hit = next((b for b in lst if b.get("id") == bid and not b.get("deleted_at")), None)
        if not hit:
            return False
        hit["deleted_at"] = int(time.time())
        hit["updated_at"] = hit["deleted_at"]
        return _write_json(BOOKMARK_PATH, data)
