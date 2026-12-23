/* F-07 统一标注列表的浏览器实测（Node + Edge + CDP + 真实 EPUB）。
 *
 * 用真实 Reader 组件（_test/harness/reader?seed=f07），Tauri IPC 用内存 stub 顶掉。
 * 覆盖验收：
 *   1. 列表同时显示书签/高亮/笔记三类，各带类型标签
 *   2. 输入关键词 200ms 内过滤命中（正文、书签摘录、笔记都参与）
 *   3. 点击任一条跳转并定位（view.goTo 收到对应 CFI）
 *
 * 用法：node _test/f07-verify.mjs [端口]
 *       node _test/f07-verify.mjs --quick
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  ROOT, MIME, buildHarness, launchBrowser, serveStatic, makeAssert,
} from "./f01-harness-lib.mjs";

if (process.argv.includes("--quick")) {
  console.log("--quick：跳过统一标注列表的浏览器端到端（需要真实 Edge + CDP）");
  console.log("\n通过 0 / 失败 0");
  process.exit(0);
}

const PORT = Number(process.argv[2]) || 8816;
const CDP_PORT = 9336;
const BOOK = path.join(ROOT, "dist", "inbox", "心流-74143.epub");
if (!fs.existsSync(BOOK)) {
  console.error("找不到样本书：" + BOOK);
  process.exit(1);
}

const t = makeAssert();
const profile = path.join(os.tmpdir(), `f07-profile-${process.pid}`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const outDir = await buildHarness("reader");
const server = await serveStatic(PORT, outDir, {
  "/probe-book.epub": { file: BOOK, type: MIME[".epub"] },
});
const { cdp, proc } = await launchBrowser(CDP_PORT, profile);

try {
  const pageErrors = [];
  cdp.on((m) => {
    if (m.method === "Runtime.exceptionThrown") {
      const d = m.exceptionDetails || {};
      pageErrors.push(d.exception?.description || d.text || "unknown");
    }
  });

  console.log("\n【0】打开书（预置三类标注）");
  await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?seed=f07` });
  let ready = false;
  for (let i = 0; i < 120; i++) {
    if (await cdp.eval("return !!(document.querySelector('foliate-view')?.renderer?.getContents?.()[0]?.doc)")) {
      ready = true; break;
    }
    await sleep(300);
  }
  t.ok("真实书渲染完成", ready);
  if (!ready) throw new Error("EPUB 未打开，后续用例跳过");
  await sleep(600);

  // 观察 view.goTo 调用（跳转可观测信号）
  await cdp.eval(`
    const v = document.querySelector('foliate-view');
    const orig = v.goTo.bind(v);
    window.__f07Goto = [];
    v.goTo = (...args) => { window.__f07Goto.push(args[0]); return orig(...args); };
    return 1;
  `);

  console.log("\n【1】三类同列 + 类型标签");
  const list = await cdp.eval(`
    const items = [...document.querySelectorAll('.unified-marks .marks-list li')];
    return {
      tabs: [...document.querySelectorAll('.marks-tabs button')].map((b) => b.innerText.trim()),
      count: items.length,
      kinds: items.map((li) => li.querySelector('.mark-kind')?.innerText.trim()),
      texts: items.map((li) => li.querySelector('.jump')?.innerText.trim()),
    };
  `);
  t.ok("标注 tab 显示总数 4", list.tabs.some((x) => x.includes("标注 4")), JSON.stringify(list.tabs));
  t.ok("列表同时显示 4 条", list.count === 4, JSON.stringify(list.count));
  t.ok("三类标签齐全（书签/高亮/笔记）",
    ["书签", "高亮", "笔记"].every((k) => list.kinds.includes(k)), JSON.stringify(list.kinds));

  console.log("\n【2】关键词过滤 ≤200ms");
  const t0 = Date.now();
  await cdp.eval(`
    const inp = document.querySelector('.marks-filter');
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    setter.call(inp, '星夜');
    inp.dispatchEvent(new Event('input', { bubbles: true }));
    return 1;
  `);
  const filtered = await cdp.eval(`
    const items = [...document.querySelectorAll('.unified-marks .marks-list li')];
    return { n: items.length, text: items[0]?.innerText || '' };
  `);
  const elapsed = Date.now() - t0;
  t.ok("按书签摘录过滤命中 1 条", filtered.n === 1, JSON.stringify(filtered));
  t.ok("过滤耗时 ≤200ms", elapsed <= 200, elapsed + "ms");

  await cdp.eval(`
    const inp = document.querySelector('.marks-filter');
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    setter.call(inp, '读后');
    inp.dispatchEvent(new Event('input', { bubbles: true }));
    return 1;
  `);
  const noteHit = await cdp.eval(`
    const items = [...document.querySelectorAll('.unified-marks .marks-list li')];
    return { n: items.length, text: items[0]?.innerText || '' };
  `);
  t.ok("笔记正文也参与检索", noteHit.n === 1 && noteHit.text.includes("笔记"), JSON.stringify(noteHit));

  await cdp.eval(`
    const inp = document.querySelector('.marks-filter');
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    setter.call(inp, '');
    inp.dispatchEvent(new Event('input', { bubbles: true }));
    return 1;
  `);
  t.ok("清空关键词恢复全部 4 条",
    (await cdp.eval("return document.querySelectorAll('.unified-marks .marks-list li').length")) === 4);

  console.log("\n【3】点击任一条跳转并定位");
  const jumped = await cdp.eval(`
    const li = [...document.querySelectorAll('.unified-marks .marks-list li')]
      .find((x) => x.innerText.includes('星夜书签'));
    if (!li) return null;
    li.querySelector('.jump').click();
    return true;
  `);
  await sleep(300);
  const gotos = await cdp.eval("return window.__f07Goto.slice()");
  t.ok("点击书签触发 view.goTo", !!jumped && gotos.some((g) =>
    typeof g === "string" && g.startsWith("epubcfi(")), JSON.stringify(gotos));

  t.ok("全程无未捕获异常", pageErrors.length === 0, pageErrors.slice(0, 3).join(" | "));
} finally {
  cdp.close();
  try { proc.kill(); } catch {}
  server.close();
}

t.summary();
