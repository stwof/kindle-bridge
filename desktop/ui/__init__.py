# -*- coding: utf-8 -*-
"""Kindle Bridge 原生桌面界面包。

结构：
  base.py        页面基类与页头
  components.py  跨页面组件（表格 / 文本 / 列宽）
  media.py       音频播放
  utils.py       通用小工具
  shell.py       主窗口壳与路由
  pages/         10 个业务页面（一页一文件）
"""
from __future__ import annotations

import json
import os

from desktop import services as svc

# 测试用 monkeypatch 替换此路径，_load_prefs/_save_prefs 必须读模块级最新值
PREFS_PATH = os.path.join(svc.DATA_DIR, "bookshelf", "desktop-prefs.json")


def _load_prefs() -> dict:
    try:
        with open(PREFS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_prefs(data: dict) -> None:
    try:
        os.makedirs(os.path.dirname(PREFS_PATH), exist_ok=True)
        tmp = PREFS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, PREFS_PATH)
    except OSError:
        pass


from desktop.ui.base import SECTION_HINTS, Section          # noqa: E402
from desktop.ui.components import (clear_tree, fit_columns,  # noqa: E402
                                   log, make_text, make_tree, set_tree,
                                   toggle_empty)
from desktop.ui.pages import SECTION_CLASSES                 # noqa: E402
from desktop.ui.shell import NAV, NAV_GROUPS, DesktopApp, main  # noqa: E402
from desktop.ui.utils import _fmt_size                       # noqa: E402

__all__ = [
    "PREFS_PATH", "DesktopApp", "main", "Section", "SECTION_CLASSES",
    "SECTION_HINTS", "NAV", "NAV_GROUPS",
    "make_tree", "clear_tree", "set_tree", "fit_columns", "make_text", "log",
    "_fmt_size", "_load_prefs", "_save_prefs",
]
