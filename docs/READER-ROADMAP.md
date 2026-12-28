# Kindle Bridge 阅读器功能优化路线图

> 版本：2026-12-01 · 作者：产品主理人（pm）
> 代码基线：`35f0975`（fix(reader): 全屏与窗口缩放时阅读区自适应铺满）
> 输入：team-lead 下发的已核实事实清单 + KOReader 对标基线 + 本仓库代码实测（reader/ 11 文件 1263 行、kb_core.py 38 个 @method、foliate-js v1.0.1）

---

## 1. 现状一句话诊断

**我们已经有「称职阅读器」的骨架，但缺三样让它能被每天使用的东西：找得到、标得下、带得走。** 排版、目录、进度、查词、书签这五件基本功齐了，但正文无法全文搜索（`useReaderRuntime.ts:62` 的 `directMobi` 分支只做 `view.open()`，全书正文从未被遍历）、划词只存纯文本不留任何视觉痕迹（`useMarks.ts:64 addNote()`）、自产标注导不出去（`kindle/exporter.py:173 build_export()` 只处理 Kindle 设备 clippings）——与 KOReader 的差距不在「功能少」，而在**没形成读—标—找—带的闭环**。 此外有两处结构性负债会在下一轮开发中反复咬人：**Tauri 版与 Tk 版能力严重不对等**（Tk 有全文搜索 `desktop/epubdoc.py:430`、沉浸模式 `viewmix.py:23`、迷你地图 `reader.py:309`、阅读统计，Tauri 全无），以及**两端共用同一份数据文件却写进互不兼容的定位串**（`progress.json` / `bookmarks.json` / `annotations.json` 共用，定位串一个 `kb:href:para:char` 一个 CFI，**导致跨端书签点不开、进度互相覆盖 —— 这是当前版本就存在的数据可用性缺陷**，见 §7 决策点 D1）。

### 1.1 平台定位补充：Windows 桌面是我们的独占窗口，不是 KOReader 的主战场

**已核实：KOReader 官方没有 Windows 桌面发行版**（最新 v2026.07.1 只提供 Kindle / Kobo / PocketBook / Cervantes / reMarkable 设备端 zip，桌面只有 Linux AppImage / deb / Flatpak，另有 Android APK 与 macOS / Linux 开发模拟器）。

这条事实对本路线图有三个直接影响：

1. **「对标 KOReader」是功能对标，不是形态对标。** KOReader 的形态是「设备端阅读器 + 桌面只是模拟器」，我们的形态是「Windows 桌面阅读器 + Kindle 桥接工具」。它有的能力（设备端墨水屏优化、触屏手势、休眠唤醒）**对我们基本不成立**，不必追逐；我们缺的（Windows 桌面上的搜索/标注/导出工作流）**恰好是 KOReader 用户回桌面后也无处可去的部分**。
2. **因此 P0 的选择可以更激进地偏向「桌面工作流闭环」。** 用户在 Kindle 上用 KOReader 划的词，回到 Windows 想要「搜出来、导出成 Markdown、丢进笔记软件」—— **这条链路目前只有我们有基础设施（`exporter.py` 导出通道 + `freebooks`/`deliver` 投递链），但没有自产标注的入口**。F-03 因此从「锦上添花」升为 P0。
3. **差异化点不是「功能比 KOReader 多」，而是「在 Windows 上把读—标—带这条链做通」。** KOReader 的跨端同步走 Joplin / Readwise / Memos / Flomo / XMNote（全部要求用户装第三方服务、授 OAuth、接受出网）；我们走的是**本地导出 + 可选的局域网同步**，零云底线。这是一个可以长期守住的差异点，也是 §8 里「不做内置第三方笔记同步」的真实代价来源——不是做不了，是**不做才有差异**。


---

## 2. 优先级判据

沿用 `product-design.md` 的判定三问，落到本项目：

| 级别 | 判据 | 数量级红线 |
|------|------|-----------|
| **P0** | ① 砍掉它，**阅读→标注→找回**的核心闭环走不通；② 能力后端已就绪、只差接线（低成本高回报）；③ 用户第一周就会因为没有它而感到「这阅读器不好用」；④ **已有功能在另一形态下静默损坏用户数据**（判据不是「是否像阅读器」，而是**是否静默**——用户会认为我们的软件丢了他的数据，且随使用越来越糟） | ≤ 总项数 40%（本表 22 项，**P0 取 5 项** = F-01 / F-02 / F-03 / F-04 / P0-f ≈ 23%；F-21 收敛治理留 P1） |
| **P1** | 显著提升日常使用效率，缺失时闭环仍能走通；**优先补齐 Tk 版已有能力**（避免双轨越拉越开） | 主力区（10 项） |
| **P2** | 锦上添花／个性化／生态扩展，推迟无伤 | 清单式（6 项） |

补充两条硬约束（直接决定某些项被降级或砍掉）：
- **零云底线**：任何需要常驻网络服务或出网的功能，默认不做，只允许「用户显式开启」或「走插件扩展点由用户自备」。
- **不新增重量级依赖**：OCR、k2pdfopt、Elasticsearch 之类一律不进核心依赖链。

---

## 3. 优化项总表

| 编号 | 功能 | 类别 | 优先级 | 工作量（人日） | Tk 已有可复用 | 依赖项 |
|------|------|------|------|--------------|--------------|--------|
| F-01 | 书内全文搜索（foliate `search.js` + CFI 定位 + 局部/全书两档） | 搜索 | **P0** | 3–4 | ⚠️ 部分（Tk 有但语义更弱、无 MOBI 直读覆盖） | F-00 |
| F-02 | 视觉高亮体系（划词即显色 + 5 样式 × 6 色 + 跨页连续 + 持久化） | 标注 | **P0** | 5–8 | ⚠️ 部分（Tk 只有纯文本标注） | F-00 |
| F-03 | 自产标注导出（Markdown / CSV / JSON） | 标注 | **P0** | 3–4 | ✅ **已完成**（2026-12-14，`exporter.py` 三纯函数 + 四层链路 + Rust 保存对话框） | F-02 数据模型 |
| F-04 | 阅读器内朗读（句级跟随高亮 + 自动续读 + 降级链） | 排版 | **P0** | 5–7 | ✅ `reader.py:1005 speak_page()` | F-02 高亮渲染层 + **sidecar 线程池（硬前置）** |
| P0-f | **跨形态定位串互通缺口**（Tk 侧 CFI→spine 映射兼容读 CFI + 双向提示 + Tauri 侧 `kb:` 兜底） | 治理 | **P0** | 1–1.5 | ✅ 已完成（2026-12-14，CFI→spine 映射 + percent 两级兜底 + 双向提示 + lansync 异格式保护；44+19 测试通过） | 无（与 F-01 解耦） |
| F-21 | 跨端定位串**收敛治理**（把 P0-f 的散落兜底抽成统一 `useLocator` + `locator.resolve`） | 治理 | P1 | 2–3 | ✅ **已完成**（2026-12-28，`lib/locator.ts` + `useLocator.ts` + `locator.resolve` 三端单一入口，单测 10/0 + 浏览器实测 23/0） | P0-f（兜底已就位，本项做收敛） |
| F-05 | 沉浸/专注模式 + 迷你进度条 | 体验 | P1 | 1–2 | ✅ `viewmix.py:23 toggle_immersive`、`reader.py:309 mini_map` | 无 |
| F-06 | 划词浮动工具条（查词/高亮/朗读/复制 就地唤起） | 体验 | P1 | 2–3 | ✅ **已完成**（2026-12-23，`useSelectionToolbar.ts` + `SelectionToolbar.tsx`，60ms 弹出 / 四动作 / 边界翻转，浏览器实测 15/0） | F-02 |
| F-07 | 高亮 / 笔记 / 书签统一列表 + 全文检索 | 标注 | P1 | 2–3 | ✅ **已完成**（2026-12-23，`UnifiedMarks.tsx` 三类同列 + 类型标签 + 关键词过滤 + 点击跳转，浏览器实测 10/0） | F-02 |
| F-08 | 历史位置回跳 + 固定页 pin | 导航 | P1 | 2–3 | ✅ **已完成**（2026-12-23，`progress.json` 扩展 history/pin + `HistoryPanel.tsx`，跨书 pin 保留并可跳转，浏览器实测 25/0 含 F-12） | F-00 |
| F-09 | EPUB 脚注/尾注跳转 | 导航 | P1 | 2–3 | ✅ **已完成**（2026-12-23，`useFootnotes.ts` + `FootnoteOverlay.tsx`，foliate `FootnoteHandler` 弹层 + 返回引用处，浏览器实测 24/0 含 F-10） | foliate `footnotes.js` |
| F-10 | 内嵌图片点击放大 | 导航 | P1 | 1–2 | ✅ **已完成**（2026-12-23，`useImageZoom.ts` + `ImageZoomOverlay.tsx`，25%–400% 缩放 + Esc 关闭位置不变，浏览器实测 24/0 含 F-09） | **自研**（原表依赖 `quote-image.js` 系勘误，见下） |
| F-11 | Book Map / Page Browser 缩略图浏览 | 导航 | P1 | 5–8 | ✅ **已完成**（2026-12-24，`lib/bookmap.ts` + `lib/thumbCache.ts` + `BookMapPanel.tsx`，300 页探针网格 ≤5s、懒加载、点击 ≤500ms 跳转、逐页停留热力，浏览器实测 17/0） | 离屏渲染缓存层（已自研落地） |
| F-12 | 阅读统计面板（时长/页数/天趋势） | 体验 | P1 | 3–4 | ✅ **已完成**（2026-12-23，Tauri 侧 `useReadingStats.ts` 心跳 + 切书结算 + `Stats.tsx` 面板；Tk 侧沿用 `viewmix.py:162 _flush_reading_stats`，浏览器实测 25/0 含 F-08） | 无 |
| F-13 | 局域网同步 UI（默认不监听，显式开启 + PIN） | 生态 | P1 | 3–4 | ✅ `desktop/lansync.py` 全套 + `services.lansync_*` 6 函数 | 零云开关落地 |
| F-14 | 插件管理 UI（**对外只开放 booksource + dictionary 两个扩展点**） | 生态 | P1 | **2–3** | ✅ **已完成**（2026-12-28，`Plugins.tsx` + `plugins.py` 门控与公开视图；默认关闭、显式开启、只声明不执行；后端单测 8/0 + 真实 Edge/CDP 实测 24/0 桥接真实 kb_core.py） | 扩展点注册表（已对齐） |
| F-15 | OPDS 书库浏览 | 生态 | P2 | 3–5 | ❌ | 需外部服务器 |
| F-16 | Wikipedia 在线查词 | 生态 | P2 | 1–2 | ❌ | 需出网 |
| F-17 | 在线翻译（Google/Bing） | 生态 | P2 | 2–3 | ❌ | 需出网 + 凭据 |
| F-18 | 第三方笔记同步（Joplin / Readwise / Memos） | 生态 | P2 | 4–6 | ❌ | 需 OAuth + 出网 |
| F-19 | 断词词典（中文/英文 hyphenation） | 排版 | P2 | 2–3 | ❌ | 词典数据 |
| F-20 | 墨水屏 / 触屏手势专项优化 | 体验 | P2 | 2–4 | ❌ | 定位不匹配 |

**关于 `kindle/booksearch.py` 的定位（避免误读）**：它是 **Tk 版 / 老 HTTP 版（`app.py` 的 `/api/reader/search`）的既有实现**，未挂 `kb_core.py`，**Tauri 版不走此路径**（Tauri 版搜索走 foliate `view.search()`，见 F-01）。它只吃 EPUB，对 Tauri 版直读的 MOBI 家族不适用。**不删不改，也不为 Tauri 版接线。**

**明确不做**（详见 §8，共 12 条）：OCR 扫描件识别、k2pdfopt 级 PDF 重排、内置在线书库/OPDS、内置 Wikipedia/在线翻译查词、内置第三方笔记同步、墨水屏专项优化、自研分页引擎、插件执行任意代码、高亮写回原文件、**不把 Tk 版迁到 CFI / 不让 Tauri 新增 `kb:` 串 / 不做存量迁移**、**不为平台对等而重写或废弃 Tk 版**、**不在 Tk 版新增功能 / 不做双形态同步开发**。

---

## 4. P0 详细设计

### F-00 前置底座（不单独占编号，是所有 P0 的共同前置）

四项 P0 都要穿过同一条后端通道，通道本身有 4 个必须同步改的地方，**漏一处就是白名单 `method not allowed` 报错**：

```
kb_core.py  @method("xxx")          ← 方法注册（重名直接抛错，已验证）
desktop/services.py  def xxx(...)    ← 业务封装
app/src/lib/core.ts  api.xxx()      ← 前端封装
app/src-tauri/src/lib.rs METHODS[]  ← ("xxx", 超时秒) 白名单
```

另加三条横切约定：
1. **重活不进渲染主线程**：`sidecar` 的 `main()` 是逐行读 stdin 的单线程循环（`kb_core.py:892`），任何耗时操作必须放到 `concurrent.futures.ThreadPoolExecutor` 里跑，且 stdout 写入要加锁（协议行不能交错）。
2. **foliate 事件生命周期**：`<foliate-view>` 是自定义元素，切书时 `useReaderRuntime` 的 cleanup 会 `view.destroy()`。任何 `addEventListener` 必须在同一 cleanup 里解绑，否则切书后回调打到旧 view。
3. **后端返回体统一 JSON 可序列化**（`kb_core.py` 顶部注释已强调），二进制（导出文件）一律 base64。

---

### F-01 书内全文搜索【P0 / 3–4 人日】（foliate `view.search()` + CFI 定位）

> **团长决策 1（2026-12-01，已定案不再论证）**：Tauri 版全文搜索走 **foliate `search.js` + CFI 定位（前端侧）**，不走后端 Python 索引。方案 B（`booksearch.py`）降为批次 3C 可选项，见下方三方案对比。
> **给竞品对标报告的选型结论**：`docs/READER-BENCHMARK.md` §1.4 P0-c 列出的「三条并存路线需先选型」，**此处即选型结论** —— 选 foliate 前端（方案 A），`booksearch.py` 保留给 Tk 版 / 老 HTTP 版与超大文件降级（方案 B）。**该报告 P0-c 行「需先选型」的表述可据此定稿为「已选型：foliate 前端 + CFI」。**

#### 现状问题（具体到文件/函数）

- `app/src/pages/reader/useReaderRuntime.ts:62-90`：`directMobi` 分支只做 `api.refreshShelf()` 然后 `view.open(bookUrl(key))`，**没有任何索引动作**；`useReaderRuntime.ts:132` 只把 `view.book.toc` 交给 `useToc`，全书正文从未被遍历。
- `app/src/lib/core.ts:74-160` 的 `api` 对象里没有搜索方法；`kb_core.py` 的 38 个 `@method` 里也没有 `search.*`。
- **后端有一份生产可用的搜索算法，但它不属于 Tauri 版链路**：`kindle/booksearch.py`（288 行，纯标准库，中文 2-gram postings、英文整词、LRU 3 本按 mtime 失效、容量闸门 2000 章 / 20MB / 64MB，已有单测 `_test/test-search-bookmarks.py`）。**全仓只有两处引用**：`app.py:38` 导入 + `app.py:936` 调 `get_index`/`query` 响应旧 HTTP 服务的 `/api/reader/search`。`kb_core.py` 无搜索方法、`desktop/services.py` 只有 `free_search`（公版书）与 `classics_search`（古籍）、`core.ts` 与 Rust 白名单均无。
  > **团长决策 3：`booksearch.py` 不删、不改，作为「Tk 版 / 老 HTTP 版（`app.py` 的 `/api/reader/search`）的既有实现」保留。Tauri 版不走此路径。** 此处记录是为避免后人误以为「Tauri 版有现成后端搜索可用」——它对 Tauri 版是「算法可复用、4 层接线全缺」，且 MOBI 前提不成立（见下条）。
- **且它的 MOBI 前提在 Tauri 版不成立**：`booksearch.py` 的设计注释写明读的是「已转成 EPUB 的文件」（TXT 现打包、MOBI 经 Calibre 转换后的缓存），但 Tauri 版 MOBI/AZW/AZW3/PRC 走 foliate **原文件直读**（`useReaderRuntime.ts:62` directMobi 分支），**不产生 Calibre 转换缓存**，`kb://` 直读原始字节 → `booksearch.py` 在这批格式上**根本无法启动**。**它不是「全格式统一」的方案。**
- 对照组：**Tk 版已经有书内全文搜索**（`desktop/ui/pages/reader.py:355-369` 的「搜索」标签页 = 输入框 + 「查找」按钮 + 「命中/章节」两列结果树；`reader.py:1069 search_book()` 调 `self.doc.search(...)`；实现在 `desktop/epubdoc.py:430 EpubDocument.search()`，纯标准库，命中带 `chapter_title` + 上下文片段 + `kb:href:para:char` 定位串）。**「Tauri 版无全文搜索」这个结论对 Tk 版不成立**——本项是「Tk 已有、Tauri 缺」，属补齐而非新造。
- **Tk 版搜索的三条限制**（决定了我们不能简单照搬）：
  1. **只覆盖 EPUB 文本层**：`epubdoc.py` 走 `desktop/services.py:233 book_document()` → `kindle/reader.py:621 ensure_readable()`，TXT/MOBI/PDF 都先转成 EPUB 再解析，所以实际覆盖面比「只支持 EPUB」宽（MOBI 经 Calibre 转换后可搜），但**扫描版 PDF 仍无解**。
  2. **每段只报一个命中**：`epubdoc.py:439 pos = low.find(q)` 每段只取首次出现，一段里出现三次同词只报一条。`booksearch.py` 同样是每段一个命中（`booksearch.py:272 i = low.find(terms[0])`）——**但 foliate 的 `search.js` 是全量列出**（`search.js` 逐个 yield 全部匹配）。**这意味着 Tauri 版用 foliate 方案反而比 Tk 版更强，验收标准应按 foliate 的全量语义写。**
  3. **定位串是 `kb:href:para:char`**（`epubdoc.py:159 Chapter.locator()`），与 foliate 的 CFI 是**两套完全不同的体系**。见下方「双形态定位串冲突」。

#### 双形态定位串冲突（**本项最需要先拍板的决策点**）

**已核实的冲突事实**：

| | Tk 原生版 | Tauri 版 |
|---|---|---|
| 定位串 | `kb:href:para:char`（`epubdoc.py:159`） | `epubcfi(...)`（foliate `getCFI`） |
| 渲染引擎 | 自研 tk.Text 分页（`desktop/epubdoc.py` 解析 EPUB → blocks） | foliate-js paginator |
| 书签/笔记写入 | `svc.add_bookmark(..., self.current_loc(), ...)`（`reader.py:1022`）→ 存 `kb:` 串 | `api.addBookmark(key, cfi, ...)`（`useMarks.ts:54`）→ 存 CFI |
| 进度写入 | `svc.save_progress(..., self.current_loc(), ...)`（`reader.py:783`）→ 存 `kb:` 串 | `api.saveProgress(key, cfi, ...)` → 存 CFI |

**而两端写的是同一个文件**：`kindle/reader.py:42-45` 的 `PROGRESS_PATH` / `BOOKMARK_PATH` / `ANNOT_PATH` / `STATS_PATH` 全部落在 `bookshelf/` 下，`progress.json` / `bookmarks.json` / `annotations.json` **被 Tk 与 Tauri 共用，无区分前缀**。

**这导致三个真实故障**（不是理论风险）：

1. **Tk 版写的书签在 Tauri 版点不动**：`useMarks.ts:118` 直接 `view.goTo(cfi)`，foliate 的 `resolveNavigation`（`view.js:433`）对非 CFI、非 href 的串会走 `book.resolveHref(target)` 分支并抛错 → 静默失败。`useMarks.ts:115 jumpTo` 也没有像进度那样做 `kb:` → 片段 → CFI 的降级迁移。
2. **Tauri 版写的书签在 Tk 版点不动**：`reader.py:1060-1063 _goto_bookmark` 用 `self.doc.locate(m.get("cfi"))`，`epubdoc.py:409 locate()` → `Chapter.parse_locator()` 只认 `kb:` 正则（`epubdoc.py:164`），传 CFI 进去返回 None → 弹「这个书签的定位已失效」。
3. **同 key 的进度串体系被后写者换掉**：`progress.json` 按书籍 key 分记录，**不是互相覆盖**（实测 20 条记录并存）。但**同一本书**在两端先后阅读时，后写入的一方会把定位串换成自己的体系 —— 这是「记录被换掉」而非「记录丢失」，属可预期行为，**不列为缺陷**。Tauri 版对 `kb:` 进度**已有降级迁移**（`useReaderRuntime.ts:137` 走 `api.resolve` 把 `kb:` 解析成片段再转 CFI），但**只对进度生效，对书签/笔记无效** —— 缺口在书签/笔记这一路。

