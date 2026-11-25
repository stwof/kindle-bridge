# Kindle Bridge（Tauri 版）优化方案

> 范围：安装/首启流程、代码结构、界面。发布相关（签名/商店/updater）不在本方案内。
> 现状数据基于 2026-11-25 盘点。

## 0. 现状盘点

| 模块 | 规模 | 问题 |
|---|---|---|
| `app/src/App.css` | 987 行（占前端 32%） | 单文件、`.mini` 按钮样式 5 处重复、token 只有零星几个 |
| `app/src/pages/Reader.tsx` | 590 行 / 26 hooks | 巨石组件：阅读器 + 进度迁移 + 书签 + 笔记 + 查词全在一个函数里 |
| `app/src/pages/Tools.tsx` / `Panels.tsx` | 449 / 330 行 | `Panel`、`Stat`、空态在各文件重复定义 |
| `app/src/lib/core.ts` | 309 行 | 每个 API 手写 invoke 包装 + 重复错误处理 |
| `kb_core.py`（sidecar） | 871 行 / 35 个方法 | 35 条 `(params) -> ...` 同签名函数 + 35 条手动映射表 |
| `lib.rs` | 319 行 | 35 条白名单 + 超时 match 两处各维护一遍；d1–d4 报告测试遗留 |
| 首启流程 | Migration 向导 | 空书架 + 向导各自为政，空书架无引导 |
| NSIS 安装 | 默认配置 | 多语言选择页默认弹出，未收敛为中文 |

测试遗留：顶栏 `TAURI · D8` 硬编码；`window.__shelf/__lastMeta/__readerView` 验收入口
散落 4 处；`write_report` + Rust d1–d4 映射仅用于验收。

---

## 1. 主线 A：安装与首启流程精简

### A1. NSIS 安装向导收敛（低风险，半天）

**改什么**：`tauri.conf.json` 增加：

```json
"nsis": {
  "languages": ["SimpChinese"],
  "displayLanguageSelector": false,
  "installMode": "currentUser"
}
```

**效果**：向导从「语言选择 → 欢迎 → 目录 → 安装」减到「欢迎 → 目录 → 安装」，
全程中文；显式声明 per-user 免管理员弹窗。
**风险**：几乎为零；重跑一次 `tauri:signed` 并静默安装即可验证。

### A2. 首启「一条流」（中风险，1–2 天）

**改什么**：`Migration.tsx` 从独立向导改为统一的 `Welcome` 首启流：

1. 检测旧数据（现有 `migrate.status`）→ 有候选 → 展示迁移卡片（保留现 UI）；
2. 无候选 → 空书架引导（「把书放进书库目录 / 拖入文件」+ 指南链接）；
3. 两态共用同一容器与视觉，完成即消失，逻辑不变（未迁移 + 书架空 + 有候选）。

**效果**：首启只有一个画面，用户不会同时面对「空书架」和「向导」两个概念。
**风险**：迁移判断条件写错会导致向导反复弹出或永不出现——用 `.migrated` 标记的
现有语义不动，只改展示层；`d10-check.mjs` 回归覆盖。

---

## 2. 主线 B：代码结构重构

### B1. kb_core.py 方法注册自动化（低风险，半天）

35 个 `m_*` 函数与 35 条映射表是纯样板。加一个装饰器：

```python
METHODS: dict[str, Callable] = {}

def method(name: str):
    def deco(fn):
        METHODS[name] = fn
        return fn
    return deco

@method("shelf.list")
def m_shelf_list(params: dict) -> list[dict]: ...
```

分发处只查 `METHODS`。**新增方法从「写函数 + 改映射表 + 改 Rust 白名单 + 改超时」
四处，减为「写函数 + Rust 表加一行」两处。** 不拆文件（871 行尚可接受），拆包留待方法数 >50。

**风险**：装饰器顺序导致漏注册——启动时自检：对照旧映射表全量断言一次（写个一次性脚本）。

### B2. lib.rs 白名单/超时合并 + 删测试遗留（低风险，半天）

- 白名单与超时 match 合成一张表：`const METHODS: &[(&str, u64)]`，一次查找同时完成
  「是否放行」和「超时多少」，两处维护变一处。
- 删除 `write_report` 命令与 d1–d4 报告映射（~40 行）；Reader.tsx 里对应
  `invoke("write_report")` 与 `__lastMeta` 等验收入口集中到一个 `lib/devhooks.ts`
  （保留功能，验收脚本仍可用，但代码只有一处）。
- 顶栏 `TAURI · D8` 改为读 `package.json` 版本或直接移除。

**风险**：白名单漏项导致某方法 CORE_DOWN——用 d1–d10 验收脚本全量回归兜底。

### B3. core.ts API 层收敛（低风险，1 天）

309 行里每个方法重复 `coreCall<T>(method, params)` 包装。收敛为：

```ts
async function call<T>(method: string, params?: object): Promise<T> {
  const r = await invoke("core_call", { method, params: params ?? {} });
  if (!r.ok) throw new CoreError(r.error);   // 统一错误类型
  return r.result as T;
}
export const api = { shelf: () => call<Book[]>("shelf.list"), ... };
```

**效果**：错误处理单点化（页面里的 try/catch 简化），API 表一目了然。
**风险**：极低；TypeScript 编译 + 现有页面不改调用方式。

