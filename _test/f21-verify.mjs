/* F-21 跨端定位串收敛治理的浏览器实测（Node + Edge + CDP + 真实 EPUB）。
 *
 * 与 p0f-verify.mjs 共用 marks harness（真实 foliate-view + 真实 useMarks /
 * useLocator / useReadHistory），验证三处调用全部收敛到 locator.resolve
 * 单一入口，提示由 noticeForLocator 统一映射，CFI 直跳不触后端。
 *
 * 用法：node _test/f21-verify.mjs [端口]
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import {
  ROOT, MIME, buildHarness, launchBrowser, serveStatic, makeAssert,
} from "./f01-harness-lib.mjs";

const PORT = Number(process.argv[2]) || 8828;
const CDP_PORT = 9360;
const FIX = path.join(ROOT, "_test", "f02", "fixtures");

function ensureFixtures() {
  if (fs.existsSync(path.join(FIX, "hl-book.epub"))) return true;
  const py = process.env.KB_PYTHON || (process.platform === "win32" ? "python" : "python3");
  const r = spawnSync(py, [path.join(ROOT, "_test", "f02", "gen_fixtures.py")], {
    cwd: ROOT, stdio: "pipe", encoding: "utf-8",
  });
  return r.status === 0 && fs.existsSync(path.join(FIX, "hl-book.epub"));
}

const t = makeAssert();
const profile = path.join(os.tmpdir(), `f21-profile-${process.pid}`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const guard = setTimeout(() => {
    console.error("验证脚本自身超时（240s），强制退出");
    process.exit(99);
  }, 240000);
  guard.unref?.();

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
        if (ready) return !(await cdp.eval("return window.__viewErr || ''"));
        await sleep(150);
      }
      return false;
    };

    console.log("\n【0】打开书");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/fixtures/hl-book.epub` });
    t.ok("书打开成功", await waitReady());
    t.ok("书有 3 节", (await cdp.eval("return window.__mk.sectionCount()")) === 3);

    console.log("\n【1】格式判别与提示映射（单一入口）");
    const kinds = await cdp.eval(`return {
      kb: window.__f21.kind('kb:OEBPS/chap2.xhtml:0:0'),
      cfi: window.__f21.kind('epubcfi(/6/4!/4/2/1:0)'),
      none: window.__f21.kind(''),
    }`);
    t.ok("locatorKind 三分类正确",
      kinds.kb === "kb" && kinds.cfi === "cfi" && kinds.none === "none",
      JSON.stringify(kinds));
    const notices = await cdp.eval(`return {
      markOk: window.__f21.notice({ kind: 'kb', ok: true, reason: 'native' }, 'mark'),
      markUnsupported: window.__f21.notice({ kind: 'kb', ok: false, reason: 'unsupported' }, 'mark'),
      histFail: window.__f21.notice({ kind: 'kb', ok: false, reason: 'href-not-found' }, 'history'),
      cfiHist: window.__f21.notice({ kind: 'cfi', ok: true, reason: 'native' }, 'history'),
      cfiMarkFail: window.__f21.notice({ kind: 'cfi', ok: false, reason: 'goTo-failed' }, 'mark'),
    }`);
    t.ok("标注成功提示不宣称精确恢复", /相同段落/.test(notices.markOk), notices.markOk);
    t.ok("unsupported 提示指向纯文本", /纯文本/.test(notices.markUnsupported),
      notices.markUnsupported);
    t.ok("历史失败与标注失败文案按意图区分", /此位置/.test(notices.histFail), notices.histFail);
    t.ok("CFI 历史成功提示「已回到该位置」", notices.cfiHist === "已回到该位置", notices.cfiHist);
    t.ok("CFI 书签失败提示「定位已失效」", /定位已失效/.test(notices.cfiMarkFail),
      notices.cfiMarkFail);

    console.log("\n【2】标注跳转走统一 locator.resolve");
    await cdp.eval(`window.__f21.setResolve({
      ok: true, href: "OEBPS/chap2.xhtml", snippet: "色标 MARK1。", chapter: "第 2 章",
    })`);
    const before = await cdp.eval("return window.__mk.sectionIndex()");
    await cdp.eval("return window.__marks.jumpTo('kb:OEBPS/chap2.xhtml:0:0')");
    await sleep(800);
    t.ok("标注 kb: 书签跳到第 2 节",
      (await cdp.eval("return window.__mk.sectionIndex()")) === 1, `before=${before}`);
    const args1 = await cdp.eval("return window.__f21.resolveArgs()");
    t.ok("后端方法为 locator.resolve（不再散落 progress.resolve）",
      args1.length === 1 && args1[0].method === "locator.resolve", JSON.stringify(args1));
    t.ok("locator.resolve 入参含 key/loc",
      args1[0]?.loc === "kb:OEBPS/chap2.xhtml:0:0" && !!args1[0]?.key, JSON.stringify(args1));
    t.ok("提示为「已定位到文中相同段落」",
      (await cdp.eval("return window.__mk.notices()")).some((n) => /相同段落/.test(n)));

    console.log("\n【3】历史/pin 跳转同样收敛到 locator.resolve");
    await cdp.eval(`window.__f21.setResolve({
      ok: true, href: "OEBPS/chap3.xhtml", snippet: "色标 MARK1。", chapter: "第 3 章",
    })`);
    await cdp.eval(`return window.__f21.historyJumpTo({
      cfi: "kb:OEBPS/chap3.xhtml:0:0", percent: 66, chapter: "第 3 章"
    })`);
    await sleep(800);
    t.ok("历史 kb: 项跳到第 3 节",
      (await cdp.eval("return window.__mk.sectionIndex()")) === 2);
    const args2 = await cdp.eval("return window.__f21.resolveArgs()");
    t.ok("历史跳转也走 locator.resolve（调用数 +1）",
      args2.length === 2 && args2[1].method === "locator.resolve", JSON.stringify(args2));

    console.log("\n【4】CFI 本端直跳不触后端");
    const callsBefore = (await cdp.eval("return window.__f21.resolveCalls()"));
    const gotoBefore = (await cdp.eval("return window.__mk.goToCalls().length"));
    await cdp.eval(`return window.__f21.historyJumpTo({
      cfi: "epubcfi(/6/4!/4/2/1:0)", percent: 33, chapter: "第 2 节"
    })`);
    await sleep(600);
    t.ok("CFI 历史跳转不调用 locator.resolve",
      (await cdp.eval("return window.__f21.resolveCalls()")) === callsBefore);
    const newCalls = await cdp.eval(
      `return window.__mk.goToCalls().slice(${gotoBefore})`);
    t.ok("CFI 串逐字节传给 view.goTo",
      newCalls.includes("epubcfi(/6/4!/4/2/1:0)"), JSON.stringify(newCalls));
    t.ok("历史 CFI 跳转提示「已回到该位置」",
      (await cdp.eval("return window.__mk.notices()")).some((n) => n === "已回到该位置"));

    console.log("\n【5】失败原因分流（不静默、不混文案）");
    await cdp.eval(`window.__f21.setResolve({ ok: false, reason: "unsupported" })`);
    await cdp.eval("window.__marks.jumpTo('kb:OEBPS/chap1.xhtml:0:0')");
    await sleep(400);
    await cdp.eval(`window.__f21.setResolve({ ok: false, reason: "href-not-found" })`);
    await cdp.eval("window.__marks.jumpTo('kb:OEBPS/chap9999.xhtml:0:0')");
    await sleep(400);
    const n5 = await cdp.eval("return window.__mk.notices()");
    t.ok("unsupported 单独提示纯文本", n5.some((n) => /纯文本/.test(n)), JSON.stringify(n5));
    t.ok("href-not-found 提示 Tk 版创建", n5.some((n) => /Tk 版创建/.test(n)), JSON.stringify(n5));

    console.log("\n【6】旧进度迁移路径：percent 透传 + 解析失败降级");
    await cdp.eval(`window.__f21.setResolve({ ok: false, reason: "unsupported" })`);
    const mig = await cdp.eval(`return window.__f21.locate("kb:OEBPS/chap1.xhtml:0:0", {
      fallbackFraction: 0.5, fallbackWhenUnresolved: true, intent: "progress"
    })`);
    const args3 = await cdp.eval("return window.__f21.resolveArgs()");
    t.ok("迁移路径透传 percent（0~100）",
      args3.at(-1)?.percent === 50.0, JSON.stringify(args3.at(-1)));
    t.ok("解析失败仍给出降级 CFI（不静默停在开头）",
      !mig.ok && typeof mig.cfi === "string" && mig.cfi.startsWith("epubcfi("),
      JSON.stringify(mig));
    t.ok("迁移路径不弹用户提示（由打开书状态条负责）",
      mig.reason === "unsupported", JSON.stringify(mig));

    console.log("\n【7】全程无未捕获异常");
    t.ok("页面无未捕获异常", pageErrors.length === 0, JSON.stringify(pageErrors).slice(0, 300));
  } finally {
    cdp.close();
    try { proc.kill(); } catch { /* ignore */ }
    server.close();
    clearTimeout(guard);
  }
})();
