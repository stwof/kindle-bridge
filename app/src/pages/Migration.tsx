import { useEffect, useState } from "react";
import { api, type MigrateStatus } from "../lib/core";

/** 首启迁移向导：只在书架为空、且检测到旧版数据时出现。 */
export function MigrationWizard({
  onDone,
  onSkip,
}: {
  onDone: () => void | Promise<void>;
  onSkip: () => void;
}) {
  const [status, setStatus] = useState<MigrateStatus | null>(null);
  const [manual, setManual] = useState("");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [bad, setBad] = useState(false);

  useEffect(() => {
    api
      .migrateStatus()
      .then(setStatus)
      .catch(() => setStatus(null));
  }, []);

  const run = async (path: string) => {
    const p = path.trim();
    if (!p) return;
    setBusy(p);
    setMsg("");
    setBad(false);
    try {
      const r = await api.migrateRun(p);
      if (!r.ok) {
        setBad(true);
        setMsg(r.error || "导入失败");
        return;
      }
      setMsg(
        `已导入 ${r.copied ?? 0} 本书、${r.progress ?? 0} 条进度、` +
          `${r.bookmarks ?? 0} 条书签、${r.annotations ?? 0} 条笔记`,
      );
      await api.refreshShelf();
      await onDone();
    } catch (e) {
      setBad(true);
      setMsg(String(e));
    } finally {
      setBusy("");
    }
  };

  if (!status || status.migrated || !status.candidates.length) return null;

  return (
    <section className="migrate-card">
      <div className="migrate-head">
        <p className="eyebrow">FIRST RUN</p>
        <h2>导入旧版数据</h2>
        <p className="muted">
          检测到旧版 Kindle Bridge 的数据目录。导入会复制书库、阅读进度、书签和笔记，
          旧目录不会被修改。
        </p>
      </div>

      <ul className="migrate-list">
        {status.candidates.map((c) => (
          <li key={c.path}>
            <div className="row-main">
              <p className="path">{c.path}</p>
              <span className="meta">
                {c.books} 本书 · {c.progress} 条进度 · {c.bookmarks} 条书签 ·{" "}
                {c.annotations} 条笔记
              </span>
            </div>
            <button
              className="mini primary"
              disabled={!!busy}
              onClick={() => run(c.path)}
            >
              {busy === c.path ? "导入中…" : "导入"}
            </button>
          </li>
        ))}
      </ul>

      <div className="migrate-manual">
        <input
          value={manual}
          placeholder="或手动输入旧版目录路径"
          onChange={(e) => setManual(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && run(manual)}
        />
        <button
          className="mini"
          disabled={!manual.trim() || !!busy}
          onClick={() => run(manual)}
        >
          导入
        </button>
      </div>

      {msg && <p className={bad ? "result-line bad" : "result-line"}>{msg}</p>}

      <button className="migrate-skip" onClick={onSkip}>
        先跳过，直接开始
      </button>
    </section>
  );
}
