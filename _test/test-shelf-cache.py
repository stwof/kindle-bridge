# -*- coding: utf-8 -*-
"""状态 store 与书架快照缓存回归：元信息缓存、TTL、失效、订阅。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import services as svc          # noqa: E402
from desktop import store as store_mod       # noqa: E402
from desktop.store import ShelfStore, Store  # noqa: E402
from kindle import reader as reader_mod      # noqa: E402

PASS = 0
FAIL = 0

CONTAINER = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf"
     media-type="application/oebps-package+xml"/></rootfiles></container>"""

OPF = """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">
 <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
   <dc:title>缓存测试书</dc:title><dc:creator>缓存作者</dc:creator>
   <dc:identifier id="id">urn:uuid:cache-test</dc:identifier>
   <dc:language>zh</dc:language>
 </metadata>
 <manifest><item id="c1" href="text/ch1.xhtml" media-type="application/xhtml+xml"/></manifest>
 <spine><itemref idref="c1"/></spine>
</package>"""

CH1 = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>一章</h1><p>正文。</p></body></html>"""


def chk(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [OK] {msg}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg}")


def make_epub(path: str) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml", CONTAINER)
        zf.writestr("OEBPS/content.opf", OPF)
        zf.writestr("OEBPS/text/ch1.xhtml", CH1)


def main() -> int:
    print("=" * 62)
    print("状态 store 与书架快照缓存")
    print("=" * 62)
    td = tempfile.mkdtemp(prefix="kb-cache-")
    book = os.path.join(td, "cache.epub")
    make_epub(book)

    # 1) 元信息缓存：同文件第二次不再解 OPF
    calls = {"n": 0}
    orig_inspect = reader_mod.epub_mod.inspect_epub

    def counting_inspect(path):
        calls["n"] += 1
        return orig_inspect(path)

    old_path = reader_mod.META_CACHE_PATH
    reader_mod.META_CACHE_PATH = os.path.join(td, "meta-cache.json")
    reader_mod._META_CACHE.clear()
    reader_mod._META_LOADED = False
    reader_mod.META_STATS.update({"hit": 0, "miss": 0})
    reader_mod.epub_mod.inspect_epub = counting_inspect
    try:
        first = reader_mod.meta(book)
        chk(first["title"] == "缓存测试书", "首次解析取到书名")
        chk(calls["n"] == 1, "首次解析解了一次 OPF")
        second = reader_mod.meta(book)
        chk(second == first, "第二次命中缓存、结果一致")
        chk(calls["n"] == 1, "命中缓存后不再解 OPF")
        chk(reader_mod.META_STATS["hit"] >= 1, "命中计数递增")

        # 2) 文件变了要重新解析
        future = time.time() + 30
        os.utime(book, (future, future))
        reader_mod.meta(book)
        chk(calls["n"] == 2, "mtime 变化后缓存失效并重解析")

        # 3) 落盘 + 模拟重启（清内存后仍命中）
        reader_mod.save_meta_cache({book})
        cache_file = reader_mod.META_CACHE_PATH
        data = json.load(open(cache_file, encoding="utf-8"))
        chk(bool(data.get("books")), "元信息缓存写入文件")
        reader_mod._META_CACHE.clear()
        reader_mod._META_LOADED = False
        reader_mod.meta(book)
        chk(calls["n"] == 2, "重启后直接吃磁盘缓存")

        # 4) keep 之外的条目被剪掉
        reader_mod._META_CACHE["stale-key"] = {"mtime": 0, "size": 0, "title": "旧书"}
        reader_mod.save_meta_cache({book})
        data = json.load(open(cache_file, encoding="utf-8"))
        chk("stale-key" not in data["books"], "已删除的书从缓存里清理")
    finally:
        reader_mod.epub_mod.inspect_epub = orig_inspect
        reader_mod.META_CACHE_PATH = old_path
        reader_mod._META_CACHE.clear()
        reader_mod._META_LOADED = False

    # 5) 通用 Store：版本号 / 订阅 / 失效
    st = Store()
    seen = []
    st.subscribe("k", lambda key, val: seen.append((key, val)))
    st.set("k", 1)
    chk(st.get("k") == 1 and st.version("k") == 1, "set/get 与版本号")
    st.set("k", 2)
    chk(st.version("k") == 2 and seen == [("k", 1), ("k", 2)], "订阅者收到每次写入")
    st.invalidate("k")
    chk(st.get("k") is None and st.version("k") == 3, "失效后读不到旧值且版本递增")
    chk(seen[-1] == ("k", None), "失效也通知订阅者（value=None 表示需重拉）")

    # 6) memo 的 TTL 语义
    hits = {"n": 0}

    def loader():
        hits["n"] += 1
        return hits["n"]

    a = st.memo("m", loader, ttl=60)
    b = st.memo("m", loader, ttl=60)
    chk(a == b == 1 and hits["n"] == 1, "TTL 内只算一次")
    c = st.memo("m", loader, ttl=60, force=True)
    chk(c == 2 and hits["n"] == 2, "force 绕过缓存")
    d = st.memo("m", loader, ttl=0)
    chk(d == 3 and hits["n"] == 3, "ttl=0 视为立刻过期")

    # 7) ShelfStore：快照命中与失效
    scans = {"n": 0}
    orig_scan = reader_mod.scan_shelf

    def fake_scan():
        scans["n"] += 1
        return [{"key": "k%d" % scans["n"], "title": "书"}]

    shelf = ShelfStore(Store(), ttl=60)
    reader_mod.scan_shelf = fake_scan
    try:
        one = shelf.get()
        two = shelf.get()
        chk(scans["n"] == 1, "书架快照 TTL 内不重扫")
        chk(one == two and one is not two, "返回副本，页面改动不会污染缓存")
        shelf.invalidate()
        three = shelf.get()
        chk(scans["n"] == 2 and three != one, "失效后重扫")
        chk(shelf.get(force=True) != three, "force 强制重扫")
        chk(scans["n"] == 3, "force 只多扫一次")
        chk(shelf.stats()["loads"] == 3, "统计加载次数")
    finally:
        reader_mod.scan_shelf = orig_scan

    # 8) services.shelf 走同一份快照，且写操作会失效
    scans2 = {"n": 0}

    def fake_scan2():
        scans2["n"] += 1
        return [{"key": "x", "title": "服务层书"}]

    reader_mod.scan_shelf = fake_scan2
    store_mod.shelf_store().invalidate()
    try:
        svc.shelf()
        svc.shelf()
        chk(scans2["n"] == 1, "services.shelf 命中快照")
        svc.invalidate_shelf()
        svc.shelf()
        chk(scans2["n"] == 2, "services.invalidate_shelf 触发重扫")
    finally:
        reader_mod.scan_shelf = orig_scan
        store_mod.shelf_store().invalidate()

    print(f"结果：{PASS} 通过 / {FAIL} 失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
