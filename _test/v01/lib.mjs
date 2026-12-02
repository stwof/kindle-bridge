/* 独立验证工具（V01）：F-01 书内搜索的验证方自写。
 *
 * 与实现者提交的 _test/f01-*.mjs 完全独立：
 *   - 自己的极简 CDP 客户端
 *   - 自己的静态服务器
 *   - 自己的 vite 构建编排
 *   - 自己的断言计数器
 * 不依赖实现者的任何断言逻辑。
 */
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const ROOT = path.resolve(__dirname, "..", "..");
export const APP = path.join(ROOT, "app");

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json",
  ".epub": "application/epub+zip",
  ".cbz": "application/vnd.comicbook+zip",
  ".mobi": "application/x-mobipocket-ebook",
  ".svg": "image/svg+xml",
  ".png": "image/png",
};

export function findBrowser() {
  const cands = [
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
  ];
  return cands.find((p) => fs.existsSync(p)) || null;
}

/** 极简 CDP 客户端 */
export class CDP {
  constructor(ws) {
    this.ws = ws;
    this.id = 0;
    this.pending = new Map();
    this.logs = [];
  }
  static async connect(wsUrl) {
    const ws = new WebSocket(wsUrl);
    const c = new CDP(ws);
    await new Promise((res, rej) => {
      ws.addEventListener("open", res, { once: true });
      ws.addEventListener("error", () => rej(new Error("WebSocket 连接失败")), { once: true });
    });
    ws.addEventListener("message", (ev) => {
      let m;
      try { m = JSON.parse(ev.data); } catch { return; }
      if (m.id && c.pending.has(m.id)) {
        const { res, rej } = c.pending.get(m.id);
        c.pending.delete(m.id);
        m.error ? rej(new Error(m.error.message)) : res(m.result);
      } else if (m.method === "Runtime.consoleAPICalled") {
        c.logs.push({
          type: m.params.type,
          text: (m.params.args || []).map((a) => a.value ?? a.description ?? a.type).join(" "),
        });
      } else if (m.method === "Runtime.exceptionThrown") {
        c.logs.push({
          type: "exception",
          text: m.params.exceptionDetails?.exception?.description
            || m.params.exceptionDetails?.text || "unknown",
        });
      }
    });
    return c;
  }
  send(method, params = {}, timeoutMs = 120000) {
    const id = ++this.id;
    return new Promise((res, rej) => {
      this.pending.set(id, { res, rej });
      this.ws.send(JSON.stringify({ id, method, params }));
      setTimeout(() => {
        if (this.pending.has(id)) {
          this.pending.delete(id);
          rej(new Error(`CDP 超时(${timeoutMs}ms): ${method}`));
        }
      }, timeoutMs);
    });
  }
  /** 在页面里执行 async 函数体，返回值按值传出 */
  async eval(body) {
    const r = await this.send("Runtime.evaluate", {
      expression: `(async () => { ${body} })()`,
      returnByValue: true,
      awaitPromise: true,
    });
    if (r.exceptionDetails) {
      const d = r.exceptionDetails;
      throw new Error(`页面异常: ${d.exception?.description || d.text}`);
    }
    return r.result.value;
  }
  close() { try { this.ws.close(); } catch { /* ignore */ } }
}

