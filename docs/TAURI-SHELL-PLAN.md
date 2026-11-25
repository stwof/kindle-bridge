# Tauri 空壳 + foliate 阅读页 · 实施方案

日期：2026-11-24 · 状态：方案待确认 · 前置：`docs/POC-FOLIATE.md`（渲染与性能已达标）

## 1. 这一版要证明什么

不是一次性重写产品，而是用 **3 天** 做一个能跑的最小壳，验证四件事：

1. Tauri 2 窗口里能稳定渲染 foliate 阅读页，且数据与 Edge PoC 一致（254 ms / 160 ms）。
2. Rust 壳能把「本地 EPUB 路径」安全地交给 WebView，不让前端直接碰文件系统。
3. 现有 Python 核心能以 sidecar 形态被调用，返回真实书架并打开书。
4. 打包后安装包 ≤ 60 MB、冷启动 ≤ 1.5 s。

四项都过，才进入全量 UI 迁移；任一项不过，回到 Tk 或改 Electron。

## 2. 总体架构

```
┌─────────────────────────────────────────────────────────┐
│ Tauri 2 窗口（Windows，WebView2 / Chromium）              │
│                                                         │
│  React 19 + Vite + TS + Tailwind                        │
│    ├─ 书架页（调用 core.shelf.list）                     │
│    └─ 阅读页（<foliate-view> + FoliateReader 封装）      │
│                 │                                       │
│                 │ fetch http://kb.localhost/book/<id>    │
│                 ▼                                       │
│  自定义 kb:// 协议（Rust，支持 Range，路径白名单）         │
└────────────────┬────────────────────────────────────────┘
                 │ invoke("core_call", {method, params})
                 ▼
┌─────────────────────────────────────────────────────────┐
│ Rust 壳（src-tauri）                                     │
│  ├─ sidecar.rs：spawn / stdin 写 / stdout 按行读          │
│  ├─ 请求路由：id → oneshot，超时 10 s                     │
│  └─ 协议处理：kb:// → 只允许 bookshelf 下已登记的书        │
└────────────────┬────────────────────────────────────────┘
                 │ JSON Lines over stdio
                 ▼
┌─────────────────────────────────────────────────────────┐
│ Python sidecar（kb-core.exe，PyInstaller）                │
│  复用：kindle/ · desktop/epubdoc.py · desktop/services.py │
│  方法：shelf.list / book.meta / progress / dict / convert │
└─────────────────────────────────────────────────────────┘
```

## 3. 目录结构

新前端单独放 `app/`，不动现有 `desktop/`，保证 Tk 版随时可回退。

```
kindle-bridge/
├─ app/                          # 新前端（新增）
│  ├─ src/
│  │  ├─ main.tsx
│  │  ├─ App.tsx                 # 路由：library / reader
│  │  ├─ lib/core.ts             # core_call 封装 + 超时/重试
│  │  ├─ lib/foliate.ts          # FoliateReader（每书重建 view）
│  │  ├─ lib/theme.ts            # 现有 READER_THEMES 映射为 CSS 变量
│  │  ├─ pages/Library.tsx
│  │  └─ pages/Reader.tsx
│  ├─ src-tauri/
│  │  ├─ src/main.rs
│  │  ├─ src/sidecar.rs
│  │  ├─ src/book_protocol.rs    # kb:// + Range
│  │  ├─ tauri.conf.json
│  │  ├─ capabilities/default.json
│  │  └─ binaries/kb-core-x86_64-pc-windows-msvc.exe
│  ├─ package.json
│  └─ vite.config.ts
├─ kb_core.py                    # sidecar 入口（新增，薄封装）
├─ kindle/ · desktop/epubdoc.py · desktop/services.py   # 原样复用
└─ _poc/webrender/               # 已有 PoC，保留作对照
```

## 4. 关键技术决策

