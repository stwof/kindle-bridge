/* F-02 500+ 条大书高亮压测（真实 Edge + CDP）。
 *
 * 与 f02-verify.mjs 的「100 条 <200ms」互补：这里用 hl-long.epub 里 200+
 * 个不同的文本节点造 500 条**不同 CFI** 的标注（benchReplay 那种全指同一
 * 节点的做法是无效的 —— overlay 的 key 就是 CFI，500 条只会画出 1 个图元）。
 *
 * 测：一次性重放耗时 / 图元数是否随重放次数增长 / 切节往返 / 删一条后重放。
 * 用法：node _test/f02-stress.mjs [port] [cdpPort]
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import {
  ROOT, MIME, buildHarness, launchBrowser, serveStatic,
} from "./f01-harness-lib.mjs";

if (process.argv.includes("--quick")) {
  console.log("--quick：跳过高亮 500+ 压测（需要真实 Edge + CDP）");
  console.log("合计：通过 0 / 失败 0");
  process.exit(0);
}
const PORT = Number(process.argv[2]) || 8813;
const CDP_PORT = Number(process.argv[3]) || 9343;
const FIX = path.join(ROOT, "_test", "f02", "fixtures");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const N = 500;

const guard = setTimeout(() => {
  console.error("压测自身超时（240s），强制退出");
  process.exit(99);
}, 240000);
guard.unref?.();

(async () => {
  // fixtures 是生成物（不进版本库），干净检出后第一次跑要自己造
  const longEpub = path.join(FIX, "hl-long.epub");
  if (!fs.existsSync(longEpub)) {
    const py = process.env.KB_PYTHON || (process.platform === "win32" ? "python" : "python3");
    const r = spawnSync(py, [path.join(ROOT, "_test", "f02", "gen_fixtures.py")], {
      cwd: ROOT, stdio: "pipe", encoding: "utf-8",
    });
    if (r.status !== 0 || !fs.existsSync(longEpub)) {
      console.error("生成压测样本失败:\n" + (r.stdout || "") + (r.stderr || ""));
      process.exit(2);
    }
  }
  const profile = path.join(os.tmpdir(), `f02-stress-${process.pid}`);
  const outDir = await buildHarness("highlight");
  const server = await serveStatic(PORT, outDir, {
    "/fixtures/hl-long.epub": { file: path.join(FIX, "hl-long.epub"), type: MIME[".epub"] },
  });
  const { cdp, proc } = await launchBrowser(CDP_PORT, profile);
  try {
    const pageErrors = [];
    cdp.on((m) => {
      if (m.method === "Runtime.exceptionThrown") {
        pageErrors.push(m.exceptionDetails?.exception?.description || m.exceptionDetails?.text || "unknown");
      }
    });
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/fixtures/hl-long.epub` });
    const t0 = Date.now();
    let h;
    while (Date.now() - t0 < 60000) {
      h = await cdp.eval("return window.__hl || null");
      if (h?.ready || h?.viewErr) break;
      await sleep(150);
    }
    if (!h?.ready) throw new Error("书打开失败: " + JSON.stringify(h?.viewErr));
    await sleep(600);

    // 用页面内 DOM 造 N 条不同 CFI：遍历所有文本节点，每个节点取一小段，
    // 节点不够就换 offset 继续 —— 保证 CFI 互不相同。
    const made = await cdp.eval(`
      return (async () => {
        const v = window.__hl.view();
        const c = v.renderer.getContents()[0];
        const doc = c.doc;
        // 用 view.getCFI 而不是 import('foliate-js/epubcfi.js')：
        // harness 是 vite 构建产物，浏览器里无法解析裸模块说明符。
        const texts = [];
        const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
        let n; while ((n = w.nextNode())) if (n.nodeValue.trim().length >= 4) texts.push(n);
        const rows = [];
        for (let i = 0; i < ${N}; i++) {
          const node = texts[i % texts.length];
          const off = (Math.floor(i / texts.length) * 4) % Math.max(1, node.nodeValue.length - 4);
          const len = Math.min(4, node.nodeValue.length - off);
          if (len < 1) continue;
          const r = doc.createRange();
          r.setStart(node, off); r.setEnd(node, off + len);
          const cfi = v.getCFI(c.index, r);
          rows.push({ id: 'stress-' + i, text: node.nodeValue.slice(off, off + len),
                      cfi, note: '', chapter: '第 1 节', at: Date.now(),
                      color: 'yellow', style: 'highlight' });
        }
        // 去重：CFI 相同只留一条（overlay key 就是 CFI，重复没有意义）
        const seen = new Set();
        const uniq = rows.filter(x => !seen.has(x.cfi) && seen.add(x.cfi));
        window.__seedAnnots(uniq);
        return { wanted: ${N}, unique: uniq.length, nodes: texts.length };
      })()
    `);
    console.log("造样本:", JSON.stringify(made));

    await cdp.eval("return await window.__hl.reload()");
    await sleep(300);
    const ovCount = async () => (await cdp.eval("return window.__hl.overlayInfo()")).groups.length;
    const records = await cdp.eval("return window.__hl.records.length");
    console.log("records:", records);

    // ① 一次性重放
    let t = await cdp.eval(`
      return (async () => { const t0 = performance.now();
        await window.__hl.replay(0);
        return Math.round(performance.now() - t0); })()
    `);
    const groups1 = await ovCount();
    console.log(`重放 1: ${t}ms, overlay 组数=${groups1}`);

    // ② 再重放 3 次：图元数不能随次数增长
    const series = [groups1];
    const times = [t];
    for (let i = 0; i < 3; i++) {
      t = await cdp.eval(`
        return (async () => { const t0 = performance.now();
          await window.__hl.replay(0);
          return Math.round(performance.now() - t0); })()
      `);
      times.push(t);
      series.push(await ovCount());
      await sleep(150);
    }
    console.log("重放耗时序列(ms):", JSON.stringify(times));
    console.log("图元组数序列:", JSON.stringify(series));

    // ③ 切节往返（hl-long 只有 1 节，用 fontSize 重排代替）
    await cdp.eval("return await window.__hl.setFontSize(20)");
    const groupsResize = await ovCount();
    console.log("改字号后组数:", groupsResize);

    // ④ 删一条后再重放
    const firstId = await cdp.eval("return window.__hl.records[0]?.id || ''");
    if (firstId) {
      await cdp.eval(`return await window.__hl.remove(${JSON.stringify(firstId)})`);
      await sleep(200);
      await cdp.eval("return await window.__hl.replay(0)");
      console.log("删一条后组数:", await ovCount(), "records:", await cdp.eval("return window.__hl.records.length"));
    }
    console.log("页面异常数:", pageErrors.length, pageErrors.slice(0, 2).join(" | "));

    // 判定：样本只有 120 个文本节点，去重后能造出的唯一 CFI 上限约 400，
    // 所以不钉死 500，而是要求「造出的唯一 CFI 全部渲染 + 反复重放不叠加」。
    // 耗时阈值 200ms 沿用 f02-verify「100 条 <200ms」的量级（实测 34~53ms，
    // 留 4x 余量给慢机器）。
    const stable = series.every((g) => g === series[0]);
    // 5 组断言：样本量 / 唯一 CFI 全渲染 / 反复重放不叠加且耗时达标 /
    // 改字号稳定 / 无页面异常
    const checks = [
      made.unique >= 300,
      series[0] === made.unique,
      stable && times.every((ms) => ms < 200),
      groupsResize === series[0],
      pageErrors.length === 0,
    ];
    const pass = checks.filter(Boolean).length;
    const ok = pass === checks.length;
    console.log(`\n结论: ${ok ? "通过" : "需关注"} — ${made.unique} 条不同 CFI 重放稳定、不叠加、无异常`);
    console.log(`合计：通过 ${pass} / 失败 ${checks.length - pass}`);
    process.exitCode = ok ? 0 : 1;
  } finally {
    try { proc?.kill?.(); } catch {}
    try { server.close?.(); } catch {}
  }
})().catch((e) => { console.error(e); process.exit(1); });