**结论：这不是「要不要统一」的抽象问题，而是当前版本就存在的跨端数据不互通缺陷。** 修复已独立列为 **P0-f**（见下节），F-01 只负责让搜索命中统一产出 CFI，**不重复承担互通修复**。


#### 三方案对比（**首选：方案 A「foliate 前端搜索」**）

| 维度 | **方案 A：foliate `search.js`（前端）★ 首选** | 方案 B：`booksearch.py` 索引（后端） | 方案 C：局部搜索（前端，仅当前节） |
|------|------|------|------|
| **覆盖格式** | **全部可搜文本的格式**：EPUB / **直读 MOBI 家族** / FB2 / TXT 打包 / PDF 转 EPUB —— `view.search()` 走 `book.sections` + `createDocument()`（`view.js:517 #searchBook` 遍历 `this.book.sections`）。**唯一例外是 CBZ 漫画**：`comic-book.js:48` 的 sections 只有 `load`、**没有 `createDocument`**，而 `view.js:520` 是 `if (!createDocument) continue` → **漫画书搜不了**（也不该搜，页内无文本） | **仅 EPUB**。`booksearch.py:152 build_index` 用 `zipfile` 打开 EPUB 容器，**对 Tauri 版直读的 MOBI 家族完全不适用**（直读不产生 Calibre 转换缓存，无 EPUB 落地文件） | 仅**当前已渲染 section**。`textWalker` 直接作用于 iframe doc，零 `createDocument` |
| **是否阻塞 sidecar** | **完全不阻塞**。全部在渲染进程内做，不碰 sidecar | **会阻塞**。`kb_core.py:896` 是 `for line in sys.stdin:` 单线程 JSON Lines 循环，**无线程池**（已核实无 `threading`/`concurrent` 导入）。建索引期间 sidecar **所有** `@method` 全不响应——不是「用户看不到进度」，是整个 sidecar 僵住 | 不阻塞 |
| **定位串体系** | **CFI**（`view.js:515` 单节 / `view.js:523` 全书，`this.getCFI(index, range)`），与进度/书签/笔记同体系，**天然支持直读 MOBI** | **无定位串**。返回 `{href, spine, chapter, before, match, after, para, offset}`（`booksearch.py:276`），定位要二次反查 | **CFI**（同 A） |
| **工作量** | **3–4 人日**（纯前端，无后端接线） | **6–8 人日**（`booksearch.py` **尚未挂 `kb_core.py`**，需补 `@method` + services 封装 + core.ts 封装 + Rust 白名单 **4 层接线** + 为 sidecar 引入线程池） | **1–1.5 人日**（作为 A 的降级前置一并做） |
| **适用场景** | **默认主通道** | ① 给 Tk 版 / legacy HTTP 版做统一索引语义；② 超大文件（章节极多）的降级路径 | **大文件降级的第一档**：先搜当前节，秒回 |

**首选方案 A 的四条理由**（逐条对应上表）：

1. **唯一覆盖直读 MOBI/PDF 的路径**。方案 B 的 `booksearch.py` 读的是「已转成 EPUB 的文件」，而 Tauri 版 MOBI/AZW/AZW3/PRC 走 foliate 原文件直读（`useReaderRuntime.ts:62` directMobi 分支），**根本不产生 Calibre 转换缓存**，`kb://` 直读原始字节 —— 方案 B 在这批格式上**根本无法启动**。方案 A 扫的是已渲染的 iframe DOM，与格式无关。
2. **不占用 sidecar 主循环**。方案 B 的索引构建必须落在 sidecar 进程内（它读本地文件），而 sidecar 是单线程 stdin 循环，索引期间所有方法全僵。方案 A 全程在前端渲染进程内，不产生跨进程阻塞。
3. **定位串与既有体系一致**，直接产出 CFI，与团长决策 2「CFI 为唯一主体系」天然吻合，**不需要任何额外适配**。
4. **零新增依赖、零后端改动**：`foliate-js` 已在 `package.json` 里，`search.js`（111 行）与 `text-walker.js`（40 行）都是现成模块。

**方案 B 的价值仍然保留，但降级为「统一索引语义 + 超大文件降级」**：`booksearch.py` 是**生产可用**的纯标准库实现（中文 2-gram postings、英文整词、LRU 3 本按 mtime 失效、容量闸门 `_MAX_CHAPTERS=2000` / `_MAX_TEXT_BYTES=20MB` / `_MAX_INDEX_BYTES=64MB`），且已有单测（`_test/test-search-bookmarks.py`）。**但它当前只挂在 legacy HTTP 版的 `app.py:38`（导入）+ `app.py:936`（`get_index` + `query`）上，`kb_core.py` 的 38 个方法里没有任何搜索方法，`desktop/services.py` 里只有 `free_search`（公版书检索）与 `classics_search`（古籍检索），`core.ts` 与 Rust 白名单也没有。** 所以它对 Tauri 版是「**算法可复用，接线全缺**」，不是「现成能力」。**方案 B 的接线应放在批次 3，且只在确有超大文件需求时启动。**

#### 实现方案（方案 A）

**核心 API：`view.search(opts)`（`view.js:529`）是 async generator。实测产出形态（已逐行核对 `view.js:542-566`）：**

```js
// ① 全书搜索（不传 index）：view.search({ query })
for await (const r of view.search({ query: "春江" })) {
    // r = { label: "第三章", subitems: [{ cfi, excerpt }] }  ← 该节的全部命中
    // r = 'done'                                               ← 结束标记
}
// ② 单节搜索（传 index）：view.search({ query, index })
//    → 走 #searchSection，逐条 yield { cfi, excerpt }（无 label、无分组）
```

**⚠️ 两处易错点（源码实测，勿凭印象写）**：
- **`r` 的顶层有 `progress` 字段**。`view.js:525` 的 `#searchBook` 内部先 `yield { progress }`（分母是 **section 数**，不是命中数），这个对象**没有 `subitems`** → 走 `search()` 外层的 else 分支 → 被 `yield result` **原样透出**（`view.js:553-560`）。所以消费时要按形态分派：`typeof r === 'string'`（`'done'` 收尾）/ `r.progress !== undefined`（进度）/ `r.subitems`（全书模式的分组命中）/ `r.cfi`（单 section 模式的逐条命中）。
  → **进度 UI 直接用 `r.progress` 即可**；`progress` 缺失时再按已收到的分组数自行估算。
  ⚠️ **不要用 `if (r.subitems)` 之外的条件去"排除"进度对象** —— 进度对象和分组对象走的是同一个 for-await 循环，先判 `r.subitems` 再判 `r.progress` 的顺序才对。
- **`r.label` 来自 `this.#tocProgress.getProgress(result.index)?.label ?? ''`**（`view.js:552`），**无 TOC 的书会得到空串**（不报错，只是章节名为空）。UI 需容错：label 为空时用「第 N 节」兜底。

`excerpt` 结构由 `search.js:6 makeExcerpt` 给出：`{ pre, match, post }`，**pre/post 各 50 字**（`search.js:2 CONTEXT_LENGTH = 50`），已含章节外的上下文，UI 可直接展示。

**接法（四步）**：

1. **新建 `app/src/pages/reader/useSearch.ts`**（约 150 行）：
   - `search(query)`：`for await (const r of viewRef.current.search({ query }))` 消费 generator；**按形态分派**（顺序重要）：`r === 'done'` → 结束；`r.subitems` → 该节命中 push 进结果数组并记下 `r.label`（章节名，为空则兜底「第 N 节」）；`r.progress !== undefined` → 更新进度百分比；`r.cfi` → 单 section 模式的逐条命中。
   - **消费 generator 天然是异步分片的**：`view.search` 内部每节 `await createDocument()`，节与节之间让出事件循环 → **不卡 UI**。这是方案 A 相对方案 B 的关键优势，不需要额外的分片调度代码。
   - **命中数上限**：`MAX_HITS = 500`。超限时 `break` 掉 generator（async generator 支持 `break` 提前终止，`for await` 会调用 `generator.return()`）→ 界面显示「已显示前 500 处，请细化关键词」。
   - **取消**：新查询开始时先 `break` 掉上一次未完成的 generator（保存 generator 引用），避免旧结果串台。
   - **输入去抖 250ms + 递增 seq 丢弃过期响应**（同 legacy `web/app.js:2688` 的 `RD.searchSeq` 手法）。

2. **命中结果列表 UI（新建 `app/src/pages/reader/SearchPanel.tsx`）**：
   - 结果项展示 `章节名 · 前 50 字 / 命中词 / 后 50 字`（`excerpt.pre/match/post` 直接用，**不需自己截取**）。
   - 同章节的多个命中折叠为一组（`view.search` 本来就是按节 yield 的 `subitems`，天然分组）。
   - 搜索中显示进度百分比（**用 `r.progress`**，分母是 section 数不是命中数 —— 措辞要写成「已扫描 N%」，别让用户误解为「已找到 N%」）；`r.progress` 缺失时退回「已找到 N 处」。

3. **跳转**：`view.search` 已经产出 `cfi` → 直接 `view.goTo(cfi)` 即可精确定位，**无需 `rangeFromSnippet` 反查**（那是方案 B 才需要的）。跳转后 foliate 会自动给命中处加 `SEARCH_PREFIX` 标注并描边（`view.js:547` 调用 `addAnnotation`）→ **搜索命中自带高亮，不用额外画**。清理用 `view.clearSearch()`（`view.js:564`）。

4. **面板接入（落点已定）**：`Reader.tsx` 现有 `marks-tabs`（`Reader.tsx:271`「书签/笔记」两 tab）扩成三段式：**「书签 / 笔记 / 搜索」**。

   **为什么落在右侧栏而不是独立面板**：
   - **与现有 marks 状态机同构**：书签/笔记/搜索本质都是「这本书的标记集合」，共用 `Reader.tsx:84` 的 `tab` 状态与 `useMarks` 的 `refreshMarks` 刷新路径，实现成本最低；
   - **不新增面板切换成本**：独立面板要引入「面板开/关」的第二套状态机（与已有的全屏 `viewport.fullscreen`、抽屉状态叠加），交互复杂度上升；
   - **阅读器右侧栏本来就是标记区**：目录、设置、书签、笔记都在这里（`Reader.tsx:222-328`），搜索放这里符合用户心智。

   **命中列表过长的问题怎么解决**：**结果区在右侧栏内部独立滚动**（`overflow-y: auto` + 固定 max-height），**面板本身可折叠**（复用 `ReaderSettings` 的折叠头样式）。**不新开浮层、不做全屏搜索页**。

   **正文区宽度：恒定，不收窄**（团长决策，已确认）。理由与风险：
   - 收窄右侧栏 → `.reader-host` 宽度变化 → `useReaderViewport.ts:22 scheduleRender()` 的 `ResizeObserver` 触发 → `renderer.render()` **重排分页**。foliate 的 `render()` 内部有 `#scrollToAnchor(anchor)` 保位置，但**在用户输入搜索词、结果逐条刷新的过程中反复触发重排**，会造成正文宽度抖动，且翻页位置是否稳定不可控。
   - **因此搜索面板展开时正文宽度保持恒定**，命中跳转一律用 `view.goTo(cfi)`（不依赖滚动位置计算）。
   - **实现时必须确认**：`ResizeObserver` 在右侧栏内容变化时**不应**触发 host 宽度变化——需给右侧栏结果区设固定宽度与独立滚动条，确保只有窗口 resize / 全屏切换才改变 host 尺寸。**这条要写进实现的验收项**（见验收标准第 12 条）。

**大文件（>5MB EPUB / 直读 MOBI / 章节极多）的降级策略（三档递进）**：

| 档位 | 触发条件 | 行为 | 用户感知 |
|------|---------|------|---------|
| **档 1：局部搜索**（默认先跑） | 打开搜索框即用 | 只搜**当前已渲染 section**，两种实现见下 | **毫秒级**出结果，界面标注「当前节」 |
| **档 2：全书搜索（异步分片）** | 用户点「搜索全书」 | `view.search({ query })` 全量，节间自然异步让出；带进度条与命中上限 | 大书需数秒，但**UI 不冻结**（进度可见、可取消） |
| **档 3：后端索引（降级，不在 P0 范围）** | 全书搜索超阈值（如 15s 未完成）或章节数 > 500 | 启动方案 B 的 `kb_core` 接线 | 需要 sidecar 线程池改造 + 4 层接线 |

**档 1 的两种实现（必须区分，产出结构不同）**：

| 实现 | 做法 | 产出 | 定位方式 |
|------|------|------|---------|
| **1a 裸 textWalker**（推荐） | `searchMatcher(textWalker, opts)(doc, query)` 直接作用于当前 iframe doc | `{ range, excerpt }` —— **Range + 上下文**，**没有 CFI** | 需要自己做文本定位：`range` → 手工算偏移 → 滚动到该 Range 所在位置 |
| **1b `view.search({query, index})`** | 传当前 section index，走 foliate 的 section 抽象 | `{ cfi, excerpt }` —— **CFI + 上下文** | `view.goTo(cfi)` 直接跳 |

- **1a 的优势与代价**：优势是**零 `createDocument`**（foliate 的 `#searchSection`（`view.js:512`）会 `await this.book.sections[index].createDocument()`，即重新解析一遍该章 XHTML）；代价是**不产生 CFI**，因为 `getCFI` 需要 foliate 的 section/anchor 上下文，自己算 Range→CFI 不划算（`app/src/lib/cfi.ts` 的 `rangeFromSnippet` 就是在做这种反向定位，精度有限）。
- **1b 的优势与代价**：产出 CFI 可直接跳转、能复用 `addAnnotation` 高亮机制；代价是**多一次 `createDocument`**（对当前已渲染的节是重复解析）。
- **1a 不需要 foliate 的 section 抽象**（不碰 `book.sections`、不碰 `createDocument`），**1b 需要**。这是两者的本质区别，不只是写法差异。
- **推荐**：默认用 **1a**（当前节的搜索是「看一眼确认有没有」，毫秒级最要紧，且 1a 的 Range 已足够做「滚动定位 + 局部高亮」）；**若需要 CFI 精确跳转则用 1b**。实现时两条都要，因为 1a 的结果要能一键转成 1b 的结果（用 1a 得到的 Range 调 `view.getCFI(index, range)` 补出 CFI 即可，**这一行代码就把 1a 的产物变成可跳转的**——`getCFI` 接受 Range 参数，见 `view.js:418`）。

**两档结果结构不同，UI 必须能同时承接（实现时最易踩的坑）**：

| | 档 1（局部） | 档 2（全书） |
|---|---|---|
| 产出 | `{ range, excerpt }`（1a）或 `{ cfi, excerpt }`（1b） | `{ cfi, excerpt }` + 章节 label |
| **章节标签** | **没有**（当前节的章节名要从 TOC 现取：`view.book.toc` 里匹配当前 index） | **有**（foliate 直接给 `r.label`） |
| **跳转方式** | 1a：滚动到 Range（`view.renderer.scrollToAnchor`）+ 局部高亮；1b/1a+getCFI：`view.goTo(cfi)` | `view.goTo(cfi)` |
| **UI 呈现** | 「文本片段 + 滚动定位」 | 「CFI + 章节标签 + excerpt」 |

**因此 `SearchPanel.tsx` 的结果项要做成两态**：档 1 结果项显示「片段 + （当前节）」，点击时若已有 CFI 则走 `goTo(cfi)`，否则走 `scrollToAnchor(range)`；档 2 结果项显示「章节标签 + 前后 50 字」，点击走 `goTo(cfi)`。**不要强行把两者塞进同一个数据结构**——档 1 的条目没有章节标签，硬塞会显示空章节名。

**档 1 的实现细节**：`textWalker` 可直接作用于已渲染的 doc（`text-walker.js:30` 的 `x.commonAncestorContainer ?? x.body ?? x`），因此局部搜索**不需要任何后端、也不需要 foliate 的 section 抽象**：

```ts
import { textWalker } from "foliate-js/text-walker.js";
import { searchMatcher } from "foliate-js/search.js";
// doc = view.renderer.getContents()[0].doc（当前已渲染节）
const matcher = searchMatcher(textWalker, { defaultLocale: "zh" });
for (const { range, excerpt } of matcher(doc, query)) {
    const cfi = view.getCFI(index, range);   // 同样是 CFI
}
```

（`searchMatcher` 签名见 `search.js:111`：`searchMatcher(textWalker, opts)` 返回 `(doc, query) => generator`，**调用方式与 `view.js:533` 相同**——即直接消费 foliate 内部搜索用的同一个匹配器，不自行实现分词或匹配逻辑。）

**为什么档 1 是默认而不是「用户手动选」**：用户搜「春江」时最想要的通常是「这本书哪里提到了春江」，全书搜索才是完整答案；但大书上全书搜索要等。因此默认给当前节的即时反馈 + 一个显式的「搜索全书」按钮，**兼顾即时性与完整性**，且两档的结果格式完全一致（都是 `{cfi, excerpt}`），UI 复用。


#### 【决策点 D1】定位体系：Tauri 版用 CFI，Tk 版保持 `kb:` 串，不强行统一

**推荐结论**：**Tauri 版命中定位一律用 CFI；Tk 版保持 `kb:href:para:char` 不迁移；两端各自实现，通过「读取时降级」互通，而不是「统一到某一种串」。**

**理由一：CFI 对 MOBI/PDF 天然可用，`kb:` 串天然不可用。**
`kb:` 串的三个字段是 `href`（章节路径）+ `para`（章节内段落序号）+ `char`（段内字符偏移），它**依赖 `epubdoc.py` 的自研 EPUB 解析器产出的 `chapters[].blocks[]` 结构**。foliate 直读的 MOBI（`useReaderRuntime.ts:62` 的 directMobi 分支）根本没有 `epubdoc` 那套 blocks 结构，`para` 无从谈起；PDF 转出的 EPUB 章节名是「第 N 页」、blocks 序号与 foliate 渲染出的 DOM 也不一一对应（`kb_core.py:231` 的注释已明说这一点：「epubdoc 的块索引与渲染后的 DOM 不一定一一对应」）。**结论：`kb:` 串在 Tauri 侧对 MOBI/PDF 天然失效，而 CFI 是 foliate 自己的坐标系，对 EPUB/MOBI/FB2/TXT/PDF 转 EPUB 一律有效。** 反向迁移（Tauri → Tk）同样不成立：Tk 版要定位必须自己解析 EPUB 并重算 blocks，无法消费 CFI。

**理由二：Tk 版的搜索代码可复用的是「匹配思路」，不是「定位串」。**
- **可复用的是「文本匹配」这件事本身**：`epubdoc.py:430 search()` 的子串匹配思路、`booksearch.py` 的倒排索引与 2-gram 方案（后者是纯标准库、容量闸门完备、有单测）。
- **不可复用的是 `kb:` 串本身**。Tk 版 `reader.py:1083 _goto_hit()` 的跳转靠 `self.chapter = hit["chapter"]; self.para = hit["para"]` —— 这是 **Tk 版自研分页器的内部状态**（tk.Text 的段落索引），与 `kb:` 串是同一个模型的两种表现，不是可以跨引擎搬运的定位。
- 因此正确做法是：**定位串各写各的**（Tk 写 `kb:`，Tauri 写 CFI），**索引实现可以各自演进**——Tauri 版本期直接用 foliate `search.js`（能力更强：全量列出 + 分词），Tk 版保留 `epubdoc.py` 不动。**「统一索引」不是跨端互通的必要条件**，之前把两者混在一起是本报告早期版本的推理错误，此处更正。

**理由三：Tk 版不迁移的代价可接受，迁移的代价不可接受。**
- 不迁移的代价：跨端书签不互通。但**互通可以在读取侧解决**（见下），无需改写存量数据。
- 迁移的代价：要给 Tk 版实现 CFI 生成器 —— 但 Tk 版没有 foliate，CFI 的定义（EPUB CFI 规范）需要按 EPUB 结构 + spine 顺序 + 元素路径重新实现一套，这是**为一个正在被 foliate 取代的渲染引擎逆向实现标准**，投入产出比极差。

**具体的互通方案（新增 1 个后端方法 + 1 个前端兜底）**：

1. **新增 `@method("locator.resolve")`**（`kb_core.py`）：入参 `{key, locator}`，返回 `{ok, kind, cfi?, href?, chapter?, snippet?, percent?}`。
   - 传入 CFI → 直接回显 `{kind: "cfi", cfi}`；
   - 传入 `kb:` 串 → 走**已在 `kb_core.py:227 m_progress_resolve` 里写好的**解析逻辑（`Chapter.parse_locator` → 找章节 → 取 block 文本 → 截 24 字 snippet），返回 `{kind: "kb", href, chapter, snippet, percent}`。
   - **关键复用点**：`m_progress_resolve` 已经完整实现了 `kb:` → `{href, chapter, snippet}` 的转换，`locator.resolve` 只需在其上补一层 CFI 透传，**代码量极小**。
