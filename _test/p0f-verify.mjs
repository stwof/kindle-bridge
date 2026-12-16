/* P0-f 跨形态定位串互通的浏览器实测（Node + Edge + CDP + 真实 EPUB）。
 *
 * 覆盖 ROADMAP P0-f 验收标准里落在 Tauri 版的部分：
 *   第 3 条  Tk 版写的 kb: 书签 → Tauri 版点击 → 出现在列表且能跳到正确的章；
 *            失败时给明确提示（区分「Tk 版创建」「纯文本」），不静默无反应。
 *   第 4 条  回归：现有 CFI 书签的跳转行为不得有任何变化
 *            （goTo 收到的参数必须 === 原 CFI 串）。
 *
 * 与 f02-verify.mjs 相互独立：自己的 CDP 客户端、自己的断言器，
 * 复用 _test/f01-harness-lib.mjs 的浏览器编排。
 *
 * 用法：node _test/p0f-verify.mjs [端口]
 *       node _test/p0f-verify.mjs --quick   # 跳过（需要真实 Edge + CDP）
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import {
  ROOT, MIME, buildHarness, launchBrowser, serveStatic, makeAssert,
} from "./f01-harness-lib.mjs";

// --quick：跳过浏览器端到端（要起真实 Edge + CDP，冷启动慢）
if (process.argv.includes("--quick")) {
  console.log("--quick：跳过 P0-f 的浏览器端到端（需要真实 Edge + CDP）");
  console.log("\n通过 0 / 失败 0");
  process.exit(0);
}

const PORT = Number(process.argv[2]) || 8806;
const CDP_PORT = 9338;
const FIX = path.join(ROOT, "_test", "f02", "fixtures");

/** 样本不存在就现生成（fixtures 是生成物，不进版本库）。 */
function ensureFixtures() {
  const need = ["hl-book.epub"];
  if (need.every((f) => fs.existsSync(path.join(FIX, f)))) return true;
  const py = process.env.KB_PYTHON || (process.platform === "win32" ? "python" : "python3");
  const r = spawnSync(py, [path.join(ROOT, "_test", "f02", "gen_fixtures.py")], {
    cwd: ROOT, stdio: "pipe", encoding: "utf-8",
  });
  if (r.status !== 0) {
    console.error("生成 F-02 样本失败:\n" + (r.stdout || "") + (r.stderr || ""));
    return false;
  }
  return need.every((f) => fs.existsSync(path.join(FIX, f)));
}

