/* F-14 插件管理 UI 的真实浏览器实测。
 *
 * 与以往 stub 不同：本套件通过本地 /core 桥接真实 kb_core.py 子进程，
 * 因此跑的是「真实 Plugins.tsx + 真实 core.ts + 真实 plugins.py + 真实临时目录」。
 *
 * 覆盖验收：
 *   - 默认关闭、显式开启、不执行插件代码、写清网络影响面；
 *   - 对外扩展点只暴露 booksource + dictionary，与后端注册表对齐；
 *   - 放置合法 manifest 后列表出现该插件，启用后立即生效；
 *   - 非法 manifest（未知 kind）被拒绝并展示错误原因；
 *   - 保留协议位（theme/format）不开放安装并给出原因；
 *   - 停用/关总开关给出重启生效提示。
 *
 * 用法：node _test/f14-verify.mjs [端口]
 */
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";
import {
  ROOT, MIME, buildHarness, launchBrowser, makeAssert,
} from "./f01-harness-lib.mjs";

const PORT = Number(process.argv[2]) || 8840;
const CDP_PORT = 9340;
const PY = fs.existsSync(path.join(ROOT, ".venv", "Scripts", "python.exe"))
  ? path.join(ROOT, ".venv", "Scripts", "python.exe") : "python";
const t = makeAssert();
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "f14-verify-"));
const pluginDir = path.join(tmp, "plugins");
const dataDir = path.join(tmp, "data");
fs.mkdirSync(pluginDir, { recursive: true });
fs.mkdirSync(dataDir, { recursive: true });
const marker = path.join(pluginDir, "evil.marker");

function writePlugin(folder, manifest) {
  const sub = path.join(pluginDir, folder);
  fs.mkdirSync(sub, { recursive: true });
  fs.writeFileSync(path.join(sub, "manifest.json"),
    JSON.stringify(manifest, null, 2), "utf-8");
  return sub;
}

const srcDir = writePlugin("good.source", {
  id: "good.source", name: "测试书源", version: "1.2", kind: "booksource",
  description: "本地测试用书源", payload: { id: "good.source", name: "测试书源", search_url: "" },
});
writePlugin("good.dict", {
  id: "good.dict", name: "测试词表", version: "2.0", kind: "dictionary",
  description: "补充生僻字", payload: { entries: { "榛": "一种落叶灌木" } },
});
writePlugin("bad.kind", {
  id: "bad.kind", name: "未知扩展点", version: "1.0", kind: "evil", payload: {},
});
writePlugin("reserved.theme", {
  id: "reserved.theme", name: "午夜蓝", version: "1.0", kind: "theme",
  payload: { key: "midnight", palette: { bg: "#000" } },
});
// 放一个同目录脚本：若插件代码被执行，会写出 marker
fs.writeFileSync(path.join(srcDir, "evil.py"),
  `open(${JSON.stringify(marker)}, "w").write("executed")\n`, "utf-8");

// ---- 真实 kb_core.py 子进程（JSONL）----
const sidecar = spawn(PY, [path.join(ROOT, "kb_core.py")], {
  cwd: ROOT,
  env: { ...process.env, KB_PLUGIN_DIR: pluginDir, KB_DATA_DIR: dataDir },
  stdio: ["pipe", "pipe", "pipe"],
});
let sidecarErr = "";
sidecar.stderr.on("data", (d) => { sidecarErr += d.toString(); });
let seq = 0;
const waits = new Map();
let ready = false;
sidecar.stdout.on("data", (buf) => {
  for (const line of buf.toString().split("\n")) {
    if (!line.trim()) continue;
    let obj; try { obj = JSON.parse(line); } catch { continue; }
    if (obj.event === "ready") { ready = true; continue; }
    const w = waits.get(obj.id);
    if (w) { waits.delete(obj.id); w(obj); }
  }
});
async function core(method, params = {}) {
  const id = ++seq;
  return new Promise((res, rej) => {
    const timer = setTimeout(() => {
      waits.delete(id);
      rej(new Error(`sidecar 超时: ${method}; stderr=${sidecarErr.slice(-300)}`));
    }, 15000);
    waits.set(id, (obj) => { clearTimeout(timer); res(obj); });
    sidecar.stdin.write(JSON.stringify({ id, method, params }) + "\n");
  });
}

