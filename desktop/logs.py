# -*- coding: utf-8 -*-
"""本地日志与全局异常兜底（无网络、无遥测）。

日志落在 ``bookshelf/logs/app.log``，单文件 1 MB、保留 3 份滚动。
覆盖三类未捕获异常：
  * 主线程：``sys.excepthook``
  * 子线程：``threading.excepthook``
  * Tk 回调：``Tk.report_callback_exception``（在 shell 里接）
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys
import threading

from desktop import services as svc

LOGGER_NAME = "kindlebridge"
DEFAULT_PATH = os.path.join(svc.DATA_DIR, "bookshelf", "logs", "app.log")

_path = ""
# 保存原生线程钩子：接管后仍把异常交回默认处理（stderr 有输出，便于开发排查）
_original_thread_hook = threading.excepthook


def setup(path: str = "", level: int = logging.INFO) -> logging.Logger:
    """初始化日志；可重复调用，路径变化时重建 handler（测试可重定向）。"""
    global _path
    target = os.path.abspath(path or DEFAULT_PATH)
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    if _path == target and logger.handlers:
        return logger
    for h in list(logger.handlers):
        logger.removeHandler(h)
        try:
            h.close()
        except Exception:  # noqa: BLE001
            pass
    os.makedirs(os.path.dirname(target), exist_ok=True)
    fh = logging.handlers.RotatingFileHandler(
        target, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(threadName)s %(name)s: %(message)s"))
    logger.addHandler(fh)
    logger.propagate = False
    _path = target
    return logger


def get(name: str = "ui") -> logging.Logger:
    return logging.getLogger(f"{LOGGER_NAME}.{name}")


def log_path() -> str:
    return _path or DEFAULT_PATH


def flush() -> None:
    for h in logging.getLogger(LOGGER_NAME).handlers:
        try:
            h.flush()
        except Exception:  # noqa: BLE001
            pass


def log_exception(message: str, exc: BaseException, name: str = "ui") -> None:
    """记录一个已捕获的异常（带完整堆栈）。"""
    get(name).error(message, exc_info=(type(exc), exc, exc.__traceback__))


def install_hooks() -> None:
    """把主线程 / 子线程的未捕获异常写进日志，再交回默认处理。"""
    def _main_hook(exc_type, exc, tb):
        get("crash").critical("未捕获异常", exc_info=(exc_type, exc, tb))
        if sys.__excepthook__ is not None:
            sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = _main_hook

    def _thread_hook(args):
        name = getattr(getattr(args, "thread", None), "name", "?")
        get("crash").critical(
            "线程未捕获异常（%s）", name,
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
        _original_thread_hook(args)

    threading.excepthook = _thread_hook