### B4. Reader.tsx 拆分（中风险，2–3 天）

590 行 / 26 hooks 按职责拆四块，每块 <200 行：

| 新文件 | 内容 |
|---|---|
| `reader/useRuntime.ts` | foliate 加载、relocate、双击查词绑定（D3/D9 逻辑） |
| `reader/useProgress.ts` | 进度保存/恢复 + kb:→CFI 迁移（D3 逻辑） |
| `reader/useMarks.ts` | 书签 + 笔记增删跳转（D5 逻辑） |
| `reader/useDict.ts` | 查词状态机 + 面板渲染（D6/D9 逻辑） |

Reader.tsx 保留为纯组装层（布局 + 右侧面板 tab）。

**风险**：React 闭包与依赖数组是主要坑（Tk 版 MRO 教训的 React 等价物）。
**策略**：一次只拆一个 hook，拆完跑对应验收脚本（d3/d5/d6/d9），全部绿了再拆下一个。

### B5. App.css token 化 + 去重（低风险，1–2 天）

- `tokens.css`：颜色/间距/圆角/字号全部进 `:root` CSS 变量（现在只有 `--border/--text` 等零星几个）；
- 五处 `.mini` 按钮定义合并为一处；`Panel/Stat/空态/错误框` 样式各留一份；
- 按层拆三个文件：`tokens.css` → `base.css`（shell/按钮/表单）→ `pages.css`（各页面专属），
  按此顺序在 `main.tsx` 引入。

**效果**：987 行预计降到 ~650；改主题色只动 tokens。
**风险**：拆分时导入顺序错导致覆盖失效——tokens 必须最先引入；视觉回归跑 d7/d9 截图对比。

---

## 3. 主线 C：界面简洁化

### C1. 导航分组（低风险，1 天）

10 个平铺 tab 改为 4 组（顶栏加分隔线与组标签，不动路由 hash，验收脚本不受影响）：

| 组 | 页面 |
|---|---|
| 书库 | 书架 · 概览 |
| 阅读产出 | 笔记 · 生词 |
| 工具 | 投递 · 转换 · 导出 |
| 探索 | 公版书 · 朗读 · 指南 |

`App.tsx` 的 10 分支 if-else 路由同时改为 `Record<string, ComponentType>` 映射表。

**效果**：顶栏从 10 项减为 4 组 10 项，视觉密度降一半；加页面只需注册映射。
**风险**：极低——hash 不变，d9-pack 等脚本用 `location.hash` 导航，完全兼容。

### C2. 共享组件抽取（随 B3/B5 顺带完成）

`Panel`、`Stat`、`EmptyState`、`ErrorBox` 提到 `app/src/components/`，Panels/Tools/迁移向导
统一引用，空态文案与样式一致。

### C3. 细节打磨（P2，随做随改）

统一加载骨架（各页现在各自 `loading` 处理）；错误框统一图标与「重试」按钮；
书架卡片 hover/徽章细节；迁移向导按钮层级。

---

## 4. 落地顺序与预期效果

| 批次 | 内容 | 工作量 | 效果 |
|---|---|---|---|
| **P0** ✅ 已完成（2026-11-25） | A1 安装语言收敛、B1 装饰器注册、B2 lib.rs 合表 + 删遗留 | ~2 天 | 新方法接入点减半；安装向导少一页；删 ~120 行死代码 |
| **P1** ✅ 已完成（2026-11-25） | B3 API 收敛、B5 CSS token 化、C1 导航分组 + 路由表 | ~3 天 | CSS 987→~650 行；错误处理单点；顶栏 4 组 |
| **P2** ✅ 已完成（2026-11-25，进度恢复/迁移并入 useReaderRuntime 未单独拆 useProgress） | B4 Reader 拆分、A2 首启一条流（改为导航「阅读」入口）、C2/C3 组件抽取 | ~5 天 | Reader 580→组装层 170 行 + 4 模块；导航直达最近阅读 |

> 全部批次已完成（2026-11-25）。C2/C3 实施记录：共享组件落在 `components/ui.tsx`
> （Panel 含 onRetry 重试、Stat、ErrorBox、Loading）；各页错误态统一带「重试」；
> Library 的错误框接入 ErrorBox；指南页过时的「D7 阶段」文案更新。
> EmptyState 未抽组件（各处只是 `<p class="empty-state">文案</p>`，组件化收益为零）。

## 5. 风险与回归保障

| 风险 | 缓解 |
|---|---|
| 重构引入行为回归 | 现成回归资产：`_poc/webrender/d1–d10` 六个验收脚本 + `npm run build` 类型检查，每批次前后各跑一遍 |
| UI 重排破坏验收脚本的选择器 | `.book-card`、`.reader-panel`、hash 路由保持不变；必须改的类名同步改脚本并在批次说明中注明 |
| React hooks 拆分闭包 bug | B4 按「一 hook 一验收」推进，不一次性拆完 |
| sidecar 改动影响 Tk 版 | 不成立：kb_core.py 是 Tauri 专用，Tk 走 desktop/services.py；但改完需重打 kb-core.exe |
| 首启流改动导致向导反复弹出 | `.migrated` 标记语义不动，只改展示层；d10 脚本覆盖「导入后不再出现」 |
