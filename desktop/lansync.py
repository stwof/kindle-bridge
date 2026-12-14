# -*- coding: utf-8 -*-
"""局域网阅读进度同步（P3-15）—— 零云、默认关闭、进程退出即停。

默认状态下桌面版不监听任何端口，守住「零后台服务」定位。只有用户在
「使用说明 → 局域网同步」里主动点开启，才起一个绑在 0.0.0.0 的临时 HTTP
服务；对端用 ``http://局域网IP:端口`` 直连，不经过任何外部服务器。

协议（JSON）::

    GET  /health         -> {"ok":true,"device":...,"port":...}
    GET  /api/progress   -> {"ok":true,"data":{<书key>:{percent,cfi,chapter,at}}}
    POST /api/progress   <- {"data":{...}} -> {"ok":true,"data":<合并结果>}

可选 PIN 走 ``X-PIN`` 请求头，用 hmac.compare_digest 校验。
冲突处理：逐本按 ``at``（Unix 秒）取新，LWW；相同时间本地优先。
跨端格式例外：本地与远端的定位串格式不同（Tauri 版的 ``epubcfi(...)`` 与
桌面版的 ``kb:...``）时保留本地那份定位串，否则两端会互相覆盖对方的进度。
"""
from __future__ import annotations

import hmac
import json
import os
import socket
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 1024 * 1024
DISCOVERY_PORT = 45800
DISCOVERY_MAGIC = "KB-LANSYNC"

# 局域网请求绝不能走系统代理：很多环境的 HTTP_PROXY 会把 127.0.0.1 也劫持掉。
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def progress_path() -> str:
    """沿用阅读器的进度文件，不动既有数据格式。"""
    from kindle import reader
    return reader.PROGRESS_PATH


def _read_json(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: str, data: dict) -> bool:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def _as_entry(value) -> dict:
    """旧进度里可能直接存数字，统一成带 at 的字典。"""
    if isinstance(value, dict):
        return dict(value)
    return {"percent": value, "at": 0}


def _cfi_kind(cfi) -> str:
    """定位串的「格式」：epubcfi(...) / kb:... / 空 / 其他。

    判据只看串本身，不问「我是哪个端」—— 两端都要能认出对方的格式，
    否则一端的写入会持续把另一端的定位串覆盖掉（P0-f）。
    """
    s = str(cfi or "").strip()
    if not s:
        return ""
    if s.startswith("epubcfi("):
        return "cfi"
    if s.startswith("kb:"):
        return "kb"
    return "other"


def merge_progress(local: dict | None, remote: dict | None) -> tuple[dict, int]:
    """逐本按 at 取新；返回 (合并结果, 远端胜出条数)，不修改入参。

    跨端格式保护：本地与远端的定位串格式不同（一个 epubcfi(...)、一个 kb:...）
    时，**保留本地的定位串**，只让 percent/chapter/at 按 LWW 取新。
    同格式时保持原有 LWW 行为。远端只带百分比、没带定位串时，
    本地的定位串也不会被洗掉。
    """
    left, right = local or {}, remote or {}
    result: dict = {}
    wins = 0
    for key in sorted(set(left) | set(right)):
        if key not in right:
            result[key] = _as_entry(left[key])
            continue
        if key not in left:
            result[key] = _as_entry(right[key])
            wins += 1
            continue
        lv, rv = _as_entry(left[key]), _as_entry(right[key])
        # at 相同视为本地优先：避免两台机器同一秒写入时来回抖动
        if float(rv.get("at") or 0) > float(lv.get("at") or 0):
            merged = dict(rv)
            lk, rk = _cfi_kind(lv.get("cfi")), _cfi_kind(rv.get("cfi"))
            if lk and rk and lk != rk:
                # 两套格式互相覆盖 = 两端互相把对方的位置弄丢
                merged["cfi"] = lv.get("cfi")
            elif lk and not rk:
                # 远端没带定位串（只有百分比）→ 本地的不能被洗掉
                merged["cfi"] = lv.get("cfi")
            result[key] = merged
            wins += 1
        else:
            result[key] = lv
    return result, wins


def local_ips() -> list[str]:
    """给出对端能用的局域网地址；拿不到时退回回环地址。"""
    ips: list[str] = []
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("192.0.2.1", 80))        # 不实际发包，只让系统选出口网卡
        ips.append(sock.getsockname()[0])
        sock.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except OSError:
        pass
    return ips or ["127.0.0.1"]


