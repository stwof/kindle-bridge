# -*- coding: utf-8 -*-
"""P0-f 合成样本生成器：造出「现有样本测不出来」的三类书。

为什么必须自造（仓库里没有现成的）：
  1. `linear="no"` 的书 —— 本机 7 本 EPUB 全是 0 个 linear=no，
     **测不出 CFI 索引错位风险**（foliate 的 sections 含 linear=no，
     epubdoc.py:249 的 spine 排除它 → 有 linear=no 的书两端下标整体错位）。
  2. 章节数 ≥ 8 且每章 1~2 块的书 —— 触发 `epubdoc.py:373` 的
     `_merge_tiny_chapters` 合并 → `_by_href` 残留越界下标 →
     `locate()` 里 `self.chapters[ci]` 抛 IndexError（用户点旧书签直接崩）。
  3. spine 里有「无正文页」的书 —— 复现唐诗三百首 `wrap0000.xhtml`
     那���情形（spine[0] 无正文 → Tk 章索引 -1）。

产出（都在 fixtures/ 下，是生成物，不进版本库）：
    p0f-linear-no.epub   spine 第 2 项 linear="no"
    p0f-merge.epub       12 章 × 每章 2 块 → 触发合并
    p0f-emptyfirst.epub  spine 第 1 项是空页（无正文）→ Tk 章 -1

跑法：
    .venv/Scripts/python.exe _test/f02/gen_p0f_fixtures.py
"""
from __future__ import annotations

import os
import zipfile

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
os.makedirs(OUT, exist_ok=True)

CONTAINER = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""


def opf(title: str, chapters: int, linear_no: set[int] | None = None,
        empty_first: bool = False) -> str:
    """linear_no: 从 1 起算的章号集合，这些 itemref 标 linear="no"。
    empty_first: 第 1 章生成空正文（复现「无正文页」）。"""
    linear_no = linear_no or set()
    items = "\n".join(
        f'    <item id="c{i}" href="chap{i}.xhtml" media-type="application/xhtml+xml"/>'
        for i in range(1, chapters + 1))
    refs = []
    for i in range(1, chapters + 1):
        lin = ' linear="no"' if i in linear_no else ""
        refs.append(f'    <itemref idref="c{i}"{lin}/>')
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>{title}</dc:title>
    <dc:creator>P0-f 测试</dc:creator>
    <dc:language>zh-CN</dc:language>
    <dc:identifier id="bookid">urn:uuid:p0f-{abs(hash(title)) % 99999}</dc:identifier>
  </metadata>
  <manifest>
{items}
  </manifest>
  <spine>
{chr(10).join(refs)}
  </spine>
</package>"""


def xhtml(body: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="zh-CN" lang="zh-CN">
<head><title>t</title></head>
<body>
{body}
</body>
</html>"""


def build(path: str, title: str, chapters: int,
          linear_no: set[int] | None = None, empty_first: bool = False) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", CONTAINER)
        z.writestr("OEBPS/content.opf", opf(title, chapters, linear_no, empty_first))
        for i in range(1, chapters + 1):
            if empty_first and i == 1:
                # 空正文页：spine 里有它，但 epubdoc 因无 blocks 会跳过
                z.writestr(f"OEBPS/chap{i}.xhtml", xhtml(""))
                continue
            z.writestr(
                f"OEBPS/chap{i}.xhtml",
                xhtml(f"<h1>第 {i} 章 标记</h1>"
                      f"<p>第 {i} 章的正文内容，用于验证定位映射是否准确。</p>"))


# 1) linear="no"：第 2 章标 linear=no
#    foliate sections = 3（全部），epubdoc spine = 2（排除 linear=no）
#    → CFI /6/6! 必须仍指向第 3 章，不能偏到第 2 章
build(os.path.join(OUT, "p0f-linear-no.epub"), "P0-f linear=no 样本", 3,
      linear_no={2})

# 2) 合并样本：12 章 × 每章 2 块（h1 + 1 段）
#    → len(chapters)=12 ≥ 8 且每章 blocks ≤ 16、size < 350 → 触发合并
#    → _by_href 里会残留合并前旧下标 → locate() 曾抛 IndexError
build(os.path.join(OUT, "p0f-merge.epub"), "P0-f 短章合并样本", 12)

# 3) 空首页样本：spine[0] 无正文 → Tk 章索引 -1
#    → locate_by_cfi 对应 CFI 必须返回 None（走 percent 兜底），不抛异常
build(os.path.join(OUT, "p0f-emptyfirst.epub"), "P0-f 空首页样本", 3,
      empty_first=True)

print("P0-f 样本生成完毕：")
for n in sorted(os.listdir(OUT)):
    if n.startswith("p0f-"):
        print(f"  {n}  {os.path.getsize(os.path.join(OUT, n))} bytes")
