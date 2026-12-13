# -*- coding: utf-8 -*-
"""F-02 非 EPUB 格式研究样本：MOBI / FB2 / CBZ。

目的：给「非 EPUB 划词高亮走 CFI.fake fallback」这条路径造可复现的输入。
样本全部本地生成，不联网（本机代理是 SSL 中间人，下载必失败）。

产出（都在 fixtures/）：
    hl-nonepub.mobi   —— MOBI6（PalmDOC compression=1，即不压缩，foliate 可直接读出 HTML 文本）
                         正文 2 节（用 <mbp:pagebreak/> 分节），每节多个 <p>，供划词与 index>0 测试
    hl-nonepub.fb2    —— FictionBook 2.0 XML，1 个 body / 2 个 section，含真实段落文字
    hl-images.cbz     —— ZIP（.cbz），2 张纯 PNG 图片页；画面上有「文字形状」的像素，
                         但 DOM 里只有 <img>，没有任何文本节点 —— 代表真实扫描漫画

生成脚本只读 foliate 规范，不改任何现有源码/测试文件。
"""
import os
import struct
import zipfile
import zlib

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
os.makedirs(OUT, exist_ok=True)

# ---------------------------------------------------------------------------
# MOBI6
# ---------------------------------------------------------------------------
# foliate-js/mobi.js 读的字段（相对 record0）：
#   PALMDOC_HEADER: compression@0, numTextRecords@8, recordSize@10, encryption@12
#   MOBI_HEADER(从 +16 起): magic@16, length@20, type@24, encoding@28,
#                          version@36, titleOffset@84, titleLength@88
#   isMOBI: PDB type@60 == 'BOOKMOBI'（file[60:68]）
#   loadText(i) = loadRecord(i+1)，解压缩由 compression 决定：
#       1 = 原样（identity），2 = PalmDOC，17480 = huffcdic
# 所以这里用 compression=1 让正文保持原样 UTF-8 HTML，foliate 能直接解析。

MOBI_BODY = (
    "<html><head><title>非 EPUB 高亮样本</title></head><body>"
    "<h1>MOBI 第一节</h1>"
    "<p>MOBI段落甲 这是第一段可供划词的文字 内容足够长以便选中。</p>"
    "<p>MOBI段落乙 这是第二段文字 与上面一段不同。</p>"
    "<mbp:pagebreak/>"
    "<h1>MOBI 第二节</h1>"
    "<p>MOBI段落丙 第二节的第一段文字 用于验证索引大于零。</p>"
    "<p>MOBI段落丁 第二节的第二段文字 结尾标记 ZZZ。</p>"
    "</body></html>"
)


def build_mobi6(name_field="HLNONEPUB", title="非 EPUB 高亮样本"):
    body = MOBI_BODY.encode("utf-8")
    title_b = title.encode("utf-8")

    # EXTH 全部省略（exthFlag=0）—— foliate 的 boundary 探测得到 undefined，
    # 不会误判成 KF8 combo 文件。
    palm = struct.pack(">H2xIHHHH", 1, len(body), 1, 4096, 0, 0)
    mobi = bytearray(232)
    mobi[0:4] = b"MOBI"
    struct.pack_into(">I", mobi, 0x04, 232)       # header length
    struct.pack_into(">I", mobi, 0x08, 2)         # type: book
    struct.pack_into(">I", mobi, 0x0C, 65001)     # encoding: UTF-8
    struct.pack_into(">I", mobi, 0x10, 0xBEEF)    # uid
    struct.pack_into(">I", mobi, 0x14, 6)         # version: MOBI6
    # titleOffset / titleLength 相对 record0 起点：16(palm) + 232(mobi)
    struct.pack_into(">I", mobi, 0x44, 16 + 232)
    struct.pack_into(">I", mobi, 0x48, len(title_b))
    rec0 = palm + bytes(mobi) + title_b

    records = [rec0, body]
    offs = []
    pos = 78 + 8 * len(records)
    for r in records:
        offs.append(pos)
        pos += len(r)

    head = bytearray(78)
    head[0:len(name_field)] = name_field.encode("latin-1")
    head[60:64] = b"BOOK"
    head[64:68] = b"MOBI"          # file[60:68] == b'BOOKMOBI' -> isMOBI() true
    struct.pack_into(">I", head, 68, 1)
    struct.pack_into(">H", head, 76, len(records))

    blob = bytes(head)
    for i, r in enumerate(records):
        blob += struct.pack(">IBBH", offs[i], 0, 0, i)
    for r in records:
        blob += r
    return blob


