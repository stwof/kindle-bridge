# 阅读器 P0 排期表（批次 1）

> 发给团队用。数据来源 `docs/READER-ROADMAP.md`（路线图） / `docs/READER-BENCHMARK.md`（竞品对标） / `docs/READER-FEASIBILITY.md`（技术可行性）。
> **批次 1 = 1a（搜索）+ 1b（高亮 + 导出 + 互通兜底 + 沉浸）= 12–19 人日 / 4–6 周。**
> 详细技术方案、验收标准全文、风险登记见三份原始文档，本表只做排期与分工。

---

## 一、P0 五项总表

| 编号 | 功能 | 批次 | 工作量 | 前置依赖 | 主要落点（文件） |
|---|---|---|---|---|---|
| **F-01** | 书内全文搜索（局部/全书两档 + CFI 定位） | 1a | 3–4 人日 | F-00 底座 | 新建 `app/src/pages/reader/useSearch.ts` + `SearchPanel.tsx`；改 `Reader.tsx` 侧栏 |
| **F-02** | 视觉高亮体系（划词即显色 · 5 样式 × 6 色 · 跨页连续 · 持久化） | 1b | 5–8 人日 | F-00 底座 | `useMarks.ts`（高亮 API）、`annotations.json` 扩字段、foliate `Overlayer` |
| **F-03** | 自产标注导出（Markdown / CSV / JSON） | 1b | 3–4 人日 | **F-02 数据模型定稿** | `kindle/exporter.py` 新增 3 函数、`desktop/services.py`、`kb_core.py`、`core.ts`、`lib.rs` 新增 `save_text_file` |
| **P0-f** | 跨形态定位串互通缺口（双向兜底 + 双向提示） | 1b | 1–1.5 人日 | 无（与 F-01 解耦） | Tk 侧 `desktop/epubdoc.py` 新增 `locate_by_text()`；Tauri 侧 `useMarks.ts` 的 `jumpTo` |
| **F-04** | 阅读器内朗读（句级跟随高亮 + 自动续读 + 降级链） | **2**（批次 2） | 5–7 人日 | F-02 高亮渲染层 + **sidecar 线程池（硬前置）** | `kindle/tts.py` 新增 `synth_long()`、`app/src/pages/reader/` 朗读 hook |

**P0 合计 17.5–25.5 人日**（占优化项总表 22 项的 5/22 ≈ 23%）。

> **F-04 为什么在批次 2**：它不在「读—标—找—带」闭环内（是「读」的增强形态），后移不影响闭环成立。而 F-03 是「带」这一环本身，不能后移。

---

## 二、批次 1a（2–3 周 / 5–8 人日）— 让「找得到」成立

**范围**：F-00 底座 → F-01 全文搜索 → 侧栏三段式改造

### 任务拆分

| # | 任务 | 预估 | 负责 | 状态 |
|---|---|---|---|---|
| 1a-1 | **F-00 底座**：打通后端四层通道（`kb_core.py` `@method` → `desktop/services.py` → `app/src/lib/core.ts` → `app/src-tauri/src/lib.rs` METHODS 白名单）+ `lib/types.ts` 补 `SearchHit` / `Annotation` / `TtsSpeakResult` 类型 | 0.5 人日 | | ☐ |
| 1a-2 | **`useSearch.ts`**：消费 `view.search()` async generator；档 1 局部搜索（裸 `searchMatcher(textWalker, opts)(doc, query)` 作用于当前 iframe doc）+ 档 2 全书搜索；输入去抖 250ms + seq 丢弃过期响应；命中上限 500 可取消 | 1.5 人日 | | ☐ |
| 1a-3 | **`SearchPanel.tsx`**：结果列表（章节名 + `excerpt.pre/match/post` 前后 50 字）；档 1/档 2 两态渲染；0 命中态；超限提示 | 1 人日 | | ☐ |
| 1a-4 | **侧栏三段式改造**：`Reader.tsx` 的 `marks-tabs` 从「书签/笔记」扩到「书签/笔记/搜索」；**正文区宽度恒定**（不收窄右侧栏） | 0.5 人日 | | ☐ |
| 1a-5 | **端到端自测 + 回归** | 1 人日 | | ☐ |

### 做完用户能感知到什么
- 侧栏「搜索」标签页输入「春江」，**当前节毫秒级出结果**；点「搜索全书」进度推进、**UI 不冻结**。
- 每条命中带章节名与前后 50 字上下文，点一下**精确跳到该段并高亮**（不是只跳章首）。
- **MOBI 书也能搜**（foliate 原生直读）—— 这是 Tk 版做不到的。

