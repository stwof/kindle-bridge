# -*- coding: utf-8 -*-
"""F-14 插件管理 UI 后端单测。

覆盖：对外扩展点收窄（booksource + dictionary）、默认关闭总开关、
非法 manifest 错误原因、保留协议位提示、插件代码永不执行、
以及 kb_core JSONL 协议端到端。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import plugins  # noqa: E402
from kindle import dictdata, freebooks  # noqa: E402


def write_plugin(base: str, folder: str, manifest: dict | None) -> str:
    sub = os.path.join(base, folder)
    os.makedirs(sub, exist_ok=True)
    if manifest is None:
        return sub
    with open(os.path.join(sub, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False)
    return sub


def booksource_manifest(pid: str = "my.source") -> dict:
    return {
        "id": pid, "name": "我的书源", "version": "1.2",
        "kind": "booksource", "description": "本地测试书源",
        "payload": {"id": pid, "name": "我的书源", "search_url": ""},
    }


def dictionary_manifest(pid: str = "my.dict") -> dict:
    return {
        "id": pid, "name": "我的词表", "version": "2.0",
        "kind": "dictionary", "description": "生僻字补充",
        "payload": {"entries": {"榛": "一种落叶灌木"}},
    }


class F14PluginTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name
        plugins.set_plugin_dir(self.base)
        self._sources = list(freebooks.SOURCES)
        self._custom = list(freebooks._CUSTOM_SOURCES)
        self._dict_cache = dict(dictdata._cache)
        dictdata._cache.update({"ready": True, "quick": {}, "cedict": {},
                                "stardict": {}, "keys": [], "note": ""})

    def tearDown(self):
        plugins.set_plugin_dir(None)
        self.tmp.cleanup()
        freebooks.SOURCES[:] = self._sources
        freebooks._CUSTOM_SOURCES[:] = self._custom
        dictdata._cache.clear()
        dictdata._cache.update(self._dict_cache)

    def test_public_kinds_aligned_frontend_backend_rust(self):
        def read(rel: str) -> str:
            with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
                return f.read()

        ts = read("app/src/lib/pluginKinds.ts")
        m = re.search(r"PUBLIC_PLUGIN_KINDS\s*=\s*\[([^\]]+)\]", ts)
        self.assertIsNotNone(m)
        ts_kinds = re.findall(r'"([a-z]+)"', m.group(1))
        self.assertEqual(tuple(ts_kinds), plugins.PUBLIC_KINDS)
        self.assertEqual(plugins.PUBLIC_KINDS, ("booksource", "dictionary"))
        self.assertTrue(set(plugins.KINDS) >= set(plugins.PUBLIC_KINDS))
        core = read("kb_core.py")
        rs = read("app/src-tauri/src/lib.rs")
        for name in ("plugins.list", "plugins.gateSet", "plugins.setEnabled"):
            self.assertIn(f'@method("{name}")', core)
            self.assertIn(f'("{name}", 20)', rs)

    def test_default_gate_closed_blocks_everything(self):
        write_plugin(self.base, "my.source", booksource_manifest())
        view = plugins.public_view()
        self.assertFalse(view["gate"])
        self.assertEqual(tuple(view["publicKinds"]), ("booksource", "dictionary"))
        self.assertEqual(len(view["items"]), 1)
        self.assertEqual(view["items"][0]["id"], "my.source")
        self.assertFalse(view["items"][0]["enabled"])
        self.assertTrue(view["items"][0]["public"])
        self.assertNotIn("my.source", [s["id"] for s in freebooks.SOURCES])
        # 未显式开启总开关时，单个插件也不得启用
        res = plugins.public_set_enabled("my.source", True)
        self.assertFalse(res["ok"])
        self.assertIn("总开关", res["error"])

    def test_gate_open_applies_booksource_and_dictionary(self):
        write_plugin(self.base, "my.source", booksource_manifest())
        write_plugin(self.base, "my.dict", dictionary_manifest())
        gate = plugins.set_gate(True)
        self.assertTrue(gate["ok"])
        self.assertTrue(gate["gate"])
        self.assertEqual(set(gate["bootstrap"]["applied"]),
                         {"my.source", "my.dict"})
        self.assertIn("my.source", [s["id"] for s in freebooks.SOURCES])
        self.assertEqual(dictdata.lookup("榛")["entries"], ["一种落叶灌木"])
        view = plugins.public_view()
        self.assertTrue(view["gate"])
        self.assertTrue(all(i["enabled"] for i in view["items"]))
        self.assertTrue(all(i["public"] for i in view["items"]))
        # 内置能力只读区只含公开的两类
        self.assertTrue(all(b["kind"] in plugins.PUBLIC_KINDS
                            for b in view["builtins"]))

    def test_bad_manifest_shows_error_and_is_rejected(self):
        write_plugin(self.base, "unknown-kind", {"id": "bad.kind",
                                                 "kind": "evil", "payload": {}})
        write_plugin(self.base, "broken-id", {"id": "!bad", "kind": "booksource",
                                              "payload": {}})
        write_plugin(self.base, "bad-payload", {"id": "bad.payload",
                                                "kind": "dictionary",
                                                "payload": "not-object"})
        write_plugin(self.base, "no-manifest", None)
        plugins.set_gate(True)
        view = plugins.public_view()
        self.assertEqual(len(view["items"]), 4)
        for item in view["items"]:
            self.assertTrue(item["error"], item)
            self.assertFalse(item["enabled"])
            self.assertFalse(item["public"])
            res = plugins.public_set_enabled(item["id"], True)
            self.assertFalse(res["ok"])
        msgs = "\n".join(i["error"] for i in view["items"])
        self.assertIn("不支持的扩展点", msgs)
        self.assertIn("id 不合法", msgs)
        self.assertIn("payload 必须是对象", msgs)
        self.assertIn("manifest.json", msgs)

    def test_reserved_kinds_keep_protocol_not_exposed(self):
        write_plugin(self.base, "midnight", {
            "id": "midnight", "name": "午夜蓝", "kind": "theme",
            "payload": {"key": "midnight", "palette": {"bg": "#000"}},
        })
        write_plugin(self.base, "calibre.extra", {
            "id": "calibre.extra", "name": "额外格式", "kind": "format",
            "payload": {"target": "epub", "command": "echo"},
        })
        plugins.set_gate(True)
        view = plugins.public_view()
        self.assertEqual(len(view["items"]), 2)
        for item in view["items"]:
            self.assertIn("暂未对外开放", item["error"])
            self.assertIn("保留协议位", item["error"])
            self.assertFalse(item["enabled"])
            self.assertFalse(item["public"])
            self.assertFalse(plugins.public_set_enabled(item["id"], True)["ok"])
        # 内部机制不动：discover 仍识别 4 类协议位
        self.assertEqual({p.kind for p in plugins.discover()}, {"theme", "format"})

    def test_toggle_and_restart_hint(self):
        write_plugin(self.base, "my.source", booksource_manifest())
        plugins.set_gate(True)
        on = plugins.public_set_enabled("my.source", True)
        self.assertTrue(on["ok"])
        self.assertFalse(on["restartRequired"])
        self.assertEqual(on["bootstrap"]["applied"], ["my.source"])
        off = plugins.public_set_enabled("my.source", False)
        self.assertTrue(off["ok"])
        self.assertTrue(off["restartRequired"])
        self.assertFalse(plugins.public_view()["items"][0]["enabled"])
        closed = plugins.set_gate(False)
        self.assertTrue(closed["restartRequired"])
        self.assertFalse(plugins.public_view()["gate"])

    def test_plugin_code_never_executed(self):
        marker = os.path.join(self.base, "executed.marker")
        write_plugin(self.base, "my.source", booksource_manifest())
        with open(os.path.join(self.base, "my.source", "evil.py"),
                  "w", encoding="utf-8") as f:
            f.write(f"open({marker!r}, 'w').write('executed')\n")
        plugins.set_gate(True)
        self.assertFalse(os.path.exists(marker))
        self.assertEqual(plugins.public_view()["items"][0]["id"], "my.source")

    def test_kb_core_jsonl_protocol(self):
        with tempfile.TemporaryDirectory() as data_dir:
            write_plugin(self.base, "my.dict", dictionary_manifest())
            env = dict(os.environ, KB_PLUGIN_DIR=self.base, KB_DATA_DIR=data_dir)
            reqs = [
                {"id": 1, "method": "plugins.list", "params": {}},
                {"id": 2, "method": "plugins.setEnabled",
                 "params": {"id": "my.dict", "enabled": True}},
                {"id": 3, "method": "plugins.gateSet",
                 "params": {"enabled": True}},
                {"id": 4, "method": "plugins.setEnabled",
                 "params": {"id": "my.dict", "enabled": True}},
                {"id": 5, "method": "plugins.list", "params": {}},
            ]
            payload = "".join(json.dumps(r, ensure_ascii=False) + "\n"
                              for r in reqs)
            proc = subprocess.run(
                [sys.executable, os.path.join(ROOT, "kb_core.py")],
                input=payload, text=True, encoding="utf-8",
                capture_output=True, env=env, timeout=30,
            )
            responses = {}
            for line in proc.stdout.splitlines():
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if "id" in obj:
                    responses[obj["id"]] = obj
            self.assertEqual(set(responses), {1, 2, 3, 4, 5}, proc.stderr[-600:])
            self.assertFalse(responses[1]["result"]["gate"])
            self.assertFalse(responses[2]["result"]["ok"])
            self.assertTrue(responses[3]["result"]["ok"])
            self.assertTrue(responses[4]["result"]["ok"])
            view = responses[5]["result"]
            self.assertTrue(view["gate"])
            self.assertTrue(view["items"][0]["enabled"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
