# 阅读器功能增强 · 技术可行性评估

> 评估对象：Kindle Bridge 桌面版（Tauri + React 19 + foliate-js v1.0.1）阅读器的 6 个候选增强项 A–F。
> 评估方法：**全部结论基于实际读到的源码与在真实 Chromium（Edge）里跑过的探针**，未凭印象推断。
> 涉及 foliate-js 的 API 断言全部来自 `app/node_modules/foliate-js/` 的实际源码；涉及后端能力的断言来自 `kb_core.py` / `desktop/` / `kindle/` 的实际代码。
> 不确定项一律标注「需实测」并给出实测方法。
>
> **修订记录（第二轮）**：根据团长补充的已核实事实，本报告做了以下修正 —— ① A 项补入「Tk 版已有搜索」与 `kindle/booksearch.py` 的真实归属，重新做三方案对比并给出首选；② C 项据 foliate 高亮层实际 API 契约修正技术路径与工作量（渲染层已有，难点在持久化模型与跨 section 拆分）；③ E 项补出 Tk 侧可复用的 UI 结构落点（文件 + 函数 + 组件）；④ B 项补入「Tk 版已有阅读器内朗读」的现状；⑤ 全部风险清单把「sidecar 单线程」写成硬约束；⑥ 补入「定位串两套体系混存」的实测数据与决策依据；⑦ 补入 KOReader 无 Windows 桌面发行版的核实结果。**其中一处与团长原始描述不符，已在 §2.1.4 更正并说明。**

---

## 一、逐项判定表

| 项 | 结论 | 技术路径（一句话） | 关键风险 | 工作量（人日） | 新依赖 |
|---|---|---|---|---|---|
| **A. 全文搜索** | **能做** | **首选前端 foliate `view.search()`**：命中直接给 CFI + 上下文 + 进度，与现有进度/书签/笔记同体系；`search({query, index})` 天然支持「先搜当前章 → 再搜全书」两级降级 | 搜索用 `createDocument()` 而非渲染 iframe，两套 DOM 差异需验证；非 EPUB 无 `sections[i].cfi`，`getCFI` 回落 `CFI.fake.fromIndex`，只到 section 级 | 2–3 | 无 |
| **B. 阅读器内 TTS 朗读** | **有条件能做** | 段落文本 → `api.ttsSynth()`（Coqui）→ `tts://` 协议播放；**放弃** Web Speech 路线，只保留为可选降级 | WebView2 里 `speechSynthesis` 只给本地 SAPI 语音（无云端 Natural），且 Chromium 不实现 SSML `<mark>` → foliate `tts.js` 的逐词高亮在 WebView2 里不可用；Coqui 首字延迟秒级 | 3–4 | 无（Coqui 已在 requirements-tts.txt） |
| **C. 高亮/标注增强 + 导出** | **能做** | 存 CFI + 颜色，渲染层用现成的 `view.addAnnotation()` + `Overlayer.highlight`（**多色原生支持**）；导出新增 `svc.export_annotations()` 复用 `exporter.build_export()` | **渲染层已有，难点在持久化模型与跨 section range 拆分**；现有 `annotation.add` 不接受颜色，需扩协议 | 2–3（较上轮下调） | 无 |
| **D. Book Map / 页面缩略图** | **有条件能做** | 先做**章节密度条**（复用 `view.getProgressOf()` + TOC，零依赖）；真缩略图需截 iframe，Tauri 2 **无** webview 截图 API | 真缩略图：Tauri 2.12 `Webview` 无 `capture`/截图方法（已查 crate 源码），只能走 `html2canvas`（对 iframe 无效）或 CDP 截图（需外部进程） | 密度条 1–2；缩略图 8–12 | 密度条：无；缩略图：需评估 |
| **E. 插件 UI + 局域网同步 UI** | **能做** | 后端已有 `svc.plugins_*` / `svc.lansync_*`，只需加 `@method` + Rust 白名单 + 前端面板 | `kb_core.py` **启动时未调用 `plugins.bootstrap()`**（已确认），不补则插件永远不生效；`lansync` 实例是模块级全局，sidecar 单进程内有效 | 2–3 | 无 |
| **F. 扫描版 PDF** | **不建议做**（短期） | 只做**检测 + 明确降级提示**，不做 OCR；OCR 若要做需 `pypdfium2` 渲染 + OCR 引擎双依赖 | Windows 内置 OCR（`Windows.Media.Ocr`）本机可用（已探测：仅 `zh-Hans-CN`），但 Python 侧无 `winrt`/`winsdk` 可用 wheel（已实测 pip 索引失败）；重排（裁边+分栏）无轻量方案 | 检测+提示 0.5；完整 OCR 15–25 | 检测：无；OCR：pypdfium2 + OCR 引擎 |

---

## 二、逐项详细分析

### 2.1 A. 全文搜索 —— 能做，走前端 foliate

**API 事实（全部来自实际源码）：**

`app/node_modules/foliate-js/view.js:529-563` 定义了 `async * search(opts)`，是**异步生成器**，签名与产出形态为：

```js
async * search(opts) {
    const { query, index } = opts
    const matcher = searchMatcher(textWalker, { defaultLocale: this.language, ...opts })
    const iter = index != null ? this.#searchSection(matcher, query, index)
                             : this.#searchBook(matcher, query)
    for await (const result of iter) { ... yield result }
    yield 'done'
}
```

- `#searchBook`（view.js:517-528）**逐 section** 调 `this.book.sections[index].createDocument()` 得到独立 Document，再把 `matcher(doc, query)` 的结果转成 `{ cfi, excerpt }`；同时 yield `{ progress }` 让调用方拿到进度。
- `#searchSection`（view.js:512-516）只搜当前 section，产出 `{ cfi, excerpt }`。
- 每次 yield 的 `excerpt` 来自 `search.js:6-21` 的 `makeExcerpt()`，形如 `{ pre, match, post }`，上下文长度 `CONTEXT_LENGTH = 50`（search.js:2）。
- `searchMatcher`（search.js:111-130）把 `textWalker` 与 `search()` 组合，产出 `range`（真实 DOM Range）。
- 关键：`#searchBook` 里 `cfi: this.getCFI(index, range)`。**CFI 由搜索用的 Document 生成**，而不是渲染 iframe 的 Document。

**实测（真实 Chromium + 真实 EPUB `唐诗三百首`，98 KB / 3 section）：**

```
bodyNull: false                     // doc.body 存在
ms: 102                             // 全书搜「春」耗时 102 ms
count: 95                           // 命中 95 处
first.cfi: "epubcfi(/6/4!/4/8[id00002],/1:118,/1:119)"
resolveIndex: 1                     // book.resolveCFI(cfi).index 正确
anchorIsFn: true                    // anchor 可解析回 Range
bytes1000: 195001                   // 1000 条结果 JSON ≈ 195 KB
bytes100:  19501                    // 100 条 ≈ 19.5 KB
```

**用真实 `<foliate-view>` 实例复测 `search()` 的产出形态（第二轮，补测）：**

起一个真的 `<foliate-view>`（`el.open(file)` + `el.init()`），然后 `for await (const r of el.search({query:'春'}))`，实测每次 yield 的完整形态：

```
shape: [
  "progress:0.33",                       // 第 1 个 section 扫完
  "progress:0.67",                       // 第 2 个
  "subitems KEYS=[\"label\",\"subitems\"] hasIndex=false label=\"\"",   // 第 3 个 section 有命中
  "progress:1.00",                       // 全部扫完
  "STRING:done"                          // 结束哨兵
]
```

`search({query, index: 1})`（单 section 模式）实测：96 次 yield，每次是 `{cfi, excerpt}`，最后一次是字符串 `'done'`。

**⚠️ 一处与团长原始描述不符，已更正：** 团长描述「产出 `yield { index, subitems: [{cfi, excerpt}] }`」。**实测全书模式的 yield 顶层只有 `{label, subitems}` 两个键，没有 `index`** —— `index` 在 `#searchBook`（view.js:517-528）内部被 `this.getCFI(index, range)` 用掉后，只通过 **CFI 自身**（`epubcfi(/6/4!/...)`，`/6/4` 即 section 序号）承载位置信息，不再单独出现在 yield 里。`label` 来自 `this.#tocProgress.getProgress(result.index)?.label`（view.js:549），实测这本书的 TOC 只有一个条目（`THE FULL PROJECT GUTENBERG™ LICENSE`），所以 `label` 是空串 —— **UI 不能依赖 `label` 一定有值，必须有 fallback**（用 `getProgressOf` 或 CFI 自行解析章节）。
另外 `progress` 的分母是 `sections.length`（view.js:524），**不是命中数**，进度条语义是「扫到第几节」。

**关键 API 事实（决定实现路径的坑）：**

1. `getCFI(index, range)`（view.js:418-422）= `CFI.joinIndir(baseCFI, CFI.fromRange(range))`。`baseCFI` 取 `this.book.sections[index].cfi`，**只有 EPUB 有**（epub.js:987 `cfi: this.resources.cfis[index]`）；MOBI（mobi.js:701-707）、FB2（fb2.js:326-330）的 section **没有 `cfi` 字段**，回落到 `CFI.fake.fromIndex(index)`（epubcfi.js:329-332），只能定位到 section 级。
2. `book.resolveCFI` 也**只有 EPUB 有**（epub.js:1040-1041）。非 EPUB 走 view.js:423-432 的 fallback：`CFI.parse` → `CBI.fake.toIndex((parts.parent ?? parts).shift())`。实测：非 EPUB 的 CFI 拼接后 `parent` 会变成两段数组，`shift()` 只取到第一段，index 恰好正确但 range 部分的语义需再验。
3. **`doc.body` 命名空间陷阱**：`text-walker.js:31` 用 `x.commonAncestorContainer ?? x.body ?? x` 定位根。实测 `new DOMParser().parseFromString(xhtml, 'application/xhtml+xml')` 在 **XHTML 缺 `xmlns="http://www.w3.org/1999/xhtml"` 时 `doc.body === null`**（有 xmlns 时正常）。但 foliate 的 `epub.js:813-821` 已做兜底：`mediaType === XHTML && !doc.documentElement?.namespaceURI` 时降级为 `MIME.HTML` 重解析。扫描仓库内 54 个 EPUB / 62 个 XHTML 文件，**全部带 xmlns**，实际不会触发。
4. **搜索用的 Document ≠ 渲染用的 Document**：`createDocument()` 走 `epub.js:1033-1036` 的 `parser.parseFromString(loadText(href), mediaType)`，而渲染走 `epub.js:813-858` 的「解析 → 替换资源 → `XMLSerializer` 重新序列化 → blob URL」。两次解析之间 `link[href]`/`[src]`/`[style]` 被改写，DOM 结构有差异风险。CFI 里的 `id` 断言（如 `/4/8[id00002]`）是稳的，但纯索引路径 `/1:118` 的偏移在两套 DOM 里是否一致，**需实测**（方法见 §2.1 末尾）。

#### 2.1.1 三方案对比（Tk 版已有搜索，后端方案的真实归属）

**先说清现状：Tk 原生版已经有书内全文搜索，Tauri 版没有。**

