# -*- coding: utf-8 -*-
"""自动更新：清单校验 → 下载 → SHA-256 校验 → （可选）签名校验 → 落地待装。

设计原则（和「零云、本地优先」一致）
----------------------------------
* 只认 **HTTPS / file** 两种来源；清单必须是 JSON，字段缺失直接拒绝；
* **SHA-256 是硬门槛**：摘要不符的包一律不落地，也不留半截文件；
* 签名是**可选加强**：装了 ``cryptography`` 才能验 Ed25519；没装时若偏好要求签名，
  直接拒绝更新而不是「先装了再说」；
* **绝不自己执行替换**：只生成 ``apply-update.bat``，由用户双击或在退出时运行。
  更新程序被中途打断是最容易把安装目录弄坏的操作，这里不冒这个险。

清单格式（``update.json``）::

    {
      "version": "2.4.0",
      "url": "https://example.com/kindle-bridge-2.4.0.exe",
      "sha256": "<64 位十六进制>",
      "size": 23456789,
      "notes": "本次更新内容…",
      "signature": "ed25519:<base64 签名>"
    }
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import urllib.parse
import urllib.request

ALLOWED_SCHEMES = ("https", "file")


class UpdaterError(Exception):
    """清单或安装包不合法（不是网络错误，重试也没用）。"""


# ---------------------------------------------------------------------------
# 版本
# ---------------------------------------------------------------------------
def current_version() -> str:
    """读 VERSION：源码运行时在仓库根目录，打包后在 exe 同目录 / 资源目录。"""
    import sys

    candidates = [
        os.environ.get("KB_VERSION", ""),
        os.path.join(getattr(sys, "_MEIPASS", ""), "VERSION"),
        os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "VERSION"),
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "VERSION"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read().strip()
                if text:
                    return text
            except OSError:
                continue
    return "0.0.0"


def parse_version(text: str) -> tuple:
    """把 2.3.0 / 2.3.0-beta.1 归一成可比较的元组。"""
    raw = str(text or "").strip().lstrip("vV")
    core, _, tail = raw.partition("-")
    nums = []
    for part in core.replace("_", ".").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    while len(nums) < 3:
        nums.append(0)
    # 带预发布后缀的排在正式版之前：2.4.0-beta < 2.4.0
    return tuple(nums[:3]) + ((0, tail) if tail else (1, ""),)


def is_newer(remote: str, local: str) -> bool:
    return parse_version(remote) > parse_version(local)


# ---------------------------------------------------------------------------
# 清单
# ---------------------------------------------------------------------------
def _scheme_of(source: str) -> str:
    """判定来源协议；``C:\\path`` 这种盘符不算协议（否则会被当成 scheme "c"）。"""
    text = str(source or "").strip()
    match = re.match(r"^([A-Za-z][A-Za-z0-9+.-]*):", text)
    if not match:
        return ""
    scheme = match.group(1).lower()
    return "" if len(scheme) == 1 else scheme


def _read_source(source: str, timeout: float = 15.0) -> bytes:
    scheme = _scheme_of(source)
    if scheme in ("", "file"):
        path = urllib.request.url2pathname(urllib.parse.urlparse(source).path) \
            if scheme == "file" else source
        with open(path, "rb") as f:
            return f.read()
    if scheme not in ALLOWED_SCHEMES:
        raise UpdaterError(f"不支持的更新源协议：{scheme}（只允许 https / file）")
    req = urllib.request.Request(source, headers={"User-Agent": "kindle-bridge-updater"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def parse_manifest(data: dict) -> dict:
    """校验并归一清单；任何缺字段都抛 UpdaterError，交给调用方提示。"""
    if not isinstance(data, dict):
        raise UpdaterError("清单不是 JSON 对象")
    version = str(data.get("version") or "").strip()
    url = str(data.get("url") or "").strip()
    digest = str(data.get("sha256") or "").strip().lower()
    if not version:
        raise UpdaterError("清单缺少 version")
    if not url:
        raise UpdaterError("清单缺少 url")
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise UpdaterError("清单 sha256 非法（需 64 位十六进制）")
    size = data.get("size")
    try:
        size = int(size) if size is not None else 0
    except (TypeError, ValueError):
        raise UpdaterError("清单 size 非法")
    return {"version": version, "url": url, "sha256": digest, "size": size,
            "notes": str(data.get("notes") or ""),
            "signature": str(data.get("signature") or "")}


def check(source: str, current: str = "") -> dict:
    """查有没有新版本。没有配置更新源时返回 configured=False，不报错。"""
    if not str(source or "").strip():
        return {"ok": True, "configured": False, "available": False,
                "current": current or current_version(),
                "reason": "未配置更新源"}
    cur = current or current_version()
    try:
        raw = _read_source(source)
        manifest = parse_manifest(json.loads(raw.decode("utf-8")))
    except UpdaterError as ex:
        return {"ok": False, "configured": True, "available": False,
                "current": cur, "reason": str(ex)}
    except Exception as ex:  # noqa: BLE001 - 网络 / 解析错误都要可读
        return {"ok": False, "configured": True, "available": False,
                "current": cur, "reason": f"{type(ex).__name__}: {ex}"}
    return {"ok": True, "configured": True, "current": cur,
            "available": is_newer(manifest["version"], cur),
            "manifest": manifest, "reason": ""}


# ---------------------------------------------------------------------------
# 下载与校验
# ---------------------------------------------------------------------------
def sha256_of(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_file(path: str, manifest: dict) -> dict:
    if not os.path.isfile(path):
        return {"ok": False, "error": "安装包不存在"}
    actual = sha256_of(path)
    if actual != manifest["sha256"]:
        return {"ok": False, "error": "SHA-256 不匹配", "actual": actual}
    size = os.path.getsize(path)
    if manifest.get("size") and size != manifest["size"]:
        return {"ok": False, "error": f"大小不符（{size} != {manifest['size']}）"}
    return {"ok": True, "sha256": actual, "size": size}


def verify_signature(manifest: dict, public_key_pem: str = "") -> dict:
    """Ed25519 验签。未装 cryptography 时返回 ``ok=None``（表示「没法验」）。"""
    sig = (manifest.get("signature") or "").strip()
    if not sig:
        return {"ok": None, "mode": "none", "reason": "清单未提供签名"}
    pem = (public_key_pem or os.environ.get("KB_UPDATE_PUBKEY", "")).strip()
    if not pem:
        return {"ok": None, "mode": "ed25519", "reason": "未配置公钥"}
    try:
        import base64

        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
    except Exception:  # noqa: BLE001 - 没装 cryptography 属于环境限制
        return {"ok": None, "mode": "ed25519", "reason": "未安装 cryptography，无法验签"}
    body = sig.split(":", 1)[1] if ":" in sig else sig
    payload = _signed_payload(manifest)
    try:
        key = load_pem_public_key(pem.encode("utf-8"))
        if not isinstance(key, Ed25519PublicKey):
            return {"ok": False, "mode": "ed25519", "reason": "公钥类型不是 Ed25519"}
        key.verify(base64.b64decode(body), payload)
        return {"ok": True, "mode": "ed25519", "reason": ""}
    except Exception as ex:  # noqa: BLE001 - 验签失败一律拒绝
        return {"ok": False, "mode": "ed25519", "reason": f"验签失败：{ex}"}


def _signed_payload(manifest: dict) -> bytes:
    """签名覆盖「版本 + 下载地址 + 摘要」，这三项任一被改都验不过。"""
    return "\n".join([manifest["version"], manifest["url"],
                      manifest["sha256"]]).encode("utf-8")


def download(manifest: dict, dest_dir: str, progress=None, timeout: float = 60.0) -> dict:
    """下载到 ``dest_dir``；边下边算摘要，失败不留半截文件。"""
    os.makedirs(dest_dir, exist_ok=True)
    name = os.path.basename(urllib.parse.urlparse(manifest["url"]).path) or "update.bin"
    dest = os.path.join(dest_dir, name)
    tmp = dest + ".part"
    scheme = _scheme_of(manifest["url"])
    try:
        if scheme in ("", "file"):
            src = (urllib.request.url2pathname(urllib.parse.urlparse(manifest["url"]).path)
                   if scheme == "file" else manifest["url"])
            shutil.copyfile(src, tmp)
            if progress:
                progress(1.0)
        elif scheme == "https":
            req = urllib.request.Request(
                manifest["url"], headers={"User-Agent": "kindle-bridge-updater"})
            with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as f:
                total = int(resp.headers.get("Content-Length") or manifest.get("size") or 0)
                got = 0
                while True:
                    chunk = resp.read(1024 * 256)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if progress and total:
                        progress(min(1.0, got / total))
        else:
            return {"ok": False, "error": f"不支持的下载协议：{scheme}"}
        verdict = verify_file(tmp, manifest)
        if not verdict["ok"]:
            os.remove(tmp)
            return {"ok": False, "error": verdict["error"],
                    "actual": verdict.get("actual", "")}
        os.replace(tmp, dest)
        return {"ok": True, "path": dest, "size": os.path.getsize(dest)}
    except Exception as ex:  # noqa: BLE001 - 网络异常返回可读信息
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        return {"ok": False, "error": f"{type(ex).__name__}: {ex}"}


# ---------------------------------------------------------------------------
# 落地待装
# ---------------------------------------------------------------------------
APPLY_SCRIPT = """@echo off
chcp 65001 >nul
rem 由 Kindle Bridge 生成：等旧进程退出后替换主程序并重启。
timeout /t 2 /nobreak >nul
setlocal
set "NEW={new}"
set "OLD={old}"
:retry
move /y "%NEW%" "%OLD%" >nul 2>nul
if errorlevel 1 (
  timeout /t 1 /nobreak >nul
  goto retry
)
start "" "%OLD%"
del "%~f0"
"""


def stage(manifest: dict, target_exe: str, dest_dir: str,
          require_signature: bool = False, public_key_pem: str = "",
          progress=None) -> dict:
    """下载 + 校验 + 生成替换脚本。**不会执行任何东西。**"""
    sig = verify_signature(manifest, public_key_pem)
    if require_signature and sig.get("ok") is not True:
        return {"ok": False, "error": f"要求签名但无法通过：{sig.get('reason') or '未知'}"}
    if sig.get("ok") is False:
        return {"ok": False, "error": f"签名校验失败：{sig.get('reason')}"}

    got = download(manifest, dest_dir, progress=progress)
    if not got.get("ok"):
        return got
    script = os.path.join(dest_dir, "apply-update.bat")
    try:
        with open(script, "w", encoding="utf-8", newline="\r\n") as f:
            f.write(APPLY_SCRIPT.format(new=got["path"], old=target_exe))
    except OSError as ex:
        return {"ok": False, "error": f"无法写入更新脚本：{ex}"}
    return {"ok": True, "artifact": got["path"], "script": script,
            "target": target_exe, "version": manifest["version"],
            "signature": sig, "staged_at": time.time()}
