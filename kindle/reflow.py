# -*- coding: utf-8 -*-
"""结构化重排引擎：把「正文塞进一个超长 <p>」的电子书重排成有层级的 EPUB。

背景：
  Gutenberg 版《唐诗三百首》把 320 首诗全塞进一个 <p>（15284 字符），
  只用换行分隔「编号 / 诗题 / 作者：XX / 诗句」。foliate 渲染出来是一大坨，
  NCX 目录也只有一条 license —— 既没法读，也没法目录跳转。

本模块做两件事：
  1. detect()  —— 判断一份 EPUB 是不是这种「塞单段」的坏结构；
  2. reflow()  —— 解析出「书籍 → 卷 → 诗题 → 作者 → 正文」结构，
     生成带 h1/h2/h3 标题层级、段落间距、分隔线的规范 EPUB，
     NCX 目录可以多层级（卷 → 每首诗），每首诗可独立跳转。

设计要点：
  - 不依赖第三方库，纯标准库（zipfile/re/xml），能被 PyInstaller 直接打包；
  - 不修改原文件，产物写到缓存目录，失败就回退原书；
  - 解析只认「NNN 编号行」这种强特征，宁可漏判也不误判，
    普通小说/散文 EPUB 不会被误伤。
"""
from __future__ import annotations

import os
import re
import uuid
import zipfile
import xml.etree.ElementTree as ET

# 三位编号独占一行，如 001 / 320
_NUM_RE = re.compile(r"^\s*(\d{2,4})\s*$")
# 作者行：作者：張九齡 / Author: xxx
_AUTHOR_RE = re.compile(r"^\s*(作者|Author|author)\s*[:：]\s*(.+?)\s*$")
# 卷标记：五言古诗、七言律诗、卷一、第X卷 等
_VOLUME_RE = re.compile(
    r"^\s*(卷[一二三四五六七八九十百〇零\d]+|第\s*[一二三四五六七八九十百〇零\d]+\s*卷|"
    r"[五七]言[古律][诗文]|[五七]言绝句|乐府|古绝|律绝)\s*$"
)
# 判定「塞单段」的阈值：单个纯文本段落超过此字符数
_DUMP_PARA_CHARS = 1200
# 一份文本里至少这么多编号行才认定是诗词合集
_MIN_POEMS = 8


def _esc(text: str) -> str:
    text = text or ""
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _uuid() -> str:
    return str(uuid.uuid4())


def _stored_zipinfo(name: str) -> zipfile.ZipInfo:
    zi = zipfile.ZipInfo(name)
    zi.compress_type = zipfile.ZIP_STORED
    return zi


