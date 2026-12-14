# -*- coding: utf-8 -*-
"""把标注与生词导出成 Markdown / CSV / JSON / Zotero 等目标格式。"""
from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import datetime

TYPE_LABEL = {"highlight": "标注", "note": "笔记", "bookmark": "书签"}
TYPE_LABEL_EN = {"highlight": "Highlight", "note": "Note", "bookmark": "Bookmark"}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _safe(name: str) -> str:
    from .convert import safe_filename
    return safe_filename(name)


def _loc(item: dict) -> str:
    parts = []
    if item.get("page"):
        parts.append(f"第 {item['page']} 页")
    if item.get("location"):
        parts.append(f"位置 {item['location']}")
    return " · ".join(parts)


def _fmt_time(at) -> str:
    """unix 秒 → 本地时区 ISO8601（秒精度）。三种自产标注格式共用此口径。"""
    try:
        secs = float(at or 0)
    except (TypeError, ValueError):
        return ""
    if secs <= 0:
        return ""
    try:
        return datetime.fromtimestamp(secs).isoformat(timespec="seconds")
    except (OSError, OverflowError, ValueError):
        return ""


def _local_item(it: dict) -> dict:
    """自产标注单条归一化：旧记录缺字段时降级，三格式共用同一份口径。"""
    color = str(it.get("color") or "")
    style = str(it.get("style") or "") or "highlight"
    at = it.get("at") or 0
    return {
        "chapter": str(it.get("chapter") or ""),
        "text": str(it.get("text") or ""),
        "pre": str(it.get("pre") or ""),
        "post": str(it.get("post") or ""),
        "color": color,
        "style": style,
        "at": at,
        "time": _fmt_time(at),
    }


def local_annotations_md(groups: list[dict]) -> str:
    """阅读器自产标注 → 单个 Markdown 文件（不是按书拆分）。

    层级说明：这是**单文件多书**，所以标题必须比多文件的 highlights_markdown
    低一级 —— 文件标题占 H1，书名占 H2，章节占 H3。否则一篇文档里出现两个 H1，
    Markdown 结构错乱。

    同一本书的同一章节只出现一次标题（连续同章节的标注合并在一节下），
    否则每条标注各起一个同名标题 → 锚点重复、渲染成重复分节。
    """
    total = sum(len(g.get("items") or []) for g in groups)
    lines = ["# 我的标注", "", f"- 导出时间：{_now()}",
             f"- 书籍数：{len(groups)}　标注数：{total}", ""]
    for g in groups:
        title = str(g.get("title") or "")
        author = str(g.get("author") or "") or "未知作者"
        lines.extend([f"## {title}", "", f"> {author}", ""])
        last_chapter = None
        for raw in (g.get("items") or []):
            it = _local_item(raw)
            chapter = it["chapter"]
            if chapter and chapter != last_chapter:
                lines.extend([f"### {chapter}", ""])
            last_chapter = chapter
            lines.append(f"> {it['text'] or '（无内容）'}")
            if it["pre"]:
                lines.append(f"> 前：{it['pre']}")
            if it["post"]:
                lines.append(f"> 后：{it['post']}")
            meta = [f"颜色：{it['color'] or '默认'}", f"样式：{it['style']}",
                    f"时间：{it['time'] or '—'}"]
            lines.extend([f"<sub>{' · '.join(meta)}</sub>", ""])
    return "\n".join(lines)


def local_annotations_csv(groups: list[dict]) -> str:
    """阅读器自产标注 → CSV 文本；编码由调用方用 utf-8-sig 补 BOM。"""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["书名", "作者", "章节", "原文", "前文", "后文", "颜色", "样式", "时间"])
    for g in groups:
        for raw in (g.get("items") or []):
            it = _local_item(raw)
            w.writerow([g.get("title") or "", g.get("author") or "", it["chapter"],
                        it["text"], it["pre"], it["post"], it["color"],
                        it["style"], it["time"]])
    return buf.getvalue()


