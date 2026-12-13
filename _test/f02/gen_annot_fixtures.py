# -*- coding: utf-8 -*-
"""F-02 视觉高亮的 JSON 侧样本：旧格式标注 + 坏数据。

与 _test/f01/gen_fixtures.py（造 EPUB 的）分开 —— 那是书侧的样本，
这里是标注数据的样本，两套混在一起以后维护会乱。

产出：
    hl-annot-old.json      旧版本格式的标注（**只有** id/text/cfi/note/chapter/at
                          六个字段，没有 color/style）—— 验证向后兼容
    hl-annot-broken.json   一条 CFI 指向不存在的位置 + 几条正常标注混在一起
                          —— 验证「单条失败不影响整批」
"""
import json
import os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
os.makedirs(OUT, exist_ok=True)

# 旧格式：模拟旧版本程序写出的 annotations.json 条目。
# 刻意不带 color / style —— 加载时必须按默认值兜底，且不能改写这个文件。
old_annots = [
    {
        "id": "old000000001",
        "text": "旧格式标注",
        "cfi": "epubcfi(/6/2!/4/2/1:0)",
        "note": "",
        "chapter": "第 1 节",
        "at": 1700000000,
    },
]
with open(f"{OUT}/hl-annot-old.json", "w", encoding="utf-8") as f:
    json.dump(old_annots, f, ensure_ascii=False, indent=2)

# 坏数据：一条 CFI 格式损坏 + 一条指向不存在的 section，
# 混着几条正常的 —— 整批加载时坏的那两条要被跳过并标「失效」，
# 正常的那几条要照常渲染出来。
broken_annots = [
    {
        "id": "brk000000001",
        "text": "CFI 格式损坏",
        "cfi": "这不是一个合法的 CFI",
        "note": "",
        "chapter": "第 1 节",
        "at": 1700000001,
        "color": "yellow",
        "style": "highlight",
    },
    {
        "id": "brk000000002",
        "text": "指向不存在的节",
        "cfi": "epubcfi(/6/999!/4/2/1:0)",
        "note": "",
        "chapter": "第 99 节",
        "at": 1700000002,
        "color": "yellow",
        "style": "highlight",
    },
    {
        "id": "ok0000000001",
        "text": "正常标注甲",
        "cfi": "epubcfi(/6/2!/4/2/1:0)",
        "note": "",
        "chapter": "第 1 节",
        "at": 1700000003,
        "color": "yellow",
        "style": "highlight",
    },
    {
        "id": "ok0000000002",
        "text": "正常标注乙",
        "cfi": "epubcfi(/6/2!/4/4/1:0)",
        "note": "",
        "chapter": "第 1 节",
        "at": 1700000004,
        "color": "blue",
        "style": "underline",
    },
]
with open(f"{OUT}/hl-annot-broken.json", "w", encoding="utf-8") as f:
    json.dump(broken_annots, f, ensure_ascii=False, indent=2)

print("F-02 JSON 样本生成完毕：")
for n in ("hl-annot-old.json", "hl-annot-broken.json"):
    print(f"  {n}  {os.path.getsize(os.path.join(OUT, n))} bytes")