def _xhtml_text(blob: bytes) -> str:
    """从 XHTML 里抽出可读正文（去标签、保留换行、去脚本样式）。"""
    try:
        s = blob.decode("utf-8", "replace")
    except Exception:                                   # noqa: BLE001
        return ""
    s = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>", "", s)
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</(p|div|h[1-6]|li|tr)>", "\n", s)
    s = re.sub(r"(?s)<[^>]+>", "", s)
    s = (s.replace("&nbsp;", " ").replace("&amp;", "&")
         .replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"'))
    return s


def read_epub_text(path: str) -> tuple[str, str, str]:
    """返回 (书名, 作者, 正文全文)。正文按 spine 顺序拼接。"""
    title = author = ""
    texts: list[str] = []
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            # 元数据
            for n in names:
                if n.lower().endswith("content.opf"):
                    try:
                        root = ET.fromstring(z.read(n))
                        for el in root.iter():
                            tag = el.tag.rsplit("}", 1)[-1]
                            if tag == "title" and not title:
                                title = (el.text or "").strip()
                            elif tag == "creator" and not author:
                                author = (el.text or "").strip()
                    except Exception:                   # noqa: BLE001
                        pass
                    break
            # 正文：取所有 xhtml，按文件名排序（Gutenberg 的编号即章节顺序）
            xs = sorted(n for n in names
                        if n.lower().endswith((".xhtml", ".html", ".htm")))
            for n in xs:
                texts.append(_xhtml_text(z.read(n)))
    except (OSError, zipfile.BadZipFile):
        return "", "", ""
    return title, author, "\n".join(texts)


def detect(path: str) -> dict:
    """检测是否为「塞单段」的诗词合集。返回 {is_dump, poems, reason}。"""
    title, author, text = read_epub_text(path)
    if not text:
        return {"is_dump": False, "poems": 0, "reason": "no-text"}
    lines = [ln for ln in text.split("\n") if ln.strip()]
    nums = [i for i, ln in enumerate(lines) if _NUM_RE.match(ln)]
    poem_count = len(nums)
    # 统计超长段落：整份文本里最大的「无换行大块」字符数。
    # 真实 Gutenberg 诗词书的正文是单个 <p> 内用 \n 分隔，_xhtml_text 会保留
    # 这些 \n；但被切开的每段仍很短。故同时看「编号行占比」这个强特征：
    # 诗词合集里几乎每 8-12 行就有一个 NNN 编号行，普通书不会有这种密度。
    biggest = max((len(ln) for ln in lines), default=0)
    total_chars = sum(len(ln) for ln in lines)
    # 编号行之间的平均间隔（越小越像诗词合集）
    gaps = [nums[i + 1] - nums[i] for i in range(len(nums) - 1)] if nums else []
    avg_gap = sum(gaps) / len(gaps) if gaps else 0
    # 强特征：编号行密集（每首平均 25 行内出现下一个编号）+ 正文总量够大。
    # 普通书即使偶尔出现「123」这样的行，也不会有几十个等距编号。
    dense_numbers = (
        poem_count >= _MIN_POEMS
        and 0 < avg_gap <= 25
        and total_chars >= 600
    )
    is_dump = dense_numbers or (poem_count >= _MIN_POEMS and biggest >= _DUMP_PARA_CHARS)
    return {"is_dump": is_dump, "poems": poem_count,
            "biggest_para": biggest, "avg_gap": round(avg_gap, 1),
            "total_chars": total_chars, "title": title, "author": author,
            "reason": "dump" if is_dump else "normal"}


def parse_poems(text: str) -> tuple[list[dict], list[str]]:
    """把纯文本解析成 [{no, title, author, lines}] 与卷标题列表。

    识别规则（按优先级）：
      编码行 NNN    → 开启新诗
      作者行        → 记录作者
      卷标记行      → 记录当前卷
      "书名/版权"   → 跳过
      其余非空行    → 诗句
    """
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").split("\n")]
    # 截掉 Gutenberg 版权尾巴（LICENSE / END OF ... EBOOK 之后都不是正文）。
    # 注意不能匹配 START OF ... —— 那个标记在正文之前，会误砍正文。
    _cut = re.compile(r"THE FULL PROJECT GUTENBERG|END OF THE PROJECT GUTENBERG", re.I)
    for i, ln in enumerate(lines):
        if _cut.search(ln):
            lines = lines[:i]
            break
    poems: list[dict] = []
    volumes: list[str] = []
    cur: dict | None = None
    volume = ""
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        m = _NUM_RE.match(s)
        if m:
            if cur and cur.get("lines"):
                poems.append(cur)
            cur = {"no": m.group(1), "title": "", "author": "", "lines": [],
                   "volume": volume}
            continue
        ma = _AUTHOR_RE.match(s)
        if ma and cur is not None:
            cur["author"] = ma.group(2).strip()
            continue
        mv = _VOLUME_RE.match(s)
        if mv:
            volume = s
            if volume not in volumes:
                volumes.append(volume)
            if cur is not None:
                cur["volume"] = volume
            continue
        if cur is None:
            continue
        if not cur["title"]:
            # 编号后的第一行非空文本视为诗题；排除明显的版权/页眉
            if re.search(r"(PROJECT GUTENBERG| ebook|LICENSE|www\.)", s, re.I):
                continue
            cur["title"] = s
        else:
            cur["lines"].append(s)
    if cur and cur.get("lines"):
        poems.append(cur)
    # 没显式卷标记时，按每 40 首一卷（避免目录过长）
    if not volumes and poems:
        for i in range(0, len(poems), 40):
            volumes.append(f"第 {i // 40 + 1} 卷")
        for i, p in enumerate(poems):
            p["volume"] = volumes[i // 40]
    else:
        # 有卷标记时，卷标题按出现顺序补齐到每首诗
        for p in poems:
            if not p.get("volume") and volumes:
                p["volume"] = volumes[0]
    return poems, volumes


# ---------------------------------------------------------------------------
# 生成规范 EPUB（书籍 → 卷 → 诗题 → 作者 → 正文，多层级 NCX）

_STYLE = """\
body { margin: 1.1em 1.4em; line-height: 1.9; font-family: serif; }
.book-title { font-size: 1.6em; font-weight: bold; text-align: center;
              margin: 1.6em 0 1.2em; }
.volume-title { font-size: 1.3em; font-weight: bold; text-align: center;
                margin: 2em 0 1.2em; padding-top: 1em; border-top: 2px solid #888; }
.poem { margin: 0 0 1.6em; padding: 0.6em 0; border-bottom: 1px dashed #ccc; }
.poem h3 { font-size: 1.12em; font-weight: bold; margin: 0 0 0.35em; }
.poem .author { font-size: 0.9em; color: #666; margin: 0 0 0.6em; }
.poem p { margin: 0; text-indent: 0; }
"""


def _poem_xhtml(title: str, volume: str, poems: list[dict]) -> str:
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" '
        '"http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">',
        '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="zh">',
        "<head><meta charset=\"utf-8\"/>",
        f"  <title>{_esc(title)} · {_esc(volume)}</title>",
        '  <link rel="stylesheet" type="text/css" href="style.css"/>',
        "</head><body>",
    ]
    if volume:
        parts.append(f'  <h2 class="volume-title" id="vol">{_esc(volume)}</h2>')
    for p in poems:
        no = p.get("no", "")
        pt = p.get("title") or (f"第 {no} 首" if no else "无题")
        anchor = f"poem-{no}" if no else f"poem-{abs(hash(pt)) % 100000}"
        parts.append(f'  <div class="poem" id="{_esc(anchor)}">')
        parts.append(f'    <h3>{_esc(no + " " if no else "")}{_esc(pt)}</h3>')
        if p.get("author"):
            parts.append(f'    <p class="author">作者：{_esc(p["author"])}</p>')
        for ln in p.get("lines", []):
            parts.append(f"    <p>{_esc(ln)}</p>")
        parts.append("  </div>")
    parts += ["</body></html>\n"]
    return "\n".join(parts)


def build_structured_epub(title: str, author: str, poems: list[dict],
                          volumes: list[str], out: str) -> dict:
    """生成多层级 EPUB：卷作为 spine section，诗作为 NCX 三级 navPoint。"""
    if not poems:
        return {"ok": False, "error": "没有可打包的诗"}

    # 按卷分组，保持卷出现顺序
    groups: dict[str, list[dict]] = {}
    order: list[str] = []
    for p in poems:
        v = p.get("volume") or (volumes[0] if volumes else "卷一")
        if v not in groups:
            groups[v] = []
            order.append(v)
        groups[v].append(p)

    manifest, spine, navpoints = [], [], []
    order_no = 1
    for i, vol in enumerate(order, 1):
        fid = f"vol{i:04d}"
        href = f"{fid}.xhtml"
        manifest.append(
            f'    <item id="{fid}" href="{href}" media-type="application/xhtml+xml"/>')
        spine.append(f'    <itemref idref="{fid}"/>')
        # 卷级 navPoint
        navpoints.append(
            f'    <navPoint id="nav-vol-{i}" playOrder="{order_no}">\n'
            f"      <navLabel><text>{_esc(vol)}</text></navLabel>\n"
            f'      <content src="{href}"/>\n')
        order_no += 1
        # 诗级 navPoint（缩进的二级项）
        for p in groups[vol]:
            no = p.get("no", "")
            anchor = f"poem-{no}" if no else f"poem-{abs(hash(p.get('title',''))) % 100000}"
            label = p.get("title") or f"第 {no} 首"
            navpoints.append(
                f'      <navPoint id="nav-poem-{_esc(no or str(order_no))}-{order_no}" '
                f'playOrder="{order_no}">\n'
                f"        <navLabel><text>{_esc(label)}</text></navLabel>\n"
                f'        <content src="{href}#{_esc(anchor)}"/>\n'
                "      </navPoint>")
            order_no += 1
        navpoints.append("    </navPoint>")

    safe_title = _esc(title or "电子书")
    safe_author = _esc(author or "")
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="bookid">\n'
        '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:opf="http://www.idpf.org/2007/opf">\n'
        f"    <dc:title>{safe_title}</dc:title>\n"
        f'    <dc:creator opf:role="aut">{safe_author}</dc:creator>\n'
        "    <dc:language>zh</dc:language>\n"
        f"    <dc:identifier id=\"bookid\">urn:uuid:{_uuid()}</dc:identifier>\n"
        "  </metadata>\n"
        "  <manifest>\n"
        '    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>\n'
        '    <item id="css" href="style.css" media-type="text/css"/>\n'
        + "\n".join(manifest) + "\n"
        "  </manifest>\n"
        '  <spine toc="ncx">\n' + "\n".join(spine) + "\n  </spine>\n"
        "</package>\n"
    )
    ncx = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
        "  <head>\n"
        f'    <meta name="dtb:uid" content="urn:uuid:{_uuid()}"/>\n'
        f'    <meta name="dtb:depth" content="2"/>\n'
        "  </head>\n"
        f"  <docTitle><text>{safe_title}</text></docTitle>\n"
        "  <navMap>\n" + "\n".join(navpoints) + "\n  </navMap>\n"
        "</ncx>\n"
    )
    container = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">\n'
        '  <rootfiles><rootfile full-path="OEBPS/content.opf" '
        'media-type="application/oebps-package+xml"/></rootfiles>\n'
        "</container>\n"
    )
    try:
        os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
        tmp = out + ".part"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(_stored_zipinfo("mimetype"), b"application/epub+zip")
            z.writestr("META-INF/container.xml", container.encode("utf-8"))
            z.writestr("OEBPS/content.opf", opf.encode("utf-8"))
            z.writestr("OEBPS/toc.ncx", ncx.encode("utf-8"))
            z.writestr("OEBPS/style.css", _STYLE.encode("utf-8"))
            for i, vol in enumerate(order, 1):
                z.writestr(f"OEBPS/vol{i:04d}.xhtml",
                           _poem_xhtml(title, vol, groups[vol]).encode("utf-8"))
        os.replace(tmp, out)
    except (OSError, zipfile.BadZipFile) as ex:
        return {"ok": False, "error": f"打包失败：{ex}"}
    return {"ok": True, "out": out, "poems": len(poems),
            "volumes": len(order), "size": os.path.getsize(out)}


def reflow(src: str, out: str) -> dict:
    """检测并重排一份 EPUB；非塞单段结构直接返回 {ok:False, need_reflow:False}。"""
    det = detect(src)
    if not det.get("is_dump"):
        return {"ok": False, "need_reflow": False, "reason": det.get("reason", "normal")}
    title, author, text = det.get("title", ""), det.get("author", ""), read_epub_text(src)[2]
    poems, volumes = parse_poems(text)
    if len(poems) < _MIN_POEMS:
        return {"ok": False, "need_reflow": False, "reason": "too-few-poems"}
    res = build_structured_epub(title or "电子书", author, poems, volumes, out)
    if res.get("ok"):
        res["need_reflow"] = True
        res["detected_poems"] = det.get("poems")
    return res
