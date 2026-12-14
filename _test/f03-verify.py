# -*- coding: utf-8 -*-
"""F-03 自产标注导出验收：8 条验收标准逐条断言。

跑法：.venv/Scripts/python.exe _test/f03-verify.py
不碰用户真实 annotations.json：reader 的路径常量全部改到临时目录；
sidecar 方法通过 mock 注入固定数据。改前基线从 `git show HEAD:kindle/exporter.py`
实时加载，避免把一次性哈希写死在测试里。
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
import zipfile
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from kindle import exporter as E                                    # noqa: E402
from kindle import reader as R                                      # noqa: E402
from desktop import services as svc                                 # noqa: E402
import kb_core                                                      # noqa: E402

KEY = "0123456789abcdef"
KEY2 = "fedcba9876543210"
AT1 = 1700000000
AT2 = AT1 + 60

GROUPS = [
    {
        "title": "基线测试书A",
        "author": "张三",
        "items": [
            {"id": "a1", "chapter": "第一章 起", "text": "这是原文甲。",
             "type": "highlight", "pre": "前文甲", "post": "后文甲",
             "color": "yellow", "style": "highlight", "at": AT1},
            # 旧记录：没有 color/style/pre/post，必须降级不抛错
            {"id": "a2", "chapter": "第一章 起", "text": "这是原文乙。",
             "type": "highlight", "at": AT2},
        ],
    },
    {
        "title": "书B",
        "author": "",
        "items": [
            {"id": "b1", "chapter": "第二章", "text": '原文B，含,逗号与"引号"',
             "type": "highlight", "pre": "", "post": "后B", "color": "",
             "style": "underline", "at": AT1 + 120},
        ],
    },
]

WORDS = [
    {"word": "serendipity", "lang": "en", "lookups": 2,
     "last_lookup": "2023-11-15", "contexts": [{"text": "a lucky find", "book": "基线测试书A"}]},
]
DEVICE = {"name": "Kindle", "root": "/mnt/kindle"}
FIXED_NOW = "2023-11-15 00:00:00"
ISO1 = E._fmt_time(AT1)


def _zip_entries(data: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return {n: zf.read(n) for n in zf.namelist()}


def _old_exporter():
    """从 F-03 实现前的基线提交载入 exporter，用于「不引入新失败」逐字节对比。

    a7409e1 是 F-03 实现前的最后一个提交（团队基线）；commit 之后 HEAD 会前移，
    所以固定用它而不是 HEAD，避免测试退化成「改动后跟改动后比」。

    ⚠️ **绝不允许回退到 HEAD**：HEAD 就是改后的代码，回退等于「改动后 vs 改动后」
    逐字节比较 —— 永远通过，验收 7 变成假绿守卫，比没这条测试更危险。
    基线取不到（浅 clone --depth 1、ref 被 gc、rebase 掉该 commit）就明确 skip，
    让「这条没跑」显式可见，而不是静默变成一条永远绿的断言。
    """
    src = None
    for ref in ("a7409e1:kindle/exporter.py",):
        try:
            src = subprocess.check_output(["git", "show", ref], cwd=ROOT,
                                          stderr=subprocess.DEVNULL)
            break
        except subprocess.CalledProcessError:
            continue
    if src is None:
        raise unittest.SkipTest(
            "找不到 F-03 实现前的基线提交 a7409e1（浅 clone 或 ref 已 gc），无法校验验收 7")
    mod = types.ModuleType("old_exporter")
    mod.__file__ = os.path.join(ROOT, "kindle", "exporter.py")
    mod.__package__ = "kindle"
    exec(compile(src, mod.__file__, "exec"), mod.__dict__)  # noqa: S102 - 仓库内可信源码
    mod._now = lambda: FIXED_NOW
    return mod


class PureFunctions(unittest.TestCase):
    """验收 1/2/3：三格式字段、BOM、降级、时间口径。"""

    def setUp(self):
        self.real_now = E._now
        E._now = lambda: FIXED_NOW

    def tearDown(self):
        E._now = self.real_now

    def test_md_fields_and_legacy_fallback(self):
        md = E.local_annotations_md(GROUPS)
        for frag in ("## 基线测试书A", "## 书B", "> 张三", "### 第一章 起",
                     "> 这是原文甲。", "> 前：前文甲", "> 后：后文甲",
                     "> 原文B，含,逗号与", "样式：underline", ISO1):
            self.assertIn(frag, md, frag)
        # 旧记录：无 color/style → 空色 + highlight；无 pre/post → 不输出上下文行
        self.assertIn("颜色：默认 · 样式：highlight", md)
        self.assertEqual(md.count("> 前："), 1)
        self.assertEqual(md.count("> 后："), 2)
        # 单文件多书：H1 只能有一个（文件标题），书名占 H2、章节占 H3
        self.assertEqual(sum(1 for ln in md.splitlines() if ln.startswith("# ")), 1)
        # 同一章节的连续标注只出现一次标题（否则锚点重复、渲染成重复分节）
        self.assertEqual(md.count("### 第一章 起"), 1)

    def test_csv_bom_and_header(self):
        name, data, mime = E.build_export("local-annotations-csv", GROUPS, [], {})
        self.assertEqual((name, mime), ("我的标注.csv", "text/csv"))
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
        self.assertEqual(rows[0], ["书名", "作者", "章节", "原文", "前文", "后文",
                                   "颜色", "样式", "时间"])
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[1], ["基线测试书A", "张三", "第一章 起", "这是原文甲。",
                                   "前文甲", "后文甲", "yellow", "highlight", ISO1])
        self.assertEqual(rows[2][6:8], ["", "highlight"])  # 旧记录降级
        self.assertEqual(rows[2][8], E._fmt_time(AT2))

    def test_no_bom_in_md_json_and_json_fields(self):
        _, md, _ = E.build_export("local-annotations-md", GROUPS, [], {})
        _, js, mime = E.build_export("local-annotations-json", GROUPS, [], {})
        self.assertFalse(md.startswith(b"\xef\xbb\xbf"))
        self.assertFalse(js.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(mime, "application/json")
        obj = json.loads(js.decode("utf-8"))
        self.assertEqual(obj["generator"], "Kindle 桥 · 我的标注")
        self.assertTrue(obj["exported_at"])
        self.assertEqual(len(obj["books"]), 2)
        self.assertEqual(sum(len(b["items"]) for b in obj["books"]), 3)
        it = obj["books"][0]["items"][0]
        self.assertEqual(it["pre"], "前文甲")
        self.assertEqual(it["post"], "后文甲")
        self.assertEqual(it["time"], ISO1)
        self.assertEqual(obj["books"][0]["items"][1]["style"], "highlight")
        self.assertEqual(obj["books"][0]["items"][1]["color"], "")

    def test_three_formats_consistent(self):
        _, md, _ = E.build_export("local-annotations-md", GROUPS, [], {})
        _, csv_b, _ = E.build_export("local-annotations-csv", GROUPS, [], {})
        _, js, _ = E.build_export("local-annotations-json", GROUPS, [], {})
        texts = [i["text"] for g in GROUPS for i in g["items"]]
        rows = list(csv.reader(io.StringIO(csv_b.decode("utf-8-sig"))))[1:]
        obj = json.loads(js.decode("utf-8"))
        for t in texts:
            self.assertIn(t, md.decode("utf-8"))
        self.assertEqual([r[3] for r in rows], texts)  # CSV 逗号/引号转义后按列还原
        self.assertEqual([i["text"] for b in obj["books"] for i in b["items"]], texts)
        self.assertEqual(len(rows), sum(len(b["items"]) for b in obj["books"]))

    def test_empty_input(self):
        for kind, mime in (("local-annotations-md", "text/markdown"),
                           ("local-annotations-csv", "text/csv"),
                           ("local-annotations-json", "application/json")):
            name, data, got = E.build_export(kind, [], [], {})
            self.assertTrue(data)
            self.assertEqual(got, mime)
            self.assertTrue(name.startswith("我的标注."))
        self.assertIn("标注数：0", E.local_annotations_md([]))
        self.assertEqual(list(csv.reader(io.StringIO(E.local_annotations_csv([])))),
                         [["书名", "作者", "章节", "原文", "前文", "后文", "颜色", "样式", "时间"]])
        self.assertEqual(json.loads(E.local_annotations_json([]))["books"], [])

    def test_legacy_exports_byte_identical_to_head(self):
        """验收 7：highlights-*/vocab-*/weread/all 与改动前完全一致。

        基线取不到时**跳过**（不是失败也不是假绿）：见 _old_exporter 的注释。
        """
        try:
            old = _old_exporter()
        except unittest.SkipTest as exc:
            self.skipTest(str(exc))
            return
        self.assertEqual(E._now(), old._now())
        for kind in ("highlights-md", "highlights-csv", "highlights-json",
                     "weread-txt", "vocab-csv", "vocab-anki", "vocab-md", "all"):
            new_name, new_data, new_mime = E.build_export(kind, GROUPS, WORDS, DEVICE)
            old_name, old_data, old_mime = old.build_export(kind, GROUPS, WORDS, DEVICE)
            self.assertEqual((new_name, new_mime), (old_name, old_mime), kind)
            if kind in ("highlights-md", "all"):
                # zip 成员自带 DOS 时间戳，只比内容字节（两版逐成员相等）
                self.assertEqual(_zip_entries(new_data), _zip_entries(old_data), kind)
            else:
                self.assertEqual(new_data, old_data, kind)


class ReaderStore(unittest.TestCase):
    """验收 3/4：add_annot 落 pre/post、id 不变、历史记录兼容。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="f03-annot-")
        self.path = os.path.join(self.tmp, "annotations.json")
        self.old_path = R.ANNOT_PATH
        R.ANNOT_PATH = self.path

    def tearDown(self):
        R.ANNOT_PATH = self.old_path

    def test_add_annot_stores_context_without_changing_id(self):
        res = R.add_annot(KEY, "划线文本", cfi="epubcfi(/6/4!)", note="",
                          chapter="第一节", pre="A" * 200, post="后文")
        self.assertTrue(res["ok"])
        item = res["item"]
        self.assertEqual(item["pre"], "A" * 120)   # 落库截断
        self.assertEqual(item["post"], "后文")
        self.assertEqual(item["id"], hashlib.sha1(
            f"{KEY}|epubcfi(/6/4!)|划线文本".encode("utf-8")).hexdigest()[:12])
        again = R.add_annot(KEY, "划线文本", cfi="epubcfi(/6/4!)",
                            pre="完全不同的前后文", post="XYZ")
        self.assertEqual(again["item"]["id"], item["id"])
        self.assertEqual(again["item"]["pre"], "A" * 120)  # 去重返回文件里那条

    def test_historical_records_export_without_keyerror(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({KEY: [{"id": "old1", "text": "旧划线", "chapter": "旧章",
                              "cfi": "", "note": "", "at": AT1}]}, f)
        items = R.annots_of(KEY)   # 旧记录不因缺 pre/post 崩溃
        self.assertEqual(items[0]["style"], "highlight")
        self.assertEqual(items[0]["color"], "")
        self.assertNotIn("pre", items[0])
        _, data, _ = E.build_export("local-annotations-json",
                                    [{"title": "T", "author": "", "items": items}], [], {})
        self.assertIn("旧划线", data.decode("utf-8"))


class TkSide(unittest.TestCase):
    """验收 6：Tk 版入口与 Tauri 版同源同字节；空导出不落盘。"""

    def test_tk_kinds_contain_local_annotations(self):
        from desktop.ui.pages.export import ExportSection
        kinds = [k for k, _n, _d in ExportSection.KINDS]
        for want in ("local-annotations-md", "local-annotations-csv",
                     "local-annotations-json"):
            self.assertIn(want, kinds)
        # 两类数据源要能一眼分清：自产三项在设备三项之前
        self.assertLess(kinds.index("local-annotations-md"),
                        kinds.index("highlights-md"))
        names = dict((k, (n, d)) for k, n, d in ExportSection.KINDS)
        self.assertEqual(names["local-annotations-md"][0], "我的标注 Markdown")
        self.assertIn("不含设备标注", names["local-annotations-md"][1])
        self.assertEqual(names["local-annotations-csv"][0], "我的标注 CSV")
        self.assertIn("Excel", names["local-annotations-csv"][1])
        self.assertEqual(names["local-annotations-json"][0], "我的标注 JSON")
        self.assertIn("完整结构", names["local-annotations-json"][1])

    def test_tk_export_data_bytes_identical_to_pure_function(self):
        raw = {KEY: [{"id": "x", "text": "两端一致", "chapter": "第一章",
                      "pre": "前文", "post": "后文", "color": "yellow",
                      "style": "highlight", "at": AT1}]}
        with mock.patch.object(svc.reader_mod, "load_annots", lambda: raw), \
             mock.patch.object(svc.reader_mod, "resolve_path", lambda k: None), \
             mock.patch.object(svc, "collect", side_effect=AssertionError("混入设备数据")):
            groups = [{"title": KEY, "author": "", "items": svc.reader_mod.annots_of(KEY)}]
            tk_name, tk_data, tk_mime = svc.export_data("local-annotations-md")
            direct = svc.export_local_annotations("md")
            expect = E.build_export("local-annotations-md", groups, [], {})
        self.assertEqual(tk_data, direct[1])       # Tk 入口与直调逐字节相等
        self.assertEqual(tk_data, expect[1])      # 与纯函数输出逐字节相等
        self.assertEqual((tk_name, tk_mime), (expect[0], expect[2]))

    def test_tk_empty_export_blocks_file_write(self):
        from desktop.ui.pages.export import ExportSection
        sec = ExportSection.__new__(ExportSection)   # 不实例化 Tk，只验逻辑
        sec.app = _FakeApp()
        sec.kinds = _FakeTree()
        with mock.patch.object(svc, "export_data", return_value=("", b"", "")), \
             mock.patch("desktop.ui.pages.export.filedialog") as fd:
            ExportSection.do_export(sec)
        fd.asksaveasfilename.assert_not_called()      # 空数据不弹保存框
        self.assertTrue(sec.app.messages)
        self.assertIn("还没有自产标注", sec.app.messages[0][0])

    def test_tk_empty_export_returns_empty_name_and_bytes(self):
        with mock.patch.object(svc.reader_mod, "load_annots", lambda: {}):
            name, data, mime = svc.export_local_annotations("md")
        self.assertEqual(name, "")
        self.assertEqual(data, b"")
        self.assertEqual(mime, "")


class _FakeApp:
    """只记录 notify 的假 app（Tk 界面不真起）。"""

    def __init__(self):
        self.messages: list = []

    def notify(self, msg: str, bad: bool = False) -> None:
        self.messages.append((msg, bad))


class _FakeTree:
    """只回一个选中项的假树（ttk.Treeview 不必真建）。"""

    def __init__(self):
        self._sel = ["local-annotations-md"]

    def selection(self):
        return list(self._sel)

    def index(self, _item):
        return 0


class SidecarExport(unittest.TestCase):
    """验收 1/6/8：协议层 base64 逐字节一致、空/超限/非法格式。"""

    def test_method_registered(self):
        self.assertIn("export.annotations", kb_core.METHODS)

    def test_export_local_annotations_matches_pure_function_and_excludes_device(self):
        raw = {KEY: [{"id": "x", "text": "自产原文", "chapter": "第三节",
                      "pre": "前", "post": "后", "color": "yellow",
                      "style": "highlight", "at": AT1}]}
        # collect()/parse_clippings 一旦被调用就失败 → 证明只走 annotations.json
        with mock.patch.object(svc.reader_mod, "load_annots", lambda: raw), \
             mock.patch.object(svc.reader_mod, "resolve_path", lambda k: "/fake/a.epub"), \
             mock.patch.object(svc.reader_mod, "meta",
                               lambda p: {"title": "我的书", "author": "李四"}), \
             mock.patch.object(svc, "collect", return_value={
                 "highlights": {"groups": [{"title": "设备书", "author": "设备作者",
                                            "items": [{"text": "设备裁剪不该出现",
                                                       "type": "highlight"}]}]},
                 "vocab": {"words": []}, "device": DEVICE}), \
             mock.patch.object(svc.clip_mod, "parse_clippings",
                               side_effect=AssertionError("混入了设备数据")):
            groups = [{"title": "我的书", "author": "李四", "items":
                       svc.reader_mod.annots_of(KEY)}]
            for fmt in ("md", "csv", "json"):
                got = svc.export_local_annotations(fmt)
                expect = E.build_export(f"local-annotations-{fmt}", groups, [], {})
                self.assertEqual(got, expect, fmt)
                self.assertEqual(got[2], {"md": "text/markdown", "csv": "text/csv",
                                          "json": "application/json"}[fmt])
                # 设备 clippings 样本与自产标注并存，导出里绝不能出现设备那条
                self.assertNotIn("设备裁剪不该出现".encode("utf-8"), got[1])
        # export_data 也必须走同一条路
        with mock.patch.object(svc, "export_local_annotations",
                               return_value=("我的标注.md", b"x", "text/markdown")) as m:
            self.assertEqual(svc.export_data("local-annotations-md"),
                             ("我的标注.md", b"x", "text/markdown"))
            m.assert_called_once_with("md")

    def test_real_empty_annotations_get_chinese_error(self):
        with mock.patch.object(svc.reader_mod, "load_annots", lambda: {}):
            self.assertEqual(svc.export_local_annotations("md"), ("", b"", ""))
            res = kb_core.METHODS["export.annotations"]({"format": "md"})
        self.assertEqual(res, {"ok": False,
                               "error": "还没有自产标注，请先在阅读器中划词"})

    def test_protocol_b64_is_byte_identical(self):
        payload = ("我的标注.json", b"self-made\xe4\xb8\xad\xe6\x96\x87", "application/json")
        with mock.patch.object(svc, "export_local_annotations", return_value=payload):
            res = kb_core.METHODS["export.annotations"]({"format": "json"})
        self.assertTrue(res["ok"])
        self.assertEqual(res["filename"], "我的标注.json")
        self.assertEqual(res["mime"], "application/json")
        self.assertEqual(base64.b64decode(res["content_b64"]), payload[1])

    def test_protocol_errors_and_boundaries(self):
        fn = kb_core.METHODS["export.annotations"]
        self.assertEqual(fn({"format": "txt"}),
                         {"ok": False, "error": "不支持的导出格式"})
        self.assertEqual(fn({}), {"ok": False, "error": "不支持的导出格式"})
        with mock.patch.object(svc, "export_local_annotations",
                               return_value=("我的标注.md", b"", "text/markdown")):
            res = fn({"format": "md"})
        self.assertFalse(res["ok"])
        self.assertIn("还没有自产标注", res["error"])
        with mock.patch.object(svc, "export_local_annotations",
                               return_value=("我的标注.md", b"x" * (5 * 1024 * 1024 + 1),
                                             "text/markdown")):
            res = fn({"format": "md"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"], "标注过多，请分书导出")
        # 正好 5MB 可以通过（边界是「大于」）
        with mock.patch.object(svc, "export_local_annotations",
                               return_value=("我的标注.md", b"x" * (5 * 1024 * 1024),
                                             "text/markdown")):
            self.assertTrue(fn({"format": "md"})["ok"])
        with mock.patch.object(svc, "export_local_annotations",
                               side_effect=RuntimeError("boom")):
            res = fn({"format": "csv"})
        self.assertFalse(res["ok"])
        self.assertIn("导出标注失败", res["error"])

    def test_full_chain_decodes_to_pure_function_bytes(self):
        raw = {KEY2: [{"id": "z", "text": "整链原文", "chapter": "第四章",
                       "pre": "整链前", "post": "整链后", "color": "",
                       "style": "", "at": AT2}]}
        with mock.patch.object(svc.reader_mod, "load_annots", lambda: raw), \
             mock.patch.object(svc.reader_mod, "resolve_path", lambda k: None), \
             mock.patch.object(svc, "collect", side_effect=AssertionError("混入设备数据")):
            groups = [{"title": KEY2, "author": "", "items": svc.reader_mod.annots_of(KEY2)}]
            for fmt in ("md", "csv", "json"):
                res = kb_core.METHODS["export.annotations"]({"format": fmt})
                self.assertTrue(res["ok"], res)
                got = base64.b64decode(res["content_b64"])
                self.assertEqual(got, E.build_export(
                    f"local-annotations-{fmt}", groups, [], {})[1], fmt)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    failed = len(result.failures) + len(result.errors)
    skipped = len(result.skipped)
    # 与项目其它测试套件保持一致，run-regression.py 靠这行统计断言数。
    # skip（基线提交取不到）既不算通过也不算失败 → 单独标出，避免被当成绿。
    passed = result.testsRun - failed - skipped
    tail = f"，{skipped} 跳过" if skipped else ""
    print(f"\n=== F-03 自产标注导出：{passed} 通过 / {failed} 失败{tail} ===")
    sys.exit(0 if result.wasSuccessful() else 1)