# ---------------------------------------------------------------------------
# FB2
# ---------------------------------------------------------------------------
FB2_XML = """<?xml version="1.0" encoding="UTF-8"?>
<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0"
             xmlns:l="http://www.w3.org/1999/xlink">
  <description>
    <title-info>
      <genre>fiction</genre>
      <author><first-name>F-02</first-name><last-name>验证</last-name></author>
      <book-title>非 EPUB 高亮样本</book-title>
      <lang>zh</lang>
    </title-info>
    <document-info>
      <author><nickname>f02</nickname></author>
      <date value="2026-12-13">2026-12-13</date>
      <id>urn:uuid:f02-nonepub-fb2</id>
    </document-info>
  </description>
  <body>
    <section>
      <title><p>FB2 第一节</p></title>
      <p>FB2段落甲 这是第一节可供划词的文字，内容足够长以便选中。</p>
      <p>FB2段落乙 这是第一节的第二段文字，与上面一段不同。</p>
    </section>
    <section>
      <title><p>FB2 第二节</p></title>
      <p>FB2段落丙 第二节的第一段文字，用于验证索引大于零。</p>
      <p>FB2段落丁 第二节的第二段文字，结尾标记 ZZZ。</p>
    </section>
  </body>
</FictionBook>
"""


# ---------------------------------------------------------------------------
# CBZ（纯图片，无文字层）
# ---------------------------------------------------------------------------
# 极简 5x7 点阵字库，只覆盖要画的大写字母/数字/空格。
_FONT = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "C": ["01111", "10000", "10000", "10000", "10000", "10000", "01111"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "G": ["01111", "10000", "10000", "10111", "10001", "10001", "01111"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    " ": ["00000"] * 7,
}


def _draw_text(pixels, text, x0, y0, scale, color):
    for ch in text:
        glyph = _FONT.get(ch, _FONT[" "])
        for gy, row in enumerate(glyph):
            for gx, bit in enumerate(row):
                if bit == "1":
                    for sy in range(scale):
                        for sx in range(scale):
                            px, py = x0 + gx * scale + sx, y0 + gy * scale + sy
                            if 0 <= py < len(pixels) and 0 <= px < len(pixels[py]):
                                pixels[py][px] = color
        x0 += (len(glyph[0]) + 1) * scale


def make_png(width, height, text):
    # 白底 + 黑色点阵文字：视觉上是「一页有字的扫描图」，DOM 里却是 <img> 无文本节点。
    pixels = [[(255, 255, 255) for _ in range(width)] for _ in range(height)]
    # 页眉横线与装饰框
    for x in range(8, width - 8):
        pixels[10][x] = (0, 0, 0)
        pixels[height - 11][x] = (0, 0, 0)
    _draw_text(pixels, text, 16, 24, 3, (0, 0, 0))
    # 模拟正文的文字行（纯像素条，不是 DOM 文本）
    for line in range(6):
        y = 70 + line * 14
        for x in range(16, width - 16 - (line % 3) * 12):
            pixels[y][x] = (40, 40, 40)

    def chunk(typ, data):
        return (struct.pack(">I", len(data)) + typ + data
                + struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF))

    raw = bytearray()
    for row in pixels:
        raw.append(0)  # filter: None
        for r, g, b in row:
            raw += bytes((r, g, b))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def build_cbz(path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("page-001.png", make_png(168, 160, "SCAN PAGE 1"))
        z.writestr("page-002.png", make_png(168, 160, "SCAN PAGE 2"))


# ---------------------------------------------------------------------------
def main():
    products = []

    p = os.path.join(OUT, "hl-nonepub.mobi")
    with open(p, "wb") as f:
        f.write(build_mobi6())
    products.append(p)

    p = os.path.join(OUT, "hl-nonepub.fb2")
    with open(p, "wb") as f:
        f.write(FB2_XML.encode("utf-8"))
    products.append(p)

    p = os.path.join(OUT, "hl-images.cbz")
    build_cbz(p)
    products.append(p)

    print("非 EPUB 样本生成完毕：")
    for x in products:
        print("  %s  %d bytes" % (os.path.basename(x), os.path.getsize(x)))


if __name__ == "__main__":
    main()