| 决策 | 选择 | 理由 |
|---|---|---|
| 壳 | Tauri 2.x（Rust） | 体积 ~10 MB，用系统 WebView2；Electron 150 MB+ 与轻量定位冲突 |
| 前端 | React 19 + Vite + TypeScript | 生态与模板最多；Vite 构建快 |
| 样式 | Tailwind 3.4 + 少量自建组件 | 不引 Radix/shadcn 全套，控制体积与依赖 |
| 状态 | zustand | 书架/阅读进度/主题跨页共享，比 Context 少重渲染 |
| 本地文件 | **自定义 `kb://` 协议** | 只暴露 bookshelf 白名单；自己实现 Range，避免 asset 协议 scope 跨平台差异 |
| 核心 | Python sidecar + JSON-RPC | 9.9k 行核心零重写；后续可逐模块换 TS |
| 阅读器 | foliate-js（MIT） | 已验证中文渲染/CFI/性能；不碰 AGPL 的 Koodo/Readest 代码 |
| 进度 | CFI 为主，章节+百分比展示 | PoC 已证明页数与 Tk 不可比，绝对页码会误导 |

**必须遵守 PoC 的三个结论**（否则会重复踩坑）：

1. 每打开一本书**重建** `<foliate-view>`，不复用同一个实例（iframe 不重绘）。
2. `goTo()` 传数字或 CFI 字符串，不传 `{ index }`。
3. 正文 `body` 保留 4–6 px 安全内边距，且不要覆盖 paginator 给 `html` 的左右 padding。

## 5. IPC 协议（JSON Lines over stdio）

请求 / 响应：

```json
{"id": 1, "method": "shelf.list", "params": {}}
{"id": 1, "ok": true, "result": [{"id": "b1", "title": "唐诗三百首", "ext": ".epub"}]}
{"id": 1, "ok": false, "error": {"code": "NEED_CONVERT", "message": "需要 Calibre"}}
```

事件（sidecar 主动推送，无 id）：

```json
{"event": "task.progress", "data": {"id": "t1", "progress": 0.45}}
```

方法表（第一期只做前 6 个）：

| 方法 | 入参 | 出参 | 备注 |
|---|---|---|---|
| `ping` | — | `{version, ok}` | 启动健康检查 |
| `shelf.list` | — | `Book[]` | 合并手动书目，沿用 `services.shelf()` |
| `book.meta` | `{id}` | `{title, author, chapters, toc, path}` | `path` 只给 Rust，不下发前端 |
| `book.progress.get` | `{id}` | `{cfi, chapter, fraction}` | 无记录返回 `null` |
| `book.progress.set` | `{id, cfi, chapter, fraction}` | `{ok}` | 前端 relocate 去抖 1 s |
| `dict.lookup` | `{word}` | `{entries[]}` | 复用 CC-CEDICT |
| `convert.text` | `{text, mode}` | `{text}` | 简繁转换 |
| `tts.speak` | `{text, voice, rate}` | `{ok}` | 第二期 |
| `task.cancel` | `{id}` | `{ok}` | 长任务（转换/下载） |

错误码：`NOT_FOUND` / `INVALID_ARG` / `NEED_CONVERT` / `IO` / `TIMEOUT` / `CORE_DOWN`。

Rust 侧实现要点：

* `Mutex<ChildStdin>` 写；独立线程 `BufReader::lines()` 读，按 `id` 投递到 `HashMap<u64, oneshot::Sender>`。
* 默认超时 10 s；超时返回 `TIMEOUT` 并**不**杀 sidecar（长任务走 `task.progress`）。
* 启动失败重试 3 次（间隔 300 ms），仍失败则前端显示「核心未启动」并提供重试按钮。
* 窗口关闭时 `child.kill()`，避免僵尸进程。

## 6. 阅读器封装（`lib/foliate.ts`）

```ts
export interface ReaderHandle {
  open(url: string): Promise<{ title: string; sections: number }>
  goTo(target: string | number): Promise<void>
  next(): Promise<void>
  prev(): Promise<void>
  pages(): number
  cfi(): string | null
  onRelocate(cb: (loc: { cfi: string; fraction: number; index: number }) => void): () => void
  setTypography(o: { fontSize: number; lineHeight: number; theme: ReaderTheme }): void
  destroy(): void
}
```

