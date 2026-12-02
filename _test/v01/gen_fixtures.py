# -*- coding: utf-8 -*-
"""F-01 独立验证样本：命中数精确可控的 EPUB + 漫画 CBZ + 大书（慢扫描用）。"""
import os, zipfile, struct, zlib

OUT = os.path.dirname(os.path.abspath(__file__)) + "/fixtures"
os.makedirs(OUT, exist_ok=True)

CONTAINER = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""

def opf(title, nchap, lang="zh-CN"):
    items = "\n".join(
        f'    <item id="c{i}" href="chap{i}.xhtml" media-type="application/xhtml+xml"/>'
        for i in range(1, nchap + 1))
    refs = "\n".join(f'    <itemref idref="c{i}"/>' for i in range(1, nchap + 1))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="bookid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>{title}</dc:title>
    <dc:creator>验证者</dc:creator>
    <dc:language>{lang}</dc:language>
    <dc:identifier id="bookid">urn:uuid:vf01-{abs(hash(title))%99999}</dc:identifier>
  </metadata>
  <manifest>
{items}
  </manifest>
  <spine>
{refs}
  </spine>
</package>"""

def xhtml(body, lang="zh-CN"):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{lang}" lang="{lang}">
<head><title>t</title></head>
<body>
{body}
</body>
</html>"""

def build_epub(path, title, chapters, lang="zh-CN"):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", CONTAINER)
        z.writestr("OEBPS/content.opf", opf(title, len(chapters), lang))
        for i, body in enumerate(chapters, 1):
            z.writestr(f"OEBPS/chap{i}.xhtml", xhtml(body, lang))

# 命中数精确可控：每处命中独立成段
def hits_body(n, word="命中词"):
    return "".join(f"<p>第{i}段：这里有{word}需要被找到。</p>" for i in range(1, n + 1)) + "<p>本节结束。</p>"

for n in (0, 1, 10, 500, 501, 600):
    build_epub(f"{OUT}/hits-{n:03d}.epub", f"命中{n}处", [hits_body(n)])

# 英文大小写样本
build_epub(f"{OUT}/case-en.epub", "English Case",
           ["<p>The ebook reader is EBOOK and Ebook and eBook.</p>"
            "<p>Another sentence with ebook inside.</p>"], lang="en")

# 两节：第一节3 处、第二节4 处 → 全书搜索应分 2 组
build_epub(f"{OUT}/two-section.epub", "两节书", [hits_body(3), hits_body(4)])

# 去抖样本：第一节含「幸福」1 处，单独「幸」若干处
build_epub(f"{OUT}/debounce.epub", "去抖样本",
           ["<p>这里写幸福二字。</p>", "<p>这里只有幸字。</p>"])

# 大书：40 节，每节 20 处命中 → 全书扫描慢，便于观察切书竞态
build_epub(f"{OUT}/big-book.epub", "大书",
           [hits_body(20) for _ in range(40)])

# --- 漫画 CBZ（无文字层）---
def crc32(buf):
    tbl = []
    for n in range(256):
        c = n
        for _ in range(8):
            c = 0xedb88320 ^ (c >> 1) if c & 1 else c >> 1
        tbl.append(c)
    crc = 0xffffffff
    for b in buf:
        crc = tbl[(crc ^ b) & 0xff] ^ (crc >> 8)
    return (crc ^ 0xffffffff) & 0xffffffff

def png(w, h, rgb):
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", crc32(c))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

with zipfile.ZipFile(f"{OUT}/comic.cbz", "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("mimetype", "application/vnd.comicbook+zip", zipfile.ZIP_STORED)
    z.writestr("001.png", png(32, 32, (200, 50, 50)))
    z.writestr("002.png", png(32, 32, (50, 50, 200)))

print("samples:", sorted(os.listdir(OUT)))
