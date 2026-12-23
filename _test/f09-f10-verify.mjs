/* F-09 脚注跳转 + F-10 图片放大的浏览器实测（Node + Edge + CDP + 合成探针 EPUB）。
 *
 * 用真实 Reader 组件（_test/harness/reader），Tauri IPC 用内存 stub 顶掉，
 * foliate 侧读 _test/f02/probe-f09-f10.epub（含 epub:type=noteref + 内嵌 PNG）。
 * 覆盖：
 *   F-09：点击 sup 引用弹脚注层并含脚注正文；返回引用处后主视图位置不变；
 *         点击普通正文不弹脚注层；无脚注书不受影响
 *   F-10：点击插图弹原图层；按钮/滚轮缩放 25%–400% 钳制；
 *         Esc 关闭后正文滚动位置不变
 *
 * 用法：node _test/f09-f10-verify.mjs [端口]
 *       node _test/f09-f10-verify.mjs --quick
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  ROOT, MIME, buildHarness, launchBrowser, serveStatic, makeAssert,
} from "./f01-harness-lib.mjs";

if (process.argv.includes("--quick")) {
  console.log("--quick：跳过脚注/图片放大的浏览器端到端（需要真实 Edge + CDP）");
  console.log("\n通过 0 / 失败 0");
  process.exit(0);
}

const PORT = Number(process.argv[2]) || 8817;
const CDP_PORT = 9337;
const PROBE = path.join(ROOT, "_test", "f02", "probe-f09-f10.epub");
const PLAIN = path.join(ROOT, "dist", "inbox", "心流-74143.epub");
if (!fs.existsSync(PROBE)) {
  console.error("找不到探针书：" + PROBE + "（先跑 _test/f02/gen_f09_f10_probe.py）");
  process.exit(1);
}

const t = makeAssert();
const profile = path.join(os.tmpdir(), `f09f10-profile-${process.pid}`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const DOC = `
  const v = document.querySelector('foliate-view');
  const contents = v?.renderer?.getContents?.() || [];
  const doc = contents.map(c => c.doc).find(d => d && d.body);
`;

const outDir = await buildHarness("reader");
const server = await serveStatic(PORT, outDir, {
  "/probe-book.epub": { file: PROBE, type: MIME[".epub"] },
  "/plain-book.epub": { file: PLAIN, type: MIME[".epub"] },
});
const { cdp, proc } = await launchBrowser(CDP_PORT, profile);

try {
  const pageErrors = [];
  let stage = "init";
  cdp.on((m) => {
    if (m.method === "Runtime.exceptionThrown") {
      const d = m.exceptionDetails || {};
      pageErrors.push(`[${stage}] ` + (d.exception?.description || d.text || JSON.stringify(m).slice(0, 400)));
    }
  });

  stage = "S0"; console.log("\n【0】打开探针书");
  await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/` });
  let ready = false;
  for (let i = 0; i < 120; i++) {
    if (await cdp.eval(`${DOC}\nreturn !!doc?.querySelector('a[role="doc-noteref"]');`)) {
      ready = true; break;
    }
    await sleep(300);
  }
  if (!ready) {
    const diag = await cdp.eval(`
      ${DOC}
      return {
        status: document.querySelector('.reader-loading')?.innerText || '',
        error: document.querySelector('.reader-error')?.innerText || '',
        hasDoc: !!doc?.body,
        body: doc?.body?.innerHTML?.slice(0, 300) || '',
      };
    `);
    console.log("  [诊断] " + JSON.stringify(diag) + " pageErrors=" + JSON.stringify(pageErrors.slice(0, 3)));
  }
  t.ok("探针书渲染完成且含脚注引用", ready);

  stage = "S1"; console.log("\n【1】F-09 点击脚注引用 → 弹层含脚注正文");
  const beforePos = await cdp.eval(`
    ${DOC}
    return JSON.stringify({
      scroll: doc.documentElement.scrollTop,
      text: doc.body.textContent.slice(0, 40),
    });
  `);
  await cdp.eval(`
    ${DOC}
    const a = doc.querySelector('a[role="doc-noteref"]');
    a.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
    return 1;
  `);
  let sheet = null;
  for (let i = 0; i < 40; i++) {
    sheet = await cdp.eval(`
      const el = document.querySelector('.footnote-sheet');
      return el ? JSON.stringify({ title: el.querySelector('.footnote-title')?.innerText,
        body: el.querySelector('.footnote-body')?.innerText }) : null;
    `);
    if (sheet) break;
    await sleep(200);
  }
  t.ok("脚注弹层出现", !!sheet, sheet || "未出现 .footnote-sheet");
  if (!sheet) {
    const diag = await cdp.eval(`
      return {
        notice: document.querySelector('.marks-msg')?.innerText || '',
        hasView: !!document.querySelector('foliate-view'),
        pageUrl: location.href,
      };
    `);
    console.log("  [脚注诊断] " + JSON.stringify(diag) + " pageErrors=" + JSON.stringify(pageErrors.slice(0, 3)));
  }
  if (sheet) {
    const d = JSON.parse(sheet);
    t.ok("脚注标题正确", d.title === "脚注", d.title);
    t.ok("脚注正文来自目标脚注区", d.body.includes("这是第一条脚注的完整内容"), d.body);
  }

  stage = "S2"; console.log("\n【2】F-09 返回引用处 → 弹层消失、主视图位置不变");
  await cdp.eval(`
    document.querySelector('.footnote-return')?.click();
    return 1;
  `);
  await sleep(200);
  const afterPos = await cdp.eval(`
    ${DOC}
    return JSON.stringify({
      sheet: !!document.querySelector('.footnote-sheet'),
      scroll: doc.documentElement.scrollTop,
      text: doc.body.textContent.slice(0, 40),
    });
  `);
  const pos2 = JSON.parse(afterPos);
  t.ok("返回按钮关闭弹层", !pos2.sheet);
  t.ok("主视图仍停在引用所在章", pos2.text === JSON.parse(beforePos).text, afterPos);
  t.ok("主视图滚动位置不变", pos2.scroll === JSON.parse(beforePos).scroll, afterPos);

  stage = "S3"; console.log("\n【3】F-09 普通正文点击不弹脚注层");
  await cdp.eval(`
    ${DOC}
    const p = [...doc.querySelectorAll('p')].find(x => x.textContent.includes('图片下方的正文'));
    p.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
    return 1;
  `);
  await sleep(300);
  t.ok("普通点击不弹脚注层", !(await cdp.eval("return !!document.querySelector('.footnote-sheet')")));

  stage = "S4"; console.log("\n【4】F-10 点击插图 → 原图层出现、初始 100%");
  const imgCheck = await cdp.eval(`
    ${DOC}
    const img = doc.querySelector('img[alt="测试插图"]');
    if (!img) return null;
    img.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
    return JSON.stringify({ src: img.currentSrc || img.src, w: img.naturalWidth, h: img.naturalHeight });
  `);
  t.ok("正文中找到插图并触发点击", !!imgCheck, imgCheck || "no img");
  await sleep(300);
  const zoom0 = await cdp.eval(`
    const b = document.querySelector('.image-zoom-backdrop');
    return b ? JSON.stringify({ pct: b.querySelector('.image-zoom-pct')?.innerText,
      src: b.querySelector('.image-zoom-stage img')?.getAttribute('src'),
      hint: b.querySelector('.image-zoom-hint')?.innerText }) : null;
  `);
  t.ok("图片放大层出现", !!zoom0, zoom0 || "未出现 .image-zoom-backdrop");
  if (zoom0) {
    const z = JSON.parse(zoom0);
    // foliate 会把 EPUB 内图片解成 blob: URL 供 iframe 加载
    t.ok("显示原图地址", z.src?.startsWith("blob:") || z.src?.includes("probe.png"), z.src);
    t.ok("初始缩放 100%", z.pct === "100%", z.pct);
  }

  stage = "S5"; console.log("\n【5】F-10 按钮/滚轮缩放 25%–400% 钳制");
  const clickBtn = async (label) => {
    await cdp.eval(`
      const b = document.querySelector('.image-zoom-backdrop');
      [...b.querySelectorAll('button')].find(x => x.innerText.includes('${label}'))?.click();
      return 1;
    `);
    await sleep(60); // React 状态更新是异步批处理的
    return cdp.eval("return document.querySelector('.image-zoom-pct')?.innerText");
  };
  t.ok("点 + → 125%", (await clickBtn("+")) === "125%");
  t.ok("点 − → 100%", (await clickBtn("−")) === "100%");
  await cdp.eval(`window.dispatchEvent(new WheelEvent('wheel', { deltaY: -100, cancelable: true })); return 1;`);
  await sleep(80);
  t.ok("滚轮向上 → 125%", (await cdp.eval("return document.querySelector('.image-zoom-pct')?.innerText")) === "125%");
  for (let i = 0; i < 20; i++) await clickBtn("+");
  t.ok("放大钳制在 400%", (await cdp.eval("return document.querySelector('.image-zoom-pct')?.innerText")) === "400%");
  for (let i = 0; i < 30; i++) await clickBtn("−");
  t.ok("缩小钳制在 25%", (await cdp.eval("return document.querySelector('.image-zoom-pct')?.innerText")) === "25%");

  stage = "S6"; console.log("\n【6】F-10 Esc 关闭 → 正文位置不变");
  await cdp.eval(`window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); return 1;`);
  await sleep(200);
  const afterZoom = await cdp.eval(`
    ${DOC}
    return JSON.stringify({
      backdrop: !!document.querySelector('.image-zoom-backdrop'),
      scroll: doc.documentElement.scrollTop,
      text: doc.body.textContent.slice(0, 40),
    });
  `);
  const z2 = JSON.parse(afterZoom);
  t.ok("Esc 关闭放大层", !z2.backdrop);
  t.ok("关闭后正文滚动位置不变", z2.scroll === JSON.parse(beforePos).scroll, afterZoom);
  t.ok("关闭后仍停在原章", z2.text === JSON.parse(beforePos).text, afterZoom);

  stage = "S7"; console.log("\n【7】无脚注/无图片的普通书不受影响");
  if (fs.existsSync(PLAIN)) {
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?fixture=plain` });
    let plainReady = false;
    for (let i = 0; i < 120; i++) {
      if (await cdp.eval(`${DOC}\nreturn !!doc?.querySelector('p');`)) { plainReady = true; break; }
      await sleep(300);
    }
    t.ok("普通书正常渲染", plainReady);
    t.ok("普通书不弹脚注层", !(await cdp.eval("return !!document.querySelector('.footnote-sheet')")));
    t.ok("普通书不弹图片放大层", !(await cdp.eval("return !!document.querySelector('.image-zoom-backdrop')")));
  }

  t.ok("全程无未捕获异常", pageErrors.length === 0, JSON.stringify(pageErrors.slice(0, 3)));
} finally {
  try { proc.kill("SIGKILL"); } catch { /* ignore */ }
  try { await server.close(); } catch { /* ignore */ }
}
t.summary();
