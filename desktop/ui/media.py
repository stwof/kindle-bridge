# -*- coding: utf-8 -*-
"""音频播放等媒体辅助。"""
from __future__ import annotations

import os
import sys

from desktop import services as svc


def play_wav(data: bytes) -> None:
    """Windows 用 winsound 直接播内存音频；其他平台落到临时文件再打开。"""
    if sys.platform == "win32":
        try:
            import winsound
            winsound.PlaySound(data, winsound.SND_MEMORY | winsound.SND_ASYNC)
            return
        except Exception:
            pass
    tmp = os.path.join(svc.DATA_DIR, "tools", "cache", "tts-latest.wav")
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    with open(tmp, "wb") as f:
        f.write(data)
    svc.open_path(tmp)
