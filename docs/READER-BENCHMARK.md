## 1. 竞品对标：Kindle Bridge 阅读器 vs KOReader

> **📌 后续落地批注（2026-12-23，不改写下方 2026-11-29 核实快照）**：本文件表格保留基准分析时的原始结论，以下条目已在此后落地，行内以「【已落地】」标注。依据 `docs/READER-ROADMAP.md` 状态表与对应提交：
> - **P0-f / F7 跨形态定位串互通**：已落地（`3fd70b6` 等，CFI→spine 映射 + percent 两级兜底 + 双向提示 + lansync 异格式保护；44+19 测试通过）。**原表中「文本载荷反查为主路径」的修法表述已被实测推翻并勘误**，实际采用 CFI→spine 映射。
> - **P0-c / F-01 书内全文搜索（Tauri 侧）**：已落地（`2fc4e69`，`useSearch.ts` 消费 foliate `view.search()`）；Tk 侧原有。
> - **P0-a / F-02 视觉高亮（仅 Tauri 侧）**：已落地（`0a853c4`，`useHighlights.ts` 5 样式 × 6 色 + 跨页连续 + 持久化）；**Tk 侧按 D1 决策未做正文高亮层**，仍只有目录高亮，属部分追平。
> - **P0-b / F-03 自产标注导出**：已落地（`9e858de` 等，md/csv/json 三格式 + 前后文 + Rust 原生保存对话框 + Tk 导出入口），真机五项验证通过。
> - **F-05 沉浸模式 + 迷你进度条**：Tk 侧验收补齐（`bb7f91c`）。

### 1.0 结论先行

**不对标 KOReader 的形态，对标 KOReader 用户的「阅读工作流」。** KOReader 是「设备上的阅读器」（墨水屏原生、触屏、无动画，且**至今无官方 Windows 桌面发行版**），我们的形态是「桌面上的阅读工作台」——**在 Windows 桌面这个位置上是独占的**。两者不争夺同一位置，但**KOReader 用户的三条底线要求会直接决定我们是否被换掉：能不能搜、能不能高亮、自己的标注能不能导出**。

这三条的现状比预期更微妙：核对代码后发现，**Tk 原生版（当前正式交付形态）已有全文搜索和阅读器内朗读**，缺的是 Tauri 版；而**选区高亮与自产标注导出是两种形态都真的没有**。所以 P0 不是「从零做三个功能」，而是「**两处能力断层 + 一处全局缺失**」：

| 优先级 | 事项 | 真实状态（代码核实） | 难度 |
|---|---|---|---|
| **P0-f** | **跨形态定位串互通（双向兜底 + 双向提示）** | **团长定级 P0（1–1.5 人日，与 P0 其他四项同在批次 1b）**：判据是「**是否静默损坏用户数据**」，不是「是否像阅读器」。**最隐蔽的一条**：Tauri 写的 CFI 进度在 Tk 打开时**静默归零**（`reader.py:535/539`，无任何提示）。第二条：Tk 写的 `kb:` 书签/笔记在 Tauri 点不动无兜底（进度那路已有兜底）。**修法 = 文本载荷反查为主路径 + percent 回落兜底**。范围仅 EPUB、不丢数据。**编号与 PM 路线图统一**（其 F-21 收敛治理 P1 对应本报告 F-22） | **1–1.5 人日** **【已落地 2026-12-14：P0-f，CFI→spine 映射；原「文本载荷反查」修法已被推翻，见顶部批注】** |
| P0-a | **选区高亮（颜色 + 跨页）** | 两种形态**都没有**（Tk 的 `_highlight_toc()` 只加粗目录当前章，非正文高亮；Tauri 仅纯文本笔记） | 中 **【已落地 2026-12-03：仅 Tauri 侧 F-02；Tk 侧按 D1 决策未做，属部分追平】** |
| P0-b | **自产标注导出** | 两种形态**都没有**（exporter 已有 md/csv/json 导出器，但数据源是 Kindle clippings，不是自产标注） | **低**（管道已通，只差数据源） **【已落地 2026-12-14：F-03，真机五项验证通过】** |
| P0-c | **Tauri 版补全文搜索（全部可搜文本的格式）** | **Tk 版已有**（epubdoc.py:430，仅 EPUB 文本层）；**后端已有完整倒排索引**（`kindle/booksearch.py` 289 行，中文 2-gram postings、LRU 3 本、容量闸门、有专项测试，但只吃 EPUB、只被 legacy `app.py:936` 调用）；Tauri 前端零接入。**CBZ 漫画例外**：读得了但搜不了（页内无文本） | **已选型：foliate 前端 + CFI**（低） **【已落地 2026-12-02：F-01，Tauri 侧接入 `useSearch.ts`】** |
| P0-d | **Tauri 版补阅读器内朗读** | **Tk 版已有**（选区朗读 + 整章朗读，走 tts.synth/Coqui），Tauri 版缺 | 低 |
| **已具备诊断、待补指引**（原 P0-e，已降 P1） | **扫描版 PDF 的替代指引** | **「不装死」这条底线今天已经守住**（`kindle/reader.py:596` 已返回「PDF 没有可提取的文字（可能是扫描版，暂不支持 OCR）」→ `Reader.tsx` 的 `reader-error` 面板展示）；**真正缺的只有第三步「替代指引」**（Calibre 转换 / 另找文字版 / 放进 inbox 由我们转）。**我们明确不做 OCR / K2pdfopt 级重排**——这一步的价值恰恰是「不做 OCR 之后给用户一条出路」 | **0.2 人日**（一行文案 + 一条引导，后端零改动前端零新增组件） |

**最关键的结论有两句**：
1. **前三问（能不能搜、能不能高亮、能不能导出）的答案，一半已经在我们的代码里**（booksearch.py 的倒排索引、exporter.py 的导出器、Tk 版的搜索与朗读面板），只是还没接线。**接线成本远低于做一个新功能。**
2. **P0-f 是本轮唯一「不是缺功能、而是功能坏了」的项

反过来，KOReader 有而我们**不该追**的有明确一整类：**它的设备端强项（墨水屏优化、触屏手势、休眠唤醒、翻页动画）对 Win11 桌面「形态不适用」，不是差距**；此外还有 FTP/SSH/RSS/Wallabag 生态、插件市场。这些是设备端约束的产物，抄进来只稀释资源。

我们的差异化不在「功能更多」，在五处 KOReader 不做或做不了的地方：**独占 Windows 桌面形态**（KOReader 无官方 Windows 版，**且在桌面场景根本没有官方对手**）、**零云零 OAuth 的本地数据通路**（KOReader 的跨端同步全靠 Readwise/Joplin/Memos/Flomo 等第三方账号，**Windows 上无人覆盖**）、**MOBI/AZW/AZW3/PRC 零转换直读**、**中文诗词合集结构化重建**、**「检索→阅读→查词→投递 Kindle」单机闭环**。

---

### 1.1 口径说明（重要：清单与代码核实有出入，先对齐）

团队给出的「我们明确缺失」清单，**是以 Tauri 前端为口径**的。逐文件核对 Tk 原生版后，发现 5 处需要修正——这些不是「从未做过」，而是**双形态能力断层**：

| # | 清单口径 | 代码核实结果 | 修正结论 |
|---|---|---|---|
| F1 | 无全文搜索（foliate search.js 未接） | **Tk 版有**：`desktop/epubdoc.py:430` 定义 `search(query, limit=200)`（章节/段落全文扫描，返回命中上下文+章节+locator）；`desktop/ui/pages/reader.py:355` 有「搜索」侧栏页签、`:1069 search_book()`、`:368` 命中跳转 `_goto_hit`。**但仅覆盖 EPUB 文本层**（走 epubdoc.py），对 foliate 直读的 MOBI/PDF 不生效。**Tauri 版无**（app/src 下无 search 文件） | 「Tk 有 / Tauri 无」的**形态断层**，且**两侧覆盖格式不同**；不是能力空白 |
| F2 | 无阅读器内 TTS 朗读 | **Tk 版有**：`reader.py:998 speak_selection()`（选区朗读）、`:1006 speak_page()`（整章朗读），均走 `svc.tts_synth`（系统语音 + Coqui）。**Tauri 版无**（tts.js 未接，TTS 只对 Tools 面板粘贴文本生效） | 「Tk 有 / Tauri 无」的**形态断层**；但 Tk 版是「朗读选区/整章」，不是逐句跟读 |
| F3 | 无插件面板 | **Tk 版有**：`desktop/ui/pages/guide.py:117 _open_plugins()` 插件管理弹窗（内置项只读 + 用户 JSON 插件）。**Tauri 版无** | Tk 已有，Tauri 缺 UI |
| F4 | 无局域网同步 UI | **Tk 版有**：`guide.py:163 _open_lansync()` 局域网同步弹窗（默认关闭、用户主动开启才监听端口）。**Tauri 版无** | Tk 已有，Tauri 缺 UI |
| F5 | 阅读统计（reading-stats.json，Tk 版有） | **Tk 版有采集与落盘**（`desktop/ui/mixins/viewmix.py:163 _flush_reading_stats()` 切书/离开时累加时长与页数），但**全项目未找到展示 UI**（`services.reading_stats()` 有服务、grep 无 UI 调用） | Tk 有数据无 UI，Tauri 无采集无 UI |
| F6 | 后端无全文搜索资产 | **后端已有完整资产**：`kindle/booksearch.py`（289 行，纯标准库）实现中文 2-gram postings 倒排、进程内 LRU 3 本、按 mtime 自动失效、容量闸门（章节 ≤2000 / 正文 ≤20MB / 索引 ≤64MB / 单段 ≤4000 字）、命中返回 href+spine+段号+前后文；`app.py:259` 暴露 `/api/reader/search`，`app.py:936` 调用，**`_test/test-search-bookmarks.py:189/194` 有专项测试**。**Tauri 链路完全没接** | 「无全文搜索」只对 Tauri 前端成立，**对后端资产不成立**；且它已给出「命中→DOM Range 高亮」的完整设计（见下） |
| F7 | 两端能力对等 | **不对等**：两端共用同一份 `progress.json` / `bookmarks.json` / `annotations.json`（`kindle/reader.py:42-45`、`desktop/services.py:266/274`），但**写入互不兼容的定位串**——Tk 写 `kb:href:para:char`（`epubdoc.py:159-160`），Tauri 写 foliate CFI（`useMarks.ts:80` `v.getCFI(...)`）。**口径（团长拍板）：不是推翻「定位串体系归一」决策，而是那个决策的代价必须被显式处理**——D1 决策仍是 CFI 主体系 / `kb:` 遗留 / 不迁移 / 不统一体系。<br>**失效清单（范围仅 EPUB，不丢数据）**：<br>· **① Tauri CFI 进度 → Tk 打开时静默归零**（`reader.py:535` → `:539` `self.chapter, self.para = 0, 0`，**无任何提示**）——**唯一静默失效的一条**；<br>· **② Tk `kb:` 书签/笔记 → Tauri 点不动且无兜底**（`useMarks.ts:115` `jumpTo` 只 `goTo(cfi)`）——**进度那路 Tauri 侧已有兜底**（`useReaderRuntime.ts:133-160`），缺的只有书签/笔记这一路；<br>· ③ 附：**Tauri CFI 书签在 Tk 点不动 → 显式报错**「这个书签的定位已失效」（`reader.py:1063`），**不丢数据**，该方向定级中低；<br>· **Tauri 写的数据 Tauri 读得动**（foliate `goTo()` 接受标准 CFI）——**这不是问题**；<br>· **范围仅 EPUB**：Tauri 直读 MOBI 的书在 Tk 版连书都打不开，不构成「书签失效」场景；<br>· **不是「进度互相覆盖」**：`kindle/reader.py:664 save_progress` 按 key 存单条记录，同 key 后写覆盖先写是正常场景，progress.json 按 key 分记录并存、不是互相污染；<br>· **但 lansync 的 LWW 合并会主动破坏另一端的串**（`lansync.py:71 merge_progress` 整条记录含 cfi 按 at 取新）；<br>· **实测已混存**：`progress.json` 20 条 = 13 条 CFI + 7 条 `kb:` | **P0-f「跨形态定位串互通（双向兜底 + 双向提示）」**——**半数场景失效且无提示**，但**不丢数据**；属「**静默损坏用户数据**」，按团长确立的严重性判据列 P0（编号与 PM 路线图统一；其 F-21 收敛治理 P1 对应本报告的 F-22） **【已落地 2026-12-14：P0-f 双向兜底 + 双向提示 + lansync 异格式保护】** |

