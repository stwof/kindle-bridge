// -*- coding: utf-8 -*-
"""P0-f：CFI → spine → 章节 的映射口径 + 基线比对 + 界面层兜底提示。

三段：
  A. 映射口径：合成「带 linear="no"」的样本 + 真实书 + 非法输入
  B. 基线比对：与 _test/f02/p0f-baseline.json 逐字节一致（locate/merge/spine）
  C. 界面层：定位不到（reason=none）也不能静默归零，必须有一条 toast

跑法（**必须用项目虚拟环境**，系统 Python 没装 ttkbootstrap）：
    .venv\\Scripts\\python.exe _test/p0f-verify-spine.py

A 段里的「foliate 交叉验证」需要 node + app/node_modules/foliate-js，
缺了就跳过那一小段（其余断言照跑）。交叉验证用 foliate 自己的
epubcfi.js 的 fromElements 算出每个 <itemref> 的 CFI 位置，
用来证明「CFI 的 /6/N 数的是完整 spine（含 linear="no"）」。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from xml.etree import ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import epubdoc as E          # noqa: E402
from desktop import lansync               # noqa: E402
from desktop.ui.pages import reader as rpage  # noqa: E402

FIX = os.path.join(ROOT, "_test", "f02", "fixtures")
BASELINE = os.path.join(ROOT, "_test", "f02", "p0f-baseline.json")
FOLIATE_MJS = os.path.join(ROOT, "_test", "p0f-foliate-spine.mjs")

PASS = 0
FAIL = 0
NOTES: list[str] = []


def chk(cond, msg: str, note: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [OK]   {msg}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg} {note}")
        NOTES.append(f"{msg} :: {note}")


# ---------------------------------------------------------------- 合成 EPUB
CONTAINER = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""

# spine 里刻意放了三类项：
#   c1        正常章节
#   coverpage 没有正文块的封面页（epubdoc 会丢掉它，但它在 spine 里占位置）
#   aux       linear="no" 的辅助页（有正文，但不是用户能翻的章节）
OPF = """<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>线性样本</dc:title><dc:creator>测试</dc:creator>
    <dc:language>zh-CN</dc:language>
    <dc:identifier id="bookid">urn:uuid:00000000-0000-0000-0000-000000000001</dc:identifier>
  </metadata>
  <manifest>
    <item id="c1" href="chap1.xhtml" media-type="application/xhtml+xml"/>
    <item id="coverpage" href="cover.xhtml" media-type="application/xhtml+xml"/>
    <item id="aux" href="dict.xhtml" media-type="application/xhtml+xml"/>
    <item id="c2" href="chap2.xhtml" media-type="application/xhtml+xml"/>
    <item id="c3" href="chap3.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine>
    <itemref idref="c1"/>
    <itemref idref="coverpage"/>
    <itemref idref="aux" linear="no"/>
    <itemref idref="c2"/>
    <itemref idref="c3"/>
  </spine>