/** 起浏览器并连上 CDP */
export async function launch(cdpPort, profileDir) {
  const exe = findBrowser();
  if (!exe) throw new Error("找不到 Edge/Chrome");
  // 不删 profile 目录：浏览器 profile 动辄几百个文件，递归删除会被环境的
  // 批量删除守卫拦下。Edge 每次启动会自己清理过期缓存，用独立目录即可隔离。
  fs.mkdirSync(profileDir, { recursive: true });
  const proc = spawn(exe, [
    `--remote-debugging-port=${cdpPort}`,
    `--user-data-dir=${profileDir}`,
    "--headless=new",
    "--disable-gpu",
    "--no-first-run",
    "--no-default-browser-check",
    "--no-proxy-server",
    "--mute-audio",
    "--window-size=1400,900",
    "about:blank",
  ], { stdio: "ignore" });

  let wsUrl = null;
  for (let i = 0; i < 100; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${cdpPort}/json/list`)).json();
      const page = list.find((t) => t.type === "page" && t.webSocketDebuggerUrl);
      if (page) { wsUrl = page.webSocketDebuggerUrl; break; }
    } catch { /* 还没起来 */ }
    await new Promise((r) => setTimeout(r, 300));
  }
  if (!wsUrl) {
    try { proc.kill(); } catch { /* ignore */ }
    throw new Error("浏览器调试端口未就绪");
  }
  const cdp = await CDP.connect(wsUrl);
  await cdp.send("Page.enable");
  await cdp.send("Runtime.enable");
  await cdp.send("Log.enable").catch(() => {});
  return { cdp, proc };
}

/** 静态服务器：站点根 + 额外的绝对路径映射 */
export function serve(port, rootDir, extra = {}) {
  const server = http.createServer((req, res) => {
    const url = decodeURIComponent((req.url || "/").split("?")[0]);
    if (extra[url]) {
      const { file, type } = extra[url];
      res.writeHead(200, { "content-type": type || "application/octet-stream" });
      fs.createReadStream(file).pipe(res);
      return;
    }
    const f = path.join(rootDir, url === "/" ? "index.html" : url.replace(/^\/+/, ""));
    if (fs.existsSync(f) && fs.statSync(f).isFile()) {
      res.writeHead(200, { "content-type": MIME[path.extname(f).toLowerCase()] || "application/octet-stream" });
      fs.createReadStream(f).pipe(res);
      return;
    }
    res.writeHead(404, { "content-type": "text/plain" });
    res.end("not found: " + url);
  });
  return new Promise((res) => server.listen(port, "127.0.0.1", () => res(server)));
}

/**
 * 把 _test/v01/harness/<kind> 拷到 app/.v01-<kind> 下用 vite 构建。
 * 放进 app/ 是为了直接复用 app/node_modules 里的 react / vite / foliate-js。
 */
export async function buildHarness(kind) {
  const src = path.join(__dirname, "harness", kind);
  const stage = path.join(APP, `.v01-${kind}`);
  // 不递归删 stage：它含 vite 构建产物（几十个文件），递归删除会触发环境的
  // 批量删除守卫（>50 文件即拦），而且「目录已存在」恰好只在重复运行时发生
  // —— 表现为单独跑通过、串在回归里必失败。改为只覆盖需要���文件。
  fs.mkdirSync(stage, { recursive: true });
  for (const f of fs.readdirSync(src)) {
    fs.copyFileSync(path.join(src, f), path.join(stage, f));
  }
  fs.writeFileSync(path.join(stage, "vite.config.mjs"), `import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({
  root: ${JSON.stringify(stage)},
  plugins: [react()],
  build: { outDir: ${JSON.stringify(path.join(stage, "out"))}, emptyOutDir: true },
});
`);
  const bin = path.join(APP, "node_modules/.bin/vite.cmd");
  const r = spawn(bin, ["build", "--config", path.join(stage, "vite.config.mjs")], {
    cwd: APP, stdio: "pipe", shell: true,
  });
  let out = "";
  r.stdout.on("data", (d) => { out += d; });
  r.stderr.on("data", (d) => { out += d; });
  return new Promise((res, rej) => {
    r.on("exit", (code) => {
      if (code !== 0) rej(new Error(`harness 构建失败:\n${out}`));
      else res(path.join(stage, "out"));
    });
  });
}

/** 断言计数器 */
export function makeAssert(label) {
  const st = { label, pass: 0, fail: 0, failures: [], name: label };
  st.ok = (name, cond, detail = "") => {
    if (cond) { st.pass++; console.log(`  ✓ ${name}`); }
    else {
      st.fail++;
      st.failures.push(`${name}${detail ? " :: " + detail : ""}`);
      console.log(`  ✗ ${name}${detail ? "  → " + detail : ""}`);
    }
    return !!cond;
  };
  st.eq = (name, actual, expected) =>
    st.ok(name, Object.is(actual, expected), `实际=${JSON.stringify(actual)} 期望=${JSON.stringify(expected)}`);
  st.section = (t) => console.log(`\n── ${t}`);
  st.summary = () => {
    console.log(`\n[${st.label}] 通过 ${st.pass} / 失败 ${st.fail}`);
    if (st.fail) {
      console.log("失败项:");
      st.failures.forEach((f) => console.log("  - " + f));
      process.exitCode = 1;
    }
    return st;
  };
  return st;
}

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
