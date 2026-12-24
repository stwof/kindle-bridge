/* F-11 Book Map / Page Browser 缩略图浏览的浏览器实测。
 *
 * 用真实 Reader / BookMapPanel 组件（_test/harness/reader?fixture=f11&seed=f11dwell），
 * 读 300 页探针 EPUB，Tauri IPC 用内存 stub 顶掉。
 *
 * 覆盖验收：
 *   300 页缩略图网格 ≤5s 渲染完成；
 *   缩略图按需懒加载（滚动到才渲染），不一次性渲染全书；
 *   点击任一缩略图 500ms 内跳到该页；
 *   每页停留时长可视化与落库。
 *
 * 用法：node _test/f11-verify.mjs [端口]
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  ROOT, MIME, buildHarness, launchBrowser, serveStatic, makeAssert,
} from "./f01-harness-lib.mjs";

const PORT = Number(process.argv[2]) || 8821;
const CDP_PORT = 9341;
const BOOK = path.join(ROOT, "_test", "f02", "probe-f11-300p.epub");
if (!fs.existsSync(BOOK)) {
  console.error("找不到探针书：" + BOOK + "，请先运行 _test/f02/gen_f11_probe.py");
  process.exit(1);
}

const t = makeAssert();
const profile = path.join(os.tmpdir(), `f11-profile-${process.pid}`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const outDir = await buildHarness("reader");
// harness 的 index.html 引用 /app.css 但本身不打包样式；挂真实构建产物，
// 才能让 Book Map 的 fixed 弹层与 overflow 网格生效（懒加载依赖 overflow 容器）。
const cssName = fs.readdirSync(path.join(ROOT, "app", "dist", "assets"))
  .find((n) => n.startsWith("index-") && n.endsWith(".css"));
if (!cssName) throw new Error("找不到前端构建 CSS，请先运行 npm run build");
const server = await serveStatic(PORT, outDir, {
  "/app.css": { file: path.join(ROOT, "app", "dist", "assets", cssName), type: MIME[".css"] },
  "/probe-f11-300p.epub": { file: BOOK, type: MIME[".epub"] },
});
const { cdp, proc } = await launchBrowser(CDP_PORT, profile);

async function waitReady() {
  for (let i = 0; i < 120; i++) {
    if (await cdp.eval("return !!(document.querySelector('foliate-view')?.renderer?.getContents?.()[0]?.doc)")) {
      return true;
    }
    await sleep(300);
  }
  return false;
}

try {
  const pageErrors = [];
  cdp.on((m) => {
    if (m.method === "Runtime.exceptionThrown") {
      const d = m.exceptionDetails || {};
      pageErrors.push(d.exception?.description || d.text || JSON.stringify(d));
    }
  });

  console.log("\n【0】打开 300 页探针书");
  await cdp.send("Page.navigate", {
    url: `http://127.0.0.1:${PORT}/?fixture=f11&seed=f11dwell`,
  });
  await sleep(400);
  t.ok("真实书渲染完成", await waitReady());
  await sleep(300);

  // 观察 goTo 调用与 resolve 耗时
  await cdp.eval(`
    const v = document.querySelector('foliate-view');
    const orig = v.goTo.bind(v);
    window.__f11Goto = [];
    v.goTo = async (...args) => {
      const rec = { arg: args[0], at: performance.now(), done: 0 };
      window.__f11Goto.push(rec);
      try { return await orig(...args); }
      finally { rec.done = performance.now(); }
    };
    return 1;
  `);

  console.log("\n【1】网格渲染 ≤5s + 页数规模");
  const opened = await cdp.eval(`
    const btn = [...document.querySelectorAll('.reader-pager button')]
      .find((b) => b.innerText.includes('书页地图'));
    const at = performance.now();
    btn?.click();
    return { at, found: !!btn };
  `);
  t.ok("找到书页地图入口按钮", opened.found);

  let grid = null;
  for (let i = 0; i < 100; i++) {
    grid = await cdp.eval(`
      const cells = document.querySelectorAll('.bookmap-grid .bm-cell');
      const painted = document.querySelectorAll('.bookmap-grid img[data-painted]');
      return {
        cells: cells.length,
        painted: painted.length,
        cache: window.__bookMapCache || null,
        head: document.querySelector('.bookmap-head p')?.innerText || '',
        building: document.body.innerText.includes('正在生成页索引'),
      };
    `);
    if (grid.cells > 0 && !grid.building) break;
    await sleep(100);
  }
  const renderMs = await cdp.eval(`return performance.now() - ${opened.at};`);
  t.ok("网格渲染完成 ≤5s", grid.cells > 0 && renderMs <= 5000,
    `${Math.round(renderMs)}ms, cells=${grid.cells}`);
  t.ok("300 页规模逻辑页索引", grid.cells >= 260 && grid.cells <= 340, grid.cells);

  console.log("\n【2】按需懒加载，不一次性渲染全书");
  await sleep(300);
  const initial = await cdp.eval(`
    return {
      cells: document.querySelectorAll('.bookmap-grid .bm-cell').length,
      painted: document.querySelectorAll('.bookmap-grid img[data-painted="1"]').length,
      cache: window.__bookMapCache || null,
    };
  `);
  t.ok("初始仅渲染可见区缩略图（<100 张）",
    initial.painted > 0 && initial.painted < 100,
    JSON.stringify(initial));
  t.ok("初始缩略图缓存 miss <100（未一次性渲染全书）",
    initial.cache && initial.cache.misses < 100, JSON.stringify(initial.cache));

  // 滚到网格中部，应触发更多缩略图渲染
  await cdp.eval(`
    const g = document.querySelector('.bookmap-grid');
    g.scrollTop = Math.floor(g.scrollHeight / 2);
    return 1;
  `);
  await sleep(450);
  const afterScroll = await cdp.eval(`
    return {
      painted: document.querySelectorAll('.bookmap-grid img[data-painted="1"]').length,
      cache: window.__bookMapCache || null,
    };
  `);
  t.ok("滚动到新区域后按需加载更多缩略图",
    afterScroll.painted > initial.painted,
    `${initial.painted} -> ${afterScroll.painted}`);

  console.log("\n【3】停留时长热力可视化");
  const heat = await cdp.eval(`
    const bars = [...document.querySelectorAll('.bookmap-grid .bm-dwell i')];
    return {
      total: bars.length,
      nonzero: bars.filter((b) => parseFloat(b.style.width) > 0).length,
      tile: document.querySelector('.bm-cell[data-page="4"]')?.title || '',
    };
  `);
  t.ok("预置停留时长的页显示热力条", heat.nonzero >= 4, JSON.stringify(heat));
  t.ok("悬停提示含停留秒数", heat.tile.includes("停留"), heat.tile);

  console.log("\n【4】点击任一缩略图 ≤500ms 跳转");
  const click = await cdp.eval(`
    const cell = document.querySelector('.bm-cell[data-page="150"]');
    const at = performance.now();
    cell?.click();
    return {
      at,
      found: !!cell,
      title: cell?.title || '',
      cfi: cell?.getAttribute('data-cfi') || '',
      fraction: Number(cell?.getAttribute('data-fraction') || 0),
    };
  `);
  t.ok("目标缩略图存在", click.found, click.title);
  await sleep(300);
  const jump = await cdp.eval(`
    const g = window.__f11Goto.slice();
    return {
      count: g.length,
      first: g[0] || null,
      closed: !document.querySelector('.bookmap-overlay'),
      fraction: Number(window.__kbFraction || 0),
    };
  `);
  t.ok("点击缩略图触发 view.goTo(CFI)",
    jump.count > 0 && typeof jump.first?.arg === "string" && jump.first.arg.startsWith("epubcfi("),
    JSON.stringify(jump));
  t.ok("跳转到该缩略图对应的 CFI",
    jump.first?.arg === click.cfi && !!click.cfi,
    `${jump.first?.arg} vs ${click.cfi}`);
  t.ok("跳转后阅读位置落在目标页附近",
    Math.abs(jump.fraction - click.fraction) <= 0.05,
    `actual=${jump.fraction}, target=${click.fraction}`);
  t.ok("跳转耗时 ≤500ms",
    !!jump.first && jump.first.done - click.at <= 500,
    jump.first ? `${Math.round(jump.first.done - click.at)}ms` : "no goTo");
  t.ok("跳转后自动关闭书页地图", jump.closed, String(jump.closed));

  console.log("\n【5】停留时长采集落库");
  // 在第 150 页停留 ≥1s 后翻页，才会结算并上报该页停留
  await sleep(1200);
  await cdp.eval(`
    const v = document.querySelector('foliate-view');
    v.goTo(5);
    return 1;
  `);
  await sleep(500);
  const dwellCalls = await cdp.eval("return window.__f11Calls.slice()");
  t.ok("翻页后结算上一页停留并调用 stats.pageDwell",
    dwellCalls.length >= 1 && dwellCalls.some((c) => c.seconds >= 1),
    JSON.stringify(dwellCalls.slice(0, 3)));

  t.ok("全程无未捕获异常", pageErrors.length === 0, pageErrors.slice(0, 3).join(" | "));
} finally {
  cdp.close();
  try { proc.kill(); } catch {}
  server.close();
}

t.summary();
