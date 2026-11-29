# 变更说明 · 2026-11-29

- **提交**：`a653567 fix: 阅读器加入翻页入口并消除启动黑窗口`
- **范围**：Tauri 安装版（React/TypeScript 前端 + Rust sidecar 启动层）
- **规模**：5 个文件，+132 / −4
- **状态**：已推送 `origin/main`，本地与远端 HEAD 均为 `a653567`

---

## 一、背景

安装版真机实测暴露两个问题：

1. **阅读器不能翻页**：阅读页只挂载了 `foliate-view`，没有任何翻页入口。此前验收脚本一直直接调用内部 API `window.__readerView.next()` 绕过 UI，因此功能缺口未被发现。
2. **启动时附带黑色命令窗口**：PyInstaller 打包的 `kb-core` sidecar 以 console 子系统编译（`console=True`），GUI 应用直接 spawn 时 Windows 会弹出一个终端窗口。

---

## 二、变更明细

### 1. 阅读器翻页（前端，4 个文件）

**新增 `app/src/pages/reader/usePageTurn.ts`（+73）**

- 键盘翻页：`← →`、`PgUp/PgDn`、`空格`；调用 foliate 的 `goLeft()/goRight()`，后者按 `book.dir` 自动处理 RTL。
- 正文位于 iframe 内，iframe 的 `keydown` 不冒泡到主文档，因此除 `window` 外，还给每节文档单独绑定监听，并用 `WeakSet` 去重（与 `useDict` 一致）。
- `isInteractive()` 屏蔽输入框、文本域、下拉框、按钮、链接与可编辑元素上的按键，避免误触发；组合键（Ctrl/Meta/Alt）与 `defaultPrevented` 事件直接跳过。
- 就绪判断以 `viewRef.current` 是否存在为准，而非等待 `rt` 状态——文档在 init 阶段就已绑定，那时 `rt` 尚未回传，用 `rt` 会导致监听永久禁用。

**修改 `app/src/pages/Reader.tsx`（+25 / −1）**

- 引入并调用 `usePageTurn(viewRef)`；`onDoc` 回调同时分发给查词 hook 与翻页 hook，保证每节 iframe 都绑上键盘监听。
- 正文下方新增翻页条 `.reader-pager`：左「‹ 上一页」、右「下一页 ›」，中间显示快捷键提示。
- 按钮点击后主动 `blur()`：否则焦点留在按钮上会被 `isInteractive()` 判定为交互控件，导致随后按键盘翻页失效。

**修改 `app/src/styles/pages.css`（+24 / −1）**

- `.reader-stage` 底部内边距由 `22px` 增至 `22px 22px 64px`，为翻页条留出空间。
- 新增 `.reader-pager`（绝对定位、居中贴底）、`.reader-pager .mini`（最小宽度 92px）与 `.pager-hint`（小字弱化提示）样式。

**修改 `app/src/pages/Panels.tsx`（+2 / −1）**

- 指南页快捷键说明由「翻页后续接入方向键」更新为实际可用的按键与按钮说明。

### 2. 消除启动黑窗口（Rust，1 个文件）

**修改 `app/src-tauri/src/sidecar.rs`（+8 / −1）**

- `#[cfg(windows)]` 引入 `CommandExt`，在 spawn 前设置 `creation_flags(0x0800_0000)`（`CREATE_NO_WINDOW`），只隐藏窗口，不改变 stdio。
- `stderr` 由 `Stdio::inherit()` 改为 `Stdio::null()`，避免 GUI 程序把 Python 日志丢给一个不存在的控制台。
- `stdin/stdout` 仍为 `Stdio::piped()`，JSON-RPC 通信不受影响。
- **未采用**改 PyInstaller spec 的 `console=False`：该方案会让 `sys.stdout` 变为 `None`，直接破坏 JSON-RPC 管道通信。

---

## 三、验证结果

| 项目 | 结果 |
|------|------|
| 前端 `npm run build` | 通过 |
| Rust `cargo check` | 通过 |
| `npm run tauri build` | 成功，NSIS 安装包 15.31 MiB（sha256 `aff08d80…`） |
| 静默安装 | 安装到 `C:\Users\stwof\AppData\Local\Programs\KindleBridge`，注册表/快捷方式正常 |
| 按钮翻页（CDP 真机） | 通过，阅读位置 fraction 8.6% → 8.8% |
| 键盘 `→` 翻页（CDP 真机） | 通过，fraction 8.8% → 9.1%；按钮点击后焦点自动释放 |
| 控制台错误 | 0 |
| 黑窗口 | `kb-core` 两进程 `MainWindowHandle = 0`，无终端窗口，JSON-RPC 正常 |

证据截图：`_test/_fresh-shots/reader-pager.png`

---

## 四、影响与注意事项

- **平台范围**：`CREATE_NO_WINDOW` 仅在 Windows 编译生效，其他平台不受影响。
- **日志可见性**：sidecar 的 `stderr` 现被丢弃；如需排查 Python 侧异常，临时改为写入文件或 `inherit()` 后重编。
- **按键作用域**：快捷键仅在阅读页生效，且不在输入控件上触发；按钮点击后失焦，保证键盘翻页连贯。
- **回归风险**：改动集中在阅读页 UI 与进程启动参数，不涉及业务层（`kb_core.py`）与数据结构，无需迁移用户数据。

---

## 五、交付物

- 安装包：`_release/Kindle Bridge_0.1.0_x64-setup.exe`（与本机已安装版本一致）
- 提交：`a653567`（已推送 `origin/main`）
- 相关文档：`docs/POC-TAURI.md` §21、`docs/FRESH-INSTALL-REPORT.html`
