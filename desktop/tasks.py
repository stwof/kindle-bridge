# -*- coding: utf-8 -*-
"""后台任务中心：队列、进度、取消与历史。

替换原来「禁用按钮防重入」的做法：同一类任务重复提交时复用正在跑的那一个，
用户可以在任务中心看到进度、取消任务、回看历史。

设计要点
--------
* **守护线程池**：固定 3 个 worker（daemon），批量导入几十本书也不会开几百个线程，
  而且永远不会阻塞窗口关闭。``concurrent.futures`` 的线程是 non-daemon，
  用它退出时可能卡住进程，这里自己写一个极小的队列池。
* **协作式取消**：``cancel()`` 设置 ``cancelled`` 标志并调用可选的取消钩子；
  下载 / 转换这类外部流程由调用方传钩子（如 ``svc.free_cancel``），
  内部循环任务用 ``task.cancelled`` 自己判断何时退出。
* **不碰 Tk**：模块本身零界面依赖，界面按 ``seq`` 轮询刷新，天然线程安全。
"""
from __future__ import annotations

import inspect
import json
import os
import queue
import threading
import time
import uuid

from desktop import logs

ACTIVE = ("queued", "running")
FINAL = ("done", "failed", "cancelled", "interrupted")


class Task:
    """一个后台任务的可观察状态。字段读写都在 TaskCenter 的锁内完成。"""

    __slots__ = ("id", "kind", "title", "history", "dedupe", "status",
                 "progress", "message", "error", "result", "created",
                 "started", "ended", "cancelled", "canceller", "_meta", "_center")

    def __init__(self, kind: str, title: str, history: bool = True,
                 dedupe: str = "", canceller=None, center=None):
        self.id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.title = title
        self.history = history
        self.dedupe = dedupe
        self.status = "queued"
        self.progress = 0.0
        self.message = ""
        self.error = ""
        self.result = None
        self.created = time.time()
        self.started = 0.0
        self.ended = 0.0
        self.cancelled = False
        self.canceller = canceller
        self._meta: dict = {}
        self._center = center

    # --- 只读辅助 ---
    @property
    def active(self) -> bool:
        return self.status in ACTIVE

    def update(self, progress: float = None, message: str = None) -> None:
        """worker 里直接 ``task.update(0.4, "解析中")``，不用自己记 center。"""
        center = self._center
        if center is None:  # 脱离 center 的孤任务（多见于测试）就地写
            if progress is not None:
                self.progress = min(1.0, max(0.0, float(progress)))
            if message is not None:
                self.message = str(message)
            return
        center.update(self.id, progress, message)

    def duration(self) -> float:
        if not self.started:
            return 0.0
        end = self.ended or time.time()
        return max(0.0, end - self.started)

    def as_dict(self) -> dict:
        return {
            "id": self.id, "kind": self.kind, "title": self.title,
            "status": self.status, "progress": round(self.progress, 4),
            "message": self.message, "error": self.error,
            "created": self.created, "started": self.started, "ended": self.ended,
        }

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<Task {self.kind} {self.status} {self.progress:.0%} {self.title}>"


