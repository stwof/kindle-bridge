# -*- coding: utf-8 -*-
"""阅读器内嵌字典查询 —— 离线优先，可选挂载 CC-CEDICT。

设计目标（与「阅读器要流畅」强相关）：
  · 查询本身纯内存、O(1) 哈希查找，**不**做任何阻塞式联网；
  · 数据懒加载、进程内缓存，首次查询后才建索引，之后每次查询瞬时；
  · 前端用同一个词做缓存，重复查词不重复打后端。

数据分层：
  1. 内置离线词表 data/quickdict.json（随包发布，零网络，立即可用，覆盖常用中英词汇）；
  2. 随包 CC-CEDICT 数据 data/cc-cedict.txt.gz（CC BY-SA 4.0，约 12.5 万条汉英词条，
     含繁简双词头，见 THIRD_PARTY_NOTICES.md）；
  3. 用户自建 StarDict：dictionary/ 下的 .ifo/.idx/.dict（走 dictbuild.py 生成）。

对外接口：
  lookup(word)   完整释义
  suggest(word)  前缀联想
  segment(text, index) 光标处最长词（中文正向最大匹配）
  stats() / warmup()  词库状态与预热
"""
from __future__ import annotations

import bisect
import gzip
import json
import os
import re
import struct

from . import paths as _paths

HERE = os.path.dirname(os.path.abspath(__file__))
_QUICK_PATH = os.path.join(HERE, "data", "quickdict.json")
_CEDICT_PATH = os.path.join(HERE, "data", "cc-cedict.txt.gz")

# 进程内缓存（只建一次）
_cache: dict = {
    "quick": None, "stardict": None, "cedict": None,
    "keys": None, "ready": False, "note": "",
}

_WS_RE = re.compile(r"^[\s\W]+|[\s\W]+$", re.UNICODE)
_CEDICT_RE = re.compile(r"^(\S+)\s+(\S+)\s+\[([^\]]*)\]\s+/(.*)/")


