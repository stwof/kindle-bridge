/* F-01 搜索逻辑实测：在真实浏览器里跑 foliate 的 view.search()，
 * 核实 foliate 的真实行为（产出结构 / excerpt 形状 / CFI 可跳转性 / CBZ 边界）。
 *
 * 这是「读 foliate 源码」之后的实测复核，结论用于实现与回归对照。
 *
 * 用法：node _test/f01-search-probe.mjs [端口] [关键词] [epub|cbz]
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  ROOT, MIME, buildHarness, launchBrowser, serveStatic, makeComicCbz,
} from "./f01-harness-lib.mjs";

const PORT = Number(process.argv[2]) || 8799;
const CDP_PORT = 9334;

const PAGE = `<!doctype html>
<html><head><meta charset="utf-8"><title>probe</title></head>
<body><div id="host" style="width:700px;height:500px"></div>
<script type="importmap">
{"imports": {"construct-style-sheets-polyfill": "/app/node_modules/construct-style-sheets-polyfill/dist/adoptedStyleSheets.js"}}
</script>
<script type="module">
window.__log = [];
const log = (...a) => { window.__log.push(a.map(x => typeof x === 'string' ? x : JSON.stringify(x)).join(' ')); };
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
try {
  const { View } = await import('/app/node_modules/foliate-js/view.js');
  const { searchMatcher } = await import('/app/node_modules/foliate-js/search.js');
  const { textWalker } = await import('/app/node_modules/foliate-js/text-walker.js');
  log('imports ok');
  const view = document.createElement('foliate-view');
  view.style.width = '700px'; view.style.height = '500px';
  document.getElementById('host').appendChild(view);
  const params = new URLSearchParams(location.search);
  const which = params.get('book') || 'epub';
  const q = params.get('q') || '幸福';
  await view.open(which === 'cbz' ? '/probe-comic.cbz' : '/probe-book.epub');
  await view.init({ showTextStart: true });
  log('opened ' + which + ' sections=' + view.book.sections.length);
  log('sections createDocument: ' + [...new Set(view.book.sections.map(s => typeof s.createDocument))].join(','));

  // 档 2：全书搜索，外层 yield 的真实形状
  const shapes = [];
  let groups = 0, hits = 0, progress = 0;
  for await (const r of view.search({ query: q })) {
    if (r === 'done') { shapes.push('done'); break; }
    if (r && typeof r === 'object' && 'progress' in r) { progress++; shapes.push('progress=' + r.progress); continue; }
    if (r && typeof r === 'object' && Array.isArray(r.subitems)) {
      groups++; hits += r.subitems.length;
      shapes.push('group{keys:' + Object.keys(r).join('+') + ',sub:' + r.subitems.length
        + ',subKeys:' + Object.keys(r.subitems[0] || {}).join('+') + ',label:' + JSON.stringify(r.label) + '}');
    } else shapes.push('other:' + Object.keys(r || {}).join('+'));
  }
  log('BOOK groups=' + groups + ' hits=' + hits + ' progressObjects=' + progress);
  log('BOOK first shapes: ' + JSON.stringify(shapes.slice(0, 6)));

  // 档 1：当前节，外层 yield 的真实形状
  let secShapes = [], secSample = null, secFirstIdx = -1;
  for (let i = 0; i < Math.min(12, view.book.sections.length); i++) {
    const cur = [];
    let sample = null;
    try {
      for await (const r of view.search({ query: q, index: i })) {
        if (r === 'done') { cur.push('done'); break; }
        if (r && typeof r === 'object' && r.cfi) {
          cur.push('hit{keys:' + Object.keys(r).join('+') + '}');
          if (!sample) sample = { cfi: r.cfi, excerpt: r.excerpt, hasLabel: 'label' in r };
        } else cur.push('other:' + Object.keys(r || {}).join('+'));
      }
    } catch (e) { cur.push('THREW:' + (e && e.message)); }
    if (secFirstIdx < 0) { secFirstIdx = i; log('SECTION index ' + i + ' -> ' + JSON.stringify(cur.slice(0, 3))); }
    if (sample) { secShapes = cur; secSample = sample; break; }
  }
  log('SECTION shapes: ' + JSON.stringify(secShapes.slice(0, 4)));
  log('SECTION sample: ' + JSON.stringify(secSample));

  if (secSample) {
    const e = secSample.excerpt;
    log('EXCERPT pre/match/post = ' + JSON.stringify([e.pre.length, e.match.length, e.post.length])
      + ' match=' + JSON.stringify(e.match));
  }

  // 裸 matcher 作用于渲染 iframe 的 doc，再 getCFI 补 CFI（档 1 的实现路径）
  try {
    const contents = view.renderer.getContents()[0];
    const m = searchMatcher(textWalker, { defaultLocale: 'zh' });
    const out = [];
    for (const { range, excerpt } of m(contents.doc, q)) {
      out.push({ pre: excerpt.pre, match: excerpt.match, post: excerpt.post, cfi: view.getCFI(contents.index, range) });
      if (out.length >= 2) break;
    }
    log('BARE matcher on iframe doc: ' + JSON.stringify(out.map(o => [o.pre.length, o.match.length, o.post.length, o.cfi])));
    if (out[0]) {
      const resolved = view.resolveCFI(out[0].cfi);
      const r = resolved.anchor(contents.doc);
      log('BARE anchor text=' + JSON.stringify(String(r.toString()).slice(0, 40))
        + ' contains=' + String(r.toString()).includes(q) + ' resolvedIndex=' + resolved.index);
    }
  } catch (e) { log('BARE FAILED: ' + (e && e.message)); }

  // 搜索用 DOM 与渲染用 DOM 是否一致（CFI 偏移风险量化）
  try {
    const idx = view.renderer.getContents()[0].index;
    const cd = await view.book.sections[idx].createDocument();
    const norm = (s) => String(s || '').replace(/\\s+/g, ' ').trim();
    const a = norm(cd.body.textContent), b = norm(view.renderer.getContents()[0].doc.body.textContent);
    log('DOM compare: createDocLen=' + a.length + ' renderLen=' + b.length
      + ' textEqual=' + (a === b)
      + ' bodyChildren ' + cd.body.children.length + '/' + view.renderer.getContents()[0].doc.body.children.length);
  } catch (e) { log('DOM compare THREW ' + (e && e.message)); }

  // 章节名 lookup：foliate getProgressOf vs book.toc 扫描
  try {
    const idx = view.renderer.getContents()[0].index;
    const po = view.getProgressOf ? view.getProgressOf(idx) : null;
    log('CHAPTER getProgressOf(' + idx + ')=' + JSON.stringify(po ? { toc: po.tocItem?.label } : null));
    const flat = [];
    (function walk(items) { for (const t of items || []) { flat.push(t); if (t.subitems) walk(t.subitems); } })(view.book.toc || []);
    let found = null, resolved = 0;
    for (const t of flat) {
      try {
        const r = view.book.resolveHref ? view.book.resolveHref(t.href) : null;
        if (r && typeof r.index === 'number') { resolved++; if (r.index === idx) found = t.label; }
      } catch {}
    }
    log('CHAPTER tocScan flat=' + flat.length + ' resolved=' + resolved + ' labelForIdx=' + JSON.stringify(found));
  } catch (e) { log('CHAPTER THREW ' + (e && e.message)); }

  log('DONE');
} catch (e) { log('FATAL: ' + (e && (e.stack || e.message))); }
</script></body></html>`;

(async () => {
  const outDir = await buildHarness("panel");
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "f01probe-"));
  fs.copyFileSync(path.join(ROOT, "dist/inbox/心流-74143.epub"), path.join(tmp, "probe-book.epub"));
  makeComicCbz(path.join(tmp, "probe-comic.cbz"));

  // 探针页要能 import foliate 模块：harness 构建产物里带了 app/node_modules 路径
  fs.writeFileSync(path.join(outDir, "probe.html"), PAGE);
  const server = await serveStatic(PORT, outDir, {
    "/probe-book.epub": { file: path.join(tmp, "probe-book.epub"), type: MIME[".epub"] },
    "/probe-comic.cbz": { file: path.join(tmp, "probe-comic.cbz"), type: MIME[".cbz"] },
  });

  const { cdp, proc } = await launchBrowser(CDP_PORT, path.join(os.tmpdir(), "f01-probe-profile"));
  try {
    const q = process.argv[3] || "幸福";
    const book = process.argv[4] || "epub";
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/probe.html?q=${encodeURIComponent(q)}&book=${book}` });
    let logs = [];
    for (let i = 0; i < 200; i++) {
      await new Promise((r) => setTimeout(r, 500));
      logs = await cdp.eval("return window.__log || []");
      if (logs.some((l) => l.includes("DONE") || l.includes("FATAL"))) break;
    }
    for (const l of logs) console.log("  " + l);
    if (!logs.some((l) => l.includes("DONE"))) console.log("  (未跑完)");
  } catch (e) {
    console.error("探测失败:", e.message);
    process.exitCode = 1;
  } finally {
    cdp.close();
    try { proc.kill(); } catch {}
    server.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
})();
