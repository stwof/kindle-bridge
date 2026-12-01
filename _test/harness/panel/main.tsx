// 用真实的 useSearch hook + 真实 SearchPanel，驱动一个真实 foliate-view。
// 目的：验证「我写的代码」而不是「foliate 的代码」的行为。
import { StrictMode, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "foliate-js/view.js";
import { useSearch } from "../src/pages/reader/useSearch";
import SearchPanel from "../src/pages/reader/SearchPanel";

type Log = { t: string; d: unknown };
const logs: Log[] = [];
const rec = (t: string, d: unknown = null) => { logs.push({ t, d }); (window as any).__log = logs; };

function App({ bookUrl }: { bookUrl: string }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const viewRef = useRef<any>(null);
  const [ready, setReady] = useState(false);
  const [viewErr, setViewErr] = useState("");
  const search = useSearch(viewRef, (m) => rec("notice", m));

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

  // 暴露状态给 CDP
  useEffect(() => {
    (window as any).__search = {
      query: search.query,
      scope: search.scope,
      localCount: search.localHits.length,
      groupCount: search.bookGroups.length,
      groupLabels: search.bookGroups.map((g) => g.label),
      firstHit: search.localHits[0] || search.bookGroups[0]?.hits[0] || null,
      searching: search.searching,
      cancelled: search.cancelled,
      error: search.error,
      hitCount: search.hitCount,
      truncated: search.truncated,
      progress: search.progress,
      ready,
      viewErr,
      // 直接暴露动作，便于精确计时（排除输入去抖）
      searchLocal: search.searchLocal,
      searchBook: search.searchBook,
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
  <StrictMode><App bookUrl={params.get("book") || "/probe-book.epub"} /></StrictMode>
);
