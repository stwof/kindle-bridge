// F-14 插件管理面板：对外只开放 booksource + dictionary 两个扩展点。
// 零云底线：默认关闭、显式开启、只声明不执行代码、UI 写清网络影响面。
import { useCallback, useEffect, useState } from "react";
import { api, type PluginItem, type PluginActionResult, type PluginView } from "../lib/core";
import { Panel } from "../components/ui";
import {
  isPublicPluginKind,
  kindsAligned,
  PLUGIN_KIND_LABELS,
  PUBLIC_PLUGIN_KINDS,
} from "../lib/pluginKinds";

function kindLabel(kind: string): string {
  return isPublicPluginKind(kind) ? PLUGIN_KIND_LABELS[kind] : kind || "(空)";
}

export default function Plugins() {
  const [view, setView] = useState<PluginView | null>(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try {
      setView(await api.pluginsList());
    } catch (e) {
      setError(String(e));
    }
  }, []);

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const applyResult = (res: PluginActionResult, action: string) => {
    if (!res.ok) {
      setNote(`${action}失败：${res.error || "未知原因"}`);
      return;
    }
    const hints: string[] = [];
    if (res.restartRequired) hints.push("需重启程序后完全生效");
    const failed = res.bootstrap?.failed || [];
    if (failed.length) {
      hints.push(`部分插件加载失败：${failed.map((f) => f.error).join("；")}`);
    }
    setNote(hints.length
      ? `${action}成功，${hints.join("；")}`
      : `${action}成功${action === "启用插件" ? "，已立即生效" : ""}`);
  };

  const toggleGate = async (enabled: boolean) => {
    setBusy(true);
    try {
      const res = await api.pluginsGate(enabled);
      applyResult(res, enabled ? "开启插件" : "关闭插件");
      await load();
    } catch (e) {
      setNote(`切换总开关失败：${String(e)}`);
    } finally {
      setBusy(false);
    }
  };

  const togglePlugin = async (item: PluginItem, enabled: boolean) => {
    setBusy(true);
    try {
      const res = await api.pluginsSetEnabled(item.id, enabled);
      applyResult(res, enabled ? "启用插件" : "停用插件");
      await load();
    } catch (e) {
      setNote(`${enabled ? "启用" : "停用"}插件失败：${String(e)}`);
    } finally {
      setBusy(false);
    }
  };

  const aligned = view ? kindsAligned(view.publicKinds) : true;
  const builtinKinds = PUBLIC_PLUGIN_KINDS.filter((k) =>
    (view?.builtins || []).some((b) => b.kind === k),
  );

  return (
    <Panel
      title="插件管理"
      eyebrow="PLUGINS"
      loading={!view && !error}
      error={error}
      onRetry={load}
    >
      {view && (
        <div className="stack">
          <section className="plugin-banner">
            <h2>零云与安全边界</h2>
            <p className="muted">
              用户插件<strong>默认关闭</strong>，需显式开启总开关才会生效；插件只读取
              <code>manifest.json</code> 声明，<strong>不会执行插件里的任何代码</strong>，
              也不会监听网络端口。书源插件的检索地址可能指向外部站点，请只安装可信来源的插件。
            </p>
            <p className="muted">
              对外扩展点仅开放 <strong>书源（booksource）</strong> 与{" "}
              <strong>词典（dictionary）</strong>；主题与格式保留协议位，暂不开放安装。
            </p>
            {!aligned && (
              <p className="plugin-warn">
                前后端扩展点注册表不一致（后端：{view.publicKinds.join(" / ")}），
                请更新应用后再启用插件。
              </p>
            )}
          </section>

          <section className="plugin-gate">
            <div>
              <h2>用户插件总开关</h2>
              <p className="muted">
                当前状态：<strong>{view.gate ? "已开启" : "已关闭（默认）"}</strong>
                {view.gate
                  ? " · 启用的书源与词表已注入本地能力"
                  : " · 未加载任何用户插件，内置能力不受影响"}
              </p>
            </div>
            <div className="plugin-actions">
              <button
                className={view.gate ? "ghost" : "mini"}
                disabled={busy || view.gate}
                data-action="gate-on"
                onClick={() => toggleGate(true)}
              >
                开启插件
              </button>
              <button
                className="ghost"
                disabled={busy || !view.gate}
                data-action="gate-off"
                onClick={() => toggleGate(false)}
              >
                关闭插件
              </button>
              <button className="ghost" disabled={busy} onClick={load}>
                刷新列表
              </button>
            </div>
          </section>

          {note && <p className="plugin-note" data-testid="plugin-note">{note}</p>}

          <section className="plugin-section">
            <h2>用户插件（{view.items.length}）</h2>
            {view.items.length === 0 ? (
              <p className="empty-state">
                尚未发现用户插件。把 <code>manifest.json</code> 放到{" "}
                <code>{view.dir}/&lt;id&gt;/</code> 下，点「刷新列表」或重启程序即可出现。
              </p>
            ) : (
              <ul className="plugin-list">
                {view.items.map((p) => (
                  <li
                    key={p.id}
                    className={`plugin-row${p.error ? " plugin-bad" : ""}`}
                    data-plugin-id={p.id}
                    data-plugin-kind={p.kind}
                  >
                    <div className="plugin-main">
                      <div className="plugin-title">
                        <strong>{p.name}</strong>
                        <span className="plugin-tag">{kindLabel(p.kind)}</span>
                        <span className="meta">v{p.version} · {p.id}</span>
                      </div>
                      {p.description && (
                        <p className="muted">{p.description}</p>
                      )}
                      {p.error ? (
                        <p className="plugin-error" data-testid="plugin-error">
                          无法启用：{p.error}
                        </p>
                      ) : (
                        <p className="meta">
                          {view.gate
                            ? p.enabled ? "已启用" : "已停用（重启后完全生效）"
                            : "总开关关闭，未生效"}
                        </p>
                      )}
                    </div>
                    <button
                      className={p.enabled ? "ghost" : "mini"}
                      disabled={busy || !view.gate || !!p.error || !p.public}
                      data-action="plugin-toggle"
                      onClick={() => togglePlugin(p, !p.enabled)}
                    >
                      {p.enabled ? "停用" : "启用"}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="plugin-section">
            <h2>内置能力（只读）</h2>
            <p className="muted">
              随程序提供，随开随用，不占用户插件开关：
              {builtinKinds.map((k) => (
                <span key={k} className="plugin-tag">
                  {kindLabel(k)} {view.builtins.filter((b) => b.kind === k).length} 项
                </span>
              ))}
            </p>
          </section>

          <p className="panel-note">
            插件目录：<code>{view.dir}</code> · 状态文件：<code>enabled.json</code>、
            <code>gate.json</code> · 启停单个插件后停用需重启生效，新放入的插件刷新即可发现。
          </p>
        </div>
      )}
    </Panel>
  );
}
