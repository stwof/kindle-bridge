# -*- coding: utf-8 -*-
"""界面层通用小工具。"""
from __future__ import annotations


def _fmt_size(n: int) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return ""
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / 1024 / 1024:.1f} MB"
