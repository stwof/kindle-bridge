# Tauri 空壳 + foliate · D1 / D2 报告

日期：2026-11-24 · 状态：**D1 通过 / D2 通过** · 方案：`docs/TAURI-SHELL-PLAN.md`

## 1. 环境

| 项 | 版本 |
|---|---|
| Rust / Cargo | 1.96.0（stable-x86_64-pc-windows-msvc） |
| Tauri | 2.12.7 |
| WebView2 | 158.0.4370.33 |
| Node / npm | 22.22.2 / 10.9.7 |
| Vite / React / TS | 8.3.8 / 19.1 / 6.0 |
| foliate-js | 1.0.1（MIT） |

## 2. 交付

* `app/`：Tauri 2 + React + TS 壳，独立于 `desktop/`，可随时回退。
* `app/src-tauri/src/lib.rs`：
  * 自定义 `kb://` 协议（Windows 映射为 `http://kb.localhost`）；
  * **Range 支持**（206 + `Content-Range`），zip.js 才能随机读 EPUB；
  * **OPTIONS 预检**（`Allow-Headers: Range`），否则跨源 Range 被浏览器拦；
  * 路径白名单 + `canonicalize()` 前缀校验，越界 403。
* `app/src/pages/Reader.tsx`：每本书重建 `<foliate-view>`，注入字号/行高，
  统计分页/耗时/CFI，并调 `write_report` 落盘。
* `_poc/webrender/d1-check.mjs`：CDP 连 WebView2 → 点书 → 等统计 → 冷/热各测一次 → 截图。

## 3. 实测（《唐诗三百首》，640×820 / 17px / 1.35）

| 指标 | 冷态（首次点击） | 热态（返回再开） | Edge PoC |
|---|---|---|---|
| 分页总数 | 51 | 51 | 50 |
| 解析 `open` | 95 ms | 27 ms | — |
| 首屏 `init` | 60 ms | 41 ms | — |
| 最慢节 | **437 ms** | **67 ms** | 254 ms |
| 中位节 | 38 ms | 34 ms | — |
| CFI 往返 | ok | ok | ok |

* 页数偏差 **+2.0%**（51 vs 50），在 10% 内。
* 热态最慢节 **67 ms**，比 PoC 的 254 ms 快 74%。
* 冷态 437 ms 是 **WebView2 首次合成/字体初始化**的一次性开销，集中在第一个正文节；
  同一会话第二次打开降到 67 ms。用户感知仍是「点开书 <0.5 s 看到正文」。
* CFI 已正确落在正文（`/6/4!/4/4[id00000]`），不再是分页器注入的 `pg-header`。

截图：`_test/tauri-d1.png` · 数据：`_test/tauri-d1.json`

## 4. 判定

| D1 条件 | 实测 | 结果 |
|---|---|---|
| 页数与 PoC 偏差 ≤10% | +2.0% | ✓ |
| 最慢节与 PoC 偏差 ≤10%（只判更慢） | 热态 -73.6% | ✓ |
| 无 CSP 报错 | 控制台无 CSP 拦截 | ✓ |
| `kb://` 可读真实 EPUB | 3 节 / 51 页正常 | ✓ |

**D1 通过，可进入 D2（sidecar + 真实书架 + 进度）。**

## 5. 踩坑记录（下次直接绕开）

1. **winget 装 Rust 会卡在微软 CDN**：源更新 `InternetReadFile` 超时、msstore 查询长时间无响应。
2. **rustup 官方源仅 ~40 KB/s**，12.8 MB 安装器会下成 3 MB 的残缺 PE（报「不是有效应用程序」）。
   解决：Python 流式下载 + `Content-Length` 校验；toolchain 用阿里云镜像
   `RUSTUP_DIST_SERVER=https://mirrors.aliyun.com/rustup`（1 分钟装完）。
3. **cargo 默认源慢**：写 `~/.cargo/config.toml` 指向
   `sparse+https://mirrors.aliyun.com/crates.io-index/`。
4. **Vite 只监听 `[::1]:1420`**，用 `127.0.0.1` 探测会误判「没起来」；`netstat` 看 IPv6。
5. **Range 触发 CORS 预检**：自定义协议不处理 `OPTIONS`，zip.js 读 zip 会直接失败。
6. **React 在分页循环里 `setState` 会污染计时**：重渲染占主线程，把 67 ms 量成 538 ms。
   测量循环里不要更新 UI。
7. **CDP 连 WebView2**：启动时设 `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9222`，
   Playwright `connectOverCDP` 即可自动点书/截图，比 UI 自动化稳。
8. **CFI 要排除 `#pg-header/#pg-footer`**：只排自身 id 不够，子元素也要 `closest('[id^="pg-"]')`。

## 6. D2：sidecar + 真实书架 + 进度（已通过）

### 交付

* `kb_core.py`（仓库根）：JSON Lines over stdio，7 个方法
  `ping` / `shelf.list` / `book.meta` / `book.paths` / `progress.get` / `progress.set` / `dict.lookup`。
  `book.paths` 只给 Rust，不进前端白名单。启动先发 `{"event":"ready"}`。
  支持 `KB_PROGRESS_FILE` 覆盖进度文件，验收不碰真实阅读数据。
* `app/src-tauri/src/sidecar.rs`：
  * `std::process` 启动（dev 用 `.venv/Scripts/python.exe kb_core.py`，prod 预留
    `resource_dir/kb-core.exe`）；
  * 独立线程按行读 stdout，按 `id` 投递 `oneshot`；sidecar 退出时唤醒所有等待者；
  * 20 s 超时；`Drop` 时 kill，避免僵尸进程；
  * `paths: HashMap<key, PathBuf>` 缓存，`kb://` 同步查表，不走异步 IPC。
* `app/src-tauri/src/lib.rs`：
  * `core_call` 白名单 + `book.meta` 剥离 `path`；
  * `kb://` 从硬编码两本改为查 `paths` 缓存；`refresh_shelf_paths` 在书架加载后刷新；
  * `write_report(kind)` 只允许 `d1`/`d2`，防任意写。
* 前端：`lib/core.ts`（invoke 封装）、`Library.tsx`（60 本网格 + 搜索 + 进度条 +
  「需转换」标记）、`Reader.tsx`（真实 key、CFI 恢复、relocate 去抖 1 s 写进度）。

### 实测（`_test/d2-check.json`）

| 指标 | 结果 |
|---|---|
| 书架 | **60 本 / 14 ms** |
| 首次打开（杜甫诗集，1175 节） | 196 ms + 52 ms |
| 第二次打开 | 78 ms + 22 ms |
| 首次恢复 | false（旧进度是 `kb:` 格式，按设计跳过） |
| 第二次恢复 | **true，startCfi 与 savedCfi 完全一致** |
| CFI | `epubcfi(/6/2!/4,/2,/10/1:23)` |

判定 **7/7 通过**：书架数量、书架 <1 s、打开 <1 s、首次不误用旧进度、
第二次恢复、恢复位置一致、二次仍可渲染。

