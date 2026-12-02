# -*- coding: utf-8 -*-
"""F-02 视觉高亮的验证样本：跨页长文本 + 旧格式标注数据。

与 v01 的 gen_fixtures.py 独立（本目录自用），不改动对方的文件。

产出：
    hl-book.epub      —— 3 节，每节一段很长的话（够跨页），供跨页划词与重排测试
    hl-long.epub      —— 单节超长文本，用来压测「100 条标注重放」
    hl-old-annot.json —— 旧版本格式的标注（无 color/style 字段），验证向后兼容
"""
import json
import os
import zipfile

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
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
    <dc:creator>F-02 验证</dc:creator>
    <dc:language>{lang}</dc:language>
    <dc:identifier id="bookid">urn:uuid:f02-{abs(hash(title)) % 99999}</dc:identifier>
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


# 跨页样本：一段很长的话。分页器按容器宽高分列，
# 一段足够长的文字必然跨列（跨页），划词时 Range 覆盖多列。
LONG = ("这是一段用于测试跨页划词的长文本。"
        "它需要足够长，才能在分页器里跨过列边界，"
        "这样划词选区才会覆盖到多个页面上的文字。"
        "重复足够多次以确保长度足够。" * 12)


def chapter_body(idx):
    return (f"<h1>第 {idx} 章</h1>"
            f"<p>章节标记 ALPHA{idx}。</p>"
            # 6 个互不相同的标记：测「换 6 色」时每色要划不同的文字 ——
            # 划同一段会被「同一条高亮不重复记」的去重逻辑拦掉。
            + "".join(f"<p>色标 MARK{i}。</p>" for i in range(1, 7))
            + f"<p>{LONG}</p>"
            f"<p>本节末尾标记 OMEGA{idx}。</p>")


build_epub(f"{OUT}/hl-book.epub", "高亮验证书", [chapter_body(i) for i in range(1, 4)])

# 单节超长文本：给「100 条标注重放」压测用（每条一个独立短句）
SENTENCES = "".join(f"<p>第{i}句 测试文本。</p>" for i in range(1, 121))
build_epub(f"{OUT}/hl-long.epub", "重放压测书", [f"<h1>压测</h1>{SENTENCES}"])

# 旧格式标注：没有 color / style 字段 —— 后端读取时要按默认值兜底，不能报错
old_annots = [
    {
        "id": "old000000001",
        "text": "旧格式标注",
        "cfi": "epubcfi(/6/2!/4/2/1:0)",
        "note": "",
        "chapter": "第 1 节",
        "at": 1700000000,
    },
]
with open(f"{OUT}/hl-old-annot.json", "w", encoding="utf-8") as f:
    json.dump(old_annots, f, ensure_ascii=False, indent=2)

print("F-02 fixtures 生成完毕：")
for n in sorted(os.listdir(OUT)):
    print(f"  {n}  {os.path.getsize(os.path.join(OUT, n))} bytes")
