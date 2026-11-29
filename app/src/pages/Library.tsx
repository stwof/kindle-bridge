import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type Book } from "../lib/core";
import { ErrorBox } from "../components/ui";
import type { BookRef } from "../App";
import { MigrationWizard } from "./Migration";

const COLORS = ["#4f46e5", "#0f766e", "#b45309", "#be123c", "#1d4ed8", "#7c3aed"];

function colorOf(key: string) {
  let n = 0;
  for (const ch of key) n = (n + ch.charCodeAt(0)) % 997;
  return COLORS[n % COLORS.length];
}

export default function Library({ onOpen }: { onOpen: (b: BookRef) => void }) {
  const [books, setBooks] = useState<Book[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [skipMigrate, setSkipMigrate] = useState(false);
  const [importing, setImporting] = useState(false);
  const [importMsg, setImportMsg] = useState("");

  const addBooks = async () => {
    setImporting(true);
    setImportMsg("");
    try {
      const res = await api.importBooks();
      if (res.ok) {
        setImportMsg(res.added
          ? `已添加 ${res.added} 本：${(res.names || []).join("、")}`
          : res.note || "未添加书籍");
        await load();
      } else {
        setImportMsg(res.error || "添加失败");
      }
    } catch (e: any) {
      // 用户点「取消」时不报错刷屏
      if (!/未选择文件|对话框已关闭/.test(String(e?.message ?? e))) {
        setImportMsg(String(e?.message ?? e));
      }
    } finally {
      setImporting(false);
    }
  };

  const load = useCallback(async () => {
    const started = performance.now();
    setLoading(true);
    setError("");
    try {
      // 迁移后必须强制刷新，否则会拿到旧缓存
      const list = await api.shelf(true);
      setBooks(list);
      (window as any).__shelf = {
        count: list.length,
        ms: Math.round(performance.now() - started),
      };
      // 书架刷新后让 kb:// 的路径缓存同步；失败不阻塞 UI
      api.refreshShelf().catch((e) => console.warn("refresh_shelf_paths failed", e));
    } catch (e: any) {
      setError(String(e?.message ?? e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return books;
    return books.filter((b) =>
      `${b.title} ${b.author}`.toLowerCase().includes(q),
    );
  }, [books, query]);

  if (loading) {
    return (
      <div className="library">
        <div className="library-head">
          <div>
            <p className="eyebrow">LIBRARY</p>
            <h1>书架</h1>
            <p className="muted">正在读取本地书库…</p>
          </div>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="library">
        <div className="library-head">
          <div>
            <p className="eyebrow">LIBRARY</p>
            <h1>书架</h1>
            <p className="muted">读取失败</p>
          </div>
        </div>
        <ErrorBox
          error={error}
          title="核心没有响应"
          onRetry={() => location.reload()}
        />
      </div>
    );
  }

  return (
    <div className="library">
      <div className="library-head">
        <div>
          <p className="eyebrow">LIBRARY</p>
          <h1>书架</h1>
          <p className="muted">
            共 {books.length} 本 · 数据来自本地核心（Python sidecar）
          </p>
        </div>
        <div className="head-tools">
          <span className="badge">{books.length} 本</span>
          <input
            className="search"
            placeholder="筛选书名 / 作者"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <button className="mini primary" disabled={importing} onClick={addBooks}>
            {importing ? "添加中…" : "＋ 添加书籍"}
          </button>
        </div>
      </div>

      {importMsg && <p className="result-line">{importMsg}</p>}

      {books.length === 0 && !skipMigrate && (
        <MigrationWizard onDone={load} onSkip={() => setSkipMigrate(true)} />
      )}

      {shown.length === 0 ? (
        !(books.length === 0 && !skipMigrate) && (
          <p className="muted">没有匹配的书。</p>
        )
      ) : (
        <div className="book-grid">
          {shown.map((b) => (
            <button
              key={b.key}
              data-key={b.key}
              data-openable={b.openable ? "1" : "0"}
              className="book-card"
              onClick={() => onOpen({ key: b.key, title: b.title })}
              title={
                b.openable
                  ? "打开"
                  : `打开（首次会转换 ${(b.ext || "").replace(".", "").toUpperCase()}）`
              }
            >
              <span className="book-spine" style={{ background: colorOf(b.key) }}>
                <span className="spine-title">{b.title.slice(0, 1)}</span>
              </span>
              <span className="book-body">
                <strong>{b.title || "未命名"}</strong>
                <span className="muted">{b.author || "未知作者"}</span>
                <span className="book-meta">
                  <span className="ext">
                    {(b.ext || "").replace(".", "").toUpperCase()}
                  </span>
                  {!b.openable && <span className="ext warn">需转换</span>}
                  {b.progress.percent > 0 && (
                    <span className="progress-text">
                      {Math.round(b.progress.percent)}%
                    </span>
                  )}
                </span>
                {b.progress.percent > 0 && (
                  <span className="progress-bar">
                    <span
                      style={{ width: `${Math.min(100, b.progress.percent)}%` }}
                    />
                  </span>
                )}
              </span>
            </button>
          ))}
        </div>
      )}

      <p className="footnote">
        点「添加书籍」选择本地 EPUB/MOBI/AZW3/TXT；书籍通过 <code>kb://</code> 协议按 key 读取，前端拿不到绝对路径。
      </p>
    </div>
  );
}
