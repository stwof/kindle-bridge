# -*- coding: utf-8 -*-
"""F-21 跨端定位串收敛治理：后端单测与单一入口静态不变量。

覆盖：
  * locator.resolve 统一收口 kb: / epubcfi(...) / 百分比兜底；
  * progress.resolve 兼容别名与 P0-f reason 口径不变；
  * 7 条 kb: 存量记录全部「不静默失败」（2 恢复 + 5 区分原因提示）；
  * Tk 书签在 Tauri 可跳、Tauri 书签在 Tk 可跳（章级）；
  * 全项目只有一处 locator 解析逻辑（前端 / Python 双向静态断言）。

跑法：
    .venv/Scripts/python.exe _test/test-f21-locator.py
"""
from __future__ import annotations

import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import epubdoc as E          # noqa: E402
from desktop.ui.pages import reader as rpage  # noqa: E402
import kb_core                            # noqa: E402

FIX = os.path.join(ROOT, "_test", "f02", "fixtures", "hl-book.epub")
CFI_CHAP2 = "epubcfi(/6/4!/4/2/1:0)"      # N=4 → idx=1 → chap2
CFI_CHAP3 = "epubcfi(/6/6!/4/2/1:0)"      # N=6 → idx=2 → chap3
KB_CHAP2 = "kb:OEBPS/chap2.xhtml:3:5"


class LocatorResolveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.path.exists(FIX):
            raise unittest.SkipTest("缺少 hl-book.epub 样本")
        cls.doc = E.EpubDocument(FIX)

    def setUp(self):
        self._saved = kb_core._doc_for
        kb_core._doc_for = lambda _key: self.doc

    def tearDown(self):
        kb_core._doc_for = self._saved

    def test_format_classifier_is_single_python_entry(self):
        self.assertEqual(E.locator_format(KB_CHAP2), "kb")
        self.assertEqual(E.locator_format(CFI_CHAP2), "cfi")
        self.assertEqual(E.locator_format(""), "none")
        self.assertEqual(E.locator_format("not-a-locator"), "none")
        self.assertIs(kb_core.locator_format, E.locator_format)
        self.assertTrue(rpage._is_cfi_locator(CFI_CHAP2))
        self.assertFalse(rpage._is_cfi_locator(KB_CHAP2))

    def test_resolve_kb_native(self):
        res = kb_core.m_locator_resolve({"key": "x", "loc": KB_CHAP2})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["format"], "kb")
        self.assertTrue(res["native"])
        self.assertEqual(res["reason"], "native")
        self.assertEqual(res["ci"], 1)
        self.assertEqual(res["href"], "OEBPS/chap2.xhtml")
        self.assertEqual(res["para"], 3)
        self.assertEqual(res["char"], 5)
        self.assertTrue(res["snippet"])

    def test_resolve_cfi_spine(self):
        res = kb_core.m_locator_resolve({"key": "x", "loc": CFI_CHAP3})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["format"], "cfi")
        self.assertTrue(res["native"])
        self.assertEqual(res["reason"], "spine")
        self.assertEqual(res["ci"], 2)
        self.assertEqual(res["href"], "OEBPS/chap3.xhtml")
        self.assertTrue(res["snippet"])
        self.assertEqual(res["cfi"], CFI_CHAP3)

    def test_resolve_cfi_miss_falls_back_to_percent(self):
        miss = "epubcfi(/6/998!/4/2)"
        res = kb_core.m_locator_resolve({"key": "x", "loc": miss})
        self.assertFalse(res["ok"])
        self.assertEqual(res["reason"], "spine-miss")
        self.assertEqual(res["format"], "cfi")
        res2 = kb_core.m_locator_resolve({"key": "x", "loc": miss, "percent": 50})
        self.assertTrue(res2["ok"], res2)
        self.assertEqual(res2["reason"], "percent")

    def test_resolve_unknown_with_percent(self):
        no_pct = kb_core.m_locator_resolve({"key": "x", "loc": ""})
        self.assertFalse(no_pct["ok"])
        self.assertEqual(no_pct["reason"], "none")
        self.assertEqual(no_pct["format"], "none")
        self.assertFalse(no_pct["native"])
        with_pct = kb_core.m_locator_resolve({"key": "x", "loc": "weird", "percent": 25})
        self.assertTrue(with_pct["ok"], with_pct)
        self.assertEqual(with_pct["reason"], "percent")

    def test_progress_resolve_legacy_alias_parity(self):
        # kb: 与未知串：兼容别名与统一入口字段完全一致
        for loc in (KB_CHAP2, "weird"):
            old = kb_core.m_progress_resolve({"key": "x", "loc": loc})
            new = kb_core.m_locator_resolve({"key": "x", "loc": loc})
            for field in ("ok", "reason", "href", "chapter", "snippet", "para", "char"):
                self.assertEqual(old.get(field), new.get(field), f"{loc} / {field}")
        # P0-f 旧口径：CFI 串在 progress.resolve 里仍返回 not-kb-locator
        self.assertEqual(
            kb_core.m_progress_resolve({"key": "x", "loc": CFI_CHAP2})["reason"],
            "not-kb-locator",
        )
        # 而统一入口 locator.resolve 能读懂同一条 CFI
        self.assertTrue(kb_core.m_locator_resolve({"key": "x", "loc": CFI_CHAP2})["ok"])

    def test_seven_legacy_kb_records_never_silently_fail(self):
        """实测 7 条 kb: 存量：2 恢复 + 3 unsupported(TXT) + 2 href-not-found。"""
        records = [
            ("lunyu", "kb:OEBPS/chap2.xhtml:0:0", True),
            ("honglou", KB_CHAP2, True),
            ("txt1", "kb:OEBPS/chap0001.xhtml:0:0", False),
            ("txt2", "kb:OEBPS/chap0005.xhtml:0:0", False),
            ("txt3", "kb:OEBPS/chap0018.xhtml:0:0", False),
            ("moved1", "kb:OEBPS/chap9998.xhtml:0:0", False),
            ("moved2", "kb:OEBPS/chap9999.xhtml:0:0", False),
        ]
        saved = kb_core._doc_for

        def fake(key):
            if key.startswith("txt"):
                raise ValueError("旧进度迁移暂只支持 EPUB（当前 .txt）")
            return self.doc

        kb_core._doc_for = fake
        try:
            reasons = set()
            for key, loc, expect_ok in records:
                res = kb_core.m_locator_resolve({"key": key, "loc": loc})
                self.assertEqual(res["ok"], expect_ok, f"{key} {loc} → {res}")
                reasons.add(res["reason"])
                if expect_ok:
                    self.assertEqual(res["format"], "kb")
                    self.assertTrue(res["native"])
                    # Tk 侧同一条 kb: 记录也必须能恢复章节（不回写进度）
                    tk = self.doc.locate_with_reason(loc)
                    self.assertEqual(tk["reason"], "native")
                    self.assertEqual(tk["ci"], res["ci"])
            self.assertIn("unsupported", reasons)
            self.assertIn("href-not-found", reasons)
            self.assertTrue(reasons.issubset(
                {"native", "unsupported", "href-not-found", "empty-chapter"}))
        finally:
            kb_core._doc_for = saved

    def test_cross_form_bookmark_roundtrip(self):
        """Tk 书签 → Tauri 可解析；Tauri 书签 → Tk 可跳到对应章。"""
        # Tk 写的 kb: 书签 → Tauri 侧 locator.resolve 给出正文片段
        tk_loc = "kb:OEBPS/chap2.xhtml:0:0"
        dom = kb_core.m_locator_resolve({"key": "x", "loc": tk_loc})
        self.assertTrue(dom["ok"])
        self.assertEqual(dom["ci"], 1)
        self.assertIn(dom["snippet"][:6], self.doc.chapters[1].text)
        # Tauri 写的 CFI 书签 → Tk 侧 locate_with_reason 落到章
        tk = self.doc.locate_with_reason(CFI_CHAP2)
        self.assertEqual(tk["reason"], "spine")
        self.assertEqual(tk["ci"], 1)
        self.assertEqual(tk["para"], 0)
        sidecar = kb_core.m_locator_resolve({"key": "x", "loc": CFI_CHAP2})
        self.assertEqual(sidecar["ci"], tk["ci"])
        self.assertEqual(sidecar["href"], self.doc.chapters[tk["ci"]].href)


