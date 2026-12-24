# -*- coding: utf-8 -*-
"""F-11 Book Map 每页停留时长：Python 层断言。

覆盖：
  * stats.pageDwell 按书/按页累加、保留一位小数
  * 保留键 `_pages` 不污染 stats.get / stats.overview（不被当成一本书）
  * 参数校验与防膨胀上限
  * 与 F-12 stats.add 同文件共存互不影响
  * kb_core 方法注册与 Rust 白名单一致

跑法：
    .venv/Scripts/python.exe _test/test-bookmap.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_TD = tempfile.mkdtemp(prefix="kb-bookmap-")
os.environ["KB_PROGRESS_FILE"] = os.path.join(_TD, "progress.json")
os.environ["KB_STATS_FILE"] = os.path.join(_TD, "reading-stats.json")

import kb_core                                           # noqa: E402
from kindle import reader as R                            # noqa: E402

KEY_A = "a" * 16
KEY_B = "b" * 16


class BookMapStatsTest(unittest.TestCase):
    def setUp(self):
        for p in (R.PROGRESS_PATH, R.STATS_PATH):
            if os.path.exists(p):
                os.remove(p)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(_TD, ignore_errors=True)

    def _call(self, method, **params):
        return kb_core.METHODS[method](params)

    def test_dwell_accumulate_per_book_and_page(self):
        self._call("stats.pageDwell", key=KEY_A, page=3, seconds=4.2)
        self._call("stats.pageDwell", key=KEY_A, page=3, seconds=5.3)
        self._call("stats.pageDwell", key=KEY_A, page=9, seconds=12.0)
        self._call("stats.pageDwell", key=KEY_B, page=3, seconds=7.0)
        self.assertEqual(self._call("stats.pageDwellGet", key=KEY_A),
                         {"3": 9.5, "9": 12.0})
        self.assertEqual(self._call("stats.pageDwellGet", key=KEY_B), {"3": 7.0})
        self.assertEqual(self._call("stats.pageDwellGet", key="c" * 16), {})

    def test_reserved_key_does_not_pollute_stats(self):
        self._call("stats.add", key=KEY_A, seconds=120, pages=4, countSession=False)
        self._call("stats.pageDwell", key=KEY_A, page=0, seconds=33)
        self._call("stats.pageDwell", key=KEY_B, page=1, seconds=18)
        self.assertEqual(self._call("stats.get", key=KEY_A)["seconds"], 120.0)
        self.assertEqual(self._call("stats.get", key=KEY_A)["pages"], 4)
        ov = self._call("stats.overview", days=7)
        self.assertEqual([b["key"] for b in ov["books"]], [KEY_A])
        self.assertEqual(ov["total"]["seconds"], 120.0)
        self.assertEqual(len(ov["daily"]), 7)
        with open(R.STATS_PATH, encoding="utf-8") as f:
            raw = json.load(f)
        self.assertIn("_pages", raw)
        self.assertIn("_daily", raw)

    def test_validation_and_caps(self):
        self.assertFalse(self._call("stats.pageDwell", key="", page=1, seconds=5)["ok"])
        self.assertFalse(self._call("stats.pageDwell", key=KEY_A, page=-1, seconds=5)["ok"])
        self.assertFalse(self._call("stats.pageDwell", key=KEY_A, page=20001, seconds=5)["ok"])
        self.assertTrue(self._call("stats.pageDwell", key=KEY_A, page=1, seconds=0.05)["skipped"])
        self.assertEqual(self._call("stats.pageDwellGet", key=KEY_A), {})
        # 单次上限 3600s、累计上限 86400s
        for _ in range(30):
            self._call("stats.pageDwell", key=KEY_A, page=0, seconds=9999)
        self.assertEqual(self._call("stats.pageDwellGet", key=KEY_A)["0"], 86400.0)

    def test_rust_whitelist(self):
        with open(os.path.join(ROOT, "app", "src-tauri", "src", "lib.rs"),
                  encoding="utf-8") as f:
            lib = f.read()
        for m in ("stats.pageDwell", "stats.pageDwellGet"):
            self.assertIn(f'("{m}"', lib)


if __name__ == "__main__":
    unittest.main(verbosity=2)