- Tk UI：`desktop/ui/pages/reader.py:355-372` —— 右侧 notebook 的「搜索」标签页，含 `self.find_entry`（输入框，`<Return>` 绑定 `search_book`）+「查找」按钮 + `self.find_tree`（两列结果树 `["命中","章节"]`，`<<TreeviewSelect>>` 绑 `_goto_hit`）+ `self.find_empty`（空态提示「搜索这本书 / 输入关键词后回车，命中会显示章节与上下文」）。
- Tk 逻辑：`reader.py:1069-1077` 的 `search_book()` → `self.doc.search(...)`；`reader.py:1083-1095` 的 `_goto_hit()` 按命中行号 `self.hits[index]` 跳到 `chapter`/`para`。
- Tk 的 `self.doc` 是 `desktop/epubdoc.py` 的 `EpubDocument`（**纯标准库**，`epubdoc.py:173`），搜索在 `epubdoc.py:430-453`。

> Tk 版搜索**只覆盖 EPUB**，且依赖 `desktop/epubdoc.py` 的 `kb:href:para:char` 定位串体系，与 foliate 的 CFI 是两套。

**三个候选方案对比：**

| 维度 | ① 前端 foliate `view.search()`（**首选**） | ② 后端 `kindle/booksearch.py` 建索引 | ③ 直接复用 Tk 的 `epubdoc.py` |
|---|---|---|---|
| **覆盖格式** | **全部**。`#searchBook` 逐 section 调 `createDocument()`，EPUB/MOBI/FB2/由 TXT·PDF 转出的 EPUB 全部覆盖，**与格式无关** | **仅 EPUB**。`build_index` 走 `zipfile` + `xml.etree` 解析 OPF/spine，MOBI/AZW/AZW3/PRC 无法解析 | **仅 EPUB**。`epubdoc.py` 同样是 `zipfile` 解析 |
| **性能** | 实测 **102 ms / 3 section / 95 命中**，一次只驻留一个 section 的 Document。代价：每次搜索重新解析 section（大书首次慢，之后无缓存） | 建索引有成本：`_MAX_CHAPTERS=2000`、`_MAX_TEXT_BYTES=20MB`、`_MAX_INDEX_BYTES=64MB`（booksearch.py:24-27），中文 2-gram 分词（`_tokens`，booksearch.py:206-218），LRU 3 本（`_INDEX_KEEP=3`）。**查询快，建索引慢** | 建索引成本同 ②（`EpubDocument` 构造时全量解析，epubdoc.py:176-186），但**无分词、无缓存、每次查询线性扫全部 block** |
| **定位串体系** | **直接产 CFI**，与现有进度/书签/笔记**同一套**。实测 `epubcfi(/6/4!/4/8[id00002],/1:118,/1:119)`，`book.resolveCFI()` 可回跳 | **不产 kb: 串**，返回结构化 `{href, spine, chapter, before, match, after, para, offset}`（booksearch.py:query）。前端要自己拿 `href` 定位到章、再在 iframe 里按文本找位置 —— 这是 booksearch.py:9-13 自己写的设计取舍：*"epub.js 不提供「文本→精确 CFI」的 API，自研 CFI 又极易和分页引擎打架"* | **产 `kb:href:para:char`**（`epubdoc.py:159-160` 的 `locator()`）。这是 Tk 遗留体系，与 Tauri 的 CFI **不兼容** |
| **工作量** | 2–3 人日：前端 1 个 hook + 1 个面板 | **「复用算法 + 补 4 层接线」**：kb_core `@method` + Rust 白名单 + `core.ts` 封装 + 前端面板。算法本身（`build_index`/`query`）已现成 | **最低**（`epubdoc.search` 已存在），但要补同样 4 层接线，且要处理 kb: 串 → CFI 的转换 |
| **额外风险** | 搜索用 DOM ≠ 渲染用 DOM（见坑 4，需实测） | **该模块在 Tauri 版完全没接线**：全仓引用只有 `app.py:38`（import）与 `app.py:936`（旧 HTTP 服务的 `/api/reader/search`），**kb_core 的 38 个方法里没有搜索**，`desktop/services.py` 只有 `free_search`/`classics_search`，`core.ts` 与 Rust 白名单均无 → 等于从零接线 | ① 只能搜 EPUB，Tauri 版的 MOBI 直读完全没覆盖；② kb: 串与 CFI 两套体系混存（见下）；③ `EpubDocument` 全书常驻内存 |

**关于「两套定位串体系混存」的实测数据（已核对）：**

`bookshelf/progress.json` 实测 **20 条记录：13 条 `epubcfi(/6/6!/4/2781:0)`（Tauri 写的 CFI）+ 7 条 `kb:OEBPS/chap0001.xhtml:0:0`（Tk 写的，`epubdoc.py:159` 的 `locator()` 产物）**，同一文件两套串。Tauri 侧已有单向迁移：`useReaderRuntime.ts:110-111` 的 `isModernCfi` + `structureChanged` 判定，kb: 走 `api.resolve`（kb_core.py:227 `progress.resolve`）做精确片段匹配、失败降级百分比定位。

**决策（团长已拍板，本报告采纳）：**
- **Tauri 搜索命中用 CFI**，与进度/书签/笔记同体系；**Tk 保留 kb: 不迁移**；**Tauri 新增功能一律不产生 kb: 串**。
- 决策依据：CFI 是 foliate 唯一支持的定位格式（`view.goTo(cfi)` / `view.select(cfi)` / `view.getCFI()` 全都吃它），且 `progress.set` / `bookmark.add` / `annotation.add`（kb_core.py:157-343）**已经全用 CFI** —— 搜索若产 kb: 串，等于在一套已是 CFI 的体系里再插一套。
- 副作用：`epubdoc.search` / `booksearch` 这两条后端路子在 Tauri 版就**不作为搜索功能采用**；`epubdoc.search` 仍可保留给「不开书也要搜」的跨书库场景（另一个功能），`booksearch` 则整体不接。

**首选：方案 ①（前端 foliate）。** 理由按重要性排序：
1. **格式覆盖是决定性的**：Tauri 版的 MOBI/AZW/AZW3/PRC 是 **foliate 原文件直读**（`useReaderRuntime.ts:16-17` 的 `MOBI_EXTS`、`:62` 的 `directMobi`），**没有 Calibre 转换缓存** —— booksearch.py:8-9 设计注释假定的「MOBI 经 Calibre 转换后的缓存」在 Tauri 版**根本不存在**。方案 ②③ 都覆盖不到直读 MOBI/PDF。
2. **定位串零冲突**：直接产 CFI，不引入第三套体系。
3. **工作量最小**：foliate 侧 API 现成（`view.search` + `view.getCFI` + `view.select`），后端只需 `annotation.add` 复用现成接口存搜索历史。
4. **搜索命中自动画高亮**：实测确认（见 §2.1.3）。

**方案 ②（booksearch 建索引）何时才值得？** 只有当出现「**不打开书、跨整库搜**」的需求时 —— 那时 booksearch 的预建索引 + 2-gram 分词 + LRU 缓存才有意义，且那时才值得补那 4 层接线。当前无此需求，**不接**。

#### 2.1.2 「先搜当前章、再搜全书」的两级降级

`search({query, index})` 传 `index` 即只搜单个 section（view.js:535-537 的三元判断），不传即全书。实测：
- `search({query:'春', index:1})` → 96 次 yield，每次 `{cfi, excerpt}`，末位 `'done'`。
- `search({query:'春'})` → 5 次 yield（3 次 progress + 1 次 subitems + `'done'`）。

→ UI 可先在当前章搜（秒回），无结果再一键「全书搜索」。

#### 2.1.3 搜索命中自动画高亮（实测确认）

`view.search()` 内部对每个命中调 `this.addAnnotation({value: 'foliate-search:' + cfi})`（view.js:544-547、556-558），而 `addAnnotation`（view.js:355-371）对 `SEARCH_PREFIX` 前缀的值走 `overlayer.add(value, range, Overlayer.outline)`。

实测二次确认（真实 `<foliate-view>`）：
```
afterSearch:  { index: 0, overlay: 0 }    // 搜索时当前渲染的是 section 0（无命中）→ 0 个图元
afterGoTo1:   { index: 1, overlay: 95 }  // 跳到 section 1（有 95 命中）→ 95 个图元
svgFirstChild: "g"  fill="none"  stroke="red"   // outline 形态：描边，不是填充
```
即：**搜索命中的高亮是「跳到该 section 时才画」**（`#createOverlayer` → `#searchResults.get(index)` → 逐个 `addAnnotation`，view.js:402-403），不是搜索瞬间就画。当前 section 内的命中会在搜索后随 `addAnnotation` 立即画出（因为该 section 的 overlayer 已存在）。
→ **UI 不需要自己画搜索高亮**，foliate 已经做了；但要知道它是 `outline`（红框）而非填充。

#### 2.1.4 性能与体积

102 ms / 3 section 的实测说明 foliate 路径完全够用（它一次只驻留一个 section 的 Document）。真正的大文件风险是「一次搜索 1000 条结果」的**返回体积**：实测 1000 条 ≈ **195 KB** JSON。跨进程 JSON-RPC 传这个体积是可行但浪费（Rust 侧 `BufReader::lines()` 逐行读，`sidecar.rs:63`），因此**结果不应走后端**——正好也印证了走前端的决定。前端只需限制展示条数（建议前 200 条 + 「加载更多」）。

**落点：**
- 新增 `app/src/pages/reader/useSearch.ts`：`const it = view.search({ query })`，`for await (const r of it)` 消费。**必须按实测形态分派**：`typeof r === 'string'`（`'done'` 收尾）/ `r.progress !== undefined`（进度）/ `r.subitems`（全书模式命中，**顶层无 `index`，章节名 `r.label` 可能为空需 fallback**）/ `r.cfi`（单 section 模式命中）。
- 新增 `app/src/pages/reader/SearchPanel.tsx`：输入框 + 结果列表 + 上下条跳转。章节名 fallback：`r.label || 从 cfi 解析 || '第 N 节'`。
- 结果跳转：`view.goTo(cfi)` + `view.select(cfi)`（view.js:463-472，`select` 会带 `select: true` 让 paginator 选中）。
- 章节名 fallback 的实现：`view.getProgressOf(index, range)`（view.js:481-485）返回 `{tocItem, pageItem}`，比 `r.label` 更可靠。
- **无需实测**的部分：搜索 UI、进度条、命中自动高亮（foliate 内部已做，见 §2.1.3）。
- **需实测**：跨格式 CFI 精度。方法：`view.search()` 拿到一批 cfi → 对每个 cfi 调 `book.resolveCFI(cfi)` → `anchor(doc)` 拿到 Range → `range.toString()` 与 `excerpt.match` 比对；用 MOBI（`_test/mobi-samples/01-normal-mobi6.mobi`）、FB2、TXT 转 EPUB 各测一遍。

---

### 2.2 B. 阅读器内 TTS 朗读 —— 有条件能做，Coqui 后端是唯一可靠路线

**现状修正：Tk 版已有阅读器内朗读，Tauri 版没有。**

- Tk 实现（**可作实现参考**）：`desktop/ui/pages/reader.py:997-1003` 的 `speak_selection()`（朗读选中文字）与 `:1005-1011` 的 `speak_page()`（朗读当前章，取 `self.doc.chapters[self.chapter].text[:3000]`）。两者都是 `self.app.run_async(lambda: svc.tts_synth(text), lambda info: play_wav(info["bytes"]), ...)` —— **走 Coqui 后端 + 本地播放**。
- 播放实现：`desktop/ui/media.py:11-22` 的 `play_wav(data)` —— Windows 用 `winsound.PlaySound(data, SND_MEMORY | SND_ASYNC)` 播内存音频，其他平台落临时文件再打开。**Tauri 侧不能照抄**（浏览器无 `winsound`），但**后端合成链路（`svc.tts_synth` → `kb_core.tts.synth` → WAV 落 `tools/cache/tts/`）两边完全相同**，Tauri 只需换播放端。
- Tk 的朗读粒度是「选区」与「整章」，**没有跟随高亮**。Tauri 版要做的「朗读时高亮跟随」是**净增需求**，不是移植。

