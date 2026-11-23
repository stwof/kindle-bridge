# P3 交付说明（v2.4.0）

本文件对应 `docs/UI-REVIEW-2026-11-22.md` 第 7 节的 P3 三项。逐条给出
「做了什么 / 怎么用 / 怎么验 / 还差什么」。默认形态仍是零云本地桌面程序：
不启 HTTP、不占端口、不调用浏览器。

## P3-13 插件化（书源 / 格式 / 主题 / 词典）

| 项 | 内容 |
|---|---|
| 核心 | `desktop/plugins.py`（发现 / 状态 / 分派 / 幂等 / 失败隔离） |
| 扩展点 | `theme.register_theme`、`freebooks.register_source`、`dictdata.register_dict`、`convert.register_converter` |
| 入口 | 「使用说明 → 插件管理」：查看内置能力、启停用户插件、打开插件目录 |
| 目录 | `<data>/plugins/<id>/manifest.json`；启停状态写 `<data>/plugins/enabled.json` |
| 回归 | `_test/test-plugins.py`（7 项）+ `tests/test_p3_core.py` 的 manifest 校验 |

**为什么不执行插件代码**：插件来自第三方，加载即执行 `.py` 等于把供应链风险引进来。
这里只读取 JSON 声明并按固定结构注册，四类扩展点都用声明就能覆盖：

```json
{
  "id": "midnight", "name": "午夜蓝", "version": "1.0", "kind": "theme",
  "description": "深蓝护眼主题",
  "payload": {
    "key": "midnight", "name": "午夜蓝",
    "palette": {"bg": "#0B1220", "fg": "#D6DEE9", "sel": "#1E40AF"}
  }
}
```

其余三类 payload：

* `booksource`：`{"id","name","search_url","fields"}`。`search_url` 支持 `{q}` / `{page}`
  占位符，返回 JSON 按 `fields` 的点号路径映射成统一书条目；失败只记到检索错误里。
* `dictionary`：`{"entries": {"词": "释义"}}`，追加到现有查词链，复用 suggest / stats。
* `format`：`{"target": "azw3", "command": "/path/to/ebook-convert"}`，作为该目标格式的
  首选转换器；没有插件时仍用 Calibre。

设计要点：内置能力不参与注册（本来就在原模块里），不装插件时行为与 v2.3 完全一致；
主题 palette 缺键用 light 补齐；坏 manifest / 注册异常只记错误，不阻断启动；
`bootstrap()` 按 `(目录, id, version)` 去重，重复调用无副作用。启停改动需重启生效。

## P3-14 pytest + 视觉回归基线

| 项 | 内容 |
|---|---|
| 配置 | `pytest.ini`（只收集 `tests/`，避开 `_test/` 里联网 / GUI 脚本被模块级执行两遍） |
| 开发依赖 | `requirements-dev.txt`（pytest 可选；本机代理拦 PyPI 时用 unittest 等价命令） |
| 单测 | `tests/test_p3_core.py`（8 项，pytest / unittest 双兼容） |
| 视觉工具 | `_test/visual_regression.py` |
| 基线 | `_test/visual-baseline/manifest.json`（11 张验收截图） |
| 报告 | `_test/visual-report.json` |

命令：

```bash
.venv\Scripts\python.exe _test\visual_regression.py --record   # 重建基线
.venv\Scripts\python.exe _test\visual_regression.py            # 对比，低于阈值判红
pytest                                                        # 需装 pytest
.venv\Scripts\python.exe -m unittest discover -s tests -v      # 无 pytest 时等价
```

算法：截图先缩到 17×16 灰度再取差值哈希（256 bit dHash），相似度 =
85% 结构位一致率 + 15% 原始尺寸面积比，默认阈值 0.90。这样字体抗锯齿、DPI
微调不会误报，而布局真变化、截图缺失、空目录都会判红（不会出现「0 项全绿」）。

## P3-15 局域网阅读进度同步（可选，零云）

| 项 | 内容 |
|---|---|
| 模块 | `desktop/lansync.py`（纯标准库 HTTP + UDP 发现） |
| 入口 | 「使用说明 → 局域网同步」：开启 / 停止、PIN、发现对端、测试连接、立即同步 |
| 数据 | 沿用 `bookshelf/progress.json`，不改格式 |
| 回归 | `_test/test-lansync.py`（7 项：LWW、协议、PIN、生命周期） |

协议（JSON，请求头可选 `X-PIN`）：

* `GET /health` → `{"ok":true,"device":...,"port":...}`
* `GET /api/progress` → `{"ok":true,"data":{<书key>:{percent,cfi,chapter,at}}}`
* `POST /api/progress` ← `{"data":{...}}` → `{"ok":true,"data":<合并结果>}`

`sync_once()` 一次完成「拉 → 与本地合并写回 → 推回对端」。冲突按每本书的 `at`
（Unix 秒）取新，`at` 相同本地优先；旧格式里直接存数字的条目也能读。

安全与边界：

* **默认关闭**，桌面 App 平时不监听任何端口；服务只在你点「开启服务」后起，进程退出即停；
* 用 `hmac.compare_digest` 校验可选 PIN；限制请求体 1 MB；局域网请求绕过系统代理
  （本机 `HTTP_PROXY` 常会把 `127.0.0.1` 也劫持）；
* 直连 `http://IP:端口`，不经过任何外部服务器、账号或云 API —— 守住零云定位；
* 发现依赖 UDP 广播，部分路由器的「AP 隔离 / 访客网络」会挡住，此时手动填地址即可。

## 回归结果

`python _test/run-regression.py`：**572 项断言通过 / 4 项失败（联网公版书，SSL 被本机代理拦截，
环境受限）+ 2 个套件整体通过**。`desktop_app.py --selftest` 与 `py_compile` 全通过。
视觉回归 11/11 一致，`test-reader-v3` 83/83。

## 已知限制

1. 插件是声明式的，不支持写 Python 逻辑；书源只支持返回 JSON 的 HTTP 接口。
2. pytest 未预装（本机联网受限）；`tests/` 的测试本身兼容 unittest，不装也能跑全。
3. 局域网同步只同步阅读进度（百分比 / 位置 / 章节 / 时间），不同步标注和生词本。
4. 插件启停与更新需重启 App；视觉基线需在验收截图重生成后用 `--record` 同步更新。
