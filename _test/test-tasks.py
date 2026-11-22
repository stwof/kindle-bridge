# -*- coding: utf-8 -*-
"""任务中心回归：提交 / 进度 / 取消 / 去重 / 历史落盘 / 中断恢复。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop.tasks import TaskCenter  # noqa: E402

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


def wait_for(fn, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.02)
    return False


def main() -> int:
    print("=" * 62)
    print("任务中心（队列 / 进度 / 取消 / 历史）")
    print("=" * 62)
    td = tempfile.mkdtemp(prefix="kb-tasks-")
    path = os.path.join(td, "tasks.json")
    center = TaskCenter(path=path, workers=2)

    # 1) 零参任务 + 回调
    done_box = {}
    t1 = center.submit("ui", "读取书架", lambda: [1, 2, 3],
                       on_done=lambda r: done_box.setdefault("r", r), history=False)
    chk(wait_for(lambda: t1.status == "done"), "零参任务执行完成")
    chk(t1.result == [1, 2, 3], "任务结果可取回")
    chk(wait_for(lambda: done_box.get("r") == [1, 2, 3]), "完成回调被调用")
    chk(t1.history is False and center.recent() == [], "history=False 不写历史")
    chk(wait_for(lambda: center.get(t1.id) is None), "一次性任务完成后出表（防泄漏）")

    # 2) 带 task 参数（报进度）
    def paced(task):
        for i in range(1, 5):
            task.update(i / 4, f"第 {i} 步")
            time.sleep(0.02)
        return "ok"

    t2 = center.submit("convert", "转换 4 个文件", paced)
    chk(wait_for(lambda: t2.status == "done"), "报进度任务执行完成")
    chk(abs(t2.progress - 1.0) < 1e-6, "完成后进度归 1")

    # 3) 去重：同 key 在跑时复用
    gate = threading.Event()
    slow = center.submit("download", "下载 A", lambda: gate.wait(3), dedupe="dl:a")
    same = center.submit("download", "下载 A", lambda: None, dedupe="dl:a")
    chk(same.id == slow.id, "同 dedupe 复用正在跑的任务")
    other = center.submit("download", "下载 B", lambda: None, dedupe="dl:b")
    chk(other.id != slow.id, "不同 dedupe 各自建任务")

    # 4) 取消运行中的任务（协作式 + 取消钩子）
    hook = {"called": False}

    def canceller():
        hook["called"] = True

    def loop(task):
        while not task.cancelled:
            time.sleep(0.01)
        return "stopped"

    t3 = center.submit("audiobook", "整本有声书", loop, cancel=canceller)
    chk(wait_for(lambda: t3.status == "running"), "任务进入运行态")
    chk(center.cancel(t3.id), "运行中任务可取消")
    chk(hook["called"], "取消钩子被调用")
    chk(wait_for(lambda: t3.status == "cancelled"), "状态置为已取消")
    chk(not center.cancel(t3.id), "已结束的任务不能重复取消")

    gate.set()
    wait_for(lambda: slow.status != "running", 3)

    # 5) 失败态与错误信息
    def boom():
        raise ValueError("boom-task")

    t4 = center.submit("convert", "会失败的任务", boom,
                       on_error=lambda e: None)
    chk(wait_for(lambda: t4.status == "failed"), "异常任务标记为失败")
    chk("boom-task" in t4.error, "失败原因写进任务")

    # 6) 外部任务（track/finish）
    t5 = center.track("download", "下载《示例》", dedupe="ext:1",
                      progress=0.4, message="下载中 4/10")
    chk(t5.status == "running" and abs(t5.progress - 0.4) < 1e-6, "外部任务可登记进度")
    dup = center.track("download", "下载《示例》", dedupe="ext:1")
    chk(dup.id == t5.id, "外部任务去重命中")
    center.update(t5.id, progress=0.8, message="下载中 8/10")
    chk(abs(t5.progress - 0.8) < 1e-6, "外部任务进度可更新")
    center.finish(t5.id, "done", "完成")
    chk(t5.status == "done" and t5.progress == 1.0, "外部任务可收尾")

    counts = center.counts()
    chk(counts["running"] == 0, f"没有遗留运行中任务（{counts}）")
    chk(counts["history"] >= 3, f"历史计数正确（{counts}）")

    # 7) 历史落盘 + 重新载入
    center._persist()
    data = json.load(open(path, encoding="utf-8"))
    chk(isinstance(data.get("tasks"), list) and data["tasks"], "历史写入 tasks.json")
    chk(any(x["title"] == "转换 4 个文件" for x in data["tasks"]), "完成任务出现在历史里")
    chk(all(x["status"] not in ("running", "queued") for x in data["tasks"]),
        "落盘的历史不含运行中状态")

    center.shutdown()
    again = TaskCenter(path=path, workers=1)
    chk(any(t.title == "转换 4 个文件" for t in again.recent()), "重启后历史可恢复")

    # 8) 上次退出时还在跑 → 标记中断
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "tasks": [
            {"id": "old1", "kind": "download", "title": "上次的任务",
             "status": "running", "progress": 0.3, "created": time.time()}
        ]}, f, ensure_ascii=False)
    restarted = TaskCenter(path=path, workers=1)
    task = restarted.recent()[0]
    chk(task.status == "interrupted", "运行中残留标记为已中断")
    chk("上次退出时未完成" in task.message, "中断任务带说明")

    # 9) 清空历史
    n = restarted.clear_history()
    chk(n >= 1 and restarted.recent() == [], "清空历史生效")
    chk(json.load(open(path, encoding="utf-8"))["tasks"] == [], "清空后文件同步")
    restarted.shutdown()

    print(f"结果：{PASS} 通过 / {FAIL} 失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