def _load_quick() -> dict:
    try:
        with open(_QUICK_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _load_cedict() -> dict:
    """解析 CC-CEDICT gzip 原文为 {词头: '[pinyin] /释义/'}。

    原文件保持原样随包发布（不改写、不裁剪），满足 CC BY-SA 4.0 的署名与相同方式共享要求。
    繁体与简体词头都建键，因此繁体书也能查到。
    """
    if not os.path.isfile(_CEDICT_PATH):
        return {}
    out: dict = {}
    try:
        with gzip.open(_CEDICT_PATH, "rt", encoding="utf-8") as f:
            for line in f:
                if not line or line.startswith("#"):
                    continue
                m = _CEDICT_RE.match(line.rstrip("\r\n"))
                if not m:
                    continue
                trad, simp, pinyin, defs = m.groups()
                entry = f"[{pinyin}] /{defs}/" if pinyin else f"/{defs}/"
                out.setdefault(simp, entry)
                if trad != simp:
                    out.setdefault(trad, entry)
    except (OSError, EOFError, UnicodeError):
        return {}
    return out


def _scan_stardict() -> dict:
    """找数据目录下 dictionary/ 里的 StarDict 三件套（.ifo/.idx/.dict）。"""
    root = _paths.data_dir()
    droot = os.path.join(root, "dictionary")
    out: dict = {}
    if not os.path.isdir(droot):
        return out
    for sub in sorted(os.listdir(droot)):
        folder = os.path.join(droot, sub)
        if not os.path.isdir(folder):
            continue
        ifos = [f for f in os.listdir(folder) if f.lower().endswith(".ifo")]
        if not ifos:
            continue
        base = os.path.splitext(ifos[0])[0]
        idx = os.path.join(folder, base + ".idx")
        dic = os.path.join(folder, base + ".dict")
        if os.path.isfile(idx) and os.path.isfile(dic):
            out[sub] = (idx, dic)
    return out


def _read_def(defpath: str, offset: int, length: int) -> str:
    with open(defpath, "rb") as f:
        f.seek(offset)
        return f.read(length).decode("utf-8", "replace")


def _build_index() -> None:
    quick = _load_quick()
    cedict = _load_cedict()
    stardict: dict = {}
    note_parts = []
    for name, (idxp, dicp) in _scan_stardict().items():
        index: dict = {}
        try:
            with open(idxp, "rb") as f:
                data = f.read()
        except Exception:
            continue
        # StarDict .idx： 词头\0 + offset(4 字节大端) + length(4 字节大端)，按词头排序
        i, n = 0, len(data)
        while i < n:
            j = data.find(b"\x00", i)
            if j < 0:
                break
            word = data[i:j].decode("utf-8", "replace")
            if j + 9 <= n:
                offset, length = struct.unpack(">II", data[j + 1:j + 9])
                index[word] = (dicp, offset, length)
            i = j + 9
        stardict[name] = index
        note_parts.append(f"{name}({len(index)})")

    if cedict:
        note_parts.append(f"CC-CEDICT({len(cedict)})")
    keys = set(quick) | set(cedict)
    for index in stardict.values():
        keys.update(index)
    _cache["quick"] = quick
    _cache["cedict"] = cedict
    _cache["stardict"] = stardict
    _cache["keys"] = sorted(keys)
    _cache["note"] = "、".join(note_parts)
    _cache["ready"] = True


def _ensure() -> dict:
    if not _cache["ready"]:
        _build_index()
    return _cache


def _clean(word: str) -> str:
    w = (word or "").strip()
    return _WS_RE.sub("", w)


# 拼音标注： [ni3 hao3] → [nǐ hǎo]，让界面显示更接近纸书词典
_TONE = {
    "a1": "ā", "a2": "á", "a3": "ǎ", "a4": "à",
    "e1": "ē", "e2": "é", "e3": "ě", "e4": "è",
    "i1": "ī", "i2": "í", "i3": "ǐ", "i4": "ì",
    "o1": "ō", "o2": "ó", "o3": "ǒ", "o4": "ò",
    "u1": "ū", "u2": "ú", "u3": "ǔ", "u4": "ù",
    "v1": "ǖ", "v2": "ǘ", "v3": "ǚ", "v4": "ǜ",
}


def _tone_marks(text: str) -> str:
    return _apply_tones(text) if text else ""


def _apply_tones(text: str) -> str:
    out = []
    for part in text.split():
        core, _, tone = part[:-1], part[-1:], ""
        if part and part[-1] in "12345":
            core, tone = part[:-1], part[-1]
        else:
            core, tone = part, ""
        if tone and tone != "5":
            # 依次尝试 a/o/e/i/u/v 标调（汉语拼音标调规则：a > o > e > i/u > v）
            for vowel in ("a", "o", "e", "i", "u", "v"):
                idx = core.find(vowel)
                if idx >= 0:
                    core = core[:idx] + _TONE.get(vowel + tone, vowel) + core[idx + 1:]
                    break
        out.append(core + ("·" if tone == "5" and core else ""))
    return " ".join(out)


def _split_entry(text: str) -> tuple[str, list[str]]:
    """从 '[pinyin] /a/b/' 中拆出拼音与释义列表。"""
    phonetic = ""
    m = re.match(r"^\[([^\]]*)\]\s*", text)
    if m:
        phonetic = _tone_marks(m.group(1))
        text = text[m.end():]
    parts = []
    for part in text.split("/"):
        part = part.strip()
        if part and part not in parts:
            parts.append(part)
    return phonetic, parts


def lookup(word: str) -> dict:
    """返回统一结构：found/word/phonetic/entries/definition/note/source/suggestions。

    entries 保留为字符串列表（老接口兼容），definition 是带序号的展示文本。
    """
    w = _clean(word)
    if not w:
        return {"found": False, "word": "", "phonetic": "", "entries": [],
                "definition": "", "note": "", "source": "", "suggestions": []}
    c = _ensure()
    raw: list[tuple[str, str]] = []

    def add_from(mapping, source: str, keys) -> bool:
        hit = False
        for key in keys:
            if key in mapping:
                raw.append((str(mapping[key]), source))
                hit = True
        return hit

    keys = dict.fromkeys([w, w.lower(), w.upper()])
    add_from(c["quick"], "内置词表", keys)
    add_from(c["cedict"], "CC-CEDICT", keys)
    for _name, index in c["stardict"].items():
        add_from(index, _name, keys)

    # 英文短语整句没查到时，退回最后一个单词
    if not raw and " " in w:
        return lookup(w.split(" ")[-1])

    entries: list[str] = []
    phonetics: list[str] = []
    sources: list[str] = []
    for text, source in raw:
        ph, parts = _split_entry(text)
        if ph and ph not in phonetics:
            phonetics.append(ph)
        if source not in sources:
            sources.append(source)
        for part in parts:
            if part not in entries:
                entries.append(part)

    definition = "\n".join(f"{i + 1}. {e}" for i, e in enumerate(entries))
    return {
        "found": bool(entries),
        "word": w,
        "phonetic": "  ".join(phonetics),
        "entries": entries,
        "definition": definition,
        "note": c["note"],
        "source": " · ".join(sources),
        "suggestions": suggest(w) if not entries else [],
    }


def register_dict(name: str, entries: dict) -> None:
    """插件词条注入（P3-13）。

    复用现有 stardict 索引链，lookup / suggest / stats 无需改动；同名词典覆盖升级。
    """
    if not name or not isinstance(entries, dict):
        raise ValueError("词典插件需要 name 与 entries 对象")
    cache = _ensure()
    cache.setdefault("stardict", {})[name] = dict(entries)


def suggest(word: str, limit: int = 8) -> list[str]:
    """前缀联想，按词长再按字典序排列，短词优先。"""
    c = _ensure()
    w = _clean(word)
    if not w:
        return []
    keys = c["keys"] or []
    i = bisect.bisect_left(keys, w)
    out = []
    while i < len(keys) and keys[i].startswith(w) and len(out) < limit:
        if keys[i] != w:
            out.append(keys[i])
        i += 1
    return out


def segment(text: str, index: int = 0) -> str:
    """取光标处的词：中文用正向最大匹配，英文用连续字母数字。

    这样读者不必精确拖选——双击汉字或点一下就能取到词，配合词典面板非常顺手。
    """
    c = _ensure()
    s = text or ""
    if not s:
        return ""
    i = max(0, min(int(index), len(s) - 1))
    if s[i].isspace() or not s[i].isalnum():
        return ""
    # 英文：向两侧扩展到连续字母数字
    if s[i].isascii():
        lo, hi = i, i + 1
        while lo > 0 and s[lo - 1].isascii() and s[lo - 1].isalnum():
            lo -= 1
        while hi < len(s) and s[hi].isascii() and s[hi].isalnum():
            hi += 1
        return s[lo:hi]
    # 中文：从光标起最长匹配；再往左兼容「点在词中间」的情况
    cedict, quick = c["cedict"] or {}, c["quick"] or {}
    stardict = c["stardict"] or {}

    def known(cand: str) -> bool:
        return cand in cedict or cand in quick or any(cand in idx for idx in stardict.values())

    for n in range(min(6, len(s) - i), 0, -1):
        cand = s[i:i + n]
        if known(cand):
            return cand
    for back in range(1, min(5, i) + 1):
        for n in range(min(6, i - back + 1), 1, -1):
            cand = s[i - back:i - back + n]
            if known(cand) and i - back + n > i:
                return cand
    return s[i]


def stats() -> dict:
    c = _ensure()
    return {
        "quick": len(c["quick"] or {}),
        "cedict": len(c["cedict"] or {}),
        "stardict": sum(len(x) for x in (c["stardict"] or {}).values()),
        "note": c["note"],
    }


def warmup() -> dict:
    """在后台线程里预建索引，避免首次查词时界面卡顿。"""
    return stats()
