# 第三方组件与数据声明

本项目自身的代码采用 [MIT 许可证](LICENSE)。下列第三方组件与数据**各自遵循其原有许可**，
本项目不做任何破解，也不改变它们的授权条件。

## 随包分发

| 组件 | 用途 | 许可 | 位置 |
|---|---|---|---|
| [OpenCC](https://github.com/BYVoid/OpenCC) (BYVoid) | 简繁转换字典与算法 | Apache-2.0 | 桌面端经 `opencc-python-reimplemented` 依赖引入；小程序端 `miniprogram/vendor/t2cn.js`、`miniprogram/pkg-trad/vendor/cn2t.js` |
| [ttkbootstrap](https://github.com/israel-dryer/ttkbootstrap) | 桌面端 UI 主题层：统一按钮/输入/表格样式、明暗主题与通知 | MIT | `pip install -r requirements.txt` 安装；未安装时自动退回原生 tkinter 主题 |
| [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cedict) | 阅读器离线汉英词典（约 12.5 万词条，繁简词头） | CC BY-SA 4.0 | `kindle/data/cc-cedict.txt.gz`；署名见 `kindle/data/CC-CEDICT-NOTICE.txt` |
| [opencc-python-reimplemented](https://pypi.org/project/opencc-python-reimplemented/) | OpenCC 的纯 Python 移植（桌面端唯一第三方依赖） | MIT | 由 `pip install -r requirements.txt` 安装 |
| [fflate](https://github.com/101arrowz/fflate) | 小程序端 EPUB 的 zip 读写 | MIT | `miniprogram/vendor/fflate.js` |
| [epub.js](https://github.com/futurepress/epub.js) | 阅读器：在浏览器里渲染 EPUB | BSD-2-Clause（FreeBSD 式） | `web/vendor/epub.min.js` |
| [JSZip](https://github.com/Stuk/jszip) | 阅读器：解 EPUB 的 zip 容器 | MIT（与 GPLv3 双许可，取 MIT） | `web/vendor/jszip.min.js` |

许可证原文（随包部分）：
- OpenCC / opencc-js：`miniprogram/vendor/LICENSES/opencc-js-LICENSE.txt`
- opencc-js 的第三方许可汇总：`miniprogram/vendor/LICENSES/opencc-js-THIRD_PARTY_LICENSES.md`
- fflate：`miniprogram/vendor/LICENSES/fflate-LICENSE.txt`
- epub.js：`web/vendor/LICENSES/epubjs-LICENSE.txt`
- JSZip：`web/vendor/LICENSES/jszip-LICENSE.txt`
- CC-CEDICT：`kindle/data/CC-CEDICT-NOTICE.txt`
- ttkbootstrap：<https://github.com/israel-dryer/ttkbootstrap/blob/main/LICENSE>

## 可选功能依赖（pip 安装，不随包分发）

| 组件 | 用途 | 许可 | 获取方式 |
|---|---|---|---|
| [Coqui TTS](https://github.com/coqui-ai/TTS) | 「朗读」页的本地语音合成引擎（PyTorch 实现） | MPL-2.0 | `pip install -r requirements-tts.txt`（需 Python 3.9~3.11） |
| [PyTorch](https://github.com/pytorch/pytorch) | Coqui TTS 的深度学习框架 | BSD-3-Clause | 随 `TTS` 一并安装 |

> 「朗读」是**可选功能**：核心程序不依赖它，仓库里也不打包它的代码与模型。
> 语音模型（Baker / YourTTS / LJSpeech 等）在用户首次使用时由 Coqui 自动下载，
> 各自遵循其原有许可（多为 CC / 研究用途许可，详见 Coqui 官方模型卡），请按需合规使用。
> 模型文件默认缓存在本机 `~/.local/share/tts`，本项目不托管、不分发任何模型权重。

许可证原文：
- Coqui TTS：<https://github.com/coqui-ai/TTS/blob/main/LICENSE.txt>
- PyTorch：<https://github.com/pytorch/pytorch/blob/main/LICENSE>

## 外部工具（只调用命令行，不打包其代码）

| 名称 | 用途 | 许可 | 说明 |
|---|---|---|---|
| [Calibre](https://calibre-ebook.com/) / `ebook-convert` | EPUB↔MOBI/AZW3 转换（阅读器读 MOBI、投递转 AZW3） | GPL-3.0 | 第三方独立软件。本项目只作为**独立进程**调用其命令行，不链接、不分发其代码，因此不改变本项目的 MIT 许可 |
| [ebook2audiobook](https://github.com/DrewThomasson/ebook2audiobook) | 阅读器「🎧 有声书」：把整本书导出为带章节的 m4b | Apache-2.0 | 第三方独立软件。本项目只作为**独立进程**调用其 headless 命令行（`--headless ... --output_format m4b`），不链接、不复制、不分发其代码或模型；其自身依赖的 50+ TTS 引擎各有许可，请按其官方声明合规使用。仅处理非 DRM、合法获得的电子书 |

> 「导出有声书」是**可选功能**：仓库不打包 ebook2audiobook 的代码、模型或安装程序，
> 只提供检测、安装命令指引与子进程调用。若用户选择把它 vendored 进仓库再分发，
> 需附带 Apache-2.0 许可证全文、保留 NOTICE 与修改声明（见下方许可证链接）。

许可证原文：ebook2audiobook：<https://github.com/DrewThomasson/ebook2audiobook/blob/main/LICENSE>

## 需要时自行下载（不随包分发）

| 数据 | 用途 | 许可 | 获取方式 |
|---|---|---|---|
| [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cedict) | 生成 KOReader 划词查词用的 StarDict 字典 | CC BY-SA 4.0 | `python kindle/dictbuild.py` 自行下载（阅读器内置词库已随包提供，不必重复下载） |
| [chinese-poetry](https://github.com/chinese-poetry/chinese-poetry) | 中文诗词与四书五经语料，用于「中文经典」文库 | MIT | `python _tools/fetch-chinese-poetry.py` 自行下载 |

## 外部服务与工具

| 名称 | 用途 | 说明 |
|---|---|---|
| [Project Gutenberg](https://www.gutenberg.org/) | 英文/外文公版书检索与取回 | 遵守其使用条款，仅限个人阅读 |
| [Standard Ebooks](https://standardebooks.org/) | 精校公版书检索与取回 | GPL-3.0（其电子书内容多为公有领域） |
| 亚马逊 Send to Kindle | 官方云端投递 | 本项目只生成待发邮件或打开官方网页，不经手账号与密码 |

## 版权声明

本仓库**不包含任何受版权保护的书籍正文**。公版书由用户自行从上述公开书源获取，
本项目只提供检索与取回的工具。所有第三方商标归其各自所有者所有。