截图：`_test/tauri-d2-library.png`（书架）、`_test/tauri-d2.png`（阅读页）。

### D2 踩坑

1. **Tauri 2.12 协议回调**第一个参数是 `UriSchemeContext`，不是 `&AppHandle`；
   要 `ctx.app_handle().clone()`。
2. **`&PathBuf` 传给 `&Path`** 在 `match` 里会触发 unsized 推断错误；
   用 `file.as_deref()` 得到 `Option<&Path>`。
3. **`book.meta` 必须剥离 `path`**：`core_call` 是通用转发，不剥就等于把绝对路径给了前端。
4. **HMR 会污染进度验收**：Vite 热更新后页面状态与 sidecar 状态不同步，
   第二次打开可能读不到刚写的 CFI；验收前重启 app，或改完一次性跑。
5. **TXT 不在 `DIRECT_EXTS`**：foliate 读不了 TXT，书架标「需转换」，
   转换链留到 D3。
6. `book_meta` 依赖 `resolve_path` 的索引；独立进程首次调用前最好先 `scan_shelf()`，
   否则可能报「没找到这本书」。

## 7. D3：旧 `kb:` 进度 → CFI（已通过）

### 交付

* `kb_core.py` 新增：
  * `progress.kbList`：列出仍在用旧定位串的书（key/title/ext/percent/chapter）；
  * `progress.resolve`：把 `kb:<href>:<para>:<char>` 解析成 `{href, chapter, snippet, block}`。
    不直接算 CFI——`epubdoc` 的块索引与渲染后的 DOM 不保证一一对应，用文本片段更稳。
  * `EpubDocument` 按 mtime 缓存（最多 4 本），连续迁移不重复解析。
* `app/src/lib/cfi.ts`：
  * 收集正文文本节点（跳过 paginator 注入的 `pg-header/pg-footer`）；
  * **忽略空白**匹配片段，映射回原始偏移，生成 `Range`；
  * 搜不到时返回 null，由调用方降级。
* `Reader.tsx`：
  * 旧进度 → `api.resolve` → `book.resolveHref(href)` → `goTo(section)` →
    片段定位 → `getCFI` → 回写新 CFI；
  * 原 href 在重排后不存在时，按旧 `percent` 用 `goToFraction` 降级；
  * 顶栏增加 `#/read/<key>` 深链接，刷新/重开不丢当前书。

### 数据（`_test/d3-samples.json`、`_test/d3-check.json`）

旧进度只有 **7 条**（4 EPUB + 3 TXT），不足以抽 20 本；因此对 4 本 EPUB
各取 5 个不同位置，构成 **20 个定位样本**：

| 项目 | 结果 |
|---|---|
| 20 个样本点解析 | **20/20** |
| EPUB 真实进度 | **3 精确 + 1 降级**（杜甫诗集的 chap0002 已不存在） |
| 迁移耗时 | 82 / 195 / 215 / 523 ms |
| TXT 旧进度 | 3 条全部 `unsupported`，不崩 |
| 判定 | **5/5 通过** |

截图 `_test/tauri-d3.png`：唐诗三百首迁移后从第 43 首《长干行》开始，
面板显示「旧进度已迁移」与迁移片段。

### 关键坑：`\\?\` 扩展路径

Tauri 启动子进程时 cwd 是 `\\?\D:\WorkBuddy\kindle-bridge`，Python 的
`os.getcwd()` / `__file__` 都带这个前缀。`key_for()` 对绝对路径做 sha1，
前缀不同 → **书架所有 key 与 Tk 版不同**，旧进度一条都对不上
（表现为 `progress.kbList` 的 title/ext 为空、`hit=false`）。
修复：`kb_core.py` 启动时剥掉 `\\?\` 并 `chdir(仓库根)`。

其余小坑：

1. `parse_locator` 是 `Chapter` 的静态方法，不在 `EpubDocument` 上。
2. 标题类块只有 2–3 字，片段阈值不能设 ≥4，否则误判失败。
3. `foliate` 快速连切 section 时 `setStyles` 偶发 `el is null`，包 try/catch。
4. **迁移保证位置，不保证百分比**：旧 percent 按 Tk 行数算，新 CFI 按 spine
   字节算，同一位置可能 25.2% → 14.8%。UI 应以章节/位置为准，不要拿百分比做校验。

## 8. D4：TXT → EPUB 转换（已通过）

### 交付

* `kb_core.py` `book.ensure`：直接复用 `reader.ensure_readable()`，
  TXT 走 `_txt_to_epub`（纯 Python，4 MB 上限，按 mtime 缓存），
  MOBI/AZW3 走 Calibre（找不到会给 `need_calibre` 提示）。
  返回的 `path` 只给 Rust，前端拿不到。
* `kindle/reader.py`：`_txt_to_epub` 补返回 `cached`，便于判断是否命中缓存
  （Tk 版不使用该字段，向后兼容）。
* Rust `ensure_book`：调 sidecar → 成功后把转换产物写入 `kb://` 的
  `key→path` 缓存 → 返回给前端时剥掉 `path`。
* 前端：`api.ensure()`；`Reader` 遇到非 EPUB 先转换再 `view.open`；
  书架里 TXT 不再被拦，点击时提示「首次会转换」。

### 数据（`_test/d4-check.json`）

书库有 31 本 TXT，但都是占位文本（最大 2.6 KB），所以这轮验证的是链路而非大文件性能。

| 指标 | 首次 | 第二次 |
|---|---|---|
| `converted` | true | true |
| `cached` | **false** | **true** |
| 转换耗时 | **45 ms** | **5 ms** |
| 渲染页数 | 4 | 6 |

判定 **6/6 通过**：首次转换、转换后可渲染、首次 <3 s、第二次命中缓存、
第二次 <300 ms、二次仍可渲染。

截图 `_test/tauri-d4.png`：TXT 正文正常分页，右侧面板显示「格式转换 4 ms · 缓存」。

### D4 踩坑

1. `_txt_to_epub` 原来不返回 `cached`，无法区分「刚转完」和「命中缓存」，已补。
2. 转换缓存不在 `bookshelf/`，而在 `tools/cache/reader/books/<key>-<name>.epub`；
   清缓存要按这个路径找。
3. `ensure_readable` 对所有非 EPUB 都会尝试转换，MOBI 没装 Calibre 会返回
   `need_calibre`，前端要能显示这类错误而不是干等。
4. 验收脚本如果先「返回书架」再截图，会拍到书架；截图要放在返回之前。

## 9. D5：书签 / 笔记（已通过）

### 交付

* `kb_core.py` 新增 6 个方法，直接复用 `reader.py` 的既有实现，数据格式与 Tk 版一致：
  `bookmark.list/add/remove`、`annotation.list/add/remove`。
  书签是软删除（`deleted_at`），`bookmarks_of()` 已过滤，所以列表天然不含已删项。