class TaskCenter:
    """任务队列 + 状态表 + 历史落盘。"""

    def __init__(self, path: str = "", workers: int = 3, history_limit: int = 50):
        self.path = path or _default_path()
        self.workers = max(1, int(workers))
        self.history_limit = max(1, int(history_limit))
        self.seq = 0
        self._lock = threading.RLock()
        self._tasks: dict[str, Task] = {}
        self._order: list[str] = []
        self._funcs: dict[str, tuple] = {}
        self._queue: queue.Queue = queue.Queue()
        self._threads: list[threading.Thread] = []
        self._listeners: list = []
        self._closed = False
        self._load_history()

    # ------------------------------------------------------------------ 提交
    def submit(self, kind: str, title: str, fn, *, on_done=None, on_error=None,
               cancel=None, history: bool = True, dedupe: str = "") -> Task:
        """把 ``fn`` 丢进队列；``dedupe`` 命中在跑的同名任务时直接复用它。"""
        with self._lock:
            if dedupe:
                for tid in self._order:
                    t = self._tasks.get(tid)
                    if t and t.dedupe == dedupe and t.active:
                        return t
            task = Task(kind, title, history=history, dedupe=dedupe,
                        canceller=cancel, center=self)
            self._tasks[task.id] = task
            self._order.insert(0, task.id)
            # 兼容两种签名：fn() 与 fn(task)（后者能自己报进度 / 判断取消）
            self._funcs[task.id] = (fn, _arity(fn), on_done, on_error)
            self._bump()
        self._ensure_workers()
        self._queue.put(task.id)
        return task

    def _ensure_workers(self) -> None:
        with self._lock:
            if self._threads:
                return
            for i in range(self.workers):
                th = threading.Thread(target=self._worker, name=f"kb-task-{i}",
                                      daemon=True)
                th.start()
                self._threads.append(th)

    def _worker(self) -> None:
        while True:
            tid = self._queue.get()
            if tid is None:
                return
            with self._lock:
                task = self._tasks.get(tid)
                fn, arity, on_done, on_error = self._funcs.get(tid, (None, 0, None, None))
                if task is None or fn is None:
                    continue
                if task.cancelled:  # 排队期间就被取消，直接跳过
                    task.status, task.ended = "cancelled", time.time()
                    self._funcs.pop(tid, None)
                    self._bump()
                    continue
                task.status, task.started = "running", time.time()
                self._bump()
            result = None
            error = None
            try:
                result = fn(task) if arity >= 1 else fn()
            except Exception as ex:  # noqa: BLE001 - 业务异常统一转成失败态
                error = ex
                logs.log_exception(f"任务失败：{task.title}", ex, "task")
            with self._lock:
                if task.cancelled:
                    task.status = "cancelled"
                elif error is not None:
                    task.status, task.error = "failed", str(error)
                else:
                    task.status, task.result = "done", result
                    task.progress = 1.0
                task.ended = time.time()
                self._funcs.pop(tid, None)
                # 不写历史的一次性活（绝大多数 run_async）完成后立刻出表，
                # 否则 1.8 秒一次的轮询会把 _order 撑到几千条
                if not task.history:
                    self._tasks.pop(tid, None)
                    try:
                        self._order.remove(tid)
                    except ValueError:
                        pass
                self._bump()
                self._persist()
            # 回调只做纯数据传递；需要改界面时调用方自己 after() 回主线程
            try:
                if error is not None:
                    if on_error:
                        on_error(error)
                elif on_done:
                    on_done(result)
            except Exception as ex:  # noqa: BLE001 - 回调炸了不许拖垮 worker
                logs.log_exception("任务回调失败", ex, "task")

    # ------------------------------------------------------------------ 外部任务
    def track(self, kind: str, title: str, *, dedupe: str = "", progress: float = 0.0,
              message: str = "", cancel=None) -> Task:
        """登记一个「生命周期不归我管」的任务（如公版书下载、有声书导出）。

        这类活在别的模块里跑，任务中心只负责展示与转发取消；
        完成后由调用方 ``finish()``。
        """
        with self._lock:
            if dedupe:
                for tid in self._order:
                    t = self._tasks.get(tid)
                    if t and t.dedupe == dedupe and t.active:
                        return t
            task = Task(kind, title, history=True, dedupe=dedupe,
                        canceller=cancel, center=self)
            task.status = "running"
            task.started = task.created
            task.progress = min(1.0, max(0.0, float(progress)))
            task.message = message
            self._tasks[task.id] = task
            self._order.insert(0, task.id)
            self._bump()
            return task

    def finish(self, tid: str, status: str = "done", message: str = "") -> None:
        with self._lock:
            task = self._tasks.get(tid)
            if task is None or not task.active:
                return
            task.status = status if status in FINAL else "done"
            if task.status == "done":
                task.progress = 1.0
            if message:
                task.message = message
            task.ended = time.time()
            self._bump()
            self._persist()

    # ------------------------------------------------------------------ 状态
    def update(self, tid: str, progress: float = None, message: str = None) -> None:
        """worker 内报进度；progress 取 0~1。"""
        with self._lock:
            task = self._tasks.get(tid)
            if task is None or not task.active:
                return
            if progress is not None:
                task.progress = min(1.0, max(0.0, float(progress)))
            if message is not None:
                task.message = str(message)
            self._bump()

    def get(self, tid: str) -> Task | None:
        with self._lock:
            return self._tasks.get(tid)

    def find(self, dedupe: str) -> Task | None:
        """按去重键找在跑的那个任务（外部任务同步时用）。"""
        if not dedupe:
            return None
        with self._lock:
            for tid in self._order:
                t = self._tasks.get(tid)
                if t is not None and t.dedupe == dedupe and t.active:
                    return t
        return None

    def active(self) -> list[Task]:
        with self._lock:
            return [t for tid in self._order
                    if (t := self._tasks.get(tid)) is not None and t.active]

    def recent(self, limit: int = 12) -> list[Task]:
        with self._lock:
            out = [t for tid in self._order
                   if (t := self._tasks.get(tid)) is not None
                   and not t.active and t.history]
        out.sort(key=lambda t: t.ended or t.created, reverse=True)
        return out[:limit]

    def counts(self) -> dict:
        with self._lock:
            running = sum(1 for t in self._tasks.values() if t.active)
            done = sum(1 for t in self._tasks.values()
                       if not t.active and t.history)
            failed = sum(1 for t in self._tasks.values() if t.status == "failed")
        return {"running": running, "history": done, "failed": failed}

    def cancel(self, tid: str) -> bool:
        with self._lock:
            task = self._tasks.get(tid)
            if task is None or not task.active:
                return False
            task.cancelled = True
            task.status = "cancelled"
            task.ended = time.time()
            if task.canceller:
                hook = task.canceller
            else:
                hook = None
            self._bump()
        if hook is not None:
            try:
                hook()
            except Exception as ex:  # noqa: BLE001 - 取消失败不影响状态置位
                logs.log_exception("取消任务失败", ex, "task")
        self._persist()
        return True

    def clear_history(self) -> int:
        with self._lock:
            removed = [tid for tid in self._order
                       if (t := self._tasks.get(tid)) is not None
                       and not t.active and t.history]
            for tid in removed:
                self._tasks.pop(tid, None)
                self._order.remove(tid)
            self._bump()
        self._persist()
        return len(removed)

    def on_change(self, fn) -> None:
        """注册变更回调（**在 worker 线程里调用**，界面请用轮询）。"""
        self._listeners.append(fn)

    def shutdown(self) -> None:
        self._closed = True
        for _ in self._threads:
            self._queue.put(None)

    # ------------------------------------------------------------------ 内部
    def _bump(self) -> None:
        self.seq += 1
        for fn in list(self._listeners):
            try:
                fn(self)
            except Exception:  # noqa: BLE001 - 监听器异常不能影响任务
                pass

    def _persist(self) -> None:
        if not self.path:
            return
        rows = []
        with self._lock:
            hist = [t for t in self._tasks.values() if t.history]
            hist.sort(key=lambda t: t.ended or t.created, reverse=True)
            rows = [t.as_dict() for t in hist[:self.history_limit]]
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "tasks": rows}, f,
                          ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def _load_history(self) -> None:
        """恢复历史；上次退出时还在跑的任务标成「已中断」。"""
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        rows = data.get("tasks") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            return
        for row in rows[:self.history_limit]:
            if not isinstance(row, dict):
                continue
            task = Task(str(row.get("kind") or "task"),
                        str(row.get("title") or "任务"),
                        history=True, center=self)
            task.id = str(row.get("id") or task.id)
            status = str(row.get("status") or "done")
            task.status = "interrupted" if status in ACTIVE else status
            task.progress = float(row.get("progress") or 0)
            task.message = str(row.get("message") or "")
            task.error = str(row.get("error") or "")
            task.created = float(row.get("created") or time.time())
            task.started = float(row.get("started") or 0)
            task.ended = float(row.get("ended") or task.created)
            if task.status == "interrupted" and not task.message:
                task.message = "上次退出时未完成"
            self._tasks[task.id] = task
            self._order.append(task.id)


def _arity(fn) -> int:
    """fn 接受几个位置参数；签名取不到时按 0 处理（绝大多数调用是零参 lambda）。"""
    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return 0
    return sum(1 for p in params
               if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD))


def _default_path() -> str:
    """延迟导入，避免 tasks ← services ← kindle 的启动期循环依赖。"""
    try:
        from desktop import services as svc
        return os.path.join(svc.DATA_DIR, "bookshelf", "tasks.json")
    except Exception:  # noqa: BLE001 - 拿不到数据目录就不落盘
        return ""