2. **Tauri 前端新增 `useLocator.ts`**：统一封装「拿一个 locator 跳到某处」的逻辑，供搜索命中（F-01）、书签跳转（F-02/F-07）、笔记跳转（F-02）复用：
   - locator 是 CFI → `view.goTo(cfi)`；
   - locator 是 `kb:` → 先 `api.locatorResolve(key, loc)` 拿 `{href, snippet}` → `view.goTo(href)` → `rangeFromSnippet(doc, snippet)` 反查 Range → `view.getCFI(index, range)` → `view.goTo(cfi)`；片段找不到时降级 `view.goToFraction(percent)`。
   - **这段降级逻辑 `useReaderRuntime.ts:137-188` 的进度迁移已经写过一遍**（`api.resolve` → `rangeFromSnippet` → `getCFI` → 失败降级 `goToFraction`），**把它从 `useReaderRuntime` 抽成独立 hook 即可，不是新写**。
3. **Tk 版侧只需一处小改**：`reader.py:1060 _goto_bookmark` 遇到 CFI 时，用 `bookmark["excerpt"]`（Tk 写入时已存了 60 字摘录，见 `reader.py:1021`）在自己的 blocks 里反查段落 → 定位到该段 → 近似跳转。**这是「降级」而非「迁移」**：Tk 仍写 `kb:` 串，只是能读懂 CFI 书签。

**这样做的净结果**：
- 新写的书签/笔记**在两端都能跳**（Tk 写 `kb:` → Tauri 读时降级解析；Tauri 写 CFI → Tk 读时用 excerpt 反查）；
- 存量数据**零迁移**（不批量改写 `progress.json`）；**但读取侧要引入降级路径**——降级逻辑本身有失效可能，故 P0-f 的验收里含「现有 CFI 书签跳转行为 100% 不变」与「7 条 `kb:` 存量均能恢复」两条回归；
- 两端各自保留与自身渲染引擎匹配的最优定位方式；
- **代价**：跨端跳转的精度是「章节级 + 片段级近似」而非「字符级精确」。这是可接受的——excerpt 60 字在同章内唯一性极高，误定位概率极低。

**明确不做**：把 `kb:` 串在 Tauri 版实现出来（无意义，foliate 不认）、把 CFI 在 Tk 版实现出来（逆向实现标准，投入产出比极差）、做一次存量书签/笔记的批量格式转换（存量小、风险大、收益低于读取侧降级）。

#### UI

- 新建 `app/src/pages/reader/SearchPanel.tsx`；`Reader.tsx` 的 `marks-tabs`（现在是「书签/笔记」两个 tab）扩成三段式：「书签 / 笔记 / 搜索」，搜索框支持回车与按钮触发、上/下条命中循环、结果项显示 `章节名 · 前后 50 字上下文`。
- 输入去抖 250ms，并用递增 `seq` 丢弃过期响应（legacy `web/app.js:2688` 的 `RD.searchSeq` 同一手法）。

#### 搜索语义与定位层（索引实现各写各的，定位串体系见决策点 D1）

**搜索语义：以 foliate `search.js` 为准，Tk 版不追求逐项对齐**

- Tauri 版用 foliate 的 `search.js`：**全量列出**（同一段内多次出现全部 yield）、`Intl.Segmenter` 分词（中文按 word 粒度）、可配 `matchCase` / `matchDiacritics` / `matchWholeWords`（`search.js:111 searchMatcher` 的 opts）。
- Tk 版用 `epubdoc.py:430`：**每段只报首次命中**、纯子串匹配、无分词。
- **两端不必强行对齐到同一套语义**：foliate 的分词与全量列出是**能力增强**（比 Tk 强，不是错），验收标准按 foliate 的更强语义写；Tk 版本期不动（`reader.py:1083 _goto_hit()` 一行不用改）。
- **若将来做方案 B（后端索引）**，那才是「统一索引语义」的时机——届时 `booksearch.py` 的 2-gram + 多词交集 + 容量闸门应当成为 Tk 与 Tauri 共用的唯一实现。**但这属于批次 3 的可选项，不是 P0 的前提。**

**定位层分两套（见决策点 D1）**

- Tauri 版：命中 → `view.goTo(cfi)`（`view.search` 直接产出 CFI，**无需二次反查**）；命中自带描边高亮（foliate 的 `SEARCH_PREFIX` 标注机制）。
- Tk 版：命中 → 已经是 `hit["chapter"]` + `hit["para"]`（`epubdoc.py:445-447` 直接给了），跳转逻辑 `reader.py:1083 _goto_hit()` **一行不用改**。

#### 验收标准（可测）

1. 在 **800 页 PDF 转出的 EPUB** 中搜索「春江」：**局部搜索（当前节）≤ 100ms 出结果**；**全书搜索 ≤ 3s 出首批结果**（不等扫完），每条命中带**章节名**与**前后 50 字上下文**（`excerpt.pre/post`，由 foliate 直接提供）。
2. 点击任一命中：**300ms 内**跳到目标段落，命中词在视口内可见且被描边高亮，**不是**只跳到章首。
3. 中文 2 字词（「春江」）能命中；英文大小写不敏感（搜 `SHAME` 命中 `shame`）。
4. **直读 MOBI（`.mobi`/`.azw3`/`.prc`）能搜索**——这是方案 A 相对后端索引方案的核心优势，**必须能出结果并精确跳转**，不给「不支持」就完事。
   **边界**：**CBZ 漫画不在此列**——`comic-book.js:48` 的 sections 无 `createDocument`，`view.js:520` 直接跳过，**漫画书本就无文本可搜**；验收时若输入 `.cbz` 应给出明确提示（「漫画书没有可搜索的文字」）而非静默无结果。
5. 0 命中时显示「没有找到」，不报错、不残留上一次结果。
6. 连续快速输入「春」「春江」两次，**只有最后一次请求生效**，面板中不出现被废弃的中间结果；新查询会**取消**上一次未完成的搜索（不残留旧进度条）。
7. **全书搜索期间 UI 不冻结**：搜索进行中能正常翻页、滚动、改字号；进度条可见；点「取消」能立即停止。
8. **命中数上限生效**：构造一个含 >500 处命中的书，搜索结果显示「已显示前 500 处」并停止继续扫描，不把内存撑爆。
9. **同段多次出现全部列出** —— **Tk 版为每段首个命中（`epubdoc.py:439` 的 `low.find(q)` 只取首次出现）、Tauri 版为全量命中并按词分词（foliate `search.js` 全量 yield + `Intl.Segmenter`）**。**这是按 foliate 更强语义对齐，非与 Tk 对齐；两端语义差异属能力差异，不计为缺陷。** 验收时**不得**要求「同段只报一条」——那是 Tk 版的既有行为，不是目标（见风险登记）。
10. **降级行为正确**：打开搜索框默认只搜当前节（界面标注「当前节」）；点「搜索全书」才触发全书扫描。
11. **正文宽度恒定**：搜索面板展开、输入、结果逐条刷新过程中，**正文区宽度不变**（用 `ResizeObserver` 或直接量 `.reader-host` 的 `clientWidth` 验证），不触发 `renderer.render()` 重排；翻页位置不跳动。
12. **两档结果都能用**：档 1（局部）结果项点击能滚动定位到命中处；档 2（全书）结果项点击能 `goTo(cfi)` 精确跳转；**档 1 的结果项不显示空章节名**（当前节场景下章节标签应显示当前章节名或标注「当前节」）。

> **注**：跨端互通的验收（书签双向可跳、进度不互相清零）属 **P0-f**，已列在 §4 的 P0-f 章节，**不在 F-01 的交付范围内** —— F-01 用 foliate `view.search()` 直接产出 CFI，不经过任何 `kb:` 转换路径，与 P0-f 技术上完全解耦（见 §7 D1）。**P0-f 未完成不影响 F-01 验收通过。**

#### 风险与边界

- **`view.search()` 每节都要 `createDocument()`**（`view.js:521`），大书会消耗时间与内存。**但节间是 `await` 的，UI 不会被冻结**——这是方案 A 相对后端方案的核心优势。真实耗时需实测校准（800 节的书预计数秒）。
- **`view.search()` 是 foliate 的公开 API 但非稳定契约**：升级 foliate-js 时优先回归这条。
- **`search.js` 的匹配依赖 `Intl.Segmenter`**（`search.js:52`）：现代 Chromium/WebView2 有；缺 `Intl.Segmenter` 时自动降级为 `simpleSearch`（`search.js:105`），仍是纯子串匹配，可用。
- **搜索结果与 F-02 的持久高亮是两套东西**：搜索命中用 foliate 的 `SEARCH_PREFIX` 临时标注（`view.clearSearch()` 可清），F-02 的用户高亮存在 `annotations.json`。**两者叠加时以用户高亮为准**，UI 上不要混淆。
- **不做**：搜索命中的持久化（那是 F-02）；不做正则/通配符语法（KOReader 有，但我们没必要）；**本期不做方案 B 的后端索引接线**（见批次 3 可选项）。
- **Tk 版搜索不动**：Tk 的每段一命中、无分词是既有行为，**不在本期改进范围**。若将来做方案 B，再一并统一。


### F-02 视觉高亮体系【P0 / 5–8 人日】

#### 现状问题（具体到文件/函数）

- `app/src/pages/reader/useMarks.ts:64-97 addNote()`：只取 `doc.getSelection().toString()` 存进 `annotations.json`（`text` + `cfi` + `chapter`），**正文里不留任何视觉痕迹**。用户划完词、翻过页，标记就消失了。
- `app/src/pages/reader/useMarks.ts:115-122 jumpTo()`：跳转只 `view.goTo(cfi)`，**不会把选区重新渲染出来**——即使存了 CFI，跳回去也看不到标在哪。
- 后端 `kindle/reader.py:720 add_annot()` 的数据结构固定为 `{id, text, cfi, note, chapter, at}`，没有颜色/样式字段；`id` 由 `sha1(key|cfi|text)` 生成，改样式不影响 id（好事）。
- foliate 侧能力齐备但没接：`view.js:355 addAnnotation(annotation)` 会发 `draw-annotation` 事件并让调用方决定怎么画；`overlayer.js` 提供 `highlight / underline / squiggly / strikethrough / outline` 五种静态绘制函数，且都接受 `color`；`overlayer.js:72 redraw()` 支持重排后重绘。
- 对照组：Tk 版同样只有纯文本标注（`desktop/ui/pages/reader.py:989 annotate_selection`），所以这一项**两边都要做**——但 Tk 版可用 tk.Text 的 tag 机制，成本远低于 Tauri 版（foliate 的 overlay 体系）。

#### 实现方案

**数据模型（后端）**
- `kindle/reader.py`：
  - `add_annot()` 扩展可选参数 `color: str = ""`、`style: str = "highlight"`，写入 item；`id` 计算逻辑**保持不变**，保证旧标注不受影响。
  - 新增 `update_annot_style(annot_id, color, style)`：只改样式不改 id。
  - 旧记录（无 `color`/`style` 字段）读取时按默认值兜底：`color=""` → 用主题默认黄，`style="highlight"`。**不迁移、不重写历史文件**。
- `kb_core.py` 新增 `@method("annotation.style")`（参数 `key`、`id`、`color`、`style`）。
- `app/src/lib/core.ts` 新增 `setAnnotationStyle(key, id, color, style)`；`app/src-tauri/src/lib.rs` METHODS 加 `("annotation.style", 20)`。

**渲染层（前端，新建 `app/src/pages/reader/useHighlights.ts`）**
- 打开书时 `api.annotations(key)` 拉全量 → 按 `cfi` 解析出 section index → 对每条 `view.addAnnotation({ value: cfi })`；同时 `view.addEventListener("draw-annotation", ...)` 里用 `Overlayer[style](rects, { color })` 按记录样式绘制。
- **跨页连续性**：同一 section 内跨 paginator 分页，选区 Range 仍在同一个 doc 里，`Overlayer` 用 `getClientRects()` 会自然产出多个矩形 → 跨页高亮**自动连续**，不需要额外处理。这是选 foliate overlay 而非 DOM `<mark>` 的关键收益。
- **跨节选区**：浏览器选区不跨 iframe，DOM 里取不到跨节 Range → 本期**明确不支持跨节划词**（Tk 版同样不支持），不假装支持。
- **重放时机**：`useReaderViewport.ts:22 scheduleRender()` 在 resize / fullscreenchange / 切书后触发重排，iframe 重建会让 overlay 丢失 → 必须在 `scheduleRender` 之后调用 `highlights.replay()`。**只重放当前节 + 相邻节**（懒加载），避免大书 500 条标注一次性重放卡住主线程。
- 划词时乐观更新：先 `view.addAnnotation` 画出高亮，再异步落库；落库失败则回滚（`overlayer.remove`）并提示。

**样式与色板**
- `readerPrefs.ts` 新增 `highlightStyle`（5 选 1）+ `highlightColor`（6 色：黄/绿/蓝/粉/橙/紫），持久化到同一个 `kb-reader-prefs` localStorage key；`ReaderSettings.tsx` 增加一个「划词样式」区。
- 色板必须与夜间主题都可辨识（见验收 4）。

**交互**
- 新建浮动工具条（也顺带解决 F-06 的一半）：划词后选区附近弹出「查词 / 高亮 / 朗读 / 复制」四个动作。位置计算用 `range.getBoundingClientRect()`，跟随选区、贴边翻转。

#### 验收标准（可测）

1. 选中正文一段文字 → **正文立即出现背景色高亮**（不点任何按钮）；刷新应用、重开该书，高亮仍在（证明已落库 + 重放成功）。
2. 跨页划词（从一页拖到下一页）→ **两页都能看到高亮**，且是一个连续标注（列表里只出现一条，不是两条）。
3. 切换 6 种颜色 / 5 种样式后，新划的高亮使用新样式；旧高亮**不被批量改色**（除非用户显式选中改）。
4. **对比度分两个判据，别混成一条**：
   - **正文可读性（硬门槛 ≥ 3:1）**：正文文字压在高亮块上还读不读得清 —— 这是「能不能读」的下限。
   - **高亮可辨识度（参考值 ≥ 1.5）**：高亮块本身与背景分不分得开 —— 半透明填充天然达不到 3:1（实测 1.70~3.04），这是填充样式的固有特性，不是缺陷。
   - **合成模型**：半透明色块压在文字**之上**，实际看到的是 `mix(色块, 文字, α)` vs `mix(色块, 底色, α)` —— 只拿「文字色 vs 色块色」比是错的。实测数据（WCAG，浏览器里读真实 computed 样式算出来的）：
     - 夜间主题（底 `#151821` / 文字 `#d6d9e0`，dark 档＝亮色调 + opacity 0.46）：正文 vs 高亮 **3.56 ~ 3.93** ✅；高亮 vs 底 **2.37 ~ 3.20**。
     - 浅色主题（底 `#fbfaf7` / 文字 `#1f2430`，light 档＝深色调 + opacity 0.42）：正文 vs 高亮 **5.28 ~ 5.43** ✅；高亮 vs 底 **1.79 ~ 2.10**。
     - 四套浅色主题（paper/sepia/green/gray）× 6 色取最差：α=0.42 时文字可读 ≥3.72、色块可辨 ≥1.70；深底 α=0.46 时文字可读 ≥3.56、色块可辨 ≥2.37。
   - **为什么两底色用不同色档**：亮色档（`#fde047` 等）半透明压在纸白上，可辨识度只有 **1.11** —— 「看得清字、看不见高亮」；反过来深色调压在夜间底上会糊成一片。所以**浅底用深色调（light 档）、深底用亮色调（dark 档）**，靠底色亮度（`relLuminance` 阈值 0.5）自动切换，custom 主题自选深色底也能选对档。
   - 另 4 种线条样式（underline / squiggly / strikethrough / outline）不透明、画在文字上下不遮挡，判据是「线 vs 底 ≥ 3:1」，不受上述 α 限制。
5. 改动字号（触发重排）→ 高亮不丢失、不错位、不重复叠加。
6. 划词后点「高亮」，`annotations.json` 中该条含 `color` / `style` 字段；旧版本产生的标注文件（无这些字段）加载后按默认样式渲染，不报错。
7. 删除某条高亮 → 列表消失 **且** 正文高亮同步消失。

#### 风险与边界

- **foliate 的 `addAnnotation` 依赖 CFI 能被 `resolveNavigation` 解析**；损坏 EPUB / 重排后的失效 CFI 会抛错 → 必须 try/catch 单条跳过并标记「失效」，不能整批失败。
- **overlay 生命周期是本项最大风险**：iframe 重建 → overlay 全丢 → 必须有可靠的重放钩子（`relocate` + `scheduleRender` 之后）。建议在实现时先写一个「重放 100 条标注耗时 < 200ms」的压测用例。
- **⚠️ 改字号不会触发 overlay 重绘（已实测确认）**：`renderer.render()`（resize/全屏）→ paginator `#expand()` → `overlayer.redraw()` ✅；但 `renderer.setStyles()`（**改字号/行高/字体走这条**）调的是 section 内部的 `view.expand()`，**不是 paginator 那个带 `redraw()` 的 `#expand()`** → **完全不碰 overlay** → 高亮与文字错位。**必须自己触发重放**（`useReaderPrefs` 在 `setStyles` 之后回调 `useHighlights` 重放当前节，且要防抖 —— 拖字号滑块会连续触发）。
- **⚠️ `draw-annotation` 事件绑定有「view 未就绪」的坑**：view 在**书加载完成后**才被赋值（`useReaderRuntime.ts:97` 的 `viewRef.current = el`），而 effect 在首次渲染时就跑。若写成 `const view = viewRef.current; if (!view) return;` → **监听永远绑不上** → `draw-annotation` 收不到 → **高亮一条都画不出来**（且 `addAnnotation` 调用成功、无任何报错，极难定位）。正确做法：用 state 记录 view 元素 + 轮询等它就绪后触发 effect 重跑。
- **⚠️ overlay 的 SVG 在宿主页的 shadow DOM 里，不在 section 的 iframe 里**：不透明度走 CSS 变量 `--overlayer-highlight-opacity`，变量必须写在**宿主页 `document.documentElement`** 上才能沿「宿主页 → shadow root → overlay SVG」继承下去。写在 iframe 的 `doc.documentElement` 上实测无效（overlay 的 computed opacity 仍是 foliate 默认的 `.3`）。切主题时还要**主动重设变量并重放当前节**——变量只在画新标注时写入，不重放就会沿用旧主题的 α。**验证脚本必须直接读 overlay `<g>` 的 computed opacity**，读 iframe 上的变量值只能证明「我们写了」，证明不了「overlay 用上了」——变量没生效时算出来的对比度全是假的。
- **`add_annot` 的返回值应是「事实」而非「意图」**：同 id 已存在时不写入，但**必须返回文件里实际那条**（否则前端会把「已有黄色高亮」当成「新建的默认色条目」而显示错色）。
- **⚠️ 落库存的是色板 id（`"yellow"`），不是十六进制**：如果 `resolveHighlightColor` 只按 hex 查色板，`"yellow"` 会**原样丢给 Overlayer** → 被当成 CSS 关键字色（纯黄 `#ffff00`），与精心挑的柔和色完全不同，**夜间主题完全没生效**。必须**按 id 优先查、再兼容 hex**。
- **⚠️ F-04 朗读跟随的「临时高亮」通道（F-02 收尾时已落地，F-04 直接复用）**：`useHighlights.ts` 导出 `drawTransient(cfi, style, color)` / `clearTransient()`，画的是**当前句**——随朗读进度变化、不属于任何用户标注、**不落库**。断言组【8】覆盖「同段用户黄高亮 + 临时蓝高亮共存、清临时不误删用户高亮、不落库、同 cfi 重画不叠加」。
  - **实现契约：绝不能走 `view.addAnnotation()` 画临时高亮**。foliate `view.js:376` 在 emit `draw-annotation` 前先 `overlayer.remove(value)`，而 `value`(=cfi) 同时是 overlay 的 key 与用户高亮的裸 cfi key —— 同一段画临时会**先把用户的黄高亮擦掉**，按 cfi 清临时也会连用户的一起删。正确做法：`view.resolveNavigation(cfi)` 解析 → 在已渲染 section 上直接 `overlayer.add/remove`，key 用独立前缀 `kb-transient:`（与用户裸 cfi、foliate 的 `foliate-search:` 都区分开），绘制器仍复用 `DRAWERS`、颜色仍走调色板/主题。
  - **两条已知限制（F-04 需遵守）**：① 临时高亮**不随字号重排自动重放**——create-overlay/换节后旧临时图元留在旧 overlay，clear 时找不到即跳过；F-04 朗读推进时按句重新 `drawTransient` 即可覆盖，但如果做「暂停时保持当前句高亮」且期间用户改字号，需要 F-04 自己处理。② 点临时高亮区会命中带前缀的 key，`show-annotation` 弹不出标注详情（朗读跟随场景无碍）。
  - **不要为了 F-04 去改 `highlight()` 的落库语义** —— 那是用户标注的路径。