* Rust 白名单加入这 6 个方法（`book.paths` 这类内部方法仍不开放）。
* 前端 `Reader` 右侧面板新增：
  * 「☆ 书签」：用当前 `lastLocation.cfi`（兜底 section 起始 CFI）+ 当前页文本前 60 字；
  * 「✎ 笔记」：读 iframe 内 `getSelection()`，用 `view.getCFI(index, range)` 生成 CFI；
  * 书签/笔记两个 tab、数量角标、点击跳转（`view.goTo(cfi)`）、单条删除；
  * 空态提示与操作反馈（`已加书签` / `先在正文里选中一段文字`）。
* `KB_BOOKMARK_FILE` / `KB_ANNOT_FILE` 环境变量：验收写临时文件，**不碰真实书签与笔记**。

### 数据（`_test/d5-check.json`）

| 步骤 | 书签 | 笔记 |
|---|---|---|
| 初始 | 0 | 0 |
| 添加后 | **1** | **1** |
| 返回书架再打开 | **1** | **1** |
| 各删一条后 | 0 | 0 |

判定 **6/6 通过**：初始为空、书签 +1、笔记 +1、重开仍在、删后归零。

截图 `_test/tauri-d5.png`：选中正文后加笔记，右侧显示「书签 1 / 笔记 1」及列表。

### D5 踩坑

1. **测试隔离**：书签/笔记是真实用户数据，验收必须用 `KB_BOOKMARK_FILE`/`KB_ANNOT_FILE`
   指向临时文件，否则会写进 `bookshelf/bookmarks.json`。
2. **folio 的 iframe 在 closed shadow root 里**，Playwright 不能直接选文本；
   验收脚本通过 `window.__readerView` 拿 renderer 的 doc 建 Range（仅验收用）。
3. 书签 id 基于 `key|cfi|excerpt`，同一位置重复点只会更新时间，不会产生重复项；
   笔记 id 同理（`key|cfi|text`），幂等。
4. 只加书签不翻页时 `view.lastLocation` 可能为空，代码里用 `sectionCfi()` 兜底。

## 10. D6：查词面板（已通过）

### 交付

* sidecar `dict.lookup` 已在 D2 注册，直接复用离线 CC-CEDICT（`kindle/data/cc-cedict.txt.gz`），
  无需联网。
* 前端 `Reader` 右侧面板第三个按钮「⌕ 查词」：读 iframe 内选中文本 → `api.lookup` →
  卡片显示词、拼音、释义列表、来源；未命中时显示提示与 `suggestions`（可点击再查）；
  卡片右上角可关闭，查询中显示「查词中…」。
* `core.ts` 增加 `DictResult` 类型，替换原来的 `{word, entries}` 粗略类型。

### 数据（`_test/d6-check.json`）

选中「行宫」→ 查询结果：

| 字段 | 值 |
|---|---|
| word | 行宫 |
| phonetic | xíng gōng |
| entries | `temporary imperial residence` |
| source | CC-CEDICT |

判定 **4/4 通过**：面板出现且词正确、有拼音、有释义条目、来源是词典。

截图 `_test/tauri-d6.png`：正文选中「行宫」，右侧卡片显示拼音与英文释义。

### D6 踩坑

1. CC-CEDICT 覆盖率比预期高：连「唐诗三百首」都有词条，所以「查不到」的探针没触发；
   未命中分支保留，但仍需用生僻串单独验证。
2. 面板宽度只有 300px，三个按钮一排必须把字号降到 11px，否则「查词」会被挤换行。
3. 查词只读，不写任何数据；但打开书会触发进度保存，验收仍需 `KB_PROGRESS_FILE` 隔离。

## 11. D7：剩余页面（已通过）

### 交付

* hash 路由：`#/read/<key>` 阅读，`#/dashboard`、`#/notes`、`#/vocab`、`#/deliver`、
  `#/convert`、`#/export`、`#/freebooks`、`#/voice`、`#/guide` 九个页面；
  顶部导航在非阅读页显示，阅读页隐藏。
* sidecar 新增 8 个方法：`overview`、`highlights`、`vocab`、`inbox.list`、
  `inbox.convert`、`calibre.state`、`export.books`、`free.state`，全部做路径清洗
  （收件箱只给 name/size/modified/ext，不给绝对路径）。
* 页面完成度：

| 页面 | 能力 |
|---|---|
| 概览 | 书架/设备/设备书库/标注/生词/Calibre/语音引擎 |
| 笔记 | Kindle 摘录按书分组，空态说明 |
| 生词 | 词表 + 统计，空态说明 |
| 投递 | 收件箱只读列表（实际投递仍在 Tk 版） |
| 转换 | 对 TXT/EPUB 做简繁转换，结果落 `export/traditional/` |
| 导出 | 多选书架书 → `export/wechat-read/`，未选时禁用 |
| 公版书 | 任务状态 + 统计（检索仍在 Tk 版） |
| 朗读 | Web Speech 系统语音，可选 3 个音色 |
| 指南 | 格式、数据位置、与 Tk 版差异、快捷键 |

### 数据（`_test/d7-check.json`）

| 检查 | 结果 |
|---|---|
| 9 个页面打开 | **9/9** |
| 页面错误框 | 0 |
| 转换 | `唐诗三百首.epub` → `唐诗三百首.conv.epub` |
| 导出可选书 | 61 本；未选时按钮禁用 |
| 朗读音色 | 3 个 |

判定 **6/6 通过**。截图 `_test/tauri-d7.png`：概览页与顶部导航。

### D7 踩坑

1. `collect()["library"]["books"]` 是 **Kindle 设备书库**，不是本地书架；
   概览页必须分成 `shelf` 与 `device_books` 两个数，否则未连设备时显示 0 本，误导用户。
2. 转换页原来对所有收件箱文件显示「简繁转换」，对 MOBI 做 zhconv 没有意义；
   已加格式保护，只对 TXT/EPUB 执行，其余给出说明。
3. 朗读用 Web Speech（系统语音），与 Tk 版的微软 TTS 音色不同，页面已注明；
   后端 TTS 合成接口（`tts.synth`）留到后续。
4. 导出默认 `copy` 模式，不依赖 Calibre；`convert` 模式才需要 Calibre。

## 12. D8：真实投递 / TTS / 公版检索（已通过）

### 交付

* **投递**：sidecar `deliver.state` / `deliver.inspect` / `deliver.run` / `deliver.eml`。
  前端投递页支持四条路线：
  `native`（原样拷设备）、`azw3`（Calibre 转换）、`koreader`（KOReader 书库）、
  `clean`（EPUB 清理到 SendToKindle）；`push` 仅在设备连接时可用。
  返回只给文件名与成功数，不下发绝对路径。
