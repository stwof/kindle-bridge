# -*- coding: utf-8 -*-
"""跨页面状态 store 与书架快照缓存。

为什么需要
----------
10 个页面各自在 ``on_show()`` 里重新扫盘：书架要逐本解 OPF、还要扫一次 Kindle
设备目录。来回切页时会反复做同样的活，书越多越明显。

做法
----
* ``Store``：线程安全的内存 KV，带版本号、TTL 与订阅。页面只读快照，
  写入口统一走 ``set`` / ``invalidate``，避免各处自己维护「要不要重新扫」。
* ``ShelfStore``：把「书架列表」当成一份可失效的快照 —— 命中时直接返回，
  失效后才真的调 ``scan_shelf``；配合 ``kindle.reader`` 的元信息缓存，
  冷启动后第二次扫描基本只剩 stat。
* 任何会改变书库的操作（导入 / 删除 / 转换 / 下载完成）都调 ``invalidate``，
  不需要猜 TTL。
"""
from __future__ import annotations

import threading
import time

from kindle import reader as reader_mod


class Store:
    """极简可观察 KV：版本号用于「变了才刷新」，TTL 用于兜底过期。"""

    def __init__(self) -> None:
        self._data: dict = {}
        self._version: dict[str, int] = {}
        self._at: dict[str, float] = {}
        self._lock = threading.RLock()
        self._subs: dict[str, list] = {}
        self.hits = 0
        self.misses = 0

    # --- 基础读写 ---
    def get(self, key: str, default=None):
        with self._lock:
            return self._data.get(key, default)

    def set(self, key: str, value) -> int:
        with self._lock:
            self._data[key] = value
            self._at[key] = time.monotonic()
            self._version[key] = self._version.get(key, 0) + 1
            version = self._version[key]
            subs = list(self._subs.get(key, ()))
        for fn in subs:
            try:
                fn(key, value)
            except Exception:  # noqa: BLE001 - 订阅者异常不能污染写入口
                pass
        return version

    def version(self, key: str) -> int:
        with self._lock:
            return self._version.get(key, 0)

    def age(self, key: str) -> float:
        with self._lock:
            at = self._at.get(key)
        return float("inf") if at is None else time.monotonic() - at

    def invalidate(self, key: str) -> None:
        with self._lock:
            self._data.pop(key, None)
            self._at.pop(key, None)
            self._version[key] = self._version.get(key, 0) + 1
            subs = list(self._subs.get(key, ()))
        # 失效也要通知订阅者：书库变更走的是 invalidate（不是 set），
        # 若这里不广播，UI 就只能等下一次 on_show + TTL 过期才刷新。
        # 约定：value=None 表示「缓存已失效，请重新拉取」。
        for fn in subs:
            try:
                fn(key, None)
            except Exception:  # noqa: BLE001 - 订阅者异常不能污染写入口
                pass

    def subscribe(self, key: str, fn) -> None:
        with self._lock:
            self._subs.setdefault(key, []).append(fn)

    # --- 带 TTL 的记忆化 ---
    def memo(self, key: str, loader, ttl: float = 10.0, force: bool = False):
        """命中缓存直接返回；过期或 ``force`` 时调 loader 重算并发布。"""
        with self._lock:
            has = key in self._data
            fresh = has and (time.monotonic() - self._at.get(key, 0.0)) < ttl
            if has and fresh and not force:
                self.hits += 1
                return self._data[key]
        self.misses += 1
        value = loader()
        self.set(key, value)
        return value

    def stats(self) -> dict:
        with self._lock:
            return {"keys": len(self._data), "hits": self.hits,
                    "misses": self.misses}


class ShelfStore:
    """书架快照：默认 10 秒内复用，任何书库变更都应显式 ``invalidate``。"""

    KEY = "shelf"

    def __init__(self, store: Store | None = None, ttl: float = 10.0) -> None:
        self.store = store or Store()
        self.ttl = ttl
        self.loads = 0

    def get(self, force: bool = False) -> list[dict]:
        def load():
            self.loads += 1
            return reader_mod.scan_shelf()

        data = self.store.memo(self.KEY, load, ttl=self.ttl, force=force)
        return list(data or [])

    def invalidate(self) -> None:
        self.store.invalidate(self.KEY)

    def stats(self) -> dict:
        return {"loads": self.loads, "ttl": self.ttl, **self.store.stats()}


_store = Store()
_shelf = ShelfStore(_store)


def store() -> Store:
    return _store


def shelf_store() -> ShelfStore:
    return _shelf


def invalidate_shelf() -> None:
    _shelf.invalidate()