- **划词去重的状态不能比高亮活得更久**：用「上次划的是不是同一个 cfi」去重，会导致「划 → 删 → 再划同一段」被静默拦掉（用户看到划了没反应）。判据应是「当前是否真的已有这条高亮」。
- **非 EPUB 定位精度（已实测，勿按旧注释降级）**：MOBI/FB2 的 section 没有 `.cfi`，foliate 走 fake 路径（`view.js:419` `CFI.fake.fromIndex` → `:423-431` `fake.toIndex` + `CFI.toRange`）。**实测（真实 Edge，`_test/f02/probe-nonepub.mjs`）合规 CFI 稳定返回数字 index 与段内字符级 anchor**（MOBI "MOBI"、FB2 "FB2 " 的 `anchor(doc).toString()` 与选区逐字一致），`addAnnotation` 画得出图元、重放成功、`broken` 不误标。**不是「只到 section 级近似」，也不是「解析失败返回 null」**。复跑：`python _test/f02/gen_nonepub_fixtures.py && node _test/f02/probe-nonepub.mjs`。两点注意：① `CFI.toRange(doc, cfiString)` 传字符串会抛 `setStart: parameter 1 is not of type 'Node'` —— fallback 传的是解析后的对象（`view.js:429`），别改成字符串。② fake CFI 只有 index 没有 id 断言，书重排导致节数变化时会返回数字 index 但 `#getOverlayer(index)` 找不到已渲染节 → **静默丢高亮**（不崩，但不画）——这是「静默丢失」，不是解析失败。
  - **只有 CBZ 无法精确到段落**：`comic-book.js:6-8` 每页做成纯 `<img>`，DOM 零文本节点 → 浏览器无从划词 → `captureSelection` 因 `sel.toString().trim()===''` 提前返回，不高亮也不报错（探针已验证）。要支持扫描/漫画划词必须上 OCR 文字层，属架构外工作。
- **不承诺跨节划词**：DOM 选区天然不跨 iframe，跨节高亮需要引入 EPUB 侧的跨文档选区模型，超出本期。明确写进负向清单。
- **不做高亮写回原文件**（PDF/EPUB 内嵌标注）：KOReader 有，我们不做——回写会破坏用户原书，且需要处理格式写回，收益不匹配成本。
- **Tk 版同步**：Tk 用 `tk.Text` 的 `tag_config` 画高亮，实现成本约 1 人日。**但按决策点 D1，Tk 版不实现 CFI**——Tk 的高亮定位继续用 `kb:` 串（`epubdoc.py:159 locator()`，它本就是 Tk 分页器内部状态的直接映射，零成本）。因此 **Tk 版的高亮与 Tauri 版的高亮天然无法逐字对齐**（Tauri 的 CFI 精确到字符，Tk 的 `kb:` 精确到段落 + 字符偏移，但 `para` 索引在两边的语义不一致）。**建议明确接受这个差异**：Tk 版只做「按章节 + 段落文本高亮」的近似实现，UI 上标注为「近似定位」，不追求与 Tauri 版像素一致。**不要为了对齐而给 Tk 版加 CFI 转换**——见 D1 的否决理由。

---

### F-03 自产标注导出【P0 / 3–4 人日】

> **✅ 已完成（2026-12-14）**。提交链：`9e858de`（四层链路 + 前后文）→ `a9e9631`（防假绿）
> → `a529802`（Tk 侧入口 + 文案）→ `e33a220`（修 mock 吞字段）。验收：`_test/f03-verify.py` 18 项全绿，
> 已注册进回归「自产标注导出」项。
>
> **落地形态**：四层打通 `exporter.py`（3 纯函数 + `build_export` 追加 3 分支）→ `services.py`
> （`export_local_annotations` + `export_data` 分流）→ `kb_core.py`（`@method("export.annotations")`，
> base64）→ `core.ts`（`exportAnnotations` 走 `coreCall` / `saveTextFile` 走 **`rustCall`**）→
> `lib.rs`（`save_text_file` 保存对话框 + METHODS 白名单）。**Tk 侧导出页也加了「我的标注」三项**，
> 与设备标注明确分组区分。
>
> **给后续开发的三个坑**：
> 1. **`coreCall` 只走 sidecar 方法表**，Tauri command 必须用 `core.ts:66` 的 `rustCall`
>    （`invoke(cmd, args)`）。用错会白找半天。
> 2. **mock 少复制一个字段，功能就永远测不出值**。本项的 `pre`/`post` 曾在真实浏览器里
>    全是空串——根因是 harness 的 `annotation.add` mock 漏了这两个字段（产品代码是对的）。
>    **端到端链路必须真跑浏览器**，Python 侧直接调 `add_annot` 会绕过前端取值逻辑。
> 3. **测前后文要用长本**（`hl-long.epub` 有 852 字段落）；`hl-book.epub` 段落多只有 9~14 字，
>    划 6 字只剩 3 字上下文，测不出东西。短段落应断言「降级为空串而非 undefined」。
>
> **已知限制**：① 书被移走时 `resolve_path` 返回 None → 书名降级为 key 字符串、作者「未知作者」；
> ② 前后文取自**选区所在文本节点**，段落短时为空；跨节点选区走 `commonAncestorContainer` 兜底；
> ③ Tauri 版**没有**设备标注导出功能（只有 Tk 侧导出页有），UI 文案已明确指向 Tk 版。
>
> **⚠️ 唯一需真机人工验证的一项**：Tauri 的**保存对话框**是原生交互，无法自动化 ——
> 需人工点一次「导出我的标注 → 选路径 → 确认」，确认文件真的落在所选路径、中文路径不乱码、
> 取消时不写文件。其余全部已有自动化断言覆盖（`_test/f03-verify.py` 18 项 + `_test/f02-verify.mjs`
> 【9】【9b】【9c】共 20 项前后文端到端断言）。

#### 现状问题（具体到文件/函数）

- `kindle/exporter.py:173 build_export(kind, groups, words, device)` 的入参 `groups` 来自 `desktop/services.py:105` `clip_mod.parse_clippings(device.clippings)`——**全部是 Kindle 设备上的 clippings**。用户在 Tauri 阅读器里自己划的词，存在 `bookshelf/annotations.json`（`kindle/reader.py:711 load_annots()`），**没有任何一条路径能把它们导出**。
- `app/src/lib/core.ts:96 api.highlights()` 调的 `kb_core.py:364 m_highlights()` 同样只返回设备 clippings。Tauri 侧「标注」页（`app/src/pages/Panels.tsx` 的 Notes）展示的是设备数据，不是自产数据。
- 落盘通道缺失：Tk 版 `desktop/services.py:604 export_data()` 返回 `(name, bytes, mime)`，由 Tk 界面写文件；Tauri 侧 Rust 只注册了 `tauri_plugin_dialog` 的**打开**对话框（`lib.rs:236 pick_files`），**没有保存对话框**，也没有写文件的 command。

#### 实现方案

1. `kindle/exporter.py` 新增三个纯函数（与现有 `highlights_markdown` 同风格）：
   - `local_annotations_md(groups) -> str`（单文件，非 dict[str,str] —— 2026-12-14 勘误：
     落盘通道 `(name, bytes, mime)` 天然单文件，多文件 zip 风格不适用于「导出我的标注」）
   - `local_annotations_csv(groups) -> str`（UTF-8 BOM，Excel 直接打开不乱码）
   - `local_annotations_json(groups) -> str`
   内容字段：书名 / 作者 / 章节 / 原文 / 前后文 / 颜色 / 样式 / 标注时间。
   三函数共用同一个时间格式化 helper（`at` 是 unix 秒 → 本地时区 ISO8601），保证三格式内容自洽。
   **前后文（2026-12-14 定案：做实，不降级）**：`annotations.json` 原本只有 `text`+`cfi`，
   但 `useHighlights.ts::captureSelection` 划词时 `range` 就在手上，取
   `range.startContainer.textContent` 的前后各 30 字零成本。落库时扩 `pre`/`post` 两字段
   （`add_annot` 加参，id 计算不变），导出时输出。历史记录无此字段 → 降级空串。
   代价是 F-02 的四层传参链路要同步扩（前端 `highlight()` → `api.addAnnotation` →
   `m_annotation_add` → `add_annot`），须重跑 F-02 的 127 条断言确认无回归。
2. `desktop/services.py` 新增 `def export_local_annotations(fmt: str) -> tuple[str, bytes, str]`：从 `reader_mod.load_annots()` 读取，按书分组，书名从 `reader_mod.meta(path)` 取。
3. `kb_core.py` 新增 `@method("export.annotations")`，参数 `format`（`md|csv|json`），返回 `{"ok": True, "filename": ..., "content_b64": ..., "mime": ...}`（base64，因为协议行是 JSON）。
4. `app/src-tauri/src/lib.rs` 新增 Tauri command `save_text_file(name: String, content_b64: String) -> Result<String, String>`：弹**保存**对话框 → 用户确认后写盘 → 返回最终路径。**不新增 npm 依赖**（`@tauri-apps/plugin-dialog` 未在 `package.json` 里；走 Rust 侧已有的 `tauri_plugin_dialog` 即可，见 `lib.rs:283` 已注册插件）。
5. `app/src/lib/core.ts` 新增 `exportAnnotations(format)`；`app/src/pages/Tools.tsx` 的 Export 面板增加一个「导出我的标注」分组，与现有「导出 Kindle 标注」并列但**命名上明确区分**（避免用户以为导出的是设备数据）。
6. `app/src-tauri/src/lib.rs` METHODS 加 `("export.annotations", 60)`。

#### 验收标准（可测）

> 2026-12-14 勘误：本段原先误贴成 P0-f「跨形态定位串互通」的验收标准（方向 1/方向 2/
> 书签回落），与导出无关。以下替换为 F-03 本体的验收标准。P0-f 的标准见其独立章节。

1. **三种格式都能导出且内容自洽**：同一批自产标注分别导出 md / csv / json，三条记录数
   一致、原文一致、书名作者章节齐全；`export.annotations` 返回的 `content_b64` 解码后
   与纯函数输出逐字节相等（防止协议层截断或二次编码）。
2. **CSV 中文不乱码**：csv 导出必须为 UTF-8 BOM 头（`\xef\xbb\xbf`），Excel 双击直接
   打开中文正常；md/json 为 UTF-8 无 BOM。断言解码后的前缀字节。
3. **字段完整且旧记录降级**：导出覆盖书名 / 作者 / 章节 / 原文 / 前后文 / 颜色 / 样式 /
   标注时间；旧标注无 `color`/`style` 时降级为 `highlight` + 空色，不抛 KeyError，CSV
   落 `highlight` / 空字符串（与 `annots_of()` 的归一化口径一致）。
4. **只导自产、不混设备数据**：导出源严格是 `annotations.json`（Tauri 阅读器划的词），
   **不得**混入 `parse_clippings` 的设备 clippings；断言交付样本里两种数据并存时导出
   只含自产那批（命名上也要能和「导出 Kindle 标注」区分）。
5. **落盘通道闭环**：Tauri 侧 `save_text_file` 弹保存对话框、用户确认后写到所选路径，
   返回最终绝对路径；空标注时给出明确提示而非导出空文件。Rust 侧保存对话框复用已注册
   的 `tauri_plugin_dialog`（`lib.rs:284`），**不新增 npm 依赖**。
6. **两端一致**：Tk 版 `export_data("local-annotations-*")` 与 Tauri 版
   `export.annotations` 走同一套 `exporter.py` 纯函数，同批标注导出内容逐字节相等
   （Tk 侧落盘沿用既有 `(name, bytes, mime)` 通道，无需保存对话框）。
7. **不引入新失败**：现有设备标注导出（highlights-*）、生词导出（vocab-*）、书籍导出
   （export.books）行为与字节内容**完全不变**（回归逐字节比对改前改后样本）。
8. **体积与边界**：base64 使协议体积翻倍，超过 5MB 时分片返回或改为先落临时文件再由
   Rust 搬运（二选一，实现时定案并写进代码注释）；空书籍列表返回明确 `ok=False` 与
   中文错误文案，不返回空文件名。

#### 风险与边界

- 旧标注无 `color`/`style` → 导出时空值降级为 `highlight` + 空色，CSV 落 `highlight` / 空字符串，不报 KeyError。
- base64 使协议体积翻倍（大书几千条标注约几百 KB）→ JSON Lines 协议可承受。**2026-12-14 定案：不做分片、不临时文件中转**，`export.annotations` 在 >5MB 时返回中文错误「标注过多，请分书导出」，让用户分批处理（最小改动，符合验收 8）。
- Rust 侧 `base64` crate：`Cargo.lock` 已锁定 `base64 0.21.7`（传递依赖，本地 cargo 缓存也有），`Cargo.toml` 显式加 `base64 = "0.21"` 即可零联网构建。**禁用 0.22/0.23**（会触发 lock 更新需要联网，本机代理 SSL 拦截）。
- **验收 7 的基线陷阱**：`make_zip()` 用 `zipfile.writestr()` 写当前时间戳 → zip 容器 sha256 每次都不同，不能逐字节比；`_now()` 也会把当前时间写进正文，所以**静态哈希文件同样不可复现**（2026-12-14 实测：一次性写死的基线 JSON 里 8 项有 5 项不可复现）。
  **正确口径**：用**动态基线** —— 测试里从 git 实时加载改动前的 `exporter.py`（固定 ref `a7409e1`）、把两边的 `_now` 都 patch 成同一固定串，zip 比内部条目内容字节、非 zip 比整段 bytes。
  ⚠️ **基线 ref 取不到时必须 skip，不许回退到 HEAD** —— HEAD 是改后的代码，回退过去会让「既有导出不变」这条验收**永远绿**，变成假绿守卫（比没测试更危险）。`_test/f03-verify.py` 已按此实现。
- 不做：导出为 EPUB 内嵌标注、导出为 Kindle clippings 格式（那是设备侧的事，混在一起会让用户困惑）。**导出为 Markdown/CSV/JSON 三种即可**。

---

### F-04 阅读器内朗读【P0 / 5–7 人日】

#### 现状问题（具体到文件/函数）

- Tauri 版的朗读**只对粘贴的文本生效**：`app/src/pages/Tools.tsx:438 api.ttsSynth(body, backendVoice)`，输入框在「工具」页，跟阅读器正文完全脱节。
- Tk 版有现成实现可对照：`desktop/ui/pages/reader.py:1005 speak_page()`（整页朗读）与 `:997 speak_selection()`（选区朗读），走 `svc.tts_synth`（sidecar `tts.synth`）。
- sidecar 已具备：`kb_core.py` 有 `tts.voices` / `tts.synth` 两个方法；`kindle/tts.py:284 synth()` 返回 `{bytes, sr, duration, chunks, voice, model, ...}`，**并且已经记录了每个句子的起止秒数**（`kindle/tts.py:347` 的 `segments` 列表）——跟随高亮所需的时间轴数据是现成的。
- foliate 侧另有 `tts.js`（`TTS` 类，`view.js:569 initTTS()`），但其输出是 SSML 字符串，需自行与浏览器 `SpeechSynthesisUtterance` 对接，**兼容性风险高于收益**；本期以 sidecar 合成 + `segments` 时间轴为主，foliate `tts.js` 只作为「按页切块」的参考实现。

#### 实现方案

> **⚠️ 硬前置：sidecar 线程池必须先做，否则本项无法交付。**
> `kb_core.py:896` 是 `for line in sys.stdin:` 的**单线程 JSON Lines 循环，无线程池**（已核实无 `threading`/`concurrent` 导入）。Coqui 合成单段是**秒级到数十秒**的长耗时操作，若在主循环里同步执行：
> - **整个 sidecar 僵住**——不只是朗读没反应，是**所有** `@method`（书架、进度、查词、导出…）全部无响应；
> - 前端 `coreCall` 全部等到超时（`tts.synth` 白名单给的是 240s），用户看到的是「整个软件卡了」；
> - **stdout 协议行会与主循环的响应交错**（`kb_core.py:888 _respond` 直接写 stdout），多线程下需加锁，否则 JSON Lines 协议被写坏、sidecar 解析崩溃。
>
> **因此：F-04 的第一件事是给 sidecar 引入 `concurrent.futures.ThreadPoolExecutor` + stdout 写锁**，这是批次 2 的硬前置，不能漏。线程池同时是方案 B（后端搜索索引）的必要条件，但**F-01 走 foliate 前端方案不依赖它**——这是 F-01 与 F-04 的关键差异。
> 附带的第三个用途：`deliver.smtp` / `export.books` 等长耗时方法（白名单给 120–240s）同样受益。

**主通道（sidecar 合成 + 跟随高亮）**
1. `kindle/tts.py`：`synth()` 已返回 `segments`（逐句起止秒数）；新增 `def synth_long(text, voice) -> dict`，在 **sidecar 线程池**里按段落（而非整页）分批合成，每批产出 `{wav_path, segments}`。**不能让前端一次请求整本书**——Coqui 单次合成 800 页会超时且内存爆。
2. `kb_core.py` 新增 `@method("tts.speak")`，参数 `{text, voice, start_para}`，返回 `{ok, url, duration, segments:[{text, start, end}]}`。合成产生的 WAV 落到 sidecar 可服务的本地目录（现有机制已在用：`http://tts.localhost/{name}`，见 `Tools.tsx:516`）。
3. `app/src/lib/core.ts` 新增 `speak(text, voice)`；Rust METHODS 加 `("tts.speak", 120)`。
4. 前端新建 `app/src/pages/reader/useSpeak.ts`：
   - 用 `<audio>` 播放 sidecar 返回的 WAV，`timeupdate` 事件比对 `segments` 找出当前句 → **复用 F-02 的高亮渲染层**画「朗读中」高亮（样式与用户高亮区分，用不同色/带脉冲边框）。
   - 段落边界：当前段播完 → 自动请求下一段 → 无限续读，直到用户停止或到书末。
   - 预取：当前段播放时后台合成下一段（**合成在 sidecar 线程池，播放在前端 audio 元素，两条线不互相阻塞**）。
5. UI：Reader 工具栏加「▶ 朗读 / ⏹ 停止」；侧栏显示朗读状态条（当前句、进度、已读段落数）。

**降级链**
- Coqui TTS 是**可选依赖**（`requirements-tts.txt`，需要 Python 3.9–3.11 + torch，多数机器未装）→ 未安装时用浏览器内置 `window.speechSynthesis` 逐句朗读（WebView2/Chromium 内置，Windows 自带中文语音）。降级后**没有逐句时间轴**，改用「每句开始时高亮 + 估算时长」近似跟随（可用 `speechSynthesis` 的 `onboundary` 事件，Chromium 支持）。
- 两条通道都要有明确的「未安装本地语音引擎，可使用系统语音（音质较弱）」提示，不能静默降级。

#### 验收标准（可测）

1. 点「朗读」后 **1s 内**开始发声，**当前朗读句在正文中有可见高亮**。
2. 高亮随朗读推进，句末自动跳到下一句；连续朗读 **≥ 20 句**无高亮丢失或错位。
3. 点「停止」→ 音频**立即停止**，高亮清除，状态回到「已停止」（不残留最后一句高亮）。
4. 自动续读跨页/跨节：读到本章末尾自动接下一章，**不需要手动再点**。
5. 未安装 Coqui 的机器：给出明确提示并以系统语音继续朗读（能出声、高亮仍跟随）。
6. 朗读过程中做别的操作（翻页、改字号、查词）**不崩溃、不卡死**；改字号后高亮不残留错位。

#### 风险与边界

- **Coqui 首次使用要下载 50–120MB 模型**，UI 必须明示进度与体积，否则用户以为卡死。
- **合成是重活**：必须在 sidecar 线程池；`tts.synth` 现有超时是 240s，足够单段但不足以整本。
- **`segments` 时间轴只覆盖 Coqui 通道**；系统语音通道用 `onboundary` 近似，两条通道的高亮精度不同，属已知差异。
- **不承诺逐词（word-level）朗读高亮**：`tts.js` 支持 `granularity='word'`，但依赖 SSML + 系统语音的 `onboundary` 支持度，跨平台不稳定 → 本期只做逐句。
- **不做**：朗读时自动滚动跟随 + 自动翻页的强制同步（用户手动翻页会打断跟随，改为跟随高亮不强制滚动）。

---

### P0-f 跨形态定位串互通缺口【P0 / 1–1.5 人日】

> **团长决策（2026-12-01）**：本项为 P0。**严重性判据不是「是否像阅读器」，而是「是否静默损坏用户数据」** —— 本项含三条失效，其中一条是**静默**的（进度静默归零），是三种失败里唯一会摧毁信任的一种。
> **本项是 D1 决策的落地验收项，不是该决策的错**：不推翻「Tauri = CFI 主体系 / Tk = `kb:` 遗留 / 不迁移 / 不统一体系」，而是**双向兜底 + 双向提示**。**本项完成即 D1 决策的闭环条件达成 —— 之后 Tauri 写入的 CFI 数据对 Tk 用户可见且可用。**
> **编号对应**（与 `docs/READER-BENCHMARK.md` 交叉引用时用）：**本项在两份文档中编号统一为 `P0-f`**（P0，1–1.5 人日，批次 1b）。唯一差异是**收敛治理项**：本报告的 **F-21 收敛治理（P1，批次 3）** 对应该报告的 **F-22**。

