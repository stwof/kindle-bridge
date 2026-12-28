import { useEffect, useState } from "react";
import type { ComponentType } from "react";
import Library from "./pages/Library";
import LastRead from "./pages/LastRead";
import Reader from "./pages/Reader";
import { Dashboard, Freebooks, Guide, Notes, Vocab } from "./pages/Panels";
import Stats from "./pages/Stats";
import Plugins from "./pages/Plugins";
import { Convert, Deliver, Export, Voice } from "./pages/Tools";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/pages.css";

export type BookRef = { key: string; title: string };

type Route = { name: string; key?: string };

// 导航按功能分四组；hash 与旧版一致，验收脚本不受影响
const NAV_GROUPS = [
  {
    label: "书库",
    items: [
      { name: "library", label: "书架", href: "#/" },
      { name: "read", label: "阅读", href: "#/read" },
      { name: "dashboard", label: "概览", href: "#/dashboard" },
      { name: "stats", label: "统计", href: "#/stats" },
    ],
  },
  {
    label: "阅读产出",
    items: [
      { name: "notes", label: "笔记", href: "#/notes" },
      { name: "vocab", label: "生词", href: "#/vocab" },
    ],
  },
  {
    label: "工具",
    items: [
      { name: "deliver", label: "投递", href: "#/deliver" },
      { name: "convert", label: "转换", href: "#/convert" },
      { name: "export", label: "导出", href: "#/export" },
    ],
  },
  {
    label: "探索",
    items: [
      { name: "freebooks", label: "公版书", href: "#/freebooks" },
      { name: "voice", label: "朗读", href: "#/voice" },
      { name: "plugins", label: "插件", href: "#/plugins" },
      { name: "guide", label: "指南", href: "#/guide" },
    ],
  },
];

// 路由 → 页面组件；#/read/<key> 特判为阅读页
const ROUTES: Record<string, ComponentType> = {
  dashboard: Dashboard,
  stats: Stats,
  read: LastRead,
  notes: Notes,
  vocab: Vocab,
  deliver: Deliver,
  convert: Convert,
  export: Export,
  freebooks: Freebooks,
  voice: Voice,
  plugins: Plugins,
  guide: Guide,
};

// 路由：#/read/<key> 打开阅读页，其余走导航页
function parseHash(): Route {
  const h = location.hash.replace(/^#\/?/, "");
  if (!h) return { name: "library" };
  if (h.startsWith("read/")) return { name: "reader", key: h.slice(5) };
  return { name: h };
}

export default function App() {
  const [route, setRoute] = useState<Route>(parseHash);

  useEffect(() => {
    const onHash = () => setRoute(parseHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const open = (b: BookRef) => {
    location.hash = `#/read/${b.key}`;
  };

  const isReader = route.name === "reader" && !!route.key;
  const Page = ROUTES[route.name];

  let page = <Library onOpen={open} />;
  if (!isReader && Page) page = <Page />;

  return (
    <div className="shell">
      <header className="topbar">
        <span className="logo">KB</span>
        <span className="brand">Kindle Bridge</span>
        {isReader && (
          <button className="back" onClick={() => { location.hash = ""; }}>
            ← 书架
          </button>
        )}
      </header>

      {!isReader && (
        <nav className="topnav">
          {NAV_GROUPS.map((g, gi) => (
            <span className="nav-group" key={g.label}>
              {gi > 0 && <span className="nav-sep" aria-hidden />}
              <span className="nav-label">{g.label}</span>
              {g.items.map((n) => (
                <a
                  key={n.name}
                  href={n.href}
                  className={route.name === n.name ? "on" : ""}
                >
                  {n.label}
                </a>
              ))}
            </span>
          ))}
        </nav>
      )}

      <main className={isReader ? "content content-reader" : "content"}>
        {isReader ? <Reader book={{ key: route.key!, title: "" }} /> : page}
      </main>
    </div>
  );
}
