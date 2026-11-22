# -*- coding: utf-8 -*-
"""纯 Python EPUB 文本内核。

桌面版不再使用 epub.js / iframe / 浏览器排版，因此这里把 EPUB 当作普通 ZIP：
container.xml → OPF → spine → XHTML，抽出标题、段落与目录，供 Tk 文本控件排版。

设计目标：
  - 零第三方依赖，离线可用；
  -  tolerant：烂尾标签、缺 nav、缺 NCX、quirks XHTML 都能尽量读；
  -  定位信息稳定：章节下标 + 段下标（写入进度/书签的 cfi 字符串）。
"""
from __future__ import annotations

import html
import os
import posixpath
import re
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Iterable
from xml.etree import ElementTree as ET

_SKIP = {"script", "style", "head", "title", "meta", "link"}
# 真正的段落边界：p / 标题 / 列表 / 引用 / 表格单元格 / 显式换行。
# div / section / article 只是布局容器，不能当段落，否则嵌套式排版会把正文
# 切成成百上千个单行块（部分商业 EPUB 就这样），表现为「排版错乱」。
_BLOCK = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote",
          "pre", "td", "th", "caption", "br"}
_CONTAINER = {"div", "section", "article", "main", "center", "figure", "figcaption"}
_SPACE_RE = re.compile(r"[ \t\u00a0]+")
_WS_RE = re.compile(r"\s+")
# 部分扫描版 EPUB 会在每个汉字间插空格，排版时必须在 CJK 之间吃掉它
_CJK_SPACE_RE = re.compile(r"(?<=[\u3400-\u9fff\u3040-\u30ff])[ \t]+(?=[\u3400-\u9fff\u3040-\u30ff])")
# Gutenberg 等公版书把版权/LICENSE 页放在卷首，其 <h1> 常被误当成章节标题
# （如《紅樓夢》显示「The Project Gutenberg eBook of 紅樓夢」占满工具栏）。
_BOILERPLATE_RE = re.compile(
    r"(project gutenberg|gutenberg.*license|^\s*license\b|all rights reserved|"
    r"^\s*copyright\b|^\s*contents?\b|table of contents|ebook of|"
    r"^\s*the full project|^\s*title page\b)", re.I)


def _local(tag: str) -> str:
    return tag.split("}")[-1].lower()