#### 现状问题（已逐条核实源码，含两条此前的错误表述已修正）

**已核实的混存证据**：`bookshelf/progress.json` 实际 **20 条记录混存两套体系** —— **13 条 `epubcfi(...)`（Tauri 写的 CFI）+ 7 条 `kb:OEBPS/chapXXXX.xhtml:0:0`（Tk 写的 `kb:` 串）**。同一份文件，两套串并存。**这不是「可能混存」，是已混存** —— 既存事实，不是推演出来的风险。

两端共享同一份数据（`kindle/reader.py:42-45` 四个 JSON 路径无端区分前缀），但写入的定位串不同 → **三条失效**：

| # | 方向 | 失效表现 | 源码路径 |
|---|------|---------|---------|
| **1** | **Tauri 写的 CFI 进度 → Tk 打开** | **静默归零**（最隐蔽的一条）：`reader.py:535` `found = doc.locate(loc)` 返 None → `reader.py:539` `self.chapter, self.para = 0, 0`，**不弹任何提示**。用户读完 30% 关掉，下次在 Tk 打开，书回到开头 —— 他不会认为这是「功能没做」，会认为**我们的软件丢了他的数据** | `epubdoc.py:409 locate()` → `Chapter.parse_locator()` 只认 `kb:` 正则（`epubdoc.py:164`），遇 CFI 返 None |
| **2** | **Tauri 写的 CFI 书签/笔记 → Tk 点** | **报错**「这个书签的定位已失效」（`reader.py:1063`）。**显式报错、不丢数据**，用户知道出问题了 → 定级「中低」 | `reader.py:1060-1063 _goto_bookmark` → `doc.locate(cfi)` 返 None |
| **3** | **Tk 写的 `kb:` 书签/笔记 → Tauri 点** | **点不动且无兜底**（静默）：`useMarks.ts:115 jumpTo` 只调 `view.goTo(cfi)`，不识别 `kb:` 串 → foliate `view.js:433 resolveNavigation` 抛错 → `useMarks.ts:119` 仅 `console.warn`。**注意只缺书签/笔记这一路**——Tk 写的 `kb:` 进度在 Tauri 侧**已有兜底**（`useReaderRuntime.ts:133-160` 的 `isModernCfi` → `api.resolve` 精确片段 → 失败降级百分比，已在生产跑） | `useMarks.ts:115-122` |
| **4** | **Tk 对 **TXT 书**也写 `kb:` 串 → Tauri 侧**根本无法解析** | **2026-12-14 实测新发现（规格原漏）**：Tk 版对 TXT 书写的 `kb:OEBPS/chap0001.xhtml:0:0`，其 href 语义是 EPUB 的 XHTML 路径，**对 TXT 毫无意义** → Tauri 侧 `kb_core.py:185 _doc_for` 对非 EPUB 直接抛「旧进度迁移暂只支持 EPUB」→ `m_progress_resolve` 返回 `unsupported`。**这是「两端格式支持集不对称」导致的第三类失效**，与 CFI/`kb:` 的格式无关 | `kb_core.py:184-186` |

> **⚠️ 2026-12-14 实测：`kb:` 存量 7 条实际只有 2 条可恢复**（逐条跑 `m_progress_resolve`）：
> ✅ 可恢复 2 条（论语、红楼梦，snippet 有效）；❌ `unsupported` 3 条（**TXT 书**）；
> ❌ `href-not-found` 2 条（杜甫诗集、唐诗三百首 —— 书已移动/重排）。
> **故验收第 4 条不能写成「7 条均能恢复到正确章节」**，应改为「**不静默失败**」：
> 能恢复的恢复到正确章节，不可恢复的**按原因区分提示**（格式不支持 / 书籍已重排 —— 用户能采取的行动不同）。

**范围：仅 EPUB。** Tk 的 doc 是 `desktop/epubdoc.py` 的 `EpubDocument`，只解析 EPUB（`desktop/services.py:233 book_document()` → `ensure_readable()`）；**Tauri 直读 MOBI 的书在 Tk 版连书都打不开**，不构成「书签失效」场景。

**不丢数据**：书签失效是显式报错，进度失效是静默归零。**「静默丢进度伤信任」是本项提为 P0 的唯一理由**。

#### 修复方案：CFI → spine 映射为主路径，percent 回落为兜底

> **⚠️ 2026-12-14 团长实测勘误**：本节原方案是「文本载荷反查（excerpt/text）」，**实测不成立**，
> 已改为「CFI → spine 映射」。原方案的错误与证据见下方勘误框，**不要按原方案实现**。

**原方案的错误（实测证据，团长 2026-12-14 复核）**：

1. **`excerpt` 与书签位置无关**。`app/src/pages/reader/useMarks.ts:57-60` 的取法是
   `(doc.body.textContent).replace(/\s+/g," ").trim().slice(0,60)` —— `body.textContent` 是
   **整本书的正文**，slice(0,60) 取的是**全书开头 60 字**。真实数据印证（`bookshelf/bookmarks.json`）：
   `cfi=epubcfi(/6/2!/4,/2,/6/1:12)`（第 1 节第 12 字符）配的 excerpt 是「唐诗三百首 · 五言绝句 ·
   行宫 寥落古行宫…」（**全书开头**）；另一条书签的 excerpt 更是**空串**。
2. **反查实测两个场景都失败**（样本 `_test/f02/fixtures/hl-book.epub`，Tk 侧解析正常：3 章 / 每章 10 blocks）：
   场景 A（假设 excerpt = 当前位置正文「色标 MARK3。」）→ 命中 Tk **章 0**，而目标在**章 1**（落错章）；
   场景 B（真实 excerpt = 全书前 60 字）→ **命中 None**（整串找不到）。
3. **进度方向根本没有文本载荷**。`bookshelf/progress.json` 全部 20 条记录的字段集合 =
   `['at','cfi','chapter','percent']` —— **无正文文本**。而失效 1（静默归零）恰恰是**进度**方向，
   「反查」这条路在它上面**物理上不可能**。

**结论**：若按原方案实现，会得到「看起来修了、实际仍跳错地方」的功能 —— **比不修更糟**
（用户以为定位准了）。

**修正后的方案：CFI 的 `/6/N` 就是 spine 索引（1-based）**。

- `desktop/epubdoc.py:231-257` **已经在解析 spine**（`spine.append(el.attrib.get("idref",""))`），
  且 `_by_href` 保存了 href → 章节索引映射；
- 于是 **CFI → spine 索引 → href → `chapter_index(href)` → Tk 章节** 是一条**精确**的链。

**实测验证**（`唐诗三百首`，spine=3 / Tk 章节=2）：
```
epubcfi(/6/2!) → spine[1]='OEBPS/…-0-0.txt.xhtml' → Tk 章 0 '第 1 章'  ✓
epubcfi(/6/3!) → spine[2]='OEBPS/…-0-1.txt.xhtml' → Tk 章 1 '第 2 章'  ✓
```

| 对比 | percent 回落 | **CFI → spine 映射（采纳）** |
|------|-------------|---------------------|
| 精度 | `epubdoc.py:422 doc.progress()` **按块数线性折算**，与 foliate 的 CFI 位置不同源，**可能偏几章** | **精确到章** —— spine 顺序是 EPUB 的规范顺序，两端同源 |
| 成本 | 零额外开发 | `epubdoc` 暴露 spine 顺序 + 一个 CFI→spine 索引的正则解析 |
| 依赖文本口径 | 不依赖 | 不依赖（**这是关键** —— foliate 的渲染 DOM 与 Tk 的 HTMLParser 切块口径不同，反查必然踩坑） |
| 受章节合并影响 | 不受 | 不受（用 `_by_href` 查章节索引，而非把 spine 序号当章节号 —— `epubdoc.py:365 _merge_tiny_chapters()` 会让两者错位） |

**⚠️ 精度上限（必须如实告知用户）**：CFI 的**字符偏移**（如 `/4/2[pg-header]/1:12`）**无法**映射到
Tk 的 blocks（blocks 只有 `{kind, text}`，**无偏移信息**）→ **只能定位到「章」，段落只能给 0**。
提示文案应写「已定位到第 N 章」而非「已精确恢复位置」。

**明确不做的两个方案（理由写实）**：

- **选项 2：CFI → (chapter, para) 精确换算** —— ❌ **不做**。foliate 的 CFI 指向**渲染后 DOM 的节点路径 + 字符偏移**（`view.js:418 getCFI` → `CFI.fromRange`），而 Tk 的 `epubdoc` 是**自研 HTMLParser 抽取器**（`_TextExtractor` 按 `_BLOCK_TAGS` 白名单切块）——**两者的段落切分口径根本不同**，一一映射要长期维护脆弱的对齐表；再叠加 `epubdoc.py:365 _merge_tiny_chapters()` 把多个 XHTML 合成一章，段落索引再错一层。
- **选项 3：记录里并存两套定位串** —— ❌ **不做**。对直读 MOBI 无意义（Tk 打不开，`kb:` 等价值不存在），且把换算塞进**写入路径**会让高频的建书签操作变慢。

#### 实现方案（两级回落 + 双向提示）

**Tk 侧（`desktop/epubdoc.py` + `desktop/ui/pages/reader.py`）**
1. **`epubdoc` 暴露 spine 顺序 + CFI→章节映射**：
   - 把 `__init__` 里的 spine 解析**拆成两个列表**：`spine_all`（**完整** spine，含 `linear="no"` → 供 CFI 索引用）与 `spine_linear`（排除 linear=no → 供**章节构建**用，避免词典/索引页变成用户可见章节）。
   - 新增实例属性 `self._spine_hrefs`（按 spine 顺序的规范化 href，**长度恒等于 `len(spine_all)`**）；**被跳过的项（manifest 缺 / href 不在 zip / 非 HTML / 无正文封面）必须占位**，否则后面索引整体错位。
   - 新增 `locate_by_cfi(cfi) -> tuple[int, int, int] | None`：
     - 正则 `^epubcfi\(/6/(\d+)` 取 `N`；
     - **spine 索引 = `N//2 - 1`**（见下方勘误）；
     - → `self._spine_hrefs[索引]` → `chapter_index(href)` → 返回 `(章索引, 0, 0)`。
   - **⚠️ spine 索引可能越界或指向无正文的页（如封面）→ 返回 None 走兜底，不抛错。**

   > **⚠️ 2026-12-14 团长勘误：spine 索引是 `N//2 - 1`，不是 `N - 1`。**
   > EPUB CFI 规范：**spine 的每个 `<itemref>` 贡献 2 个 CFI 位置**（偶数 = itemref 本身，奇数 = 其子元素）
   > → 第 k 个 itemref 的 CFI 位置是 `/6/(2k)` → **索引 = `N//2 - 1`**。
   > 三条独立证据：① 真实 `progress.json` 里所有 CFI 的 `/6/N` = **[2,4,6,10,12,14,54] —— 全为偶数**；
   > ② 真实书签反查 `/6/2` → 「学而篇」（论语第 1 篇 ✓，`N-1` 会给「为政篇」✗）；
   > ③《紅樓夢》`/6/4` → `N//2-1` 得「第 1 章」，`N-1` 得「第 3 章」。
   > **教训：用自己构造的 CFI 验证「解析公式」是危险的** —— `/6/3`（奇数）根本不是 foliate 会生成的合法 CFI，
   > 用它验证会「自洽但全错」。**验证解析公式必须用真实产生的 CFI。**
2. **`epubdoc.py:409 locate()` 增加 CFI 容错** —— 解析不出时两级回落：
   - **一级（精确到章）**：用 `locate_by_cfi()` 把 CFI 映射到 Tk 章节；
   - **二级（兜底）**：一级失败再退回 percent 折算（`epubdoc.py:422 progress()` 的反向计算）。
   需把 `percent` 传入 `locate()`（当前签名 `locate(loc)` 只吃串）。
3. **`reader.py:_opened()` 检测到「`loc` 是 CFI 且发生了回落」时给一次 toast**（如「此书的进度由 Tauri 版记录，已定位到第 N 章」），避免用户以为进度凭空丢失。改动点 `reader.py:534-540`。**同一本书不反复弹**（用一次性标记）。
4. **`reader.py:1063` 的文案改为指明来源**：「此书签由 Tauri 版创建，请在 Tauri 版打开」（而不是含糊的「定位已失效」）。

**Tauri 侧（`app/src/pages/reader/useMarks.ts`）**
5. **`useMarks.ts:131 jumpTo` 复用已跑通的迁移逻辑**：locator 以 `kb:` 开头 → 走 `api.resolve(key, locator)` 拿 `{href, snippet}` → **`view.goTo(sectionIndex)` 先把该 section 渲染出来** → 取 `view.renderer.getContents()[0].doc` → 用 `app/src/lib/cfi.ts:54 rangeFromSnippet(doc, snippet)` 反查 Range → `view.getCFI(index, range)` → `view.goTo(cfi)`；片段找不到则降级 `view.goToFraction(percent)`。
   **关键省工点**：`useReaderRuntime.ts:141-163` **已经实现了完整的 `kb:` → CFI 迁移**（`api.resolve` → `resolveHref` → `rangeFromSnippet` → `getCFI`），只是 `useMarks.jumpTo` 没调用它 —— **把它抽成公共函数给 `jumpTo` 复用即可，不必新写。**
   **⚠️ 顺序不能反**：foliate 的正确用法是「先 `goTo(section index)` 渲染出来，再在该 doc 里找 range」—— `useReaderRuntime.ts:145` 的生产代码就是这么做的。**不能试图在未渲染的 section 里找 range。**
   **⚠️ 抽公共函数时 `api.saveProgress` 必须可选且默认关** —— `useReaderRuntime.ts:154` 那次回写是「打开书时的迁移」行为，**书签跳转 ≠ 阅读进度**，带进 `jumpTo` 会把用户的浏览位置改成书签位置。
6. 兜底仍失败时**提示明确来源**：「此书签由 Tk 版创建，可能因书籍重排失效」。
   **⚠️ 精度上限（如实告知）**：`snippet` 是**段落内 24 字窗口**（`kb_core.py:258`），`rangeFromSnippet` 归一化后 `indexOf` 命中**第一处** → 书里有重复段落时（古籍/诗集常见）可能跳到同文的第一处。**文案不能说「精确恢复」**。
   **⚠️ TXT 书 + `kb:` 进度**：Tk 对 TXT 也写 `kb:` 串，但 href 是 EPUB 语义 → `api.resolve` 返回 `unsupported`。此时**应提示「此进度由桌面版记录，但该书是纯文本，无法按位置恢复」**，**不要调 `goToFraction`**（TXT 的百分比定位与 EPUB 不是一回事，盲跳体验很差）。

**后端零改动**：不需要新增 `@method`。`kb_core.py:227 m_progress_resolve` 已能解析 `kb:` 串 → 返回 `{href, chapter, snippet}`。

**工作量依据**：Tauri 侧几乎不计成本（复用已跑通的迁移逻辑，抽公共函数即可）；Tk 侧是「`epubdoc` 暴露 spine 顺序 + 一个 `locate_by_cfi()` + `locate()` 两级回落 + 一个 toast + 一句文案」四处小改，**合计 1–1.5 人日**。**拿 1–1.5 人日换掉「静默丢进度」，这个交易没有任何理由不做**——这是本项提为 P0 的成本依据，也是它不必单独占一个批次、可并入批次 1b 的原因。

#### 与 D1 决策的关系（不矛盾）

**决策本身保持不变**：Tauri = CFI 唯一主体系 / Tk = `kb:` 遗留 / 本期不做存量迁移、不做索引实现统一（见 §7 D1）。

**P0-f 是 D1 决策的落地验收项，不是该决策的错**：
- **不推翻的理由**：推翻 = 重写 Tk 定位层（`epubdoc` 是纯标准库自研渲染，无 CFI 概念），成本不抵收益；
- **正确解法方向**：**Tk 侧加兼容读取 + 双向提示**，而不是统一体系；
- **明确排除**：① 不把 Tk 版迁到 CFI；② 不做 CFI → `(chapter, para)` 精确换算（见上）；③ 不在记录里并存两套定位串。

#### 验收标准（可测）

1. **方向 1（静默归零，最高优先级）**：Tauri 版读完一本书（产生 CFI 进度）→ Tk 版打开同一本书 → **恢复到正确的章节**（按 CFI 的 spine 索引精确映射到 Tk 章节；映射失败才按百分比兜底），且**弹出一次明确 toast**（不是静默跳到第 0 章）。
   > 2026-12-14 勘误：原表述「优先按 `excerpt`/文本反查命中段落」的前提不成立（见「修复方案」节的实测证据）——`excerpt` 是全书开头 60 字、与书签位置无关，且进度记录根本没有文本载荷。**断言口径改为「定位到的 Tk 章节索引 == 该 CFI 的 spine 索引对应章节」**，精度上限是章（段落为 0），文案写「已定位到第 N 章」。
2. **方向 2**：Tauri 版加书签 → Tk 版点击 → 提示**指明来源**（「此书签由 Tauri 版创建，请在 Tauri 版打开」），而不是含糊的「定位已失效」。
3. **方向 3**：Tk 版加 3 个书签 → Tauri 版打开 → **3 个全部出现在列表且点击能跳到正确的章**（走 `api.resolve` 降级链路），失败时提示「此书签由 Tk 版创建，可能因书籍重排失效」而非静默无反应。
4. **回归**：现有 CFI 书签在 Tauri 侧的跳转行为**不得有任何变化**（回归测试逐条比对改前改后结果）；现有 `kb:` 存量记录（实测 7 条）在 Tauri 版打开时**均能恢复到正确章节**；Tk 版打开 EPUB 的常规路径（`kb:` 进度）行为完全不变。
5. **不引入新失败 / 不产生噪音**：Tk 版打开 EPUB 不出现额外 toast 噪音（**只有 CFI 回落时才提示一次**，同一本书重复打开不反复弹）。
6. **范围正确**：Tk 侧改动只作用于 `epubdoc`（仅 EPUB 路径）；MOBI/PDF/TXT 在 Tk 版走不到这条路径，**不产生副作用**。
7. **映射越界与异常输入**：CFI 的 spine 索引越界 / 指向无正文的页（如封面页）/ 格式非法（如 `epubcfi(/6/abc!)`）时，`locate_by_cfi()` 返回 None → 走 percent 兜底，**不抛异常、不静默归零**。
   > 2026-12-14 勘误：原表述基于「反查命中同文第一处」——该场景在 spine 映射方案下不存在（映射是精确的），改为覆盖映射失败的各类输入。
8. **lansync 不破坏**：在两端各写一次进度后触发一次局域网同步，**两端各自的定位串都不被对方覆盖**（收到非本端格式的串时保留原值）。

#### 风险与边界