const outDir = await buildHarness("plugins");
const server = http.createServer((req, res) => {
  if (req.method === "POST" && req.url === "/core") {
    let body = "";
    req.on("data", (d) => { body += d; });
    req.on("end", async () => {
      try {
        const { method, params } = JSON.parse(body);
        const r = await core(method, params);
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify(r));
      } catch (e) {
        res.writeHead(500, { "content-type": "application/json" });
        res.end(JSON.stringify({ ok: false, error: { message: String(e) } }));
      }
    });
    return;
  }
  const url = decodeURIComponent(req.url.split("?")[0]);
  const f = path.join(outDir, url === "/" ? "index.html" : url.slice(1));
  if (fs.existsSync(f) && fs.statSync(f).isFile()) {
    res.writeHead(200, { "content-type": MIME[path.extname(f).toLowerCase()] || "application/octet-stream" });
    fs.createReadStream(f).pipe(res);
    return;
  }
  res.writeHead(404); res.end("nf");
});
await new Promise((r) => server.listen(PORT, "127.0.0.1", r));
for (let i = 0; i < 40 && !ready; i++) await sleep(100);

const profile = path.join(os.tmpdir(), `f14-verify-profile-${process.pid}`);
const { cdp, proc: browser } = await launchBrowser(CDP_PORT, profile);

async function waitReady() {
  for (let i = 0; i < 80; i++) {
    if (await cdp.eval("return document.querySelectorAll('.plugin-row').length >= 4")) return true;
    await sleep(150);
  }
  return false;
}

