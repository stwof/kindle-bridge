/* F-01 集成验证：跑真实的 useSearch hook + 真实 SearchPanel + 真实 foliate-view。
 *
 * 与 f01-search-probe.mjs 的区别：那个验证 foliate 的行为，这个验证「我写的代码」：
 *   - 局部搜索（档 1）：结果条目、章节名、excerpt 形状
 *   - 全书搜索（档 2）：按节分组、章节名不空
 *   - 0 命中显示「没有找到」且不残留上一次结果
 *   - 连续输入两次只有最后一次生效（去抖 + seq）
 *   - 点击命中能跳到命中处（正文里能看到命中词）
 *   - CBZ：局部与全书都不抛未捕获异常，且给出中文提示
 *   - 正文区宽度恒定
 *
 * 用法：node _test/f01-search-integration.mjs [端口]
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  ROOT, MIME, buildHarness, launchBrowser, serveStatic, makeAssert, makeComicCbz,
} from "./f01-harness-lib.mjs";

const PORT = Number(process.argv[2]) || 8797;
const CDP_PORT = 9333;

(async () => {
  const t = makeAssert();
  const outDir = await buildHarness("panel");
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "f01int-"));
  fs.copyFileSync(path.join(ROOT, "dist/inbox/心流-74143.epub"), path.join(tmp, "probe-book.epub"));
  makeComicCbz(path.join(tmp, "probe-comic.cbz"));

  const server = await serveStatic(PORT, outDir, {
    "/probe-book.epub": { file: path.join(tmp, "probe-book.epub"), type: MIME[".epub"] },
    "/probe-comic.cbz": { file: path.join(tmp, "probe-comic.cbz"), type: MIME[".cbz"] },
  });

  const { cdp, proc } = await launchBrowser(CDP_PORT, path.join(os.tmpdir(), `f01-int-profile-${process.pid}`));
  try {
    const pageErrors = [];
    cdp.on((m) => {
      if (m.method === "Runtime.exceptionThrown") {
        const d = m.exceptionDetails || {};
        pageErrors.push(d.exception?.description || d.text || "unknown");
      }
    });

    const st = () => cdp.eval("return window.__search || null");
    const waitFor = async (pred, ms = 40000) => {
      const t0 = Date.now();
      while (Date.now() - t0 < ms) {
        const s = await st();
        if (s && pred(s)) return s;
        await new Promise((r) => setTimeout(r, 250));
      }
      return await st();
    };
    const setQuery = (q) => cdp.eval(`
      const inp = document.querySelector('.search-input');
      const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
      setter.call(inp, ${JSON.stringify(q)});
      inp.dispatchEvent(new Event('input', { bubbles: true }));
      return 1;
    `);
    const clickBtn = (label) => cdp.eval(`
      const b=[...document.querySelectorAll('.search-actions button')].find(x=>x.textContent.includes(${JSON.stringify(label)}));
      if(!b) return 'no-button'; b.click(); return 'clicked';
    `);

    console.log("\n【1】打开真实 EPUB");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/probe-book.epub` });
    let s = await waitFor((x) => x.ready || x.viewErr);
    t.ok("EPUB 打开成功", !!s.ready, JSON.stringify(s && s.viewErr));
    if (!s.ready) throw new Error("EPUB 未打开，后续用例跳过");

    console.log("\n【2】局部搜索（档 1）：当前节");
    const hostWidthBefore = await cdp.eval(
      "const h=document.querySelector('foliate-view'); return h ? h.getBoundingClientRect().width : -1"
    );
    await setQuery("幸福");
    await new Promise((r) => setTimeout(r, 1200));
    s = await waitFor((x) => x.localCount > 0 || x.error);
    t.ok("局部搜索有命中", s.localCount > 0, "hits=" + s.localCount + " err=" + s.error);
    t.ok("局部搜索 scope=local", s.scope === "local", s.scope);
    t.ok("局部搜索有章节名且非空", !!s.firstHit && !!s.firstHit.label, JSON.stringify(s.firstHit && s.firstHit.label));
    t.ok("局部命中带 excerpt 三段", !!s.firstHit
      && typeof s.firstHit.excerpt.pre === "string"
      && typeof s.firstHit.excerpt.match === "string"
      && typeof s.firstHit.excerpt.post === "string",
      JSON.stringify(s.firstHit && s.firstHit.excerpt));
    t.ok("excerpt.match 就是命中词", s.firstHit && s.firstHit.excerpt.match === "幸福",
      s.firstHit && JSON.stringify(s.firstHit.excerpt.match));

    const preLen = s.firstHit ? s.firstHit.excerpt.pre.length : 0;
    const postLen = s.firstHit ? s.firstHit.excerpt.post.length : 0;
    t.ok("excerpt 前后 ≤50 字（含省略号）", preLen <= 51 && postLen <= 51, `pre=${preLen} post=${postLen}`);

    console.log("\n【3】UI 渲染：章节名 + 命中片段 + mark 高亮");
    const ui = await cdp.eval(`
      const li = document.querySelectorAll('.search-results li');
      const mark = document.querySelector('.search-excerpt mark');
      const grp = document.querySelector('.search-group');
      return JSON.stringify({
        items: li.length,
        hasMark: !!mark,
        markText: mark ? mark.textContent : '',
        groupText: grp ? grp.textContent : '',
        emptyShown: !!document.querySelector('.search-results li.empty'),
      });
    `);
    const uiObj = JSON.parse(ui);
    t.ok("结果列表有条目", uiObj.items > 0, ui);
    t.ok("命中词用 mark 标出", uiObj.hasMark && uiObj.markText === "幸福", ui);
    t.ok("显示章节名", !!uiObj.groupText, ui);

    console.log("\n【4】点击命中能跳到命中处");
    await cdp.eval("document.querySelector('.search-hit').click(); return 1");
    await new Promise((r) => setTimeout(r, 1500));
    const jumped = await cdp.eval(`
      const v = document.querySelector('foliate-view');
      const doc = v && v.renderer && v.renderer.getContents()[0] && v.renderer.getContents()[0].doc;
      const t = doc ? (doc.body.textContent || '').replace(/\\s+/g,' ') : '';
      return JSON.stringify({ idx: t.indexOf('幸福'), len: t.length });
    `);
    const j = JSON.parse(jumped);
    t.ok("跳转后正文里能看到命中词", j.idx >= 0, jumped);

    console.log("\n【4b】命中有描边高亮（foliate 的 SEARCH_PREFIX 标注）");
    const hl = await cdp.eval(`
      const v = document.querySelector('foliate-view');
      const ov = v && v.renderer && v.renderer.getContents()[0] && v.renderer.getContents()[0].overlayer;
      // Overlayer 把 SVG 挂在 .element 上
      const svg = ov ? ov.element : null;
      const rects = svg ? svg.querySelectorAll('rect').length : 0;
      return JSON.stringify({ hasOverlayer: !!ov, hasSvg: !!svg, rects });
    `);
    const hlObj = JSON.parse(hl);
    t.ok("命中处画出了描边高亮", hlObj.hasSvg && hlObj.rects > 0, hl);

    console.log("\n【5】正文区宽度恒定");
    const hostWidthAfter = await cdp.eval(
      "const h=document.querySelector('foliate-view'); return h ? h.getBoundingClientRect().width : -1"
    );
    t.ok("搜索面板展开后正文宽度不变", Math.abs(hostWidthBefore - hostWidthAfter) < 1.5,
      `before=${hostWidthBefore} after=${hostWidthAfter}`);

    console.log("\n【6】连续输入两次，只有最后一次生效");
    await setQuery("幸福");
    await new Promise((r) => setTimeout(r, 60));
    await setQuery("心流");
    await new Promise((r) => setTimeout(r, 1500));
    s = await st();
    t.ok("最终只保留最后一次查询", s.query === "心流", s.query);
    const midHits = await cdp.eval(
      "return [...document.querySelectorAll('.search-excerpt mark')].map(m=>m.textContent).join('|')"
    );
    t.ok("面板里没有废弃查询的中间结果", !midHits.includes("幸福"), midHits.slice(0, 120));

    console.log("\n【7】0 命中：显示「没有找到」，不残留上一次结果");
    await setQuery("zzzz不存在这个词zzz");
    await new Promise((r) => setTimeout(r, 1500));
    s = await waitFor((x) => x.hitCount === 0 && !x.searching);
    const emptyText = await cdp.eval(
      "const e=document.querySelector('.search-results li.empty'); return e ? e.textContent : ''"
    );
    t.ok("0 命中时显示「没有找到」", emptyText.includes("没有找到"), JSON.stringify(emptyText));
    t.ok("0 命中时不残留上一次结果", s.hitCount === 0, "hitCount=" + s.hitCount);

    console.log("\n【8】全书搜索（档 2）：按节分组 + 章节名");
    await setQuery("幸福");
    await new Promise((r) => setTimeout(r, 1200));
    await clickBtn("全书");
    s = await waitFor((x) => x.scope === "book" && !x.searching && x.groupCount > 0, 60000);
    t.ok("全书搜索按节分组", s.groupCount > 0, "groups=" + s.groupCount);
    t.ok("全书搜索 scope=book", s.scope === "book", s.scope);
    t.ok("全书命中数 > 0", s.hitCount > 0, "hits=" + s.hitCount);
    const allLabels = s.groupLabels || [];
    t.ok("每组都有非空章节名", allLabels.length > 0 && allLabels.every((l) => !!l && l.trim()),
      JSON.stringify(allLabels.slice(0, 6)));
    t.ok("章节名不重复占位（不是统一兜底）", new Set(allLabels).size > 1, JSON.stringify(allLabels.slice(0, 6)));

    console.log("\n【9】取消");
    await clickBtn("全书");
    await new Promise((r) => setTimeout(r, 150));
    const cancelBtn = await cdp.eval(
      "const b=[...document.querySelectorAll('.search-actions button')].find(x=>x.textContent.includes('取消')); if(b){b.click(); return 'clicked';} return 'no-button'"
    );
    t.ok("搜索中有「取消」按钮", cancelBtn === "clicked", cancelBtn);
    s = await waitFor((x) => !x.searching, 15000);
    t.ok("取消后结束搜索", !s.searching, JSON.stringify(s));
    t.ok("取消标记已置位", s.cancelled === true, JSON.stringify(s.cancelled));

    console.log("\n【10】CBZ 边界：提示明确、不抛未捕获异常");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/probe-comic.cbz` });
    s = await waitFor((x) => x.ready || x.viewErr, 40000);
    t.ok("CBZ 能打开（是受支持格式）", !!s.ready, JSON.stringify(s && s.viewErr));

    await setQuery("幸福");
    await new Promise((r) => setTimeout(r, 1500));
    s = await st();
    t.ok("CBZ 局部搜索给出中文提示", s.error.includes("漫画"), JSON.stringify(s.error));
    t.ok("CBZ 提示不说「不支持」", !s.error.includes("不支持"), JSON.stringify(s.error));

    await clickBtn("全书");
    await new Promise((r) => setTimeout(r, 2000));
    s = await st();
    t.ok("CBZ 全书搜索给出中文提示", s.error.includes("漫画"), JSON.stringify(s.error));
    t.ok("CBZ 全书搜索不是静默 0 结果", !(s.error === "" && s.hitCount === 0), JSON.stringify(s));

    t.ok("全程无未捕获异常", pageErrors.length === 0, pageErrors.slice(0, 3).join(" | "));
  } catch (e) {
    console.error("集成验证中断:", e.message);
    t.fail++; t.failures.push("中断: " + e.message);
  } finally {
    cdp.close();
    try { proc.kill(); } catch {}
    server.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  t.summary();
})();
