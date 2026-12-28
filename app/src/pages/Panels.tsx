import { useEffect, useState } from "react";
import {
  api,
  type FreeItem,
  type FreeSearch,
  type FreeState,
  type HighlightGroup,
  type Overview,
} from "../lib/core";
import { Panel, Stat } from "../components/ui";
import {
  checkForUpdate,
  installUpdate,
  type UpdateState,
} from "../lib/updater";

export function Dashboard() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const load = () =>
    api.overview().then(setData).catch((e) => setError(String(e)));
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <Panel
      title="概览"
      eyebrow="OVERVIEW"
      loading={!data && !error}
      error={error}
      onRetry={load}
    >
      {data && (
        <>
          <div className="stat-grid">
            <Stat label="本地书架" value={data.shelf} unit="本" />
            <Stat
              label="Kindle 设备"
              value={data.device.connected ? data.device.label || "已连接" : "未连接"}
            />
            <Stat label="设备书库" value={data.device_books} unit="本" />
            <Stat label="标注 / 摘录" value={data.highlights.total} unit="条" />
            <Stat label="生词" value={data.vocab.total} unit="个" />
            <Stat label="Calibre" value={data.calibre_ok ? "可用" : "未安装"} />
          </div>
          <p className="panel-note">
            语音引擎：{data.tts.available ? "可用" : "不可用"}
            {data.tts.detail ? ` · ${data.tts.detail}` : ""}
          </p>
        </>
      )}
    </Panel>
  );
}

