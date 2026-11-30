# -*- mode: python ; coding: utf-8 -*-
"""Tauri sidecar 的 PyInstaller 打包配置。

与 Tk 版 kindle-bridge.spec 同样的排除策略：开发 venv 里装了 Coqui TTS / PyTorch，
不显式排除的话 PyInstaller 会顺着延迟 import 把整条链拖进来，单文件从十几 MB 涨到几百 MB。
sidecar 不提供朗读合成（朗读页走 Web Speech 或单独接后端），所以这些都用不上。
"""

EXCLUDES = [
    "matplotlib", "numpy", "pytest", "setuptools",
    "pip", "wheel", "sqlite3.test",
    "TTS", "torch", "torchaudio", "torchvision",
    "librosa", "soundfile", "numba", "llvmlite", "scipy",
    "transformers", "tokenizers", "huggingface_hub",
    "coqpit", "encodec", "spacy", "nltk",
    "PySide6", "shiboken6",
    "tkinter", "_tkinter", "ttkbootstrap",
]

a = Analysis(
    ["kb_core.py"],
    pathex=[],
    binaries=[],
    datas=[("kindle/data", "kindle/data")],
    # 这些模块在函数内延迟 import，静态分析扫不到，必须显式声明：
    # - mailer → services.deliver_smtp() 调用 deliver.smtp
    # - pypdf  → reader._pdf_to_epub() 读取 PDF 文字层
    hiddenimports=["kindle.mailer", "pypdf"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="kb-core",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