### 关键验收（完整 12 条见路线图 §4 F-01）
- [ ] 800 页 PDF 转 EPUB：局部 ≤100ms、全书 ≤3s 出首批
- [ ] 点击命中 300ms 内精确跳到目标段落，命中词可见且被描边高亮
- [ ] **直读 MOBI 能搜并精确跳转**；CBZ 漫画给明确提示「漫画书没有可搜索的文字」（不静默无结果）
- [ ] 连续快速输入两次，只有最后一次生效，旧搜索被取消
- [ ] 全书搜索期间能正常翻页/滚动/改字号；命中上限 500 生效
- [ ] **正文区宽度恒定**，不触发 `renderer.render()` 重排，翻页位置不跳动

### 前置依赖
1. F-00 底座四件套 —— `lib.rs:24` 的 METHODS 表漏加就是硬报错 `method not allowed`。
2. 侧栏三段式改造是 **F-01 / F-02 / F-07 共同的地基**，本批一次做掉。
3. foliate 事件生命周期：`<foliate-view>` 切书即销毁，监听必须与 `useReaderRuntime.ts` 的 cleanup 成对解绑。

---

## 三、批次 1b（3–4 周 / 9–14 人日）— 让「标得下、带得走」成立

**范围**：F-02 高亮 → F-03 导出 → P0-f 互通兜底 → F-05 沉浸模式（顺手做，便宜）

> **⚠️ 顺序不可换**：F-02 先定稿 `annotations.json` 字段结构（color / style / 跨页边界），F-03 才能写导出映射 —— F-03 必须读扩展后的结构，硬拆开等于把 F-03 前置成半成品。

### 任务拆分

| # | 任务 | 预估 | 负责 | 依赖 | 状态 |
|---|---|---|---|---|---|
| 1b-1 | **F-02 高亮渲染层**：划词即显色（`Overlayer.highlight`）；6 色 5 样式（highlight / underline / squiggly / strikethrough / outline）；`annotations.json` 扩 color/style 字段 | 2.5 人日 | | — | ☐ |
| 1b-2 | **F-02 跨页连续**：同 section 内跨页划词 → 一个连续标注（列表只出现一条） | 1 人日 | | 1b-1 | ☐ |
| 1b-3 | **F-02 持久化与重放**：切书/改字号后 overlay 重放（`create-overlay` 事件）、不重复不错位 | 1.5 人日 | | 1b-1 | ☐ |
| 1b-4 | **F-03 导出**：后端 3 个纯函数 + `export.annotations` 方法 + Rust `save_text_file` 命令（弹保存对话框写盘）+ 前端「导出我的标注」分组 | 3–4 人日 | | **1b-1 字段定稿** | ☐ |
| 1b-5 | **P0-f Tk 侧**：`epubdoc.py` 新增 `locate_by_text()`（复用 `search()` 扫描逻辑）；`locate()` 两级回落（文本反查 → percent）；`_opened()` 检测到 CFI 回落时弹一次 toast；`reader.py:1063` 文案改为「此书签由 Tauri 版创建，请在 Tauri 版打开」 | 1 人日 | | — | ☐ |
| 1b-6 | **P0-f Tauri 侧**：`useMarks.ts` 的 `jumpTo` 复用 `useReaderRuntime.ts:133-160` 已跑通的 kb:→CFI 迁移（`api.resolve` → `rangeFromSnippet` → `getCFI`），抽成公共函数；失败时提示来源 | 0.5 人日 | | — | ☐ |
| 1b-7 | **P0-f lansync**：`desktop/lansync.py:71` 的 LWW 合并层收到非本端格式的串时**保留原值不覆盖** | 0.5 人日 | | — | ☐ |
| 1b-8 | **F-05 沉浸模式 + 迷你进度条**（顺手做）：复用 Tk 版 `viewmix.py:23 toggle_immersive` 思路，前端用 `view.getSectionFractions()` 画章节密度条 | 1–2 人日 | | — | ☐ |
| 1b-9 | **sidecar 线程池**（批次 2 硬前置，本批铺好）：`kb_core.py:896` 是单线程 stdin 循环，加 `ThreadPoolExecutor` + stdout 写锁 | 1 人日 | | — | ☐ |
| 1b-10 | **端到端自测 + 回归** | 1 人日 | | | ☐ |

### 做完用户能感知到什么
- 划一段文字，正文立刻出现黄色底纹；换色板改颜色；跨页划词两页都亮；**关掉应用再打开高亮还在**。
- **Tk 版加的书签，用 Tauri 版打开时也能点开**（反之亦然）；Tk 版打开 Tauri 写的书不再「进度莫名丢了」，而是明确提示「已按文本定位恢复」。
- 划的词能导出成 Markdown / CSV / JSON 三种格式，Excel 打开中文不乱码。
- 按 `F11` 进入专注模式，右栏收起、底部出现全书进度条，Esc 退出。

