// 独立验证用 harness：真实 Reader 组件（三段侧栏 + 真实 useSearch）。
// 与实现者的 harness/reader/main.tsx 无关，我自己写的。
//
// 关键：这里能模拟「切书」——通过 hash 里的 ?key= 切换 book.key，
// 让 Reader 在同一个 React 组件实例里换书（App.tsx 里 route.key 变化时
// 也是同一个 Reader 实例复用，不会重新挂载）。
import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import Reader from "../src/pages/Reader";
import "../src/styles/tokens.css";
import "../src/styles/base.css";
import "../src/styles/pages.css";

// 假的书目表：key -> { meta, url }
const BOOKS: Record<string, { title: string; ext: string; url: string }> = {
  "book-a": { title: "甲书", ext: ".epub", url: "/fixtures/hits-010.epub" },
  "book-b": { title: "乙书", ext: ".epub", url: "/fixtures/two-section.epub" },
  "book-big": { title: "大书", ext: ".epub", url: "/fixtures/big-book.epub" },
  "book-comic": { title: "漫画", ext: ".cbz", url: "/fixtures/comic.cbz" },
};

const params = new URLSearchParams(location.search);
const initialKey = params.get("key") || "book-a";

// --- 顶掉 Tauri IPC：让 api.* 返回可控的假数据 ---
const bookmarksStore: any[] = [];
let annotStore: any[] = [];
const progressStore: Record<string, any> = {};

(window as any).__TAURI_INTERNALS__ = {
  invoke: async (cmd: string, args: any) => {
    if (cmd === "core_call") {
      const m = args?.method;
      const key = String(args?.params?.key || "");
      if (m === "book.meta") {
        const b = BOOKS[key] || { title: "未知", ext: ".epub" };
        return {
          key, title: b.title, author: "验证者", ext: b.ext, size: 1,
          last: progressStore[key] || {},
        };
      }
      if (m === "bookmark.list") return bookmarksStore.filter((b) => b.key === key);
      if (m === "bookmark.add") {
        const item = {
          key, id: "bm" + (bookmarksStore.length + 1),
          cfi: String(args?.params?.cfi || ""),
          chapter: String(args?.params?.chapter || ""),
          excerpt: String(args?.params?.excerpt || ""),
          created_at: 1700000000,
        };
        bookmarksStore.push(item);
        return { ok: true, item };
      }
      if (m === "bookmark.remove") {
        const i = bookmarksStore.findIndex((b) => b.id === args?.params?.id);
        if (i >= 0) bookmarksStore.splice(i, 1);
        return { ok: true };
      }
      if (m === "annotation.list") return annotStore.filter((a) => a.key === key);
      if (m === "annotation.add") {
        const item = {
          key, id: "an" + (annotStore.length + 1),
          text: String(args?.params?.text || ""),
          cfi: String(args?.params?.cfi || ""),
          chapter: String(args?.params?.chapter || ""),
          note: "",
        };
        annotStore.push(item);
        return { ok: true, item };
      }
      if (m === "annotation.remove") {
        const i = annotStore.findIndex((a) => a.id === args?.params?.id);
        if (i >= 0) annotStore.splice(i, 1);
        return { ok: true };
      }
      if (m === "progress.set") {
        progressStore[key] = {
          cfi: String(args?.params?.cfi || ""),
          percent: Number(args?.params?.percent || 0),
        };
        return { ok: true };
      }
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

// foliate 用 http://kb.localhost/book/<key> 取书 —— 转成本地样本
const origFetch = window.fetch.bind(window);
window.fetch = ((input: any, init?: any) => {
  const url = typeof input === "string" ? input : input?.url || "";
  if (url.includes("kb.localhost/book/")) {
    const key = decodeURIComponent(url.split("/book/")[1] || "");
    const b = BOOKS[key];
    return origFetch(b ? b.url : "/fixtures/hits-010.epub", init);
  }
  return origFetch(input, init);
}) as any;

function App() {
  const [key, setKey] = useState(initialKey);
  const [tick, setTick] = useState(0);

  // 心跳：用于观测 UI 是否冻结（搜索期间 tick 是否还在走）
  useEffect(() => {
    const t = setInterval(() => setTick((x) => x + 1), 200);
    return () => clearInterval(t);
  }, []);

  // 暴露切书能力给 CDP
  useEffect(() => {
    (window as any).__app = {
      getKey: () => key,
      switchBook: (k: string) => setKey(k),
      tick: () => tick,
      bookmarks: () => bookmarksStore.slice(),
      annots: () => annotStore.slice(),
    };
  }, [key, tick]);

  // 观测 renderer.render() 调用次数（重排次数）与正文区宽度
  useEffect(() => {
    const w = window as any;
    w.__renderCalls = 0;
    w.__widths = [];
    let patched: any = null;
    const t = setInterval(() => {
      const v = w.__readerView;
      if (!v || !v.renderer) return;
      if (v.renderer === patched) return;
      patched = v.renderer;
      const orig = v.renderer.render.bind(v.renderer);
      v.renderer.render = (...args: any[]) => {
        w.__renderCalls++;
        return orig(...args);
      };
    }, 120);
    return () => clearInterval(t);
  }, []);

  // 宽度采样：正文区（.reader-stage / .reader-host / foliate-view）的实际像素
  useEffect(() => {
    const w = window as any;
    const sample = (tag: string) => {
      const stage = document.querySelector(".reader-stage") as HTMLElement | null;
      const host = document.querySelector(".reader-host") as HTMLElement | null;
      const fv = document.querySelector("foliate-view") as HTMLElement | null;
      const panel = document.querySelector(".reader-panel") as HTMLElement | null;
      const rec = {
        tag,
        t: Date.now(),
        stageW: stage ? Math.round(stage.getBoundingClientRect().width) : -1,
        hostW: host ? Math.round(host.getBoundingClientRect().width) : -1,
        fvW: fv ? Math.round(fv.getBoundingClientRect().width) : -1,
        panelW: panel ? Math.round(panel.getBoundingClientRect().width) : -1,
        renderCalls: w.__renderCalls ?? 0,
      };
      w.__widths.push(rec);
      return rec;
    };
    w.__sampleWidth = sample;
  }, []);

  return (
    <div style={{ height: "100vh" }}>
      <Reader book={{ key, title: BOOKS[key]?.title || "" }} />
      <div id="tick">{tick}</div>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode><App /></StrictMode>
);
