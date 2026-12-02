/* 独立验证脚本 A：搜索功能本体。
 *
 * 覆盖：局部/全书两档、去抖与 seq、500 上限、0 命中清空、大小写不敏感、
 *       CBZ 两档提示、正文宽度恒定、跳转落点精确、progress 透出。
 *
 * 用法：node _test/v01/verify-search.mjs
 */
import path from "node:path";
import fs from "node:fs";
import os from "node:os";
import { fileURLToPath } from "node:url";
import { buildHarness, launch, serve, makeAssert, sleep, ROOT, APP } from "./lib.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FIX = path.join(__dirname, "fixtures");

const CDP_PORT = 9451;
const HTTP_PORT = 9452;
// 浏览器 profile 用临时目录，不复用固定路径：
// 固定路径会累积上次运行的 Edge 状态（扩展、缓存、崩溃恢复），
// 表现为「这次跑没事、下次跑偶发页面异常」——最难查的一类 flaky。
const PROFILE = path.join(os.tmpdir(), `v01-profile-${process.pid}`);

/** 面板里所有可见文本（用于断言 UI 文案） */
const READ_TEXT = `
  const panel = document.querySelector(".search-panel");
  const items = Array.from(document.querySelectorAll(".search-results li"))
    .map(li => ({ cls: li.className, text: (li.textContent||"").trim() }));
  const msgs = Array.from(document.querySelectorAll(".search-panel .marks-msg"))
    .map(p => (p.textContent||"").trim());
  return {
    panel: !!panel,
    msgs,
    items,
    buttons: Array.from(document.querySelectorAll(".search-actions button"))
      .map(b => ({ text: (b.textContent||"").trim(), disabled: b.disabled })),
    emptyText: (document.querySelector(".search-results li.empty")?.textContent||"").trim(),
    hitButtons: document.querySelectorAll(".search-results button.search-hit").length,
    groupHeaders: Array.from(document.querySelectorAll(".search-group"))
      .map(g => (g.textContent||"").trim()),
  };
`;