class SingleEntryInvariantTests(unittest.TestCase):
    """验收「全项目只有一处 locator 解析逻辑」—— 防止后续迭代重新散落。"""

    def _sources(self):
        out = []
        for base, _dirs, files in os.walk(os.path.join(ROOT, "app", "src")):
            for f in files:
                if f.endswith((".ts", ".tsx")):
                    out.append(os.path.join(base, f))
        return out

    def test_frontend_single_entry(self):
        hits = {"fmt": [], "call": [], "legacy": [], "raw_resolve": [], "method": []}
        for path in self._sources():
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            rel = os.path.relpath(path, ROOT).replace("\\", "/")
            if 'startsWith("kb:")' in text or 'startsWith("epubcfi(")' in text:
                hits["fmt"].append(rel)
            if "api.locatorResolve(" in text:
                hits["call"].append(rel)
            if "resolveKbToCfi" in text or "api.resolve(" in text:
                hits["legacy"].append(rel)
            if '"locator.resolve"' in text:
                hits["method"].append(rel)
            if '"progress.resolve"' in text:
                hits["raw_resolve"].append(rel)
        self.assertEqual(hits["fmt"], ["app/src/lib/locator.ts"], hits)
        self.assertEqual(hits["call"], ["app/src/pages/reader/useLocator.ts"], hits)
        self.assertEqual(hits["method"], ["app/src/lib/core.ts"], hits)
        self.assertEqual(hits["raw_resolve"], ["app/src/lib/core.ts"], hits)
        self.assertEqual(hits["legacy"], [], hits)

    def test_python_and_rust_single_entry(self):
        def read(rel):
            with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
                return fh.read()

        core = read("kb_core.py")
        self.assertIn('@method("locator.resolve")', core)
        self.assertIn("from desktop.epubdoc import Chapter, locator_format", core)
        self.assertNotIn("_CFI_RE", core, "CFI 正则不得在 sidecar 里重复一份")
        reader = read(os.path.join("desktop", "ui", "pages", "reader.py"))
        self.assertEqual(reader.count("def _notify_locator_issue"), 1)
        self.assertIn('return locator_format(loc) == "cfi"', reader)
        rs = read(os.path.join("app", "src-tauri", "src", "lib.rs"))
        self.assertIn('("locator.resolve", 20)', rs)


if __name__ == "__main__":
    unittest.main(verbosity=2)