def local_annotations_json(groups: list[dict]) -> str:
    """阅读器自产标注 → JSON 文本（UTF-8 无 BOM）。"""
    books = []
    for g in groups:
        books.append({
            "title": g.get("title") or "",
            "author": g.get("author") or "",
            "items": [_local_item(raw) for raw in (g.get("items") or [])],
        })
    return json.dumps({
        "generator": "Kindle 桥 · 我的标注",
        "exported_at": _now(),
        "books": books,
    }, ensure_ascii=False, indent=2)


def highlights_markdown(groups: list[dict], device: dict | None = None) -> dict[str, str]:
    """每本书一个 Markdown 文件，外加一个总索引。"""
    files: dict[str, str] = {}
    index_lines = ["# Kindle 标注导出", ""]
    if device:
        index_lines.append(f"- 设备：{device.get('name', 'Kindle')}（{device.get('root', '')}）")
    index_lines.append(f"- 导出时间：{_now()}")
    index_lines.append(f"- 书籍数：{len(groups)}　标注数：{sum(len(g['items']) for g in groups)}")
    index_lines.append("")
    index_lines.append("## 目录")
    for g in groups:
        title = g["title"]
        index_lines.append(f"- [{title}](#{_safe(title)}) — {len(g['items'])} 条")
    index_lines.append("")

    for g in groups:
        title = g["title"]
        author = g.get("author") or "未知作者"
        lines = [f"# {title}", "", f"> {author}", ""]
        for it in g["items"]:
            label = TYPE_LABEL.get(it["type"], "标注")
            meta = " · ".join(x for x in (_loc(it), it.get("added_at", "")) if x)
            text = it["text"] or "（无内容）"
            if it["type"] == "highlight":
                lines.append(f"> {text}")
            else:
                lines.append(f"**{label}**：{text}")
            if meta:
                lines.append(f"<sub>{label} · {meta}</sub>")
            lines.append("")
        files[f"标注/{_safe(title)}.md"] = "\n".join(lines)

    files["标注/全部标注.md"] = "\n".join(index_lines)
    return files


def highlights_csv(groups: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["书名", "作者", "类型", "页码", "位置", "时间", "内容"])
    for g in groups:
        for it in g["items"]:
            w.writerow([g["title"], g.get("author", ""), TYPE_LABEL.get(it["type"], ""),
                        it.get("page", ""), it.get("location", ""), it.get("added_at", ""),
                        it["text"]])
    return buf.getvalue()


def highlights_json(groups: list[dict], device: dict | None = None) -> str:
    return json.dumps({
        "generator": "Kindle 桥",
        "exported_at": _now(),
        "device": device or {},
        "books": groups,
    }, ensure_ascii=False, indent=2)


def weread_text(groups: list[dict]) -> str:
    """生成可直接粘贴到微信读书「想法/笔记」的纯文本。"""
    out = []
    out.append("我的 Kindle 读书笔记")
    out.append(f"导出时间：{_now()}")
    out.append("")
    for g in groups:
        out.append("=" * 28)
        out.append(f"《{g['title']}》")
        if g.get("author"):
            out.append(g["author"])
        out.append("=" * 28)
        out.append("")
        n = 0
        for it in g["items"]:
            if it["type"] != "highlight" or not it["text"]:
                continue
            n += 1
            out.append(f"{n}. {it['text']}")
        if n == 0:
            out.append("（本书暂无划线摘录）")
        out.append("")
    return "\n".join(out)


def vocab_markdown(words: list[dict]) -> str:
    lines = ["# Kindle 生词本", "", f"导出时间：{_now()}　共 {len(words)} 个词", ""]
    for w in words:
        head = f"## {w['word']}"
        meta = []
        if w.get("lang"):
            meta.append("中文" if w["lang"] == "zh" else "英文")
        if w.get("lookups"):
            meta.append(f"查询 {w['lookups']} 次")
        if w.get("last_lookup"):
            meta.append(w["last_lookup"])
        lines.append(head)
        if meta:
            lines.append(f"<sub>{' · '.join(meta)}</sub>")
        for c in w.get("contexts", []):
            lines.append(f"> {c['text']}")
            if c.get("book"):
                lines.append(f"> —— 《{c['book']}》")
        lines.append("")
    return "\n".join(lines)


