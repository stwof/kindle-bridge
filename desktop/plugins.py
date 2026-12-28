# -*- coding: utf-8 -*-
"""桌面版插件系统（P3-13）：书源 / 格式 / 主题 / 词典四类扩展点。

设计取舍（为什么这么写）：
  * **数据驱动**：插件是一个目录 + ``manifest.json``，不执行插件里的 Python 代码。
    插件来源不可控，执行任意代码等于把供应链风险引进来；JSON 声明足够覆盖这四类扩展。
  * **非侵入**：内置能力（6 套主题、内置书源、CC-CEDICT、Calibre）仍是默认行为，
    插件只做「叠加注册」，不装插件时程序行为与 P2 完全一致。
  * **失败隔离**：单个插件 manifest 坏掉、字段不合法、注册抛错，都只记错误不拖垮主程序。
  * **幂等**：bootstrap 按 (目录, id, version) 去重，重复调用不会重复注册。

目录约定::

    <data>/plugins/<plugin-id>/manifest.json
    <data>/plugins/enabled.json          # {"<plugin-id>": true|false}

manifest 示例（主题）::

    {"id": "midnight", "name": "午夜蓝", "version": "1.0", "kind": "theme",
     "description": "深蓝护眼主题",
     "payload": {"key": "midnight", "name": "午夜蓝",
                 "palette": {"bg": "#0B1220", "fg": "#D6DEE9", ...}}}

其它 kind 的 payload：
  booksource  {"id","name","search_url","fields"}   —— search_url 支持 {q}/{page} 占位符
  dictionary  {"entries": {"词": "释义", ...}}       —— 追加到查词链
  format      {"target": "azw3", "command": "/path/to/ebook-convert"}
"""
from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass, field

from kindle import paths as paths_mod

KINDS = ("theme", "booksource", "dictionary", "format")
# F-14 已拍板：对外可安装的扩展点只开放 booksource + dictionary。
# theme / format 保留协议位（Tk 内部注册机制不动），但不在公开面板出现，
# 也不允许通过公开接口启用。
PUBLIC_KINDS = ("booksource", "dictionary")
RESERVED_KINDS = ("theme", "format")
_GATE_FILE = "gate.json"                  # 总开关：默认关闭，显式开启才 bootstrap
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

# 允许测试把插件目录指到临时目录；生产路径永远来自 paths_mod.data_dir()
_OVERRIDE: dict = {"dir": None}
_LOCK = threading.Lock()
_DONE: set[tuple[str, str, str]] = set()


def plugin_dir() -> str:
    """当前插件根目录（可被测试覆盖）。"""
    return _OVERRIDE["dir"] or os.path.join(paths_mod.data_dir(), "plugins")


def set_plugin_dir(path: str | None) -> None:
    """覆盖插件根目录；传 None 恢复默认。"""
    with _LOCK:
        _OVERRIDE["dir"] = path
        _DONE.clear()


@dataclass
class Plugin:
    id: str
    name: str
    kind: str
    version: str = "1.0"
    description: str = ""
    source: str = "user"          # user / builtin
    payload: dict = field(default_factory=dict)
    enabled: bool = True
    error: str = ""

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "kind": self.kind,
                "version": self.version, "description": self.description,
                "source": self.source, "enabled": self.enabled,
                "error": self.error}


def _read_json(path: str):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _state_path(base: str) -> str:
    return os.path.join(base, "enabled.json")


def discover(directory: str | None = None) -> list[Plugin]:
    """扫描插件目录。坏 manifest 也会返回（带 error），便于界面上提示。"""
    base = directory or plugin_dir()
    state = _read_json(_state_path(base))
    state = state if isinstance(state, dict) else {}
    out: list[Plugin] = []
    if not os.path.isdir(base):
        return out
    for name in sorted(os.listdir(base)):
        sub = os.path.join(base, name)
        if not os.path.isdir(sub):
            continue
        manifest = _read_json(os.path.join(sub, "manifest.json"))
        if not isinstance(manifest, dict):
            out.append(Plugin(id=name, name=name, kind="", enabled=False,
                              error="缺少 manifest.json 或格式错误"))
            continue
        pid = str(manifest.get("id") or name)
        kind = str(manifest.get("kind") or "")
        payload = manifest.get("payload")
        err = ""
        if not _ID_RE.match(pid):
            err = "id 不合法（只许字母数字与 . _ -，字母开头）"
        elif kind not in KINDS:
            err = f"不支持的扩展点：{kind or '(空)'}"
        elif not isinstance(payload, dict):
            err = "payload 必须是对象"
        out.append(Plugin(
            id=pid, name=str(manifest.get("name") or pid), kind=kind,
            version=str(manifest.get("version") or "1.0"),
            description=str(manifest.get("description") or ""),
            payload=payload if isinstance(payload, dict) else {},
            enabled=bool(state.get(pid, True)), error=err))
    return out


