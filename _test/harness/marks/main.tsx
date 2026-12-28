// P0-f 验证 harness：真实 useMarks hook + 真实 foliate-view + 真实 EPUB。
//
// 目的：验证「Tk 版写的 kb: 书签，在 Tauri 版点击能跳到正确的章」。
//
// 关键点（决定了断言怎么写）：
//  * kb: 串 → api.resolve → resolveHref → goTo(section) → rangeFromSnippet
//    → getCFI → goTo(cfi)。**顺序不能反**：未渲染的 section 里没有 doc。
//  * rangeFromSnippet 按 indexOf 命中**第一处** → 重复段落可能跳到同文第一处，
//    所以提示语只能说「定位到文中相同段落」。
//  * 后端 snippet 是「段落内 24 字窗口」→ 必须用 fixture 里**真实存在**的正文。
//
// Tauri IPC 用 stub 顶掉：locator.resolve（兼容旧 progress.resolve）返回可控的 href/snippet，
// 并记录调用次数（断言「走了 resolve 链路」而不是「碰巧跳对了」）。
import { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "foliate-js/view.js";
import { useMarks } from "../src/pages/reader/useMarks";
import { useLocator, locatorKind, noticeForLocator } from "../src/pages/reader/useLocator";
import { useReadHistory } from "../src/pages/reader/useReadHistory";

const KEY = "p0f-marks-key";

// --- 可控的 IPC stub ---
type ResolveReply = {
  ok: boolean;
  href?: string;
  snippet?: string;
  chapter?: string;
  reason?: string;
  message?: string;
};

// 后端 progress.resolve 的返回值（测试里改）
let resolveReply: ResolveReply = {
  ok: true, href: "OEBPS/chap2.xhtml", snippet: "色标 MARK1。",
  chapter: "第 2 章",
};
// resolve 调用计数（断言「走了 resolve 链路」）
let resolveCalls = 0;
const resolveArgs: any[] = [];
// 书签列表（测试里改）
let bookmarks: any[] = [];
// 记录 goTo 的参数（回归：CFI 书签跳转行为不得变化）
const goToCalls: string[] = [];
// viewRef 提到模块级：__mk 的方法要在组件外被 CDP 调用，
// 闭包住组件内的 ref 拿不到（组件里的 ref 只有在组件作用域内才有效）。
let viewRef: any = null;
let notices: string[] = [];

(window as any).__mk = {
  setResolve: (r: ResolveReply) => { resolveReply = r; },
  setBookmarks: (b: any[]) => { bookmarks = b; },
  resolveCalls: () => resolveCalls,
  resolveArgs: () => resolveArgs.slice(),
  goToCalls: () => goToCalls.slice(),
  notices: () => notices.slice(),
  view: () => viewRef,
  sectionIndex: () => {
    const v = viewRef;
    const contents = v?.renderer?.getContents?.();
    return contents?.[0]?.index ?? -1;
  },
  lastCfi: () => {
    const v = viewRef;
    const loc = v?.lastLocation;
    return typeof loc?.cfi === "string" ? loc.cfi : "";
  },
  sectionCount: () => viewRef?.book?.sections?.length ?? 0,
};

(window as any).__TAURI_INTERNALS__ = {
  invoke: async (cmd: string, args: any) => {
    if (cmd === "core_call") {
      const m = args?.method;
      const p = args?.params || {};
      if (m === "bookmark.list") return bookmarks;
      if (m === "annotation.list") return [];
      if (m === "locator.resolve" || m === "progress.resolve") {
        resolveCalls += 1;
        resolveArgs.push({ method: m, ...p });
        return resolveReply;
      }
      if (m === "progress.set") return { ok: true };
      if (m === "book.meta") {
        return { key: KEY, title: "测试书", last: {}, bookmarks: [], annotations: [] };
      }
      return {};
    }
    return {};
  },
  transformCallback: (cb: any) => cb,
  unregisterCallback: () => {},
  convertFileSrc: (p: string) => p,
};

function App({ bookUrl }: { bookUrl: string }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const localViewRef = useRef<any>(null);
  const [ready, setReady] = useState(false);
  const [viewErr, setViewErr] = useState("");

  // onNotice 必须稳定（useCallback），否则 hook 反复重建。
  const onNotice = useCallback((m: string) => {
    notices.push(m);
    (window as any).__notices = notices;
  }, []);

  const marks = useMarks(KEY, localViewRef, () => {}, onNotice);
  // F-21：统一 locator 入口与历史跳转也接入同一 harness（共用 __mk 的 IPC stub）
  const locator = useLocator(KEY, localViewRef, onNotice);
  const history = useReadHistory(KEY, localViewRef, onNotice);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const el = document.createElement("foliate-view");
        el.style.width = "760px";
        el.style.height = "520px";
        hostRef.current!.appendChild(el);
        localViewRef.current = el;
        viewRef = el;
        // 记录 goTo 的参数：回归断言「CFI 书签跳转行为不得变化」。
        const rawGoTo = el.goTo?.bind(el);
        if (rawGoTo) {
          el.goTo = async (target: any) => {
            goToCalls.push(String(target));
            return rawGoTo(target);
          };
        }
        await el.open(bookUrl);
        await el.init({ showTextStart: true });
        if (cancelled) return;
        setReady(true);
      } catch (e: any) {
        setViewErr(String(e && e.message));
      }
    })();
    return () => { cancelled = true; };
  }, [bookUrl]);

  // 暴露 marks 供 CDP 调用
  useEffect(() => {
    (window as any).__marks = marks;
    (window as any).__f21 = {
      kind: locatorKind,
      notice: noticeForLocator,
      locate: (loc: string, opts?: any) => locator.locate(loc, opts),
      jumpTo: (loc: string, intent?: any) => locator.jumpTo(loc, intent),
      historyJumpTo: (item: any) => history.jumpTo(item),
      resolveArgs: () => resolveArgs.slice(),
      resolveCalls: () => resolveCalls,
      notices: () => notices.slice(),
      goToCalls: () => goToCalls.slice(),
      setResolve: (r: ResolveReply) => { resolveReply = r; },
    };
    (window as any).__ready = ready;
    (window as any).__viewErr = viewErr;
  });

  return (
    <div>
      <div ref={hostRef} />
      <div id="status">{JSON.stringify({ ready, viewErr })}</div>
    </div>
  );
}

const params = new URLSearchParams(location.search);
createRoot(document.getElementById("root")!).render(
  <App bookUrl={params.get("book") || "/fixtures/hl-book.epub"} />,
);
