# -*- coding: utf-8 -*-
"""F-08 历史位置回跳 + pin / F-12 阅读统计采集：Python 层断言。

覆盖：
  * progress.json 扩展 history/pin 后仍兼容旧 save_progress 与 Tk 侧
  * 历史去重（按 cfi）、时间倒序、最多 20 条、跨书 pin 列表
  * add_reading_time 与 Tk 同口径（≥30s 才计一次有效会话）
  * F-12 心跳 + 结算分两段上报时会话数不重复、总时长误差为 0
  * 每日趋势 _daily 累计、stats_overview 汇总与补齐 14 天
  * kb_core 方法注册与 Rust 白名单一致

跑法：
    .venv/Scripts/python.exe _test/test-history-stats.py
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

_TD = tempfile.mkdtemp(prefix="kb-hist-stats-")
os.environ["KB_PROGRESS_FILE"] = os.path.join(_TD, "progress.json")
os.environ["KB_STATS_FILE"] = os.path.join(_TD, "reading-stats.json")

import kb_core                                           # noqa: E402
from kindle import reader as R                            # noqa: E402

KEY_A = "a" * 16
KEY_B = "b" * 16
CFI = lambda n: f"epubcfi(/6/{n}!/4/2,{n})"


class HistoryAndStatsTest(unittest.TestCase):
    def setUp(self):
        for p in (R.PROGRESS_PATH, R.STATS_PATH):
            if os.path.exists(p):
                os.remove(p)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(_TD, ignore_errors=True)

    def _call(self, method, **params):
        return kb_core.METHODS[method](params)

    # ---------------- F-08 ----------------
    def test_history_dedupe_limit_and_order(self):
        for i in range(1, 26):
            res = self._call("progress.historyAdd", key=KEY_A, cfi=CFI(i),
                             percent=i * 2, chapter=f"第 {i} 节")
            self.assertTrue(res["ok"])
        hist = self._call("progress.historyGet", key=KEY_A)["history"]
        self.assertEqual(len(hist), R.HISTORY_LIMIT)
        self.assertEqual(hist[0]["cfi"], CFI(25))
        self.assertEqual(hist[-1]["cfi"], CFI(6))

        # 重复 cfi 不新增，只移到最前
        self._call("progress.historyAdd", key=KEY_A, cfi=CFI(10),
                   percent=20, chapter="第 10 节")
        hist = self._call("progress.historyGet", key=KEY_A)["history"]
        self.assertEqual(len(hist), R.HISTORY_LIMIT)
        self.assertEqual(hist[0]["cfi"], CFI(10))
        self.assertEqual(len([h for h in hist if h["cfi"] == CFI(10)]), 1)

    def test_save_progress_keeps_history_and_pin(self):
        self._call("progress.historyAdd", key=KEY_A, cfi=CFI(2), percent=2, chapter="一")
        self._call("progress.pinSet", key=KEY_A, cfi=CFI(4), percent=4, chapter="二")
        # Tk / Tauri 常规进度保存走四字段旧签名
        self._call("progress.set", key=KEY_A, cfi=CFI(8), percent=8, chapter="四")
        st = self._call("progress.historyGet", key=KEY_A)
        self.assertEqual(st["history"][0]["cfi"], CFI(2))
        self.assertEqual(st["pin"]["cfi"], CFI(4))
        # progress.get 会走 book_meta 校验书架存在，这里直接读文件验证四字段旧值
        self.assertEqual(R.load_progress()[KEY_A]["cfi"], CFI(8))

    def test_pin_cross_book_and_clear(self):
        self._call("progress.pinSet", key=KEY_A, cfi=CFI(2), percent=12, chapter="甲")
        self._call("progress.pinSet", key=KEY_B, cfi=CFI(6), percent=34, chapter="乙")
        pins = self._call("progress.pins")
        self.assertEqual({p["key"] for p in pins}, {KEY_A, KEY_B})
        # 秒级时间戳相同时按插入序，故显式错开 at 再验倒序
        data = R.load_progress()
        data[KEY_B]["pin"]["at"] = data[KEY_A]["pin"]["at"] + 1
        with open(R.PROGRESS_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.assertEqual(self._call("progress.pins")[0]["key"], KEY_B)
        self._call("progress.pinClear", key=KEY_A)
        pins = self._call("progress.pins")
        self.assertEqual([p["key"] for p in pins], [KEY_B])

    def test_invalid_args_rejected(self):
        self.assertFalse(self._call("progress.historyAdd", key="bad", cfi=CFI(2))["ok"])
        self.assertFalse(self._call("progress.pinSet", key=KEY_A, cfi="")["ok"])

    # ---------------- F-12 ----------------
    def test_tk_legacy_session_threshold(self):
        # Tk 原调用：add_reading_time(key, seconds, pages) 三参数不变
        self._call("stats.add", key=KEY_A, seconds=10, pages=1)
        self.assertEqual(self._call("stats.get", key=KEY_A)["sessions"], 0)
        self._call("stats.add", key=KEY_A, seconds=35, pages=2)
        st = self._call("stats.get", key=KEY_A)
        self.assertEqual(st["seconds"], 45.0)
        self.assertEqual(st["pages"], 3)
        self.assertEqual(st["sessions"], 1)

    def test_heartbeat_plus_settle_counts_one_session(self):
        # 模拟 5 分钟连续阅读：每 30s 心跳一次（不计会话），切书结算 1 次
        for _ in range(9):
            self._call("stats.add", key=KEY_A, seconds=30, pages=1,
                       countSession=False)
        self._call("stats.add", key=KEY_A, seconds=30, pages=1,
                   countSession=True, sessionSeconds=300)
        st = self._call("stats.get", key=KEY_A)
        self.assertAlmostEqual(st["seconds"], 300.0)
        self.assertEqual(st["pages"], 10)
        self.assertEqual(st["sessions"], 1, "整段连续阅读只能计一次有效会话")

        # 不足 30s 的会话不计入
        self._call("stats.add", key=KEY_B, seconds=12, pages=0,
                   countSession=True, sessionSeconds=12)
        self.assertEqual(self._call("stats.get", key=KEY_B)["sessions"], 0)

    def test_daily_trend_and_overview(self):
        self._call("stats.add", key=KEY_A, seconds=90, pages=3)
        self._call("stats.add", key=KEY_B, seconds=45, pages=1)
        ov = self._call("stats.overview", days=14)
        self.assertEqual(len(ov["daily"]), 14)
        self.assertEqual(ov["total"]["seconds"], 135.0)
        self.assertEqual(ov["total"]["pages"], 4)
        self.assertEqual(ov["total"]["sessions"], 2)
        self.assertEqual({b["key"] for b in ov["books"]}, {KEY_A, KEY_B})
        today = ov["daily"][-1]["day"]
        self.assertEqual(ov["daily"][-1]["seconds"], 135.0)
        self.assertEqual(ov["daily"][-1]["day"], today)
        # _daily 保留键不能混进按本统计
        self.assertNotIn(R._DAILY_KEY, [b["key"] for b in ov["books"]])

    def test_rust_whitelist_in_sync(self):
        with open(os.path.join(ROOT, "app", "src-tauri", "src", "lib.rs"),
                  encoding="utf-8") as f:
            lib = f.read()
        for name in ("progress.historyGet", "progress.historyAdd", "progress.pinSet",
                     "progress.pinClear", "progress.pins", "stats.add", "stats.get",
                     "stats.overview"):
            self.assertIn(name, kb_core.METHODS, f"sidecar 未注册 {name}")
            self.assertIn(f'("{name}"', lib, f"Rust 白名单缺 {name}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