**先给 WebView2 下 Web Speech API 的明确结论：**

**结论：`window.speechSynthesis` 在 WebView2 里「存在且有本地语音」，但「没有云端 Natural 语音、也不支持 SSML `<mark>`」，因此 foliate `tts.js` 依赖的逐词高亮在 WebView2 里不可用。**

依据：

1. **WebView2 官方确认**：MicrosoftEdge/WebView2Feedback issue #2660「window.speechSynthesis.getVoices() can't get Natural voices in webview2, but it is right in edge」。WebView2 团队回复原文：*"For WebView2 we have turned off some of the more expensive services, and I suspect that 'Natural Voices' may fall under that"* / *"I've confirmed this is a service that was disabled in WebView2 due to cost. We don't have plans to re-enable all of these voice services."* —— 即 **By Design，非 Bug，无重开计划**。WebView2 里只剩系统本地 SAPI 语音（如 `Microsoft Huihui / Yaoyao / Kangkang`）。
2. **UWP 的 0 语音是旧 bug，已修**：issue #3155「speechSynthesis.getVoices() returns 3 voices for Win32 but 0 voices for UWP」，2023-02-16 官方回复已修于 Runtime 111.0.1644.0 / 110.0.1587.41+。我们用的是 Win32 桌面应用，不受此影响。
3. **本机实测（真实 Edge，CDP 驱动）**：`window.speechSynthesis.getVoices().length === 321`（Edge 浏览器里）。WebView2 里会是少数几个本地语音——**具体数量需实测**（方法见下）。
4. **Chromium 不实现 SSML**：foliate `tts.js:81-84` 把 `<foliate-mark>` 转成 SSML `<mark name="...">`，靠 `utterance` 的 `mark` boundary 事件驱动 `TTS.setMark()`（tts.js:292-298）逐词高亮。但 Chromium 至今未实现 SSML（chromium bug 88072，StackOverflow #61862748 的结论是 *"SSML isn't yet implemented"*），Chromium 的 `boundary` 事件只给 `charIndex`/`charLength`，**不给 `mark` 名**。所以 foliate 的 `setMark` 高亮链路在 WebView2 里走不通。
5. foliate 上游（johnfactotum/foliate）**本身也不用 Web Speech**：其 `src/tts.js` 走 GTK 的 `speech-dispatcher`，README 明确「For text-to-speech support, install speech-dispatcher and output modules such as espeak-ng」。`foliate-js` 只是把「分段 + SSML + 高亮范围」这段逻辑抽出来，**语音合成引擎要宿主自己提供**。

**所以：Coqui 后端是唯一可靠方案。** 理由与具体路径：

- 我们已有完整的高质量链路：`kindle/tts.py:284-371` 的 `synth(text, voice)` 返回 `{bytes, sr, samples, duration, chunks, segments, voice, model, speaker, language}`，其中 **`segments` 是逐句的 `{text, start, end}` 时间轴**（tts.py:330-347）——这正好可以驱动「朗读时逐句高亮」，比 Web Speech 的逐词更粗但完全够用。
- `kb_core.py:590-615` 的 `tts.synth` 已把 WAV 落到 `tools/cache/tts/`，Rust 侧 `lib.rs:335-358` 注册了 `tts://` 只读协议，前端 `Tools.tsx:516` 已用 `http://tts.localhost/${name}` 播放。**协议层全部就绪，只需在阅读器里接上。**
- Coqui 的约束：模型首次下载 50–120 MB（`kindle/tts.py:14-15`），要求 Python 3.9–3.11（`requirements-tts.txt`），CPU 合成**首字延迟在秒级**。因此不适合「点一下立刻出声」，但适合「朗读整段/整章」。

**两条路的组合结论：**

| | Web Speech（系统语音） | Coqui（后端） |
|---|---|---|
| 延迟 | 即时 | 秒级（首字） |
| 音质 | 低（SAPI，无云端 Natural） | 高 |
| 逐词高亮 | 不可用（无 SSML mark） | 不可用（但有逐句 `segments` 时间轴） |
| 离线 | 是 | 是（模型下载后） |
| 依赖 | 无 | PyTorch（已列为可选依赖） |

→ **主路线走 Coqui（逐句高亮，用 `segments`）**；Web Speech 作为「Coqui 没装时的兜底」保留，只播不跟读。

**落点：**
- 新增 `app/src/pages/reader/useSpeak.ts`：`view.renderer.getContents()[0].doc` 取当前页正文 → `api.ttsSynth(text, voice)` → `<audio src="http://tts.localhost/...">` 播放 → 用 `synth.segments` 的时间轴在 `ontimeupdate` 里推进高亮。
- 高亮绘制复用 C 项的 `view.addAnnotation()` 通道。
- 「朗读当前段 / 朗读整页」两个粒度；段落边界用 foliate `tts.js:144-164` 的 `getBlocks()` 思路（`blockTags` 集合已在 tts.js:6-12），但我们只需正文文本，可以直接用 `doc.body.innerText` 按空行切。
- **需实测**（WebView2 语音清单）：用 CDP 起 `app.exe`（Tauri 需加 `--remote-debugging-port`，或用 `tauri dev` + `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS`），在 Console 里执行 `speechSynthesis.getVoices().map(v=>v.name+' | '+v.lang)`，看返回空数组还是几个本地语音。
- **需实测**（Coqui 首字延迟）：在 `app.exe` 里点一次段落朗读，用 `performance.now()` 卡 `ttsSynth` 到 `audio` 能播的间隔。

---

### 2.3 C. 高亮/标注增强 + 导出 —— 能做

**现状 API 事实：**

- `useMarks.ts:64-97` 的 `addNote()`：取 `doc.getSelection().getRangeAt(0)` → `v.getCFI(contents.index ?? 0, range)` → `api.addAnnotation(key, text, cfi, chapter)`。**只有纯文本 + CFI + 章节，没有颜色、没有类型。**
- 后端 `kindle/reader.py:720-742` 的 `add_annot()`：`id = sha1(f"{key}|{cfi}|{text}")[:12]`，字段 `{id, text, cfi, note, chapter, at}`；`text[:2000]`、`note[:2000]`。存储在 `bookshelf/annotations.json`（`ANNOT_PATH`，reader.py:44）。
- **`exporter.py` 的 `highlights_markdown/csv/json` 只吃「Kindle 导入的 clippings」**：`services.py:104-113` 的 `collect()` 里 `result["highlights"]` 来自 `clip_mod.parse_clippings(device.clippings)`，即 Kindle 设备上的 `My Clippings.txt`。用户自己产生的标注**完全不在导出链路里**。`exporter.py:11` 的 `TYPE_LABEL = {"highlight": "标注", "note": "笔记", "bookmark": "书签"}` 已经预留了 highlight/note 类型。

**foliate 侧的绘制能力（读源码 + 真实 `<foliate-view>` 实测确认）：**

- `view.addAnnotation(annotation, remove)`（view.js:355-385）：`annotation.value` 是 CFI 字符串；`resolveNavigation(value)` → `#getOverlayer(index)` → `overlayer.add(value, range, draw, opts)`；同时 emit `draw-annotation` 事件（view.js:380），**由宿主决定怎么画**。契约（view.js:376-381）：
  ```js
  const draw = (func, opts) => overlayer.add(value, range, func, opts)
  this.#emit('draw-annotation', { draw, annotation, doc, range })
  ```
- 上游 foliate 自己的画法（`reader.js:178-181`）：
  ```js
  this.view.addEventListener('draw-annotation', e => {
      const { draw, annotation } = e.detail
      draw(Overlayer.highlight, { color })
  })
  ```
- **`Overlayer` 导出的绘制器实测清单**（运行时 `Object.getOwnPropertyNames(Overlayer)` 过滤出 function）：
  ```
  ["underline", "strikethrough", "squiggly", "highlight", "outline", "copyImage"]
  ```
  ⚠️ **更正**：团长描述里的 `Overlayer.strikeout` **实际方法名是 `strikethrough`**（overlayer.js:129）。另团长未提到的 `squiggly`（波浪线，overlayer.js:152-179）也存在，共 5 种高亮样式可选。
- **多色高亮在 foliate 侧是原生支持的**：颜色由我们传给 draw 函数的 `opts.color` 决定。实测（真实 `<foliate-view>` + 自定义 `draw-annotation` 监听）：
  ```
  cfi: "epubcfi(/6/4!/4/8[id00002],/1:118,/1:119)"
  afterAdd: { children: 1 }          // 覆盖层新增 1 个图元
  gTag: "g"   gFill: "yellow"        // ← 我们传的 color 生效
  gOpacity: "var(--overlayer-highlight-opacity, .3)"
  gBlend:   "var(--overlayer-highlight-blend-mode, normal)"
  rectCount: 1
  overlayHasRedraw: true             // overlayer.redraw() 存在
  ```
  → **`Overlayer.highlight` 的 opacity 与 blend-mode 走 CSS 变量**，意味着「高亮透明度/混合模式」可以做成用户设置而不必改绘制代码（只需在 `buildStyle()` 里注入这两个变量）。
- `Overlayer.add` 内部会 `#splitRangeByParagraph(range)`（overlayer.js:26-46）——**按段落把一个 Range 拆成多段**，每段各自 `getClientRects()`。这是跨页高亮的关键。
- `Overlayer.redraw()`（overlayer.js:72-94）重算所有 rect。paginator 在 resize 时会调（paginator.js:379），**但改字号走 `setStyles` 不触发那条路** → 改字号后高亮可能错位，需实测并补 redraw（见 §4.3）。

**跨页 / 跨 section 高亮的可行性判断（核心问题）：**

1. **同 section 内跨「页」高亮：能做。** foliate 的 paginator 把一个 section 渲染成 **CSS 多列**（paginator.js:470-490 的 `grid-template-columns` + `column-count`），一个 section 的所有页面在**同一个 iframe、同一个 Document** 里。`Overlayer.add` 的 `getClientRects()` 会返回跨列的多个 rect，`#splitRangeByParagraph` 再按段落细分——**跨页高亮天然被覆盖层机制解决，不需要拼 CFI**。
2. **跨 section 选区：foliate 的 CFI 体系不支持单值表达。** EPUB CFI 的 range 是 `parent,start,end` 三段，`epubcfi.js:139-161` 的 `buildRange()` 注释明写 *"ranges across multiple documents are not allowed; handle local paths only"*。而 `view.getCFI(index, range)`（view.js:418-422）只接受**单个** index。所以跨 section 选区在 foliate 里根本没有对应 API。
   → **结论：跨 section 高亮应拆成「每 section 一条标注」的数组**，前端渲染时按 index 分别 addAnnotation。这是唯一可行的表达，存储上就是 `{cfi, color, note, chapter, sections:[...]}`。
