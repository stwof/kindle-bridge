# -*- coding: utf-8 -*-
"""视觉回归基线（P3-14）：对验收截图做感知指纹 diff。

为什么不是逐像素比对：不同机器的 DPI、字体抗锯齿、Tk 版本会让像素天天有小差别，
逐像素 diff 会误报到没法用。先把图片缩到固定网格再取差值哈希（dHash），
只抓「布局结构真变了」这类回归；窗口尺寸变化单独按面积比例计分。

用法::

    python _test/visual_regression.py --record     # 用当前 acceptance 截图写基线
    python _test/visual_regression.py              # 对比当前截图与基线
    python _test/visual_regression.py --threshold 0.95

基线文件：_test/visual-baseline/manifest.json
报告文件：_test/visual-report.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS_DIR = os.path.join(HERE, "acceptance")
BASELINE = os.path.join(HERE, "visual-baseline", "manifest.json")
REPORT = os.path.join(HERE, "visual-report.json")
GRID = 16                       # 16×16 灰度 → 256 bit 指纹
DEFAULT_THRESHOLD = 0.90        # 相似度低于此值判失败


def fingerprint(path: str) -> dict:
    """生成一张截图的感知指纹：dHash + 原始尺寸。"""
    with Image.open(path) as im:
        size = [int(im.size[0]), int(im.size[1])]
        gray = im.convert("L").resize((GRID + 1, GRID), Image.LANCZOS)
        # Pillow 13 起 getdata 已弃用；旧版本没有 get_flattened_data
        pixels = (list(gray.get_flattened_data()) if hasattr(gray, "get_flattened_data")
                  else list(gray.getdata()))
    value = 0
    for y in range(GRID):
        row = pixels[y * (GRID + 1):(y + 1) * (GRID + 1)]
        for x in range(GRID):
            value = (value << 1) | (1 if row[x] > row[x + 1] else 0)
    return {"hash": f"{value:064x}", "width": size[0], "height": size[1]}


def similarity(ref: dict | None, cur: dict | None) -> float:
    """结构相似度：85% 感知指纹 + 15% 尺寸比例。1.0 为完全一致。"""
    if not ref or not cur:
        return 0.0
    try:
        diff = int(ref["hash"], 16) ^ int(cur["hash"], 16)
    except (KeyError, ValueError):
        return 0.0
    structural = 1.0 - diff.bit_count() / (GRID * GRID)
    a = max(1, int(ref.get("width", 1)) * int(ref.get("height", 1)))
    b = max(1, int(cur.get("width", 1)) * int(cur.get("height", 1)))
    scale = min(a, b) / max(a, b)
    return round(0.85 * structural + 0.15 * scale, 4)


def _shots(shots_dir: str) -> list[str]:
    if not os.path.isdir(shots_dir):
        return []
    return sorted(f for f in os.listdir(shots_dir)
                  if f.lower().endswith((".png", ".jpg", ".jpeg")))


def record(shots_dir: str = SHOTS_DIR, out: str = BASELINE) -> dict:
    """把当前截图写成基线。"""
    names = _shots(shots_dir)
    items = {}
    for name in names:
        try:
            items[name] = fingerprint(os.path.join(shots_dir, name))
        except (OSError, ValueError) as ex:
            items[name] = {"error": str(ex)}
    blob = {"grid": GRID, "recorded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "count": len(names), "items": items}
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(blob, f, ensure_ascii=False, indent=2)
    os.replace(tmp, out)
    return blob


def compare(threshold: float = DEFAULT_THRESHOLD, shots_dir: str = SHOTS_DIR,
            baseline: str = BASELINE, report: str = REPORT) -> tuple[int, dict]:
    """对比当前截图与基线；返回 (失败数, 报告)。基线缺失时自动建立。"""
    if not os.path.isfile(baseline):
        record(shots_dir, baseline)
    with open(baseline, "r", encoding="utf-8") as f:
        base = json.load(f)
    rows = []
    for name, ref in base.get("items", {}).items():
        path = os.path.join(shots_dir, name)
        if not os.path.isfile(path):
            rows.append({"name": name, "similarity": 0.0, "ok": False,
                         "reason": "截图缺失"})
            continue
        cur = fingerprint(path)
        sim = similarity(ref, cur)
        rows.append({"name": name, "similarity": sim, "ok": sim >= threshold})
    if not rows:
        # 一张截图都没有时不能算「全绿」——那通常意味着验收脚本没跑
        rows.append({"name": "(无截图)", "similarity": 0.0, "ok": False,
                     "reason": "acceptance 目录为空"})
    result = {"threshold": threshold, "count": len(rows),
              "passed": sum(1 for r in rows if r["ok"]),
              "failed": sum(1 for r in rows if not r["ok"]), "items": rows}
    os.makedirs(os.path.dirname(report), exist_ok=True)
    with open(report, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return result["failed"], result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="截图视觉回归")
    ap.add_argument("--record", action="store_true", help="重建基线")
    ap.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    ap.add_argument("--shots", default=SHOTS_DIR)
    ap.add_argument("--baseline", default=BASELINE)
    args = ap.parse_args(argv)

    if args.record:
        blob = record(args.shots, args.baseline)
        print(f"基线已记录：{blob['count']} 张截图 → {args.baseline}")
        return 0
    failed, result = compare(args.threshold, args.shots, args.baseline)
    for row in result["items"]:
        flag = "OK  " if row["ok"] else "FAIL"
        print(f"  [{flag}] {row['name']:<24} {row['similarity']:.4f}"
              + (f"  {row['reason']}" if row.get("reason") else ""))
    print(f"结果：{result['passed']} 通过 / {result['failed']} 失败")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