- **⚠️ 2026-12-14 勘误**：原风险条目基于「反查依赖 excerpt/text 唯一性」——**该前提已随方案更正而失效**（excerpt 是全书开头 60 字，与位置无关）。改用 spine 映射后，**不再有「命中同文第一处」的精度问题**。
- **精度上限：只能定位到「章」**：CFI 的字符偏移无法映射到 Tk 的 blocks（无偏移信息）→ 段落只能给 0。文案与提示必须写「已定位到第 N 章」，**不能宣称「精确恢复位置」**。
- **spine 映射的前提**：两端必须对同一本书用**同一份 EPUB 的 spine 顺序**。若 Tauri 侧读的是重排后的 MOBI/FB2（非 EPUB），Tk 侧根本打不开该书，不构成场景（见「范围：仅 EPUB」）。但 **Tauri 侧若对 EPUB 做过重排再写 CFI**，spine 索引会与原书错位 —— 此路径目前不存在（Tauri 的 EPUB 直读不改 spine），但**未来若引入重排必须重新评估本项**。
- **percent 兜底可能偏几章**：`epubdoc.py:422 progress()` 按块数线性折算，与 foliate 的 CFI 位置不同源。**仅在反查失败时使用**，且 Tk 版有 `reader.py:897 _scrub_chapter` 的章节滑杆可二次定位。
- **只覆盖 EPUB**：Tk 侧改动都作用于 `epubdoc`，MOBI/PDF/TXT 在 Tk 版走不到这条路径。
- **不丢数据**：书签失效是显式报错，进度失效是静默归零——**本项消除的是「静默」这一类**，不改变「Tk 版无法解析 foliate CFI」这个客观限制。
- **lansync 的 LWW 合并层必须一并容忍两套串**：`desktop/lansync.py:71 merge_progress` 整条记录（含 `cfi`）按 `at` 时间戳取新，**两套串在同一本书上会互相覆盖**——否则 P0-f 修好了，局域网同步仍会持续破坏另一端的串。**修复要求：收到非本端格式的串时保留原值不覆盖。**
- **不做**：CFI ↔ `kb:` 的双向精确换算；存量数据迁移；记录里并存两套串。
- **⚠️ `linear="no"` 的 spine 口径（2026-12-14 实测，最易复发的坑）**：foliate **保留** `linear="no"` 的项（`epub.js:650` 不过滤、`epub.js:702` 自己解析 CFI 用的就是这个 spine）→ **CFI 的 `/6/N` 是「含 linear=no 的完整 spine」下标**；而 `epubdoc.py:249` 历史上**排除**了它 → 有此类项的书**整体偏章**。**`_spine_hrefs` 必须按 foliate 口径构建，且被跳过的项（manifest 缺 / 不在 zip / 非 HTML / 无正文封面）必须占位**，否则索引整体错位。⚠️ **本机书库全部 linear=no 为 0 → 本机测不出来，必须合成样本测**。
- **⚠️ snippet 可能短到 3 字**：段落本身很短时（如章节名「微子篇」），`kb_core.py:258` 的 snippet 只有 3 字，而 `rangeFromSnippet` 只要求 ≥2 字 → 在书里**极易重复命中**。这属于方向 3 的已知精度上限，文案不得称「精确恢复」。
- **⚠️ 真实书库会变**：`inbox/` 与 `bookshelf/` 是用户实时数据，会被回归脚本等操作改动 → **测试一律用合成样本或临时目录副本**，不得依赖某本特定书在架。
- **⚠️ 现有 bug（2026-12-14 实测，P0-f 顺带修）**：`_merge_tiny_chapters` 合并后 `self.chapters` 变短，但 `_by_href` 里**残留合并前的旧下标** → `chapter_index()` 返回越界索引 → `epubdoc.py:419` 的 `self.chapters[ci]` **抛 IndexError**。实测《杜甫诗集》有 **2256 条**越界条目、《唐诗三百首》**614 条**。**用户可感知路径**：Tk 版打开被合并过的书（诗词/经文类）→ 点指向旧章节的书签 → **直接崩溃**。P0-f 要改 `locate()` 的调用路径（进度恢复 + 书签点击），不修就等于把已确认的崩溃留在本轮路径上。修法：`locate()` 加 `ci >= len(self.chapters)` 上界检查 → 返回 None 而非抛异常。

---


## 5. P1 简述

**F-05 沉浸/专注模式 + 迷你进度条**（1–2 人日）
做什么：隐藏右侧面板与工具栏、只留正文；底部一条迷你进度条显示全书位置，点击可跳转。Tk 版已有 `viewmix.py:23 toggle_immersive`（Esc 退出）与 `reader.py:309 mini_map`（`viewmix.py:105 _draw_mini_map` 画章节占比条）。为什么这个优先级：**成本最低、感知最强**，是 Tk→Tauri 补齐里性价比第一项，且顺手把 `useReaderViewport` 的全屏逻辑统一（现在全屏按钮在底栏 pager 上，位置别扭）。验收：按 `F11` 或点按钮进入专注模式后右侧面板消失、底部出现进度条、Esc 退出且恢复原状；进度条位置与实际页码误差 ≤1%。

> **✅ 验收已完成（2026-12-16）**：Tk 侧功能本身已完整（F11/Esc 快捷键 `reader.py:991-997`、按钮 `reader.py:478`、隐藏页头/工具栏/两侧栏/顶栏 `viewmix.py:28-59`、mini_map 在 center 内沉浸态仍可见）。本轮补齐验收覆盖：`test-reader-v3.py` 新增「沉浸态底部进度条仍可见」「Esc 退出沉浸」「F11 进入沉浸」三条断言（87/0 通过）；并修复同 mixin 的 `logs` 漏 import（`_flush_reading_stats` 异常路径原会 NameError）。
> **精度口径说明**：验收「误差 ≤1%」对应的是 `reader.py:841 progress_label` 的全书百分比（按块数线性折算，精度 0.1%）；`mini_map` 是**章级密度条**（当前章整段高亮、无逐页指针），二者职责不同，不可把章级密度条误读成逐页进度指针。
> **未改动 Tauri 全屏按钮位置**：Tauri 的 `useReaderViewport` 是**系统级 fullscreen**（整应用铺满视口，顶栏/侧栏按设计保留，`pages.css:184`），与 Tk 的应用内专注模式语义不同；路线图对 Tauri 仅有软性「顺手统一按钮位置」、无硬验收，强改会引入跨端语义回归，故本项不动 Tauri。

**F-06 划词浮动工具条**（2–3 人日）
做什么：划词后在选区附近弹出「查词 / 高亮 / 朗读 / 复制」。Tk 版靠工具栏按钮，选词后要移开鼠标才能操作。为什么这个优先级：F-02 的划词入口必须做，F-06 是同一套「选区状态机」的复用，边际成本低。验收：划词后 100ms 内出现工具条；点击「查词」打开查词卡片并带上选中词；点击空白处工具条消失；工具条不超出窗口边界（贴边时翻转）。
>
> **已落地（2026-12-23）**：`useSelectionToolbar.ts` + `SelectionToolbar.tsx`，60ms 弹出；坐标换算走 `foliate-view.renderer.getContents()`（closed shadowRoot 拿不到 iframe），x 钳制 + y 上下翻转保证不越界；查词复用 `useDict`、朗读复用 `tts.synth` + `http://tts.localhost`、复制带 `execCommand` 兜底；「高亮」按钮与划词即显色状态同步（已高亮则显示「取消高亮」）。`useHighlights.highlight()` 补同 CFI 幂等保护，防工具条与 120ms 防抖的划词即显色重复落库。浏览器实测 `_test/f06-verify.mjs` 15/0 通过。

**F-07 高亮/笔记/书签统一列表 + 全文检索**（2–3 人日）
做什么：把现在分散在 `Reader.tsx`（书签/笔记两 tab）与 `Panels.tsx` Notes 页（设备 clippings）的三份数据合成一个可搜索列表。为什么这个优先级：F-02/F-03 落地后用户标注量上升，「找不到自己的标注」会立刻变成新痛点；Tk 版 `desktop/ui/pages/notes.py` 可作视图参考。验收：列表同时显示书签/笔记/高亮三类，各带类型标签；输入关键词 200ms 内过滤命中；点击任一条跳转并高亮定位。
>
> **已落地（2026-12-23）**：`Reader.tsx` 侧栏的书签/笔记两 tab 合并为「标注」单一 tab，新增 `UnifiedMarks.tsx` 把书签、高亮、笔记三类合并按时间倒序展示，各带类型标签，关键词过滤走 `useMemo` 同步计算（书签摘录 + 高亮正文 + 笔记正文 + 章节均参与），点击任一条复用 `marks.jumpTo()` 跳转。浏览器实测 `_test/f07-verify.mjs` 10/0 通过。
> **边界说明**：`Panels.tsx` Notes 页的设备 clippings 来自 Kindle 设备、没有 CFI 定位串，无法「点击跳转并高亮定位」，故保留独立展示；本项合流的是可跳转的书内三类标注。

**F-21 跨端定位串收敛治理（技术债清理）**（2–3 人日）✅ 已落地（2026-12-28）
> **编号对应**：本项在竞品对标报告（`docs/READER-BENCHMARK.md`）中编号为 **F-22（P1，批次 3）**；该报告的 **`P0-f`（P0）** 对应本报告的 **P0-f 跨形态定位串互通缺口**（两份文档主项编号已统一为 `P0-f`）。
做什么：**P0-f（P0）已经把「兜底」做到位**（Tk 侧能读 CFI、Tauri 侧能读 `kb:`、双向提示），本项是把这些**散落在三处的降级逻辑收敛成单一入口**：抽 `useLocator.ts` 统一「拿一个 locator 跳到某处」，后端把 `kb_core.py:227 m_progress_resolve` 的解析提成一个可复用的 `@method("locator.resolve")`。为什么这个优先级：属于技术债清理，**不影响任何用户可感知的功能**（P0-f 兜底已生效），所以排 P1 批次 3。验收：全项目只有一处 locator 解析逻辑；Tk 加的书签在 Tauri 能跳、Tauri 加的书签在 Tk 能跳、7 条 `kb:` 存量记录均能恢复章节。
>
> **落地要点 / 验收口径修正**：
> - 单一入口三件套：前端 `lib/locator.ts`（唯一格式判别 `locatorKind`，与 Python `desktop/epubdoc.py::locator_format` 对齐）+ `pages/reader/useLocator.ts`（唯一后端调用 `api.locatorResolve`、唯一 DOM 片段→CFI 编排、唯一提示映射 `noticeForLocator`）；后端 `kb_core.py::m_locator_resolve`（统一收口 `kb:` / `epubcfi(...)` / percent，`progress.resolve` 降为兼容别名）；Tk 侧进度与书签统一走 `EpubDocument.locate_with_reason` + `ReaderSection._notify_locator_issue`。`useMarks` / `useReadHistory` / `useReaderRuntime` 三处调用全部收敛，`lib/cfi.ts` 只保留纯 DOM/CFI 工具。
> - **验收口径勘误（沿用 P0-f 实测结论，不夸大）**：① 7 条 `kb:` 存量记录并非「均能恢复章节」——实测 2 条可恢复、3 条 TXT `unsupported`、2 条 `href-not-found`，F-21 的验收口径改为「**全部不静默失败**：可恢复的恢复到正确章节，不可恢复的按原因区分提示」；② Tauri 写的 CFI 书签在 Tk 侧经 spine 落到**对应章**（段级字符偏移无对应物），并提示「精确到段请在 Tauri 版打开」，仍不回写 `progress.json`、不迁移存量。
> - 静态不变量写入 `_test/test-f21-locator.py`：前端只许 1 处 `startsWith("kb:")` / 1 处 `api.locatorResolve` / 1 处 `"locator.resolve"`；Python sidecar 不得重复 CFI 正则。实测 `_test/test-f21-locator.py` 10/0 + `_test/f21-verify.mjs` 23/0（真实 Edge + CDP，三处调用收敛、CFI 直跳不触后端、失败原因分流、percent 透传）。

**F-08 历史位置回跳 + 固定页 pin**（2–3 人日）✅ 已落地（2026-12-23）
做什么：记录最近 N 个阅读位置（去重），提供「最近位置」列表；允许把当前页 pin 住固定。为什么这个优先级：进度只存「最后一次」，换设备或误关窗口就丢了上下文；后端 `progress.json` 结构可扩展，成本低。验收：连续阅读产生 ≥3 条历史；点击历史项 300ms 内跳回；pin 的页在切书后仍存在且可跳转。
>
> **落地要点**：`kindle/reader.py` 在 `progress.json` 每书记录下扩展 `history`（按 cfi 去重、时间倒序、最多 20 条）与 `pin`；`save_progress` 原本的四字段 `cur.update()` 会保留这两个新字段，Tk 侧无感兼容。Tauri 侧 `useReadHistory.ts` + `HistoryPanel.tsx` 做成侧栏折叠区块（不占 F-07 的两段 tab），进度保存后记一条历史、同 cfi 不重复写盘；点击历史项直接 `view.goTo(cfi)` 回跳。跨书 pin 跳转走 `lib/jump.ts` 的一次性内存意图 + `useReaderRuntime` 在进度恢复后消费，避免被旧进度覆盖；`kb:` 串复用 `resolveKbToCfi`。实测 `_test/f08-f12-verify.mjs` 25/0 通过（含 F-12）。

**F-09 EPUB 脚注/尾注跳转**（2–3 人日）✅ 已落地（2026-12-23）
做什么：点脚注引用跳到底部脚注区并可返回。foliate 已提供 `footnotes.js`（`FootnoteHandler`），本项目未接。为什么这个优先级：学术/引文类 EPUB 读完脚注就没法读，是真实的「读不下去」场景；成本主要是接线。验收：含脚注的 EPUB 点击 `sup` 引用跳到脚注区并高亮目标；返回按钮回到引用处；无脚注的书不受影响。

**落地要点 / 勘误**：接 `FootnoteHandler` 时有两个 foliate 内部坑，不处理会静默失效——① 它新建的临时 `foliate-view` 未插入 DOM 时分页 iframe 不加载，`load`/`render` 永不触发；必须在 `before-render` 事件里把 `detail.view` 挂到离屏但可布局的 `.footnote-render-host`（`visibility: hidden`，不能 `display: none`）。② 抽出脚注片段后**立刻** `close()` 会引发 `paginator.js` 的 ResizeObserver / iframe 卸载竞态，产生两条未捕获异常；延迟 300ms 释放即可消除。弹层关闭即回到引用处，主视图从未离开当前页，滚动位置天然不变。

**F-10 内嵌图片点击放大**（1–2 人日）✅ 已落地（2026-12-23）
做什么：点击正文插图弹出大图层，支持缩放与关闭。~~foliate 提供 `quote-image.js`~~ **规格勘误**：`quote-image.js` 实际是「生成引文分享卡片图片」（`foliate-quoteimage` 自定义元素，`getBlob({title, author, text})`），并非正文插图放大；本项改为自研 `useImageZoom.ts` + `ImageZoomOverlay.tsx`，在渲染 doc 上绑捕获阶段 click，命中 `img` 即弹原图层（foliate 把 EPUB 内图片解为 `blob:` URL，属正常）。为什么这个优先级：实现很轻，但阅读体验提升明显（插图多的书——图集/教材——受益大）。验收：点击图片弹出原图层；滚轮/按钮缩放 25%–400%；Esc 关闭后回到正文且滚动位置不变。

**验收取证**：`_test/f02/gen_f09_f10_probe.py` 生成含 `epub:type=noteref` + 内嵌 PNG 的最小 EPUB，`_test/f09-f10-verify.mjs` 在真实 Edge + CDP 下跑 24 项全过（含普通书不受影响与全程零未捕获异常）。

**F-11 Book Map / Page Browser 缩略图浏览**（5–8 人日）✅ 已落地（2026-12-24）
做什么：全书缩略图网格 + 点击跳转 + 每页停留时长可视化。为什么这个优先级：KOReader 的招牌能力，也是我们做阅读统计的数据基础（见 F-12），但需要离屏渲染 + 缓存层，大书成本高，故放 P1 后段。验收：300 页的书缩略图网格 **≤ 5s 渲染完成**；点击任一缩略图 500ms 内跳到该页；缩略图按需懒加载（滚动到才渲染），不一次性渲染全书。

> **落地要点**：没有用逐节离屏 iframe 真分页（300 页会反复 load/render，且已踩过 iframe 卸载竞态），改为 `lib/bookmap.ts` 离屏 `book.sections[i].createDocument()` 纯内存解析 + 按真实单页容量校准的逻辑分页，页首文本节点经 `view.getCFI()` 生成与 foliate 同源的 CFI，点击直接 `view.goTo(cfi)`。`lib/thumbCache.ts` 用离屏 `<canvas>` 绘制书页微缩图（真实页首文字 + 排版条纹），LRU 160 张、主题签名失效；`BookMapPanel.tsx` 用 `IntersectionObserver` 按可见区懒加载，300 页网格 DOM 初始化 <100ms、初始仅绘制 <100 张。停留时长按「翻页结算上一页」写 `reading-stats.json` 保留键 `_pages`（不污染 `stats_of` / `stats_overview`），打开书页地图后开始逐页计时，面板以热力条可视化。实测 `_test/test-bookmap.py` 4/0 + `_test/f11-verify.mjs` 17/0（300 页探针 EPUB，真实 Edge + CDP）。

**F-12 阅读统计面板**（3–4 人日）✅ 已落地（2026-12-23）
做什么：阅读时长/页数/每日趋势/本本统计。Tk 版已有采集（`viewmix.py:162 _flush_reading_stats` → `reading-stats.json`）与 `services.reading_stats(key)`，Tauri 版缺采集埋点也缺 UI。为什么这个优先级：采集埋点要先做（阅读时定时上报），有前置依赖；价值中等但 Tk 已有，做完顺带能给 F-11 提供停留时长数据。验收：连续阅读 5 分钟后统计面板时长误差 ≤1 分钟；切书时结算并写入；「有效阅读」判定与 Tk 一致（≥30s 才计一次会话）。
>
> **落地要点**：不必等 F-11 的离屏渲染缓存层，直接以 `reading-stats.json` 为单一数据源。`useReadingStats.ts` 每 30s 心跳上报增量（不重复计会话），切书/离开页面结算并带 `sessionSeconds`；`add_reading_time` 扩可选 `count_session` / `session_seconds`，**默认三参数调用与 Tk 完全同口径**（≥30s 才计一次会话），同时往保留键 `_daily` 记全局每日趋势（两端共用，Tk 侧调用也会自动积累）。`Stats.tsx` 挂 `#/stats` 导航，展示累计时长/翻页数/有效会话/活跃天数 + 近 14 天柱状趋势 + 按本统计；心跳拆段上报不会重复计会话，5 分钟累计时长误差为 0。实测 `_test/test-history-stats.py` 8/0 + `_test/f08-f12-verify.mjs` 25/0 通过。

**F-13 局域网同步 UI**（3–4 人日）
做什么：设置项里开关 + PIN，展示本机地址与配对码，对端进度合并（LWW）。后端已完备（`desktop/lansync.py` 302 行 + `services.lansync_state/start/stop/probe/sync_once/discover` 六个函数 + `/health` `/api/progress` 端点），缺的只是 kb_core 注册 + 前端 UI。为什么这个优先级：后端成本为零，前端中等；但**零云底线要求默认不监听**，必须做成显式开关 + PIN 鉴权，且要在 UI 上写清「开启后本机局域网可访问」。验收：默认状态下无监听端口（`netstat` 验证）；开启后 `http://<本机IP>:<port>/health` 返回 200；未带 PIN 的请求被拒；关闭后端口释放；两端同时改同一本书进度时按 LWW 收敛到同一值。

**F-14 插件管理 UI**（**2–3 人日**，已按扩展点收窄后重估）
做什么：展示 `bookshelf/plugins/<id>/manifest.json` 发现的插件、启用/停用、重启生效提示。为什么这个优先级：`desktop/plugins.py` 的 4 个扩展点与 Tk Guide 页的插件管理界面都已存在，Tauri 版完全没有；**这是「后端就绪只差 UI」的第二大富矿**。前提：Tauri 版必须保持「插件只声明不执行」——`plugins.py` 已经是声明式 manifest，执行的是内置能力而非插件代码，UI 只暴露开关与参数。验收：放置一个合法 manifest 的插件目录后重启，插件列表出现该插件；启用后主题类插件立即改变阅读器配色；非法 manifest（未知 kind）被拒绝并在列表中显示错误原因；插件代码永不被执行。

> **✅ 已拍板：对外可安装的扩展点收窄为「书源（booksource）+ 词典（dictionary）」两个**（团长拍板，与 `docs/READER-BENCHMARK.md` §1.4.1 一致）。判断依据：
> - **`theme`（主题）→ 暂不开放，保留协议位**：与内置 5 套预设主题 + 自定义（paper/sepia/night/green/gray/custom）重叠，第三方主题插件的增量只是「更多预设配色」，不解决我们没解决的问题；
> - **`format`（格式转换）→ 暂不开放，保留协议位**：与 MOBI/AZW/AZW3/PRC 直读、TXT/MD 转换、PDF→EPUB 转换链路、Calibre 集成重叠；格式扩展点的价值在 KOReader 那种「设备端缺格式解析器」场景成立，在我们这里价值低；
> - **`booksource`（书源）→ 保留**：公版书检索目前依赖内置源，第三方书源能直接扩大「可读书目」，是 KOReader book source 生态在桌面端的直接对应物；
> - **`dictionary`（词典）→ 保留**：已有 quickdict + CC-CEDICT 12.5 万条 + 用户自建 StarDict，但生僻字与专业词条仍有边界，第三方词库能真实提升查词能力。
>
> **三条执行约束**：① **Tauri 侧面板 UI 范围随之减半**（不用为 theme/format 做配置表单）→ **工作量从 4–6 人日降到 2–3 人日**（本表已按收窄后重估）；② **Tk 版已有的 theme 插件注册机制不要删除**——收窄的是「对外可安装的扩展点」，不是内部实现；③ **theme/format 的协议位保留**，将来要开放不必改协议。
>
> **✅ 已落地（2026-12-28）与验收勘误**：`desktop/plugins.py` 增 `PUBLIC_KINDS = ("booksource", "dictionary")`、总开关 `gate.json`（**默认关闭**，显式开启才 `bootstrap`）、`public_view()` / `public_set_enabled()`；`kb_core.py` 注册 `plugins.list` / `plugins.gateSet` / `plugins.setEnabled`，`lib.rs` 白名单同步；前端 `lib/pluginKinds.ts` 与后端 `PUBLIC_KINDS` 严格对齐，`#/plugins` 面板展示总开关、用户插件（含错误原因）、只读内置能力、网络影响面与重启提示。原验收「启用后主题类插件立即改变阅读器配色」与已拍板收窄冲突，按拍板口径改为：**启用 booksource / dictionary 后立即注入书源与词条生效**（浏览器实测经真实 `kb_core.py` 查词命中），theme/format 用户 manifest 显示「扩展点暂未对外开放（保留协议位）」并拒绝启用。Tk 侧 `discover` / `bootstrap` / `KINDS` 完全不动，内部主题注册机制保留。实测 `_test/test-f14-plugins.py` 8/0 + `_test/f14-verify.mjs` 24/0（真实 Edge + CDP，桥接真实 sidecar 与临时插件目录，含非法 manifest 错误展示、evil.py 不执行、动态发现）。