* 容器尺寸变化由 paginator 自带 `ResizeObserver` 处理；React 侧只负责给固定尺寸的宿主 div。
* 双页：给 `<foliate-view>` 设 `max-column-count="2"`，窄屏回落到 1。
* 主题：`renderer.setStyles([css])` 注入背景/文字/链接色，变量从现有 `READER_THEMES` 导出 JSON。
* 进度写入：`relocate` 事件 → 去抖 1 s → `book.progress.set`。

## 7. 安全边界

1. **CSP**（`tauri.conf.json` → `app.security.csp`）：
   `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; frame-src blob:; connect-src 'self' http://kb.localhost`
   —— 不允许 `unsafe-eval`、不允许远程脚本；EPUB 内脚本无法执行。
2. **`kb://` 白名单**：只允许 `bookshelf/` 下、且已在 `manual-books.json`/扫描结果登记的书；路径做 `canonicalize()` 后前缀校验，拒绝 `..`。
3. **前端拿不到绝对路径**：`book.meta` 返回 `id`，实际路径只在 Rust 内存里映射。
4. **sidecar 只监听 stdio**：不开端口、不联网；需要网络的下载/公版书功能保持可选、默认关闭。

## 8. 打包

* sidecar 命名必须是 `kb-core-<target-triple>.exe`，放 `src-tauri/binaries/`；
  `tauri.conf.json` 里 `bundle.externalBin: ["binaries/kb-core"]`。
* PyInstaller 复用现有 spec，入口改 `kb_core.py`，排除 TTS/torch/PySide6（沿用现有排除项）。
* 安装器：NSIS；WebView2 依赖 Win10 1803+ 系统自带，不捆绑离线包。
* 预估：Rust 壳 8–12 MB + sidecar 25 MB，NSIS 压缩后 **30–40 MB**。

## 9. 三天排期与验收

| 天 | 交付 | 验收 |
|---|---|---|
| D1 | Tauri 空壳 + React 书架占位 + `kb://` 协议 + foliate 打开一本真实 EPUB | 640×820 下页数/耗时与 PoC 偏差 ≤10%；无 CSP 报错 |
| D2 | `kb_core.py` + `shelf.list` / `book.meta` 打通；点击书架打开书；进度读写 | 60 本书架首屏 <1 s；打开书 <1 s；重启后进度恢复 |
| D3 | 打包 NSIS；量安装包/冷启动/内存；`kb:` → CFI 抽样映射 | 安装包 ≤60 MB；冷启动 ≤1.5 s；20 个旧进度串映射成功 ≥18 |

D3 结束写 `docs/POC-TAURI.md`，用同一套「先写死判定」的方式给结论。

## 10. 风险与备选

| 风险 | 影响 | 备选 |
|---|---|---|
| Rust 工具链装不上（网络/VS Build Tools） | 阻塞 D1 | 先用 Electron 验证链路，Tauri 延后 |
| `kb://` 的 Range 实现不被 zip.js 接受 | 打不开书 | 退回 `asset:` 协议 + scope；或把 EPUB 解包到临时目录用目录 loader |
| WebView2 老版本（Win10 早期）不支持某些 CSS | 排版异常 | 安装器检测并提示升级；或降级 Tailwind/字体特性 |
| PyInstaller 产物被杀毒误报 | 用户装不上 | 代码签名；或改用 `python-build-standalone` + 目录分发 |
| 页码体感变化引发用户困惑 | 产品投诉 | UI 改为「章节 + 百分比」，首次迁移弹一次说明 |

## 11. 不在本期范围

* 全量 10 个页面迁移（投递/转换/朗读/导出/笔记/指南）——D3 通过后按现有页面优先级排。
* 手机端：Tauri 2 可编译，但 Python sidecar 在移动端不可用，核心需 TS 重写，单独立项。
* 云同步、AI 功能。

## 12. 许可

* foliate-js：MIT，可闭源商用。
* Tauri / React / Vite / Tailwind：MIT 或 Apache-2.0。
* 不复制 Koodo Reader / Readest 的 AGPL 代码；仅参考交互与信息架构。