**这七处修正改变了四件事**：(1) P0 的实现难度整体下调，因为有可参照的同族实现与已测试的后端资产，不是从零设计；(2) 「双形态分叉」从风险条目升级为**当前最紧迫的结构性风险**，且**功能漂移是已经发生的事实**（见 1.6 风险 3）；(3) 差距表必须按双形态标注，不能只写「我们有/我们无」；(4) 全文搜索的技术路线**已选型**（见 1.4 P0-c）。

**另一处必须点明的架构事实**：两种形态的阅读内核完全不同——**Tk 版是自研 `desktop/epubdoc.py`（EPUB→章节→段落 blocks→Tk Text 渲染，纯 Python 解析，定位串 `kb:href:para:char`）；Tauri 版是 foliate-js（JS 内核 + CFI 定位）**。所以「把 Tk 的搜索搬到 Tauri」并不可行，但**行为基线可以直接照抄**（命中列表 + 章节 + 上下文 + 跳转）。

---

### 1.2 能力对照表

图例：✅有｜⚠️部分/有条件｜❌无｜➖形态取舍，不追｜**粗体**＝该格为本次新核实结论

#### A. 格式支持

| 能力项 | KOReader | Kindle Bridge（Tk 正式版 / Tauri 版） | 判定 |
|---|---|---|---|
| EPUB（可重排） | ✅ | ✅ / ✅ | 追平 |
| MOBI | ✅ 内置解析 | ✅ / ✅（Tauri 直读） | 追平 |
| **AZW3 / AZW / PRC** | ⚠️ 依赖 calibre 转 EPUB 后阅读 | ✅ / ✅ **BOOKMOBI 魔数识别，原文件直读，不经 calibre/sidecar** | **差异化（反超）** |
| FB2 | ✅ | ✅ / ✅ | 追平 |
| 漫画 CBZ | ✅ 固定版式 | ✅ / ✅（comic-book 已接，**读得了**）——但**搜不了**（页内无文本，见 1.4 P0-c） | 追平（**读 ✓ / 搜 ✗**） |
| 固定版式 PDF | ✅ | ⚠️ / ⚠️ 已接 fixed-layout，但业务链路统一走 pypdf 抽文字层 → 转 EPUB，**版式丢失** | P1 |
| DjVu / CBT / CHM / DOC / RTF / HTML / ZIP 归档 | ✅ | ❌ / ❌ | 不追（长尾） |
| TXT / Markdown | ✅ TXT | ✅ / ✅（Tauri 支持 MD） | 追平 |
| **中文诗词合集结构化重排** | ❌ 无对应能力 | ✅（reflow.py 生成 8 卷 + 诗题两级 NCX、.poem/.author 类名）/ ✅ | **差异化（反超）** |

#### B. 扫描版 PDF 与版式还原

| 能力项 | KOReader | Kindle Bridge | 判定 |
|---|---|---|---|
| 扫描版 PDF 可读 | ✅ 内置 K2pdfopt 重排（裁边/双栏/重排） | **⚠️ 已具备诊断提示、待补替代指引**（原判「直接失败」已修正）：`kindle/reader.py:596` 已返回「PDF 没有可提取的文字（可能是扫描版，暂不支持 OCR）」，经 `useReaderRuntime.ts:77` 抛出、`Reader.tsx` 的 `reader-error` 面板展示——**「不装死」这条底线已守住**，但**缺「替代指引」这一句**（P1，0.2 人日） | **追平（P1，非 P0）** |
| PDF 裁边 / 双栏识别 | ✅ K2pdfopt | ❌ | P2（成本极高） |
| 高亮写回 PDF / 从 PDF 导入高亮 | ✅ | ❌ | P1 |
| 文字层 PDF 抽取 | ⚠️ 混合策略 | ✅ pypdf 抽文字层 → 按页分章转 EPUB | 追平 |

#### C. 排版精细度

| 能力项 | KOReader | Kindle Bridge | 判定 |
|---|---|---|---|
| 字号 / 行高 / 段距 / 对齐 | ✅ 任意页边距、行距覆盖 | ✅ 12–34px / 1.2–2.6 / 0–2.5em / 左对齐+两端 | 追平 |
| 外部字体注入 | ✅ | ⚠️ 3 档内置（宋/黑/等宽），**无自定义字体文件加载** | P1 |
| 书内样式覆盖 | ✅ | ✅ CSS 注入覆盖，5 套主题 + 自定义 | 追平 |
| 多语言断词词典 | ✅ | ⚠️ hyphens auto，**无独立词典机制** | P2 |
| 中文排版细节 | ⚠️ 通用排版 | ✅ 首行缩进 2em、标题居中、poem/author 专用类、引用块左边框 | **差异化** |

#### D. 导航与定位