const t = makeAssert();
const profile = path.join(os.tmpdir(), `p0f-profile-${process.pid}`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const selfGuard = setTimeout(() => {
    console.error("验证脚本自身超时（240s），强制退出");
    process.exit(99);
  }, 240000);
  selfGuard.unref?.();

  if (!ensureFixtures()) {
    console.error("样本不可用，验证无法进行");
    process.exit(2);
  }

  const outDir = await buildHarness("marks");
  const server = await serveStatic(PORT, outDir, {
    "/fixtures/hl-book.epub": { file: path.join(FIX, "hl-book.epub"), type: MIME[".epub"] },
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

    const waitReady = async (ms = 60000) => {
      const t0 = Date.now();
      while (Date.now() - t0 < ms) {
        const ready = await cdp.eval("return !!(window.__ready || window.__viewErr)");
        if (ready) {
          const err = await cdp.eval("return window.__viewErr || ''");
          return { ready: !err, err };
        }
        await sleep(150);
      }
      return { ready: false, err: "timeout" };
    };

    console.log("\n【0】打开书");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/fixtures/hl-book.epub` });
    const st = await waitReady();
    t.ok("书打开成功", st.ready, st.err);
    const sectionCount = await cdp.eval("return window.__mk.sectionCount()");
    t.ok("书有 3 节", sectionCount === 3, "sections=" + sectionCount);

    // ------------------------------------------------------------ 验收 3
    console.log("\n【1】Tk 版写的 kb: 书签 → 点击 → 跳到正确的章");
    // 后端 progress.resolve 返回的 snippet 必须是 fixture 里**真实存在**的正文，
    // 否则 rangeFromSnippet 找不到 → 会降级到章节开头，断言就测不到精确链路。
    await cdp.eval(`window.__mk.setResolve({
      ok: true, href: "OEBPS/chap2.xhtml", snippet: "色标 MARK1。", chapter: "第 2 章",
    })`);
    // 放一条 kb: 书签（结构与 kindle/reader.py:861 落盘的一致）
    await cdp.eval(`window.__mk.setBookmarks([{
      id: "k1", cfi: "kb:OEBPS/chap2.xhtml:0:0", href: "OEBPS/chap2.xhtml",
      chapter: "第 2 章", excerpt: "", note: "",
      created_at: 1, updated_at: 1, deleted_at: 0, at: 1,
    }])`);

    const before = await cdp.eval("return window.__mk.sectionIndex()");
    await cdp.eval("return window.__marks.jumpTo('kb:OEBPS/chap2.xhtml:0:0')");
    await sleep(900);
    const after = await cdp.eval("return window.__mk.sectionIndex()");
    t.ok("点击 kb: 书签后跳到了第 2 节",
      after === 1, `before=${before} after=${after}`);
    const resolveCalls = await cdp.eval("return window.__mk.resolveCalls()");
    t.ok("确实走了 api.resolve 链路（不是碰巧跳对）",
      resolveCalls === 1, "resolveCalls=" + resolveCalls);
    const lastCfi = await cdp.eval("return window.__mk.lastCfi()");
    t.ok("落点 CFI 非空（拿到了具体位置，不是章节开头）",
      !!lastCfi && lastCfi.startsWith("epubcfi("), "lastCfi=" + lastCfi);
    const notices = await cdp.eval("return window.__mk.notices()");
    t.ok("提示说明了是同文段落（不得宣称精确恢复）",
      notices.some((n) => /相同段落|同文/.test(n)),
      JSON.stringify(notices));

    // ------------------------------------------------------------ 失败路径
    console.log("\n【2】kb: 书签解析失败 → 明确提示，不静默无反应");
    await cdp.eval(`window.__mk.setResolve({
      ok: false, reason: "href-not-found", message: "找不到章节",
    })`);
    await cdp.eval("window.__marks.jumpTo('kb:OEBPS/chap9999.xhtml:0:0')");
    await sleep(500);
    const notices2 = await cdp.eval("return window.__mk.notices()");
    t.ok("失败时提示指明是 Tk 版创建的（不静默）",
      notices2.some((n) => /Tk 版|桌面版/.test(n)),
      JSON.stringify(notices2));

    console.log("\n【3】纯文本书的 kb: 进度 → 明确提示，不静默");
    await cdp.eval(`window.__mk.setResolve({
      ok: false, reason: "unsupported", message: "只支持 EPUB",
    })`);
    await cdp.eval("window.__marks.jumpTo('kb:OEBPS/chap1.xhtml:0:0')");
    await sleep(500);
    const notices3 = await cdp.eval("return window.__mk.notices()");
    t.ok("纯文本场景有独立提示（与「Tk 版创建」不同）",
      notices3.some((n) => /纯文本/.test(n)),
      JSON.stringify(notices3));
    t.ok("两种失败的提示文案不相等（用户能采取的行动不同）",
      !(notices2.at(-1) === notices3.at(-1)),
      `notices2=${JSON.stringify(notices2.at(-1))} notices3=${JSON.stringify(notices3.at(-1))}`);

    // ------------------------------------------------------------ 验收 4
    console.log("\n【4】回归：现有 CFI 书签的跳转行为不得有任何变化");
    await cdp.eval(`window.__mk.setResolve({
      ok: true, href: "OEBPS/chap2.xhtml", snippet: "色标 MARK1。", chapter: "第 2 章",
    })`);
    await cdp.eval(`window.__mk.setBookmarks([{
      id: "c1", cfi: "epubcfi(/6/4!/4/2/1:0)", href: "",
      chapter: "第 2 节", excerpt: "色标 MARK1。", note: "",
      created_at: 2, updated_at: 2, deleted_at: 0, at: 2,
    }])`);
    const callsBefore = (await cdp.eval("return window.__mk.goToCalls().length"));
    const resolveBefore = (await cdp.eval("return window.__mk.resolveCalls()"));
    await cdp.eval("return window.__marks.jumpTo('epubcfi(/6/4!/4/2/1:0)')");
    await sleep(700);
    const goToCalls = await cdp.eval("return window.__mk.goToCalls()");
    const newCalls = goToCalls.slice(callsBefore);
    t.ok("CFI 书签跳转会调用 goTo",
      newCalls.length > 0, JSON.stringify(newCalls));
    t.ok("goTo 收到的参数 === 原 CFI 串（逐字节相同）",
      newCalls.some((c) => c === "epubcfi(/6/4!/4/2/1:0)"),
      JSON.stringify(newCalls));
    const resolveCalls2 = await cdp.eval("return window.__mk.resolveCalls()");
    t.ok("CFI 书签跳转不得触发 api.resolve（本端格式直接跳）",
      resolveCalls2 === resolveBefore,
      `resolveCalls 前 ${resolveBefore} 后 ${resolveCalls2}`);

    // ------------------------------------------------------------ 兜底
    console.log("\n【5】全程无未捕获异常");
    t.ok("页面无未捕获异常", pageErrors.length === 0,
      JSON.stringify(pageErrors).slice(0, 300));
  } finally {
    try { proc.kill(); } catch { /* 浏览器可能已退出 */ }
    try { server.close(); } catch { /* 端口可能已释放 */ }
  }
})().catch((e) => {
  console.error("验证失败:", e && e.stack ? e.stack : e);
  process.exit(3);
});
