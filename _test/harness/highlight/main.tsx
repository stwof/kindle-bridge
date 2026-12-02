// F-02 视觉高亮的验证 harness：真实 useHighlights hook + 真实 foliate-view。
//
// 目的：验证「我写的代码」而不是 foliate 的行为 ——
//   - 划词即显色：正文里选中文字 → 立刻出现背景色高亮
//   - 跨页划词：两页都有高亮，且只产生一条标注
//   - 换色/换样式：只影响新划的，旧高亮不被批量改
//   - 改字号触发重排：高亮不丢、不错位、不重复叠加
//   - 删除标注：列表与正文同步消失
//   - 旧格式标注（无 color/style）能正常加载
//   - 100 条标注重放 < 200ms
//
// Tauri IPC 用内存 store 顶掉：annotation.list/add/style/remove 都落到
// 一个数组里，因此「重开书」（重新 list）能验证落库与重放。
import { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "foliate-js/view.js";
import { useHighlights } from "../src/pages/reader/useHighlights";

// --- 内存标注 store（顶掉 Tauri IPC）---
// 存在 sessionStorage 里：Page.navigate 会重载页面，模块级变量会被清空，
// 而「重开书高亮仍在」这条验收恰恰要求数据活过重载。
// 真实应用里标注落在 bookshelf/annotations.json，跨进程存活 —— 这里用
// sessionStorage 等价模拟「落库后重新读回来」。
type Row = {
  id: string; text: string; cfi: string; note: string;
  chapter: string; at: number; color?: string; style?: string;
};
const STORE_KEY = "f02-annot-store";
const loadStore = (): Row[] => {
  try {
    const raw = sessionStorage.getItem(STORE_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
};
const saveStore = (rows: Row[]) => {
  try {
    sessionStorage.setItem(STORE_KEY, JSON.stringify(rows));
  } catch {
    /* 存不进去也不影响本轮断言 */
  }
};
let seq = 0;
// 允许测试预置旧格式记录（无 color/style）
(window as any).__seedAnnots = (rows: Row[]) => {
  saveStore(rows.map((r) => ({ ...r })));
};
(window as any).__getAnnots = () => loadStore().map((r) => ({ ...r }));

const realFetch = window.fetch.bind(window);
(window as any).__TAURI_INTERNALS__ = {
  invoke: async (cmd: string, args: any) => {
    if (cmd === "core_call") {
      const m = args?.method;
      const p = args?.params || {};
      if (m === "annotation.list") return loadStore().map((r) => ({ ...r }));
      if (m === "annotation.add") {
        const row: Row = {
          // id 必须全局唯一：用时间戳+自增。
          // 早期写成 `a${++seq}` —— 页面重载后 seq 归零，新记录与
          // sessionStorage 里的旧记录撞 id，前端的「按 id 去重」就把旧记录
          // 顶掉了（表现：划一次词，列表条数不增反减）。
          id: `a${Date.now().toString(36)}-${++seq}`,
          text: String(p.text || ""),
          cfi: String(p.cfi || ""),
          note: "",
          chapter: String(p.chapter || ""),
          at: Date.now(),
          color: String(p.color || ""),
          style: String(p.style || "highlight"),
        };
        saveStore([row, ...loadStore()]);
        return { ok: true, item: row };
      }
      if (m === "annotation.style") {
        const rows = loadStore();
        const row = rows.find((r) => r.id === p.id);
        if (!row) return { ok: false, error: "标注不存在" };
        row.color = String(p.color || "");
        row.style = String(p.style || "highlight");
        saveStore(rows);
        return { ok: true, item: { ...row } };
      }
      if (m === "annotation.remove") {
        const rows = loadStore().filter((r) => r.id !== p.id);
        saveStore(rows);
        return { ok: true };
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
  const viewRef = useRef<any>(null);
  const [ready, setReady] = useState(false);
  const [viewErr, setViewErr] = useState("");
  const [theme, setTheme] = useState<any>("paper");
  const [color, setColor] = useState("yellow");
  const [style, setStyle] = useState<any>("highlight");
  const notices = useRef<string[]>([]);
  // mouseup 触发计数：诊断「划词监听到底绑没绑上」
  const captureCountRef = useRef(0);
  // 当前生效的背景色（决定高亮取色板的哪一档）
  const prefsBg = "#fbfaf7";

  const highlights = useHighlights(
    "f02-key",
    viewRef,
    theme,
    color,
    style,
    (m) => { notices.current.push(m); (window as any).__notices = notices.current; },
    prefsBg,
  );

  // onDocReady 的稳定引用：放进 ref，view 创建的 effect 才能只依赖 bookUrl。
  // 直接把它放进依赖里会让 effect 每次渲染都重跑 → view 被反复重建，
  // 正文 iframe 一换，划词绑定的 doc 就对不上了。
  const onDocReadyRef = useRef(highlights.onDocReady);
  onDocReadyRef.current = highlights.onDocReady;

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const el = document.createElement("foliate-view");
        el.style.width = "760px";
        el.style.height = "520px";
        hostRef.current!.appendChild(el);
        viewRef.current = el;
        // 换节后要把新的 doc 绑上（划词要绑 mouseup）。
        // 必须在这里绑 —— 另一个 useEffect 跑的时候 viewRef.current 还是 null，
        // 「v 为空就 return」会让监听永远绑不上（划词没反应）。
        el.addEventListener("load", (e: any) => {
          onDocReadyRef.current(e?.detail?.doc);
        });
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

  /** 覆盖层现状：图元数、每个图元的样式与颜色 */
  const overlayInfo = useCallback(() => {
    const v = viewRef.current;
    const contents = v?.renderer?.getContents?.()[0];
    const svg = contents?.overlayer?.element;
    const groups: any[] = [];
    for (const g of Array.from(svg?.childNodes || []) as any[]) {
      if (g.tagName !== "g") continue;
      groups.push({
        fill: g.getAttribute("fill"),
        stroke: g.getAttribute("stroke"),
        opacity: g.style?.opacity,
        blend: g.style?.mixBlendMode,
        shapes: Array.from(g.childNodes || []).map((s: any) => ({
          tag: s.tagName,
          x: Number(s.getAttribute("x") || s.getAttribute("x1") || 0),
          y: Number(s.getAttribute("y") || s.getAttribute("y1") || 0),
          w: Number(s.getAttribute("width") || 0),
          h: Number(s.getAttribute("height") || 0),
        })),
      });
    }
    return { count: groups.length, groups };
  }, []);

  /** 在正文里划词：选中第 n 个文本节点的第 off 个字符起、len 个字符 */
  const selectText = useCallback((nodeIdx: number, off: number, len: number) => {
    const v = viewRef.current;
    const doc = v?.renderer?.getContents?.()[0]?.doc;
    if (!doc) return { ok: false, error: "没有正文" };
    const texts: any[] = [];
    const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
    let n: any;
    while ((n = walker.nextNode())) texts.push(n);
    const node = texts[nodeIdx];
    if (!node) return { ok: false, error: "文本节点不存在", total: texts.length };
    const sel = doc.getSelection();
    const range = doc.createRange();
    range.setStart(node, off);
    range.setEnd(node, Math.min(node.nodeValue.length, off + len));
    sel.removeAllRanges();
    sel.addRange(range);
    // 触发 mouseup（划词靠它）
    node.parentElement?.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
    return { ok: true, selected: sel.toString() };
  }, []);

  const clearSelection = useCallback(() => {
    const v = viewRef.current;
    const doc = v?.renderer?.getContents?.()[0]?.doc;
    doc?.getSelection()?.removeAllRanges();
    return true;
  }, []);

  /** 跳到指定 section（触发换节 → overlay 重建 → 重放） */
  const goSection = useCallback(async (index: number) => {
    const v = viewRef.current;
    await v.goTo(index);
    await new Promise((r) => setTimeout(r, 400));
    return true;
  }, []);

  /** 改字号（触发重排 → overlay 要重放） */
  const setFontSize = useCallback(async (px: number) => {
    const v = viewRef.current;
    const doc = v?.renderer?.getContents?.()[0]?.doc;
    if (!doc) return false;
    const style = doc.createElement("style");
    style.textContent = `body { font-size: ${px}px !important; }`;
    doc.head.appendChild(style);
    // 模拟阅读器的重排：setStyles + render
    v.renderer.setStyles(["", `body { font-size: ${px}px !important; }`]);
    v.renderer.render();
    await new Promise((r) => setTimeout(r, 500));
    return true;
  }, []);

  /** 造 N 条标注并重放，测耗时 */
  const benchReplay = useCallback(async (n: number) => {
    const v = viewRef.current;
    const doc = await v.book.sections[0].createDocument();
    const rows: Row[] = [];
    for (let i = 0; i < n; i++) {
      const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      const node: any = walker.nextNode();
      if (!node) break;
      const range = doc.createRange();
      range.setStart(node, 0);
      range.setEnd(node, Math.min(5, node.nodeValue.length));
      const CFI = await import("foliate-js/epubcfi.js");
      const cfi = CFI.joinIndir(v.book.sections[0].cfi, CFI.fromRange(range));
      rows.push({
        id: `bench-${i}`, text: `bench${i}`, cfi, note: "",
        chapter: "第 1 节", at: Date.now(), color: "yellow", style: "highlight",
      });
    }
    saveStore(rows);
    await highlights.reload();
    await new Promise((r) => setTimeout(r, 300));
    const t0 = performance.now();
    const res = await highlights.replay(0);
    const ms = performance.now() - t0;
    return { ms: Math.round(ms), n: rows.length, res };
  }, [highlights]);

  // 暴露给 CDP
  useEffect(() => {
    (window as any).__hl = {
      ready,
      viewErr,
      records: highlights.records,
      pending: highlights.pending,
      broken: highlights.broken,
      palette: highlights.palette,
      styles: highlights.styles,
      notices: notices.current,
      // 划词计数：用于诊断「mouseup 有没有触发到」
      captureCount: captureCountRef.current,
      overlayInfo,
      selectText,
      clearSelection,
      goSection,
      setFontSize,
      benchReplay,
      highlight: highlights.highlight,
      remove: highlights.remove,
      setStyle: highlights.setStyle,
      reload: highlights.reload,
      replay: highlights.replay,
      setTheme: setTheme,
      setColor: setColor,
      setStylePref: setStyle,
      view: () => viewRef.current,
      sectionCount: () => viewRef.current?.book?.sections?.length ?? 0,
    };
  });

  return (
    <div>
      <div ref={hostRef} />
      <div id="status">{JSON.stringify({
        ready, viewErr, records: highlights.records.length,
        overlay: overlayInfo().count,
      })}</div>
    </div>
  );
}

const params = new URLSearchParams(location.search);
createRoot(document.getElementById("root")!).render(
  <App bookUrl={params.get("book") || "/fixtures/hl-book.epub"} />,
);
