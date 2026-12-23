// 用真实的 Reader 组件（真实三段式侧栏 + 真实 useSearch）跑一遍。
// 通过 stub window.__TAURI_INTERNALS__.invoke 顶掉 Tauri IPC，
// 让 api.meta / api.bookmarks 等返回假数据，foliate 侧仍读真实 EPUB。
import { StrictMode, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import Reader from "../src/pages/Reader";

const KEY = "f01-test-key";
const FAKE_META = {
  key: KEY, title: "测试书", author: "某作者", ext: ".epub", size: 1,
  last: {}, bookmarks: [], annotations: [],
};

// --- 顶掉 Tauri IPC ---
// F-06 划词工具条要验证四个动作的调用链，把调用记录到 __f06Calls 供 CDP 读取。
const f06Calls: any[] = [];
(window as any).__f06Calls = f06Calls;
let annotSeq = 0;
// F-07 验收专用：?seed=f07 时预置书签/高亮/笔记三类样本；
// 不带该参数时保持空库，不影响 F-06 的划词去重与计数断言。
const SEEDED = location.search.includes("seed=f07");
const SEED_BOOKMARKS = SEEDED ? [
  { id: "bm-1", cfi: "epubcfi(/6/2[chap01]!/4/2/2)", chapter: "第一章",
    excerpt: "星夜书签", note: "", created_at: 1700000000, updated_at: 1700000000 },
  { id: "bm-2", cfi: "epubcfi(/6/4[ chap02]!/4/2/2)", chapter: "第二章",
    excerpt: "晨光书签", note: "", created_at: 1700000100, updated_at: 1700000100 },
] : [];
const annots: any[] = SEEDED ? [
  { id: "an-1", text: "高亮片段：书中自有黄金屋", cfi: "epubcfi(/6/2[chap01]!/4/2,4)",
    chapter: "第一章", note: "", color: "#fde68a", style: "highlight", at: 1700000200 },
  { id: "an-2", text: "笔记片段：读后有感", cfi: "epubcfi(/6/4[chap02]!/4/2,4)",
    chapter: "第二章", note: "这段值得回头再看", color: "#fde68a", style: "highlight", at: 1700000300 },
] : [];

(window as any).__TAURI_INTERNALS__ = {
  invoke: async (cmd: string, args: any) => {
    if (cmd === "core_call") {
      const m = args?.method;
      const p = args?.params || {};
      if (m === "book.meta") return FAKE_META;
      if (m === "bookmark.list") return SEED_BOOKMARKS.slice();
      if (m === "annotation.list") return annots.slice();
      if (m === "annotation.add") {
        f06Calls.push({ method: m, text: p.text, cfi: p.cfi, pre: p.pre, post: p.post });
        const item = {
          id: `a-${++annotSeq}`, text: p.text, cfi: p.cfi,
          chapter: p.chapter, color: p.color, style: p.style,
          pre: p.pre, post: p.post, at: Date.now(),
        };
        annots.push(item);
        return { ok: true, item };
      }
      if (m === "annotation.remove") {
        f06Calls.push({ method: m, id: p.id });
        const i = annots.findIndex((a) => a.id === p.id);
        if (i >= 0) annots.splice(i, 1);
        return { ok: true };
      }
      if (m === "progress.set") return { ok: true };
      if (m === "shelf.list") return [];
      if (m === "dict.lookup") {
        f06Calls.push({ method: m, word: p.word });
        return { found: true, word: p.word, definition: "测试释义" };
      }
      if (m === "tts.synth") {
        f06Calls.push({ method: m, text: p.text });
        return { ok: true, name: "f06-test.wav", duration: 1.0 };
      }
      return {};
    }
    if (cmd === "ensure_book") return { ok: true, converted: false, cached: true };
    if (cmd === "refresh_shelf_paths") return { ok: true };
    return {};
  },
  transformCallback: (cb: any) => cb,
  unregisterCallback: () => {},
  convertFileSrc: (p: string) => p,
};

// 剪贴板也记进 __f06Calls（headless WebView 下权限不稳定，不依赖真实系统剪贴板）
Object.defineProperty(navigator, "clipboard", {
  configurable: true,
  value: { writeText: async (text: string) => { f06Calls.push({ method: "clipboard.writeText", text }); } },
});

// foliate 用 http://kb.localhost/book/<key> 取书，把它转到本地测试服务器。
// 默认 /probe-book.epub；?fixture=plain 时切到普通书（验 F-09/F-10 无脚注无图不受影响）。
const FIXTURE = location.search.includes("fixture=plain")
  ? "/plain-book.epub" : "/probe-book.epub";
const origFetch = window.fetch;
window.fetch = ((input: any, init?: any) => {
  const url = typeof input === "string" ? input : input?.url || "";
  if (url.includes("kb.localhost/book/")) {
    const u = new URL(url);
    return origFetch(FIXTURE + u.search, init);
  }
  return origFetch(input, init);
}) as any;

function App() {
  const [n, setN] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setN((x) => x + 1), 500);
    return () => clearInterval(t);
  }, []);
  return (
    <div>
      <Reader book={{ key: KEY, title: "测试书" }} />
      <div id="tick">{n}</div>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