def vocab_csv(words: list[dict]) -> str:
    """Anki / Excel 友好的 CSV。"""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["单词", "语言", "查询次数", "最近查询", "首条例句", "出处"])
    for it in words:
        ctx = it.get("contexts") or [{}]
        w.writerow([it["word"], "中文" if it.get("lang") == "zh" else "英文",
                    it.get("lookups", 0), it.get("last_lookup", ""),
                    ctx[0].get("text", ""), ctx[0].get("book", "")])
    return buf.getvalue()


def vocab_anki_csv(words: list[dict]) -> str:
    """Anki 导入用（正面 / 背面 / 标签，制表符分隔）。"""
    buf = io.StringIO()
    buf.write("#separator:tab\n#html:false\n#columns:正面\t背面\t标签\n")
    for it in words:
        ctx = (it.get("contexts") or [{}])[0]
        back = ctx.get("text", "")
        if ctx.get("book"):
            back = f"{back}\n——《{ctx['book']}》" if back else f"——《{ctx['book']}》"
        tag = "kindle " + ("中文" if it.get("lang") == "zh" else "英文")
        buf.write(f"{it['word']}\t{back}\t{tag}\n")
    return buf.getvalue()


def make_zip(files: dict[str, str]) -> bytes:
    """把 {相对路径: 文本} 打包成 zip 字节流。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, content in files.items():
            zf.writestr(path, content.encode("utf-8"))
    return buf.getvalue()


def build_export(kind: str, groups: list[dict], words: list[dict],
                 device: dict | None = None) -> tuple[str, bytes, str]:
    """返回 (下载文件名, 字节内容, MIME)。kind 见常见取值。"""
    dev = device or {}
    # F-03：自产标注（Tauri 阅读器划词）单独三分支；只吃 groups，绝不碰 dev。
    if kind == "local-annotations-md":
        return ("我的标注.md", local_annotations_md(groups).encode("utf-8"), "text/markdown")
    if kind == "local-annotations-csv":
        return ("我的标注.csv", local_annotations_csv(groups).encode("utf-8-sig"), "text/csv")
    if kind == "local-annotations-json":
        return ("我的标注.json", local_annotations_json(groups).encode("utf-8"), "application/json")
    if kind == "highlights-md":
        return ("Kindle标注_Markdown.zip", make_zip(highlights_markdown(groups, dev)), "application/zip")
    if kind == "highlights-csv":
        return ("Kindle标注.csv", highlights_csv(groups).encode("utf-8-sig"), "text/csv")
    if kind == "highlights-json":
        return ("Kindle标注.json", highlights_json(groups, dev).encode("utf-8"), "application/json")
    if kind == "weread-txt":
        return ("微信读书笔记.txt", weread_text(groups).encode("utf-8"), "text/plain")
    if kind == "vocab-csv":
        return ("Kindle生词本.csv", vocab_csv(words).encode("utf-8-sig"), "text/csv")
    if kind == "vocab-anki":
        return ("Kindle生词_Anki.txt", vocab_anki_csv(words).encode("utf-8"), "text/plain")
    if kind == "vocab-md":
        return ("Kindle生词本.md", vocab_markdown(words).encode("utf-8"), "text/markdown")
    if kind == "all":
        files = {}
        files.update(highlights_markdown(groups, dev))
        files["标注/Kindle标注.csv"] = highlights_csv(groups)
        files["标注/Kindle标注.json"] = highlights_json(groups, dev)
        files["微信读书笔记.txt"] = weread_text(groups)
        files["生词本/Kindle生词本.md"] = vocab_markdown(words)
        files["生词本/Kindle生词本.csv"] = vocab_csv(words)
        files["生词本/Kindle生词_Anki.txt"] = vocab_anki_csv(words)
        return ("Kindle桥_全部导出.zip", make_zip(files), "application/zip")
    raise ValueError(f"未知导出类型: {kind}")
