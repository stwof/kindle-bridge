# -*- coding: utf-8 -*-
"""i18n 覆盖回归：中英 key 对齐、说明页正文热切换、硬编码扫描。"""
from __future__ import annotations

import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import i18n                       # noqa: E402
from desktop import ui as ui_mod               # noqa: E402
from desktop.ui import DesktopApp              # noqa: E402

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
    print("=" * 62)
    print("i18n 覆盖（说明页与全局弹窗）")
    print("=" * 62)

    # 1) 中英 key 完全对齐（guide.*）
    zh = {k for k in i18n.CATALOG["zh"] if k.startswith("guide.")}
    en = {k for k in i18n.CATALOG["en"] if k.startswith("guide.")}
    chk(len(zh) >= 40, f"guide key 数量充分（{len(zh)}）")
    chk(zh == en, f"中英 guide key 完全对齐（差集 {zh ^ en}）")

    # 2) 正文确实不同语言
    old = i18n.lang()
    i18n.set_lang("zh")
    zh_text = i18n.t("guide.text")
    i18n.set_lang("en")
    en_text = i18n.t("guide.text")
    chk("阅读器" in zh_text and "Reader" not in zh_text[:20], "中文正文含「阅读器」")
    chk("Reader" in en_text and "offline" in en_text, "英文正文为英文")
    chk(zh_text != en_text and len(en_text) > 400, "中英正文不同且英文非占位")

    # 3) 插值 key
    chk("1.25" in i18n.t("guide.scale.current", value=1.25),
        "guide.scale.current 支持插值")

    # 4) GUI 热切换：说明页按钮与正文随语言刷新
    td = tempfile.mkdtemp(prefix="kb-i18n-test-")
    old_prefs = ui_mod.PREFS_PATH
    ui_mod.PREFS_PATH = os.path.join(td, "prefs.json")
    i18n.set_lang("zh")
    app = None
    try:
        app = DesktopApp()
        app.tasks.path = os.path.join(td, "tasks.json")
        guide = app.sections["guide"]
        app.show("guide")
        app.update()
        btn = guide._bar_buttons["guide.btn.plugins"]
        chk(btn.cget("text") == "插件管理", "中文模式按钮为中文")
        chk("插件" in guide.guide_text.get("1.0", "end"), "中文模式正文为中文")

        i18n.set_lang("en")
        guide.retranslate()
        app.update()
        chk(btn.cget("text") == "Plugins", "切英文后按钮热更新")
        body = guide.guide_text.get("1.0", "end")
        chk("Reader" in body and "阅读器" not in body,
            "切英文后正文热更新且无残留中文")
    finally:
        if app is not None:
            app.destroy()
        ui_mod.PREFS_PATH = old_prefs
        i18n.set_lang(old)

    # 5) 硬编码扫描：弹窗按钮/标题位置不应再有裸中文（提示消息除外）
    src = open(os.path.join(ROOT, "desktop", "ui", "pages", "guide.py"),
               encoding="utf-8").read()
    for literal in ('text="插件管理"', 'text="界面缩放"', 'text="保存"',
                    'text="取消"', 'title("局域网进度同步")'):
        chk(literal not in src, f"弹窗文案已 i18n：{literal}")

    print(f"结果：{PASS} 通过 / {FAIL} 失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
