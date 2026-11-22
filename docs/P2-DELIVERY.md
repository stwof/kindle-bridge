# P2 交付说明（v2.3.0）

本文件对应 `docs/UI-REVIEW-2026-11-22.md` 第 7 节的 P2 四项。逐条给出
「做了什么 / 怎么用 / 怎么验 / 还差什么」。

## P2-9 阅读器引擎 PoC（决策门）

| 项 | 内容 |
|---|---|
| 脚本 | `_poc/reader_bench.py` |
| 输出 | `_test/poc-report.json`（JSON）、终端可读摘要 |
| 文档 | `docs/POC-PYSIDE6.md`（方法 + 实测 + 判定条件） |
| 回归 | `_test/test-poc.py`（13 项） |
| 结论 | **pending**：Tk 基线已量（161 页 / 778 ms / 46 MB / 17 MB 依赖），Qt 侧因本机装不上 PySide6 未取数；生产代码保持 Tk，决策门留开 |

跑法：

```bash
.venv\Scripts\python.exe _poc\reader_bench.py            # 自动挑书或造合成书
.venv\Scripts\python.exe _poc\reader_bench.py --only tk  # 只跑基线
```

判定条件写在 `verdict()` 里（分页差异 ≤5%、快 2 倍、末页更满、内存 +<150MB，
四条过三条才建议换），避免事后挑数据。

## P2-10 异步任务中心

| 项 | 内容 |
|---|---|
| 模块 | `desktop/tasks.py`（队列 / 进度 / 取消 / 历史）、`desktop/ui/taskpanel.py`（面板） |
| 入口 | 顶栏「任务」按钮（显示运行数），`Esc` 关闭；`DesktopApp.submit_task()` 供页面提交 |
| 已接入 | 公版书下载（真实进度 + 取消）、批量简繁转换（进度 + 协作式取消）、整本有声书导出（不确定态进度） |
| 历史 | `bookshelf/tasks.json`，保留最近 50 条；上次退出时未完成的任务标「已中断」 |
| 回归 | `_test/test-tasks.py`（29 项）+ `test-reader-v3.py` 的徽标/面板/取消断言 |

设计要点：

* 固定 3 个**守护**线程，批量导入几十本书不会开几十个线程，也不会在关窗时挂住；
* `run_async()` 改为走任务中心（不写历史），旧调用点零改动；
* 取消是协作式：`Task.cancelled` 标志 + 可选取消钩子（转发 `svc.free_cancel` /
  `svc.audiobook_cancel`）；
* 模块不碰 Tk，界面按 `seq` 轮询（700 ms），线程安全。

## P2-11 状态 store 与书架快照缓存

| 项 | 内容 |
|---|---|
| 模块 | `desktop/store.py`（`Store` 通用 KV + `ShelfStore` 快照） |
| 元信息缓存 | `kindle/reader.py`：按「路径 + mtime + size」缓存书名/作者/DRM 到 `bookshelf/meta-cache.json` |
| 失效点 | `import_files` / `remove_inbox` / `convert_file`（落收书目录）/ 公版书下载完成 / 用户点「刷新」 |
| 回归 | `_test/test-shelf-cache.py`（23 项） |

效果：同一进程内 10 秒内重复取书架不再重扫；跨重启后元信息直接吃缓存，
书架第二次打开基本只剩 `stat`。`svc.shelf(force=True)` 仍可强制重扫。

## P2-12 安装器 / 自动更新 / 代码签名

| 项 | 文件 | 说明 |
|---|---|---|
| 安装器 | `installer/kindle-bridge.iss` | Inno Setup 6；按用户安装到 `%LOCALAPPDATA%`（免管理员），可切 Program Files；卸载不动书库数据 |
| 签名 | `installer/sign.ps1` | signtool 签名 + `verify /pa` 验签；支持证书存储 / PFX 两种来源 |
| 自动更新 | `desktop/updater.py` | 清单校验 → 下载 → SHA-256 → 可选 Ed25519 → 生成 `apply-update.bat` |
| 界面 | 顶栏（配置了更新源才启动检查）、使用说明页「检查更新 / 打开数据目录」 | 未配置更新源时完全不联网 |
| 回归 | `_test/test-updater.py`（22 项） | |

更新清单格式（`update.json`）：

```json
{
  "version": "2.4.0",
  "url": "https://example.com/kindle-bridge-2.4.0-setup.exe",
  "sha256": "<64 位十六进制>",
  "size": 23456789,
  "notes": "本次更新内容…",
  "signature": "ed25519:<base64>"
}
```

安全策略：

* 只接受 `https` / `file`（明文 `http` 直接拒绝）；
* **SHA-256 是硬门槛**，摘要不符的包不落地、不留 `.part`；
* 签名可选：装了 `cryptography` 才能验 Ed25519；偏好要求签名但验不过时**拒绝更新**；
* 只生成替换脚本，**永不自己执行** —— 中途被打断是弄坏安装目录最常见的姿势。

启用步骤：

1. `build-desktop.bat` 产出 `dist\kindle-bridge.exe`；
2. `iscc installer\kindle-bridge.iss` 产出 `installer\output\kindle-bridge-2.3.0-setup.exe`；
3. `installer\sign.ps1 -Path dist\kindle-bridge.exe,installer\output\*.exe`；
4. 把安装包与 `update.json` 放到 HTTPS 静态目录，在 `bookshelf/desktop-prefs.json` 里配置
   `"update_manifest_url": "https://…/update.json"`。

## 已知限制

1. **exe 与安装包未在本机构建**：PyInstaller / Inno Setup 在本机装不上（代理超时），
   `.iss` 与 spec 只做了静态校验。构建步骤已在 `build-desktop.bat` 与本文档写明。
2. **Qt 侧数据缺失**：见 P2-9，依赖下载失败属环境限制，不是代码问题。
3. 更新源默认留空：没有服务器时不假装能更新，界面点「检查更新」会明确提示未配置。
