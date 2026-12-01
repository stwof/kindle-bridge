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
const realFetch = window.fetch.bind(window);
(window as any).__TAURI_INTERNALS__ = {
  invoke: async (cmd: string, args: any) => {
    if (cmd === "core_call") {
      const m = args?.method;
      if (m === "book.meta") return FAKE_META;
      if (m === "bookmark.list") return [];
      if (m === "annotation.list") return [];
      if (m === "progress.set") return { ok: true };
      if (m === "shelf.list") return [];
      if (m === "dict.lookup") return { found: false, word: "" };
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

// foliate 用 http://kb.localhost/book/<key> 取书，把它转到本地测试服务器
const origFetch = window.fetch;
window.fetch = ((input: any, init?: any) => {
  const url = typeof input === "string" ? input : input?.url || "";
  if (url.includes("kb.localhost/book/")) {
    const u = new URL(url);
    return origFetch("/probe-book.epub" + u.search, init);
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
