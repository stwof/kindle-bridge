# -*- coding: utf-8 -*-
"""store 订阅与跨页一致性：书库失效后当前页即时收到刷新通知。"""
from __future__ import annotations

import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import store as store_mod                 # noqa: E402
from desktop import services as svc                    # noqa: E402
from desktop import ui as ui_mod                       # noqa: E402
from desktop.ui import DesktopApp                      # noqa: E402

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


def pump(app, times=12, gap=0.02):
    """让 Tk 的 after(120ms) 真正到期：update 不会推进定时器，需真实等待。"""
    for _ in range(times):
        time.sleep(gap)
        app.update()


def main() -> int:
    print("=" * 62)
    print("store 订阅与跨页一致性")
    print("=" * 62)

    # 1) Store 层：invalidate 广播（value=None）
    st = store_mod.Store()
    events = []
    st.subscribe("shelf", lambda k, v: events.append((k, v)))
    st.invalidate("shelf")
    chk(events == [("shelf", None)], "invalidate 通知订阅者（value=None）")
    # 订阅者抛异常不影响失效流程
    st.subscribe("x", lambda k, v: (_ for _ in ()).throw(RuntimeError("boom")))
    st.invalidate("x")
    chk(st.version("x") == 1, "订阅者异常不污染 invalidate")

    # 2) App 层：当前页收到 on_shelf_changed
    td = tempfile.mkdtemp(prefix="kb-store-test-")
    old_prefs = ui_mod.PREFS_PATH
    old_collect = svc.collect
    ui_mod.PREFS_PATH = os.path.join(td, "prefs.json")
    calls = {"library": 0, "reader": 0}
    svc.collect = lambda force=False: {
        "device": None, "calibre": "", "library": {"books": [], "orphans": []},
        "kindle": {"books": [], "orphans": []}}
    app = None
    try:
        app = DesktopApp()
        app.tasks.path = os.path.join(td, "tasks.json")
        lib = app.sections["library"]
        reader = app.sections["reader"]
        lib.refresh = lambda: calls.__setitem__("library", calls["library"] + 1)
        reader.on_shelf_changed = lambda: calls.__setitem__(
            "reader", calls["reader"] + 1)

        # 当前页是 library：失效应刷 library，不刷 reader
        app.show("library")
        app.update()
        before = dict(calls)
        svc.invalidate_shelf()
        pump(app)
        chk(calls["library"] > before["library"], "书库失效后当前页 library 收到刷新")
        chk(calls["reader"] == before["reader"], "非当前页 reader 不被打扰")

        # 切到 reader：再次失效应刷 reader。
        # 先 pump 让切页触发的 on_show 异步加载与残留去抖 job 落定，
        # 否则构造期/切页期的失效还占着 120ms 去抖窗口，会把本次失效吃掉。
        app.show("reader")
        pump(app)
        before = dict(calls)
        svc.invalidate_shelf()
        pump(app)
        chk(calls["reader"] > before["reader"], "切页后失效通知跟随当前页 reader")

        # 连续多次失效合并为一次刷新（120ms 去抖）
        before = dict(calls)
        for _ in range(5):
            svc.invalidate_shelf()
        pump(app)
        chk(calls["reader"] - before["reader"] == 1, "连续失效合并为一次刷新")
    finally:
        if app is not None:
            app.destroy()
        ui_mod.PREFS_PATH = old_prefs
        svc.collect = old_collect

    print(f"结果：{PASS} 通过 / {FAIL} 失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