---

## 6. P2 清单

| 项 | 一句话 | 价值判断 |
|----|--------|---------|
| F-15 OPDS 书库浏览 | 让用户填一个 OPDS 服务器地址浏览并拉取书目 | 中。生态价值真实，但引入「必须有个服务器」的门槛；**建议只通过 booksource 插件扩展点由用户自备**，不做内置 |
| F-16 Wikipedia 在线查词 | 查词命中 Wikipedia 词条并展示摘要 | 中低。离线优先是本项目卖点，出网查词违背定位；可作为 dictionary 扩展点的可选实现 |
| F-17 在线翻译（Google/Bing） | 选中文本一键翻译 | 中低。与 F-16 同问题，且要处理 API 凭据；用 `dictdata.py` 已有的 StarDict 挂载点接第三方词典更干净 |
| F-18 第三方笔记同步（Joplin/Readwise/Memos） | 标注一键推送到外部笔记服务 | 中低（**从「中」下调**）。KOReader 有，但需要 OAuth + 常驻凭据 + 出网，突破零云底线；**且 KOReader 官方没有 Windows 桌面发行版（v2026.07.1 桌面包只有 Linux），它的这些同步路径在桌面场景没有官方对手**——我们用「本地导出 + 局域网同步」就能覆盖桌面用户的实际需求，**不建议为对标而引入 OAuth 出网**；真要做，只走插件扩展点 |
| F-19 断词词典（中文/英文 hyphenation） | 行尾自动断词，避免单词被切断 | 低。中文场景收益极小，英文书占比低；`readerPrefs.ts` 已有 `hyphens: auto` 但缺词典 |
| F-20 墨水屏 / 触屏手势专项优化 | 针对墨水屏去掉动画、加大点击区 | 低（**进一步下调**）。产品定位是 Windows 11 桌面应用；**KOReader 官方没有 Windows 桌面发行版**，它的墨水屏/触屏优化是为设备端设计的，对我们的目标用户**根本不成立**，照搬是浪费 |


---

## 7. 建议的执行顺序

### 【决策点 D1 · 已拍板】定位串体系归一：CFI 主 / `kb:` 遗留兼容

> **团长决策（2026-12-01），本节不再论证，直接执行。**

| 维度 | 已定结论 | 依据 |
|------|---------|------|
| Tauri 版定位串 | **CFI，唯一主体系** | `progress.json` 实测 20 条记录中 **13 条是 CFI**，已是事实主体系；foliate `search.js` 直接产出 CFI，零转换成本 |
| Tk 版定位串 | **保留 `kb:`，不迁移** | Tk 的 `epubdoc` 是纯标准库自研渲染，无 CFI 概念；强迁等于重写 Tk 定位层 |
| Tauri 新写入 | **不新增 `kb:` 串** | 会加重混存 |
| 存量数据 | **不迁移** | 读取侧单向兼容已足够 |
| `kb:` → CFI 转换 | **Tauri 单向兼容**（已生产在跑） | `useReaderRuntime.ts:137-188` 的 `isModernCfi` + `structureChanged` 判定 → `api.resolve` 精确片段匹配 → 失败降级百分比 |
| 落地形态 | **P0-f 兜底修复，P0**（批次 1b）+ F-21 收敛治理，P1（批次 3） | 与 F-01 搜索完全解耦；**P0-f 完成后 F-01 产出的 CFI 数据才能被 Tk 侧安全读到** |

**影响面（读 `bookshelf/progress.json` 的所有路径，实施时必须回归）**：

| 路径 | 涉及定位串的环节 | 需注意 |
|------|-----------------|--------|
| Tk `desktop/ui/pages/reader.py:769 current_loc()` | 写 `kb:` 串 | 保持不变 |
| Tk `reader.py:783` → `services.save_progress` | 写进度 | 保持不变 |
| Tk `reader.py:1060 _goto_bookmark` | **读**书签定位串 | 遇 CFI 需降级（excerpt 反查） |
| Tk `desktop/lansync.py` `/api/progress` | 同步进度 | **LWW 合并时两套串会互相覆盖**，需在合并层容忍（收到非本端格式的串时保留原值不覆盖） |
| Tauri `useReaderRuntime.ts:137-188` | **读**进度（已有迁移） | 回归验证 7 条 `kb:` 存量记录 |
| Tauri `useMarks.ts:115 jumpTo` | **读**书签/笔记定位串 | **当前无降级** → P0-f 要补 |
| Tauri `useReaderRuntime.ts:235` | 写 CFI 进度 | 保持不变 |
| Tauri `app/src/lib/core.ts` / Rust `lib.rs` | 传输 | 无需改动 |

**实施顺序约束**：P0-f（兜底）必须在新形态收敛之前完成 —— 若先收敛形态再修定位串会出现二次数据迁移；先修 P0-f 再收敛只迁一次。

**与 P0-f / F-21 的关系（交叉引用，不自相矛盾）**：

> **本期不统一两套体系；统一成本不抵收益，改为 Tk 侧兼容读取 + 双向提示（P0-f）。**

| | P0-f（P0，本批次做） | F-21（后续治理） |
|---|---|---|
| 做什么 | **兜底**：Tk 侧能读懂 CFI（percent 回落 + 一次 toast + 文案指明来源）、Tauri 侧能读懂 `kb:`（`api.resolve` 降级） | **收敛**：把散落的降级逻辑抽成统一的 `useLocator` + `locator.resolve` 后端方法，形成可维护的单一入口 |
| 为什么现在做 | 用户已经在跨形态使用，**静默失效比功能缺失更伤信任** | 属于技术债清理，不影响用户可感知的功能 |
| 工作量 | 1–1.5 人日 | 2–3 人日 |
| 位置 | **批次 1b** | **批次 3** |

**F-01 与两者都解耦**：F-01 用 foliate `view.search()` 直接产出 CFI，不经过任何 `kb:` 转换路径；P0-f / F-21 的延期或调整都不影响 F-01 上线。**P0-f 完成后，F-01 产出的 CFI 数据就能安全地被 Tk 侧读到** —— 这是「跨形态互通」从「数据躺在同一文件里但互相看不见」变成「真的能用」的那一步。

### 批次 1 的排期依据（**团长已拍板：选 A，F-03 留在 1b**）

批次 1 = 1a（搜索）+ 1b（高亮 + 导出 + 互通兜底 + 沉浸模式），**12–19 人日 / 4–6 周**。

**排期的判断依据是 §1 定义的闭环「读—标—找—带」四环**：

| 环 | 对应项 | 落在哪批 | 可否后移 |
|----|--------|---------|---------|
| **读**（找得到） | F-01 全文搜索 | 1a | — |
| **标**（标得下） | F-02 视觉高亮 | 1b | — |
| **找**（找得回） | P0-f 跨形态互通 | 1b | — |
| **带**（带得走） | **F-03 自产标注导出** | **1b** | **不可后移** |

**团长拍板的四条理由（非妥协，是独立判断）**：
1. **F-02 与 F-03 改的是同一个数据模型**。F-02 要给 `annotations.json` 扩字段（颜色、样式、跨页边界），F-03 导出要读的就是扩展后的结构。**分两批做，F-03 必须等 F-02 的字段定稿才能写**，硬拆开等于把 F-03 的工作量前置成半成品 —— **不是省时间，是返工**。
2. **回归窗口复用**。F-02 的 overlay 重放、跨页 range 拼接、F-03 的导出字段映射，都需要「标注 → 渲染 → 落盘 → 导出」端到端验一次。同一窗口内做回归成本是一次；拆两批是两次，**第二次还要重新造标注数据**。
3. **用户视角是闭环而非功能点**。「能标」但「带不走」在用户眼里等于半成品 —— **高亮做了却导不出去，用户会认为导出功能有 bug**。一轮交付一个完整闭环（标 → 存 → 带走），比两轮交付半截体验更符合 P0 的「用户能感知到什么」判据。
4. **12–19 人日本身不算失控**。真正要防的是「批次 1 无限膨胀」，而 F-03 只有 3–4 人日、**不引入新架构**（`kindle/exporter.py` 已有三个同风格的纯函数可仿写）。风险可控。

**对照：为什么 F-04 朗读可以后移到批次 2** —— 它**不在这个闭环内**（是「读」的增强形态而非闭环的一环），后移不影响闭环成立。**F-03 是「带」这一环本身，不能后移** —— 没有它，用户划的词仍然出不了本地文件，等于把「标注沉在 `annotations.json` 里」这个原始问题**原样推迟一批**，闭环判据落空。

---


### 批次 1a（2–3 周，约 5–8 人日）：让「找得到」成立

**范围**：F-00 底座 → **F-01 全文搜索（foliate `view.search()` + CFI）** + 三段式侧栏改造

**为什么先单独拆 1a**：**搜索是单点闭环，可独立验收**——不需要动任何持久化数据模型，改动集中在前端一个 hook + 一个面板组件 + 侧栏 tab 结构，做完就能独立验证「能搜、能跳、能高亮」。**F-02 高亮涉及 `annotations.json` 的数据模型扩展（加 color/style 字段）与 overlay 重放机制，需要独立的回归窗口**，两者混在一批会让回归范围失控。

**做完用户能感知到什么**
- 侧栏「搜索」标签页输入「春江」，**当前节毫秒级出结果**（档 1 局部搜索），点「搜索全书」则进度条推进、**UI 不冻结**。
- 每条命中带章节名与前后 50 字上下文，点一下**精确跳到那一段并高亮**（命中自带描边）。
- **MOBI 书也能搜**（foliate 原生直读，不经转换）——这是 Tk 版做不到的。

**这批的前置依赖**
1. F-00 底座四件套（kb_core `@method` → services → core.ts → Rust METHODS），`lib.rs:24` 的 METHODS 表漏加就是硬报错。
2. `Reader.tsx` 侧栏从「两个 tab」重构成「书签/笔记/搜索」三段式（**F-01 / F-02 / F-07 共同的地基，本批一次做掉**）。
3. **正文区宽度恒定**（不收窄右侧栏）——避免 `useReaderViewport` 的 `renderer.render()` 在结果刷新过程中反复重排。
4. foliate 事件生命周期：`<foliate-view>` 切书即销毁，监听必须与 `useReaderRuntime.ts:258` 的 cleanup 成对解绑。

---

### 批次 1b（3–4 周，约 9–14 人日）：让「标得下、带得走」成立

**范围**：F-02 视觉高亮体系 → F-03 自产标注导出 → **P0-f 跨形态定位串互通缺口** → F-05 沉浸模式 + 迷你进度条（顺手做，便宜）

> **⚠️ 这三项的顺序不可换**：F-02 先定稿 `annotations.json` 的字段结构（color / style / 跨页边界），**F-03 才能写导出映射**——F-03 必须读扩展后的结构，硬拆开等于把 F-03 前置成半成品。

**为什么把 P0-f 放 1b**：P0-f 改的正是 F-02 要用的定位串读取路径（`useMarks.jumpTo`），两者一起做可以共用一次回归；且 P0-f 独立可验收（三条失效都能复现），不必等 F-02 完成。**它的 1–1.5 人日不必单独占一个批次——并入 1b 即可，成本换掉「静默丢进度」没有任何理由不做。**

**为什么 F-03 也放 1b（这是本批排期的关键论证）**：本报告 §1 的闭环定义是「**读—标—找—带**」四环，F-03（自产标注导出）正是「**带**」这一环 —— **没有它，用户划的词仍然出不了本地文件，「带」环就断在这里**。若把 F-03 推到批次 2，批次 1 交付的就只是「读—标—找」三环，**闭环判据反而落空**（用户能标但带不走，等于把「沉在 annotations.json 里」这个原始问题原样推迟一批）。而且 F-03 与 F-02 共用 `annotations.json` 的数据模型变更（F-02 加 color/style 字段 → F-03 导出这些字段），同批做**只需一次回归窗口**；拆开则要回归两次。
**对照**：F-04 阅读器内朗读**不在这个闭环内**（它是「读」的增强形态，不是闭环的一环），所以它放在批次 2 不影响闭环成立——这也是为什么 F-04 可以后移而 F-03 不宜。

**做完用户能感知到什么**
- 划一段文字，正文立刻出现黄色底纹；换色板能改颜色；跨页划词两页都亮；关掉应用再打开，高亮还在。
- **在 Tk 版加的书签，用 Tauri 版打开时也能点开**（反之亦然）—— 两端不再互相拆台；Tk 版打开 Tauri 写的书也不会「进度莫名丢了」，而是明确提示「已按文本定位恢复」。
- **P0-f 完成后，Tauri 写的书签与进度第一次对 Tk 用户可见且可用**——这是「跨形态互通」从「数据躺在同一文件里但互相看不见」变成「真的能用」的那一步。
- 划的词能导出成 Markdown/CSV/JSON 三种格式，落到自己选的目录，Excel 打开中文不乱码。
- 按 `F11` 进入专注模式，右栏收起、底部出现一条全书进度条，Esc 退出。
- 一句话：**从「能查」变成「能标、能带回」，而且两个客户端不再互相拆台。**

**这批的共同前置依赖**
1. **sidecar 线程池**（F-04 的硬前置，批次 2 也要用，本批先铺好）——`kb_core.py:896` 是单线程 stdin 循环，无线程池时合成/索引会僵住整个 sidecar。**⚠️ 若 F-04 朗读提前启动，则线程池必须先行**——Coqui 合成单段是秒级到数十秒的长耗时，缺线程池会导致 sidecar 全部 `@method` 无响应、且 stdout 协议行交错打崩 sidecar 解析。
2. F-02 的高亮渲染层要抽象出「可复用的高亮 API」——F-04 的跟随朗读高亮和 F-07 的定位高亮都要用同一套 `Overlayer` 调用，不能各写一份。
3. `app/src/lib/types.ts` 补齐 `SearchHit`（foliate 格式：`{cfi, excerpt:{pre,match,post}}` + 章节 label）/ `Annotation`（含 color、style）/ `TtsSpeakResult` 三个类型，否则前端会退化成一堆 `any`。
4. **存量零迁移**（D1 决策）：不批量转换 `progress.json` 的 13 条 CFI + 7 条 `kb:`，靠读取侧兜底（P0-f）。

---


### 批次 2（3–4 周，约 8–12 人日）：让「带得走、读得出来」成立

**范围**：F-04 阅读器内朗读 → F-06 划词浮动工具条 → F-07 统一标注列表

> F-03 标注导出已前移到批次 1b（它与 F-02 高亮共用 `annotations.json` 的数据模型变更）。

**做完用户能感知到什么**
- 划的词能导出成 Markdown/CSV/JSON 三种格式，落到自己选的目录，Excel 打开中文不乱码。
- 点「朗读」，书从当前页开始念，念到哪句正文里就亮哪句；没装 Coqui 也有系统语音可用；按停止立即停。
- 划词后选区旁边直接弹出四个动作按钮（查词/高亮/朗读/复制），不用移开鼠标。
- 书签、笔记、高亮合并成一个列表，还能搜关键词。
- 一句话：**从「读完就沉在本地文件里」变成「能导出、能听、能一处看完」。**

**这批的共同前置依赖**
1. Rust 侧保存文件 command（`save_text_file` + dialog），批次 1 没做这个，导出无处落盘。
2. **sidecar 线程池（批次 1b 已铺好，本批次直接用）**：TTS 合成是重活（Coqui 单段秒级到数十秒），必须放线程池——`kb_core.py:896` 是单线程 stdin 循环，不加线程池则**合成期间整个 sidecar 僵住**（所有 @method 全无响应，且 stdout 协议行会交错导致 sidecar 解析崩溃）。**这是 F-04 的硬前置，已在批次 1b 引入，本批次不再重复。**
3. F-02 的高亮渲染层要抽象出「可复用的高亮 API」——F-04 的跟随朗读高亮和 F-07 的定位高亮都要用同一套 `Overlayer` 调用，不能各写一份。
4. `app/src/lib/types.ts` 需要补齐 `SearchHit`（foliate 格式：`{cfi, excerpt:{pre,match,post}}` + 章节 label）/ `Annotation`（含 color、style）/ `TtsSpeakResult` 三个类型，否则前端会退化成一堆 `any`。

---

### 批次 3（5–7 周，约 15–22 人日）：纵深与生态

**范围**：3A 阅读纵深（F-09 脚注 → F-10 图片放大 → F-08 历史回跳 → F-12 阅读统计 → F-11 Book Map/Page Browser → **F-21 跨端定位串收敛治理**）→ 3B 生态（F-14 插件 UI → F-13 局域网同步 UI）→ **3C 可选：方案 B 后端搜索索引接线**（仅当实测 foliate 全书搜索在典型大书上超过可接受阈值时才启动）

> 3A 是线性增强链，脚注/图片放大是低成本快赢，Book Map 因为要做离屏渲染缓存层必须放在 3A 最后（它同时是 F-12 的数据来源）。**F-21 跨端定位串收敛治理放 3A 末尾（已落地，3A 收官）**——它把 P0-f 已生效的兜底逻辑收敛成单一入口，属技术债清理，不阻塞前序功能。
> **3C 是真正的可选项**：把 `booksearch.py` 接到 `kb_core.py`（4 层接线）+ 为 sidecar 引入线程池，**6–8 人日**。它只在「foliate 全书搜索实测超阈值」时才值得做；不启动也不影响 P0 交付。
> 3B 两项**后端全部就绪**，纯前端 + kb_core 注册，可独立插队到任意批次，取决于是否急着要插件/同步。

**做完用户能感知到什么**
- 点脚注跳到脚注区、点图片放大看细节、误关窗口后能回到最近读过的地方、能看到「本周读了 3 小时 12 分」以及缩略图鸟瞰全书。
- 装一个书源或词典插件就能扩充可读书目与查词词表；在设置里开一下局域网同步，另一台机器上的阅读进度能合过来（默认关闭，开启前有明确提示）。
- 一句话：**从「能用」变成「顺手」，并第一次有了「插件生态」和「跨设备」这两个扩展口子。**

**这批的共同前置依赖**
1. F-11 需要一套**离屏渲染 + 缩略图缓存层**（Canvas 或 foliate 离屏 iframe），这是本批最硬的技术前置，建议单独拆 2–3 人日先做缓存层再接 UI。**【已落地 2026-12-24】** `lib/bookmap.ts` 离屏 `createDocument()` 页索引 + `lib/thumbCache.ts` 离屏 Canvas/LRU 缓存层已实现，未采用离屏 iframe 方案（见 F-11 落地要点）。
2. F-12 需要**采集埋点**先行（阅读时定时上报、离开时结算），参照 `viewmix.py:162` 的 flush 语义。**【已落地 2026-12-23】** `useReadingStats.ts` + `add_reading_time` 心跳/结算口径已实现，F-12 无需等待 F-11。
3. F-13/F-14 需要**零云开关的统一落地规范**：默认关闭、显式开启、PIN 鉴权、UI 上写清网络影响面（这个规范要先定，两个功能共用）。**【F-14 已落地 2026-12-28】** 插件侧以 `gate.json` 默认关闭 + 显式开启 + 面板写清「不执行代码、不监听端口、书源可能指向外部站点」落地；PIN 鉴权属 F-13 远程访问范畴（插件无网络监听入口，不适用）。
4. F-14 需要**扩展点注册表**在前端侧与 `desktop/plugins.py` 对齐：按已拍板的收窄，**对外只暴露 booksource + dictionary 两个**，theme/format 保留协议位但不在面板出现。**不能出现「后端认、前端不认」的扩展点**，也不能出现反向（前端露出后端不认的 kind）。**【已落地 2026-12-28】** 后端 `PUBLIC_KINDS` 与前端 `PUBLIC_PLUGIN_KINDS` 双向静态断言 + 运行时 `kindsAligned()` 校验；保留协议位的合法 manifest 以「暂未对外开放（保留协议位）」错误原因展示，不作为可安装扩展点出现。

---

## 8. 明确不建议做的事

**1. 不做 OCR / 扫描件识别**
理由：Tesseract / PaddleOCR 是重量级依赖（模型 100MB+、运行库几十 MB），直接违反「不新增重量级依赖」；且当前 PDF 路径（`kindle/reader.py:566 _pdf_to_epub`）已明确「无文字层则报错不做 OCR」。