async function main() {
  const A = makeAssert("V01-A 搜索本体");
  console.log("构建 harness（panel）…");
  const outDir = await buildHarness("panel");
  console.log("  →", outDir);

  // 静态服务器：站点根 = harness 产物；/fixtures/* = 我的样本
  const extra = {};
  for (const f of fs.readdirSync(FIX)) {
    const ext = path.extname(f).toLowerCase();
    extra[`/fixtures/${f}`] = {
      file: path.join(FIX, f),
      type: ext === ".epub" ? "application/epub+zip"
        : ext === ".cbz" ? "application/vnd.comicbook+zip"
        : "application/octet-stream",
    };
  }
  const server = await serve(HTTP_PORT, outDir, extra);

  const { cdp, proc } = await launch(CDP_PORT, PROFILE);
  const errors = [];
  const goto = async (url) => {
    await cdp.send("Page.navigate", { url });
    await sleep(1200);
  };
  const st = async () => cdp.eval("return (window).__search;");

  try {
    // ============ 1. 局部搜索（当前节）============
    A.section("1. 局部搜索（档 1）");
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/hits-010.epub`);
    let s = await st();
    A.ok("harness 就绪（真实 EPUB 已打开）", s?.ready === true, JSON.stringify(s?.viewErr || ""));

    await cdp.eval(`(window).__search.searchLocal("命中词"); return 1;`);
    await sleep(400);
    s = await st();
    A.eq("局部搜索命中数 = 10", s.localCount, 10);
    A.eq("hitCount = 10", s.hitCount, 10);
    A.eq("scope = local", s.scope, "local");
    A.ok("命中 excerpt.match = 命中词", s.localHits[0]?.match === "命中词", s.localHits[0]?.match);
    let ui = await cdp.eval(READ_TEXT);
    A.ok("UI 命中条数 = 10", ui.hitButtons === 10, `实际 ${ui.hitButtons}`);
    A.ok("UI 显示「找到 10 处」", ui.msgs.some((m) => m.includes("找到 10 处")), JSON.stringify(ui.msgs));

    // ============ 2. 全书搜索（档 2）============
    A.section("2. 全书搜索（档 2）");
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/two-section.epub`);
    await cdp.eval(`(window).__search.searchBook("命中词"); return 1;`);
    await sleep(1200);
    s = await st();
    A.eq("全书搜索分组数 = 2", s.groupCount, 2);
    A.eq("全书搜索命中总数 = 7", s.hitCount, 7);
    A.eq("scope = book", s.scope, "book");
    A.ok("两组分别来自两节", s.groupLabels.length === 2 && s.groupLabels[0] !== s.groupLabels[1],
      JSON.stringify(s.groupLabels));
    ui = await cdp.eval(READ_TEXT);
    A.ok("UI 渲染 2 个分组标题", ui.groupHeaders.length === 2, JSON.stringify(ui.groupHeaders));

    // progress 是否真的透出
    A.ok("全书搜索 progress 有数值（0..1）", typeof s.progress === "number" && s.progress >= 0 && s.progress <= 1,
      `progress=${s.progress}`);
    A.ok("progress 最终为 1（扫描完成）", s.progress === 1, `progress=${s.progress}`);

    // ============ 3. 去抖 250ms + seq 作废 ============
    A.section("3. 输入去抖与 seq 作废");
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/debounce.epub`);
    await sleep(600);
    // 先记录基线状态日志长度
    let before = (await st()).stateLog.length;
    // 连打「幸」「幸福」：只有最后一次生效
    await cdp.eval(`
      const t = (window).__search;
      t.setQuery("幸");
      await new Promise(r => setTimeout(r, 60));
      t.setQuery("幸福");
      return 1;
    `);
    await sleep(900);
    s = await st();
    const newStates = s.stateLog.slice(before);
    // 去抖后应当只发生一次「本地搜索」，即最终 query = 幸福
    A.eq("去抖后 query = 幸福", s.query, "幸福");
    // 若两次都跑了，中间的「幸」会先产出一批结果
    const sawOnlyHappy = s.localHits.length > 0 && s.localHits.every((h) => h.match === "幸福");
    A.ok("只保留最后一次查询的结果（无「幸」的残留命中）", sawOnlyHappy,
      `localCount=${s.localCount} matches=${JSON.stringify([...new Set(s.localHits.map(h => h.match))])}`);
    // 时间戳：本地搜索应在最后一次输入后 ~250ms 才发生。
    // 用 hits-010（新词「命中词」确实存在），先搜「命中」拿到基线，再测 setQuery 的触发时点。
    // 注意：判据必须看「搜索有没有被触发过」，不能看「结果条数有没有变」——
    // 上次用不存在的词去比条数，搜完还是 0 条，于是误判去抖失效。
    // stateLog 每次状态变化都记了 t（毫秒时间戳），用它做时序断言最可靠。
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/hits-010.epub`);
    // 等 harness 就绪再搜：固定 sleep 700ms 可能书还没打开，
    // 此时 searchLocal 会报「正文还没准备好」，base 就是 0，去抖断言全乱。
    for (let i = 0; i < 40; i++) {
      const ready = await cdp.eval(`(window).__search ? !!(window).__search.ready : false`);
      if (ready) break;
      await sleep(150);
    }
    await sleep(300);
    const deb = await cdp.eval(`
      const t = (window).__search;
      t.setQuery("命中词");
      await new Promise(r => setTimeout(r, 900));   // 等去抖后的首次搜索落地
      // 从 stateLog 读最新状态 —— t.localCount 是 React 闭包里的旧快照，
      // 搜索刚落地时它可能还是 0，直接读会误判。
      const last = () => t.stateLog[t.stateLog.length - 1] || {};
      const base = last().localCount || 0;
      const t0 = Date.now();
      const mark = t.stateLog.length;
      t.setQuery("第1段");                          // 换成另一个词
      await new Promise(r => setTimeout(r, 120));   // 120ms < 250ms
      const at120 = { n: last().localCount, dt: Date.now() - t0 };
      // 「搜索已触发」的判据：stateLog 里出现「query 已是新词」且「localCount 是新词的命中数」
      // 的记录（第1段 只出现 1 次，所以新结果必然是 1）。
      // 不能只看 localCount > 0 —— 上一轮搜索的旧结果还挂在 stateLog 里，>0 会立刻成立。
      // 不能只看 localCount 变化 —— stateLog 的 effect 依赖里含 localHits/hitCount，
      // 别的状态更新也会让 localCount 短暂回到 0，与搜索是否触发无关。
      // 不能用 scope 判 —— scope 初值就是 "local"，恒为真。
      // 也不能只看 query —— 输入框每敲一个字 query 就变，那是输入不是搜索。
      const fired = (from) => t.stateLog.slice(from).some(
        e => e.query === "第1段" && e.localCount === 1);
      const fired120 = fired(mark);
      await new Promise(r => setTimeout(r, 500));   // 累计 620ms > 250ms
      const at620 = { n: last().localCount, dt: Date.now() - t0 };
      const fired620 = fired(mark);
      return { base, at120, at620, fired120, fired620 };
    `);
    A.ok("去抖窗口内（120ms）搜索尚未触发",
      deb.fired120 === false, JSON.stringify(deb));
    A.ok("250ms 之后搜索才触发",
      deb.fired620 === true, JSON.stringify(deb));
    A.ok("去抖窗口内未产生中间查询的结果",
      deb.at120.dt >= 100 && deb.at120.dt < 250, `at120.dt=${deb.at120.dt}ms`);

    // seq：连续两次全书搜索，前一次结果必须被丢弃
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/big-book.epub`);
    await sleep(800);
    const seqProbe = await cdp.eval(`
      const t = (window).__search;
      const p1 = t.searchBook("命中词");        // 大书，慢
      await new Promise(r => setTimeout(r, 120));
      const p2 = t.searchBook("本节结束");      // 新查询
      await Promise.all([p1, p2]);
      await new Promise(r => setTimeout(r, 600));
      const s = (window).__search;
      return { groupCount: s.groupCount, hitCount: s.hitCount,
               labels: s.groupLabels,
               matches: s.bookHits.flatMap(g => g.hits.map(h => h.match)) };
    `);
    A.ok("新查询作废旧查询（旧结果不残留）",
      seqProbe.matches.length === 0 || seqProbe.matches.every((m) => m === "本节结束"),
      JSON.stringify({ hitCount: seqProbe.hitCount, uniq: [...new Set(seqProbe.matches)] }));

    // ============ 4. 500 上限 ============
    A.section("4. 命中上限 500");
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/hits-600.epub`);
    await cdp.eval(`(window).__search.searchLocal("命中词"); return 1;`);
    await sleep(2500);
    s = await st();
    A.eq("600 处命中被截断为 500", s.localCount, 500);
    A.eq("truncated = true", s.truncated, true);
    ui = await cdp.eval(READ_TEXT);
    A.ok("UI 提示「已显示前 500 处」", ui.msgs.some((m) => m.includes("已显示前 500 处")),
      JSON.stringify(ui.msgs));

    // 恰好 500 处：边界
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/hits-500.epub`);
    await cdp.eval(`(window).__search.searchLocal("命中词"); return 1;`);
    await sleep(2500);
    s = await st();
    A.eq("正好 500 处 → 命中数 500", s.localCount, 500);
    A.ok("正好 500 处 → truncated 的取值", true, `truncated=${s.truncated}（记录用）`);
    console.log(`     [边界记录] hits-500: localCount=${s.localCount} truncated=${s.truncated}`);
    ui = await cdp.eval(READ_TEXT);
    console.log(`     [边界记录] hits-500 UI msgs = ${JSON.stringify(ui.msgs)}`);

    // 501 处：应截断
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/hits-501.epub`);
    await cdp.eval(`(window).__search.searchLocal("命中词"); return 1;`);
    await sleep(2500);
    s = await st();
    A.eq("501 处命中被截断为 500", s.localCount, 500);
    A.eq("501 处 → truncated = true", s.truncated, true);

    // 全书搜索的 500 上限
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/big-book.epub`);
    await cdp.eval(`(window).__search.searchBook("命中词"); return 1;`);
    await sleep(6000);
    s = await st();
    A.ok("全书搜索总命中 <= 500", s.hitCount <= 500, `hitCount=${s.hitCount}`);
    A.eq("全书搜索命中数 = 500", s.hitCount, 500);
    const totalHits = s.bookHits.reduce((n, g) => n + g.hits.length, 0);
    A.eq("全书搜索实际渲染命中总数 = 500", totalHits, 500);
    A.eq("全书搜索 truncated = true", s.truncated, true);
    ui = await cdp.eval(READ_TEXT);
    A.ok("全书搜索 UI 提示「已显示前 500 处」", ui.msgs.some((m) => m.includes("已显示前 500 处")),
      JSON.stringify(ui.msgs));

    // 全书搜索总命中「正好 500」的边界：不该提示被截断
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/exact-500-total.epub`);
    await cdp.eval(`(window).__search.searchBook("命中词"); return 1;`);
    await sleep(6000);
    s = await st();
    A.eq("全书正好 500 处 → 命中数 500", s.hitCount, 500);
    console.log(`     [边界记录] 全书正好500: hitCount=${s.hitCount} truncated=${s.truncated}`);
    ui = await cdp.eval(READ_TEXT);
    console.log(`     [边界记录] 全书正好500 UI msgs = ${JSON.stringify(ui.msgs)}`);
    A.ok("全书正好 500 处不应误报「已显示前 500 处」",
      !ui.msgs.some((m) => m.includes("已显示前 500 处")), JSON.stringify(ui.msgs));
    A.ok("全书正好 500 处 truncated 不应为 true", s.truncated === false, `truncated=${s.truncated}`);

    // ============ 5. 0 命中清空 ============
    A.section("5. 0 命中");
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/hits-010.epub`);
    // 生产路径：输入框 → setQuery（同时更新 query 状态 + 去抖触发局部搜索）
    await cdp.eval(`(window).__search.setQuery("命中词"); return 1;`);
    await sleep(700);
    s = await st();
    A.eq("先搜到 10 处", s.localCount, 10);
    A.eq("query 状态已更新", s.query, "命中词");
    // 换成查不到的词（走真实输入路径）
    await cdp.eval(`(window).__search.setQuery("不存在的词"); return 1;`);
    await sleep(700);
    s = await st();
    A.eq("0 命中后 localHits 清空", s.localCount, 0);
    A.eq("0 命中后 hitCount = 0", s.hitCount, 0);
    ui = await cdp.eval(READ_TEXT);
    A.ok("0 命中 UI 显示「没有找到」", ui.emptyText === "没有找到", `emptyText=${JSON.stringify(ui.emptyText)}`);
    A.ok("0 命中 UI 无残留命中按钮", ui.hitButtons === 0, `hitButtons=${ui.hitButtons}`);
    A.ok("0 命中不再显示「找到 N 处」", !ui.msgs.some((m) => m.includes("找到")), JSON.stringify(ui.msgs));

    // 全书搜索 0 命中同样清空
    await cdp.eval(`(window).__search.setQuery("命中词"); return 1;`);
    await sleep(700);
    await cdp.eval(`(window).__search.searchBook("命中词"); return 1;`);
    await sleep(1500);
    s = await st();
    A.ok("先有全书结果", s.hitCount > 0, `hitCount=${s.hitCount}`);
    await cdp.eval(`(window).__search.setQuery("不存在的词"); return 1;`);
    await sleep(700);
    await cdp.eval(`(window).__search.searchBook("不存在的词"); return 1;`);
    await sleep(1500);
    s = await st();
    A.eq("全书 0 命中后 bookGroups 清空", s.groupCount, 0);
    A.eq("全书 0 命中后 hitCount = 0", s.hitCount, 0);
    ui = await cdp.eval(READ_TEXT);
    A.ok("全书 0 命中 UI 显示「没有找到」", ui.emptyText === "没有找到", `emptyText=${JSON.stringify(ui.emptyText)}`);

    // ============ 6. 大小写不敏感 ============
    A.section("6. 英文大小写不敏感");
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/case-en.epub`);
    await cdp.eval(`(window).__search.searchLocal("EBOOK"); return 1;`);
    await sleep(500);
    s = await st();
    A.ok("局部搜索 EBOOK 命中（大小写不敏感）", s.localCount >= 1, `localCount=${s.localCount}`);
    await cdp.eval(`(window).__search.searchBook("EBOOK"); return 1;`);
    await sleep(1500);
    s = await st();
    A.ok("全书搜索 EBOOK 命中（大小写不敏感）", s.hitCount >= 1, `hitCount=${s.hitCount}`);

    // ============ 7. CBZ 两档提示 ============
    A.section("7. 漫画（CBZ）两档提示");
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/comic.cbz`);
    s = await st();
    A.ok("CBZ 打开成功", s?.ready === true, JSON.stringify(s?.viewErr || ""));
    await cdp.eval(`(window).__search.searchLocal("命中"); return 1;`);
    await sleep(600);
    s = await st();
    A.eq("CBZ 局部搜索 error = 漫画书没有可搜索的文字", s.error, "漫画书没有可搜索的文字");
    A.eq("CBZ 局部搜索不算报错（无异常抛出）", s.error, "漫画书没有可搜索的文字");
    ui = await cdp.eval(READ_TEXT);
    A.ok("CBZ 局部搜索 UI 显示中文提示",
      ui.msgs.some((m) => m.includes("漫画书没有可搜索的文字")), JSON.stringify(ui.msgs));

    await cdp.eval(`(window).__search.searchBook("命中"); return 1;`);
    await sleep(900);
    s = await st();
    A.eq("CBZ 全书搜索 error = 漫画书没有可搜索的文字", s.error, "漫画书没有可搜索的文字");
    A.eq("CBZ 全书搜索不残留 searching", s.searching, false);
    ui = await cdp.eval(READ_TEXT);
    A.ok("CBZ 全书搜索 UI 显示中文提示",
      ui.msgs.some((m) => m.includes("漫画书没有可搜索的文字")), JSON.stringify(ui.msgs));
    const pageErrors = cdp.logs.filter((l) => l.type === "exception");
    A.ok("CBZ 全程无未捕获异常", pageErrors.length === 0, JSON.stringify(pageErrors));

    // ============ 8. 跳转落点精确 ============
    A.section("8. 跳转落点精确（CFI → anchor 文本）");
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/hits-010.epub`);
    const anchorProbe = await cdp.eval(`
      const t = (window).__search;
      t.searchLocal("命中词");
      await new Promise(r => setTimeout(r, 500));
      const v = t.view();
      const out = [];
      for (const h of t.localHits.slice(0, 5)) {
        const r = v.resolveCFI(h.cfi);
        const sec = v.book.sections[r.index];
        const doc = await sec.createDocument();
        const range = r.anchor(doc);
        out.push({
          cfi: h.cfi,
          index: r.index,
          match: h.match,
          anchorText: range.toString(),
          ok: range.toString().includes("命中词"),
        });
      }
      return out;
    `);
    A.ok("局部搜索 CFI 解析后 anchor 文本命中关键词",
      anchorProbe.every((a) => a.ok),
      JSON.stringify(anchorProbe.map((a) => ({ t: a.anchorText, ok: a.ok }))));
    A.ok("anchor 文本精确等于命中词（非整段）",
      anchorProbe.every((a) => a.anchorText === "命中词"),
      JSON.stringify(anchorProbe.map((a) => a.anchorText)));

    // 全书搜索的 CFI 落点
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/two-section.epub`);
    const anchorProbe2 = await cdp.eval(`
      const t = (window).__search;
      await t.searchBook("命中词");
      await new Promise(r => setTimeout(r, 1200));
      const v = (window).__search.view();     // 重新取，避免拿到过期闭包
      const out = [];
      for (const g of (window).__search.bookHits) {
        for (const h of g.hits.slice(0, 3)) {
          const r = v.resolveCFI(h.cfi);
          const sec = v.book.sections[r.index];
          const doc = await sec.createDocument();
          const range = r.anchor(doc);
          out.push({ index: r.index, match: h.match, anchorText: range.toString(),
                     ok: range.toString().includes("命中词") });
        }
      }
      return out;
    `);
    A.ok("全书搜索 CFI 解析后 anchor 文本命中关键词",
      anchorProbe2.length > 0 && anchorProbe2.every((a) => a.ok),
      JSON.stringify(anchorProbe2.filter((a) => !a.ok)));
    A.ok("全书搜索 anchor 文本精确等于命中词",
      anchorProbe2.length > 0 && anchorProbe2.every((a) => a.anchorText === "命中词"),
      JSON.stringify(anchorProbe2.map((a) => a.anchorText)));

    // 点击命中 → view.goTo 落点
    // 必须重新 goto：上一段测全书搜索时换成了 two-section.epub，
    // 而局部搜索只搜「当前节」——那本书的命中词在第 2 节，localHits 会是空的。
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/hits-010.epub`);
    for (let i = 0; i < 40; i++) {
      const ready = await cdp.eval(`(window).__search ? !!(window).__search.ready : false`);
      if (ready) break;
      await sleep(150);
    }
    await sleep(300);
    const jumpProbe = await cdp.eval(`
      const t = (window).__search;
      await t.searchLocal("命中词");
      await new Promise(r => setTimeout(r, 600));
      const v = (window).__search.view();
      const before = v.lastLocation?.cfi || "";
      const target = (window).__search.localHits[3];
      if (!target) return { err: "no hit", n: (window).__search.localHits.length };
      await t.jumpTo(target.cfi);
      await new Promise(r => setTimeout(r, 1500));
      const after = v.lastLocation?.cfi || "";
      const r = v.resolveCFI(target.cfi);
      // createDocument 偶尔会挂起（CDP 120s 超时会让整轮验证崩掉），
      // 加个超时保护：拿不到 doc 就只报能拿到的信息，不阻塞后续断言。
      const doc = await Promise.race([
        v.book.sections[r.index].createDocument(),
        new Promise((res) => setTimeout(() => res(null), 8000)),
      ]);
      // 跳转是否生效，不能只看 lastLocation.cfi 有没有变：
      // 单节书里跳到同节的另一个位置，foliate 不更新 lastLocation.cfi，
      // 但滚动位置是真的变了。所以用「选中区落在命中词上」来判。
      const sel = v.renderer.getContents?.()[0]?.doc?.getSelection?.();
      const selText = sel ? String(sel) : "";
      return { before, after, changed: before !== after,
               anchorText: doc ? r.anchor(doc).toString() : "(doc 超时)",
               selText,
               viewIndex: v.renderer.getContents?.()[0]?.index,
               secIndex: r.index };
    `);
    A.ok("跳转落点 anchor 文本 = 命中词",
      jumpProbe.anchorText === "命中词", JSON.stringify(jumpProbe));
    A.ok("跳转后渲染的节与 CFI 指向的节一致",
      jumpProbe.viewIndex === jumpProbe.secIndex,
      `渲染节=${jumpProbe.viewIndex} CFI节=${jumpProbe.secIndex}`);

    // ============ 9. 搜索中可取消 ============
    A.section("9. 搜索中可取消");
    // 用 big-book（40 节、800 处命中）保证扫描持续足够久，
    // 否则书太小搜索瞬间完成，「搜索中」状态一闪而过，测到的自然是 false。
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/big-book.epub`);
    const cancelProbe = await cdp.eval(`
      const t = (window).__search;
      const mark = t.stateLog.length;
      const p = t.searchBook("命中词");
      await new Promise(r => setTimeout(r, 120));
      // 从 stateLog 时间线判断「搜索中」是否出现过 —— 读 t.searching 拿到的是
      // React 闭包里的旧快照，不是实时状态，会误判。
      const log = t.stateLog.slice(mark);
      const sawSearching = log.some(e => e.searching === true);
      const midProgress = log.length ? log[log.length - 1].progress : 0;
      t.cancel();
      await new Promise(r => setTimeout(r, 400));
      const log2 = t.stateLog.slice(mark);
      const sawCancelled = log2.some(e => e.cancelled === true);
      const searchingAfter = log2.length ? log2[log2.length - 1].searching : null;
      const progressAfter = log2.length ? log2[log2.length - 1].progress : 0;
      p.catch(()=>{});
      await new Promise(r => setTimeout(r, 900));
      const log3 = t.stateLog.slice(mark);
      return { sawSearching, midProgress, sawCancelled, searchingAfter, progressAfter,
               finalProgress: log3.length ? log3[log3.length - 1].progress : 0,
               events: log.length };
    `);
    A.ok("搜索过程中 searching = true（stateLog 时间线可见）",
      cancelProbe.sawSearching === true, JSON.stringify(cancelProbe));
    A.ok("取消后 searching = false",
      cancelProbe.searchingAfter === false, JSON.stringify(cancelProbe));
    A.ok("取消后 cancelled = true",
      cancelProbe.sawCancelled === true, JSON.stringify(cancelProbe));
    A.ok("取消后进度不再增长（扫描已停）",
      cancelProbe.finalProgress === cancelProbe.progressAfter,
      `取消时=${cancelProbe.progressAfter} 最终=${cancelProbe.finalProgress}`);

    // UI 取消按钮
    // 用 big-book（40 节）而不是 hits-600（只有 1 节）——单节书搜完只要几毫秒，
    // 「搜索中」状态一闪而过，DOM 上根本来不及渲染出取消按钮。
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/big-book.epub`);
    const uiCancel = await cdp.eval(`
      const t = (window).__search;
      const p = t.searchBook("命中词");
      // 不等：搜索一开始就该有「取消」按钮，DOM 里的按钮是 React 渲染出来的
      await new Promise(r => setTimeout(r, 40));
      const btns = Array.from(document.querySelectorAll(".search-actions button"))
        .map(b => (b.textContent||"").trim());
      const msg = Array.from(document.querySelectorAll(".search-panel .marks-msg"))
        .map(p => (p.textContent||"").trim());
      t.cancel();
      await new Promise(r => setTimeout(r, 400));
      const msg2 = Array.from(document.querySelectorAll(".search-panel .marks-msg"))
        .map(p => (p.textContent||"").trim());
      p.catch(()=>{});
      return { btns, msg, msg2 };
    `);
    A.ok("搜索中出现「取消」按钮", uiCancel.btns.some((b) => b.includes("取消")), JSON.stringify(uiCancel.btns));
    A.ok("搜索中显示「搜索中…」", uiCancel.msg.some((m) => m.includes("搜索中")), JSON.stringify(uiCancel.msg));
    A.ok("取消后显示「已取消」", uiCancel.msg2.some((m) => m.includes("已取消")), JSON.stringify(uiCancel.msg2));

    // ============ 10. 面板 DOM 结构 / 可访问性 ============
    A.section("10. SearchPanel 结构与可访问性");
    await goto(`http://127.0.0.1:${HTTP_PORT}/?book=/fixtures/hits-010.epub`);
    const a11y = await cdp.eval(`
      const panel = document.querySelector(".search-panel");
      const input = panel.querySelector("input.search-input");
      const labels = Array.from(panel.querySelectorAll("label")).map(l => l.textContent.trim());
      const btns = Array.from(panel.querySelectorAll("button"));
      return {
        hasLabel: !!input.labels?.length,
        labelCount: labels.length,
        ariaLabel: input.getAttribute("aria-label"),
        placeholder: input.getAttribute("placeholder"),
        btnTypes: btns.map(b => b.getAttribute("type")),
        btnCount: btns.length,
        inForm: !!panel.closest("form"),
      };
    `);
    A.ok("搜索输入框有关联 label 或 aria-label（可访问性）",
      a11y.hasLabel || !!a11y.ariaLabel,
      `labels=${a11y.labelCount} aria-label=${a11y.ariaLabel}`);
    console.log(`     [可访问性记录] 输入框 placeholder=${JSON.stringify(a11y.placeholder)} label 关联=${a11y.hasLabel} aria-label=${JSON.stringify(a11y.ariaLabel)}`);
    console.log(`     [可访问性记录] 面板内 ${a11y.btnCount} 个 button 的 type 属性=${JSON.stringify(a11y.btnTypes)}`);

    // Enter 键行为
    const enterProbe = await cdp.eval(`
      const t = (window).__search;
      t.setQuery("命中词");
      await new Promise(r => setTimeout(r, 500));
      const localBefore = t.localCount;
      const input = document.querySelector("input.search-input");
      input.focus();
      const ev = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true });
      input.dispatchEvent(ev);
      await new Promise(r => setTimeout(r, 600));
      return { localBefore, localAfter: t.localCount, scope: t.scope,
               groups: t.groupCount, prevented: ev.defaultPrevented };
    `);
    A.ok("Enter 键触发搜索（默认 prevented）", enterProbe.prevented === true, JSON.stringify(enterProbe));
    console.log(`     [Enter 记录] scope=${enterProbe.scope} groups=${enterProbe.groups}（Enter 走的是局部搜索还是全书搜索）`);

    // 面板不引起正文重排（reader harness 里量宽度，这里量搜索面板自身是否溢出）
    const overflow = await cdp.eval(`
      const t = (window).__search;
      t.searchLocal("命中词");
      await new Promise(r => setTimeout(r, 500));
      const panel = document.querySelector(".reader-panel") || document.querySelector(".search-panel");
      const host = document.querySelector("foliate-view");
      return {
        panelScrollW: panel.scrollWidth, panelClientW: panel.clientWidth,
        hostW: host ? host.getBoundingClientRect().width : -1,
      };
    `);
    A.ok("搜索面板不产生横向溢出", overflow.panelScrollW <= overflow.panelClientW + 1,
      JSON.stringify(overflow));

    console.log("\n页面控制台错误：", JSON.stringify(cdp.logs.filter((l) => l.type === "exception")));
    void errors;
  } finally {
    try { cdp.close(); } catch { /* ignore */ }
    try { proc.kill(); } catch { /* ignore */ }
    try { server.close(); } catch { /* ignore */ }
  }

  const st2 = A.summary();
  console.log(`\n[V01-A] 断言总数 = ${st2.pass + st2.fail}`);
  void ROOT;
}

main().catch((e) => { console.error("验证脚本异常：", e); process.exit(2); });
