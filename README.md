# Kindle 桥

> 把 Kindle 里的书、标注、生词，搬到你自己的电脑和常用阅读器里。
> 纯本地运行，数据不出机器，MIT 开源。

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.8%2B-blue.svg)](https://www.python.org/)
[![OpenCC](https://img.shields.io/badge/OpenCC-BYVoid-green.svg)](https://github.com/BYVoid/OpenCC)
[![微信小程序](https://img.shields.io/badge/微信小程序-端内运行-07C160.svg)](miniprogram/README.md)

仓库：<https://github.com/stwof/kindle-bridge>

---

## 这是什么

Kindle 是很好的阅读器，但封闭：标注锁在设备里，生词进不了其他 App，EPUB 也不认。
Kindle 桥现在是一个**独立桌面程序**：原生窗口、原生阅读器、原生交互，不启动网页服务、
默认不监听端口、不调用浏览器（可选的局域网进度同步需你主动开启）。用数据线连上 Kindle 后，把这些内容整理成
**Markdown / CSV / JSON / AZW3 / 微信读书可读的格式**，直接落在你的硬盘上。

一句话：**数据还在你手里，只是换个更好用的格式和界面。**

## v2.4.0 · 平台化（当前版本）

默认仍是「不启服务、不占端口」的本地桌面程序；这一版补齐可插拔与可验证性：

- **插件系统**：书源 / 格式 / 主题 / 词典四类扩展点，插件只需一个
  `bookshelf/plugins/<id>/manifest.json`，**不执行外部 Python 代码**；内置能力仍是默认行为，
  坏插件只记错误、不影响启动。「使用说明 → 插件管理」可查看与启停。
- **pytest + 视觉回归**：`tests/` 下的纯逻辑单测同时兼容 pytest / unittest；
  `_test/visual_regression.py` 对 11 张验收截图做感知指纹 diff（`--record` 重建基线），
  字体抗锯齿差异不会误报，布局真变化会判红。
- **局域网进度同步（可选）**：默认关闭；开启后只在本地网络临时监听，两台设备用
  `http://IP:端口` 直连，按最后更新时间合并进度，可选 PIN，不经过任何云服务。
- **双语界面**：顶栏一键切换中英文，导航、页头、按钮、空状态、阅读器工具栏与
  「使用说明」正文、插件 / 同步 / 缩放弹窗的标题按钮均已国际化并即时生效；
  少数运行期状态提示（如「正在发现设备…」）仍为中文，属已知的部分覆盖。

细节见 `docs/P3-DELIVERY.md`。

## v2.3.0 · 可运维性

界面与阅读体验在 v2.2.0 已经定型，这一版补的是「长期用起来不别扭」的部分：

- **任务中心**：所有后台活在同一个队列里跑，顶栏徽标显示运行数，面板里看进度、取消、
  回看历史；公版书下载、批量简繁转换、整本有声书导出都已接入，不再靠「按钮转圈」猜状态。
- **书架快照缓存**：切页不再重扫全书架；元信息按 `mtime + size` 缓存到
  `bookshelf/meta-cache.json`，重启后第二次打开书架基本只剩 stat。
- **自动更新**：`desktop/updater.py` 校验「版本 + 下载地址 + SHA-256」，可选 Ed25519 验签；
  只下载并生成替换脚本，**从不自己执行替换**。
- **安装器与签名**：`installer/kindle-bridge.iss`（Inno Setup，按用户安装、免管理员）+
  `installer/sign.ps1`（signtool 签名并验签）。
- **排版引擎 PoC**：`_poc/reader_bench.py` 用同一本书、同一页尺寸测 Tk 与 Qt 的分页数、
  末页填充率、排版耗时、内存与依赖体积，结论与决策条件见 `docs/POC-PYSIDE6.md`。

## v2.2.0 · 原生桌面版

- **彻底去掉网页形态**：入口从 `app.py` 改为 `desktop_app.py`，所有功能收进同一个
  Tk 桌面窗口；`web/` 与 `app.py` 仅保留作历史兼容，不再启动、不再打包。
  回归主路径以桌面版与业务内核为主；少量校验旧 HTTP 兼容入口的测试（`test-dict`、
  `test-search-bookmarks`、`test-zhconv` 的 HTTP 段、`test-reader` 的静态断言）仍在套件中，
  它们测的是历史入口不回归，不代表桌面版走网页路径；纯 web 端口守卫测试已归档到
  `_test/legacy/`。
- **原生阅读器**：纯 Python 解析 EPUB（ZIP → OPF → spine → XHTML），自绘段落排版，
  支持滚动/翻页、目录、书签、全文搜索、进度记忆、字号/主题切换、划词查词与朗读。
- **统一视觉（本版重做）**：引入 MIT 许可的 **ttkbootstrap** 作为主题层，深海军蓝分组侧栏 +
  冷灰工作区 + 白色卡片 + 蓝色主操作；按钮、输入、表格、通知全部走同一套 bootstyle。
  补齐加载遮罩、空状态、非阻塞错误提示与窗口尺寸自适应（窄窗自动收起阅读器侧栏）。
- **离线词典（本版增强）**：随包内置 **CC-CEDICT**（12.5 万词条，CC BY-SA 4.0），
  双击汉字/英文单词即可取词，正文拖选后自动查词，右侧常驻词典面板给出拼音、释义、
  来源、前缀联想、历史前后翻、朗读、复制与生词收藏；全程零网络。
- **保留全部数据逻辑**：`kindle/` 业务模块、`bookshelf/*.json`、`inbox/`、`export/` 完全兼容。
- **一键打包**：Windows 双击 `build-desktop.bat` 即装依赖并产出 `dist/kindle-bridge.exe`。
- **阅读体验对齐 Koodo Reader（本版新增）**：滚动 / 单页 / 双页三种模式；「Aa 设置」里
  可调字体族、字号、字重、行距、段距、页边距、首行缩进、对齐、亮度与 6 套主题色；
  目录当前章高亮、底部章节滑块、滚轮/空格/方向键翻页、`Ctrl+T` 切主题。
  字体系统与间距、圆角全部收拢为统一 token，卡片与控件更圆润。
  短章诗词自动合并，解决「一页一句、下一页空白」与中英文宽度差异造成的分页错乱。

启动：Windows 双击 `start-kindle-bridge.bat`，或命令行 `python desktop_app.py`。

## 它能做什么

| 模块 | 干什么 | 产物落在哪 |
|---|---|---|
| **书库** | 扫描 Kindle 上的书，筛出「微信读书不兼容」的，一键导出 | `export/wechat-read/` |
| **书籍投递** | EPUB/MOBI/AZW3 投进设备，四条路线任选 | `inbox/` → 设备 `documents/` |
| **简繁转换** | EPUB / TXT 在**简体 ↔ 繁体**之间互转 | 下载或 `export/traditional/` |
| **阅读器** | 在本机直接读 EPUB / TXT / MOBI / AZW3，带**全文搜索**、**书签**、多级目录、划线标注、进度记忆、**边读边听**、**划词查词**；支持鼠标点击/滚轮/触摸滑动翻页 | `bookshelf/` |
| **朗读** | 文字转语音（TTS），本地用 Coqui TTS 合成，不联网 | 桌面内播放 / 保存 WAV |
| **公版书库** | 检索并取回 Gutenberg / Standard Ebooks / **Open Library** / **维基文库** / **Internet Archive** / **Feedbooks** / **ManyBooks** / **古登堡澳洲** / **Faded Page** / 中文经典（均公有领域） | `inbox/` |
| **标注** | 解析 `My Clippings.txt`，导出笔记 | `export/annotations/` |
| **生词** | 解析 `vocab.db`，导出 CSV / Anki 词库 | `export/vocab/` |
| **使用说明** | 页面内图文教程 | — |

### 简繁转换（内置 OpenCC 字典）

古登堡的中文藏书几乎全是**繁体**（古典小说居多，多由港台或海外志愿者数字化）。
这个模块用 [OpenCC](https://github.com/BYVoid/OpenCC) —— 中文简繁转换的事实标准 ——
做双向转换：

- **繁 → 简**：标准 `t2s`
- **简 → 繁**：台湾正体 `s2twp`（输出「裡面 / 網路 / 軟體 / 資訊」，最贴近繁体读物习惯）

除了 OpenCC 自带的数据表，还额外补了它漏掉的**冷僻字与异体字**：

| 异体 | 简体 | 说明 |
|---|---|---|
| 擡 | 抬 | 扛擡 |
| 舖 | 铺 | 粮食舖子 |
| 薴 | 苎 | 补上 OpenCC 断掉的第二跳 |
| 恠 / 竝 / 靑 / 羣 / 秌 / 僊 | 怪 / 并 / 青 / 群 / 秋 / 仙 | 古典常见异体 |
| 乾坤 / 乾红 | **保持「乾」** | 转成「干坤」是错的 |
| 變徵 | **保持「徵」** | 五声音阶「宫商角徵羽」的徵(zhǐ)不是「征」 |

效果：以《警世通言》《红楼梦》为例，转换后残留的繁体**只剩「乾坤」这类本就应当保留的字**。

TXT 会自动嗅探编码（UTF-8 / GB18030 / Big5），不用先转码。
EPUB 转换**只动文本节点**，标签、样式、脚本、图片、字体一律原样，产出仍是结构合法的容器。

### 本地阅读器（原生 Tk 排版）

「阅读器」是桌面窗口里的原生模块，不再依赖 epub.js、iframe 或浏览器渲染：书架自动收拢
`inbox/`、`export/` 下的书以及连着的 Kindle 里的书，点开就能读。

- **EPUB**：`desktop/epubdoc.py` 直接解析 ZIP 里的 `container.xml → OPF → spine → XHTML`，
  抽出标题、段落与目录，交给 Tk 文本控件排版；不再有超大 iframe、CFI 竞态与浏览器手势补丁。
- **TXT**：沿用原有逻辑现场打包成 EPUB，零外部依赖。
- **MOBI / AZW3 / AZW / PRC**：沿用 Calibre `ebook-convert` 转成 EPUB 并缓存
  （`tools/cache/reader/`），没装 Calibre 会明确提示。

阅读体验（参照 Koodo Reader 的核心交互）：**滚动 / 单页 / 双页**三种模式，
工具栏 `− / ＋` 快调字号，「Aa 设置」提供字体族（自动 / 系统 / 宋 / 黑 / 楷 / 等宽）、
字号、字重、行距、段距、页边距、首行缩进、对齐、亮度与 6 套主题色；
目录按 EPUB 自带 nav/ncx 层级展示并高亮当前章，底部滑块可直接跳章。
**← / → / 空格 / PgUp / PgDn 翻页**，单页/双页下滚轮也能翻页，
`Ctrl+F` 搜索、`Ctrl+D` 加书签、`Ctrl+T` 切主题、`Ctrl+/-` 调字号；
按段落记忆进度，双击取词、拖选自动查词，右键可朗读与加入标注。
窗口变窄时侧栏自动收起，双页模式左右等宽，正文始终优先拿到空间。

**找内容与做标记**：目录按 EPUB 章节顺序展示，点击即跳；右侧「搜索」对本书正文做离线全文检索，
命中显示章节与上下文，点击直接跳到对应段落；「书签」（`Ctrl+D`）可增/删/跳转，
与 Kindle 导入的标注分开存放，仍落在 `bookshelf/bookmarks.json`。
原来的 `kindle/booksearch.py` 索引逻辑保留在业务层，供其他入口复用。

**主题与字体**：字号通过工具栏 `− / ＋` 即时调整，完整设置在「Aa 设置」里；
字体族选「自动」时会按正文语言选字（中文书用黑体、英文书用系统无衬线），
避免英文书被中文字体挤窄。主题色提供纯白 / 米黄 / 浅灰 / 护眼 / 夜间 / 纯黑，
亮度可单独调低。全部偏好写入 `bookshelf/desktop-prefs.json`，下次启动自动恢复。

**排版兼容性**：解析器把 `div / section / article` 当布局容器而非段落，避免层层 div
把正文切成碎行；UTF-16 / GB18030 / Big5 编码按 BOM 与内容嗅探；扫描版汉字间多余空格
仅在密集出现时清理，标题中的正常空格保留。章节极多且每章只有一两句的诗集/经文会自动
合并成适合阅读的章节，目录仍能跳到原诗标题，旧进度与书签定位保持可用。
分页按**真实显示行数**计算，不再用「字符数 × 经验值」估算，中英文混排也不会错页。

**朗读**：工具栏「朗读」读出当前章正文；选中一段文字后右键「朗读选中文字」只读那一句。
优先用本机 Coqui TTS（完全离线），未安装时界面会给出明确安装提示，不再回落到浏览器语音。
朗读与整本有声书集中在「朗读与有声书」模块，可试听、保存 WAV 与查看转换进度。

**导出整本有声书**：「朗读与有声书」模块可把书架里的书交给
[ebook2audiobook](https://github.com/DrewThomasson/ebook2audiobook)（E2A，Apache-2.0）转成
**带章节的 m4b**，落到 `export/`，可拷进手机/Kindle 永久听。这是**可选外部工具**：没装时面板里给出
一键可复制的官方安装命令（`pipx install ebook2audiobook`），装完点「重新检测」即可；核心程序零新增依赖。
只处理非 DRM、合法获得的电子书；首次转换会下载模型，整本较慢（CPU 尤甚）。

**划词查词**：三种入口，全程**离线、不联网**：

1. **双击**正文里的汉字或英文单词 —— 自动按词典正向最大匹配取词，光标旁弹出轻量释义卡；
2. **拖选**一段文字后松手 —— 右侧「词典」页自动更新释义，不抢走阅读焦点；
3. **右键**「查词」，或直接点工具栏「查词」—— 打开常驻词典面板手动输入（支持前缀联想）。

词典面板显示词条、拼音（ CC-CEDICT 数字调号自动转成 ā/á/ǎ/à）、编号释义、词库来源，
并提供朗读、复制、加入生词本、历史前后翻；收藏写在 `bookshelf/dict-favorites.json`。
词库分层：

- 内置 `kindle/data/quickdict.json` 精选小词典（中英常用词，开箱即用）；
- **随包 CC-CEDICT**（`kindle/data/cc-cedict.txt.gz`，约 12.5 万词条，繁简词头都查得到，
  署名见 `kindle/data/CC-CEDICT-NOTICE.txt`）；
- 可选 StarDict：`kindle/dictbuild.py` 生成的 `.idx` / `.dict` 放进 `dictionary/` 自动纳入；
- 查不到时给出候选词，英文短语自动回落到末词重查。

索引在后台预热、进程内缓存，首次查词也不会卡住翻页。

**翻页健壮性**：原生文本控件按块插入正文，不再把整本书撑成十万像素宽的 iframe；
翻页只切章节或页块，键盘事件直接绑在文本控件上，不存在 iframe 事件不冒泡的问题。
滚动模式下按可视行反推当前段落并节流保存进度，窗口缩放不会导致定位失效。

> 阅读进度记在 `bookshelf/progress.json`，划线标注记在 `bookshelf/annotations.json`，
> 书签记在 `bookshelf/bookmarks.json` —— 都是普通 JSON，随时能打开看、能自己改、能备份。
> 数据全程不联网。

### 本地语音合成（朗读 · Coqui TTS）

「朗读」页把文字在本机合成成语音，**完全离线、不上传任何内容**。引擎用
[Coqui TTS](https://github.com/coqui-ai/TTS)（Mozilla Public License 2.0，PyTorch 实现）：

- **中文**：Baker / Tacotron2 模型（普通话女声），约 50 MB；另有 Baker-DCA 变体。
- **多语**：YourTTS，支持中文（zh-cn）且可换说话人，约 120 MB。
- **英文**：LJSpeech 女声，约 40 MB。

用法：在「朗读」页把文字贴进文本框（或到「标注」页点任意一条里的 🔊 按钮，
把那段划线直接读出来），选好声音，点「生成并播放」；也能「下载 WAV」。

声音模型**不在仓库里**，首次用某个声音时由 Coqui 自动下载并缓存到本机
`~/.local/share/tts`，之后不用再下。

> 这是**可选功能**：核心程序不依赖它。要用「朗读」，先装：
> ```bash
> pip install -r requirements-tts.txt      # 需 Python 3.9~3.11
> ```
> 重启 Kindle 桥即可。「朗读」页在没装 TTS 时会明确提示怎么装，不影响其它功能。

#### TTS 排障记录（已修复并验证）

- **`setuptools` 版本把 `pkg_resources` 删了 → 「未安装 Coqui TTS」误报**
  Coqui TTS → librosa 的深导入链需要 `pkg_resources`。当 venv 里的 `setuptools`
  升到移除 `pkg_resources` 的版本（如 84.x）时，旧版 `available()` 只做浅导入
  `import TTS`，看不到深链缺失，会**误报「就绪」**，真正合成时才炸。
  现 `available()` 已改为深导入 `from TTS.api import TTS` 并透传真实失败原因
  （`/api/status` 的 `tts.detail` 字段可见）。`requirements-tts.txt` 已钉死
  `setuptools==69.5.1`（仍自带 `pkg_resources`）兜底。
  **验证**：`/api/status` 返回 `available:true, detail:null, backend:"coqui-tts 0.22.0"`。
- **手动调接口用简称会 400**
  `/api/tts` 的 `voice` 只认正式 ID（`zh-baker` / `zh-baker-dca` / `multi-yourtts` /
  `en-ljspeech`，见 `/api/tts/voices`）。传 `"zh"` 这类简称会被当成模型名去加载而失败。
  已加别名兜底：`zh`/`cn`/`chinese`/`zh-cn` → `zh-baker`，`en`/`english` → `en-ljspeech`。
  桌面界面下拉用的是正式 ID，不会踩到。
- **WSL 上旧版服务「启动即退」（历史服务模式）**
  若 8765 端口已有一个旧版 Kindle 桥进程，`app.py` 自检到端口被占会主动退出（非崩溃）。
  桌面版不使用端口，不会遇到这个问题；如仍需清理旧服务，
  用 `fuser -k 8765/tcp; pkill -f app.py`。

## 一、代码下载

获取项目源码，并确认本机满足前置依赖。

### 1.1 下载打包版（推荐，免配环境）

前往 [Releases](https://github.com/stwof/kindle-bridge/releases) 获取成品：

| 产物 | 适用 | 说明 |
|---|---|---|
| `Kindle-Bridge-x.x.x.exe` | Windows | 单文件版，双击即用，无需安装 Python |
| `kindle-bridge-x.x.x.zip` | 全平台 | 源码包，解压后用启动器运行 |

> 单文件版把只读资源（离线词典、简繁词表）打进 exe，**用户数据（`inbox/`、`export/`、`tools/`）落在 exe 旁边**——把 exe 放哪，就在哪放书、拿结果。

### 1.2 从源码获取

```bash
git clone https://github.com/stwof/kindle-bridge.git
cd kindle-bridge
```

源码运行无需打包：装好 `requirements.txt` 后直接 `python desktop_app.py`；
只有生成单文件 exe 才需要跑一次 `build-desktop.bat`。

### 1.3 前置依赖

| 依赖 | 必需性 | 版本 / 说明 |
|---|---|---|
| Python | 必需 | 核心功能 **3.8+**；启用「朗读」需 **3.9–3.11**（Coqui TTS 不支持 3.12+） |
| OpenCC | 必需（自动安装） | 简繁转换内核。首次启动脚本自动 `pip install`；装不上则回落内置小词表 |
| ttkbootstrap | 必需（自动安装） | 桌面 UI 主题层，MIT。固定 1.10.x；缺库时界面自动退回原生 tkinter 主题 |
| Calibre | 可选 | 阅读 MOBI/AZW3、把 EPUB 投递成 AZW3 时才需要；工具会引导下载，不静默安装 |
| Coqui TTS | 可选 | 本地语音合成；装法见第二章各平台说明 |
| 微信小程序 | 可选 | 手机端另见 `miniprogram/README.md` |

> 历史网页资源（epub.js、JSZip）仍随仓库保留供追溯，桌面版不读取、不打包。
> CC-CEDICT 词库随包提供，无需联网下载。

---

## 二、部署步骤

本章只讲**如何启动桌面程序**。启动后界面与操作见第三章「使用步骤」。

### 2.1 Windows 部署

三种方式任选：

- **A. 单文件 exe（最省事）**：双击 `kindle-bridge.exe`，直接弹出原生桌面窗口。
- **B. 启动器（源码用户推荐）**：
  1. 双击 **`start-kindle-bridge.bat`**；
  2. 首次运行自动安装依赖（OpenCC）；未装 Python 会提示去官网下载；
  3. 原生桌面窗口直接打开，不经过浏览器。
- **C. 命令行**：
  ```bash
  python desktop_app.py
  ```

> 启动器会自动选用项目内的 `.venv`（若已存在）；若用 3.11 的 venv 装了 TTS，朗读功能即生效。
> 需要 Tkinter：Python 官方安装包默认自带；精简版 / 嵌入式 Python 可能缺少 `tkinter` 模块。

### 2.2 macOS / Linux 本地部署

```bash
chmod +x start.sh
./start.sh                 # 启动桌面窗口
./start.sh --section reader  # 直接打开阅读器模块
./start.sh --selftest        # 构建界面后自动退出（冒烟测试）
```

启动器会依次：选用 `.venv/bin/python` 或系统 `python3` → 检查 Tkinter → 缺依赖时自动装 OpenCC → 启动桌面窗口。
无图形会话的服务器上无法使用桌面版；旧版 `app.py` 服务仅作历史兼容保留，不再推荐。

#### 2.2.1 WSL / Linux 图形会话

WSL2 可通过 WSLg 直接跑 Tk 桌面窗口：

```bash
cd ~/projects/kindle-bridge
sudo apt install -y python3-venv python3-pip python3-tk
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
./start.sh
```

纯 headless 服务器没有图形会话，无法运行桌面窗口；旧版 `run.sh` / `Dockerfile` /
`kindle-bridge.service` 只作为历史服务模式保留，不再属于桌面交付路径。

**部署前注意**

- **Python 版本**：Coqui TTS 仅支持 **3.9–3.11**；Ubuntu 24.04 自带 3.12 时另建 3.11 venv。
- **编译依赖**：TTS 的 C 扩展需要 gcc，先 `sudo apt install build-essential python3-dev`。
- **模型下载**：TTS 模型首次合成从 HuggingFace 拉取；外网受限时设 `HF_ENDPOINT=https://hf-mirror.com`。
- **USB 直连探测**：`device.py` 只扫 Windows 盘符，Linux 上失效。可把书放进 `inbox/`，
  简繁、标注、生词、朗读与 EPUB 阅读等纯本地功能完全不受影响。

### 2.3 命令行参数

```
python desktop_app.py [--section reader|library|...] [--book <书架key>] [--selftest]
```

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--section` | `dashboard` | 启动时直接显示某个模块 |
| `--book` | 空 | 配合 `--section reader`，直接打开书架里的某本书 |
| `--selftest` | 关 | 构建全部界面后自动退出，用于无交互冒烟测试 |

---

## 三、使用步骤

桌面窗口打开后即可使用。左侧导航按「总览 → 阅读器 → 书库 → 投递 → 转换 → 朗读 →
公版书 → 笔记生词 → 导出 → 说明」组织，所有模块共用同一套卡片、按钮与反馈。以下为日常操作指引。

### 3.1 连接 Kindle（可选）

用数据线把 Kindle 连上电脑，并在 Kindle 屏幕上点「**允许 USB 连接**」。

> 设备自动识别依赖 Windows；macOS / Linux 下此功能受限。此时可改用**手动挂载路径**或把书直接放进 `inbox/` 文件夹——简繁转换、标注/生词解析、阅读器、朗读等纯本地功能均不受影响。

### 3.2 各功能怎么用

**简繁转换**
- 在「简繁转换」页上传 EPUB / TXT，选择方向（繁→简 `t2s`，或简→繁台湾正体 `s2twp`），点转换后下载结果。
- TXT 自动嗅探编码（UTF-8 / GB18030 / Big5）；EPUB 只动文本节点，标签/样式/图片原样保留。

**标注 / 生词**
- 连上 Kindle 后，进入「标注」页解析 `My Clippings.txt`、进入「生词」页解析 `vocab.db`，导出为 Markdown / CSV / Anki 词库。

**书籍投递**
- 想把 EPUB 送进 Kindle：用「书籍投递」页，推荐**路线 A（本地转 AZW3 再拷贝）**——离线、不碰账号。需要本机装有 Calibre。
- 其它路线（Send to Kindle、KOReader、直接拷 MOBI 家族）见界面内说明。

**本地阅读器**
- 「阅读器」模块自动收拢 `inbox/`、`export/` 与连着设备里的书，点开即读。
- 翻页：工具栏「上一页 / 下一页」或键盘 `←/→`、`PgUp/PgDn`；滚动 / 翻页两种模式可切换。
- 主题（浅/护眼/深）、字号可即时调整；目录、书签、全文搜索集中在右侧面板；进度与划线自动记忆。

**朗读（TTS）**
- 「朗读与有声书」模块把文字贴进文本框，选声音后点「朗读」或「保存 WAV」。
- 未装 Coqui TTS 时界面明确提示安装方式，不再回落到浏览器语音。
- 阅读器内点「朗读」读当前章，选中文字右键「朗读选中文字」只读那一句。

**划词查词**
- 双击正文取词（弹出释义卡）、拖选后自动查词（更新右侧词典页），或右键/工具栏打开词典面板手动输入。
- 词典面板含拼音、释义、来源、联想词、历史、朗读、复制、加入生词本；内置 CC-CEDICT 12.5 万词条，全程离线。
- 生词收藏在 `bookshelf/dict-favorites.json`，再点一次「收藏」即取消。

**公版书库**
- 「公版书库」页检索 Gutenberg / Standard Ebooks / Open Library / 维基文库 / Internet Archive / Feedbooks / ManyBooks / 古登堡澳洲 / Faded Page / 中文经典，取回后落入 `inbox/`。

### 3.3 数据与配置目录

| 目录 / 文件 | 用途 |
|---|---|
| `inbox/` | 放入待投递 / 待转换的电子书，公版书库取回也落这里 |
| `export/` | 所有产物（简繁结果、标注、生词、微信读书格式）落地处 |
| `bookshelf/` | 进度 `progress.json`、标注 `annotations.json`、书签 `bookmarks.json`、界面偏好 `desktop-prefs.json` |
| `dictionary/` | 放入 StarDict 字典（`.idx`/`.dict`），桌面阅读器与 KOReader 共用 |
| `tools/cache/reader/` | MOBI/AZW3 转 EPUB 的缓存（转一次秒开） |
| `~/.local/share/tts`（Linux）/ `AppData\Local\tts`（Windows） | 朗读声音模型缓存，首次使用自动下载 |

**个性化配置**：阅读器主题、字号、排版模式记在 `bookshelf/desktop-prefs.json`，进度与标注沿用原来的三个 JSON，无需改代码。

---

### 微信小程序

`miniprogram/` 下有一个**纯端内运行**的微信小程序：`miniprogram/README.md`。

- **简繁转换 / 标注 / 生词**：与网页版对应，全部在手机本地算，不上传数据。
- **读 EPUB（原生离线阅读器）**：从微信会话里选一个 `.epub` 文件，手机本地解析、本地读，
  **完全离线、不联网**。支持横向滑动翻章、上一章/下一章按钮、目录跳转、进度记忆、
  主题（浅/护眼/深）与字号调节；封面与章节内图片自动内联显示。解析内核见
  `miniprogram/utils/reader.js`（fflate 解包 + 轻量正则抽正文，不依赖 DOM）。

> 小程序跑在手机上，**碰不到插在电脑上的 Kindle**，所以「投递到设备」这类操作仍然只能在桌面端做。
> 小程序的价值是：手机上一键转简繁、随手解析标注和生词，现在还能离线读 EPUB。

## 目录结构

```
kindle-bridge/
├── desktop_app.py          # 桌面程序唯一入口（原生 Tk，无浏览器/HTTP 服务）
├── desktop/                # 桌面版代码
│   ├── ui.py               # 原生界面：10 个模块 + 阅读器排版与交互
│   ├── epubdoc.py          # 纯 Python EPUB 文档内核（章节/目录/搜索/定位）
│   ├── services.py         # 业务适配层：直接调用 kindle/，无 HTTP 包装
│   └── theme.py            # 统一视觉基调与 ttk 样式
├── app.py                  # 旧版 HTTP 服务（历史兼容保留，不再启动/打包）
├── requirements.txt        # 核心依赖（仅 OpenCC）
├── requirements-tts.txt    # 可选：本地语音合成（Coqui TTS，需 Python 3.9~3.11）
├── kindle-bridge.spec           # 打包成单文件 exe（核心）
├── kindle-bridge-tts.spec       # 可选：把 TTS 也打进 exe 的全内置变体
├── kindle/                 # 各功能模块
│   ├── paths.py            # 资源目录 / 数据目录分离（为单文件 exe 准备）
│   ├── hanzi.py            # 简繁转换内核（OpenCC + 异体补丁 + 短语保护）
│   ├── epub.py             # EPUB 容器读写、简繁转换、EPUB 体检
│   ├── tts.py              # 本地语音合成封装（Coqui TTS，可选功能）
│   ├── reader.py           # 本地阅读器后端（bookshelf/元信息/封面/TXT 打包/进度标注）
│   ├── dictdata.py         # 阅读器划词查词后端（内置小词典 + StarDict 查询）
│   ├── zhconv_file.py      # 文件级转换入口（EPUB / TXT）
│   ├── device.py           # Kindle USB 设备识别（ctypes 直连）
│   ├── clippings.py        # My Clippings.txt 解析
│   ├── vocab.py            # vocab.db（SQLite）解析
│   ├── library.py          # 设备书库扫描
│   ├── deliver.py          # 投递到设备（AZW3 转换、拷贝）
│   ├── calibre.py          # Calibre 检测 / 安装包下载 / 命令行调用
│   ├── freebooks.py        # Gutenberg / Standard Ebooks 检索取回
│   ├── classics.py         # 中文经典（chinese-poetry 语料）
│   ├── dictbuild.py        # 生成 KOReader 划词查词用的 StarDict 字典
│   └── data/               # 自带词表（OpenCC 装不上时的兜底）
├── web/                    # 历史网页资源（仅兼容保留，桌面版不读取、不打包）
├── miniprogram/            # 微信小程序源码
├── _test/                  # 回归测试
├── _tools/                 # 抓取语料、打发布包
├── inbox/                    # ← 放电子书，工具会从这里取
├── bookshelf/                    # ← 阅读器的进度与标注（两个 JSON）
└── export/                    # ← 所有产物都落在这里
```

**数据目录约定**：`inbox/` 放待投递的书，`export/` 放产物。都是普通文件夹，随时可以直接打开。

## 常见操作

### 把 EPUB 投进 Kindle

Kindle **原生不认 EPUB**，硬拷 `documents/` 是没用的（系统根本不索引它）。四条路线：

| 路线 | 做法 | 适合 |
|---|---|---|
| **A（推荐）** | 本地转 AZW3 → 拷进设备 | 离线、不碰账号、排版可控 |
| **B** | Send to Kindle 网页 / 邮件 | 零安装，但要联网、要用 `@kindle.com` 地址 |
| **C** | 越狱 + KOReader | 排版、词典、PDF 重排最好，代价是折腾 |
| **D** | MOBI 家族直接拷 | `.mobi/.azw/.azw3/.prc` 本来就能读，零转换 |

路线 A 需要本机装 [Calibre](https://calibre-ebook.com/)（免费），工具会引导你下载官方安装包，
**不静默安装**：不写注册表、不改 PATH，最后一步交给你自己点。

路线 B 在 Tauri 版里可直接在「投递 → 邮件投递」里发信（EPUB 作附件）：
填 Kindle 邮箱 `<设备名>@kindle.com` 与你的 SMTP 信息即可，支持 587 STARTTLS / 465 隐式 TLS。
发件邮箱须先加入亚马逊「已批准的个人文档电子邮件列表」，多数邮箱要用「应用专用密码」。
凭据可用环境变量 `KB_SMTP_HOST/PORT/USER/PASSWORD/FROM` 预置，前端留空即复用；密码不会保存。
Tk 版仍生成 `.eml` 草稿由你手动发送。

TTS 模型首次使用会下载（国内常失败）：可在 `_tools/tts-models.mjs` 里设镜像
（`--mirror https://hf-mirror.com`），或在联网机器 `--export` 后拷到离线机器 `--import`。
缓存目录可用 `KB_TTS_CACHE` 指向预置位置。

### 给 KOReader 做划词查词字典

```bash
python kindle/dictbuild.py
```

从公开词表 [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) 打包出两部
**StarDict** 字典 —— 简体词头版（读简体书用）与繁體词头版（读繁体公版书用），
含拼音与释义。生成后把 `dictionary/` 下两个子文件夹整体拷进 KOReader 的 `dicts/` 目录即可。

> 生成的字典放进 `dictionary/` 后，**桌面阅读器的「查词」也会自动用它**（没放也能查，
> 会先回落到内置小词典），一份数据两处用。

> 词库需在**能联网**的机器上生成；本机若装不了 OpenCC，转换会退回内置小词表。

### 补齐中文经典语料

```bash
python _tools/fetch-chinese-poetry.py
```

下载 [chinese-poetry](https://github.com/chinese-poetry/chinese-poetry)（MIT）正文数据，
支持断点续传，中断后再跑一次即可。

## 开发与测试

**跑完整回归（推荐）**：

```bash
python _test/run-regression.py            # 全跑
python _test/run-regression.py --quick    # 跳过可选的联网项，快很多
python _test/run-regression.py --only reader tts 桌面
```

它会把 Python 业务单测、**桌面版内核/界面冒烟**、小程序测试依次跑完并给一张汇总表。
桌面版回归不再需要浏览器或端口。公版书库那组要联网，在带 SSL 中间人代理的环境里
会以 `CERTIFICATE_VERIFY_FAILED` 失败 —— 脚本会标成「环境受限」而不是算代码有问题。

**Tauri 版阅读器测试（浏览器实测）**：

```bash
python _test/run-regression.py --only 搜索        # 跑搜索相关的前端实测
python _test/run-regression.py --quick --only 搜索  # 跳过（浏览器实测较慢）
```

搜索功能（Tauri 版）在前端用 foliate 的 `view.search()` 完成，**后端零改动**，因此它的验证
是「起真实 Edge + CDP 连真实 EPUB」的浏览器实测，而不是 Python 单测。覆盖去抖时序、搜索取消、
跳转落点精度、命中数上限边界、CBZ 漫画边界、英文大小写不敏感、正文区宽度恒定。

样本由 `_test/v01/gen_fixtures.py` 生成（命中数精确可控的 EPUB、漫画 CBZ、多节大书），
生成物不入版本库，缺了跑一次该脚本即可重建。

**单独跑某一项**：

```bash
python _test/test-hanzi.py     # 繁简转换 + EPUB 体检
python _test/test-zhconv.py    # 简繁转换全链路（含 HTTP 端到端）
python _test/test-reader.py    # 阅读器：bookshelf/封面/TXT 打包/Calibre 转换/进度标注
python _test/test-dict.py      # 划词查词：内置词典命中/大小写/标点/未收录 + HTTP 端到端
python _test/test-tts.py       # 朗读：分句、声音目录、未安装时降级
```

这些脚本都是零依赖的，直接跑就行，失败会打印具体哪条断言不满足。

桌面版单独验证：

```bash
python _test/test-desktop.py                     # EPUB 内核 + 业务适配 + 界面构建
python _test/test-reader-v3.py                   # 阅读设置/三模式/主题切换
python desktop_app.py --selftest                 # 只做界面构建冒烟
python desktop_app.py --section reader --book <书架key>  # 直接打开一本书检查排版
```

旧的 `frontend-smoke.js` / `reader-e2e.js` 只针对历史网页形态，保留在仓库里供追溯，
**不再进入交付与回归路径**。

## 打包发布

### 版本记录

- **v2.2.0（本次）· 阅读器对齐 Koodo + 视觉字体系统**：全局字号/字重/间距/圆角 token 化，
  卡片与控件统一圆角；阅读器新增滚动/单页/双页三模式、「Aa 设置」十项排版参数、
  6 套主题色与亮度、章节滑块与目录高亮、滚轮与快捷键翻页；
  EPUB 解析容忍嵌套 div / 多种编码，短章自动合并，分页改按真实显示行数；
  新增 `test-reader-v3.py`（22 项）覆盖上述交互。
- **v2.1.0 · 界面精修与离线词典**：接入 MIT 许可的 ttkbootstrap 统一 bootstyle 视觉；
  重做分组侧栏、页头层级、卡片间距与按钮反馈，补齐加载遮罩/空状态/非阻塞通知；
  修复阅读器三栏被侧栏请求宽度挤压导致正文不可见的布局缺陷，窄窗自动收起侧栏；
  随包内置 CC-CEDICT（12.5 万词条），新增双击取词、拖选自动查词、常驻词典面板、
  拼音/联想/历史/朗读/复制/生词收藏；新增 `build-desktop.bat` 一键打包与词典界面回归。
- **v2.0.0 · 原生桌面版重构**：入口改为 `desktop_app.py`，取消网页展示与浏览器/端口依赖；
  新增 `desktop/` 原生 Tk 界面（10 个模块、统一美式视觉）、纯 Python EPUB 排版内核、
  原生翻页/目录/书签/搜索/查词/朗读交互；打包 spec 与启动脚本同步切到桌面入口，
  回归改为「业务单测 + 桌面内核/界面冒烟 + 小程序」。`app.py`/`web/` 仅历史兼容保留。
- **v1.6.0 · 阅读器体验增强**：新增书内全文搜索（离线索引 + 命中跳转高亮）、
  真正的书签（增/删/跳转/持久化）、多级目录（嵌套/折叠/当前章高亮）、字体族切换、
  深色/护眼主题覆盖全界面、进度条拖动预览；修复深色主题高亮类名不匹配、重复 `id="toast"`
  两个缺陷。零新增依赖，`kindle/booksearch.py` 为纯标准库模块，随 `app.py` 依赖链自动进 exe，
  spec 无需改动。回归：261 项断言 + 2 套件全通过（含真实浏览器端到端）。
- **v1.5.x**：TTS 深导入检测与 `setuptools` 钉版、目录/文件名英文化、句子级跟读高亮、
  5 个新增公版书源、集成 ebook2audiobook 有声书导出。

```bash
python _tools/make_release.py            # 生成 _release/kindle-bridge-<版本>.zip
```

发布包只含源码、依赖清单、文档和启动器，**不含**任何用户数据
（`export/`、`inbox/`、`tools/`、`corpus/` 都被排除）。

**最简单**：Windows 双击 **`build-desktop.bat`** —— 自动建 venv、装依赖与 PyInstaller、
调用 spec 打包，结束直接给出 `dist\kindle-bridge.exe` 路径。

手动等价命令：

```bash
pip install -r requirements.txt pyinstaller
pyinstaller kindle-bridge.spec
```

产物在 `dist/`。冻结后只读资源（`kindle/data/`）走解包目录，
用户数据（`inbox/`、`export/`、`tools/`）落在 **exe 旁边** —— 这条分界由 `kindle/paths.py` 统一管理。

想要一个**连 TTS 都不用装**的朗读版，用另一个 spec（体积几百 MB 起，需 Python 3.9~3.11）：

```bash
pyinstaller "kindle-bridge-tts.spec"
```

## UI 框架选型（GitHub / PyPI 调研结论）

| 候选 | 许可 | 与本项目契合度 | 结论 |
|---|---|---|---|
| [ttkbootstrap](https://github.com/israel-dryer/ttkbootstrap) | MIT | **样式层**而非新框架：保留原生 `Treeview`/`Text`，`bootstyle="primary"` 一个关键字统一按钮/输入/表格/进度；内置明暗主题、主题化对话框与通知；纯 Python，仅需 Pillow | ✅ **选用** |
| [Sun Valley ttk theme](https://github.com/rdbende/Sun-Valley-ttk-theme) | MIT | 2.5k+ stars、Fluent/Sun Valley 圆角控件与分段选择器，视觉参考（不引入依赖） | ✅ **借鉴设计语言** |
| [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) | MIT | 圆角观感好，但没有原生 Treeview/Text 对等组件，需混用裸 tk 控件造成风格割裂；Canvas 绘制在 Windows 无抗锯齿 | ❌ 不采用 |
| [PySide6 / Qt](https://github.com/PySide/PySide6) | LGPLv3 / 商业 | 控件最完整，但体积大、需重写全部界面、PyInstaller 打包复杂，违背「打包发布简单」 | ❌ 不采用 |
| [pywebview / Electron](https://github.com/r0x0r/pywebview) | BSD / MIT | 本质仍是网页渲染，与「完全独立桌面程序、不依赖浏览器」的要求冲突 | ❌ 明确排除 |

**落地方式**：`desktop/theme.py` 在 ttkbootstrap 的 `litera` 主题上注册项目语义样式
（卡片、标题、徽章、斑马纹表格）；界面代码只引用语义名或 `bootstyle`，颜色集中在色板。
ttkbootstrap 默认会接管原生 tk 控件的 `bg`，因此主题层显式关闭该行为以保留自定义侧栏色。
未安装该库时自动退回原生 `clam` 主题，程序仍可运行。

**缩放与响应式**：字体以点为单位交给 `tk scaling`；侧栏、面板、表格行高、弹窗和封面位
等像素几何统一走 `theme.px()` / 动态 `SPACE` token。窗口创建时先记录系统 DPI 再初始化主题，
「跟随系统 DPI」因此能读到真实值；在「使用说明 → 界面缩放」保存后立即重排，无需重启。
断点按逻辑宽度（物理像素 ÷ 缩放）触发：小于 1120 收窄侧栏，小于 920 改单行导航，
阅读器在小于 1160 时自动收起两侧栏。视觉上把 Sun Valley 的分段选择器、层叠卡片和
明确 hover/focus 态落成项目自己的组件，没有复制其源码或增加依赖。

## 设计取向

- **本地优先**：没有账号、没有云、没有遥测。数据不出机器。
- **桌面唯一入口**：`desktop_app.py` 直接开 Tk 窗口，不启 HTTP、不监听端口、不打开浏览器；
  `app.py`/`web/` 只是历史兼容，不打包、不进入回归。
- **依赖极少**：运行时第三方依赖只有 OpenCC（MIT）与 ttkbootstrap（MIT），其余全是标准库；
  「朗读」的 Coqui TTS、「阅读器」的 Calibre 都是**可选、按需安装**。
- **不破解**：带 DRM 的 kfx/azw 一律只如实标注状态，不做任何解密。
- **不静默安装**：要装什么，先问用户。

## 许可

本项目代码采用 [MIT 许可证](LICENSE)。

第三方组件与数据各自遵循其原有许可，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
本项目不包含、也不分发任何受版权保护的书籍正文。

## 致谢

- [OpenCC](https://github.com/BYVoid/OpenCC) —— 简繁转换字典与算法（MIT）
- [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) —— 中英词典数据（CC BY-SA 4.0）
- [chinese-poetry](https://github.com/chinese-poetry/chinese-poetry) —— 中文诗词与四书五经语料（MIT）
- [Project Gutenberg](https://www.gutenberg.org/) —— 公版电子书
- [Standard Ebooks](https://standardebooks.org/) —— 精校公版电子书
- [Calibre](https://calibre-ebook.com/) —— EPUB / AZW3 转换

## 已知限制

- **Windows 优先**：设备识别用 `ctypes` 直连 USB 大容量存储，macOS / Linux 下
  设备相关功能受限，但简繁转换、标注解析、生词解析等纯本地功能跨平台可用。
- **需要连着 Kindle**：书库、投递这些功能要求设备已连接并被系统挂载。
- 简繁转换的繁体输出采用**台湾正体**；需要港标或大陆正体请自行改 `kindle/hanzi.py`
  里的 `_CC_S2T` 配置（OpenCC 还提供 `s2t` / `s2hk` / `tw2sp` 等）。
- **「朗读」TTS 需 Python 3.9~3.11**：Coqui TTS 依赖的 PyTorch 目前不支持 3.12+。
  本机是更高版本时，请单独建一个 3.11 虚拟环境装 `requirements-tts.txt`。
- **「朗读」不进微信小程序**：小程序跑在手机上，装不了 PyTorch；小程序里要语音
  合成得走微信自己的同声传译插件。桌面端的 TTS 是给电脑上读标注、读段落用的。

