"""生成 F-11 Book Map 用的 300 页规模 EPUB 探针（纯标准库，可复现）。

输出：_test/f02/probe-f11-300p.epub
- 30 节，每节 10 个「逻辑页」，每页带唯一标记「【第 N 页】」及约 320 字正文
- 用于验证：网格 ≤5s、懒加载、点击 ≤500ms 跳转、停留时长热力
"""
import os
import zipfile

OUT = os.path.join(os.path.dirname(__file__), "probe-f11-300p.epub")
SECTIONS = 30
PAGES_PER_SECTION = 10
TOTAL_PAGES = SECTIONS * PAGES_PER_SECTION

CONTAINER = """<?xml version="1.0" encoding="utf-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>
"""

FILLER = "书页地图验收样本用于核对缩略图网格懒加载与页面跳转的精确性，" \
         "这段文字在每页重复出现以便形成稳定的排版密度，同时每页开头都有唯一页码标记。"


def chapter_xml(section: int) -> str:
    parts = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<html xmlns="http://www.w3.org/1999/xhtml">',
        f'<head><title>第 {section} 节</title></head><body>',
        f'<h1>第 {section} 节 书页地图探针</h1>',
    ]
    for p in range(PAGES_PER_SECTION):
        n = (section - 1) * PAGES_PER_SECTION + p + 1
        # 每段 280 字，与当前排版下 foliate 单页容量接近，300 段对应约 300 逻辑页
        body = (FILLER * 6)[:276]
        parts.append(f'<p>【第 {n} 页】{body}</p>')
    parts.append("</body></html>")
    return "\n".join(parts)


def main():
    manifest = [
        '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
    ]
    spine = []
    nav_items = []
    for s in range(1, SECTIONS + 1):
        manifest.append(
            f'<item id="c{s}" href="chapter{s:02d}.xhtml" media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="c{s}"/>')
        nav_items.append(f'<li><a href="chapter{s:02d}.xhtml">第 {s} 节</a></li>')

    opf = f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="bookid">urn:uuid:f11-300p-probe</dc:identifier>
    <dc:title>F-11 三百页探针书</dc:title>
    <dc:language>zh-CN</dc:language>
  </metadata>
  <manifest>
    {chr(10).join(manifest)}
  </manifest>
  <spine>
    {chr(10).join(spine)}
  </spine>
</package>
"""
    nav = f"""<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
<head><title>目录</title></head><body>
<nav epub:type="toc"><ol>{''.join(nav_items)}</ol></nav>
</body></html>
"""
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", CONTAINER)
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/nav.xhtml", nav)
        for s in range(1, SECTIONS + 1):
            z.writestr(f"OEBPS/chapter{s:02d}.xhtml", chapter_xml(s))
    print(f"generated {OUT} ({TOTAL_PAGES} logical pages, {os.path.getsize(OUT)} bytes)")


if __name__ == "__main__":
    main()