def builtins() -> list[Plugin]:
    """内置能力摘要（供设置页展示「已内置哪些扩展点」）。

    内置项不参与 apply —— 它们本来就在原模块里，避免重复注册。

    """
    from . import theme as theme_mod
    from kindle import freebooks as free_mod
    from kindle import dictdata as dict_mod

    out: list[Plugin] = []
    for key in theme_mod.READER_THEMES:
        out.append(Plugin(f"builtin.theme.{key}", key, "theme", source="builtin"))
    for src in free_mod.SOURCES:
        if src.get("id") != "all":
            out.append(Plugin(f"builtin.source.{src['id']}", src.get("name", ""),
                              "booksource", source="builtin"))
    st = dict_mod.stats()
    out.append(Plugin("builtin.dictionary", "CC-CEDICT / 内置词表", "dictionary",
                      version=str(st.get("cedict", "")), source="builtin"))
    out.append(Plugin("builtin.format.calibre", "Calibre ebook-convert", "format",
                      source="builtin"))
    return out


def all_plugins(directory: str | None = None) -> list[Plugin]:
    """内置 + 用户插件，供 UI 列表展示。"""
    return builtins() + discover(directory)


def gate_path(directory: str | None = None) -> str:
    """F-14 总开关路径（独立于 enabled.json，避免污染插件状态表）。"""
    return os.path.join(directory or plugin_dir(), _GATE_FILE)


def gate_state(directory: str | None = None) -> bool:
    """用户插件总开关。**默认关闭**：零云底线要求显式开启才生效。"""
    data = _read_json(gate_path(directory))
    return bool(isinstance(data, dict) and data.get("enabled"))


def set_gate(enabled: bool, directory: str | None = None) -> dict:
    """显式开启/关闭用户插件总开关。开启时立即 bootstrap 生效。

    关闭时已注入的书源/词表无法从进程内注册表撤回，需重启程序才完全撤销，
    因此返回 ``restartRequired`` 供 UI 提示。
    """
    base = directory or plugin_dir()
    enabled = bool(enabled)
    try:
        os.makedirs(base, exist_ok=True)
        tmp = gate_path(base) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"enabled": enabled}, f, ensure_ascii=False)
        os.replace(tmp, gate_path(base))
    except OSError as exc:
        return {"ok": False, "error": f"无法写入总开关：{exc}"}
    res: dict = {"ok": True, "gate": enabled, "restartRequired": not enabled}
    if enabled:
        with _LOCK:
            _DONE.clear()
        res["bootstrap"] = bootstrap(base)
    return res


def public_view(directory: str | None = None) -> dict:
    """F-14 面板数据：对外扩展点注册表 + 总开关 + 用户插件 + 只读内置能力。

    与前端 `lib/pluginKinds.ts` 的 PUBLIC_PLUGIN_KINDS 严格对齐：
      * 只把 ``PUBLIC_KINDS`` 当作可安装的扩展点；
      * 保留协议位的合法 manifest（theme/format）带「暂未对外开放」原因展示，
        既不让用户误以为可用，也不出现「后端认、前端不认」的沉默条目；
      * 坏 manifest（未知 kind / 缺文件 / id 非法 / payload 非对象）原样带 error。
    """
    base = directory or plugin_dir()
    gate = gate_state(base)
    items: list[dict] = []
    for p in discover(base):
        d = p.to_dict()
        if d["error"]:
            d["enabled"] = False
            d["public"] = False
        elif p.kind not in PUBLIC_KINDS:
            d["error"] = f"扩展点暂未对外开放：{p.kind}（保留协议位）"
            d["enabled"] = False
            d["public"] = False
        else:
            d["public"] = True
            d["enabled"] = gate and p.enabled
        items.append(d)
    builtin_items = [
        p.to_dict() for p in builtins() if p.kind in PUBLIC_KINDS
    ]
    return {
        "dir": base,
        "gate": gate,
        "publicKinds": list(PUBLIC_KINDS),
        "reservedKinds": list(RESERVED_KINDS),
        "items": items,
        "builtins": builtin_items,
    }


