/* F-01 验证脚本的公共件：
 *   - 把 _test/harness/{panel,reader} 的源码搬进 app/ 下的临时目录并用 vite 构建
 *     （放进 app/ 是为了能直接用 app/node_modules 里的 react/vite/foliate-js）
 *   - 提供一个极简 CDP 客户端（Node 22 自带 WebSocket，不引新依赖）
 *
 * 临时目录名以 .f01- 开头，已在 app/.gitignore 里忽略，不会进版本库。
 */
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import zlib from "node:zlib";
import { fileURLToPath } from "node:url";
import { spawn, spawnSync } from "node:child_process";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const ROOT = path.resolve(__dirname, "..");
export const APP = path.join(ROOT, "app");

export const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".epub": "application/epub+zip",
  ".cbz": "application/vnd.comicbook+zip",
  ".mobi": "application/x-mobipocket-ebook",
};

/** 找一个可用的 Edge/Chrome */
export function findBrowser() {
  return [
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
  ].find((p) => fs.existsSync(p));
}

/**
 * 备好 harness 构建产物。
 * kind: "panel"（useSearch + SearchPanel）或 "reader"（整个 Reader 组件）
 */
export function buildHarness(kind) {
  const src = path.join(__dirname, "harness", kind);
  const stage = path.join(APP, `.f01-harness-${kind}`);
  // 不递归删 stage：它含 vite 构建产物（几十个文件），递归删除会触发环境的
  // 批量删除守卫（>50 文件即拦），且「目录已存在」只在重复运行时发生 ——
  // 表现为单独跑通过、串进回归就失败。改为只覆盖需要的文件。
  fs.mkdirSync(stage, { recursive: true });
  for (const f of fs.readdirSync(src)) {
    fs.copyFileSync(path.join(src, f), path.join(stage, f));
  }
  // 有 shim 的 harness（如 F-14 插件管理）把 Tauri invoke 桥到真实 kb_core.py
  const shim = path.join(stage, "tauri-core-shim.ts");
  const alias = fs.existsSync(shim)
    ? `resolve: { alias: { "@tauri-apps/api/core": ${JSON.stringify(shim)} } },`
    : "";
  const cfg = `import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({
  root: ${JSON.stringify(stage)},
  plugins: [react()],
  ${alias}
  // 不能开 emptyOutDir：out/ 里累积的旧产物会超过环境的批量删除阈值（50 文件），
  // vite 清空时被 [safe-delete][SAFE_DELETE_BULK_CONFIRM_REQUIRED] 拦截 →
  // "Build failed in ~190ms"，表现为「单独跑通过、串在搜索后面就挂」。
  // 关闭后用新 hash 的 assets + 每次重写的 index.html 覆盖即可，旧文件残留无害。
  build: { outDir: ${JSON.stringify(path.join(stage, "out"))}, emptyOutDir: false },
});
`;
  fs.writeFileSync(path.join(stage, "vite.config.mjs"), cfg);

  const bin = path.join(APP, "node_modules/.bin/vite.cmd");
  const r = spawn(bin, ["build", "--config", path.join(stage, "vite.config.mjs")], {
    cwd: APP, stdio: "pipe", shell: true,
  });
  let out = "";
  r.stdout.on("data", (d) => { out += d; });
  r.stderr.on("data", (d) => { out += d; });
  return new Promise((res, rej) => {
    r.on("exit", (code) => {
      if (code !== 0) rej(new Error("harness 构建失败:\n" + out));
      else res(path.join(stage, "out"));
    });
  });
}

/** 极简 CDP 客户端 */
export class CDP {
  constructor(ws) { this.ws = ws; this.id = 0; this.waits = new Map(); this.handlers = []; }
  static async attach(wsUrl) {
    const ws = new WebSocket(wsUrl);
    const c = new CDP(ws);
    await new Promise((res, rej) => {
      ws.addEventListener("open", res, { once: true });
      ws.addEventListener("error", () => rej(new Error("WebSocket 连接失败")), { once: true });
    });
    ws.addEventListener("message", (ev) => {
      let m; try { m = JSON.parse(ev.data); } catch { return; }
      if (m.id && c.waits.has(m.id)) {
        const { res, rej } = c.waits.get(m.id); c.waits.delete(m.id);
        m.error ? rej(new Error(m.error.message)) : res(m.result);
      } else if (m.method) c.handlers.forEach((h) => h(m));
    });
    return c;
  }
  send(method, params = {}) {
    const id = ++this.id;
    return new Promise((res, rej) => {
      this.waits.set(id, { res, rej });
      this.ws.send(JSON.stringify({ id, method, params }));
      setTimeout(() => {
        if (this.waits.has(id)) { this.waits.delete(id); rej(new Error("CDP 超时: " + method)); }
      }, 90000);
    });
  }
  on(fn) { this.handlers.push(fn); }
  async eval(expr) {
    const r = await this.send("Runtime.evaluate", {
      expression: `(async function(){${expr}})()`, returnByValue: true, awaitPromise: true,
    });
    if (r.exceptionDetails) {
      const d = r.exceptionDetails;
      throw new Error(d.exception?.description || d.text || "页面内异常");
    }
    return r.result.value;
  }
  close() { try { this.ws.close(); } catch {} }
}

