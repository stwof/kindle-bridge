#!/usr/bin/env bash
# Kindle Bridge —— macOS / Linux 原生桌面版启动脚本
#
# 用法：
#   ./start.sh                  启动桌面窗口
#   ./start.sh --section reader 直接打开阅读器模块
#   ./start.sh --selftest       构建界面后自动退出（无交互冒烟）
set -euo pipefail

cd "$(dirname "$0")"

echo
echo "  =========================================="
echo "    Kindle Bridge · 原生桌面版"
echo "  =========================================="
echo

PYEXE=""
if [ -x "./.venv/bin/python" ]; then
  PYEXE="./.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYEXE="python3"
elif command -v python >/dev/null 2>&1; then
  PYEXE="python"
else
  echo "[错误] 没找到 Python 3，请先安装（需要 Tkinter 支持）。"
  exit 1
fi

if ! "$PYEXE" -c "import tkinter" >/dev/null 2>&1; then
  echo "[错误] 这个 Python 没有 Tkinter，无法启动桌面界面。"
  echo "        Debian/Ubuntu: sudo apt install python3-tk"
  exit 1
fi

if ! "$PYEXE" -c "import opencc" >/dev/null 2>&1; then
  echo "[提示] 正在安装 opencc-python-reimplemented ..."
  "$PYEXE" -m pip install -r requirements.txt --disable-pip-version-check || true
fi

exec "$PYEXE" desktop_app.py "$@"
