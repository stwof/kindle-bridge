# -*- coding: utf-8 -*-
"""P0-f 跨形态定位串互通：Tk 界面层断言（toast 噪音 + 书签文案 + 章节落地）。

跑法（**必须用项目虚拟环境**，系统 Python 没装 ttkbootstrap）：
    .venv\\Scripts\\python.exe _test/test-p0f-ui.py

覆盖 ROADMAP P0-f 验收标准里只在界面层能验的部分：
  第 1 条  CFI 进度 → Tk 打开 → 恢复到正确的章 + 弹一次 toast（不是静默归零）
  第 2 条  CFI 书签 → Tk 点击 → 提示指明来源
  第 5 条  不引入 toast 噪音：只有 CFI 回落时才提示，且同一本书不反复弹
  第 6 条  纯文本书（TXT）的 CFI 进度 → 明确提示，不静默归零

marker 用 **ReaderSection 的实例级内存集合**（reader.py:120 `_notified_fallback`），
不是 desktop-prefs.json —— 所以「二次打开同一本书不重复弹」必须在
**同一个 ReaderSection 实例**上测（每次 new 一个实例会假失败）。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import services as svc            # noqa: E402
from desktop import ui as ui_mod               # noqa: E402
from desktop.epubdoc import EpubDocument       # noqa: E402
from desktop.ui import DesktopApp              # noqa: E402
from kindle import reader as reader_mod        # noqa: E402

PASS = 0
FAIL = 0
NOTES: list[str] = []


def chk(cond, msg, note: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [OK] {msg}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg}")
        if note:
            NOTES.append(f"{msg} :: {note}")


# ---------------------------------------------------------------- 合成 EPUB
CONTAINER = """<?xml version="1.0"?><container version="1.0"
 xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="OEBPS/content.opf"
 media-type="application/oebps-package+xml"/></rootfiles></container>"""

OPF = """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:title>P0-f 界面测试书</dc:title><dc:creator>测试作者</dc:creator>
<dc:language>zh</dc:language></metadata>
<manifest>{items}</manifest><spine>{refs}</spine></package>"""


def make_epub(path: str, chapters: int = 3) -> None:
    items = "\n".join(
        f'<item id="c{i}" href="chap{i}.xhtml" media-type="application/xhtml+xml"/>'
        for i in range(1, chapters + 1))
    refs = "\n".join(f'<itemref idref="c{i}"/>' for i in range(1, chapters + 1))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml", CONTAINER)
        zf.writestr("OEBPS/content.opf",
                    OPF.format(items=items, refs=refs))
        for i in range(1, chapters + 1):
            zf.writestr(
                f"OEBPS/chap{i}.xhtml",
                f'<?xml version="1.0"?>'
                f'<html xmlns="http://www.w3.org/1999/xhtml"><body>'
                f'<h1>第 {i} 章</h1>'
                f'<p>第 {i} 章的正文内容，用于验证定位是否落到正确的章。</p>'
                f'</body></html>')


# ---------------------------------------------------------------- 测试装置
class Rig:
    """一个可控的 Tk 应用 + 一本合成书 + 可断言的 toast 收集器。"""

    def __init__(self, td: str):
        self.td = td
        self.book = os.path.join(td, "p0f-ui.epub")
        make_epub(self.book, 3)
        self.doc = EpubDocument(self.book)
        self.notices: list[str] = []
        self.app = None
        self.reader = None

    def start(self):
        self.app = DesktopApp()
        self.app.update()
        self.reader = self.app.sections["reader"]
        # toast 收集器：替换 notify，记录全部文案
        self.reader.app.notify = self._notify
        return self

    def _notify(self, message: str, error: bool = False) -> None:
        self.notices.append(str(message))

    def open_book(self, key: str, last: dict, ext: str = ".epub") -> None:
        """模拟「打开一本书」：注入进度后调用 _opened。"""
        svc.book_meta = lambda _k, _l=last, _e=ext: {
            "last": _l, "bookmarks": [], "annotations": [],
            "ext": _e, "key": _k, "title": "测试书",
        }
        self.reader._opened(key, self.doc)
        for _ in range(10):
            self.app.update()

    def stop(self):
        try:
            if self.app is not None:
                self.app.destroy()
        except Exception:  # noqa: BLE001
            pass


def main() -> int:
    print("=" * 62)
    print("P0-f 界面层（toast 噪音 / 书签文案 / 章节落地）")
    print("=" * 62)

    # 真 Tk 需要 ttkbootstrap；缺了就明说，别假装跑过
    try:
        import ttkbootstrap  # noqa: F401
    except ImportError:
        print("  [SKIP] 缺 ttkbootstrap —— 必须用 .venv\\Scripts\\python.exe 跑")
        print("结果：0 通过 / 0 失败")
        return 0

    td = tempfile.mkdtemp(prefix="kb-p0f-ui-")
    # 偏好文件重定向 → 不污染用户真实 desktop-prefs.json
    old_prefs = ui_mod.PREFS_PATH
    old_meta = svc.book_meta
    old_save = svc.save_progress
    old_stats = reader_mod.STATS_PATH
    ui_mod.PREFS_PATH = os.path.join(td, "prefs.json")
    reader_mod.STATS_PATH = os.path.join(td, "reading-stats.json")
    svc.save_progress = lambda *_a, **_k: None
    errors: list[str] = []

    rig = Rig(td)
    try:
        rig.start()
        rig.app.tasks.path = os.path.join(td, "tasks.json")
        rig.app.report_callback_exception = lambda exc, val, tb: errors.append(str(val))

        # ---------------------------------------------------------- 第 1 条
        print("\n【1】CFI 进度 → Tk 打开 → 恢复到正确的章 + 弹一次 toast")
        # /6/4! → spine 索引 4//2-1 = 1 → 第 2 章（chapters[1]）
        rig.open_book("p0f-cfi-key", {
            "cfi": "epubcfi(/6/4!/4/2/1:0)", "percent": 33.3, "chapter": ""})
        chk(rig.reader.chapter == 1,
            f"CFI 进度恢复到正确的章（期望 chapters[1]，实际 {rig.reader.chapter}）",
            "静默归零 = 最高优先级的失效")
        chk(len(rig.notices) == 1,
            f"恰好弹一次 toast（实际 {len(rig.notices)} 条：{rig.notices}）")
        chk(any("已定位到第 2 章" in n for n in rig.notices),
            f"toast 指明定位到了第几章（实际：{rig.notices}）")
        chk(not any("精确" in n for n in rig.notices),
            "toast 不得宣称「精确恢复」（CFI 只能定位到章，段落恒为 0）")

        # ---------------------------------------------------------- 第 5 条
        print("\n【2】不引入 toast 噪音：同一本书重复打开不反复弹")
        before = len(rig.notices)
        rig.open_book("p0f-cfi-key", {
            "cfi": "epubcfi(/6/4!/4/2/1:0)", "percent": 33.3, "chapter": ""})
        chk(len(rig.notices) == before,
            f"同一本书二次打开不再弹 toast（新增 {len(rig.notices) - before} 条）",
            "marker 必须是 ReaderSection 的实例级内存集合，"
            "同一个实例上二次打开才有效")
        chk(rig.reader.chapter == 1,
            "二次打开仍应恢复到正确的章")

        print("\n【3】kb: 进度（常规路径）→ 完全不弹 toast")
        rig.notices.clear()
        rig.open_book("p0f-kb-key", {
            "cfi": "kb:OEBPS/chap2.xhtml:0:0", "percent": 33.3, "chapter": "第 2 章"})
        chk(len(rig.notices) == 0,
            f"kb: 进度不弹 toast（实际 {rig.notices}）",
            "只有 CFI 回落时才提示")
        chk(rig.reader.chapter == 1,
            f"kb: 进度仍定位到第 2 章（实际 {rig.reader.chapter}）",
            "常规路径行为不得变化")

        # ---------------------------------------------------------- 第 6 条
        print("\n【4】纯文本书（TXT）的 CFI 进度 → 明确提示，不静默归零")
        rig.notices.clear()
        rig.open_book("p0f-txt-key", {
            "cfi": "epubcfi(/6/4!/4/2/1:0)", "percent": 33.3, "chapter": ""},
            ext=".txt")
        chk(len(rig.notices) >= 1,
            f"纯文本书的 CFI 进度必须给提示（实际 {rig.notices}）",
            "两端各自转换 → spine 结构不同 → 位置映射天然不成立")
        chk(any("纯文本" in n for n in rig.notices),
            f"提示须说明「纯文本无法按位置恢复」（实际：{rig.notices}）")

        # --------------------------------------------------- none 分支（新增）
        print("\n【5】CFI 进度完全定位不到 → 必须提示，不静默归零")
        # 实测：真实 progress.json 里有 6 条 CFI 记录的 percent == 0，
        # 它们在 Tk 打开时既映射不到 spine、也没有百分比可兜底
        # → reason=none → 落回第 1 章。**这正是「静默归零」的反面**，
        # 必须有提示，否则用户以为进度丢了。
        rig.notices.clear()
        rig.open_book("p0f-none-key", {
            "cfi": "epubcfi(/6/998!/4/2/1:0)", "percent": 0.0, "chapter": ""})
        chk(len(rig.notices) == 1,
            f"完全定位不到时必须弹一次提示（实际 {len(rig.notices)} 条：{rig.notices}）",
            "静默落在第 1 章 = P0-f 要消灭的那个失效")
        chk(any("无法定位" in n for n in rig.notices),
            f"提示须说明「无法定位到对应位置」（实际：{rig.notices}）")
        chk(not any("已定位到第" in n for n in rig.notices),
            f"定位失败时不得宣称「已定位到第 N 章」（实际：{rig.notices}）")

        # ---------------------------------------------------------- 第 2 条
        print("\n【5】CFI 书签 → Tk 点击 → 提示指明来源")
        rig.notices.clear()
        rig.reader.bookmarks = [{
            "id": "b1", "cfi": "epubcfi(/6/4!/4/2/1:0)", "href": "",
            "chapter": "第 2 节", "excerpt": "", "note": "",
            "created_at": 1, "updated_at": 1, "deleted_at": 0, "at": 1}]
        rig.reader.bookmark_tree.insert("", "end", text="第 2 节")
        rig.reader.bookmark_tree.selection_set(rig.reader.bookmark_tree.get_children()[0])
        rig.reader._goto_bookmark(None)
        chk(len(rig.notices) == 1,
            f"CFI 书签点击弹一次提示（实际 {rig.notices}）")
        chk(any("Tauri" in n for n in rig.notices),
            f"提示须指明来源是 Tauri 版（实际：{rig.notices}）")
        chk(not any("定位已失效" in n for n in rig.notices),
            f"不得再用含糊的「定位已失效」（实际：{rig.notices}）")

        print("\n【6】kb: 书签 → Tk 点击 → 正常跳转，不提示")
        rig.notices.clear()
        rig.reader.bookmarks = [{
            "id": "b2", "cfi": "kb:OEBPS/chap3.xhtml:0:0",
            "href": "OEBPS/chap3.xhtml", "chapter": "第 3 章",
            "excerpt": "", "note": "", "created_at": 1,
            "updated_at": 1, "deleted_at": 0, "at": 1}]
        rig.reader.bookmark_tree.delete(rig.reader.bookmark_tree.get_children()[0])
        rig.reader.bookmark_tree.insert("", "end", text="第 3 章")
        rig.reader.bookmark_tree.selection_set(rig.reader.bookmark_tree.get_children()[0])
        rig.reader._goto_bookmark(None)
        chk(len(rig.notices) == 0,
            f"kb: 书签正常跳转不提示（实际 {rig.notices}）")
        chk(rig.reader.chapter == 2,
            f"kb: 书签跳到第 3 章（实际 {rig.reader.chapter}）")

        chk(not errors, f"界面层无未捕获异常（{errors}）")
    finally:
        rig.stop()
        ui_mod.PREFS_PATH = old_prefs
        svc.book_meta = old_meta
        svc.save_progress = old_save
        reader_mod.STATS_PATH = old_stats
        shutil.rmtree(td, ignore_errors=True)

    if NOTES:
        print("\n失败明细：")
        for n in NOTES:
            print(f"  - {n}")
    print(f"\n结果：{PASS} 通过 / {FAIL} 失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
