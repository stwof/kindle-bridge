/* F-01 Reader 级验证：跑真实的 Reader 组件（真实三段式侧栏 + 真实 useSearch）。
 *
 * 验证 Reader.tsx 改造后的侧栏行为：
 *   - marks-tabs 是两段（F-07 起书签/高亮/笔记合并为「标注」+ 搜索）
 *   - 点「搜索」出现搜索面板，切回书签/笔记显示原列表
 *   - 书签/笔记的空态只在各自 tab 显示，不在搜索 tab 显示
 *   - 搜索面板展开时 .reader-host 的 clientWidth 恒定（正文区不收窄）
 *   - 搜索 tab 里输入关键词能出结果（真实 useSearch + 真实 foliate）
 *
 * 用法：node _test/f01-reader-integration.mjs [端口]
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  ROOT, MIME, buildHarness, launchBrowser, serveStatic, makeAssert,
} from "./f01-harness-lib.mjs";

const PORT = Number(process.argv[2]) || 8792;
const CDP_PORT = 9328;

(async () => {
  const t = makeAssert();
  const outDir = await buildHarness("reader");
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "f01rd-"));
  fs.copyFileSync(path.join(ROOT, "dist/inbox/心流-74143.epub"), path.join(tmp, "probe-book.epub"));

  const server = await serveStatic(PORT, outDir, {
    "/probe-book.epub": { file: path.join(tmp, "probe-book.epub"), type: MIME[".epub"] },
    // Reader 的样式表（正文区宽度恒定那条要看真实 CSS）
    "/app.css": { file: path.join(ROOT, "app/src/styles/pages.css"), type: MIME[".css"] },
  });

  const { cdp, proc } = await launchBrowser(CDP_PORT, path.join(os.tmpdir(), `f01-rd-profile-${process.pid}`));
  try {
    const pageErrors = [];
    cdp.on((m) => {
      if (m.method === "Runtime.exceptionThrown") {
        const d = m.exceptionDetails || {};
        pageErrors.push(d.exception?.description || d.text || "unknown");
      }
    });

    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/` });
    // 等书打开（Reader 走 useReaderRuntime，会调 api.meta / ensure）
    let ready = false;
    for (let i = 0; i < 120; i++) {
      await new Promise((r) => setTimeout(r, 500));
      if (await cdp.eval("return !!document.querySelector('foliate-view')")) { ready = true; break; }
    }
    t.ok("Reader 渲染出 foliate-view", ready);
    if (!ready) throw new Error("Reader 未渲染");
    await new Promise((r) => setTimeout(r, 2500));

    console.log("\n【1】侧栏两段式（F-07 统一标注列表 + 搜索）");
    const tabs = await cdp.eval(`
      const t=[...document.querySelectorAll('.marks-tabs button')].map(b=>b.textContent.trim());
      return JSON.stringify(t);
    `);
    const tabArr = JSON.parse(tabs);
    t.ok("marks-tabs 是两段", tabArr.length === 2, tabs);
    t.ok("两段分别是 标注/搜索",
      tabArr[0].includes("标注") && tabArr[1].includes("搜索"), tabs);

    console.log("\n【2】正文区宽度恒定（搜索面板展开前后）");
    const w0 = await cdp.eval("const h=document.querySelector('.reader-host'); return h ? h.clientWidth : -1");
    await cdp.eval(`
      const b=[...document.querySelectorAll('.marks-tabs button')].find(x=>x.textContent.includes('搜索'));
      b.click(); return 1;
    `);
    await new Promise((r) => setTimeout(r, 600));
    const w1 = await cdp.eval("const h=document.querySelector('.reader-host'); return h ? h.clientWidth : -1");
    t.ok("切到搜索 tab 后 .reader-host 宽度不变", w0 > 0 && w0 === w1, `before=${w0} after=${w1}`);

    console.log("\n【3】搜索面板出现，且书签/笔记空态不串台");
    const panelState = await cdp.eval(`
      const hasPanel = !!document.querySelector('.search-panel');
      const empties=[...document.querySelectorAll('.marks-list li.empty')].map(e=>e.textContent);
      return JSON.stringify({ hasPanel, empties });
    `);
    const ps = JSON.parse(panelState);
    t.ok("搜索 tab 显示搜索面板", ps.hasPanel, panelState);
    t.ok("搜索 tab 不显示书签/笔记的空态", !ps.empties.some((x) => x.includes("书签") || x.includes("笔记")), panelState);

    console.log("\n【4】切回标注 tab：搜索面板消失，统一列表空态回来");
    await cdp.eval(`
      const b=[...document.querySelectorAll('.marks-tabs button')].find(x=>x.textContent.includes('标注'));
      b.click(); return 1;
    `);
    await new Promise((r) => setTimeout(r, 500));
    const back = await cdp.eval(`
      const hasPanel = !!document.querySelector('.search-panel');
      const empties=[...document.querySelectorAll('.marks-list li.empty')].map(e=>e.textContent);
      return JSON.stringify({ hasPanel, empties });
    `);
    const bk = JSON.parse(back);
    t.ok("切回标注后搜索面板消失", !bk.hasPanel, back);
    t.ok("标注 tab 显示自己的空态", bk.empties.some((x) => x.includes("书签")), back);

    console.log("\n【5】搜索 tab 里真能搜出结果");
    await cdp.eval(`
      const b=[...document.querySelectorAll('.marks-tabs button')].find(x=>x.textContent.includes('搜索'));
      b.click(); return 1;
    `);
    await new Promise((r) => setTimeout(r, 400));
    await cdp.eval(`
      const inp=document.querySelector('.search-input');
      const setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
      setter.call(inp,'幸福'); inp.dispatchEvent(new Event('input',{bubbles:true}));
      return 1;
    `);
    let found = null;
    for (let i = 0; i < 40; i++) {
      await new Promise((r) => setTimeout(r, 250));
      const c = await cdp.eval("return document.querySelectorAll('.search-results .search-hit').length");
      if (c > 0) { found = c; break; }
    }
    t.ok("搜索 tab 输入关键词能出结果", !!found, "hits=" + found);

    console.log("\n【6】搜索期间正文区宽度仍恒定（结果刷出来之后）");
    const w2 = await cdp.eval("const h=document.querySelector('.reader-host'); return h ? h.clientWidth : -1");
    t.ok("出结果后 .reader-host 宽度仍不变", w0 === w2, `before=${w0} after=${w2}`);

    t.ok("全程无未捕获异常", pageErrors.length === 0, pageErrors.slice(0, 3).join(" | "));
  } catch (e) {
    console.error("Reader 级验证中断:", e.message);
    t.fail++; t.failures.push("中断: " + e.message);
  } finally {
    cdp.close();
    try { proc.kill(); } catch {}
    server.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  t.summary();
})();
