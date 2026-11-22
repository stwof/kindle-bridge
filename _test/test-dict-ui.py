# -*- coding: utf-8 -*-
"""词典面板真实交互冒烟：在 Tk 窗口里走一遍双击取词 → 渲染 → 收藏 → 缩放。

只做内存与本地文件操作；收藏路径被重定向到临时目录，不污染用户数据。
"""
from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import services as svc  # noqa: E402
from desktop.ui import DesktopApp    # noqa: E402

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


def main():
    print("=" * 62)
    print("桌面词典面板交互")
    print("=" * 62)
    old_path = svc.DICT_FAV_PATH
    svc.DICT_FAV_PATH = os.path.join(tempfile.gettempdir(), "kb-dict-ui-test.json")
    if os.path.exists(svc.DICT_FAV_PATH):
        os.remove(svc.DICT_FAV_PATH)

    app = DesktopApp()
    app.update()
    reader = app.sections["reader"]
    errors = []
    app.report_callback_exception = lambda exc, val, tb: errors.append(str(val))

    try:
        reader.focus_dictionary()
        chk(str(reader.side_tabs.select()) == str(reader.dict_tab), "切换到词典标签页")
        reader.dict_query("你好")
        app.update()
        # 异步查询在主线程轮询，给足时间
        for _ in range(60):
            app.update()
            if reader.dict_current:
                break
            import time
            time.sleep(0.05)
            app.update()
        chk(bool(reader.dict_current.get("found")), "查询结果回填面板")
        chk("nǐ hǎo" in reader.dict_phonetic.cget("text"), "拼音显示")
        chk("hello" in reader.dict_body.get("1.0", "end"), "释义显示")
        chk(len(reader.dict_history) >= 1, "历史记录写入")
        reader.dict_favorite()
        chk(any(x["word"] == "你好" for x in svc.dict_favorites()), "收藏按钮接线")
        reader.on_resize(900, 620)
        chk(reader._compact, "窄窗口自动收起三栏侧边栏")
        reader.on_resize(1360, 860)
        chk(not reader._compact, "宽窗口恢复三栏")
        chk(not errors, f"Tk 回调无异常（{errors}）")
    finally:
        try:
            app.destroy()
        except Exception:
            pass
        svc.DICT_FAV_PATH = old_path

    print(f"结果：{PASS} 通过 / {FAIL} 失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
