import { useEffect, useState } from "react";
import {
  api,
  type Book,
  type DeliverRun,
  type DeliverState,
  type ExportResult,
  type InboxItem,
  type TtsSynth,
  type TtsVoice,
} from "../lib/core";
import { Panel } from "../components/ui";

function size(bytes: number) {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function InboxTable({
  items,
  actionLabel,
  onAction,
  busy,
  results,
}: {
  items: InboxItem[];
  actionLabel?: string;
  onAction?: (name: string) => void;
  busy?: string;
  results?: Record<string, string>;
}) {
  if (!items.length) {
    return <p className="empty-state">收件箱是空的。把 EPUB/MOBI/AZW3 放进 inbox/ 后会出现在这里。</p>;
  }
  return (
    <ul className="item-list">
      {items.map((it) => (
        <li key={it.name} className="row">
          <div className="row-main">
            <p>{it.name}</p>
            <span className="meta">
              {it.ext.replace(".", "").toUpperCase()} · {size(it.size)} · {it.modified}
            </span>
            {results?.[it.name] && (
              <span className="result-line">{results[it.name]}</span>
            )}
          </div>
          {onAction && (
            <button
              className="mini"
              disabled={busy === it.name}
              onClick={() => onAction(it.name)}
            >
              {busy === it.name ? "处理中…" : actionLabel}
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}

export function Deliver() {
  const [items, setItems] = useState<InboxItem[]>([]);
  const [state, setState] = useState<DeliverState | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [mode, setMode] = useState("native");
  const [push, setPush] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<DeliverRun | null>(null);
  const [error, setError] = useState("");
  const [showSmtp, setShowSmtp] = useState(false);
  const [smtp, setSmtp] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("kb-smtp") || "{}") as Record<string, string>;
    } catch {
      return {} as Record<string, string>;
    }
  });
  const [smtpBusy, setSmtpBusy] = useState(false);
  const [smtpResult, setSmtpResult] = useState("");

  useEffect(() => {
    api.inbox().then(setItems).catch((e) => setError(String(e)));
    api.deliverState().then(setState).catch(() => setState(null));
  }, []);

  const setSmtpField = (key: string, value: string) => {
    setSmtp((prev) => {
      const next = { ...prev, [key]: value };
      // 密码不落 localStorage，其余配置记住方便下次使用
      const safe = { ...next };
      delete safe.password;
      localStorage.setItem("kb-smtp", JSON.stringify(safe));
      return next;
    });
  };

  const sendMail = async () => {
    if (!picked.size) return;
    setSmtpBusy(true);
    setSmtpResult("");
    const names = [...picked].filter((n) => n.toLowerCase().endsWith(".epub"));
    if (!names.length) {
      setSmtpResult("邮件投递只支持 EPUB（MOBI 家族请直接拷进设备）");
      setSmtpBusy(false);
      return;
    }
    try {
      const res = await api.deliverSmtp({
        name: names[0],
        to: smtp.to || "",
        from: smtp.from || "",
        host: smtp.host || "",
        port: Number(smtp.port || 587),
        user: smtp.user || "",
        password: smtp.password || "",
        use_tls: smtp.tls !== "false",
      });
      setSmtpResult(res.ok
        ? `已发送至 ${res.to}（${size(res.size || 0)}）`
        : res.error || "发送失败");
    } catch (e) {
      setSmtpResult(String(e));
    } finally {
      setSmtpBusy(false);
    }
  };

  const toggle = (name: string) => {
    setPicked((prev) => {
      const next = new Set(prev);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });
  };

  const run = async () => {
    if (!picked.size) return;
    setBusy(true);
    setResult(null);
    try {
      setResult(await api.deliverRun([...picked], mode, push));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel title="投递" eyebrow="DELIVER" error={error}>
      <p className="panel-note">
        设备：{state?.device_ok ? "已连接" : "未连接（只能输出到 export/）"} · Calibre：
        {state?.calibre_ok ? `可用 ${state.calibre_version}` : "未安装（AZW3 路线不可用）"}
      </p>

      <div className="deliver-bar">
        <select value={mode} onChange={(e) => setMode(e.target.value)}>
          <option value="native">拷进设备（EPUB/MOBI 原样）</option>
          <option value="azw3">转 AZW3 再投</option>
          <option value="koreader">KOReader 书库</option>
          <option value="clean">清理 EPUB 到 SendToKindle</option>
        </select>
        <label className="inline-check">
          <input
            type="checkbox"
            checked={push}
            onChange={(e) => setPush(e.target.checked)}
            disabled={!state?.device_ok}
          />
          直接推送设备（需已连接）
        </label>
        <button className="mini primary" disabled={busy || !picked.size} onClick={run}>
          {busy ? "投递中…" : `投递选中（${picked.size}）`}
        </button>
        <button className="mini" onClick={() => setShowSmtp((v) => !v)}>
          {showSmtp ? "收起邮件投递" : "邮件投递"}
        </button>
      </div>

      {showSmtp && (
        <div className="smtp-panel">
          <p className="panel-note">
            通过 SMTP 把选中的第一本 EPUB 直接发到 Kindle 邮箱。收件人须是
            <code> &lt;设备名&gt;@kindle.com</code>，发件邮箱须已加入亚马逊「已批准的个人文档电子邮件列表」。
            凭据可留空以复用本机环境变量（KB_SMTP_*）。
          </p>
          <div className="smtp-grid">
            <label>收件人 <input type="email" value={smtp.to || ""} onChange={(e) => setSmtpField("to", e.target.value)} placeholder="name@kindle.com" /></label>
            <label>发件人 <input type="email" value={smtp.from || ""} onChange={(e) => setSmtpField("from", e.target.value)} placeholder="you@gmail.com" /></label>
            <label>SMTP 服务器 <input value={smtp.host || ""} onChange={(e) => setSmtpField("host", e.target.value)} placeholder="smtp.gmail.com" /></label>
            <label>端口 <input type="number" value={smtp.port || "587"} onChange={(e) => setSmtpField("port", e.target.value)} /></label>
            <label>账号 <input value={smtp.user || ""} onChange={(e) => setSmtpField("user", e.target.value)} placeholder="留空同发件人" /></label>
            <label>密码 / 应用专用密码 <input type="password" value={smtp.password || ""} onChange={(e) => setSmtpField("password", e.target.value)} placeholder="不保存" /></label>
          </div>
          <div className="deliver-bar">
            <label className="inline-check">
              <input type="checkbox" checked={smtp.tls !== "false"} onChange={(e) => setSmtpField("tls", e.target.checked ? "true" : "false")} />
              STARTTLS（465 端口自动用隐式 TLS）
            </label>
            <button className="mini primary" disabled={smtpBusy || !picked.size} onClick={sendMail}>
              {smtpBusy ? "发送中…" : "发送邮件"}
            </button>
          </div>
          {smtpResult && <p className={smtpResult.startsWith("已发送") ? "result-line" : "result-line bad"}>{smtpResult}</p>}
        </div>
      )}

      {result && (
        <div className={result.ok ? "result-line" : "result-line bad"}>
          {result.ok
            ? `路线 ${result.mode} · 输出 ${result.out_name || "export"} · 成功 ${
                result.results?.filter((r) => r.ok).length ?? 0
              } 本${result.pushed ? ` · 推送 ${result.pushed} 本` : ""}`
            : result.error || "投递失败"}
          {result.ok && (result.missing?.length ?? 0) > 0 && (
            <span className="meta"> 缺失：{result.missing!.join("、")}</span>
          )}
        </div>
      )}

      <ul className="item-list">
        {items.map((it) => (
          <li key={it.name} className="row">
            <label className="check-row">
              <input
                type="checkbox"
                checked={picked.has(it.name)}
                onChange={() => toggle(it.name)}
              />
              <span>
                <strong>{it.name}</strong>
                <span className="meta">
                  {it.ext.replace(".", "").toUpperCase()} · {size(it.size)} · {it.modified}
                </span>
              </span>
            </label>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

export function Convert() {
  const [items, setItems] = useState<InboxItem[]>([]);
  const [cal, setCal] = useState<{ ok: boolean; version: string } | null>(null);
  const [busy, setBusy] = useState("");
  const [results, setResults] = useState<Record<string, string>>({});
  const [error, setError] = useState("");

  useEffect(() => {
    api.inbox().then(setItems).catch((e) => setError(String(e)));
    api.calibreState().then(setCal).catch(() => setCal(null));
  }, []);

  const run = async (name: string) => {
    const item = items.find((x) => x.name === name);
    if (!item || ![".txt", ".epub"].includes(item.ext)) {
      setResults((prev) => ({
        ...prev,
        [name]: "该格式不做简繁转换；在书架打开时会自动转成 EPUB",
      }));
      return;
    }
    setBusy(name);
    const r = await api.convertFile(name);
    setResults((prev) => ({
      ...prev,
      [name]: r.ok
        ? `已生成 ${r.out}${r.bytes ? ` · ${size(r.bytes)}` : ""}`
        : r.error || "转换失败",
    }));
    setBusy("");
  };

  return (
    <Panel title="转换" eyebrow="CONVERT" error={error}>
      <p className="panel-note">
        这里做的是简繁转换（输出到 export/traditional/）。MOBI/AZW3 转 EPUB 由阅读时
        自动调用 Calibre 完成 —— 当前{cal?.ok ? `已检测到 Calibre ${cal.version}` : "未检测到 Calibre"}。
      </p>
      <InboxTable
        items={items}
        actionLabel="简繁转换"
        onAction={run}
        busy={busy}
        results={results}
      />
    </Panel>
  );
}

export function Export() {
  const [books, setBooks] = useState<Book[]>([]);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ExportResult | null>(null);
  const [error, setError] = useState("");
  // F-03：自产标注导出的独立状态，别和「导出选中书籍」共用一个 result
  const [annotBusy, setAnnotBusy] = useState("");
  const [annotMsg, setAnnotMsg] = useState("");
  // 成败用独立布尔标记，不靠文案前缀判断（改文案不会把成功显示成红色失败）
  const [annotOk, setAnnotOk] = useState(false);

  useEffect(() => {
    api.shelf().then(setBooks).catch((e) => setError(String(e)));
  }, []);

  const toggle = (key: string) => {
    setPicked((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const run = async () => {
    if (!picked.size) return;
    setBusy(true);
    setResult(null);
    try {
      setResult(await api.exportBooks([...picked]));
    } finally {
      setBusy(false);
    }
  };

  const runAnnot = async (fmt: "md" | "csv" | "json") => {
    setAnnotBusy(fmt);
    setAnnotMsg("");
    setAnnotOk(false);
    try {
      const res = await api.exportAnnotations(fmt);
      if (!res.ok || !res.filename || !res.content_b64) {
        setAnnotMsg(res.error || "导出失败：核心没有返回文件内容");
        return;
      }
      const path = await api.saveTextFile(res.filename, res.content_b64);
      setAnnotOk(true);
      setAnnotMsg(`已导出 → ${path}`);
    } catch (e) {
      const msg = String(e);
      setAnnotMsg(msg.includes("已取消保存") ? "已取消保存" : `导出失败：${msg}`);
    } finally {
      setAnnotBusy("");
    }
  };

  return (
    <Panel title="导出" eyebrow="EXPORT" error={error}>
      <p className="panel-note">
        选中书籍后导出到 export/wechat-read/；不勾选时后端会拒绝，避免误导全库。
      </p>
      <div className="export-group">
        <h3>导出我的标注（阅读器划词）</h3>
        <p className="panel-note">
          仅导出你在阅读器里自己划的词（annotations.json），<strong>不含 Kindle 设备上的标注</strong>。
          设备上的标注请在桌面版（Tk）的导出页导出。
        </p>
        <div className="export-bar">
          {(["md", "csv", "json"] as const).map((fmt) => (
            <button
              key={fmt}
              className="mini"
              disabled={!!annotBusy}
              onClick={() => void runAnnot(fmt)}
            >
              {annotBusy === fmt ? "导出中…" : `我的标注 · ${fmt.toUpperCase()}`}
            </button>
          ))}
        </div>
        {annotMsg && (
          <p className={annotOk ? "result-line" : "result-line bad"}>{annotMsg}</p>
        )}
      </div>
      <div className="export-bar">
        <button className="mini primary" disabled={busy || !picked.size} onClick={run}>
          {busy ? "导出中…" : `导出选中（${picked.size}）`}
        </button>
        <button className="mini" onClick={() => setPicked(new Set())}>
          清空选择
        </button>
      </div>
      {result && (
        <p className={result.ok ? "result-line" : "result-line bad"}>
          {result.ok
            ? `已导出 ${result.count} 本 → ${result.out_dir}`
            : result.error || "导出失败"}
        </p>
      )}
      <ul className="item-list">
        {books.map((b) => (
          <li key={b.key} className="row">
            <label className="check-row">
              <input
                type="checkbox"
                checked={picked.has(b.key)}
                onChange={() => toggle(b.key)}
              />
              <span>
                <strong>{b.title || "未命名"}</strong>
                <span className="meta">
                  {b.author || "未知作者"} · {(b.ext || "").replace(".", "").toUpperCase()}
                </span>
              </span>
            </label>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

export function Voice() {
  const [text, setText] = useState("");
  const [tab, setTab] = useState<"system" | "backend">("system");
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [voiceName, setVoiceName] = useState("");
  const [speaking, setSpeaking] = useState(false);
  const [backendVoices, setBackendVoices] = useState<TtsVoice[]>([]);
  const [backendVoice, setBackendVoice] = useState("");
  const [synth, setSynth] = useState<TtsSynth | null>(null);
  const [synthBusy, setSynthBusy] = useState(false);

  useEffect(() => {
    const load = () => {
      const list = window.speechSynthesis?.getVoices() ?? [];
      setVoices(list);
      if (!voiceName) {
        const zh = list.find((v) => v.lang.toLowerCase().startsWith("zh"));
        if (zh) setVoiceName(zh.name);
      }
    };
    load();
    if (window.speechSynthesis) {
      window.speechSynthesis.onvoiceschanged = load;
    }
    return () => {
      if (window.speechSynthesis) {
        window.speechSynthesis.onvoiceschanged = null;
        window.speechSynthesis.cancel();
      }
    };
  }, [voiceName]);

  useEffect(() => {
    api
      .ttsVoices()
      .then((vs) => {
        setBackendVoices(vs);
        if (vs[0]) setBackendVoice(vs[0].id);
      })
      .catch(() => setBackendVoices([]));
  }, []);

  const speak = () => {
    const body = text.trim();
    if (!body || !window.speechSynthesis) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(body);
    const v = voices.find((x) => x.name === voiceName);
    if (v) u.voice = v;
    u.lang = v?.lang || "zh-CN";
    u.rate = 0.95;
    u.onend = () => setSpeaking(false);
    u.onerror = () => setSpeaking(false);
    setSpeaking(true);
    window.speechSynthesis.speak(u);
  };

  const stop = () => {
    window.speechSynthesis?.cancel();
    setSpeaking(false);
  };

  const runBackend = async () => {
    const body = text.trim();
    if (!body) return;
    setSynthBusy(true);
    setSynth(null);
    try {
      setSynth(await api.ttsSynth(body, backendVoice));
    } finally {
      setSynthBusy(false);
    }
  };

  const current = backendVoices.find((v) => v.id === backendVoice);

  return (
    <Panel title="朗读" eyebrow="VOICE">
      <div className="marks-tabs">
        <button
          className={tab === "system" ? "on" : ""}
          onClick={() => setTab("system")}
        >
          系统语音（即时）
        </button>
        <button
          className={tab === "backend" ? "on" : ""}
          onClick={() => setTab("backend")}
        >
          高质量语音（Coqui）
        </button>
      </div>

      <textarea
        className="voice-input"
        rows={8}
        placeholder="粘贴一段文字，或从阅读页选中后复制过来…"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />

      {tab === "system" ? (
        <div className="voice-bar">
          <select value={voiceName} onChange={(e) => setVoiceName(e.target.value)}>
            {voices.length === 0 && <option value="">没有可用语音</option>}
            {voices.map((v) => (
              <option key={v.name} value={v.name}>
                {v.name}（{v.lang}）
              </option>
            ))}
          </select>
          <button className="mini primary" onClick={speak} disabled={!text.trim() || speaking}>
            {speaking ? "朗读中…" : "开始朗读"}
          </button>
          <button className="mini" onClick={stop} disabled={!speaking}>
            停止
          </button>
        </div>
      ) : (
        <>
          <div className="voice-bar">
            <select value={backendVoice} onChange={(e) => setBackendVoice(e.target.value)}>
              {backendVoices.length === 0 && <option value="">没有可用音色</option>}
              {backendVoices.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.label}
                  {v.ready ? "" : "（未下载）"}
                </option>
              ))}
            </select>
            <button
              className="mini primary"
              onClick={runBackend}
              disabled={!text.trim() || synthBusy}
            >
              {synthBusy ? "合成中…" : "合成并播放"}
            </button>
          </div>

          {synth && !synth.ok && <p className="result-line bad">{synth.error}</p>}
          {synth?.ok && synth.name && (
            <>
              <audio
                controls
                autoPlay
                className="voice-audio"
                src={`http://tts.localhost/${synth.name}`}
              />
              <p className="meta">
                时长 {Number(synth.duration || 0).toFixed(1)}s ·{" "}
                {Math.round((synth.bytes || 0) / 1024)} KB · {synth.voice}
              </p>
            </>
          )}
          <p className="panel-note">
            Coqui 模型首次使用会自动下载（约 40 MB），之后离线可用；
            {current?.ready ? "当前音色已就绪。" : "当前音色尚未下载。"}
          </p>
        </>
      )}
    </Panel>
  );
}
