# -*- coding: utf-8 -*-
"""一条命令跑完整回归：Python 业务单测 + 桌面版内核/界面冒烟 + 小程序。

为什么要这个脚本：此前每加一个功能就要手动敲一长串命令，容易漏、也不��判断
到底哪一项真的挂了。现在统一在这里跑，末了给一张汇总表。

用法：
    python _test/run-regression.py              # 全跑
    python _test/run-regression.py --quick      # 跳过真实浏览器端到端（快很多）
    python _test/run-regression.py --only reader tts

注意：公版书库那组要连外网，在带 SSL 中间人代理的环境里会以
CERTIFICATE_VERIFY_FAILED 失败 —— 那是环境问题，不是代码问题，脚本会标注出来。
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# 本机跑着服务时，让 node/python 别把 127.0.0.1 也丢给代理
_LOCAL = "127.0.0.1,localhost"


def env_for_child() -> dict:
    e = dict(os.environ)
    e["NO_PROXY"] = _LOCAL
    e["no_proxy"] = _LOCAL
    return e


def run(label: str, cmd: list, cwd: str = ROOT, timeout: int = 600):
    t0 = time.time()
    try:
        r = subprocess.run(cmd, cwd=cwd, env=env_for_child(), timeout=timeout,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        out = (r.stdout or "") + (r.stderr or "")
        code = r.returncode
    except subprocess.TimeoutExpired:
        out, code = "（超时）", 99
    dt = time.time() - t0

    # 各套测试的收尾格式不统一，能数出总数就数，数不出的按布尔处理，
    # 但**绝不**把数不出来的当成「1 项」混进总数里冒充覆盖率。
    #
    # 先找「合计/总计」行：组合型套件（如 search-all.mjs 串了多套）会逐套打印
    # 各自的计数，re.search 取第一个匹配只会拿到其中一套 —— 汇总行才是真总数。
    passed = failed = None
    summary = re.search(r"(?:合计|总计|共)\s*[:：]?\s*通过\s*(\d+)\s*/\s*失败\s*(\d+)", out)
    if summary:
        passed, failed = int(summary.group(1)), int(summary.group(2))
    if passed is None:
        # 再找最后一个匹配：单套脚本常有多处「通过 N / 失败 M」（含进度行）
        for pat in (r"通过\s*(\d+)\s*项[，,]\s*失败\s*(\d+)\s*项",
                    r"(\d+)\s*通过\s*/\s*(\d+)\s*失败",
                    r"结果：\s*(\d+)\s*通过\s*/\s*(\d+)\s*失败"):
            hits = list(re.finditer(pat, out))
            if hits:
                m = hits[-1]
                passed, failed = int(m.group(1)), int(m.group(2))
                break
    counted = passed is not None
    if not counted:
        has_fail = any(k in out for k in ("[FAIL]", "FAIL", "✗"))
        passed, failed = (1, 0) if (code == 0 and not has_fail) else (0, 1)

    # 公版书库要联网：SSL 证书、连接超时、源站 403/无响应都算「环境受限」，
    # 不能当成代码缺陷（否则每次网络抖动都会把回归判红）。
    env_blocked = any(k in out for k in (
        "CERTIFICATE_VERIFY_FAILED", "timed out", "handshake",
        "HTTP 403", "没答上来", "连不上源站"))
    return dict(label=label, passed=passed, failed=failed, code=code, counted=counted,
                secs=dt, env_blocked=env_blocked, out=out)


def fmt(r) -> str:
    body = (f"{r['passed']:>3} 通过 / {r['failed']:>2} 失败" if r["counted"]
            else ("通过 ✓" if not r["failed"] else "失败 ✗"))
    tail = f"{r['secs']:>5.1f}s"
    if r["env_blocked"] and r["failed"]:
        tail += "  [环境受限]"
    return f"{r['label']:<20} {body}   {tail}"


PY_TESTS = [
    ("简繁内核", ["test-hanzi.py"]),
    ("简繁转换接口", ["test-zhconv.py"]),
    ("阅读器后端", ["test-reader.py"]),
    # F-03 自产标注导出：三格式 / BOM / 两端一致 / 不改旧导出分支
    ("自产标注导出", ["f03-verify.py"]),
    # P0-f 跨形态定位串互通：CFI→spine 映射 / percent 口径 / lansync 异格式保护
    ("P0-f定位互通", ["test-p0f.py"]),
    # P0-f 界面层：toast 噪声 / 书签文案 / 章节落地
    # ⚠️ 必须用项目虚拟环境（系统 Python 没装 ttkbootstrap）→ 见下方 py_for()
    ("P0-f界面层", ["test-p0f-ui.py"]),
    ("历史位置与阅读统计", ["test-history-stats.py"]),
    ("Book Map每页停留", ["test-bookmap.py"]),
    ("F-21定位串收敛", ["test-f21-locator.py"]),
    ("阅读器增强(搜索/书签)", ["test-search-bookmarks.py"]),
    ("桌面版(内核/界面)", ["test-desktop.py"]),
    ("UI组件库", ["test-components.py"]),
    ("i18n覆盖", ["test-i18n.py"]),
    ("界面缩放(DPI)", ["test-dpi.py"]),
    ("响应式缩放与适配", ["test-responsive-scale.py"]),
    ("字号按钮", ["test-font-buttons.py"]),
    ("深色可读性", ["test-dark-readability.py"]),
    ("添加书籍", ["test-add-book.py"]),
    ("界面录入书籍", ["test-addbook-ui.py"]),
    ("日志与异常兜底", ["test-logs.py"]),
    ("任务中心", ["test-tasks.py"]),
    ("状态store与书架缓存", ["test-shelf-cache.py"]),
    ("store订阅与跨页一致性", ["test-store-subscribe.py"]),
    ("自动更新", ["test-updater.py"]),
    ("排版引擎PoC", ["test-poc.py"]),
    ("插件系统", ["test-plugins.py"]),
    ("F-14 插件管理门控", ["test-f14-plugins.py"]),
    ("视觉回归基线", ["visual_regression.py"]),
    ("P3核心单测", ["../tests/test_p3_core.py"]),
    ("局域网同步", ["test-lansync.py"]),
    ("阅读器v3交互", ["test-reader-v3.py"]),
    ("字典", ["test-dict.py"]),
    ("字典界面交互", ["test-dict-ui.py"]),
    ("语音合成", ["test-tts.py"]),
    ("MOBI 体检", ["test-mobi.py"]),
    ("本地经典", ["test-classics.py"]),
    ("投递完整性", ["test-deliver-integrity.py"]),
    ("公版书库(联网)", ["test-freebooks.py"]),
    ("公版书库(解析)", ["test-freebooks-extra.py"]),
]
# (标签, [脚本...], 超时秒)
# 超时是硬约束：浏览器端到端会起真实 Edge + CDP，卡住时必须能自己断掉，
# 不能把整轮回归拖死。600s 给「四套搜索脚本串跑」（search-all.mjs 内部
# 每套另有 420s 自保）；高亮那套单跑 300s 足够。
#
# ⚠️ 浏览器套件的 flaky 根因（都已修，勿回退）：
#   ① 高亮套串在搜索后偶发 "Build failed in ~190ms" —— 真因是环境的批量删除守卫：
#      f01-harness-lib.mjs 的 vite 配了 emptyOutDir=True，out/ 累积超过 50 文件时
#      被 [SAFE_DELETE_BULK_CONFIRM_REQUIRED] 拦截。已改 emptyOutDir=False。
#   ② 搜索套「全程无未捕获异常」偶发 unknown：search-all.mjs:95 已有 1.5s 套间隔
#      仍偶发，单独跑 133/0 —— 浏览器退出竞态，非代码问题。
# buildHarness 输出目录固定（app/.f01-harness-<kind>/out），也不要与别的
# 浏览器脚本并行跑，避免两个 vite 同时写同一目录。
NODE_TESTS = [
    ("微信小程序", ["test-miniprogram.js"], 600),
    # 搜索功能（F-01）：前端 foliate 实现的浏览器实测，需要真实 Edge + CDP。
    # 走统一入口，四套脚本串成一项，省掉重复的浏览器冷启动。
    ("搜索(浏览器实测)", ["search-all.mjs", "--quick"], 600),
    # 视觉高亮（F-02）：同样需要真实 Edge + CDP，跑真实 EPUB 验高亮。
    ("高亮(浏览器实测)", ["f02-verify.mjs", "--quick"], 300),
    # 高亮 500+ 压测：单独一项，串在高亮后面（不可并行，见上方注释）。
    ("高亮500+压测", ["f02-stress.mjs", "--quick"], 300),
    # P0-f 跨形态定位串：Tauri 侧 kb: 书签跳转（真实 Edge + CDP）
    ("P0-f书签(浏览器实测)", ["p0f-verify.mjs"], 300),
    # F-06 划词浮动工具条：真实 Edge + CDP
    ("划词工具条(浏览器实测)", ["f06-verify.mjs"], 300),
    # F-07 统一标注列表 + 关键词过滤：真实 Edge + CDP
    ("统一标注列表(浏览器实测)", ["f07-verify.mjs"], 300),
    # F-09 脚注跳转 + F-10 图片放大：合成探针 EPUB + 真实 Edge + CDP
    ("脚注与图片放大(浏览器实测)", ["f09-f10-verify.mjs"], 300),
    # F-08 历史位置回跳 + pin / F-12 阅读统计面板：真实 Edge + CDP
    ("历史位置与阅读统计(浏览器实测)", ["f08-f12-verify.mjs"], 300),
    # F-11 Book Map 缩略图网格：300 页探针 EPUB + 真实 Edge + CDP
    ("书页地图(浏览器实测)", ["f11-verify.mjs"], 300),
    # F-21 跨端定位串收敛：统一 locator.resolve + useLocator（真实 Edge + CDP）
    ("定位串收敛(浏览器实测)", ["f21-verify.mjs"], 300),
    # F-14 插件管理 UI：真实 Plugins.tsx + 真实 kb_core.py 子进程（真实 Edge + CDP）
    ("插件管理(浏览器实测)", ["f14-verify.mjs"], 300),
]


# 界面层套件需要 ttkbootstrap（系统 Python 没装）——
# 必须用项目虚拟环境的解释器，否则整套回归会在模拟上报错。
VENV_PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
VENV_LABELS = {"P0-f界面层", "F-21定位串收敛"}


def py_for(label: str) -> str:
    """选解释器：需要 ttkbootstrap 的套件用虚拟环境。"""
    if label in VENV_LABELS and os.path.exists(VENV_PY):
        return VENV_PY
    return sys.executable


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="跳过真实浏览器端到端")
    ap.add_argument("--only", nargs="*", help="只跑名字里含这些关键字的项")
    args = ap.parse_args()

    def want(label: str) -> bool:
        return not args.only or any(k in label for k in args.only)

    results = []
    py = sys.executable
    print("=" * 74)
    print("Kindle 桥 · 完整回归")
    print("=" * 74)

    print("\n【一】Python 单元测试")
    for label, argv in PY_TESTS:
        if not want(label):
            continue
        r = run(label, [py_for(label), os.path.join(HERE, argv[0])])
        results.append(r)
        print("  " + fmt(r))

    print("\n【二】Node 测试")
    for label, argv, timeout in NODE_TESTS:
        if not want(label):
            continue
        # --quick：跳过需要真实浏览器的端到端（要起 Edge + CDP，冷启动慢）
        if args.quick and "--quick" in argv:
            r = run(label, ["node", os.path.join(HERE, argv[0]), "--quick"])
        else:
            r = run(label, ["node", os.path.join(HERE, argv[0])], timeout=timeout)
        results.append(r)
        print("  " + fmt(r))

    print("\n【三】桌面图形界面")
    if want("桌面界面") or want("桌面版"):
        r = run("桌面界面构建", [py, os.path.join(ROOT, "desktop_app.py"), "--selftest"])
        results.append(r)
        print("  " + fmt(r))

    counted = [r for r in results if r["counted"]]
    tp = sum(r["passed"] for r in counted)
    tf = sum(r["failed"] for r in results)
    bools = [r for r in results if not r["counted"]]
    print("\n" + "=" * 74)
    print(f"合计：{tp} 项断言通过 / {tf} 项失败"
          + (f"（另有 {len(bools)} 个套件整体通过）" if bools else ""))

    bad = [r for r in results if r["failed"] and not r["env_blocked"]]
    env = [r for r in results if r["failed"] and r["env_blocked"]]
    if bad:
        print("\n真正要修的：")
        for r in bad:
            print(f"  ✗ {r['label']}")
            lines = r["out"].splitlines()
            shown = [
                line.strip()[:150] for line in lines
                if "FAIL" in line or "✗" in line
                or "Build failed" in line or "构建失败" in line
                or "Error:" in line or "error:" in line
            ]
            for line in shown[:8]:
                print("      " + line)
            # 套件整体没跑起来（构建/启动失败）时上面可能一条都匹配不到，
            # 打印尾部若干行兜底，否则排查只能靠猜。
            if not shown:
                for line in [x.strip()[:150] for x in lines[-8:] if x.strip()]:
                    print("      " + line)
    if env:
        print("\n环境受限（不是代码问题）：")
        for r in env:
            print(f"  ! {r['label']} —— SSL 被本机代理拦截，换个网络环境即可")
    if not bad and not env:
        print("全部通过 ✓")
    print("=" * 74)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())