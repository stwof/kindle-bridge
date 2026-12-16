# -*- coding: utf-8 -*-
"""抽出 EPUB 的 OPF/spine 结构，交给 Node 侧用 foliate 真实算法算 CFI。

只服务于 _test/p0f-verify-spine.py 的「foliate 交叉验证」：
用 foliate 自己的 epubcfi.js 算出每个 <itemref> 的 CFI 位置，
证明「CFI 的 /6/N 数的是完整 spine（含 linear="no"）」。

输出：环境变量 P0F_OUT 指定的 JSON 文件。
"""
from __future__ import annotations

import json
import os
import re
import sys
import zipfile
from xml.etree import ElementTree as ET


def _local(tag: str) -> str:
    return tag.split("}")[-1].lower()


def _opf_of(zf: zipfile.ZipFile) -> str:
    names = set(zf.namelist())
    opf = "OEBPS/content.opf"
    if "META-INF/container.xml" in names:
        root = ET.fromstring(zf.read("META-INF/container.xml"))
        for el in root.iter():
            if _local(el.tag) == "rootfile":
                opf = el.attrib.get("full-path") or opf
                break
    return opf


def _spine_child_seq(opf_xml: str) -> list:
    """按出现顺序返回 <spine> 的子节点：['el', tag, attrs] / ['text', 内容]。"""
    m = re.search(r"<spine\b[^>]*>(.*?)</spine>", opf_xml, re.S)
    if not m:
        return []
    seq = []
    for tm in re.finditer(r"<(itemref)\b([^>]*?)/?>|([^<]+)", m.group(1)):
        if tm.group(1):
            attrs = dict(re.findall(r'([\w:.-]+)\s*=\s*"([^"]*)"', tm.group(2) or ""))
            seq.append(["el", tm.group(1), attrs])
        elif tm.group(3) is not None:
            seq.append(["text", tm.group(3)])
    return seq


def _book(path: str) -> dict:
    with zipfile.ZipFile(path) as zf:
        opf = _opf_of(zf)
        text = zf.read(opf).decode("utf-8", "replace")
        root = ET.fromstring(text)
        manifest = {}
        for el in root.iter():
            if _local(el.tag) == "item":
                manifest[el.attrib.get("id", "")] = {
                    "href": el.attrib.get("href", ""),
                    "media": el.attrib.get("media-type", ""),
                }
    return {"path": path, "opf": opf,
            "spine_children": _spine_child_seq(text), "manifest": manifest}


if __name__ == "__main__":
    dest = os.environ.get("P0F_OUT", "spines.json")
    with open(dest, "w", encoding="utf-8") as f:
        json.dump([_book(p) for p in sys.argv[1:]], f, ensure_ascii=False, indent=1)
    print("ok")