</package>"""


def _chap(title: str, n: int) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml"><head>'
            f'<title>{title}</title></head><body><h1>{title}</h1>'
            f'<p>这是第 {n} 章的正文，' + "内容" * 40 + '。</p></body></html>')


# 封面页必须「没有正文块」才会被 epubdoc 丢掉；
# 带 <img> 会被抽成「［图片］」文本 → 变成一个章节（既有行为）。
COVER = ('<?xml version="1.0" encoding="UTF-8"?>\n'
         '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>封面</title>'
         '</head><body><div class="cover"></div></body></html>')


def build_sample(path: str) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("META-INF/container.xml", CONTAINER)
        zf.writestr("OEBPS/content.opf", OPF)
        zf.writestr("OEBPS/chap1.xhtml", _chap("第一章", 1))
        zf.writestr("OEBPS/cover.xhtml", COVER)
        zf.writestr("OEBPS/dict.xhtml", _chap("词典", 0))
        zf.writestr("OEBPS/chap2.xhtml", _chap("第二章", 2))
        zf.writestr("OEBPS/chap3.xhtml", _chap("第三章", 3))


# ------------------------------------------------------- 独立解析 OPF
def _local(tag: str) -> str:
    return tag.split("}")[-1].lower()


def opf_spine(path: str) -> list[tuple[str, str, str]]:
    """返回 [(idref, 归一化 href, linear)]，顺序 = spine 顺序。"""
    import html as htmlmod
    import posixpath
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        opf = "OEBPS/content.opf"
        if "META-INF/container.xml" in names:
            root = ET.fromstring(zf.read("META-INF/container.xml"))
            for el in root.iter():
                if _local(el.tag) == "rootfile":
                    opf = el.attrib.get("full-path") or opf
                    break
        opf_xml = ET.fromstring(zf.read(opf))
        manifest, spine = {}, []
        for el in opf_xml.iter():
            tag = _local(el.tag)
            if tag == "item":
                manifest[el.attrib.get("id", "")] = el.attrib.get("href", "")
            elif tag == "itemref":
                spine.append((el.attrib.get("idref", ""),
                              el.attrib.get("linear", "yes").lower()))

        def norm(href: str) -> str:
            href = href.split("#", 1)[0].replace("\\", "/")
            href = htmlmod.unescape(href).strip()
            return posixpath.normpath(
                posixpath.join(posixpath.dirname(opf), href)).lstrip("/")
        return [(iid, norm(manifest.get(iid, "")), lin) for iid, lin in spine]


def foliate_cfi_numbers(path: str, tmp: str) -> list[int] | None:
    """用 foliate 自己的 epubcfi.js 算出每个 itemref 的 /6/N。不可用返回 None。"""
    foliate_js = os.path.join(ROOT, "app", "node_modules", "foliate-js", "epubcfi.js")
    if not (os.path.exists(foliate_js) and os.path.exists(FOLIATE_MJS)):
        return None
    out_json = os.path.join(tmp, "spines.json")
    env = {**os.environ, "KB_ROOT": ROOT, "P0F_OUT": out_json}
    subprocess.run([sys.executable,
                    os.path.join(ROOT, "_test", "p0f-extract-spine.py"), path],
                   check=True, env=env, stdout=subprocess.DEVNULL)
    res = subprocess.run(["node", FOLIATE_MJS],
                         env={**env, "P0F_JSON": out_json},
                         capture_output=True, text=True)
    if res.returncode != 0:
        return None
    return [int(m.group(1)) for m in re.finditer(r"N=(\d+)", res.stdout)]


# ---------------------------------------------------------------- A. 映射口径
def section_a(tmp: str) -> None:
    print("=== A. CFI → spine → 章节 ===")
    sample = os.path.join(tmp, "linear-sample.epub")
    build_sample(sample)
    spine = opf_spine(sample)
    doc = E.EpubDocument(sample)
    nums = foliate_cfi_numbers(sample, tmp)
    if nums:
        print("  foliate 算出的 /6/N:", nums)
        chk(nums == [2, 4, 6, 8, 10],
            "foliate 的 fromElements：每个 itemref 占两个 CFI 位置（2/4/6/8/10）",
            str(nums))
    else:
        print("  (跳过 foliate 交叉验证：缺 node 或 foliate-js)")
    chk(len(doc._spine_hrefs) == len(spine),
        "_spine_hrefs 长度恒等于完整 spine 项数（含 linear=no）",
        f"{len(doc._spine_hrefs)} vs {len(spine)}")
    chk(doc._spine_hrefs[1] == "OEBPS/cover.xhtml"
        and doc._spine_hrefs[2] == "OEBPS/dict.xhtml",
        "_spine_hrefs 按完整 spine 顺序占位（封面页与 linear=no 页各占一格）")
    chk(len(doc.chapters) == 3,
        "linear=no 的辅助页没变成用户可见的章节", str(len(doc.chapters)))

    # 第 k 个 itemref → /6/(2k+2)（foliate 口径），越界的取不到
    expect = {0: 0, 1: None, 2: None, 3: 1, 4: 2}
    for i, (iid, href, lin) in enumerate(spine):
        n = (nums[i] if nums else 2 * (i + 1))
        cfi = f"epubcfi(/6/{n}!/4/2/1:0)"
        got = doc.locate_by_cfi(cfi)
        want = expect.get(i)
        if want is None:
            chk(got is None, f"{cfi} → 无正文章节（封面/linear=no）", str(got))
        else:
            chk(got is not None and got[0] == want,
                f"{cfi} → 第 {want} 章（{href}）", str(got))
    # 关键回归：若按「只含 linear 的 spine」取索引，/6/8 会错到 chap3
    got = doc.locate_by_cfi("epubcfi(/6/8!/4/2)")
    chk(got is not None and got[0] == 1,
        "错位回归：/6/8 落在第 2 章（chap2），不是第 3 章", str(got))

    # 真实书
    for path in (os.path.join(FIX, "hl-book.epub"),
                 os.path.join(ROOT, "dist", "inbox", "心流-74143.epub")):
        if not os.path.exists(path):
            print(f"  (跳过，文件不存在) {path}")
            continue
        sp = opf_spine(path)
        d = E.EpubDocument(path)
        nums2 = foliate_cfi_numbers(path, tmp)
        bad = ""
        for i, (iid, href, lin) in enumerate(sp):
            n = (nums2[i] if nums2 and i < len(nums2) else 2 * (i + 1))
            got = d.locate_by_cfi(f"epubcfi(/6/{n}!/4/2/1:0)")
            want = d.chapter_index(href)
            if want < 0:
                if got is not None:
                    bad = f"spine[{i}] {href} 应为 None，实得 {got}"
                    break
            elif got is None or got[0] != want:
                bad = f"spine[{i}] {href} 应为第 {want} 章，实得 {got}"
                break
        name = os.path.basename(path)
        chk(not bad, f"{name}：{len(sp)} 个 spine 项全部映射正确", bad)
        chk(len(d._spine_hrefs) == len(sp),
            f"{name}：_spine_hrefs 长度 = spine 项数")

    # 非法输入一律 None，不抛异常
    d = E.EpubDocument(os.path.join(FIX, "hl-book.epub"))
    for loc, label in (("", "空串"),
                       ("kb:OEBPS/chap1.xhtml:0:0", "kb: 串"),
                       ("epubcfi(/6/999!/4/2)", "越界"),
                       ("epubcfi(/6/abc!/4/2)", "非法数字"),
                       ("epubcfi(/6/0!/4/2)", "0"),
                       ("epubcfi(/6/3!/4/2)", "奇数（不是章节入口）"),
                       ("not-a-locator", "不是定位串")):
        try:
            got = d.locate_by_cfi(loc)
            chk(got is None, f"非法输入「{label}」→ None", str(got))
        except Exception as exc:  # noqa: BLE001
            chk(False, f"非法输入「{label}」→ None（却抛了 {type(exc).__name__}）", str(exc))

    # reason 分支
    chk(d.locate_with_reason("kb:OEBPS/chap1.xhtml:0:0")["reason"] == "native",
        "kb: 串 → reason=native")
    chk(d.locate_with_reason("epubcfi(/6/6!/4/2)")["reason"] == "spine",
        "CFI → reason=spine")
    chk(d.locate_with_reason("epubcfi(/6/999!/4/2)", percent=50)["reason"] == "percent",
        "CFI 越界 + 有百分比 → reason=percent")
    chk(d.locate_with_reason("epubcfi(/6/999!/4/2)")["reason"] == "none",
        "CFI 越界 + 无百分比 → reason=none")


# ---------------------------------------------------------------- B. 基线比对
def section_b() -> None:
    print("=== B. 与 p0f-baseline.json 比对 ===")
    if not os.path.exists(BASELINE):
        print("  (跳过：基线文件不存在)")
        return
    base = json.load(open(BASELINE, encoding="utf-8"))
    book = E.EpubDocument(os.path.join(FIX, "hl-book.epub"))

    def by_href(doc):
        return [[h, i] for h, i in sorted(doc._by_href.items())]

    def chapters(doc):
        return [[c.href, c.title, len(c.blocks)] for c in doc.chapters]

    def toc(doc):
        return [{"chapter": int(t.get("chapter", 0)),
                 "level": int(t.get("level", 0)), "title": t.get("title", "")}
                for t in doc.toc]

    cur = {"_by_href": by_href(book), "_chapters": chapters(book), "_toc": toc(book)}
    for loc, want in base["locate"].items():
        if loc.startswith("_"):
            continue
        got = book.locate(loc)
        cur[loc] = list(got) if isinstance(got, tuple) else got
    for key, val in cur.items():
        chk(val == base["locate"][key], f"locate[{key}] 与基线一致",
            f"基线={base['locate'][key]} 现在={val}")
    for name in ("hl-book.epub", "hl-long.epub"):
        p = os.path.join(FIX, name)
        if not os.path.exists(p):
            continue
        d = E.EpubDocument(p)
        for key, val in (("by_href", by_href(d)), ("chapters", chapters(d)),
                         ("toc", toc(d))):
            chk(val == base["spine"][name][key], f"spine/{name}.{key} 与基线一致",
                f"基线={base['spine'][name][key]} 现在={val}")

    # merge 段：6 个只含 percent 的用例必须完全不变
    cases = {
        "legacy_number": ({"a": 0.7}, {}),
        "lww_remote_newer": ({"a": {"percent": 0.1, "at": 100}},
                             {"a": {"percent": 0.9, "at": 101}}),
        "lww_same_at": ({"a": {"percent": 0.5, "at": 200}},
                        {"a": {"percent": 0.9, "at": 200}}),
        "many": ({"a": {"percent": 0.1, "at": 100},
                  "b": {"percent": 0.2, "at": 150},
                  "c": {"percent": 0.3, "at": 10}},
                 {"a": {"percent": 0.9, "at": 101},
                  "b": {"percent": 0.5, "at": 200},
                  "c": {"percent": 0.4, "at": 5}}),
        "only_local": ({"a": {"percent": 0.1, "at": 100}}, {}),
        "only_remote": ({}, {"a": {"percent": 0.9, "at": 101}}),
    }
    for name, (lv, rv) in cases.items():
        merged, wins = lansync.merge_progress(lv, rv)
        exp = base["merge"][name]
        chk(merged == exp["merged"], f"merge/{name}.merged 与基线一致",
            f"基线={exp['merged']} 现在={merged}")
        chk(wins == exp["wins"], f"merge/{name}.wins 与基线一致",
            f"基线={exp['wins']} 现在={wins}")


# ---------------------------------------------------------------- C. 界面层
def section_c(tmp: str) -> None:
    print("=== C. 界面层：定位不到也不能静默归零 ===")
    try:
        from desktop import services as svc
        from desktop.ui import DesktopApp
    except Exception as exc:  # noqa: BLE001
        print(f"  (跳过：界面依赖缺失 {exc})")
        return
    book = os.path.join(tmp, "ui.epub")
    with zipfile.ZipFile(book, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("META-INF/container.xml", CONTAINER)
        items = "".join(
            f'<item id="c{i}" href="chap{i}.xhtml" media-type="application/xhtml+xml"/>'
            for i in range(1, 4))
        refs = "".join(f'<itemref idref="c{i}"/>' for i in range(1, 4))
        zf.writestr("OEBPS/content.opf", OPF.format(items=items, refs=refs)
                    if "{items}" in OPF else OPF)
        for i in range(1, 4):
            zf.writestr(f"OEBPS/chap{i}.xhtml", _chap(f"第 {i} 章", i))
    try:
        app = DesktopApp()
    except Exception as exc:  # noqa: BLE001
        print(f"  (跳过：无法创建 Tk 应用 {exc})")
        return
    app.update()
    reader = app.sections["reader"]
    notices: list[tuple[str, bool]] = []
    reader.app.notify = lambda msg, error=False: notices.append((str(msg), bool(error)))
    doc = E.EpubDocument(book)
    old_meta = svc.book_meta

    def open_with(last: dict, ext: str = ".epub"):
        notices.clear()
        svc.book_meta = lambda _k, _l=last, _e=ext: {
            "last": _l, "bookmarks": [], "annotations": [],
            "ext": _e, "key": "k", "title": "测试书",
        }
        reader._opened("k", doc)
        for _ in range(5):
            app.update()

    try:
        # 定位不到 + 没有百分比 → reason=none：必须有提示，且不是错误样式
        open_with({"cfi": "epubcfi(/6/999!/4/2)", "percent": 0})
        texts = [t for t, _ in notices]
        chk(len(texts) == 1, "reason=none 也会弹一条提示", str(notices))
        chk(any("无法定位" in t for t in texts),
            "提示说清楚「无法定位到对应位置」", str(texts))
        chk(all(not err for _, err in notices),
            "「定位不到」不是错误样式（不是崩溃）", str(notices))
        # 定位得到 → 提示定位到第几章
        open_with({"cfi": "epubcfi(/6/4!/4/2)", "percent": 0})
        texts = [t for t, _ in notices]
        chk(any("已定位到第 2 章" in t for t in texts),
            "CFI 映射成功 → 提示定位到第几章", str(texts))
        # 纯文本书
        open_with({"cfi": "epubcfi(/6/999!/4/2)", "percent": 0}, ext=".txt")
        texts = [t for t, _ in notices]
        chk(any("纯文本" in t for t in texts),
            "纯文本书 → 提示「纯文本，无法按位置恢复」", str(texts))
    finally:
        svc.book_meta = old_meta
        try:
            app.destroy()
        except Exception:  # noqa: BLE001
            pass


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="p0f-verify-")
    try:
        section_a(tmp)
        section_b()
        section_c(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n通过 {PASS} / 失败 {FAIL}")
    for n in NOTES:
        print("  失败:", n)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
