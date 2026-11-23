# -*- coding: utf-8 -*-
"""P3-15 局域网进度同步单测：合并算法、HTTP 协议、PIN、生命周期。"""
from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import lansync                 # noqa: E402


class LanSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "progress.json")
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"a": {"percent": 0.1, "at": 100},
                       "b": {"percent": 0.5, "at": 200}}, f)
        self.server = None

    def tearDown(self):
        if self.server is not None:
            self.server.stop()
        self.tmp.cleanup()

    def _start(self, pin: str = "") -> str:
        self.server = lansync.SyncServer(path=self.path, pin=pin, device="测试设备")
        info = self.server.start()
        self.assertTrue(info["running"])
        return f"http://127.0.0.1:{info['port']}"

    def test_merge_is_last_write_wins(self):
        local = {"a": {"percent": 0.1, "at": 100}, "b": {"percent": 0.5, "at": 200}}
        remote = {"a": {"percent": 0.9, "at": 101},
                  "b": {"percent": 0.2, "at": 200},   # 同秒 → 本地优先
                  "c": {"percent": 0.3, "at": 10}}
        merged, wins = lansync.merge_progress(local, remote)
        self.assertEqual(merged["a"]["percent"], 0.9)
        self.assertEqual(merged["b"]["percent"], 0.5)
        self.assertEqual(merged["c"]["percent"], 0.3)
        self.assertEqual(wins, 2)
        self.assertEqual(local["a"]["percent"], 0.1)   # 入参未被修改

    def test_merge_accepts_legacy_number(self):
        merged, wins = lansync.merge_progress({"a": 0.7}, {"a": 0.2})
        self.assertEqual(merged["a"]["percent"], 0.7)
        self.assertEqual(wins, 0)

    def test_health_and_pull(self):
        url = self._start()
        health = lansync.probe(url)
        self.assertTrue(health["ok"])
        self.assertEqual(health["device"], "测试设备")
        self.assertIn("a", lansync.pull(url))

    def test_push_merges_into_disk(self):
        url = self._start()
        answer = lansync.push(url, {"a": {"percent": 0.9, "at": 999}})
        self.assertTrue(answer["ok"])
        with open(self.path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["a"]["percent"], 0.9)
        self.assertEqual(data["b"]["percent"], 0.5)

    def test_pin_is_enforced(self):
        url = self._start(pin="1234")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            lansync.pull(url)
        self.assertEqual(caught.exception.code, 401)
        self.assertIn("b", lansync.pull(url, pin="1234"))

    def test_sync_once_pulls_remote_update(self):
        url = self._start()
        lansync.push(url, {"b": {"percent": 0.8, "at": 300}})
        result = lansync.sync_once(url, self.path)
        self.assertTrue(result["ok"])
        with open(self.path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["b"]["percent"], 0.8)

    def test_stop_releases_port(self):
        url = self._start()
        port = int(url.rsplit(":", 1)[1])
        self.server.stop()
        self.server = None
        with socket.socket() as probe_sock:
            probe_sock.bind(("127.0.0.1", port))


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    bad = len(result.failures) + len(result.errors)
    print(f"结果：{result.testsRun - bad} 通过 / {bad} 失败")
    raise SystemExit(1 if bad else 0)
