# 阅读器排版引擎 PoC（Tk vs PySide6）· v3.0 决策门

日期：2026-11-22 · 版本：v2.3.0 · 脚本：`_poc/reader_bench.py`

## 1. 这个 PoC 回答什么

v3.0 要不要换 UI 框架，唯一的硬理由是**阅读器排版**。其余页面（书架、投递、转换、导出）
是表单与列表，Tk 完全够用；换框架真正换来的是 `QTextDocument` 这套成熟的排版引擎。
所以这里只测排版，不做第二个阅读器：

| 指标 | 含义 | 为什么重要 |
|---|---|---|
| `pages` | 一章被切成多少页 | 与 Tk 差异过大说明分页模型不同，迁移会改变用户进度体感 |
| `last_fill` | 最后一页填充率 | 越低越容易出现「翻过去是半页白」 |
| `layout_ms` | 排版一章的耗时 | 大章节（古籍整回一个 `<p>`）最容易卡 |
| `startup_ms` | 建窗口环境 + 字体初始化 | 冷启动第一印象 |
| `rss_mb` | 跑完一轮的常驻内存 | 常驻托盘场景敏感 |
| `sizes_mb` | 依赖体积 | 影响便携版与安装包大小 |

## 2. 方法（可复现）

```bash
# 基线（任何环境都能跑）
.venv\Scripts\python.exe _poc\reader_bench.py --only tk --json _test\poc-report.json

# 补齐 Qt 侧（需先装 PySide6）
.venv\Scripts\python.exe -m pip install PySide6
.venv\Scripts\python.exe _poc\reader_bench.py --json _test\poc-report.json
```

* 样本：`inbox/唐诗三百首.epub`（书架样本，2 章、正文 4181 显示行）；
  没有书架时脚本自动生成「240 段 × 3 章」的合成书，保证任何人跑出来的数可比。
* 页尺寸统一 `640 × 820`、字号 17、行高倍率 1.35；两种引擎喂**同一串纯文本**。
* 两侧都先做一次热身插入，避免把字体度量初始化算进排版耗时。

## 3. 实测数据

### Tk（当前实现，v2.3.0）

| 指标 | 数值 |
|---|---|
| 分页数 | 161 页 |
| 显示行数 / 每页容量 | 4181 / 26 |
| 末页填充率 | 0.808 |
| 排版耗时 | **778 ms** |
| 启动耗时 | 94 ms |
| 常驻内存 | 46 MB |
| 依赖体积 | ttkbootstrap 1.3 MB + Pillow 15.5 MB ≈ **17 MB** |

> 778 ms 是**单章 4181 行**这种极端情况（整本塞进一个 XHTML）。普通章节
> 只有数百行，实测在 10–40 ms 量级，所以日常翻页没有可感延迟；但它说明
> Tk 的分页测量是线性于行数的，古籍类书会明显吃时间。

### Qt（PySide6）

| 指标 | 数值 |
|---|---|
| 状态 | **未取到**：本机 pip 安装 PySide6（全量约 200 MB）在 SSL 中间人代理下下载 21 分钟未完成，已中止；`site-packages` 无残留 |

**没有数据就不下结论。** 这一格留空是刻意为之：填一个「估个大概」的数会污染决策。

## 4. 判定条件（先写死，避免事后挑数据）

`reader_bench.py` 里 `verdict()` 就是这段逻辑，四条里过三条才建议换：

1. 分页差异 ≤ 5%（`|qt.pages - tk.pages| / tk.pages`）
2. 排版快 2 倍以上（`qt.layout_ms * 2 <= tk.layout_ms`）
3. 末页填充率不劣于 Tk（`qt.last_fill >= tk.last_fill`）
4. 内存增量 < 150 MB

结论取值：`switch`（换）/ `stay`（不换）/ `pending`（数据不全）。

## 5. 当前结论：`pending`（暂不换，保持可换）

* 生产代码**继续用 Tk**。v2.3.0 已把阅读器收敛成 `desktop/epubdoc.py`（解析）
  + `pages/reader.py`（呈现）两层，换引擎时只需替换呈现层。
* 换框架的**成本侧**已经能量化：PySide6 全量依赖约 200 MB（对比当前 17 MB），
  安装包与冷启动都会明显变重；收益侧（排版速度、分页精度）在拿到 Qt 数据前无法量化。
* 决策门**保持打开**：装好依赖后重跑上面第二条命令，`_test/poc-report.json`
  的 `verdict` 会自动给出 `switch` / `stay`，不需要人再判断一次。

## 6. 如果最终决定换，迁移路径已经铺好

1. `epubdoc.py` 不动（纯标准库，与 UI 无关），章节 / 段落 / `kb:href:para:char` 定位串照旧。
2. 新写 `desktop/ui_qt/reader_view.py`：把「渲染 + 分页」换成 `QTextDocument`
   + `QTextBrowser`，其余交互（目录、书签、搜索、查词、朗读）复用现有逻辑。
3. 用 `QTextDocument.find()` 替代 DOM Range 高亮，搜索命中定位更稳。
4. 仅当 `pages` 差异 > 5% 时，才需要写一次「旧进度 → 新页」映射；
   现有进度存的是 `kb:href:para:char`，与引擎无关，默认不需要迁移。
5. 双轨一个版本：保留 Tk 阅读器作为「兼容模式」，稳定后再删。
