/* F-02 非 EPUB 样本浏览器探针（不改动任何现有脚本）。
 * 起一个静态服务器 + 真实 Edge，加载 foliate-js 源码，
 * 对 MOBI/FB2/CBZ 三个样本复刻 getCFI / resolveCFI fallback 并打印结果。
 *
 * 用法：node _test/f02/probe-nonepub.mjs
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { serveStatic, launchBrowser } from "../f01-harness-lib.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..", "..");
const FIX = path.join(__dirname, "fixtures");
// 端口可覆盖：回归里可能与 f02-verify / 500+ 压测的 Edge 实例撞端口
const PORT = Number(process.argv[2]) || 8812;
const CDP_PORT = Number(process.argv[3]) || 9342;

// 自保超时：真实 Edge + CDP 卡住时自己断，别把调用方拖死
const guard = setTimeout(() => {
  console.error("非 EPUB 探针自身超时（180s），强制退出");
  process.exit(99);
}, 180000);
guard.unref?.();

const extra = {
  "/hl-nonepub.mobi": { file: path.join(FIX, "hl-nonepub.mobi"), type: "application/x-mobipocket-ebook" },
  "/hl-nonepub.fb2": { file: path.join(FIX, "hl-nonepub.fb2"), type: "application/x-fictionbook+xml" },
  "/hl-images.cbz": { file: path.join(FIX, "hl-images.cbz"), type: "application/vnd.comicbook+zip" },
};

if (!Object.values(extra).every(x => fs.existsSync(x.file))) {
  console.error("样本缺失，请先运行 python _test/f02/gen_nonepub_fixtures.py");
  process.exit(1);
}

const server = await serveStatic(PORT, path.join(__dirname, "probe"), extra);
const profile = path.join(os.tmpdir(), `f02-probe-profile-${process.pid}`);
let browser;
try {
  browser = await launchBrowser(CDP_PORT, profile);
  const { cdp } = browser;
  const msgs = [];
  cdp.on(m => {
    if (m.method === "Runtime.consoleAPICalled")
      msgs.push("console." + m.params.type + ": " + m.params.args.map(a => a.value ?? a.description).join(" "));
    if (m.method === "Runtime.exceptionThrown")
      msgs.push("exception: " + (m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text));
    if (m.method === "Log.entryAdded")
      msgs.push("log: " + m.params.entry.text);
  });
  await cdp.send("Log.enable");
  await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/index.html` });
  await new Promise(r => setTimeout(r, 1500));
  if (msgs.length) console.error("PAGE MESSAGES:\n" + msgs.join("\n"));
  const state = await cdp.eval(`return { href: location.href, title: document.title, hasProbe: typeof window.__probe, log: document.getElementById('log')?.textContent || null, html: document.body?.innerHTML?.slice(0,200) || null }`);
  console.error("PAGE STATE:", JSON.stringify(state));
  const result = await cdp.eval(`return await window.__probe()`);
  console.log("=== CFI 复刻 ===");
  console.log(JSON.stringify(result, null, 2));
  const integrated = await cdp.eval(`return await window.__probeView()`);
  console.log("=== View.addAnnotation 集成 ===");
  console.log(JSON.stringify(integrated, null, 2));
} catch (e) {
  console.error("PROBE FAILED:", e.stack || e);
  process.exitCode = 1;
} finally {
  try { browser?.cdp?.close(); } catch {}
  try { browser?.proc?.kill(); } catch {}
  server.close();
}