class SyncServer:
    """一台设备一个实例；start 后守护线程运行，stop 立即释放端口。"""

    def __init__(self, path: str | None = None, pin: str = "", device: str = "",
                 port: int = 0):
        self.path = path or progress_path()
        self.pin = str(pin or "")
        self.device = device or socket.gethostname()
        self.port = int(port or 0)
        self._httpd = None
        self._thread = None
        self._discovery = None

    def info(self) -> dict:
        return {"running": self._httpd is not None, "port": self.port,
                "device": self.device, "addresses": local_ips(),
                "pin_protected": bool(self.pin)}

    def start(self) -> dict:
        if self._httpd is not None:
            return self.info()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "KindleBridge-LanSync/1"

            def log_message(self, _fmt, *_args):
                pass                              # 局域网探测别刷控制台

            def _send(self, code: int, payload: dict) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _authorized(self) -> bool:
                if not outer.pin:
                    return True
                return hmac.compare_digest(self.headers.get("X-PIN", ""), outer.pin)

            def do_GET(self) -> None:
                route = self.path.split("?", 1)[0]
                if route == "/health":
                    self._send(200, {"ok": True, "device": outer.device,
                                     "port": self.server.server_address[1]})
                    return
                if not self._authorized():
                    self._send(401, {"ok": False, "error": "PIN 校验失败"})
                    return
                if route == "/api/progress":
                    self._send(200, {"ok": True, "data": _read_json(outer.path)})
                else:
                    self._send(404, {"ok": False, "error": "未找到"})

            def do_POST(self) -> None:
                if not self._authorized():
                    self._send(401, {"ok": False, "error": "PIN 校验失败"})
                    return
                if self.path.split("?", 1)[0] != "/api/progress":
                    self._send(404, {"ok": False, "error": "未找到"})
                    return
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    size = 0
                if size <= 0 or size > MAX_BODY:
                    self._send(413, {"ok": False, "error": "请求体过大"})
                    return
                try:
                    data = json.loads(self.rfile.read(size).decode("utf-8")).get("data")
                except (ValueError, UnicodeDecodeError):
                    self._send(400, {"ok": False, "error": "不是合法 JSON"})
                    return
                if not isinstance(data, dict):
                    self._send(400, {"ok": False, "error": "data 必须是对象"})
                    return
                merged, wins = merge_progress(_read_json(outer.path), data)
                ok = _write_json(outer.path, merged)
                self._send(200 if ok else 500,
                           {"ok": ok, "data": merged, "remote_wins": wins})

        self._httpd = ThreadingHTTPServer(("0.0.0.0", self.port), Handler)
        self._httpd.daemon_threads = True
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever,
                                        daemon=True, name="lansync-http")
        self._thread.start()
        self._discovery = threading.Thread(target=self._answer_discovery,
                                           daemon=True, name="lansync-udp")
        self._discovery.start()
        return self.info()

    def _answer_discovery(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("", DISCOVERY_PORT))
        except OSError:
            sock.close()
            return                                # 发现端口被占不影响主服务
        try:
            while self._httpd is not None:
                try:
                    msg, addr = sock.recvfrom(256)
                except OSError:
                    break
                if msg.decode("utf-8", "replace").startswith(DISCOVERY_MAGIC):
                    reply = f"{DISCOVERY_MAGIC}|{self.device}|{self.port}".encode("utf-8")
                    try:
                        sock.sendto(reply, addr)
                    except OSError:
                        pass
        finally:
            sock.close()

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        self._thread = None
        self._discovery = None


def _request(url: str, method: str = "GET", payload: dict | None = None,
             pin: str = "", timeout: float = 3.0) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    if pin:
        req.add_header("X-PIN", pin)
    with _OPENER.open(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def probe(base_url: str, pin: str = "", timeout: float = 3.0) -> dict:
    """连通性探测：传 http://IP:PORT 即可。"""
    return _request(base_url.rstrip("/") + "/health", pin=pin, timeout=timeout)


def pull(base_url: str, pin: str = "", timeout: float = 3.0) -> dict:
    answer = _request(base_url.rstrip("/") + "/api/progress", pin=pin, timeout=timeout)
    return answer.get("data") or {}


def push(base_url: str, data: dict, pin: str = "", timeout: float = 3.0) -> dict:
    return _request(base_url.rstrip("/") + "/api/progress", "POST",
                    {"data": data}, pin=pin, timeout=timeout)


def sync_once(base_url: str, path: str | None = None, pin: str = "",
              timeout: float = 3.0) -> dict:
    """拉 → 合并写回本地 → 把合并结果推给对端，一次完成双向同步。"""
    target = path or progress_path()
    remote = pull(base_url, pin, timeout)
    merged, wins = merge_progress(_read_json(target), remote)
    if not _write_json(target, merged):
        return {"ok": False, "error": "本地进度写不进去"}
    answer = push(base_url, merged, pin, timeout)
    return {"ok": bool(answer.get("ok")), "changed": wins,
            "count": len(merged), "peer": answer}


def discover(timeout: float = 2.0) -> list[dict]:
    """UDP 广播发现同一局域网里开着同步的对端；失败返回空列表。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(timeout)
    found: list[dict] = []
    try:
        sock.sendto(DISCOVERY_MAGIC.encode("utf-8"), ("255.255.255.255", DISCOVERY_PORT))
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                msg, addr = sock.recvfrom(256)
            except socket.timeout:
                break
            text = msg.decode("utf-8", "replace")
            if not text.startswith(DISCOVERY_MAGIC + "|"):
                continue
            _, device, port = text.split("|", 2)
            found.append({"device": device, "url": f"http://{addr[0]}:{port}"})
    except OSError:
        pass
    finally:
        sock.close()
    return found
