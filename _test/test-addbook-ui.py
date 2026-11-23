# -*- coding: utf-8 -*-
"""产品化“添加书籍”流程：界面录入 → 本地保存 → 书架展示。

全部走临时目录，不碰真实书库。覆盖无文件书目、关联文件、弹窗校验与刷新。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import manual_books as mb  # noqa: E402
from desktop import services as svc  # noqa: E402
from desktop import ui as ui_mod  # noqa: E402
from desktop.ui import DesktopApp  # noqa: E402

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


def main() -> int:
    td = tempfile.mkdtemp()
    old_path, old_inbox, old_prefs = mb.path, svc.INBOX_DIR, ui_mod.PREFS_PATH
    mb.path = lambda: os.path.join(td, "manual-books.json")
    svc.INBOX_DIR = os.path.join(td, "inbox")
    os.makedirs(svc.INBOX_DIR, exist_ok=True)
    ui_mod.PREFS_PATH = os.path.join(td, "prefs.json")
    app = None
    try:
        # --- 数据层：无文件也能录入并持久化 ---
        r1 = svc.add_manual_book({"title": "界面录入·甲", "author": "作者甲",
                                  "format": "txt", "note": "测试"})
        chk(bool(r1.get("key")), "录入生成稳定 key")
        chk(os.path.isfile(mb.path()), "书目写入本机 JSON")
        merged = mb.merge([])
        chk(any(b["title"] == "界面录入·甲" and b.get("manual")
                for b in merged), "纯书目并入书架视图")
        chk(mb.find(r1["key"])["note"] == "测试", "备注随记录保存")

        # --- 数据层：关联文件 ---
        src = os.path.join(td, "source.epub")
        with open(src, "wb") as f:
            f.write(b"fake-epub")
        r2 = svc.add_manual_book({"title": "界面录入·乙", "file_path": src})
        chk(bool(r2.get("file_key")), "关联文件生成扫描同款 key")
        copied = os.path.join(svc.INBOX_DIR, os.path.basename(src))
        chk(os.path.isfile(copied) or any(
            n.startswith("界面录入") and n.endswith(".epub")
            for n in os.listdir(svc.INBOX_DIR)), "文件复制进产品自己的 inbox")
        scanned = [{"key": r2["file_key"], "title": "文件原书名", "author": "",
                    "source": "收书"}]
        m2 = mb.merge(scanned)
        chk(m2[0]["title"] == "界面录入·乙" and m2[0].get("has_file"),
            "界面录入的元信息覆盖文件元信息")

        # --- 界面层 ---
        app = DesktopApp()
        app.tasks.path = os.path.join(td, "tasks.json")
        app.update()
        app.show("reader")
        app.update_idletasks()
        time.sleep(0.15)
        app.update()
        reader = app.sections["reader"]
        header_btn = reader._tb_widgets.get("add")
        chk(header_btn is not None and header_btn.winfo_manager() != "",
            "页头有明确的“添加书籍”按钮")
        for key in ("_add_btn", "_refresh_btn"):
            w = getattr(reader, key)
            chk(w.winfo_ismapped() and w.winfo_width() > 10,
                f"书架 {key} 未被搜索框挤出（{w.winfo_width()}px）")

        reader.open_add_book()
        app.update()
        dlg = getattr(reader, "_add_dialog", None)
        chk(dlg is not None and dlg.winfo_exists(), "点击入口弹出添加书籍表单")
        before = len(mb.load())
        dlg.title_var.set("")  # 空书名应被拦住
        dlg._save()
        chk(len(mb.load()) == before, "空书名不会保存")
        chk("书名" in dlg.err_var.get(), "空书名有可见错误提示")
        dlg.title_var.set("界面录入·丙")
        dlg.author_var.set("作者丙")
        dlg._save()
        for _ in range(60):
            app.update(); time.sleep(0.05)
            if len(mb.load()) > before:
                break
        chk(len(mb.load()) == before + 1, "表单保存后记录落盘")
        chk(any(b["title"] == "界面录入·丙"
                for b in mb.merge(svc.shelf(force=True))),
            "保存后书架上出现新书")
        try:
            dlg.destroy()
        except Exception:
            pass
    finally:
        if app is not None:
            app.destroy()
        mb.path, svc.INBOX_DIR, ui_mod.PREFS_PATH = old_path, old_inbox, old_prefs
    print(f"\n结果：{PASS} 通过 / {FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