3. **「选中一段文字」的高亮起点**：`useMarks.addNote` 现在的做法是「取 selection 文本 + 取 CFI」，**没有把 Range 交给 foliate 去画**。加上 `view.addAnnotation({value: cfi, color})` 即可在打开书时恢复高亮——但注意 view.js:355-385 的 `addAnnotation` 依赖 `#getOverlayer(index)`（overlayer 只在 section 被渲染时存在），所以**必须在 `create-overlay` 事件里重放**（上游 foliate reader.js:172-176 就是这么做的：`this.view.addEventListener('create-overlay', e => { ... this.view.addAnnotation(annotation) })`）。

**因此 C 项的技术路径要重新表述：**

> **渲染层已有、成本低；难点在持久化模型与跨 section range 拆分。**

具体分工：
- **渲染层（几乎不用写）**：foliate 已提供 `addAnnotation` + `Overlayer` 5 种绘制器 + 多色 `opts.color` + CSS 变量控制透明度/混合模式。我们只需写 5 行 `draw-annotation` 监听（照抄上游 `reader.js:178-181` 那一段）。
- **难点 1 · 持久化模型**：`kindle/reader.py:720-742` 的 `add_annot()` 现在只有 `{id, text, cfi, note, chapter, at}`，**没有颜色、没有样式、没有类型**。要加 `color`/`style` 字段，并保证：
  - 向后兼容 —— 旧的 `annotations.json` 记录读时用 `.get("color", "yellow")` 兜底；
  - id 幂等 —— 现在是 `sha1(f"{key}|{cfi}|{text}")[:12]`，**加了颜色后同一段文字用两种颜色会撞 id**。要么把 color 纳入哈希（则同段不同色是两条标注），要么改 id 生成规则（则旧 id 失效、书签列表对不上）。**推荐把 color 纳入哈希**，改动最小且语义正确（换颜色 = 新标注）。
- **难点 2 · 跨 section range 拆分**：foliate 的 `getCFI(index, range)` 只接受单个 index，`epubcfi.js:139-161` 的 `buildRange()` 注释明写 *"ranges across multiple documents are not allowed"*。用户在两个 section 之间拖选，浏览器层面其实**根本产生不了跨文档选区**（每个 section 是独立 iframe/独立 Document）——所以这个「难点」在实践中**不会发生**，但**存储模型要能表达「一条标注跨多个 section」**（例如用户先在 section 1 选一段、再在 section 2 选一段，期望是同一条标注的两段）。建议存 `{cfi, ..., sections: [{index, cfi}, ...]}`，单 section 时 `sections` 长度为 1。
- **难点 3 · 重放时机**：高亮必须在 `create-overlay` 事件里按 index 重放（因为 overlayer 随 section 渲染而创建/销毁）。实测确认这条路径有效：搜索后跳到有命中的 section，覆盖层立刻出现 95 个图元。

**高亮样式/颜色的存储方案：**

推荐 **「纯数据 + 样式枚举」，不存 HTML 片段**：
- 存 `{ cfi, color(枚举), style(枚举: highlight|underline|strikethrough|squiggly), note, chapter, text, at }`（枚举值与 `Overlayer` 的 5 个绘制器一一对应）。
- 理由：(a) 存 HTML 片段会有 XSS 风险，且 `exporter.py` 的 Markdown/CSV 导出需要纯文本；(b) `Overlayer` 的五种静态方法已经覆盖了样式需求，枚举 + 客户端映射即可；(c) 现有 `add_annot` 的 id 幂等机制可扩展（见上）。
- 颜色枚举建议 5–6 个固定色（黄/绿/蓝/粉/紫），避免自由取色导致对比度问题。透明度/混合模式做成**全局设置**（走 CSS 变量），不做成 per-annotation 字段。

**导出复用：** `exporter.build_export(kind, groups, words, device)`（exporter.py:173-201）已经支持 `highlights-md/csv/json/weread-txt/all`，**groups 的结构就是 `{title, author, items:[{type, text, page, location, added_at}]}`**。我们的本地标注可以映射成同一个结构：
- `type` → `"highlight"` 或 `"note"`（`exporter.py:11` 已有映射）；
- `text` → 标注文本；
- `location` → CFI（Kindle 那边是页码，我们用 CFI，更精确）；
- `page` → 留空；
- `added_at` → `at` 时间戳。
→ **新增 `svc.export_annotations()`，内部构造 groups 后直接调 `exp_mod.build_export()`，导出器零改动。**

**落点：**
- `kb_core.py`：新增 `@method("annotation.add")` 的 `color`/`style` 参数（改 `m_annotation_add` 转发），或新增 `@method("annotation.update")`。
- `kindle/reader.py:720` 的 `add_annot()` 加 `color`/`style` 字段，并把 color 纳入 id 哈希（保持旧文件兼容：读时 `.get("color","yellow")`）。
- 新增 `@method("annotation.export")` → `svc.export_annotations(kind)` → `exporter.build_export()` → 返回文本，由 Rust 侧落到 `export/` 目录（复用 `export.books` 的模式）。
- 前端：`useMarks.ts` 增加 `addHighlight(color, style)`；新增 `ReaderHighlights.tsx` 面板；`Reader.tsx` 里在 `useReaderRuntime` 的 `onDoc` 之外，**新增一个 `draw-annotation` 监听**（画法）+ 一个 **`create-overlay` 监听**（重放当前 section 的高亮）。
- Rust 白名单：`lib.rs:24-61` 的 `METHODS` 表加 `("annotation.export", 60)`。

---

### 2.4 D. Book Map / 页面缩略图 —— 有条件能做（先做密度条）

**能拿到什么（读源码确认）：**

- `view.renderer.getContents()`（paginator.js:1127-1134）返回**只有一个元素**的数组：`{ index, overlayer, doc }` —— 它只给**当前渲染的那一个 section**，不是全书、也不是逐页。**因此无法用它做「每页的缩略图」。**
- `view.renderer.pages`（paginator.js:808-810）= `Math.round(viewSize / size)`，是当前 section 的页数。
- `relocate` 事件 detail（paginator.js:995-1004）= `{ reason, range, index, fraction, size }`；`fraction` 是页级位置，`size` 是 `1/(pages-2)`。`view.getProgressOf(index, range)`（view.js:481-485）返回 `{ tocItem, pageItem }`——**能拿到「当前页属于哪个 TOC 项」**。
- `view.getSectionFractions()`（view.js:477-480）返回全书的 section 分界比例数组。
- `view.book.toc` 是现成的章节树（前端 `useToc.ts` 已在用）。
- 章节权重：`SectionProgress`（progress.js:58-113）用 `section.size`（字节数）算比例。

**结论一：章节密度条能做，零依赖。** 数据全部现成：`book.soc.toc` + `view.getSectionFractions()` + `relocate` 的 `fraction`，画一条竖条，hover 显示章节名，点击 `view.goToFraction(fraction)`。这与 Tk 版的 `viewmix.py:105-130` `_draw_mini_map`（按 `blocks` 密度画矩形、点击跳章）**思路一致**，但前端能额外拿到真实页级 `fraction`，精度更高。

**结论二：真·页面缩略图在当前技术栈下不可行（或代价极高）。**

- **Tauri 2 没有 webview 截图 API。** 查 `~/.cargo/registry/src/*/tauri-2.12.7/src/webview/mod.rs`，公开方法里只有 `print()`（打印），**没有 `capture` / `screenshot` / `to_image`**；`wry-0.57.3` 里也搜不到 `capture`/`screenshot`。→ 无法从 Rust 侧截 webview。
- 前端侧：`html2canvas` 之类库**对 `<iframe>` 内的文档无效**（跨文档绘制被同源策略与 canvas 语义双重限制），且 foliate 的正文就在 iframe 里（paginator.js:664-668 `this.#view.element` 里挂 iframe）。
- 唯一可行路径是**外部 CDP 截图**（像 `_test/reader-e2e.js` 那样起 `--remote-debugging-port` 再 `Page.captureScreenshot`），但那是**测试设施**，不能作为产品功能；且要逐页滚动 + 逐页截图，500 页的书 = 500 次截图，分钟级。
- 另有一条「伪缩略图」路线：用 `Overlayer`/DOM 摘要在 canvas 上画文字块示意——这其实就是密度条，只是画成缩略图形状，边际价值有限。

**推荐路径：** 先交付**章节密度条 + 页级刻度**（`relocate.fraction` 已有），把真缩略图列为「有条件再做」，等有稳定的 webview 截图能力或接受外部进程方案时再上。密度条对读者的实际价值（快速定位章节、看清全书结构）已达 KOReader 迷你地图的 80%。

**落点：**
- 新增 `app/src/pages/reader/useBookMap.ts`：监听 `view.addEventListener("relocate", ...)` 拿 `detail.fraction` + `detail.tocItem`；用 `view.getSectionFractions()` 与 `view.book.toc` 画条。
- 新增 `app/src/pages/reader/BookMap.tsx`：渲染在阅读器右侧（与 `reader-panel` 同列）。
- 跳转：`view.goToFraction(fraction)`（view.js:458-461）。

---

### 2.5 E. 插件 UI 与局域网同步 UI —— 能做（后端齐备，只差接线）

**后端已有（读源码确认）：**

- 插件：`desktop/plugins.py`（255 行）——`discover()`（扫 `<data>/plugins/<id>/manifest.json`）、`all_plugins()`（内置 + 用户）、`set_enabled()`（写 `enabled.json`）、`bootstrap()`（幂等 + 失败隔离 + 返回 `{applied, failed, skipped}`）。四个扩展点 `KINDS = ("theme", "booksource", "dictionary", "format")`，分派在 `_APPLY`（plugins.py:215-216）。
- 服务层：`desktop/services.py:710-727` —— `plugins_dir()` / `plugins_list()` / `plugin_set_enabled()` / `plugins_reload()`（= `plugins.bootstrap()`）。
- 局域网同步：`desktop/lansync.py`（302 行）——`SyncServer`（`start()` 绑 `0.0.0.0`、`stop()` 立即释放端口、UDP 45800 发现）、`probe()` / `pull()` / `push()` / `sync_once()` / `discover()`；`merge_progress()` 按 `at` 逐本取新（LWW，同秒本地优先）。
- 服务层：`desktop/services.py:736-774` —— `lansync_state()` / `lansync_start(pin)` / `lansync_stop()` / `lansync_probe()` / `lansync_sync()` / `lansync_discover()`。**`_LANSYNC` 是模块级全局，默认 `None` → `lansync_state()` 返回 `{"running": False, ...}` → 默认不监听，符合定位。**

**Tk 侧可复用的 UI 结构落点（已精确定位到文件 + 函数 + 复用组件）：**

团长初步定位到的 `desktop/ui/pages/` 下页面是对的，但**这两个能力都不在 `pages/` 的独立页面里** —— 它们是 **`GuideSection` 的两个弹窗方法**，宿主页面是 `desktop/ui/pages/guide.py` 的 `GuideSection`（`guide.py:36`，`key/title/subtitle = "guide"/"使用说明"/"QUICK GUIDE"`）。入口按钮在 `GuideSection.build()`（guide.py:75-85）的按钮循环里：

```python
for key, command, side_pad in (
    ("guide.btn.check",   lambda: self.app.check_updates(silent=False), 0),
    ("guide.btn.plugins", self._open_plugins, 8),      # ← guide.py:77
    ("guide.btn.lansync", self._open_lansync, 8),      # ← guide.py:78
    ("guide.btn.scale",   self._open_scale, 8),
    ("guide.btn.data",    lambda: svc.open_path(svc.DATA_DIR), 8),
):
```

**① 插件管理 —— `desktop/ui/pages/guide.py:117-161` 的 `_open_plugins()`**