def public_set_enabled(plugin_id: str, enabled: bool,
                       directory: str | None = None) -> dict:
    """面板启停入口：受总开关与公开扩展点约束，启用时立即 bootstrap。"""
    base = directory or plugin_dir()
    gate = gate_state(base)
    enabled = bool(enabled)
    if enabled and not gate:
        return {"ok": False, "gate": False, "error": "请先开启插件总开关"}
    found = next((p for p in discover(base) if p.id == plugin_id), None)
    if found is None:
        return {"ok": False, "gate": gate, "error": "未找到该插件"}
    if found.error:
        return {"ok": False, "gate": gate, "error": found.error}
    if found.kind not in PUBLIC_KINDS:
        return {"ok": False, "gate": gate,
                "error": f"扩展点暂未对外开放：{found.kind}（保留协议位）"}
    if not set_enabled(plugin_id, enabled, base):
        return {"ok": False, "gate": gate, "error": "无法写入插件状态文件"}
    res: dict = {"ok": True, "gate": gate, "id": plugin_id,
                 "enabled": enabled, "restartRequired": not enabled}
    if enabled and gate:
        with _LOCK:
            _DONE.clear()
        res["bootstrap"] = bootstrap(base)
    return res


def set_enabled(plugin_id: str, enabled: bool, directory: str | None = None) -> bool:
    """持久化启用状态。返回是否写盘成功。"""
    base = directory or plugin_dir()
    state = _read_json(_state_path(base))
    state = state if isinstance(state, dict) else {}
    state[plugin_id] = bool(enabled)
    try:
        os.makedirs(base, exist_ok=True)
        tmp = _state_path(base) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(tmp, _state_path(base))
        with _LOCK:
            _DONE.clear()               # 状态变了，下次 bootstrap 要重新算
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- 注册分派

def _apply_theme(plugin: Plugin) -> None:
    key = str(plugin.payload.get("key") or plugin.id)
    name = str(plugin.payload.get("name") or plugin.name)
    palette = plugin.payload.get("palette")
    if not isinstance(palette, dict):
        raise ValueError("theme 插件缺 palette 对象")
    from . import theme as theme_mod
    theme_mod.register_theme(key, name, palette)


def _apply_booksource(plugin: Plugin) -> None:
    from kindle import freebooks as free_mod
    payload = plugin.payload
    sid = str(payload.get("id") or plugin.id)
    free_mod.register_source(sid, str(payload.get("name") or plugin.name),
                             str(payload.get("search_url") or ""),
                             payload.get("fields"))


def _apply_dictionary(plugin: Plugin) -> None:
    from kindle import dictdata as dict_mod
    entries = plugin.payload.get("entries")
    if not isinstance(entries, dict):
        raise ValueError("dictionary 插件缺 entries 对象")
    dict_mod.register_dict(plugin.id,
                           {str(k): str(v) for k, v in entries.items()})


def _apply_format(plugin: Plugin) -> None:
    from kindle import convert as conv_mod
    target = str(plugin.payload.get("target") or "").strip().lstrip(".").lower()
    command = str(plugin.payload.get("command") or "").strip()
    if not target or not command:
        raise ValueError("format 插件需要 target 与 command")
    conv_mod.register_converter(target, command)


_APPLY = {"theme": _apply_theme, "booksource": _apply_booksource,
          "dictionary": _apply_dictionary, "format": _apply_format}


def apply(plugin: Plugin) -> None:
    """应用单个插件；错误由调用方收集。"""
    if plugin.error or not plugin.enabled:
        return
    fn = _APPLY.get(plugin.kind)
    if not fn:
        raise ValueError(f"未知扩展点 {plugin.kind}")
    fn(plugin)


def bootstrap(directory: str | None = None) -> dict:
    """应用所有启用的用户插件。幂等，单个失败不影响其它插件。

    返回 ``{"applied": [id...], "failed": [{"id","error"}...], "skipped": n}``。
    """
    base = directory or plugin_dir()
    result: dict = {"applied": [], "failed": [], "skipped": 0}
    with _LOCK:
        for plugin in discover(base):
            if plugin.error or not plugin.enabled:
                result["skipped"] += 1
                continue
            token = (base, plugin.id, plugin.version)
            if token in _DONE:
                result["skipped"] += 1
                continue
            try:
                apply(plugin)
            except Exception as ex:                        # noqa: BLE001
                # 失败的也记一笔：同一进程内重复 bootstrap 不反复尝试坏插件。
                # 用户修好后重启程序即可（_DONE 随进程清空）。
                _DONE.add(token)
                result["failed"].append({"id": plugin.id, "error": str(ex)})
                continue
            _DONE.add(token)
            result["applied"].append(plugin.id)
    return result
