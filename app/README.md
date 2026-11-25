# app/ · Tauri 迁移壳（D1）

这是 Tk 版之外的新壳，**不影响现有 `desktop/`**，可随时回退。

## 跑起来

```powershell
cd app
npm install
npm run tauri dev
```

首次会编译 Rust 依赖，约 3–8 分钟；之后增量启动几秒。

## D1 做了什么

* Tauri 2 窗口（1360×860，最小 960×620）。
* 自定义 `kb://` 协议：`http://kb.localhost/book/<id>`，支持 Range，路径白名单 + 规范化校验。
* React 书架（两本样本）+ 阅读页，用 `foliate-js` 渲染，右侧显示分页/耗时/CFI。
* 每次统计完成写 `_test/tauri-d1.json`，供自动比对。

D1 **只映射两本样本**（`tangshi` / `honglou`）；D2 再接 Python sidecar 动态取书。

## D1 验收

```powershell
# 终端 1
$env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS="--remote-debugging-port=9222"
cd app; npm run tauri dev

# 终端 2（窗口出现后）
node _poc/webrender/d1-check.mjs
```

脚本会通过 CDP 连接 WebView2、点开《唐诗三百首》、等统计落盘、截图到
`_test/tauri-d1.png`，并与 `_test/poc-foliate.json` 的 50 页 / 254 ms 比对，
偏差 ≤10% 记为通过。

## 已知约束（来自 PoC）

* 不覆盖 paginator 给 `html` 的左右 padding，否则列首字形被裁。
* 每本书重建 `<foliate-view>`；复用一个实例 iframe 不重绘。
* CSP 禁止内联脚本与 `eval`；`devCsp` 单独放宽给 Vite HMR。
* `goTo()` 传数字或 CFI，不传 `{ index }`。

## 还没做

* Python sidecar（`kb_core.py`）、真实书架、进度读写 —— D2。
* 全量页面迁移、手机端 —— D3 之后评估。