/** 起浏览器并连上 CDP */
export async function launchBrowser(cdpPort, profileDir) {
  const EDGE = findBrowser();
  if (!EDGE) throw new Error("找不到 Edge/Chrome");
  // 不删 profile 目录：Edge 的 profile 动辄几百个文件，递归删除既会触发环境的
  // 批量删除守卫，也会和上一个测试残留的 Edge 进程抢文件（导致下一套起浏览器时
  // 页面抛异常）。Edge 自己会清理过期缓存，用独立目录即可隔离。
  fs.mkdirSync(profileDir, { recursive: true });
  const proc = spawn(EDGE, [
    `--remote-debugging-port=${cdpPort}`, `--user-data-dir=${profileDir}`,
    "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
    "--no-proxy-server", "--mute-audio", "about:blank",
  ], { stdio: "ignore" });
  let wsUrl = null;
  for (let i = 0; i < 80; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${cdpPort}/json/list`)).json();
      const page = list.find((t) => t.type === "page" && t.webSocketDebuggerUrl);
      if (page) { wsUrl = page.webSocketDebuggerUrl; break; }
    } catch {}
    await new Promise((r) => setTimeout(r, 500));
  }
  if (!wsUrl) { try { proc.kill(); } catch {} throw new Error("浏览器调试端口没起来"); }
  const cdp = await CDP.attach(wsUrl);
  await cdp.send("Page.enable");
  await cdp.send("Runtime.enable");
  return { cdp, proc };
}

/** 起一个静态服务器：把 outDir 作为站点根，额外挂载几个样本文件 */
export function serveStatic(port, outDir, extra) {
  const server = http.createServer((req, res) => {
    const url = decodeURIComponent(req.url.split("?")[0]);
    if (extra[url]) {
      const { file, type } = extra[url];
      res.writeHead(200, { "content-type": type });
      fs.createReadStream(file).pipe(res);
      return;
    }
    // /app/* 直接给仓库里的 app 目录（探针页要 import foliate-js 源码）
    if (url.startsWith("/app/")) {
      const f = path.join(APP, url.slice(5));
      if (fs.existsSync(f) && fs.statSync(f).isFile()) {
        res.writeHead(200, { "content-type": MIME[path.extname(f).toLowerCase()] || "application/octet-stream" });
        fs.createReadStream(f).pipe(res);
        return;
      }
    }
    const f = path.join(outDir, url === "/" ? "index.html" : url.slice(1));
    if (fs.existsSync(f) && fs.statSync(f).isFile()) {
      res.writeHead(200, { "content-type": MIME[path.extname(f).toLowerCase()] || "application/octet-stream" });
      fs.createReadStream(f).pipe(res);
      return;
    }
    res.writeHead(404); res.end("nf");
  });
  return new Promise((res) => server.listen(port, "127.0.0.1", () => res(server)));
}

/** 断言计数器 */
export function makeAssert() {
  const state = { pass: 0, fail: 0, failures: [] };
  const ok = (name, cond, detail = "") => {
    if (cond) { state.pass++; console.log("  ✓ " + name); }
    else {
      state.fail++; state.failures.push(name + (detail ? " :: " + detail : ""));
      console.log("  ✗ " + name + (detail ? "  → " + detail : ""));
    }
  };
  state.ok = ok;
  state.summary = () => {
    console.log(`\n通过 ${state.pass} / 失败 ${state.fail}`);
    if (state.fail) {
      console.log("失败项:");
      state.failures.forEach((f) => console.log("  - " + f));
      process.exitCode = 1;
    }
  };
  return state;
}

/**
 * 造一个最小的 CBZ（漫画）样本：mimetype + 两页 PNG。
 * CBZ 是受支持格式但没有文字层，用来验证搜索边界不报错。
 */
export function makeComicCbz(dest) {
  const crcTable = [];
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    crcTable[n] = c >>> 0;
  }
  const crc32 = (buf) => {
    let c = 0xffffffff;
    for (const b of buf) c = crcTable[(c ^ b) & 0xff] ^ (c >>> 8);
    return (c ^ 0xffffffff) >>> 0;
  };
  const pngChunk = (type, data) => {
    const len = Buffer.alloc(4);
    len.writeUInt32BE(data.length);
    const td = Buffer.concat([Buffer.from(type, "ascii"), data]);
    const crc = Buffer.alloc(4);
    crc.writeUInt32BE(crc32(td));
    return Buffer.concat([len, td, crc]);
  };
  const png = (w, h, rgb) => {
    const ihdr = Buffer.alloc(13);
    ihdr.writeUInt32BE(w, 0);
    ihdr.writeUInt32BE(h, 4);
    ihdr[8] = 8; // bit depth
    ihdr[9] = 2; // truecolor
    const rows = [];
    for (let y = 0; y < h; y++) {
      const row = Buffer.alloc(1 + w * 3);
      row[0] = 0; // filter: none
      for (let x = 0; x < w; x++) {
        row[1 + x * 3] = rgb[0];
        row[2 + x * 3] = rgb[1];
        row[3 + x * 3] = rgb[2];
      }
      rows.push(row);
    }
    return Buffer.concat([
      Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
      pngChunk("IHDR", ihdr),
      pngChunk("IDAT", zlib.deflateSync(Buffer.concat(rows))),
      pngChunk("IEND", Buffer.alloc(0)),
    ]);
  };

  const files = [
    { name: "mimetype", data: Buffer.from("application/vnd.comicbook+zip") },
    { name: "001.png", data: png(16, 16, [200, 50, 50]) },
    { name: "002.png", data: png(16, 16, [50, 50, 200]) },
  ];

  const localParts = [];
  const centralParts = [];
  let offset = 0;
  for (const f of files) {
    const nameBuf = Buffer.from(f.name, "ascii");
    const crc = crc32(f.data);
    // 本地文件头：sig(4) version(2) flags(2) method(2) time(2) date(2) crc(4) csize(4) usize(4) namelen(2) extralen(2)
    const lh = Buffer.alloc(30);
    lh.writeUInt32LE(0x04034b50, 0);
    lh.writeUInt16LE(20, 4);   // version needed
    lh.writeUInt16LE(0, 6);    // flags
    lh.writeUInt16LE(0, 8);    // method: store
    lh.writeUInt32LE(crc, 14);
    lh.writeUInt32LE(f.data.length, 18);
    lh.writeUInt32LE(f.data.length, 22);
    lh.writeUInt16LE(nameBuf.length, 26);
    localParts.push(Buffer.concat([lh, nameBuf, f.data]));

    // 中央目录头：sig(4) vermade(2) verneed(2) flags(2) method(2) time(2) date(2) crc(4) csize(4) usize(4) namelen(2) extralen(2) commentlen(2) disk(2) iattr(2) eattr(4) offset(4)
    const cd = Buffer.alloc(46);
    cd.writeUInt32LE(0x02014b50, 0);
    cd.writeUInt16LE(20, 4);
    cd.writeUInt16LE(20, 6);
    cd.writeUInt16LE(0, 8);
    cd.writeUInt16LE(0, 10);
    cd.writeUInt32LE(crc, 16);
    cd.writeUInt32LE(f.data.length, 20);
    cd.writeUInt32LE(f.data.length, 24);
    cd.writeUInt16LE(nameBuf.length, 28);
    cd.writeUInt32LE(offset, 42);
    centralParts.push(Buffer.concat([cd, nameBuf]));
    offset += 30 + nameBuf.length + f.data.length;
  }
  const cdBuf = Buffer.concat(centralParts);
  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(0x06054b50, 0);
  eocd.writeUInt16LE(files.length, 8);
  eocd.writeUInt16LE(files.length, 10);
  eocd.writeUInt32LE(cdBuf.length, 12);
  eocd.writeUInt32LE(offset, 16);
  fs.writeFileSync(dest, Buffer.concat([...localParts, cdBuf, eocd]));
  return dest;
}