| 元素 | Tk 实现 | 可复用的结构 |
|---|---|---|
| 弹窗容器 | `Dialog(self.app, i18n.t("guide.plugins.title"), 680, 440, min_width=520, min_height=320)` | 标题栏 + 顶部说明行 + 表格 + 底部按钮组 |
| 顶部说明 | `win.note(i18n.t("guide.plugins.note"), pady=(14, 6))` | 「插件目录路径 · 改动需重启生效」的提示行 |
| 表格 | `make_tree(win, [名称, 扩展点, 版本, 状态, 说明], [170, 92, 56, 62, 250], selectmode="browse", height=12)` | **5 列表格**（iid 用插件 id）；对应前端一个 `<table>`/列表 |
| 填充 | `refresh()` 遍历 `svc.plugins_list()`，`state = p["error"] or (启用/停用)` | 状态列 = `error` 优先，否则启用态 |
| 行标识 | `tv.insert("", "end", iid=p["id"], ...)` | **用插件 id 做行 key**（前端用 `key`） |
| 内置项只读 | `toggle()` 里 `if pid.startswith("builtin."): showinfo(...)` | 前端：内置项的开关禁用 + tooltip「内置项随程序提供，不能停用」 |
| 启用/停用 | `svc.plugin_set_enabled(pid, enable)` → 失败 `showerror("保存失败", "无法写入插件状态文件。")` | 启停 toggle + 失败 toast |
| 底部按钮 | `启用` / `停用` / `打开插件目录`（`svc.open_path(svc.plugins_dir())`）/ `关闭` | 「打开插件目录」需一个能开本地目录的 Tauri 命令（现无，需新增） |

**② 局域网同步 —— `desktop/ui/pages/guide.py:163-267` 的 `_open_lansync()`**

| 元素 | Tk 实现 | 可复用的结构 |
|---|---|---|
| 弹窗容器 | `Dialog(self.app, i18n.t("guide.sync.title"), 560, 430, min_width=460, min_height=360)` | 同上 |
| 顶部说明 | `win.note(i18n.t("guide.sync.note"))` | 「默认关闭：只有点『开启服务』后才会监听局域网，程序退出即停止」——**这段文案直接就是产品承诺，前端应保留** |
| 状态行 | `status = tk.StringVar(...)` + `Label`，`refresh()` 读 `svc.lansync_state()`，`running` 时拼 `http://{ip}:{port}` 列表 | **状态 + 地址展示区**；`addresses` 是 `lansync.local_ips()` 的数组 |
| PIN 输入 | `tk.Entry(pin_row, textvariable=pin_var, show="*", width=18)` | 密码框；`pin_protected` 为真时显示「PIN 保护」标记 |
| 对端地址 | `tk.Entry(peer_row, textvariable=peer_var, width=34)`，初值 `"http://"` | 文本框 + 前置校验 `url.startswith("http://")`（guide.py:205-207） |
| 输出提示行 | `out = tk.StringVar()` + `Label(wraplength=520)` | 一行状态反馈（发现结果 / 连不上 / 同步完成） |
| 按钮组 1 | `开启服务`（`do_start` → `svc.lansync_start(pin)` → 提示「已开启，端口 N；把上面的地址告诉另一台设备」）/ `停止服务`（提示「服务已停止，端口已释放」）/ `立即同步`（`do_sync` → 提示「同步完成：远端更新 N 本，共 M 本」） | 三个主动作 |
| 按钮组 2 | `发现对端`（`do_discover` → `svc.lansync_discover()` → 填入 peer_var，提示「发现：…」/「没发现对端…」）/ `测试连接`（`do_probe` → `svc.lansync_probe(url, pin)` → 「已连接：设备名」）/ `关闭` | 两个辅助动作 |

**复用的通用组件**（`desktop/ui/components.py`）：`Dialog`（class，components.py:17）、`make_tree`（153）、`clear_tree`（178）、`set_tree`（183）、`fit_columns`（205）、`note`（84）。
**文案全部已存在**：`desktop/i18n.py:118-146` 的 `guide.btn.plugins` / `guide.plugins.*`（col.name/kind/version/state/desc、on/off/open、builtin、builtin_tip、save_fail）与 `guide.btn.lansync` / `guide.sync.*`（title/note/status_off/status_on/pin/peer/start/stop/sync/discover/probe/pin_tag/stopped/discovering/no_peer/found/bad_url/unknown），中英双语齐全 —— **前端可直接沿用这些 key 的文案，不需要重新翻译。**

**Tauri 侧最短路径（三处接线）：**

1. **`kb_core.py` 加 `@method`（当前一个都没有）**：
   - `@method("plugin.list")` → `svc.plugins_list()`
   - `@method("plugin.enable")` → `svc.plugin_set_enabled(id, enabled)`
   - `@method("plugin.reload")` → `svc.plugins_reload()`
   - `@method("lansync.state")` → `svc.lansync_state()`
   - `@method("lansync.start")` → `svc.lansync_start(pin)`
   - `@method("lansync.stop")` → `svc.lansync_stop()`
   - `@method("lansync.discover")` → `svc.lansync_discover()`
   - `@method("lansync.probe")` → `svc.lansync_probe(url, pin)`
   - `@method("lansync.sync")` → `svc.lansync_sync(url, pin)`
2. **`app/src-tauri/src/lib.rs:24-61` 的 `METHODS` 白名单加对应条目**（未登记的方法一律 `method not allowed`）。注意 `lansync.start` 会起监听，给 20 s 足够；`lansync.sync` 走网络，给 30 s。**`lansync.discover` 要给 ≥ 5 s** —— `lansync.discover()` 的 UDP 广播超时是 2.0 s（lansync.py:279），而它跑在 sidecar 的**单线程主循环**里（见 §4.1.1 硬约束），期间其他请求全部排队。
3. **`app/src/lib/core.ts` 加 `api.*` 封装** → 新增前端页面。建议放在 `Panels.tsx` 的 `Guide` 区（`App.tsx` 的 `NAV_GROUPS` 里已有 `guide` 路由），插件表格与同步面板作为 `Guide` 的两个折叠区，**结构一一对应 Tk 的两个弹窗**。
4. **额外一条**：「打开插件目录」在 Tk 是 `svc.open_path()`（走 `os.startfile`）。Tauri 侧没有等价命令，需要在 `lib.rs` 加一个 `open_path(path)` 命令 + `tauri-plugin-opener`（**已在 Cargo.toml 里，`opener:default` 权限也已在 capabilities/default.json 里**）→ 用 `opener` 插件打开目录即可，**不需要新依赖**。

**必须补的一个坑（否则插件面板是空的）：** ✅ **已修复（2026-12-01，随本次对标一并落地）**

`kb_core.py:892-895` 的 `main()` 里原本只调了 `svc.ensure_dirs()`，**没有 `svc.plugins_reload()`**。Tk 版是在 `desktop/ui/shell.py:69-73` 里 bootstrap 的。sidecar 不 bootstrap → 用户插件永远不生效。

**已修**：`kb_core.py` 的 `main()` 启动段现补一次 `plugins.bootstrap()`（幂等，`plugins.py:229-255` 保证重复调用安全、失败隔离），并用 `try/except` 包住——插件失败只打印 traceback，不拖垮 sidecar 启动。
→ 因此 E 项的**插件 UI 现在只剩前端面板 + 接线**这一件事，后端「插件不生效」的前置坑已清。

**另修一处依赖声明缺失**：`pypdf` 是 PDF 文本层抽取的硬依赖（`kindle/reader.py:574` `from pypdf import PdfReader`），但**从未写进 `requirements.txt`**（该文件当时只声明 `opencc-python-reimplemented` + `ttkbootstrap`）。已在本次一并补入 `requirements.txt`（标注 BSD-3-Clause、纯 Python 无需编译器）。**在没装 pypdf 的机器上，PDF 打开会直接报「缺 pypdf 组件」** —— 这是一处会让新装环境用户直接踩到的坑。

**「默认不监听、用户主动开启」的 UI 与自检设计：**

- 开关状态**必须以 `lansync.state` 返回的 `running` 为准**，不能在前端另存一份（sidecar 重启后前端记忆会撒谎）。
- 「开启服务」按钮 → `lansync.start(pin)`；成功后把返回的 `port` + `addresses`（`lansync.local_ips()`，lansync.py:94-111）拼成 `http://IP:port` **显示给用户手动抄给对方**（Tk 版就是这样，guide.py:198-201）。
- **自检逻辑**：`lansync.state` 的 `running == true` 时，再调一次 `lansync.probe("http://127.0.0.1:{port}")`——`/health` 端点返回 `{ok, device, port}`（lansync.py:158-160），能确认「端口真的在监听且服务健康」，而不只是「我们以为开了」。
- **安全提示**：`lansync` 是明文 HTTP（可选 `X-PIN` + `hmac.compare_digest` 校验，lansync.py:151-154）。UI 上必须显式说明「仅在可信局域网使用」，并提示 PIN 的作用。
- **停止**：`lansync.stop()` 立即 `shutdown()` + `server_close()` 释放端口（lansync.py:231-237）。
- **注意 sidecar 生命周期**：Rust 侧 `sidecar.rs:144-149` 的 `Drop` 会 `child.kill()`，进程退出端口自动释放 —— 满足「程序退出即停」。

**插件 UI 的一处不一致（需注意）：** `plugins.py:178-186` 的 `_apply_theme` 调 `theme_mod.register_theme()`，写进 `desktop/theme.py` 的 `READER_THEMES`/`THEME_PRESETS`；但**前端 Tauri 端完全不读 `desktop/theme.py`**——前端的阅读主题在 `app/src/pages/reader/readerPrefs.ts:37-46` 自己定义 `READER_THEMES`（paper/sepia/night/green/gray）。所以 **theme 类插件在 Tauri 端注册了也不会影响前端外观**。
→ 要么给 theme 插件加一条「前端从后端拉主题」的通路（新增 `@method("theme.list")` → 前端 `readerPrefs` 合并），要么在插件面板上把 theme 类标注为「Tk 版生效」。这是 E 项里唯一需要额外设计的点。

---

### 2.6 F. 扫描版 PDF —— 不建议做（短期），只做检测 + 降级

**现状（读源码确认）：**

`kindle/reader.py:566-604` 的 `_pdf_to_epub()`：用 `pypdf` 的 `page.extract_text()` 逐页抽文本，按空行切段，**按页分章**打包成 EPUB。取不到任何文本时：
```python
if not chapters:
    return {"ok": False, "error": "PDF 没有可提取的文字（可能是扫描版，暂不支持 OCR）"}
```
注释里已明写设计意图：*"扫描版（无文本层）会明确提示，不做 OCR（离线环境不引入 OCR 依赖）"*。

**依赖现状（实测）：**
- `pypdf` **在 `.venv` 里已装（7.2.0）但未写进 `requirements.txt`** —— 这是个既存的打包缺口，顺手补上。
- `pypdf` 无渲染能力：`dir(page)` 里只有 `images`/`inline_images`/`_content_stream_images`，**没有 `to_image` / `render`**。实测本机 `深入理解Linux内核第3版.pdf`（959 页）：`extract_text()` 每页约 2000 字符（有文本层），`page.images` 返回 864 个（这是该 PDF 内嵌的零散图片对象，不是页面位图）。
- `.venv` 里**没有** `pytesseract` / `easyocr` / `paddleocr` / `onnxruntime` / `cv2` / `fitz` / `pdfminer`。

