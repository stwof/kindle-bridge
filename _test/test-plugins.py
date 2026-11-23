# -*- coding: utf-8 -*-
"""P3-13 插件系统单测。

用 unittest 写法：既可以直接 ``python _test/test-plugins.py`` 跑，
也能被 pytest 直接收集（不依赖 pytest 是否已安装）。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import plugins, theme                 # noqa: E402
from kindle import convert, dictdata, freebooks    # noqa: E402


def write_plugin(base: str, pid: str, manifest: dict) -> str:
    folder = os.path.join(base, pid)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False)
    return folder


def theme_manifest(pid: str = "midnight", key: str = "midnight") -> dict:
    return {"id": pid, "name": "午夜蓝", "version": "1.0", "kind": "theme",
            "payload": {"key": key, "name": "午夜蓝",
                        "palette": {"bg": "#0B1220", "fg": "#D6DEE9",
                                    "sel": "#1E40AF"}}}


class PluginTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name
        plugins.set_plugin_dir(self.base)
        self._themes = dict(theme.READER_THEMES)
        self._presets = dict(theme.THEME_PRESETS)
        self._sources = list(freebooks.SOURCES)
        self._custom = list(freebooks._CUSTOM_SOURCES)
        self._conv = dict(convert._PLUGIN_CONVERTERS)
        self._dict_cache = dict(dictdata._cache)
        # 词库预设为已就绪的空表：单测不读几 MB 的 CC-CEDICT
        dictdata._cache.update({"ready": True, "quick": {}, "cedict": {},
                                "stardict": {}, "keys": [], "note": ""})

    def tearDown(self):
        plugins.set_plugin_dir(None)
        self.tmp.cleanup()
        theme.READER_THEMES.clear()
        theme.READER_THEMES.update(self._themes)
        theme.THEME_PRESETS.clear()
        theme.THEME_PRESETS.update(self._presets)
        freebooks.SOURCES[:] = self._sources
        freebooks._CUSTOM_SOURCES[:] = self._custom
        convert._PLUGIN_CONVERTERS.clear()
        convert._PLUGIN_CONVERTERS.update(self._conv)
        dictdata._cache.clear()
        dictdata._cache.update(self._dict_cache)

    def test_discover_valid_bad_and_state(self):
        write_plugin(self.base, "midnight", theme_manifest())
        write_plugin(self.base, "bad", {"id": "bad", "kind": "unknown", "payload": {}})
        found = {p.id: p for p in plugins.discover()}
        self.assertEqual(set(found), {"midnight", "bad"})
        self.assertTrue(found["midnight"].enabled)
        self.assertIn("不支持", found["bad"].error)
        self.assertTrue(plugins.set_enabled("midnight", False))
        again = {p.id: p for p in plugins.discover()}
        self.assertFalse(again["midnight"].enabled)

    def test_bootstrap_isolated_and_idempotent(self):
        write_plugin(self.base, "midnight", theme_manifest())
        write_plugin(self.base, "broken",
                     {"id": "broken", "name": "坏插件", "kind": "theme", "payload": {}})
        off = theme_manifest("off", "off")
        write_plugin(self.base, "off", off)
        plugins.set_enabled("off", False)
        first = plugins.bootstrap()
        self.assertEqual(first["applied"], ["midnight"])
        self.assertEqual([x["id"] for x in first["failed"]], ["broken"])
        self.assertEqual(first["skipped"], 1)
        second = plugins.bootstrap()
        self.assertEqual(second["applied"], [])
        self.assertEqual([x["id"] for x in second["failed"]], [])

    def test_theme_plugin_fills_defaults(self):
        write_plugin(self.base, "midnight", theme_manifest())
        plugins.bootstrap()
        self.assertEqual(theme.resolve("midnight")["app"], "#0B1220")
        self.assertEqual(theme.resolve("midnight")["surface"],
                         theme.READER_THEMES["light"]["panel"])
        self.assertEqual(theme.THEME_PRESETS["midnight"][0], "午夜蓝")

    def test_booksource_plugin_and_custom_search(self):
        manifest = {"id": "myfeed", "name": "我的书源", "version": "1",
                    "kind": "booksource",
                    "payload": {"id": "myfeed", "name": "我的书源",
                                "search_url": "https://example.test/api?q={q}&page={page}",
                                "fields": {"items": "results", "title": "title",
                                           "author": "author", "download": "file",
                                           "ext": "epub"}}}
        write_plugin(self.base, "myfeed", manifest)
        plugins.bootstrap()
        self.assertIn("myfeed", [s["id"] for s in freebooks.SOURCES])
        spec = [s for s in freebooks._CUSTOM_SOURCES if s["id"] == "myfeed"][0]
        body = json.dumps({"results": [{"title": "插件里的书", "author": "甲",
                                        "file": "https://example.test/a.epub"}]}).encode()
        with mock.patch.object(freebooks.urllib.request, "urlopen") as op:
            op.return_value.__enter__.return_value.read.return_value = body
            got = freebooks._custom_search("测试", spec, 1)
        self.assertEqual(got["count"], 1)
        item = got["items"][0]
        self.assertEqual(item["source"], "myfeed")
        self.assertEqual(item["title"], "插件里的书")
        self.assertEqual(item["files"][0]["ext"], ".epub")

    def test_dictionary_plugin(self):
        manifest = {"id": "mydict", "name": "自定义词表", "version": "1",
                    "kind": "dictionary",
                    "payload": {"entries": {"插件词": "一条自定义释义"}}}
        write_plugin(self.base, "mydict", manifest)
        plugins.bootstrap()
        got = dictdata.lookup("插件词")
        self.assertTrue(got["found"])
        self.assertIn("自定义释义", got["definition"])

    def test_format_plugin(self):
        manifest = {"id": "myconv", "name": "自定义转换器", "version": "1",
                    "kind": "format",
                    "payload": {"target": "azw3", "command": "C:/tools/myconvert.exe"}}
        write_plugin(self.base, "myconv", manifest)
        plugins.bootstrap()
        self.assertEqual(convert.find_converter_for("AZW3"), "C:/tools/myconvert.exe")

    def test_builtin_summary_covers_all_kinds(self):
        self.assertEqual({p.kind for p in plugins.builtins()}, set(plugins.KINDS))


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    bad = len(result.failures) + len(result.errors)
    print(f"结果：{result.testsRun - bad} 通过 / {bad} 失败")
    raise SystemExit(1 if bad else 0)
