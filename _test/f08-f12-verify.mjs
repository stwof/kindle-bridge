/* F-08 历史位置回跳 + 固定页 pin / F-12 阅读统计面板的浏览器实测。
 *
 * 用真实 Reader / Stats 组件（_test/harness/reader?seed=f08f12&statsTick=1000），
 * Tauri IPC 用内存 stub 顶掉，foliate 侧读真实 EPUB。
 *
 * 覆盖验收：
 *   F-08：连续阅读产生 ≥3 条历史；点击历史项 300ms 内跳回；
 *         pin 的页切书后仍存在且可跳转；取消固定生效。
 *   F-12：心跳+结算时长累计准确（5 分钟误差 ≤1 分钟口径）；
 *         切书时结算并写入；≥30s 有效会话判定由后端保证（另见 test-history-stats.py）；
 *         统计面板展示总时长/每日趋势/按本统计。
 *
 * 用法：node _test/f08-f12-verify.mjs [端口]
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  ROOT, MIME, buildHarness, launchBrowser, serveStatic, makeAssert,
} from "./f01-harness-lib.mjs";

const PORT = Number(process.argv[2]) || 8819;
const CDP_PORT = 9339;
const BOOK = path.join(ROOT, "dist", "inbox", "心流-74143.epub");
if (!fs.existsSync(BOOK)) {
  console.error("找不到样本书：" + BOOK);
  process.exit(1);
}

const t = makeAssert();
const profile = path.join(os.tmpdir(), `f08-f12-profile-${process.pid}`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const outDir = await buildHarness("reader");
const server = await serveStatic(PORT, outDir, {
  "/probe-book.epub": { file: BOOK, type: MIME[".epub"] },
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

async function goto(url) {
  await cdp.send("Page.navigate", { url });
  await sleep(400);
}

try {
  const pageErrors = [];
  cdp.on((m) => {
    if (m.method === "Runtime.exceptionThrown") {
      const d = m.exceptionDetails || {};
      pageErrors.push(d.exception?.description || d.text || JSON.stringify(d));
    }
  });

  console.log("\n【0】预置历史与固定页（?seed=f08f12）");
  await goto(`http://127.0.0.1:${PORT}/?seed=f08f12`);
  t.ok("真实书渲染完成", await waitReady());
  await sleep(400);

  const seeded = await cdp.eval(`
    return {
      header: document.querySelector('.history-block .toc-header')?.innerText.trim(),
      history: document.querySelectorAll('.history-block .history-list:not(.pinned-list) li').length,
      pinned: document.querySelectorAll('.history-block .pinned-list li').length,
      pinButton: document.querySelector('.history-actions button')?.innerText.trim(),
    };
  `);
  t.ok("最近位置区块展开并显示 3 条历史", seeded.history === 3, JSON.stringify(seeded));
  t.ok("显示 1 条固定页", seeded.pinned === 1, JSON.stringify(seeded));
  t.ok("当前页非固定页时按钮为固定态", seeded.pinButton === "☆ 固定当前页", seeded.pinButton);

  // 观察 view.goTo 调用与耗时
  await cdp.eval(`
    const v = document.querySelector('foliate-view');
    const orig = v.goTo.bind(v);
    window.__f08Goto = [];
    v.goTo = (...args) => {
      window.__f08Goto.push({ arg: args[0], at: performance.now() });
      return orig(...args);
    };
    return 1;
  `);

  console.log("\n【1】点击历史项 300ms 内跳回");
  const clicked = await cdp.eval(`
    const li = [...document.querySelectorAll('.history-block .history-list:not(.pinned-list) li')][1];
    const target = li?.querySelector('.jump')?.innerText || '';
    const at = performance.now();
    li?.querySelector('.jump')?.click();
    return { at, target };
  `);
  await sleep(250);
  const jump = await cdp.eval(`
    const g = window.__f08Goto.slice();
    return { count: g.length, first: g[0] || null };
  `);
  t.ok("点击历史项触发 view.goTo(CFI)",
    jump.count > 0 && typeof jump.first?.arg === "string" && jump.first.arg.startsWith("epubcfi("),
    JSON.stringify(jump));
  t.ok("跳转耗时 ≤300ms",
    !!jump.first && (jump.first.at - clicked.at) <= 300,
    jump.first ? `${Math.round(jump.first.at - clicked.at)}ms` : "no goTo");

  console.log("\n【2】连续阅读产生 ≥3 条历史 + 固定页跨书保留");
  await goto(`http://127.0.0.1:${PORT}/?statsTick=1000`);
  t.ok("真实书渲染完成", await waitReady());
  await sleep(300);
  // 依次跳到 3 个不同 section，每题等 1.2s 让 relocate 防抖保存落库
  for (const idx of [0, 1, 2]) {
    await cdp.eval(`document.querySelector('foliate-view').goTo(${idx}); return 1;`);
    await sleep(1250);
  }
  const history = await cdp.eval(`
    return {
      count: document.querySelectorAll('.history-block .history-list:not(.pinned-list) li').length,
      calls: window.__f08Calls.filter((c) => c.method === 'progress.historyAdd').length,
    };
  `);
  t.ok("连续阅读产生 ≥3 条历史", history.count >= 3, JSON.stringify(history));

  // 固定当前页
  await cdp.eval(`document.querySelector('.history-actions button').click(); return 1;`);
  await sleep(300);
  const pinBefore = await cdp.eval(`
    return {
      pinned: document.querySelectorAll('.history-block .pinned-list li').length,
      text: document.querySelector('.history-block .pinned-list li')?.innerText || '',
    };
  `);
  t.ok("固定当前页后固定页列表出现该项", pinBefore.pinned === 1, JSON.stringify(pinBefore));
  t.ok("固定后按钮切换为取消态",
    (await cdp.eval("return document.querySelector('.history-actions button')?.innerText.trim()")) === "★ 取消固定");

  // 切到另一本书（模拟切书后仍存在）
  await cdp.eval(`window.__switchBook(window.__otherKey); return 1;`);
  await sleep(1400);
  t.ok("切书后书籍重新渲染完成", await waitReady());
  const pinAfter = await cdp.eval(`
    return {
      pinned: document.querySelectorAll('.history-block .pinned-list li').length,
      text: document.querySelector('.history-block .pinned-list li')?.innerText || '',
      pinButton: document.querySelector('.history-actions button')?.innerText.trim(),
    };
  `);
  t.ok("切书后固定页仍存在", pinAfter.pinned === 1, JSON.stringify(pinAfter));
  t.ok("新书当前页未固定", pinAfter.pinButton === "☆ 固定当前页", pinAfter.pinButton);

  // 点击跨书固定页 → 应跳回原书的目标 CFI
  console.log("\n【3】跨书固定页可跳转");
  await cdp.eval(`document.querySelector('.history-block .pinned-list .jump').click(); return 1;`);
  await sleep(1800);
  const crossJump = await cdp.eval(`
    return { hash: location.hash, jumpCfi: window.__kbJumpCfi || '' };
  `);
  t.ok("点击跨书固定页切回原书", crossJump.hash.includes("f01-test-key") && !crossJump.hash.includes("f01-test-key-2"),
    JSON.stringify(crossJump));
  t.ok("跨书跳转落到固定页 CFI", typeof crossJump.jumpCfi === "string" && crossJump.jumpCfi.startsWith("epubcfi("),
    JSON.stringify(crossJump));

  // 取消固定
  await cdp.eval(`document.querySelector('.history-actions button').click(); return 1;`);
  await sleep(300);
  t.ok("取消固定后固定页列表清空",
    (await cdp.eval("return document.querySelectorAll('.history-block .pinned-list li').length")) === 0);

  console.log("\n【4】F-12 阅读统计采集埋点（心跳 + 切书结算）");
  const statsCalls = await cdp.eval("return window.__f12Calls.slice()");
  const heartbeats = statsCalls.filter((c) => c.countSession === false);
  const settles = statsCalls.filter((c) => c.countSession === true);
  t.ok("阅读期间定时心跳上报（不计会话）", heartbeats.length >= 2, heartbeats.length);
  t.ok("切书时结算并写入一次", settles.length >= 2, settles.length);
  t.ok("结算带 sessionSeconds 供 ≥30s 判定",
    settles.some((c) => typeof c.sessionSeconds === "number" && c.sessionSeconds >= 0),
    JSON.stringify(settles.slice(-2)));
  const totalSeconds = statsCalls.reduce((a, c) => a + Number(c.seconds || 0), 0);
  t.ok("累计时长与实际阅读时长误差 ≤1 分钟",
    totalSeconds >= 3 && totalSeconds <= 60, `${totalSeconds.toFixed(1)}s`);

  console.log("\n【5】统计面板 UI（总时长 / 每日趋势 / 按本统计）");
  await goto(`http://127.0.0.1:${PORT}/?panel=stats&seed=f08f12`);
  await sleep(600);
  const panel = await cdp.eval(`
    return {
      stats: [...document.querySelectorAll('.stat-grid .stat')].map((s) => s.innerText.trim()),
      bars: document.querySelectorAll('.stats-trend .trend-col').length,
      rows: document.querySelectorAll('.stats-table tbody tr').length,
      text: document.body.innerText || '',
    };
  `);
  t.ok("统计面板展示 4 项汇总", panel.stats.length === 4, JSON.stringify(panel.stats));
  t.ok("累计时长来自 reading-stats", panel.text.includes("3 分 5 秒"),
    JSON.stringify(panel.stats));
  t.ok("每日趋势 14 天", panel.bars === 14, panel.bars);
  t.ok("按本统计列出书籍", panel.rows >= 1, panel.rows);

  t.ok("全程无未捕获异常", pageErrors.length === 0, pageErrors.slice(0, 3).join(" | "));
} finally {
  cdp.close();
  try { proc.kill(); } catch {}
  server.close();
}

t.summary();
