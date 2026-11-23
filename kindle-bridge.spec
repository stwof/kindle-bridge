# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置 —— 打成一个可以直接双击的单文件 exe。

    pip install pyinstaller
    pyinstaller kindle-bridge.spec

产物在 dist/。用户只需要这一个文件，不需要装 Python。

分界（由 kindle/paths.py 统一管）：
  只读资源 kindle/data/  →  打进 exe，运行时解包到临时目录
  用户数据 inbox/、export/、tools/  →  不打包，运行时落在 exe 旁边
桌面界面是原生 Tk 窗口，不打包任何网页资源。
所以把 exe 放哪儿，用户就在那儿放书、拿结果。
"""
import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None

BASE = os.path.abspath(os.getcwd())

# OpenCC 的配置与词表是包内的 .json / .txt 数据文件，PyInstaller 不会自动收。
# opencc.py 里用 os.path.dirname(__file__) 定位它们，所以必须按包原样布局放进去，
# 否则 exe 起来会「找不到 dictionary/STCharacters.txt」。
_opencc_datas = collect_data_files("opencc")
_opencc_hidden = collect_submodules("opencc")
try:
    _ttk_hidden = collect_submodules("ttkbootstrap")
except Exception:  # 没装主题库时界面会自动降级，不阻断打包
    _ttk_hidden = []

a = Analysis(
    ["desktop_app.py"],
    pathex=[BASE],
    binaries=[],
    datas=[
        # 简繁兜底词表 + 离线 CC-CEDICT（3.9MB，随包发布，查词零网络）
        (os.path.join(BASE, "kindle", "data"), "kindle/data"),
    ] + _opencc_datas,
    hiddenimports=_opencc_hidden + _ttk_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # 桌面界面依赖 tkinter 与 Pillow（ttkbootstrap 主题绘制），必须保留；
        # 其余用不上的别让 exe 白胖。
        #
        # P1 打包实测：开发 venv 里为「朗读」装了 Coqui TTS + PyTorch 全套，
        # PyInstaller 会顺着 kindle/tts.py 的延迟 import 把整条链拖进包，
        # 单文件从 ~15MB 暴涨到 430MB。朗读本就是可选功能（requirements-tts.txt，
        # 需用户自备模型），设计上不随 exe 发布 —— 显式排除，保证
        # 「构建产物只取决于 spec，不取决于开发者本机装了什么」。
        "matplotlib", "numpy", "pytest", "setuptools",
        "pip", "wheel", "sqlite3.test",
        "TTS", "torch", "torchaudio", "torchvision",
        "librosa", "soundfile", "numba", "llvmlite", "scipy",
        "transformers", "tokenizers", "huggingface_hub",
        "coqpit", "encodec", "spacy", "nltk",
        # 排版引擎 PoC 的依赖，生产代码不 import；显式排除避免开发 venv
        # 装了它后被打进包（PoC 已结案为 stay，永远不会进入生产路径）
        "PySide6", "shiboken6",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="kindle-bridge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,         # 纯桌面窗口，不弹控制台
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
