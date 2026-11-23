# -*- coding: utf-8 -*-
"""读书界面「添加书籍」回归。

覆盖：入口按钮存在 → 选文件 → import_files → 书架重拉并展示 →
切走再切回仍能按版本号刷新 → 取消选择不触发导入。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from desktop import services as svc
from desktop import store as store_mod
from desktop import ui as ui_mod
from desktop.ui import DesktopApp

PASS = 0
FAIL = 0


def chk(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [OK] {msg}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg}")


def pump(app, seconds: float = 0.5) -> None:
    """after 定时器要靠真实时间推进，app.update() 本身不推进计时器。"""
    end = time.time() + seconds
    while time.time() < end:
        app.update()
        time.sleep(0.02)


def main() -> int:
    td = tempfile.mkdtemp()
    old_prefs = ui_mod.PREFS_PATH
    old_import = svc.import_files
    old_shelf = svc.shelf
    ui_mod.PREFS_PATH = os.path.join(td, "prefs.json")
    app = None
    try:
        books = [
            {"title": "新书甲", "author": "A", "key": "k1", "kind": "epub",
             "ext": ".epub", "last": {}},
            {"title": "新书乙", "author": "B", "key": "k2", "kind": "epub",
             "ext": ".epub", "last": {}},
        ]
        shelf_calls = {"n": 0}

        def fake_shelf(*_args, **_kw):
            shelf_calls["n"] += 1
            return list(books)

        imported = {"paths": None}

        def fake_import(paths):
            imported["paths"] = paths
            store_mod.invalidate_shelf()
            return ["新书甲.epub"]

        svc.shelf = fake_shelf
        svc.import_files = fake_import

        app = DesktopApp()
        app.tasks.path = os.path.join(td, "tasks.json")
        app.update()
        reader = app.sections["reader"]
        app.show("reader")
        pump(app, 0.6)
        chk(bool(getattr(reader, "shelf", [])), "书架初始加载了书籍")
        chk(len(reader.shelf) == 2, "书架展示 2 本书")

        # 入口按钮存在且已布局
        chk(hasattr(reader, "_add_btn") and reader._add_btn.winfo_manager() != "",
            "读书界面有「添加书籍」入口按钮")

        # 模拟选文件 → 点击添加
        chosen = [os.path.join(td, "new.epub")]
        calls_before = shelf_calls["n"]
        with mock.patch("tkinter.filedialog.askopenfilenames", return_value=chosen):
            reader.import_books()
        pump(app, 1.2)
        chk(imported["paths"] == chosen, "选中的文件传给 import_files")
        chk(shelf_calls["n"] > calls_before, "导入后书架重新拉取")
        chk(any(b["title"] == "新书甲" for b in reader.shelf),
            "新书出现在读书界面书架数据里")

        # 取消选择：不应触发导入
        before = shelf_calls["n"]
        with mock.patch("tkinter.filedialog.askopenfilenames", return_value=()):
            reader.import_books()
        pump(app, 0.3)
        chk(shelf_calls["n"] == before, "取消选择不触发书架刷新")

        # 切到别的页面再切回：版本号变化触发刷新
        ver_before = reader._shelf_ver
        store_mod.invalidate_shelf()
        app.show("guide")
        app.update()
        app.show("reader")
        pump(app, 0.8)
        chk(reader._shelf_ver != ver_before or shelf_calls["n"] > 2,
            "切回阅读器按版本号刷新书架（外部变更可见）")
    finally:
        if app is not None:
            app.destroy()
        ui_mod.PREFS_PATH = old_prefs
        svc.import_files = old_import
        svc.shelf = old_shelf
    print(f"\n结果：{PASS} 通过 / {FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
