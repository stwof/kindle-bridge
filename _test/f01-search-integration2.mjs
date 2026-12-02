/* F-01 集成验证（二）：补齐剩余验收项。
 *
 *   - 命中上限 500：超过后停止扫描并提示「已显示前 500 处，请细化关键词」
 *   - 局部搜索耗时（验收：≤100ms，不含 250ms 输入去抖）
 *   - 全书搜索出首批结果耗时（验收：≤3s）
 *   - 搜索期间 UI 不冻结
 *   - 英文大小写不敏感（搜 SHAME 命中 shame）
 *   - MOBI 直读能搜（foliate 原生读 MOBI）
 *   - 同段多次出现全部列出（不是每段只报一条）
 *
 * 用法：node _test/f01-search-integration2.mjs [端口]
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  ROOT, MIME, buildHarness, launchBrowser, serveStatic, makeAssert,
} from "./f01-harness-lib.mjs";

const PORT = Number(process.argv[2]) || 8796;
const CDP_PORT = 9332;

(async () => {
  const t = makeAssert();
  const outDir = await buildHarness("panel");
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "f01int2-"));
  fs.copyFileSync(path.join(ROOT, "dist/inbox/心流-74143.epub"), path.join(tmp, "probe-book.epub"));
  fs.copyFileSync(path.join(ROOT, "export/traditional/live.epub"), path.join(tmp, "probe-en.epub"));
  const mobiSrc = path.join(ROOT, "_test/mobi-samples/01-normal-mobi6.mobi");
  if (fs.existsSync(mobiSrc)) fs.copyFileSync(mobiSrc, path.join(tmp, "probe-book.mobi"));

  const server = await serveStatic(PORT, outDir, {
    "/probe-book.epub": { file: path.join(tmp, "probe-book.epub"), type: MIME[".epub"] },
    "/probe-en.epub": { file: path.join(tmp, "probe-en.epub"), type: MIME[".epub"] },
    "/probe-book.mobi": { file: path.join(tmp, "probe-book.mobi"), type: MIME[".mobi"] },
  });

  const { cdp, proc } = await launchBrowser(CDP_PORT, path.join(os.tmpdir(), `f01-int2-profile-${process.pid}`));
  try {
    const pageErrors = [];
    cdp.on((m) => {
      if (m.method === "Runtime.exceptionThrown") {
        const d = m.exceptionDetails || {};
        pageErrors.push(d.exception?.description || d.text || "unknown");
      }
    });

    const st = () => cdp.eval("return window.__search || null");
    const waitFor = async (pred, ms = 90000) => {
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
    let s = await waitFor((x) => x.ready || x.viewErr, 60000);
    t.ok("EPUB 打开成功", !!s.ready, JSON.stringify(s && s.viewErr));
    if (!s.ready) throw new Error("EPUB 未打开");

    console.log("\n【2】命中上限 500");
    await setQuery("的");
    await new Promise((r) => setTimeout(r, 1200));
    await clickBtn("全书");
    s = await waitFor((x) => x.scope === "book" && !x.searching, 120000);
    t.ok("全书搜索完成", !s.searching, JSON.stringify({ searching: s.searching, hits: s.hitCount }));
    t.ok("命中数被截到 500", s.hitCount === 500, "hitCount=" + s.hitCount);
    t.ok("truncated 标记置位", s.truncated === true, JSON.stringify(s.truncated));
    const truncMsg = await cdp.eval(
      "const el=[...document.querySelectorAll('.marks-msg')].map(x=>x.textContent).join(' | '); return el"
    );
    t.ok("提示「已显示前 500 处，请细化关键词」", truncMsg.includes("已显示前 500 处"), JSON.stringify(truncMsg));
    const shown = await cdp.eval("return document.querySelectorAll('.search-results .search-hit').length");
    t.ok("面板只渲染 500 条", shown === 500, "shown=" + shown);

    console.log("\n【3】局部搜索耗时（验收 ≤100ms，不含输入去抖）");
    const localMs = await cdp.eval(`
      const t0 = performance.now();
      window.__search.searchLocal('幸福');
      return new Promise(res => {
        const iv = setInterval(() => {
          const s = window.__search;
          if (s && (s.localCount > 0 || s.error)) {
            clearInterval(iv);
            res(JSON.stringify({ ms: Math.round(performance.now() - t0), hits: s.localCount }));
          }
        }, 2);
      });
    `);
    const lm = JSON.parse(localMs);
    t.ok("局部搜索 ≤100ms 出结果", lm.ms <= 100, localMs);

    console.log("\n【3b】输入去抖：连打两个字只触发一次搜索");
    const debounce = await cdp.eval(`
      const inp = document.querySelector('.search-input');
      const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
      setter.call(inp, '幸');
      inp.dispatchEvent(new Event('input', { bubbles: true }));
      await new Promise(r => setTimeout(r, 40));
      setter.call(inp, '幸福');
      inp.dispatchEvent(new Event('input', { bubbles: true }));
      await new Promise(r => setTimeout(r, 1500));
      const s = window.__search;
      return JSON.stringify({ query: s.query, hits: s.hitCount, local: s.localCount });
    `);
    const db = JSON.parse(debounce);
    t.ok("去抖后只有最后一次查询生效", db.query === "幸福", debounce);
    t.ok("去抖后结果对应最后一个词", db.hits > 0 && db.local > 0, debounce);

    console.log("\n【4】全书搜索出首批结果耗时（验收 ≤3s）");
    const bookMs = await cdp.eval(`
      const btns=[...document.querySelectorAll('.search-actions button')];
      btns.find(x=>x.textContent.includes('全书')).click();
      const t0 = performance.now();
      return new Promise(res => {
        const iv = setInterval(() => {
          const s = window.__search;
          if (s && s.groupCount > 0) {
            clearInterval(iv);
            res(JSON.stringify({ ms: Math.round(performance.now() - t0), groups: s.groupCount }));
          }
        }, 10);
      });
    `);
    const bm = JSON.parse(bookMs);
    t.ok("全书搜索 ≤3s 出首批", bm.ms <= 3000, bookMs);

    console.log("\n【5】搜索期间 UI 不冻结");
    const frozen = await cdp.eval(`
      const t0 = performance.now();
      const inp = document.querySelector('.search-input');
      const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
      setter.call(inp, '心流');
      inp.dispatchEvent(new Event('input', { bubbles: true }));
      await new Promise(r => setTimeout(r, 300));
      const s = window.__search;
      const el = document.querySelector('#status');
      const resp = Math.round(performance.now() - t0);
      return JSON.stringify({ resp, searching: s && s.searching, statusAlive: !!el && el.textContent.length > 0 });
    `);
    const fz = JSON.parse(frozen);
    t.ok("搜索进行中主线程仍响应", fz.resp < 1500, frozen);

    console.log("\n【6】同段多次出现全部列出（不是每段只报一条）");
    await setQuery("幸福");
    await new Promise((r) => setTimeout(r, 1200));
    await clickBtn("全书");
    // 等全书搜索真正跑完（searching 变 false），别只看首批
    s = await waitFor((x) => x.scope === "book" && !x.searching && x.hitCount > 0, 120000);
    t.ok("全书搜索跑完", !s.searching && s.hitCount > 0, JSON.stringify({ searching: s.searching, hits: s.hitCount }));
    const perGroup = await cdp.eval(`
      const gs = [...document.querySelectorAll('.search-results li')];
      const counts = gs.map(li => li.querySelectorAll('.search-hit').length);
      return JSON.stringify({ maxPerGroup: Math.max(...counts), groups: counts.length });
    `);
    const pg = JSON.parse(perGroup);
    t.ok("同一节里有多条命中（未按段去重）", pg.maxPerGroup > 1, perGroup);

    console.log("\n【7】英文大小写不敏感");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/probe-en.epub` });
    s = await waitFor((x) => x.ready || x.viewErr, 60000);
    t.ok("英文 EPUB 打开成功", !!s.ready, JSON.stringify(s && s.viewErr));
    if (s.ready) {
      // 找一个正文里出现的英文词，用全大写去搜（验证大小写不敏感）。
      // 注意：本书打开时停在封面（无文字），所以要用「搜索全书」，
      // 否则当前节搜不到任何东西，测不出大小写行为。
      const word = await cdp.eval(`
        const v = document.querySelector('foliate-view');
        const secs = v.book.sections;
        let t = '';
        for (let i = 0; i < Math.min(secs.length, 12); i++) {
          const d = await secs[i].createDocument();
          const b = d && d.body ? (d.body.textContent||'').replace(/\\s+/g,' ') : '';
          if (b.length > 200) { t = b; break; }
        }
        const m = t.match(/\\b[a-zA-Z]{4,}\\b/g) || [];
        const counts = {};
        for (const w of m) counts[w.toLowerCase()] = (counts[w.toLowerCase()]||0)+1;
        const best = Object.entries(counts).sort((a,b)=>b[1]-a[1])[0];
        return best ? best[0] : '';
      `);
      if (!word) {
        t.ok("英文正文里没找到可用单词（跳过大小写用例）", true);
      } else {
        const upper = word.toUpperCase();
        const runBook = async (q) => {
          await setQuery(q);
          await new Promise((r) => setTimeout(r, 400));
          await clickBtn("全书");
          const st2 = await waitFor((x) => x.scope === "book" && !x.searching && x.hitCount > 0, 120000);
          return st2.hitCount;
        };
        const lowerHits = await runBook(word);
        const upperHits = await runBook(upper);
        t.ok(`小写「${word}」在全书里有命中`, lowerHits > 0, `hits=${lowerHits}`);
        t.ok(`大写「${upper}」命中数与小写一致（大小写不敏感）`, upperHits === lowerHits && upperHits > 0,
          `lower=${lowerHits} upper=${upperHits}`);
      }
    }

    console.log("\n【8】MOBI 直读能搜");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/probe-book.mobi` });
    s = await waitFor((x) => x.ready || x.viewErr, 60000);
    if (s.ready) {
      t.ok("MOBI 用 foliate 原生直读打开", true);
      await setQuery("a");
      await new Promise((r) => setTimeout(r, 1500));
      s = await st();
      t.ok("MOBI 搜索不报错", !s.error, JSON.stringify(s.error));
    } else {
      t.ok("MOBI 样本可打开（跳过搜索用例）", false, JSON.stringify(s && s.viewErr));
    }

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
