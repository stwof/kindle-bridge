# -*- coding: utf-8 -*-
"""桌面版回归：EPUB 原生排版内核 + 业务适配层 + 界面构建冒烟。

不依赖浏览器、不监听端口。用合成 EPUB 保证在没有真实书库时也能跑。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import services as svc  # noqa: E402
from desktop.epubdoc import Chapter, EpubDocument  # noqa: E402

PASS = 0
FAIL = 0


def chk(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [OK] {msg}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg}")


CONTAINER = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""

OPF = """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">
 <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
  <dc:title>桌面版测试书</dc:title><dc:creator>测试作者</dc:creator>
 </metadata>
 <manifest>
  <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
  <item id="c1" href="text/ch1.xhtml" media-type="application/xhtml+xml"/>
  <item id="c2" href="text/ch2.xhtml" media-type="application/xhtml+xml"/>
 </manifest>
 <spine><itemref idref="c1"/><itemref idref="c2"/></spine>
</package>"""

NAV = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
<body><nav epub:type="toc"><ol>
<li><a href="text/ch1.xhtml">第一章 初遇</a></li>
<li><a href="text/ch2.xhtml">第二章 再会</a></li>
</ol></nav></body></html>"""

CH1 = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body>
<h1>第一章 初遇</h1>
<p>这是一个用于验证原生阅读器排版的测试段落。</p>
<p>Sherlock Holmes walked along the street.</p>
</body></html>"""

CH2 = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body>
<h1>第二章 再会</h1>
<p>全文搜索应该能命中这段里的关键词。</p>
</body></html>"""


def make_epub(path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml", CONTAINER)
        zf.writestr("OEBPS/content.opf", OPF)
        zf.writestr("OEBPS/nav.xhtml", NAV)
        zf.writestr("OEBPS/text/ch1.xhtml", CH1)
        zf.writestr("OEBPS/text/ch2.xhtml", CH2)


def main():
    print("=" * 62)
    print("桌面版回归")
    print("=" * 62)
    svc.ensure_dirs()

    with tempfile.TemporaryDirectory() as td:
        epub = os.path.join(td, "sample.epub")
        make_epub(epub)
        doc = EpubDocument(epub)
        chk(doc.title == "桌面版测试书", "解析书名")
        chk(doc.author == "测试作者", "解析作者")
        chk(len(doc.chapters) == 2, "按 spine 抽出两章正文")
        chk([c.title for c in doc.chapters] == ["第一章 初遇", "第二章 再会"], "章节标题")
        chk(len(doc.toc) == 2, "EPUB3 nav 目录解析")
        chk("原生阅读器排版" in doc.chapters[0].text, "正文段落抽取")

        hits = doc.search("关键词")
        chk(len(hits) == 1 and hits[0]["chapter"] == 1, "中文全文搜索命中章节")
        hits_en = doc.search("Sherlock")
        chk(len(hits_en) == 1 and hits_en[0]["para"] == 2, "英文整词搜索命中段落")
        loc = doc.chapters[0].locator(1, 4)
        parsed = Chapter.parse_locator(loc)
        chk(bool(parsed) and doc.locate(loc) == (0, 1, 4), "定位串可往返解析")
        chk(0 <= doc.progress(0, 0) < doc.progress(1, 0) <= 100, "进度按段落递增")
        chk(doc.word_count() > 50, "字数统计")

    # ---- 离线词典（内置词表 + CC-CEDICT）----
    st = svc.dict_stats()
    chk(st["quick"] >= 200, f"内置词表可用（{st['quick']} 条）")
    chk(st["cedict"] >= 100000, f"CC-CEDICT 已随包加载（{st['cedict']} 词条头）")
    r = svc.dict_lookup("你好")
    chk(r["found"] and "nǐ hǎo" in r["phonetic"], "拼音标注转换为声调符号")
    chk("hello" in " ".join(r["entries"]), "英文释义命中")
    chk("definition" in r and "source" in r, "返回展示字段 definition/source")
    r = svc.dict_lookup("台湾")
    chk(r["found"] and "CC-CEDICT" in r["source"], "繁简词头均可命中")
    chk(bool(svc.dict_suggest("世界", 5)), "前缀联想返回候选")
    chk(svc.dict_segment("我正在阅读羞耻感这本书", 5) == "羞耻", "中文正向最大匹配取词")
    chk(svc.dict_segment("hello world", 2) == "hello", "英文连续字母取词")

    old_path = svc.DICT_FAV_PATH
    svc.DICT_FAV_PATH = os.path.join(tempfile.gettempdir(), "kb-dict-fav-test.json")
    try:
        if os.path.exists(svc.DICT_FAV_PATH):
            os.remove(svc.DICT_FAV_PATH)
        items = svc.dict_favorite("你好", {"phonetic": "nǐ hǎo"})
        chk(any(x["word"] == "你好" for x in items), "生词收藏写入")
        items = svc.dict_favorite("你好")
        chk(not any(x["word"] == "你好" for x in items), "再次点击取消收藏（幂等）")
    finally:
        svc.DICT_FAV_PATH = old_path

    chk(isinstance(svc.shelf(), list), "书架扫描不依赖浏览器")
    inside = svc.inbox_path("book.epub")
    chk(inside and os.path.basename(inside) == "book.epub", "收书目录内路径合法")
    chk(svc.inbox_path("../../secret.txt") is None, "拒绝越界路径")
    info = svc.status()
    chk("device" in info and "tts" in info and "audiobook" in info, "状态汇总字段完整")

    if sys.platform == "win32" or os.environ.get("DISPLAY"):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "desktop_app.py"),
                            "--selftest", "--section", "reader"],
                           cwd=ROOT, capture_output=True, text=True, timeout=90)
        chk(r.returncode == 0, "桌面界面构建冒烟（含阅读器）")
    else:
        print("  [SKIP] 无图形显示环境，跳过界面冒烟")

    print(f"结果：{PASS} 通过 / {FAIL} 失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
