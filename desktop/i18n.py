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
        "reader.add": "添加书籍", "reader.add_tip": "添加 EPUB / MOBI 到书架",
        "reader.font_up_tip": "放大正文字号（Ctrl + =）",
        "reader.font_down_tip": "缩小正文字号（Ctrl + -）",
        "reader.import.title": "选择要添加的电子书",
        "reader.import.type": "电子书",
        "reader.import.ok": "已添加 {n} 本书到书架",
        "reader.refresh_tip": "刷新书架",
        # 界面录入书籍
        "addbook.title": "添加书籍",
        "addbook.note": "在这里直接录入书籍信息，保存到本机书架。可先建书目，之后再补充正文文件。",
        "addbook.field.title": "书名 *", "addbook.field.author": "作者",
        "addbook.field.format": "格式", "addbook.field.note": "备注",
        "addbook.field.file": "正文文件", "addbook.pick": "选择文件…",
        "addbook.no_file": "未选择（先建书目）",
        "addbook.pick_title": "选择电子书文件",
        "addbook.pick_type": "电子书",
        "addbook.save": "保存到书架", "addbook.cancel": "取消",
        "addbook.err_title": "请先填写书名",
        "addbook.saved": "《{title}》已加入书架",
        # 任务中心
        "task.btn": "任务", "task.center": "任务中心",
        "task.running": "运行中", "task.history": "历史",
        "task.clear": "清空历史", "task.close": "关闭", "task.cancel": "取消",
        "task.queued": "排队中", "task.done": "已完成", "task.failed": "失败",
        "task.cancelled": "已取消", "task.interrupted": "已中断",
        "task.no_active": "当前没有运行中的任务",
        "task.cancel_ok": "已请求取消", "task.cancel_noop": "任务已结束，无法取消",
        # 使用说明页正文与全局设置弹窗
        "guide.text": (
            "Kindle Bridge 桌面版完全在本机运行：不启动网页服务、不监听端口、不调用浏览器。\n\n"
            "阅读器\n"
            "  · 点左侧「阅读器」→ 从书架选书，TXT / MOBI 会自动转成可排版内容。\n"
            "  · 支持滚动 / 翻页两种排版、字号与主题切换、目录跳转、全文搜索、书签。\n"
            "  · 选中文字后右键可查词、朗读、加入标注；Ctrl+F 搜索，Ctrl+D 加书签，左右方向键翻页。\n\n"
            "投递与转换\n"
            "  · 在「投递到设备」里导入 EPUB / MOBI 文件，先体检，再选路线整理、转 AZW3 或直投。\n"
            "  · 「简繁转换」离线处理 EPUB / TXT，可同时把结果放进收书目录。\n\n"
            "朗读与有声书\n"
            "  · 本机 TTS 使用 Coqui，首次使用会下载语音模型；「朗读与有声书」里可试听并保存 WAV。\n"
            "  · 整本书有声书依赖可选的 ebook2audiobook，未安装时会给出安装提示。\n\n"
            "数据位置\n"
            "  · 收书：inbox/    导出：export/\n"
            "  · 阅读进度 / 标注 / 书签：bookshelf/*.json\n"
            "  · 桌面偏好：bookshelf/desktop-prefs.json\n\n"
            "插件（可选）\n"
            "  · 点右上「插件管理」可查看内置的书源 / 格式 / 主题 / 词典能力。\n"
            "  · 自定义插件放在 bookshelf/plugins/<id>/manifest.json，重启后生效。\n"
            "  · 插件只提供 JSON 声明，不会执行外部 Python 代码。\n\n"
            "隐私\n"
            "  · 除了公版书检索与可选的模型 / 工具安装，其余功能均离线完成。\n"
            "  · 局域网进度同步默认关闭；开启后只在本地网络临时监听，不连任何云服务。\n"),
        "guide.btn.check": "检查更新", "guide.btn.plugins": "插件管理",
        "guide.btn.lansync": "局域网同步", "guide.btn.scale": "界面缩放",
        "guide.btn.data": "打开数据目录", "guide.btn.close": "关闭",
        "guide.plugins.title": "插件管理", "guide.plugins.note":
            "插件目录：bookshelf/plugins/<id>/manifest.json · 改动需重启生效",
        "guide.plugins.col.name": "名称", "guide.plugins.col.kind": "扩展点",
        "guide.plugins.col.version": "版本", "guide.plugins.col.state": "状态",
        "guide.plugins.col.desc": "说明", "guide.plugins.on": "启用",
        "guide.plugins.off": "停用", "guide.plugins.open": "打开插件目录",
        "guide.plugins.builtin": "内置能力", "guide.plugins.builtin_tip":
            "内置项随程序提供，不能停用。", "guide.plugins.save_fail":
            "无法写入插件状态文件。",
        "guide.sync.title": "局域网进度同步", "guide.sync.note":
            "默认关闭：只有点「开启服务」后才会监听局域网，程序退出即停止。\n"
            "另一台设备填入 http://IP:端口 即可同步阅读进度（按更新时间取新）。",
        "guide.sync.status_off": "服务：未开启", "guide.sync.status_on": "服务：运行中",
        "guide.sync.pin": "可选 PIN：", "guide.sync.peer": "对端地址：",
        "guide.sync.start": "开启服务", "guide.sync.stop": "停止服务",
        "guide.sync.sync": "立即同步", "guide.sync.discover": "发现对端",
        "guide.sync.probe": "测试连接", "guide.sync.pin_tag": "PIN 保护",
        "guide.sync.stopped": "服务已停止，端口已释放。",
        "guide.sync.discovering": "正在发现同一局域网的设备…",
        "guide.sync.no_peer": "没发现对端；确认对方已开启服务，或直接填写地址。",
        "guide.sync.found": "发现：", "guide.sync.bad_url": "地址需以 http:// 开头。",
        "guide.sync.unknown": "未知设备",
        "guide.scale.title": "界面缩放", "guide.scale.note":
            "放大或缩小整个界面的文字与控件。默认 100% 在各类屏幕上布局一致；\n"
            "高 DPI / 4K 屏可选「跟随系统 DPI」。改动后重启程序生效。",
        "guide.scale.saved": "已保存，重启后生效（预览 {effect}）",
        "guide.scale.current": "当前生效：{value}",
        "guide.scale.default": "100%（默认）", "guide.scale.auto": "跟随系统 DPI",
        "guide.scale.save": "保存", "guide.scale.cancel": "取消",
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
        "reader.add": "Add books", "reader.add_tip": "Add EPUB / MOBI to shelf",
        "reader.font_up_tip": "Larger text (Ctrl + =)",
        "reader.font_down_tip": "Smaller text (Ctrl + -)",
        "reader.import.title": "Choose books to add",
        "reader.import.type": "Books",
        "reader.import.ok": "Added {n} book(s) to shelf",
        "reader.refresh_tip": "Refresh shelf",
        # Add book from the product UI
        "addbook.title": "Add Book",
        "addbook.note": "Enter book details here and save to your local shelf. You can add details first and attach the file later.",
        "addbook.field.title": "Title *", "addbook.field.author": "Author",
        "addbook.field.format": "Format", "addbook.field.note": "Note",
        "addbook.field.file": "Book file", "addbook.pick": "Choose file…",
        "addbook.no_file": "None (create entry only)",
        "addbook.pick_title": "Choose an ebook file",
        "addbook.pick_type": "Ebooks",
        "addbook.save": "Save to shelf", "addbook.cancel": "Cancel",
        "addbook.err_title": "Please enter a title",
        "addbook.saved": "\"{title}\" added to shelf",
        "task.btn": "Tasks", "task.center": "Task Center",
        "task.running": "Running", "task.history": "History",
        "task.clear": "Clear history", "task.close": "Close", "task.cancel": "Cancel",
        "task.queued": "Queued", "task.done": "Done", "task.failed": "Failed",
        "task.cancelled": "Cancelled", "task.interrupted": "Interrupted",
        "task.no_active": "No running tasks",
        "task.cancel_ok": "Cancellation requested",
        "task.cancel_noop": "Task already finished",
        # Guide page body and global settings dialogs
        "guide.text": (
            "Kindle Bridge Desktop runs entirely on your machine: no web server, "
            "no open ports, no browser.\n\n"
            "Reader\n"
            "  · Click Reader on the left, then pick a book from the shelf. "
            "TXT / MOBI are converted to reflowable content automatically.\n"
            "  · Scroll / paged layouts, font and theme switching, TOC jumping, "
            "full-text search and bookmarks.\n"
            "  · Right-click selected text to look up, read aloud or annotate. "
            "Ctrl+F search, Ctrl+D bookmark, arrow keys to turn pages.\n\n"
            "Deliver & Convert\n"
            "  · Import EPUB / MOBI in Deliver to Device, run a check, then "
            "choose a route, convert to AZW3 or deliver directly.\n"
            "  · Simplified/Traditional conversion works offline on EPUB / TXT "
            "and can place results into the inbox.\n\n"
            "Text to Speech & Audiobooks\n"
            "  · Local TTS uses Coqui; the first run downloads a voice model. "
            "Preview and save WAV in Speech & Audiobooks.\n"
            "  · Full-book audiobooks need the optional ebook2audiobook; "
            "an install hint appears if it is missing.\n\n"
            "Data Locations\n"
            "  · Inbox: inbox/    Export: export/\n"
            "  · Progress / annotations / bookmarks: bookshelf/*.json\n"
            "  · Desktop preferences: bookshelf/desktop-prefs.json\n\n"
            "Plugins (optional)\n"
            "  · Click Plugins above to see built-in book sources / formats / "
            "themes / dictionaries.\n"
            "  · Custom plugins live in bookshelf/plugins/<id>/manifest.json "
            "and take effect after a restart.\n"
            "  · Plugins only provide JSON declarations; external Python code "
            "is never executed.\n\n"
            "Privacy\n"
            "  · Everything works offline except public-domain book search and "
            "optional model / tool installation.\n"
            "  · LAN progress sync is off by default; when enabled it only "
            "listens on the local network temporarily and never contacts a cloud service.\n"),
        "guide.btn.check": "Check for updates", "guide.btn.plugins": "Plugins",
        "guide.btn.lansync": "LAN sync", "guide.btn.scale": "UI scale",
        "guide.btn.data": "Open data folder", "guide.btn.close": "Close",
        "guide.plugins.title": "Plugins", "guide.plugins.note":
            "Plugin folder: bookshelf/plugins/<id>/manifest.json · changes need a restart",
        "guide.plugins.col.name": "Name", "guide.plugins.col.kind": "Extension",
        "guide.plugins.col.version": "Version", "guide.plugins.col.state": "Status",
        "guide.plugins.col.desc": "Description", "guide.plugins.on": "Enable",
        "guide.plugins.off": "Disable", "guide.plugins.open": "Open plugins folder",
        "guide.plugins.builtin": "Built-in", "guide.plugins.builtin_tip":
            "Built-in features ship with the app and cannot be disabled.",
        "guide.plugins.save_fail": "Could not write plugin state file.",
        "guide.sync.title": "LAN Progress Sync", "guide.sync.note":
            "Off by default: the app only listens on the LAN after you click Start, "
            "and stops when the app exits.\n"
            "Enter http://IP:port on another device to sync reading progress "
            "(newest timestamp wins).",
        "guide.sync.status_off": "Service: off", "guide.sync.status_on": "Service: running",
        "guide.sync.pin": "Optional PIN:", "guide.sync.peer": "Peer address:",
        "guide.sync.start": "Start service", "guide.sync.stop": "Stop service",
        "guide.sync.sync": "Sync now", "guide.sync.discover": "Find peers",
        "guide.sync.probe": "Test connection", "guide.sync.pin_tag": "PIN protected",
        "guide.sync.stopped": "Service stopped, port released.",
        "guide.sync.discovering": "Looking for devices on the LAN…",
        "guide.sync.no_peer": "No peers found; make sure the other device is running, "
                              "or enter its address manually.",
        "guide.sync.found": "Found: ", "guide.sync.bad_url": "Address must start with http://",
        "guide.sync.unknown": "Unknown device",
        "guide.scale.title": "UI Scale", "guide.scale.note":
            "Zoom the whole interface. 100% keeps a consistent layout on every screen;\n"
            "on high-DPI / 4K screens choose Follow system DPI. Restart to apply.",
        "guide.scale.saved": "Saved; restarts to apply (preview {effect})",
        "guide.scale.current": "Current: {value}",
        "guide.scale.default": "100% (default)", "guide.scale.auto": "Follow system DPI",
        "guide.scale.save": "Save", "guide.scale.cancel": "Cancel",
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