**替代方案的状态：「不装死」这条底线其实已经守住了，只差「替代指引」。** 具体地：
- **已具备（今天就在跑）**：`kindle/reader.py:596` 返回「PDF 没有可提取的文字（可能是扫描版，暂不支持 OCR）」→ 经 `useReaderRuntime.ts:77` 的 `throw new Error(pre.error)` 抛出 → 在 `Reader.tsx` 的 `reader-error` 面板展示。**用户点开扫描版 PDF 能明确看到「为什么读不了」**，不是白屏、不是无提示报错、不是卡住。
- **待补（唯一缺口）**：**替代指引** —— 告诉用户三条出路：① 用 Calibre 转换后再导入；② 找有文字层的版本；③ 放进 inbox 由我们走转换链。约 **0.2 人日**（改 `kindle/reader.py:596` 的错误文案 + 在错误面板加一条引导，后端零改动、前端零新增组件）。
- **定级**：列 **P1（批次 1b）随 P0-f 一起做**（P0-f 在批次 1b、F-21 收敛治理在批次 3——**这里跟的是 P0-f，不是 F-21**），不单列 P0 项。理由：它**不阻断任何闭环**——用户拿扫描版 PDF 本来就读不了文字，这是内容本身的限制而非产品缺陷，提示做得再好也变不出文字；但 0.2 人日就能让用户从「报错后无处可去」变成「知道为什么、知道下一步」，**砍掉的收益接近零**。

这与 KOReader 的取舍一致——它靠 k2pdfopt 重排解决版式，不解决 OCR。

**2. 不做 k2pdfopt 级 PDF 重排 / 裁边 / 双栏**
理由：k2pdfopt 是外部二进制，需要跨平台打包与版本管理，收益只覆盖「扫描版 PDF」这一个长尾场景。替代方案：把扫描版 PDF 定位为「暂不支持」并给出清晰提示，把工程预算投到闭环能力上。

**3. 不做内置在线书库 / OPDS**
理由：OPDS 必然要求常驻可访问的服务器地址，违背零云底线。替代方案：书源扩展走**已有的 booksource 插件扩展点**（`desktop/plugins.py` 的 4 个 kind 之一）+ `freebooks.py` 已有 6 个公版书源，用户自备。

**4. 不做内置 Wikipedia / 在线翻译查词**
理由：每词一次出网请求，与「离线可用、不联网上传阅读内容」的隐私承诺直接冲突；且需要处理第三方 API 凭据与配额。替代方案：现有 `kindle/dictdata.py` 的三层词典（quickdict 内置 + CC-CEDICT 12.5 万条 + 用户 StarDict 挂载点）+ `hanzi.py` 繁简转换已足够；在线词条作为 dictionary 插件扩展点提供。

**5. 不做内置第三方笔记同步（Joplin / Readwise / Memos / Flomo）**
理由：需要 OAuth 授权、长期保存凭据、且是常驻出网服务，与项目定位冲突；同时会把「本地纯数据」变成「多账号状态机」，显著增加数据一致性与故障面。**KOReader 没有 Windows 桌面版**（v2026.07.1 只有 Kindle/Kobo/PocketBook/Cervantes/reMarkable 设备端 zip + Linux 桌面包 + Android APK），它的跨端同步路径（Readwise/Joplin/Memos/Flomo）**在桌面场景根本没有官方对手**——这正是我们的窗口：走**本地导出 + 可选局域网同步**（F-03 + F-13），零云底线，且不需要用户装任何第三方服务或授 OAuth。替代方案：F-03 的本地导出（Markdown/CSV/JSON）是通用中间格式，用户用任何工具导入；F-13 局域网同步是纯本地、无账号体系。

**6. 不做墨水屏 / 触屏手势专项优化**
理由：本项目是 Windows 11 桌面应用（Tauri + Tk 双轨），用户设备是 PC/笔记本，不是墨水屏。**KOReader 官方没有 Windows 桌面发行版**（v2026.07.1 的桌面包只有 Linux AppImage/deb/Flatpak），它的触屏与墨水屏优化是为设备端设计的，对我们的目标用户不成立，照搬是浪费。

**7. 不自研分页引擎，不替换 foliate-js**
理由：foliate-js v1.0.1 已提供分页、CFI、目录、搜索、TTS、脚注、overlay 高亮这七件事，成熟且 MIT；重写等于重造分页引擎 + 重造 CFI，且会让已有的进度/书签/笔记全链路作废。正确姿势是**把 foliate 用全**（本报告 F-01/F-02/F-09/F-10 都建立在此假设上）。

**8. 不让插件执行任意代码**
理由：供应链安全。现有 `desktop/plugins.py` 是声明式 JSON manifest，插件只能声明「主题/书源/词典/格式」四类能力，实际执行的是内置代码。**任何让插件跑 JS/Python 的提案一律拒绝**，哪怕收益看起来很高。

**9. 不做高亮/标注写回原文件（PDF/EPUB 内嵌标注）**
理由：改写用户原书有破坏性，且要处理各格式写回的一致性；KOReader 的 PDF 写回是它长期积累的专项能力，我们没有对等投入产出比。

**10. 不把 Tk 版迁到 CFI、不让 Tauri 新增 `kb:` 串、不做存量数据迁移**
理由（决策点 D1 的延伸）：「把 Tauri 版改成 `kb:` 串」要求为 foliate 直读的 MOBI/PDF 实现一套 blocks 解析——而这两类格式在 foliate 侧本就无 blocks 结构，等于放弃 MOBI 直读优势；「把 Tk 版改成 CFI」要求为一个正被 foliate 取代的渲染引擎逆向实现 EPUB CFI 标准。**两个方向都是在为一个不值得统一的抽象付出实现成本。** 替代方案：**Tauri = CFI 主体系、`kb:` 由 Tauri 单向兼容（读取侧降级）**（P0-f），Tk 版不迁、不新增 `kb:`、存量数据零迁移。（索引实现是否统一是另一个问题——Tauri 版本期用 foliate `search.js` 能力更强，不与 Tk 版强行对齐；见 F-01 三方案对比。）

**11. 不为「平台对等」而把 Tk 版整体重写或废弃**
理由：Tk 版是**正式交付形态**之一，且它有 Tauri 版短期内补不齐的东西（自研分页的稳定性、`kb:` 定位串下的书签体系、沉浸模式/迷你地图/阅读统计的完整实现）。替代方案：**以 Tk 版为「能力参照基线」逐项补齐 Tauri 版**（本报告总表的「Tk 已有可复用」列即此用途），而不是让 Tk 版向 Tauri 版看齐。

**12. 不在 Tk 版上新增功能，也不做「双形态同步开发」**
理由（scout 核实的事实支持这条，且**团长已拍板**）：双形态能力漂移**不是未来风险，而是已经发生的事实**——本轮核实出 **5 处「Tk 已有、Tauri 无」**（全文搜索 / 阅读器内朗读 / 插件面板 / 局域网同步 UI / 阅读统计 UI）、**2 处「两种形态都无」**（视觉高亮 / 自产标注导出）、**1 处「跨端互不兼容」**（定位串）。**同一个产品对用户呈现两套能力集，且 Tauri 版系统性落后于 Tk 版**——若用户被引导到 Tauri 版，体感就是「功能倒退」。因此：
- **所有新功能只在 Tauri 版做一次**（本报告 P0 五项的落点全部是 Tauri 版），Tk 版只做维护与缺陷修复；
- **Tk 版进入功能冻结**：不再新增功能项，只修 bug 与安全问题；
- **但 Tk 版仍是正式交付形态**，且在本报告的 P0-f（双向兜底）完成前，**Tk 版是「能力更全」的那一侧** → **对外口径以 Tk 版为准**，避免功能承诺与实际形态错配；
- **注意两套内核不同**（Tk 自研 `epubdoc` / Tauri foliate-js），**Tk 的搜索与朗读逻辑不可直接搬运，只能作行为基线**。
**这条与第 11 条不矛盾**：第 11 条说的是「不废弃 Tk 版、拿它当能力基线」，本条说的是「不双线开发新功能」——**收敛的是开发方向，不是产品形态**。


---

## 9. 工作量估算假设

1. **1 人日 = 1 名熟悉本仓库的开发者 8 小时有效编码**，含自测与调试，不含产品讨论、UI 视觉稿、跨机型测试矩阵。
2. **后端四件套边际成本 ≈ 0.3–0.5 人日/方法**（kb_core `@method` + services 封装 + core.ts 封装 + Rust METHODS 白名单）。
3. **前端一个 hook ≈ 1–1.5 人日**（参照 `useMarks.ts` 133 行 / `useDict.ts` 64 行的实际体量，含联调）。
4. **前端一个面板组件 ≈ 1–1.5 人日 + CSS 0.3 人日**（参照 `ReaderSettings.tsx` 182 行 / `DictCard.tsx` 45 行；`pages.css` 现 829 行）。
5. **不含 Tk 版同步改造**。P0-f 若启动，含 Tk 侧四处小改（`epubdoc.py` 暴露 spine + `locate_by_cfi()`、`locate()` 两级回落、`reader.py` 双向提示与文案）；**注意：原表述「用 excerpt 反查 CFI 书签」的方案已被实测推翻**（excerpt 是全书开头 60 字，与位置无关），实际采用 CFI → spine → href → 章节的精确映射，约 0.3 人日；F-02 若要同步做 Tk 版高亮，另加约 1 人日（tk.Text tag 实现，只能近似，见 F-02 风险边界）。
6. **不含 foliate-js 版本升级带来的适配成本**（F-01/F-02 依赖 `view.search` / `addAnnotation` / `draw-annotation` 三个 API，升级时需回归这两项）。
7. 依据仓库近期吞吐校准：2026-11 至今 37 个提交，覆盖 Tauri 三批结构优化 + 视口自适应 + MOBI 直读 + 结构化重排，约 15 个工作日 → 单人速率约 2.5–3 功能点/两周，与本表 P0 合计 **17.5–25.5 人日**（3–4 + 5–8 + 3–4 + 5–7 + 1–1.5）、批次 1 = 1a（5–8）+ 1b（9–14，含 F-05）= **12–19 人日 / 4–6 周**（团长已拍板 F-03 留在 1b）、3 批次约 10–13 周的排期相容。
8. **F-01 改为 foliate 前端方案后工作量从 4–6 降到 3–4 人日**：省掉了 `booksearch.py` 的 4 层后端接线（`@method` + services + core.ts + Rust 白名单）与 sidecar 线程池改造；代价是「全书搜索索引不缓存」，同一本书重复搜索要重扫——**但这是可接受的**（foliate 方案省下的后端接线成本更高，且大书已有局部搜索兜底）。
8. **P0-f 的成本之所以只有 1–1.5 人日，是因为三处关键逻辑都已存在**：`m_progress_resolve`（`kb_core.py:227`）已实现 `kb:` → `{href, chapter, snippet}`；`useReaderRuntime.ts:137-188` 已实现「`kb:` → 片段 → CFI → 失败降级 `goToFraction`」（Tauri 侧几乎不计成本，抽公共函数给 `jumpTo` 复用即可）；`epubdoc.py` 已解析 spine（`spine.append(idref)`）并保存 `_by_href`（供 Tk 侧做 CFI → spine → href → 章节的精确映射）。**本项是抽取与接线，不是新写。**（⚠️ 原表述「用 `excerpt`/text 反查，精度接近 exact」已随方案更正作废——见 P0-f 章节实测证据。）


---

## 10. 风险登记（跨批次）

| 风险 | 影响 | 缓解 |
|------|------|------|
| **sidecar 单线程被重活阻塞** | `kb_core.py:896` 是 `for line in sys.stdin:` 单线程循环、无线程池，**建索引/TTS 合成期间 sidecar 所有 @method 全不响应**（不只是 UI 没进度） | **P0 的 F-01 已改用 foliate 前端方案，完全绕开 sidecar**；批次 2 的 TTS 合成才需要引入线程池 + stdout 写锁 |
| foliate 全书搜索在大书上过慢 | 800+ 节的书「搜索全书」耗时数秒到数十秒 | 三档降级（局部搜索默认 / 全书异步分片 + 进度 + 取消 / 命中上限 500）；必要时启动批次 3C 的方案 B |
| **foliate-js 上游单点风险** | foliate-js v1.0.1 为 MIT + 单一维护者，若上游停滞或 API 破坏性变更，分页/CFI/搜索/脚注/overlay/TTS 六件事全部受制 | **降低依赖而非替换**：① 搜索改走 foliate 只是 P0 方案 A，方案 B（`booksearch.py`）是**纯标准库自研、不依赖 foliate** 的天然对冲（团长决策 3 保留它给 Tk / 老 HTTP 版，正好让它继续存在）；② `app/src/lib/cfi.ts` 的 CFI 解析与 `app/src/lib/core.ts` 的调用层是自有代码，不随上游变；③ 升级 foliate-js 时优先回归 F-01/F-02 依赖的 `view.search` / `addAnnotation` / `draw-annotation` 三个 API |
| foliate overlay 在 iframe 重建后丢失 | 高亮消失、朗读跟随失效 | `relocate` + `scheduleRender` 后统一 `replay()`；压测 100 条标注重放 < 200ms |
| `view.search()` 属 foliate 内部 API | 升级 foliate-js 即可能破坏 F-01 副通道 | 把副通道调用收敛到单一模块；升级时跑 F-01 验收用例 |
| **两端共用数据文件但定位串不兼容**（**实测结论，非推测**） | `bookshelf/progress.json` 实测 **20 条记录混存 13 条 CFI + 7 条 `kb:`** → 两条真实失效：**Tauri 写的 CFI 进度在 Tk 打开时静默归零**（`reader.py:539-540`，无任何提示，用户认为我们丢了他的数据）、Tk 写的 `kb:` 书签在 Tauri **点不动无兜底**（`useMarks.ts:115`）。另有 Tauri 写的 CFI 书签在 Tk 弹「定位已失效」（`reader.py:1063`，显式报错，不丢数据，定级中低） | **P0-f 提为 P0**（Tk 侧 `excerpt`/text 反查优先 + percent 回落兜底 + 一次 toast + 文案指明来源 + Tauri 侧 `kb:` 兜底 + lansync 合并层容忍两套串），批次 1b 交付；F-21 收敛为批次 3 技术债清理；**存量零迁移**；**lansync 的 LWW 合并层需容忍两套串**（收到非本端格式的串时保留原值不覆盖） |
| ~~D1 决策未拍板就开工~~ | — | **已拍板**（CFI 主 / `kb:` 遗留单向兼容），F-01 直接用 foliate 产出的 CFI，无返工风险 |
| 两端搜索语义不同（foliate 全量列出 vs Tk 每段一次） | 用户可能困惑「为什么两边命中数不一样」 | **这是能力差异不是 bug**，在搜索面板加一句说明即可；若要统一，需 Tk 版迁移到 `booksearch.py`（批次 3 可选项，届时需补 kb_core 4 层接线） |
| 前端与 Tk 版能力继续分叉 | 用户在两个客户端体验不一致 | 每个功能表都标注「Tk 已有可复用」；新功能默认问一句「Tk 版要不要跟」 |
| 零云底线被「顺便加个联网」侵蚀 | 项目定位受损 | 所有网络能力走插件扩展点或显式开关；新增 @method 时审一遍是否触网 |

---

## 11. 文档交付前自检清单

> **本清单本身是交付物的一部分** —— 本轮出方案文档时真的踩中过其中两条（一次批量替换把整段中文逐字符拆成 8093 行；一次表格长行只留下前三列）。**以后每次出方案文档都按这八条过一遍。**

| # | 检查项 | 方法 | 通过标准 |
|---|--------|------|---------|
| **1** | **章节结构完整** | `grep -n "^#"` 核对标题序列 | 标题层级连续、无跳级、无重复；一级章节数与预期一致 |
| **2** | **无占位符 / 待补残留** | `grep -nE "TODO\|TBD\|待补\|待定\|XXX\|FIXME\|???"` | 命中数为 0；**若每处命中都是有意保留的开放问题或正文术语（如本文的「待补」指扫描版 PDF 缺失的替代指引、`chapXXXX` 是文件名通配），需逐条确认并在此处说明，不得放任** |
| **3** | **表格块列数逐块一致** | 按**连续表格块**分组（不能逐行孤立比对，否则跨表头会误判），逐块取列数众数，标出偏离的行；**切分必须转义感知**（`re.split(r"(?<!\\)\|", l)`）——若表格内容里含 `\|`（如正则表达式），普通 `split("\|")` 会把那一行误判成少列 | 每个表格块内列数完全一致。**Markdown 表格少列不报错，只在渲染时错位，靠肉眼看不出来** |
| **4** | **单字符行检测** | 扫描长度 ≤2 且非空白的行，**须排除三类合法单字符行**：① 代码块内的 `}` `>` `]` 等语法行；② Markdown 引用块的续行（单独一行 `>`）；③ 表格分隔行 `\|---\|` | 排除上述三类后为 0。**真正的异常是「一段中文被逐字符拆成多行」**——本轮真实踩中过（字符串在 shell heredoc 里被逐字符拆散，842 行涨到 8093 行）。判定要点：**出现连续几十行单字符即中招**，孤立的 `}` `>` 属正常 |
| **5** | **末行产出标记存在** | `tail -1` | 与约定的固定标记逐字一致（如 `[产品主理人产出：阅读器功能优化路线图]`） |
| **6** | **跨文档编号双向对应、无悬空引用** | 逐条核对本报告与 `docs/READER-BENCHMARK.md` 的编号映射；再 `grep -oE "F-[0-9]+[a-z]?"` 抽出全部编号，确认每个都在某文档中有定义 | 映射是对称的一对一；**无「本文引用了对方文档里不存在的编号」这类悬空引用** |
| **7** | **跨文档结论同源**（多文档协作时必查） | 比对两份文档中**同一结论的论证与结论本身**，不只是编号 | 论证与结论一致。**例：本报告 §7「批次 1 的排期依据」的「读—标—找—带」闭环摊开表，与 `READER-BENCHMARK.md` §1.4 的同名表必须同结论（F-03 不可后移）。** 编号对齐了但结论不同源，等于两份文档互相矛盾——**这是编号检查抓不到的一类错** |
| **8** | **绝对表述检查** | 扫描「全 MIT / 无 copyleft 传染 / 完全不做 / 100% / 零风险 / 完全一致」等可能**过强**的措辞，逐条核实其前提是否成立 | 每处要么成立、要么改成限定表述。**本轮据此修正了 5 处**：① 「栈全 MIT/自研」——**生产 GUI 实为 `tkinter`（标准库，PSF License），PySide6 只在 `_poc/` 与 spec 的 `excludes` 里、不进交付链路**（`desktop/ui/base.py:5` `import tkinter as tk`；`POC-PYSIDE6.md:82` 决策门结论为 `stay`；`kb-core.spec:16` 已排除）；② 「零风险」→ 零迁移但读取侧有降级路径风险；③ 「100% 不变」→ 改为「不得有任何变化 + 逐条回归比对」；④ 「用法完全一致」→ 限定为「调用方式相同」；⑤ 「对 EPUB / 直读 MOBI / FB2 / TXT / PDF **一律有效**」→ 改为「全部**可搜文本的**格式」并注明 **CBZ 漫画例外**（`comic-book.js:48` 的 sections 无 `createDocument`，`view.js:520` 直接跳过 → 漫画书无文本可搜，但它是**受支持的阅读格式**，只是搜不了）。**过强的绝对表述经不起追问，而这类错编号检查与结构检查都抓不到** |

**补充两条操作纪律（本轮踩坑后的固化）**：
- **改长文档前先备份**：`cp xxx.md xxx.md.bak` —— 本轮第一次写入损坏时文件未纳入 git，无法回滚，是靠事后逐段定位损坏边界才救回来的。
- **不要用 shell heredoc 传中文给脚本**：本轮两次字符拆行事故都源于此。**改文件用 Edit / Write 工具直接改**，脚本只用来做只读校验（如第 3、4 条）。

**校验脚本参考**（只读，不改文件）：
```python
import io, re
from collections import Counter
lines = io.open(path, encoding="utf-8").read().split("\n")

# 第 3 条：表格块列数一致性（用转义感知切分，避免清单表格里的 \| 被误判）
def ncols(l): return len(re.split(r"(?<!\\)\|", l)) - 2
blocks, cur = [], []
for i, l in enumerate(lines):
    if l.startswith("|"): cur.append((i + 1, l))
    else:
        if cur: blocks.append(cur); cur = []
if cur: blocks.append(cur)
bad = 0
for b in blocks:
    cols = [ncols(l) for _, l in b]
    mode = Counter(cols).most_common(1)[0][0]
    for (n, l), c in zip(b, cols):
        if c != mode: print("表格列数异常 行", n); bad += 1

# 第 4 条：单字符行（排除代码块语法行、引用块续行、表格分隔行）
in_code = False
singles = []
for i, l in enumerate(lines):
    s = l.strip()
    if s.startswith("```"): in_code = not in_code; continue
    if in_code: continue
    if s == ">" or set(s) <= set("|-: "): continue   # 引用块续行 / 表格分隔行
    if 0 < len(s) <= 2: singles.append(i + 1)

print("表格块", len(blocks), "异常", bad, "| 代码块外单字符行", singles)
```

---

[产品主理人产出：阅读器功能优化路线图]
