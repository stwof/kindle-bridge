// 用真实的 Reader 组件（真实三段式侧栏 + 真实 useSearch）跑一遍。
// 通过 stub window.__TAURI_INTERNALS__.invoke 顶掉 Tauri IPC，
// 让 api.meta / api.bookmarks 等返回假数据，foliate 侧仍读真实 EPUB。
import { StrictMode, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import Reader from "../src/pages/Reader";
import Stats from "../src/pages/Stats";

const KEY = "f01-test-key";
const FAKE_META = {
  key: KEY, title: "测试书", author: "某作者", ext: ".epub", size: 1,
  last: {}, bookmarks: [], annotations: [],
};

// --- 顶掉 Tauri IPC ---
// F-06 划词工具条要验证四个动作的调用链，把调用记录到 __f06Calls 供 CDP 读取。
const f06Calls: any[] = [];
(window as any).__f06Calls = f06Calls;
const f08Calls: any[] = [];
(window as any).__f08Calls = f08Calls;
const f12Calls: any[] = [];
(window as any).__f12Calls = f12Calls;
const f11Calls: any[] = [];
(window as any).__f11Calls = f11Calls;
const dwellStore: Record<string, Record<string, number>> = {};
if (location.search.includes("seed=f11dwell")) {
  dwellStore[KEY] = { "0": 42, "1": 18, "4": 95, "12": 60 };
}
let annotSeq = 0;
// F-08/F-12 验收专用内存库（按书 key 存，切书后仍保留）
const HISTORY_LIMIT = 20;
const histByKey: Record<string, any[]> = {};
const pinByKey: Record<string, any> = {};
const statsStore: Record<string, any> = {};
const dailyStore: Record<string, any> = {};
const SEEDED_HS = location.search.includes("seed=f08f12");
if (SEEDED_HS) {
  const now = Math.floor(Date.now() / 1000);
  histByKey[KEY] = [
    { cfi: "epubcfi(/6/2!/4/2,1)", percent: 10, chapter: "第 1 节", at: now - 30 },
    { cfi: "epubcfi(/6/4!/4/2,2)", percent: 20, chapter: "第 2 节", at: now - 60 },
    { cfi: "epubcfi(/6/6!/4/2,3)", percent: 30, chapter: "第 3 节", at: now - 90 },
  ];
  pinByKey[KEY] = {
    cfi: "epubcfi(/6/8!/4/2,4)", percent: 40, chapter: "第 4 节",
    label: "", at: now - 120,
  };
  statsStore[KEY] = { seconds: 185, pages: 12, sessions: 1, at: now - 60 };
  const day = new Date().toISOString().slice(0, 10);
  dailyStore[day] = { seconds: 185, pages: 12, sessions: 1, at: now - 60 };
}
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
      if (m === "book.meta") return { ...FAKE_META, key: p.key || KEY };
      // F-08：历史位置与固定页（与 kindle/reader.py 同口径）
      if (m === "progress.historyGet") {
        f08Calls.push({ method: m, key: p.key });
        return { history: (histByKey[p.key] || []).slice(), pin: pinByKey[p.key] || null };
      }
      if (m === "progress.historyAdd") {
        f08Calls.push({ method: m, key: p.key, cfi: p.cfi, percent: p.percent });
        const list = (histByKey[p.key] || []).filter((h) => h.cfi !== p.cfi);
        list.unshift({ cfi: p.cfi, percent: p.percent, chapter: p.chapter || "",
          at: Math.floor(Date.now() / 1000) });
        histByKey[p.key] = list.slice(0, HISTORY_LIMIT);
        return { ok: true, history: histByKey[p.key].slice() };
      }
      if (m === "progress.pinSet") {
        f08Calls.push({ method: m, key: p.key, cfi: p.cfi });
        const pin = { cfi: p.cfi, percent: p.percent, chapter: p.chapter || "",
          label: p.label || "", at: Math.floor(Date.now() / 1000) };
        pinByKey[p.key] = pin;
        return { ok: true, pin };
      }
      if (m === "progress.pinClear") {
        f08Calls.push({ method: m, key: p.key });
        delete pinByKey[p.key];
        return { ok: true };
      }
      if (m === "progress.pins") {
        return Object.entries(pinByKey).map(([key, pin]) => ({ ...pin, key }));
      }
      // F-12：阅读统计（心跳不计会话；结算时按 sessionSeconds >= 30 判定）
      if (m === "stats.add") {
        f12Calls.push({ ...p });
        const secs = Math.max(0, Number(p.seconds) || 0);
        const pages = Math.max(0, Number(p.pages) || 0);
        const eff = p.sessionSeconds == null ? secs : Number(p.sessionSeconds);
        const valid = p.countSession !== false && eff >= 30;
        const cur = statsStore[p.key] || { seconds: 0, pages: 0, sessions: 0, at: 0 };
        cur.seconds = Math.round((cur.seconds + secs) * 10) / 10;
        cur.pages += pages;
        if (valid) cur.sessions += 1;
        cur.at = Math.floor(Date.now() / 1000);
        statsStore[p.key] = cur;
        const day = new Date().toISOString().slice(0, 10);
        const d = dailyStore[day] || { seconds: 0, pages: 0, sessions: 0 };
        d.seconds = Math.round((d.seconds + secs) * 10) / 10;
        d.pages += pages;
        if (valid) d.sessions += 1;
        dailyStore[day] = d;
        return { ok: true, stats: cur, daily: d };
      }
      if (m === "stats.get") return statsStore[p.key] || {};
      // F-11：每页停留时长
      if (m === "stats.pageDwell") {
        f11Calls.push({ ...p });
        const rec = dwellStore[p.key] || {};
        const pk = String(p.page);
        rec[pk] = Math.round(((rec[pk] || 0) + (Number(p.seconds) || 0)) * 10) / 10;
        dwellStore[p.key] = rec;
        return { ok: true, page: p.page, seconds: rec[pk] };
      }
      if (m === "stats.pageDwellGet") return dwellStore[p.key] || {};
      if (m === "stats.overview") {
        const total = { seconds: 0, pages: 0, sessions: 0 };
        const books = Object.entries(statsStore).map(([key, s]) => {
          total.seconds = Math.round((total.seconds + s.seconds) * 10) / 10;
          total.pages += s.pages;
          total.sessions += s.sessions;
          return { key, title: key === KEY ? "测试书" : "另一本书", ...s };
        });
        const days: any[] = [];
        for (let i = 13; i >= 0; i--) {
          const d = new Date(Date.now() - i * 86400000).toISOString().slice(0, 10);
          days.push({ day: d, ...(dailyStore[d] || { seconds: 0, pages: 0, sessions: 0 }) });
        }
        return { total, daily: days, books };
      }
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
const FIXTURE = location.search.includes("fixture=f11")
  ? "/probe-f11-300p.epub"
  : location.search.includes("fixture=plain")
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

const OTHER_KEY = "f01-test-key-2";

function App() {
  const [n, setN] = useState(0);
  const [bookKey, setBookKey] = useState(() => {
    const m = location.hash.match(/^#\/read\/(.+)$/);
    return m ? decodeURIComponent(m[1]) : KEY;
  });
  useEffect(() => {
    const t = setInterval(() => setN((x) => x + 1), 500);
    return () => clearInterval(t);
  }, []);
  // F-08：模拟应用切书（真实场景由 App.tsx 的 hash 路由驱动）
  useEffect(() => {
    const onHash = () => {
      const m = location.hash.match(/^#\/read\/(.+)$/);
      setBookKey(m ? decodeURIComponent(m[1]) : KEY);
    };
    window.addEventListener("hashchange", onHash);
    (window as any).__switchBook = (k: string) => { location.hash = `#/read/${k}`; };
    (window as any).__otherKey = OTHER_KEY;
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  return (
    <div>
      <Reader key={bookKey} book={{ key: bookKey, title: "测试书" }} />
      <div id="tick">{n}</div>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  location.search.includes("panel=stats")
    ? <StrictMode><Stats /></StrictMode>
    : <StrictMode><App /></StrictMode>,
);
