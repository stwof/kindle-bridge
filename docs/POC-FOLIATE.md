# foliate-js 中文阅读 PoC（Tk → Tauri 决策门）

日期：2026-11-24 · 版本：v2.4.0 · 脚本：`_poc/webrender/`
数据：`_test/poc-foliate.json` · 截图：`_test/poc-foliate-tangshi.png`、`_test/poc-foliate-honglou.png`

## 1. 这个 PoC 回答什么

用户提出「不要 Tk，换现代化框架」。Qt 路线已有结论（`POC-PYSIDE6.md`：stay，分页差 13%、依赖 650 MB），
所以这次只验证 Web 渲染栈的可行性：**foliate-js（MIT）在 Chromium/WebView2 里的中文分页、性能与定位**。

选它不是拍脑袋：Koodo Reader（Electron + React，AGPL-3.0）与 Readest（Tauri 2 + Next.js，AGPL-3.0）
都用 foliate-js 渲染，但它们的应用代码是 AGPL，不能闭源复用；foliate-js 本身是 MIT，可以单独用。

## 2. 方法（可复现）

```bash
cd _poc/webrender
npm i
node measure.mjs
```

* 引擎：`foliate-js@1.0.1`，浏览器 Edge 157（Chromium，与 WebView2 同内核），headless。
* 视口：`640 × 820`，字号 17 px，行高 1.35，与 Tk PoC 的参数一致。
* 样本：`inbox/唐诗三百首.epub`（短章多、320 目录）、`inbox/紅樓夢 - Xueqin Cao.epub`
  （12 章、单段最长 4.8 万字，专打极端排版）。
* 每本书独立加载页面（复用同一个 `foliate-view` 时 iframe 不重绘，会量到上一本）。
* 逐节 `goTo(i)` 并统计 `renderer.pages`、渲染耗时、每节字数；再生成 CFI 并 `resolveCFI()` 回跳。
* 截图固定在第一个正文节（封面/版权页不算）。

## 3. 实测数据

| 指标 | 唐诗三百首 | 红楼梦 | Tk 基线（参考） |
|---|---|---|---|
| 节数 | 3 | 13 | 12 章 / 2 章 |
| 分页总数 | **50** | **988** | 161（整本 4181 行）/ 135（第 1 章） |
| 每页字数 | ~660 | ~880 | ~208（短句多、按字符断行） |
| 最慢节渲染 | **254 ms** | **160 ms** | 778 ms（4.8 万字极端章） |
| 页面冷启动 | 113 ms | 415 ms | 94 ms（Tk 建窗） |
| 翻页均值（10 次） | 110 ms | 111 ms | < 10 ms（无动画） |
| JS 堆 | 7.5 MB | 5.6 MB | 46 MB（整进程 RSS） |
| CFI 生成 → 解析 | ok | ok | 自有 `kb:href:para:char` |

> 口径说明：Tk 的 pages 是「显示行数 ÷ 每页行数」，foliate 是 CSS 多栏实际分页，**两者不是同一个模型**，
> 不能直接套用「差异 ≤5%」。上表把两边都列出来，是为了说明体感差异，而不是判 foliate 失败。

## 4. 判定（先写死，避免事后挑数据）

| 条件 | 实测 | 结果 |
|---|---|---|
| 中文分页与 Tk 差异 ≤ 5% | 50 vs 161（-69%）；988 vs 135（+632%） | **✗ 不适用** |
| 极端章节首屏 < 300 ms | 254 ms / 160 ms | ✓ |
| 冷启动 < 1.5 s | 0.11–0.42 s（页面 ready） | ✓ |
| 安装包 < 60 MB | 未构建；估算 Tauri 壳 ~10 MB + Python sidecar ~25 MB + 系统 WebView2 | 待验证 |
| 旧进度 → CFI 无损 | CFI 生成/解析通过；`kb:` → CFI 转换器尚未实现 | 部分 |

## 5. 结论：**有条件迁移**（技术可行，页码体感是唯一产品级阻碍）

1. **渲染与性能达标**：中文排版正常，标点/换行无异常；最慢节 254 ms，比 Tk 的 778 ms 快约 3 倍；
   CFI 可生成、可回跳，具备做书签/笔记/高亮的基础。
2. **页码不能沿用**：foliate 每页约 660–880 字，Tk 约 208 字，同一本书页数差 3–7 倍。
   迁移后**不要**再向用户展示「第 N 页 / 共 M 页」，改为「章节 + 章节内百分比」，
   或同时显示两者但以章节为主。这是产品决策，不是技术缺陷。
3. **翻页 110 ms** 比 Tk 慢，但 Tk 是无动画瞬切；Web 侧这 110 ms 包含过渡帧，视觉上可接受。
4. **安装包**预计 35–40 MB（现 25 MB），在可接受范围；需真实构建确认。

## 6. 已踩到的坑（迁移必读）

1. **CSP 必须禁内联脚本**：foliate 的 README 明确要求用 CSP 限制脚本，否则 EPUB 内的脚本可执行。
   PoC 里内联 `<script type="module">` 直接被 CSP 拦掉，必须拆成外部文件。Vite 构建也要关 inline。
2. **`goTo({ index })` 不生效**：README 说接受 path / section index / CFI，实际要传**数字**，
   传对象会走 `resolveHref()` 并抛 `href.split is not a function`。
3. **复用 view 打开第二本书不重绘**：`view.open()` 后 iframe 仍显示上一本，截图/内容都会错。
   工程上要么每次 open 重建 `<foliate-view>`，要么显式销毁 renderer。这是最容易踩的坑。
4. **Chromium 列首字形被裁**：把 `html/body` 的 padding 覆盖成 0 后，`Title:` 会显示成 `itle:`。
   解决：不要碰 paginator 给 `html` 的左右 padding；正文 `body` 额外加 4–6 px 安全边距。
5. **分页器会往正文注入 `#pg-header` / `#pg-footer`**：取正文锚点时必须排除，否则 CFI 会指向页脚。

## 7. 下一步（按顺序，先补工具链再搭壳）

1. 装 Rust 工具链（rustup + VS Build Tools，约 1–2 GB）——当前机器没有 `cargo`。
2. 搭 Tauri 2 + React + Vite 空壳，内嵌 640×820 的 foliate 阅读页，确认 WebView2 下与 Edge 数据一致。
3. Python sidecar：定义 JSON-RPC（`shelf` / `open` / `convert` / `dict` / `tts`），
   用 PyInstaller 打包现有 `kindle/` + `services.py`，测冷启动与 IPC 延迟。
4. 写 `kb:href:para:char` → CFI 映射器，抽 20 本样本验证无损；UI 进度改为「章节 + 百分比」。
5. 真实打包（NSIS/MSI），量安装包、内存、冷启动；五项判定全过再全量迁移。

## 8. 许可声明

* foliate-js：MIT，可闭源商用。
* Koodo Reader / Readest：AGPL-3.0。本项目**不复制**其应用代码，只参考信息架构与交互。
* 若未来需要参考其实现，必须整体以 AGPL-3.0 开源，不能保持闭源。