class _TextExtractor(HTMLParser):
    """把 XHTML 正文抽成块列表；保留标题层级与段落边界。

    与旧版最大的不同：``div/section/article`` 只作为容器，在闭合时才尝试 flush，
    因此不会因为出版社惯用的层层 div 而产生「一行一段」的碎块。
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict] = []
        self._buf: list[str] = []
        self._skip = 0
        self._tag_stack: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        t = _local(tag)
        self._tag_stack.append(t)
        if t in _SKIP:
            self._skip += 1
            return
        if t == "br":
            self._buf.append("\n")
            return
        if t in _BLOCK:
            self._flush()
        if t == "img":
            alt = dict(attrs or ()).get("alt") or ""
            self._buf.append(alt.strip() or "［图片］")

    def handle_startendtag(self, tag: str, attrs) -> None:
        t = _local(tag)
        if t == "img":
            alt = dict(attrs or ()).get("alt") or ""
            self._buf.append(alt.strip() or "［图片］")
        elif t == "br":
            self._buf.append("\n")
        elif t in _BLOCK:
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        t = _local(tag)
        if t in _SKIP and self._skip:
            self._skip -= 1
        if t == "br":
            return
        if t in _BLOCK or t in _CONTAINER:
            self._flush()
        if self._tag_stack:
            # 有些 XHTML 标签交错，简单弹到最近的同名标签即可
            if t in self._tag_stack:
                while self._tag_stack:
                    x = self._tag_stack.pop()
                    if x == t:
                        break
            else:
                self._tag_stack.pop()

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._buf.append(data)

    def _flush(self) -> None:
        raw = "".join(self._buf)
        self._buf.clear()
        text = raw.replace("\u3000", " ").replace("\r", "")
        kind = "body"
        for t in reversed(self._tag_stack):
            if t.startswith("h") and len(t) == 2 and t[1].isdigit():
                kind = "heading"
                break
            if t == "li":
                kind = "list"
                break
            if t in ("td", "th"):
                kind = "list"
                break
        # 扫描版常在每个汉字间插空格，只在「密集出现」时才清理；
        # 标题里的正常空格（如「第一章 初遇」）必须保留。
        if kind != "heading" and len(re.findall(
                r"[\u3400-\u9fff][ \t]+[\u3400-\u9fff]", text)) >= 3:
            text = _CJK_SPACE_RE.sub("", text)
        text = _SPACE_RE.sub(" ", text)
        text = "\n".join(_WS_RE.sub(" ", line).strip() for line in text.split("\n"))
        text = "\n".join(line for line in text.split("\n") if line).strip()
        if not text:
            return
        # 同一段里混合标题与正文时，短标题才按标题渲染，避免整章变大字
        if kind == "heading" and len(text) > 120:
            kind = "body"
        self.blocks.append({"kind": kind, "text": text})

    def finish(self) -> list[dict]:
        self._flush()
        # 连续重复的标题（出版社常在每页重复书名）只保留一次
        out: list[dict] = []
        for b in self.blocks:
            if out and b["kind"] == "heading" and out[-1]["text"] == b["text"]:
                continue
            out.append(b)
        return out


@dataclass
class Chapter:
    title: str
    href: str
    blocks: list[dict] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(b["text"] for b in self.blocks)

    def locator(self, para: int = 0, char: int = 0) -> str:
        return f"kb:{self.href}:{max(0, para)}:{max(0, char)}"

    @staticmethod
    def parse_locator(loc: str) -> tuple[str, int, int] | None:
        m = re.match(r"^kb:(.*):(\d+):(\d+)$", loc or "")
        if not m:
            return None
        try:
            return m.group(1), int(m.group(2)), int(m.group(3))
        except ValueError:
            return None


class EpubDocument:
    """一本 EPUB 的内存表示。构造失败会抛 ValueError，调用方负责提示。"""

    def __init__(self, path: str) -> None:
        self.path = os.path.abspath(path)
        if not zipfile.is_zipfile(self.path):
            raise ValueError("这不是一个有效的 EPUB（ZIP）文件")
        self.title = ""
        self.author = ""
        self.language = ""
        self.chapters: list[Chapter] = []
        self.toc: list[dict] = []
        self._by_href: dict[str, int] = {}
        self._load()

    # ------------------------------------------------------------------
    def _read(self, name: str) -> bytes:
        with zipfile.ZipFile(self.path) as zf:
            return zf.read(name)

    @staticmethod
    def _norm_href(base: str, href: str) -> str:
        href = href.split("#", 1)[0].split("?", 1)[0].replace("\\", "/")
        href = html.unescape(href).strip()
        if not href or href.startswith(("http:", "https:", "mailto:", "data:")):
            return ""
        return posixpath.normpath(posixpath.join(posixpath.dirname(base), href)).lstrip("/")

    @staticmethod
    def _decode(raw: bytes) -> str:
        # UTF-16 带 BOM 的书在旧版会被 latin-1 解成乱码，必须先判 BOM
        if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
            return raw.decode("utf-16", "replace")
        for enc in ("utf-8-sig", "utf-8", "gb18030", "big5", "cp1252", "latin-1"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", "replace")

    def _load(self) -> None:
        with zipfile.ZipFile(self.path) as zf:
            names = set(zf.namelist())
            opf = "OEBPS/content.opf"
            if "META-INF/container.xml" in names:
                root = ET.fromstring(zf.read("META-INF/container.xml"))
                for el in root.iter():
                    if _local(el.tag) == "rootfile":
                        opf = el.attrib.get("full-path") or opf
                        break
            if opf not in names:
                candidates = [n for n in names if n.lower().endswith(".opf")]
                if not candidates:
                    raise ValueError("EPUB 里找不到 OPF 书目文件")
                opf = sorted(candidates)[0]

            opf_xml = ET.fromstring(zf.read(opf))
            manifest: dict[str, tuple[str, str]] = {}
            spine: list[str] = []
            for el in opf_xml.iter():
                tag = _local(el.tag)
                if tag == "meta" and el.attrib.get("name", "").lower() in ("dc:title", "title") \
                        and not self.title:
                    self.title = (el.attrib.get("content") or "").strip()
                if tag == "title" and not self.title:
                    self.title = (el.text or "").strip()
                if tag == "creator" and not self.author:
                    self.author = (el.text or "").strip()
                if tag == "language" and not self.language:
                    self.language = (el.text or "").strip()
                if tag == "item":
                    iid = el.attrib.get("id", "")
                    href = el.attrib.get("href", "")
                    if iid and href:
                        manifest[iid] = (href, el.attrib.get("media-type", ""))
                if tag == "itemref":
                    if el.attrib.get("linear", "yes").lower() != "no":
                        spine.append(el.attrib.get("idref", ""))

            # 没有 spine 时退回 manifest 里所有 XHTML
            if not spine:
                spine = [i for i, (_, mt) in manifest.items()
                         if "html" in mt or mt in ("application/xhtml+xml", "text/html")]

            for iid in spine:
                item = manifest.get(iid)
                if not item:
                    continue
                href_raw, media = item
                href = self._norm_href(opf, href_raw)
                if not href or href not in names:
                    continue
                if "html" not in media and not href.lower().endswith((".html", ".xhtml", ".htm")):
                    continue
                extractor = _TextExtractor()
                try:
                    extractor.feed(self._decode(zf.read(href)))
                except Exception:
                    pass
                blocks = extractor.finish()
                # 封面页/空白页没有任何正文，留着只会让用户“翻页没内容”，直接丢掉
                if not blocks:
                    continue
                # 优先用真正的章节标题；跳过卷首的版权/许可样板页标题
                title = next((b["text"] for b in blocks
                              if b["kind"] == "heading"
                              and not _BOILERPLATE_RE.search(b["text"])
                              and len(b["text"]) <= 60), "")
                if not title:
                    title = os.path.splitext(os.path.basename(href))[0]
                    # 文件名常是哈希/数字，作为章节名不如「第 N 章」可读
                    if not re.search(r"[\u3400-\u9fff]", title) or len(title) > 28:
                        title = f"第 {len(self.chapters) + 1} 章"
                idx = len(self.chapters)
                self._by_href[href] = idx
                # 也允许带 OPS/ 前缀的目录项回退命中
                self._by_href.setdefault(os.path.basename(href), idx)
                self.chapters.append(Chapter(title=title[:120], href=href, blocks=blocks))

            self._load_toc(zf, names, opf, manifest)

        self._merge_tiny_chapters()

        self.title = (self.title or os.path.splitext(os.path.basename(self.path))[0])[:200]
        if not self.chapters:
            raise ValueError("EPUB 里没有可阅读的正文页面")

    def _load_toc(self, zf, names: set, opf: str, manifest: dict) -> None:
        ncx = ""
        nav = ""
        for iid, (href, media) in manifest.items():
            low = href.lower()
            if media == "application/x-dtbncx+xml" or low.endswith(".ncx"):
                ncx = self._norm_href(opf, href)
            if "nav" in iid.lower() or "nav" in low:
                nav = self._norm_href(opf, href)
        if ncx and ncx in names:
            try:
                root = ET.fromstring(zf.read(ncx))
                for el in root.iter():
                    if _local(el.tag) != "navpoint":
                        continue
                    label = ""
                    src = ""
                    for child in el.iter():
                        if _local(child.tag) == "text" and not label:
                            label = (child.text or "").strip()
                        if _local(child.tag) == "content" and not src:
                            src = child.attrib.get("src", "")
                    href = self._norm_href(ncx, src)
                    idx = self.chapter_index(href)
                    if idx >= 0:
                        self.toc.append({"title": label or self.chapters[idx].title,
                                         "chapter": idx, "level": 0})
            except Exception:
                pass
        if not self.toc and nav and nav in names:
            class _Nav(HTMLParser):
                def __init__(self):
                    super().__init__(convert_charrefs=True)
                    self.links: list[tuple[str, str]] = []
                    self._href = ""
                    self._buf: list[str] = []

                def handle_starttag(self, tag, attrs):
                    if _local(tag) == "a":
                        self._href = dict(attrs).get("href", "")
                        self._buf = []

                def handle_data(self, data):
                    if self._href:
                        self._buf.append(data)

                def handle_endtag(self, tag):
                    if _local(tag) == "a" and self._href:
                        self.links.append(("".join(self._buf).strip(), self._href))
                        self._href = ""
                        self._buf = []
            parser = _Nav()
            try:
                parser.feed(self._decode(zf.read(nav)))
            except Exception:
                pass
            for label, src in parser.links:
                idx = self.chapter_index(self._norm_href(nav, src))
                if idx >= 0:
                    self.toc.append({"title": label or self.chapters[idx].title,
                                     "chapter": idx, "level": 0})
        if not self.toc:
            self.toc = [{"title": c.title, "chapter": i, "level": 0}
                        for i, c in enumerate(self.chapters)]

    def _merge_tiny_chapters(self) -> None:
        """合并只有一两个块的章节（常见于诗词/经文类 EPUB）。

        这类书每首诗一个 XHTML，原样读会出现「一页一句话、下一页空白」，
        分页和双页模式尤其明显。合并后正文连贯，目录项仍映射到合并后的章节，
        且被合并章节的 href 仍保留在索引里——旧进度/书签定位不会失效。
        """
        # 只有章节数量很多时才有「一页一句」的问题；小册子保持原始章节结构
        if len(self.chapters) < 8:
            return
        original = len(self.chapters)
        merged: list[Chapter] = []
        remap: dict[int, int] = {}
        forward: dict[str, int] = {}
        for i, ch in enumerate(self.chapters):
            size = sum(len(b["text"]) for b in ch.blocks)
            if merged and len(ch.blocks) <= 16 and size < 350:
                target = merged[-1]
                remap[i] = len(merged) - 1
                forward[ch.href] = len(merged) - 1
                target.blocks.append({"kind": "heading", "text": ch.title[:120]})
                target.blocks.extend(ch.blocks)
            else:
                remap[i] = len(merged)
                merged.append(ch)
        if len(merged) == original:
            return
        self.chapters = merged
        for item in self.toc:
            old = int(item.get("chapter", 0))
            item["chapter"] = remap.get(old, old)
        for href, idx in forward.items():
            self._by_href.setdefault(href, idx)
            self._by_href.setdefault(os.path.basename(href), idx)

    def chapter_index(self, href: str) -> int:
        if not href:
            return -1
        href = href.split("#", 1)[0]
        if href in self._by_href:
            return self._by_href[href]
        base = os.path.basename(href)
        return self._by_href.get(base, -1)

    def locate(self, loc: str) -> tuple[int, int, int] | None:
        parsed = Chapter.parse_locator(loc)
        if not parsed:
            return None
        href, para, char = parsed
        ci = self.chapter_index(href) if href not in ("", "toc") else 0
        if ci < 0 and href.startswith("kb:"):
            ci = 0
        if ci < 0:
            return None
        ch = self.chapters[ci]
        return ci, min(max(para, 0), max(0, len(ch.blocks) - 1)), max(char, 0)

    def progress(self, chapter: int, para: int = 0) -> float:
        total = sum(max(1, len(c.blocks)) for c in self.chapters)
        if not total:
            return 0.0
        before = sum(max(1, len(c.blocks)) for c in self.chapters[:chapter])
        done = before + min(para, max(0, len(self.chapters[chapter].blocks) - 1))
        return min(99.9, round(100.0 * done / total, 2)) if self.chapters else 0.0

    def search(self, query: str, limit: int = 200) -> list[dict]:
        q = (query or "").strip().lower()
        if len(q) < 2:
            return []
        hits: list[dict] = []
        for ci, ch in enumerate(self.chapters):
            for pi, block in enumerate(ch.blocks):
                text = block["text"]
                low = text.lower()
                pos = low.find(q)
                if pos < 0:
                    continue
                start = max(0, pos - 36)
                end = min(len(text), pos + len(q) + 64)
                hits.append({
                    "chapter": ci,
                    "chapter_title": ch.title,
                    "para": pi,
                    "loc": ch.locator(pi, pos),
                    "text": ("…" if start else "") + text[start:end] + ("…" if end < len(text) else ""),
                })
                if len(hits) >= limit:
                    return hits
        return hits

    def word_count(self) -> int:
        return sum(len(_WS_RE.sub("", c.text)) for c in self.chapters)

    def iter_text(self) -> Iterable[str]:
        for c in self.chapters:
            yield c.title
            for b in c.blocks:
                yield b["text"]