**OCR 可行路径的三条路，都不轻：**

1. **Windows 内置 OCR（`Windows.Media.Ocr`）** —— 最有希望的一条，因为零模型下载、零外部二进制、系统集成。
   - 实测本机 PowerShell：`[Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages` 返回 **1 个：`zh-Hans-CN`（简体中文(中国大陆)）**，且 `[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]` 类型**可以加载**。
   - 但**从 Python 调用没有可用绑定**：`pip index versions winrt` 与 `winsdk` 均返回 *No matching distribution found*（网络超时后重试仍失败）。`winsdk` 实际有 `winsdk-1.0.0b10-cp311` 的 wheel（下载时能看到 metadata 与 12 MB 包体），但**下载在本机网络下反复超时**，且它是 beta 版。
   - 变通：PowerShell 子进程调 WinRT OCR —— 但 PowerShell 调 WinRT 异步 API 需要 `AsTask` 反射桥接，代码量大且脆。
2. **Tesseract（`pytesseract`）** —— `pytesseract` 只是 Python 壳，**真正的 OCR 引擎是外部二进制**，用户得自己装 Tesseract + 中文语言包（`chi_sim.traineddata`）。离线包体积可观。违背「零外部二进制」的产品假设。
3. **云 OCR** —— 违背项目「完全在本机运行、不连任何云服务」的定位（`desktop/ui/pages/guide.py:39` 明写）。

**重排（裁边 + 分栏识别）呢？** KOReader 用 k2pdfopt 做扫描件重排。k2pdfopt 是**外部 C++ 二进制**（Windows 有官方构建），且**没有 Python 绑定**。纯 Python 近似（检测页边距 → 裁剪 → 双栏判定 → 重排）需要自己实现版面分析，效果远不如 k2pdfopt，且工作量与 OCR 本身相当。**结论：桌面端短期不该碰重排。**

**明确取舍结论：**

- **短期不做扫描版 PDF 的 OCR 与重排。** 理由：(a) OCR 至少需要「渲染器（pypdfium2 或 pymupdf）+ OCR 引擎」两个新依赖，且 OCR 引擎那条路要么外部二进制、要么不可用的 beta WinRT 绑定；(b) 重排还需第三个外部二进制；(c) 与项目「零外部依赖、离线、纯本机」的定位冲突；(d) 收益是长尾场景。
- **要做的只有一件事：把降级路径做对。** 现在的错误文案是「可能是扫描版，暂不支持 OCR」——用户拿到的信息不足以行动。改成**可执行的引导**：
  1. **自动检测**：`book.ensure` 阶段就判定「无文本层」（`_pdf_to_epub` 已有这个判定点），返回结构化错误 `{ code: "pdf_no_text_layer", pages: n, suggest: [...] }` 而不是纯文本 error。
  2. **前端给三条出路**（按推荐顺序）：
     - 「用系统自带 OCR 预处理后再导入」—— 引导用户用 Windows 11 内置的「截图工具 → 文本提取」/ OneNote / Adobe Acrobat，或直接在资源管理器里对 PDF 用「打印 → Microsoft Print to PDF」再走我们的 TXT 通道；
     - 「用 Kindle 设备侧的 OCR」—— 部分 Kindle 固件自带 OCR；
     - 「联系书源方索取 EPUB 版」—— 最省事，通常公版书都有 EPUB。
  3. **不要偷偷降级成图片翻页**（把 PDF 页渲染成图塞进 CBZ/EPUB）：那会让用户以为能读能搜，实际只有图，搜索/朗读/标注全废——比明确报错更糟。

**落点：**
- `kindle/reader.py:596` 的错误返回改为结构化：`{"ok": False, "code": "pdf_no_text_layer", "error": "...", "pages": n, "suggest": [...]}`。
- `kb_core.py` 的 `book.ensure`（kb_core.py:273）把 `code` 透传。
- 前端 `useReaderRuntime.ts:77` 的 `if (!pre.ok) throw new Error(pre.error || "转换失败")` 处，识别 `code === "pdf_no_text_layer"` 时渲染专门的引导卡片。
- 顺手把 `pypdf` 加进 `requirements.txt`（当前缺失）。

---

## 三、依赖影响评估

### 3.1 若采纳各建议会引入的新依赖

| 项 | 新依赖 | 体积/成本 | 维护成本 |
|---|---|---|---|
| A 搜索 | **无** | foliate `search.js` 已在 `node_modules`；实测 `vite build` 已自动切出 `dist/assets/search-*.js`（2.30 kB / gzip 1.06 kB），按需 `import()` 加载 | 零。升级 foliate 时留意 `search.js` API 变化（`searchMatcher` 签名） |
| B TTS | **无**（Coqui 已在 `requirements-tts.txt`，可选） | 模型 50–120 MB 首次下载；要求 Python 3.9–3.11 | 中。Coqui 0.22.0 已钉版；`kindle/tts.py:240-257` 已有 `torch.load(weights_only=False)` 补丁适配 PyTorch 2.6+ |
| C 高亮 | **无** | `Overlayer` 的 5 种绘制器（highlight/underline/strikethrough/squiggly/outline）已在 foliate-js 内，多色由 `opts.color` 决定 | 零。后端 `annotations.json` 结构扩展需保持向后兼容；id 哈希要纳入 color |
| D 密度条 | **无** | 纯前端计算 | 零 |
| D 缩略图 | **需评估**：`html2canvas`（对 iframe 无效，实为无效方案）或外部 CDP 截图进程 | — | 高，且当前无可靠路径 → 建议不做 |
| E 插件/同步 | **无** | 后端全齐，只差 `@method` + 白名单 + 前端。「打开插件目录」用已在依赖里的 `tauri-plugin-opener`（`opener:default` 权限已在 capabilities） | 零 |
| F OCR | `pypdfium2`（渲染，4.2 MB wheel，纯 wheel 自带 pdfium）+ OCR 引擎（`pytesseract`+外部 Tesseract，或 `rapidocr-onnxruntime`+模型） | 两个依赖，且 OCR 引擎那条路要外部二进制或模型下载 | 高。**建议不采纳** |

### 3.2 「零新依赖可实现」的替代路径

- **A**：完全零依赖。前端 `view.search()` + `view.getCFI()` + `view.select()`，后端 `annotation.add` 复用现有接口存 CFI。
- **B**：完全零依赖。`api.ttsSynth()`（已注册）+ `tts://` 协议（已注册）+ `<audio>` 播放。逐句高亮用 `synth.segments` 的时间轴。
- **C**：完全零依赖。`Overlayer` 的 5 种绘制器 + `view.addAnnotation()` + `create-overlay` 重放；导出复用 `exporter.build_export()`。
- **D（密度条版）**：完全零依赖。`view.getSectionFractions()` + `view.book.toc` + `relocate` 事件。
- **E**：完全零依赖。`desktop/plugins.py` 与 `desktop/lansync.py` 已实现，只需 `@method` 接线。
- **F（降级版）**：完全零依赖。结构化错误码 + 前端引导卡片。**顺带补 `requirements.txt` 里缺失的 `pypdf`（已装在 venv 但没声明）。**

**结论：A/B/C/D（密度条）/E/F（降级）六项全部可以零新依赖落地。** 唯一需要新依赖的是 D 的真缩略图与 F 的完整 OCR，两者都建议不做。

---

## 四、实施风险清单

### 4.1 跨进程 JSON-RPC 的延迟与体积

- 协议：`kb_core.py:4-8` 定义 stdin/stdout **每行一个 JSON**；Rust 侧 `sidecar.rs:63` 用 `BufReader::lines()` 逐行读，`sidecar.rs:117-140` 按 `id` 匹配 + 超时。
- **体积**：实测 1000 条搜索结果 JSON ≈ **195 KB**（每条含 `cfi`(~40 B) + `excerpt`(~150 B)）。走 sidecar 单次 195 KB 的往返在 JSON Lines 下不会截断（`json.dumps` 保证单行），但会挤占 `stdout` 管道缓冲、且 Rust 侧一次性 `serde_json::from_str` 整行解析会瞬时占内存。
  → **搜索必须留在前端**（前端本来就有全文数据）。后端只接收「用户点了某条结果 → 记一次搜索历史」这种小负载。
- **超时语义**：`sidecar.rs:131-140` 超时返回 `TIMEOUT: {method}`；前端 `core.ts:33-47` 的 `CoreError` 已把它归类为 `kind: "timeout"`，UI 可据此提示。
- **sidecar 挂掉的降级**：`sidecar.rs:95-100` 读线程退出时唤醒所有等待者返回「sidecar 已退出」；`core.ts:39` 归为 `kind: "core-down"`。

#### 4.1.1 【硬约束】sidecar 是单线程串行的

**`kb_core.py:896` 的 `for line in sys.stdin:` 是单条 JSON Lines 主循环，没有线程池、没有并发。循环体内直接 `result = fn(params)`（kb_core.py:909）同步执行完才读下一行。**

由此推出的硬约束（**所有涉及后端重活的设计都必须遵守**）：

1. **任何一个慢方法会让整个 sidecar 不响应**——不只是那个方法超时，而是**排在它后面的所有请求（包括 `progress.set` 进度保存、`book.meta` 等轻量调用）全部排队等待**。这期间前端的所有 sidecar 调用都会挂住。
2. **因此耗时方法的 Rust 侧超时必须给足**，否则超时后 sidecar 仍在跑那个方法，后续请求继续被堵。现有做法：`free.search` 90 s、`classics.build`/`deliver.run`/`export.books`/`tts.synth`/`migrate.run` 240 s（`lib.rs:46-51`）。
3. **新增方法的超时预估**：
   - `lansync.state` / `plugin.list` / `lansync.start` / `lansync.stop` → 20 s 足够（`start()` 只是起 `ThreadingHTTPServer`，socket bind + listen 是毫秒级）。
   - `lansync.discover` → **≥ 5 s**。`lansync.discover()` 的 UDP 广播超时是 2.0 s（lansync.py:279 `timeout=2.0`），且它**跑在 sidecar 主循环里** → 这 2 秒内其他请求全排队。
   - `lansync.probe` → **≥ 5 s**（`urllib` timeout=3.0，lansync.py:241-248）。
   - `lansync.sync` → **≥ 10 s**（`sync_once` = pull + push 两次 HTTP，各 3 s，lansync.py:266-276）。
4. **一个反直觉但重要的例外**：`lansync.start()` 起的 `ThreadingHTTPServer` 是**独立守护线程**（lansync.py:197-202，`daemon_threads = True`），**不占 sidecar 主循环**。所以「开着同步服务」本身不会拖慢 sidecar；真正会堵的是 `discover`/`probe`/`sync` 这三个**主动发 HTTP 请求**的方法。
5. **`SyncServer` 实例存在 `desktop/services.py:733` 的模块级全局 `_LANSYNC` 里**，sidecar 重启后丢失 —— 这正好符合「程序退出即停」的设计（Rust 侧 `sidecar.rs:144-149` 的 `Drop` 会 `child.kill()`）。
6. **推论：不要在后端做「全书搜索」「大书索引」这类重活。** 见 §4.4 与 §2.1.1 的方案对比 —— 搜索放前端既避开体积问题，也避开单线程阻塞。

### 4.2 定位串两套体系混存（已在库内发生）

