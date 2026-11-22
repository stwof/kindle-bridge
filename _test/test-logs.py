# -*- coding: utf-8 -*-
"""日志与全局异常兜底回归：文件创建、中文写入、三类异常落盘、滚动配置。"""
from __future__ import annotations

import logging
import os
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import logs  # noqa: E402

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
    print("日志与全局异常兜底")
    print("=" * 62)
    td = tempfile.mkdtemp(prefix="kb-logs-")
    path = os.path.join(td, "app.log")

    logs.setup(path)
    chk(os.path.exists(path), "日志文件已创建")
    chk(logs.log_path() == os.path.abspath(path), "日志路径可重定向（测试隔离）")

    logs.get("test").info("普通日志：中文与符号 ✓")
    logs.flush()
    text = open(path, encoding="utf-8").read()
    chk("普通日志：中文与符号" in text, "普通日志写入文件")

    try:
        raise ValueError("boom-log-exception")
    except ValueError as exc:
        logs.log_exception("测试已捕获异常", exc, "test")
    logs.flush()
    text = open(path, encoding="utf-8").read()
    chk("boom-log-exception" in text and "Traceback" in text,
        "已捕获异常带完整堆栈")

    # 接管钩子后，把默认打印静音，避免测试输出被 traceback 淹没
    old_builtin = sys.__excepthook__
    old_thread = logs._original_thread_hook
    sys.__excepthook__ = lambda *a: None
    logs._original_thread_hook = lambda args: None
    try:
        logs.install_hooks()
        try:
            raise RuntimeError("boom-main-hook")
        except RuntimeError:
            sys.excepthook(*sys.exc_info())

        def boom():
            raise RuntimeError("boom-thread-hook")

        t = threading.Thread(target=boom, name="kb-boom")
        t.start()
        t.join()
        logs.flush()
        text = open(path, encoding="utf-8").read()
        chk("boom-main-hook" in text, "sys.excepthook 写入主线程未捕获异常")
        chk("boom-thread-hook" in text and "kb-boom" in text,
            "threading.excepthook 写入线程异常与线程名")
    finally:
        sys.__excepthook__ = old_builtin
        logs._original_thread_hook = old_thread
        sys.excepthook = sys.__excepthook__
        threading.excepthook = threading.__excepthook__

    handlers = logging.getLogger(logs.LOGGER_NAME).handlers
    chk(any(getattr(h, "maxBytes", 0) == 1_000_000 for h in handlers),
        "日志按 1 MB 滚动")
    chk(any(getattr(h, "backupCount", 0) == 3 for h in handlers),
        "保留 3 份历史")

    print(f"结果：{PASS} 通过 / {FAIL} 失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
