# -*- coding: utf-8 -*-
"""界面文案表（中文 / English）。

第一批覆盖：导航、页面标题与说明、通用按钮、空状态、阅读器工具栏。
未收录的 key 自动回退中文；语言保存在 ``desktop-prefs.json`` 的 ``ui_lang``。
"""
from __future__ import annotations

LANGS = ("zh", "en")
_current = "zh"

CATALOG: dict[str, dict[str, str]] = {
    "zh": {
        # 导航
        "nav.dashboard": "总览", "nav.reader": "阅读器", "nav.library": "书库",
        "nav.deliver": "投递到设备", "nav.convert": "简繁转换", "nav.voice": "朗读与有声书",
        "nav.freebooks": "公版书库", "nav.notes": "笔记与生词", "nav.export": "导出",
        "nav.guide": "使用说明",
        "navgroup.workspace": "工作区", "navgroup.output": "转换与输出",
        "navgroup.discover": "发现与整理",
        # 页面标题与说明
        "page.dashboard.title": "总览",
        "page.dashboard.hint": "本机数据、设备状态与常用入口，一屏掌握。",
        "page.reader.title": "阅读器",
        "page.reader.hint": "离线阅读、目录跳转、全文检索与划词查询。",
        "page.library.title": "书库",
        "page.library.hint": "本机书目与 Kindle 设备里的书，统一整理。",
        "page.deliver.title": "投递到设备",
        "page.deliver.hint": "把选好的书投送到已连接的 Kindle。",
        "page.convert.title": "简繁转换",
        "page.convert.hint": "简繁转换，生成 EPUB / AZW3。",
        "page.voice.title": "朗读与有声书",
        "page.voice.hint": "本地语音合成与整本有声书导出。",
        "page.freebooks.title": "公版书库",
        "page.freebooks.hint": "检索合法公版书源并下载到收书架。",
        "page.notes.title": "笔记与生词",
        "page.notes.hint": "Kindle 标注与生词汇总。",
        "page.export.title": "导出",
        "page.export.hint": "把标注和生词导出为常用格式。",
        "page.guide.title": "使用说明",
        "page.guide.hint": "桌面版操作说明与常见问题。",
        # 顶栏与语言
        "top.crumb": "桌面", "top.offline": "离线可用",
        "lang.switch": "English",
        # 通用按钮
        "btn.refresh": "刷新", "btn.refresh_library": "刷新书库",
        "btn.open_export": "打开导出目录", "btn.batch_convert": "批量转换",
        "btn.import": "导入文件", "btn.remove": "移除",
        "btn.inspect": "体检选中文件", "btn.search": "搜索",
        "btn.next_page": "下一页", "btn.enqueue": "下载选中书目",
        "btn.convert": "开始转换", "btn.cancel": "取消", "btn.ok": "确定",
        # 空状态
        "empty.library.title": "书库还是空的",
        "empty.library.hint": "把 EPUB 放进收书目录，或连接 Kindle 后刷新",
        "empty.library.action": "去收书",
        "empty.deliver.title": "收书目录是空的",
        "empty.deliver.hint": "点「导入文件」把 EPUB / MOBI 加进来",
        "empty.deliver.action": "导入文件",
        "empty.freebooks.title": "输入关键词开始检索",
        "empty.freebooks.hint": "支持古登堡、Standard Ebooks、维基文库等 9 个公版书源",
        "empty.notes.title": "还没有标注",
        "empty.notes.hint": "把 Kindle 的 My Clippings.txt 放进收书目录后刷新",
        # 阅读器工具栏
        "reader.shelf": "书架", "reader.prev": "上一页", "reader.next": "下一页",
        "reader.bookmark": "加书签", "reader.speak": "朗读", "reader.dict": "查词",
        "reader.settings": "Aa 设置", "reader.immersive": "专注模式",
        # 任务中心
        "task.btn": "任务", "task.center": "任务中心",
        "task.running": "运行中", "task.history": "历史",
        "task.clear": "清空历史", "task.close": "关闭", "task.cancel": "取消",
        "task.queued": "排队中", "task.done": "已完成", "task.failed": "失败",
        "task.cancelled": "已取消", "task.interrupted": "已中断",
        "task.no_active": "当前没有运行中的任务",
        "task.cancel_ok": "已请求取消", "task.cancel_noop": "任务已结束，无法取消",
    },
    "en": {
        "nav.dashboard": "Overview", "nav.reader": "Reader", "nav.library": "Library",
        "nav.deliver": "Deliver", "nav.convert": "Convert", "nav.voice": "Voice",
        "nav.freebooks": "Discover", "nav.notes": "Notes", "nav.export": "Export",
        "nav.guide": "Guide",
        "navgroup.workspace": "Workspace", "navgroup.output": "Convert & Output",
        "navgroup.discover": "Discover & Curate",
        "page.dashboard.title": "Overview",
        "page.dashboard.hint": "Local data, device status and quick entries at a glance.",
        "page.reader.title": "Reader",
        "page.reader.hint": "Offline reading, TOC, full-text search and word lookup.",
        "page.library.title": "Library",
        "page.library.hint": "All books on this machine and on your Kindle.",
        "page.deliver.title": "Deliver",
        "page.deliver.hint": "Send selected books to a connected Kindle.",
        "page.convert.title": "Convert",
        "page.convert.hint": "Traditional / Simplified conversion to EPUB or AZW3.",
        "page.voice.title": "Voice",
        "page.voice.hint": "Local speech synthesis and audiobook export.",
        "page.freebooks.title": "Discover",
        "page.freebooks.hint": "Search public-domain sources and download to the inbox.",
        "page.notes.title": "Notes",
        "page.notes.hint": "Kindle highlights and vocabulary in one place.",
        "page.export.title": "Export",
        "page.export.hint": "Export highlights and vocabulary to common formats.",
        "page.guide.title": "Guide",
        "page.guide.hint": "Desktop quick start and FAQ.",
        "top.crumb": "Desktop", "top.offline": "Offline",
        "lang.switch": "中文",
        "btn.refresh": "Refresh", "btn.refresh_library": "Refresh library",
        "btn.open_export": "Open export folder", "btn.batch_convert": "Batch convert",
        "btn.import": "Import files", "btn.remove": "Remove",
        "btn.inspect": "Inspect selected", "btn.search": "Search",
        "btn.next_page": "Next page", "btn.enqueue": "Download selected",
        "btn.convert": "Convert", "btn.cancel": "Cancel", "btn.ok": "OK",
        "empty.library.title": "Your library is empty",
        "empty.library.hint": "Drop EPUBs into the inbox, or connect a Kindle and refresh",
        "empty.library.action": "Go to inbox",
        "empty.deliver.title": "Inbox is empty",
        "empty.deliver.hint": "Use Import files to add EPUB / MOBI",
        "empty.deliver.action": "Import files",
        "empty.freebooks.title": "Type a keyword to search",
        "empty.freebooks.hint": "9 public-domain sources incl. Gutenberg, Standard Ebooks, Wikisource",
        "empty.notes.title": "No highlights yet",
        "empty.notes.hint": "Copy My Clippings.txt into the inbox and refresh",
        "reader.shelf": "Shelf", "reader.prev": "Prev", "reader.next": "Next",
        "reader.bookmark": "Bookmark", "reader.speak": "Read aloud", "reader.dict": "Lookup",
        "reader.settings": "Aa Settings", "reader.immersive": "Focus mode",
        "task.btn": "Tasks", "task.center": "Task Center",
        "task.running": "Running", "task.history": "History",
        "task.clear": "Clear history", "task.close": "Close", "task.cancel": "Cancel",
        "task.queued": "Queued", "task.done": "Done", "task.failed": "Failed",
        "task.cancelled": "Cancelled", "task.interrupted": "Interrupted",
        "task.no_active": "No running tasks",
        "task.cancel_ok": "Cancellation requested",
        "task.cancel_noop": "Task already finished",
    },
}


def lang() -> str:
    return _current


def set_lang(code: str) -> str:
    global _current
    _current = code if code in CATALOG else "zh"
    return _current


def next_lang() -> str:
    return "en" if _current == "zh" else "zh"


def t(key: str, **kw) -> str:
    """取文案；缺失时回退中文，再缺失则原样返回 key。"""
    table = CATALOG.get(_current) or CATALOG["zh"]
    text = table.get(key)
    if text is None:
        text = CATALOG["zh"].get(key, key)
    if kw:
        try:
            return text.format(**kw)
        except (KeyError, IndexError):
            return text
    return text