**实测数据**：`bookshelf/progress.json` 共 20 条记录 —— **13 条 `epubcfi(/6/6!/4/2781:0)`（Tauri 写的 CFI）+ 7 条 `kb:OEBPS/chap0001.xhtml:0:0`（Tk 写的，`desktop/epubdoc.py:159-160` 的 `locator()` 产物）**。同一文件两套串并存。

- **产生点**：CFI ← Tauri 端 `useMarks.ts:80` / `useReaderRuntime.ts:151` 的 `view.getCFI(...)`；kb: ← Tk 端 `desktop/ui/pages/reader.py:777` 的 `ch.locator(pi, 0)`。
- **消费点**：CFI ← `view.goTo(cfi)` / `view.select(cfi)`（foliate 只认这个）；kb: ← `kb_core.py:227` 的 `progress.resolve` → `desktop/epubdoc.py:409-420` 的 `locate()`。
- **已有的单向迁移**：`useReaderRuntime.ts:110-111` 用 `isModernCfi`（`core.ts:165`，判 `startsWith("epubcfi(")`）+ `structureChanged` 判定；kb: 走 `api.resolve` 做精确片段匹配（`lib/cfi.ts:54-73` 的 `rangeFromSnippet`），失败降级到百分比定位（`useReaderRuntime.ts:121-128`）。
- **决策（团长已拍板，本报告采纳并据此设计）**：
  1. **Tauri 搜索命中用 CFI** —— 与进度/书签/笔记同体系。
  2. **Tk 保留 kb: 不迁移** —— 迁移是单向的、只做尽力而为的精确匹配，不需要为 Tk 反向投入。
  3. **Tauri 新增功能一律不产生 kb: 串** —— 这直接决定了 §2.1.1 的首选是前端 foliate（产 CFI），而**不是** `epubdoc.search`（产 kb:）。
- **因此 `epubdoc.search` 与 `booksearch` 两条后端路线在 Tauri 版都不采用**（后者还额外覆盖不到直读 MOBI，见 §2.1.1）。

### 4.3 iframe 渲染模型的限制

- foliate 的正文在 **iframe** 里：paginator.js:664-668 每个 section 一个 `View`，内部挂 iframe。**iframe 内的 `keydown`/`wheel` 不冒泡到主文档**——项目已在 `usePageTurn.ts:1-5` 踩过这个坑并用 `WeakSet` 逐 doc 绑定。**新增的搜索快捷键（Ctrl+F）、朗读快捷键必须同样处理。**
- `renderer.getContents()` **只有当前 section**（paginator.js:1127-1134）→ 跨 section 的批处理（如「给全书所有匹配加高亮」）必须逐 section 触发 `create-overlay` 重放，不能一次拿全部。
- `doc.body` 的 XHTML 命名空间陷阱（§2.1 第 3 点）：foliate 已在 `epub.js:816-821` 兜底，但**我们自己的代码若写 `doc.body.…` 需先判空**——`useReaderPrefs.ts:27-28` 已经这么做了（`if (!doc?.body) return`），照此办理。
- **DOM 结构双份**：`createDocument()`（epub.js:1033）与渲染路径（epub.js:813-858，序列化后 blob URL）产出的 DOM **不完全相同**（资源属性被改写）。CFI 的 `id` 断言稳，纯索引路径的偏移一致性**需实测**（方法见 §2.1 末尾）。
- `Overlayer` 依赖 `getClientRects()`（overlayer.js:53-60）→ **窗口 resize / 字号变化后必须 `overlayer.redraw()`**（overlayer.js:72-94）。paginator 在 resize 时会调 `this.#overlayer.redraw()`（paginator.js:379），但**字号变化是 `setStyles` 触发的，不走那条路** → 改字号后高亮可能错位，需实测并补 `redraw()`。
- **搜索命中的高亮是「跳到该 section 时才画」**（实测，§2.1.3）：因为 `addAnnotation` 依赖 `#getOverlayer(index)`，而 overlayer 随 section 渲染创建。→ UI 上要接受「搜索完当前页不高亮别的章，翻过去才亮」。

### 4.4 大文件内存占用

- 搜索：foliate 一次只驻留**一个 section** 的 Document（`#searchBook` 逐个 `createDocument()`）。实测 3 section / 98 KB 全书搜索后 JS heap 约 **12 MB**。大书（500 section）逐个 create + 逐个丢弃，理论上是常数级驻留，但 **`#searchResults` Map 会累积全部命中的 CFI 串**（view.js:540/546）——1 万条命中 ≈ 1 MB 字符串，可接受但要设上限。
- `view.search()` 会为每个命中调 `this.addAnnotation(item)`（view.js:547/557），而 `addAnnotation` 内部 `await this.resolveNavigation(cfi)`（view.js:359）→ 每条命中一次 CFI 解析 + 一次 overlay 绘制。**1 万条命中会显著卡顿** → 必须限制搜索深度或做结果分页。
- 后端 `desktop/epubdoc.py` 的 `EpubDocument` 是**全书常驻内存**（epubdoc.py:176-186 把所有章节 blocks 读进内存），`_DOC_CACHE` 最多留 4 本（kb_core.py:192-193）。**这决定了后端搜索不适合做「大书全文索引」。**
- `kindle/booksearch.py` 的索引也有闸门（`_MAX_CHAPTERS=2000`、`_MAX_TEXT_BYTES=20MB`、`_MAX_INDEX_BYTES=64MB`，booksearch.py:24-27）+ LRU 3 本（`_INDEX_KEEP=3`）—— 即便走后端索引路线，**超大书仍会被截断**（`truncated` 标记）。
- MOBI 直读：`mobi.js` 的 `sections` 有 `size`（字节数），`createDocument()` 每次重新解析 → 全书搜索 = 全书解析成本。**MOBI 大书的搜索耗时需实测**（本仓库无大 MOBI 样本）。

### 4.5 Windows 特有坑