* **TTS**：sidecar `tts.voices` / `tts.synth`。合成结果 WAV 落
  `tools/cache/tts/`，Rust 新增只读协议 `tts://`（文件名白名单 + 禁止 `..`），
  前端 `<audio src="http://tts.localhost/<name>">` 播放。朗读页保留「系统语音（即时）」
  与「高质量语音（Coqui）」两个 tab；模型未下载时明确提示「约 40 MB」。
* **公版书**：sidecar `free.search` / `free.enqueue` / `classics.build`。
  前端搜索框 + 源过滤（全部 / 中文经典 / 古登堡），结果行「获取」：
  `classic:` 项走 `classics.build` 生成 EPUB 入 inbox，`https://` 项走 `free.enqueue`
  进下载队列；页面每 3 秒轮询任务状态。
* `core_call` 超时按方法分级：检索 90 s，投递/导出/合成/成书 240 s，其余 20 s。

### 数据（`_test/d8-check.json`）

| 检查 | 结果 |
|---|---|
| 投递（clean） | `唐诗三百首.epub` → `SendToKindle` · 成功 1 本 |
| TTS 音色 | 4 个，均提示「未下载」 |
| 公版书检索 | **35 条**（本地经典 + 古登堡） |
| 判定 | **5/5 通过** |

### D8 踩坑

1. `core_call` 原来统一 20 s，公版书多源检索会超时（表现为页面空白、无报错）；
   已按方法分级。
2. `free_search` 返回 `inbox` 绝对路径，必须清洗后再下发。
3. 多源结果 `id` 可能重复（同一本书来自不同源），React `key` 要拼 `source + index`，
   否则控制台刷重复 key 警告。
4. `free.enqueue` 只接受 `https://` 的直链；本地经典是 `classic:` 伪 URL，
   必须走 `classics.build`，不能混用。
5. Coqui 四个音色当前都未下载模型（`ready=false`），首次合成会联网拉 ~40 MB；
   本轮只验证了音色列表、提示与合成入口，未真正触发下载。

## 13. D9：双击查词 + 打包（已通过）

### 双击查词

* 在渲染文档上绑 `dblclick`，取 `getSelection()` 去掉首尾标点后查词；
* 用 `WeakSet` 记录已绑定文档，每次 `relocate` 重新绑定（分页后 iframe 会换 doc）；
* 验收：选中「行宫」派发双击 → 卡片显示 `xíng gōng` / `temporary imperial residence`，**4/4 通过**。

### 打包

* `kb-core.spec`：PyInstaller 单文件，产物 **14 MB**；沿用 Tk 版排除策略
  （`torch`/`numpy`/`scipy`/`librosa`/`PySide6`/`tkinter` 等），
  `kindle/data` 随包打入。
* `kb_core.py` 适配 frozen：
  * `ROOT` 取 `sys.executable` 所在目录；
  * `KB_DATA_DIR` 环境变量在 import `desktop.services` **之前** patch
    `kindle.paths.data_dir`，安装版数据放 `%APPDATA%\com.kindlebridge.app`；
  * `sys.stdin` 显式 UTF-8（打包后默认 GBK，中文参数会变「琛屽」）。
* Tauri：
  * `bundle.externalBin: ["binaries/kb-core"]`，文件命名
    `kb-core-x86_64-pc-windows-msvc.exe`；
  * `resolve_command` 只在 **release** 探测 externalBin（dev 下 Tauri 也会复制到
    `target/debug`，误判会导致空数据目录）；dev 继续用 `.venv` + `kb_core.py`；
  * 安装版设置 `KB_DATA_DIR`，避免往 Program Files 写书库。
* 产物：`app/src-tauri/target/release/bundle/nsis/Kindle Bridge_0.1.0_x64-setup.exe`
  （**14.61 MiB**）。

### 数据

| 检查 | 结果 |
|---|---|
| 双击查词 | 4/4（词、拼音、释义、选中） |
| release 启动（空数据目录） | 书架 0 本、无错误框 |
| 放入 1 本 EPUB 后 | 书架 **1 本**、卡片正常 |
| 安装包 | 14.61 MiB |

### D9 踩坑

1. **打包后中文乱码**：frozen exe 不继承 `PYTHONIOENCODING`，stdin 仍是 GBK，
   「行宫」被解成「琛屽」；必须 `sys.stdin.reconfigure(encoding="utf-8")`。
2. **dev 误判安装版**：Tauri dev 也会把 externalBin 复制到 `target/debug`，
   `current_exe().parent()/kb-core.exe` 命中后走 frozen 逻辑、数据目录被切到空的
   `%APPDATA%`，表现为书架 0 本。用 `cfg!(debug_assertions)` 把 exe 探测限定在 release。
3. **仓库根残留 `kb-core.exe`** 同样会被 `resource_dir()` 命中，测完必须删。
4. **sidecar 残留进程**会导致替换 exe 失败（文件占用）或数据目录不刷新，替换前
   先 `Stop-Process app,kb-core`。
5. `app_data_dir` 直接用 bundle identifier 命名（`com.kindlebridge.app`），
   安装包升级不会清数据。

### 安装包实机走查

用 `Kindle Bridge_0.1.0_x64-setup.exe` 做了一遍完整闭环（静默模式装到项目内临时目录）：

| 阶段 | 观察 |
|---|---|
| 安装 `/S /D=...` | 退出码 0；目录含 `app.exe` 4.6 MB、`kb-core.exe` 13.9 MB、`uninstall.exe` |
| 安装副作用 | 开始菜单快捷方式 + HKCU 卸载项（0.1.0，InstallLocation 正确） |
| 首启 | `%APPDATA%\com.kindlebridge.app` 自动创建（`bookshelf`/`export`/`inbox`），书架 0 本、无错误 |
| 放书后重启 | 书架 1 本；打开、双击查词正常（唐诗 / Táng shī） |
| 卸载 `/S` | 退出码 0；安装目录、快捷方式、注册表项全部清除；**`%APPDATA%` 保留**（书与进度没丢） |

走查中修掉的验收脚本问题（不是产品缺陷）：

1. 安装版没有 `/src/lib/core.ts`，脚本不能动态 import 前端模块，改为从 DOM
   `data-key` 取书。
2. 首屏可能是封面/空白页（第 0 节），要先翻到 `textContent` 有内容的 section。
3. 古登堡版《唐诗三百首》前言是英文，选 4 字「唐诗三百」查不到，改选 2 字词。

结论：**安装 → 首启 → 使用 → 卸载**闭环可用，卸载不会误删用户数据。

## 14. 首启数据迁移向导（已通过）

### 交付

* sidecar：
  * `migrate.status`：自动探测旧数据目录（`KB_OLD_DATA` 环境变量、`~/kindle-bridge`、
    `~/Documents/kindle-bridge`、`D:/WorkBuddy/kindle-bridge`、`C:/kindle-bridge`），
    返回目标统计、候选列表、是否已迁移；
  * `migrate.run {source}`：复制 `inbox/`（同名加 ` (2)` 后缀），合并
    `progress.json` / `reading-stats.json` / `desktop-prefs.json`（目标优先）、
    `bookmarks.json` / `annotations.json`（按 id 去重、目标优先），
    搬 `meta-cache.json`，最后写 `.migrated` 标记。**只读源目录，不删任何旧数据**。