| 能力项 | KOReader | Kindle Bridge | 判定 |
|---|---|---|---|
| 目录树 | ✅ | ✅ TocTree 可折叠、点击跳转、当前项高亮 / ✅ | 追平 |
| **书内全文搜索** | ✅（形态待验证） | **✅ Tk 版已有（已核实）**：`desktop/ui/pages/reader.py:355-369` 搜索标签页（输入框 + 「查找」按钮 + 命中/章节两列结果树）+ `:1069 search_book()` 调 `desktop/epubdoc.py` 的 `EpubDocument.search()`（纯标准库 EPUB→段落/目录/搜索），定位串 `kb:href:para:char`，**只覆盖 EPUB 文本层** / **❌ Tauri 版完全没有** | **追平（P0-c）** **【已落地 2026-12-02：Tauri 侧 F-01 已接入，此「❌ Tauri 版完全没有」为历史快照】** |
| 搜索的**命中完整度** | ✅ 全量列出（Page Browser/全文搜索） | **形态限定**：⚠️ **仅 Tk 版落后 KOReader 一档**——Tk 版每段只报一个命中（`epubdoc.py:439` `pos = low.find(q)` 取首次出现，一段内同词出现三次只报一条）；**Tauri 版不落后、反而更强**——foliate `search.js` 是**全量 yield**（同段多次全部列出）+ `Intl.Segmenter` 分词 + 可配 `matchCase`/`matchDiacritics`/`matchWholeWords**，**按 foliate 更强语义对齐，不是与 Tk 对齐** | **Tk 版专属**（P1，随 P0-c 一并修；**Tauri 侧不需修——按 foliate 语义保持此优势**） |
| 用户自建 TOC 章节 | ✅（Page Browser 内建） | ❌ 只能对诗词合集自动生成两级 | P2 |
| **Book Map（全书鸟瞰）** | ✅ 含已读/书签/高亮/笔记/历史位置/每页停留时长 | ❌ / ❌ | **追平（P1）** |
| **Page Browser（页面缩略图网格）** | ✅ | ❌ / ❌ | 追平（P1） |
| 回到上次位置 | ✅ | ⚠️ 进度已存 cfi+percent+chapter，无显式「上次位置」入口 | P1（入口成本极低） |
| 固定页面 pin / 隐藏 flow 区间 | ✅ | ❌ / ❌ | P2 |

#### E. 标注与笔记

| 能力项 | KOReader | Kindle Bridge | 判定 |
|---|---|---|---|
| 书签 | ✅ | ✅ cfi+章节+摘录预览 / ✅ | 追平 |
| 纯文本笔记 | ✅ | ✅（Tk：选区「加入标注」）/ ✅（Tauri：选区文本+cfi+章节） | 追平 |
| **选区高亮（含颜色）** | ✅ 多色高亮样式 | ❌ / ❌ **两种形态都只有纯文本，没有正文高亮层**（已验证：Tk 版 `_highlight_toc()`（reader.py:885）只把当前章在**目录**里加粗，是目录定位反馈，不是正文高亮；Tk 全文只有 `toc_tree` 的 current/sub 与 `para_start` 三个 tag，无选区高亮 tag） | **追平（P0-a）** **【已落地 2026-12-03：仅 Tauri 侧 F-02；Tk 侧仍无正文高亮层，属部分追平】** |
| 跨页长高亮 | ✅ | ❌ / ❌ | 追平（并入 P0-a，不单独计工作量） **【已落地 2026-12-03：仅 Tauri 侧，同 P0-a】** |
| 高亮样式管理 | ✅ | ❌ / ❌ | P1 |
| 笔记 marker 锚点图标 | ✅ | ❌ / ❌ | P2 |

#### F. 导出与数据出口

| 能力项 | KOReader | Kindle Bridge | 判定 |
|---|---|---|---|
| 标注导出 TXT/MD/HTML/JSON | ✅ | ❌ **自产标注导不出**。**导出器与 UI 已有**（`exporter.py` 有 `highlights_markdown/csv/json/weread_text`；Tk export.py 有「标注 Markdown 合集/CSV/JSON」菜单），**但 `services.collect()` 的 highlights 数据源是 `device.clippings`（Kindle 导入的 clippings），不含 `annotations.json` 自产标注** | **追平（P0-b，难度低）** **【已落地 2026-12-14：F-03，三格式 + 前后文 + 原生保存对话框】** |
| 导出到第三方笔记（Joplin/Readwise/Memos/Flomo/XMNote） | ✅ 插件 | ❌ / ❌ | P2 |
| 生词本导出 Anki | ⚠️ 清单未列 | ✅ Markdown/CSV/JSON/Anki / ✅（Tools 页有导出入口） | **差异化** |
| 书库导出 | ⚠️ 清单未列 | ✅ Markdown/CSV/JSON（`export.books`）/ ✅（Tools 页） | **差异化** |

> **P0-b 的关键结论**：这不是「从零做导出」，而是**已有导出器 + 已有 UI，缺一个数据源接线**。`collect()` 里把 `annotations.json`（kb_core 已有 annotation.add/list/remove）并进 `highlights.groups`，导出立刻可用。这是全表投入产出比最高的一项。
>
> **【已落地 2026-12-14：F-03】** 实际实现走 `kindle/exporter.py` 三个纯函数 + 四层链路 + Rust `save_text_file` 原生保存对话框（Tk 侧同步加导出入口），而非直接改 `collect()`；md/csv/json 三格式含前后文，真机五项验证通过。

#### G. 词典

| 能力项 | KOReader | Kindle Bridge | 判定 |
|---|---|---|---|
| 本地词典 | ✅ StarDict | ✅ quickdict + CC-CEDICT 12.5 万条 + 用户自建 StarDict(.ifo/.idx/.dict) / ✅（双击或工具栏「查词」→ api.lookup） | 追平（我们更厚） |
| **繁简转换查词** | ❌ 无对应能力 | ✅ hanzi.py / ✅ | **差异化** |
| Wikipedia 查词 | ✅ | ❌ / ❌ | P2 |
| 在线翻译（Google Translate） | ✅ | ❌ / ❌ | 不追（需联网 + 外部依赖） |

#### H. 朗读

| 能力项 | KOReader | Kindle Bridge | 判定 |
|---|---|---|---|
| 阅读器内朗读 | ⚠️ 官方手册未在本清单核实（**待验证**） | **✅ Tk 版已有**（选区朗读 + 整章朗读，走 tts.synth 系统语音/Coqui）/ **❌ Tauri 版无** | 追平（P0-d，难度低） |
| 高质量离线语音后端 | ⚠️ 待验证 | ✅ 系统语音 + Coqui（`tts.synth` 就绪） | **差异化（反超候选）** |
| 逐句跟读 + 跟读高亮 | ⚠️ 待验证 | ❌ / ❌ | P2（foliate tts.js 可支撑） |

#### I. 统计

| 能力项 | KOReader | Kindle Bridge | 判定 |
|---|---|---|---|
| 阅读时长/页数统计 | ✅ Reading Statistics 插件 | ⚠️ **Tk 版有采集无 UI**（`viewmix.py:163` 累加到 reading-stats.json，grep 无展示页）/ ❌ Tauri 版无采集 | 追平（P1，采集已在，补 UI 即可） |
| 每页停留时长喂 Book Map | ✅ | ❌ / ❌ | P1（依赖 Book Map） |
| 生词本 / 词汇统计 | ⚠️ 清单未列 | ✅ vocab 词汇本 + 查词计数 | 差异化 |

#### J. 生态集成

| 能力项 | KOReader | Kindle Bridge | 判定 |
|---|---|---|---|
| calibre | ✅ 插件式：搜元数据、无线收书 | ✅ 转换 + 投递 + inspect（`calibre.state`/`inbox.convert`/`deliver.run` 四路线 native/azw3/koreader/clean） | 追平 |
| **公版书检索 → 排队 → 投递** | ❌ 无此闭环 | ✅ free.search / free.enqueue / deliver.eml / smtp | **差异化（反超）** |
| 投递到越狱 KOReader 的 EPUB 整理 | ⚠️ 不适用 | ✅ `deliver.py:391 stage_koreader()`（路线 C） | 差异化 |
| OPDS 浏览 | ✅ | ❌ / ❌（foliate opds.js 已内置未接） | P2 |
| Wallabag / RSS / FTP / SSH | ✅ | ❌ / ❌ | 不追 |
| 插件系统 | ✅ 成熟生态 | ⚠️ **后端 plugins.py 齐备（theme/booksource/dictionary/format 4 扩展点）+ Tk 版已有管理面板** / Tauri 版无面板 | 追平（P1，只差 UI） |
| **插件扩展点价值分布** | ✅ 生态分工清晰，各扩展点都有真实用户 | ⚠️ **4 个扩展点里 2 个与我们内置能力重叠**：theme 与内置 5 套主题 + 自定义重叠、format 与 MOBI 直读 / TXT·PDF 转换链路重叠；**真正有价值的是 booksource（公版书源）与 dictionary（自建词典）** | **已定：对外只开放书源 + 词典两个**（见 1.4.1） |
| OTA 更新 | ✅ | ⚠️ 有 updater.py | 不追 |

#### K. 平台形态

| 能力项 | KOReader | Kindle Bridge（Tk 正式版 / Tauri 版） | 判定 |
|---|---|---|---|
| **Windows 桌面正式发行** | ❌ **无官方 Windows 版**（已验证：v2026.07.1 官方渠道仅设备端 zip + 桌面 Linux AppImage/deb/Flatpak + Android APK/F-Droid + macOS/Linux 开发模拟器；中文站下载页同样只有设备端 + 桌面 Linux 两条） | ✅ / ✅ **Tk 原生版（正式交付，10 页）+ Tauri v2 版** | **形态独占优势（我们独占 Windows 桌面）** |
| 桌面 Linux / macOS | ✅ AppImage/deb/Flatpak / ✅ | ❌ / ❌ | ➖ 形态不同 |
| 墨水屏设备（Kindle/Kobo/PocketBook/reMarkable/Cervantes） | ✅ 原生优化 | ❌ | ➖ 不追（形态不同） |
| 移动端（Android / iOS） | ✅ Android | ❌ | ➖ 不追 |
| 触摸手势 / 翻页动画 / 墨水屏优化 | ✅ 专精 | ❌ | ➖ 不追 |

#### L. 同步

| 能力项 | KOReader | Kindle Bridge | 判定 |
|---|---|---|---|
| 官方云同步 | ⚠️ 清单未列（社区方案 KOReaderSync 待验证） | ❌ / ❌ | P2 |
| 跨端同步（第三方笔记服务） | ✅ Joplin/Readwise/Memos/Flomo/XMNote（**全部需第三方账号 + OAuth**） | ⚠️ **零云替代路径**：本地导出（MD/CSV/JSON/Anki）+ 局域网同步（lansync.py LWW + /api/progress），**无 OAuth、无云账号**；Tk 版已有同步面板，Tauri 版无入口 | **差异化（KOReader 在 Windows 桌面 0 覆盖）** |
| 局域网进度同步 | ❌ | ⚠️ **Tk 版已有面板**（`guide.py:163`，默认关闭、用户主动开启才监听）/ Tauri 版无入口；lansync.py LWW + /api/progress 已实现 | 追平（P1，Tauri 补 UI） |
| 多设备进度一致性 | ✅ | ❌ / ❌ | P2 |

#### M. 性能与形态取舍

| 能力项 | KOReader | Kindle Bridge | 判定 |
|---|---|---|---|
| 冷启动 / 资源占用 | ✅ 极轻（墨水屏原生） | ⚠️ Tk 版单进程轻量；Tauri 版 = WebView + Rust sidecar + Python 业务层三进程，**桌面够用但明显更重** | 接受（桌面场景） |
| UI 动画 | ✅ 无（墨水屏约束） | ✅ 无动画需求，也未做翻页动画 | 不追 |
| 上游依赖风险 | ✅ Lua 内核自持 + 插件生态 | ⚠️ 依赖 foliate-js（**MIT，单人上游 John Factotum**），search/tts/opds/overlayer/quote-image 五个现成模块全押在它身上 | 风险项（见 1.5 风险 2） |
| 商业许可约束 | AGPL-3.0，闭源商业化受限 | ✅ **分发链路**以 MIT/Apache 为主（foliate-js / Tauri / React），Python GUI 用 **tkinter**（标准库，PSF License）；**分发链路无 copyleft 传染**（PySide6 属历史 POC 遗留，在 spec 的 excludes 内不打包、不进交付链路） | **差异化（商业层）** |

---

### 1.3 我们的真实优势（6 条，均可验证）

**优势 0：独占 Windows 桌面形态，且桌面场景无官方对手**
- **是什么**：KOReader **至今没有官方 Windows 桌面发行版**（已验证：v2026.07.1 官方渠道仅设备端 zip + 桌面 Linux AppImage/deb/Flatpak + Android APK/F-Droid + macOS/Linux 开发模拟器；中文站下载页同样只有设备端 + 桌面 Linux 两条）。我们是 Windows 桌面原生交付（Tk 原生版 10 页 + Tauri v2 版）。**关键补充：KOReader 不只是「不做 Windows」，而是它在桌面场景根本没有官方阅读器对手**（只有 Linux/macOS 的开发模拟器）。
- **为什么 KOReader 做不到或不愿做**：KOReader 的技术栈是 Lua + 自研 C 排版内核，为墨水屏设备（Kindle/Kobo/PocketBook/reMarkable/Cervantes）与桌面 Linux/macOS 优化；它没有 Windows 原生构建，也没有动机为一个「要装第三方阅读器的人」去维护 Win32 打包与签名链路。
- **对用户意味着什么**：Windows 是中国 Kindle 用户的母机（大量 AZW3/PRC 书躺在 Windows 上），「在 Windows 上把书读完并送进 Kindle」是一条 KOReader 结构上无法覆盖的路径。**这是形态独占，不是功能领先**——它决定了我们在哪竞争，不决定我们赢不赢。

**优势 1：Kindle 私有格式零转换直读**
- **是什么**：AZW3 / AZW / PRC / MOBI 由 foliate-js mobi.js 按 BOOKMOBI 魔数直接解析原文件，不落中间转换产物，不依赖 Calibre（`useReaderRuntime.ts:62 directMobi` 分支）。
- **为什么 KOReader 做不到或不愿做**：KOReader 是设备端软件，自身没有完整的 AZW3/DRM 处理链，官方路径是把书交给桌面 calibre 转成 EPUB/KF8 再传进设备——用户必须装并运行 calibre。设备端内存与存储都不适合跑转换器，这是它的架构性约束。
- **对用户意味着什么**：从 Kindle 生态扒出来的书（AZW3 是国内 Kindle 用户最常见的自有格式）拖进来就能读；走 KOReader 路线，用户要先装 calibre、排队转换、再传设备。**这是我们最硬、最难被抄的一条**——它不是 UI 功能，而是架构选择。

**优势 2：中文诗词合集的结构化重建 + 中文排版细节**
- **是什么**：reflow.py 识别「一堆诗挤成单段的乱 EPUB」，重排为 8 卷 + 诗题两级 NCX，并注入 .poem/.author 专用类名配合主题（首行缩进 2em、标题居中、引用块左边框）。
- **为什么 KOReader 做不到或不愿做**：KOReader 的排版内核面向多语言通用出版物，做的是「把已有结构渲染好」；「从无结构纯文本推断卷/篇/诗层级」是内容理解问题不是排版问题。它不会进主线。
- **对用户意味着什么**：中文古籍/诗集从「一大坨」变成可按卷、按诗导航的可读电子书——「读得像一本书」而不是「读得像一个 txt」。这是垂直深度，KOReader 结构上做不了。

**优势 3：桌面端「检索 → 阅读 → 查词 → 投递 Kindle」单机闭环**
- **是什么**：free.search/free.enqueue（公版书检索排队）→ 阅读器 → 双击查词（12.5 万条 CC-CEDICT + 用户 StarDict + 繁简转换）→ deliver.eml/smtp（投递 Kindle，含 stage_koreader 路线）→ export.books（书库导出 MD/CSV/JSON）+ 生词本 Anki 导出，全在同一 App、同一套 kb_core 业务层。
- **为什么 KOReader 做不到或不愿做**：KOReader 是「阅读器」不是「书房」。它的 calibre 集成是插件级单点（搜元数据、无线收书），没有「公版书检索排队 + 把成品投回自己的 Kindle」这一整条，也不做 Anki 生词本这种学习闭环——那是 Anki 生态的职责。
- **对用户意味着什么**：用户不用在 4 个软件之间倒书、倒标注、倒生词。这是 KOReader 用户真实的痛点，也是我们最该放大的主线。

**优势 4：零云、零 OAuth 的本地数据通路**
- **是什么**：我们的跨端数据通路是**本地导出（Markdown/CSV/JSON/Anki）+ 局域网同步（lansync.py，LWW + /api/progress）+ 生词本**，全部走本地文件与局域网，**不需要任何云账号、不需要 OAuth、不外传阅读数据**。
- **为什么 KOReader 做不到或不愿做**：KOReader 的跨端同步路径**全部依赖第三方笔记服务的账号体系**——Joplin / Readwise / Memos / Flomo / XMNote，每一条都要用户注册、授权（OAuth）、把标注交给外部服务器。KOReader 在设备上很干净，但一旦要跨端，它就把数据交给了第三方。**而且这些第三方笔记服务在 Windows 桌面上根本没有官方对手覆盖**——KOReader 自己也没有 Windows 版，等于整条路是空的。
- **对用户意味着什么**：在「不想把阅读历史和标注交给第三方账号」的用户群体（隐私敏感、公域/机构部署、离线阅读场景）里，**KOReader 的同步路径在 Windows 上是 0 覆盖，我们是唯一可用的**。这是本轮对标中**最被低估的差异化窗口**——它不需要任何功能对标，只需要把已有的本地通路做好（当前只差 Tauri 侧 UI 入口）。

**优势 5：分发链路无 copyleft 约束 + 可商业化 + 可自持上游**
- **是什么**：foliate-js 为 MIT（LICENSE 已核对，John Factotum）；Tauri v2 / React / Rust 栈均为宽松许可；**Python 侧 GUI 用 `tkinter`（标准库，PSF License）**——**不是 PySide6**；**实际分发链路无 GPL/AGPL 组件**。**（限定说明：本条讲的是「分发链路」——若第三方把 LGPL 组件内联进产品，结论需重新评估；我们现状是 tkinter/PSF + MIT/Apache，PySide6 只在 `_poc/` 与 spec excludes 里、不进包。）**
- **为什么 KOReader 做不到或不愿做**：KOReader 是 AGPL-3.0，任何基于其代码的闭源商业化都要开源或购买商业授权——这是它保障生态开放的刻意选择，也是它的商业化天花板。
- **对用户意味着什么**：对 B 端/机构采购与商业发行，我们不存在 KOReader 无法回避的许可风险；且 MIT 上游意味着我们可以自行 fork 并按自己节奏改 foliate-js，不必等上游排期——这恰好是对冲「单人上游」风险的底气。

---

### 1.4 能力差距分级

#### P0 — 缺失即「不像一个阅读器」，用户会直接流失

**闭环摊开（与路线图 §7「批次 1 的排期依据」同源，两份文档用同一套论证）**：

| 环 | 对应项 | 说明 |
|---|---|---|
| **读**（找得到） | F-01 全文搜索 | KOReader 有、Tauri 无——搜索是「读长书」第一需求，缺了则读不了长文档 |
| **标**（标得下） | F-02 视觉高亮 | KOReader 有、我们两种形态都没有——标注是阅读器第二核心动作 |
| **找**（找得回） | P0-f 跨形态互通 | 静默丢进度伤信任——跨端用户的进度不能无声消失 |
| **带**（带得走） | **F-03 自产标注导出** | **不可后移**：没有它，用户划的词仍然出不了本地文件，「带」这一环就断在这里 |

**为什么 F-04 阅读器内朗读可以后移、F-03 不宜**：F-04 是「读」的增强形态（听一遍当前页），**不是闭环的一环**；F-03 是「带」这一环的**唯一载体**——**没有 F-03，用户划的词仍然出不了本地文件，「带」这一环就断在这里**，等于把「标注沉在 `annotations.json` 里」这个原始问题**原样推迟一批，闭环判据落空**。这条对照正好把两者的差别讲清：**朗读是体验增量，导出是闭环断点。**

**团长拍板 F-03 留在批次 1b 的四条理由（路线图 §7，独立判断、非妥协）**：
1. **F-02 与 F-03 改的是同一个数据模型**——F-02 要给 `annotations.json` 扩字段（颜色、样式、跨页边界），F-03 导出要读的就是扩展后的结构。**分两批做，F-03 必须等 F-02 的字段定稿才能写**，硬拆开等于把 F-03 的工作量前置成半成品——**不是省时间，是返工**；
2. **回归窗口复用**——F-02 的 overlay 重放、跨页 range 拼接、F-03 的导出字段映射，都需要「标注 → 渲染 → 落盘 → 导出」端到端验一次。同一窗口内做回归成本是一次；拆两批是两次，**第二次还要重新造标注数据**；
3. **用户视角是闭环而非功能点**——「能标」但「带不走」在用户眼里等于半成品，**高亮做了却导不出去，用户会认为导出功能有 bug**；
4. **12–19 人日本身不算失控**——真正要防的是「批次 1 无限膨胀」，而 F-03 只有 3–4 人日、**不引入新架构**（`kindle/exporter.py` 已有三个同风格的纯函数可仿写）。

**严重性判据（团长确立，两条并列）**：
1. **「是否像一个可用阅读器」** —— 缺了它，读→标→找回的闭环走不通；
2. **「是否静默损坏用户数据」** —— **这一条与第一条同级**。「功能没有」和「功能有但坏的」是不同性质：后者不报错、只让用户判定软件不可靠，且**会随使用越来越糟**。**P0-f 属第二类的典型，因此列 P0**——尽管它不是功能缺口。


| # | 缺什么 | 参照 KOReader 的做法 | 难度 | 影响面 |
|---|---|---|---|---|
| P0-a | **选区高亮（颜色 + 跨页）+ 高亮样式管理** | KOReader：多色高亮样式 + 跨页长高亮 + 样式管理。我们：两种形态都只有纯文本，无高亮层。Tauri 用 foliate-js **overlayer.js / quote-image.js**（已内置未接）画高亮层；跨页需按分页拆分 range。Tk 版需在 epubdoc blocks 层加 tag 渲染 | **中**：渲染 + 持久化（颜色 + cfi + 跨页边界） | 全量用户。标注是阅读器第二核心动作，只有笔记会在 10 分钟内显得「功能残缺」；且没有高亮，**P0-b 的导出也无米下锅**（导出的正是高亮） |
| P0-b | **自产标注导出（MD/CSV/JSON）** | KOReader：标注导出 TXT/MD/HTML/JSON + clippings。我们：**导出器（exporter.py highlights_markdown/csv/json）+ UI（Tk export.py 菜单）都已存在**，只差把 `annotations.json` 并入 `collect()` 的 highlights 数据源 | **低**（管道已通，接数据源） | 已有标注的用户。数据出不来 = 用户不敢投入标注 = 留存锁死。**全表 ROI 最高** |
| P0-c | **Tauri 版补全文搜索（全部可搜文本的格式）** | KOReader 官方手册设有书内/全库搜索章节（**清单未列，形态待验证**）。**已核实的形态漂移实例**：Tk 版**有**书内全文搜索——`desktop/ui/pages/reader.py:355-369` 搜索标签页（输入框 + 「查找」按钮 + 命中/章节两列结果树）、`:1069 search_book()` 调 `desktop/epubdoc.py` 的 `EpubDocument.search()`（纯标准库 EPUB→段落/目录/搜索），定位串 `kb:href:para:char`，**只覆盖 EPUB 文本层**；**Tauri 版完全没有**。<br>**选型已定（团长决策 1，2026-12-01）**：**Tauri 版全文搜索走 foliate `view.search()` + CFI 定位（前端侧）**，不走后端 Python 索引。三条路线的定位：<br>① **foliate `search.js`（= 选定方案 A）**——唯一能覆盖**全部可搜文本的格式**（EPUB / 直读 MOBI 家族 / FB2 / TXT / PDF）的路线，因为这些格式在 Tauri 版是 foliate 直读，且直接产出 CFI；**CBZ 漫画是例外——读得了但搜不了**（页内无文本）：foliate `comic-book.js:48` 的 CBZ sections **只有 `load`、没有 `createDocument`**，而 `view.js:520` 是 `if (!createDocument) continue` → 漫画书根本不进搜索。**注意这是「搜不了」不是「不支持」**：CBZ 是受支持的阅读格式（`app/src-tauri/src/lib.rs:238` 导入过滤器含 `cbz`、`app/src/pages/reader/types.ts:36`、`desktop/services.py:32` 扫描列表含 `.cbz`）。**验收边界**：输入 `.cbz` 应给出明确提示「漫画书没有可搜索的文字」而非静默无结果；<br>② **`kindle/booksearch.py`（= 方案 B，降为批次 3C 可选）**——零新增依赖、跨形态复用，但**只吃 EPUB**，返回 `href+spine+段号+offset` 而非 CFI；**保留给 Tk 版 / 老 HTTP 版与超大文件降级**（`app.py:936`），**不为 Tauri 版接线**；<br>③ **Tk 版 `epubdoc.py:430` 的 search()**——**只覆盖 EPUB 文本层**，不覆盖 foliate 直读的 MOBI/PDF；且**每段只报一个命中**（`:439` `pos = low.find(q)` 取首次出现），KOReader 是全量列出。**注意这是 Tk 版的语义**：foliate `search.js` 是**全量 yield**（同段多次全部列出）+ `Intl.Segmenter` 分词，**Tauri 侧按 foliate 更强语义对齐，不是与 Tk 对齐——两端语义差异属能力差异不是 bug**。<br>**交叉引用**：选型结论见 `docs/READER-ROADMAP.md` §4 F-01（团长决策 1）。 | **已选型：foliate 前端 + CFI**（低） | 全量用户。搜索是「读长书」第一需求；我们渲染在 WebView 内，浏览器原生 Ctrl+F 不可用，缺失等于没搜索。**注意命中粒度**：行为基线该抄的是交互形态（命中列表 + 章节 + 上下文 + 跳转），**不是命中粒度**——别把 Tk 的「每段一个命中」继承过来 |
| P0-d | **Tauri 版补阅读器内朗读（跟读）** | KOReader TTS 能力**待验证**。我们：**Tk 版已有选区/整章朗读**（走 tts.synth → Coqui），Tauri 需接 foliate-js **tts.js（已内置未接）** 做逐句切分 + 跟读高亮 | **低**（tts.js 现成，后端已就绪） | 长文/外语/无障碍场景；且这是**低成本反超候选**——Coqui 后端是 KOReader 难追的深度 |
| **P0-f** | **跨形态定位串互通（双向兜底 + 双向提示）** | **编号对应**：PM 路线图用 `P0-f`（P0，**1–1.5 人日**，与 P0 其他四项同在批次 1b、互不阻塞）；该路线图的 **F-21 收敛治理**（P1，批次 3）对应本报告的 **F-22**。<br>**定级判据（团长拍板）**：**不是「是否像阅读器」，而是「是否静默损坏用户数据」**——三个失效场景里有一个是静默的。<br>**不是推翻 D1 决策**（CFI 主 / `kb:` 遗留 / 不迁移 / 不统一体系），而是那个决策的代价必须被显式处理。**P0-f 是 D1 决策的落地验收项，不是该决策的错**；本项完成即 D1 的闭环条件达成——之后 Tauri 写入的 CFI 数据对 Tk 用户可见且可用。<br>**失效清单（范围仅 EPUB，不丢数据）**：<br>· **① Tauri 写的 CFI 进度 → Tk 打开时静默归零**（`reader.py:535` `found = doc.locate(loc)` 返 None → `:539` `self.chapter, self.para = 0, 0`，**无任何提示**，用户表现为「进度莫名丢了」）——**唯一静默失效的一条**；<br>· ② Tk 写的 `kb:` 书签/笔记 → 在 Tauri 点不动且无兜底（`useMarks.ts:115` `jumpTo` 只 `goTo(cfi)`）——**只缺书签/笔记这一路，进度那路 Tauri 侧已有兜底**（`useReaderRuntime.ts:133-160`）；<br>· ③ Tauri 写的 CFI 书签在 Tk 点不动 → **显式报错**「这个书签的定位已失效」（`reader.py:1063`），**不丢数据**，该方向定级中低；<br>· **Tauri 写的数据 Tauri 读得动**（foliate `goTo()` 接受标准 CFI）——**这不是问题**；<br>· **范围仅 EPUB**：Tauri 直读 MOBI 的书在 Tk 版连书都打不开，不构成「书签失效」场景；<br>· **不是「进度互相覆盖」**：`kindle/reader.py:664 save_progress` 按 key 存**单条**记录，同 key 后写覆盖先写是正常场景（同一本书先后读），progress.json 是按 key 分记录并存、不是互相污染——**真正的问题只是覆盖时定位串体系被换掉**；<br>· **但 lansync 的 LWW 合并会主动破坏另一端的串**：`desktop/lansync.py:71 merge_progress` 把整条记录（含 `cfi`）按 `at` 取新，两套串在同一本书上互相覆盖。**验收必须加一条：「两端各写一次进度后触发同步，两端各自的定位串都不被对方覆盖（收到非本端格式的串时保留原值）」**——否则本项修好了，局域网同步仍会持续破坏另一端的串；<br>· **实测已混存**：`bookshelf/progress.json` 20 条 = 13 条 CFI + 7 条 `kb:OEBPS/xxx.xhtml:0:0`。<br>**修复方案（PM 已采纳为最终版）**：**主路径 = 文本载荷反查**——Tk 侧新增 `epubdoc.locate_by_text()`（复用 `epubdoc.py:430 search()` 的扫描逻辑），`epubdoc.py:409 locate()` 做两级回落：一级用 annotation 的 `text` / bookmark 的 `excerpt` 反查段落（**精度接近 exact**），二级退回 percent 折算（`epubdoc.py:422 progress()`）；**Tauri 侧** = `useMarks.ts` 的 `jumpTo` **复用 `useReaderRuntime.ts:133-160` 已跑通的 kb:→CFI 迁移**（`api.resolve` → `resolveHref` → `rangeFromSnippet` → `getCFI` → 失败降级 `goToFraction`），抽成公共函数即可，**后端零改动**（`kb_core.py:227 m_progress_resolve` 已能解析 kb: 串）。**明确不做**：CFI 精确换算（foliate CFI 走渲染后 DOM 节点路径 + 字符偏移，Tk 是 `_TextExtractor` 按 `_BLOCK_TAGS` 白名单切块，**段落切分口径根本不同**，再叠加 `_merge_tiny_chapters()` 合成章、索引再错一层）；记录里并存两套串（对直读 MOBI 无意义——Tk 打不开、kb: 等价值不存在；且把换算塞进写入路径会让高频建书签变慢） | **1–1.5 人日**（与 P0 其他四项同在批次 1b，互不阻塞） | **已有跨端使用痕迹的用户**。危害排序：① 静默归零（隐蔽，用户以为进度丢了）> ② 点不动无兜底 > ③ 弹失效（显式报错）。**它不丢数据**，但「静默丢进度」直接伤信任 |

#### P1 — 明显短板，决定「用得爽不爽」

| # | 缺什么 | 参照 KOReader 的做法 | 难度 | 影响面 |
|---|---|---|---|---|
| **已具备诊断、待补指引**（原 P0-e → P1） | **扫描版 PDF 的替代指引** | KOReader：内置 K2pdfopt 重排。**我们明确不做 OCR / K2pdfopt 级重排**，但**「不装死」这条底线今天已经守住了**：`kindle/reader.py:596` 返回「PDF 没有可提取的文字（可能是扫描版，暂不支持 OCR）」，经 `useReaderRuntime.ts:77` 抛出、`Reader.tsx` 的 `reader-error` 面板展示（`<b>打开失败</b><pre>{error}</pre>`）——用户能看到原因，不是白屏或无提示报错。**P0-e 里真正缺的只有第三步「替代指引」**：三条出路（**用 Calibre 转换 / 另找文字版 / 放进 inbox 由我们转**）。**这是「不做 OCR 之后给用户一条出路」，不是功能项** | **0.2 人日**（改 `kindle/reader.py:596` 的错误文案 + 错误面板加一条引导；**后端零改动、前端零新增组件**） | 有扫描书需求的用户。**不列 P0**：不阻断「读→标→找回」闭环——用户拿扫描版 PDF 本来就读不了文字，这是**内容本身的限制**而非产品缺陷，提示做得再好也变不出文字；**不整条砍掉**：0.2 人日就能让用户从「报错后无处可去」变成「知道为什么、知道下一步」，**砍掉节省的成本接近零，却留下一个用户会反复撞上的死路** |
| P1-1 | **Book Map 全书鸟瞰** | 全书缩略图 + 已读/书签/高亮/笔记/历史位置/每页停留时长 | 中（分页缩略图渲染 + 状态叠加） | 长篇用户；也是「每页停留时长」统计的前提 |
| P1-2 | **Page Browser 页面缩略图网格** | 缩略图网格 + 自定义 TOC 章节 + 隐藏 flow 区间 | 中 | 长篇用户；比 Book Map 更实用（快速跳章） |
| P1-3 | **阅读统计展示 UI** | KOReader：Reading Statistics 插件。我们：**Tk 版采集已在**（viewmix.py:163 → reading-stats.json），仅缺 UI；Tauri 版连采集都要补 | 低 | 存量用户已在产生数据却看不到 = 功能等于不存在 |
| P1-4 | **Tauri 版局域网同步入口** | KOReader 无对等（清单未列）。我们 **lansync.py 已实现（LWW + /api/progress）、Tk 版已有面板**，Tauri 无入口 | 低 | 多设备用户 |
| P1-5 | **Tauri 版插件面板** | KOReader：成熟插件生态。我们 **plugins.py 4 扩展点齐备、Tk 版已有管理面板**，Tauri 无。**已拍板：对外扩展点收窄为 booksource + dictionary 两个**，theme/format 暂不开放保留协议位 | 低（**面板 UI 范围随之减半**，见 1.4.1） | 高级用户；也是我们扩展词典/书源的载体 |
| P1-6 | **自定义字体文件加载** | 外部字体注入 + 样式覆盖 | 低–中 | 中文用户字体诉求高（我们只有 3 档内置） |
| P1-7 | **PDF 高亮写回 / 从 PDF 导入高亮** | KOReader：双向 | 中–高 | PDF 重度用户；依赖 PDF 管线（OCR 不做时的兜底诊断只补文案指引，不提供管线） |
| P1-8 | **「回到上次位置」显式入口** | Go back to previous location。我们进度已存 cfi+percent+chapter，只差入口 | 低 | 所有人 |
| P1-9 | **固定版式 PDF 原样渲染** | KOReader 固定版式 PDF 保留版面。我们统一走 pypdf 抽文字层 → 转 EPUB，版式丢失 | 中 | 图表/图纸类 PDF |


---

#### P0-f 的三个修复选项评估（实现层判断）

**结论先行（pm 已核实采纳，最终方案）**：**「选项 1 的容错骨架 + 以 `excerpt`/`text` 反查为主路径 + percent 回落退为最后兜底」**。选项 2 不推荐、选项 3 明确不做。前提与团长拍板的口径一致：**不是推翻「定位串体系归一」决策，而是那个决策的代价必须被显式处理**——D1 决策仍是 CFI 主体系 / `kb:` 遗留 / 不迁移 / 不统一体系。正确解法是**双向兜底 + 双向提示**：Tk 侧加兼容读取 + 提示，让「Tk 读不懂 CFI」从静默变成可见；Tauri 侧补 `kb:` 兜底。**不是**要统一两套串。

**与 F-01 的关系**：P0-f **与 F-01 全文搜索完全解耦**——foliate `view.search()` 直接产出 CFI，不经 `kb:` 转换路径，因此**互不阻塞、可并行推进**。（团长驳回过「解耦所以可以推迟」的理由：**解耦恰恰说明它不依赖任何未完成的工作、可以立刻做**。）**P0-f 与 P0 其他三项同在批次 1b，1–1.5 人日。**

| 选项 | 做法 | 成本 | 能解决 | 缺点 | 判断 |
|---|---|---|---|---|---|
| **选项 1（最小）** | Tk 侧 `epubdoc.locate()` 增 CFI 容错：解析不出时按 `percent` 回落；`_opened()` 对「检测到 CFI 且回落」给一次 toast；`reader.py:1063` 文案改成「此书签由 Tauri 版创建，请在 Tauri 版打开」 | **低**（1 个函数 + 2 处提示，约 0.5 人日） | **Tk 侧全部症状**：进度不再静默归零（按百分比落大致位置 + 提示）、书签弹窗说清来由 | **percent 精度粗**：Tk 的 `doc.progress()`（`epubdoc.py:421`）按块数线性折算，与 foliate 的 CFI 位置不同源，可能偏几章 | **推荐作为基线**，但建议把回退升级为「先按文本反查、再 percent 兜底」（见选项 4） |
| **选项 2** | Tk 侧新增 `epubcfi → (chapter, para)` 近似换算 | **中**（Python 侧实现 CFI 解析器 + 章节/段落对齐表） | 理论上能给出比 percent 精确的位置 | **精度存疑，且有隐藏坑**：foliate 的 CFI 指向**渲染后 DOM 的节点路径 + 字符偏移**（`/4/2/10:5` 这类），而 Tk 的 `epubdoc` 是**自研 HTMLParser 抽取器**（`_TextExtractor` 按 `_BLOCK_TAGS` 白名单切块）——**两者段落切分口径根本不同**，一一映射需长期维护一张脆弱对齐表；再叠加 `_merge_tiny_chapters()`（`epubdoc.py:365`）把多个 XHTML 合成一章，段落索引又错一层 | **不推荐**：成本中、收益低于「选项 1 + 选项 4」组合，还引入「两份渲染器段落口径必须长期对齐」的维护债 |
| **选项 3** | 书签/笔记记录并存两套定位串（Tauri 写 CFI 时让后端同时算 kb: 等价值） | **高**（要在 Tauri 写入路径打通 epubdoc 反算 = 把选项 2 的活塞进写入路径，每次建书签跑一次） | 双端都能精确跳转 | **对直读 MOBI 无意义**（Tk 打不开，kb: 等价值根本不存在）；且**写入路径不能变慢**——建书签是高频轻操作 | **明确不做** |

**我建议的组合（选项 1 + 选项 4），选项 4 是 team-lead 未列、但成本最低且更准的一条路：**

- **选项 4：用已落盘的文本载荷反查（= 最终方案的主路径）**。核实发现 Tk 侧已经存了文本载荷——Tauri 建的 **annotation 带 `text`（选区原文，`useMarks.ts:73`）、bookmark 带 `excerpt`（当前正文首 60 字，`useMarks.ts:51`）**，且 `kindle/reader.py:720-733` 已把 `text`/`excerpt` 落盘；而 `epubdoc` 已有全文扫描能力（`search()`，`epubdoc.py:430`）。所以 **Tk 侧遇 CFI 时用 `excerpt`/`text` 反查一次即命中段落，精度接近 exact，完全不必解析 CFI**。改造点集中在 `epubdoc.py` 加 `locate_by_text()`，复用 `search()` 的扫描逻辑。**为什么反查优于 percent（关键论证）**：`progress()`（`epubdoc.py:422`）按块数线性折算，与 foliate 的 CFI 位置**不同源**，**可能偏几章**——而 Tk 的定位粒度是「章 + 段」，**偏几章等于定位完全不可用**；反查是**内容寻址**，天然规避了「foliate 渲染后 DOM 节点路径」与「Tk 自研 HTMLParser 切块」的口径矛盾，不需要维护脆弱的对齐表。
- **选项 1 保留为兜底**：反查未命中（选区文字跨段/被重排/原文已变）→ 按 `percent` 回落 + 一次明确 toast「此书签由 Tauri 版创建，已按大致位置跳转」。
- **Tauri 侧补一处对称兜底（最便宜的一处）**：`useMarks.jumpTo` 在 `goTo(cfi)` 前判断 `cfi.startsWith("kb:")` → 走**已有的** `api.resolve(key, loc)` → `resolveHref` → `rangeFromSnippet` → `getCFI` 路径。**这段实现已经存在**（`useReaderRuntime.ts:141-160` 的 kb: 进度迁移逻辑），只是 `jumpTo` 没调用它——把它抽成公共函数即可，一处改动同时解决「Tk 书签在 Tauri 点不动」。

**实施顺序（与 PM 的「Tauri = CFI 主体系」决策一致，不推翻决策）：**
1. **Tauri 侧**：`jumpTo` 对 kb: 串走已有 resolve→CFI 路径（复用 `useReaderRuntime` 现有代码）；
2. **Tk 侧**：`locate()` 增 CFI 容错，优先 `excerpt`/`text` 反查（选项 4），其次 `percent` 回落（选项 1），并对「检测到 CFI 且发生回落」给一次明确 toast → 解决「Tk 静默归零」与「弹窗说不清来由」；
3. **不做**：选项 2（CFI 解析）、选项 3（双串并存）；
4. **必须一并覆盖 lansync**：`desktop/lansync.py:71 merge_progress` 的 LWW 合并层会把整条记录（含 `cfi`）按 `at` 取新，两套定位串会互相覆盖——**验收加一条：「两端各写一次进度后触发同步，两端各自的定位串都不被对方覆盖（收到非本端格式的串时保留原值）」**。**否则 P0-f 修好了，局域网同步仍会持续破坏另一端的串。**

**给 PM 的一致性说明**：P0-f 的成因正是

#### P2 — 锦上添花

| # | 缺什么 | 参照 | 难度 |
|---|---|---|---|
| P2-1 | OPDS 浏览 | KOReader ✅；**foliate opds.js 已内置未接** | 低（价值取决于用户是否有 OPDS 源） |
| P2-2 | Wikipedia 查词 / 在线翻译 | KOReader ✅ | 中（需联网与外部服务） |
| P2-3 | 固定页面 pin / 隐藏 flow 区间 / 用户自建 TOC 章节 | KOReader ✅ | 中 |
| P2-4 | 笔记 marker 锚点图标 | KOReader ✅ | 低 |
| P2-5 | 多语言断词词典 | KOReader ✅ | 低–中 |
| P2-6 | 标注同步到 Joplin/Readwise/Memos/Flomo/XMNote | KOReader 插件 ✅ | 中 |
| P2-7 | PDF 裁边 / 双栏重排（K2pdfopt 级） | KOReader ✅ | **高，且已明确不做**（不进核心依赖链） |
| P2-8 | 逐句跟读高亮 | KOReader 待验证 | 低（tts.js 支撑） |

---

### 1.4.1 结论：插件扩展点收窄为「书源 + 词典」两个（已拍板）

**已由 team-lead 拍板采纳**：对外可安装的插件扩展点**收窄为「书源（booksource）+ 词典（dictdata）」两个**；主题与格式两个扩展点**降为「暂不开放、保留协议位」**。判断依据如下：

| 扩展点 | 与我们已有能力的重叠情况 | 结论（已拍板） |
|---|---|---|
| `theme`（主题） | **重叠**：我们已内置 5 套预设主题 + 自定义（paper/sepia/night/green/gray/custom），且 Tk 版 `theme.py` 有 `READER_THEMES` 注册机制。第三方主题插件能提供的增量只是「更多预设配色」，不解决任何我们没解决的问题 | **暂不开放，保留协议位** |
| `format`（格式转换） | **重叠**：我们已有 MOBI/AZW/AZW3/PRC 直读（foliate mobi.js）、TXT/MD 转换、PDF→EPUB 转换链路，以及 Calibre 集成（`calibre.state`/`inbox.convert`/`deliver.run`）。格式扩展点的价值在 KOReader 那种「设备端缺格式解析器」的场景成立，在我们这里价值低 | **暂不开放，保留协议位** |
| `booksource`（书源） | **不重叠**：公版书检索（free.search/free.enqueue）目前依赖内置源，第三方书源能直接扩大「可读书目」——这是 KOReader 的 book source 生态在桌面端的直接对应物 | **保留为对外扩展点之一** |
| `dictionary`（词典） | **不重叠**：我们已有 quickdict + CC-CEDICT 12.5 万条 + 用户自建 StarDict，但词库覆盖仍有边界（生僻字、专业词条）。第三方词库能真实提升查词能力 | **保留为对外扩展点之二** |

**结论与影响**：对外可安装的扩展点**从 4 个收到 2 个**（booksource + dictionary），**theme 与 format 降为「暂不开放、保留协议位」**——**Tauri 侧插件面板的 UI 范围随之减半**（不用为 theme/format 做配置表单），P1-5 的成本相应下降（PM 侧 F-14 插件管理 UI 的估算已从 4–6 人日重估为 **2–3 人日**，路线图 §5 条目与总表已同步）；同时把「书源 + 词典」这两个真正有增量的方向做深。**注意：Tk 版已有的 theme 插件注册机制不要删除**——收窄的是「对外可安装的扩展点」，不是内部实现；theme/format 的协议位保留，是为了将来需要时能重新开放而不必改协议。

---

### 1.5 差异化定位结论

**要不要对标 KOReader？——不整体对标，只对标它的「底线清单」，并用它当差距尺子，而不是当路线图。**

- **必须追平（否则用户会换）**：
  1. **选区高亮（颜色 + 跨页）** —— 标注的第二半边，缺了 P0-b 也无从谈起；
  2. **自产标注导出** —— 已有导出器与 UI，只差数据源接线，ROI 最高；
  3. **Tauri 版补上搜索与朗读** —— Tk 版已有基线，属于「把已有能力对齐到新形态」而非造新能力（实现走 foliate 前端 + CFI，PM 正在落笔，本报告不再展开方案）；
  4. **扫描版 PDF 的替代指引** —— 诊断文案今天已有，缺的只是「下一步怎么办」这一句引导（0.2 人日）。

  5. **跨形态定位串互通（P0-f，双向兜底 + 双向提示）**

  这五项**全部落在 foliate-js 已内置但未接的模块（search.js / overlayer.js / quote-image.js / tts.js）+ 已有 Python 服务与 Tk 同族实现上**，投入产出比远高于任何新功能。**最危险的失败模式不是做不出来，而是没人记得把它排上。**

- **不该追（追了是浪费）**：**KOReader 的设备端强项（墨水屏优化、触屏手势、休眠唤醒、翻页动画）对 Win11 桌面不成立——这是「形态不适用」，不是差距，逐项对比时应单独标注而非记为缺失**；此外还有 FTP/SSH/RSS/Wallabag 全家桶、PDF 裁边双栏重排（K2pdfopt 级）、插件市场生态、以及 KOReader 的 UI 形态本身（无动画、翻页菜单）。这些是设备端约束的产物，我们做 Windows 桌面应用，既无对应约束也无对应用户。

- **该反超（KOReader 做不了或不愿做）**：
  1. **独占 Windows 桌面形态** —— KOReader 无官方 Windows 版，我们不需要跟它比设备生态，只需要把这个位置上做深；**而且它在桌面场景根本没有官方对手**（它只有设备端 + Linux/macOS 模拟器）；
  2. **零云、零 OAuth 的本地数据通路** —— KOReader 的跨端同步全靠第三方笔记服务（Readwise / Joplin / Memos / Flomo / XMNote），全部需要 OAuth 账号；我们的路线是**本地导出 + 局域网同步（lansync，LWW + /api/progress）+ 零云底线**。在「不想把阅读数据交给第三方账号」的用户里，这是 KOReader **无人覆盖**的空白地带——**这是本轮对标中最被低估的差异化窗口**；
  3. **MOBI/AZW/AZW3/PRC 零转换直读** —— 架构级优势，已拿到，别在 UI 迭代中丢掉；
  4. **中文诗词合集结构化重建 + 中文排版细节** —— 垂直深度，KOReader 不会做；
  5. **「检索→阅读→查词→投递 Kindle」单机闭环 + 12.5 万条离线词典 + 繁简转换** —— 我们比 KOReader 多的是「书房」维度；
  6. **Coqui 高质量离线朗读 + 逐句跟读** —— 若 P0-d 落地，朗读质量与体验可能超过 KOReader；
  7. **分发链路无 copyleft** —— 商业化与机构采购的准入条件，KOReader 结构上做不到。

- **一句话定位**：**Kindle Bridge 是 Windows 上的「阅读工作台」——读得快（零转换直读 + 全文搜索 + 高亮可导出）、读得懂（中文重排 + 离线词典 + 繁简）、读得走（投递 Kindle + 生词本 Anki）。KOReader 是「把书读在墨水屏上」的工具，两者不是替代关系；而且 **KOReader 至今没有官方 Windows 桌面发行版，我们在这个形态上是独占的**。但独占形态只是入场券，不是护城河——如果「能不能搜、能不能高亮、能不能导出」这三问答不上来，用户会用一句话把我们判死刑——而这三问的答案，一半已经在我们的代码里（booksearch.py 的倒排索引、exporter.py 的导出器、Tk 版的搜索与朗读面板），只是还没接线。**接线成本远低于做一个新功能，这就是这轮对标最重要的结论。**

---

### 1.6 风险提示

1. **若不补 P0-a/b（高亮 + 自产标注导出），评测会在三分钟内判我们「只是个能翻页的壳」**：这两项是阅读器与 PDF 查看器的分界线，也是用户唯一会拿去和 KOReader 对比的两项。其中标注导出**不是新功能，是接线**——导出器、UI、数据结构全在，缺的是把 `annotations.json` 并进 `collect()`。不做，等于把已有资产扔掉。

2. **【P0-f，团长定级 P0，1–1.5 人日】若不修跨形态定位串互通，跨端用户的进度会被静默吞掉**：两端共用 `progress.json` / `bookmarks.json` / `annotations.json`（`kindle/reader.py:42-45`），但 Tk 写 `kb:href:para:char`（`epubdoc.py:159`）、Tauri 写 foliate CFI（`useMarks.ts:80`）。**口径：不推翻 D1 决策（CFI 主 / `kb:` 遗留 / 不迁移 / 不统一体系），而是双向兜底 + 双向提示**。**最隐蔽的一条**：Tauri 写的 CFI 进度在 Tk 打开时**静默归零**——`reader.py:535` `found = doc.locate(loc)` 返 None → `:539` `self.chapter, self.para = 0, 0`，**无任何提示**，用户表现为「进度莫名丢了」；另两个场景是**显式报错**（`:1063` 弹「定位已失效」）。**边界：范围仅 EPUB**（Tauri 直读 MOBI 的书在 Tk 版连书都打不开）；**不是「进度互相覆盖」**（`kindle/reader.py:664` 按 key 存单条记录，同 key 后写覆盖先写是正常场景）。已实测 `progress.json` 20 条记录中 **13 条 CFI + 7 条 `kb:` 混存**。**修法**：Tk 侧加兼容读取（**主路径 = 文本载荷反查 `excerpt`/`text`，兜底 = percent 回落**）+ Tauri 侧补 `kb:` 兜底（书签/笔记那一路）。**其中 Tauri 侧几乎零成本**：`useReaderRuntime.ts:133-160` **已有完整的 kb:→CFI 迁移**（`api.resolve` → `resolveHref` → `rangeFromSnippet` → `getCFI`），只是 `useMarks.jumpTo` 没调用它，抽成公共函数即可；**后端零改动**（`kb_core.py:227 m_progress_resolve` 已能解析 kb: 串）。
   **附带一条 pm 补充、必须覆盖的影响面**：**`desktop/lansync.py` 的 `/api/progress` 走 LWW 合并（`merge_progress`，`lansync.py:71-90`）——整条记录（含 `cfi` 字段）按 `at` 时间戳取新，两套串在同一本书上会互相覆盖**。这意味着局域网同步不只是「两端不互通」，**还会主动破坏另一端写的定位串**。修复时 LWW 合并层必须**容忍两套串：收到非本端格式的串时保留原值不覆盖**。

3. **若不锁定 foliate-js 版本并自建薄封装，上游单点风险会直接砸在三个 P0 上**：foliate-js 是 MIT + 单人维护（LICENSE 已核对），我们把 TTS、高亮、OPDS 三个关键能力全押在它的 tts.js / overlayer.js / quote-image.js / opds.js 上——上游一旦重构 API 或停止维护，我们没有第二实现。**搜索是唯一有备份的一项**（后端 `kindle/booksearch.py` 是纯标准库自研，不依赖 foliate），这也是它作为「上游风险对冲」的战略价值。对策：接一个模块锁一个版本；把 foliate 的 API 形状收口在一个适配文件里，**不要让它渗进 React 组件**；fork 权（MIT 已赋予）留作 Plan B。

4. **双形态功能漂移不是「风险」，而是**已经发生的事实**——必须尽快收敛**：本轮核实发现 **5 处「Tk 已有、Tauri 无」**：**① 全文搜索**（Tk 有：`reader.py:355-369` 搜索标签页 + `:1069 search_book()` → `epubdoc.py` 的 `EpubDocument.search()`，纯标准库，定位串 `kb:href:para:char`，**只覆盖 EPUB 文本层**；Tauri 版完全没有）、**② 阅读器内朗读**（Tk 有选区朗读 + 整章朗读，走 tts.synth/Coqui）、**③ 插件管理面板**（`guide.py:117`）、**④ 局域网同步面板**（`guide.py:163`）、**⑤ 阅读统计采集**（`viewmix.py:163` 落 reading-stats.json，**但无展示 UI**）；再加 2 处**两种形态都无**（选区高亮、自产标注导出），以及 1 处**跨端互不兼容**（定位串 F-21）。**这是已查实的事实而非前瞻性担忧**：同一个产品对用户呈现两套能力集，且 Tauri 版系统性落后于 Tk 版——若用户被引导到 Tauri 版，体感就是「功能倒退」。建议：**Tauri 版定为唯一演进主线**（Tk 版只做维护与冻结），**所有 P0 只在 Tauri 版做一次**；短期对外口径明确以 Tk 版为准，避免功能承诺与实际形态错配。同时需注意两套内核不同（Tk 自研 epubdoc / Tauri foliate-js），Tk 的搜索与朗读逻辑**不可直接搬运**，只能作行为基线。

5. **补充（商业层）**：若引入 KOReader 相关代码，会污染全栈许可清洁度——KOReader 是 **AGPL-3.0**，任何基于其代码的闭源商业化都要开源或购买商业授权。**我们的分发链路以 MIT/Apache 为主、分发链路无 copyleft 传染**：foliate-js（MIT）/ Tauri v2（MIT/Apache-2.0）/ React（MIT）/ Rust 侧依赖均为宽松许可；**Python 侧的 GUI 是 `tkinter`（Python 标准库，PSF License）**——注意**不是 PySide6**：PySide6 虽为 LGPLv3（弱 copyleft），但它**只出现在 `_poc/` 的排版引擎 PoC 与 `docs/POC-PYSIDE6.md` 里，且该 PoC 的最终结论是 `stay`（不换框架，决策门已关闭）——生产代码继续用 Tk，因此 PySide6 不在交付链路中**。**若将来确需引入第三方组件，必须走 MIT/Apache/BSD 等宽松许可**；**K2pdfopt 一类 GPL 工具我们已明确不做**（不列 P0、不进核心依赖链），不存在内联其代码的风险；若将来确需评估，**只能以独立进程调用方式**，不内联代码。

---

### 1.7 待验证清单（本结论所依赖但尚未核实的事实）

| # | 待验证项 | 验证方式 | 影响 |
|---|---|---|---|
| V2 | KOReader 书内/全库搜索的确切形态与快捷键 | 官方用户手册搜索章节 | 影响 P0-c 参照写法，不影响「该做」结论 |
| V3 | KOReader 官方 TTS 能力与后端（espeak / pico / 系统 TTS） | 官方用户手册语音朗读章节 | 影响 P0-d「追平 vs 反超」定性 |
| V4 | KOReader 官方云同步（KOReaderSync）是否官方支持 | 官方文档 / 社区 | 影响 L 行「官方云同步」判定 |
| V5 | KOReader 的 Page Browser 缩略图在长文档上的实际性能表现 | KOReader 官方文档 / 用户手册 | 影响 P1-2 实现方式（是否需虚拟化） |
| V6 | ~~K2pdfopt 的分发许可条款~~ | **已消解** | K2pdfopt 级 PDF 重排已**明确不做**（不列 P0、不进核心依赖链），其许可条款不再是本报告的前提条件。若将来重新评估，**只能独立进程调用、不内联代码** |
| V7 | ~~Tauri 版是否需要保留 Tk 版的 EPUB 自研内核，还是全量切 foliate-js~~ | **已定**（团长拍板 D1：**CFI 主体系 / `kb:` 遗留 / 不迁移 / 不统一体系**） | 已关闭。D1 决策已定，**P0-f 是该决策的落地验收项**（双向兜底 + 双向提示）。**收敛治理项编号说明**：PM 路线图的 F-21（P1，批次 3）对应本报告的 **F-22** |

**已验证并从本清单移除的两项**：
- ~~V1 KOReader 是否正式支持 Windows 桌面版~~ → **已验证：无官方 Windows 桌面发行版**（v2026.07.1 官方渠道仅设备端 zip + 桌面 Linux AppImage/deb/Flatpak + Android APK/F-Droid + macOS/Linux 开发模拟器；中文站下载页同样只有设备端 + 桌面 Linux 两条）。结论：**我们独占 Windows 桌面形态**，这是真实形态优势而非「暂时领先」。
- ~~V5（原编号）Tk 版是否具备全文搜索与高亮~~ → **已验证：Tk 版有全文搜索**（reader.py:355-369 搜索页签、1069 行 `search_book()`、doc 为 epubdoc.py 的 EpubDocument，定位串 `kb:href:para:char`），**但没有正文高亮层**（`_highlight_toc()` 仅加粗目录当前章）。结论：**双形态漂移是既成事实**（Tk 有搜索、Tauri 无搜索）。

---

---

### 1.8 交付前自检清单（已执行）

本报告经过多轮与路线图的交叉对齐编辑，长表格行曾多次出现**列数截断**（Markdown 表格少列不会报错，只在渲染时错位，肉眼难发现）。因此固化以下两项收尾检查：

| # | 检查项 | 方法 | 本次结果 |
|---|---|---|---|
| 1 | **表格列数一致性** | 按**连续表格块**逐块比对每行列数与表头（不逐行孤立比对，避免跨表头误判）。**必须转义感知**：切分时用正则 `(?<!\\)\|`（负向后顾断言排除被转义的竖线），而非普通 `split` —— 否则**含转义竖线的行会被误判成少列，产生假异常**（本报告第 400 行即含转义竖线：普通切分报「异常 1」，转义感知后 0） | **24 个表格块，异常 0** |
| 2 | **待决表述残留** | 全文扫描「需先选型 / 待选型 / 需要一次显式选型」等未落定措辞 | **0 处**（§1.7 待验证清单 V1–V7 全部关闭；V6 因「明确不做」而消解） |
| 3 | **闭环论证与路线图同源** | 本报告 §1.4 的「闭环摊开」表与路线图 §7「批次 1 的排期依据」用同一套读/标/找/带论证与同结论（F-03 不可后移） | **一致** |
| 4 | **绝对表述检查** | 扫描「全 MIT / 全链路无 copyleft / 无 copyleft 约束 / 完全不做 / 100% / 零风险 / 全格式 / 一律有效」等可能过强的措辞，**逐条核实其前提是否成立**；**范围含标题与小节标题**——它们最容易被单独引用，限定词必须在标题层就带上 | **已修正 8 处**：① 许可表述统一为「栈以 MIT/Apache 为主 + Python GUI 用 tkinter（PSF）；PySide6 只在 `_poc/` 与 spec excludes 里、不进交付链路」——**不说「全 MIT」**（PySide6 确为 LGPLv3 弱 copyleft，只是不进交付链路）；② **优势 5 标题加「分发链路」限定**（标题最易被单独引用，原标题「无 copyleft 约束」单独读会比正文更强）；③ **M 表判定格加「分发链路」限定**（表格单元格同样可能被单独摘出）；④ **风险 5 的「全链路无」改为「分发链路无」**（「全链路」强于「分发链路」）；⑤ §1.5 第 7 条同步；⑥ 优势 5 正文补限定说明（第三方内联 LGPL 组件需重新评估）；⑦ **搜索的格式覆盖从「全格式」改为「全部可搜文本的格式」**——CBZ 漫画**读得了但搜不了**（`comic-book.js:48` 无 `createDocument`、`view.js:520` 跳过），**且「读不了」与「搜不了」必须分开写**（CBZ 是受支持格式：`lib.rs:238` 导入过滤器含 cbz、`types.ts:36`、`services.py:32`）；⑧ §1.0 与 A 表的 CBZ 行同步（标注「读 ✓ / 搜 ✗」） |

两项均已通过。**后续任何对本报告的编辑，收尾时应重跑这两项。**

---

### 1.9 与路线图 P0 的对齐（与 pm 同步结果）

pm 的路线图 P0 四项（F-01 全文搜索 / F-02 视觉高亮体系 / F-03 自产标注导出 / F-04 阅读器内朗读，共 17–25 人日）与本报告 P0 判据**完全一致，无冲突**，逐项对应如下：

| 路线图项 | 本报告对应 | 一致性说明 |
|---|---|---|
| F-01 全文搜索 | P0-c | **一致**。**选型已定（团长决策 1，2026-12-01）**：Tauri 版走 **foliate `view.search()` + CFI 定位（前端侧）**；`booksearch.py` 保留给 Tk 版 / 老 HTTP 版与超大文件降级（**不为 Tauri 版接线**）。本报告 P0-c 的选型状态已据此定稿为「已选型：foliate 前端 + CFI」。**交叉引用见 `docs/READER-ROADMAP.md` §4 F-01** |
| **P0-f 跨端定位串互通** | **P0-f**（P0，1–1.5 人日，批次 1b） | **完全一致**：编号已统一为 `P0-f`（PM 路线图 §4 有完整章节；其 **F-21 收敛治理** P1 批次 3 对应本报告的 **F-22**）。**定级判据**（团长拍板）：「**是否静默损坏用户数据**」，而非「是否像阅读器」——本报告的「功能没有 vs 功能有但坏的」论证已被采纳写进路线图 §2 第 4 条。**失效清单**已按 pm 逐条源码核实收敛：① Tauri CFI 进度 → Tk 打开静默归零（`reader.py:535/539`，**唯一静默的一条**）；② Tk `kb:` 书签/笔记 → Tauri 点不动无兜底（**只缺书签/笔记这一路，进度那路 Tauri 侧已有兜底**，`useReaderRuntime.ts:133-160`）；③ Tauri CFI 书签在 Tk 点不动 → 显式报错、不丢数据、定级中低。**范围仅 EPUB、不丢数据**；「进度互相覆盖」已按 `kindle/reader.py:664` 更正为正常场景。**修法已按 pm 采纳写成最终版**：主路径 = **文本载荷反查**（`epubdoc.locate_by_text()` 复用 `search()` 扫描逻辑，一级用 annotation 的 `text` / bookmark 的 `excerpt` 反查，精度接近 exact），兜底 = percent 折算；Tauri 侧 `jumpTo` 复用 `useReaderRuntime.ts:133-160` 已跑通的 kb→CFI 迁移（**后端零改动**，`kb_core.py:227 m_progress_resolve` 已能解析 kb:）。**否决理由保留**：CFI 精确换算（foliate CFI 走渲染后 DOM 节点路径 + 字符偏移，Tk 是 `_TextExtractor` 按 `_BLOCK_TAGS` 白名单切块，**段落切分口径根本不同**，再叠加 `_merge_tiny_chapters()` 合成章、索引再错一层）；并存两套串（对直读 MOBI 无意义，且把换算塞进写入路径会让高频建书签变慢）。**lansync LWW 已写入**：验收加一条「两端各写一次进度后触发同步，两端各自的定位串都不被对方覆盖（收到非本端格式的串时保留原值）」 |
| F-02 视觉高亮体系（含跨页高亮） | P0-a | 一致。pm 判定「同 section 内跨页由 foliate Overlayer 的 getClientRects 天然连续、不额外计工作量」与本报告一致（跨页并入 P0-a，不单列） |
| F-03 自产标注导出 | P0-b | 一致。**范围互补**：本报告已核实导出器 + UI 已存在，只缺 `annotations.json` 数据源接线；pm 决定只做 Markdown/CSV/JSON 三种（砍 TXT/HTML），与本报告「多格式导出不是 P0」的判断一致。**排期**：**团长已拍板 F-03 留在批次 1b**——理由见本报告 §1.4 的「闭环摊开」与路线图 §7（F-02/F-03 改同一个数据模型、回归窗口复用、用户视角是闭环、12–19 人日不算失控）；**它是「带」这一环的唯一载体，不可后移**（详见本报告 §1.4 闭环论证） |
| F-04 阅读器内朗读 | P0-d | 一致。补一条：Tk 版已有选区/整章朗读可作行为基线，但「逐句跟读 + 跟读高亮」需 foliate tts.js |
| 跨页高亮 → 归入 F-02 | P0-a 内含 | 一致 |
| **搜索命中完整度（形态差异）** | **Tk 版专属**（P1，随 P0-c 一并修） | **一致，并已补形态限定**：**前半句成立**（Tk 版 `epubdoc.py:439` `pos = low.find(q)` 每段只报一个命中，KOReader 全量列出）；**但该结论只适用于 Tk 版——Tauri 版不落后、反而更强**：foliate `search.js` 是**全量 yield**（同段多次全部列出）+ `Intl.Segmenter` 分词 + 可配 `matchCase`/`matchDiacritics`/`matchWholeWords`。所以**「随 F-01 一并修」在 Tauri 侧不是修缺陷、是保持这个优势**，在 Tk 侧才是「修每段只报一次」。pm 已把验收标准第 9 条按 foliate 的更强语义写（「同段多次全部列出」）并注明「**按 foliate 更强语义对齐，不是与 Tk 对齐；两端语义差异属能力差异不是 bug**」——本报告 D 表与本行均已据此标注形态限定 |
| Book Map / Page Browser → P1 | P1-1 / P1-2 | **一致**，本报告原本即判 P1（pm 降级理由：需自建离屏渲染缓存层，5–8 人日） |
| 插件系统 → P1 | P1-5 | 一致（后端 4 扩展点已有，成本在 Tauri 侧 UI）。**已拍板：对外扩展点收窄为「书源 + 词典」两个，theme/format 暂不开放保留协议位**——本报告 §1.4.1 已按此写成结论 |
| 第三方笔记同步 → 中低 | P2-6 | 一致，且本报告给出**加强理由**：KOReader 的跨端同步全部依赖第三方 OAuth 账号，而它在 Windows 上没有官方对手覆盖——**我们「本地导出 + 局域网 + 零云」的路径在这块是空白地带**，这是差异化而非纯功能项 |
| 墨水屏/触屏专项进一步下调 | 「形态不适用」标注 | 一致。本报告已在「不该追」明确写为**形态不适用而非差距**：KOReader 的墨水屏优化、触屏手势、休眠唤醒对 Win11 桌面不成立，逐项对比时应单独标注，不记为缺失 |
| PDF 高亮写回 / K2pdfopt / OCR → 明确不做 | **「OCR 不做时的兜底诊断」**（P1，0.2 人日）+ P1-7 + P2-7 | **一致**：本报告已按 pm 的口径改述——**不写成独立功能项，而写成「OCR 不做时的兜底诊断」**，归 P1，作为 P0「明确不做 + 替代路径」的备注。核实确认「识别扫描件 + 明确诊断」今天已做到（`kindle/reader.py:596` → `useReaderRuntime.ts:77` → `Reader.tsx:159-162`），**缺的只有第三步「替代指引」**，约 0.2 人日、后端零改动前端零新增组件 |
| Joplin/Readwise/Memos、OPDS、Wikipedia 查词、在线翻译 → P2 或砍 | P2-1 / P2-2 / P2-6 | 一致 |
| 其余 9 条明确砍掉项（墨水屏专项、自研分页引擎、插件执行任意代码等） | 不在报告中列差距 | 一致 |

**已关闭的待确认项**：① 扫描版 PDF 的处理方式已由 pm 定案——**不列 P0、不整条砍掉，改为 P1 的「OCR 不做时的兜底诊断」**（0.2 人日，后端零改动、前端零新增组件），

---

[选品洞察师产出：竞品对标与差异化定位]
