// F-14 插件管理 UI 实测：真实 Plugins.tsx + 真实 core.ts + 真实 kb_core.py。
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../src/styles/tokens.css";
import "../src/styles/base.css";
import "../src/styles/pages.css";
import Plugins from "../src/pages/Plugins";

createRoot(document.getElementById("root")!).render(
  <StrictMode><Plugins /></StrictMode>,
);