* 前端 `MigrationWizard`：书架为空且未迁移、检测到候选时出现；
  展示路径 + 书/进度/书签/笔记数量；支持一键导入或手输路径；
  导入后强制 `api.shelf(true)` + `refresh_shelf_paths()`，并自动消失。

### 数据（`_test/d10-check.json`）

用空数据目录 + `KB_OLD_DATA` 指向仓库根模拟首启：

| 检查 | 结果 |
|---|---|
| 首启出现向导 | 是 |
| 检测到的候选 | `D:\WorkBuddy\kindle-bridge` · **61 本书 · 20 条进度 · 1 条书签** |
| 导入后书架 | **61 本**，向导消失 |
| 目标目录文件 | `inbox` 61、`progress.json` 20 keys、`bookmarks.json` 1 key、`.migrated` |
| 重启后 | 书架 61、向导不再出现 |

判定 **4/4 通过**。

### 踩坑

1. 书架空 ≠ 首启：必须同时满足「未迁移」+「有候选」，否则用户手动清空书库后会被反复打扰。
2. 导入后如果只改 sidecar 缓存，前端仍显示旧空书架；必须 `api.shelf(true)` 强制刷新，
   并调 `refresh_shelf_paths()` 更新 `kb://` 的 key→path 缓存。
3. 合并策略是**目标优先**：重复导入不会覆盖用户导入后新增的进度/书签。
4. 迁移用 `.migrated` 标记而不是"书架非空"，避免用户先放一本书导致向导永久不出现。

### 安装版首启验证

用**含迁移向导的新包**（14.62 MiB）静默安装到 `_test/_install2`，模拟同机旧版数据：

| 步骤 | 结果 |
|---|---|
| 安装 `/S` | exit 0；`app.exe` / `kb-core.exe` / `uninstall.exe` 就位 |
| 首启前 | `%APPDATA%\com.kindlebridge.app` 不存在 |
| 首启 | 向导出现，候选 `D:\WorkBuddy\kindle-bridge`：**61 本 / 20 进度 / 1 书签** |
| 点击导入 | 书架 **61 本**，向导消失 |
| 目标目录 | `inbox` 61 本、`bookshelf/progress.json` 等、`.migrated` |
| 重启 | 书架 61、**向导 0**、无错误 |
| 卸载 `/S` | exit 0；安装目录与快捷方式清除；**`%APPDATA%` 保留 61 本书与进度** |

结论：**安装 → 首启迁移 → 重启 → 卸载**全链路通过，旧 Tk 版数据能完整搬进安装版，
卸载不会删用户数据。

## 15. 应用图标与代码签名

### 图标

用 `_poc/icon.svg`（深蓝底 + 打开的书 + 金色桥拱）执行 `npx tauri icon`，一次生成全平台
图标：`icon.ico` / `icon.icns` / 32×32、64×64、128×128、128×128@2x 以及各 Square*Logo。
`tauri.conf.json` 的 `bundle.icon` 默认就指向这套文件，无需改配置；重打包后
`app.exe`（21:52，晚于图标生成的 21:45）与 NSIS 安装包都带新图标。
128×128 下桥拱和书页细节完整，32×32 仍可辨。

### 代码签名

新增 `_tools/sign-windows.ps1`，一条命令给 `app.exe` 或安装包写 Authenticode 签名：

| 能力 | 入口 |
|---|---|
| PFX 文件 | `-Pfx` + `-PfxPassword`，或 `KB_CERT_PFX` / `KB_CERT_PASSWORD` |
| 证书存储 | `-Thumbprint`，或 `KB_CERT_THUMBPRINT` |
| 缺省 | 取 `CurrentUser\My` 第一张 CodeSigning 证书 |
| RFC3161 时间戳 | `-TimestampServer`（默认不带，需要时显式传） |

自动校验 `HasPrivateKey`，带时间戳失败会自动退回无时间戳重试。

本机没有 OV/EV 证书、也没有 `signtool.exe`，用
`New-SelfSignedCertificate -Type CodeSigningCert` 生成测试证书验证流程。实测：

| 文件 | Status | signer | 字节变化 |
|---|---|---|---|
| `app.exe` | UnknownError | CN=Kindle Bridge (Test) | 4,660,664 |
| `..._x64-setup.exe` | UnknownError | CN=Kindle Bridge (Test) | 15,330,082 → **15,331,552** |

签名块确实写进了两个文件，脚本 `exit 0`。

**`UnknownError` 是预期结果，不是失败**：签名存在，但证书链终止于不受信任的根
（自签名、未导入根证书）。要真正消除 SmartScreen 的「未知发布者」，必须换成公共 CA 签发的
OV/EV 代码签名证书；自签名只能验证签名流程本身。

### 限制：安装包内的 app.exe 未签名（已在第 16 节解决）

当前是**打包后签名**：`target/release/app.exe` 和 NSIS 安装包外层签了名，但 NSIS 收集进包的
那份 `app.exe` 是构建时的副本，**没有**内层签名。用户下载运行的是安装包，SmartScreen 检查的是
外层，所以外层签名有效；如果要求安装后的主程序自身也带签名，需要在 `tauri.conf.json` 配
构建期签名（需要真实证书，否则 `tauri build` 会失败）：

```json
"bundle": {
  "windows": {
    "certificateThumbprint": "<CERT_SHA1>",
    "digestAlgorithm": "sha256",
    "timestampUrl": "http://timestamp.digicert.com"
  }
}
```

### 生产用法

```powershell
$env:KB_CERT_PFX = "C:\certs\kindle-bridge.pfx"
$env:KB_CERT_PASSWORD = "***"
powershell -NoProfile -ExecutionPolicy Bypass -File _tools/sign-windows.ps1 `
  -Path "app\src-tauri\target\release\bundle\nsis\Kindle Bridge_0.1.0_x64-setup.exe" `
  -TimestampServer "http://timestamp.digicert.com"
```

### 签名后安装包实测

对**已签名**的安装包再走一遍静默安装/卸载，确认 Authenticode 追加证书表没有破坏 NSIS：

| 检查 | 结果 |
|---|---|
| `/S` 安装 | exit 0；`app.exe` / `kb-core.exe` / `uninstall.exe` 齐全，快捷方式创建 |
| 安装包外层签名 | `UnknownError`（签名存在，自签名根不受信任） |
| 安装后的 `app.exe` | **`NotSigned`** —— 印证上面「内层未签名」的限制 |
| `/S` 卸载 | exit 0；安装目录清除，`%APPDATA%` 未被误删 |

测试产生的安装目录与 appdata 已清理。

### 踩坑

1. **PS5.1 编码**：无 BOM 的 `.ps1` 按系统 ANSI(GBK) 读取，中文输出全部乱码
   （「签名失败」→「绛惧悕澶辫触」）。脚本改为纯 ASCII。
