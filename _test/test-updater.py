# -*- coding: utf-8 -*-
"""自动更新回归：版本比较、清单校验、摘要校验、签名策略、落地待装。"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import updater  # noqa: E402

PASS = 0
FAIL = 0


def chk(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [OK] {msg}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg}")


def write_manifest(path: str, **kw) -> str:
    data = {"version": "9.9.9", "url": "", "sha256": "0" * 64, "size": 0,
            "notes": "测试", "signature": ""}
    data.update(kw)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return path


def main() -> int:
    print("=" * 62)
    print("自动更新（清单 / 摘要 / 签名 / 落地）")
    print("=" * 62)
    td = tempfile.mkdtemp(prefix="kb-upd-")

    # 1) 版本比较
    chk(updater.is_newer("2.4.0", "2.3.9"), "2.4.0 比 2.3.9 新")
    chk(not updater.is_newer("2.3.0", "2.3.0"), "同版本不算更新")
    chk(updater.parse_version("v2.3.10") > updater.parse_version("2.3.9"),
        "按数字比较（2.3.10 > 2.3.9）")
    chk(updater.parse_version("2.4.0-beta.1") < updater.parse_version("2.4.0"),
        "预发布版排在正式版之前")
    with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as f:
        version_file = f.read().strip()
    chk(updater.current_version() == version_file, f"读到本地版本 {version_file}")

    # 2) 未配置更新源
    res = updater.check("")
    chk(res["ok"] and res["configured"] is False and res["available"] is False,
        "未配置更新源时安静返回")

    # 3) 清单校验（本地 file://）
    payload = b"kindle-bridge-update-binary" * 8
    artifact = os.path.join(td, "kb-9.9.9.exe")
    with open(artifact, "wb") as f:
        f.write(payload)
    digest = hashlib.sha256(payload).hexdigest()

    manifest_path = write_manifest(os.path.join(td, "update.json"),
                                  url="file:///" + artifact.replace("\\", "/").lstrip("/"),
                                  sha256=digest, size=len(payload),
                                  version="99.0.0")
    res = updater.check(manifest_path, current="2.3.0")
    chk(res["ok"] and res["available"], "本地清单检测到新版本")
    chk(res["manifest"]["sha256"] == digest, "清单摘要被读到")

    same = updater.check(manifest_path, current="99.0.0")
    chk(same["ok"] and not same["available"], "当前已是最新时不提示更新")

    bad = write_manifest(os.path.join(td, "bad.json"),
                         url="https://example.com/x.exe", sha256="zz")
    res = updater.check(bad)
    chk(not res["ok"] and "sha256" in res["reason"], "非法摘要被拒绝")

    unknown = os.path.join(td, "broken.json")
    open(unknown, "w", encoding="utf-8").write("{not json")
    res = updater.check(unknown)
    chk(not res["ok"], "坏 JSON 返回错误而不是抛异常")

    # 4) 下载 + 摘要校验
    dest = os.path.join(td, "staged")
    manifest = {"version": "99.0.0",
                "url": "file:///" + artifact.replace("\\", "/").lstrip("/"),
                "sha256": digest, "size": len(payload), "notes": "", "signature": ""}
    got = updater.download(manifest, dest)
    chk(got["ok"] and os.path.isfile(got["path"]), "安装包下载到本地")
    chk(updater.sha256_of(got["path"]) == digest, "落盘文件摘要一致")

    tampered = dict(manifest, sha256="a" * 64)
    bad_dl = updater.download(tampered, os.path.join(td, "tampered"))
    chk(not bad_dl["ok"] and "SHA-256" in bad_dl["error"], "摘要不符的包被拒绝")
    leftovers = [n for n in os.listdir(os.path.join(td, "tampered"))
                 if n.endswith(".part")] if os.path.isdir(os.path.join(td, "tampered")) else []
    chk(leftovers == [], "校验失败不留半截文件")

    http_manifest = dict(manifest, url="http://example.com/x.exe")
    chk(not updater.download(http_manifest, dest)["ok"], "拒绝明文 http 下载")

    # 5) 签名策略
    sig = updater.verify_signature(manifest)
    chk(sig["ok"] is None and sig["mode"] == "none", "无签名时标记为未签名")
    staged = updater.stage(dict(manifest, signature="ed25519:" +
                                base64.b64encode(b"fake").decode()),
                           target_exe=os.path.join(td, "kindle-bridge.exe"),
                           dest_dir=os.path.join(td, "signed"),
                           require_signature=True)
    chk(not staged["ok"] and "签名" in staged["error"], "要求签名但验不过时拒绝")

    # 6) 落地待装：只生成脚本，不执行
    target_exe = os.path.join(td, "kindle-bridge.exe")
    out = updater.stage(manifest, target_exe=target_exe,
                        dest_dir=os.path.join(td, "stage2"))
    chk(out["ok"] and os.path.isfile(out["script"]), "生成替换脚本")
    script = open(out["script"], encoding="utf-8").read()
    chk(target_exe in script and out["artifact"] in script, "脚本包含新旧程序路径")
    chk(out["version"] == "99.0.0" and out["signature"]["ok"] is None,
        "落地结果记录版本与签名状态")
    chk(not os.path.exists(target_exe), "没有直接覆盖目标程序（留待用户执行）")

    print(f"结果：{PASS} 通过 / {FAIL} 失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
