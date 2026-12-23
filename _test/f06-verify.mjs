/* F-06 划词浮动工具条的浏览器实测（Node + Edge + CDP + 真实 EPUB）。
 *
 * 用真实 Reader 组件（_test/harness/reader），Tauri IPC 用内存 stub 顶掉，
 * foliate 侧读真实 EPUB。覆盖：
 *   1. 划词后选区旁出现工具条，四个动作齐全、坐标落在舞台内
 *   2. 查词 → dict.lookup 被调用、工具条收起
 *   3. 朗读 → tts.synth 被调用
 *   4. 复制 → clipboard.writeText 被调用
 *   5. 高亮按钮与划词即显色状态一致，点「取消高亮」→ annotation.remove
 *   6. Esc 收起工具条；无选区点击不弹工具条
 *
 * 用法：node _test/f06-verify.mjs [端口]
 *       node _test/f06-verify.mjs --quick
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  ROOT, MIME, buildHarness, launchBrowser, serveStatic, makeAssert,
} from "./f01-harness-lib.mjs";

if (process.argv.includes("--quick")) {
  console.log("--quick：跳过划词工具条的浏览器端到端（需要真实 Edge + CDP）");
  console.log("\n通过 0 / 失败 0");
  process.exit(0);
}

const PORT = Number(process.argv[2]) || 8815;
const CDP_PORT = 9335;
const BOOK = path.join(ROOT, "dist", "inbox", "心流-74143.epub");
if (!fs.existsSync(BOOK)) {
  console.error("找不到样本书：" + BOOK);
  process.exit(1);
}

const t = makeAssert();
const profile = path.join(os.tmpdir(), `f06-profile-${process.pid}`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** 在当前渲染的 iframe 里划出一段文字并派发 mouseup */
const SELECT = (which) => `
  // foliate-view 用 closed shadow root，外部拿不到 iframe；
  // 元素公开的 renderer.getContents() 可直接取渲染 doc。
  const v = document.querySelector('foliate-view');
  const contents = v?.renderer?.getContents?.() || [];
  const docs = contents.map((c) => c.doc).filter((d) => d && d.body);
  if (!docs.length) return null;
  const doc = docs[${which} % docs.length];
  const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
  const cands = [];
  while (w.nextNode()) {
    const v = (w.currentNode.nodeValue || "").trim();
    if (v.length >= 20) cands.push(w.currentNode);
  }
  if (!cands.length) return null;
  const node = cands[${which} % cands.length] || cands[0];
  const raw = node.nodeValue || "";
  const lead = raw.indexOf(raw.trim().slice(0, 10));
  const off = Math.max(0, lead);
  const r = doc.createRange();
  r.setStart(node, off); r.setEnd(node, Math.min(raw.length, off + 6));
  const sel = doc.getSelection();
  sel.removeAllRanges(); sel.addRange(r);
  node.parentElement.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
  return sel.toString();
`;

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

  console.log("\n【0】打开书");
  await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/` });
  let ready = false;
  for (let i = 0; i < 120; i++) {
    if (await cdp.eval("return !!(document.querySelector('foliate-view')?.renderer?.getContents?.()[0]?.doc)")) { ready = true; break; }
    await sleep(300);
  }
  if (!ready) {
    const diag = await cdp.eval(`
      return {
        hasView: !!document.querySelector('foliate-view'),
        status: document.querySelector('.reader-loading')?.innerText || '',
        error: document.querySelector('.reader-error')?.innerText || '',
        iframes: document.querySelectorAll('iframe').length,
      };
    `);
    console.log("  [诊断] " + JSON.stringify(diag) + " pageErrors=" + JSON.stringify(pageErrors.slice(0, 3)));
  }
  t.ok("真实书渲染完成", ready);
  await sleep(600);

  console.log("\n【1】划词 → 工具条出现、四动作齐全、坐标在舞台内");
  const sel1 = await cdp.eval(SELECT(0));
  t.ok("正文里划出选区", !!sel1 && sel1.length >= 4, JSON.stringify(sel1));
  // 工具条 60ms 弹出，划词即显色 120ms 防抖 + 异步绘制落库需更久
  await sleep(1000);
  const bar = await cdp.eval(`
    const b = document.querySelector(".selection-toolbar");
    if (!b) return null;
    const stage = document.querySelector(".reader-stage");
    const br = b.getBoundingClientRect();
    const sr = stage.getBoundingClientRect();
    return {
      text: b.innerText,
      buttons: [...b.querySelectorAll("button")].map((x) => x.innerText.trim()),
      inStage: br.left >= sr.left - 1 && br.right <= sr.right + 1 &&
               br.top >= sr.top - 1 && br.bottom <= sr.bottom + 1,
      style: { left: b.style.left, top: b.style.top },
    };
  `);
  t.ok("工具条出现在选区旁", !!bar, JSON.stringify(bar));
  if (bar) {
    t.ok("四个动作齐全", ["查词", "高亮", "朗读", "复制"].every((k) =>
      bar.buttons.some((x) => x.includes(k))), JSON.stringify(bar.buttons));
    t.ok("坐标落在 .reader-stage 内", bar.inStage, JSON.stringify(bar.style));
    // 划词即显色已自动落库，按钮应显示「取消高亮」而不是「高亮」
    t.ok("高亮按钮与划词即显色状态一致",
      bar.buttons.some((x) => x.includes("取消高亮")), JSON.stringify(bar.buttons));
  }

  console.log("\n【2】查词");
  await cdp.eval(`
    const b = document.querySelector(".selection-toolbar");
    if (!b) return 0;
    [...b.querySelectorAll("button")].find((x) => x.innerText.includes("查词"))?.click();
    return 1;
  `);
  await sleep(250);
  let calls = await cdp.eval("return window.__f06Calls.slice()");
  t.ok("dict.lookup 被调用", calls.some((c) => c.method === "dict.lookup"),
    JSON.stringify(calls.slice(-3)));
  t.ok("点击后工具条收起", !(await cdp.eval("return !!document.querySelector('.selection-toolbar')")));

  console.log("\n【3】朗读");
  await cdp.eval(SELECT(1));
  await sleep(320);
  await cdp.eval(`
    const b = document.querySelector(".selection-toolbar");
    if (!b) return 0;
    [...b.querySelectorAll("button")].find((x) => x.innerText.includes("朗读")).click();
    return 1;
  `);
  await sleep(250);
  calls = await cdp.eval("return window.__f06Calls.slice()");
  t.ok("tts.synth 被调用", calls.some((c) => c.method === "tts.synth"),
    JSON.stringify(calls.slice(-3)));

  console.log("\n【4】复制");
  await cdp.eval(SELECT(2));
  await sleep(320);
  await cdp.eval(`
    const b = document.querySelector(".selection-toolbar");
    if (!b) return 0;
    [...b.querySelectorAll("button")].find((x) => x.innerText.includes("复制")).click();
    return 1;
  `);
  await sleep(250);
  calls = await cdp.eval("return window.__f06Calls.slice()");
  t.ok("clipboard.writeText 被调用", calls.some((c) => c.method === "clipboard.writeText"),
    JSON.stringify(calls.slice(-3)));

  console.log("\n【5】取消高亮（与划词即显色同源）");
  await cdp.eval(SELECT(3));
  await sleep(1000);
  const beforeRemove = await cdp.eval("return window.__f06Calls.filter(c=>c.method==='annotation.remove').length");
  await cdp.eval(`
    const b = document.querySelector(".selection-toolbar");
    if (!b) return 0;
    [...b.querySelectorAll("button")].find((x) => x.innerText.includes("取消高亮"))?.click();
    return 1;
  `);
  await sleep(250);
  calls = await cdp.eval("return window.__f06Calls.slice()");
  t.ok("annotation.remove 被调用",
    calls.filter((c) => c.method === "annotation.remove").length > beforeRemove,
    JSON.stringify(calls.slice(-3)));

  console.log("\n【6】Esc 收起 / 无选区不弹");
  await cdp.eval(SELECT(4));
  await sleep(320);
  t.ok("划词后工具条再次出现", await cdp.eval("return !!document.querySelector('.selection-toolbar')"));
  await cdp.send("Input.dispatchKeyEvent", {
    type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27,
  });
  await sleep(200);
  t.ok("Esc 收起工具条", !(await cdp.eval("return !!document.querySelector('.selection-toolbar')")));

  await cdp.eval(`
    const v = document.querySelector('foliate-view');
    for (const c of (v?.renderer?.getContents?.() || [])) {
      const d = c.doc;
      if (d && d.body) {
        d.getSelection().removeAllRanges();
        d.body.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
      }
    }
    return 1;
  `);
  await sleep(300);
  t.ok("无选区点击不弹工具条", !(await cdp.eval("return !!document.querySelector('.selection-toolbar')")));

  t.ok("全程无未捕获异常", pageErrors.length === 0, pageErrors.slice(0, 3).join(" | "));
} finally {
  cdp.close();
  try { proc.kill(); } catch {}
  server.close();
}

t.summary();