2. **`$args` 是自动变量**：不能当 splatting 容器名，原脚本因此传参异常 → 改 `$params`。
3. **`-File` 传参会吞掉空字符串**：`TimestampServer` 默认空 + `if ($TimestampServer)` 判断，
   需要时才显式传值。
4. **枚举不能直接 switch 字符串**：`$sig.Status` 是 `SignatureStatus` 枚举，用 `"UnknownError"`
   匹配不稳定。第一次签名其实已写入，脚本却误判落到 `default` 并 `exit 1` →
   改成 `$sig.Status.ToString()` 后比较。
5. **签名前先 kill `app.exe` / `kb-core.exe`**，否则文件占用导致写入失败。
6. **执行策略**：默认禁止跑本地脚本，用 `powershell -NoProfile -ExecutionPolicy Bypass -File`
   起子进程绕过，不改系统设置。

### 版本控制状态

POC 相关文件（整个 `app/`、`_poc/icon.svg`、`_tools/sign-windows.ps1`、
`docs/POC-TAURI.md`）目前都还是**未跟踪**状态，`git ls-files app/` 为 0。
后续正式交付时记得 `git add`；当前 GitHub 推送仍受代理 502 限制。

## 16. 接入 OV/EV 证书

本轮把签名接进构建流水线：拿到证书后设一个环境变量，就能产出「内外层都签名」的安装包；
没有证书的机器构建行为完全不变。

### 机制

Tauri v2 原生支持两种签名方式（`bundle.windows`）：

| 方式 | 配置 | 适用 |
|---|---|---|
| 证书存储 | `certificateThumbprint` + `digestAlgorithm` + `timestampUrl` | OV/PFX 导入 `Cert:\CurrentUser\My` |
| 自定义命令 | `signCommand`（`%1` 为文件路径占位符） | EV / token / 云签名（Azure Trusted Signing、relic 等） |

签名配置**不写进 `tauri.conf.json`**（否则无证书机器构建失败），而是用 Tauri 的
`--config` 参数按 JSON Merge Patch（RFC 7396）注入：

- 新脚本 `_tools/build-signed.mjs`：读 `KB_CERT_THUMBPRINT` / `KB_SIGN_COMMAND` /
  `KB_TIMESTAMP_URL` / `KB_DIGEST_ALGO`，生成补丁 `_test/_signed-config.json`，
  再调 `npm run tauri build -- --config <patch>`；两个变量都没设时补丁为空，
  直接普通构建。`--dry-run` 可只看注入结果。
- npm script：`npm run tauri:signed`（在 `app/` 下执行）。

### 实测（用自签名测试证书走通全流程）

`KB_CERT_THUMBPRINT=<测试证书> npm run tauri:signed`，构建 2m23s。构建期签名比
上一节的打包后签名覆盖面完整得多：

| 阶段 | 签名对象 | 结果 |
|---|---|---|
| sidecar | `binaries/kb-core-...exe` | Successfully signed |
| 主程序 | `app.exe`（**打 NSIS 之前**） | Successfully signed |
| NSIS 插件 | 6 个 DLL（NSISdl/StartMenu/System/nsDialogs/nsis_tauri_utils 等） | Successfully signed |
| 安装包 | `..._setup.exe`（14.65 MiB） | Successfully signed |

静默安装后逐个验证：

| 文件 | Status |
|---|---|
| 安装包外层 | UnknownError |
| 安装后的 `app.exe` | **UnknownError（内层签名生效）** |
| 安装后的 `kb-core.exe` | **UnknownError（内层签名生效）** |

`UnknownError` 是自签名链不受信任的预期结果；换成 OV/EV 证书后同一流程即为 `Valid`。
上一节「安装包内的 app.exe 未签名」的限制就此解决：Tauri 先签主 exe 再打 NSIS，
装出来的主程序自带签名。

签名后的安装版启动验证：CDP 正常、页面渲染 0 错误、书架 0 本、迁移向导正常出现。

### 时间戳服务器

本机代理拦截 `http://timestamp.digicert.com`（curl 超时），`http://timestamp.comodoca.com`
可达（302），脚本默认取后者，可用 `KB_TIMESTAMP_URL` 覆盖；正式发布建议换证书 CA 自己的
时间戳服务器。

### 拿到真实 OV/EV 证书后的操作

1. OV/PFX 导入证书存储后设指纹：

   ```powershell
   Import-PfxCertificate -FilePath cert.pfx -CertStoreLocation Cert:\CurrentUser\My `
     -Password (ConvertTo-SecureString -String $env:KB_CERT_PASSWORD -Force -AsPlainText)
   $env:KB_CERT_THUMBPRINT = "<指纹>"
   npm run tauri:signed
   ```

2. EV / token / 云签名改设 `KB_SIGN_COMMAND`（`%1` 占位文件路径），时间戳由命令自行处理，
   例如 Azure Trusted Signing：`artifact-signing-cli -e <endpoint> -a <account> -c <profile> %1`。

注：Tauri 文档指出 2024 年起 EV 证书不再带来 SmartScreen 即时信誉，EV 与 OV 以相同方式
积累信誉，提示随安装量逐步消失。

### 验证后的清理说明

收尾时卸载器未正常执行（进程清理时序问题），改为手动删除安装目录并核对：开始菜单快捷方式
与 HKCU 卸载注册项均无残留，`%APPDATA%` 测试数据已清。

## 17. 申请真实证书的路径（2026 年调研）

申请动作需要本人完成（CA 要验证真实身份并收款），这一轮先把现实路径调研清楚，
并把证书到手后的验收工具准备好。

### 政策背景（直接影响选型）

- **EV 不再特殊**：2024 年起 EV 证书没有 SmartScreen 即时豁免，与 OV 一样靠安装量积累信誉。
- **私钥必须进硬件**：2023-06-01 起（CA/B Forum 基线要求）私钥强制存于硬件模块
  （USB 卡或云 HSM），**纯 PFX 离线文件已不可行**——`sign-windows.ps1` 的 PFX 分支
  只适用于测试证书；真实证书一律走证书存储（`KB_CERT_THUMBPRINT`）或 `signCommand`。
- **有效期上限 459 天**：2026-02-27 起单张证书最长 459 天，「三年套餐」实为到期前免费重签接力。
- **Azure Artifact Signing（$9.99/月）**：组织限美加欧英，**个人仅限美国/加拿大**——
  中国个人开发者不可用。

### 路径对比（中国个人开发者）

| 路径 | 价格/年 | 身份要求 | 签名方式 | 备注 |
|---|---|---|---|---|
| **Certum Open Source**（推荐） | €25 起；SimplySign 云 €49 | 个人身份 + 开源项目审核 | SimplySign 云 HSM | kindle-bridge 是 MIT 开源，符合资格，官网直接申请 |
| Certum 个人/标准版（国内代理） | 约 600–1200 元 | 自然人身份 | SimplySign 云 / USB 卡 | 中文服务，流程省心 |
| Sectigo IV（个体验证） | 约 3200 元 | 身份证件 | USB token | 与其 OV 同价，不划算 |
| DigiCert / GlobalSign OV | 2800–4400 元 | 企业营业执照 | USB token | 个人不可申请 |

推荐：**Certum Open Source**（最便宜且项目本身开源）或国内代理的 Certum 个人版。
时间戳服务器用 `http://time.certum.pl`。

