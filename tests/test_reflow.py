# -*- coding: utf-8 -*-
"""结构化重排引擎单测：诗词塞单段检测 → 拆分 → 层级 EPUB → 目录。

unittest / pytest 双兼容（venv 无 pytest，用 python -m unittest discover -s tests）。
所有样本现场合成，不依赖真实书籍文件。
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kindle import reflow  # noqa: E402


def make_dump_epub(path: str, poem_count: int) -> None:
    """造一份「N 首诗塞进单个 <p>」的 EPUB，模仿 Gutenberg 版唐诗。"""
    lines = ["title: 测试诗集"]
    # 每首 20 行（约 200 字符），12 首累计超 1200 阈值，贴近真实诗句密度
    verse = ["春眠不觉晓，处处闻啼鸟。", "夜来风雨声，花落知多少。"] * 10
    for i in range(1, poem_count + 1):
        lines += [f"{i:03d}", f"诗题{i}", f"作者：作者{i % 5}"] + verse
    lines += ["THE FULL PROJECT GUTENBERG™ LICENSE", "版权尾巴不应被收进正文"]
    body = "\n".join(lines)
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>测试诗集</title></head>'
        f'<body><p id="big">{body}</p></body></html>'
    )
    opf = (
        '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" '
        'version="2.0" unique-identifier="id"><metadata '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        '<dc:title>测试诗集</dc:title><dc:creator>编者</dc:creator>'
        '</metadata><manifest><item id="c1" href="c1.xhtml" '
        'media-type="application/xhtml+xml"/></manifest>'
        '<spine><itemref idref="c1"/></spine></package>'
    )
    container = (
        '<?xml version="1.0"?><container '
        'xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" '
        'media-type="application/oebps-package+xml"/></rootfiles></container>'
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", container)
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/c1.xhtml", xhtml)


class ReflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, "dump.epub")
        make_dump_epub(self.src, 12)

    def tearDown(self):
        self.tmp.cleanup()

    def test_detect_dump(self):
        d = reflow.detect(self.src)
        self.assertTrue(d["is_dump"])
        self.assertEqual(d["poems"], 12)
        self.assertEqual(d["title"], "测试诗集")

    def test_detect_normal_epub_not_dump(self):
        normal = os.path.join(self.tmp.name, "normal.epub")
        xhtml = ('<html xmlns="http://www.w3.org/1999/xhtml"><body>'
                 '<p>这是一段普通小说正文，人物走过长街，雨停了，天边出现一道彩虹。</p>'
                 '</body></html>')
        opf = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" '
               'version="2.0"><manifest><item id="c" href="c.xhtml" '
               'media-type="application/xhtml+xml"/></manifest><spine>'
               '<itemref idref="c"/></spine></package>')
        container = ('<?xml version="1.0"?><container '
                     'xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
                     'version="1.0"><rootfiles><rootfile full-path="OEBPS/content.opf" '
                     'media-type="application/oebps-package+xml"/></rootfiles></container>')
        with zipfile.ZipFile(normal, "w") as z:
            z.writestr("OEBPS/content.opf", opf)
            z.writestr("OEBPS/c.xhtml", xhtml)
            z.writestr("META-INF/container.xml", container)
        self.assertFalse(reflow.detect(normal)["is_dump"])

    def test_parse_structure(self):
        _, _, text = reflow.read_epub_text(self.src)
        poems, volumes = reflow.parse_poems(text)
        self.assertEqual(len(poems), 12)
        self.assertEqual(poems[0]["title"], "诗题1")
        self.assertEqual(poems[0]["author"], "作者1")
        self.assertEqual(len(poems[0]["lines"]), 20)
        self.assertTrue(all(p["volume"] for p in poems))
        # 版权尾巴未混入最后一首诗
        self.assertNotIn("版权尾巴", "".join(poems[-1]["lines"]))

    def test_reflow_output_toc_hierarchy(self):
        out = os.path.join(self.tmp.name, "out.epub")
        r = reflow.reflow(self.src, out)
        self.assertTrue(r["ok"])
        self.assertTrue(r["need_reflow"])
        self.assertEqual(r["poems"], 12)
        with zipfile.ZipFile(out) as z:
            ncx = z.read("OEBPS/toc.ncx").decode("utf-8")
            names = z.namelist()
        self.assertIn("OEBPS/toc.ncx", names)
        self.assertEqual(ncx.count('<navPoint'), 13)  # 1 卷 + 12 诗
        self.assertIn("poem-001", ncx)

    def test_build_epub_has_css_and_titles(self):
        out = os.path.join(self.tmp.name, "out.epub")
        reflow.reflow(self.src, out)
        with zipfile.ZipFile(out) as z:
            css = z.read("OEBPS/style.css").decode("utf-8")
            xhtml = z.read("OEBPS/vol0001.xhtml").decode("utf-8")
        self.assertIn("volume-title", css)
        self.assertIn("poem", css)
        self.assertIn('class="poem"', xhtml)
        self.assertIn("作者：", xhtml)


if __name__ == "__main__":
    unittest.main()
