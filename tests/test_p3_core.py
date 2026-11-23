# -*- coding: utf-8 -*-
"""P3 核心逻辑单测：pytest / unittest 双兼容（无需 pytest 已安装）。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (ROOT, os.path.join(ROOT, "_test")):
    if path not in sys.path:
        sys.path.insert(0, path)

import visual_regression as vr                     # noqa: E402
from desktop import plugins                        # noqa: E402


def split_image(path: str, dark_left: bool = True) -> None:
    """造一张左右明暗对调的图，用来模拟「布局结构变了」。"""
    im = Image.new("RGB", (320, 200), "white")
    draw = ImageDraw.Draw(im)
    box = [0, 0, 159, 199] if dark_left else [160, 0, 319, 199]
    draw.rectangle(box, fill="black")
    im.save(path)


class VisualRegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.shots = os.path.join(self.tmp.name, "shots")
        os.makedirs(self.shots)
        self.base = os.path.join(self.tmp.name, "baseline.json")
        self.report = os.path.join(self.tmp.name, "report.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_fingerprint_is_deterministic(self):
        path = os.path.join(self.shots, "a.png")
        split_image(path)
        fp = vr.fingerprint(path)
        self.assertEqual(fp, vr.fingerprint(path))
        self.assertEqual(len(fp["hash"]), 64)

    def test_layout_change_lowers_similarity(self):
        a = os.path.join(self.shots, "a.png")
        b = os.path.join(self.shots, "b.png")
        split_image(a, True)
        split_image(b, False)
        self.assertLess(vr.similarity(vr.fingerprint(a), vr.fingerprint(b)), 0.9)

    def test_record_then_compare(self):
        split_image(os.path.join(self.shots, "a.png"))
        vr.record(self.shots, self.base)
        failed, _ = vr.compare(0.9, self.shots, self.base, self.report)
        self.assertEqual(failed, 0)
        with open(self.report, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["passed"], 1)

    def test_changed_screenshot_is_caught(self):
        path = os.path.join(self.shots, "a.png")
        split_image(path, True)
        vr.record(self.shots, self.base)
        split_image(path, False)
        failed, report = vr.compare(0.9, self.shots, self.base, self.report)
        self.assertEqual(failed, 1)
        self.assertLess(report["items"][0]["similarity"], 0.9)

    def test_missing_screenshot_is_caught(self):
        path = os.path.join(self.shots, "a.png")
        split_image(path)
        vr.record(self.shots, self.base)
        os.remove(path)
        failed, report = vr.compare(0.9, self.shots, self.base, self.report)
        self.assertEqual(failed, 1)
        self.assertIn("缺失", report["items"][0]["reason"])

    def test_empty_shots_is_not_green(self):
        vr.record(self.shots, self.base)
        failed, _ = vr.compare(0.9, self.shots, self.base, self.report)
        self.assertEqual(failed, 1)


class PluginManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        plugins.set_plugin_dir(self.tmp.name)

    def tearDown(self):
        plugins.set_plugin_dir(None)
        self.tmp.cleanup()

    def _write(self, pid: str, manifest: dict) -> None:
        folder = os.path.join(self.tmp.name, pid)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f)

    def test_bad_id_reported(self):
        self._write("bad id", {"id": "bad id", "kind": "theme", "payload": {}})
        found = {p.id: p for p in plugins.discover()}
        self.assertIn("id 不合法", found["bad id"].error)

    def test_state_defaults_on(self):
        self._write("one", {"id": "one", "kind": "theme", "payload": {}})
        self.assertTrue(plugins.discover()[0].enabled)
        plugins.set_enabled("one", False)
        self.assertFalse(plugins.discover()[0].enabled)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    bad = len(result.failures) + len(result.errors)
    print(f"结果：{result.testsRun - bad} 通过 / {bad} 失败")
    raise SystemExit(1 if bad else 0)