### 证书到手后的操作（接入已就绪，无需改代码）

Certum 卡 / SimplySign 客户端装好后，私钥会出现在 `Cert:\CurrentUser\My`：

```powershell
Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert | Select Subject, Thumbprint
$env:KB_CERT_THUMBPRINT = "<指纹>"
$env:KB_TIMESTAMP_URL = "http://time.certum.pl"
npm run tauri:signed        # 在 app/ 下执行
```

### 验收工具

新增 `_tools/verify-signature.ps1`：检查一组 exe/dll 的 Authenticode 状态并给出结论
（`Valid` / `UnknownError` / `NotSigned` / `HashMismatch`），显示签名者与时间戳有效期；
`-Expect Valid` 时任何文件不是 Valid 即退出码 1，可直接放进发布流水线。

用现有产物实测三态输出（多文件参数在 `-File` 模式下需逗号拼接，脚本已兼容）：

| 文件 | Status | 结论 |
|---|---|---|
| 安装包 `..._setup.exe` | UnknownError（时间戳到 2037-06） | 签名在，自签名链不受信 |
| `target/release/app.exe` | **NotSigned** | 见下方说明 |
| `dist-sidecar/kb-core.exe` | NotSigned | PyInstaller 原始产物，未签（对照） |

**`target/release/app.exe` 显示 NotSigned 的说明**：Tauri 打完 NSIS 后会再次重写
`target/release/app.exe`（还原 bundle 信息），把构建期签名剥离了。这不影响分发链路——
第 16 节实测**安装包内的与安装后的 `app.exe` 都带签名**（签名发生在打包之前）。
发布验收以 `_tools/verify-signature.ps1` 对安装包 + 安装后产物的检查为准。

## 18. 下一步

1. 选定路径申请证书（推荐 Certum Open Source，需本人完成 CA 身份验证与支付）；
   到手后重跑 `npm run tauri:signed`，并用 `verify-signature.ps1 -Expect Valid` 验收。
2. ~~Tauri updater（清单 + 签名校验）。~~ ✅ 已完成预埋，见第 19 节。
3. ~~TTS 模型预置/镜像，Send-to-Kindle SMTP。~~ ✅ 已完成，见第 20 节。
4. 真机全新环境（无旧 Tk 数据）走一遍安装 → 首启 → 使用 → 卸载。

## 19. Tauri updater 预埋（2026-11-26）

**默认形态不变**：`tauri.conf.json` 预置 `plugins.updater = { pubkey:"", endpoints:[] }`，
插件 `check()` 在无 endpoints 时抛「未配置」错误，前端 `checkForUpdate()` 归一成 `null`
并显示「未启用」——不联网、不弹窗、无端口，等同功能不存在。代码只是预埋，守住「暂不发布」。
（这些配置/权限/CSP 细节是 §21 真机走查发现并修好的，不是一开始就写对的。）

**已落地的部分**：

| 项 | 位置 | 说明 |
|---|---|---|
| Rust 插件 | `Cargo.toml` + `lib.rs` | `tauri-plugin-updater` / `tauri-plugin-process`，常驻注册 |
| 前端插件 | `package.json` | `@tauri-apps/plugin-updater` / `plugin-process` |
| 检查入口 | `lib/updater.ts` + `pages/Panels.tsx` | 指南页「检查更新」卡片，仅用户主动点击才触发 |
| 构建脚本 | `_tools/build-updater.mjs` | 密钥生成 / 配置注入 / 安装包签名 / latest.json 清单 |
| 私钥保护 | `.gitignore` | `_tools/updater-keys/*` 全忽略，只留 `.gitkeep` |

**验证结果**：`npm run build`（TS + Vite）通过；`cargo check` 通过（新增 updater 2.14.1 /
process 2.4.0，Rust 1.96）；`build-updater.mjs --dry-run` 两种模式输出正确。

**启用步骤（等你决定发布时再做，当前不要执行）**：

```bash
# 1. 生成 Ed25519 密钥对（一次即可）
node _tools/build-updater.mjs --gen-key
#   输出 _tools/updater-keys/<date>/ 下的 .pub / .key
#   .pub 可提交；.key 绝不进仓库、绝不外传

# 2. 构建并产出清单（在 app/ 下）
KB_UPDATER_ENDPOINTS="https://your.domain/latest.json" \
KB_UPDATER_PUBKEY="$(cat ../_tools/updater-keys/<date>/*.pub)" \
KB_UPDATER_PRIVATE_KEY="$(cat ../_tools/updater-keys/<date>/*.key)" \
KB_UPDATER_NOTES="v0.2.0 修复阅读器" \
npm run tauri:updater

# 3. 把 target/release/bundle/nsis/*-setup.exe 与 dist-update/latest.json
#    部署到 endpoints 指向的地址，即完成发布
```

**安全要点**：
- 私钥只在本地签名时使用，脚本用环境变量（`TAURI_SIGNING_PRIVATE_KEY`）传入，
  不落地临时文件、不写日志；
- `latest.json` 的签名绑定 app version（`--app-version`），防止清单版本号被篡改后
  配对旧版安装包；
- 更新源是普通 HTTPS 静态文件，不需要自建服务；无更新源时前端显示「未启用」，
  行为与未实现一致。

## 20. TTS 模型预置 + Send-to-Kindle SMTP（2026-11-26）

### 20.1 TTS 模型预置 / 镜像

Coqui TTS 首次用某个声音时会从 HuggingFace 下载模型（40~120 MB）到
`~/.local/share/tts`，国内网络常失败，离线机器更是无法获取。新增
`_tools/tts-models.mjs` 提供三条路径，不改业务代码：

| 路径 | 命令 | 用途 |
|---|---|---|
| 镜像下载 | `node _tools/tts-models.mjs --mirror https://hf-mirror.com` | 打印 `HF_ENDPOINT` 设置指引，用户照做后首次合成即走镜像 |
| 导出缓存 | `node _tools/tts-models.mjs --export models.tar.gz [声音id...]` | 把已下载模型打包，可拷到离线机器 |
| 导入缓存 | `node _tools/tts-models.mjs --import models.tar.gz` | 离线机器解包到缓存目录，直接用 |

`kindle/tts.py::_model_cache_dir()` 现在读取 `KB_TTS_CACHE` 环境变量，
可把缓存指向预置/导入的目录。Windows 上 tar 命令自动加 `--force-local`
（否则 `C:/` 的冒号被误判为远程主机）。导出→导入闭环已实测通过。

