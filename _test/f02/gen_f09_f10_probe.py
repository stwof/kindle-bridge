"""生成 F-09 脚注跳转 + F-10 图片放大的最小 EPUB 探针（纯标准库，可复现）。

输出：_test/f02/probe-f09-f10.epub
- chapter1.xhtml：含 epub:type=noteref 的脚注引用 + 内嵌 120x80 PNG 插图
- notes.xhtml：含 epub:type=footnote 的 aside#fn1 脚注正文
"""
import os
import struct
import zipfile
import zlib

OUT = os.path.join(os.path.dirname(__file__), "probe-f09-f10.epub")


def png(width: int, height: int, rgb=(79, 70, 229)) -> bytes:
    """生成纯色 PNG（无第三方依赖）。"""
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


CONTAINER = """<?xml version="1.0" encoding="utf-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>
"""

OPF = """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="bookid">urn:uuid:f09-f10-probe</dc:identifier>
    <dc:title>F-09 F-10 探针书</dc:title>
    <dc:language>zh-CN</dc:language>
  </metadata>
  <manifest>
    <item id="c1" href="chapter1.xhtml" media-type="application/xhtml+xml"/>
    <item id="notes" href="notes.xhtml" media-type="application/xhtml+xml"/>
    <item id="img1" href="images/probe.png" media-type="image/png"/>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
  </manifest>
  <spine>
    <itemref idref="c1"/>
    <itemref idref="notes"/>
  </spine>
</package>
"""

NAV = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
<head><title>目录</title></head><body>
<nav epub:type="toc"><ol>
  <li><a href="chapter1.xhtml">正文</a></li>
  <li><a href="notes.xhtml">脚注</a></li>
</ol></nav>
</body></html>
"""

CHAPTER1 = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
<head><title>正文</title></head><body>
<h1>第一章 探针正文</h1>
<p>这是一段用于验证脚注跳转的正文内容，后面跟着一个脚注引用<a id="ref1" href="notes.xhtml#fn1" epub:type="noteref" role="doc-noteref"><sup>[1]</sup></a>。点击它应当弹出脚注内容并可返回原处。</p>
<p><img src="images/probe.png" alt="测试插图" width="120" height="80"/></p>
<p>图片下方的正文用于确认放大层关闭后滚动与分页位置保持不变，不会跳到别处。</p>
</body></html>
"""

NOTES = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
<head><title>脚注</title></head><body>
<h1>脚注区</h1>
<aside id="fn1" epub:type="footnote" role="doc-footnote">
  <p>这是第一条脚注的完整内容：用于验证点击引用后能读到脚注正文。</p>
</aside>
</body></html>
"""


def main() -> None:
    with zipfile.ZipFile(OUT, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for name, data in [
            ("META-INF/container.xml", CONTAINER.encode("utf-8")),
            ("OEBPS/content.opf", OPF.encode("utf-8")),
            ("OEBPS/nav.xhtml", NAV.encode("utf-8")),
            ("OEBPS/chapter1.xhtml", CHAPTER1.encode("utf-8")),
            ("OEBPS/notes.xhtml", NOTES.encode("utf-8")),
            ("OEBPS/images/probe.png", png(120, 80)),
        ]:
            z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
    print("generated:", OUT, os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()