- **`PYTHONIOENCODING` / UTF-8**：kb_core.py:64-66 显式 reconfigure stdin/stdout/stderr 为 UTF-8。**新增方法返回中文必须走 `ensure_ascii=False`**（kb_core.py:888 已是）。
- **`\\?\` 长路径前缀**：kb_core.py:48-49 剥前缀，否则 `key_for()` 算出不同 key、进度全丢。新增方法若涉及路径，注意同一坑。
- **WebView2 的 Web Speech 缺 Natural 语音**（§2.2），是「按设计」而非 bug，**不要指望升级 Runtime 能解决**。
- **Chromium 不实现 SSML**（§2.2 第 4 点）→ foliate `tts.js` 的 `setMark` 逐词高亮在 WebView2 不可用，别按 foliate 上游的用法想当然。
- **`stdin` 单线程串行**（§4.1.1）：`lansync.discover()` 的 UDP 广播 `timeout=2.0`（lansync.py:279-303）会阻塞 sidecar 2 秒 → 前端这 2 秒内其他调用全排队。
- **PyInstaller 打包**：新增依赖必须进 `kb-core.spec`（当前 1485 bytes）。`pypdf` 已在 venv 但**未声明**，安装版可能缺 → 顺手补。
- **Windows OCR 的语言包**：本机只有 `zh-Hans-CN` 一个识别器（实测）。若用户系统没装中文 OCR 语言包，`OcrEngine` 会失败 → 这也是 F 不建议做的另一个理由（效果依赖用户系统配置）。

---

## 五、平台形态：Windows 桌面是独占形态（已核实，非推测）

**KOReader 官方没有 Windows 桌面发行版** —— 这是核实过的**事实**，不是「待验证」。

实测拉取 KOReader v2026.07.1（2026-08-01 发布，tag `9192014`）的 GitHub Releases 全部 23 个资产，按平台归类：

| 平台族 | 数量 | 资产示例 |
|---|---|---|
| 设备端 zip | 10 | `koreader-kindle-*.zip`、`koreader-kobo*.zip`、`koreader-pocketbook-*.zip`、`koreader-cervantes-*.zip`、`koreader-remarkable*.zip` |
| 桌面 Linux AppImage | 3 | `koreader-v2026.07.1-x86_64.AppImage` 等 |
| 桌面 Linux deb | 3 | `koreader_2026.07.1-1_amd64.deb` 等 |
| 桌面 Linux tar.xz | 3 | `koreader-linux-x86_64-v2026.07.1.tar.xz` 等 |
| Android APK | 3 | `koreader-android-arm64-*.apk` 等 |
| reMarkable targz | 1 | `koreader-remarkable-v2026.07.1.targz` |
| **Windows（.exe/.msi）** | **0** | — |
| **macOS（.dmg）** | **0** | — |

→ **KOReader 的形态是「电子墨水设备端 + 少量桌面/移动编译」**，Windows 桌面不在其支持列表内。

**这对本项目的三条含义：**

1. **Kindle Bridge 的「Windows 桌面 + 完整桌面体验」是独占形态**，没有直接竞品在同形态上对标。这不是「没人要 Windows 版」，而是「Windows 桌面上的电子书阅读器」这个品类本身就缺位（Kindle 官方 App 只有 Android/iOS/Windows 平板/Kindle 设备，桌面 Windows 没有官方阅读器）。
2. **因此不必为「对齐 KOReader 的交互」而在形态上让步**。KOReader 的 Book Map、Page Browser、多页高亮导出等功能，**在 Windows 桌面形态下可以做得更桌面化**（鼠标拖拽、多栏、缩略图网格、导出到 Obsidian/微信读书等），不必迁就墨水屏的小屏与按键操作。
3. **但也不能把 KOReader 当成「已验证的桌面方案」来抄** —— 它的桌面 Linux 版本与设备端共享同一套 UI 代码，很多交互是为墨水屏设计的；我们要做的是「桌面原生体验」，不是「把 KOReader 搬到 Windows」。

---

## 六、推荐落地顺序

| 序 | 项 | 理由 |
|---|---|---|
| **1** | **E（插件 UI + 局域网同步 UI）** | **最便宜、风险最低、见效最快**。后端 100% 齐备（`plugins.py` 255 行 + `lansync.py` 302 行 + `services.py` 已封装），Tk 侧 UI 结构也精确定位到了（`guide.py:117-161` / `:163-267` 两个弹窗方法），只差 `@method` + Rust 白名单 + 前端面板三处接线，2–3 人日。**但必须同时补 `kb_core.py` 启动时的 `svc.plugins_reload()`**，否则插件面板是空的（这是个容易漏、但一行就修好的坑）。「默认不监听」的语义后端已保证（`_LANSYNC = None`），UI 只需以 `lansync.state` 为准。新增方法的超时必须按 §4.1.1 的单线程约束给足（`discover` ≥ 5 s、`sync` ≥ 10 s）。 |
| **2** | **A（全文搜索）** | 读者感知最强的基础功能（Tk 版已有、Tauri 版缺失，是明确的功能落差），且**零新依赖**、foliate 官方 API 已成熟。**首选前端 foliate `view.search()`**：实测 102 ms / 95 命中、产 CFI、命中自动画高亮、格式全覆盖（含直读 MOBI）。**不用 `epubdoc.search`（产 kb: 串，与 CFI 体系冲突）也不用 `booksearch`（在 Tauri 版完全没接线，且覆盖不到直读 MOBI）**。**但要先做 CFI 跨格式精度实测**（MOBI/FB2/TXT 三种），因为非 EPUB 走 `CFI.fake.fromIndex` 只到 section 级——若实测显示 MOBI 精度不够，就把 MOBI 的搜索降级为「只高亮、不精确跳转」，或对 MOBI 改走 `filepos:` 定位（mobi.js:720 的 TOC 就是用 `a[filepos]`）。另有两个实测要注意：全书模式的 yield **顶层没有 `index`**（章节名 `r.label` 可能为空，需 fallback），`progress` 的分母是 section 数而非命中数。 |
| **3** | **C（高亮/标注增强 + 导出）** | 依赖 A 的 CFI 体系（A/C 共用 `view.getCFI`），排在 A 之后因为「点搜索结果 → 直接高亮 → 导出」是最顺的用户路径。**工作量较上轮下调至 2–3 人日**：渲染层 foliate 已原生支持多色高亮（`opts.color`）+ 5 种样式，**难点在持久化模型**（`add_annot` 加 color/style 字段 + id 哈希纳入 color）与**跨 section range 拆分**（存储模型要能表达一条标注跨多 section）+ `create-overlay` 重放时机。导出复用 `exporter.build_export()` 零改动。**注意 `Overlayer` 在 `setStyles`（改字号）后需要 `redraw()`，这是实测项。** |
| **4** | **B（阅读器内 TTS）** | 价值明确（听力/无障碍/通勤），Tk 版已有 `speak_selection`/`speak_page` 可参考，但 Tauri 版需新写（且「朗读时高亮跟随」是净增需求）。**技术路径已被 §2.2 的实测结论收敛**：只能走 Coqui（秒级延迟），不能指望 Web Speech 的逐词高亮；模型还要现装（可选依赖，很多用户没有）。**排在 A/C 之后，因为「朗读时逐句高亮」直接复用 C 项的 `addAnnotation` 通道**——C 没做完，B 的高亮就没地方落。 |
| **5** | **D（Book Map）** | **只做密度条版本**（1–2 人日，零依赖，数据全部现成）。真缩略图**明确不做**：Tauri 2.12 无 webview 截图 API（已查 crate 源码），`html2canvas` 对 iframe 无效，外部 CDP 截图不适合做产品功能。**形态论据（已核实）**：KOReader 官方**无 Windows 桌面发行版**（v2026.07.1 的 23 个资产里 Windows/macOS 均为 0），Windows 桌面是独占形态，**密度条可以做得比 KOReader 的迷你地图更桌面化**（hover 显示章节名、点击跳转、页级刻度），不必迁就墨水屏交互。 |
| **6** | **F（扫描版 PDF）** | **只做检测 + 降级引导**（0.5 人日，零依赖），**完整 OCR 不做**。理由已在 §2.6：至少两个新依赖 + 外部二进制/模型 + 与「零外部依赖、纯本机」定位冲突 + 长尾场景。降级引导的价值是「别让用户卡在死胡同里」，成本极低，值得做；但不要在这上面花 15–25 人日。**形态论据**：KOReader 的扫描 PDF 重排靠 k2pdfopt（外部二进制），我们更没有理由为长尾场景引入它。 |

**如果只能做一件事：做 E。** 后端全部现成，2–3 人日交付两个用户可感知的功能，且顺带修掉「sidecar 不 bootstrap 插件」这个既存 bug。
**如果能做两件：E + A。** A 是 Tk 有 / Tauri 无的明确功能落差，零依赖，官方 API 现成。

---

## 七、附录：本次评估的实测方法与可复现步骤

**已实测（真实环境）：**

1. **foliate 搜索端到端** —— 用 Edge `--headless=new --remote-debugging-port` + CDP `Runtime.evaluate`，加载真实 EPUB（`export/SendToKindle/唐诗三百首.epub`），走 `makeBook()` → `sections[i].createDocument()` → `searchMatcher(textWalker, opts)` → `CFI.fromRange` → `CFI.joinIndir` → `book.resolveCFI`。产出：102 ms / 95 命中 / CFI `epubcfi(/6/4!/4/8[id00002],/1:118,/1:119)` / resolveIndex 正确 / 1000 条 ≈ 195 KB。
2. **真实 `<foliate-view>` 实例的 `search()` 产出形态（第二轮补测）** —— 起真的 `<foliate-view>` 元素、`el.open(file)` + `el.init()`，然后 `for await (const r of el.search({query:'春'}))`。产出：`progress:0.33` → `progress:0.67` → `{label:"", subitems:[95 条]}` → `progress:1.00` → `'done'`。**证实全书模式 yield 顶层只有 `{label, subitems}`、没有 `index`**；单 section 模式（`search({query, index:1})`）每次 yield 是 `{cfi, excerpt}`。同时验证搜索命中自动画高亮：搜索后当前 section（0，无命中）覆盖层 0 个图元，跳到 section 1（有命中）后覆盖层 95 个图元，`fill="none" stroke="red"`（outline 形态）。
3. **自定义高亮的 draw-annotation 契约（第二轮补测）** —— 真实 `<foliate-view>` + 自定义 `draw-annotation` 监听调 `draw(Overlayer.highlight, {color:'yellow', padding:2})`：覆盖层新增 1 个 `<g fill="yellow">`，`opacity` 与 `mixBlendMode` 走 CSS 变量。**证实多色高亮在 foliate 侧原生可用。** 同时运行时枚举出 `Overlayer` 的 5 个绘制器方法：`underline / strikethrough / squiggly / highlight / outline`（**方法名是 `strikethrough` 不是 `strikeout`**）。
4. **`doc.body` 命名空间行为** —— CDP 实测三种解析：`application/xhtml+xml` 无 xmlns → `body === null`；有 xmlns → 正常；`text/html` → 正常。扫描仓库 54 个 EPUB / 62 个 XHTML，**全部带 xmlns**。
5. **Web Speech 语音清单** —— CDP 在真实 Edge 里 `speechSynthesis.getVoices().length === 321`；WebView2 侧数量**需实测**（方法见 §2.2）。
6. **foliate-js 分包现状** —— `npx vite build` 实测产出 `dist/assets/search-CmsudIUA.js`（2.30 kB）与 `tts-CwLbeXFM.js`（4.84 kB），均带正确 export（`searchMatcher` / `TTS`），主 chunk 里以动态 import 引用。**说明 A/B 项零构建配置改动。**
7. **Windows 内置 OCR** —— PowerShell 探测 `[Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages` → 仅 `zh-Hans-CN`；WinRT 类型可加载。
8. **Python 绑定可用性** —— `pip index versions winrt` / `winsdk` 均 *No matching distribution found*；`winsdk` 实际有 cp311 wheel 但本机网络下载超时。
9. **PDF 现状** —— `pypdf 7.2.0` 在 venv（未声明于 requirements）；959 页 PDF `extract_text()` 每页 ~2000 字符；`pypdf` 无 `to_image`/`render`；`.venv` 无任何 OCR/渲染库。
10. **CFI 拼接语义** —— Node 直接 import `epubcfi.js`，实测 `joinIndir(fake.fromIndex(1), range)` → `epubcfi(/6/4!/...)`，`parse` 后 `parent` 为两段数组，`shift()` 取第一段得 index=1（正确）；`collapse` 结果为单段数组。
11. **定位串两套体系** —— 解析 `bookshelf/progress.json`：**20 条 = 13 条 `epubcfi(...)` + 7 条 `kb:...`**，与团长给的数字一致。核对产生点：`desktop/epubdoc.py:159-160` 的 `locator()` 与 `desktop/ui/pages/reader.py:777`。
12. **`kindle/booksearch.py` 的真实归属** —— 全仓 grep 确认：只有 `app.py:38`（import）与 `app.py:936-937`（旧 HTTP 的 `/api/reader/search`）引用它；`kb_core.py` 的 38 个 `@method` 里**没有搜索**；`desktop/services.py` 只有 `free_search`/`classics_search`；`app/src/lib/core.ts` 与 Rust 白名单均无。**确认它在 Tauri 版完全没接线。** 同时核对了它的闸门（`_MAX_CHAPTERS=2000` / `_MAX_TEXT_BYTES=20MB` / `_MAX_INDEX_BYTES=64MB` / `_INDEX_KEEP=3`）与中文 2-gram 分词（`_tokens`，booksearch.py:206-218）。
13. **Tk 版搜索与朗读的实现位置** —— 核对 `desktop/ui/pages/reader.py:355-372`（搜索标签页：`find_entry` + 「查找」按钮 + `find_tree` 两列结果树 + `find_empty` 空态）、`:1069-1077`（`search_book()`）、`:1083-1095`（`_goto_hit()`）、`:997-1003`（`speak_selection()`）、`:1005-1011`（`speak_page()`）、`desktop/ui/media.py:11-22`（`play_wav` 用 `winsound.PlaySound(SND_MEMORY|SND_ASYNC)`）。
14. **Tk 插件/同步 UI 的精确落点** —— 核对 `desktop/ui/pages/guide.py`：`GuideSection`（:36）的 `build()`（:75-85）里有 `guide.btn.plugins`（:77）→ `_open_plugins`（:117-161）与 `guide.btn.lansync`（:78）→ `_open_lansync`（:163-267）两个入口；可复用组件在 `desktop/ui/components.py`：`Dialog`（:17）、`make_tree`（:153）、`clear_tree`（:178）、`set_tree`（:183）、`fit_columns`（:205）、`note`（:84）；文案键在 `desktop/i18n.py:118-146`。
15. **KOReader v2026.07.1 的资产平台分布** —— 调 GitHub Releases API 取全部 23 个资产归类：设备端 zip 10 / Linux AppImage 3 / Linux deb 3 / Linux tar.xz 3 / Android APK 3 / reMarkable targz 1，**Windows 0、macOS 0**。**确认 KOReader 官方无 Windows 桌面发行版**（原「待验证」已转为已核实事实）。

**需实测（本次未做，附方法）：**

| 待测项 | 方法 |
|---|---|
| WebView2 的 `speechSynthesis` 实际语音清单 | Tauri 加 `--remote-debugging-port`（或 `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9333` + `tauri dev`），`Runtime.evaluate` 执行 `speechSynthesis.getVoices().map(v=>v.name+'\|'+v.lang)` |
| 非 EPUB 格式的搜索 CFI 精度 | 同 §2.1 的 CDP 脚本，换 MOBI（`_test/mobi-samples/01-normal-mobi6.mobi`）、FB2、TXT→EPUB；对每个 cfi 调 `book.resolveCFI(cfi).anchor(doc)` 取 Range，`range.toString()` 与 `excerpt.match` 比对 |
| 改字号后高亮是否错位 | 打开书 → 加一条高亮 → 改字号（`useReaderPrefs.patch`）→ 目视 + 调 `overlayer.redraw()` 对比 |
| Coqui 首字延迟 | 在 `app.exe` 中触发段落朗读，`performance.now()` 卡 `api.ttsSynth` 到 `<audio>` 可播的间隔；分别在 CPU-only 与有 GPU 的机器上测 |
| MOBI 大书搜索耗时 | 需一份 ≥ 50 MB 的 MOBI（仓库无此样本），走 `view.search()` 计时 |
| 大量命中时的 UI 卡顿 | 用一本含 ≥ 5000 处「的」的书跑 `view.search({query:'的'})`，观察 `addAnnotation` 循环是否掉帧；必要时在 `view.search` 外层做结果数上限 |
| TTS 后端对 `tts://` 的 CSP 兼容 | 现有 `tauri.conf.json` 的 CSP 已含 `media-src 'self' blob: http://tts.localhost`，但**阅读器页新增 `<audio>` 需确认 devCsp 同样放行** |

---

[全栈研发师产出：技术可行性评估]