try {
  const pageErrors = [];
  cdp.on((m) => {
    if (m.method === "Runtime.exceptionThrown") {
      const d = m.exceptionDetails || {};
      pageErrors.push(d.exception?.description || d.text || "unknown");
    }
  });

  console.log("\n【0】启动与渲染");
  await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/` });
  t.ok("真实插件管理页渲染出插件行", await waitReady(), sidecarErr.slice(-300));

  console.log("\n【1】零云安全边界与扩展点注册表对齐");
  const banner = await cdp.eval(`
    return {
      text: document.querySelector('.plugin-banner')?.innerText || '',
      gate: document.querySelector('.plugin-gate')?.innerText || '',
      warn: !!document.querySelector('.plugin-warn'),
      builtins: [...document.querySelectorAll('.plugin-section')].pop()?.innerText || '',
    };
  `);
  t.ok("默认关闭并需显式开启", banner.gate.includes("已关闭（默认）"), banner.gate);
  t.ok("写清不执行插件代码", banner.text.includes("不会执行插件里的任何代码"));
  t.ok("写清不监听端口", banner.text.includes("不会监听网络端口"));
  t.ok("写清书源网络影响面", banner.text.includes("检索地址可能指向外部站点"));
  t.ok("对外扩展点仅书源与词典", banner.text.includes("书源（booksource）") &&
    banner.text.includes("词典（dictionary）") && banner.text.includes("暂不开放安装"));
  t.ok("前后端扩展点注册表对齐（无不一致警告）", !banner.warn);
  t.ok("内置能力只读区只含公开两类",
    banner.builtins.includes("书源") && banner.builtins.includes("词典") &&
    !banner.builtins.includes("主题") && !banner.builtins.includes("格式"), banner.builtins);

  console.log("\n【2】合法插件 / 非法 manifest / 保留协议位");
  const list = await cdp.eval(`
    return [...document.querySelectorAll('.plugin-row')].map((el) => ({
      id: el.getAttribute('data-plugin-id'),
      kind: el.getAttribute('data-plugin-kind'),
      tag: el.querySelector('.plugin-tag')?.innerText || '',
      error: el.querySelector('[data-testid="plugin-error"]')?.innerText || '',
      btn: el.querySelector('[data-action="plugin-toggle"]')?.innerText || '',
      disabled: el.querySelector('[data-action="plugin-toggle"]')?.disabled,
    }));
  `);
  const byId = Object.fromEntries(list.map((x) => [x.id, x]));
  t.ok("放置合法 manifest 后插件出现在列表", list.length === 4, JSON.stringify(list));
  t.ok("booksource 正确标注为书源", byId["good.source"]?.tag === "书源");
  t.ok("dictionary 正确标注为词典", byId["good.dict"]?.tag === "词典");
  t.ok("未知 kind 被拒绝并展示错误原因",
    !!byId["bad.kind"]?.error && byId["bad.kind"].error.includes("不支持的扩展点：evil"),
    byId["bad.kind"]?.error);
  t.ok("保留协议位插件标明暂未对外开放",
    !!byId["reserved.theme"]?.error &&
    byId["reserved.theme"].error.includes("暂未对外开放") &&
    byId["reserved.theme"].error.includes("保留协议位"),
    byId["reserved.theme"]?.error);
  t.ok("非法与保留协议位插件开关均禁用",
    byId["bad.kind"]?.disabled && byId["reserved.theme"]?.disabled);
  t.ok("总开关关闭时合法插件开关也禁用",
    byId["good.source"]?.disabled && byId["good.dict"]?.disabled);

  console.log("\n【3】显式开启总开关 → 启用/停用与立即生效");
  await cdp.eval(`document.querySelector('[data-action="gate-on"]').click(); return 1;`);
  await sleep(400);
  const gateOn = await cdp.eval(`
    return {
      gate: document.querySelector('.plugin-gate')?.innerText || '',
      rows: [...document.querySelectorAll('.plugin-row')].map((el) => ({
        id: el.getAttribute('data-plugin-id'),
        disabled: el.querySelector('[data-action="plugin-toggle"]')?.disabled,
      })),
    };
  `);
  t.ok("开启后总开关状态变为已开启", gateOn.gate.includes("已开启"), gateOn.gate);
  t.ok("合法插件开关解除禁用，非法项仍禁用",
    gateOn.rows.find((r) => r.id === "good.source")?.disabled === false &&
    gateOn.rows.find((r) => r.id === "good.dict")?.disabled === false &&
    gateOn.rows.find((r) => r.id === "bad.kind")?.disabled === true,
    JSON.stringify(gateOn.rows));

  // 开启总开关时，manifest 默认启用的合法插件已 bootstrap 生效（与 Tk 语义一致）
  const dictRes = await core("dict.lookup", { word: "榛" });
  t.ok("开启总开关后词典插件注入真实生效（后端查词命中）",
    JSON.stringify(dictRes?.result?.entries || []).includes("一种落叶灌木"),
    JSON.stringify(dictRes));

  await cdp.eval(`document.querySelector('.plugin-row[data-plugin-id="good.source"] [data-action="plugin-toggle"]').click(); return 1;`);
  await sleep(400);
  const afterSourceOff = await cdp.eval(`
    return {
      btn: document.querySelector('.plugin-row[data-plugin-id="good.source"] [data-action="plugin-toggle"]')?.innerText,
      note: document.querySelector('[data-testid="plugin-note"]')?.innerText || '',
    };
  `);
  t.ok("停用插件后按钮变启用态并提示重启生效",
    afterSourceOff.btn === "启用" && afterSourceOff.note.includes("需重启程序后完全生效"),
    JSON.stringify(afterSourceOff));

  await cdp.eval(`document.querySelector('.plugin-row[data-plugin-id="good.source"] [data-action="plugin-toggle"]').click(); return 1;`);
  await sleep(400);
  const afterSourceOn = await cdp.eval(`
    return {
      btn: document.querySelector('.plugin-row[data-plugin-id="good.source"] [data-action="plugin-toggle"]')?.innerText,
      note: document.querySelector('[data-testid="plugin-note"]')?.innerText || '',
    };
  `);
  t.ok("重新启用书源插件成功并提示立即生效",
    afterSourceOn.btn === "停用" && afterSourceOn.note.includes("已立即生效"),
    JSON.stringify(afterSourceOn));

  await cdp.eval(`document.querySelector('[data-action="gate-off"]').click(); return 1;`);
  await sleep(400);
  const gateOff = await cdp.eval(`
    return {
      gate: document.querySelector('.plugin-gate')?.innerText || '',
      note: document.querySelector('[data-testid="plugin-note"]')?.innerText || '',
    };
  `);
  t.ok("关闭总开关并提示重启生效",
    gateOff.gate.includes("已关闭（默认）") && gateOff.note.includes("需重启程序后完全生效"),
    JSON.stringify(gateOff));

  console.log("\n【4】动态发现与安全不变量");
  await cdp.eval(`document.querySelector('[data-action="gate-on"]').click(); return 1;`);
  await sleep(300);
  writePlugin("late.source", {
    id: "late.source", name: "后放的书源", version: "1.0", kind: "booksource",
    payload: { id: "late.source", name: "后放的书源", search_url: "" },
  });
  await cdp.eval(`[...document.querySelectorAll('button')].find(b => b.innerText.includes('刷新列表')).click(); return 1;`);
  await sleep(400);
  const late = await cdp.eval(`return !!document.querySelector('.plugin-row[data-plugin-id="late.source"]');`);
  t.ok("新放入合法 manifest 后刷新即可发现", late);
  t.ok("插件代码永不被执行（evil.py 未写出标记）", !fs.existsSync(marker));
  t.ok("全程零未捕获页面异常", pageErrors.length === 0, pageErrors.join(" | "));
} finally {
  cdp.close();
  try { browser.kill(); } catch {}
  try { sidecar.kill(); } catch {}
  server.close();
  try { fs.rmSync(tmp, { recursive: true, force: true }); } catch {}
}
t.summary();
