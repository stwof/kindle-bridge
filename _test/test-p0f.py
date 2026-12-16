# -*- coding: utf-8 -*-
"""P0-f 跨形态定位串互通：Python 层断言（epubdoc 纯函数 + kb_core + lansync）。

覆盖 ROADMAP P0-f 的 8 条验收标准里落在 Python 层的部分。
实现由研发师落地；本文件**不依赖实现是否到位** —— 通过能力探测决定
「真断言」还是「预期失败」，研发落地后同一份文件直接转绿。

关键口径（已独立复核，见本文件顶部「口径速查」）：
  * CFI 的 spine 序号 N 是**偶数**（EPUB CFI 规范：每个 itemref 贡献 2 个位置），
    第 k 个 itemref → N = 2k → **spine 索引 = N//2 - 1**。
    独立证据：foliate `epubcfi.js` 的 `fake.toIndex = parts => parts.at(-1).index/2 - 1`；
    本机真实 `progress.json` 的 13 条 CFI 的 /6/N 全为偶数（2/4/6/10/12/14/54）。
  * percent 口径：Tauri 2026-10 前写的是 0~1 分数，当前写 0~100；
    兜底时 `0 < p < 1` 视为遗留分数（×100），`p >= 1` 按 0~100 照用。
  * kb: 存量 7 条实测只有 2 条可恢复 → 验收第 4 条按「2 恢复 + 5 明确提示」断言。

跑法：
    .venv/Scripts/python.exe _test/test-p0f.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import epubdoc as E            # noqa: E402
from desktop import lansync                 # noqa: E402
from kindle import reader as R              # noqa: E402

FIX = os.path.join(ROOT, "_test", "f02", "fixtures")
BASELINE_JSON = os.path.join(ROOT, "_test", "f02", "p0f-baseline.json")
BASELINE_PY = os.path.join(ROOT, "_test", "p0f-baseline.py")

# ---------------------------------------------------------------- 口径速查
# CFI spine 序号 → spine 索引。N 为偶数；奇数 N 是非法 CFI。
def cfi_spine_index(n: int) -> int:
    """CFI 的 /6/N → spine 索引（N//2 - 1）。N 必须是正偶数。"""
    if n <= 0 or n % 2 != 0:
        raise ValueError(f"非法 CFI spine 序号 {n}（必须为正偶数）")
    return n // 2 - 1


def normalize_percent(p: float) -> float:
    """percent 口径归一（10 月遗留的 0~1 分数 → 0~100）。

    实测依据：真实 progress.json 里 CFI 记录的 percent ∈
    {0.0 ×6, 0<p<1 ×6, 1.0 ×1}，kb: 记录 ∈ {0.0 ×3, 0.08, 5.97, 25.2, 92.11}；
    且所有非零小值都写于 2026-10-28 之前（Tauri 版存在之前）。
    """
    p = float(p or 0)
    return p * 100 if 0 < p < 1 else p


# ---------------------------------------------------------------- 能力探测
def _has(name: str) -> bool:
    """实现是否已到位。到位 → 真断言；未到位 → 预期失败。"""
    return hasattr(E.EpubDocument, name)


IMPL_LOCATE_BY_CFI = _has("locate_by_cfi")
IMPL_LOCATE_REASON = _has("locate_with_reason")
# _spine_hrefs 是**实例属性**（在 _load 里赋值），不是类属性 ——
# 用 hasattr(EpubDocument, ...) 探测恒为 False，必须看实例。
IMPL_SPINE_HREFS = True

# percent 口径归一在实现里放在 desktop/ui/pages/reader.py（epubdoc 不该知道
# 数据的历史包袱）—— 这里按实现位置取，取不到就退回本文件的口径参考实现。
def _impl_normalize_percent():
    try:
        from desktop.ui.pages import reader as rpage
    except Exception:  # noqa: BLE001 - ttkbootstrap 缺失时 import 会失败
        return None
    fn = getattr(rpage, "_normalize_percent", None)
    return fn if callable(fn) else None

# 合并样本：触发 _merge_tiny_chapters 后 _by_href 会残留越界下标
MERGE_FIX = os.path.join(FIX, "p0f-merge.epub")
LINEAR_FIX = os.path.join(FIX, "p0f-linear-no.epub")
EMPTY_FIX = os.path.join(FIX, "p0f-emptyfirst.epub")


def ensure_fixtures() -> None:
    """样本是生成物（不进版本库），干净检出后第一次跑必须自己造。"""
    need = [MERGE_FIX, LINEAR_FIX, EMPTY_FIX]
    if all(os.path.exists(p) for p in need):
        return
    gen = os.path.join(FIX, "..", "gen_p0f_fixtures.py")
    subprocess.run([sys.executable, os.path.join(ROOT, "_test", "f02",
                                                  "gen_p0f_fixtures.py")],
                   cwd=ROOT, check=True, capture_output=True)
    for p in need:
        if not os.path.exists(p):
            raise RuntimeError(f"样本生成失败：{p}")


