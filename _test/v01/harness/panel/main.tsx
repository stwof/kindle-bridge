// 独立验证用 harness：真实 useSearch hook + 真实 SearchPanel 组件。
// 与实现者的 harness/panel/main.tsx 无关，我自己写的。
// 额外暴露：搜索执行计数、去抖计时、seq 观测点（通过包装 hook 返回值拿到）。
import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "foliate-js/view.js";
import { useSearch } from "../src/pages/reader/useSearch";
import SearchPanel from "../src/pages/reader/SearchPanel";

type Log = { t: string; d: unknown };
const logs: Log[] = [];
const rec = (t: string, d: unknown = null) => {
  logs.push({ t, d });
  (window as any).__log = logs;
};

function App({ bookUrl }: { bookUrl: string }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const viewRef = useRef<any>(null);
  const [ready, setReady] = useState(false);
  const [viewErr, setViewErr] = useState("");
  const search = useSearch(viewRef, (m) => rec("notice", m));

  // 记录每次状态变化，供时序断言使用
  const stateLog = useRef<any[]>([]);
  useEffect(() => {
    stateLog.current.push({
      t: Date.now(),
      query: search.query,
      scope: search.scope,
      localCount: search.localHits.length,
      groupCount: search.bookGroups.length,
      hitCount: search.hitCount,
      searching: search.searching,
      cancelled: search.cancelled,
      error: search.error,
      truncated: search.truncated,
      progress: search.progress,
      // 记录首个命中的 excerpt 文本，用于判断命中词是否正确
      firstMatch: search.localHits[0]?.excerpt?.match ?? null,
      firstLabel: search.localHits[0]?.label ?? null,
      bookFirstMatch: search.bookGroups[0]?.hits[0]?.excerpt?.match ?? null,
      bookLabels: search.bookGroups.map((g) => g.label),
    });
  }, [
    search.query, search.scope, search.localHits, search.bookGroups,
    search.searching, search.cancelled, search.error, search.hitCount,
    search.truncated, search.progress,
  ]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const el = document.createElement("foliate-view");
        el.style.width = "700px";
        el.style.height = "460px";
        hostRef.current!.appendChild(el);
        viewRef.current = el;
        await el.open(bookUrl);
        await el.init({ showTextStart: true });
        if (cancelled) return;
        rec("opened", {
          sections: el.book.sections.length,
          hasCreateDocument: el.book.sections.map((s: any) => typeof s.createDocument),
        });
        setReady(true);
      } catch (e: any) {
        rec("openFailed", String(e && (e.stack || e.message)));
        setViewErr(String(e && e.message));
      }
    })();
    return () => { cancelled = true; };
  }, [bookUrl]);

  // 暴露给 CDP
  useEffect(() => {
    (window as any).__search = {
      query: search.query,
      scope: search.scope,
      localCount: search.localHits.length,
      groupCount: search.bookGroups.length,
      groupLabels: search.bookGroups.map((g) => g.label),
      localHits: search.localHits.map((h) => ({
        cfi: h.cfi, label: h.label, match: h.excerpt.match,
        pre: h.excerpt.pre, post: h.excerpt.post,
      })),
      bookHits: search.bookGroups.map((g) => ({
        label: g.label,
        hits: g.hits.map((h) => ({ cfi: h.cfi, match: h.excerpt.match })),
      })),
      searching: search.searching,
      cancelled: search.cancelled,
      error: search.error,
      hitCount: search.hitCount,
      truncated: search.truncated,
      progress: search.progress,
      ready,
      viewErr,
      stateLog: stateLog.current,
      // 直接暴露动作，便于精确计时（排除输入去抖）
      searchLocal: search.searchLocal,
      searchBook: search.searchBook,
      setQuery: search.setQuery,
      cancel: search.cancel,
      jumpTo: search.jumpTo,
      view: () => viewRef.current,
    };
  });

  return (
    <div>
      <div ref={hostRef} />
      <SearchPanel
        query={search.query}
        onQueryChange={search.setQuery}
        onSearchLocal={() => search.searchLocal(search.query)}
        onSearchBook={() => search.searchBook(search.query)}
        onCancel={search.cancel}
        onJump={(c) => { rec("jump", c); search.jumpTo(c); }}
        scope={search.scope}
        localHits={search.localHits}
        bookGroups={search.bookGroups}
        searching={search.searching}
        cancelled={search.cancelled}
        error={search.error}
        hitCount={search.hitCount}
        truncated={search.truncated}
        progress={search.progress}
      />
      <div id="status">{JSON.stringify({
        ready, error: search.error, hits: search.hitCount, groups: search.bookGroups.length,
        scope: search.scope, truncated: search.truncated, searching: search.searching,
      })}</div>
    </div>
  );
}

const params = new URLSearchParams(location.search);
createRoot(document.getElementById("root")!).render(
  <App bookUrl={params.get("book") || "/fixtures/hits-010.epub"} />
);
