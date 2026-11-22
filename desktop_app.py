# -*- coding: utf-8 -*-
"""Kindle Bridge —— 独立桌面程序入口。

直接运行：
    python desktop_app.py

与旧版不同：不启动 HTTP 服务、不监听端口、不打开浏览器。
所有功能都在同一个原生 Tk 窗口里完成。
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop.ui import main  # noqa: E402


def cli() -> None:
    ap = argparse.ArgumentParser(description="Kindle Bridge 桌面版")
    ap.add_argument("--selftest", action="store_true",
                    help="构建全部界面后自动退出，用于无交互冒烟测试")
    ap.add_argument("--section", default="",
                    help="启动时直接显示的模块，便于调试与自动化检查")
    ap.add_argument("--book", default="",
                    help="启动时直接打开书架里的某本书（需配合 --section reader）")
    args = ap.parse_args()
    raise SystemExit(main(selftest=args.selftest, section=args.section, book=args.book))


if __name__ == "__main__":
    cli()