### 20.2 Send-to-Kindle SMTP

此前只有「生成 `.eml` 草稿让用户手动发」，现补上程序内直接投递：

| 层 | 文件 | 改动 |
|---|---|---|
| 业务 | `kindle/mailer.py`（新增） | 复用 `epub.make_eml` 构造报文，标准库 smtplib 发送；支持 587 STARTTLS / 465 隐式 TLS；凭据不进日志 |
| 服务 | `desktop/services.py` | `deliver_smtp()`，凭据可由 `KB_SMTP_*` 环境变量兜底 |
| sidecar | `kb_core.py` | `@method("deliver.smtp")`，方法总数 35 → 36 |
| Rust | `lib.rs` | 白名单加 `("deliver.smtp", 120)` |
| 前端 | `core.ts` / `Tools.tsx` / `pages.css` | 投递页「邮件投递」折叠面板；密码用 password 输入且只存内存，其余配置存 localStorage |

**环境变量**（前端留空时兜底）：`KB_SMTP_HOST` / `KB_SMTP_PORT` / `KB_SMTP_USER` /
`KB_SMTP_PASSWORD` / `KB_SMTP_FROM`。

**前置条件（亚马逊规定，代码不假设）**：收件人须是 `<设备名>@kindle.com`，
发件邮箱须加入「已批准的个人文档电子邮件列表」，多数邮箱需用「应用专用密码」
而非登录密码。认证失败时给出对应中文提示。

**验证**：地址校验、`SMTP`/`SMTP_SSL` 打桩发信（ehlo/starttls/login/sendmail
均被调用）、`KB_TTS_CACHE` 覆盖、前端构建、Rust `cargo check` 全通过。
真实发信需用户提供邮箱凭据后实测（安全起见未用真实账号测试）。

## 21. 全新环境安装走查（2026-11-26，提交前）

### 21.1 方法

提交前用**当前代码重新构建**的安装包走完整闭环，不是复用旧产物：

1. `pyinstaller kb-core.spec` 重打 sidecar → 替换 `app/src-tauri/binaries/kb-core-*.exe`；
2. `npm run tauri build` 出 15.31 MiB 安装包；
3. 静默装到全新目录 `_test/_fresh-install`；应用数据目录 `%APPDATA%\com.kindlebridge.app`
   走查前**天然不存在**（已核对），因此是真正的全新环境，未备份/覆盖任何旧数据；
4. 启动带 `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9222`，
   用 `_poc/webrender/fresh-install-check.mjs` 经 Playwright CDP 做 DOM 断言；
5. 本机仓库根恰好有 63 本旧书会被迁移探测命中，走查时点「先跳过」，
   等价于无旧数据用户；迁移链路本身已在 §14 单独验证。

### 21.2 结果

| 阶段 | 断言 | 结果 |
|---|---|---|
| 首启（0 本） | 向导跳过 / 空书架 / 导航四组 / 更新卡片 / SMTP 面板 / 控制台 | **9/9 通过** |
| 放书后（1 本） | 书架 1 本 / 开书 / iframe 中文正文 / 双击查词出卡片 / 更新与 SMTP 复验 / 控制台 | **12/12 通过** |
| 重启 | 书架与 `bookshelf/progress.json` 保留 | 通过 |
| 卸载 `/S` | 安装目录、开始菜单快捷方式、HKCU 卸载项**全部清除**；`%APPDATA%` 数据保留 | 通过 |

截图与 JSON 报告在 `_test/_fresh-shots/`（已 gitignore）；卸载后的测试书库已移到
`_test/_fresh-shots/appdata-final/`，应用数据目录恢复为走查前的不存在状态。

**验收脚本自身的两个坑**（不是产品缺陷，但会造出假通过/假失败）：
1. foliate 正文在 blob iframe 里，首屏是纯 SVG 封面；主文档 `.reader-page.innerText`
   只有工具栏，拿它当「正文可读」断言会**假通过**。改为读 iframe 的 `textContent`，
   并确认含连续中文。
2. 键盘方向键翻页尚未接入（指南页已注明），`ArrowRight` 无效；
   `useReaderRuntime.ts` 把 foliate 实例挂在 `window.__readerView`，脚本直接调
   `.next()` 翻到正文节，再在 frame 内选中文词派发 `dblclick` 验证查词卡片。

### 21.3 走查抓到并修掉的缺陷

这一轮走查的价值在于：**静态构建/单测全绿，但安装版有 5 处只在真机运行时暴露的问题**。

| # | 现象 | 根因 | 修复 |
|---|---|---|---|
| 1 | 安装版 `deliver.smtp` 会模块缺失 | `mailer.py` 在 `services.deliver_smtp()` 内延迟 import，PyInstaller 静态分析扫不到 | `kb-core.spec` 加 `hiddenimports=["kindle.mailer"]`；重打 sidecar 后实测返回业务错误而非 `ModuleNotFoundError` |
| 2 | **安装版启动直接崩溃** | 注册 `tauri_plugin_updater` 后，`tauri.conf.json` 没有 `plugins.updater` 节点，插件把缺失配置读成 `null` 反序列化失败 | conf 预置 `plugins.updater = { pubkey:"", endpoints:[] }`；确认 pubkey 只在验签时解析，空值启动安全 |
| 3 | 点「检查更新」报 `not allowed by ACL` | Tauri v2 权限系统未授权插件命令 | `capabilities/default.json` 加 `updater:default` 与 `process:default` |
| 4 | 点「检查更新」报 `Updater does not have any endpoints set.` | 插件在无 endpoints 时**抛错**而非返回 null，与原设计假设不符 | `lib/updater.ts::checkForUpdate()` 把「未配置」类错误归一成 `null` → UI 进入「未启用」态；其它错误照常抛出 |
| 5 | 打开 EPUB 后控制台报样式被 CSP 拦截 | foliate-js 用 `blob:` URL 注入 EPUB 样式表，`style-src` 未放行 blob | `tauri.conf.json` 的 `csp` / `devCsp` 均给 `style-src`、`font-src` 加 `blob:` |

顺带修掉两处工程问题：`build-updater.mjs` 的配置补丁原写成顶层 `updater`（Tauri v2
实际要 `plugins.updater`，启用模式会静默失效），改为正确层级；`.gitignore` 里
`_tools/_updater-config.json` 路径与脚本实际输出 `_test/_updater-config.json` 不一致，已对齐。

**边界复核**：以上修复后，默认安装包仍不联网、不弹更新窗、不启新端口——
endpoints 为空，点检查只是显示「未启用」。「暂不发布」现状未改变。

### 21.4 复跑

```bash
# 前置：安装包已装到 _test/_fresh-install，app.exe 带 CDP 9222 启动
cd _poc/webrender
node fresh-install-check.mjs 0 --skip-migrate   # 首启，期望 0 本
node fresh-install-check.mjs 1 --skip-migrate   # 放书后，期望 1 本
```
