# -*- coding: utf-8 -*-
"""工具栏字号按钮回归：未打开设置面板时 ＋/− 也要真正改变正文字号。

历史 bug：font_up() → _commit_reading_prefs() 无条件读 self.family_var，
而该变量只在 open_settings() 里懒创建。用户从没开过设置面板时点工具栏
的 A+/A- 会抛 AttributeError，字号看似「没反应」。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from desktop import services as svc
from desktop import ui as ui_mod
from desktop.epubdoc import EpubDocument
from desktop.ui import DesktopApp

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


def _make_book(path: str) -> None:
    import zipfile
    para = "春江潮水连海平，海上明月共潮生。" * 20
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml",
                    '<?xml version="1.0"?><container version="1.0" '
                    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                    '<rootfiles><rootfile full-path="OEBPS/content.opf" '
                    'media-type="application/oebps-package+xml"/></rootfiles></container>')
        zf.writestr("OEBPS/content.opf",
                    '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" '
                    'version="2.0" unique-identifier="id"><metadata '
                    'xmlns:dc="http://purl.org/dc/elements/1.1/">'
                    '<dc:title>字号测试</dc:title><dc:creator>测试</dc:creator>'
                    '</metadata><manifest><item id="c1" href="text/c1.xhtml" '
                    'media-type="application/xhtml+xml"/></manifest>'
                    '<spine><itemref idref="c1"/></spine></package>')
        zf.writestr("OEBPS/text/c1.xhtml",
                    '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml">'
                    f'<body><h1>第1章</h1><p>{para}</p></body></html>')


def main() -> int:
    td = tempfile.mkdtemp()
    book = os.path.join(td, "font.epub")
    _make_book(book)
    doc = EpubDocument(book)
    old_prefs = ui_mod.PREFS_PATH
    old_meta = svc.book_meta
    ui_mod.PREFS_PATH = os.path.join(td, "prefs.json")
    svc.book_meta = lambda _key: {"last": {}, "bookmarks": []}
    app = None
    try:
        app = DesktopApp()
        app.tasks.path = os.path.join(td, "tasks.json")
        app.update()
        errors: list[str] = []
        app.report_callback_exception = lambda exc, val, tb: errors.append(str(val))
        reader = app.sections["reader"]

        # 关键前提：从没打开过设置面板 —— 这些控件变量都不该存在
        chk(not hasattr(reader, "family_var"), "设置面板未打开：family_var 不存在")
        chk(not hasattr(reader, "size_var"), "设置面板未打开：size_var 不存在")

        reader._opened("font-test", doc)
        for _ in range(30):
            app.update()
            if reader.doc:
                break
        chk(bool(reader.doc), "文档已载入")

        start = reader.font_size
        reader.font_up()
        app.update()
        chk(reader.font_size == min(28, start + 1), "+ 按钮字号 +1")
        chk(not errors, f"点 + 无异常（实际：{errors[:2]}）")
        # 正文 Text 的字体确实跟着字号走（这才是用户看到的「字体大小」）
        body_font = str(reader.reader_text.cget("font"))
        chk(f" {reader.font_size} " in f" {body_font} ",
            f"字号生效于正文（font={body_font}）")

        reader.font_down()
        app.update()
        chk(reader.font_size == start, "- 按钮字号回退")
        chk(not errors, "点 - 无异常")

        # 布局：字号按钮存在且都已 pack（winfo_manager 非空）
        for key in ("font_up", "font_down"):
            w = reader._tb_widgets.get(key)
            chk(w is not None and w.winfo_manager() != "",
                f"工具栏 {key} 按钮已布局")
        # side="right" 是先放者靠右：A+ 必须先 pack，屏幕上才是 A-、A+
        bar = reader._tb_widgets["font_up"].master
        slaves = bar.pack_slaves()
        chk(slaves.index(reader._tb_widgets["font_up"])
            < slaves.index(reader._tb_widgets["font_down"]),
            "字号按钮视觉顺序为 A- 在左、A+ 在右")

        # 风格一致性：书架的添加/刷新与工具栏同为 secondary outline
        for key in ("_add_btn", "_refresh_btn"):
            style = str(getattr(reader, key).cget("style"))
            chk("secondary" in style and "Outline" in style,
                f"{key} 风格与工具栏统一（{style}）")

        # 打开过设置面板后，工具栏按钮与滑块同步仍正确
        reader.open_settings()
        app.update()
        before = reader.font_size
        reader.font_up()
        app.update()
        chk(reader.size_var.get() == min(28, before + 1),
            "设置面板已开：工具栏 + 同步到滑块")
        # 滑块被程序化改值（脚本/外部同步）时也要提交，不能只靠拖动 command
        reader.size_var.set(22)
        for _ in range(20):
            time.sleep(0.05)
            app.update()
            if reader.font_size == 22:
                break
        chk(reader.font_size == 22, "滑块改值触发字号重排")
        chk(" 22 " in f" {reader.reader_text.cget('font')} ",
            "滑块改值后正文字号同步为 22")
        reader._close_settings()
        app.update()

        # 边界钳制
        reader.font_size = 28
        reader.font_up()
        chk(reader.font_size == 28, "字号上限 28")
        reader.font_size = 9
        reader.font_down()
        chk(reader.font_size == 9, "字号下限 9")
    finally:
        if app is not None:
            app.destroy()
        ui_mod.PREFS_PATH = old_prefs
        svc.book_meta = old_meta
    print(f"\n结果：{PASS} 通过 / {FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