export function Notes() {
  const [data, setData] = useState<{
    stats: Overview["highlights"];
    groups: HighlightGroup[];
  } | null>(null);
  const [error, setError] = useState("");
  const load = () =>
    api.highlights().then(setData).catch((e) => setError(String(e)));
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <Panel
      title="笔记与摘录"
      eyebrow="HIGHLIGHTS"
      loading={!data && !error}
      error={error}
      onRetry={load}
    >
      {data &&
        (data.groups.length === 0 ? (
          <p className="empty-state">
            还没有从 Kindle 导入的标注。连接设备后，摘录会按书分组出现在这里。
          </p>
        ) : (
          <div className="stack">
            {data.groups.map((g) => (
              <section className="hl-group" key={`${g.title}-${g.author}`}>
                <h2>
                  {g.title}
                  <span className="muted">
                    {g.author ? ` · ${g.author}` : ""} · {g.count} 条
                  </span>
                </h2>
                <ul className="item-list">
                  {g.items.map((it, i) => (
                    <li key={i}>
                      <p>{it.text}</p>
                      <span className="meta">
                        {it.type}
                        {it.chapter ? ` · ${it.chapter}` : ""}
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        ))}
    </Panel>
  );
}

export function Vocab() {
  const [data, setData] = useState<{
    stats: Overview["vocab"];
    words: Record<string, unknown>[];
  } | null>(null);
  const [error, setError] = useState("");
  const load = () =>
    api.vocab().then(setData).catch((e) => setError(String(e)));
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <Panel
      title="生词本"
      eyebrow="VOCAB"
      loading={!data && !error}
      error={error}
      onRetry={load}
    >
      {data &&
        (data.words.length === 0 ? (
          <p className="empty-state">
            生词本还是空的。连接 Kindle 后，查词记录会汇总到这里。
          </p>
        ) : (
          <ul className="item-list">
            {data.words.map((w, i) => (
              <li key={i}>
                <p>{String(w.word ?? w.text ?? w.term ?? "?")}</p>
                <span className="meta">
                  {String(w.definition ?? w.meaning ?? w.note ?? "")}
                </span>
              </li>
            ))}
          </ul>
        ))}
    </Panel>
  );
}

export function Freebooks() {
  const [q, setQ] = useState("唐诗");
  const [source, setSource] = useState("all");
  const [data, setData] = useState<FreeSearch | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [jobs, setJobs] = useState<FreeState | null>(null);

  const search = async () => {
    setBusy(true);
    setMsg("");
    try {
      setData(await api.freeSearch(q, source));
    } catch (e) {
      setMsg(String(e));
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    search();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const tick = () => api.freeState().then(setJobs).catch(() => {});
    tick();
    const t = setInterval(tick, 3000);
    return () => clearInterval(t);
  }, []);

  const get = async (item: FreeItem) => {
    const f = item.files[0];
    if (!f) {
      setMsg("这本书没有可下载的格式");
      return;
    }
    if (f.classic) {
      setMsg("生成中…");
      const r = await api.classicsBuild(f.url.replace(/^classic:/, ""));
      setMsg(r.ok ? `已生成 ${r.name}（${r.chapters} 章）` : r.error || "生成失败");
      return;
    }
    const r = await api.freeEnqueue([
      {
        url: f.url,
        ext: f.ext,
        title: item.title,
        author: item.author,
        source_name: item.source_name,
      },
    ]);
    setMsg(r.ok ? `已加入下载队列（${r.added} 本）` : r.error || "入队失败");
  };

  return (
    <Panel title="公版书" eyebrow="FREEBOOKS">
      <div className="export-bar">
        <input
          className="search"
          value={q}
          placeholder="书名 / 作者"
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && search()}
        />
        <select
          className="mini"
          value={source}
          onChange={(e) => setSource(e.target.value)}
        >
          <option value="all">全部来源</option>
          <option value="classics">中文经典（本地）</option>
          <option value="gutenberg">古登堡</option>
        </select>
        <button className="mini primary" onClick={search} disabled={busy}>
          {busy ? "检索中…" : "检索"}
        </button>
      </div>

      {msg && <p className="result-line">{msg}</p>}
      {data?.errors && data.errors.length > 0 && (
        <p className="meta">部分源不可用：{data.errors.join("；")}</p>
      )}
      {data?.hint && <p className="panel-note">{data.hint}</p>}

      {data && data.items.length === 0 && !busy && (
        <p className="empty-state">没有结果。试试「中文经典」源，或换关键词。</p>
      )}

      <ul className="item-list">
        {data?.items.map((it, i) => (
          <li key={`${it.source}:${it.id}:${i}`} className="row">
            <div className="row-main">
              <p>{it.title}</p>
              <span className="meta">
                {it.author || "未知"} · {it.source_name}
                {it.downloads ? ` · 下载 ${it.downloads}` : ""}
              </span>
            </div>
            <button className="mini" onClick={() => get(it)}>
              获取
            </button>
          </li>
        ))}
      </ul>

      {jobs && jobs.jobs.length > 0 && (
        <>
          <h2 className="sub-head">下载任务</h2>
          <ul className="item-list">
            {jobs.jobs.map((j, i) => (
              <li key={i}>
                <p>{j.title}</p>
                <span className="meta">
                  {j.status} · {Math.round(j.percent)}%
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </Panel>
  );
}

export function Guide() {
  return (
    <Panel title="使用指南" eyebrow="GUIDE">
      <div className="guide-grid">
        <section>
          <h2>支持格式</h2>
          <p className="muted">
            EPUB / MOBI / AZW3 / FB2 / CBZ 直接读；TXT / PDF 首次打开会抽取文本转成
            EPUB（TXT 上限 4 MB，PDF 仅文字层、扫描版暂不支持）。所有格式统一排版：
            标题层级、段距与分隔一致，右侧「目录」可直接跳转章节/卷/诗。
            像《唐诗三百首》这种把全诗塞进单一段落的 EPUB 会自动重排成
            「卷 → 诗题 → 作者 → 正文」结构。
          </p>
        </section>
        <section>
          <h2>数据位置</h2>
          <p className="muted">
            书库、进度、书签、笔记都在仓库的 <code>bookshelf/</code>；
            转换缓存在 <code>tools/cache/reader/books/</code>。
          </p>
        </section>
        <section>
          <h2>与 Tk 版的差异</h2>
          <p className="muted">
            书架、阅读、书签、笔记、查词、简繁转换、导出可用；投递只展示收件箱、
            朗读走系统语音、公版书检索为多源合并，均为简化版。
          </p>
        </section>
        <section>
          <h2>快捷键</h2>
          <p className="muted">
            <code>Esc</code> 返回书架；阅读时用<code>鼠标滚轮</code>、<code>← →</code> /
            <code>PgUp PgDn</code> / <code>空格</code> 翻页，正文下方也有翻页按钮。
          </p>
        </section>
        <section>
          <h2>插件管理</h2>
          <p className="muted">
            对外仅开放书源与词典两类扩展点，默认关闭；在顶部「插件」页显式开启并管理。
            插件只声明不执行外部代码，详见该页安全边界说明。
          </p>
        </section>
        <section>
          <h2>检查更新</h2>
          <UpdateCard />
        </section>
      </div>
    </Panel>
  );
}

/**
 * 更新入口为预埋能力：未配置更新源时 check() 返回 null，显示「未启用」。
 * 只有用户主动点击才检查，不在挂载/启动时联网。
 */
function UpdateCard() {
  const [state, setState] = useState<UpdateState>({ kind: "idle" });
  const [update, setUpdate] = useState<Awaited<ReturnType<typeof checkForUpdate>>>(null);

  const runCheck = async () => {
    setState({ kind: "checking" });
    try {
      const found = await checkForUpdate();
      setUpdate(found);
      if (!found) {
        setState({ kind: "none" });
      } else {
        setState({
          kind: "available",
          version: found.version,
          notes: found.body || "",
        });
      }
    } catch (e) {
      setState({ kind: "error", message: String(e) });
    }
  };

  const runInstall = async () => {
    if (!update) return;
    setState({ kind: "downloading", progress: 0 });
    try {
      await installUpdate(update, (progress) => setState({ kind: "downloading", progress }));
      setState({ kind: "ready" });
    } catch (e) {
      setState({ kind: "error", message: String(e) });
    }
  };

  return (
    <div className="update-card">
      {state.kind === "idle" && (
        <button className="button ghost" onClick={runCheck}>
          检查更新
        </button>
      )}
      {state.kind === "checking" && <p className="muted">正在检查…</p>}
      {state.kind === "none" && (
        <p className="muted">未启用自动更新（当前为本地版本，无更新源）。</p>
      )}
      {state.kind === "available" && (
        <>
          <p>
            发现新版本 <strong>{state.version}</strong>
          </p>
          {state.notes && <p className="muted">{state.notes}</p>}
          <button className="button primary" onClick={runInstall}>
            下载并安装
          </button>
        </>
      )}
      {state.kind === "downloading" && <p className="muted">下载中 {state.progress}%</p>}
      {state.kind === "ready" && <p className="muted">安装完成，即将重启。</p>}
      {state.kind === "error" && (
        <>
          <p className="muted">检查失败：{state.message}</p>
          <button className="button ghost" onClick={runCheck}>
            重试
          </button>
        </>
      )}
      <p className="panel-note">
        更新功能为预埋能力，默认不启用；需配置更新源后才会检查。
      </p>
    </div>
  );
}