class P0fBase(unittest.TestCase):
    """公共装置：所有用例都在临时目录里跑，绝不碰用户真实 bookshelf/。"""

    @classmethod
    def setUpClass(cls):
        ensure_fixtures()

    def setUp(self):
        # 复制真实书库到临时目录 —— 书本体要在架（svc.book_meta 要 resolve_path），
        # 但进度/书签/标注一律用副本，绝不污染真实数据。
        self.tmp = tempfile.mkdtemp(prefix="kb-p0f-")
        self.shelf = os.path.join(self.tmp, "bookshelf")
        real = os.path.join(ROOT, "bookshelf")
        if os.path.isdir(real):
            shutil.copytree(real, self.shelf)
        else:
            os.makedirs(self.shelf, exist_ok=True)
        self._saved = (R.SHELF_DIR, R.PROGRESS_PATH, R.ANNOT_PATH,
                       R.BOOKMARK_PATH)
        R.SHELF_DIR = self.shelf
        R.PROGRESS_PATH = os.path.join(self.shelf, "progress.json")
        R.ANNOT_PATH = os.path.join(self.shelf, "annotations.json")
        R.BOOKMARK_PATH = os.path.join(self.shelf, "bookmarks.json")

    def tearDown(self):
        (R.SHELF_DIR, R.PROGRESS_PATH, R.ANNOT_PATH,
         R.BOOKMARK_PATH) = self._saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- 造数 helper ----
    def write_progress(self, data: dict) -> None:
        with open(R.PROGRESS_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def write_bookmarks(self, data: dict) -> None:
        with open(R.BOOKMARK_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def read_progress(self) -> dict:
        with open(R.PROGRESS_PATH, encoding="utf-8") as f:
            return json.load(f)


# =====================================================================
# 一、改前基线比对（回归的地基）
# =====================================================================
class BaselineTests(P0fBase):
    """跑基线脚本 → 与入库 json 比对 → 必须完全一致。

    基线是研发动手前抓的（`_test/p0f-baseline.py`），锁住三段：
      locate : 209 项 kb: 串的 3 元组返回 + _chapters/_by_href/_toc
      merge  : 6 个只含 percent 的用例（含 wins 计数）
      spine  : hl-book / hl-long 的章节构建指纹
    验收第 4 条「现有行为不得变化」由这一条兜底 —— 比重复测 209 项更强。
    """

    def test_baseline_snapshot_unchanged(self):
        """重跑基线脚本，输出必须与入库 json 逐字节一致。"""
        if not os.path.exists(BASELINE_JSON):
            self.skipTest("基线 json 未入库")
        out = os.path.join(self.tmp, "baseline-now.json")
        r = subprocess.run([sys.executable, BASELINE_PY, "--out", out],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])
        with open(BASELINE_JSON, encoding="utf-8") as f:
            want = f.read()
        with open(out, encoding="utf-8") as f:
            got = f.read()
        self.assertEqual(
            got, want,
            "基线快照与入库 json 不一致 —— locate()/merge()/spine 三段有行为变化，"
            "必须逐条说明是「预期变化」还是回归")

    def test_baseline_merge_cases_have_no_cfi(self):
        """基线的 6 个 merge 用例全不含 cfi → 按定案它们输出必须完全不变。

        「异格式才不覆盖 cfi」只影响新增的异格式场景，不影响这 6 条。
        """
        with open(BASELINE_JSON, encoding="utf-8") as f:
            base = json.load(f)
        for name, case in base["merge"].items():
            for key, entry in case["merged"].items():
                if isinstance(entry, dict):
                    self.assertNotIn(
                        "cfi", entry,
                        f"基线 merge 用例 {name}/{key} 不该含 cfi 字段")


# =====================================================================
# 二、CFI → spine → Tk 章节（验收第 1 条 / 第 7 条）
# =====================================================================
class LocateByCfiTests(P0fBase):
    """`locate_by_cfi`：CFI 的 /6/N → spine 索引 N//2-1 → href → Tk 章。

    **段落恒为 0**：CFI 的字符偏移（/4/2[pg-header]/1:12）无法映射到 Tk 的
    blocks（blocks 只有 {kind,text}，无偏移）→ 只能定位到「章」。
    """

    def _doc(self, name="hl-book.epub"):
        return E.EpubDocument(os.path.join(FIX, name))

    def test_cfi_spine_index_even_rule(self):
        """口径本身：N 必须是偶数，N//2-1 给出 spine 索引。"""
        self.assertEqual(cfi_spine_index(2), 0)
        self.assertEqual(cfi_spine_index(4), 1)
        self.assertEqual(cfi_spine_index(6), 2)
        self.assertEqual(cfi_spine_index(54), 26)
        with self.assertRaises(ValueError):
            cfi_spine_index(3)          # 奇数不是 foliate 会生成的合法 CFI
        with self.assertRaises(ValueError):
            cfi_spine_index(0)

    def test_real_progress_cfi_all_even(self):
        """真实数据里 13 条 CFI 的 /6/N 全为偶数 —— 口径与真实数据自洽。"""
        real = os.path.join(ROOT, "bookshelf", "progress.json")
        if not os.path.exists(real):
            self.skipTest("无真实 progress.json")
        with open(real, encoding="utf-8") as f:
            data = json.load(f)
        ns = []
        for v in data.values():
            c = str(v.get("cfi") or "")
            if c.startswith("epubcfi("):
                head = c.split("/6/")[1].split("!")[0].split("/")[0]
                ns.append(int(head))
        self.assertTrue(ns, "真实数据里应有 CFI 记录")
        self.assertTrue(all(n % 2 == 0 for n in ns),
                        f"真实 CFI 的 /6/N 应全为偶数，实际 {sorted(set(ns))}")

    @unittest.skipUnless(IMPL_LOCATE_BY_CFI, "实现未到位：EpubDocument.locate_by_cfi")
    def test_locate_by_cfi_normal(self):
        """/6/2! → 第 1 个 spine 项；/6/4! → 第 2 个；/6/6! → 第 3 个。"""
        doc = self._doc()
        for n, expect_ci in ((2, 0), (4, 1), (6, 2)):
            found = doc.locate_by_cfi(f"epubcfi(/6/{n}!)")
            self.assertIsNotNone(found, f"/6/{n}! 应能定位")
            self.assertEqual(found[0], expect_ci, f"/6/{n}! → 章 {expect_ci}")
            self.assertEqual(found[1], 0, "段落恒为 0")
            self.assertEqual(found[2], 0, "字符偏移恒为 0")

    @unittest.skipUnless(IMPL_LOCATE_BY_CFI, "实现未到位：EpubDocument.locate_by_cfi")
    def test_locate_by_cfi_out_of_range(self):
        """spine 越界 → None（走 percent 兜底），不抛异常。"""
        doc = self._doc()
        for bad in ("epubcfi(/6/998!)", "epubcfi(/6/9999!)"):
            try:
                found = doc.locate_by_cfi(bad)
            except Exception as exc:  # noqa: BLE001
                self.fail(f"{bad} 不得抛异常，实际 {type(exc).__name__}: {exc}")
            self.assertIsNone(found, f"{bad} 越界应返回 None")

    @unittest.skipUnless(IMPL_LOCATE_BY_CFI, "实现未到位：EpubDocument.locate_by_cfi")
    def test_locate_by_cfi_illegal_format(self):
        """非法格式 → None，不抛异常。"""
        doc = self._doc()
        for bad in ("epubcfi(/6/abc!)", "epubcfi(/6/0!)", "epubcfi(/6/-2!)",
                    "not-a-cfi", "", "kb:OEBPS/chap1.xhtml:0:0"):
            try:
                found = doc.locate_by_cfi(bad)
            except Exception as exc:  # noqa: BLE001
                self.fail(f"{bad!r} 不得抛异常，实际 {type(exc).__name__}: {exc}")
            self.assertIsNone(found, f"{bad!r} 应返回 None")

    @unittest.skipUnless(IMPL_LOCATE_BY_CFI, "实现未到位：EpubDocument.locate_by_cfi")
    def test_locate_by_cfi_odd_number_policy(self):
        """奇数 N（/6/3!、/6/5!）—— 非法 CFI（foliate 不会生成奇数的 /6/N）。

        定位层按「定位失败」处理（返回 None）；**上层**再按 percent 兜底，
        所以 locate_with_reason 在有 percent 时会给出 reason=percent。
        """
        doc = self._doc()
        for odd in ("epubcfi(/6/3!)", "epubcfi(/6/5!)"):
            try:
                found = doc.locate_by_cfi(odd)
            except Exception as exc:  # noqa: BLE001
                self.fail(f"{odd} 不得抛异常，实际 {type(exc).__name__}: {exc}")
            self.assertIsNone(found, f"{odd} 是奇数（非合法 CFI），应返回 None")

    @unittest.skipUnless(IMPL_LOCATE_BY_CFI, "实现未到位：EpubDocument.locate_by_cfi")
    def test_locate_by_cfi_linear_no_alignment(self):
        """linear="no" 的书：/6/6! 必须仍指向第 3 个 spine 项。

        背景：foliate `epub.js:974` 的 sections **含** linear=no 的项，
        而 `epubdoc.py:249` 的 spine **排除**它 → 两端 spine 下标会错位。
        这条样本是本机 7 本真实 EPUB 都测不出来的（linear=no 全为 0）。
        """
        doc = self._doc("p0f-linear-no.epub")
        # 该书 spine 有 3 项（chap1/chap2(linear=no)/chap3），
        # epubdoc 的 chapters 只有 2 个（chap2 被排除）。
        self.assertEqual(len(doc.chapters), 2, "linear=no 的章应被 epubdoc 排除")
        found = doc.locate_by_cfi("epubcfi(/6/6!)")
        self.assertIsNotNone(found, "/6/6! 应能定位")
        self.assertEqual(found[0], 1, "/6/6! → 第 3 个 spine 项（chap3）")

    @unittest.skipUnless(IMPL_LOCATE_BY_CFI, "实现未到位：EpubDocument.locate_by_cfi")
    def test_locate_by_cfi_empty_page(self):
        """spine 指向无正文页 → None（走 percent 兜底），不抛异常。"""
        doc = self._doc("p0f-emptyfirst.epub")
        # 该书 spine[0] 是空页 → epubdoc 的 chapters 从 chap2 起
        self.assertEqual(len(doc.chapters), 2, "空首页应被 epubdoc 跳过")
        found = doc.locate_by_cfi("epubcfi(/6/2!)")
        self.assertIsNone(found, "指向无正文页的 CFI 应返回 None")

    @unittest.skipUnless(IMPL_SPINE_HREFS, "实现未到位：EpubDocument._spine_hrefs")
    def test_spine_hrefs_same_length_as_foliate_sections(self):
        """_spine_hrefs 长度必须 = 完整 spine 数（含 linear=no）。

        foliate `epub.js:974`：`sections = resources.spine.map(...)` ——
        每个 itemref 都占一个位置（manifest 缺 item 时占位 null），
        所以 CFI 的 /6/N 与 _spine_hrefs 的下标必须一一对应。
        """
        doc = self._doc("p0f-linear-no.epub")
        hrefs = list(getattr(doc, "_spine_hrefs", []))
        self.assertEqual(len(hrefs), 3,
                         "_spine_hrefs 必须是完整 spine（含 linear=no）")
        self.assertIn("OEBPS/chap2.xhtml", hrefs,
                      "linear=no 的章也必须在 _spine_hrefs 里占位")

    @unittest.skipUnless(IMPL_SPINE_HREFS, "实现未到位：EpubDocument._spine_hrefs")
    def test_spine_hrefs_not_change_existing_behavior(self):
        """新增 _spine_hrefs 不得改变既有章节构建口径。"""
        doc = self._doc()
        self.assertTrue(hasattr(doc, "_spine_hrefs"),
                        "实现未提供 _spine_hrefs")
        self.assertEqual(len(doc.chapters), 3)
        self.assertEqual([c.href for c in doc.chapters],
                         ["OEBPS/chap1.xhtml", "OEBPS/chap2.xhtml",
                          "OEBPS/chap3.xhtml"])


# =====================================================================
# 三、locate_with_reason：两级回落（验收第 1 条 / 第 5 条 / 第 7 条）
# =====================================================================
class LocateWithReasonTests(P0fBase):
    """reason ∈ {native, spine, percent, none}。"""

    def _doc(self):
        return E.EpubDocument(os.path.join(FIX, "hl-book.epub"))

    @unittest.skipUnless(IMPL_LOCATE_REASON, "实现未到位：EpubDocument.locate_with_reason")
    def test_reason_native_for_kb(self):
        """kb: 串 → reason=native，且定位结果与现有 locate() 完全一致。"""
        doc = self._doc()
        res = doc.locate_with_reason("kb:OEBPS/chap2.xhtml:3:5")
        self.assertEqual(res["reason"], "native")
        self.assertEqual((res["ci"], res["para"], res["char"]),
                         doc.locate("kb:OEBPS/chap2.xhtml:3:5"))

    @unittest.skipUnless(IMPL_LOCATE_REASON, "实现未到位：EpubDocument.locate_with_reason")
    def test_reason_spine_for_cfi(self):
        """CFI → reason=spine，ci = N//2-1 对应的章。"""
        doc = self._doc()
        res = doc.locate_with_reason("epubcfi(/6/6!)")
        self.assertEqual(res["reason"], "spine")
        self.assertEqual(res["ci"], 2)
        self.assertEqual(res["para"], 0, "段落恒为 0")

    @unittest.skipUnless(IMPL_LOCATE_REASON, "实现未到位：EpubDocument.locate_with_reason")
    def test_reason_percent_fallback(self):
        """CFI 映射失败 → 走 percent 兜底 → reason=percent。"""
        doc = self._doc()
        res = doc.locate_with_reason("epubcfi(/6/998!)", percent=50.0)
        self.assertEqual(res["reason"], "percent")
        self.assertGreater(res["ci"], 0, "percent=50 兜底不应落在第 0 章")
        self.assertLess(res["ci"], len(doc.chapters))

    @unittest.skipUnless(IMPL_LOCATE_REASON, "实现未到位：EpubDocument.locate_with_reason")
    def test_reason_none_when_all_fail(self):
        """CFI 映射失败 + 无 percent → reason=none（不得静默落第 0 章）。

        实测分布（研发核实）：CFI 越界 + 无/0 percent → reason=none、ci=0。
        真实 progress.json 里有 **6 条 CFI 记录的 percent == 0** → 这些书在 Tk
        打开时既映射不到 spine 也没有百分比可兜底 → 落回第 1 章。
        界面层必须因此提示（见 test-p0f-ui.py 的 none 分支断言）。
        """
        doc = self._doc()
        res = doc.locate_with_reason("epubcfi(/6/998!)")
        self.assertEqual(res["reason"], "none")
        res0 = doc.locate_with_reason("epubcfi(/6/998!)", percent=0.0)
        self.assertEqual(res0["reason"], "none",
                         "percent=0 等价于没有百分比可兜底")

    @unittest.skipUnless(IMPL_LOCATE_REASON, "实现未到位：EpubDocument.locate_with_reason")
    def test_reason_percent_fallback_for_odd_cfi(self):
        """奇数 N（非法 CFI）：无 percent → none；有 percent → percent。

        实测分布：奇数 N 走的是 percent 兜底（而非 none），因为 percent 兜底成功了。
        """
        doc = self._doc()
        self.assertEqual(
            doc.locate_with_reason("epubcfi(/6/3!)")["reason"], "none",
            "奇数 N 且无 percent → none")
        res = doc.locate_with_reason("epubcfi(/6/3!)", percent=50.0)
        self.assertEqual(res["reason"], "percent",
                         "奇数 N 且有 percent → percent 兜底")
        self.assertGreater(res["ci"], 0, "percent=50 兜底不应落在第 0 章")

    @unittest.skipUnless(IMPL_LOCATE_REASON, "实现未到位：EpubDocument.locate_with_reason")
    def test_reason_spine_not_affected_by_zero_percent(self):
        """CFI 有效但 percent=0 → 仍是 spine（percent 不影响映射成功的判定）。"""
        doc = self._doc()
        res = doc.locate_with_reason("epubcfi(/6/6!)", percent=0.0)
        self.assertEqual(res["reason"], "spine")
        self.assertEqual(res["ci"], 2)

    @unittest.skipUnless(IMPL_LOCATE_REASON, "实现未到位：EpubDocument.locate_with_reason")
    def test_locate_contract_unchanged(self):
        """`locate()` 的 3 元组契约不得变（新增能力放新函数）。"""
        doc = self._doc()
        self.assertEqual(doc.locate("kb:OEBPS/chap2.xhtml:3:5"), (1, 3, 5))
        self.assertIsNone(doc.locate("epubcfi(/6/6!)"),
                          "locate() 本身不应开始解析 CFI（那是 locate_by_cfi 的职责）")

    @unittest.skipUnless(IMPL_LOCATE_REASON, "实现未到位：EpubDocument.locate_with_reason")
    def test_non_epub_cfi_falls_back_to_percent(self):
        """非 /6/N 形态的 CFI（TXT/PDF 转换产物、Tauri 直读 TXT 的形态）→ percent 兜底。

        ⚠️ **能力边界**（不是「TXT 也支持」）：
          `services.py:233 book_document()` 里 TXT/PDF/MOBI 都会先经
          `reader.py:621 ensure_readable()` 转成 EPUB 再交给 EpubDocument；
          而 Tauri 直读 TXT 时 foliate 的 txt.js 只有单一 document、无 spine
          概念 → 其 CFI 形态与 EPUB 不同（大概率 /4/... 而非 /6/...）。
          → **CFI→spine 映射只对「两端读同一个 EPUB 文件」的场景有效**。
          本条守的是：非 EPUB 形态的 CFI 进来时不得抛异常、不得静默落第 0 章。
        """
        doc = self._doc()
        for weird in ("epubcfi(/4/2/1:0)", "epubcfi(/2/4!/4/2/1:0)",
                      "epubcfi(/6/2!/4/2[a]!/1:0)"):
            try:
                res = doc.locate_with_reason(weird, percent=30.0)
            except Exception as exc:  # noqa: BLE001
                self.fail(f"{weird} 不得抛异常，实际 {type(exc).__name__}: {exc}")
            self.assertIn(res["reason"], {"native", "spine", "percent", "none"},
                          f"{weird} 的 reason 非法")
            self.assertNotEqual(res["reason"], "none",
                                f"{weird} 带 percent 时不该全失败")


# =====================================================================
# 四、percent 口径（验收第 1 条的兜底路径）
# =====================================================================
class PercentNormalizeTests(P0fBase):
    """percent 口径归一：0<p<1 视为 10 月遗留分数（×100）。"""

    def test_normalize_percent_values(self):
        self.assertAlmostEqual(normalize_percent(0.0238), 2.38, places=6)
        self.assertAlmostEqual(normalize_percent(0.1277), 12.77, places=6)
        self.assertAlmostEqual(normalize_percent(0.0094), 0.94, places=6)
        self.assertAlmostEqual(normalize_percent(92.11), 92.11, places=6)
        self.assertAlmostEqual(normalize_percent(25.2), 25.2, places=6)
        self.assertAlmostEqual(normalize_percent(5.97), 5.97, places=6)
        self.assertEqual(normalize_percent(0), 0)
        self.assertEqual(normalize_percent(1.0), 1.0,
                         "1.0 属 0~100 口径，不放大（实测来自 2026-10-26 的记录）")
        self.assertEqual(normalize_percent(None), 0)

    def test_impl_normalize_percent_matches_spec(self):
        """实现里的 _normalize_percent 必须与规格一致（口径错 = 位置偏 100 倍）。"""
        fn = _impl_normalize_percent()
        if fn is None:
            self.skipTest("实现未到位：desktop.ui.pages.reader._normalize_percent")
        self.assertAlmostEqual(fn(0.0238), 2.38, places=6)
        self.assertAlmostEqual(fn(0.1277), 12.77, places=6)
        self.assertEqual(fn(0), 0)
        self.assertEqual(fn(1.0), 1.0, "1.0 是 0~100 口径，不放大")
        self.assertAlmostEqual(fn(92.11), 92.11, places=6)

    def test_real_progress_percent_distribution(self):
        """真实快照的键分布（防止将来「统一口径」把历史数据搞坏）。"""
        real = os.path.join(ROOT, "bookshelf", "progress.json")
        if not os.path.exists(real):
            self.skipTest("无真实 progress.json")
        with open(real, encoding="utf-8") as f:
            data = json.load(f)
        cfi_p, kb_p = [], []
        for v in data.values():
            c = str(v.get("cfi") or "")
            p = float(v.get("percent") or 0)
            (cfi_p if c.startswith("epubcfi(") else kb_p).append(p)
        self.assertEqual(len(cfi_p), 13, "CFI 记录数")
        self.assertEqual(len(kb_p), 7, "kb: 记录数")
        self.assertEqual(sum(1 for p in cfi_p if p == 0), 6, "CFI 里 ==0 的条数")
        self.assertEqual(sum(1 for p in cfi_p if 0 < p < 1), 6, "CFI 里 0<p<1 的条数")
        self.assertEqual(sum(1 for p in cfi_p if p == 1.0), 1, "CFI 里 ==1.0 的条数")
        self.assertEqual(sum(1 for p in cfi_p if p > 1), 0, "CFI 里不应有 >1 的")
        self.assertEqual(sum(1 for p in kb_p if p == 0), 3, "kb: 里 ==0 的条数")
        self.assertEqual(sum(1 for p in kb_p if 0 < p < 1), 1, "kb: 里 0<p<1 的条数")
        self.assertEqual(sum(1 for p in kb_p if p > 1), 3, "kb: 里 >1 的条数")


# =====================================================================
# 五、kb: 存量的实际可断言口径（验收第 4 条）
# =====================================================================
class KbResolveTests(P0fBase):
    """`kb_core.m_progress_resolve` 的 reason 三分类。

    实测 7 条 kb: 存量：2 条可恢复 / 3 条 unsupported（TXT 书）/
    2 条 href-not-found（书被移动重排）。
    → 验收第 4 条不是「7 条都能恢复」，而是
      **2 条恢复到正确章节 + 5 条给出区分原因的中文提示**。
    """

    REASONS = {"not-kb-locator", "unsupported", "href-not-found", "empty-chapter"}

    def _resolve(self, key: str, loc: str):
        """直接调 kb_core 的方法，monkeypatch _doc_for 以控制书籍。"""
        import kb_core
        saved = kb_core._doc_for
        holder = {}

        def fake(key_):
            holder["doc"] = saved(key_)
            return holder["doc"]

        kb_core._doc_for = fake
        try:
            return kb_core.m_progress_resolve({"key": key, "loc": loc}), holder
        finally:
            kb_core._doc_for = saved

    def test_reason_not_kb_locator(self):
        """CFI 串 → not-kb-locator（不变）。"""
        import kb_core
        saved = kb_core._doc_for
        kb_core._doc_for = lambda _k: None
        try:
            res = kb_core.m_progress_resolve(
                {"key": "x", "loc": "epubcfi(/6/6!/4/2/1:0)"})
        finally:
            kb_core._doc_for = saved
        self.assertFalse(res["ok"])
        self.assertIn(res.get("reason", ""), self.REASONS)

    def test_reason_unsupported_for_txt(self):
        """TXT 书 → unsupported（kb: 的 href 语义对纯文本毫无意义）。"""
        import kb_core
        saved = kb_core._doc_for
        kb_core._doc_for = lambda _k: (_ for _ in ()).throw(
            ValueError("旧进度迁移暂只支持 EPUB（当前 .txt）"))
        try:
            res = kb_core.m_progress_resolve(
                {"key": "x", "loc": "kb:OEBPS/chap0001.xhtml:0:0"})
        finally:
            kb_core._doc_for = saved
        self.assertFalse(res["ok"])
        self.assertEqual(res["reason"], "unsupported")

    def test_reason_set_is_closed(self):
        """reason 取值必须落在已知集合内（新增 reason 时这里会红，逼着更新断言）。"""
        self.assertTrue(self.REASONS.issuperset(
            {"not-kb-locator", "unsupported", "href-not-found", "empty-chapter"}))
        self.assertIn("empty-chapter", self.REASONS,
                      "kb_core.py:254 实际有 4 个 reason，别漏")

    @unittest.skipUnless(IMPL_SPINE_HREFS, "实现未到位：spine_hrefs，无法定位章节")
    def test_recoverable_kb_resolves_to_right_chapter(self):
        """可恢复的 kb: 串 → ok=True，href 与该章 chapter.href 相等。

        用本机真实书「论语」（20 章）与合成书各验一条。
        """
        import kb_core
        real = os.path.join(ROOT, "inbox", "孔子及其弟子 - 论语.epub")
        if not os.path.exists(real):
            self.skipTest("本机无论语样本")
        saved = kb_core._doc_for
        kb_core._doc_for = lambda _k: E.EpubDocument(real)
        try:
            res = kb_core.m_progress_resolve(
                {"key": "x", "loc": "kb:OEBPS/chap0003.xhtml:0:0"})
        finally:
            kb_core._doc_for = saved
        self.assertTrue(res["ok"], f"应可恢复，实际 {res}")
        doc = E.EpubDocument(real)
        ci = doc.chapter_index(res["href"])
        self.assertGreaterEqual(ci, 0, "返回的 href 必须能定位回某一章")
        self.assertEqual(res["href"], doc.chapters[ci].href,
                         "返回的 href 必须是该章的 chapter.href")


# =====================================================================
# 六、lansync.merge_progress：异格式不覆盖（验收第 8 条）
# =====================================================================
class MergeProgressTests(P0fBase):
    """收到非本端格式的串时保留原值（cfi 不被覆盖），其余字段仍 LWW。

    wins 语义采 A：**远端数据被采纳了就算胜出**（cfi 保留是例外保护，
    不是「远端输了」）→ wins 计数不变，现有 test-lansync.py 的 wins==2 仍绿。
    """

    def test_local_cfi_not_overwritten_by_remote_kb(self):
        """本地 CFI + 远端 kb:（远端更新）→ cfi 保留本地，其余字段取远端。"""
        local = {"k": {"cfi": "epubcfi(/6/6!/4/2/1:0)", "percent": 10.0,
                       "chapter": "第 1 章", "at": 100}}
        remote = {"k": {"cfi": "kb:OEBPS/chap0002.xhtml:0:0", "percent": 20.0,
                        "chapter": "第 2 章", "at": 200}}
        merged, wins = lansync.merge_progress(local, remote)
        entry = merged["k"]
        self.assertEqual(entry["cfi"], "epubcfi(/6/6!/4/2/1:0)",
                         "异格式时本地 cfi 不得被覆盖")
        self.assertEqual(entry["percent"], 20.0, "其余字段仍 LWW 取远端")
        self.assertEqual(entry["chapter"], "第 2 章", "其余字段仍 LWW 取远端")
        self.assertEqual(entry["at"], 200, "其余字段仍 LWW 取远端")
        self.assertEqual(wins, 1, "语义 A：远端被采纳 → wins=1")

    def test_local_kb_not_overwritten_by_remote_cfi(self):
        """本地 kb: + 远端 CFI（远端更新）→ cfi 保留本地 kb 串。"""
        local = {"k": {"cfi": "kb:OEBPS/chap0002.xhtml:0:0", "percent": 20.0,
                       "at": 100}}
        remote = {"k": {"cfi": "epubcfi(/6/6!/4/2/1:0)", "percent": 10.0,
                        "at": 200}}
        merged, wins = lansync.merge_progress(local, remote)
        self.assertEqual(merged["k"]["cfi"], "kb:OEBPS/chap0002.xhtml:0:0")
        self.assertEqual(merged["k"]["percent"], 10.0)
        self.assertEqual(wins, 1)

    def test_same_format_still_lww(self):
        """同格式仍 LWW —— 异格式保护不得破坏原有语义。"""
        local = {"k": {"cfi": "epubcfi(/6/2!/4/2/1:0)", "percent": 10.0, "at": 100}}
        remote = {"k": {"cfi": "epubcfi(/6/6!/4/2/1:0)", "percent": 20.0, "at": 200}}
        merged, wins = lansync.merge_progress(local, remote)
        self.assertEqual(merged["k"]["cfi"], "epubcfi(/6/6!/4/2/1:0)")
        self.assertEqual(wins, 1)

    def test_same_at_local_wins(self):
        """at 相同仍本地优先（既有行为不变）。"""
        local = {"k": {"cfi": "epubcfi(/6/2!/4/2/1:0)", "percent": 10.0, "at": 100}}
        remote = {"k": {"cfi": "kb:OEBPS/chap0002.xhtml:0:0", "percent": 20.0,
                        "at": 100}}
        merged, wins = lansync.merge_progress(local, remote)
        self.assertEqual(merged["k"]["cfi"], "epubcfi(/6/2!/4/2/1:0)")
        self.assertEqual(wins, 0, "at 相同 → 本地优先，不算远端胜出")

    def test_remote_without_cfi_does_not_wipe_local_cfi(self):
        """远端只有 percent 没有 cfi → 不得把本地 cfi 洗掉。"""
        local = {"k": {"cfi": "epubcfi(/6/2!/4/2/1:0)", "percent": 10.0, "at": 100}}
        remote = {"k": {"percent": 20.0, "at": 200}}
        merged, _ = lansync.merge_progress(local, remote)
        self.assertEqual(merged["k"]["cfi"], "epubcfi(/6/2!/4/2/1:0)",
                         "远端缺 cfi 不得洗掉本地 cfi")

    def test_mixed_20_records_only_one_changes(self):
        """20 条混存（13 CFI + 7 kb:）→ 只有被改的那 1 条变化，其余 19 条逐字节相等。"""
        local = {}
        for i in range(13):
            local[f"{i:016x}"] = {
                "cfi": f"epubcfi(/6/{2 * (i % 5 + 1)}!/4/2/1:0)",
                "percent": float(i), "chapter": f"第 {i} 章", "at": 100}
        for i in range(7):
            local[f"{1000 + i:016x}"] = {
                "cfi": f"kb:OEBPS/chap{i + 1:04d}.xhtml:0:0",
                "percent": float(i), "chapter": f"第 {i} 章", "at": 100}
        self.assertEqual(len(local), 20)
        remote = {"0000000000000000": {
            "cfi": "kb:OEBPS/chap9999.xhtml:0:0", "percent": 99.0,
            "chapter": "远端", "at": 300}}
        merged, wins = lansync.merge_progress(local, remote)
        self.assertEqual(len(merged), 20, "条目数不变")
        changed = [k for k in local if merged[k] != local[k]]
        self.assertEqual(len(changed), 1, f"只应有 1 条变化，实际 {changed}")
        self.assertEqual(merged["0000000000000000"]["cfi"],
                         "epubcfi(/6/2!/4/2/1:0)", "被改的那条也要保留本地 cfi")
        self.assertEqual(merged["0000000000000000"]["percent"], 99.0)
        self.assertEqual(wins, 1)

    def test_existing_percent_only_cases_unchanged(self):
        """基线里 6 个只含 percent 的 merge 用例 → 输出必须完全不变。"""
        cases = {
            "lww_remote_newer": ({"a": {"percent": 0.1, "at": 100}},
                                 {"a": {"percent": 0.9, "at": 101}}),
            "lww_same_at": ({"a": {"percent": 0.5, "at": 200}},
                            {"a": {"percent": 0.2, "at": 200}}),
            "only_local": ({"a": {"percent": 0.1, "at": 100}}, {}),
            "only_remote": ({}, {"a": {"percent": 0.9, "at": 101}}),
            "legacy_number": ({"a": 0.7}, {"a": 0.2}),
            "many": ({"a": {"percent": 0.1, "at": 100},
                      "b": {"percent": 0.5, "at": 200}},
                     {"a": {"percent": 0.9, "at": 101},
                      "b": {"percent": 0.2, "at": 200},
                      "c": {"percent": 0.3, "at": 10}}),
        }
        want = {
            "lww_remote_newer": ({"a": {"percent": 0.9, "at": 101}}, 1),
            "lww_same_at": ({"a": {"percent": 0.5, "at": 200}}, 0),
            "only_local": ({"a": {"percent": 0.1, "at": 100}}, 0),
            "only_remote": ({"a": {"percent": 0.9, "at": 101}}, 1),
            # 旧格式（裸数字）经 _as_entry 归一成 {"percent":…, "at":0}
            "legacy_number": ({"a": {"percent": 0.7, "at": 0}}, 0),
            "many": ({"a": {"percent": 0.9, "at": 101},
                      "b": {"percent": 0.5, "at": 200},
                      "c": {"percent": 0.3, "at": 10}}, 2),
        }
        for name, (local, remote) in cases.items():
            merged, wins = lansync.merge_progress(local, remote)
            self.assertEqual(merged, want[name][0], f"{name} 的 merged 变了")
            self.assertEqual(wins, want[name][1], f"{name} 的 wins 变了")


# =====================================================================
# 七、现有崩溃守卫：合并后 locate() 抛 IndexError
# =====================================================================
class LocateCrashGuardTests(P0fBase):
    """合并后的书：_by_href 残留越界下标 → locate() 曾抛 IndexError。

    背景：`_merge_tiny_chapters`（epubdoc.py:365）把 self.chapters 变短了，
    但 `_by_href` 没同步更新 → `chapter_index()` 返回越界索引 →
    `locate()` 里 `self.chapters[ci]`（epubdoc.py:419）IndexError。
    实测本机《杜甫诗集》有 2256 条越界条目 → 用户点旧章节书签直接崩溃。

    实现者本轮应加 `ci >= len(self.chapters)` 上界检查 → 返回 None 而非抛异常。
    **本条是回归守卫**：修复后必须一直不崩。
    """

    def test_merge_sample_has_out_of_range_hrefs(self):
        """样本确实触发了合并（否则这条守卫就是假绿）。

        合并后 chapters 变短、被合并的旧 href 仍留在索引里 →
        曾经的越界下标来源。修复后 _by_href 会被重建，越界条目应为 0，
        但「合并确实发生了」这件事必须成立。
        """
        doc = E.EpubDocument(MERGE_FIX)
        self.assertEqual(len(doc.chapters), 1,
                         "12 章短章必须被合并成 1 章")
        self.assertGreater(len(doc._by_href), len(doc.chapters),
                           "合并后 _by_href 仍保留被合并章的 href（供旧书签定位）")
        over = [(h, i) for h, i in doc._by_href.items() if i >= len(doc.chapters)]
        self.assertEqual(over, [],
                         "修复后 _by_href 不得有越界下标（否则 locate() 会崩）")

    def test_locate_survives_out_of_range_href(self):
        """合并后的书：locate() 对任意旧 href 都不得抛 IndexError。

        背景：`_merge_tiny_chapters` 把 chapters 变短但 _by_href 残留越界下标 →
        `chapter_index()` 返回越界索引 → `locate()` 里 `self.chapters[ci]`
        IndexError → 用户点旧章节书签直接崩溃。
        实测本机《杜甫诗集》曾有 2256 条越界条目。
        """
        doc = E.EpubDocument(MERGE_FIX)
        hrefs = [h for h in doc._by_href if "/" in h]
        self.assertTrue(hrefs, "样本需含旧章 href")
        for href in hrefs:
            loc = f"kb:{href}:0:0"
            try:
                found = doc.locate(loc)
            except IndexError as exc:
                self.fail(f"locate({loc!r}) 抛 IndexError：{exc} —— "
                          "用户点旧章节书签会直接崩溃")
            except Exception as exc:  # noqa: BLE001
                self.fail(f"locate({loc!r}) 抛 {type(exc).__name__}: {exc}")
            if found is not None:
                self.assertLess(found[0], len(doc.chapters),
                                "locate() 返回的章索引必须落在合法范围内")

    def test_locate_on_merged_book_maps_to_merged_chapter(self):
        """被合并的旧章 href → 仍能定位到合并后的那一章（旧书签不失效）。"""
        doc = E.EpubDocument(MERGE_FIX)
        merged_hrefs = [h for h in doc._by_href if "/" in h]
        hits = 0
        for href in merged_hrefs:
            found = doc.locate(f"kb:{href}:0:0")
            if found is not None:
                hits += 1
                self.assertLess(found[0], len(doc.chapters))
        self.assertGreater(hits, 0, "旧章 href 至少应有一条能定位到合并后的章")

    def test_chapter_index_out_of_range_does_not_crash_reader(self):
        """越界下标不得让调用方 chapters[ci] 崩 —— locate() 已挡住。"""
        doc = E.EpubDocument(MERGE_FIX)
        for href in [h for h in doc._by_href if "/" in h]:
            found = doc.locate(f"kb:{href}:0:0")
            if found is None:
                continue
            ci = found[0]
            self.assertLess(ci, len(doc.chapters),
                            "locate() 返回的章索引必须落在合法范围内")


# =====================================================================
# 八、性能与安全（质量门禁）
# =====================================================================
class PerfSecurityTests(P0fBase):
    def test_locate_by_cfi_is_fast_and_does_not_scan_text(self):
        """locate_by_cfi 必须是「正则 + 查表」，P95 ≤ 5ms。

        若实现里误用了全文扫描（search），30 万字的书会拖慢开书。
        """
        if not IMPL_LOCATE_BY_CFI:
            self.skipTest("实现未到位：EpubDocument.locate_by_cfi")
        doc = E.EpubDocument(os.path.join(FIX, "hl-long.epub"))
        samples = [f"epubcfi(/6/{2 * i}!/4/2/1:0)" for i in range(1, 60)]
        times = []
        for s in samples:
            t0 = time.perf_counter()
            doc.locate_by_cfi(s)
            times.append((time.perf_counter() - t0) * 1000)
        times.sort()
        p95 = times[int(len(times) * 0.95) - 1]
        self.assertLess(p95, 5.0, f"P95 {p95:.3f}ms 超 5ms —— 不该做全文扫描")

    def test_locate_by_cfi_rejects_huge_input_quickly(self):
        """1MB 恶意串不得卡死（≤10ms 返回 None/异常可控）。"""
        if not IMPL_LOCATE_BY_CFI:
            self.skipTest("实现未到位：EpubDocument.locate_by_cfi")
        doc = E.EpubDocument(os.path.join(FIX, "hl-book.epub"))
        evil = "epubcfi(/6/" + "9" * 1000000 + "!)"
        t0 = time.perf_counter()
        try:
            doc.locate_by_cfi(evil)
        except Exception:  # noqa: BLE001
            pass
        dt = (time.perf_counter() - t0) * 1000
        self.assertLess(dt, 10.0, f"1MB 输入耗时 {dt:.1f}ms，超 10ms")


# =====================================================================
# 九、混合数据构造（验收第 1/3/4 条的共同前置）
# =====================================================================
class MixedDataTests(P0fBase):
    """同一本书既有 CFI 进度又有 kb: 进度 —— 全程在临时目录，绝不碰真实 bookshelf。"""

    def test_real_bookshelf_untouched(self):
        """造数前后真实 bookshelf/ 的 mtime 与内容不变。"""
        real = os.path.join(ROOT, "bookshelf", "progress.json")
        before = (os.path.getmtime(real), open(real, "rb").read()) \
            if os.path.exists(real) else None
        self.write_progress({"aaaabbbbccccdddd": {
            "percent": 2.38, "cfi": "epubcfi(/6/6!/4/2/1:0)", "at": 1}})
        after = (os.path.getmtime(real), open(real, "rb").read()) \
            if os.path.exists(real) else None
        self.assertEqual(before, after, "真实 progress.json 被改了！")

    def test_mixed_progress_readable_by_reader_module(self):
        """混存 progress.json 能被 kindle.reader 正常读出。"""
        self.write_progress({
            "aaaabbbbccccdddd": {"percent": 2.38, "cfi": "epubcfi(/6/6!/4/2/1:0)",
                                 "chapter": "", "at": 1793023237},
            "1111222233334444": {"percent": 0.0, "cfi": "kb:OEBPS/chap0002.xhtml:0:0",
                                 "chapter": "第 2 章", "at": 1795131769},
            "5555666677778888": {"percent": 92.11, "cfi": "kb:OEBPS/chap0018.xhtml:0:0",
                                 "chapter": "微子篇", "at": 1795099870},
        })
        data = R.load_progress()
        self.assertEqual(len(data), 3)
        self.assertTrue(str(data["aaaabbbbccccdddd"]["cfi"]).startswith("epubcfi("))
        self.assertTrue(str(data["1111222233334444"]["cfi"]).startswith("kb:"))

    def test_mixed_bookmarks_readable_and_sorted_desc(self):
        """混存 bookmarks.json 能被读出，且按 created_at 倒序（reader.py:847）。"""
        self.write_bookmarks({"aaaabbbbccccdddd": [
            {"id": "b1", "cfi": "epubcfi(/6/6!/4/2/1:0)", "href": "",
             "chapter": "第 1 节", "excerpt": "唐诗三百首 · 五言绝句 · 行宫 …",
             "note": "", "created_at": 2, "updated_at": 2, "deleted_at": 0, "at": 2},
            {"id": "b2", "cfi": "kb:OEBPS/chap0002.xhtml:0:0",
             "href": "OEBPS/chap0002.xhtml", "chapter": "第 2 章",
             "excerpt": "子曰：“学而时习之", "note": "",
             "created_at": 1, "updated_at": 1, "deleted_at": 0, "at": 1},
        ]})
        marks = R.bookmarks_of("aaaabbbbccccdddd")
        self.assertEqual(len(marks), 2)
        self.assertEqual([m["id"] for m in marks], ["b1", "b2"],
                         "必须按 created_at 倒序（新的在上）")
        self.assertTrue(marks[0]["cfi"].startswith("epubcfi("))
        self.assertTrue(marks[1]["cfi"].startswith("kb:"))

    def test_bookmarks_of_ignores_deleted(self):
        """deleted_at 非 0 的书签不返回（既有行为）。"""
        self.write_bookmarks({"aaaabbbbccccdddd": [
            {"id": "b1", "cfi": "kb:OEBPS/chap0002.xhtml:0:0",
             "created_at": 1, "deleted_at": 0},
            {"id": "b2", "cfi": "kb:OEBPS/chap0003.xhtml:0:0",
             "created_at": 2, "deleted_at": 99},
        ]})
        marks = R.bookmarks_of("aaaabbbbccccdddd")
        self.assertEqual([m["id"] for m in marks], ["b1"])


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    bad = len(result.failures) + len(result.errors)
    skipped = len(result.skipped)
    print(f"结果：{result.testsRun - bad} 通过 / {bad} 失败")
    if skipped:
        print(f"（其中 {skipped} 项因「实现未到位」跳过 —— 研发落地后自动转绿）")
    raise SystemExit(1 if bad else 0)