### 关键验收
- [ ] 划词立即显色；刷新重开仍在；**跨页划词只产生一条标注**
- [ ] 6 色 5 样式可切换；**改字号后高亮不错位不重复**；删除标注后正文高亮同步消失
- [ ] 旧标注文件无新字段时**不报错**（向后兼容）
- [ ] 导出：3 书各 5 条 → 条数**恰为 15**；Excel 打开中文不乱码（含 BOM）；与 `annotations.json` 逐条比对一致
- [ ] 导出 UI 与「导出 Kindle 标注」**名称明确区分**，不串数据源
- [ ] P0-f 方向 1：Tk 打开 Tauri 写的书**恢复到正确章节且弹一次 toast**（不是静默归零）
- [ ] P0-f 方向 2/3：Tk 加的 3 个书签在 Tauri 全可跳；失败时提示来源而非静默
- [ ] P0-f 回归：现有 CFI 书签跳转行为**不得有任何变化**；7 条 `kb:` 存量均能恢复
- [ ] P0-f lansync：两端各写一次进度后同步，**两端各自的定位串都不被对方覆盖**
- [ ] 不产生 toast 噪音（同一本书重复打开不反复弹）

---

## 四、批次 2 预览（供团队提前准备，非本批交付）

| 项 | 工作量 | 硬前置 |
|---|---|---|
| F-04 阅读器内朗读 | 5–7 人日 | sidecar 线程池（批次 1b 已铺）+ F-02 高亮渲染层 |
| F-05 沉浸模式（若未在 1b 做） | 1–2 人日 | — |
| F-13 局域网同步 UI | 3–4 人日 | 零云开关落地 |
| F-14 插件管理 UI | 2–3 人日 | 扩展点注册表（对外只开放 booksource + dictionary） |

---

## 五、发团队时必须一起说清的三件事

1. **「默认不监听」是安全设计，不是缺陷。** 局域网同步、插件、在线翻译这类能力都要用户主动开启，且默认不出网。
2. **Tauri 版是唯一演进主线，Tk 版冻结维护。** 形态漂移已经实际发生 5 处（Tk 有全文搜索 / 阅读器内朗读 / 插件面板 / 局域网同步面板 / 阅读统计采集，Tauri 版全无）。**所有 P0 只做一次，在 Tauri 版做**；Tk 版只修 bug 与安全问题。
   ⚠️ 但 **P0-f 必须同时改 Tk 侧** —— 因为 Tk 与 Tauri 共享 `bookshelf/progress.json` / `bookmarks.json` / `annotations.json`，不修 Tk 侧就会互相拆台。
3. **新增功能一律用 CFI 定位串。** Tauri = CFI 唯一主体系；Tk 保留 `kb:` 不迁移；**Tauri 新增功能不产生 `kb:` 串**。存量数据零迁移。

---

## 六、关键风险提醒（开工前必读）

| 风险 | 后果 | 应对 |
|---|---|---|
| foliate-js 是 MIT 单人上游 | 搜索/TTS/高亮/OPDS 四个能力全押在它身上，上游重构 API 即断 | 接一个模块锁一个版本；适配层收口在单文件，不让 foliate 的 API 形状渗进 React 组件 |
| sidecar 单线程无线程池 | 一个慢方法让**全部** `@method` 排队不响应；stdout 协议行交错会打崩解析 | 1b-9 铺线程池 + 写锁；**不在后端做全书搜索/大书索引这类重活** |
| `Overlayer` 改字号后可能错位 | 高亮与正文错位 | 改字号走 `setStyles`，不触发 paginator 的 `overlayer.redraw()` 路径 —— 需实测并补重放 |
| 搜索用 DOM ≠ 渲染用 DOM | CFI 纯索引路径偏移可能不一致 | CFI 的 `id` 断言稳；**纯偏移路径需实测**（路线图 §4 F-01 末尾有实测方法） |
| WebView2 语音不可靠 | `speechSynthesis` 只给本地 SAPI，Chromium 不实现 SSML `<mark>` → 逐词高亮不可用 | **Coqui 后端是唯一可靠路线**；foliate `tts.js` 只取其分段与高亮范围，引擎自备 |
| 文档写作事故 | Markdown 表格少列、整段被逐字符拆行，**不报错、只在渲染时错位**，肉眼难辨 | 改长文档前先备份；改文档用 Edit/Write 不用 shell heredoc 传中文；交付前跑路线图 §11 的自检清单 |

---

## 七、跨文档引用

- 路线图（总表 / P0 详细设计 / 三批次 / 12 条不做清单 / 自检清单）：`docs/READER-ROADMAP.md`
- 竞品对标（能力对照表 / 6 条真实优势 / 差异化定位）：`docs/READER-BENCHMARK.md`
- 技术可行性（A–F 六项判定 / WebView2 语音结论 / 依赖影响）：`docs/READER-FEASIBILITY.md`

[团长产出：阅读器 P0 排期表]
